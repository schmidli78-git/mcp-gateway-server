# Umgebungsvariablen

Das Gateway kann Pfade und Secrets über Umgebungsvariablen steuern.
In der Produktion werden sie in der systemd-Service-Datei
(`/etc/systemd/system/mcp-gateway.service`) gesetzt.

| Variable | Beschreibung | Default |
|----------|--------------|---------|
| `MCP_GATEWAY_CONFIG` | Pfad zur `config.json` | `<Installationsverzeichnis>/config.json` |
| `MCP_GATEWAY_USERS` | Pfad zur `users.json` | `<Installationsverzeichnis>/users.json` |
| `MCP_GATEWAY_SESSION` | Pfad zur `sessions.json` | `<Installationsverzeichnis>/sessions.json` |
| `MCP_GATEWAY_TOOL_STATE` | Pfad zur `tool_state.json` | `<Installationsverzeichnis>/tool_state.json` |
| `MCP_GATEWAY_AUDIT` | Pfad zum `audit.log` | `<Installationsverzeichnis>/audit.log` |
| `MCP_GATEWAY_AGENT_DB` | Pfad zur SQLite-DB für Agent-Einstellungen, LLM-Profile und Logs | `<Installationsverzeichnis>/agent_settings.db` |
| `MCP_GATEWAY_SKILLS_DIR` | Pfad zum Skills-Verzeichnis | `<Installationsverzeichnis>/skills` |
| `MCP_GATEWAY_DOCS_DIR` | Pfad zum Dokumentation-Verzeichnis (Agent-Antworten) | `<Installationsverzeichnis>/docs` |
| `AGENT_SECRET_KEY` | Secret (Fernet) zum Verschlüsseln von LLM-API-Keys in der DB. Generieren: `openssl rand -base64 32`. **Ohne Key werden API-Keys im Klartext gespeichert (Warnung im Log).** | *(nicht gesetzt)* |
| `ALLOWED_LLM_HOSTS` | Kommagetrennte Allowlist von Hostnames für LLM-Endpunkte | *(leer)* |
| `PYTHONUNBUFFERED` | Unbuffered Output für systemd-Logs | *(nicht gesetzt, im Service-File auf `1`)* |

## Beispiel (Service-Datei)

```ini
[Service]
Environment=PYTHONUNBUFFERED=1
Environment=MCP_GATEWAY_CONFIG=/var/lib/mcp-gateway/config.json
Environment=MCP_GATEWAY_USERS=/var/lib/mcp-gateway/users.json
Environment=MCP_GATEWAY_SESSION=/var/lib/mcp-gateway/sessions.json
Environment=MCP_GATEWAY_TOOL_STATE=/var/lib/mcp-gateway/tool_state.json
Environment=MCP_GATEWAY_AUDIT=/var/lib/mcp-gateway/audit.log
Environment=MCP_GATEWAY_AGENT_DB=/var/lib/mcp-gateway/agent_settings.db
Environment=MCP_GATEWAY_SKILLS_DIR=/var/lib/mcp-gateway/skills
Environment=AGENT_SECRET_KEY=<output of: openssl rand -base64 32>
```

## Hinweise

- `AGENT_SECRET_KEY` ist ein Secret: niemals in Git, niemals in
  Beispielkonfigurationen. Nur als `Environment=` im Service-File
  (mit eingeschränkten Rechten) oder über einen Secret-Manager setzen.
- Laufzeitpfade in der Produktion zeigen auf `/var/lib/mcp-gateway`
  (Service-User, Dateien `0600`, Verzeichnis `750`).