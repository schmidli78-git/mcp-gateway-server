"""Tests für scripts/reset_admin.py (Schritt 4).

Prüft, dass das Skript in tmp_path die Dateien nur bei Bestätigung löscht.
"""

import pytest
from pathlib import Path
import json
import sys

# Skript-Import vorbereiten
sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))


def test_reset_admin_deletes_files(tmp_path, monkeypatch):
    """Skript löscht users.json und sessions.json nur bei Bestätigung 'ja'."""
    # Dateien erstellen
    users_file = tmp_path / "users.json"
    sessions_file = tmp_path / "sessions.json"
    users_file.write_text(json.dumps({"admin": {"password_hash": "test"}}))
    sessions_file.write_text("{}")

    # Pfade über Umgebungsvariablen setzen (portable Auflösung)
    import scripts.reset_admin as reset_admin
    monkeypatch.setenv("MCP_GATEWAY_USERS", str(users_file))
    monkeypatch.setenv("MCP_GATEWAY_SESSION", str(sessions_file))

    # Bestätigung "ja" simulieren
    monkeypatch.setattr("builtins.input", lambda _: "ja")

    # Skript ausführen
    reset_admin.main()

    # Dateien sollten gelöscht sein
    assert not users_file.exists()
    assert not sessions_file.exists()


def test_reset_admin_does_not_delete_on_no(tmp_path, monkeypatch):
    """Skript löscht keine Dateien bei Bestätigung 'nein'."""
    # Dateien erstellen
    users_file = tmp_path / "users.json"
    sessions_file = tmp_path / "sessions.json"
    users_file.write_text(json.dumps({"admin": {"password_hash": "test"}}))
    sessions_file.write_text("{}")

    # Pfade über Umgebungsvariablen setzen (portable Auflösung)
    import scripts.reset_admin as reset_admin
    monkeypatch.setenv("MCP_GATEWAY_USERS", str(users_file))
    monkeypatch.setenv("MCP_GATEWAY_SESSION", str(sessions_file))

    # Bestätigung "nein" simulieren
    monkeypatch.setattr("builtins.input", lambda _: "nein")

    # Skript ausführen
    reset_admin.main()

    # Dateien sollten noch existieren
    assert users_file.exists()
    assert sessions_file.exists()


def test_reset_admin_handles_missing_files(tmp_path, monkeypatch):
    """Skript läuft durch, wenn Dateien nicht existieren."""
    # Dateien erstellen (nur eine)
    users_file = tmp_path / "users.json"
    users_file.write_text(json.dumps({"admin": {"password_hash": "test"}}))

    # Pfade über Umgebungsvariablen setzen (portable Auflösung)
    import scripts.reset_admin as reset_admin
    monkeypatch.setenv("MCP_GATEWAY_USERS", str(users_file))
    monkeypatch.setenv("MCP_GATEWAY_SESSION", str(tmp_path / "sessions.json"))

    # Bestätigung "ja" simulieren
    monkeypatch.setattr("builtins.input", lambda _: "ja")

    # Skript ausführen (sollte nicht fehlschlagen)
    reset_admin.main()

    # users.json sollte gelöscht sein
    assert not users_file.exists()

def test_reset_admin_resolve_paths_env(tmp_path, monkeypatch):
    """resolve_paths löst Pfade über Umgebungsvariablen auf."""
    import scripts.reset_admin as reset_admin
    env = {
        "MCP_GATEWAY_USERS": str(tmp_path / "u.json"),
        "MCP_GATEWAY_SESSION": str(tmp_path / "s.json"),
    }
    users, sessions = reset_admin.resolve_paths(env)
    assert users == tmp_path / "u.json"
    assert sessions == tmp_path / "s.json"


def test_reset_admin_resolve_paths_data_dir(tmp_path):
    """resolve_paths nutzt MCP_GATEWAY_DATA_DIR als Basis."""
    import scripts.reset_admin as reset_admin
    env = {"MCP_GATEWAY_DATA_DIR": str(tmp_path)}
    users, sessions = reset_admin.resolve_paths(env)
    assert users == tmp_path / "users.json"
    assert sessions == tmp_path / "sessions.json"


def test_reset_admin_resolve_paths_default():
    """Ohne Umgebungsvariablen: Installationsverzeichnis (skript-Eltern)."""
    import scripts.reset_admin as reset_admin
    users, sessions = reset_admin.resolve_paths({})
    assert users.name == "users.json"
    assert sessions.name == "sessions.json"
    # Basis ist das Skript-Elternverzeichnis, kein development-spezifischer Pfad
    assert users.parent == reset_admin.DEFAULT_DATA_DIR


def test_reset_admin_main_uses_env(tmp_path, monkeypatch):
    """main() löscht über MCP_GATEWAY_USERS/SESSION (portabel)."""
    import scripts.reset_admin as reset_admin
    users_file = tmp_path / "users.json"
    sessions_file = tmp_path / "sessions.json"
    users_file.write_text("{}")
    sessions_file.write_text("{}")
    monkeypatch.setenv("MCP_GATEWAY_USERS", str(users_file))
    monkeypatch.setenv("MCP_GATEWAY_SESSION", str(sessions_file))
    monkeypatch.setattr("builtins.input", lambda _: "ja")
    rc = reset_admin.main()
    assert rc == 0
    assert not users_file.exists()
    assert not sessions_file.exists()
