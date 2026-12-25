# Konfiguration

Die Laufzeitkonfiguration liegt in `config.json` (Standardpfad im
Installationsverzeichnis; in der Produktion unter
`/var/lib/mcp-gateway/config.json`, gesteuert via
`MCP_GATEWAY_CONFIG`).

**Das Repository enthält keine fertige `config.json`** — nur die neutrale
Vorlage `examples/config.example.json`. Tokens (`mcp_token`,
`metrics_token`) werden beim ersten Start automatisch generiert und in
der Runtime-`config.json` persistiert. Eine vorhandene `config.json`
wird niemals durch eine Initialisierung überschrieben.

## Beispiel (examples/config.example.json)

```json
{
  "host": "0.0.0.0",
  "port": 8765,
  "trust_proxy": false,
  "trusted_proxies": [],
  "mcp_allowed_networks": [],
  "stdio_allowed_commands": [],
  "stdio_script_dir": "",
  "audit_rate_limit_per_minute": 10,
  "metrics_token": "",
  "keepalive_interval": 30.0,
  "tool_call_timeout": 60.0,
  "profiles": {},
  "nav_profiles": [],
  "upstreams": []
}
```

## Felder

| Feld | Typ | Default | Bedeutung |
|------|-----|---------|-----------|
| `host` | string | `0.0.0.0` | Listen-Adresse |
| `port` | int | `8765` | Listen-Port |
| `mcp_token` | string | *(generiert)* | Bearer-Token für `/mcp`. Leer, Platzhalter (`original-token`, `changeme`) oder < 24 Zeichen → neu generiert |
| `trust_proxy` | bool | `false` | `X-Forwarded-For/-Host` auswerten |
| `trusted_proxies` | list | `[]` | CIDR-Netze, deren XFF/XFH vertraut wird (nur wenn `trust_proxy=true`) |
| `mcp_allowed_networks` | list | `[]` | IP-Allowlist für `/mcp` |
| `stdio_allowed_commands` | list | `[]` | Absolute Pfade zu Executables, die stdio-Upstreams starten dürfen. **Leer = stdio-Upstreams deaktiviert (fail-closed)** |
| `stdio_script_dir` | string | `""` | Optional: erlaubtes Verzeichnis für stdio-Skriptpfade |
| `audit_rate_limit_per_minute` | int | `10` | Security-Audit-Rate-Limit pro Client-IP |
| `metrics_token` | string | *(generiert)* | Bearer-Token für `/metrics` |
| `keepalive_interval` | float | `30.0` | Sekunden zwischen Upstream-Keepalives |
| `tool_call_timeout` | float | `60.0` | Sekunden-Timeout für Tool-Aufrufe |
| `profiles` | object | `{}` | Zugriffskontroll-Profile (siehe unten) |
| `nav_profiles` | list | `[]` | Navigations-/LLM-Profile (siehe unten) |
| `upstreams` | list | `[]` | MCP-Upstreams (siehe unten) |

## Profile (`profiles`)

Jedes Profil steuert den Zugriff auf Tools:

```json
"profiles": {
  "smart-home": {
    "description": "Smart Home Profil",
    "deny_all": false,
    "allow": [],
    "deny": [],
    "token": "<eigenes Profil-Token>",
    "system_prompt": "Du bist der Support-Assistent ...",
    "skill_server": "skills",
    "upstreams_disabled": [],
    "tool_states": {}
  }
}
```

- `deny_all: true` sperrt alle Tools (explizite `allow`-Einträge
  bleiben wirksam).
- `allow`/`deny` matchen Tool-Namen (mit optionalem Upstream-Prefix).
- `token` ist der Bearer-Token für dieses Profil.

## Nav-Profile (`nav_profiles`)

```json
"nav_profiles": [
  {
    "name": "home",
    "upstreams": ["skills", "tvbox"],
    "chat_profile_id": 1,
    "analysis_profile_id": 2
  }
]
```

`chat_profile_id`/`analysis_profile_id` verweisen auf LLM-Profile in
`agent_settings.db` (dort auch API-Keys, verschlüsselbar via
`AGENT_SECRET_KEY`).

## Upstreams (`upstreams`)

```json
"upstreams": [
  {
    "name": "beispiel-http",
    "transport": "streamable_http",
    "enabled": true,
    "expose_direct": true,
    "tool_prefix": "",
    "reconnect": true,
    "reconnect_max_attempts": 5,
    "reconnect_base_delay": 2.0,
    "reconnect_slow_delay": 60.0,
    "url": "http://127.0.0.1:9001/mcp",
    "token": "<optionaler Upstream-Token>"
  },
  {
    "name": "beispiel-stdio",
    "transport": "stdio",
    "enabled": true,
    "command": "/opt/mcp-gateway/.venv/bin/python",
    "args": ["/opt/mcp-gateway/tools/textdaten_server.py"]
  }
]
```

Details: [upstreams.md](upstreams.md).

## Robustheit

Leere oder defekte Laufzeitdateien (`config.json`, `users.json`,
`sessions.json`, `tool_state.json`) brechen den Start nicht: sie werden
als `*.broken` gesichert und mit Default-Werten weitergestartet.

## Secrets

- `mcp_token`, `metrics_token`, Profil-Tokens und Upstream-Tokens
  gehören in die **Runtime-`config.json`**, nie in die Git-Vorlage.
- LLM-API-Keys liegen in `agent_settings.db` (verschlüsselbar via
  `AGENT_SECRET_KEY`), nicht in `config.json`.
- Alle Laufzeitdateien sollten mit `0600` angelegt sein.

Siehe auch [sicherheit.md](sicherheit.md).