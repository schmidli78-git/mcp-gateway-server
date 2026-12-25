"""Test der Sicherheitsmechanismen für stdio-Upstreams"""
import json
import requests

BASE_URL = "http://localhost:8765"
COOKIES = "/tmp/gw_cookies.txt"

def load_cookies():
    """Lade Cookies aus Netscape-Format und gib sie als Header-Dict zurück"""
    cookie_header = {}
    with open(COOKIES, 'r') as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            if line.startswith('#HttpOnly_'):
                line = line[len('#HttpOnly_'):]
            elif line.startswith('#'):
                continue
            parts = line.split('\t')
            if len(parts) >= 7:
                domain, _, path, _, _, name, value = parts
                cookie_header[name] = value
    # Gib einen Dict mit Cookie-Werten zurück (für requests headers=)
    return cookie_header

def test_stdio_validation():
    """Teste Validierung für stdio-Kommandos"""
    cookie_dict = load_cookies()
    cookie_header = {"Cookie": "; ".join(f"{k}={v}" for k, v in cookie_dict.items())}
    
    # Cleanup: Vorherige Tests bereinigen
    for name in ['test-bad-cmd', 'test-relative', 'test-valid']:
        requests.delete(
            f"{BASE_URL}/api/upstreams/{name}",
            headers={**cookie_header, "Origin": "http://localhost:8765"}
        )
    
    print("=== Test 1: Ungültiges Kommando (Shell-Metas) ===")
    resp = requests.post(
        f"{BASE_URL}/api/upstreams",
        json={
            "name": "test-bad-cmd",
            "transport": "stdio",
            "command": "/bin/bash; rm -rf /",
            "args": []
        },
        headers={**cookie_header, "Origin": "http://localhost:8765"}
    )
    print(f"Status: {resp.status_code}")
    print(f"Response: {resp.json()}")
    assert resp.status_code == 400
    assert "forbidden characters" in resp.json().get("detail", "")
    
    print("\n=== Test 2: Relativer Pfad ===")
    resp = requests.post(
        f"{BASE_URL}/api/upstreams",
        json={
            "name": "test-relative",
            "transport": "stdio",
            "command": "./malicious.sh",
            "args": []
        },
        headers={**cookie_header, "Origin": "http://localhost:8765"}
    )
    print(f"Status: {resp.status_code}")
    print(f"Response: {resp.json()}")
    assert resp.status_code == 400
    assert "absolute path" in resp.json().get("detail", "")
    
    print("\n=== Test 3: Gültiges Kommando ===")
    resp = requests.post(
        f"{BASE_URL}/api/upstreams",
        json={
            "name": "test-valid",
            "transport": "stdio",
            "command": "/usr/bin/python3",
            "args": ["-c", "print('hello')"]
        },
        headers={**cookie_header, "Origin": "http://localhost:8765"}
    )
    print(f"Status: {resp.status_code}")
    print(f"Response: {resp.json()}")
    assert resp.status_code == 200
    
    # Aufräumen
    requests.delete(
        f"{BASE_URL}/api/upstreams/test-valid",
        headers={**cookie_header, "Origin": "http://localhost:8765"}
    )

if __name__ == "__main__":
    test_stdio_validation()
    print("\n✅ Alle Tests bestanden!")
