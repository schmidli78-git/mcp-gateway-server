"""Tests fuer den Markdown-Renderer (static/markdown.js) und seine Integration.

Prueft:
- Node-Testsuite (tests/js/markdown_test.js) als Subprocess
- Lade-Reihenfolge in templates/web_ui.html (markdown.js vor app.js)
- Markdown nur fuer Assistant-Antworten (statischer Code-Check in app.js)
- Sicherheits-Constraints in markdown.js (keine danger-APIs, kein .style,
  keine Bilder, Links nur http(s)/mailto, MAX_PLAIN=100000)
- i18n-Keys chat.copy_code / chat.code_copied in allen Locale-Dateien
- Route /static/markdown.js liefert 200

Run: cd ~/mcp-gateway && .venv/bin/pytest tests/test_markdown.py -v
"""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from gateway import Gateway, GatewayConfig, hash_password

import webapp

BASE_DIR = Path(__file__).parent.parent
MARKDOWN_JS = BASE_DIR / "static" / "markdown.js"
APP_JS = BASE_DIR / "static" / "app.js"
WEB_UI_HTML = BASE_DIR / "templates" / "web_ui.html"
LOCALES_DIR = BASE_DIR / "templates" / "locales"
JS_TEST = BASE_DIR / "tests" / "js" / "markdown_test.js"

LOCALE_FILES = ["de.json", "en.json", "fr.json", "it.json"]

# Danger-APIs, die der Renderer nicht verwenden darf (nur Code, keine Kommentare).
FORBIDDEN_TOKENS = [
    "innerHTML",
    "outerHTML",
    "insertAdjacentHTML",
    "document.write",
    "eval(",
    ".style",
]


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def admin_client(tmp_path):
    """TestClient mit Admin-Login (CSRF: Origin-Header noetig)."""
    import gateway as gw_module
    users_file = gw_module.USERS_PATH
    users_file.parent.mkdir(parents=True, exist_ok=True)
    users = {"admin": {"password_hash": hash_password("changeme")}}
    gw_module.save_users(users)
    cfg = GatewayConfig()
    gw = Gateway(cfg)
    app = webapp.build_web_app(gw)
    with TestClient(app) as c:
        c.post("/login", data={"username": "admin", "password": "changeme"},
               headers={"Origin": "http://testserver"})
        yield c


def _strip_comments_and_strings(source: str) -> str:
    """Entfernt Zeilen- und Block-Kommentare, damit nur echter Code geprueft wird.

    Der Header-Kommentar von markdown.js nennt die verbotenen APIs beim Namen;
    diese Nennung darf keinen Treffer ausloesen.
    """
    source = re.sub(r"/\*.*?\*/", "", source, flags=re.DOTALL)
    source = re.sub(r"//[^\n]*", "", source)
    return source


# ---------------------------------------------------------------------------
# Node-Testsuite
# ---------------------------------------------------------------------------

@pytest.mark.skipif(shutil.which("node") is None, reason="node nicht installiert")
def test_markdown_js_node_suite():
    """Die Node-Testsuite fuer markdown.js muss gruen sein.

    Exit-Code 77 = jsdom fehlt -> pytest.skip (kein Fehler).
    """
    assert JS_TEST.exists(), f"Node-Test fehlt: {JS_TEST}"
    result = subprocess.run(
        ["node", str(JS_TEST)],
        capture_output=True, text=True, timeout=120,
    )
    if result.returncode == 77:
        pytest.skip("jsdom nicht installiert (markdown_test exit 77)")
    assert result.returncode == 0, (
        f"markdown_test fehlgeschlagen (exit {result.returncode}):\n"
        f"{result.stdout}\n{result.stderr}"
    )
    assert "fehlgeschlagen" not in result.stdout.splitlines()[-1] or \
        "0 fehlgeschlagen" in result.stdout


# ---------------------------------------------------------------------------
# HTML-Integration
# ---------------------------------------------------------------------------

def test_markdown_js_loaded_before_app_js():
    """markdown.js muss vor app.js eingebunden sein (Renderer-Verfuegbarkeit)."""
    html = WEB_UI_HTML.read_text(encoding="utf-8")
    md_pos = html.find("/static/markdown.js")
    app_pos = html.find("/static/app.js")
    assert md_pos != -1, "markdown.js nicht in web_ui.html eingebunden"
    assert app_pos != -1, "app.js nicht in web_ui.html eingebunden"
    assert md_pos < app_pos, "markdown.js muss vor app.js geladen werden"


