---
title: Upstreams
summary: MCP-Server anbinden — Transport, Konfiguration und Verbindungsaufbau.
keywords: upstream, server, stdio, http, streamable, verbinden, anbinden
---

## Upstreams anlegen

Ein Upstream ist ein angebundener MCP-Server. Er wird in `config.json` unter
`upstreams` als Eintrag mit `name` und `transport` definiert. In der Web-UI
geschieht das über `POST /api/upstreams`.

Der Name muss 1–64 Zeichen lang sein und darf nur Buchstaben, Zahlen,
Bindestrich und Unterstrich enthalten (`^[A-Za-z0-9_-]{1,64}$`). Doppelte
Namen werden abgelehnt (409).

## Transport: streamable_http

Für HTTP-Server wird `transport: "streamable_http"` gesetzt. Das Feld `url`
ist dann Pflicht. Das Gateway verbindet sich per streamable HTTP.

```json
{
  "name": "beispiel",
  "transport": "streamable_http",
  "url": "https://server.example.org/mcp",
  "token": "<bearer-token des upstreams>"
}
```

`token` ist optional und wird als Bearer-Token beim Upstream gesendet.

## Transport: stdio

Für lokale Prozesse wird `transport: "stdio"` gesetzt. Das Feld `command`
ist Pflicht, optional `args` und `env`. Das Gateway startet den Prozess als
Subprozess und spricht ihn über stdio an.

```json
{
  "name": "lokal",
  "transport": "stdio",
  "command": "/usr/bin/python3",
  "args": ["/pfad/zum/server.py"],
  "env": {"KEY": "wert"}
}
```

Wichtig: stdio-Upstreams sind fail-closed. Sie sind nur möglich, wenn
`stdio_allowed_commands` in der Konfiguration absolute Pfade zu
Executables enthält. Eine leere Liste deaktiviert stdio-Upstreams komplett.
Env-Namen wie `LD_`, `DYLD_`, `PYTHON`, `NODE_`, `BASH_`, `ENV` sind
verboten (Schutz vor Injection).

## Verbindungsaufbau und Reconnect

Beim Anlegen wird sofort eine Verbindung aufgebaut
(`connect_upstream`). Ein Upstream kann über `POST /api/upstreams/{name}/reconnect`
neu verbunden werden. Reconnect-Verhalten wird über `reconnect`,
`reconnect_max_attempts`, `reconnect_base_delay` und `reconnect_slow_delay`
gesteuert.

## Tool-Exposition

 pro Upstream lässt sich steuern:

- `expose_direct` — Tools direkt unter dem Gateway-Namen exponieren.
- `tool_prefix` — Präfix für direkt exponierte Tool-Namen.
- `disabled_tools` — Liste von Tools, die nicht exponiert werden.
- `search_tools` — Liste von Tools, die nur über `search_tools`/`execute_tool`
  erreichbar sind (nicht direkt).

Der Transport kann nach dem Anlegen nicht geändert werden; dafür muss der
Upstream gelöscht und neu angelegt werden.