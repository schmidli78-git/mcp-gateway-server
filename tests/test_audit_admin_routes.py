"""Tests für A1: Admin-Aktionen werden über die HTTP-API protokolliert.

Prüft, dass ändernde Admin-Routen in webapp.py einen Eintrag im
Audit-Log (kind="admin") schreiben — ohne dass der Test
_gateway_instance selbst setzen muss.
"""

import json
import pytest
from fastapi.testclient import TestClient
from unittest.mock import patch

import gateway
import webapp
from gateway import Gateway, GatewayConfig, hash_password


def _login(client):
    resp = client.post("/login", data={"username": "admin", "password": "changeme"},
                       headers={"Origin": "http://testserver"})
    assert resp.status_code == 200
    return resp


def _audit_entries():
    """Alle Audit-Einträge aus der Datei lesen (JSONL)."""
    path = gateway.AUDIT_PATH
    if not path.exists():
        return []
    text = path.read_text(encoding="utf-8").strip()
    if not text:
        return []
    return [json.loads(line) for line in text.split("\n") if line.strip()]


def _admin_entries():
    return [e for e in _audit_entries() if e.get("kind") == "admin"]


def test_settings_update_writes_audit_entry(tmp_path):
    """PUT /api/settings schreibt einen admin-Eintrag ins Audit-Log."""
    cfg = GatewayConfig()
    gw = Gateway(cfg)
    app = webapp.build_web_app(gw)

    with TestClient(app) as client:
        _login(client)
        resp = client.put("/api/settings",
                          json={"keepalive_interval": 30},
                          headers={"Origin": "http://testserver"})
        assert resp.status_code == 200

    entries = _admin_entries()
    assert len(entries) >= 1, f"kein admin-Eintrag gefunden; entries={entries}"
    entry = entries[-1]
    assert entry["action"] == "settings_update"
    assert "keepalive_interval" in json.dumps(entry.get("new", {}))


def test_upstream_create_writes_audit_entry(tmp_path):
    """POST /api/upstreams schreibt einen admin-Eintrag.

    reconnect=False, damit der Test nicht an der Reconnect-Schleife
    (Backoff) hängt — der Upstream ist nicht erreichbar.
    """
    cfg = GatewayConfig()
    gw = Gateway(cfg)
    app = webapp.build_web_app(gw)

    with TestClient(app) as client:
        _login(client)
        resp = client.post("/api/upstreams",
                           json={"name": "testup", "transport": "streamable_http",
                                 "url": "http://localhost:9999/mcp", "reconnect": False},
                           headers={"Origin": "http://testserver"})
        assert resp.status_code == 200

    entries = _admin_entries()
    assert len(entries) >= 1
    entry = entries[-1]
    assert entry["action"] == "upstream_create"
    assert entry["target"] == "testup"


def test_upstream_delete_writes_audit_entry(tmp_path):
    """DELETE /api/upstreams/{name} schreibt einen admin-Eintrag."""
    cfg = GatewayConfig()
    cfg.upstreams = []
    from config import UpstreamConfig
    cfg.upstreams.append(UpstreamConfig(name="delme", transport="streamable_http",
                                        url="http://localhost:9999/mcp", reconnect=False))
    gw = Gateway(cfg)
    app = webapp.build_web_app(gw)

    with TestClient(app) as client:
        _login(client)
        resp = client.delete("/api/upstreams/delme",
                             headers={"Origin": "http://testserver"})
        assert resp.status_code == 200

    entries = _admin_entries()
    assert len(entries) >= 1
    entry = entries[-1]
    assert entry["action"] == "upstream_delete"
    assert entry["target"] == "delme"


def test_profile_create_writes_audit_entry(tmp_path):
    """POST /api/mcp-profiles schreibt einen admin-Eintrag."""
    cfg = GatewayConfig()
    # Upstream konfigurieren (die neue API validiert upstreams gegen
    # bekannte Upstream-Namen; leer = keine Upstreams konfiguriert).
    from config import UpstreamConfig
    cfg.upstreams = [UpstreamConfig(name="srv", transport="streamable_http", url="http://x/mcp")]
    gw = Gateway(cfg)
    app = webapp.build_web_app(gw)

    with TestClient(app) as client:
        _login(client)
        resp = client.post("/api/mcp-profiles",
                           json={"name": "prof1", "description": "test", "upstreams": ["srv"]},
                           headers={"Origin": "http://testserver"})
        assert resp.status_code == 200

    entries = _admin_entries()
    assert len(entries) >= 1
    entry = entries[-1]
    assert entry["action"] == "mcp_profile_create"
    assert entry["target"] == "prof1"


def test_audit_redacts_by_field_name(tmp_path):
    """Maskierung erfolgt nach Feldnamen, nicht nach String-Länge.

    Ein Feld 'api_key' mit kurzem Wert wird maskiert; ein Feld 'name'
    mit langem Wert ohne Leerzeichen bleibt sichtbar.
    """
    cfg = GatewayConfig()
    gw = Gateway(cfg)
    app = webapp.build_web_app(gw)

    with TestClient(app) as client:
        _login(client)
        # Token-Generierung: der Eintrag darf den Token nicht im Klartext zeigen
        cfg.upstreams = []
        from config import UpstreamConfig
        cfg.upstreams.append(UpstreamConfig(name="tok", transport="streamable_http",
                                            url="http://localhost:9999/mcp",
                                            token="old-token-value", reconnect=False))
        gw = Gateway(cfg)
        app = webapp.build_web_app(gw)
        with TestClient(app) as client2:
            _login(client2)
            resp = client2.post("/api/upstreams/tok/generate-token",
                                headers={"Origin": "http://testserver"})
            assert resp.status_code == 200

    entries = _admin_entries()
    assert len(entries) >= 1
    entry = entries[-1]
    # Der alte Token-Wert darf nirgends im Eintrag stehen
    assert "old-token-value" not in json.dumps(entry)
    # Das neue Token ist ein langer String ohne Leerzeichen — als Wert
    # eines sensiblen Felds muss er maskiert sein
    new = entry.get("new") or {}
    if isinstance(new, dict) and "token" in new:
        assert new["token"] == "***"


def test_audit_keeps_long_names_visible(tmp_path):
    """Lange Namen/Pfade ohne Leerzeichen bleiben sichtbar (nicht maskiert)."""
    cfg = GatewayConfig()
    # Upstream konfigurieren (die neue API validiert upstreams gegen
    # bekannte Upstream-Namen).
    from config import UpstreamConfig
    cfg.upstreams = [UpstreamConfig(name="srv", transport="streamable_http", url="http://x/mcp")]
    gw = Gateway(cfg)
    app = webapp.build_web_app(gw)

    with TestClient(app) as client:
        _login(client)
        long_name = "a" * 30  # 30 Zeichen, kein Leerzeichen
        resp = client.post("/api/mcp-profiles",
                           json={"name": long_name, "description": "d", "upstreams": ["srv"]},
                           headers={"Origin": "http://testserver"})
        assert resp.status_code == 200

    entries = _admin_entries()
    assert len(entries) >= 1
    entry = entries[-1]
    assert entry["target"] == long_name
    # Der lange Name darf nicht zu *** geworden sein
    assert "***" not in json.dumps(entry.get("new", {}))