"""Settings-Router: Gateway-Einstellungen (C1-Modularisierung von webapp.py).

Aus webapp.py ausgelagert: api_settings(), api_settings_update().
Shared-State (Pfade, Logger) bleibt lazy über das gateway-Modul aufgelöst.
"""
from __future__ import annotations

import ipaddress
import os
import re
import secrets

from fastapi import APIRouter, HTTPException, Request

from routes.common import _gw, _audit_for, get_gateway, require_admin, require_admin_or_403

router = APIRouter()


@router.get("/api/settings")
async def api_settings(request: Request):
    """Get gateway settings (kein Klartext-Token!). Admin-only.

    Die Standardpasswort-Warnung basiert auf dem Flag
    must_change_password (kein PBKDF2-Vergleich mehr pro Aufruf —
    das würde den Event-Loop blockieren).
    """
    require_admin_or_403(request)
    gateway = get_gateway(request)
    # Warnung über must_change_password-Flag (kein Passwort-Vergleich)
    users = _gw().load_users()
    default_password_warning = any(
        u.get("must_change_password") for u in users.values()
    )

    return {
        "host": gateway.config.host,
        "port": gateway.config.port,
        "trust_proxy": gateway.config.trust_proxy,
        "trusted_proxies": gateway.config.trusted_proxies,
        "mcp_allowed_networks": gateway.config.mcp_allowed_networks,
        "has_metrics_token": bool(gateway.config.metrics_token),
        "keepalive_interval": gateway.config.keepalive_interval,
        "profile_count": len(gateway.config.mcp_profiles),
        "default_password_warning": default_password_warning,
        # stdio-Whitelist (A5)
        "stdio_allowed_commands": gateway.config.stdio_allowed_commands,
        "stdio_script_dir": gateway.config.stdio_script_dir,
    }


