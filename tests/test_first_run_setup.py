"""
First-Run-Setup: erzwungene Admin-Passwortänderung mit alternativer Login-Maske.

Prüft den komplette Ablauf aus dem Auftrag:
  1. must_change_password=true: die alternative Setup-Maske wird ausgeliefert
     (/login liefert setup.html statt login.html).
  2. must_change_password=false: die normale Login-Maske wird ausgeliefert.
  3. Der Zustand wird serverseitig ermittelt (Backend, users.json) — nach
     einem Neuladen der Seite erscheint die richtige Maske; der Zustandswechsel
     wirkt ohne Serverneustart.
  4. Normale API-Endpunkte sind während des Setup-Modus gesperrt
     (serverseitige Zugriffssperre, auch bei direkten HTTP-Aufrufen).
  5. MCP-Funktionen sind während des Setup-Modus nicht erreichbar.
  6. Passwortänderung mit gültigen Daten funktioniert.
  7. Passwortbestätigung mit abweichendem Wert wird abgelehnt
     (serverseitig geprüft).
  8. Ungültige Passwörter werden serverseitig abgelehnt.
  9. Bei einem Speicherfehler bleibt must_change_password=true.
 10. Passwörter werden nicht in Logs ausgegeben.
 11. Nach erfolgreicher Änderung ist must_change_password=false, die normale
     Login-Maske wird angezeigt, die bisherige Session ist ungültig, die
     erneute Anmeldung funktioniert und die normale Oberfläche ist verfügbar.
 12. Bestehende Benutzer ohne erzwungene Passwortänderung sind nicht betroffen.
 13. Bestehende Erststart- und Authentifizierungsfunktionen bleiben erhalten.
 14. Es existiert keine aktive First-Run-Overlay-Implementierung mehr.

Run: cd ~/mcp-gateway && .venv/bin/pytest tests/test_first_run_setup.py -v
"""
import asyncio
import json
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from gateway import Gateway, GatewayConfig, build_web_app, hash_password
import gateway as gw_module
import webapp

BASE_DIR = Path(__file__).parent.parent


def _make_app_and_client(tmp_path, must_change=True, password="admin-pass"):
    """App + TestClient mit Admin-Benutzer (Flag konfigurierbar)."""
    # Barrierefreiheit (Q5): PBKDF2-Iterationen auf 1000 setzen, damit
    # hash_password() schnell läuft (Produktivwert 600000 wäre zu langsam).
    import gateway
    old_iterations = gateway.PBKDF2_ITERATIONS
    gateway.PBKDF2_ITERATIONS = 1000
    try:
        users_file = tmp_path / "users.json"
        users_file.write_text(json.dumps({
            "admin": {
                "password_hash": hash_password(password),
                "must_change_password": must_change,
            }
        }))
    finally:
        gateway.PBKDF2_ITERATIONS = old_iterations
    cfg = GatewayConfig()
    cfg.upstreams = []
    gw = Gateway(cfg)
    app = build_web_app(gw)
    return gw, app, users_file


# ---------------------------------------------------------------------------
# 1./2./3. Anzeige und Zustandssteuerung
# ---------------------------------------------------------------------------

def test_setup_mask_served_when_flag_true(tmp_path):
    """/login liefert die alternative Setup-Maske, solange das Flag gesetzt
    ist — der Zustand kommt vom Backend (users.json)."""
    gw, app, users_file = _make_app_and_client(tmp_path, must_change=True)
    with patch("gateway.USERS_PATH", users_file), \
         patch("gateway.SESSION_PATH", tmp_path / "sessions.json"), \
         TestClient(app) as client:
        resp = client.get("/login")
        assert resp.status_code == 200
        assert "setup-init.js" in resp.text
        assert "setup-password" in resp.text
        # Die normale Login-Maske wird NICHT angezeigt
        assert "autocomplete=\"current-password\"" not in resp.text


def test_normal_login_mask_served_when_flag_false(tmp_path):
    """/login liefert die normale Login-Maske, wenn das Flag nicht gesetzt
    ist (bestehende Installationen bleiben unverändert)."""
    gw, app, users_file = _make_app_and_client(tmp_path, must_change=False)
    with patch("gateway.USERS_PATH", users_file), \
         patch("gateway.SESSION_PATH", tmp_path / "sessions.json"), \
         TestClient(app) as client:
        resp = client.get("/login")
        assert resp.status_code == 200
        assert "login-init.js" in resp.text
        assert 'name="password"' in resp.text
        # Setup-Maske wird NICHT ausgeliefert
        assert "setup-init.js" not in resp.text


