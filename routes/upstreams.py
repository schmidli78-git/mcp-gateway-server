"""Upstream-Router: Upstream- und Tool-Verwaltung (C1-Modularisierung von webapp.py).

Aus webapp.py ausgelagert: api_upstreams(), api_get_upstream_env_value(),
api_skills_server_skills(), api_add_upstream(), api_update_upstream(),
api_delete_upstream(), api_toggle_upstream(), api_reconnect_upstream(),
api_generate_upstream_token(), api_toggle_tool(), api_set_tool_state().
Shared-State bleibt lazy über das gateway-Modul aufgelöst.
"""
from __future__ import annotations

import asyncio
import json
import re
import secrets

from fastapi import APIRouter, HTTPException, Request

from config import UpstreamConfig
from routes.common import _gw, _audit_for, get_gateway, require_admin, require_admin_or_403

router = APIRouter()


@router.get("/api/upstreams")
async def api_upstreams(request: Request):
    """Upstreams auflisten (nur Admin). Env-Werte werden NICHT
    zurückgegeben (Secrets-Leak) — nur die Namen (env_keys)."""
    require_admin_or_403(request)
    gateway = get_gateway(request)
    out = []
    for u in gateway.config.upstreams:
        up = gateway.upstreams.get(u.name)
        out.append({
            "name": u.name,
            "transport": u.transport,
            "url": u.url,
            "command": u.command,
            "args": u.args,
            # env NICHT zurückgeben (Secrets-Leak) — nur die Namen
            "env_keys": list(u.env.keys()) if u.env else [],
            "enabled": u.enabled,
            "expose_direct": u.expose_direct,
            "tool_prefix": u.tool_prefix,
            "reconnect": u.reconnect,
            "reconnect_max_attempts": u.reconnect_max_attempts,
            "reconnect_base_delay": u.reconnect_base_delay,
            "reconnect_slow_delay": u.reconnect_slow_delay,
            "status": up.status if up else ("disabled" if not u.enabled else "not connected"),
            "last_error": up.last_error if up else "",
            "has_token": bool(u.token),
            "git_repo": getattr(u, "git_repo", "") or "",
            # server_info + instructions aus initialize (Beschreibung des Servers)
            "server_info": up.server_info if up else {},
            "instructions": up.instructions if up else "",
            "tools": [
                {
                    "name": t.name,
                    "description": t.description or "",
                    "disabled": t.name in u.disabled_tools,
                    "direct": (t.name not in u.disabled_tools) and u.expose_direct and t.name not in u.search_tools,
                    "state": ("disabled" if t.name in u.disabled_tools
                             else ("search_only" if t.name in u.search_tools else "active")),
                    "schema": _gw().schema_of(t),
                }
                for t in (up.tools if up else [])
            ],
        })
    return out


@router.get("/api/upstreams/{name}/env/{key}")
async def api_get_upstream_env_value(request: Request, name: str, key: str):
    """Einzelnen env-Wert eines Upstreams abrufen (nur Admin).

    Ohne Caching, Abruf wird protokolliert.
    """
    require_admin_or_403(request)
    gateway = get_gateway(request)
    u = next((x for x in gateway.config.upstreams if x.name == name), None)
    if not u:
        raise HTTPException(404, "not found")
    if u.transport != "stdio":
        raise HTTPException(400, "env ist nur für stdio-Upstreams verfügbar")
    if key not in u.env:
        raise HTTPException(404, "env key not found")
    # Abruf protokollieren (kein Wert im Audit-Log — nur dass abgerufen wurde)
    _audit_for(gateway, "upstream_env_get", f"{name}:{key}", None, None)
    return {"key": key, "value": u.env[key]}


