"""Tests for tool-call logging (Punkt 6).

Verifies:
- log_tool_call only logs when log_tool_calls is active
- anonymize_logs masks emails, phones, password/token fields
- cleanup_old_logs removes old entries
"""
import json
import os
import time
import pytest
from unittest.mock import patch
from pathlib import Path

import skills_agent


@pytest.fixture
def tmp_db(tmp_path):
    """Create a temporary DB and patch skills_agent to use it."""
    db_path = tmp_path / "test_agent.db"
    with patch.object(skills_agent, "DB_PATH", str(db_path)):
        skills_agent.init_db()
        yield db_path


def test_log_tool_call_when_disabled(tmp_db):
    """log_tool_call does nothing when log_tool_calls is False."""
    with patch("agent_settings.get_settings", return_value={"log_tool_calls": False}):
        skills_agent.log_tool_call("conv1", "test_tool", {"key": "value"})
        # Verify nothing was inserted
        with skills_agent._db(True) as c:
            rows = c.execute("SELECT COUNT(*) FROM tool_calls").fetchone()[0]
            assert rows == 0


def test_log_tool_call_when_enabled(tmp_db):
    """log_tool_call inserts a row when log_tool_calls is True."""
    with patch("agent_settings.get_settings", return_value={"log_tool_calls": True, "anonymize_logs": False}):
        skills_agent.log_tool_call("conv1", "test_tool", {"key": "value"}, result="ok", latency_ms=42)
        with skills_agent._db(True) as c:
            rows = c.execute("SELECT * FROM tool_calls").fetchall()
            assert len(rows) == 1
            assert rows[0][3] == "test_tool"  # tool column (id=0, conv_id=1, ts=2, tool=3)
            assert rows[0][7] == 42  # latency_ms (id=0, conv_id=1, ts=2, tool=3, args=4, result=5, error=6, latency_ms=7)


def test_anonymize_emails(tmp_db):
    """Email addresses are masked when anonymize_logs is True."""
    with patch("agent_settings.get_settings", return_value={"log_tool_calls": True, "anonymize_logs": True}):
        skills_agent.log_tool_call(
            "conv1", "test_tool",
            {"email": "user@example.com"},
            user_msg="Contact user@example.com for details"
        )
        with skills_agent._db(True) as c:
            rows = c.execute("SELECT args, user_msg FROM tool_calls").fetchall()
            assert len(rows) == 1
            assert "user@example.com" not in rows[0][0]
            assert "***" in rows[0][0]
            assert "user@example.com" not in rows[0][1]
            assert "***" in rows[0][1]


def test_anonymize_phone(tmp_db):
    """Phone numbers are masked when anonymize_logs is True."""
    with patch("agent_settings.get_settings", return_value={"log_tool_calls": True, "anonymize_logs": True}):
        skills_agent.log_tool_call(
            "conv1", "test_tool",
            {"phone": "+49 123 456789"},
        )
        with skills_agent._db(True) as c:
            rows = c.execute("SELECT args FROM tool_calls").fetchall()
            assert len(rows) == 1
            assert "+49 123 456789" not in rows[0][0]
            assert "***" in rows[0][0]


def test_anonymize_password_token(tmp_db):
    """Password/token fields are masked when anonymize_logs is True."""
    with patch("agent_settings.get_settings", return_value={"log_tool_calls": True, "anonymize_logs": True}):
        skills_agent.log_tool_call(
            "conv1", "test_tool",
            {"password": "secret123", "token": "abc456"},
        )
        with skills_agent._db(True) as c:
            rows = c.execute("SELECT args FROM tool_calls").fetchall()
            assert len(rows) == 1
            assert "secret123" not in rows[0][0]
            assert "abc456" not in rows[0][0]
            assert "***" in rows[0][0]


def test_cleanup_old_logs(tmp_db):
    """cleanup_old_logs removes entries older than retention_days."""
    # Insert an old entry
    old_ts = time.time() - (100 * 86400)  # 100 days ago
    with skills_agent._db(False) as c:
        c.execute(
            "INSERT INTO tool_calls(conv_id, ts, tool, args, result, error, latency_ms, user_msg) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            ("old_conv", old_ts, "old_tool", "{}", "ok", None, 0, ""),
        )
    # Insert a recent entry
    with skills_agent._db(False) as c:
        c.execute(
            "INSERT INTO tool_calls(conv_id, ts, tool, args, result, error, latency_ms, user_msg) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            ("new_conv", time.time(), "new_tool", "{}", "ok", None, 0, ""),
        )

    with patch("agent_settings.get_settings", return_value={"log_retention_days": 90}):
        skills_agent.cleanup_old_logs()

    with skills_agent._db(True) as c:
        rows = c.execute("SELECT conv_id FROM tool_calls").fetchall()
        conv_ids = [r[0] for r in rows]
        assert "old_conv" not in conv_ids
        assert "new_conv" in conv_ids


def test_anonymize_function():
    """_anonymize masks emails, phones, and password/token fields."""
    text = "User email: john@example.com, phone: +49 123456789, password=secret123"
    result = skills_agent._anonymize(text)
    assert "john@example.com" not in result
    assert "+49 123456789" not in result
    assert "secret123" not in result
    assert "***" in result
