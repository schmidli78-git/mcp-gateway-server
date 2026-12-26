# First-Run-Setup: Erzwungene Admin-Passwortänderung

## Überblick

Beim ersten Aufruf der Weboberfläche wird automatisch ein Setup-Modus
aktiviert, wenn für den Admin-Benutzer `must_change_password=true`
gesetzt ist (Bootstrap in `gateway.main()`). Der Administrator muss
zuerst sein initiales Passwort ändern, bevor er Zugriff auf die normale
Gateway-Oberfläche erhält.

Nach erfolgreicher Passwortänderung wird der Setup-Modus unmittelbar
beendet. **Ein Serverneustart ist nicht erforderlich und wird nicht
ausgelöst.**

## Ablauf

1. **Bootstrap** (`gateway.main()`): lege `users.json` an, wenn sie
   nicht existiert. Admin bekommt ein zufälliges Einmalpasswort
   (16 Zeichen, einmal ins Log) und `must_change_password=true`.
2. **Login-Maske** (`webapp.py`, `/login`): Der Zustand wird
   serverseitig aus `users.json` ermittelt. Solange
   `must_change_password=true` gilt, wird anstelle der normalen
   Login-Maske die alternative First-Run-Setup-Maske
   (`templates/setup.html` + `static/setup-init.js`) ausgeliefert.
   Die normale Login-Maske wird nicht angezeigt; die normale
   Gateway-Oberfläche ist nicht erreichbar. Der Zustand kommt immer
   vom Backend — kein lokaler Frontend-Wert. Nach einem Neuladen der
   Seite erscheint die richtige Maske; der Zustandswechsel wirkt
   unmittelbar im laufenden Betrieb (kein Serverneustart).
3. **Zugriffssperre** (`webapp.py`, `auth_middleware`): solange das
   Flag gesetzt ist, sind alle `/api/`-Endpunkte außer
   `/api/me`, `PUT /api/users/admin/password`, `/login`, `/logout`,
   `/health` und statische Dateien mit **403** gesperrt. Die Sperre
   greift serverseitig — auch bei direkten HTTP-Aufrufen.
   `/metrics` ist bei gesetztem Flag nur mit `metrics_token`
   erreichbar (bestehendes Härtungsverhalten). WebSocket-Routen
   existieren nicht; `/mcp` nutzt eine eigene Bearer-Token-
   Authentifizierung (unverändertes Verhalten).
4. **Setup-Maske** (`templates/setup.html`, `static/setup-init.js`):
   eigenständige Seite, die die normale Login-Maske vollständig
   ersetzt (kein Overlay). Optisch in das bestehende Gateway-Design
   integriert (`.login-box`-Struktur, Theme-Variablen). Der Titel
   "MCP Gateway" sitzt in einer **blauen Header-Box**
   (`.setup-header`, Hintergrund `var(--primary)`), die auch die
   **Sprachauswahl** (Deutsch, English, Français, Italiano) enthält.
   Die Sprachwahl wird in `localStorage ('lang')` gespeichert —
   dieselbe Quelle wie die Haupt-UI. Klare Erklärung, Eingabefelder
   für neues Passwort und Bestätigung sowie eine **live aktualisierte
   Kriterien-Liste**, die anzeigt, welche Anforderungen das aktuelle
   Passwort erfüllt bzw. bricht:
   - Mindestens 8 Zeichen
   - Gross- und Kleinschreibung
   - Sonderzeichen
   Verständliche Validierungs- und Fehlermeldungen. Kein Schliessen,
   Überspringen oder Wechsel zur normalen Login-Maske möglich.
5. **Passwortänderung** (`PUT /api/users/admin/password`):
   - Serverseitige Validierung (min. 8 Zeichen, Gross- und
     Kleinschreibung, mindestens ein Sonderzeichen,
     `new_password` erforderlich, `confirm_password` muss
     übereinstimmen).
   - PBKDF2-Hashing über `hash_password` (bestehende Funktion,
     `asyncio.to_thread`).
   - `must_change_password` wird erst nach erfolgreichem
     `save_users` entfernt. Bei einem Speicherfehler: 500, Flag
     bleibt `true`, Session bleibt gültig.
   - Alle Sessions des Benutzers werden ungültig gemacht.
6. **Nach erfolgreicher Änderung**: Der Benutzer wird zum Login
   weitergeleitet (`/logout`), meldet sich mit dem neuen Passwort
   an und erhält die normale Oberfläche. `/login` liefert dann die
   normale Login-Maske (Flag ist `false`).

## Sicherheit

- Passwörter erscheinen weder in Logs noch in Fehlermeldungen
  (Audit-Redaction maskiert `password`-Felder; Fehlermeldungen
  enthalten nur den Typnamen bei Speicherfehlern).
- Die Zugriffssperre ist serverseitig (Middleware) — die Setup-Maske
  ist nur die UI-Seite derselben Sperre.
- Keine parallele Passwort- oder Session-Verwaltung: es werden
  ausschließlich die bestehenden Mechanismen
  (`hash_password`, `verify_password`, `sessions.json`,
  `users.json`) genutzt.
- MCP-Endpunkt `/mcp` bleibt von der Sperre unberührt (eigene
  Bearer-Token-Authentifizierung, unverändertes Verhalten).

## Tests

`tests/test_first_run_setup.py` (23 Tests) deckt ab:

- `must_change_password=true`: alternative Setup-Maske wird
  ausgeliefert; `false`: normale Login-Maske.
- Zustandssteuerung vom Backend (Neuladen, Zustandswechsel ohne
  Serverneustart).
- Normale API-Endpunkte sind während des Setup-Modus gesperrt
  (GET/POST/PUT/DELETE, auch direkte Aufrufe).
- Nur die Ausnahmeliste ist erreichbar.
- MCP-Funktionen sind während des Setup-Modus nicht erreichbar.
- WebSocket-Routen existieren nicht (kein Umweg möglich).
- Passwortänderung mit gültigen Daten funktioniert.
- Passwortbestätigung mit abweichendem Wert wird serverseitig
  abgelehnt (400).
- Ungültige Passwörter werden serverseitig abgelehnt (400).
- Bei einem Speicherfehler bleibt `must_change_password=true` (500).
- Passwörter werden nicht in Logs/Antwort ausgegeben.
- Nach erfolgreicher Änderung: Flag `false`, normale Login-Maske,
  Session ungültig, erneute Anmeldung funktioniert, normale
  Oberfläche verfügbar.
- Benutzer ohne Flag sind nicht betroffen.
- Bootstrap- und Login-Verhalten bleiben erhalten.
- `/metrics` bleibt bei gesetztem Flag nur mit Token erreichbar.
- Keine aktive First-Run-Overlay-Implementierung mehr
  (`showSetupOverlay`, `_setupOverlay`, `setup-overlay`-/
  `setup-dialog`-Klassen entfernt).

Bestehende Tests (Härtung, Route-Schutz, Frontend, Chat) bleiben
unverändert und bestehen weiterhin.