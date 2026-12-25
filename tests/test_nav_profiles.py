"""
Tests für die neue Nav-Struktur:
- Nav-Profil CRUD (inkl. 422 ohne Upstreams)
- Validierung der LLM-Zuordnungen
- Vorbedingungs-Hinweise (Startseite, System → Assistent)
- System-Subtabs erreichbar
- Statistiken-Boxen (System → Statistiken)

Run: cd ~/mcp-gateway && .venv/bin/pytest tests/test_nav_profiles.py -v
"""
import json

import pytest
from fastapi.testclient import TestClient

from gateway import Gateway, GatewayConfig, build_web_app
from config import UpstreamConfig


@pytest.fixture
def client():
    """TestClient mit Admin-Login (CSRF: Origin-Header nötig)."""
    cfg = GatewayConfig()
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


def _add_llm_profile(client, name="llama", enabled=True):
    resp = client.post("/api/agent/llm-profiles", json={
        "name": name, "base_url": "http://llama:8080", "model": "llama-3",
    }, headers={"Origin": "http://testserver"})
    assert resp.status_code == 200, resp.text
    pid = resp.json()["id"]
    if not enabled:
        resp = client.put(f"/api/agent/llm-profiles/{pid}",
                          json={"enabled": False},
                          headers={"Origin": "http://testserver"})
        assert resp.status_code == 200
    return pid


# ---------------------------------------------------------------------------
# Nav-Profil CRUD
# ---------------------------------------------------------------------------

def test_nav_profile_crud(client):
    # Leer
    resp = client.get("/api/nav-profiles")
    assert resp.status_code == 200
    assert resp.json()["profiles"] == []

    # Anlegen (ohne Upstreams -> 422, Vorbedingung)
    resp = client.post("/api/nav-profiles", json={
        "name": "familie", "upstreams": [],
    }, headers={"Origin": "http://testserver"})
    assert resp.status_code == 422

    # Upstream anlegen, dann Profil anlegen
    _add_upstream(client, "test-up")
    resp = client.post("/api/nav-profiles", json={
        "name": "familie", "upstreams": ["test-up"],
    }, headers={"Origin": "http://testserver"})
    assert resp.status_code == 200, resp.text

    # Liste
    resp = client.get("/api/nav-profiles")
    profiles = resp.json()["profiles"]
    assert len(profiles) == 1
    assert profiles[0]["name"] == "familie"
    assert profiles[0]["upstreams"] == ["test-up"]
    assert profiles[0]["chat_profile_id"] is None
    assert profiles[0]["analysis_profile_id"] is None

    # Ändern
    resp = client.put("/api/nav-profiles/familie", json={
        "upstreams": ["test-up"],
        "chat_profile_id": None,
        "analysis_profile_id": None,
    }, headers={"Origin": "http://testserver"})
    assert resp.status_code == 200

    # Löschen
    resp = client.delete("/api/nav-profiles/familie",
                         headers={"Origin": "http://testserver"})
    assert resp.status_code == 200
    assert client.get("/api/nav-profiles").json()["profiles"] == []


def test_nav_profile_create_422_without_upstreams(client):
    # Ohne konfigurierte Upstreams: 422 (Vorbedingung)
    resp = client.post("/api/nav-profiles", json={
        "name": "x", "upstreams": [],
    }, headers={"Origin": "http://testserver"})
    assert resp.status_code == 422


def test_nav_profile_unknown_upstream_422(client):
    _add_upstream(client, "test-up")
    resp = client.post("/api/nav-profiles", json={
        "name": "x", "upstreams": ["nicht-vorhanden"],
    }, headers={"Origin": "http://testserver"})
    assert resp.status_code == 422


def test_nav_profile_duplicate_name(client):
    _add_upstream(client, "test-up")
    client.post("/api/nav-profiles", json={
        "name": "dup", "upstreams": ["test-up"],
    }, headers={"Origin": "http://testserver"})
    resp = client.post("/api/nav-profiles", json={
        "name": "dup", "upstreams": ["test-up"],
    }, headers={"Origin": "http://testserver"})
    assert resp.status_code == 409