@router.get("/api/skills-server/{name}/skills")
async def api_skills_server_skills(request: Request, name: str):
    """Skills vom Skill-Server auslesen (nur Admin).
    Ruft list_skills Tool auf und parst die Skills-Liste."""
    require_admin_or_403(request)
    gateway = get_gateway(request)
    up = gateway.upstreams.get(name)
    if not up or not up.session:
        raise HTTPException(404, {"error": f"Skill-Server '{name}' nicht verbunden."})
    try:
        result = await gateway.call_tool(name, "list_skills", {})
        # Result ist ein CallToolResult mit content
        content = result.content if hasattr(result, 'content') else []
        if not content:
            return {"skills": []}
        # Content ist eine Liste von Text-Objekten
        text = content[0].text if content and hasattr(content[0], 'text') else ""
        # Parse die skills_index aus dem JSON
        try:
            data = json.loads(text)
            skills_index = data.get("skills_index", "")
            # Parse die Liste: - skill-name: description
            skills = []
            for line in skills_index.split("\n"):
                line = line.strip()
                if line.startswith("- "):
                    parts = line[2:].split(":", 1)
                    if len(parts) == 2:
                        skills.append({"name": parts[0].strip(), "description": parts[1].strip()})
            return {"skills": skills}
        except json.JSONDecodeError:
            return {"skills": []}
    except Exception as e:
        raise HTTPException(502, {"error": f"Fehler beim Laden der Skills: {e}"})


@router.post("/api/upstreams")
async def api_add_upstream(request: Request, payload: dict):
    """Neuen Upstream hinzufügen (nur Admin)"""
    if not require_admin(request):
        raise HTTPException(status_code=403, detail="Admin-Zugriff erforderlich")
    gateway = get_gateway(request)
    name = payload.get("name", "").strip()
    transport = payload.get("transport", "streamable_http")
    if not name:
        raise HTTPException(400, "name required")
    # Zeichenvalidierung: nur Buchstaben, Zahlen, Bindestrich, Unterstrich (max 64)
    if not re.match(r"^[A-Za-z0-9_-]{1,64}$", name):
        raise HTTPException(400, "name must be 1-64 chars: letters, numbers, dash, underscore")
    if any(u.name == name for u in gateway.config.upstreams):
        raise HTTPException(409, f"upstream {name} already exists")
    # Validierung: Transport muss zu URL/Command passen
    url = payload.get("url", "")
    command = payload.get("command", "")
    args = payload.get("args", [])
    env = payload.get("env", {})
    token = payload.get("token", "")

    # Transport-spezifische Validierung
    if transport == "streamable_http":
        if not url:
            raise HTTPException(400, "streamable_http transport requires url")
    elif transport == "stdio":
        if not command:
            raise HTTPException(400, "stdio transport requires command")
        # Sicherheitsvalidierung für stdio (Command/Args + Env-Namen)
        try:
            gateway._validate_stdio_command(command, args)
            gateway._validate_stdio_env(env)
        except ValueError as e:
            raise HTTPException(400, str(e))
    else:
        raise HTTPException(400, f"unknown transport: {transport}")

    # Upstream erstellen
    u = UpstreamConfig(
        name=name,
        transport=transport,
        url=url,
        command=command,
        args=args,
        env=env,
        token=token,
        reconnect=bool(payload.get("reconnect", True)),
    )
    gateway.config.upstreams.append(u)
    # Neues Upstream automatisch ins Default-Profil aufnehmen (Schritt 7)
    default_mp = next((x for x in gateway.config.mcp_profiles if x.is_default), None)
    if default_mp is not None and u.name not in default_mp.upstreams:
        default_mp.upstreams.append(u.name)
    from config import save; save(gateway.config)

    # Verbindung aufbauen
    await gateway.connect_upstream(u)
    gateway.rebuild_direct_tools()

    _audit_for(gateway, "upstream_create", name, None, {
        "transport": transport, "url": url, "command": command,
        "args": args, "env": env, "token": token,
    })
    return {"ok": True, "name": name, "status": gateway.upstreams[name].status if name in gateway.upstreams else "disconnected"}


