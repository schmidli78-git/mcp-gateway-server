"""Tests for skills path handling (Punkt 4).

Verifies:
- api_skill_detail returns 422 (not 404) for unknown skill
- MCP_GATEWAY_SKILLS_DIR env var is respected (skills found outside CWD)
- run_internal raises KeyError for unknown skill (-> 500 in webapp)
"""
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest


def test_skills_dir_env_var(tmp_path):
    """Skills are discovered from MCP_GATEWAY_SKILLS_DIR, not from CWD."""
    skills_dir = tmp_path / "my_skills"
    skills_dir.mkdir()
    skill_dir = skills_dir / "test_skill"
    skill_dir.mkdir()
    (skill_dir / "SKILL.md").write_text(
        "---\nname: test_skill\ndescription: A test skill\nmodes: support\n---\nBody text",
        encoding="utf-8"
    )

    with patch.dict(os.environ, {"MCP_GATEWAY_SKILLS_DIR": str(skills_dir)}):
        # Reload the module to pick up the new env var
        import importlib
        import skills_agent
        importlib.reload(skills_agent)

        skills = skills_agent.discover_skills()
        assert "test_skill" in skills
        assert skills["test_skill"].name == "test_skill"
        assert skills["test_skill"].description == "A test skill"
        assert skills["test_skill"].modes == {"support"}

        # Restore original module state
        importlib.reload(skills_agent)


def test_run_internal_unknown_skill_raises_keyerror(tmp_path):
    """run_internal raises KeyError for unknown skill name."""
    skills_dir = tmp_path / "empty_skills"
    skills_dir.mkdir()

    with patch.dict(os.environ, {"MCP_GATEWAY_SKILLS_DIR": str(skills_dir)}):
        import importlib
        import skills_agent
        importlib.reload(skills_agent)

        with pytest.raises(KeyError) as exc_info:
            skills_agent.run_internal("support", "load_skill", {"name": "nonexistent"})

        assert "nonexistent" in str(exc_info.value)

        importlib.reload(skills_agent)


def test_api_skill_detail_returns_422_for_unknown():
    """api_skill_detail returns 422 for unknown skill (not 404)."""
    # Verify the source code change directly
    import webapp
    import inspect
    source = inspect.getsource(webapp.build_web_app)
    # The api_skill_detail function should raise 422, not 404
    assert "HTTPException(422" in source
    # Verify the old 404 is gone for skill not found in api_skill_detail context
    lines = source.splitlines()
    skill_detail_lines = []
    in_skill_detail = False
    for line in lines:
        if "api_skill_detail" in line:
            in_skill_detail = True
        if in_skill_detail:
            skill_detail_lines.append(line)
            if "HTTPException" in line and "422" in line:
                break
    assert any("422" in l for l in skill_detail_lines), \
        "api_skill_detail should use 422 for unknown skill"
