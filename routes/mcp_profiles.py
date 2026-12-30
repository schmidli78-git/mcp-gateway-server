"""MCP-Profile-Router: einheitliche Profil-API /api/mcp-profiles (Schritt 6).

Ersetzt /api/profiles und /api/nav-profiles. Beide bisherigen
Profilverwaltungen (App-Profile und Nav-Profile) werden zu einem
gemeinsamen Datenmodell MCPProfile zusammengeführt — alle Funktionen
beider Verwaltungen bleiben erhalten:

- Erstellen, Bearbeiten, Löschen
- Token anzeigen und erneuern
- Beschreibung
- Berechtigungen (allow/deny/deny_all, tool_states)
- Upstream-Auswahl (Allowlist)
- Tool-Zustände
- LLM-Zuordnungen (chat_profile_id, analysis_profile_id)
- Icon, Systemprompt, Skill-Server
- Umbenennen (new_name; zieht Upstream-Referenzen nach)
"""
from __future__ import annotations

import re
import secrets

from fastapi import APIRouter, HTTPException, Request

import agent_settings
from config import MCPProfile
from routes.common import _audit_for, get_gateway, require_admin, require_admin_or_403
from gateway import INTERNAL_SKILL_SERVER

router = APIRouter()

NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
PATTERN_RE = re.compile(r"^[A-Za-z0-9_*:?[\].-]{1,128}$")


def _profile_to_dict(mp: MCPProfile) -> dict:
    """MCPProfile für die API (Token nur maskiert)."""
    token = mp.token or ""
    token_masked = "" if not token else "*" * max(len(token) - 4, 0) + token[-4:]
    d = mp.to_dict()
    d.pop("token", None)
    d["token_masked"] = token_masked
    d["has_token"] = bool(token)
    return d