@router.put("/api/settings")
async def api_settings_update(request: Request):
    """Settings aktualisieren (Allowlist, trust_proxy, Token-Rotation).

    Transaktional: erst validieren, dann auf Kopie anwenden, erst bei Erfolg committen.
    ui_user/ui_password sind tote Altlasten — Login läuft über users.json.
    """
    if not require_admin(request):
        raise HTTPException(status_code=403, detail="Admin-Zugriff erforderlich")
    gateway = get_gateway(request)
    body = await request.json()

    # Kopie der Config erstellen (transaktional)
    config_copy = {
        "trust_proxy": gateway.config.trust_proxy,
        "trusted_proxies": list(gateway.config.trusted_proxies),
        "mcp_profiles": [mp.to_dict() for mp in gateway.config.mcp_profiles],
        "mcp_allowed_networks": list(gateway.config.mcp_allowed_networks),
        "keepalive_interval": gateway.config.keepalive_interval,
        "metrics_token": gateway.config.metrics_token,
        # stdio-Whitelist (A5)
        "stdio_allowed_commands": list(gateway.config.stdio_allowed_commands),
        "stdio_script_dir": gateway.config.stdio_script_dir,
    }

    # ui_user/ui_password: ignoriere (tote Altlasten, Login läuft über users.json)

    # trust_proxy (strikt: nur echtes Boolean akzeptieren)
    if "trust_proxy" in body:
        if not isinstance(body["trust_proxy"], bool):
            raise HTTPException(400, "trust_proxy muss true oder false sein")
        config_copy["trust_proxy"] = body["trust_proxy"]

    # Profile: Namen-Änderung (Token bleibt) — auf mcp_profiles
    if "mcp_profile_rename" in body:
        old = str(body["mcp_profile_rename"]["from"]).strip()
        new = str(body["mcp_profile_rename"]["to"]).strip()
        mp_old = next((x for x in gateway.config.mcp_profiles if x.name == old), None)
        if mp_old is None:
            raise HTTPException(404, "profile not found")
        if not re.match(r"^[A-Za-z0-9_-]{1,64}$", new):
            raise HTTPException(400, "name must be 1-64 chars: letters, numbers, dash, underscore")
        if any(x.name == new for x in gateway.config.mcp_profiles):
            raise HTTPException(409, f"profile {new} already exists")
        mp_old.name = new

    # MCP-IP-Allowlist
    if "mcp_allowed_networks" in body:
        validated = []
        for n in body["mcp_allowed_networks"]:
            try:
                ipaddress.ip_network(str(n), strict=False)
                validated.append(str(n))
            except ValueError:
                raise HTTPException(400, f"ungültige CIDR: '{n}'")
        config_copy["mcp_allowed_networks"] = validated

    # trusted_proxies (CIDR-Liste, gleiche Validierung wie die Allowlist)
    if "trusted_proxies" in body:
        validated = []
        for n in body["trusted_proxies"]:
            try:
                ipaddress.ip_network(str(n), strict=False)
                validated.append(str(n))
            except ValueError:
                raise HTTPException(400, f"ungültige CIDR: '{n}'")
        config_copy["trusted_proxies"] = validated

    # Keepalive-Intervall (global, Sekunden)
    if "keepalive_interval" in body:
        try:
            interval = float(body["keepalive_interval"])
        except (TypeError, ValueError):
            raise HTTPException(400, "keepalive_interval muss eine Zahl sein")
        if interval < 5 or interval > 600:
            raise HTTPException(400, "keepalive_interval muss zwischen 5 und 600 Sekunden liegen")
        config_copy["keepalive_interval"] = interval

    # Metrics-Token für Statistik-Server (/metrics)
    if "metrics_token" in body:
        tok = str(body["metrics_token"]).strip()
        if tok and len(tok) < 16:
            raise HTTPException(400, "metrics_token muss mindestens 16 Zeichen haben")
        config_copy["metrics_token"] = tok

    # stdio-Whitelist (A5): Befehle und Script-Dir
    if "stdio_allowed_commands" in body:
        commands = body["stdio_allowed_commands"]
        if not isinstance(commands, list):
            raise HTTPException(400, "stdio_allowed_commands muss eine Liste sein")
        validated = []
        for cmd in commands:
            cmd = str(cmd).strip()
            if not cmd:
                continue
            if not cmd.startswith('/'):
                raise HTTPException(400, f"stdio command muss ein absoluter Pfad sein: '{cmd}'")
            if not os.path.exists(cmd):
                raise HTTPException(400, f"stdio command existiert nicht: '{cmd}'")
            if not os.path.isfile(cmd):
                raise HTTPException(400, f"stdio command ist keine Datei: '{cmd}'")
            if not os.access(cmd, os.X_OK):
                raise HTTPException(400, f"stdio command ist nicht ausführbar: '{cmd}'")
            validated.append(cmd)
        config_copy["stdio_allowed_commands"] = validated

    if "stdio_script_dir" in body:
        script_dir = str(body["stdio_script_dir"]).strip()
        if script_dir:
            if not script_dir.startswith('/'):
                raise HTTPException(400, "stdio_script_dir muss ein absoluter Pfad sein")
            if not os.path.exists(script_dir):
                raise HTTPException(400, f"stdio_script_dir existiert nicht: '{script_dir}'")
            if not os.path.isdir(script_dir):
                raise HTTPException(400, f"stdio_script_dir ist kein Verzeichnis: '{script_dir}'")
            if script_dir == '/':
                raise HTTPException(400, "stdio_script_dir darf nicht '/' sein")
            config_copy["stdio_script_dir"] = script_dir
        else:
            config_copy["stdio_script_dir"] = ""

    # Alle Validierungen erfolgreich — jetzt committen
    old_state = {
        "trust_proxy": gateway.config.trust_proxy,
        "trusted_proxies": list(gateway.config.trusted_proxies),
        "mcp_profiles": [mp.to_dict() for mp in gateway.config.mcp_profiles],
        "mcp_allowed_networks": list(gateway.config.mcp_allowed_networks),
        "keepalive_interval": gateway.config.keepalive_interval,
        "metrics_token": gateway.config.metrics_token,
        "stdio_allowed_commands": list(gateway.config.stdio_allowed_commands),
        "stdio_script_dir": gateway.config.stdio_script_dir,
    }
    new_state = {
        "trust_proxy": config_copy["trust_proxy"],
        "trusted_proxies": list(config_copy["trusted_proxies"]),
        "mcp_profiles": list(config_copy["mcp_profiles"]),
        "mcp_allowed_networks": list(config_copy["mcp_allowed_networks"]),
        "keepalive_interval": config_copy["keepalive_interval"],
        "metrics_token": config_copy["metrics_token"],
        "stdio_allowed_commands": list(config_copy["stdio_allowed_commands"]),
        "stdio_script_dir": config_copy["stdio_script_dir"],
    }
    gateway.config.trust_proxy = config_copy["trust_proxy"]
    gateway.config.trusted_proxies = config_copy["trusted_proxies"]
    # mcp_profiles: nur für Audit-State (mcp_profile_rename wird direkt auf der Config angewendet)
    gateway.config.mcp_allowed_networks = config_copy["mcp_allowed_networks"]
    gateway.config.keepalive_interval = config_copy["keepalive_interval"]
    gateway.config.metrics_token = config_copy["metrics_token"]
    gateway.config.stdio_allowed_commands = config_copy["stdio_allowed_commands"]
    gateway.config.stdio_script_dir = config_copy["stdio_script_dir"]

    # MCPApp sofort aktualisieren (kein Restart nötig)
    gateway._mcp_nets = [ipaddress.ip_network(n, strict=False) for n in config_copy["mcp_allowed_networks"]]
    gateway._trusted_proxy_nets = [ipaddress.ip_network(n, strict=False) for n in config_copy["trusted_proxies"]]

    from config import save; save(gateway.config)
    _audit_for(gateway, "settings_update", "config", old_state, new_state)
    return {"ok": True}