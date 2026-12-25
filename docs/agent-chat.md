---
title: Agent und Chat
summary: Support-Chat, LLM-Profile, Modi und Skills.
keywords: chat, agent, llm, profil, skill, optimizer, support, modi
---

## Chat-Endpunkt

Der Chat-Endpunkt `POST /api/agent/chat` ist nur für das Konto `admin`
und nur wirksam, wenn der Assistent aktiviert ist (`support_enabled` —
Schalter „Assistent (Chat) aktivieren“). Die Nachricht wird an das
konfigurierte (primäre) LLM-Profil gesendet; die Antwort wird
zurückgegeben. Ist der Assistent deaktiviert, antwortet der Endpunkt
mit 403 „Der Assistent ist deaktiviert.“

Der Anzeigemodus (`chat_display_mode`) bestimmt, wo der Chat erscheint:
`content` (eigene Seite) oder `side` (rechte Spalte); auf Mobilgeräten
immer `content`. Der Optimierer (`optimizer_enabled`) läuft im Chat und
benötigt den aktivierten Assistenten — ist der Assistent aus, ist der
Optimierer-Schalter in den Agent-Einstellungen deaktiviert.

Optionale Felder im Body: `message` (Pflicht, max. 8000 Zeichen), `profile`,
`skill`, `tool`. Wenn `skill` und `tool` leer sind, werden alle internen
Skills-Tools und die Tools des Profils übergeben.

## Tool-Schleife

Das Modell kann interne Tools aufrufen (z. B. `load_skill`,
`read_skill_file`). Tool-Aufrufe werden ausgeführt und das Ergebnis
zurückgesetzt. Die Schleife läuft bis `max_steps` Runden (aus den
Agent-Einstellungen, Default 10).

## LLM-Profile

LLM-Profile werden in `agent_settings.py` verwaltet (Tabelle `llm_profiles`).
Jedes Profil hat `base_url`, `model`, optional `api_key` (verschlüsselbar,
wenn `AGENT_SECRET_KEY` gesetzt ist), `request_timeout`, `enabled` und
Sampling-Parameter (`temperature`, `top_p`, `top_k`, `min_p`,
`presence_penalty`).

- `primary_profile_id` — das primäre Modell.
- `secondary_profile_id` — das sekundäre Modell für den Fallback.
- `fallback_enabled` — Fallback auf das sekundäre Modell bei Ausfall.

Verwaltung über `GET/POST/PUT/DELETE /api/agent/llm-profiles` und
`POST /api/agent/llm-profiles/{pid}/test` (Verbindungstest).

## Modi

Das System kennt zwei Modi (`MODES` in `skills_agent.py`):

- `support` — Support-Assistent für Nutzeranfragen. Interne Tools:
  `load_skill`, `read_skill_file`. Kein Denkmodus.
- `optimizer` — analysiert Logs und Konfiguration und erstellt nur
  Vorschläge (`submit_proposal`). Ändert nichts selbst. Mit Denkmodus.

## Skills

Skills sind Markdown-Anleitungen (`SKILL.md` mit Frontmatter) im
Skills-Verzeichnis. Sie werden bei jedem Chat-Start neu entdeckt
(`discover_skills`). `skills_for_mode(mode)` liefert die Skills eines Modus.
Der Systemprompt enthält einen kurzen Skill-Index.

## Systemprompt

Der Systemprompt eines Modus wird aus den Agent-Einstellungen
(`support_system_prompt` bzw. `optimizer_system_prompt`) geladen; die
Skill-Liste wird automatisch angehängt.