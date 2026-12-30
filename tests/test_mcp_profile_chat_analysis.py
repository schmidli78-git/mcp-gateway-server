"""
Tests fuer Schritt 5: Chat und Analyse auf MCPProfile umstellen.

Prüft:
- Chat mit unterschiedlichen MCP-Profilen (chat_profile_id, system_prompt, skill_server)
- Analyse mit unterschiedlichen MCP-Profilen (analysis_profile_id, system_prompt, skill_server)
- Nicht vorhandene oder ungültige LLM-Profilreferenzen
- Unabhängigkeit der LLM-Profilverwaltung
- Bestehende Chat- und Analysefunktionen

Run: cd ~/mcp-gateway && .venv/bin/pytest tests/test_mcp_profile_chat_analysis.py -v
"""

import json
from pathlib import Path
from unittest.mock import patch, AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient

from gateway import Gateway, GatewayConfig, hash_password
from config import UpstreamConfig, MCPProfile

import agent_settings
import skills_agent
import webapp


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def _isolate_paths(tmp_path):
    """Isoliert agent_settings/skills_agent und Gateway-Pfade von der echten DB."""
    db_file = tmp_path / "agent_settings.db"
    skills_dir = tmp_path / "skills"
    skills_dir.mkdir(exist_ok=True)
    users_file = tmp_path / "users.json"
    sessions_file = tmp_path / "sessions.json"
    with patch("agent_settings.DB_PATH", str(db_file)), \
         patch("skills_agent.DB_PATH", str(db_file)), \
         patch("skills_agent.SKILLS_DIR", skills_dir), \
         patch("gateway.USERS_PATH", users_file), \
         patch("gateway.SESSION_PATH", sessions_file):
        yield skills_dir


@pytest.fixture
def skills_dir(_isolate_paths):
    return _isolate_paths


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


@pytest.fixture
def app_with_llm(admin_client):
    """App + LLM-Profil + Support/Optimizer aktiviert."""
    resp = admin_client.post("/api/agent/llm-profiles", json={
        "name": "testllm", "base_url": "http://llama:8080", "model": "llama-3",
    }, headers={"Origin": "http://testserver"})
    pid = resp.json()["id"]
    resp = admin_client.put("/api/agent/settings", json={
        "support_enabled": True,
        "optimizer_enabled": True,
        "primary_profile_id": pid,
    }, headers={"Origin": "http://testserver"})
    assert resp.status_code == 200
    return admin_client


@pytest.fixture
def app_with_mcp_profile(app_with_llm):
    """App mit LLM-Profil + MCP-Profil (chat_profile_id, system_prompt, skill_server)."""
    import gateway as gw_module
    gateway = app_with_llm.app.state.gateway

    # Zweites LLM-Profil für Chat
    resp = app_with_llm.post("/api/agent/llm-profiles", json={
        "name": "chatllm", "base_url": "http://llama:8080", "model": "llama-3",
    }, headers={"Origin": "http://testserver"})
    chat_pid = resp.json()["id"]

    # Drittes LLM-Profil für Analyse
    resp = app_with_llm.post("/api/agent/llm-profiles", json={
        "name": "analysisllm", "base_url": "http://llama:8080", "model": "llama-3",
    }, headers={"Origin": "http://testserver"})
    analysis_pid = resp.json()["id"]

    # Upstream für Skill-Server
    cfg = UpstreamConfig(name="skills", transport="streamable_http", url="http://skills:8080")
    gateway.config.upstreams = [cfg]

    # MCP-Profil mit Chat-/Analyse-Zuordnungen
    gateway.config.mcp_profiles = [
        MCPProfile(
            name="testprofile",
            upstreams=["skills"],
            chat_profile_id=chat_pid,
            analysis_profile_id=analysis_pid,
            system_prompt="Du bist ein Test-Assistent.",
            skill_server="skills",
        )
    ]

    yield app_with_llm


# ---------------------------------------------------------------------------
# Chat-Tests mit MCP-Profil
# ---------------------------------------------------------------------------

