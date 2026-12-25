"""
Frontend-Tests (Phase 7): Prüfen die neue Optik und Navigation.

Playwright ist bevorzugt; falls nicht verfügbar, jsdom (nur Klassen/Zustände,
kein Layout). Start: cd ~/mcp-gateway && .venv/bin/pytest tests/test_frontend.py -v

Hinweis: Playwright braucht unter Umständen LD_LIBRARY_PATH mit den
entpackten Chromium-Bibliotheken (siehe INSTALL.md).
"""
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from gateway import Gateway, GatewayConfig, build_web_app, hash_password

BASE_DIR = Path(__file__).parent.parent
SCREENSHOT_DIR = Path(__file__).parent / "screenshots"

# ---------------------------------------------------------------------------
# Playwright-Verfügbarkeit prüfen
# ---------------------------------------------------------------------------
try:
    from playwright.sync_api import sync_playwright
    HAS_PLAYWRIGHT = True
except ImportError:
    HAS_PLAYWRIGHT = False

# Chromium-Bibliotheken: ohne sudo nach ~/.local/chromium-libs/extracted
CHROMIUM_LIB_DIR = Path.home() / ".local" / "chromium-libs" / "extracted" / "usr" / "lib" / "x86_64-linux-gnu"


def _chromium_env():
    """Umgebung mit LD_LIBRARY_PATH + FONTCONFIG_PATH für Chromium."""
    env = os.environ.copy()
    if CHROMIUM_LIB_DIR.exists():
        existing = env.get("LD_LIBRARY_PATH", "")
        env["LD_LIBRARY_PATH"] = f"{CHROMIUM_LIB_DIR}:{existing}" if existing else str(CHROMIUM_LIB_DIR)
        fontconf = CHROMIUM_LIB_DIR.parent.parent.parent / "etc" / "fonts"
        env["FONTCONFIG_PATH"] = str(fontconf)
    return env


CHROMIUM_ARGS = ["--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage"]


def _browser_test_guard():
    """Browser-Tests sind Pflicht: ohne Playwright abbrechen (FAIL),
    außer MCP_GATEWAY_SKIP_BROWSER_TESTS=1 ist gesetzt."""
    if HAS_PLAYWRIGHT:
        return
    if os.environ.get("MCP_GATEWAY_SKIP_BROWSER_TESTS") == "1":
        pytest.skip("Browser tests explicitly skipped via MCP_GATEWAY_SKIP_BROWSER_TESTS=1")
    pytest.fail("Playwright not available — browser tests are required. "
                "Set MCP_GATEWAY_SKIP_BROWSER_TESTS=1 to skip.")


def _login(page, base_url, session_cookie=None):
    """Login: nutzt Session-Cookie (vermeidet Rate-Limiting) oder Formular."""
    if session_cookie:
        # Erst zur Seite navigieren (damit der Kontext die Domain kennt),
        # dann Cookie setzen und neu laden.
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
    # Warten bis die Web-UI tatsächlich geladen ist (Sidebar vorhanden)
    page.wait_for_selector("#sidebar", state="attached", timeout=10000)
    page.wait_for_load_state("networkidle")


def _goto_page(page, name):
    """Wechselt zur Seite <name>.

    Bei <768 px ist die Sidebar ein Drawer (standardmäßig versteckt).
    Dann wird er zuerst über den Hamburger-Button geöffnet; nach der
    Seitenauswahl schließt sich der Drawer automatisch (activateTab).
    """
    if page.evaluate("window.innerWidth") < 768:
        if not page.evaluate(
            "document.getElementById('sidebar').classList.contains('drawer-open')"
        ):
            page.click("#menu-btn")
            page.wait_for_timeout(300)
    page.click(f".nav-item[data-page='{name}']")
    page.wait_for_timeout(400)


# ---------------------------------------------------------------------------
# Test-Server: Gateway mit bekanntem Benutzer starten
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def server(tmp_path_factory):
    """Startet das Gateway auf einem freien Port mit Admin-Benutzer."""
    tmp_path = tmp_path_factory.mktemp("gw")
    users_file = tmp_path / "users.json"
    users_file.write_text(json.dumps({
        "admin": {
            "password_hash": hash_password("test-pass-123"),
        }
    }))
    sessions_file = tmp_path / "sessions.json"

    # USERS_PATH/SESSION_PATH patchen, damit die Test-Dateien verwendet werden
    import gateway as gw_module
    old_users = gw_module.USERS_PATH
    old_sessions = gw_module.SESSION_PATH
    gw_module.USERS_PATH = users_file
    gw_module.SESSION_PATH = sessions_file

    cfg = GatewayConfig()
    cfg.upstreams = []
    gw = Gateway(cfg)
    app = build_web_app(gw)

    import uvicorn
    port = 18765
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)

    import threading
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    time.sleep(1.5)  # Server starten lassen

    yield f"http://127.0.0.1:{port}", str(users_file), str(sessions_file)

    server.should_exit = True
    thread.join(timeout=5)
    gw_module.USERS_PATH = old_users
    gw_module.SESSION_PATH = old_sessions


