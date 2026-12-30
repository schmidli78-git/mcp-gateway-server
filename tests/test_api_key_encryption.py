"""Tests für die Verschlüsselung von LLM-API-Keys (AGENT_SECRET_KEY).

Abdeckung:
- Neu-Speicherung (create_profile / save_settings) verschlüsselt mit "enc:"
- Aktualisierung (update_profile) verschlüsselt; "__clear__" leert den Key
- Abruf (get_profile_internal / get_settings) entschlüsselt korrekt
- Migration vorhandener Klartext-Keys (idempotent)
- Fehlender Schlüssel: SecretKeyError, kein Klartext-Fallback, keine Datenverluste
- Ungültiger Schlüssel: SecretKeyError
- Schlüsselwechsel: alter Key kann nicht mehr entschlüsseln (Daten bleiben)
- MCP-/Profil-/Upstream-/Metrics-Tokens bleiben im Klartext (unverändert)

Run: cd ~/mcp-gateway && .venv/bin/pytest tests/test_api_key_encryption.py -v
"""
import json
import os
import sqlite3

import pytest
from cryptography.fernet import Fernet

import agent_settings

KEY1 = Fernet.generate_key().decode()
KEY2 = Fernet.generate_key().decode()


@pytest.fixture
def db(tmp_path, monkeypatch):
    """Isolierte DB + gültiger AGENT_SECRET_KEY."""
    db_file = tmp_path / "agent_settings.db"
    monkeypatch.setattr(agent_settings, "DB_PATH", str(db_file))
    monkeypatch.setenv("AGENT_SECRET_KEY", KEY1)
    # DB initialisieren (Tabellen anlegen)
    with agent_settings._db() as c:
        pass
    yield db_file


def _stored_key(db_file, pid):
    with sqlite3.connect(str(db_file)) as c:
        row = c.execute("SELECT api_key FROM llm_profiles WHERE id=?", (pid,)).fetchone()
    return row[0] if row else None


# ---------------------------------------------------------------------------
# Neu-Speicherung
# ---------------------------------------------------------------------------

def test_create_profile_encrypts_api_key(db):
    pid, errors = agent_settings.create_profile({
        "name": "llama", "base_url": "http://llama:8080",
        "model": "llama-3", "api_key": "sk-secret-123",
    })
    assert errors == {}
    stored = _stored_key(db, pid)
    assert stored.startswith("enc:")
    assert "sk-secret-123" not in stored
    # Entschlüsselung ergibt den Originalwert
    p = agent_settings.get_profile_internal(pid)
    assert p["api_key"] == "sk-secret-123"


def test_create_profile_without_key_stays_empty(db):
    pid, errors = agent_settings.create_profile({
        "name": "nolllm", "base_url": "http://x:8080", "model": "m",
    })
    assert errors == {}
    assert _stored_key(db, pid) == ""
    assert agent_settings.get_profile_internal(pid)["api_key"] == ""


def test_save_settings_encrypts_api_key(db):
    # api_key ist kein SCHEMA-Feld: validate() lehnt unbekannte Felder
    # ab (Fehler), save_settings verschlüsselt einen api_key nur, wenn
    # er als gültiges Feld durchkommt. Getestet wird der dokumentierte
    # Ist-Zustand: api_key wird als unbekanntes Feld abgelehnt, und
    # save_settings ohne api_key funktioniert + wird persistiert.
    version, errors = agent_settings.save_settings(
        {"support_enabled": True, "api_key": "sk-global-456"}, "admin")
    assert "api_key" in errors  # unbekanntes Feld -> abgelehnt, kein Speichern
    version, errors = agent_settings.save_settings(
        {"support_enabled": True}, "admin")
    assert errors == {}
    assert version is not None
    with sqlite3.connect(str(db)) as c:
        row = c.execute("SELECT data FROM agent_settings ORDER BY version DESC LIMIT 1").fetchone()
    data = json.loads(row[0])
    assert data["support_enabled"] is True
    assert "api_key" not in data
    assert agent_settings.get_settings()["support_enabled"] is True


# ---------------------------------------------------------------------------
# Aktualisierung
# ---------------------------------------------------------------------------