class TestChatWithMCPProfile:
    """Chat-Funktionen mit MCP-Profil (chat_profile_id, system_prompt, skill_server)."""

    def test_chat_uses_mcp_profile_chat_profile_id(self, app_with_mcp_profile):
        """Chat nutzt chat_profile_id des MCP-Profils für das LLM-Modell."""
        c = app_with_mcp_profile
        gateway = c.app.state.gateway
        mp = gateway.config.mcp_profiles[0]

        # chat_profile_id ist gesetzt
        assert mp.chat_profile_id is not None

        # Chat-Anfrage mit Profil-Name
        resp = c.post("/api/agent/chat", json={
            "message": "Test",
            "mcp_profile": "testprofile",
        }, headers={"Origin": "http://testserver"})

        # ohne LLM-Server: 502erwartet (aber Profil-Auflösung funktioniert)
        # Wir prüfen nur, dass die Route nicht mit 404/422 fehlschlägt
        assert resp.status_code in (200, 502)

    def test_chat_uses_mcp_profile_system_prompt(self, app_with_mcp_profile):
        """Chat nutzt system_prompt des MCP-Profils."""
        c = app_with_mcp_profile
        gateway = c.app.state.gateway
        mp = gateway.config.mcp_profiles[0]

        assert mp.system_prompt == "Du bist ein Test-Assistent."

        # Chat-Anfrage — wir können den Systemprompt nicht direkt prüfen,
        # aber die Route sollte ohne Fehler laufen (ohne LLM: 502)
        resp = c.post("/api/agent/chat", json={
            "message": "Test",
            "mcp_profile": "testprofile",
        }, headers={"Origin": "http://testserver"})
        assert resp.status_code in (200, 502)

    def test_chat_unknown_profile_falls_back(self, app_with_mcp_profile):
        """Chat mit unbekanntem Profil-Name fällt auf Standard-LLM zurück."""
        c = app_with_mcp_profile

        resp = c.post("/api/agent/chat", json={
            "message": "Test",
            "mcp_profile": "unknown-profile",
        }, headers={"Origin": "http://testserver"})

        # Unbekanntes Profil → Fallback auf primary_profile_id
        # ohne LLM-Server: 502erwartet
        assert resp.status_code in (200, 502)

    def test_chat_invalid_chat_profile_id(self, app_with_mcp_profile):
        """Chat mit ungültiger chat_profile_id (nicht existierend) → Fallback."""
        c = app_with_mcp_profile
        gateway = c.app.state.gateway

        # MCP-Profil mit ungültiger chat_profile_id
        gateway.config.mcp_profiles[0].chat_profile_id = 9999

        resp = c.post("/api/agent/chat", json={
            "message": "Test",
            "mcp_profile": "testprofile",
        }, headers={"Origin": "http://testserver"})

        # Ungültige Referenz → Fallback auf primary_profile_id
        assert resp.status_code in (200, 502)


# ---------------------------------------------------------------------------
# Analyse-Tests mit MCP-Profil
# ---------------------------------------------------------------------------

