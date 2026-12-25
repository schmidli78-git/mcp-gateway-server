---
title: Tools und Overrides
summary: Tool-Verwaltung, Zustände und Beschreibungs-Overrides.
keywords: tools, overrides, beschreibung, parameter, zustand, direkt, search
---

## Tool-Zustände

Jedes Tool eines Upstreams hat einen Zustand:

- `active` — direkt exponiert und über `execute_tool` aufrufbar.
- `search` — nur über `search_tools` auffindbar und via `execute_tool`
  aufrufbar, nicht direkt exponiert.
- `disabled` — nicht verfügbar.

Zustände werden pro Upstream in `config.json` (`disabled_tools`,
`search_tools`) und pro Profil in `tool_states` (`upstream:tool`) gesetzt.
In der Web-UI werden sie über `POST /api/tools/{server}/toggle` und
`POST /api/tools/{server}/set` verwaltet.

## Direkt exponierte Tools

Mit `expose_direct` und `tool_prefix` werden Upstream-Tools unter dem
Gateway-Namen direkt exponiert (mit optionalem Präfix). Diese Tools erscheinen
in `list_tools` und sind ohne Meta-Ebene aufrufbar.

## Meta-Werkzeuge

Das Gateway stellt drei Meta-Werkzeuge bereit:

- `search_tools` — sucht über alle Upstream-Tools nach Name oder Beschreibung.
- `execute_tool` — führt ein Tool beim zuständigen Upstream aus.
- `list_servers` — listet Upstream-Server und deren Status.

## Tool-Overrides

Beschreibungen und Parameter-Beschreibungen von Tools können überschrieben
werden (Overrides). Ein Override wird pro Upstream und Tool gespeichert
(Tabelle `tool_overrides`) und enthält:

- `description` — neue Beschreibung (max. 2000 Zeichen).
- `param_overrides` — Dict aus Parametername zu neuer Beschreibung
  (max. 50 Einträge, Schlüssel max. 100, Wert max. 1000 Zeichen).

Overrides werden beim `list_tools` auf eine Kopie des Tool-Dicts angewendet;
das gecachte Original bleibt unverändert.

## Overrides verwalten

- `GET /api/agent/tool-overrides` — alle Overrides auflisten.
- `POST /api/agent/tool-overrides` — Override setzen.
- `DELETE /api/agent/tool-overrides/{upstream}/{tool_name}` — Override
  entfernen.

Overrides entstehen typischerweise über Vorschläge des Optimierers
(`submit_proposal`), die von einem Menschen freigegeben werden. Jede
Override-Änderung wird im Audit-Log protokolliert (alter und neuer Text).