def test_nav_profile_llm_validation(client):
    _add_upstream(client, "test-up")
    pid = _add_llm_profile(client, "llama")
    disabled_pid = _add_llm_profile(client, "alt", enabled=False)

    # Gültige Zuordnung
    resp = client.post("/api/nav-profiles", json={
        "name": "llm-profil", "upstreams": ["test-up"],
        "chat_profile_id": pid, "analysis_profile_id": pid,
    }, headers={"Origin": "http://testserver"})
    assert resp.status_code == 200, resp.text
    profiles = client.get("/api/nav-profiles").json()["profiles"]
    assert profiles[0]["chat_profile_id"] == pid
    assert profiles[0]["analysis_profile_id"] == pid

    # Nicht existierendes LLM-Profil -> 422
    resp = client.put("/api/nav-profiles/llm-profil", json={
        "upstreams": ["test-up"], "chat_profile_id": 9999,
    }, headers={"Origin": "http://testserver"})
    assert resp.status_code == 422

    # Deaktiviertes LLM-Profil -> 422
    resp = client.put("/api/nav-profiles/llm-profil", json={
        "upstreams": ["test-up"], "analysis_profile_id": disabled_pid,
    }, headers={"Origin": "http://testserver"})
    assert resp.status_code == 422


# ---------------------------------------------------------------------------
# Vorbedingungs-Hinweise + System-Subtabs + Statistiken-Boxen (HTML/JS)
# ---------------------------------------------------------------------------

def test_home_precondition_hints_removed():
    """Die Startseite-Hinweise (Vorbedingungs-Warnboxen) wurden entfernt."""
    from pathlib import Path
    html = (Path(__file__).parent.parent / "templates" / "web_ui.html").read_text(encoding="utf-8")
    assert 'id="home-hint-no-upstreams"' not in html
    assert 'id="home-hint-no-llm"' not in html


def test_system_subtabs_present():
    from pathlib import Path
    html = (Path(__file__).parent.parent / "templates" / "web_ui.html").read_text(encoding="utf-8")
    # Aktuelle System-Subtabs (nach Umstellung: anzeige/statistiken/sicherheit
    # sind jetzt Boxen im Gateway-Tab, optimizer ist eine eigene Box im
    # Assistente-Tab — keine separaten Subtabs mehr).
    for sub in ["system-assistent", "system-logs",
                "system-llm", "system-gateway", "system-tool-server"]:
        assert f'data-subpage="{sub}"' in html, f"System-Subtab {sub} fehlt"
        assert f'id="settings-{sub}"' in html, f"System-Subpage {sub} fehlt"
    # Assistent-Form-Container (wird von JS gefüllt)
    assert 'id="system-assistent-form"' in html


def test_stats_boxes_present():
    from pathlib import Path
    html = (Path(__file__).parent.parent / "templates" / "web_ui.html").read_text(encoding="utf-8")
    # Box 1: Prometheus (Metrics-Token)
    assert 'id="set-metrics-token"' in html
    assert 'id="generate-metrics-btn"' in html
    assert 'id="save-metrics-btn"' in html
    assert 'id="metrics-token-status"' in html
    # Box 2: Anzahl Listeneinträge
    assert 'id="stats-table-limit"' in html
    assert 'data-i18n="settings_page.box_stats"' in html


def test_nav_profile_placeholders_present():
    from pathlib import Path
    html = (Path(__file__).parent.parent / "templates" / "web_ui.html").read_text(encoding="utf-8")
    assert 'id="nav-profiles-container"' in html
    assert 'id="nav-profile-pages"' in html
    # Stats-Einträge entfernt (Statistik ist jetzt ein Subtab pro Profil)
    assert 'id="nav-stats-container"' not in html
    assert 'id="nav-stats-pages"' not in html


def test_app_js_has_nav_profile_functions():
    from pathlib import Path
    js = (Path(__file__).parent.parent / "static" / "app.js").read_text(encoding="utf-8")
    for fn in ["renderNavProfiles", "renderNavProfilePages",
               "loadNavProfiles", "showNavProfileModal",
               "deleteNavProfile", "renderSystemAssistentForm",
               "activateNavProfileSubpage"]:
        assert f"function {fn}" in js, f"app.js fehlt Funktion {fn}"
    # Alte, entfernte Referenzen dürfen nicht mehr vorkommen
    assert "activateAgentSubpage(" not in js
    assert "agent-settings-form-support" not in js
    assert "agent-settings-form-logs" not in js
    # nav_profile wird an Chat/Analyse gesendet
    assert "nav_profile" in js