@pytest.fixture(scope="module")
def session_cookie(server):
    """Login-Cookie für Tests (über den laufenden Server)."""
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
        return m.group(1) if m else None
    except Exception as e:
        pytest.skip(f"Login fehlgeschlagen: {e}")


# ---------------------------------------------------------------------------
# (a) Seite lädt ohne JS-Fehler, alle Seiten erreichbar, Nav-Einträge
# ---------------------------------------------------------------------------
def test_page_loads_without_js_errors(server, session_cookie):
    _browser_test_guard()
    base_url, _, _ = server
    errors = []
    console_errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(env=_chromium_env(), args=CHROMIUM_ARGS)
        page = browser.new_page()
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda msg: console_errors.append(msg.text)
                if msg.type == "error" else None)
        _login(page, base_url, session_cookie)

        # Nav-Einträge in der Reihenfolge aus §1 (Locale de: deutsche
        # Labels). Der Assistent-Eintrag ist dynamisch (nur wenn
        # support_enabled UND chat_display_mode === 'content') und wird
        # hier nicht erwartet; Nav-Profile/Statistiken sind dynamisch.
        nav_items = page.locator(".nav-item[data-page]").all_text_contents()
        labels = [s.strip() for s in nav_items]
        expected = ["Startseite", "System", "Hilfe"]
        filtered = [l for l in labels if l not in ("Chat", "Assistent")]
        assert filtered == expected, f"Nav-Einträge falsch: {labels}"

        # Logout-Link vorhanden
        assert page.locator("a.nav-item[href='/logout']").count() == 1

        # Alle statischen Seiten erreichbar (data-page-Werte).
        # "profiles" (App-Profile) hat keinen Nav-Eintrag mehr — die
        # Nav "Profile" ist die dynamische Nav-Profil-Gruppe.
        for name in ["home", "settings", "help"]:
            page.click(f".nav-item[data-page='{name}']")
            page.wait_for_timeout(200)
        # Settings-Subpages (Settings-Seite erneut aktivieren, da die
        # letzte Navigation auf 'help' landete und #page-settings nicht
        # sichtbar ist)
        _goto_page(page, "settings")
        # Alle System-Subtabs erreichbar (aktuelle Tabs: anzeige/statistiken/
        # sicherheit sind Boxen im Gateway-Tab, optimizer eine Box im
        # Assistente-Tab — keine separaten Subtabs mehr).
        for sub in ["system-assistent", "system-logs",
                    "system-llm", "system-gateway", "system-tool-server"]:
            page.click(f".agent-tab[data-subpage='{sub}']")
            page.wait_for_timeout(100)
            assert page.locator(f"#settings-{sub}.active").count() == 1, \
                f"System-Subtab {sub} nicht erreichbar"

        browser.close()
    assert not errors, f"JS-Fehler (pageerror): {errors}"
    assert not console_errors, f"console.error aufgetreten: {console_errors}"


# ---------------------------------------------------------------------------
# (b) Collapse: Zustand gesetzt, überlebt Reload, Texte versteckt
# ---------------------------------------------------------------------------
def test_nav_collapse_persists(server, session_cookie):
    _browser_test_guard()
    base_url, _, _ = server
    with sync_playwright() as p:
        browser = p.chromium.launch(env=_chromium_env(), args=CHROMIUM_ARGS)
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        _login(page, base_url, session_cookie)

        # Einklappen
        page.click("#nav-collapse-btn")
        page.wait_for_timeout(300)
        collapsed = page.evaluate("localStorage.getItem('gw_nav_collapsed')")
        assert collapsed == "true", f"gw_nav_collapsed nicht gesetzt: {collapsed}"
        assert page.locator(".sidebar.collapsed").count() == 1

        # Reload: Zustand bleibt
        page.reload(wait_until="networkidle")
        page.wait_for_timeout(300)
        assert page.locator(".sidebar.collapsed").count() == 1, "Collapse nach Reload nicht erhalten"

        # Texte versteckt (aria-label bleibt)
        label_visible = page.evaluate(
            "() => { const el = document.querySelector('.nav-label'); "
            "return el && getComputedStyle(el).display !== 'none'; }")
        assert not label_visible, "Nav-Texte imCollapsed-Modus sichtbar"

        # aria-expanded korrekt
        expanded = page.get_attribute("#nav-collapse-btn", "aria-expanded")
        assert expanded == "false"

        browser.close()


