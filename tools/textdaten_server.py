"""Textdaten MCP Server — liefert Text-/Daten-Tools über stdio.

Wird vom MCP-Gateway als stdio-Upstream gestartet:
    command: <Installationsverzeichnis>/.venv/bin/python
    args:    <Installationsverzeichnis>/tools/textdaten_server.py

Tools:
    text_echo(text)          — Echo + Länge
    text_stats(text)         — Zeichen, Wörter, Zeilen, Buchstaben
    text_reverse(text)       — Text umkehren
    text_split(text, sep)    — Text an Separator teilen
    text_join(items, sep)    — Liste zu Text joining
    data_summarize(numbers)  — min/max/mittel/summe über Zahlenliste
    data_sort(numbers, desc) — Zahlen sortieren
    server_info()            — Server-Info
"""
from mcp.server.mcpserver import MCPServer

server = MCPServer(
    "textdaten-server",
    title="Textdaten-Server",
    description="Text- und Daten-Tools: Echo, Statistik, Umkehren, Teilen, Joinen, Summarisieren, Sortieren.",
    instructions="Liefert Text-/Daten-Tools über stdio.",
    version="1.0",
)


@server.tool()
def text_echo(text: str) -> str:
    """Echo the input text with its length."""
    return f"Echo: {text}\nLänge: {len(text)} Zeichen"


@server.tool()
def text_stats(text: str) -> str:
    """Count characters, words, lines and letters of a text."""
    chars = len(text)
    words = len(text.split())
    lines = text.count("\n") + 1 if text else 0
    letters = sum(c.isalpha() for c in text)
    return (
        f"Zeichen: {chars}\n"
        f"Wörter: {words}\n"
        f"Zeilen: {lines}\n"
        f"Buchstaben: {letters}"
    )


@server.tool()
def text_reverse(text: str) -> str:
    """Reverse a text."""
    return text[::-1]


@server.tool()
def text_split(text: str, sep: str = ",") -> str:
    """Split a text at a separator and return the parts."""
    parts = text.split(sep)
    return f"{len(parts)} Teile: {parts}"


@server.tool()
def text_join(items: list[str], sep: str = ", ") -> str:
    """Join a list of strings into one text."""
    return sep.join(items)


@server.tool()
def data_summarize(numbers: list[float]) -> str:
    """Summarize a list of numbers (min, max, mean, sum)."""
    if not numbers:
        return "Leere Liste — keine Daten"
    return (
        f"Anzahl: {len(numbers)}\n"
        f"Summe: {sum(numbers)}\n"
        f"Minimum: {min(numbers)}\n"
        f"Maximum: {max(numbers)}\n"
        f"Mittel: {sum(numbers) / len(numbers):.2f}"
    )


@server.tool()
def data_sort(numbers: list[float], desc: bool = False) -> str:
    """Sort a list of numbers ascending or descending."""
    ordered = sorted(numbers, reverse=desc)
    return f"Sortiert ({'absteigend' if desc else 'aufsteigend'}): {ordered}"


@server.tool()
def server_info() -> str:
    """Return server information."""
    return "textdaten-server v1.0"


if __name__ == "__main__":
    server.run(transport="stdio")