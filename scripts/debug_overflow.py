#!/usr/bin/env python3
"""
Diagnose: Finde Elemente, die bei 375px Viewport über den Viewport hinausragen.
Startet den Gateway-Server, loggt sich ein, navigiert zur Stats-Seite und
listet alle Elemente mit scrollWidth > clientWidth oder boundingBox.right > 375.
"""
import json
import os
import sys
import time
import threading
from pathlib import Path
from unittest.mock import patch

# Chromium-Env Setup (wie in test_frontend.py)
CHROMIUM_LIB_DIR = Path.home() / ".local" / "chromium-libs" / "extracted" / "usr" / "lib" / "x86_64-linux-gnu"
env = os.environ.copy()
if CHROMIUM_LIB_DIR.exists():
    existing = env.get("LD_LIBRARY_PATH", "")
    env["LD_LIBRARY_PATH"] = f"{CHROMIUM_LIB_DIR}:{existing}" if existing else str(CHROMIUM_LIB_DIR)
    fontconf = CHROMIUM_LIB_DIR.parent.parent.parent / "etc" / "fonts"
    env["FONTCONFIG_PATH"] = str(fontconf)
os.environ.update(env)

from playwright.sync_api import sync_playwright
from fastapi.testclient import TestClient
import uvicorn

# Gateway Setup
sys.path.insert(0, str(Path(__file__).parent))
from gateway import Gateway, GatewayConfig, build_web_app, hash_password

tmp_path = Path("/tmp/debug_gw")
tmp_path.mkdir(exist_ok=True)
users_file = tmp_path / "users.json"
users_file.write_text(json.dumps({
    "admin": {
        "password_hash": hash_password("test-pass-123"),
    }
}))
sessions_file = tmp_path / "sessions.json"

import gateway as gw_module
old_users = gw_module.USERS_PATH
old_sessions = gw_module.SESSION_PATH
gw_module.USERS_PATH = users_file
gw_module.SESSION_PATH = sessions_file

cfg = GatewayConfig()
cfg.upstreams = []
gw = Gateway(cfg)
app = build_web_app(gw)

port = 18766
config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
server = uvicorn.Server(config)
thread = threading.Thread(target=server.run, daemon=True)
thread.start()
time.sleep(1.5)

base_url = f"http://127.0.0.1:{port}"

try:
    with sync_playwright() as p:
        browser = p.chromium.launch(
            env=env,
            args=["--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage"]
        )
        page = browser.new_page(viewport={"width": 375, "height": 667})
        page.goto(base_url + "/login", wait_until="domcontentloaded")
        
        # Login
        page.evaluate("""() => {
            document.querySelector('input[name="username"]').value = 'admin';
            document.querySelector('input[name="password"]').value = 'test-pass-123';
            document.querySelector('form').submit();
        }""")
        page.wait_for_load_state("networkidle")
        
        # Zur Stats-Seite navigieren
        if page.evaluate("window.innerWidth") < 768:
            if not page.evaluate("document.getElementById('sidebar').classList.contains('drawer-open')"):
                page.click("#menu-btn")
                page.wait_for_timeout(300)
        page.click(".nav-item[data-page='stats']")
        page.wait_for_timeout(500)
        
        # Alle Elemente prüfen
        print("\n=== Elemente mit scrollWidth > clientWidth ===")
        overflowing = page.evaluate("""() => {
            const results = [];
            document.querySelectorAll('*').forEach(el => {
                if (el.scrollWidth > el.clientWidth) {
                    results.push({
                        tag: el.tagName,
                        id: el.id,
                        className: el.className,
                        scrollWidth: el.scrollWidth,
                        clientWidth: el.clientWidth,
                        text: el.textContent.substring(0, 50)
                    });
                }
            });
            return results;
        }""")
        for item in overflowing[:20]:
            print(f"{item['tag']}#{item['id']}.{item['className']}: {item['scrollWidth']} > {item['clientWidth']}")
            print(f"  Text: {item['text']}")
        
        print("\n=== Elemente mit boundingBox.right > 375 ===")
        wide_elements = page.evaluate("""() => {
            const results = [];
            document.querySelectorAll('*').forEach(el => {
                const rect = el.getBoundingClientRect();
                if (rect.right > 375 || rect.left < 0) {
                    results.push({
                        tag: el.tagName,
                        id: el.id,
                        className: el.className,
                        left: rect.left,
                        right: rect.right,
                        width: rect.width,
                        text: el.textContent.substring(0, 50)
                    });
                }
            });
            return results;
        }""")
        for item in wide_elements[:20]:
            print(f"{item['tag']}#{item['id']}.{item['className']}: left={item['left']}, right={item['right']}, width={item['width']}")
            print(f"  Text: {item['text']}")
        
        print("\n=== Dokument-Overflow ===")
        doc_info = page.evaluate("""() => ({
            scrollWidth: document.documentElement.scrollWidth,
            clientWidth: document.documentElement.clientWidth,
            bodyScrollWidth: document.body.scrollWidth,
            bodyClientWidth: document.body.clientWidth
        })""")
        print(json.dumps(doc_info, indent=2))
        
        browser.close()
finally:
    server.should_exit = True
    thread.join(timeout=5)
    gw_module.USERS_PATH = old_users
    gw_module.SESSION_PATH = old_sessions