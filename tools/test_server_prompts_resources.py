"""Test-MCP-Server — liefert Prompts, Resources und Resource Templates
über stdio, um die Prompts/Resources-Seiten des Gateways zu testen.

Wird vom MCP-Gateway als stdio-Upstream gestartet:
    command: <Installationsverzeichnis>/.venv/bin/python
    args:    <Installationsverzeichnis>/tools/test_server_prompts_resources.py

Bereitgestellt:
    Prompt  greet(name, occasion?)          — Begrüßungs-Vorlage
    Prompt  summarize(text)                 — Text-Zusammenfassung
    Resource demo://readme   (text/markdown)
    Resource demo://config   (application/json)
    Resource demo://data     (text/plain)
    Template demo://user/{id}/profile       — URI-Template mit Variable
"""
from mcp.server.mcpserver import MCPServer

server = MCPServer("test-prompts-resources-server")


@server.prompt(name="greet", description="Begrüßt eine Person")
def greet(name: str, occasion: str = "") -> str:
    if occasion:
        return f"Hallo {name}, alles Gute zum {occasion}!"
    return f"Hallo {name}!"


@server.prompt(name="summarize", description="Erstellt eine Zusammenfassung eines Texts")
def summarize(text: str) -> str:
    words = len(text.split())
    return f"Zusammenfassung ({words} Wörter): {text[:80]}"


@server.resource(uri="demo://readme", name="readme", description="Beispiel-Readme",
                 mime_type="text/markdown")
def readme() -> str:
    return "# Demo\n\nDas ist ein **Markdown**-Test.\n\n- Punkt 1\n- Punkt 2"


@server.resource(uri="demo://config", name="config", description="Beispiel-Konfiguration",
                 mime_type="application/json")
def config() -> str:
    return '{"version": 2, "debug": false, "servers": ["a", "b"]}'


@server.resource(uri="demo://data", name="data", description="Einfacher Text",
                 mime_type="text/plain")
def data() -> str:
    return "Zeile 1\nZeile 2\nZeile 3"


@server.resource(uri="demo://user/{id}/profile", name="user_profile",
                 description="Profil eines Benutzers (Template)",
                 mime_type="application/json")
def user_profile(id: str) -> str:
    return f'{{"id": "{id}", "name": "User {id}", "role": "tester"}}'


if __name__ == "__main__":
    server.run()