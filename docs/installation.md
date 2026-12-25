---
title: Installation
summary: Installation, Systemuser, Laufzeitdateien und Dienst.
keywords: installation, setup, systemd, service, venv, requirements
---

## Voraussetzungen

- Python 3.12+
- systemd (für den Dienstbetrieb)

## Installation

Die Module werden nach `/opt/mcp-gateway` kopiert, dann ein venv angelegt
und die Abhängigkeiten installiert:

```bash
sudo mkdir -p /opt/mcp-gateway /var/lib/mcp-gateway
sudo cp -r gateway.py webapp.py config.py mcp_server.py mcp_context.py main.py \
    agent_settings.py skills_agent.py llm_client.py docs_agent.py /opt/mcp-gateway/
sudo cp -r templates static examples skills /opt/mcp-gateway/
sudo cp LICENSE THIRD_PARTY_LICENSES.md README.md /opt/mcp-gateway/
sudo cp requirements.txt /opt/mcp-gateway/

cd /opt/mcp-gateway
sudo python3 -m venv .venv
sudo .venv/bin/pip install -r requirements.txt
```

Die Versionspinning in `requirements.txt` ist exakt
(`fastapi==0.168.0`, `uvicorn==0.56.0`, `httpx==0.28.1`, `mcp==2.3.0`,
`cryptography==50.0.2`).

## Systemuser

```bash
sudo useradd --system --home /var/lib/mcp-gateway mcp-gateway
sudo chown -R mcp-gateway:mcp-gateway /var/lib/mcp-gateway
sudo chmod 750 /var/lib/mcp-gateway
```

Der Code unter `/opt/mcp-gateway` bleibt root-owned; der Service-User braucht
keine Schreibrechte auf den Code.

## Laufzeitdateien

`config.json`, `users.json`, `sessions.json`, `tool_state.json`,
`agent_settings.db` und `audit.log` liegen unter `/var/lib/mcp-gateway` und
müssen mit 0600 angelegt sein.

## Umgebungsvariablen

In der Service-Datei gesetzt:

- `MCP_GATEWAY_AGENT_DB` — Pfad zur SQLite-DB.
- `MCP_GATEWAY_SKILLS_DIR` — Pfad zum Skills-Verzeichnis.
- `AGENT_SECRET_KEY` — Secret für Verschlüsselung von API-Keys.

## Dienst einrichten

```bash
sudo cp mcp-gateway.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now mcp-gateway
```

Der Dienst läuft als `User=mcp-gateway`, mit `NoNewPrivileges=true`,
`ProtectSystem=strict`, `ProtectHome=true`, `PrivateTmp=true` und
`ReadWritePaths=/var/lib/mcp-gateway`.

## Zugriff

- Web-UI: `http://<host>:8765/` — Login mit `admin` und dem Einmalpasswort
  aus dem Log. Sofort das Passwort ändern.
- MCP-Endpunkt: `http://<host>:8765/mcp` — Bearer-Token aus `config.json`.
- `/metrics`: Prometheus-Export; Zugriff nur mit `metrics_token` oder einer
  Admin-UI-Session.