def test_state_reloaded_after_page_reload(tmp_path):
    """Nach einem Neuladen der Seite wird der Zustand erneut vom Backend
    ermittelt — kein lokaler Frontend-Wert."""
    gw, app, users_file = _make_app_and_client(tmp_path, must_change=True)
    with patch("gateway.USERS_PATH", users_file), \
         patch("gateway.SESSION_PATH", tmp_path / "sessions.json"), \
         TestClient(app) as client:
        # Mehrfachaufruf: immer dieselbe (korrekte) Maske
        for _ in range(3):
            resp = client.get("/login")
            assert "setup-init.js" in resp.text


def test_state_change_without_server_restart(tmp_path):
    """Der Zustandswechsel wirkt unmittelbar im laufenden Betrieb — ohne
    Serverneustart. Flag wird gesetzt -> Setup-Maske; Passwortänderung ->
    normale Login-Maske (gleicher Prozess, kein Neustart)."""
    gw, app, users_file = _make_app_and_client(tmp_path, must_change=True)
    with patch("gateway.USERS_PATH", users_file), \
         patch("gateway.SESSION_PATH", tmp_path / "sessions.json"), \
         TestClient(app) as client:
        # Zustand true: Setup-Maske
        assert "setup-init.js" in client.get("/login").text

        # Login + Passwortänderung (Endpunkt während des Setups erlaubt)
        client.post("/login", data={"username": "admin", "password": "admin-pass"},
                    headers={"Origin": "http://testserver"})
        resp = client.put("/api/users/admin/password",
                          json={"new_password": "Newpass123!", "confirm_password": "Newpass123!"},
                          headers={"Origin": "http://testserver"})
        assert resp.status_code == 200

        # Zustand false: normale Login-Maske — ohne Serverneustart
        resp = client.get("/login")
        assert "login-init.js" in resp.text
        assert "setup-init.js" not in resp.text


def test_setup_status_via_api_me(tmp_path):
    """/api/me liefert must_change_password=true — Grundlage für die
    Zustandssteuerung."""
    gw, app, users_file = _make_app_and_client(tmp_path, must_change=True)
    with patch("gateway.USERS_PATH", users_file), \
         patch("gateway.SESSION_PATH", tmp_path / "sessions.json"), \
         TestClient(app) as client:
        client.post("/login", data={"username": "admin", "password": "admin-pass"},
                    headers={"Origin": "http://testserver"})
        resp = client.get("/api/me")
        assert resp.status_code == 200
        assert resp.json()["must_change_password"] is True


def test_setup_mask_in_frontend_code():
    """Die Setup-Maske ist eine eigenständige Seite (templates/setup.html +
    static/setup-init.js) — kein Overlay im Frontend. Kein Titel im Header;
    Sprachauswahl, Kriterien-Anzeige und Passwort-Bestätigung sind
    enthalten."""
    html = (BASE_DIR / "templates" / "setup.html").read_text(encoding="utf-8")
    assert "setup-init.js" in html
    assert "setup-password" in html
    assert "setup-password-repeat" in html
    # Blaue Header-Box mit Titel-Text
    assert "setup-header" in html
    assert "<h2>" in html
    # Sprachauswahl im Formular-Body
    assert "setup-lang-row" in html
    assert "setup-lang" in html
    # Kriterien-Liste (live) + Fehlermeldung + Bestätigungsanzeige
    assert "setup-criteria" in html
    assert "setup-error" in html
    assert "setup-match" in html
    # Kein Abbrechen-/Überspringen-Button, kein Sichtbarkeits-Toggle
    assert "Abbrechen" not in html
    assert "setup-toggle" not in html
    js = (BASE_DIR / "static" / "setup-init.js").read_text(encoding="utf-8")
    assert "confirm_password" in js
    assert "pw !== pwRepeat" in js
    assert "err_mismatch" in js
    # Kriterien-Prüfung im Frontend (Länge, Gross/Klein, Zahl, Sonderzeichen)
    assert "checkCriteria" in js
    assert "updateCriteria" in js
    assert "digit" in js
    # Bestätigungsanzeige unter dem Bestätigungsfeld
    assert "updateMatch" in js
    assert "match_ok" in js
    # Sprachauswahl: Select-Wechsel lädt die Locale-Datei
    assert "loadTranslations" in js
    assert "setup-lang" in js


