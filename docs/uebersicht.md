---
title: Uebersicht
summary: Was das MCP-Gateway ist und wie die Bausteine zusammenwirken.
keywords: uebersicht, gateway, aufbau, architektur, komponenten
---

## Was das MCP-Gateway ist

Das MCP-Gateway aggregiert mehrere MCP-Upstream-Server hinter einem einzigen
streamable-HTTP-Endpunkt. Es stellt die Tools aller angebundenen Server unter
einem Bearer-Token bereit und bietet eine Web-UI zum Verwalten der Server,
der Tools und der Profile.

Die Kernidee: Ein MCP-Client verbindet sich nur mit dem Gateway. Das Gateway
kennt die einzelnen Upstream-Server, baut zu jedem eine Verbindung auf und
macht dessen Tools über die Meta-Werkzeuge `search_tools`, `execute_tool`
und `list_servers` sowie über direkt exponierte Tools verfügbar.

## Bausteine

Das System besteht aus mehreren Modulen, die eng zusammenwirken:

- `gateway.py` — der Upstream-Verbindungsmanager. Er hält die Konfiguration,
  baut Verbindungen zu den Upstreams auf, exponiert Tools direkt und
  stellt die Meta-Werkzeuge bereit. Er owns den Audit-Log.
- `webapp.py` — die FastAPI-App mit Web-UI und Management-API: Login und
  Session-Verwaltung, Upstream-, Tool- und Profil-Verwaltung sowie
  Statistik- und Audit-Endpunkte.
- `config.py` — Laden und Speichern der Konfiguration aus `config.json`,
  inklusive der Upstream- und Profil-Definitionen.
- `mcp_server.py` — der MCP-Server: `build_mcp_server`, `on_list_tools`,
  `on_call_tool` sowie die Meta-Werkzeuge.
- `agent_settings.py` — Einstellungen des AI-Agenten (Schema, LLM-Profile,
  Validierung, Verbindungstest).
- `skills_agent.py` — Skill-System, Modi (support/optimizer), interne Tools
  und Tool-Overrides.
- `llm_client.py` — gemeinsamer LLM-Client für Chat und Analyse.

## Ablauf einer Tool-Anfrage

1. Ein MCP-Client sendet eine Anfrage an `/mcp` mit einem Bearer-Token.
2. Das Token wird gegen die Profile geprüft; das Gateway ermittelt das
   zugehörige Profil.
3. Beim `list_tools` werden die direkt exponierten Tools (gefiltert nach
   Profil) und die Meta-Werkzeuge zurückgegeben.
4. Beim `execute_tool` prüft das Gateway, ob das Tool für das Profil
   erlaubt ist, und ruft es beim zuständigen Upstream auf.
5. Jeder Aufruf wird im Audit-Log protokolliert.

## Web-UI und API

Die Web-UI läuft unter `/` und ist über einen Session-Cookie
(`gw_session`) geschützt. Die Management-API unter `/api/...` verlangt eine
gültige Sitzung (Konto `admin`). Der MCP-Endpunkt `/mcp` wird über das
Bearer-Token authentifiziert, nicht über die UI-Session.

## Version

Die Gateway-Version wird in `mcp_server.py` als `GATEWAY_VERSION` geführt.