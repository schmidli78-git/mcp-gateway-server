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
    """TestClient mit Admin-Login (CSRF: Origin-Header nötig).

    Das Default-Profil (Schritt 7) wird explizit angelegt — die Fixture
    erzeugt GatewayConfig() direkt (ohne config.load(), das das
    Default-Profil beim ersten Start anlegt).
    """
    from config import MCPProfile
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

def test_mcp_profile_crud(client):
    # Default-Profil (Schritt 7) ist vorhanden
    resp = client.get("/api/mcp-profiles")
    assert resp.status_code == 200
    profiles = resp.json()["profiles"]
    assert len(profiles) == 1
    assert profiles[0]["name"] == "Default"
    assert profiles[0]["is_default"]

    # Anlegen (ohne Upstreams -> 422, Vorbedingung)
    resp = client.post("/api/mcp-profiles", json={
        "name": "familie", "upstreams": [],
    }, headers={"Origin": "http://testserver"})
    assert resp.status_code == 422

    # Upstream anlegen, dann Profil anlegen
    _add_upstream(client, "test-up")
    resp = client.post("/api/mcp-profiles", json={
        "name": "familie", "upstreams": ["test-up"],
    }, headers={"Origin": "http://testserver"})
    assert resp.status_code == 200, resp.text

    # Liste (Default-Profil + familie)
    resp = client.get("/api/mcp-profiles")
    profiles = resp.json()["profiles"]
    assert len(profiles) == 2
    familie = next(p for p in profiles if p["name"] == "familie")
    # Phase 2: Interner Skill-Server ist immer in der Allowlist
    assert familie["upstreams"] == ["test-up", "internal-skills"]
    assert familie["chat_profile_id"] is None
    assert familie["analysis_profile_id"] is None

    # Ändern
    resp = client.put("/api/mcp-profiles/familie", json={
        "upstreams": ["test-up"],
        "chat_profile_id": None,
        "analysis_profile_id": None,
    }, headers={"Origin": "http://testserver"})
    assert resp.status_code == 200

    # Löschen
    resp = client.delete("/api/mcp-profiles/familie",
                         headers={"Origin": "http://testserver"})
    assert resp.status_code == 200
    # Default-Profil bleibt
    profiles = client.get("/api/mcp-profiles").json()["profiles"]
    assert len(profiles) == 1
    assert profiles[0]["name"] == "Default"


def test_mcp_profile_create_422_without_upstreams(client):
    # Ohne konfigurierte Upstreams: 422 (Vorbedingung)
    resp = client.post("/api/mcp-profiles", json={
        "name": "x", "upstreams": [],
    }, headers={"Origin": "http://testserver"})
    assert resp.status_code == 422


def test_mcp_profile_unknown_upstream_422(client):
    _add_upstream(client, "test-up")
    resp = client.post("/api/mcp-profiles", json={
        "name": "x", "upstreams": ["nicht-vorhanden"],
    }, headers={"Origin": "http://testserver"})
    assert resp.status_code == 422


def test_mcp_profile_duplicate_name(client):
    _add_upstream(client, "test-up")
    client.post("/api/mcp-profiles", json={
        "name": "dup", "upstreams": ["test-up"],
    }, headers={"Origin": "http://testserver"})
    resp = client.post("/api/mcp-profiles", json={
        "name": "dup", "upstreams": ["test-up"],
    }, headers={"Origin": "http://testserver"})
    assert resp.status_code == 409


