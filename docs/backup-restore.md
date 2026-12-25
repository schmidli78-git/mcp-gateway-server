# Backup und Wiederherstellung

## Was gesichert werden muss

Alle zustandsbehafteten Dateien liegen unter `/var/lib/mcp-gateway`
(Produktionsbetrieb) bzw. im Installationsverzeichnis (Entwicklung):

| Datei | Inhalt |
|-------|--------|
| `config.json` | Konfiguration inkl. `mcp_token`, `metrics_token`, Profil- und Upstream-Tokens |
| `users.json` | Benutzerkonten (Passwort-Hashes) |
| `sessions.json` | Aktive Web-UI-Sessions |
| `tool_state.json` | Tool-Deaktivierungen/Such-Tools pro Upstream |
| `agent_settings.db` | SQLite-DB: Agent-Einstellungen, LLM-Profile (inkl. API-Keys), Logs |
| `audit.log` | Security-Audit-Log |
| `gateway.log` | Gateway-Log |
| `skills/` | Skill-Dateien |

Zusätzlich: das `AGENT_SECRET_KEY` aus der Service-Datei — **ohne den
Key sind die in `agent_settings.db` verschlüsselten API-Keys nicht
wiederherzustellen.**

## Backup

```bash
# Beispiel: Snapshot des Laufzeit-Verzeichnisses
sudo tar -czf /root/backups/mcp-gateway-$(date +%Y%m%d-%H%M%S).tar.gz \
  -C /var/lib/mcp-gateway .
```

Das Archiv enthält Secrets — es mit denselben Rechten schützen wie
die Originaldateien (`0600`, root-owned).

## Wiederherstellung

1. Dienst stoppen: `sudo systemctl stop mcp-gateway`
2. Archiv entpacken:
   `sudo tar -xzf <archiv> -C /var/lib/mcp-gateway`
3. Berechtigungen setzen:
   `sudo chown -R mcp-gateway:mcp-gateway /var/lib/mcp-gateway && sudo chmod 600 /var/lib/mcp-gateway/*`
4. Dienst starten: `sudo systemctl start mcp-gateway`

## Hinweis

- `sessions.json` ist flüchtig; ein Verlust meldet Benutzer nur aus.
- Ein Backup von `config.json` ohne `agent_settings.db` (oder umgekehrt)
  ergibt einen inkonsistenten Zustand — immer beide sichern.