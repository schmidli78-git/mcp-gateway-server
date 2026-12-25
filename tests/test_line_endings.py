"""Zeilenenden-Check: static/*.js, static/*.css und templates/*.html
enthalten kein \\r (LF-Vereinheitlichung, Aufgabe 3).

Run: cd ~/mcp-gateway && .venv/bin/pytest tests/test_line_endings.py -v
"""

from pathlib import Path

BASE_DIR = Path(__file__).parent.parent


def _target_files():
    files = []
    files.extend(sorted((BASE_DIR / "static").glob("*.js")))
    files.extend(sorted((BASE_DIR / "static").glob("*.css")))
    files.extend(sorted((BASE_DIR / "templates").glob("*.html")))
    return files


def test_no_carriage_return_in_static_and_templates():
    """Keine Datei in static/*.js, static/*.css, templates/*.html darf \\r enthalten."""
    offenders = []
    for path in _target_files():
        data = path.read_bytes()
        if b"\r" in data:
            offenders.append(str(path.relative_to(BASE_DIR)))
    assert not offenders, (
        "CRLF-Zeilenenden gefunden in: " + ", ".join(offenders)
    )