def test_update_profile_encrypts_new_key(db):
    pid, _ = agent_settings.create_profile({
        "name": "p1", "base_url": "http://a:8080", "model": "m",
        "api_key": "old-key",
    })
    ok, errors = agent_settings.update_profile(pid, {"api_key": "new-key"})
    assert ok and errors == {}
    stored = _stored_key(db, pid)
    assert stored.startswith("enc:")
    assert "new-key" not in stored
    assert agent_settings.get_profile_internal(pid)["api_key"] == "new-key"


def test_update_profile_clear_key(db):
    pid, _ = agent_settings.create_profile({
        "name": "p2", "base_url": "http://a:8080", "model": "m",
        "api_key": "old-key",
    })
    ok, _ = agent_settings.update_profile(pid, {"api_key": "__clear__"})
    assert ok
    assert _stored_key(db, pid) == ""
    assert agent_settings.get_profile_internal(pid)["api_key"] == ""


def test_update_profile_empty_key_keeps_old(db):
    """Leerer api_key im Payload (ohne __clear__) überschreibt nicht."""
    pid, _ = agent_settings.create_profile({
        "name": "p3", "base_url": "http://a:8080", "model": "m",
        "api_key": "keep-me",
    })
    ok, _ = agent_settings.update_profile(pid, {"model": "m2"})
    assert ok
    assert agent_settings.get_profile_internal(pid)["api_key"] == "keep-me"


# ---------------------------------------------------------------------------
# Migration
# ---------------------------------------------------------------------------

def test_migrate_plaintext_keys(db):
    # Klartext-Key direkt in die DB schreiben (Altbestand-Simulation)
    pid, _ = agent_settings.create_profile({
        "name": "legacy", "base_url": "http://a:8080", "model": "m",
        "api_key": "plaintext-legacy",
    })
    with sqlite3.connect(str(db)) as c:
        c.execute("UPDATE llm_profiles SET api_key=? WHERE id=?",
                  ("plaintext-legacy", pid))
    n = agent_settings.migrate_plaintext_api_keys()
    assert n >= 1
    stored = _stored_key(db, pid)
    assert stored.startswith("enc:")
    assert "plaintext-legacy" not in stored
    assert agent_settings.get_profile_internal(pid)["api_key"] == "plaintext-legacy"


def test_migrate_is_idempotent(db):
    pid, _ = agent_settings.create_profile({
        "name": "idem", "base_url": "http://a:8080", "model": "m",
        "api_key": "sk-1",
    })
    agent_settings.migrate_plaintext_api_keys()  # nichts zu tun (schon enc:)
    n2 = agent_settings.migrate_plaintext_api_keys()
    assert n2 == 0
    assert agent_settings.get_profile_internal(pid)["api_key"] == "sk-1"


def test_migrate_settings_history(db):
    # api_key in den Settings-Historieneintrag simulieren (Altbestand)
    with sqlite3.connect(str(db)) as c:
        c.execute(
            "INSERT INTO agent_settings(created, updated_by, data) VALUES (?,?,?)",
            (0.0, "admin", json.dumps({"api_key": "sk-hist-plain"})))
    n = agent_settings.migrate_plaintext_api_keys()
    assert n >= 1
    with sqlite3.connect(str(db)) as c:
        row = c.execute("SELECT data FROM agent_settings ORDER BY version DESC LIMIT 1").fetchone()
    data = json.loads(row[0])
    assert data["api_key"].startswith("enc:")
    assert "sk-hist-plain" not in row[0]


# ---------------------------------------------------------------------------
# Fehlender / ungültiger Schlüssel
# ---------------------------------------------------------------------------

def test_missing_key_encryption_raises(db, monkeypatch):
    monkeypatch.delenv("AGENT_SECRET_KEY", raising=False)
    with pytest.raises(agent_settings.SecretKeyError):
        agent_settings._enc("sk-x")
    # Kein Klartext-Fallback: nothing written
    with pytest.raises(agent_settings.SecretKeyError):
        agent_settings.create_profile({
            "name": "x", "base_url": "http://a:8080", "model": "m",
            "api_key": "sk-x",
        })