@router.put("/api/upstreams/{name}")
async def api_update_upstream(name: str, payload: dict, request: Request):
    if not require_admin(request):
        raise HTTPException(status_code=403, detail="Admin-Zugriff erforderlich")
    gateway = get_gateway(request)
    u = next((x for x in gateway.config.upstreams if x.name == name), None)
    if not u:
        raise HTTPException(404, "not found")

    # Atomare Validierung: alle Felder zuerst prüfen, dann anwenden
    # Kopie der Upstream-Konfiguration für Validierung
    update_data = {}

    # Umbenennen: neuer Name muss frei sein, Validierung wie beim Anlegen.
    new_name = payload.get("new_name")
    if new_name is not None:
        new_name = str(new_name).strip()
        if not new_name:
            raise HTTPException(400, "new_name darf nicht leer sein")
        if not re.match(r"^[A-Za-z0-9_-]{1,64}$", new_name):
            raise HTTPException(400, "name must be 1-64 chars: letters, numbers, dash, underscore")
        if new_name != name and any(x.name == new_name for x in gateway.config.upstreams):
            raise HTTPException(409, f"upstream {new_name} already exists")
        update_data["new_name"] = new_name

    # Guard: transport kann nicht geändert werden (Connection-Logik hängt daran).
    if "transport" in payload and payload["transport"] != u.transport:
        raise HTTPException(403, "transport cannot be changed; delete and re-create the upstream instead")

    # stdio-Felder validieren (command, args, env)
    if u.transport == "stdio":
        if "command" in payload:
            cmd = str(payload["command"]).strip()
            if not cmd:
                raise HTTPException(400, "stdio needs command")
            try:
                gateway._validate_stdio_command(cmd, payload.get("args", u.args))
            except ValueError as e:
                raise HTTPException(400, str(e))
            update_data["command"] = cmd
        if "args" in payload:
            args = payload["args"]
            if not isinstance(args, list):
                raise HTTPException(400, "args must be a list of strings")
            try:
                gateway._validate_stdio_command(update_data.get("command", u.command), args)
            except ValueError as e:
                raise HTTPException(400, str(e))
            update_data["args"] = args
        # env: env_set (Objekt) und env_delete (Liste) unterstützen.
        # Nicht genannte Variablen bleiben erhalten.
        if "env_set" in payload or "env_delete" in payload:
            # Bestehende env als Basis nehmen
            env_result = dict(u.env)

            # env_set: neue/geänderte Variablen
            if "env_set" in payload:
                env_set = payload["env_set"]
                if not isinstance(env_set, dict):
                    raise HTTPException(400, "env_set muss ein Objekt sein")
                try:
                    gateway._validate_stdio_env(env_set)
                except ValueError as e:
                    raise HTTPException(400, str(e))
                env_result.update(env_set)

            # env_delete: zu löschende Variablen
            if "env_delete" in payload:
                env_delete = payload["env_delete"]
                if not isinstance(env_delete, list):
                    raise HTTPException(400, "env_delete muss eine Liste sein")
                for key in env_delete:
                    env_result.pop(key, None)

            # Namensregeln auf das Ergebnis anwenden
            try:
                gateway._validate_stdio_env(env_result)
            except ValueError as e:
                raise HTTPException(400, str(e))
            update_data["env"] = env_result
        elif "env" in payload:
            # Legacy: env als komplettes Objekt (für Abwärtskompatibilität)
            env = payload["env"]
            if not isinstance(env, dict):
                raise HTTPException(400, "env must be an object of key/value pairs")
            try:
                gateway._validate_stdio_env(env)
            except ValueError as e:
                raise HTTPException(400, str(e))
            update_data["env"] = env

    # streamable_http-Felder validieren
    if u.transport == "streamable_http" and "url" in payload:
        update_data["url"] = payload["url"]

    # Boolesche Felder strikt prüfen ("false" als Text mit 400 ablehnen)
    for field in ("enabled", "expose_direct", "reconnect"):
        if field in payload:
            val = payload[field]
            if not isinstance(val, bool):
                raise HTTPException(400, f"{field} muss ein Boolean sein (true/false)")
            update_data[field] = val

    # Numerische Felder validieren
    if "tool_prefix" in payload:
        update_data["tool_prefix"] = payload["tool_prefix"]
    if "reconnect_max_attempts" in payload:
        try:
            val = int(payload["reconnect_max_attempts"])
            if val < 0 or val > 1000:
                raise HTTPException(400, "reconnect_max_attempts must be 0-1000")
            update_data["reconnect_max_attempts"] = val
        except (ValueError, TypeError):
            raise HTTPException(400, "reconnect_max_attempts must be an integer")
    if "reconnect_base_delay" in payload:
        try:
            val = float(payload["reconnect_base_delay"])
            if val < 0.1 or val > 300:
                raise HTTPException(400, "reconnect_base_delay must be 0.1-300")
            update_data["reconnect_base_delay"] = val
        except (ValueError, TypeError):
            raise HTTPException(400, "reconnect_base_delay must be a number")
    if "reconnect_slow_delay" in payload:
        try:
            val = float(payload["reconnect_slow_delay"])
            if val < 5 or val > 3600:
                raise HTTPException(400, "reconnect_slow_delay must be 5-3600")
            update_data["reconnect_slow_delay"] = val
        except (ValueError, TypeError):
            raise HTTPException(400, "reconnect_slow_delay must be a number")
    if "git_repo" in payload:
        update_data["git_repo"] = str(payload["git_repo"] or "").strip()
    if "token" in payload:
        if payload["token"]:
            update_data["token"] = payload["token"]
        elif payload.get("clear_token"):
            update_data["token"] = ""

    # Alle Validierungen erfolgreich — jetzt anwenden
    if "new_name" in update_data and update_data["new_name"] != name:
        old_name = u.name
        u.name = update_data["new_name"]
        gateway._rename_upstream_refs(old_name, u.name)
        # Alten Upstream-Eintrag entfernen
        stale = gateway.upstreams.pop(old_name, None)
        if stale:
            if stale._cancel:
                stale._cancel.set()
            if stale._task:
                try:
                    await asyncio.wait_for(stale._task, timeout=5)
                except asyncio.CancelledError:
                    raise
                except Exception:
                    stale._task.cancel()

    # Alle其他 Felder anwenden (ausser new_name, das bereits behandelt wurde)
    for field, value in update_data.items():
        if field != "new_name":
            setattr(u, field, value)

    from config import save; save(gateway.config)
    await gateway.reconnect_upstream(u.name)
    _audit_for(gateway, "upstream_update", name, None, {k: v for k, v in payload.items() if k != "new_name"})
    return {"ok": True, "name": u.name, "status": gateway.upstreams[u.name].status if u.name in gateway.upstreams else "disconnected"}


