"""Chat-Router: Support-Assistent Chat (C1-Modularisierung von webapp.py).

Aus webapp.py ausgelagert: api_agent_chat().
Shared-State bleibt lazy über das gateway-Modul aufgelöst.
"""
from __future__ import annotations

import secrets
import time

from fastapi import APIRouter, HTTPException, Request
import httpx

import agent_settings
import llm_client
import skills_agent
from routes.common import get_gateway, require_admin_or_403

router = APIRouter()

# FastAPI-App-Referenz, die von build_web_app() gesetzt wird.
# Wird in _tool_runner für skills_agent.run_internal(app=...) benötigt.
_app = None

def set_app(app):
    """FastAPI-App-Referenz setzen (von build_web_app() aufgerufen)."""
    global _app
    _app = app


@router.post("/api/agent/chat")
async def api_agent_chat(request: Request):
    """Chat-Nachricht an das aktuelle (primaere) LLM- Profil senden.

    Der Chat-Client ist nur fuer Admins sichtbar (Flag in den
    Agent-Einstellungen). Die Nachricht wird als User-Nachricht an das
    konfigurierte Modell gesendet; die Antwort wird zurueckgegeben.

    Tool-Schleife: Das Modell kann Skills laden (load_skill, read_skill_file).
    Tool-Aufrufe werden ausgefuehrt und das Ergebnis zurueckgesetzt.

    Chat-Konfiguration: Profil, Skill, Tool koennen gewaehlt werden.
    Wenn Skill und Tool leer sind, werden alle an das LLM uebergeben.
    """
    require_admin_or_403(request)
    gateway = get_gateway(request)
    body = await request.json()
    message = str(body.get("message", "")).strip()
    if not message:
        raise HTTPException(422, {"error": "Nachricht darf nicht leer sein."})
    if len(message) > 8000:
        raise HTTPException(422, {"error": "Nachricht ist zu lang (max. 8000 Zeichen)."})

    # Chat-Konfiguration aus Body lesen (optional)
    chat_profile = str(body.get("profile", "")).strip()
    chat_skill = str(body.get("skill", "")).strip()
    chat_tool = str(body.get("tool", "")).strip()
    mcp_profile_name = str(body.get("mcp_profile", "")).strip()

    cfg = agent_settings.get_settings()
    if not cfg.get("support_enabled", False):
        raise HTTPException(403, {"error": "Der Assistent ist deaktiviert."})

    # Modell pro Kontext aufloesen: im Profil-Kontext das
    # chat_profile_id des MCP-Profils, sonst das globale
    # Standard-LLM-Profil (primary_profile_id) als Fallback.
    profile = None
    if mcp_profile_name:
        mp = next((x for x in gateway.config.mcp_profiles if x.name == mcp_profile_name), None)
        if mp and mp.chat_profile_id is not None:
            p = agent_settings.get_profile_internal(mp.chat_profile_id)
            if p and p["enabled"]:
                profile = p
    if profile is None:
        # Modell pro Box: Support-Modell (support_profile_id), sonst
        # globales Standard-Modell (primary_profile_id).
        profile = agent_settings.resolve_model(cfg, mode="support")
    # Fallback: bei Ausfall des primaeren Modells das sekundäre Profil
    # verwenden — mit seinen eigenen Limits (mode_config(profile, ...)).
    fallback_used = False
    if not profile and cfg.get("fallback_enabled"):
        profile = agent_settings.resolve_fallback(cfg)
        fallback_used = bool(profile)
    if not profile:
        raise HTTPException(409, {"error": "Kein gueltiges LLM-Profil konfiguriert. "
                                           "Bitte in den Agent-Einstellungen ein primaeres Modell waehlen."})

    # Systemprompt + Skill-Index + Doku-Index aufbauen.
    # Limits aus dem (ggf. sekundären) Profil; Systemprompt aus den
    # globalen Einstellungen (support_system_prompt).
    mode_cfg = agent_settings.mode_config(profile, "support")
    # Phase 2: MCP-Profil für Skill-Permission-Filterung ermitteln
    _mp_for_skills = None
    if mcp_profile_name:
        _mp_for_skills = next((x for x in gateway.config.mcp_profiles if x.name == mcp_profile_name), None)
    system_prompt = cfg.get("support_system_prompt") or skills_agent.system_prompt("support", profile=_mp_for_skills)

    # Wenn Profil gewaehlt: Systemprompt aus Profil verwenden.
    # MCPProfile (mcp_profile) haben Vorrang vor App-Profilen (chat_profile).
    _mp = None
    if mcp_profile_name:
        _mp = next((x for x in gateway.config.mcp_profiles if x.name == mcp_profile_name), None)
    if _mp and getattr(_mp, "system_prompt", ""):
        system_prompt = _mp.system_prompt
    elif chat_profile:
        p = next((x for x in gateway.config.mcp_profiles if x.name == chat_profile), None)
        if p and p.system_prompt:
            system_prompt = p.system_prompt

    # Nachrichten: Systemprompt + User-Nachricht
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": message},
    ]

    # Tool-Definitionen: wenn Skill/Tool gewaehlt, nur diese; sonst alle.
    # Overrides einmal laden und auf die Tool-Dicts anwenden (Kopien).
    try:
        _chat_overrides = skills_agent.load_all_overrides()
    except Exception:
        _chat_overrides = {}

    def _chat_tool_dict(t) -> dict:
        tool_dict = {"type": "function", "function": {
            "name": t.name, "description": t.description, "parameters": t.input_schema}}
        ov = _chat_overrides.get(t.name)
        if ov:
            tool_dict = skills_agent.apply_override(tool_dict, ov)
        return tool_dict

    tools = []
    if chat_skill or chat_tool:
        # Nur das gewaehlte Tool oder Skill
        if chat_skill:
            # Skill-Tool vom Skill-Server des Profils.
            # MCPProfile (mcp_profile) hat Vorrang vor App-Profil (chat_profile).
            skill_server_name = ""
            if _mp and getattr(_mp, "skill_server", ""):
                skill_server_name = _mp.skill_server
            elif chat_profile:
                p = next((x for x in gateway.config.mcp_profiles if x.name == chat_profile), None)
                if p:
                    skill_server_name = p.skill_server or ""
            if skill_server_name:
                up = gateway.upstreams.get(skill_server_name)
                if up:
                    for t in up.tools:
                        if t.name == chat_skill:
                            tools.append(_chat_tool_dict(t))
                            break
        if chat_tool:
            # Tool aus dem Profil. MCPProfile (Allowlist) hat
            # Vorrang vor App-Profil (chat_profile).
            if _mp:
                allowed = set(_mp.upstreams or [])
                for up_name, up in gateway.upstreams.items():
                    if up_name not in allowed:
                        continue
                    for t in up.tools:
                        if t.name == chat_tool:
                            tools.append(_chat_tool_dict(t))
                            break
            elif chat_profile:
                p = next((x for x in gateway.config.mcp_profiles if x.name == chat_profile), None)
                if p:
                    # Tools des Profils durchsuchen (Allowlist)
                    allowed = set(p.upstreams or [])
                    for up_name, up in gateway.upstreams.items():
                        if up_name not in allowed:
                            continue
                        for t in up.tools:
                            if t.name == chat_tool:
                                tools.append(_chat_tool_dict(t))
                                break
    else:
        # Alle Skills-Tools (lokal)
        tools = skills_agent.tool_defs("support")
        # Alle Tools des Profils (wenn Profil gewaehlt).
        # MCPProfile (Allowlist) hat Vorrang vor App-Profil (chat_profile).
        if _mp:
            allowed = set(_mp.upstreams or [])
            for up_name, up in gateway.upstreams.items():
                if up_name not in allowed:
                    continue
                for t in up.tools:
                    tools.append(_chat_tool_dict(t))
        elif chat_profile:
            p = next((x for x in gateway.config.mcp_profiles if x.name == chat_profile), None)
            if p:
                allowed = set(p.upstreams or [])
                for up_name, up in gateway.upstreams.items():
                    if up_name not in allowed:
                        continue
                    for t in up.tools:
                        tools.append(_chat_tool_dict(t))

    # Sampling-Parameter aus dem Profil
    sampling = agent_settings.sampling(profile)
    headers = agent_settings.llm_headers(profile)
    url = agent_settings.chat_url(profile)
    # Zeitlimit pro Anfrage = profile.request_timeout; das Gesamtzeitlimit
    # (support_total_timeout) begrenzt die gesamte Schleife.
    timeout = float(profile.get("request_timeout") or 600)
    max_steps = mode_cfg.get("max_steps", 10)
    total_timeout = float(mode_cfg.get("total_timeout") or 120)
    conv_id = secrets.token_hex(8)

    async def _tool_runner(name: str, args: dict) -> str:
        """Internes Tool ausfuehren und den Aufruf protokollieren."""
        t0 = time.time()
        error = None
        # app und gateway serverseitig uebergeben (nicht per Prompt)
        # Phase 2: Profil für Skill-Permission-Filterung übergeben
        result = skills_agent.run_internal("support", name, args,
                                           app=_app, gateway=gateway,
                                           profile=_mp_for_skills)
        if result is None:
            result = f"Error: tool '{name}' not found"
            error = "tool not found"
        latency_ms = int((time.time() - t0) * 1000)
        skills_agent.log_tool_call(
            conv_id, name, args, result=result, error=error,
            latency_ms=latency_ms, user_msg=message)
        return result

    try:
        result = await llm_client.run_tool_loop(
            profile,
            messages,
            tools=tools or None,
            max_tokens=mode_cfg["max_tokens"],
            timeout=timeout,
            max_steps=max_steps,
            total_timeout=total_timeout,
            sampling=sampling,
            headers=headers,
            url=url,
            thinking=bool(mode_cfg.get("thinking", False)),
            tool_runner=_tool_runner,
        )
        out = {"ok": True, "reply": result["reply"], "profile": profile.get("name", "")}
        if result.get("truncated"):
            out["truncated"] = result["truncated"]
        if fallback_used:
            out["fallback"] = True
        return out
    except llm_client.ToolLoopTimeout as e:
        raise HTTPException(504, {"error": f"Zeitlimit von {int(e.total_timeout)} s "
                                           f"erreicht nach {e.steps} Schritten."})
    except httpx.HTTPStatusError as e:
        detail = f"HTTP {e.response.status_code}"
        try:
            err_body = e.response.text[:200]
            detail += f": {err_body}"
        except Exception:
            pass
        raise HTTPException(502, {"error": f"LLM-Antwort fehlgeschlagen: {detail}"})
    except Exception as e:
        raise HTTPException(502, {"error": f"LLM nicht erreichbar: {getattr(e, 'reason', e)}"})