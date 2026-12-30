---
title: Profile
summary: Profile definieren, wer welche Tools nutzen darf — Tokens und Freigaben.
keywords: profil, token, freigabe, allow, deny, tool_states, client
---

## Was ein Profil ist

Ein Profil steuert, welche Tools ein MCP-Client über sein Bearer-Token
nutzen darf. Profile liegen in `config.json` unter `profiles`; der Name ist
der Schlüssel im Dict. Jedes Profil hat ein eigenes `token`, mit dem sich
ein Client authentisiert.

Profile werden in der Web-UI über `POST /api/mcp-profiles` angelegt. Der Name
muss 1–64 Zeichen lang sein (`^[A-Za-z0-9_-]{1,64}$`) und darf nicht schon
existieren. Beim Anlegen wird automatisch ein Token generiert
(`secrets.token_urlsafe(24)`) und zurückgegeben.

## Freigaben: allow, deny, deny_all

Ein Profil kann Freigaben über Muster setzen:

- `allow` — Liste von Mustern für erlaubte Tools.
- `deny` — Liste von Mustern für verbotene Tools.
- `deny_all` — wenn gesetzt, ist alles verboten außer explizit erlaubte
  Tools. `deny_all` braucht mindestens ein `allow`-Muster oder
  `tool_states`.

Muster dürfen Buchstaben, Zahlen, `_*:?[].-` enthalten (max. 128 Zeichen).

## Tool-Zustände: tool_states

`tool_states` steuert den Zustand einzelner Tools pro Upstream. Der Schlüssel
ist `upstream:tool`, der Wert einer von `active`, `search` oder `disabled`.
Nur existierende Tools werden übernommen; unbekannte Einträge werden beim
Speichern bereinigt.

## Server-Abschaltung im Profil

`upstreams_disabled` ist eine Liste von Servernamen, die im Profil
abgeschaltet sind. Die Tools dieser Server sind für das Profil nicht
verfügbar.

## Token-Verwaltung

- `POST /api/mcp-profiles/{name}/regenerate-token` erzeugt ein neues Token.
- Tokens werden in der Web-UI nie im Klartext angezeigt, sondern nur
  maskiert (die letzten 4 Zeichen).
- Das Profil-`token` identifiziert den MCP-Client; ohne gültiges Token ist
  kein Zugriff möglich.

## Systemprompt und Skill-Server

Ein Profil kann einen `system_prompt` (max. 8000 Zeichen) für den Chat
mitbringen sowie einen `skill_server` (ein bekannter Upstream-Name), der für
Skill-Tools genutzt wird.