@router.delete("/api/upstreams/{name}")
async def api_delete_upstream(name: str, request: Request):
    if not require_admin(request):
        raise HTTPException(status_code=403, detail="Admin-Zugriff erforderlich")
    gateway = get_gateway(request)
    idx = next((i for i, u in enumerate(gateway.config.upstreams) if u.name == name), None)
    if idx is None:
        raise HTTPException(404, "not found")
    gateway.config.upstreams.pop(idx)
    from config import save; save(gateway.config)
    old = gateway.upstreams.pop(name, None)
    if old:
        if old._cancel:
            old._cancel.set()
        if old._task:
            try:
                await asyncio.wait_for(old._task, timeout=5)
            except asyncio.CancelledError:
                raise
            except Exception:
                old._task.cancel()
    # Referenzen des gelöschten Upstreams aus tool_state und Profilen räumen,
    # damit keine toten Einträge übrig bleiben.
    gateway._cleanup_upstream_refs(name)
    gateway.rebuild_direct_tools()
    _audit_for(gateway, "upstream_delete", name, {"name": name}, None)
    return {"ok": True}


@router.post("/api/upstreams/{name}/toggle")
async def api_toggle_upstream(name: str, request: Request):
    if not require_admin(request):
        raise HTTPException(status_code=403, detail="Admin-Zugriff erforderlich")
    gateway = get_gateway(request)
    u = next((u for u in gateway.config.upstreams if u.name == name), None)
    if not u:
        raise HTTPException(404, "not found")
    old_enabled = u.enabled
    u.enabled = not u.enabled
    from config import save; save(gateway.config)
    await gateway.reconnect_upstream(name)
    _audit_for(gateway, "upstream_toggle", name, {"enabled": old_enabled}, {"enabled": u.enabled})
    return {"ok": True, "enabled": u.enabled}


