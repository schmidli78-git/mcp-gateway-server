# Nav-Struktur MCP-Gateway — Implementierungsplan

Stand: 2026-12-23. Zielstruktur final abgestimmt. Phase 1+2 sind implementiert und verifiziert.

## Zielstruktur

### Nav-Hauptebene
1. Startseite
2. Assistent — dynamisch, nur wenn `support_enabled` aktiv UND `chat_display_mode === 'content'`; im Modus „side" kein Nav-Eintrag (Chat erscheint als rechte Spalte)
3. Profile — dynamisch aus den Nav-Profilen
4. Statistiken — dynamisch, ein Eintrag pro Nav-Profil (ersetzt die bisherigen Statistik-Subtabs)
5. System
6. Hilfe
7. Abmelden

### Pro Nav-Profil (klappbare Gruppe, wie der bestehende Server-Baum)
- **Übersicht** — startseiten-artig: Meta-Tools + Tool-Liste der gewählten Server, KEIN Audit-Log
- **Server** — Tool-Server für das Profil wählen (Ja/Nein je Upstream)
- **Assistent** — nur sichtbar wenn `support_enabled`; LLM-Modell-Auswahl: Chat-Modell + Analyse-Modell (je ein bestehendes LLM-Profil aus `agent_settings.list_profiles()`)
- **Tools, Prompts, Ressources, Overrides, Logs** — jeweils gefiltert auf die Upstreams des Profils (Logs = nur Logs der gewählten Server)

### System-Subtabs (alphabetisch)
- **Assistent** — Settings: `support_enabled`, `chat_display_mode`, `support_system_prompt`. Hinweis, wenn kein LLM-Profil konfiguriert ist.
- **Anzeige** — Theme, Sprache (unverändert)
- **Logs** — System-Logs (alle Server)
- **LLM** — Verwaltung der LLM-Profile (base_url, model, api_key, enabled)
- **Optimizer** — Settings: `optimizer_enabled`, `optimizer_system_prompt`
- **Sicherheit** — Unterpunkte: Passwort (Admin-Passwort ändern) und Zugriff (MCP-Token, Trust Proxy, IP-Allowlist). Benutzerverwaltung entfällt (nur noch Admin-User).
- **Statistiken** — zwei Boxen: Box 1 „Prometheus" (Metrics-Token), Box 2 „Anzahl Listeneinträge" (table_limit, 1–100)
- **Tool-Server** — Verbindung: URL + Token + Reconnect. KEINE Tool-Einschränkungen (allow/deny aus der UI entfernen).

### Vorbedingungen (nur Hinweise, blockieren nichts)
- Keine Upstreams konfiguriert → Hinweis auf Startseite und Profilseite: „Bitte zuerst einen Tool-Server in System → Tool-Server konfigurieren"
- Kein LLM-Profil konfiguriert → Hinweis auf Startseite und System → Assistent: „Bitte zuerst ein LLM-Profil unter System → LLM konfigurieren"

## Datenmodell (Phase 1 — FERTIG)

`config.py`:
- `NavProfile`-Dataclass: `name`, `upstreams: list[str]`, `chat_profile_id: int|None`, `analysis_profile_id: int|None`
- `GatewayConfig.nav_profiles: list[NavProfile]` (Default: `[]`)
- `load()` liest `nav_profiles` aus config.json, `save()` persistiert
- Bestehende App-Profile (`config.profiles`) bleiben unverändert

## API (Phase 2 — FERTIG)

`webapp.py`, alle `require_admin_or_403`:
- `GET /api/nav-profiles` → `{profiles: [{name, upstreams, chat_profile_id, analysis_profile_id}]}`
- `POST /api/nav-profiles` → 422 wenn keine Upstreams konfiguriert; 409 bei Duplikat
- `PUT /api/nav-profiles/{name}` → ändern
- `DELETE /api/nav-profiles/{name}` → löschen
- Validierung: upstreams nur bekannte Namen; chat/analysis_profile_id nur existierende, enabled LLM-Profile
- Chat-/Analyse-Endpunkte lösen `nav_profile` auf (chat_profile_id/analysis_profile_id, Fallback globales Standard-LLM)

## Frontend (Phase 3+4 — OFFEN)

- `static/app.js`, `templates/web_ui.html`, `static/app.css`
- Nav-Hauptebene wie oben; dynamische Gruppen aus `GET /api/nav-profiles` beim Laden; graceful leerer Zustand bei Fehler
- Profil-Gruppen klappbar (bestehendes Server-Baum-Muster: `renderTree()`, `_expandedServer`, `.tree-node`)
- Profil-Seiten + Subpages nach `activateServerSubpage()`-Muster (`.active`-Klassen, localStorage-Restoration)
- Cache-Bust: `app.js?v=` und `app.css?v=` erhöhen; HTML-Änderungen erfordern Gateway-Neustart

## System-Subtabs + Vorbedingungen (Phase 5+6 — OFFEN)

- Subtabs alphabetisch wie oben; alte Subpage-IDs als Fallback akzeptieren
- Benutzerverwaltung entfernen (Login bleibt); users.json-Verwaltung + /api/users-UI raus
- Tool-Server-UI ohne allow/deny
- Statistiken: 2 Boxen (Prometheus + table_limit)
- Vorbedingungs-Hinweise auf Startseite/Profilseite und System → Assistent

## i18n (Phase 7 — OFFEN)

- Alle 6 Locale-Dateien (de, en, fr, gsw, it, rm) gleichzeitig; neue Schlüssel, ungenutzte entfernen; gültiges JSON

## Tests + Cache-Bust (Phase 8 — OFFEN)

- Bestehende Tests anpassen (test_frontend.py Nav-Labels, test_chat_button.py chat_enabled/Nav)
- Neue Tests: Nav-Profil CRUD, Validierung, Vorbedingungs-Hinweise, System-Subtabs, Statistiken-Boxen
- `pytest tests -q` am Ende: grün (Baseline aktuell: 210 passed, 9 skipped)
