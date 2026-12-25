---
title: Einstellungen
summary: Agent-Einstellungen, Gruppen, Validierung und Speicherung.
keywords: einstellungen, agent, schema, validierung, gruppen, profile
---

## Gruppen und Schema

Die Agent-Einstellungen sind in `agent_settings.py` als Schema definiert —
einzige Quelle der Wahrheit für Defaults, Validierung und UI. Es gibt drei
Gruppen:

- `support` — Support-Assistent.
- `optimizer` — Optimierer.
- `privacy` — Protokollierung und Datenschutz.

Jedes Feld hat einen Typ (`bool`, `int`, `str`, `text`), einen Default, ein
Label und optional Grenzen (`min`, `max`, `max_len`, `options`).

## Wichtige Felder

Support-Gruppe:

- `support_enabled` — Assistent (Chat) aktivieren. Steuert den Chat,
  in dem der Admin Fragen zur Bedienung und zur API stellt.
- `chat_display_mode` — `content` (eigene Seite) oder `side` (rechte
  Spalte). Auf Mobilgeräten immer `content`.
- `support_max_steps`, `support_max_tokens`, `support_timeout`,
  `support_thinking`, `support_system_prompt`.

Optimizer-Gruppe:

- `optimizer_enabled` — Optimierer aktivieren. Der Optimierer läuft im
  Chat und benötigt den aktivierten Assistenten (`support_enabled`); ist
  der Assistent aus, ist der Optimierer-Schalter deaktiviert.
- `optimizer_max_steps`, `optimizer_max_tokens`, `optimizer_thinking`,
  `optimizer_system_prompt`.

Privacy-Gruppe:

- `log_tool_calls` — Tool-Aufrufe protokollieren.
- `anonymize_logs` — Protokolle anonymisieren.
- `log_retention_days` — Aufbewahrungsdauer.

## Modell-Zuordnung

Zusätzlich zu den Formularfeldern gibt es die Modell-Zuordnung
(`primary_profile_id`, `secondary_profile_id`, `fallback_enabled`). Diese
werden nicht als Formularfelder validiert, sondern über eigene Logik
verwaltet.

## Speicherung und Versionierung

Jede Änderung ist eine neue Version in der SQLite-DB (Tabelle
`agent_settings`). Das erlaubt Verlauf und Rollback. `get_settings()` liefert
den aktuellen Stand inkl. API-Key (nur serverintern); `public_settings()`
liefert den Stand ohne Klartext-API-Key (nur `api_key_set`).

## Validierung

`validate(payload, current)` prüft die Werte gegen das Schema und gibt
(einfaches, fehler) zurück. URLs müssen mit `http://` oder `https://`
beginnen; optional kann `ALLOWED_LLM_HOSTS` eine Host-Allowlist setzen.