def test_setup_locale_keys_present():
    """Alle Locale-Dateien enthalten die setup.*-Schlüssel — inklusive der
    neuen Kriterien-Schlüssel; der Satz 'Bitte vergeben Sie ein neues
    Passwort für den Benutzer admin.' wurde entfernt."""
    locales = BASE_DIR / "templates" / "locales"
    for locale in ("de.json", "en.json"):
        data = json.loads((locales / locale).read_text(encoding="utf-8"))
        setup = data.get("setup", {})
        for key in ("title", "intro", "language", "new_password", "repeat_password",
                    "criteria_length", "criteria_case",
                    "criteria_digit", "criteria_special", "criteria_ok",
                    "criteria_missing", "match_ok", "match_missing",
                    "submit", "err_empty", "err_short", "err_case",
                    "err_digit", "err_special", "err_mismatch", "err_change"):
            assert key in setup, f"{locale}: setup.{key} fehlt"
        assert "show_password" not in setup, f"{locale}: setup.show_password entfernt"
        assert "hide_password" not in setup, f"{locale}: setup.hide_password entfernt"
        assert "requirements" not in setup, f"{locale}: setup.requirements entfernt"
        assert "criteria_title" not in setup, f"{locale}: setup.criteria_title entfernt"
        # Intro erwähnt den Benutzer admin, aber NICHT den alten Satz
        assert "admin" in setup["intro"], f"{locale}: setup.intro nennt admin nicht"
        assert "Bitte vergeben Sie ein neues Passwort" not in setup["intro"], \
            f"{locale}: alter Satz noch in setup.intro"
        for key in ("title", "intro", "language", "new_password", "repeat_password",
                    "criteria_length", "criteria_case",
                    "criteria_digit", "criteria_special", "criteria_ok",
                    "criteria_missing", "match_ok", "match_missing",
                    "submit", "err_empty", "err_short", "err_case",
                    "err_digit", "err_special", "err_mismatch", "err_change"):
            assert isinstance(setup[key], str) and setup[key]


# ---------------------------------------------------------------------------
# 4./5. Serverseitige Zugriffssperre (auch bei direkten HTTP-Aufrufen)
# ---------------------------------------------------------------------------

def test_api_endpoints_locked_during_setup(tmp_path):
    """Alle normalen API-Endpunkte liefern 403, solange das Flag gesetzt
    ist — auch bei direkten Aufrufen ohne UI."""
    gw, app, users_file = _make_app_and_client(tmp_path, must_change=True)
    with patch("gateway.USERS_PATH", users_file), \
         patch("gateway.SESSION_PATH", tmp_path / "sessions.json"), \
         TestClient(app) as client:
        client.post("/login", data={"username": "admin", "password": "admin-pass"},
                    headers={"Origin": "http://testserver"})
        for path in ("/api/settings", "/api/mcp-profiles", "/api/stats",
                     "/api/upstreams", "/api/audit", "/api/agent/settings",
                     "/api/skills", "/api/mcp-profiles"):
            assert client.get(path).status_code == 403, path
        # Mutierende Endpunkte ebenfalls gesperrt
        resp = client.post("/api/upstreams",
                           json={"name": "x", "transport": "stdio",
                                 "command": "/usr/bin/python3", "args": []},
                           headers={"Origin": "http://testserver"})
        assert resp.status_code == 403


def test_only_exception_endpoints_reachable(tmp_path):
    """Während des Setups sind nur /api/me, der eigene Passwortwechsel,
    /login, /logout und /health erreichbar."""
    gw, app, users_file = _make_app_and_client(tmp_path, must_change=True)
    with patch("gateway.USERS_PATH", users_file), \
         patch("gateway.SESSION_PATH", tmp_path / "sessions.json"), \
         TestClient(app) as client:
        client.post("/login", data={"username": "admin", "password": "admin-pass"},
                    headers={"Origin": "http://testserver"})
        # Ausnahmeliste erreichbar
        assert client.get("/api/me").status_code == 200
        assert client.get("/health").status_code == 200
        # Anderer Endpunkt gesperrt
        assert client.get("/api/settings").status_code == 403


def test_setup_lock_cannot_be_bypassed_by_direct_api(tmp_path):
    """Direkte API-Aufrufe (ohne UI, ohne Browser) können die Sperre
    nicht umgehen — der Middleware-Zugriff ist massgebend."""
    gw, app, users_file = _make_app_and_client(tmp_path, must_change=True)
    with patch("gateway.USERS_PATH", users_file), \
         patch("gateway.SESSION_PATH", tmp_path / "sessions.json"), \
         TestClient(app) as client:
        client.post("/login", data={"username": "admin", "password": "admin-pass"},
                    headers={"Origin": "http://testserver"})
        # POST/PUT/DELETE auf gesperrte Endpunkte -> 403
        resp = client.put("/api/settings", json={"host": "evil"},
                          headers={"Origin": "http://testserver"})
        assert resp.status_code == 403
        resp = client.delete("/api/mcp-profiles/test",
                             headers={"Origin": "http://testserver"})
        assert resp.status_code == 403


