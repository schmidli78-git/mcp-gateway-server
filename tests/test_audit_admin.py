"""Tests für Änderungsprotokoll (Schritt 5).

Prüft, dass audit_admin(action, target, old, new) mit kind="admin" und
bestehender Redaction funktioniert.
"""

import pytest
from fastapi.testclient import TestClient
from pathlib import Path
import json

import gateway
import webapp
from gateway import Gateway, GatewayConfig
from gateway import hash_password


@pytest.fixture
def app(tmp_path):
    """Erstelle eine App mit isolierten Pfaden."""
    # Users-Datei erstellen
    users_file = tmp_path / "users.json"
    users_file.write_text(json.dumps({
        "admin": {
            "password_hash": hash_password("test-pass-123"),
        }
    }))
    sessions_file = tmp_path / "sessions.json"
    sessions_file.write_text("{}")
    tool_state_file = tmp_path / "tool_state.json"
    tool_state_file.write_text("{}")
    audit_file = tmp_path / "audit.json"
    audit_file.write_text("")
    config_file = tmp_path / "config.json"
    config_file.write_text("{}")

    # Pfade patchen
    old_users = gateway.USERS_PATH
    old_sessions = gateway.SESSION_PATH
    old_tool_state = gateway.TOOL_STATE_PATH
    old_audit = gateway.AUDIT_PATH
    old_config = gateway.CONFIG_PATH

    gateway.USERS_PATH = users_file
    gateway.SESSION_PATH = sessions_file
    gateway.TOOL_STATE_PATH = tool_state_file
    gateway.AUDIT_PATH = audit_file
    gateway.CONFIG_PATH = config_file

    cfg = GatewayConfig()
    gw = Gateway(cfg)
    app = webapp.build_web_app(gw)
    
    # Gateway-Instanz für audit_admin setzen
    gateway._gateway_instance = gw

    yield app

    # Pfade wiederherstellen
    gateway.USERS_PATH = old_users
    gateway.SESSION_PATH = old_sessions
    gateway.TOOL_STATE_PATH = old_tool_state
    gateway.AUDIT_PATH = old_audit
    gateway.CONFIG_PATH = old_config


def test_audit_admin_creates_entry(app):
    """audit_admin erstellt einen Eintrag mit kind='admin'."""
    with TestClient(app) as client:
        # Login als admin
        resp = client.post("/login", data={"username": "admin", "password": "test-pass-123"},
                           headers={"Origin": "http://testserver"})
        assert resp.status_code == 200

        # audit_admin aufrufen
        from gateway import audit_admin
        audit_admin("test_action", "test_target", "old_value", "new_value")

        # Queue leeren (schreibt in Datei)
        import gateway as gw_module
        gw_module._gateway_instance._drain_audit_queue()

        # Audit-Log prüfen (JSONL-Format: eine Zeile pro Eintrag)
        audit_file = gateway.AUDIT_PATH
        audit_entries = [json.loads(line) for line in audit_file.read_text().strip().split('\n') if line.strip()]
        assert len(audit_entries) >= 1
        entry = audit_entries[-1]
        assert entry["kind"] == "admin"
        assert entry["action"] == "test_action"
        assert entry["target"] == "test_target"


def test_audit_admin_redacts_tokens(app):
    """audit_admin redigiert Tokens (nicht im Klartext)."""
    with TestClient(app) as client:
        # Login als admin
        resp = client.post("/login", data={"username": "admin", "password": "test-pass-123"},
                           headers={"Origin": "http://testserver"})
        assert resp.status_code == 200

        # audit_admin mit Token aufrufen
        from gateway import audit_admin
        audit_admin("test_action", "test_target", "secret-token-123", "new-token-456")

        # Queue leeren (schreibt in Datei)
        import gateway as gw_module
        gw_module._gateway_instance._drain_audit_queue()

        # Audit-Log prüfen (JSONL-Format: eine Zeile pro Eintrag)
        audit_file = gateway.AUDIT_PATH
        audit_entries = [json.loads(line) for line in audit_file.read_text().strip().split('\n') if line.strip()]
        assert len(audit_entries) >= 1
        entry = audit_entries[-1]
        # Token sollte nicht im Klartext stehen
        assert "secret-token-123" not in str(entry)
        assert "new-token-456" not in str(entry)


def test_audit_admin_one_entry_per_action_group(app):
    """Ein Eintrag pro Aktionsgruppe (Upstream, Profil, Tool, Einstellungen, Passwort, Login)."""
    with TestClient(app) as client:
        # Login als admin
        resp = client.post("/login", data={"username": "admin", "password": "test-pass-123"},
                           headers={"Origin": "http://testserver"})
        assert resp.status_code == 200

        from gateway import audit_admin

        # Verschiedene Aktionen
        audit_admin("upstream_create", "test_upstream", None, {"name": "test"})
        audit_admin("profile_update", "test_profile", {"old": 1}, {"new": 2})
        audit_admin("tool_state_change", "test_tool", "active", "disabled")
        audit_admin("settings_save", "config", {}, {"key": "value"})
        audit_admin("password_change", "admin", None, None)
        audit_admin("login_failed", "admin", None, None)

        # Queue leeren (schreibt in Datei)
        import gateway as gw_module
        gw_module._gateway_instance._drain_audit_queue()

        # Audit-Log prüfen (JSONL-Format: eine Zeile pro Eintrag)
        audit_file = gateway.AUDIT_PATH
        audit_entries = [json.loads(line) for line in audit_file.read_text().strip().split('\n') if line.strip()]
        assert len(audit_entries) >= 6

        # Jeder Eintrag sollte kind="admin" haben
        for entry in audit_entries:
            assert entry["kind"] == "admin"