def test_mcp_profile_llm_validation(client):
    _add_upstream(client, "test-up")
    pid = _add_llm_profile(client, "llama")
    disabled_pid = _add_llm_profile(client, "alt", enabled=False)

    # Gültige Zuordnung
    resp = client.post("/api/mcp-profiles", json={
        "name": "llm-profil", "upstreams": ["test-up"],
        "chat_profile_id": pid, "analysis_profile_id": pid,
    }, headers={"Origin": "http://testserver"})
    assert resp.status_code == 200, resp.text
    profiles = client.get("/api/mcp-profiles").json()["profiles"]
    llm_prof = next(p for p in profiles if p["name"] == "llm-profil")
    assert llm_prof["chat_profile_id"] == pid
    assert llm_prof["analysis_profile_id"] == pid

    # Nicht existierendes LLM-Profil -> 422
    resp = client.put("/api/mcp-profiles/llm-profil", json={
        "upstreams": ["test-up"], "chat_profile_id": 9999,
    }, headers={"Origin": "http://testserver"})
    assert resp.status_code == 422

    # Deaktiviertes LLM-Profil -> 422
    resp = client.put("/api/mcp-profiles/llm-profil", json={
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


def test_mcp_profile_placeholders_present():
    from pathlib import Path
    html = (Path(__file__).parent.parent / "templates" / "web_ui.html").read_text(encoding="utf-8")
    assert 'id="mcp-profiles-container"' in html
    assert 'id="mcp-profile-pages"' in html
    # Stats-Einträge entfernt (Statistik ist jetzt ein Subtab pro Profil)
    assert 'id="nav-stats-container"' not in html
    assert 'id="nav-stats-pages"' not in html


def test_app_js_has_mcp_profile_functions():
    """Nach der C2-Modularisierung: Funktionen in Modulen unter static/js/."""
    from pathlib import Path
    base = Path(__file__).parent.parent
    # MCP-Profile-Funktionen liegen in mcp-profile-core.js / mcp-profile-crud.js
    nav_core = (base / "static" / "js" / "mcp-profile-core.js").read_text(encoding="utf-8")
    nav_crud = (base / "static" / "js" / "mcp-profile-crud.js").read_text(encoding="utf-8")
    agent_llm = (base / "static" / "js" / "agent-llm.js").read_text(encoding="utf-8")
    all_js = nav_core + nav_crud + agent_llm
    for fn in ["renderMcpProfiles", "renderMcpProfilePages",
               "loadMcpProfiles", "showMcpProfileModal",
               "deleteMcpProfile", "renderSystemAssistentForm",
               "activateMcpProfileSubpage"]:
        assert f"function {fn}" in all_js, f"Module fehlt Funktion {fn}"
    # Alte, entfernte Referenzen dürfen nicht mehr vorkommen
    assert "activateAgentSubpage(" not in all_js
    assert "agent-settings-form-support" not in all_js
    assert "agent-settings-form-logs" not in all_js
    # mcp_profile wird an Chat/Analyse gesendet
    assert "mcp_profile" in all_js

# ---------------------------------------------------------------------------
# Nav-Profil Persistenz: alle Felder überleben Neustart (config.save/load)
# ---------------------------------------------------------------------------

def test_mcp_profile_full_persistence(client, tmp_path, monkeypatch):
    """Alle Nav-Profil-Felder werden gespeichert und nach einem
    'Neustart' (config.save -> config.load) vollständig wiederhergestellt,
    inklusive tool_states, icon, system_prompt, skill_server."""
    import config
    cfg_file = tmp_path / "cfg.json"
    monkeypatch.setattr(config, "CONFIG_PATH", cfg_file)

    _add_upstream(client, "test-up")
    pid = _add_llm_profile(client, "llama")

    # Anlegen mit allen Feldern
    resp = client.post("/api/mcp-profiles", json={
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
    # Hinweis: config.load() fügt beim ersten Start ein Default-Profil hinzu
    # (Schritt 7) — das "voll"-Profil ist das zweite.
    cfg = config.load()
    assert len(cfg.mcp_profiles) == 2
    np = next(mp for mp in cfg.mcp_profiles if mp.name == "voll")
    # Phase 2: Interner Skill-Server ist immer in der Allowlist
    assert np.upstreams == ["test-up", "internal-skills"]
    assert np.chat_profile_id == pid
    assert np.analysis_profile_id == pid
    assert np.icon == "i-home"
    assert np.system_prompt == "Antworte kurz."
    assert np.skill_server == "test-up"
    assert np.tool_states == {}

    # Update: Werte ändern, dann erneut persistieren + laden
    resp = client.put("/api/mcp-profiles/voll", json={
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
    np2 = next(mp for mp in cfg2.mcp_profiles if mp.name == "voll")
    assert np2.chat_profile_id is None
    assert np2.icon == "i-star"
    assert np2.system_prompt == ""
    assert np2.skill_server == ""


def test_mcp_profile_legacy_config_defaults(tmp_path, monkeypatch):
    """Altbestand: mcp_profiles ohne optionale Felder laden mit Defaults
    (icon=i-star, leere tool_states/system_prompt/skill_server)."""
    import config
    cfg_file = tmp_path / "cfg.json"
    cfg_file.write_text(json.dumps({
        "mcp_profiles": [{"name": "alt", "upstreams": ["x"]}],
    }))
    monkeypatch.setattr(config, "CONFIG_PATH", cfg_file)
    cfg = config.load()
    # Hinweis: config.load() fügt beim ersten Start ein Default-Profil hinzu
    # (Schritt 7) — das "alt"-Profil ist das zweite.
    np = next(mp for mp in cfg.mcp_profiles if mp.name == "alt")
    assert np.icon == "i-star"
    assert np.tool_states == {}
    assert np.system_prompt == ""
    assert np.skill_server == ""
    # Speichern + erneutes Laden erhält die Defaults
    config.save(cfg)
    cfg2 = config.load()
    np2 = next(mp for mp in cfg2.mcp_profiles if mp.name == "alt")
    assert np2.icon == "i-star"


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


# ---------------------------------------------------------------------------
# A12: Nav-Profil-Token — /mcp/<token> setzt Server- und Tool-Auswahl durch
# ---------------------------------------------------------------------------

def test_mcp_profile_token_created(client):
    """Anlegen erzeugt ein Token; die Liste zeigt es nur maskiert."""
    _add_upstream(client, "srv")
    resp = client.post("/api/mcp-profiles", json={
        "name": "fam", "upstreams": ["srv"],
    }, headers={"Origin": "http://testserver"})
    assert resp.status_code == 200, resp.text
    token = resp.json()["token"]
    assert token and len(token) >= 20
    # Liste: nur maskiert, kein Klartext
    profiles = client.get("/api/mcp-profiles").json()["profiles"]
    p = next(x for x in profiles if x["name"] == "fam")
    assert p["has_token"] is True
    assert p["token_masked"].endswith(token[-4:])
    assert token not in json.dumps(profiles)


def test_mcp_profile_token_endpoints(client):
    """Klartext-Token-Endpoint und regenerate-token (nur Admin)."""
    _add_upstream(client, "srv")
    resp = client.post("/api/mcp-profiles", json={
        "name": "fam", "upstreams": ["srv"],
    }, headers={"Origin": "http://testserver"})
    old_token = resp.json()["token"]
    # Klartext-Endpoint
    resp = client.get("/api/mcp-profiles/fam/token")
    assert resp.status_code == 200
    assert resp.json()["token"] == old_token
    # Neu erzeugen
    resp = client.post("/api/mcp-profiles/fam/regenerate-token",
                       headers={"Origin": "http://testserver"})
    assert resp.status_code == 200
    new_token = resp.json()["token"]
    assert new_token and new_token != old_token
    resp = client.get("/api/mcp-profiles/fam/token")
    assert resp.json()["token"] == new_token
    # Unbekanntes Profil -> 404
    assert client.get("/api/mcp-profiles/none/token").status_code == 404
    assert client.post("/api/mcp-profiles/none/regenerate-token",
                       headers={"Origin": "http://testserver"}).status_code == 404


def test_mcp_profile_token_persistence(tmp_path, monkeypatch):
    """Token überlebt save/load."""
    import config
    cfg_file = tmp_path / "cfg.json"
    monkeypatch.setattr(config, "CONFIG_PATH", cfg_file)
    cfg = config.GatewayConfig()
    cfg.mcp_profiles = [config.MCPProfile(name="p", upstreams=["x"], token="tok-123")]
    config.save(cfg)
    cfg2 = config.load()
    # Hinweis: config.load() fügt beim ersten Start ein Default-Profil hinzu
    # (Schritt 7) — das "p"-Profil ist das zweite.
    mp = next(x for x in cfg2.mcp_profiles if x.name == "p")
    assert mp.token == "tok-123"


def test_mcp_profile_token_tool_selection():
    """profile_for_token liefert für ein MCP-Profil-Token ein
    MCPProfile-Objekt: nur die gewählten Upstreams (Allowlist),
    tool_states werden durchgesetzt."""
    from config import MCPProfile
    cfg = GatewayConfig()
    cfg.upstreams = [
        UpstreamConfig(name="srv", transport="stdio", command="python3", args=["-c", "pass"]),
        UpstreamConfig(name="other", transport="stdio", command="python3", args=["-c", "pass"]),
    ]
    cfg.mcp_profiles = [MCPProfile(
        name="fam", upstreams=["srv"], token="nav-tok",
        tool_states={"srv:echo": "disabled", "srv:add": "search"},
    )]
    gw = Gateway(cfg)
    prof = gw.profile_for_token("nav-tok")
    assert prof is not None
    assert prof.name == "fam"
    # srv erlaubt, other deaktiviert (nicht in der Allowlist)
    assert gw.tool_allowed(prof, "x", "srv", tool_name="x", direct=True) is True
    assert gw.tool_allowed(prof, "x", "other", tool_name="x", direct=True) is False
    # tool_states: disabled blockiert
    assert gw.tool_allowed(prof, "echo", "srv", tool_name="echo", direct=True) is False
    # search: nur via search/execute erlaubt, nicht direkt
    assert gw.tool_allowed(prof, "add", "srv", tool_name="add", direct=True) is False
    assert gw.tool_allowed(prof, "add", "srv", tool_name="add", direct=False) is True


# ---------------------------------------------------------------------------
# Schritt 7: Default-Profil
# ---------------------------------------------------------------------------

def test_default_profile_created_on_first_start(tmp_path, monkeypatch):
    """Beim ersten Start wird ein Default-Profil angelegt (Schritt 7)."""
    import config
    cfg_file = tmp_path / "cfg.json"
    cfg_file.write_text(json.dumps({"upstreams": []}))
    monkeypatch.setattr(config, "CONFIG_PATH", cfg_file)
    cfg = config.load()
    defaults = [mp for mp in cfg.mcp_profiles if mp.is_default]
    assert len(defaults) == 1
    assert defaults[0].name == "Default"
    assert defaults[0].token  # sicher generiertes Token
    # Persistenz: Default-Profil überlebt Neustart
    cfg2 = config.load()
    defaults2 = [mp for mp in cfg2.mcp_profiles if mp.is_default]
    assert len(defaults2) == 1
    assert defaults2[0].token == defaults[0].token


def test_default_profile_has_all_upstreams(tmp_path, monkeypatch):
    """Default-Profil enthält alle konfigurierten Upstreams."""
    import config
    cfg_file = tmp_path / "cfg.json"
    cfg_file.write_text(json.dumps({
        "upstreams": [
            {"name": "srv1", "transport": "streamable_http", "url": "http://x"},
            {"name": "srv2", "transport": "streamable_http", "url": "http://y"},
        ]
    }))
    monkeypatch.setattr(config, "CONFIG_PATH", cfg_file)
    cfg = config.load()
    default = next(mp for mp in cfg.mcp_profiles if mp.is_default)
    assert default.upstreams == ["srv1", "srv2"]


def test_default_profile_exists_without_upstreams(tmp_path, monkeypatch):
    """Default-Profil existiert auch ohne konfigurierte Upstreams."""
    import config
    cfg_file = tmp_path / "cfg.json"
    cfg_file.write_text(json.dumps({"upstreams": []}))
    monkeypatch.setattr(config, "CONFIG_PATH", cfg_file)
    cfg = config.load()
    default = next(mp for mp in cfg.mcp_profiles if mp.is_default)
    assert default.upstreams == []


def test_default_profile_not_renammable(client):
    """Default-Profil kann nicht umbenannt werden (Schritt 7)."""
    # Default-Profil existiert (bei erstem Start angelegt)
    resp = client.get("/api/mcp-profiles")
    profiles = resp.json()["profiles"]
    default = next(p for p in profiles if p.get("is_default"))
    resp = client.put("/api/mcp-profiles/" + default["name"],
                      json={"new_name": "other", "upstreams": []},
                      headers={"Origin": "http://testserver"})
    assert resp.status_code == 409


def test_default_profile_not_deletable(client):
    """Default-Profil kann nicht gelöscht werden (Schritt 7)."""
    resp = client.get("/api/mcp-profiles")
    profiles = resp.json()["profiles"]
    default = next(p for p in profiles if p.get("is_default"))
    resp = client.delete("/api/mcp-profiles/" + default["name"],
                         headers={"Origin": "http://testserver"})
    assert resp.status_code == 409


def test_new_upstream_added_to_default_profile(client):
    """Neue Upstreams werden automatisch ins Default-Profil aufgenommen."""
    _add_upstream(client, "new-srv")
    resp = client.get("/api/mcp-profiles")
    profiles = resp.json()["profiles"]
    default = next(p for p in profiles if p.get("is_default"))
    assert "new-srv" in default["upstreams"]


def test_default_profile_is_normal_profile(client):
    """Default-Profil ist ein normales MCP-Profil (kein Sonderweg)."""
    resp = client.get("/api/mcp-profiles")
    profiles = resp.json()["profiles"]
    default = next(p for p in profiles if p.get("is_default"))
    # Hat ein Token (wie jedes normale Profil)
    assert default["has_token"]
    # Token ist maskiert in der Liste
    assert "token_masked" in default
    # Klartext-Token nur über /token-Endpunkt
    resp = client.get("/api/mcp-profiles/" + default["name"] + "/token")
    assert resp.status_code == 200
    assert resp.json()["token"]


# ---------------------------------------------------------------------------
# Schritt 8: Profil kopieren
# ---------------------------------------------------------------------------

def test_mcp_profile_copy(client):
    """Kopieren: alle Einstellungen übernommen, neues Token, Original bleibt."""
    _add_upstream(client, "srv")
    # Original anlegen
    resp = client.post("/api/mcp-profiles", json={
        "name": "orig", "upstreams": ["srv"], "icon": "i-home",
        "system_prompt": "Testprompt", "description": "Beschreibung",
        "allow": ["tool1"], "deny": ["tool2"],
    }, headers={"Origin": "http://testserver"})
    assert resp.status_code == 200, resp.text
    orig_token = resp.json()["token"]
    # Kopieren
    resp = client.post("/api/mcp-profiles/orig/copy", json={"name": "copy"},
                       headers={"Origin": "http://testserver"})
    assert resp.status_code == 200, resp.text
    copy_token = resp.json()["token"]
    assert copy_token and copy_token != orig_token
    # Kopie hat alle Einstellungen
    profiles = client.get("/api/mcp-profiles").json()["profiles"]
    copy = next(p for p in profiles if p["name"] == "copy")
    orig = next(p for p in profiles if p["name"] == "orig")
    assert copy["upstreams"] == orig["upstreams"]
    assert copy["icon"] == orig["icon"]
    assert copy["system_prompt"] == orig["system_prompt"]
    assert copy["description"] == orig["description"]
    assert copy["allow"] == orig["allow"]
    assert copy["deny"] == orig["deny"]
    # Original bleibt unverändert (Token gleich)
    assert orig["token_masked"].endswith(orig_token[-4:])
    # Kopie ist kein Default
    assert not copy["is_default"]


def test_mcp_profile_copy_duplicate_name(client):
    """Kopieren mit existierendem Namen -> 409."""
    _add_upstream(client, "srv")
    client.post("/api/mcp-profiles", json={"name": "a", "upstreams": ["srv"]},
                headers={"Origin": "http://testserver"})
    client.post("/api/mcp-profiles", json={"name": "b", "upstreams": ["srv"]},
                headers={"Origin": "http://testserver"})
    resp = client.post("/api/mcp-profiles/a/copy", json={"name": "b"},
                       headers={"Origin": "http://testserver"})
    assert resp.status_code == 409


def test_mcp_profile_copy_invalid_name(client):
    """Kopieren mit ungültigem Namen -> 422."""
    _add_upstream(client, "srv")
    client.post("/api/mcp-profiles", json={"name": "a", "upstreams": ["srv"]},
                headers={"Origin": "http://testserver"})
    resp = client.post("/api/mcp-profiles/a/copy", json={"name": "invalid name!"},
                       headers={"Origin": "http://testserver"})
    assert resp.status_code == 422


def test_mcp_profile_copy_unknown_source(client):
    """Kopieren eines unbekannten Profils -> 404."""
    resp = client.post("/api/mcp-profiles/unknown/copy", json={"name": "x"},
                       headers={"Origin": "http://testserver"})
    assert resp.status_code == 404


def test_mcp_profile_copy_default_is_normal(client):
    """Kopie des Default-Profils ist ein normales Profil (kein Default)."""
    resp = client.post("/api/mcp-profiles/Default/copy", json={"name": "default-copy"},
                       headers={"Origin": "http://testserver"})
    assert resp.status_code == 200, resp.text
    profiles = client.get("/api/mcp-profiles").json()["profiles"]
    copy = next(p for p in profiles if p["name"] == "default-copy")
    assert not copy["is_default"]
    assert copy["has_token"]
