"""
Tests für Agent-Settings (LLM-Profile, primäres/sekundäres Modell, Fallback)
und Skills-API.

Run: cd ~/mcp-gateway && .venv/bin/pytest tests/test_agent_settings.py -v
"""

import json
import pytest
from pathlib import Path
from unittest.mock import patch

from gateway import Gateway, GatewayConfig, hash_password
from fastapi.testclient import TestClient

import agent_settings
import skills_agent


@pytest.fixture(autouse=True)
def _isolate_agent_paths(tmp_path):
    """Isoliert agent_settings/skills_agent von der echten Projekt-DB."""
    db_file = tmp_path / "agent_settings.db"
    skills_dir = tmp_path / "skills"
    skills_dir.mkdir(exist_ok=True)
    with patch("agent_settings.DB_PATH", str(db_file)), \
         patch("skills_agent.DB_PATH", str(db_file)), \
         patch("skills_agent.SKILLS_DIR", skills_dir):
        yield


@pytest.fixture
def client():
    """TestClient mit Admin-Login (CSRF: Origin-Header nötig)."""
    cfg = GatewayConfig()
    gw = Gateway(cfg)
    app = Gateway.build_web_app(gw) if hasattr(Gateway, "build_web_app") else None
    from gateway import build_web_app
    app = build_web_app(gw)
    with TestClient(app) as c:
        c.post("/login", data={"username": "admin", "password": "changeme"},
               headers={"Origin": "http://testserver"})
        yield c


# ---------------------------------------------------------------------------
# LLM-Profile CRUD
# ---------------------------------------------------------------------------

def test_llm_profile_crud(client):
    # Leer
    resp = client.get("/api/agent/llm-profiles")
    assert resp.status_code == 200
    assert resp.json()["profiles"] == []
    # Anlegen
    resp = client.post("/api/agent/llm-profiles", json={
        "name": "llama", "base_url": "http://llama:8080", "model": "llama-3",
    }, headers={"Origin": "http://testserver"})
    assert resp.status_code == 200
    pid = resp.json()["id"]
    # Liste
    resp = client.get("/api/agent/llm-profiles")
    profiles = resp.json()["profiles"]
    assert len(profiles) == 1
    assert profiles[0]["name"] == "llama"
    assert profiles[0]["api_key_set"] is False
    # Ändern
    resp = client.put(f"/api/agent/llm-profiles/{pid}", json={"model": "llama-4"},
                      headers={"Origin": "http://testserver"})
    assert resp.status_code == 200
    resp = client.get("/api/agent/llm-profiles")
    assert resp.json()["profiles"][0]["model"] == "llama-4"
    # Löschen (nicht im Gebrauch)
    resp = client.delete(f"/api/agent/llm-profiles/{pid}", headers={"Origin": "http://testserver"})
    assert resp.status_code == 200
    assert client.get("/api/agent/llm-profiles").json()["profiles"] == []


def test_llm_profile_validation(client):
    # Ohne Name -> 422
    resp = client.post("/api/agent/llm-profiles", json={
        "base_url": "http://x:8080", "model": "m",
    }, headers={"Origin": "http://testserver"})
    assert resp.status_code == 422
    # Ungültige URL -> 422
    resp = client.post("/api/agent/llm-profiles", json={
        "name": "x", "base_url": "ftp://x", "model": "m",
    }, headers={"Origin": "http://testserver"})
    assert resp.status_code == 422
    # Doppelname -> 422
    client.post("/api/agent/llm-profiles", json={
        "name": "dup", "base_url": "http://x:8080", "model": "m",
    }, headers={"Origin": "http://testserver"})
    resp = client.post("/api/agent/llm-profiles", json={
        "name": "dup", "base_url": "http://y:8080", "model": "m",
    }, headers={"Origin": "http://testserver"})
    assert resp.status_code == 422


