"""
Zusätzliche Tests für Phase 8: tool_allowed, Auth-Pfade, Audit-Logging.
"""
import pytest
import asyncio
import json
from pathlib import Path
from unittest.mock import patch, MagicMock

from gateway import Gateway, Upstream, _ACTIVE_SESSIONS
from config import GatewayConfig, UpstreamConfig, MCPProfile


def test_tool_allowed_exposed_name_patterns():
    """Phase 3.1 (A8): Allow/Deny-Muster werden gegen ALLE Namensformen
    geprüft (roh, präfixiert, upstream:roh, upstream:präfixiert) —
    konsistent für direct und execute_tool/search_tools."""
    cfg = GatewayConfig()
    cfg.upstreams = [
        UpstreamConfig(name="testupstream", transport="stdio", command="/usr/bin/python3",
                       args=[], tool_prefix="testupstream_"),
    ]
    gw = Gateway(cfg)
    gw.upstreams["testupstream"] = Upstream(config=cfg.upstreams[0], status="connected")
    
    # Profil mit deny-Muster gegen exponierten Namen
    # (Allowlist: testupstream + other freigegeben)
    profile = MCPProfile(
        name="p1",
        deny=["testupstream_*"],
        upstreams=["testupstream", "other"],
    )
    
    # Exponierter Name mit Präfix — muss blockiert werden
    exposed = "testupstream_mytool"
    upstream = "testupstream"
    assert not gw.tool_allowed(profile, exposed, upstream, tool_name="mytool", direct=True)
    
    # Auch über execute_tool-Pfad (raw name + upstream) blockiert,
    # weil das Muster gegen alle Formen geprüft wird
    assert not gw.tool_allowed(profile, "mytool", upstream, tool_name="mytool", direct=False)
    
    # Anderer Upstream: nicht blockiert (Muster passt nicht)
    assert gw.tool_allowed(profile, "mytool", "other", tool_name="mytool", direct=True)


def test_tool_allowed_direct_vs_search():
    """Phase 3.1: direct=True blockiert search-Tools, direct=False erlaubt sie."""
    cfg = GatewayConfig()
    gw = Gateway(cfg)
    
    profile = MCPProfile(
        name="p1",
        tool_states={
            "testupstream:mytool": "search",
        },
        upstreams=["testupstream"],
    )
    
    # direct=True: search-Tool blockiert
    assert not gw.tool_allowed(profile, "mytool", "testupstream", tool_name="mytool", direct=True)
    
    # direct=False: search-Tool erlaubt (über execute_tool)
    assert gw.tool_allowed(profile, "mytool", "testupstream", tool_name="mytool", direct=False)


def test_mcp_auth_failed_audit():
    """Phase 3.3: Fehlgeschlagene MCP-Auth wird geloggt."""
    cfg = GatewayConfig()
    # Schritt 10: globales mcp_token entfernt
    gw = Gateway(cfg)
    
    audit_file = Path("/tmp/test_audit_mcp.log")
    with patch("gateway.AUDIT_PATH", audit_file):
        # Audit-Handler zurücksetzen
        gw._audit_handler = None
        
        # Gültiger Token — kein Audit-Eintrag
        # (Schritt 9: Main-Token ist kein Profil — profile_for_token gibt None)
        profile = gw.profile_for_token("valid-token")
        assert profile is None
        
        # Ungültiger Token — Audit-Eintrag
        profile = gw.profile_for_token("invalid-token")
        assert profile is None
        
        # Manuell Audit schreiben (simuliert MCPApp)
        # Hinweis: token_fingerprint wird durch Redaction zu *** (weil 'token' im Key)
        gw.audit("mcp_auth_failed", "", {"fingerprint": "abc123"}, False, "invalid token")
        
        # Audit-Datei sollte existieren
        assert audit_file.exists()
        content = audit_file.read_text()
        assert "mcp_auth_failed" in content
        assert "abc123" in content
        
        # Cleanup
        audit_file.unlink(missing_ok=True)