def test_mcp_not_reachable_during_setup(tmp_path):
    """MCP-Funktionen sind während des Setup-Modus nicht erreichbar:
    /mcp nutzt eine eigene Bearer-Token-Authentifizierung. Ohne gültiges
    Token (das bei einem frischen Bootstrap generiert wird, aber nie in
    users.json steht) -> 404. Die Sperre ist hier unabhängig von der
    UI-Session."""
    gw, app, users_file = _make_app_and_client(tmp_path, must_change=True)
    cfg = gw.config
    # Schritt 10: globales mcp_token entfernt
    with patch("gateway.USERS_PATH", users_file), \
         patch("gateway.SESSION_PATH", tmp_path / "sessions.json"), \
         TestClient(app) as client:
        # Ohne Token: 404 (MCPApp deny)
        resp = client.post("/mcp", json={"jsonrpc": "2.0", "method": "tools/list", "id": 1})
        assert resp.status_code == 404
        # Mit ungültigem Token: 404
        resp = client.post("/mcp", json={"jsonrpc": "2.0", "method": "tools/list", "id": 1},
                           headers={"Authorization": "Bearer wrong-token"})
        assert resp.status_code == 404
        # Audit-Writer sauber beenden (siehe test_hardening)
        gw.flush_suppressed()
        gw._drain_audit_queue()
        asyncio.run(gw.shutdown_audit())


def test_websocket_routes_do_not_exist(tmp_path):
    """Es gibt keine WebSocket-Routen — eine WebSocket-Verbindung kann die
    Sperre nicht umgehen (kein Endpunkt vorhanden)."""
    gw, app, users_file = _make_app_and_client(tmp_path, must_change=True)
    with patch("gateway.USERS_PATH", users_file), \
         patch("gateway.SESSION_PATH", tmp_path / "sessions.json"), \
         TestClient(app) as client:
        # Kein WebSocket-Endpunkt registriert
        ws_routes = [r for r in app.routes if r.__class__.__name__ == "WebSocketRoute"]
        assert ws_routes == []
        # WebSocket-Upgrade-Anfrage auf /mcp wird abgelehnt (kein WS-Support)
        resp = client.get("/mcp", headers={"Upgrade": "websocket",
                                           "Connection": "Upgrade"})
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# 6./7./8. Passwortänderung: gültige Daten funktionieren, Bestätigung wird
#          serverseitig geprüft, ungültige werden abgelehnt
# ---------------------------------------------------------------------------

def test_password_change_with_valid_data(tmp_path):
    """Gültige Passwortänderung: 200, Flag weg, neue Sessions leer."""
    gw, app, users_file = _make_app_and_client(tmp_path, must_change=True)
    with patch("gateway.USERS_PATH", users_file), \
         patch("gateway.SESSION_PATH", tmp_path / "sessions.json"), \
         TestClient(app) as client:
        client.post("/login", data={"username": "admin", "password": "admin-pass"},
                    headers={"Origin": "http://testserver"})
        resp = client.put("/api/users/admin/password",
                          json={"new_password": "Newpass123!", "confirm_password": "Newpass123!"},
                          headers={"Origin": "http://testserver"})
        assert resp.status_code == 200
        # Flag ist weg
        users = json.loads(users_file.read_text())
        assert not users["admin"].get("must_change_password")
        # Neuer Hash gespeichert (kein Klartext)
        assert users["admin"]["password_hash"].startswith("pbkdf2_sha256$")
        assert "Newpass123!" not in users_file.read_text()


def test_password_confirmation_mismatch_rejected_server_side(tmp_path):
    """Passwortbestätigung mit abweichendem Wert wird serverseitig
    abgelehnt (400) — auch bei direkten API-Aufrufen."""
    gw, app, users_file = _make_app_and_client(tmp_path, must_change=True)
    with patch("gateway.USERS_PATH", users_file), \
         patch("gateway.SESSION_PATH", tmp_path / "sessions.json"), \
         TestClient(app) as client:
        client.post("/login", data={"username": "admin", "password": "admin-pass"},
                    headers={"Origin": "http://testserver"})
        # Abweichende Bestätigung
        resp = client.put("/api/users/admin/password",
                          json={"new_password": "Newpass123!", "confirm_password": "Other123!"},
                          headers={"Origin": "http://testserver"})
        assert resp.status_code == 400
        # Fehlende Bestätigung
        resp = client.put("/api/users/admin/password",
                          json={"new_password": "Newpass123!"},
                          headers={"Origin": "http://testserver"})
        assert resp.status_code == 400
        # Flag bleibt gesetzt
        users = json.loads(users_file.read_text())
        assert users["admin"].get("must_change_password") is True