# ---------------------------------------------------------------------------
# Nav-Profil Persistenz: alle Felder überleben Neustart (config.save/load)
# ---------------------------------------------------------------------------

def test_nav_profile_full_persistence(client, tmp_path, monkeypatch):
    """Alle Nav-Profil-Felder werden gespeichert und nach einem
    'Neustart' (config.save -> config.load) vollständig wiederhergestellt,
    inklusive tool_states, icon, system_prompt, skill_server."""
    import config
    cfg_file = tmp_path / "cfg.json"
    monkeypatch.setattr(config, "CONFIG_PATH", cfg_file)

    _add_upstream(client, "test-up")
    pid = _add_llm_profile(client, "llama")

    # Anlegen mit allen Feldern
    resp = client.post("/api/nav-profiles", json={
        "name": "voll",
        "upstreams": ["test-up"],
        "chat_profile_id": pid,
        "analysis_profile_id": pid,
        "icon": "i-home",
        "system_prompt": "Antworte kurz.",
        "skill_server": "test-up",
        "tool_states": {},
    }, headers={"Origin": "http://testserver"})
    assert resp.status_code == 200, resp.text

    # 'Neustart' simulieren: die API hat bereits config.save() aufgerufen;
    # config.load() liest die gespeicherte Datei.
    cfg = config.load()
    assert len(cfg.nav_profiles) == 1
    np = cfg.nav_profiles[0]
    assert np.name == "voll"
    assert np.upstreams == ["test-up"]
    assert np.chat_profile_id == pid
    assert np.analysis_profile_id == pid
    assert np.icon == "i-home"
    assert np.system_prompt == "Antworte kurz."
    assert np.skill_server == "test-up"
    assert np.tool_states == {}

    # Update: Werte ändern, dann erneut persistieren + laden
    resp = client.put("/api/nav-profiles/voll", json={
        "upstreams": ["test-up"],
        "chat_profile_id": None,
        "analysis_profile_id": None,
        "icon": "i-star",
        "system_prompt": "",
        "skill_server": "",
        "tool_states": {},
    }, headers={"Origin": "http://testserver"})
    assert resp.status_code == 200

    cfg2 = config.load()
    np2 = cfg2.nav_profiles[0]
    assert np2.chat_profile_id is None
    assert np2.icon == "i-star"
    assert np2.system_prompt == ""
    assert np2.skill_server == ""


def test_nav_profile_legacy_config_defaults(tmp_path, monkeypatch):
    """Altbestand: nav_profiles ohne optionale Felder laden mit Defaults
    (icon=i-star, leere tool_states/system_prompt/skill_server)."""
    import config
    cfg_file = tmp_path / "cfg.json"
    cfg_file.write_text(json.dumps({
        "nav_profiles": [{"name": "alt", "upstreams": ["x"]}],
    }))
    monkeypatch.setattr(config, "CONFIG_PATH", cfg_file)
    cfg = config.load()
    np = cfg.nav_profiles[0]
    assert np.name == "alt"
    assert np.icon == "i-star"
    assert np.tool_states == {}
    assert np.system_prompt == ""
    assert np.skill_server == ""
    # Speichern + erneutes Laden erhält die Defaults
    config.save(cfg)
    cfg2 = config.load()
    assert cfg2.nav_profiles[0].icon == "i-star"


def test_git_repo_persistence(tmp_path, monkeypatch):
    """Upstream git_repo überlebt save/load (Regression Prompt 1)."""
    import config
    cfg_file = tmp_path / "cfg.json"
    monkeypatch.setattr(config, "CONFIG_PATH", cfg_file)
    cfg = config.GatewayConfig()
    cfg.upstreams = [config.UpstreamConfig(
        name="u", transport="streamable_http",
        url="http://x:1/mcp", git_repo="https://example.com/repo.git")]
    config.save(cfg)
    cfg2 = config.load()
    assert cfg2.upstreams[0].git_repo == "https://example.com/repo.git"