def _validate_profile_payload(gateway, payload: dict) -> dict:
    """Validiert ein MCP-Profil-Payload (vereinheitlicht aus beiden
    bisherigen Validatoren). Gibt ein Dict mit MCPProfile-Feldern zurück.

    Validierung:
    - upstreams: nur bekannte Upstream-Namen (Allowlist)
    - chat_profile_id/analysis_profile_id: nur existierende, enabled
      LLM-Profile (agent_settings bleibt eigenständig)
    - tool_states: "upstream:tool" -> active|search|disabled, nur
      existierende Tools (Bereinigung bei weggefallenen Tools)
    - allow/deny: Glob-Muster (max. 128 Zeichen)
    - deny_all braucht mindestens ein allow-Muster oder tool_states
    - system_prompt: max. 8000 Zeichen
    - skill_server: bekannter Upstream-Name oder leer
    - description: max. 200 Zeichen
    """
    profile: dict = {}

    # Beschreibung (aus App-Profil-Modell)
    desc = str(payload.get("description", "") or "").strip()
    profile["description"] = desc[:200]

    # Upstream-Allowlist (ersetzt upstreams_disabled und Nav-upstreams)
    ups_raw = payload.get("upstreams", []) or []
    if not isinstance(ups_raw, list):
        raise HTTPException(422, {"error": "upstreams muss eine Liste sein."})
    known_upstreams = {u.name for u in gateway.config.upstreams}
    # Phase 2: Interner Skill-Server ist immer in der Allowlist (protected)
    known_upstreams.add(INTERNAL_SKILL_SERVER)
    upstreams = []
    for u in ups_raw:
        u = str(u).strip()
        if u not in known_upstreams:
            raise HTTPException(422, {"error": f"Unbekannter Upstream: '{u}'."})
        upstreams.append(u)
    # Phase 2: Interner Skill-Server muss in der Allowlist sein
    if INTERNAL_SKILL_SERVER not in upstreams:
        upstreams.append(INTERNAL_SKILL_SERVER)
    profile["upstreams"] = upstreams

    # LLM-Zuordnungen (Referenzen auf agent_settings — eigenständig)
    def _check_llm_pid(raw, field):
        if raw is None or raw == "":
            return None
        try:
            pid = int(raw)
        except (TypeError, ValueError):
            raise HTTPException(422, {"error": f"{field} muss eine Zahl sein."})
        profiles = agent_settings.list_profiles()
        p = next((x for x in profiles if x["id"] == pid), None)
        if p is None:
            raise HTTPException(422, {"error": f"{field}: LLM-Profil {pid} existiert nicht."})
        if not p["enabled"]:
            raise HTTPException(422, {"error": f"{field}: LLM-Profil {pid} ist deaktiviert."})
        return pid

    profile["chat_profile_id"] = _check_llm_pid(payload.get("chat_profile_id"), "chat_profile_id")
    profile["analysis_profile_id"] = _check_llm_pid(payload.get("analysis_profile_id"), "analysis_profile_id")

    # Icon: Symbol-ID aus dem Sprite; leer/unbekannt -> Default
    icon_raw = str(payload.get("icon") or "").strip()
    profile["icon"] = icon_raw if icon_raw else "i-star"

    # Systemprompt: freier Text (max. 8000 Zeichen — höheres Limit beider Modelle)
    sys_raw = payload.get("system_prompt")
    if sys_raw is not None and not isinstance(sys_raw, str):
        raise HTTPException(422, {"error": "system_prompt muss ein String sein."})
    profile["system_prompt"] = (sys_raw or "")[:8000]

    # Skill-Server: Upstream-Name (Grundlage für den Optimierer); leer = keiner
    skill_server = str(payload.get("skill_server") or "").strip()
    if skill_server and skill_server not in known_upstreams:
        raise HTTPException(422, {"error": f"Unbekannter Skill-Server: '{skill_server}'."})
    profile["skill_server"] = skill_server

    # Skill-States: "skill-name" -> enabled|disabled (Phase 2)
    # Getrennt von tool_states (Skill-Permissions != Tool-Permissions)
    skill_states_raw = payload.get("skill_states", {}) or {}
    if not isinstance(skill_states_raw, dict):
        raise HTTPException(422, {"error": "skill_states muss ein Objekt sein."})
    skill_states = {}
    for key, val in skill_states_raw.items():
        if not isinstance(key, str) or not key.strip():
            raise HTTPException(422, {"error": "skill_states key muss ein nicht-leerer String sein."})
        if val not in ("enabled", "disabled"):
            raise HTTPException(422, {"error": f"skill_states value muss enabled|disabled sein, ist '{val}'."})
        skill_states[key.strip()] = val
    profile["skill_states"] = skill_states

    # Tool-Zustände: "upstream:tool" -> active|search|disabled
    # Nur existierende Tools behalten (Bereinigung bei weggefallenen Tools)
    states_raw = payload.get("tool_states", {}) or {}
    if not isinstance(states_raw, dict):
        raise HTTPException(422, {"error": "tool_states muss ein Objekt sein."})
    known_tools = set()
    for up_name, up in gateway.upstreams.items():
        for t in up.tools:
            known_tools.add(f"{up_name}:{t.name}")
    tool_states = {}
    for key, val in states_raw.items():
        if not isinstance(key, str) or ":" not in key:
            raise HTTPException(422, {"error": "tool_states key muss 'upstream:tool' sein."})
        if val not in ("active", "search", "disabled"):
            raise HTTPException(422, {"error": f"tool_states value muss active|search|disabled sein, ist '{val}'."})
        if key in known_tools:
            tool_states[key] = val
    profile["tool_states"] = tool_states

    # Berechtigungen: allow/deny-Muster (aus App-Profil-Modell)
    deny_all = bool(payload.get("deny_all", False))
    profile["deny_all"] = deny_all
    for field in ("allow", "deny"):
        items = payload.get(field, []) or []
        if not isinstance(items, list):
            raise HTTPException(422, {"error": f"{field} muss eine Liste von Mustern sein."})
        cleaned = []
        for item in items:
            s = str(item).strip()
            if not s:
                continue
            if not PATTERN_RE.match(s):
                raise HTTPException(422, {"error": f"Ungültiges Muster: '{s}'."})
            cleaned.append(s)
        profile[field] = cleaned
    if deny_all and not profile["allow"] and not profile["tool_states"]:
        raise HTTPException(422, {"error": "deny_all braucht mindestens ein allow-Muster oder tool_states."})

    return profile


# ---------------------------------------------------------------------------
# Endpunkte
# ---------------------------------------------------------------------------

