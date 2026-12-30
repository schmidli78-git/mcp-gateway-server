# MCP Gateway — Installation

## Voraussetzungen

- Python 3.12+
- systemd (für den Dienstbetrieb)

## 1. Installation

```bash
sudo mkdir -p /opt/mcp-gateway /var/lib/mcp-gateway
sudo cp -r gateway.py audit.py webapp.py config.py mcp_server.py mcp_context.py main.py agent_settings.py skills_agent.py llm_client.py docs_agent.py routes /opt/mcp-gateway/
sudo cp -r LICENSE THIRD_PARTY_LICENSES.md README.md /opt/mcp-gateway/
sudo cp -r templates static examples docs /opt/mcp-gateway/
sudo cp requirements.txt /opt/mcp-gateway/

# Skills nach /var/lib/mcp-gateway/skills kopieren (ohne vorhandene Dateien zu überschreiben)
sudo mkdir -p /var/lib/mcp-gateway/skills
sudo cp -rn skills/* /var/lib/mcp-gateway/skills/ 2>/dev/null || true
sudo chown -R mcp-gateway:mcp-gateway /var/lib/mcp-gateway/skills
sudo chmod -R 750 /var/lib/mcp-gateway/skills

cd /opt/mcp-gateway
sudo python3 -m venv .venv
sudo .venv/bin/pip install -r requirements.txt
```

Die Versionspinning in `requirements.txt` ist exakt
(`fastapi==0.168.0`, `uvicorn==0.56.0`, `httpx==0.28.1`, `mcp==2.3.0`,
`cryptography==50.0.2`).

## 2. Systemuser anlegen

```bash
sudo useradd --system --home /var/lib/mcp-gateway mcp-gateway
sudo chown -R mcp-gateway:mcp-gateway /var/lib/mcp-gateway
sudo chmod 750 /var/lib/mcp-gateway
```

Der Code unter `/opt/mcp-gateway` bleibt **root-owned** (der Service-User
braucht keine Schreibrechte auf den Code).

## 3. Laufzeitdateien

`config.json`, `users.json`, `sessions.json`, `tool_state.json`,
`agent_settings.db` und `audit.log` liegen unter `/var/lib/mcp-gateway`
und gehören dem Service-User. Sie müssen mit **0600** angelegt sein:

```bash
sudo -u mcp-gateway touch /var/lib/mcp-gateway/{users.json,sessions.json,tool_state.json,audit.log,agent_settings.db}
sudo chmod 600 /var/lib/mcp-gateway/*.json /var/lib/mcp-gateway/*.db /var/lib/mcp-gateway/audit.log
```

### Umgebungsvariablen

Die folgenden Umgebungsvariablen sollten in der Service-Datei
(`/etc/systemd/system/mcp-gateway.service`) gesetzt werden:

| Variable | Beschreibung |
|----------|--------------|
| `MCP_GATEWAY_AGENT_DB` | Pfad zur SQLite-DB für Agent-Einstellungen und Logs (Default: `/var/lib/mcp-gateway/agent_settings.db`) |
| `MCP_GATEWAY_SKILLS_DIR` | Pfad zum Skills-Verzeichnis (Default: `/var/lib/mcp-gateway/skills`) |
| `AGENT_SECRET_KEY` | Secret für Verschlüsselung von API-Keys (generieren mit `openssl rand -base64 32`) |

Beispiel für die Service-Datei:

```ini
[Service]
Environment=MCP_GATEWAY_AGENT_DB=/var/lib/mcp-gateway/agent_settings.db
Environment=MCP_GATEWAY_SKILLS_DIR=/var/lib/mcp-gateway/skills
Environment=AGENT_SECRET_KEY=<output of: openssl rand -base64 32>
```

### Skills-Verzeichnis

Das Skills-Verzeichnis sollte unter `/var/lib/mcp-gateway/skills` liegen:

```bash
sudo mkdir -p /var/lib/mcp-gateway/skills
sudo chown -R mcp-gateway:mcp-gateway /var/lib/mcp-gateway/skills
sudo chmod 750 /var/lib/mcp-gateway/skills
```

`config.json` wird aus der Vorlage angelegt (das Paket enthält keine
fertige `config.json`, nur `examples/config.example.json`):

```bash
sudo cp /opt/mcp-gateway/examples/config.example.json /var/lib/mcp-gateway/config.json
sudo chown mcp-gateway:mcp-gateway /var/lib/mcp-gateway/config.json
sudo chmod 600 /var/lib/mcp-gateway/config.json
```

Leere oder defekte Laufzeitdateien (config.json,
users.json, sessions.json, tool_state.json) brechen den Start nicht: sie
werden als `*.broken` gesichert und mit Default-Werten weitergestartet.

`users.json` wird **nicht** mitgeliefert — beim ersten Start erzeugt der
Bootstrap eine `users.json` mit einem `admin`-Benutzer (`must_change_password=true`).
Die Setup-Maske verlangt beim ersten Aufruf der Web-UI ein neues Passwort
(kein Einmalpasswort aus dem Log).

## 4. Dienst einrichten

```bash
sudo cp mcp-gateway.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now mcp-gateway
```

Der Dienst läuft als `User=mcp-gateway` / `Group=mcp-gateway`,
`WantedBy=multi-user.target`, mit `NoNewPrivileges=true`,
`ProtectSystem=strict`, `ProtectHome=true`, `PrivateTmp=true` und
`ReadWritePaths=/var/lib/mcp-gateway` (nur Laufzeitdateien).

Startpunkt ist `main.py` (ruft `gateway.main()` auf).

## 5. Zugriff

- Web-UI: `http://<host>:8765/` — Beim ersten Aufruf erscheint die
  Setup-Maske, die ein neues Passwort für den `admin`-Benutzer verlangt
  (kein Einmalpasswort aus dem Log). Bis zur Passwortänderung sind alle
  Endpunkte außer `/api/me`, `PUT /api/users/admin/password`, `/logout`,
  `/login`, `/health` und statische Dateien mit
  `403 {"detail":"password change required"}` gesperrt.
- MCP-Endpunkt: `http://<host>:8765/mcp` — Bearer-Token aus einem
  MCP-Profil (`config.json` → `mcp_profiles[].token`). Das gepackte
  Paket enthält **keine** Profil-Tokens; beim ersten Start wird ein
  `Default`-Profil mit zufälligem Token generiert.
- `/metrics`: Prometheus-Export; Zugriff nur mit `metrics_token` (Bearer)
  oder einer **Admin**-UI-Session.

## Konfiguration (`/var/lib/mcp-gateway/config.json`)

Wichtige Felder:

| Feld | Bedeutung |
|------|-----------|
| `host`, `port` | Listen-Adresse (Default `0.0.0.0:8765`) |
| `mcp_profiles` | Liste der MCP-Profile (jedes mit eigenem Token für `/mcp`) |
| `trusted_proxies` | CIDRs, deren `X-Forwarded-For/-Host` vertraut wird (nur wenn `trust_proxy=true`) |
| `mcp_allowed_networks` | IP-Allowlist für `/mcp` |
| `stdio_allowed_commands` | Allowlist absoluter Pfade für stdio-Upstreams (leer = deaktiviert) |
| `audit_rate_limit_per_minute` | Security-Audit-Rate-Limit pro IP |
| `metrics_token` | Bearer-Token für `/metrics` |

Hinweis: `ui_user`/`ui_password` gibt es nicht mehr — der Login läuft
ausschließlich über `users.json` (Bootstrap).