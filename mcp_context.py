"""Gemeinsamer Context für das aktuelle MCP-Bearer-Token.

Wird von gateway.py (setzt das Token pro Request) und mcp_server.py
(liest es im Handler) importiert. Durch die Auslagerung in ein eigenes
Modul wird verhindert, dass gateway.py als __main__ UND zusätzlich als
Modul 'gateway' importiert wird und dadurch zwei unabhängige
_MCP_TOKEN-ContextVars entstehen.
"""
from contextvars import ContextVar

_MCP_TOKEN: ContextVar[str] = ContextVar("mcp_token", default="")