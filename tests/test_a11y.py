"""
Barrierefreiheit (Q5): axe-core (gepinnt, nur in Tests) + Tastatur-/Dialog-Tests.

axe-core wird als vendored Datei (tests/vendor/axe-core-4.11.0.min.js) über eine
test-only Same-Origin-Route geladen. Damit bleibt die App-CSP unverändert
(script-src 'self' erlaubt die Same-Origin-Datei) und axe läuft nur im Test.

Start: cd ~/mcp-gateway && .venv/bin/pytest tests/test_a11y.py -v
"""
import json
import os
import time
from pathlib import Path

import pytest
from fastapi.responses import Response

from gateway import Gateway, GatewayConfig, build_web_app, hash_password
from config import UpstreamConfig, MCPProfile

try:
    from playwright.sync_api import sync_playwright
    HAS_PLAYWRIGHT = True
except ImportError:
    HAS_PLAYWRIGHT = False

# Helfer aus test_frontend.py wiederverwenden (kein Doppel-Setup).
from tests.test_frontend import (
    _chromium_env,
    CHROMIUM_ARGS,
    _browser_test_guard,
    _login,
    _goto_page,
)

BASE_DIR = Path(__file__).parent.parent
AXE_PATH = Path(__file__).parent / "vendor" / "axe-core-4.11.0.min.js"

THEMES = ["dark", "light", "ocean", "forest", "sunset"]


# ---------------------------------------------------------------------------
# Test-Server (eigener Port, damit test_frontend nicht kollidiert) + axe-Route
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def server(tmp_path_factory):
    tmp_path = tmp_path_factory.mktemp("gw_a11y")
    users_file = tmp_path / "users.json"
    users_file.write_text(json.dumps({
        "admin": {"password_hash": hash_password("test-pass-123")},
    }))
    sessions_file = tmp_path / "sessions.json"

    import gateway as gw_module
    old_users = gw_module.USERS_PATH
    old_sessions = gw_module.SESSION_PATH
    gw_module.USERS_PATH = users_file
    gw_module.SESSION_PATH = sessions_file

    cfg = GatewayConfig()
    cfg.upstreams = [UpstreamConfig(name="skills", transport="stdio",
                                    command="/bin/true", args=[])]
    cfg.mcp_profiles = [MCPProfile(name="test", upstreams=["skills"])]
    gw = Gateway(cfg)
    app = build_web_app(gw)

    # Test-only Route: axe-core same-origin ausliefern. Die App-CSP bleibt
    # unverändert (script-src 'self'); die Same-Origin-Datei ist erlaubt.
    axe_src = AXE_PATH.read_text(encoding="utf-8")

    @app.get("/tests/axe-core.js")
    async def serve_axe():
        return Response(content=axe_src, media_type="application/javascript")

    import uvicorn
    port = 18766
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    srv = uvicorn.Server(config)

    import threading
    thread = threading.Thread(target=srv.run, daemon=True)
    thread.start()
    time.sleep(1.5)

    yield f"http://127.0.0.1:{port}"

    srv.should_exit = True
    thread.join(timeout=5)
    gw_module.USERS_PATH = old_users
    gw_module.SESSION_PATH = old_sessions


@pytest.fixture(scope="module")
def session_cookie(server):
    base_url = server
    import urllib.request
    import urllib.parse
    data = urllib.parse.urlencode({"username": "admin", "password": "test-pass-123"}).encode()
    req = urllib.request.Request(f"{base_url}/login", data=data,
                                 headers={"Origin": base_url,
                                          "Content-Type": "application/x-www-form-urlencoded"})
    try:
        resp = urllib.request.urlopen(req)
        cookie = resp.headers.get("Set-Cookie", "")
        import re
        m = re.search(r"gw_session=([^;]+)", cookie)
        return m.group(1) if m else None
    except Exception as e:
        pytest.skip(f"Login fehlgeschlagen: {e}")


# ---------------------------------------------------------------------------
# axe-core Hilfsfunktionen
# ---------------------------------------------------------------------------
def _inject_axe(page, base_url):
    """axe-core über die Same-Origin-Route einbinden (CSP-konform)."""
    page.add_script_tag(url=base_url + "/tests/axe-core.js")
    page.wait_for_function("() => typeof axe !== 'undefined'", timeout=10000)


def _run_axe(page):
    """axe.run mit WCAG-2.1-AA-Regeln; gibt die Rohergebnisse zurück."""
    return page.evaluate("""() => axe.run(document, {
        runOnly: {type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']}
    })""")


def _serious_critical(result):
    """Nur serious/critical Verstösse zurückgeben (Abnahmekriterium)."""
    return [v for v in result.get("violations", [])
            if v.get("impact") in ("serious", "critical")]


def _set_theme(page, theme):
    page.evaluate("""(theme) => {
        document.documentElement.setAttribute('data-theme', theme);
        localStorage.setItem('gw_theme', theme);
    }""", theme)
    page.wait_for_timeout(150)