def test_llm_profile_delete_in_use(client):
    resp = client.post("/api/agent/llm-profiles", json={
        "name": "p", "base_url": "http://x:8080", "model": "m",
    }, headers={"Origin": "http://testserver"})
    pid = resp.json()["id"]
    # Als primär setzen
    resp = client.put("/api/agent/settings", json={"primary_profile_id": pid},
                      headers={"Origin": "http://testserver"})
    assert resp.status_code == 200
    # Löschen -> 409
    resp = client.delete(f"/api/agent/llm-profiles/{pid}", headers={"Origin": "http://testserver"})
    assert resp.status_code == 409


# ---------------------------------------------------------------------------
# Settings: primäres/sekundäres Modell + Fallback
# ---------------------------------------------------------------------------

def test_agent_settings_model_selection(client):
    resp = client.post("/api/agent/llm-profiles", json={
        "name": "p1", "base_url": "http://x:8080", "model": "m1",
    }, headers={"Origin": "http://testserver"})
    p1 = resp.json()["id"]
    resp = client.post("/api/agent/llm-profiles", json={
        "name": "p2", "base_url": "http://y:8080", "model": "m2",
    }, headers={"Origin": "http://testserver"})
    p2 = resp.json()["id"]
    # Primär + sekundär + Fallback
    resp = client.put("/api/agent/settings", json={
        "primary_profile_id": p1, "secondary_profile_id": p2, "fallback_enabled": True,
    }, headers={"Origin": "http://testserver"})
    assert resp.status_code == 200
    resp = client.get("/api/agent/settings")
    values = resp.json()["values"]
    assert values["primary_profile_id"] == p1
    assert values["secondary_profile_id"] == p2
    assert values["fallback_enabled"] is True
    # Fallback ohne sekundäres Modell -> 422
    resp = client.put("/api/agent/settings", json={
        "secondary_profile_id": None, "fallback_enabled": True,
    }, headers={"Origin": "http://testserver"})
    assert resp.status_code == 422
    # Primär == sekundär -> 422
    resp = client.put("/api/agent/settings", json={
        "primary_profile_id": p1, "secondary_profile_id": p1,
    }, headers={"Origin": "http://testserver"})
    assert resp.status_code == 422


def test_agent_settings_schema(client):
    resp = client.get("/api/agent/settings")
    assert resp.status_code == 200
    schema = resp.json()["schema"]
    assert len(schema) == 3
    group_ids = [g["id"] for g in schema]
    assert group_ids == ["support", "optimizer", "privacy"]


def test_agent_endpoints_admin_only():
    """Ohne Login: 401."""
    cfg = GatewayConfig()
    gw = Gateway(cfg)
    from gateway import build_web_app
    app = build_web_app(gw)
    with TestClient(app) as c:
        assert c.get("/api/agent/settings").status_code == 401
        assert c.get("/api/agent/llm-profiles").status_code == 401
        assert c.get("/api/skills").status_code == 401
        assert c.get("/api/agent/proposals").status_code == 401


# ---------------------------------------------------------------------------
# Skills
# ---------------------------------------------------------------------------

def test_skills_discovery(tmp_path):
    skills_dir = tmp_path / "skills"
    (skills_dir / "example").mkdir(parents=True)
    (skills_dir / "example" / "SKILL.md").write_text(
        "---\nname: example\ndescription: Test\nmodes: support,optimizer\nversion: 1\n---\nBody")
    with patch("skills_agent.SKILLS_DIR", skills_dir):
        skills = skills_agent.discover_skills()
        assert "example" in skills
        assert skills["example"].description == "Test"
        assert skills["example"].modes == {"support", "optimizer"}


def test_skills_api(client, tmp_path):
    skills_dir = tmp_path / "skills"
    (skills_dir / "example").mkdir(parents=True)
    (skills_dir / "example" / "SKILL.md").write_text(
        "---\nname: example\ndescription: Test\nmodes: support\n---\nBody")
    (skills_dir / "example" / "extra.txt").write_text("extra")
    with patch("skills_agent.SKILLS_DIR", skills_dir):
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
        # Nicht-whitelist -> 404
        resp = client.get("/api/skills/example/file/../../etc/passwd")
        assert resp.status_code == 404