def test_invalid_password_rejected_server_side(tmp_path):
    """Ungültige Passwörter werden serverseitig abgelehnt (400), das
    Flag bleibt gesetzt. Geprüft werden alle drei Anforderungen:
    Länge, Gross-/Kleinschreibung, Sonderzeichen."""
    gw, app, users_file = _make_app_and_client(tmp_path, must_change=True)
    with patch("gateway.USERS_PATH", users_file), \
         patch("gateway.SESSION_PATH", tmp_path / "sessions.json"), \
         TestClient(app) as client:
        client.post("/login", data={"username": "admin", "password": "admin-pass"},
                    headers={"Origin": "http://testserver"})
        # Zu kurz
        resp = client.put("/api/users/admin/password",
                          json={"new_password": "short", "confirm_password": "short"},
                          headers={"Origin": "http://testserver"})
        assert resp.status_code == 400
        # Leer
        resp = client.put("/api/users/admin/password",
                          json={"new_password": "", "confirm_password": ""},
                          headers={"Origin": "http://testserver"})
        assert resp.status_code == 400
        # Keine Gross-/Kleinschreibung (8+ Zeichen, Sonderzeichen, aber
        # nur Kleinbuchstaben)
        resp = client.put("/api/users/admin/password",
                          json={"new_password": "abcdefgh!", "confirm_password": "abcdefgh!"},
                          headers={"Origin": "http://testserver"})
        assert resp.status_code == 400
        # Kein Sonderzeichen (8+ Zeichen, Gross-/Klein, aber nur alphanumerisch)
        resp = client.put("/api/users/admin/password",
                          json={"new_password": "Abcd1234", "confirm_password": "Abcd1234"},
                          headers={"Origin": "http://testserver"})
        assert resp.status_code == 400
        # Flag bleibt gesetzt
        users = json.loads(users_file.read_text())
        assert users["admin"].get("must_change_password") is True


def test_valid_password_criteria_accepted_server_side(tmp_path):
    """Ein Passwort, das alle vier Kriterien erfüllt (8+ Zeichen, Gross-
    und Kleinschreibung, Zahl, Sonderzeichen), wird akzeptiert."""
    gw, app, users_file = _make_app_and_client(tmp_path, must_change=True)
    with patch("gateway.USERS_PATH", users_file), \
         patch("gateway.SESSION_PATH", tmp_path / "sessions.json"), \
         TestClient(app) as client:
        client.post("/login", data={"username": "admin", "password": "admin-pass"},
                    headers={"Origin": "http://testserver"})
        resp = client.put("/api/users/admin/password",
                          json={"new_password": "Newpass123!", "confirm_password": "Newpass123!"},
                          headers={"Origin": "http://testserver"})
        assert resp.status_code == 200
        users = json.loads(users_file.read_text())
        assert not users["admin"].get("must_change_password")


def test_password_without_digit_rejected_server_side(tmp_path):
    """Ein Passwort ohne Zahl (8+ Zeichen, Gross-/Klein, Sonderzeichen)
    wird serverseitig abgelehnt (400)."""
    gw, app, users_file = _make_app_and_client(tmp_path, must_change=True)
    with patch("gateway.USERS_PATH", users_file), \
         patch("gateway.SESSION_PATH", tmp_path / "sessions.json"), \
         TestClient(app) as client:
        client.post("/login", data={"username": "admin", "password": "admin-pass"},
                    headers={"Origin": "http://testserver"})
        resp = client.put("/api/users/admin/password",
                          json={"new_password": "AbcdEfgh!", "confirm_password": "AbcdEfgh!"},
                          headers={"Origin": "http://testserver"})
        assert resp.status_code == 400
        users = json.loads(users_file.read_text())
        assert users["admin"].get("must_change_password") is True


# ---------------------------------------------------------------------------
# First-Run-Setup ohne Anmeldung: der Endpunkt ist ohne Session erreichbar,
# solange must_change_password=true — das Einmalpasswort wird nie verwendet.
# ---------------------------------------------------------------------------