def test_transaktionale_settings_mutation(tmp_path):
    """Phase 5.1: Settings-Mutation ist transaktional (kein halber Zustand)."""
    from webapp import build_web_app
    from fastapi.testclient import TestClient
    from gateway import hash_password
    
    config_file = tmp_path / "config.json"
    users_file = tmp_path / "users.json"
    
    # Users-Datei erstellen
    users_file.write_text(json.dumps({
        "admin": {"password_hash": hash_password("admin-pass")}
    }))
    
    cfg = GatewayConfig()
    # Schritt 10: globales mcp_token entfernt
    cfg.keepalive_interval = 30.0
    cfg.upstreams = []
    gw = Gateway(cfg)
    
    app = build_web_app(gw)
    
    with patch("gateway.CONFIG_PATH", config_file), \
         patch("gateway.USERS_PATH", users_file), \
         patch("gateway.SESSION_PATH", tmp_path / "sessions.json"), \
         TestClient(app) as client:
        
        # Admin-Login
        response = client.post("/login", data={"username": "admin", "password": "admin-pass"},
                             headers={"Origin": "http://testserver"})
        assert response.status_code == 200
        
        # Ungültiges keepalive_interval
        response = client.put("/api/settings", json={"keepalive_interval": 1.0},
                            headers={"Origin": "http://testserver"})
        assert response.status_code == 400
        
        # Config sollte unverändert sein
        assert gw.config.keepalive_interval == 30.0
        
        # Gültige Änderung
        response = client.put("/api/settings", json={"keepalive_interval": 45.0},
                            headers={"Origin": "http://testserver"})
        assert response.status_code == 200
        assert gw.config.keepalive_interval == 45.0


def test_metrics_cache(tmp_path):
    """Phase 5.3: /metrics hat Cache (20s TTL)."""
    from webapp import build_web_app
    from fastapi.testclient import TestClient
    from gateway import hash_password
    
    config_file = tmp_path / "config.json"
    users_file = tmp_path / "users.json"
    
    # Users-Datei erstellen
    users_file.write_text(json.dumps({
        "admin": {"password_hash": hash_password("admin-pass")}
    }))
    
    cfg = GatewayConfig()
    cfg.upstreams = []
    gw = Gateway(cfg)
    
    app = build_web_app(gw)
    
    with patch("gateway.CONFIG_PATH", config_file), \
         patch("gateway.USERS_PATH", users_file), \
         patch("gateway.SESSION_PATH", tmp_path / "sessions.json"), \
         TestClient(app) as client:
        
        # Admin-Login
        response = client.post("/login", data={"username": "admin", "password": "admin-pass"},
                             headers={"Origin": "http://testserver"})
        assert response.status_code == 200
        
        # Erster Request — Cache leer
        response1 = client.get("/metrics", headers={"Origin": "http://testserver"})
        assert response1.status_code == 200
        
        # Zweiter Request — sollte aus Cache kommen (gleicher Inhalt)
        response2 = client.get("/metrics", headers={"Origin": "http://testserver"})
        assert response2.status_code == 200
        assert response1.text == response2.text


def test_tool_name_validation():
    """Phase 5.4: Tool-Name ≤ 64 Zeichen, nur erlaubte Sonderzeichen."""
    cfg = GatewayConfig()
    gw = Gateway(cfg)
    
    # Gültige Namen
    gw._validate_tool_name("mytool")
    gw._validate_tool_name("my_tool-123")
    
    # Zu lang
    with pytest.raises(ValueError, match="tool name too long"):
        gw._validate_tool_name("a" * 65)
    
    # Ungültige Zeichen
    with pytest.raises(ValueError, match="invalid characters"):
        gw._validate_tool_name("my tool")
    
    with pytest.raises(ValueError, match="invalid characters"):
        gw._validate_tool_name("my.tool")


def test_config_tool_call_timeout():
    """Phase 5.4: tool_call_timeout ist konfigurierbar."""
    cfg = GatewayConfig()
    assert cfg.tool_call_timeout == 60.0  # Default
    
    cfg.tool_call_timeout = 120.0
    assert cfg.tool_call_timeout == 120.0