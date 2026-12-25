"""Tests for llm_client.py (Punkt 5).

Verifies:
- chat_completion returns content and tool_calls
- run_tool_loop executes tools and respects max_steps
- run_tool_loop appends '[abgebrochen nach n Schritten]' on max_steps
- json.loads on tool args is in try/except (no crash on invalid JSON)
- analysis message limited to 8000 chars (checked in webapp, not here)
"""
import json
import pytest
from unittest.mock import AsyncMock, patch, MagicMock
import httpx

import llm_client


@pytest.fixture
def profile():
    return {
        "base_url": "http://localhost:8080",
        "api_key": "test-key",
        "model": "test-model",
        "name": "test-profile",
    }


@pytest.mark.asyncio
async def test_chat_completion_returns_content(profile):
    """chat_completion returns content from LLM response."""
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "choices": [{"message": {"content": "Hello!", "tool_calls": []}}]
    }
    mock_response.raise_for_status = MagicMock()

    with patch("httpx.AsyncClient.post", new_callable=AsyncMock, return_value=mock_response):
        result = await llm_client.chat_completion(
            profile,
            [{"role": "user", "content": "Hi"}],
            max_tokens=100,
            timeout=10,
        )
        assert result["content"] == "Hello!"
        assert result["tool_calls"] == []


@pytest.mark.asyncio
async def test_chat_completion_with_tools(profile):
    """chat_completion passes tools in payload."""
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "choices": [{"message": {"content": "", "tool_calls": [
            {"id": "tc1", "function": {"name": "test_tool", "arguments": "{}"}}
        ]}}]
    }
    mock_response.raise_for_status = MagicMock()

    with patch("httpx.AsyncClient.post", new_callable=AsyncMock, return_value=mock_response) as mock_post:
        result = await llm_client.chat_completion(
            profile,
            [{"role": "user", "content": "Hi"}],
            tools=[{"type": "function", "function": {"name": "test_tool", "description": "test", "parameters": {}}}],
            max_tokens=100,
            timeout=10,
        )
        # Verify tools were included in the request
        call_args = mock_post.call_args
        payload = call_args[1]["json"] if "json" in call_args[1] else call_args[0][1]
        assert "tools" in payload
        assert len(payload["tools"]) == 1


@pytest.mark.asyncio
async def test_run_tool_loop_no_tools(profile):
    """run_tool_loop returns reply when no tool calls."""
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "choices": [{"message": {"content": "Done!", "tool_calls": []}}]
    }
    mock_response.raise_for_status = MagicMock()

    with patch("httpx.AsyncClient.post", new_callable=AsyncMock, return_value=mock_response):
        result = await llm_client.run_tool_loop(
            profile,
            [{"role": "user", "content": "Hi"}],
            max_steps=5,
            timeout=10,
        )
        assert result["reply"] == "Done!"
        assert result["steps"] == 1
        assert result["profile"] == "test-profile"


@pytest.mark.asyncio
async def test_run_tool_loop_with_tool_calls(profile):
    """run_tool_loop executes tool calls and returns final reply."""
    # First call: tool call
    mock_response_1 = MagicMock()
    mock_response_1.status_code = 200
    mock_response_1.json.return_value = {
        "choices": [{"message": {
            "content": "",
            "tool_calls": [{"id": "tc1", "function": {"name": "load_skill", "arguments": '{"name": "test"}'}}]
        }}]
    }
    mock_response_1.raise_for_status = MagicMock()

    # Second call: final answer
    mock_response_2 = MagicMock()
    mock_response_2.status_code = 200
    mock_response_2.json.return_value = {
        "choices": [{"message": {"content": "Skill loaded!", "tool_calls": []}}]
    }
    mock_response_2.raise_for_status = MagicMock()

    async def tool_runner(name, args):
        return f"Result for {name}"

    with patch("httpx.AsyncClient.post", new_callable=AsyncMock, side_effect=[mock_response_1, mock_response_2]):
        result = await llm_client.run_tool_loop(
            profile,
            [{"role": "user", "content": "Hi"}],
            max_steps=5,
            timeout=10,
            tool_runner=tool_runner,
        )
        assert result["reply"] == "Skill loaded!"
        assert result["steps"] == 2


@pytest.mark.asyncio
async def test_run_tool_loop_max_steps(profile):
    """run_tool_loop appends '[abgebrochen nach n Schritten]' when max_steps reached."""
    # Always returns tool calls (never finishes)
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "choices": [{"message": {
            "content": "Working...",
            "tool_calls": [{"id": "tc1", "function": {"name": "load_skill", "arguments": "{}"}}]
        }}]
    }
    mock_response.raise_for_status = MagicMock()

    async def tool_runner(name, args):
        return "ok"

    with patch("httpx.AsyncClient.post", new_callable=AsyncMock, return_value=mock_response):
        result = await llm_client.run_tool_loop(
            profile,
            [{"role": "user", "content": "Hi"}],
            max_steps=3,
            timeout=10,
            tool_runner=tool_runner,
        )
        assert "[abgebrochen nach 3 Schritten]" in result["reply"]
        assert result["steps"] == 3


@pytest.mark.asyncio
async def test_run_tool_loop_invalid_json_args(profile):
    """run_tool_loop handles invalid JSON in tool arguments gracefully."""
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "choices": [{"message": {
            "content": "",
            "tool_calls": [{"id": "tc1", "function": {"name": "test", "arguments": "not-json"}}]
        }}]
    }
    mock_response.raise_for_status = MagicMock()

    mock_response_2 = MagicMock()
    mock_response_2.status_code = 200
    mock_response_2.json.return_value = {
        "choices": [{"message": {"content": "Done", "tool_calls": []}}]
    }
    mock_response_2.raise_for_status = MagicMock()

    async def tool_runner(name, args):
        return "ok"

    with patch("httpx.AsyncClient.post", new_callable=AsyncMock, side_effect=[mock_response, mock_response_2]):
        result = await llm_client.run_tool_loop(
            profile,
            [{"role": "user", "content": "Hi"}],
            max_steps=5,
            timeout=10,
            tool_runner=tool_runner,
        )
        # Should not crash, args should be {}
        assert result["reply"] == "Done"