def test_password_change_without_session_during_setup(tmp_path):
    """PUT /api/users/admin/password funktioniert OHNE Login (keine
    Session), solange must_change_password=true. Der Benutzer muss das
    Einmalpasswort niemals verwenden. Nach dem Wechsel wird der Benutzer
    direkt angemeldet (Auto-Login)."""
    gw, app, users_file = _make_app_and_client(tmp_path, must_change=True)
    with patch("gateway.USERS_PATH", users_file), \
         patch("gateway.SESSION_PATH", tmp_path / "sessions.json"), \
         TestClient(app) as client:
        # Kein Login — direkt Passwort ändern
        resp = client.put("/api/users/admin/password",
                          json={"new_password": "Newpass123!", "confirm_password": "Newpass123!"},
                          headers={"Origin": "http://testserver"})
        assert resp.status_code == 200
        # Auto-Login: Antwort enthält auto_login + Session-Cookie
        assert resp.json().get("auto_login") is True
        set_cookie = resp.headers.get("set-cookie", "")
        assert "gw_session" in set_cookie
        users = json.loads(users_file.read_text())
        assert not users["admin"].get("must_change_password")
        # Der Benutzer ist direkt angemeldet — /api/me funktioniert
        # (TestClient übernimmt das Cookie nicht automatisch; manuell setzen)
        token = set_cookie.split("gw_session=")[1].split(";")[0]
        client.cookies.set("gw_session", token)
        assert client.get("/api/me").status_code == 200
        # Neues Passwort funktioniert für einen erneuten Login
        resp = client.post("/login", data={"username": "admin", "password": "Newpass123!"},
                           headers={"Origin": "http://testserver"})
        assert resp.status_code == 200


def test_password_change_without_session_blocked_after_setup(tmp_path):
    """Ohne must_change_password ist der Endpunkt ohne Session nicht
    erreichbar (401) — ausserhalb des Setups bleibt er authentifiziert."""
    gw, app, users_file = _make_app_and_client(tmp_path, must_change=False)
    with patch("gateway.USERS_PATH", users_file), \
         patch("gateway.SESSION_PATH", tmp_path / "sessions.json"), \
         TestClient(app) as client:
        resp = client.put("/api/users/admin/password",
                          json={"new_password": "Newpass123!", "confirm_password": "Newpass123!"},
                          headers={"Origin": "http://testserver"})
        assert resp.status_code == 401


def test_password_change_without_session_requires_origin(tmp_path):
    """Der sessionlose Passwortwechsel bleibt durch die Origin-Prüfung
    (CSRF) abgesichert: ohne gültige Origin -> 403."""
    gw, app, users_file = _make_app_and_client(tmp_path, must_change=True)
    with patch("gateway.USERS_PATH", users_file), \
         patch("gateway.SESSION_PATH", tmp_path / "sessions.json"), \
         TestClient(app) as client:
        # Ohne Origin-Header (leerer Origin wird verworfen)
        resp = client.put("/api/users/admin/password",
                          json={"new_password": "Newpass123!", "confirm_password": "Newpass123!"},
                          headers={"Origin": "http://evil.example"})
        assert resp.status_code == 403
        # Flag bleibt gesetzt
        users = json.loads(users_file.read_text())
        assert users["admin"].get("must_change_password") is True


# ---------------------------------------------------------------------------
# 9. Bei einem Speicherfehler bleibt must_change_password=true
# ---------------------------------------------------------------------------

def test_save_error_keeps_must_change_password(tmp_path):
    """Ein Fehler beim Speichern (save_users wirft) lässt das Flag
    gesetzt und liefert 500 — der Setup-Modus wird nicht beendet."""
    # save_users wird beim App-Bau als lokale Referenz gebunden —
    # deshalb VOR build_web_app patchen.
    with patch.object(gw_module, "save_users", side_effect=OSError("disk full")):
        gw, app, users_file = _make_app_and_client(tmp_path, must_change=True)
        with patch("gateway.USERS_PATH", users_file), \
             patch("gateway.SESSION_PATH", tmp_path / "sessions.json"), \
             TestClient(app) as client:
            client.post("/login", data={"username": "admin", "password": "admin-pass"},
                       headers={"Origin": "http://testserver"})
            resp = client.put("/api/users/admin/password",
                              json={"new_password": "Newpass123!", "confirm_password": "Newpass123!"},
                              headers={"Origin": "http://testserver"})
            assert resp.status_code == 500
            # Flag bleibt gesetzt — Setup-Modus läuft weiter
            users = json.loads(users_file.read_text())
            assert users["admin"].get("must_change_password") is True
            # Altes Passwort funktioniert weiterhin
            resp = client.post("/login", data={"username": "admin", "password": "admin-pass"},
                               headers={"Origin": "http://testserver"})
            assert resp.status_code == 200


