"""
Tests für routes/settings.py — HTTP-API-Tests (nicht interne Funktionen).

Abdeckung: Erfolgsfall, fehlende Anmeldung, ungültige Eingabe, unbekanntes Ziel.
"""
import pytest
from fastapi.testclient import TestClient

from gateway import Gateway, GatewayConfig, build_web_app


@pytest.fixture
def client():
    """TestClient mit Admin-Login (CSRF: Origin-Header nötig)."""
    cfg = GatewayConfig()
    gw = Gateway(cfg)
    app = build_web_app(gw)
    with TestClient(app) as c:
        c.post("/login", data={"username": "admin", "password": "changeme"},
               headers={"Origin": "http://testserver"})
        # Gateway-Referenz für Tests verfügbar machen
        c.app.state.gateway = gw
        yield c


@pytest.fixture
def client_no_auth():
    """TestClient ohne Anmeldung."""
    cfg = GatewayConfig()
    gw = Gateway(cfg)
    app = build_web_app(gw)
    with TestClient(app) as c:
        yield c


def test_settings_get_no_auth(client_no_auth):
    """GET /api/settings ohne Anmeldung → 401."""
    resp = client_no_auth.get("/api/settings")
    assert resp.status_code == 401


def test_settings_get_success(client):
    """GET /api/settings mit Admin → 200, Konfiguration zurückgeben."""
    resp = client.get("/api/settings")
    assert resp.status_code == 200
    data = resp.json()
    assert "host" in data
    assert "port" in data
    assert "trust_proxy" in data
    assert "mcp_allowed_networks" in data
    assert "keepalive_interval" in data
    # stdio-Whitelist (A5)
    assert "stdio_allowed_commands" in data
    assert "stdio_script_dir" in data


def test_settings_update_no_auth(client_no_auth):
    """PUT /api/settings ohne Anmeldung → 401."""
    resp = client_no_auth.put("/api/settings", json={"trust_proxy": True})
    assert resp.status_code == 401


