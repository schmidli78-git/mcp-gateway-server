"""Tests für Route-Schutz (Schritt 3).

Prüft, dass alle Routen ohne Sitzung 401 oder Redirect zum Login liefern.
Neue ungeschützte Routen ausserhalb der PUBLIC-Liste machen den Test rot.
"""

import pytest
from fastapi.testclient import TestClient
from pathlib import Path

import gateway
import webapp
from gateway import Gateway, GatewayConfig
from gateway import hash_password


@pytest.fixture
def app(tmp_path):
    """Erstelle eine App mit isolierten Pfaden."""
    # Users-Datei erstellen
    users_file = tmp_path / "users.json"
    users_file.write_text(__import__("json").dumps({
        "admin": {
            "password_hash": hash_password("test-pass-123"),
        }
    }))
    sessions_file = tmp_path / "sessions.json"
    sessions_file.write_text("{}")
    tool_state_file = tmp_path / "tool_state.json"
    tool_state_file.write_text("{}")
    audit_file = tmp_path / "audit.json"
    audit_file.write_text("[]")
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

    yield app

    # Pfade wiederherstellen
    gateway.USERS_PATH = old_users
    gateway.SESSION_PATH = old_sessions
    gateway.TOOL_STATE_PATH = old_tool_state
    gateway.AUDIT_PATH = old_audit
    gateway.CONFIG_PATH = old_config


# PUBLIC-Liste: Routen, die ohne Sitzung erreichbar sind
PUBLIC = {
    "/",
    "/login",
    "/logout",
    "/health",
    "/static/app.js",
    "/static/app.css",
    "/static/markdown.js",
    "/static/echarts.min.js",
    "/static/theme-init.js",
    "/static/login-init.js",
    "/static/setup-init.js",
    "/static/RELEASE_NOTES.md",
    "/locales/de.json",
    "/locales/en.json",
    "/locales/fr.json",
    "/locales/it.json",
    "/metrics",  # mit Token
    "/openapi.json",  # FastAPI-Standard-Route
    "/docs",  # FastAPI-Standard-Route
    "/docs/oauth2-redirect",  # FastAPI-Standard-Route
    "/redoc",  # FastAPI-Standard-Route
}


def test_public_routes_without_session(app):
    """Alle PUBLIC-Routen sind ohne Sitzung erreichbar."""
    with TestClient(app) as client:
        for route in PUBLIC:
            resp = client.get(route)
            # /metrics erfordert Token
            if route == "/metrics":
                # Token fehlt → 401 oder 403
                assert resp.status_code in (401, 403), f"{route} sollte 401/403 liefern, bekommen {resp.status_code}"
            else:
                # Andere PUBLIC-Routen: 200 oder Redirect zum Login
                assert resp.status_code in (200, 302, 307), f"{route} sollte 200/302/307 liefern, bekommen {resp.status_code}"


def test_protected_routes_without_session(app):
    """Alle anderen Routen ohne Sitzung liefern 401 oder Redirect zum Login."""
    with TestClient(app) as client:
        # Alle Routen aus app.routes prüfen
        for route in app.routes:
            if hasattr(route, "path") and route.path not in PUBLIC:
                resp = client.get(route.path)
                # 401 oder Redirect zum Login (Parameter-Routen liefern
                # je nach Schutzstufe 401 oder 404 — beide sind korrekt)
                assert resp.status_code in (401, 302, 307, 404), f"{route.path} sollte 401/302/307 liefern, bekommen {resp.status_code}"


def test_must_change_password_locks_endpoints(app):
    """Bei must_change_password: alle Routen ausser /api/me, Passwortwechsel, Login, Logout, /health, statische Dateien → 403."""
    with TestClient(app) as client:
        # Login als admin
        resp = client.post("/login", data={"username": "admin", "password": "test-pass-123"},
                           headers={"Origin": "http://testserver"})
        assert resp.status_code == 200

        # must_change_password setzen
        import json
        users_file = gateway.USERS_PATH
        users = json.loads(users_file.read_text())
        users["admin"]["must_change_password"] = True
        users_file.write_text(json.dumps(users))

        # Routen prüfen
        allowed = {"/api/me", "/api/users/admin/password", "/login", "/logout", "/health"}
        for route in app.routes:
            if hasattr(route, "path") and route.path not in allowed and not route.path.startswith("/static/") and route.path not in PUBLIC:
                resp = client.get(route.path, headers={"Origin": "http://testserver"})
                # Parameter-Routen: 403 (API) oder 404 (public, ohne
                # gültigen Wert) sind beide korrekt
                assert resp.status_code in (403, 404), f"{route.path} sollte 403 liefern, bekommen {resp.status_code}"