@router.get("/api/mcp-profiles")
async def api_mcp_profiles(request: Request):
    """MCP-Profile + Client-Zuordnung + alle verfügbaren Tools (nur Admin).

    Tokens werden NICHT im Klartext zurückgegeben (nur masked).
    """
    require_admin_or_403(request)
    gateway = get_gateway(request)
    # Alle Tools (auch search-only) für den Wizard
    all_tools = []
    for up_name, up in gateway.upstreams.items():
        for t in up.tools:
            all_tools.append({
                "name": t.name,
                "upstream": up_name,
                "description": t.description or "",
                "global_state": ("disabled" if t.name in up.config.disabled_tools
                                 else ("search" if t.name in up.config.search_tools else "active")),
            })
    return {
        "profiles": [_profile_to_dict(mp) for mp in gateway.config.mcp_profiles],
        "clients": [{"client": mp.name, "profile": mp.name}
                    for mp in gateway.config.mcp_profiles],
        "tools": [{"name": exposed, "upstream": up_name}
                  for exposed, (up_name, _t) in gateway.direct_tools.items()],
        "all_tools": all_tools,
        "upstreams": [u.name for u in gateway.config.upstreams],
    }


@router.post("/api/mcp-profiles")
async def api_create_mcp_profile(payload: dict, request: Request):
    """Profil anlegen. Token generieren (secrets.token_urlsafe(24))."""
    require_admin_or_403(request)
    gateway = get_gateway(request)
    name = str(payload.get("name", "")).strip()
    if not name:
        raise HTTPException(422, {"error": "Name erforderlich."})
    if not NAME_RE.match(name):
        raise HTTPException(422, {"error": "Name muss 1-64 Zeichen haben: Buchstaben, Zahlen, Bindestrich, Unterstrich."})
    if any(mp.name == name for mp in gateway.config.mcp_profiles):
        raise HTTPException(409, f"mcp-profile {name} already exists")
    # Vorbedingung (aus Nav-Profil-Anlage übernommen): mindestens ein
    # Upstream muss konfiguriert sein.
    if not gateway.config.upstreams:
        raise HTTPException(422, {"error": "Bitte zuerst einen Tool-Server in System → Tool-Server konfigurieren"})
    validated = _validate_profile_payload(gateway, payload)
    token = secrets.token_urlsafe(24)
    gateway.config.mcp_profiles.append(MCPProfile(name=name, token=token, **validated))
    from config import save
    save(gateway.config)
    _audit_for(gateway, "mcp_profile_create", name, None, validated)
    return {"ok": True, "name": name, "token": token}


@router.put("/api/mcp-profiles/{name}")
async def api_update_mcp_profile(name: str, payload: dict, request: Request):
    """Profil aktualisieren. Optional: new_name (Umbenennen,zieht
    Upstream-Referenzen nach)."""
    require_admin_or_403(request)
    gateway = get_gateway(request)
    mp = next((x for x in gateway.config.mcp_profiles if x.name == name), None)
    if mp is None:
        raise HTTPException(404, "not found")
    old_profile = _profile_to_dict(mp)

    # Umbenennen (optional): neuer Name muss frei sein.
    # Default-Profil ist nicht umbenennbar (Schritt 7).
    # Phase 2: Interner Skill-Server ist protected
    new_name = payload.get("new_name")
    if new_name is not None:
        new_name = str(new_name).strip()
        if mp.is_default and new_name != name:
            raise HTTPException(409, {"error": "Das Default-Profil kann nicht umbenannt werden."})
        if gateway.is_internal_skill_server(name) and new_name != name:
            raise HTTPException(409, {"error": "Der interne Skill-Server kann nicht umbenannt werden."})
        if not new_name:
            raise HTTPException(422, {"error": "new_name darf nicht leer sein."})
        if not NAME_RE.match(new_name):
            raise HTTPException(422, {"error": "Name muss 1-64 Zeichen haben: Buchstaben, Zahlen, Bindestrich, Unterstrich."})
        if new_name != name and any(x.name == new_name for x in gateway.config.mcp_profiles):
            raise HTTPException(409, f"mcp-profile {new_name} already exists")
        if new_name != name:
            gateway._rename_profile_refs(name, new_name)
            mp.name = new_name

    validated = _validate_profile_payload(gateway, payload)
    for k, v in validated.items():
        setattr(mp, k, v)
    from config import save
    save(gateway.config)
    _audit_for(gateway, "mcp_profile_update", name, old_profile, validated)
    return {"ok": True, "name": mp.name}


