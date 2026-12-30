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
    # Ein Upstream + Nav-Profil, damit die Statistik-Seite (und die
    # Profil-Reiter) im Browser-Test erreichbar sind (B5).
    from config import UpstreamConfig, MCPProfile
    cfg.upstreams = [UpstreamConfig(name="skills", transport="stdio",
                                    command="/bin/true", args=[])]
    cfg.mcp_profiles = [MCPProfile(name="test", upstreams=["skills"])]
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
        # Nav-Eintraege mit data-page-Attribut erfassen (Nav-Profil-
        # Eintraege haben data-page="mcpprofile:<name>").
        nav_items = page.locator(".nav-item[data-page]")
        labels = []
        for i in range(nav_items.count()):
            el = nav_items.nth(i)
            dp = el.get_attribute("data-page") or ""
            if dp.startswith("mcpprofile:"):
                continue  # Nav-Profil-Gruppe (dynamisch) ausblenden
            labels.append(el.text_content().strip())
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
# (f2) CSP: keine Inline-Style-Verstoesse beim Durchklicken der Seiten
# ---------------------------------------------------------------------------
def test_no_csp_violations(server, session_cookie):
    """B1: CSP (style-src 'self') blockiert style-Attribute. Der Test
    durchklickt alle Seiten und prüft, dass keine CSP-Verstösse in der
    Konsole erscheinen (Chromium meldet 'Refused to apply inline style')."""
    _browser_test_guard()
    base_url, _, _ = server
    csp_violations = []
    with sync_playwright() as p:
        browser = p.chromium.launch(env=_chromium_env(), args=CHROMIUM_ARGS)
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        page.on("console", lambda msg: csp_violations.append(msg.text)
                if msg.type == "error" and "Content Security Policy" in msg.text else None)
        _login(page, base_url, session_cookie)

        # Alle statischen Seiten durchgehen
        for name in ["home", "settings", "help"]:
            _goto_page(page, name)
            page.wait_for_timeout(200)
        # Settings-Subtabs (dynamische Inhalte, inkl. Statistik-Tabellen)
        _goto_page(page, "settings")
        for sub in ["system-assistent", "system-logs",
                    "system-llm", "system-gateway", "system-tool-server"]:
            page.click(f".agent-tab[data-subpage='{sub}']")
            page.wait_for_timeout(100)

        browser.close()
    assert not csp_violations, f"CSP-Verstoesse: {csp_violations}"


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

        # B5: Statistik-Seite (MCP-Profil) bei 375 px — keine horizontaler
        # Scroll der Seite; die Tabellen scrollen innerhalb ihrer .table-wrap.
        page.click("#menu-btn")
        page.wait_for_timeout(300)
        page.evaluate("document.querySelector('.nav-item[data-page=\"mcpprofile\"]')?.click()")
        page.wait_for_timeout(300)
        page.evaluate("activateTab('mcpprofile:test:stats')")
        page.wait_for_timeout(1500)
        scroll_w = page.evaluate("document.documentElement.scrollWidth")
        client_w = page.evaluate("document.documentElement.clientWidth")
        assert scroll_w <= client_w, f"Horizontaler Scroll bei Statistik-Seite: {scroll_w} > {client_w}"
        # Profil-Reiter bedienbar: alle Tabs sichtbar und klickbar.
        tabs = page.evaluate("""() => {
            const tabs = document.querySelectorAll('#mcp-profile-pages .mcp-profile-tab');
            return Array.from(tabs).every(t => t.offsetParent !== null);
        }""")
        assert tabs, "Profil-Reiter nicht bedienbar bei 375 px"

        browser.close()