def test_markdown_only_for_assistant_messages():
    """renderChatMessage nutzt Markdown nur bei role === 'assistant'."""
    src = APP_JS.read_text(encoding="utf-8")
    assert "role === 'assistant' && window.MarkdownRender" in src, (
        "renderChatMessage schaltet Markdown nicht korrekt auf Assistant"
    )
    # Fallback bei Render-Fehler: textContent statt HTML
    assert "bubble.textContent = text" in src


# ---------------------------------------------------------------------------
# Sicherheits-Constraints in markdown.js
# ---------------------------------------------------------------------------

def test_markdown_js_has_no_dangerous_apis():
    """Keine innerHTML/outerHTML/insertAdjacentHTML/document.write/eval/.style im Code."""
    src = _strip_comments_and_strings(MARKDOWN_JS.read_text(encoding="utf-8"))
    for token in FORBIDDEN_TOKENS:
        assert token not in src, f"Verbotenes Token gefunden: {token}"


def test_markdown_js_links_only_http_and_mailto():
    """Links nur http(s):// und mailto: (safeUrl-Guard)."""
    src = MARKDOWN_JS.read_text(encoding="utf-8")
    assert re.search(r"https\?:\\/\\/", src), "safeUrl prueft kein http(s)-Schema"
    assert "mailto:" in src, "safeUrl prueft kein mailto-Schema"


def test_markdown_js_no_image_loading():
    """Bilder werden nie geladen — kein <img>, kein Image-Objekt."""
    src = _strip_comments_and_strings(MARKDOWN_JS.read_text(encoding="utf-8"))
    assert "<img" not in src.lower(), "Renderer erzeugt <img>-Tags"
    assert "new Image(" not in src, "Renderer erzeugt Image-Objekte"
    assert "createElement('img')" not in src, "Renderer erzeugt img-Elemente"


def test_markdown_js_plain_limit():
    """Input ueber 100000 Zeichen wird als Klartext gerendert (md-plain)."""
    src = MARKDOWN_JS.read_text(encoding="utf-8")
    assert "MAX_PLAIN = 100000" in src, "MAX_PLAIN-Grenze fehlt oder falsch"
    assert "md-plain" in src, "Klasse md-plain fuer Klartext-Fallback fehlt"


# ---------------------------------------------------------------------------
# i18n
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("locale", LOCALE_FILES)
def test_locale_has_chat_copy_keys(locale):
    """Alle Locale-Dateien enthalten chat.copy_code und chat.code_copied."""
    path = LOCALES_DIR / locale
    assert path.exists(), f"Locale-Datei fehlt: {locale}"
    data = json.loads(path.read_text(encoding="utf-8"))
    chat = data.get("chat", {})
    assert "copy_code" in chat, f"{locale}: chat.copy_code fehlt"
    assert "code_copied" in chat, f"{locale}: chat.code_copied fehlt"
    assert isinstance(chat["copy_code"], str) and chat["copy_code"]
    assert isinstance(chat["code_copied"], str) and chat["code_copied"]


def test_locale_files_have_identical_key_sets():
    """Alle Locale-Dateien haben identische Schluesselmaenge (chat-Bereich)."""
    key_sets = {}
    for locale in LOCALE_FILES:
        data = json.loads((LOCALES_DIR / locale).read_text(encoding="utf-8"))
        key_sets[locale] = set(data.get("chat", {}).keys())
    reference = key_sets["de.json"]
    for locale, keys in key_sets.items():
        assert keys == reference, (
            f"{locale}: chat-Keys weichen ab — fehlt {reference - keys}, "
            f"zusaetzlich {keys - reference}"
        )


# ---------------------------------------------------------------------------
# Route
# ---------------------------------------------------------------------------

def test_static_markdown_js_route(admin_client):
    """GET /static/markdown.js liefert 200 mit JavaScript-Media-Type."""
    resp = admin_client.get("/static/markdown.js")
    assert resp.status_code == 200
    assert "javascript" in resp.headers.get("content-type", "")
    assert "MarkdownRender" in resp.text