"""
Tests für Event-Loop (Punkt 3).

Run: cd ~/mcp-gateway && .venv/bin/pytest tests/test_event_loop.py -v
"""

import asyncio
import json
import time
from unittest.mock import patch, AsyncMock
import pytest
from fastapi.testclient import TestClient
from gateway import Gateway, GatewayConfig, build_web_app, hash_password


@pytest.fixture(autouse=True)
def _isolate_paths(tmp_path):
    """Isoliert alle Dateipfade vom echten Projektverzeichnis."""
    cfg_file = tmp_path / "config.json"
    users_file = tmp_path / "users.json"
    users_file.write_text(json.dumps({
        "admin": {"password_hash": hash_password("admin-pass")},
    }))
    sessions_file = tmp_path / "sessions.json"
    tool_state_file = tmp_path / "tool_state.json"
    audit_file = tmp_path / "audit.log"
    with patch("config.CONFIG_PATH", cfg_file), \
         patch("gateway.USERS_PATH", users_file), \
         patch("gateway.SESSION_PATH", sessions_file), \
         patch("gateway.TOOL_STATE_PATH", tool_state_file), \
         patch("gateway.AUDIT_PATH", audit_file):
        yield


def test_health_responds_during_slow_chat_call(tmp_path):
    """Während ein (gemockter, langsamer) Chat-Aufruf läuft, antwortet /health sofort.
    
    Verifies that the event loop is not blocked during slow chat calls.
    The chat call is mocked to sleep for 2 seconds, but /health should
    still respond quickly because it runs in a threadpool.
    """
    cfg = GatewayConfig()
    cfg.upstreams = []
    gw = Gateway(cfg)
    app = build_web_app(gw)
    
    with TestClient(app) as client:
        # Login als admin
        client.post("/login", data={"username": "admin", "password": "admin-pass"},
                   headers={"Origin": "http://testserver"})
        
        # Mock the LLM call to be slow (2 seconds)
        async def slow_llm_call(*args, **kwargs):
            await asyncio.sleep(2)
            return {"choices": [{"message": {"content": "Mocked response"}}]}
        
        # Patch httpx.AsyncClient.post to be slow
        with patch("httpx.AsyncClient.post", new_callable=AsyncMock, side_effect=slow_llm_call):
            # Start the chat request in a background thread
            import threading
            chat_result = None
            
            def make_chat_request():
                nonlocal chat_result
                resp = client.post("/api/agent/chat",
                                  json={"message": "test"},
                                  headers={"Origin": "http://testserver"})
                chat_result = resp
            
            thread = threading.Thread(target=make_chat_request)
            thread.start()
            
            # While chat is running, check that /health responds quickly
            time.sleep(0.5)  # Give chat time to start
            
            start_time = time.time()
            resp = client.get("/health")
            elapsed = time.time() - start_time
            
            assert resp.status_code == 200
            assert elapsed < 1.0, f"Health check took {elapsed:.2f}s, should be < 1s"
            
            # Wait for chat to complete
            thread.join(timeout=5)
            assert chat_result is not None