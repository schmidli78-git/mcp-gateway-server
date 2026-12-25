"""
Globale Test-Konfiguration.

PBKDF2-Iterationen werden für alle Tests auf 1000 reduziert (schnelle
Tests). Der Produktivwert (600000) bleibt unverändert; genau ein Test
(test_pbkdf2_production_params) prüft die echten Produktionsparameter.

Zusätzlich: autouse-Fixture isoliert ALLE Laufzeitdateien (users.json,
sessions.json, tool_state.json, audit.log, agent_settings.db, config.json,
skills/) in tmp_path. Tests dürfen keine Dateien im Projektordner
lesen oder schreiben.
"""
import json
import pytest
from pathlib import Path
from unittest.mock import patch


@pytest.fixture(autouse=True)
def _fast_pbkdf2(monkeypatch):
    """PBKDF2-Iterationen für alle Tests auf 1000 setzen.

    Produktivwert 600000 bleibt unangetastet — nur Test-Laufzeit.
    Ausnahmen: Tests, die explizit die Produktionsparameter prüfen
    (test_pbkdf2_production_params), setzen den Wert zurück.
    """
    import gateway
    monkeypatch.setattr(gateway, "PBKDF2_ITERATIONS", 1000)


@pytest.fixture(autouse=True)
def _isolate_all_paths(tmp_path, monkeypatch):
    """Isoliert ALLE Laufzeitdateien in tmp_path.

    Patcht:
    - gateway.USERS_PATH, SESSION_PATH, TOOL_STATE_PATH, AUDIT_PATH, CONFIG_PATH
    - config.CONFIG_PATH
    - agent_settings.DB_PATH
    - skills_agent.DB_PATH, SKILLS_DIR

    Legt einen Admin-Benutzer (admin/changeme, must_change_password=False)
    an, damit Tests die Web-UI nutzen können ohne echte Dateien zu berühren.
    """
    import gateway
    import config
    import agent_settings
    import skills_agent

    # --- Pfade in tmp_path ---
    users_file = tmp_path / "users.json"
    sessions_file = tmp_path / "sessions.json"
    tool_state_file = tmp_path / "tool_state.json"
    audit_file = tmp_path / "audit.log"
    config_file = tmp_path / "config.json"
    db_file = tmp_path / "agent_settings.db"
    skills_dir = tmp_path / "skills"
    skills_dir.mkdir(exist_ok=True)

    # --- gateway.py Pfade patchen ---
    monkeypatch.setattr(gateway, "USERS_PATH", users_file)
    monkeypatch.setattr(gateway, "SESSION_PATH", sessions_file)
    monkeypatch.setattr(gateway, "TOOL_STATE_PATH", tool_state_file)
    monkeypatch.setattr(gateway, "AUDIT_PATH", audit_file)
    monkeypatch.setattr(gateway, "CONFIG_PATH", config_file)

    # --- config.py Pfad patchen ---
    monkeypatch.setattr(config, "CONFIG_PATH", config_file)

    # --- agent_settings.py Pfad patchen ---
    monkeypatch.setattr(agent_settings, "DB_PATH", str(db_file))

    # --- skills_agent.py Pfade patchen ---
    monkeypatch.setattr(skills_agent, "DB_PATH", str(db_file))
    monkeypatch.setattr(skills_agent, "SKILLS_DIR", skills_dir)

    # --- Admin-Benutzer anlegen (admin/changeme) ---
    users = {
        "admin": {
            "password_hash": gateway.hash_password("changeme"),
            "must_change_password": False,
        }
    }
    gateway.save_users(users)

    # --- _ACTIVE_SESSIONS und _SESSION_USER zurücksetzen ---
    gateway._ACTIVE_SESSIONS.clear()
    gateway._SESSION_USER.clear()

    yield tmp_path