# ---------------------------------------------------------------------------
# (h) Uebersetzungsschluessel: Paritaet, fehlende und ungenutzte Schluessel
# ---------------------------------------------------------------------------
def test_translation_keys_parity_and_usage():
    """B8: de.json und en.json haben dieselben Schluessel; alle in den
    Quelldateien verwendeten Schluessel existieren; alle Schluessel in den
    Locale-Dateien werden verwendet (keine toten Schluessel)."""
    import json as _json
    from pathlib import Path as _Path

    base = _Path(__file__).parent.parent
    de = _json.loads((base / 'templates' / 'locales' / 'de.json').read_text())
    en = _json.loads((base / 'templates' / 'locales' / 'en.json').read_text())

    def flatten(d, prefix=''):
        out = {}
        for k, v in d.items():
            key = f"{prefix}{k}" if prefix else k
            if isinstance(v, dict):
                out.update(flatten(v, key + '.'))
            else:
                out[key] = v
        return out

    de_flat = flatten(de)
    en_flat = flatten(en)

    # 1. Paritaet: de und en haben dieselben Schluessel
    de_keys = set(de_flat.keys())
    en_keys = set(en_flat.keys())
    assert de_keys == en_keys, (
        f"Schluessel-Paritaet fehlgeschlagen: "
        f"nur in de: {sorted(de_keys - en_keys)}, nur in en: {sorted(en_keys - de_keys)}"
    )

    # 2. Quelldateien einlesen (nach Modularisierung C2: static/js/*.js
    # statt nur static/app.js)
    sources = []
    for p in ['static/app.js', 'templates/web_ui.html', 'static/setup-init.js',
              'templates/login.html', 'templates/setup.html', 'static/login-init.js',
              'static/theme-init.js', 'static/markdown.js']:
        path = base / p
        if path.exists():
            sources.append(path.read_text())
    for js_path in sorted((base / 'static' / 'js').glob('*.js')):
        sources.append(js_path.read_text())
    all_text = "\n".join(sources)
    setup_text = (base / 'static' / 'setup-init.js').read_text() if (base / 'static' / 'setup-init.js').exists() else ''
    login_text = (base / 'static' / 'login-init.js').read_text() if (base / 'static' / 'login-init.js').exists() else ''

    # 3. Fehlende Schluessel: in Quelldateien verwendet, aber nicht in Locale-Dateien
    # (pruefe nur t('key') und data-i18n in app.js/web_ui.html — dynamische
    # Schluessel werden ignoriert; markdown.js/theme-init.js nicht beruecksichtigt,
    # weil sie window.t() fuer eigene Zwecke nutzen)
    import re
    app_text = (base / 'static' / 'app.js').read_text() + (base / 'templates' / 'web_ui.html').read_text()
    for js_path in sorted((base / 'static' / 'js').glob('*.js')):
        app_text += '\n' + js_path.read_text()
    used_keys = set()
    # t('key') — nur eigenstaendige t()-Aufrufe (nicht createElement('div') etc.)
    # Negative lookbehind: kein Buchstabe/Zahl vor 't(' (sonst createElement)
    for m in re.finditer(r"(?<![a-zA-Z0-9_])t\(['\"]([a-z_.]+)['\"]", app_text):
        used_keys.add(m.group(1))
    for m in re.finditer(r"data-i18n(?:-placeholder|-title|-aria)?=['\"]([a-z_.]+)['\"]", app_text):
        used_keys.add(m.group(1))
    # setup.* und login.* relative Schluessel (aus setup-init.js / login-init.js)
    for m in re.finditer(r"(?<![a-zA-Z0-9_])t\(['\"]([a-z_]+)['\"]", setup_text):
        used_keys.add('setup.' + m.group(1))
    for m in re.finditer(r"(?<![a-zA-Z0-9_])t\(['\"]([a-z_]+)['\"]", login_text):
        used_keys.add('login.' + m.group(1))

    # Dynamisch gebildete Schluessel (z.B. t('mcp_profile.' + sub)) erzeugen
    # Prefixe wie 'mcp_profile.' — diese sind keine echten Schluessel.
    used_keys = {k for k in used_keys if not k.endswith('.')}
    missing = used_keys - de_keys
    assert not missing, f"Fehlende Schluessel in de.json: {sorted(missing)}"

    # 4. Ungenutzte Schluessel: in Locale-Dateien, aber nicht in Quelldateien
    # (dynamische Nutzung ueber t('prefix.' + ...) wird beruecksichtigt)
    unused = []
    for key in sorted(de_keys):
        if re.search(r"['\"]" + re.escape(key) + r"['\"]", all_text):
            continue
        if re.search(r"data-i18n(?:-placeholder|-title|-aria)?=['\"]" + re.escape(key) + r"['\"]", all_text):
            continue
        if key.startswith('setup.') and re.search(r"['\"]" + re.escape(key.split('.', 1)[1]) + r"['\"]", setup_text):
            continue
        if key.startswith('login.') and re.search(r"['\"]" + re.escape(key.split('.', 1)[1]) + r"['\"]", login_text):
            continue
        parts = key.split('.')
        used_dynamically = False
        for i in range(len(parts)):
            prefix = '.'.join(parts[:i])
            if prefix and re.search(r"t\(['\"]" + re.escape(prefix) + r"\.['\"]", all_text):
                used_dynamically = True
                break
        if used_dynamically:
            continue
        unused.append(key)

    assert not unused, f"Ungenutzte Schluessel in de.json: {sorted(unused)}"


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
# Profilübersicht: Tool gesperrt im Profil → nicht in der Übersicht
# ---------------------------------------------------------------------------
def test_overview_filters_disabled_tool(server, session_cookie):
    """Ein im Profil gesperrtes Tool (tool_states='disabled') erscheint
    nicht in der Profilübersicht."""
    _browser_test_guard()
    base_url, _, _ = server
    with sync_playwright() as p:
        browser = p.chromium.launch(env=_chromium_env(), args=CHROMIUM_ARGS)
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        _login(page, base_url, session_cookie)

        # Mock-Daten injizieren: Upstream mit zwei Tools, eines davon
        # im Profil als 'disabled' markiert.
        # _allUpstreams ist var (window), _mcpProfiles ist let (nicht window).
        # Deshalb _mcpProfiles direkt manipulieren.
        page.evaluate("""() => {
            _allUpstreams = [
                {
                    name: 'test-upstream',
                    tools: [
                        {name: 'tool_a', state: 'active'},
                        {name: 'tool_b', state: 'active'}
                    ]
                }
            ];
            _mcpProfiles = [
                {
                    name: 'test',
                    upstreams: ['test-upstream'],
                    tool_states: {'test-upstream:tool_b': 'disabled'}
                }
            ];
            // ensure the overview container exists
            var container = document.getElementById('mcpp-tools-test');
            if (!container) {
                var div = document.createElement('div');
                div.id = 'mcpp-tools-test';
                document.body.appendChild(div);
            }
            renderMcpProfileOverview('test');
        }""")

        # tool_b (disabled via tool_states) darf nicht erscheinen
        tool_b_visible = page.evaluate("""() => {
            var container = document.getElementById('mcpp-tools-test');
            return container ? container.textContent.includes('tool_b') : false;
        }""")
        assert not tool_b_visible, "tool_b (disabled im Profil) erscheint in der Übersicht"

        # tool_a (active) muss erscheinen
        tool_a_visible = page.evaluate("""() => {
            var container = document.getElementById('mcpp-tools-test');
            return container ? container.textContent.includes('tool_a') : false;
        }""")
        assert tool_a_visible, "tool_a (active) fehlt in der Übersicht"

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