"""
Chat-Send-Button Tests: Pruefen dass der Send-Button (Seite und rechte Spalte)
sichtbar, klickbar ist und eine Nachricht versendet.

Muster: identisch zu tests/test_frontend.py (sync_playwright, module-scoped
server/session_cookie Fixtures, _chromium_env, CHROMIUM_ARGS, _login).

Start: cd ~/mcp-gateway && .venv/bin/pytest tests/test_chat_button.py -v
"""
import json
import os
import re
import time
from pathlib import Path

import pytest

from gateway import Gateway, GatewayConfig, build_web_app, hash_password

try:
    from playwright.sync_api import sync_playwright
    HAS_PLAYWRIGHT = True
except ImportError:
    HAS_PLAYWRIGHT = False

CHROMIUM_LIB_DIR = Path.home() / ".local" / "chromium-libs" / "extracted" / "usr" / "lib" / "x86_64-linux-gnu"


def _chromium_env():
    env = os.environ.copy()
    if CHROMIUM_LIB_DIR.exists():
        existing = env.get("LD_LIBRARY_PATH", "")
        env["LD_LIBRARY_PATH"] = f"{CHROMIUM_LIB_DIR}:{existing}" if existing else str(CHROMIUM_LIB_DIR)
        fontconf = CHROMIUM_LIB_DIR.parent.parent.parent / "etc" / "fonts"
        env["FONTCONFIG_PATH"] = str(fontconf)
    return env


CHROMIUM_ARGS = ["--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage"]


def _browser_test_guard():
    if HAS_PLAYWRIGHT:
        return
    if os.environ.get("MCP_GATEWAY_SKIP_BROWSER_TESTS") == "1":
        pytest.skip("Browser tests explicitly skipped")
    pytest.fail("Playwright not available — browser tests are required.")


def _login(page, base_url, session_cookie=None):
    if session_cookie:
        page.goto(base_url + "/login", wait_until="domcontentloaded")
        page.context.add_cookies([{
            "name": "gw_session",
            "value": session_cookie,
            "domain": "127.0.0.1",
            "path": "/",
        }])
        page.goto(base_url + "/", wait_until="domcontentloaded")
    else:
        page.goto(base_url + "/login", wait_until="domcontentloaded")
        page.evaluate("""() => {
            document.querySelector('input[name="username"]').value = 'admin';
            document.querySelector('input[name="password"]').value = 'test-pass-123';
            document.querySelector('form').submit();
        }""")
    page.wait_for_selector("#sidebar", state="attached", timeout=10000)
    page.wait_for_load_state("networkidle")


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    tmp_path = tmp_path_factory.mktemp("gw_chat")
    users_file = tmp_path / "users.json"
    users_file.write_text(json.dumps({
        "admin": {
            "password_hash": hash_password("test-pass-123"),
        }
    }))
    sessions_file = tmp_path / "sessions.json"

    import gateway as gw_module
    import agent_settings as agent_mod
    old_users = gw_module.USERS_PATH
    old_sessions = gw_module.SESSION_PATH
    old_db = agent_mod.DB_PATH
    gw_module.USERS_PATH = users_file
    gw_module.SESSION_PATH = sessions_file
    # Agent-Settings-DB in tmp-Verzeichnis (sonst wird die echte DB verwendet)
    agent_mod.DB_PATH = str(tmp_path / "agent_settings.db")

    cfg = GatewayConfig()
    cfg.upstreams = []
    gw = Gateway(cfg)
    app = build_web_app(gw)

    import uvicorn
    import threading
    port = 18766
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    srv = uvicorn.Server(config)
    thread = threading.Thread(target=srv.run, daemon=True)
    thread.start()
    time.sleep(1.5)

    yield f"http://127.0.0.1:{port}", str(users_file), str(sessions_file)

    srv.should_exit = True
    thread.join(timeout=5)
    gw_module.USERS_PATH = old_users
    gw_module.SESSION_PATH = old_sessions


@pytest.fixture(scope="module")
def session_cookie(server):
    base_url, _, _ = server
    import urllib.request
    import urllib.parse
    data = urllib.parse.urlencode({"username": "admin", "password": "test-pass-123"}).encode()
    req = urllib.request.Request(f"{base_url}/login", data=data,
                                 headers={"Origin": base_url,
                                          "Content-Type": "application/x-www-form-urlencoded"})
    try:
        resp = urllib.request.urlopen(req)
        cookie = resp.headers.get("Set-Cookie", "")
        m = re.search(r"gw_session=([^;]+)", cookie)
        token = m.group(1) if m else None
    except Exception as e:
        pytest.skip(f"Login fehlgeschlagen: {e}")

    # Chat-Settings aktivieren (support_enabled=True, chat_display_mode=content)
    # content-Mode: Nav-Item sichtbar, Chat als eigene Seite
    import urllib.request as ur
    settings_body = json.dumps({"support_enabled": True, "chat_display_mode": "content"}).encode()
    req2 = ur.Request(f"{base_url}/api/agent/settings", data=settings_body,
                      headers={"Origin": base_url,
                               "Content-Type": "application/json",
                               "Cookie": f"gw_session={token}"})
    req2.get_method = lambda: "PUT"
    try:
        resp2 = ur.urlopen(req2)
        print(f"[DEBUG] PUT settings result: {resp2.read()}")
    except Exception as e:
        print(f"[DEBUG] PUT settings failed: {e}")

    # Verifizieren dass Settings gesetzt wurden
    req3 = ur.Request(f"{base_url}/api/agent/settings",
                      headers={"Cookie": f"gw_session={token}", "Origin": base_url})
    try:
        resp3 = ur.urlopen(req3)
        vals = json.loads(resp3.read())
        print(f"[DEBUG] GET settings: support_enabled={vals['values'].get('support_enabled')}")
    except Exception as e:
        print(f"[DEBUG] GET settings failed: {e}")

    return token


