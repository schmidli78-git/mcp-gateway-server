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

    # Pfade patchen
    import scripts.reset_admin as reset_admin
    monkeypatch.setattr(reset_admin, "USERS_FILE", users_file)
    monkeypatch.setattr(reset_admin, "SESSIONS_FILE", sessions_file)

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

    # Pfade patchen
    import scripts.reset_admin as reset_admin
    monkeypatch.setattr(reset_admin, "USERS_FILE", users_file)
    monkeypatch.setattr(reset_admin, "SESSIONS_FILE", sessions_file)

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

    # Pfade patchen
    import scripts.reset_admin as reset_admin
    monkeypatch.setattr(reset_admin, "USERS_FILE", users_file)
    monkeypatch.setattr(reset_admin, "SESSIONS_FILE", tmp_path / "sessions.json")

    # Bestätigung "ja" simulieren
    monkeypatch.setattr("builtins.input", lambda _: "ja")

    # Skript ausführen (sollte nicht fehlschlagen)
    reset_admin.main()

    # users.json sollte gelöscht sein
    assert not users_file.exists()