def test_run_internal_mode_enforcement(tmp_path):
    db_file = tmp_path / "agent.db"
    skills_dir = tmp_path / "skills"
    skills_dir.mkdir(exist_ok=True)
    with patch("skills_agent.DB_PATH", str(db_file)), \
         patch("skills_agent.SKILLS_DIR", skills_dir):
        skills_agent.init_db()
        # Optimizer-Tool im support-Modus -> Fehler
        r = skills_agent.run_internal("support", "submit_proposal", {
            "target": "system_prompt", "proposed": "x", "rationale": "y", "evidence": []})
        assert r is not None and "not available" in r
        # query_logs nur SELECT
        r = skills_agent.run_internal("optimizer", "query_logs", {"sql": "DELETE FROM x"})
        assert r is not None and "SELECT" in r
        # Unbekanntes Tool -> None
        r = skills_agent.run_internal("support", "unknown_tool", {})
        assert r is None


def test_proposals_api(client, tmp_path):
    db_file = tmp_path / "agent.db"
    skills_dir = tmp_path / "skills"
    skills_dir.mkdir(exist_ok=True)
    with patch("skills_agent.DB_PATH", str(db_file)), \
         patch("skills_agent.SKILLS_DIR", skills_dir):
        skills_agent.init_db()
        # Proposal via run_internal (optimizer)
        r = skills_agent.run_internal("optimizer", "submit_proposal", {
            "target": "system_prompt", "proposed": "neu", "rationale": "begründung",
            "evidence": ["conv1"]})
        assert r is not None and "saved" in r
        # Liste via API
        resp = client.get("/api/agent/proposals")
        assert resp.status_code == 200
        items = resp.json()["items"]
        assert len(items) == 1
        pid = items[0]["id"]
        # Status wechseln
        resp = client.post(f"/api/agent/proposals/{pid}/status",
                           json={"status": "approved"},
                           headers={"Origin": "http://testserver"})
        assert resp.status_code == 200
        resp = client.get("/api/agent/proposals", params={"status": "approved"})
        assert resp.json()["items"][0]["status"] == "approved"
        # Ungültiger Status -> 422
        resp = client.post(f"/api/agent/proposals/{pid}/status",
                           json={"status": "bogus"},
                           headers={"Origin": "http://testserver"})
        assert resp.status_code == 422


# ---------------------------------------------------------------------------
# 2-Schritt-Prozess: probe_server (Schritt 1) + llm-probe Endpoint
# ---------------------------------------------------------------------------

def test_probe_server_mocked():
    """probe_server listet Modelle aus /v1/models (gemockter Server)."""
    orig_call = agent_settings._call
    def fake_call(method, url, headers, payload=None, timeout=15):
        if url.endswith('/health'):
            return {'status': 'ok'}
        if url.endswith('/v1/models'):
            return {'data': [{'id': 'llama-3'}, {'id': 'mistral-7b'}]}
        raise RuntimeError('unexpected')
    agent_settings._call = fake_call
    try:
        r = agent_settings.probe_server('http://fake:8080')
        assert r['ok'] is True
        assert r['models'] == ['llama-3', 'mistral-7b']
        assert '2 Modelle' in r['detail']
    finally:
        agent_settings._call = orig_call


def test_probe_server_invalid():
    r = agent_settings.probe_server('ftp://x')
    assert r['ok'] is False
    assert 'http' in r['detail']
    r = agent_settings.probe_server('')
    assert r['ok'] is False


def test_llm_probe_endpoint(client):
    """POST /api/agent/llm-probe: ohne base_url -> 422."""
    resp = client.post("/api/agent/llm-probe", json={},
                       headers={"Origin": "http://testserver"})
    assert resp.status_code == 422
    # Mit base_url (nicht erreichbarer Server) -> ok=False
    resp = client.post("/api/agent/llm-probe",
                       json={"base_url": "http://nonexistent.invalid:9999"},
                       headers={"Origin": "http://testserver"})
    assert resp.status_code == 200
    assert resp.json()["ok"] is False


def test_llm_probe_endpoint_admin_only():
    cfg = GatewayConfig()
    gw = Gateway(cfg)
    from gateway import build_web_app
    app = build_web_app(gw)
    with TestClient(app) as c:
        assert c.post("/api/agent/llm-probe", json={"base_url": "http://x"}).status_code == 401