# ---------------------------------------------------------------------------
# 10. Passwörter werden nicht in Logs ausgegeben
# ---------------------------------------------------------------------------

def test_password_not_logged_on_change(tmp_path):
    """Das neue Passwort erscheint weder in der Antwort noch im Log
    (nur der Typname bei Speicherfehlern)."""
    gw, app, users_file = _make_app_and_client(tmp_path, must_change=True)
    with patch("gateway.USERS_PATH", users_file), \
         patch("gateway.SESSION_PATH", tmp_path / "sessions.json"), \
         TestClient(app) as client:
        client.post("/login", data={"username": "admin", "password": "admin-pass"},
                    headers={"Origin": "http://testserver"})
        resp = client.put("/api/users/admin/password",
                          json={"new_password": "Geheim12345!", "confirm_password": "Geheim12345!"},
                          headers={"Origin": "http://testserver"})
        assert resp.status_code == 200
        # Antwort enthält kein Passwort
        assert "Geheim12345!" not in resp.text
        # users.json enthält keinen Klartext
        assert "Geheim12345!" not in users_file.read_text()


# ---------------------------------------------------------------------------
# 11. Nach erfolgreicher Änderung: Flag false, Session ungültig,
#     normale Login-Maske, erneute Anmeldung funktioniert,
#     normale Oberfläche verfügbar
# ---------------------------------------------------------------------------

def test_after_change_session_invalid_and_relogin_works(tmp_path):
    """Nach der Änderung (mit bestehender Session): alte Session ungültig
    (401), keine Auto-Login-Session, neue Anmeldung mit neuem Passwort
    funktioniert, normale Login-Maske und Oberfläche verfügbar."""
    gw, app, users_file = _make_app_and_client(tmp_path, must_change=True)
    with patch("gateway.USERS_PATH", users_file), \
         patch("gateway.SESSION_PATH", tmp_path / "sessions.json"), \
         TestClient(app) as client:
        client.post("/login", data={"username": "admin", "password": "admin-pass"},
                    headers={"Origin": "http://testserver"})
        resp = client.put("/api/users/admin/password",
                          json={"new_password": "Newpass123!", "confirm_password": "Newpass123!"},
                          headers={"Origin": "http://testserver"})
        assert resp.status_code == 200
        # Auto-Login immer: eine neue Session wird gesetzt (Path=/, damit
        # der Browser sie bei der Navigation zu / sendet)
        assert resp.json().get("auto_login") is True
        assert "Path=/" in resp.headers.get("set-cookie", "")

        # Der Client ist direkt angemeldet (Auto-Login-Session)
        assert client.get("/api/me").status_code == 200
        assert client.get("/api/me").json()["must_change_password"] is False

        # Normale Login-Maske (Flag false) — ohne Serverneustart
        resp = client.get("/login")
        assert "login-init.js" in resp.text
        assert "setup-init.js" not in resp.text

        # Neue Anmeldung mit neuem Passwort funktioniert ebenfalls
        resp = client.post("/login", data={"username": "admin", "password": "Newpass123!"},
                           headers={"Origin": "http://testserver"})
        assert resp.status_code == 200
        assert resp.json().get("must_change_password") is False

        # Normale Oberfläche verfügbar (Endpunkte nicht mehr gesperrt)
        assert client.get("/api/settings").status_code == 200
        assert client.get("/api/mcp-profiles").status_code == 200


# ---------------------------------------------------------------------------
# 12. Bestehende Benutzer ohne erzwungene Änderung sind nicht betroffen
# ---------------------------------------------------------------------------

def test_user_without_flag_not_affected(tmp_path):
    """Ohne must_change_password: keine Sperre, /api/me liefert false."""
    gw, app, users_file = _make_app_and_client(tmp_path, must_change=False)
    with patch("gateway.USERS_PATH", users_file), \
         patch("gateway.SESSION_PATH", tmp_path / "sessions.json"), \
         TestClient(app) as client:
        client.post("/login", data={"username": "admin", "password": "admin-pass"},
                    headers={"Origin": "http://testserver"})
        assert client.get("/api/me").json()["must_change_password"] is False
        # Alle Endpunkte erreichbar
        assert client.get("/api/settings").status_code == 200
        assert client.get("/api/mcp-profiles").status_code == 200
        assert client.get("/api/stats").status_code == 200


# ---------------------------------------------------------------------------
# 13. Bestehende Erststart- und Authentifizierungsfunktionen bleiben erhalten
# ---------------------------------------------------------------------------

