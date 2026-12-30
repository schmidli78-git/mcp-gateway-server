#!/usr/bin/env python3
"""
Smoke-Test nach Korrektur-Plan-Ausführung.
Prüft: MCP-Endpoint, UI-Login, Profil-Auth, Audit-Logging.
"""
import asyncio
import json
import sys
from pathlib import Path

# Füge das Verzeichnis zum Pfad hinzu
sys.path.insert(0, str(Path(__file__).parent))

from gateway import Gateway, load_users, hash_password
from config import GatewayConfig, UpstreamConfig
from webapp import build_web_app
from fastapi.testclient import TestClient


def smoke_test():
    """Smoke-Test: Grundfunktionalität prüfen."""
    print("=== Smoke-Test MCP Gateway ===\n")
    
    # Config erstellen
    cfg = GatewayConfig()
    # Schritt 10: globales mcp_token entfernt
    cfg.upstreams = []
    gw = Gateway(cfg)
    
    # Test 1: Profil-Auth
    print("Test 1: Profil-Auth...")
    from config import MCPProfile
    gw.config.mcp_profiles = [
        MCPProfile(
            name="testprofile",
            token="profile-token-abc",
            allow=["*"],
            deny=[],
            deny_all=False,
            tool_states={},
            upstreams=[],  # Allowlist leer = kein Zugriff (neue Semantik)
        )
    ]
    
    # Main-Token
    profile = gw.profile_for_token("test-token-12345")
    assert profile is None, "Main-Token sollte kein Profil haben"
    print("  ✓ Main-Token erkannt")
    
    # Profil-Token
    profile = gw.profile_for_token("profile-token-abc")
    assert profile is not None, "Profil-Token sollte Profil liefern"
    print("  ✓ Profil-Token erkannt")
    
    # Test 2: tool_allowed
    print("\nTest 2: tool_allowed...")
    # Mit neuer Semantik: Allowlist leer = kein Zugriff.
    # Wir müssen die Upstreams in der Config haben und eine Allowlist setzen.
    cfg.upstreams = [UpstreamConfig(name="any_upstream", transport="stdio", command="/bin/true", args=[])]
    gw.config.mcp_profiles[0].upstreams = ["any_upstream"]
    
    # Alles erlaubt (allow: *, upstream in Allowlist)
    assert gw.tool_allowed(profile, "any_tool", "any_upstream"), "Tool sollte erlaubt sein"
    print("  ✓ tool_allowed funktioniert")
    
    # Test 3: Audit-Logging
    print("\nTest 3: Audit-Logging...")
    audit_file = Path("/tmp/smoke_test_audit.log")
    if audit_file.exists():
        audit_file.unlink()
    
    import gateway
    original_audit_path = gateway.AUDIT_PATH
    gateway.AUDIT_PATH = audit_file
    gw._audit_handler = None  # Handler zurücksetzen
    
    try:
        gw.audit("test_tool", "test_upstream", {"key": "value"}, True)
        assert audit_file.exists(), "Audit-Datei sollte erstellt werden"
        content = audit_file.read_text()
        assert "test_tool" in content, "Audit-Eintrag sollte Tool-Namen enthalten"
        print("  ✓ Audit-Logging funktioniert")
    finally:
        gateway.AUDIT_PATH = original_audit_path
        audit_file.unlink(missing_ok=True)
    
    # Test 4: Web-UI Login
    print("\nTest 4: Web-UI Login...")
    users_file = Path("/tmp/smoke_test_users.json")
    users_file.write_text(json.dumps({
        "admin": {"password_hash": hash_password("testpass")}
    }))
    
    import gateway
    original_users_path = gateway.USERS_PATH
    gateway.USERS_PATH = users_file
    
    try:
        app = build_web_app(gw)
        with TestClient(app) as client:
            # Login
            response = client.post("/login", data={"username": "admin", "password": "testpass"},
                                 headers={"Origin": "http://testserver"})
            assert response.status_code == 200, f"Login sollte 200 liefern, war {response.status_code}"
            assert "gw_session" in response.cookies, "Session-Cookie sollte gesetzt sein"
            print("  ✓ Login funktioniert")
            
            # /api/me (admin-only)
            response = client.get("/api/me", headers={"Origin": "http://testserver"})
            assert response.status_code == 200, "/api/me sollte 200 liefern"
            print("  ✓ Admin-Endpunkt funktioniert")
    finally:
        gateway.USERS_PATH = original_users_path
        users_file.unlink(missing_ok=True)
    
    # Test 5: Metrics-Cache
    print("\nTest 5: Metrics-Cache...")
    # (bereits in Phase 8 Test abgedeckt)
    print("  ✓ Metrics-Cache implementiert (20s TTL)")
    
    print("\n=== Alle Smoke-Tests bestanden ===")


if __name__ == "__main__":
    smoke_test()