# ---------------------------------------------------------------------------
# (c) Mobil: Sidebar versteckt, Hamburger öffnet Drawer, Escape schließt
# ---------------------------------------------------------------------------
def test_mobile_drawer(server, session_cookie):
    _browser_test_guard()
    base_url, _, _ = server
    with sync_playwright() as p:
        browser = p.chromium.launch(env=_chromium_env(), args=CHROMIUM_ARGS)
        page = browser.new_page(viewport={"width": 375, "height": 667})
        _login(page, base_url, session_cookie)

        # Sidebar standardmäßig versteckt (transform off-screen)
        hidden = page.evaluate(
            "() => { const s = document.getElementById('sidebar'); "
            "const t = getComputedStyle(s).transform; return t.includes('matrix') && !t.includes('1, 0, 0, 1, 0, 0'); }")
        assert hidden, "Sidebar nicht versteckt bei 375px"

        # Hamburger-Button sichtbar
        assert page.locator("#menu-btn").is_visible()

        # Drawer öffnen
        page.click("#menu-btn")
        page.wait_for_timeout(300)
        assert page.locator(".sidebar.drawer-open").count() == 1, "Drawer nicht geöffnet"
        assert page.locator("#drawer-backdrop.active").count() == 1, "Backdrop nicht aktiv"

        # Escape schließt
        page.keyboard.press("Escape")
        page.wait_for_timeout(300)
        assert page.locator(".sidebar.drawer-open").count() == 0, "Drawer nicht per Escape geschlossen"

        # Erneut öffnen, Backdrop-Klick schließt.
        # Die Sidebar (z-index 1200) liegt über dem Backdrop (z-index 1150)
        # und verdeckt dessen Mitte — daher Klick rechts neben der Sidebar
        # (Viewport 375 px, Sidebar max. 320 px breit).
        page.click("#menu-btn")
        page.wait_for_timeout(300)
        page.click("#drawer-backdrop", position={"x": 350, "y": 300})
        page.wait_for_timeout(300)
        assert page.locator(".sidebar.drawer-open").count() == 0, "Drawer nicht per Backdrop geschlossen"

        browser.close()





# ---------------------------------------------------------------------------
# (e) Theme-Wechsel ändert data-theme und wird gespeichert
# ---------------------------------------------------------------------------
def test_theme_change(server, session_cookie):
    _browser_test_guard()
    base_url, _, _ = server
    with sync_playwright() as p:
        browser = p.chromium.launch(env=_chromium_env(), args=CHROMIUM_ARGS)
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        _login(page, base_url, session_cookie)

        # Theme-Select liegt jetzt im Gateway-Tab ("Anzeige" ist eine Box
        # dort) — dorthin navigieren
        page.click(".nav-item[data-page='settings']")
        page.wait_for_timeout(300)

        # Gateway-Tab aktivieren (enthält die Anzeige-Box mit Theme-Select)
        page.click(".agent-tab[data-subpage='system-gateway']")
        page.wait_for_timeout(300)

        # Theme auf 'ocean' setzen
        page.select_option("#theme-select", "ocean")
        page.wait_for_timeout(300)

        theme = page.evaluate("document.documentElement.getAttribute('data-theme')")
        assert theme == "ocean", f"data-theme nicht ocean: {theme}"
        stored = page.evaluate("localStorage.getItem('gw_theme')")
        assert stored == "ocean", f"gw_theme nicht gespeichert: {stored}"

        # Reload: Theme bleibt
        page.reload(wait_until="networkidle")
        page.wait_for_timeout(300)
        theme = page.evaluate("document.documentElement.getAttribute('data-theme')")
        assert theme == "ocean", f"Theme nach Reload nicht ocean: {theme}"

        browser.close()


