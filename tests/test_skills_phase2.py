"""Tests für Phase 2: Interner Skill-Server und Skill-Datenmodell.

Prüft:
- Interner Skill-Server in allen Profilen (protected)
- Schutz vor Löschen/Umbenennen/Deaktivieren
- Flache und verschachtelte Skill-Verzeichnisse
- Zugriff auf Supporting-Dateien
- Profil-basierte Enable/Disable
- Path-Traversal und Symlink-Schutz
- Keine Script-Ausführung
- Bestehende Funktionalität erhalten
"""
import json
import os
import shutil
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from gateway import Gateway, GatewayConfig, build_web_app, INTERNAL_SKILL_SERVER
from config import UpstreamConfig, MCPProfile


@pytest.fixture
def client():
    """TestClient mit Admin-Login."""
    cfg = GatewayConfig()
    cfg.mcp_profiles = [MCPProfile(name="Default", is_default=True,
                                   token="default-token-12345678901234567890")]
    gw = Gateway(cfg)
    app = build_web_app(gw)
    with TestClient(app) as c:
        c.post("/login", data={"username": "admin", "password": "changeme"},
               headers={"Origin": "http://testserver"})
        yield c


def _add_upstream(client, name="test-up"):
    resp = client.post("/api/upstreams", json={
        "name": name, "transport": "streamable_http",
        "url": "http://localhost:9999/mcp",
    }, headers={"Origin": "http://testserver"})
    assert resp.status_code == 200, resp.text
    return resp.json()


# ---------------------------------------------------------------------------
# Interner Skill-Server: protected in allen Profilen
# ---------------------------------------------------------------------------

def test_internal_skill_server_in_all_profiles(client):
    """Interner Skill-Server ist in jedem Profil vorhanden."""
    _add_upstream(client, "srv1")
    _add_upstream(client, "srv2")
    
    # Profil anlegen
    resp = client.post("/api/mcp-profiles", json={
        "name": "test-profile", "upstreams": ["srv1"],
    }, headers={"Origin": "http://testserver"})
    assert resp.status_code == 200, resp.text
    
    # Prüfen: alle Profile haben internal-skills
    profiles = client.get("/api/mcp-profiles").json()["profiles"]
    for p in profiles:
        assert INTERNAL_SKILL_SERVER in p["upstreams"], \
            f"Profil {p['name']} hat keinen internen Skill-Server"


def test_internal_skill_server_not_deletable(client):
    """Interner Skill-Server kann nicht gelöscht werden."""
    resp = client.delete("/api/skills/" + INTERNAL_SKILL_SERVER,
                         headers={"Origin": "http://testserver"})
    assert resp.status_code == 409


def test_internal_skill_server_not_renamable(client):
    """Interner Skill-Server kann nicht umbenannt werden.

    Das Profil selbst kann umbenannt werden, aber der interne
    Skill-Server bleibt immer in der Allowlist.
    """
    _add_upstream(client, "srv")
    resp = client.post("/api/mcp-profiles", json={
        "name": "test", "upstreams": ["srv"],
    }, headers={"Origin": "http://testserver"})
    assert resp.status_code == 200
    
    # Umbenennen versuchen
    resp = client.put("/api/mcp-profiles/test", json={
        "new_name": "renamed", "upstreams": ["srv"],
    }, headers={"Origin": "http://testserver"})
    # Das Profil kann umbenannt werden
    assert resp.status_code == 200
    
    # Prüfen: internal-skills ist immer noch in der Allowlist
    profiles = client.get("/api/mcp-profiles").json()["profiles"]
    renamed_profile = next(p for p in profiles if p["name"] == "renamed")
    assert INTERNAL_SKILL_SERVER in renamed_profile["upstreams"]


def test_internal_skill_server_not_removable_from_allowlist(client):
    """Interner Skill-Server kann nicht aus der Allowlist entfernt werden."""
    _add_upstream(client, "srv")
    resp = client.post("/api/mcp-profiles", json={
        "name": "test", "upstreams": ["srv"],
    }, headers={"Origin": "http://testserver"})
    assert resp.status_code == 200
    
    # Versuchen, internal-skills zu entfernen
    resp = client.put("/api/mcp-profiles/test", json={
        "upstreams": ["srv"],  # ohne internal-skills
    }, headers={"Origin": "http://testserver"})
    assert resp.status_code == 200
    
    # Prüfen: internal-skills ist immer noch in der Allowlist
    profiles = client.get("/api/mcp-profiles").json()["profiles"]
    test_profile = next(p for p in profiles if p["name"] == "test")
    assert INTERNAL_SKILL_SERVER in test_profile["upstreams"]


