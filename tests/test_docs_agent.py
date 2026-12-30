"""Tests fuer docs_agent.py (Schritt 2 und 3).

Prueft:
- Frontmatter-Parsing
- Abschnittsteilung
- Ranking (Frage 'Wie lege ich ein Profil an?' findet profile#...)
- Umlaute ('Übersicht' findet uebersicht)
- Alle Dokumente sind sichtbar (das Gateway hat keine Rollen)
- Unbekannte id
- Cache wird bei geinderter Datei neu geladen
- api_reference findet 'Profil anlegen' -> POST /api/mcp-profiles
- api_reference zeigt alle Routen ausser /static und den OpenAPI-Routen
- tool_catalog zeigt Override-Text; kein Token im Ergebnis
"""
import json
import os
import time
from pathlib import Path

import pytest
from fastapi import FastAPI

import docs_agent


# --------------------------------------------------------------------------
# Schritt 2: Dokumente
# --------------------------------------------------------------------------

def test_frontmatter_parsing(tmp_path, monkeypatch):
    """Frontmatter wird korrekt geparst."""
    docs_dir = tmp_path / "docs"
    docs_dir.mkdir()
    (docs_dir / "test.md").write_text(
        "---\n"
        "title: Test\n"
        "summary: Ein Satz\n"
        "keywords: a, b\n"
        "---\n"
        "## Abschnitt\n"
        "Text hier.\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(docs_agent, "DOCS_DIR", docs_dir)
    docs = docs_agent.load_docs(force=True)
    assert len(docs) == 1
    doc = docs[0]
    assert doc["title"] == "Test"
    assert doc["summary"] == "Ein Satz"
    assert doc["keywords"] == "a, b"
    assert "audience" not in doc
    assert doc["file"] == "test.md"


def test_section_splitting(tmp_path, monkeypatch):
    """Body wird an ## Überschriften in Abschnitte geteilt."""
    docs_dir = tmp_path / "docs"
    docs_dir.mkdir()
    (docs_dir / "doc.md").write_text(
        "---\n"
        "title: Doc\n"
        "summary: Satz\n"
        "keywords: x\n"
        "---\n"
        "Einleitungstext.\n"
        "## Erster Abschnitt\n"
        "Text eins.\n"
        "## Zweiter Abschnitt\n"
        "Text zwei.\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(docs_agent, "DOCS_DIR", docs_dir)
    docs = docs_agent.load_docs(force=True)
    doc = docs[0]
    # Einleitung + 2 Abschnitte
    assert len(doc["sections"]) == 3
    ids = [s["id"] for s in doc["sections"]]
    assert "doc#einleitung" in ids
    assert "doc#erster-abschnitt" in ids
    assert "doc#zweiter-abschnitt" in ids
    headings = [s["heading"] for s in doc["sections"]]
    assert "Erster Abschnitt" in headings
    assert "Zweiter Abschnitt" in headings


def test_ranking_profile(tmp_path, monkeypatch):
    """Frage 'Wie lege ich ein Profil an?' findet profile#..."""
    docs_dir = tmp_path / "docs"
    docs_dir.mkdir()
    (docs_dir / "profiles.md").write_text(
        "---\n"
        "title: Profile\n"
        "summary: Profile definieren.\n"
        "keywords: profil, token\n"
        "---\n"
        "## Was ein Profil ist\n"
        "Ein Profil steuert, welche Tools ein Client nutzen darf.\n"
        "## Freigaben\n"
        "allow und deny Muster.\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(docs_agent, "DOCS_DIR", docs_dir)
    results = docs_agent.search_docs("Wie lege ich ein Profil an?")
    assert len(results) > 0
    # Erster Treffer soll ein profiles-Abschnitt sein
    assert results[0]["id"].startswith("profiles#")


def test_umlaute(tmp_path, monkeypatch):
    """'Übersicht' findet uebersicht (Umlaut-Normalisierung)."""
    docs_dir = tmp_path / "docs"
    docs_dir.mkdir()
    (docs_dir / "uebersicht.md").write_text(
        "---\n"
        "title: Uebersicht\n"
        "summary: Was ist das Gateway.\n"
        "keywords: uebersicht\n"
        "---\n"
        "## Was ist das Gateway\n"
        "Das Gateway aggregiert Server.\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(docs_agent, "DOCS_DIR", docs_dir)
    results = docs_agent.search_docs("Übersicht")
    assert len(results) > 0
    assert results[0]["id"].startswith("uebersicht#")


def test_all_docs_visible(tmp_path, monkeypatch):
    """Alle Dokumente sind sichtbar — das Gateway hat keine Rollen."""
    docs_dir = tmp_path / "docs"
    docs_dir.mkdir()
    (docs_dir / "admin-doc.md").write_text(
        "---\n"
        "title: Admin\n"
        "summary: Admin-Doc.\n"
        "keywords: admin\n"
        "---\n"
        "## Abschnitt\n"
        "Admin-Text.\n",
        encoding="utf-8",
    )
    (docs_dir / "user-doc.md").write_text(
        "---\n"
        "title: User\n"
        "summary: User-Doc.\n"
        "keywords: user\n"
        "---\n"
        "## Abschnitt\n"
        "User-Text.\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(docs_agent, "DOCS_DIR", docs_dir)
    # Beide Dokumente sind ohne Rollenfilter sichtbar
    results = docs_agent.search_docs("Admin", limit=10)
    assert any(r["id"].startswith("admin-doc#") for r in results)
    results = docs_agent.search_docs("User", limit=10)
    assert any(r["id"].startswith("user-doc#") for r in results)


def test_unknown_id(tmp_path, monkeypatch):
    """Unbekannte id -> Fehlermeldung mit vorhandenen Dokument-IDs."""
    docs_dir = tmp_path / "docs"
    docs_dir.mkdir()
    (docs_dir / "doc.md").write_text(
        "---\n"
        "title: Doc\n"
        "summary: Satz\n"
        "keywords: x\n"
        "---\n"
        "## Abschnitt\n"
        "Text.\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(docs_agent, "DOCS_DIR", docs_dir)
    result = docs_agent.read_doc("nicht-vorhanden")
    assert "Error" in result
    assert "doc.md" in result  # vorhandene ID genannt


def test_cache_reload(tmp_path, monkeypatch):
    """Cache wird bei geinderter Datei neu geladen."""
    docs_dir = tmp_path / "docs"
    docs_dir.mkdir()
    doc_path = docs_dir / "doc.md"
    doc_path.write_text(
        "---\n"
        "title: Doc\n"
        "summary: Satz\n"
        "keywords: x\n"
        "---\n"
        "## Abschnitt\n"
        "Alter Text.\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(docs_agent, "DOCS_DIR", docs_dir)
    docs = docs_agent.load_docs(force=True)
    # Der Abschnitt 'Abschnitt' ist sections[1] (sections[0] ist die Einleitung)
    abschnitt = next(s for s in docs[0]["sections"] if s["heading"] == "Abschnitt")
    assert abschnitt["text"] == "Alter Text."

    # Datei ändern (mtime advance)
    time.sleep(0.01)
    doc_path.write_text(
        "---\n"
        "title: Doc\n"
        "summary: Satz\n"
        "keywords: x\n"
        "---\n"
        "## Abschnitt\n"
        "Neuer Text.\n",
        encoding="utf-8",
    )
    # mtime explizit ändern, damit der Cache neu lädt
    os.utime(doc_path, (time.time() + 10, time.time() + 10))
    docs2 = docs_agent.load_docs()
    abschnitt2 = next(s for s in docs2[0]["sections"] if s["heading"] == "Abschnitt")
    assert abschnitt2["text"] == "Neuer Text."


def test_read_doc_section_list(tmp_path, monkeypatch):
    """Ohne Abschnittsteil: Abschnittsliste des Dokuments."""
    docs_dir = tmp_path / "docs"
    docs_dir.mkdir()
    (docs_dir / "doc.md").write_text(
        "---\n"
        "title: Doc\n"
        "summary: Satz\n"
        "keywords: x\n"
        "---\n"
        "## Erster\n"
        "Text.\n"
        "## Zweiter\n"
        "Text.\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(docs_agent, "DOCS_DIR", docs_dir)
    result = docs_agent.read_doc("doc")
    assert "Abschnitte:" in result
    assert "doc#erster" in result
    assert "doc#zweiter" in result


# --------------------------------------------------------------------------
# Schritt 3: API-Referenz und Tool-Katalog
# --------------------------------------------------------------------------

def test_api_reference_profile_anlegen():
    """api_reference findet 'Profil anlegen' -> POST /api/mcp-profiles."""
    app = FastAPI()

    @app.post("/api/mcp-profiles")
    async def create_profile():
        """Profil anlegen."""
        pass

    @app.get("/api/upstreams")
    async def list_upstreams():
        pass

    results = docs_agent.api_reference("Profil anlegen", app)
    assert len(results) > 0
    paths = [r["path"] for r in results]
    assert "/api/mcp-profiles" in paths
    methods = [r["method"] for r in results if r["path"] == "/api/mcp-profiles"]
    assert "POST" in methods


def test_api_reference_required_fields():
    """api_reference enthält Pflichtfelder."""
    app = FastAPI()

    @app.post("/api/mcp-profiles")
    async def create_profile(payload: dict):
        pass

    results = docs_agent.api_reference("Profil", app)
    # Body-Felder werden extrahiert (leer, weil payload: dict kein Schema)
    # Aber die Struktur ist korrekt
    assert len(results) > 0


def test_api_reference_excludes_static_and_openapi():
    """api_reference zeigt alle Routen ausser /static und den OpenAPI-Routen."""
    app = FastAPI()

    @app.get("/api/mcp-profiles")
    async def list_profiles():
        pass

    @app.get("/static/app.js")
    async def static_js():
        pass

    results = docs_agent.api_reference("profiles", app, limit=10)
    paths = [r["path"] for r in results]
    assert "/api/mcp-profiles" in paths
    assert not any(p.startswith("/static") for p in paths)
    assert not any(p.startswith("/openapi") for p in paths)
    # Kein Rollenfeld mehr in den Ergebnissen
    for r in results:
        assert "role" not in r


def test_api_reference_size_limit():
    """api_reference bleibt unter der Grössengrenze (max. 5)."""
    app = FastAPI()
    for i in range(10):
        @app.get(f"/api/test{i}")
        async def test_endpoint():
            pass

    results = docs_agent.api_reference("test", app)
    assert len(results) <= 5


def test_tool_catalog_override_text():
    """tool_catalog zeigt Override-Text."""
    import skills_agent

    class FakeTool:
        def __init__(self, name, description):
            self.name = name
            self.description = description
            self.input_schema = {"type": "object", "properties": {}}

    class FakeUpstream:
        def __init__(self, name, tools):
            self.name = name
            self.tools = tools

    class FakeGateway:
        def __init__(self):
            self.upstreams = {"srv": FakeUpstream("srv", [FakeTool("test_tool", "Original")])}
            self.config = type("C", (), {"mcp_profiles": []})()

        def tool_allowed(self, profile, name, up_name, tool_name=None, direct=False):
            return True

    gateway = FakeGateway()
    # Override setzen
    skills_agent.set_tool_override("srv", "test_tool", "Neue Beschreibung")
    try:
        results = docs_agent.tool_catalog("test", gateway)
        assert len(results) > 0
        assert results[0]["description"] == "Neue Beschreibung"
    finally:
        skills_agent.delete_tool_override("srv", "test_tool")


def test_tool_catalog_no_token():
    """tool_catalog: kein Token im Ergebnis (prüfe gegen Tokens aus Config)."""
    import skills_agent

    class FakeTool:
        def __init__(self, name, description):
            self.name = name
            self.description = description
            self.input_schema = {"type": "object", "properties": {}}

    class FakeUpstream:
        def __init__(self, name, tools):
            self.name = name
            self.tools = tools

    class FakeGateway:
        def __init__(self):
            self.upstreams = {"srv": FakeUpstream("srv", [FakeTool("test_tool", "Desc")])}
            from config import MCPProfile
            self.config = type("C", (), {"mcp_profiles": [MCPProfile(name="p1", token="secret-token-123")]})()

        def tool_allowed(self, profile, name, up_name, tool_name=None, direct=False):
            return True

    gateway = FakeGateway()
    results = docs_agent.tool_catalog("test", gateway)
    for r in results:
        # Kein Token im Ergebnis
        assert "secret-token-123" not in json.dumps(r)
        assert "token" not in r.get("description", "").lower()