@router.delete("/api/mcp-profiles/{name}")
async def api_delete_mcp_profile(name: str, request: Request):
    """Profil löschen."""
    require_admin_or_403(request)
    gateway = get_gateway(request)
    idx = next((i for i, mp in enumerate(gateway.config.mcp_profiles) if mp.name == name), None)
    if idx is None:
        raise HTTPException(404, "not found")
    # Default-Profil ist nicht löschbar (Schritt 7).
    # Phase 2: Interner Skill-Server ist protected
    if gateway.config.mcp_profiles[idx].is_default:
        raise HTTPException(409, {"error": "Das Default-Profil kann nicht gelöscht werden."})
    if gateway.is_internal_skill_server(name):
        raise HTTPException(409, {"error": "Der interne Skill-Server kann nicht gelöscht werden."})
    old_profile = _profile_to_dict(gateway.config.mcp_profiles[idx])
    gateway.config.mcp_profiles.pop(idx)
    from config import save
    save(gateway.config)
    _audit_for(gateway, "mcp_profile_delete", name, old_profile, None)
    return {"ok": True}


@router.get("/api/mcp-profiles/{name}/token")
async def api_mcp_profile_token(name: str, request: Request):
    """Klartext-Token eines Profils (nur Admin). Für die Verbindungs-URL
    /mcp/<token> — der Token wird nicht in der Liste zurückgegeben."""
    require_admin_or_403(request)
    gateway = get_gateway(request)
    mp = next((x for x in gateway.config.mcp_profiles if x.name == name), None)
    if mp is None:
        raise HTTPException(404, "not found")
    _audit_for(gateway, "mcp_profile_token_reveal", name, None, None)
    return {"token": mp.token or ""}


@router.post("/api/mcp-profiles/{name}/regenerate-token")
async def api_regenerate_mcp_profile_token(name: str, request: Request):
    """Neues MCP-Token für ein Profil generieren (nur Admin)."""
    require_admin_or_403(request)
    gateway = get_gateway(request)
    mp = next((x for x in gateway.config.mcp_profiles if x.name == name), None)
    if mp is None:
        raise HTTPException(404, "not found")
    new_token = secrets.token_urlsafe(24)
    mp.token = new_token
    from config import save
    save(gateway.config)
    _audit_for(gateway, "mcp_profile_token_regenerate", name, None, {"token": new_token})
    return {"ok": True, "token": new_token}


@router.post("/api/mcp-profiles/{name}/copy")
async def api_copy_mcp_profile(name: str, payload: dict, request: Request):
    """Profil kopieren (Schritt 8).

    - Name wird eingegeben (im Payload als "name").
    - Alle Einstellungen werden übernommen.
    - Neues Token wird generiert.
    - Original bleibt unverändert.
    - Name muss eindeutig und gültig sein.
    - Kopie des Default-Profils ist ein normales Profil (is_default=False).
    - Neues Token wird einmalig im Klartext zurückgegeben.
    """
    require_admin_or_403(request)
    gateway = get_gateway(request)
    src = next((x for x in gateway.config.mcp_profiles if x.name == name), None)
    if src is None:
        raise HTTPException(404, "not found")
    new_name = str(payload.get("name", "")).strip()
    if not new_name:
        raise HTTPException(422, {"error": "Name erforderlich."})
    if not NAME_RE.match(new_name):
        raise HTTPException(422, {"error": "Name muss 1-64 Zeichen haben: Buchstaben, Zahlen, Bindestrich, Unterstrich."})
    if any(mp.name == new_name for mp in gateway.config.mcp_profiles):
        raise HTTPException(409, f"mcp-profile {new_name} already exists")
    # Alle Einstellungen übernehmen, neues Token, kein Default
    validated = _validate_profile_payload(gateway, src.to_dict())
    new_token = secrets.token_urlsafe(24)
    gateway.config.mcp_profiles.append(MCPProfile(name=new_name, token=new_token, **validated))
    from config import save
    save(gateway.config)
    _audit_for(gateway, "mcp_profile_copy", new_name, name, {"token": new_token})
    return {"ok": True, "name": new_name, "token": new_token}