@router.post("/api/upstreams/{name}/reconnect")
async def api_reconnect_upstream(name: str, request: Request):
    if not require_admin(request):
        raise HTTPException(status_code=403, detail="Admin-Zugriff erforderlich")
    gateway = get_gateway(request)
    u = next((u for u in gateway.config.upstreams if u.name == name), None)
    if not u:
        raise HTTPException(404, "not found")
    await gateway.reconnect_upstream(name)
    up = gateway.upstreams.get(name)
    return {"ok": True, "status": up.status if up else "disconnected"}


@router.post("/api/upstreams/{name}/generate-token")
async def api_generate_upstream_token(name: str, request: Request):
    """Neues Bearer-Token für einen Upstream generieren und setzen.
    Das Token wird in der config.json persistiert."""
    if not require_admin(request):
        raise HTTPException(status_code=403, detail="Admin-Zugriff erforderlich")
    gateway = get_gateway(request)
    u = next((u for u in gateway.config.upstreams if u.name == name), None)
    if not u:
        raise HTTPException(404, "not found")
    new_token = secrets.token_urlsafe(32)
    u.token = new_token
    from config import save; save(gateway.config)
    _gw().log.info("generated upstream token for %s", name)
    _audit_for(gateway, "upstream_token_generate", name, None, {"token": new_token})
    return {"ok": True, "token": new_token}


@router.post("/api/tools/{server}/toggle")
async def api_toggle_tool(server: str, payload: dict, request: Request):
    if not require_admin(request):
        raise HTTPException(status_code=403, detail="Admin-Zugriff erforderlich")
    gateway = get_gateway(request)
    tool = payload.get("tool", "")
    u = next((u for u in gateway.config.upstreams if u.name == server), None)
    if not u:
        raise HTTPException(404, "upstream not found")
    # Per-Tool-Zustand: active -> search_only -> disabled -> active
    # (keine Änderung an expose_direct — das ist upstream-weit)
    if tool in u.disabled_tools:
        # disabled -> active
        u.disabled_tools.remove(tool)
    elif tool in u.search_tools:
        # search_only -> disabled
        u.search_tools.remove(tool)
        u.disabled_tools.append(tool)
    else:
        # active -> search_only
        u.search_tools.append(tool)
    gateway.save_tool_state()
    gateway.rebuild_direct_tools()
    _audit_for(gateway, "tool_state_toggle", server, None, {"tool": tool})
    return {"ok": True, "disabled_tools": u.disabled_tools, "search_tools": u.search_tools}


@router.post("/api/tools/{server}/set")
async def api_set_tool_state(server: str, payload: dict, request: Request):
    if not require_admin(request):
        raise HTTPException(status_code=403, detail="Admin-Zugriff erforderlich")
    gateway = get_gateway(request)
    tool = payload.get("tool", "")
    u = next((u for u in gateway.config.upstreams if u.name == server), None)
    if not u:
        raise HTTPException(404, "upstream not found")
    state = payload.get("state", "")
    if state == "active":
        u.disabled_tools = [t for t in u.disabled_tools if t != tool]
        u.search_tools = [t for t in u.search_tools if t != tool]
    elif state == "search":
        u.disabled_tools = [t for t in u.disabled_tools if t != tool]
        if tool not in u.search_tools:
            u.search_tools.append(tool)
    elif state == "disabled":
        u.search_tools = [t for t in u.search_tools if t != tool]
        if tool not in u.disabled_tools:
            u.disabled_tools.append(tool)
    else:
        raise HTTPException(400, "invalid state: must be active, search or disabled")
    gateway.save_tool_state()
    gateway.rebuild_direct_tools()
    _audit_for(gateway, "tool_state_set", server, None, {"tool": tool, "state": state})
    return {"ok": True, "disabled_tools": u.disabled_tools, "search_tools": u.search_tools}