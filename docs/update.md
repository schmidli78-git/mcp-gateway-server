# Update

## Produktionsbetrieb (systemd, `/opt/mcp-gateway`)

1. **Backup** des Laufzeit-Verzeichnisses erstellen
   (siehe [backup-restore.md](backup-restore.md)).
2. Dienst stoppen:
   `sudo systemctl stop mcp-gateway`
3. Neue Version entpacken (Release-ZIP aus einem GitHub-Release):
   ```bash
   sudo unzip -o mcp-gateway-server-vX.Y.Z.zip -d /tmp/
   sudo cp -r /tmp/mcp-gateway-server/*.py /opt/mcp-gateway/
   sudo cp -r /tmp/mcp-gateway-server/static /tmp/mcp-gateway-server/templates \
             /tmp/mcp-gateway-server/examples /tmp/mcp-gateway-server/skills \
             /tmp/mcp-gateway-server/docs /opt/mcp-gateway/
   sudo cp /tmp/mcp-gateway-server/requirements.txt /opt/mcp-gateway/
   ```
4. Abhängigkeiten aktualisieren (nur wenn `requirements.txt` sich geändert hat):
   ```bash
   sudo /opt/mcp-gateway/.venv/bin/pip install -r /opt/mcp-gateway/requirements.txt
   ```
5. Dienst starten: `sudo systemctl start mcp-gateway`
6. Prüfen: `systemctl status mcp-gateway` und `journalctl -u mcp-gateway -n 50`.

**Wichtig:** Die Laufzeitdateien unter `/var/lib/mcp-gateway`
(`config.json`, `users.json`, `agent_settings.db` usw.) werden **nicht**
überschrieben — das Update ersetzt nur den Code unter `/opt/mcp-gateway`.

## Entwicklung

Im Entwicklungsverzeichnis wird `git pull` ausgeführt; die lokale
`config.json` ist nicht versioniert und bleibt erhalten.