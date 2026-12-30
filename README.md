# MCP Gateway Server

Ein Gateway, das mehrere MCP-Server (Upstreams) bündelt und über einen
gemeinsamen **Streamable-HTTP-MCP-Endpunkt** (`/mcp`) sowie eine
**Web-UI** bereitstellt.

## Funktionen

- **Upstreams**: MCP-Server per `streamable_http` oder `stdio` einbinden,
  Tools mit Prefix exponieren, Reconnect-Verhalten konfigurierbar.
- **Profile**: Zugriffskontrolle (`allow`/`deny`/`deny_all`) pro Profil,
  eigene Tokens, optionale Systemprompts.
- **Nav-Profile**: Auswahl der Upstreams plus LLM-Zuordnung für Chat
  (Support-Modus) und Analyse (Optimizer-Modus).
- **Web-UI**: Login (Benutzer `admin`, Passwort beim Erststart festlegen),
  Verwaltung von Upstreams, Profilen, Tools, Sessions und Audit-Logs.
- **Agent-Chat / Optimizer**: LLM-gestützte Assistenz (Profile in der
  SQLite-DB `agent_settings.db`, API-Keys verschlüsselbar via
  `AGENT_SECRET_KEY`).
- **Skills**: Skill-Dateien (`skills/*/SKILL.md`) als Wissensquellen.
- **Metrics**: Prometheus-Export unter `/metrics` (geschützt via
  `metrics_token` oder Admin-Session).
- **Security**: Bearer-Token für `/mcp`, IP-Allowlists, Trusted-Proxy-
  Handling (X-Forwarded-For), Audit-Logging mit Rate-Limit, Fail-closed
  stdio-Allowlist.

## Schnellstart

```bash
# Installation (Details in INSTALL.md)
sudo mkdir -p /opt/mcp-gateway /var/lib/mcp-gateway
# ... siehe INSTALL.md

# Erststart: Tokens und Admin-Benutzer werden automatisch generiert
python main.py
```

Beim ersten Start ohne Konfiguration werden:

- `metrics_token` zufällig generiert und in
  `config.json` persistiert,
- ein `admin`-Benutzer angelegt (`must_change_password=true`). Die
  Setup-Maske verlangt beim ersten Aufruf der Web-UI ein neues Passwort
  (kein Einmalpasswort aus dem Log).

Eine vorhandene `config.json` wird **nie** überschrieben.

## Dokumentation

| Thema | Datei |
|-------|-------|
| Installation | [INSTALL.md](INSTALL.md) |
| Konfiguration | [docs/configuration.md](docs/configuration.md) |
| Umgebungsvariablen | [docs/environment-variables.md](docs/environment-variables.md) |
| Upstreams | [docs/upstreams.md](docs/upstreams.md) |
| Profile | [docs/profiles.md](docs/profiles.md) |
| Sicherheit | [docs/sicherheit.md](docs/sicherheit.md) |
| Agent-Chat | [docs/agent-chat.md](docs/agent-chat.md) |
| Fehlersuche | [docs/fehlersuche.md](docs/fehlersuche.md) |
| Backup & Restore | [docs/backup-restore.md](docs/backup-restore.md) |
| Update | [docs/update.md](docs/update.md) |
| Drittanbieter-Lizenzen | [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) |

## Releases

Release-ZIP-Archive werden durch den GitHub-Actions-Workflow
`.github/workflows/build-release-zip.yml` erzeugt (Auslösung bei Tags
im Muster `v*`). ZIP-Dateien werden nicht ins Repository committet.

## Lizenz

MIT-Lizenz — siehe [LICENSE](LICENSE).

Die mitgelieferte Drittanbieter-Komponente ECharts (Apache-2.0) ist
nicht von der MIT-Lizenz des Projekts erfasst; siehe
[THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).