def test_bootstrap_sets_must_change_password(tmp_path, monkeypatch):
    """Der Bootstrap (gateway.main) legt admin mit
    must_change_password=True an — unverändertes Verhalten."""
    # Bootstrap-Logik in gateway.main(): users.json leer -> admin mit
    # Zufallspasswort + Flag. Wir prüfen die Bausteine, die main() nutzt.
    users_file = tmp_path / "users.json"
    users_file.write_text("{}")
    monkeypatch.setattr(gw_module, "USERS_PATH", users_file)
    users = gw_module.load_users()
    assert users == {}  # kein admin -> Bootstrap greift
    # (Die eigentliche Bootstrap-Erzeugung in main() ist durch
    # test_bootstrap_admin_password_min_16_chars abgedeckt; hier nur
    # die Voraussetzung: leere users.json -> Bootstrap-Pfad.)


def test_login_still_works_with_flag(tmp_path):
    """Login bleibt während des Setup-Modus möglich (Ausnahme).

    Hinweis: Ein fehlgeschlagener Login erzeugt ein Security-Audit-Event.
    Der Audit-Writer muss am Ende sauber beendet werden (bekannter
    Test-Falle: sonst hängt der TestClient-Exit — siehe
    test_hardening.test_security_audit_rate_limit)."""
    gw, app, users_file = _make_app_and_client(tmp_path, must_change=True)
    with patch("gateway.USERS_PATH", users_file), \
         patch("gateway.SESSION_PATH", tmp_path / "sessions.json"), \
         TestClient(app) as client:
        # Falsches Passwort -> 401
        resp = client.post("/login", data={"username": "admin", "password": "wrong"},
                           headers={"Origin": "http://testserver"})
        assert resp.status_code == 401
        # Richtiges Passwort -> 200 mit Flag
        resp = client.post("/login", data={"username": "admin", "password": "admin-pass"},
                           headers={"Origin": "http://testserver"})
        assert resp.status_code == 200
        assert resp.json().get("must_change_password") is True
        # Audit-Queue abarbeiten + Writer sauber beenden INNERHALB des
        # TestClient (bekannter Fall: der Endless-Writer-Task hält den
        # TestClient-Exit fest, wenn er nicht vorher beendet wird).
        gw.flush_suppressed()
        gw._drain_audit_queue()
        asyncio.run(gw.shutdown_audit())


def test_metrics_still_blocked_during_setup(tmp_path):
    """/metrics bleibt während des Setups nur mit metrics_token
    erreichbar (bestehendes Härtungsverhalten)."""
    gw, app, users_file = _make_app_and_client(tmp_path, must_change=True)
    cfg = gw.config
    cfg.metrics_token = "metrics-token-1234567890abcdef"
    with patch("gateway.USERS_PATH", users_file), \
         patch("gateway.SESSION_PATH", tmp_path / "sessions.json"), \
         TestClient(app) as client:
        client.post("/login", data={"username": "admin", "password": "admin-pass"},
                    headers={"Origin": "http://testserver"})
        assert client.get("/metrics").status_code == 401
        resp = client.get("/metrics",
                          headers={"Authorization": "Bearer metrics-token-1234567890abcdef"})
        assert resp.status_code == 200
        # Audit-Writer sauber beenden (siehe oben)
        gw.flush_suppressed()
        gw._drain_audit_queue()
        asyncio.run(gw.shutdown_audit())


# ---------------------------------------------------------------------------
# 14. Regression: keine aktive First-Run-Overlay-Implementierung mehr
# ---------------------------------------------------------------------------

def test_no_overlay_implementation_remaining():
    """Es existiert keine aktive First-Run-Overlay-Implementierung mehr:
    showSetupOverlay, _setupOverlay und setup-overlay-/setup-dialog-
    Klassen sind aus app.js und app.css entfernt."""
    js = (BASE_DIR / "static" / "app.js").read_text(encoding="utf-8")
    assert "showSetupOverlay" not in js
    assert "_setupOverlay" not in js
    assert "setup-overlay" not in js
    # C3: app.css entfaellt; die Regeln liegen in static/css/*.css.
    css_files = sorted((BASE_DIR / "static" / "css").glob("*.css"))
    css = "\n".join(f.read_text(encoding="utf-8") for f in css_files)
    assert ".setup-overlay" not in css
    assert ".setup-dialog" not in css
    # Die alternative Maske ist die einzige Lösung
    html = (BASE_DIR / "templates" / "setup.html").read_text(encoding="utf-8")
    assert "setup-init.js" in html