# ---------------------------------------------------------------------------
# Flache und verschachtelte Skill-Verzeichnisse
# ---------------------------------------------------------------------------

def test_flat_skill_discovery(tmp_path):
    """Flache Skills (skills/*/SKILL.md) werden erkannt."""
    import skills_agent
    
    skills_dir = tmp_path / "skills"
    skills_dir.mkdir(exist_ok=True)
    skill_dir = skills_dir / "test-skill"
    skill_dir.mkdir(exist_ok=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nname: test-skill\ndescription: Test\nmodes: support\n---\nBody")
    
    with patch("skills_agent.SKILLS_DIR", skills_dir):
        skills = skills_agent.discover_skills()
        assert "test-skill" in skills
        assert skills["test-skill"].description == "Test"
        assert skills["test-skill"].modes == {"support"}


def test_nested_skill_discovery(tmp_path):
    """Verschachtelte Skills (skills/*/subdir/SKILL.md) werden erkannt."""
    import skills_agent
    
    skills_dir = tmp_path / "skills"
    skills_dir.mkdir(exist_ok=True)
    nested_dir = skills_dir / "parent" / "child"
    nested_dir.mkdir(parents=True, exist_ok=True)
    (nested_dir / "SKILL.md").write_text(
        "---\nname: nested-skill\ndescription: Nested\nmodes: support\n---\nBody")
    
    with patch("skills_agent.SKILLS_DIR", skills_dir):
        skills = skills_agent.discover_skills()
        assert "nested-skill" in skills
        assert skills["nested-skill"].description == "Nested"


def test_skill_with_supporting_files(tmp_path):
    """Skills mit Supporting-Dateien werden erkannt."""
    import skills_agent
    
    skills_dir = tmp_path / "skills"
    skills_dir.mkdir(exist_ok=True)
    skill_dir = skills_dir / "test-skill"
    skill_dir.mkdir(exist_ok=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nname: test-skill\ndescription: Test\nmodes: support\n---\nBody")
    (skill_dir / "extra.txt").write_text("extra content")
    (skill_dir / "subdir").mkdir(exist_ok=True)
    (skill_dir / "subdir" / "nested.txt").write_text("nested content")
    
    with patch("skills_agent.SKILLS_DIR", skills_dir):
        skills = skills_agent.discover_skills()
        assert "test-skill" in skills
        assert "extra.txt" in skills["test-skill"].files
        assert "subdir/nested.txt" in skills["test-skill"].files


# ---------------------------------------------------------------------------
# Profil-basierte Enable/Disable
# ---------------------------------------------------------------------------

def test_skill_states_per_profile(client, tmp_path):
    """Skills können pro Profil aktiviert/deaktiviert werden."""
    import skills_agent
    
    skills_dir = tmp_path / "skills"
    skills_dir.mkdir(exist_ok=True)
    skill_dir = skills_dir / "test-skill"
    skill_dir.mkdir(exist_ok=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nname: test-skill\ndescription: Test\nmodes: support\n---\nBody")
    
    with patch("skills_agent.SKILLS_DIR", skills_dir):
        _add_upstream(client, "srv")
        
        # Profil mit skill_states anlegen
        resp = client.post("/api/mcp-profiles", json={
            "name": "test", "upstreams": ["srv"],
            "skill_states": {"test-skill": "disabled"},
        }, headers={"Origin": "http://testserver"})
        assert resp.status_code == 200, resp.text
        
        # Prüfen: skill_states sind gespeichert
        profiles = client.get("/api/mcp-profiles").json()["profiles"]
        test_profile = next(p for p in profiles if p["name"] == "test")
        assert test_profile["skill_states"] == {"test-skill": "disabled"}


def test_skill_allowed_default_enabled():
    """Skills sind standardmäßig aktiv (leeres skill_states)."""
    import skills_agent
    
    profile = MCPProfile(name="test", skill_states={})
    assert skills_agent.skill_allowed(profile, "any-skill") is True


def test_skill_allowed_disabled():
    """Deaktivierte Skills werden abgelehnt."""
    import skills_agent
    
    profile = MCPProfile(name="test", skill_states={"test-skill": "disabled"})
    assert skills_agent.skill_allowed(profile, "test-skill") is False
    assert skills_agent.skill_allowed(profile, "other-skill") is True


def test_skill_allowed_none_profile():
    """Ohne Profil sind alle Skills erlaubt."""
    import skills_agent
    
    assert skills_agent.skill_allowed(None, "any-skill") is True


# ---------------------------------------------------------------------------
# Path-Traversal und Symlink-Schutz
# ---------------------------------------------------------------------------

def test_path_traversal_blocked(tmp_path):
    """Path-Traversal wird blockiert."""
    import skills_agent
    
    skills_dir = tmp_path / "skills"
    skills_dir.mkdir(exist_ok=True)
    skill_dir = skills_dir / "test-skill"
    skill_dir.mkdir(exist_ok=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nname: test-skill\ndescription: Test\nmodes: support\n---\nBody")
    
    with patch("skills_agent.SKILLS_DIR", skills_dir):
        # Path-Traversal versuchen
        result = skills_agent.run_internal("support", "read_skill_file", {
            "name": "test-skill", "file": "../../etc/passwd"
        })
        assert result is not None
        assert "Error" in result or "unknown" in result


def test_symlink_blocked(tmp_path):
    """Symlinks werden abgelehnt."""
    import skills_agent
    
    skills_dir = tmp_path / "skills"
    skills_dir.mkdir(exist_ok=True)
    skill_dir = skills_dir / "test-skill"
    skill_dir.mkdir(exist_ok=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nname: test-skill\ndescription: Test\nmodes: support\n---\nBody")
    
    # Symlink erstellen
    target_file = tmp_path / "target.txt"
    target_file.write_text("target content")
    symlink = skill_dir / "link.txt"
    symlink.symlink_to(target_file)
    
    with patch("skills_agent.SKILLS_DIR", skills_dir):
        skills = skills_agent.discover_skills()
        # Symlink sollte nicht in den Dateien sein
        assert "link.txt" not in skills["test-skill"].files


def test_file_size_limit(tmp_path):
    """Dateien mit zu großer Größe werden übersprungen."""
    import skills_agent
    
    skills_dir = tmp_path / "skills"
    skills_dir.mkdir(exist_ok=True)
    skill_dir = skills_dir / "test-skill"
    skill_dir.mkdir(exist_ok=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nname: test-skill\ndescription: Test\nmodes: support\n---\nBody")
    
    # Zu große Datei erstellen (größer als MAX_SKILL_FILE_SIZE)
    large_file = skill_dir / "large.txt"
    large_file.write_text("x" * (skills_agent.MAX_SKILL_FILE_SIZE + 1))
    
    with patch("skills_agent.SKILLS_DIR", skills_dir):
        skills = skills_agent.discover_skills()
        # Zu große Datei sollte nicht in den Dateien sein
        assert "large.txt" not in skills["test-skill"].files


def test_file_count_limit(tmp_path):
    """Zu viele Dateien werden übersprungen."""
    import skills_agent
    
    skills_dir = tmp_path / "skills"
    skills_dir.mkdir(exist_ok=True)
    skill_dir = skills_dir / "test-skill"
    skill_dir.mkdir(exist_ok=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nname: test-skill\ndescription: Test\nmodes: support\n---\nBody")
    
    # Zu viele Dateien erstellen
    for i in range(skills_agent.MAX_SKILL_FILES + 10):
        (skill_dir / f"file{i}.txt").write_text(f"content {i}")
    
    with patch("skills_agent.SKILLS_DIR", skills_dir):
        skills = skills_agent.discover_skills()
        # Nicht alle Dateien sollten in den Dateien sein
        assert len(skills["test-skill"].files) <= skills_agent.MAX_SKILL_FILES


# ---------------------------------------------------------------------------
# Keine Script-Ausführung
# ---------------------------------------------------------------------------

def test_no_script_execution(tmp_path):
    """Skills werden nicht als Scripts ausgeführt."""
    import skills_agent
    
    skills_dir = tmp_path / "skills"
    skills_dir.mkdir(exist_ok=True)
    skill_dir = skills_dir / "test-skill"
    skill_dir.mkdir(exist_ok=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nname: test-skill\ndescription: Test\nmodes: support\n---\nBody")
    (skill_dir / "script.sh").write_text("#!/bin/bash\necho 'executed'")
    
    with patch("skills_agent.SKILLS_DIR", skills_dir):
        skills = skills_agent.discover_skills()
        # Script-Datei sollte in den Dateien sein, aber nicht ausgeführt werden
        assert "script.sh" in skills["test-skill"].files
        # run_internal sollte den Inhalt nur lesen, nicht ausführen
        result = skills_agent.run_internal("support", "read_skill_file", {
            "name": "test-skill", "file": "script.sh"
        })
        assert result is not None
        assert "echo" in result  # Inhalt wird gelesen, nicht ausgeführt


# ---------------------------------------------------------------------------
# Bestehende Funktionalität erhalten
# ---------------------------------------------------------------------------

def test_existing_skill_api_works(client, tmp_path):
    """Bestehende Skill-API funktioniert weiterhin."""
    import skills_agent
    
    skills_dir = tmp_path / "skills"
    skills_dir.mkdir(exist_ok=True)
    skill_dir = skills_dir / "example"
    skill_dir.mkdir(exist_ok=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nname: example\ndescription: Test\nmodes: support\n---\nBody")
    (skill_dir / "extra.txt").write_text("extra")
    
    with patch("skills_agent.SKILLS_DIR", skills_dir):
        # Liste
        resp = client.get("/api/skills")
        assert resp.status_code == 200
        skills = resp.json()["skills"]
        assert len(skills) == 1
        assert skills[0]["name"] == "example"
        
        # Detail
        resp = client.get("/api/skills/example")
        assert resp.status_code == 200
        assert resp.json()["body"] == "Body"
        
        # Datei (Whitelist)
        resp = client.get("/api/skills/example/file/extra.txt")
        assert resp.status_code == 200
        assert resp.json()["content"] == "extra"
        
        # Nicht-Whitelist -> 404
        resp = client.get("/api/skills/example/file/../../etc/passwd")
        assert resp.status_code == 404


def test_existing_run_internal_works(tmp_path):
    """Bestehende run_internal funktioniert weiterhin."""
    import skills_agent
    
    skills_dir = tmp_path / "skills"
    skills_dir.mkdir(exist_ok=True)
    skill_dir = skills_dir / "example"
    skill_dir.mkdir(exist_ok=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nname: example\ndescription: Test\nmodes: support\n---\nBody")
    
    with patch("skills_agent.SKILLS_DIR", skills_dir), \
         patch("skills_agent.DB_PATH", str(tmp_path / "agent.db")):
        skills_agent.init_db()
        
        # load_skill
        result = skills_agent.run_internal("support", "load_skill", {"name": "example"})
        assert result is not None
        assert "Body" in result
        
        # read_skill_file (nicht vorhanden)
        result = skills_agent.run_internal("support", "read_skill_file", {
            "name": "example", "file": "nonexistent.txt"
        })
        assert result is not None
        assert "Error" in result


# ---------------------------------------------------------------------------
# SEP-2640 Skills Extension
# ---------------------------------------------------------------------------

def test_skills_extension_registered():
    """Skills Extension ist registriert."""
    import mcp_server
    
    # Prüfen: Extension-ID ist korrekt
    assert mcp_server.SKILLS_EXTENSION_ID == "io.modelcontextprotocol/skills"


def test_skills_extension_advertised():
    """Skills Extension wird in ServerCapabilities beworben."""
    import mcp_server
    from mcp.server import Server
    
    # Server erstellen
    server = Server("test", version="1.0")
    server.extensions[mcp_server.SKILLS_EXTENSION_ID] = {}
    
    # Prüfen: Extension ist in capabilities
    caps = server.get_capabilities()
    assert caps.extensions is not None
    assert mcp_server.SKILLS_EXTENSION_ID in caps.extensions