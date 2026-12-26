"""
Tests für Session-Verwaltung (Punkt 2).

Run: cd ~/mcp-gateway && .venv/bin/pytest tests/test_sessions.py -v
"""

import json
import time
from unittest.mock import patch
import pytest
from fastapi.testclient import TestClient
from gateway import Gateway, GatewayConfig, build_web_app, hash_password


@pytest.fixture(autouse=True)
def _isolate_paths(tmp_path):
    """Isoliert alle Dateipfade vom echten Projektverzeichnis."""
    cfg_file = tmp_path / "config.json"
    users_file = tmp_path / "users.json"
    users_file.write_text(json.dumps({
        "admin": {"password_hash": hash_password("admin-pass")},
    }))
    sessions_file = tmp_path / "sessions.json"
    tool_state_file = tmp_path / "tool_state.json"
    audit_file = tmp_path / "audit.log"
    with patch("config.CONFIG_PATH", cfg_file), \
         patch("gateway.USERS_PATH", users_file), \
         patch("gateway.SESSION_PATH", sessions_file), \
         patch("gateway.TOOL_STATE_PATH", tool_state_file), \
         patch("gateway.AUDIT_PATH", audit_file):
        yield


def test_expired_sessions_removed_at_startup(tmp_path):
    """Abgelaufene Sessions werden beim Start entfernt."""
    sessions_file = tmp_path / "sessions.json"
    # Erstelle eine Session-Datei mit einer abgelaufenen Session
    expired_session = {
        "token1": {"expiry": time.time() - 1000, "username": "admin"},
        "token2": {"expiry": time.time() + 1000, "username": "admin"},
    }
    sessions_file.write_text(json.dumps(expired_session))
    
    cfg = GatewayConfig()
    cfg.upstreams = []
    gw = Gateway(cfg)
    app = build_web_app(gw)
    
    with TestClient(app) as client:
        # Prüfe, dass die abgelaufene Session entfernt wurde
        # (indirekt: nur gültige Sessions sind in _ACTIVE_SESSIONS)
        from gateway import _ACTIVE_SESSIONS
        assert "token1" not in _ACTIVE_SESSIONS
        assert "token2" in _ACTIVE_SESSIONS


def test_max_10_sessions_per_user(tmp_path):
    """Maximal 10 Sessions pro Benutzer, älteste fliegt raus."""
    users_file = tmp_path / "users.json"
    sessions_file = tmp_path / "sessions.json"
    
    # Erstelle 12 Sessions direkt in der Datei (umgehe den Rate-Limiter)
    sessions_data = {}
    for i in range(12):
        token = f"token{i}"
        sessions_data[token] = {
            "expiry": time.time() + 1000 + i,  # unterschiedliche expiry-Zeiten
            "username": "admin"
        }
    sessions_file.write_text(json.dumps(sessions_data))
    
    cfg = GatewayConfig()
    cfg.upstreams = []
    gw = Gateway(cfg)
    app = build_web_app(gw)
    
    with TestClient(app) as client:
        # Erstelle eine neue Session (die 13. Session)
        client.post("/login", data={"username": "admin", "password": "admin-pass"},
                   headers={"Origin": "http://testserver"})
        
        # Prüfe, dass nur 10 Sessions für admin existieren
        # (die ältesten 2 sollten rausgeflogen sein)
        sessions_data = json.loads(sessions_file.read_text())
        admin_sessions = [token for token, data in sessions_data.items() if data.get("username") == "admin"]
        assert len(admin_sessions) == 10


def test_password_change_invalidates_all_sessions(tmp_path):
    """Beim Passwortwechsel werden alle alten Sessions des Benutzers
    ungültig; stattdessen wird eine neue Auto-Login-Session erstellt."""
    users_file = tmp_path / "users.json"
    sessions_file = tmp_path / "sessions.json"
    
    cfg = GatewayConfig()
    cfg.upstreams = []
    gw = Gateway(cfg)
    app = build_web_app(gw)
    
    with TestClient(app) as client:
        # Login als admin
        client.post("/login", data={"username": "admin", "password": "admin-pass"},
                   headers={"Origin": "http://testserver"})
        
        # Prüfe, dass eine Session existiert
        sessions_data = json.loads(sessions_file.read_text())
        old_tokens = [token for token, data in sessions_data.items() if data.get("username") == "admin"]
        assert len(old_tokens) == 1
        
        # Passwort ändern (Bestätigung serverseitig geprüft)
        resp = client.put("/api/users/admin/password", json={
            "new_password": "New-admin-pass1!",
            "confirm_password": "New-admin-pass1!"
        }, headers={"Origin": "http://testserver"})
        assert resp.status_code == 200
        # Auto-Login: neue Session
        assert resp.json().get("auto_login") is True
        
        # Alte Sessions sind ungültig; nur die neue Auto-Login-Session existiert
        sessions_data = json.loads(sessions_file.read_text())
        admin_tokens = [token for token, data in sessions_data.items() if data.get("username") == "admin"]
        assert len(admin_tokens) == 1
        assert admin_tokens[0] not in old_tokens