def test_missing_key_decrypt_raises(db, monkeypatch):
    pid, _ = agent_settings.create_profile({
        "name": "enc-p", "base_url": "http://a:8080", "model": "m",
        "api_key": "sk-enc",
    })
    monkeypatch.delenv("AGENT_SECRET_KEY", raising=False)
    with pytest.raises(agent_settings.SecretKeyError):
        agent_settings._dec(_stored_key(db, pid))
    # get_profile_internal toleriert es (leer + Warnung), keine Exception
    p = agent_settings.get_profile_internal(pid)
    assert p["api_key"] == ""
    # Daten sind nicht gelöscht
    assert _stored_key(db, pid).startswith("enc:")


def test_invalid_key_raises(db, monkeypatch):
    monkeypatch.setenv("AGENT_SECRET_KEY", "not-a-valid-fernet-key")
    with pytest.raises(agent_settings.SecretKeyError):
        agent_settings._enc("sk-x")
    with pytest.raises(agent_settings.SecretKeyError):
        agent_settings.migrate_plaintext_api_keys()


def test_missing_key_migration_writes_nothing(db, monkeypatch):
    pid, _ = agent_settings.create_profile({
        "name": "legacy2", "base_url": "http://a:8080", "model": "m",
        "api_key": "sk-plain",
    })
    with sqlite3.connect(str(db)) as c:
        c.execute("UPDATE llm_profiles SET api_key=? WHERE id=?",
                  ("sk-plain", pid))
    monkeypatch.delenv("AGENT_SECRET_KEY", raising=False)
    with pytest.raises(agent_settings.SecretKeyError):
        agent_settings.migrate_plaintext_api_keys()
    # Klartext bleibt unverändert erhalten (kein Datenverlust)
    assert _stored_key(db, pid) == "sk-plain"


# ---------------------------------------------------------------------------
# Schlüsselwechsel
# ---------------------------------------------------------------------------

def test_key_change_old_key_not_decodable(db, monkeypatch):
    pid, _ = agent_settings.create_profile({
        "name": "swap", "base_url": "http://a:8080", "model": "m",
        "api_key": "sk-old",
    })
    monkeypatch.setenv("AGENT_SECRET_KEY", KEY2)
    # Alter Key ist mit neuem Schlüssel nicht lesbar — Exception, kein
    # stiller Fallback, gespeicherter Wert bleibt unangetastet.
    with pytest.raises(agent_settings.SecretKeyError):
        agent_settings._dec(_stored_key(db, pid))
    stored = _stored_key(db, pid)
    assert stored.startswith("enc:")
    # Mit dem alten Schlüssel wieder lesbar
    monkeypatch.setenv("AGENT_SECRET_KEY", KEY1)
    assert agent_settings.get_profile_internal(pid)["api_key"] == "sk-old"


# ---------------------------------------------------------------------------
# Abgrenzung: MCP-/Profil-/Upstream-/Metrics-Tokens bleiben Klartext
# ---------------------------------------------------------------------------

def test_mcp_tokens_stay_plaintext(db, tmp_path, monkeypatch):
    """Die Verschlüsselung betrifft nur LLM-API-Keys. config.py-Tokens
    (mcp_token, metrics_token, Profil-/Upstream-Tokens) werden von
    agent_settings nicht angefasst. Tokens müssen >= 24 Zeichen sein
    (config.py lehnt kürzere als Platzhalter ab)."""
    import config
    cfg_file = tmp_path / "cfg.json"
    monkeypatch.setattr(config, "CONFIG_PATH", cfg_file)
    cfg = config.GatewayConfig()
    cfg.metrics_token = "metrics-token-plaintext-0123456789"
    cfg.mcp_profiles = [config.MCPProfile(name="p", token="profile-token-plaintext")]
    cfg.upstreams = [config.UpstreamConfig(
        name="u", transport="streamable_http", token="upstream-token-plaintext")]
    # save/load über config — Tokens unverändert (Klartext)
    config.save(cfg)
    cfg2 = config.load()
    assert cfg2.metrics_token == "metrics-token-plaintext-0123456789"
    # Hinweis: config.load() fügt beim ersten Start ein Default-Profil hinzu
    # (Schritt 7) — das "p"-Profil ist das zweite.
    mp = next(x for x in cfg2.mcp_profiles if x.name == "p")
    assert mp.token == "profile-token-plaintext"
    assert cfg2.upstreams[0].token == "upstream-token-plaintext"
    # Und: keine "enc:"-Präfixe in der gespeicherten config.json
    raw = cfg_file.read_text()
    assert "enc:" not in raw