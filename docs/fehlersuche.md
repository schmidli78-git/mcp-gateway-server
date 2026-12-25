---
title: Fehlersuche
summary: Häufige Fehler und ihre Lösungen.
keywords: fehler, troubleshooting, problem, login, 403, 401, connection, passwort vergessen, admin gesperrt, zurücksetzen, login nicht möglich
---

## Login nicht möglich

- **401 unauthorized bei API-Aufruf:** Die Session ist abgelaufen oder
  ungültig. Neu anmelden über `/login`.
- **Redirect zu /login:** Bei der Web-UI fehlt eine gültige Session.
  Einloggen.
- **403 password change required:** Das Einmalpasswort wurde noch nicht
  geändert. Über `PUT /api/users/{name}/password` ein neues Passwort setzen.
- **Rate-Limit:** Nach 5 fehlgeschlagenen Versuchen in 5 Minuten ist der
  Login für diesen Schlüssel kurz gesperrt.

## Upstream nicht verbunden

- **Status "not connected":** Der Upstream wurde angelegt, aber die
  Verbindung ist nicht aufgebaut. Über
  `POST /api/upstreams/{name}/reconnect` neu verbinden.
- **stdio-Upstream startet nicht:** stdio ist fail-closed. Es muss
  `stdio_allowed_commands` in der Konfiguration setzen und der Pfad muss
  absolut sein. Env-Namen wie `LD_`, `PYTHON` sind verboten.
- **Transport-Wechsel:** Der Transport kann nach dem Anlegen nicht geändert
  werden. Upstream löschen und neu anlegen.

## Tool nicht verfügbar

- **Tool fehlt in list_tools:** Das Tool ist möglicherweise `disabled` oder
  nur als `search`-Tool konfiguriert. Zustand prüfen und ggf. auf `active`
  setzen.
- **Tool für Profil nicht erlaubt:** Das Profil erlaubt das Tool nicht
  (allow/deny/tool_states). Freigabe im Profil anpassen.

## Chat antwortet nicht

- **403 Support-Assistent deaktiviert:** `support_enabled` ist false.
  In den Agent-Einstellungen aktivieren.
- **409 Kein gültiges LLM-Profil:** Ein primäres Modell muss in den
  Agent-Einstellungen gewählt werden.
- **502 LLM nicht erreichbar:** Das LLM-Profil ist nicht erreichbar oder
  der API-Key ist falsch. Verbindungstest über
  `POST /api/agent/llm-profiles/{pid}/test`.

## Konfiguration defekt

Leere oder defekte Laufzeitdateien (config.json, users.json, sessions.json,
tool_state.json) brechen den Start nicht: sie werden als `*.broken`
gesichert und mit Default-Werten weitergestartet.

## Passwort vergessen

Wenn das Passwort für das admin-Konto vergessen wurde:

1. Dienst stoppen
2. `scripts/reset_admin.py` ausführen
3. Dienst starten
4. Einmalpasswort im Log ablesen
5. Passwort sofort über `PUT /api/users/admin/password` ändern