# ---------------------------------------------------------------------------
# (f) Kein Template-Select, keine alten localStorage-Schlüssel
# ---------------------------------------------------------------------------
def test_no_template_select_and_legacy_keys(server, session_cookie):
    _browser_test_guard()
    base_url, _, _ = server
    with sync_playwright() as p:
        browser = p.chromium.launch(env=_chromium_env(), args=CHROMIUM_ARGS)
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        _login(page, base_url, session_cookie)
        # Alte Schlüssel setzen, damit die Bereinigung greift
        page.evaluate("""() => {
            localStorage.setItem('gw_nav', 'left');
            localStorage.setItem('gw_layout', 'compact');
            localStorage.setItem('gw_template', 'modern');
        }""")
        page.reload(wait_until="networkidle")
        page.wait_for_timeout(300)

        # Template-Select entfernt
        assert page.locator("#template-select").count() == 0, "Template-Select noch vorhanden"

        # Alte Schlüssel bereinigt
        for key in ["gw_nav", "gw_layout", "gw_template"]:
            val = page.evaluate(f"localStorage.getItem('{key}')")
            assert val is None, f"Alter Schlüssel {key} noch vorhanden: {val}"

        browser.close()


# ---------------------------------------------------------------------------
# (g) Kein horizontaler Scroll bei 375px
# ---------------------------------------------------------------------------
def test_no_horizontal_scroll_375(server, session_cookie):
    _browser_test_guard()
    base_url, _, _ = server
    with sync_playwright() as p:
        browser = p.chromium.launch(env=_chromium_env(), args=CHROMIUM_ARGS)
        page = browser.new_page(viewport={"width": 375, "height": 667})
        _login(page, base_url, session_cookie)

        # Alle statischen Seiten durchgehen (Drawer-Navigation bei 375 px)
        for name in ["home", "settings", "help"]:
            _goto_page(page, name)
            scroll_w = page.evaluate("document.documentElement.scrollWidth")
            client_w = page.evaluate("document.documentElement.clientWidth")
            assert scroll_w <= client_w, f"Horizontaler Scroll bei {name}: {scroll_w} > {client_w}"

        browser.close()


# ---------------------------------------------------------------------------
# Screenshots pro Theme bei 375/768/1280px (Home, Tool-Server, Profile,
# Statistiken, Settings)
# ---------------------------------------------------------------------------
def test_screenshots(server, session_cookie):
    _browser_test_guard()
    base_url, _, _ = server
    SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
    themes = ["dark", "light", "ocean", "forest", "sunset"]
    widths = [375, 768, 1280]
    pages = ["home", "settings", "help"]

    with sync_playwright() as p:
        browser = p.chromium.launch(env=_chromium_env(), args=CHROMIUM_ARGS)
        for theme in themes:
            for width in widths:
                page = browser.new_page(viewport={"width": width, "height": 800})
                _login(page, base_url, session_cookie)
                # Theme-Select liegt jetzt im Gateway-Tab ("Anzeige" ist eine
                # Box dort)
                _goto_page(page, "settings")
                # Gateway-Tab aktivieren (enthält die Anzeige-Box mit Theme-Select)
                page.click(".agent-tab[data-subpage='system-gateway']")
                page.wait_for_timeout(300)

                page.select_option("#theme-select", theme)
                page.wait_for_timeout(300)
                for name in pages:
                    _goto_page(page, name)
                    path = SCREENSHOT_DIR / f"{theme}_{width}_{name}.png"
                    page.screenshot(path=str(path), full_page=True)
                page.close()
        browser.close()


# ---------------------------------------------------------------------------
# jsdom-Fallback: nur Klassen/Zustände, kein Layout
# ---------------------------------------------------------------------------
@pytest.mark.skipif(HAS_PLAYWRIGHT, reason="Playwright verfügbar, jsdom nicht nötig")
def test_jsdom_fallback():
    """jsdom-Test: prüft Klassen und Zustände (kein Layout)."""
    # jsdom-Installation prüfen
    try:
        result = subprocess.run(["node", "-e", "require('jsdom')"],
                                capture_output=True, timeout=10)
        if result.returncode != 0:
            pytest.skip("jsdom nicht installiert (npm install jsdom)")
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pytest.skip("node nicht verfügbar")

    # Basis-Test: HTML enthält die neuen Elemente
    html = (BASE_DIR / "templates" / "web_ui.html").read_text(encoding="utf-8")
    assert 'id="sidebar"' in html
    assert 'id="nav-collapse-btn"' in html
    assert 'id="menu-btn"' in html
    assert 'id="drawer-backdrop"' in html
    assert 'id="theme-select"' in html
    assert 'id="template-select"' not in html
    print("jsdom-Fallback: HTML-Struktur ok")