def test_settings_update_trust_proxy(client):
    """PUT /api/settings trust_proxy ändern → 200."""
    resp = client.put("/api/settings", json={"trust_proxy": True},
                      headers={"Origin": "http://testserver"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"] is True
    
    # Überprüfen, ob die Änderung übernommen wurde
    resp = client.get("/api/settings")
    assert resp.json()["trust_proxy"] is True


def test_settings_update_trust_proxy_string_rejected(client):
    """PUT /api/settings trust_proxy als Text → 400."""
    resp = client.put("/api/settings", json={"trust_proxy": "false"},
                      headers={"Origin": "http://testserver"})
    assert resp.status_code == 400
    assert "true oder false" in resp.text


def test_settings_update_trust_proxy_bool_false(client):
    """PUT /api/settings trust_proxy=false (Boolean) → 200."""
    resp = client.put("/api/settings", json={"trust_proxy": False},
                      headers={"Origin": "http://testserver"})
    assert resp.status_code == 200
    assert resp.json()["ok"] is True
    resp = client.get("/api/settings")
    assert resp.json()["trust_proxy"] is False


def test_settings_update_mcp_allowed_networks(client):
    """PUT /api/settings mcp_allowed_networks ändern → 200."""
    resp = client.put("/api/settings", json={"mcp_allowed_networks": ["192.168.1.0/24"]},
                      headers={"Origin": "http://testserver"})
    assert resp.status_code == 200
    
    resp = client.get("/api/settings")
    assert "192.168.1.0/24" in resp.json()["mcp_allowed_networks"]


def test_settings_update_invalid_cidr(client):
    """PUT /api/settings mit ungültiger CIDR → 400."""
    resp = client.put("/api/settings", json={"mcp_allowed_networks": ["invalid-cidr"]},
                      headers={"Origin": "http://testserver"})
    assert resp.status_code == 400
    assert "ungültige CIDR" in resp.text


def test_settings_update_keepalive_interval(client):
    """PUT /api/settings keepalive_interval ändern → 200."""
    resp = client.put("/api/settings", json={"keepalive_interval": 60},
                      headers={"Origin": "http://testserver"})
    assert resp.status_code == 200
    
    resp = client.get("/api/settings")
    assert resp.json()["keepalive_interval"] == 60


def test_settings_update_keepalive_invalid(client):
    """PUT /api/settings keepalive_interval ungültig → 400."""
    resp = client.put("/api/settings", json={"keepalive_interval": 3},
                      headers={"Origin": "http://testserver"})
    assert resp.status_code == 400
    assert "muss zwischen 5 und 600" in resp.text


def test_settings_update_metrics_token(client):
    """PUT /api/settings metrics_token ändern → 200."""
    resp = client.put("/api/settings", json={"metrics_token": "test-token-12345678"},
                      headers={"Origin": "http://testserver"})
    assert resp.status_code == 200
    
    resp = client.get("/api/settings")
    assert resp.json()["has_metrics_token"] is True


def test_settings_update_metrics_token_too_short(client):
    """PUT /api/settings metrics_token zu kurz → 400."""
    resp = client.put("/api/settings", json={"metrics_token": "short"},
                      headers={"Origin": "http://testserver"})
    assert resp.status_code == 400
    assert "mindestens 16 Zeichen" in resp.text


def test_settings_update_regenerate_token_removed(client):
    """Schritt 10: regenerate_token wurde entfernt — PUT ignoriert es (200, kein new_token)."""
    resp = client.put("/api/settings", json={"regenerate_token": True},
                      headers={"Origin": "http://testserver"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"] is True
    assert "new_token" not in data


def test_settings_update_stdio_commands(client):
    """PUT /api/settings stdio_allowed_commands ändern → 200."""
    # Gültiger Pfad zu einem existierenden Programm
    resp = client.put("/api/settings", json={"stdio_allowed_commands": ["/usr/bin/python3"]},
                      headers={"Origin": "http://testserver"})
    assert resp.status_code == 200
    
    resp = client.get("/api/settings")
    assert "/usr/bin/python3" in resp.json()["stdio_allowed_commands"]


def test_settings_update_stdio_command_invalid(client):
    """PUT /api/settings stdio_allowed_commands ungültig → 400."""
    resp = client.put("/api/settings", json={"stdio_allowed_commands": ["/nonexistent/command"]},
                      headers={"Origin": "http://testserver"})
    assert resp.status_code == 400
    assert "existiert nicht" in resp.text


def test_settings_update_stdio_command_relative(client):
    """PUT /api/settings stdio_allowed_commands relativ → 400."""
    resp = client.put("/api/settings", json={"stdio_allowed_commands": ["relative/path"]},
                      headers={"Origin": "http://testserver"})
    assert resp.status_code == 400
    assert "absoluter Pfad" in resp.text


def test_settings_update_stdio_script_dir(client, tmp_path):
    """PUT /api/settings stdio_script_dir ändern → 200."""
    # Gültiges Verzeichnis erstellen
    script_dir = tmp_path / "scripts"
    script_dir.mkdir()
    
    resp = client.put("/api/settings", json={"stdio_script_dir": str(script_dir)},
                      headers={"Origin": "http://testserver"})
    assert resp.status_code == 200
    
    resp = client.get("/api/settings")
    assert resp.json()["stdio_script_dir"] == str(script_dir)


def test_settings_update_stdio_script_dir_invalid(client):
    """PUT /api/settings stdio_script_dir ungültig → 400."""
    resp = client.put("/api/settings", json={"stdio_script_dir": "/nonexistent/dir"},
                      headers={"Origin": "http://testserver"})
    assert resp.status_code == 400
    assert "existiert nicht" in resp.text


def test_settings_update_stdio_script_dir_root(client):
    """PUT /api/settings stdio_script_dir '/' → 400."""
    resp = client.put("/api/settings", json={"stdio_script_dir": "/"},
                      headers={"Origin": "http://testserver"})
    assert resp.status_code == 400
    assert "darf nicht '/' sein" in resp.text


def test_settings_update_rename_profile(client):
    """PUT /api/settings mcp_profile_rename → 200."""
    # Profil anlegen (direkt in der Config)
    from config import MCPProfile
    gateway = client.app.state.gateway
    gateway.config.mcp_profiles = [MCPProfile(name="old", allow=["tool1"])]
    
    # Umbenennen
    resp = client.put("/api/settings", json={"mcp_profile_rename": {"from": "old", "to": "new"}},
                      headers={"Origin": "http://testserver"})
    assert resp.status_code == 200


def test_settings_update_rename_profile_not_found(client):
    """PUT /api/settings mcp_profile_rename unbekanntes Profil → 404."""
    resp = client.put("/api/settings", json={"mcp_profile_rename": {"from": "unknown", "to": "new"}},
                      headers={"Origin": "http://testserver"})
    assert resp.status_code == 404


def test_settings_update_rename_profile_invalid_name(client):
    """PUT /api/settings mcp_profile_rename ungültiger Name → 400."""
    # Profil anlegen (direkt in der Config)
    from config import MCPProfile
    gateway = client.app.state.gateway
    gateway.config.mcp_profiles = [MCPProfile(name="old", allow=["tool1"])]
    
    resp = client.put("/api/settings", json={"mcp_profile_rename": {"from": "old", "to": "invalid name!"}},
                      headers={"Origin": "http://testserver"})
    assert resp.status_code == 400