# ---------------------------------------------------------------------------
# Generation-Parameter pro Profil (neu)
# ---------------------------------------------------------------------------

def test_llm_profile_generation_fields(client):
    """Profil mit Generation-Parametern anlegen und abrufen."""
    resp = client.post("/api/agent/llm-profiles", json={
        "name": "gen-test", "base_url": "http://x:8080", "model": "m",
        "temperature": 0.5, "top_p": 0.9, "top_k": 30,
        "min_p": 0.1, "presence_penalty": 1.0,
    }, headers={"Origin": "http://testserver"})
    assert resp.status_code == 200
    pid = resp.json()["id"]
    resp = client.get("/api/agent/llm-profiles")
    p = resp.json()["profiles"][0]
    assert p["temperature"] == 0.5
    assert p["top_p"] == 0.9
    assert p["top_k"] == 30
    assert p["min_p"] == 0.1
    assert p["presence_penalty"] == 1.0
    # Aendern
    resp = client.put(f"/api/agent/llm-profiles/{pid}", json={
        "temperature": 1.2, "top_k": 50,
    }, headers={"Origin": "http://testserver"})
    assert resp.status_code == 200
    resp = client.get("/api/agent/llm-profiles")
    p = resp.json()["profiles"][0]
    assert p["temperature"] == 1.2
    assert p["top_k"] == 50
    assert p["top_p"] == 0.9  # unveraendert


def test_llm_profile_generation_validation(client):
    """Ungueltige Generation-Parameter -> 422."""
    resp = client.post("/api/agent/llm-profiles", json={
        "name": "bad-gen", "base_url": "http://x:8080", "model": "m",
        "temperature": 5.0,  # ausserhalb 0..2
    }, headers={"Origin": "http://testserver"})
    assert resp.status_code == 422
    resp = client.post("/api/agent/llm-profiles", json={
        "name": "bad-gen2", "base_url": "http://x:8080", "model": "m",
        "top_k": 500,  # ausserhalb 0..200
    }, headers={"Origin": "http://testserver"})
    assert resp.status_code == 422


def test_llm_profile_defaults(client):
    """Ohne Generation-Parameter: Defaults werden gesetzt."""
    resp = client.post("/api/agent/llm-profiles", json={
        "name": "def-test", "base_url": "http://x:8080", "model": "m",
    }, headers={"Origin": "http://testserver"})
    assert resp.status_code == 200
    resp = client.get("/api/agent/llm-profiles")
    p = resp.json()["profiles"][0]
    assert p["temperature"] == 0.7
    assert p["top_p"] == 0.8
    assert p["top_k"] == 20
    assert p["min_p"] == 0.0
    assert p["presence_penalty"] == 1.5


def test_sampling_from_profile():
    """sampling() liefert Profil-Werte wenn Profil uebergeben wird."""
    profile = {"id": 1, "temperature": 0.5, "top_p": 0.9, "top_k": 30,
               "min_p": 0.1, "presence_penalty": 1.0}
    s = agent_settings.sampling(profile)
    assert s == {"temperature": 0.5, "top_p": 0.9, "top_k": 30,
                 "min_p": 0.1, "presence_penalty": 1.0}


def test_probe_server_defaults_mocked():
    """probe_server() liefert Server-Defaults aus /props."""
    orig_call = agent_settings._call
    def fake_call(method, url, headers, payload=None, timeout=15):
        if url.endswith("/health"):
            return {"status": "ok"}
        if url.endswith("/v1/models"):
            return {"data": [{"id": "llama-3"}]}
        if url.endswith("/props"):
            return {"default_generation_settings": {
                "params": {"temperature": 0.6, "top_p": 0.85, "top_k": 25,
                           "min_p": 0.05, "presence_penalty": 1.2}}}
        return {}
    try:
        agent_settings._call = fake_call
        r = agent_settings.probe_server("http://fake:8080")
        assert r["ok"] is True
        assert r["models"] == ["llama-3"]
        assert r["defaults"]["temperature"] == 0.6
        assert r["defaults"]["top_p"] == 0.85
        assert r["defaults"]["top_k"] == 25
        assert r["defaults"]["min_p"] == 0.05
        assert r["defaults"]["presence_penalty"] == 1.2
    finally:
        agent_settings._call = orig_call