# ---------------------------------------------------------------------------
# (a) axe-core: keine serious/critical Verstösse auf allen Seiten + Themes
# ---------------------------------------------------------------------------
def test_axe_no_serious_violations(server, session_cookie):
    _browser_test_guard()
    base_url = server
    with sync_playwright() as p:
        browser = p.chromium.launch(env=_chromium_env(), args=CHROMIUM_ARGS)
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        _login(page, base_url, session_cookie)
        _inject_axe(page, base_url)

        problems = []
        for theme in THEMES:
            _set_theme(page, theme)
            # Startseite
            _goto_page(page, "home")
            res = _run_axe(page)
            bad = _serious_critical(res)
            if bad:
                problems.append((theme, "home", bad))

            # Settings + alle System-Subtabs
            _goto_page(page, "settings")
            for sub in ["system-assistent", "system-logs", "system-llm",
                        "system-gateway", "system-tool-server"]:
                page.click(f".agent-tab[data-subpage='{sub}']")
                page.wait_for_timeout(100)
                res = _run_axe(page)
                bad = _serious_critical(res)
                if bad:
                    problems.append((theme, f"settings:{sub}", bad))

            # Hilfe
            _goto_page(page, "help")
            res = _run_axe(page)
            bad = _serious_critical(res)
            if bad:
                problems.append((theme, "help", bad))

        browser.close()

    assert not problems, "axe-core serious/critical Verstösse:\n" + "\n".join(
        f"  {theme} / {where}: {[v['id'] for v in bad]}" for theme, where, bad in problems
    )


# ---------------------------------------------------------------------------
# (b) Dialog: Fokus hinein, Fokus-Falle, Escape, Fokus zurück, verschachtelt
# ---------------------------------------------------------------------------
def test_dialog_keyboard(server, session_cookie):
    _browser_test_guard()
    base_url = server
    with sync_playwright() as p:
        browser = p.chromium.launch(env=_chromium_env(), args=CHROMIUM_ARGS)
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        _login(page, base_url, session_cookie)

        # Auslöser-Button erzeugen und fokussieren (showConfirm merkt sich
        # document.activeElement und gibt den Fokus danach zurück).
        page.evaluate("""() => {
            const b = document.createElement('button');
            b.id = 'a11y-trigger';
            b.textContent = 'Trigger';
            document.body.appendChild(b);
            b.focus();
        }""")

        # Confirm-Dialog öffnen. Wichtig: showConfirm gibt ein Promise zurück;
        # page.evaluate würde darauf warten (bis der Dialog schliesst) und
        # haengen. Mit geschweiften Klammern wird nichts zurückgegeben.
        page.evaluate("() => { showConfirm('Test?', () => {}); }")
        page.wait_for_selector(".modal-overlay.active", timeout=5000)

        # 1. Fokus liegt im Dialog
        assert page.evaluate("() => document.activeElement.closest('.modal') !== null"), \
            "Fokus nicht im Dialog"

        # 2. Fokus-Falle: Tab bleibt im Dialog
        for _ in range(6):
            page.keyboard.press("Tab")
        assert page.evaluate("() => document.activeElement.closest('.modal') !== null"), \
            "Fokus-Falle hält nicht"

        # 3. Escape schließt den Dialog
        page.keyboard.press("Escape")
        page.wait_for_selector(".modal-overlay.active", state="detached", timeout=5000)

        # 4. Fokus zurück zum Auslöser
        assert page.evaluate("() => document.activeElement.id === 'a11y-trigger'"), \
            "Fokus nicht auf den Auslöser zurückgegeben"

        browser.close()


def test_dialog_nested_confirmations(server, session_cookie):
    _browser_test_guard()
    base_url = server
    with sync_playwright() as p:
        browser = p.chromium.launch(env=_chromium_env(), args=CHROMIUM_ARGS)
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        _login(page, base_url, session_cookie)

        # Ersten Dialog öffnen (Promise nicht zurückgeben, sonst waert
        # page.evaluate bis der Dialog schliesst).
        page.evaluate("() => { showConfirm('A?', () => {}); }")
        page.wait_for_selector(".modal-overlay.active", timeout=5000)

        # Zweiten (obersten) Dialog darüber öffnen
        page.evaluate("""() => openModal({
            title: 'B', bodyHtml: '<button type="button">ok</button>', buttons: []
        })""")
        page.wait_for_function(
            "() => document.querySelectorAll('.modal-overlay.active').length === 2",
            timeout=5000)

        # Escape schließt nur den obersten Dialog
        page.keyboard.press("Escape")
        page.wait_for_timeout(200)
        count = page.evaluate(
            "() => document.querySelectorAll('.modal-overlay.active').length")
        assert count == 1, f"Escape schloss nicht nur den obersten Dialog (noch {count})"

        # Zweiter Escape schließt den restlichen
        page.keyboard.press("Escape")
        page.wait_for_timeout(200)
        count = page.evaluate(
            "() => document.querySelectorAll('.modal-overlay.active').length")
        assert count == 0, f"Alle Dialoge sollten geschlossen sein (noch {count})"

        browser.close()