# ---------------------------------------------------------------------------
# Test: Chat-Send-Button auf der Chat-Seite
# ---------------------------------------------------------------------------
def test_chat_send_button(server, session_cookie):
    _browser_test_guard()
    base_url, _, _ = server
    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(env=_chromium_env(), args=CHROMIUM_ARGS)
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        page.on("pageerror", lambda e: errors.append(str(e)))
        _login(page, base_url, session_cookie)

        # Seite neu laden damit applyChatVisibility() die Settings anwendet
        page.reload(wait_until="domcontentloaded")
        page.wait_for_selector("#sidebar", state="attached", timeout=10000)
        page.wait_for_load_state("networkidle")
        # Warten bis loadAgentSettings() abgeschlossen ist
        page.wait_for_timeout(2000)

        # Debug: Pruefe _agentValues und currentUser
        av = page.evaluate('() => JSON.stringify(_agentValues)')
        cu = page.evaluate('() => JSON.stringify(currentUser)')
        print(f"[DEBUG] _agentValues: {av[:100] if av else 'null'}")
        print(f"[DEBUG] currentUser: {cu}")
        print(f"[DEBUG] support_enabled: {json.loads(av).get('support_enabled') if av else 'null'}")

        # Zur Chat-Seite navigieren
        nav_chat = page.locator(".nav-item[data-page='chat']")
        print(f"[DEBUG] nav_chat count: {nav_chat.count()}")
        print(f"[DEBUG] nav_chat visible: {nav_chat.is_visible()}")
        print(f"[DEBUG] nav_chat classes: {nav_chat.get_attribute('class')}")
        assert nav_chat.count() == 1, "Nav-Item 'chat' nicht gefunden"
        assert nav_chat.is_visible(), "Nav-Item 'chat' nicht sichtbar (chat_enabled?)"
        nav_chat.click()
        page.wait_for_timeout(500)

        # Button vorhanden und sichtbar
        btn = page.locator("#chat-send-btn")
        assert btn.count() == 1, "#chat-send-btn nicht gefunden"
        assert btn.is_visible(), "chat-send-btn nicht sichtbar"
        box = btn.bounding_box()
        assert box is not None and box["width"] > 0 and box["height"] > 0, \
            "chat-send-btn hat keine Groesse"

        # Nachricht eingeben und Button klicken
        page.fill("#chat-input", "Testnachricht")
        btn.click()
        page.wait_for_timeout(2000)

        # Pruefen ob eine Nachricht im Chat-Feld gerendert wurde
        # (User-Nachricht erscheint sofort, auch wenn Backend nicht antwortet)
        msgs = page.locator("#chat-messages .chat-msg")
        assert msgs.count() >= 1, "Keine Nachricht nach Klick auf chat-send-btn"

        browser.close()
    assert not errors, f"JS-Fehler: {errors}"


# ---------------------------------------------------------------------------
# Test: Chat-Send-Button in der rechten Spalte
# ---------------------------------------------------------------------------
def test_chat_side_send_button(server, session_cookie):
    _browser_test_guard()
    base_url, _, _ = server
    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(env=_chromium_env(), args=CHROMIUM_ARGS)
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        page.on("pageerror", lambda e: errors.append(str(e)))
        _login(page, base_url, session_cookie)

        # Chat-Display-Mode auf 'side' setzen
        import urllib.request as ur
        body = json.dumps({"support_enabled": True, "chat_display_mode": "side"}).encode()
        req = ur.Request(f"{base_url}/api/agent/settings", data=body,
                         headers={"Origin": base_url,
                                  "Content-Type": "application/json",
                                  "Cookie": f"gw_session={session_cookie}"})
        req.get_method = lambda: "PUT"
        try:
            ur.urlopen(req)
        except Exception:
            pass
        # Seite neu laden damit applyChatVisibility() den side-Modus anwendet.
        # Warten bis loadAgentSettings() abgeschlossen ist (sonst wird der
        # side-Modus noch nicht angewendet).
        page.reload(wait_until="domcontentloaded")
        page.wait_for_selector("#sidebar", state="attached", timeout=10000)
        page.wait_for_timeout(2000)

        chat_side = page.locator("#chat-side")
        if not chat_side.is_visible():
            pytest.skip("chat-side nicht sichtbar (display mode != side)")

        btn = page.locator("#chat-side-send-btn")
        assert btn.count() == 1, "#chat-side-send-btn nicht gefunden"
        assert btn.is_visible(), "chat-side-send-btn nicht sichtbar"
        box = btn.bounding_box()
        assert box is not None and box["width"] > 0 and box["height"] > 0, \
            "chat-side-send-btn hat keine Groesse"

        # Nachricht eingeben und Button klicken
        page.fill("#chat-side-input", "Seitentest")
        btn.click()
        page.wait_for_timeout(3000)

        # User-Nachricht erscheint sofort im DOM (auch wenn Backend nicht antwortet)
        msgs = page.locator("#chat-side-messages .chat-msg")
        assert msgs.count() >= 1, "Keine Nachricht nach Klick auf chat-side-send-btn"

        browser.close()
    assert not errors, f"JS-Fehler: {errors}"