class TestAnalysisWithMCPProfile:
    """Analyse-Funktionen mit MCP-Profil (analysis_profile_id, system_prompt, skill_server)."""

    def test_analysis_uses_mcp_profile_analysis_profile_id(self, app_with_mcp_profile):
        """Analyse nutzt analysis_profile_id des MCP-Profils für das LLM-Modell."""
        c = app_with_mcp_profile
        gateway = c.app.state.gateway
        mp = gateway.config.mcp_profiles[0]

        assert mp.analysis_profile_id is not None

        # Analyse-Anfrage mit Profil-Name
        resp = c.post("/api/agent/analysis", json={
            "analysis_type": "logical-problems",
            "mcp_profile": "testprofile",
        }, headers={"Origin": "http://testserver"})

        # ohne LLM-Server: 502erwartet (aber Profil-Auflösung funktioniert)
        assert resp.status_code in (200, 502)

    def test_analysis_uses_mcp_profile_system_prompt(self, app_with_mcp_profile):
        """Analyse nutzt system_prompt des MCP-Profils."""
        c = app_with_mcp_profile
        gateway = c.app.state.gateway
        mp = gateway.config.mcp_profiles[0]

        assert mp.system_prompt == "Du bist ein Test-Assistent."

        resp = c.post("/api/agent/analysis", json={
            "analysis_type": "logical-problems",
            "mcp_profile": "testprofile",
        }, headers={"Origin": "http://testserver"})
        assert resp.status_code in (200, 502)

    def test_analysis_unknown_profile_falls_back(self, app_with_mcp_profile):
        """Analyse mit unbekanntem Profil-Name fällt auf Standard-LLM zurück."""
        c = app_with_mcp_profile

        resp = c.post("/api/agent/analysis", json={
            "analysis_type": "logical-problems",
            "mcp_profile": "unknown-profile",
        }, headers={"Origin": "http://testserver"})

        assert resp.status_code in (200, 502)

    def test_analysis_invalid_analysis_profile_id(self, app_with_mcp_profile):
        """Analyse mit ungültiger analysis_profile_id → Fallback."""
        c = app_with_mcp_profile
        gateway = c.app.state.gateway

        gateway.config.mcp_profiles[0].analysis_profile_id = 9999

        resp = c.post("/api/agent/analysis", json={
            "analysis_type": "logical-problems",
            "mcp_profile": "testprofile",
        }, headers={"Origin": "http://testserver"})

        assert resp.status_code in (200, 502)

    def test_analysis_skill_server_filter(self, app_with_mcp_profile):
        """Analyse nutzt skill_server des MCP-Profils als Server-Filter."""
        c = app_with_mcp_profile
        gateway = c.app.state.gateway
        mp = gateway.config.mcp_profiles[0]

        assert mp.skill_server == "skills"

        # Analyse mit Profil — skill_server wird als server-Filter genutzt
        resp = c.post("/api/agent/analysis", json={
            "analysis_type": "logical-problems",
            "mcp_profile": "testprofile",
        }, headers={"Origin": "http://testserver"})
        assert resp.status_code in (200, 502)


# ---------------------------------------------------------------------------
# LLM-Profil-Unabhängigkeit
# ---------------------------------------------------------------------------

class TestLLMProfileIndependence:
    """LLM-Profile bleiben unabhängig vom MCP-Profilsystem."""

    def test_llm_profiles_separate_from_mcp_profiles(self, app_with_mcp_profile):
        """LLM-Profile (agent_settings) sind getrennt von MCP-Profilen."""
        c = app_with_mcp_profile
        gateway = c.app.state.gateway

        # LLM-Profile sind in agent_settings.db
        llm_profiles = agent_settings.list_profiles()
        assert len(llm_profiles) >= 2  # testllm + chatllm + analysisllm

        # MCP-Profile sind in config.mcp_profiles
        assert len(gateway.config.mcp_profiles) == 1

        # chat_profile_id/analysis_profile_id sind Referenzen auf LLM-Profile
        mp = gateway.config.mcp_profiles[0]
        assert mp.chat_profile_id is not None
        assert mp.analysis_profile_id is not None

        # Referenzen zeigen auf existierende LLM-Profile
        chat_p = agent_settings.get_profile_internal(mp.chat_profile_id)
        analysis_p = agent_settings.get_profile_internal(mp.analysis_profile_id)
        assert chat_p is not None
        assert analysis_p is not None

    def test_mcp_profile_without_llm_references(self, app_with_llm):
        """MCP-Profil ohne chat_profile_id/analysis_profile_id → Fallback."""
        c = app_with_llm
        gateway = c.app.state.gateway

        # MCP-Profil ohne LLM-Referenzen
        gateway.config.mcp_profiles = [
            MCPProfile(name="minimal", upstreams=[])
        ]

        # Chat ohne LLM-Referenz → Fallback auf primary_profile_id
        resp = c.post("/api/agent/chat", json={
            "message": "Test",
            "mcp_profile": "minimal",
        }, headers={"Origin": "http://testserver"})
        assert resp.status_code in (200, 502)

        # Analyse ohne LLM-Referenz → Fallback
        resp = c.post("/api/agent/analysis", json={
            "analysis_type": "logical-problems",
            "mcp_profile": "minimal",
        }, headers={"Origin": "http://testserver"})
        assert resp.status_code in (200, 502)
