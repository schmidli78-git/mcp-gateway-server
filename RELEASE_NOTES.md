# Release Notes

## v0.1.5 (2026-12-30)

### Skills Extension SEP-2640 (Phase 2 + 2.1)
- Interner Skill-Server (`internal-skills`): geschützt in allen Profilen,
  nicht löschbar/umbenennbar/deaktivierbar
- SEP-2640 Skills Extension: `skills/list`, `skills/get` und `resources/read`
  für `skill://`-URIs, standardkonform
- Ressourcenmanifeste mit SHA-256-Digest und Dateigröße pro Datei
- Frontmatter als verbatim JSON-Objekt (`uri`, `frontmatter`, `resources`)
- Pagination mit `cursor`/`nextCursor`, atomare Einträge
- Verschachtelte Skills (Nested-Skill-Semantik)
- Sicherheitsprüfungen: Path-Traversal, Symlinks, Dateigrößen-/Verzeichnislimits,
  Profilisolation auf allen Zugriffspfaden
- Error-Code `-32602` (Invalid params) für unbekannte/deaktivierte Skills
- 11 SEP-2640-Integrationstests mit echtem MCP-Transport (Streamable HTTP)
- Konformitätsmatrix: `docs/sep2640-conformance-matrix.md`

### MCP-Profile (Nav-Profile)
- MCP-Profile mit Bearer-Token-Auth für den MCP-Endpunkt
- Profilbezogene Tool- und Skill-Berechtigungen (Allowlist/Denylist)
- Profil-Statistiken mit Diagrammen
- Modell-Auswahl pro Profil-Box (Support-Assistent, Optimierer)

### Skills Phase 2
- Rekursive Skill-Discovery mit Sicherheitsgrenzen
- Skill-Overrides (Description, Param-Overrides)
- Profilbezogene Skill-Berechtigungen (`skill_states`)

### Docker-MCP-Prüfprototyp
- `docker_mcp_prototype.py`: Erkennung und Prüfung der Docker-MCP-Umgebung
  (CLI, Engine, Berechtigungen, Toolkit) ohne Shell-Ausführung

### Tests
- 495 bestanden, 2 übersprungen (Baseline v0.1.4: 439)

## v0.1.4 (2026-12-29)

### Server-Modularisierung (Phase 9)
- Audit-Funktionen in eigenes Modul ausgelagert (`audit.py`): AuditMixin,
  audit_admin, audit_admin_for, aggregate_audit, Audit-Writer und -Rotation
- Benutzer-, Passwort- und Session-Funktionen in eigenes Modul ausgelagert
  (`auth_store.py`): hash_password, verify_password, needs_hash_migration,
  load_users, save_users, Session-State
- Router zu Dependency Injection (get_gateway) migriert: analysis, profiles,
  prompts, settings, stats, upstreams, auth, chat; Gateway-Instanz hängt an
  app.state

### Frontend
- `static/js/agent-llm.js` auf mehrere Module aufgeteilt
- stdio-Whitelist unter System bearbeitbar
- Profilübersicht nach Tool-Auswahl gefiltert
- Kopieren über HTTP möglich (Clipboard-Fallback)

### i18n
- Restliche feste Texte übersetzt (de/en)
- Meta-Tools und Listen übersetzt

### Barrierefreiheit
- Tastaturbedienung, Dialogfokus und Kontraste verbessert
- axe-core-Prüfung in den Tests (5 Themes, alle Seiten)

### CI / Tests
- ESLint-Prüfung gegen undefinierte Referenzen
- Test-Abdeckung für prompts, upstreams, stats und settings (> 75%)
- Env-Editor- und stdio-Whitelist-Tests

### Fixes
- `trust_proxy` nur als Boolean annehmen
- Env-Werte beim Speichern erhalten; Test-Hänger behoben
- Tote Reste entfernt

## v0.1.3 (2026-12-28)

### Server-Modularisierung (Phase 8)
- `webapp.py` in Router-Module aufgeteilt (`routes/`): common, auth, settings,
  upstreams, profiles, agent, analysis, chat, skills, overrides, prompts,
  users, stats, static
- `build_web_app()` neu: nur noch App/Middleware/Router
- Middleware-Registrierung, Session-Reset und origin_ok korrigiert

### Frontend-Modularisierung (C2)
- `static/app.js` auf Einstiegspunkt reduziert; 16 ES-Module unter `static/js/`
  (core, navigation, upstreams, home, add-edit, theme, prompts-resources,
  logs, settings, stats, chat, optimizer, agent-llm, nav-profile-*)
- `/static/js/{name}.js` Handler für Module in `routes/static.py`

### CSS-Modularisierung (C3)
- `static/app.css` in 11 Module unter `static/css/` aufgeteilt
  (base, chat, components, forms, login, markdown, modal, pages,
  responsive, setup, stats)
- Einbindung via `<link>`-Tags statt `@import`

### Tests
- Tests an die Modularisierung angepasst (test_frontend, test_overrides,
  test_static_js_route)

## v0.1.2 (2026-12-27)

### Nav-Profile
- Nav-Profile ersetzen die App-Profile (Profil-Seite entfernt)
- MCP-Token für Nav-Profile
- Verbindungs-URL und Token je Nav-Profil anzeigen und kopieren
- Nav-Profile-Persistenz

### Bereinigung
- Ungenutztes CSS entfernt
- Ungenutzte i18n-Schlüssel entfernt (de/en)
- App-Profile-Verwaltung aus WebUI entfernt

### Tests
- Browser-Test für Nav-Profil-Anlage über die WebUI (Playwright)

## v0.1.1 (2026-12-26)

### Startseite
- Release Notes Box (Markdown-Rendering)
- Spaltenbreite 60/40 (links/rechts)
- Gateway Status Box mit allen Details
- Sequentielle Aktivierung der Schritte
- Nummerierung der Schritte
- Abschlusszeilen (Gateway/Assistent eingerichtet)

### Login
- Fehlermeldung hübsch formatiert (Hintergrund + Rahmen)
- Abstand von den Rändern

### Assistent
- Klammern-Text in Schritten entfernt

### Release Notes
- Neue Box auf der Startseite
- Markdown-Rendering via window.MarkdownRender

## v0.1.0 (2026-12-26)

### Erste Schritte
- Tool-Server konfigurieren (System → Tool-Server)
- Profil anlegen (Profile)

### Assistent einrichten
- LLM-Profil konfigurieren (System → LLM)
- Assistent aktivieren (System → Assistent)
- Optimierer aktivieren (System → Assistent)
- Systemprompt im Profil erfassen (Profile)
- Skill Server konfigurieren (System → Tool-Server)

### Gateway Status
- Server-Status (running/not running)
- Repository-Link
- Version (installiert + aktuell)
- Assistant/Optimizer-Status
- Connected Tool-Servers
- Available Tools
- LLMs connected

### Neu in dieser Version
- First-Run-Setup: Passwortänderungs-Maske, Auto-Login
- Login-Maske mit dunkelblauem Header + Sprachauswahl
- Nav-Profile erst nach erstem Tool-Server
- UI-Anpassungen: Assistent standardmäßig deaktiviert
- Startseite bereinigt
- Tool-Server-Modal ohne Token-Generator
- API-Key-Verschlüsselung
- NavProfile-Persistenz
- Portables Reset-Skript
- MIT-Lizenz, Doku, Erststart-Konfiguration
- Release-Workflow