# ---------------------------------------------------------------------------
# Assistent (Chat): support_enabled + chat_display_mode + Chat-Endpunkt
# ---------------------------------------------------------------------------

def test_chat_flags_in_schema(client):
    """chat_enabled ist entfernt; support_enabled und chat_display_mode sind Teil des Schemas."""
    resp = client.get("/api/agent/settings")
    assert resp.status_code == 200
    schema = resp.json()["schema"]
    keys = [f["key"] for g in schema for f in g["fields"]]
    assert "chat_enabled" not in keys
    assert "support_enabled" in keys
    assert "chat_display_mode" in keys
    # Defaults: Assistent ist nach Installation deaktiviert
    values = resp.json()["values"]
    assert "chat_enabled" not in values
    assert values["support_enabled"] is False
    assert values["chat_display_mode"] == "content"
    # Label und Hinweis des Assistent-Schalters
    support_group = next(g for g in schema if g["id"] == "support")
    field = next(f for f in support_group["fields"] if f["key"] == "support_enabled")
    assert field["label"] == "Assistent aktivieren"
    assert field["hint"] == "Zeigt den Chat an, in dem der Admin Fragen zur Bedienung und zur API stellen kann."
    # Hinweis des Optimierers
    optimizer_group = next(g for g in schema if g["id"] == "optimizer")
    opt_field = next(f for f in optimizer_group["fields"] if f["key"] == "optimizer_enabled")
    assert opt_field["hint"] == "Der Optimierer läuft im Chat und benötigt den aktivierten Assistenten."


def test_chat_endpoint_requires_admin(client):
    """Chat-Endpunkt ist nur für Admins (require_admin_or_403)."""
    # Assistent ist nach Installation deaktiviert -> 403
    resp = client.post("/api/agent/chat", json={"message": "Hallo"},
                       headers={"Origin": "http://testserver"})
    assert resp.status_code == 403
    # Nach Aktivierung: 200 (Profil konfiguriert) oder 409 (kein Profil)
    client.put("/api/agent/settings", json={"support_enabled": True},
               headers={"Origin": "http://testserver"})
    resp = client.post("/api/agent/chat", json={"message": "Hallo"},
                       headers={"Origin": "http://testserver"})
    assert resp.status_code in (200, 409)


def test_chat_endpoint_empty_message(client):
    """Leere Nachricht wird abgelehnt (422)."""
    resp = client.post("/api/agent/chat", json={"message": ""},
                       headers={"Origin": "http://testserver"})
    assert resp.status_code == 422


def test_chat_flags_toggle(client):
    """support_enabled und chat_display_mode koennen gesetzt werden; chat_enabled wird ignoriert."""
    # Assistent aktivieren + content-Modus
    resp = client.put("/api/agent/settings", json={"support_enabled": True,
                                                  "chat_display_mode": "content"},
                      headers={"Origin": "http://testserver"})
    assert resp.status_code == 200
    resp = client.get("/api/agent/settings")
    vals = resp.json()["values"]
    assert vals["support_enabled"] is True
    assert vals["chat_display_mode"] == "content"
    # side-Modus
    resp = client.put("/api/agent/settings", json={"chat_display_mode": "side"},
                      headers={"Origin": "http://testserver"})
    assert resp.status_code == 200
    resp = client.get("/api/agent/settings")
    vals = resp.json()["values"]
    assert vals["chat_display_mode"] == "side"
    # Assistent deaktivieren
    resp = client.put("/api/agent/settings", json={"support_enabled": False},
                      headers={"Origin": "http://testserver"})
    assert resp.status_code == 200
    resp = client.get("/api/agent/settings")
    vals = resp.json()["values"]
    assert vals["support_enabled"] is False
    # Alter Schluessel chat_enabled wird beim Speichern abgelehnt (nicht im Schema)
    resp = client.put("/api/agent/settings", json={"chat_enabled": True},
                      headers={"Origin": "http://testserver"})
    assert resp.status_code == 422


