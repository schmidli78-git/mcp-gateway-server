"""Statische Tests für den Optimizer-UI-Umbau (ohne Browser)."""
import re
from pathlib import Path

APP_JS = Path(__file__).parent.parent / "static" / "app.js"
WEB_UI = Path(__file__).parent.parent / "templates" / "web_ui.html"
LOCALES = Path(__file__).parent.parent / "templates" / "locales"


def test_run_optimizer_analysis_uses_chat_chain():
    """runOptimizerAnalysis nutzt renderChatMessage mit _CHAT_CONTAINERS, nicht optimizer-messages."""
    js = APP_JS.read_text()
    # Finde runOptimizerAnalysis Funktion
    match = re.search(r"async function runOptimizerAnalysis\(\).*?^}", js, re.MULTILINE | re.DOTALL)
    assert match, "runOptimizerAnalysis nicht gefunden"
    func_body = match.group(0)
    # Darf nicht optimizer-messages verwenden
    assert "optimizer-messages" not in func_body, "runOptimizerAnalysis verwendet noch optimizer-messages"
    # Muss renderChatMessage mit _CHAT_CONTAINERS verwenden
    assert "renderChatMessage" in func_body, "runOptimizerAnalysis verwendet nicht renderChatMessage"
    assert "_CHAT_CONTAINERS" in func_body, "runOptimizerAnalysis verwendet nicht _CHAT_CONTAINERS"


def test_poll_optimizer_job_uses_chat_chain():
    """pollOptimizerJob nutzt renderChatMessage mit _CHAT_CONTAINERS, nicht optimizer-messages."""
    js = APP_JS.read_text()
    # Finde pollOptimizerJob Funktion
    match = re.search(r"function pollOptimizerJob\(.*?^}", js, re.MULTILINE | re.DOTALL)
    assert match, "pollOptimizerJob nicht gefunden"
    func_body = match.group(0)
    # Darf nicht optimizer-messages verwenden
    assert "optimizer-messages" not in func_body, "pollOptimizerJob verwendet noch optimizer-messages"
    # Muss renderChatMessage mit _CHAT_CONTAINERS verwenden
    assert "renderChatMessage" in func_body, "pollOptimizerJob verwendet nicht renderChatMessage"
    assert "_CHAT_CONTAINERS" in func_body, "pollOptimizerJob verwendet nicht _CHAT_CONTAINERS"


def test_web_ui_has_no_optimizer_messages_container():
    """web_ui.html enthält keinen Container id="optimizer-messages"."""
    html = WEB_UI.read_text()
    assert 'id="optimizer-messages"' not in html, "web_ui.html enthält noch id=\"optimizer-messages\""


def test_send_chat_message_checks_both_busy_flags():
    """sendChatMessage prüft _chatBusy und _optimizerBusy."""
    js = APP_JS.read_text()
    # Finde sendChatMessage Funktion
    match = re.search(r"async function sendChatMessage\(\).*?^}", js, re.MULTILINE | re.DOTALL)
    assert match, "sendChatMessage nicht gefunden"
    func_body = match.group(0)
    # Muss beide Flags prüfen
    assert "_chatBusy" in func_body, "sendChatMessage prüft nicht _chatBusy"
    assert "_optimizerBusy" in func_body, "sendChatMessage prüft nicht _optimizerBusy"


def test_run_optimizer_analysis_checks_both_busy_flags():
    """runOptimizerAnalysis prüft _chatBusy und _optimizerBusy."""
    js = APP_JS.read_text()
    # Finde runOptimizerAnalysis Funktion
    match = re.search(r"async function runOptimizerAnalysis\(\).*?^}", js, re.MULTILINE | re.DOTALL)
    assert match, "runOptimizerAnalysis nicht gefunden"
    func_body = match.group(0)
    # Muss beide Flags prüfen
    assert "_chatBusy" in func_body, "runOptimizerAnalysis prüft nicht _chatBusy"
    assert "_optimizerBusy" in func_body, "runOptimizerAnalysis prüft nicht _optimizerBusy"


def test_i18n_keys_exist_in_all_locales():
    """Alle neuen i18n-Schlüssel existieren in allen Sprachdateien."""
    required_keys = [
        "optimizer.choose_analysis",
        "optimizer.err_send",
        "optimizer.err_job",
        "optimizer.err_poll",
    ]
    locale_files = list(LOCALES.glob("*.json"))
    assert len(locale_files) >= 4, f"Erwartet mindestens 4 Locale-Dateien, gefunden: {len(locale_files)}"
    
    for locale_file in locale_files:
        import json
        data = json.loads(locale_file.read_text())
        for key in required_keys:
            # Schlüssel ist verschachtelt: optimizer.choose_analysis -> data["optimizer"]["choose_analysis"]
            parts = key.split(".")
            value = data
            for part in parts:
                assert part in value, f"Schlüssel {key} fehlt in {locale_file.name}"
                value = value[part]