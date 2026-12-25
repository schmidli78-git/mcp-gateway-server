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
| `agent_settings.db` | SQLite-DB: Agent-Einstellungen, LLM-Profile (inkl. **verschlüsselter** API-Keys), Logs |
| `audit.log` | Security-Audit-Log |
| `gateway.log` | Gateway-Log |
| `skills/` | Skill-Dateien |

Zusätzlich: das `AGENT_SECRET_KEY` aus der Service-Datei — **ohne den
Key sind die in `agent_settings.db` verschlüsselten API-Keys nicht
wiederherzustellen.**

## Warum `AGENT_SECRET_KEY` zwingend mitzusichern ist

LLM-API-Keys in `agent_settings.db` werden mit Fernet (symmetrische
Verschlüsselung) gespeichert — der Schlüssel stammt aus der
Umgebungsvariable `AGENT_SECRET_KEY` (z. B. `openssl rand -base64 32`),
**nicht** aus der Datenbank.

- **Verlorener Schlüssel:** Die verschlüsselten API-Keys sind
  mathematisch nicht mehr entschlüsselbar. Die Datenbank ist zwar
  vorhanden, aber die API-Keys sind nicht mehr nutzbar — Profile ohne
  Key funktionieren weiter, Profile mit Key nicht (bis ein neuer Key
  gesetzt und die Keys neu hinterlegt werden).
- **Geänderter Schlüssel (Rotation ohne Migration):** Alte Werte
  lassen sich mit dem neuen Schlüssel nicht entschlüsseln
  (`SecretKeyError`). Es gibt keinen stillen Klartext-Fallback.

Eine Datenbank **ohne** passenden Schlüssel ist zwar vorhanden, aber
möglicherweise nicht mehr vollständig nutzbar.

## Sicherer Speicherort für den Schlüssel

- Nur als `Environment=AGENT_SECRET_KEY=...` in der Service-Datei
  `/etc/systemd/system/mcp-gateway.service` (Datei mit eingeschränkten
  Rechten, root-owned) oder über einen Secret-Manager.
- **Niemals** in Git, in ZIP-Archiven, in Beispielkonfigurationen oder
  in ungeschützten Backups.
- Beim Backup des Schlüssels: das Backup-Archiv selbst muss denselben
  Schutz haben wie die Originaldateien (`0600`, root-owned).

## Backup

```bash
# Beispiel: Snapshot des Laufzeit-Verzeichnisses
sudo tar -czf /root/backups/mcp-gateway-$(date +%Y%m%d-%H%M%S).tar.gz \
  -C /var/lib/mcp-gateway .

# Den Schlüssel separat sichern (z. B. als Root-Datei 0600):
sudo cp /etc/systemd/system/mcp-gateway.service /root/backups/mcp-gateway-service-$(date +%Y%m%d).bak
```

Das Archiv enthält Secrets — es mit denselben Rechten schützen wie
die Originaldateien (`0600`, root-owned).

## Wiederherstellung mit dem ursprünglichen Schlüssel

1. Dienst stoppen: `sudo systemctl stop mcp-gateway`
2. Archiv entpacken:
   `sudo tar -xzf <archiv> -C /var/lib/mcp-gateway`
3. Sicherstellen, dass die Service-Datei den **ursprünglichen**
   `AGENT_SECRET_KEY` enthält (aus dem gesicherten Backup der
   Service-Datei).
4. Berechtigungen setzen:
   `sudo chown -R mcp-gateway:mcp-gateway /var/lib/mcp-gateway && sudo chmod 600 /var/lib/mcp-gateway/*`
5. Dienst starten: `sudo systemctl start mcp-gateway`

Die verschlüsselten API-Keys sind mit dem ursprünglichen Schlüssel
wieder lesbar.

## Sichere Schlüsselrotation

1. **Neuen** Schlüssel erzeugen: `openssl rand -base64 32`
2. Neuen Schlüssel in der Service-Datei setzen und Dienst neu starten.
3. **Alle** mit dem alten Schlüssel verschlüsselten Werte müssen mit
   dem neuen Schlüssel neu verschlüsselt werden. Es gibt keine
   automatische Re-Encryption: API-Keys in den LLM-Profilen über die
   Web-UI neu speichern (Feld leer lassen = unverändert, neuen Key
   eintragen) oder die Profile neu anlegen.
4. Altbestand mit Klartext-Keys wird beim Start automatisch migriert
   (`migrate_plaintext_api_keys`), sofern ein gültiger Schlüssel
   gesetzt ist.
5. Erst nach erfolgreicher Rotation das Backup des alten Schlüssels
   entfernen.

**Wichtig:** Ohne Rotation aller Werte sind mit dem neuen Schlüssel
verschlüsselte Altwerte nicht lesbar (`SecretKeyError` im Log, Key
bleibt vorerst ungenutzt — keine Datenverluste, aber keine Nutzung).

## Hinweis

- `sessions.json` ist flüchtig; ein Verlust meldet Benutzer nur aus.
- Ein Backup von `config.json` ohne `agent_settings.db` (oder umgekehrt)
  ergibt einen inkonsistenten Zustand — immer beide sichern.
- `AGENT_SECRET_KEY` ohne `agent_settings.db` ist wertlos;
  `agent_settings.db` ohne Schlüssel ist nur eingeschränkt nutzbar.