# ---------------------------------------------------------------------------
# Migration: chat_enabled in support_enabled zusammenfuehren
# ---------------------------------------------------------------------------

def _seed_legacy_settings(support: bool, chat: bool):
    """Legt eine alte Settings-Version mit chat_enabled an (vor der ersten _db())."""
    import sqlite3
    with sqlite3.connect(agent_settings.DB_PATH) as c:
        c.execute("CREATE TABLE IF NOT EXISTS agent_settings ("
                  "version INTEGER PRIMARY KEY AUTOINCREMENT, created REAL, updated_by TEXT, data TEXT)")
        c.execute("INSERT INTO agent_settings(created, updated_by, data) VALUES (?,?,?)",
                  (0.0, "admin",
                   json.dumps({"support_enabled": support, "chat_enabled": chat})))


def test_migration_support_an_chat_aus(client):
    _seed_legacy_settings(True, False)
    assert agent_settings.get_settings()["support_enabled"] is False


def test_migration_support_aus_chat_an(client):
    _seed_legacy_settings(False, True)
    assert agent_settings.get_settings()["support_enabled"] is False


def test_migration_beide_an(client):
    _seed_legacy_settings(True, True)
    assert agent_settings.get_settings()["support_enabled"] is True


def test_migration_beide_aus(client):
    _seed_legacy_settings(False, False)
    assert agent_settings.get_settings()["support_enabled"] is False


def test_migration_laueft_nur_einmal(client):
    """Nach der Migration wird chat_enabled beim Laden ignoriert."""
    _seed_legacy_settings(True, True)
    assert agent_settings.get_settings()["support_enabled"] is True
    # Neue "Legacy"-Zeile: wenn die Migration erneut lief, wäre support=False
    # (True UND False). Sie bleibt True — die Migration laeuft nur einmal.
    import sqlite3
    with sqlite3.connect(agent_settings.DB_PATH) as c:
        c.execute("INSERT INTO agent_settings(created, updated_by, data) VALUES (?,?,?)",
                  (1.0, "admin",
                   json.dumps({"support_enabled": True, "chat_enabled": False})))
    assert agent_settings.get_settings()["support_enabled"] is True


# ---------------------------------------------------------------------------
# Analyse-Route: zwei getrennte 403-Meldungen + Chat-Route
# ---------------------------------------------------------------------------

def test_analysis_route_optimizer_disabled(client):
    """optimizer_enabled aus -> 403 'Der Optimierer ist ausgeschaltet.'"""
    resp = client.post("/api/agent/analysis",
                       json={"analysis_type": "logical-problems"},
                       headers={"Origin": "http://testserver"})
    assert resp.status_code == 403
    assert resp.json()["detail"]["error"] == "Der Optimierer ist ausgeschaltet."


def test_analysis_route_assistant_required(client):
    """optimizer an, Assistent aus -> 403 'Der Optimierer benötigt den aktivierten Assistenten.'"""
    resp = client.put("/api/agent/settings",
                      json={"support_enabled": False, "optimizer_enabled": True},
                      headers={"Origin": "http://testserver"})
    assert resp.status_code == 200
    resp = client.post("/api/agent/analysis",
                       json={"analysis_type": "logical-problems"},
                       headers={"Origin": "http://testserver"})
    assert resp.status_code == 403
    assert resp.json()["detail"]["error"] == "Der Optimierer benötigt den aktivierten Assistenten."


def test_chat_route_assistant_disabled(client):
    """Chat-Route: support_enabled aus -> 403 'Der Assistent ist deaktiviert.'"""
    resp = client.put("/api/agent/settings", json={"support_enabled": False},
                      headers={"Origin": "http://testserver"})
    assert resp.status_code == 200
    resp = client.post("/api/agent/chat", json={"message": "Hallo"},
                       headers={"Origin": "http://testserver"})
    assert resp.status_code == 403
    assert resp.json()["detail"]["error"] == "Der Assistent ist deaktiviert."