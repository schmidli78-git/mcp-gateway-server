"""SEP-2640 Skills Extension: Integrationstests mit echtem MCP-Transport.

Prüft den vollständigen Ablauf über Streamable-HTTP:
- Client verbindet sich mit dem Gateway
- Client erkennt die Skills Extension
- Client ruft skills/list auf
- Client ruft skills/get auf
- Client liest die SKILL.md über MCP Resources
- Client liest eine zusätzliche Datei aus scripts/
- Client liest eine Datei aus references/
- Client versucht den Zugriff auf einen deaktivierten Skill
- Client versucht einen nicht autorisierten direkten Resource-Zugriff
- Client ruft einen verschachtelten Skill ab
"""
import asyncio
import json
import shutil
import socket
import threading
import time
from pathlib import Path

import pytest
import uvicorn

import skills_agent
from gateway import Gateway, GatewayConfig, build_web_app, INTERNAL_SKILL_SERVER
from config import MCPProfile
import mcp_server

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
import mcp.types as types
from pydantic import TypeAdapter

_DICT_ADAPTER = TypeAdapter(dict)


# ---------------------------------------------------------------------------
# Test-Skills anlegen (tmp-Verzeichnis)
# ---------------------------------------------------------------------------

def _make_skills_dir(tmp_path: Path) -> Path:
    """Skills-Verzeichnis mit Test-Skills anlegen."""
    skills_dir = tmp_path / "skills"
    skills_dir.mkdir(exist_ok=True)

    # Flacher Skill mit SKILL.md + scripts + references
    skill1 = skills_dir / "test-skill"
    skill1.mkdir()
    (skill1 / "SKILL.md").write_text(
        "---\n"
        "name: test-skill\n"
        "description: A test skill for SEP-2640 integration\n"
        "version: 1.0\n"
        "modes: support\n"
        "---\n"
        "# Test Skill\n"
        "This is a test skill.\n"
    )
    scripts = skill1 / "scripts"
    scripts.mkdir()
    (scripts / "helper.py").write_text("# helper script\nprint('hello')\n")
    refs = skill1 / "references"
    refs.mkdir()
    (refs / "GUIDE.md").write_text("# Guide\nReference documentation.\n")

    # Verschachtelter Skill
    nested = skills_dir / "outer" / "inner"
    nested.mkdir(parents=True)
    (nested / "SKILL.md").write_text(
        "---\n"
        "name: inner\n"
        "description: A nested test skill\n"
        "version: 1.0\n"
        "modes: support\n"
        "---\n"
        "# Inner Skill\n"
        "Nested skill content.\n"
    )
    (nested / "extra.txt").write_text("extra file\n")

    return skills_dir


# ---------------------------------------------------------------------------
# Fixture: Gateway + uvicorn-Server in einem Thread
# ---------------------------------------------------------------------------

@pytest.fixture
def server_env(tmp_path, monkeypatch):
    """Startet das Gateway mit Test-Skills und liefert (url, token, skills_dir)."""
    skills_dir = _make_skills_dir(tmp_path)
    monkeypatch.setattr(skills_agent, "SKILLS_DIR", skills_dir)

    token = "integration-test-token-12345678901234567890"
    cfg = GatewayConfig()
    cfg.mcp_profiles = [MCPProfile(
        name="IntegrationTest",
        is_default=True,
        token=token,
        skill_states={"test-skill": "enabled", "inner": "enabled", "forbidden-skill": "disabled"},
    )]
    gw = Gateway(cfg)
    gw._mcp_nets = []
    app = build_web_app(gw)

    # Freien Port finden
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]

    # Server in einem Event-Loop bauen (build_mcp_server ist async)
    loop = asyncio.new_event_loop()
    server = loop.run_until_complete(_build_server(gw))
    loop.close()
    from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
    session_manager = StreamableHTTPSessionManager(
        app=server, json_response=True, stateless=True,
    )

    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def lifespan(_app):
        async with session_manager.run():
            yield

    app.router.lifespan_context = lifespan

    # MCP-Endpoint wie in gateway.main() mounten
    class MCPApp:
        async def __call__(self, scope, receive, send):
            if scope["type"] != "http":
                raise RuntimeError("MCP endpoint only supports HTTP")
            hdrs = dict(scope.get("headers", []))
            auth = hdrs.get(b"authorization", b"").decode("utf-8", "replace")
            bearer = auth[7:].encode() if auth.startswith("Bearer ") else b""
            path = scope.get("path", "").rstrip("/")
            path_token = path[len("/mcp/"):].encode() if path.startswith("/mcp/") else b""
            token_val = bearer.decode("utf-8", "replace") if bearer else path_token.decode("utf-8", "replace")
            profile = gw.profile_for_token(token_val)
            if profile is None:
                await send({"type": "http.response.start", "status": 404,
                            "headers": [[b"content-type", b"application/json"]]})
                await send({"type": "http.response.body", "body": b'{"error":"not_found"}'})
                return
            scope = dict(scope)
            scope["path"] = "/mcp"
            scope["raw_path"] = b"/mcp"
            acc = hdrs.get(b"accept", b"").decode("utf-8", "replace")
            if "application/json" not in acc or "text/event-stream" not in acc:
                scope["headers"] = [(k, v) for k, v in scope["headers"] if k != b"accept"] \
                    + [(b"accept", b"application/json, text/event-stream")]
            from mcp_context import _MCP_TOKEN
            tok_var = _MCP_TOKEN.set(token_val)
            try:
                await session_manager.handle_request(scope, receive, send)
            finally:
                _MCP_TOKEN.reset(tok_var)

    mcp_app = MCPApp()
    original_app = app

    class Router:
        async def __call__(self, scope, receive, send):
            if scope["type"] == "http":
                path = scope.get("path", "").rstrip("/")
                if path == "/mcp" or path.startswith("/mcp/"):
                    await mcp_app(scope, receive, send)
                else:
                    await original_app(scope, receive, send)
            else:
                await original_app(scope, receive, send)

    router = Router()
    # Router delegiert lifespan an den original app (session_manager.run() muss laufen)
    class LifespanRouter:
        async def __call__(self, scope, receive, send):
            if scope["type"] == "lifespan":
                # Lifespan an den original app delegieren
                await original_app(scope, receive, send)
            else:
                await router(scope, receive, send)
    uvicorn_config = uvicorn.Config(LifespanRouter(), host="127.0.0.1", port=port,
                                    log_level="warning", access_log=False)
    srv = uvicorn.Server(uvicorn_config)

    thread = threading.Thread(target=srv.run, daemon=True)
    thread.start()
    # Warten bis der Server läuft
    for _ in range(50):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                break
        except OSError:
            time.sleep(0.1)
    else:
        pytest.fail("uvicorn server did not start")

    yield f"http://127.0.0.1:{port}/mcp", token, skills_dir

    srv.should_exit = True
    thread.join(timeout=5)


async def _build_server(gw):
    return await mcp_server.build_mcp_server(gw)


# ---------------------------------------------------------------------------
# Integrationstests
# ---------------------------------------------------------------------------

async def _connect(url, token):
    """Verbindet einen MCP-Client und initialisiert ihn."""
    import httpx2
    client = httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"})
    async with streamable_http_client(url, http_client=client) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            return session


@pytest.mark.asyncio
async def test_client_detects_skills_extension(server_env):
    """Client erkennt die Skills Extension.

    Hinweis: extensions in capabilities wird auf 2025-11-25 nicht 
    unterstützt (Wire-Model ohne extensions-Feld). Die Extension 
    wird über skills/list/skills/get entdeckt, nicht über capabilities.
    """
    url, token, _ = server_env
    import httpx2
    client = httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"})
    async with streamable_http_client(url, http_client=client) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            caps = session.server_capabilities
            assert caps is not None
            # resources capability muss deklariert sein (SEP-2640)
            assert caps.resources is not None
            # skills/list muss aufrufbar sein (Extension-Discovery)
            req = types.Request(method="skills/list", params=types.PaginatedRequestParams())
            result = await session.send_request(req, _DICT_ADAPTER)
            assert result["resultType"] == "complete"
            assert "skills" in result


@pytest.mark.asyncio
async def test_skills_list(server_env):
    """skills/list liefert SEP-2640-konforme Entries."""
    url, token, _ = server_env
    import httpx2
    client = httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"})
    async with streamable_http_client(url, http_client=client) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            req = types.Request(method="skills/list", params=types.PaginatedRequestParams())
            result = await session.send_request(req, _DICT_ADAPTER)
            assert result["resultType"] == "complete"
            skills = result["skills"]
            assert len(skills) >= 2  # test-skill + inner
            for entry in skills:
                assert "uri" in entry
                assert entry["uri"].startswith("skill://")
                assert "frontmatter" in entry
                assert "name" in entry["frontmatter"]
                assert "description" in entry["frontmatter"]
                assert "resources" in entry
                assert isinstance(entry["resources"], list)
                for r in entry["resources"]:
                    assert "uri" in r
                    assert "digest" in r
                    assert r["digest"].startswith("sha256:")
                    assert "size" in r
                    assert isinstance(r["size"], int)


@pytest.mark.asyncio
async def test_skills_get(server_env):
    """skills/get liefert den Skill-Eintrag per URI."""
    url, token, _ = server_env
    import httpx2
    client = httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"})
    async with streamable_http_client(url, http_client=client) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            req = types.Request(
                method="skills/get",
                params=types.ReadResourceRequestParams(uri="skill://test-skill/SKILL.md"),
            )
            result = await session.send_request(req, _DICT_ADAPTER)
            assert result["resultType"] == "complete"
            skill = result["skill"]
            assert skill["uri"] == "skill://test-skill/SKILL.md"
            assert skill["frontmatter"]["name"] == "test-skill"
            assert len(skill["resources"]) >= 3  # SKILL.md + scripts + references


@pytest.mark.asyncio
async def test_skills_get_unknown_skill(server_env):
    """skills/get für unbekannten Skill liefert -32602."""
    url, token, _ = server_env
    import httpx2
    client = httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"})
    async with streamable_http_client(url, http_client=client) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            req = types.Request(
                method="skills/get",
                params=types.ReadResourceRequestParams(uri="skill://nonexistent/SKILL.md"),
            )
            from mcp.shared.exceptions import MCPError
            with pytest.raises(MCPError) as exc_info:
                await session.send_request(req, _DICT_ADAPTER)
            assert exc_info.value.code == -32602


@pytest.mark.asyncio
async def test_resources_read_skill_md(server_env):
    """resources/read liest SKILL.md."""
    url, token, _ = server_env
    import httpx2
    client = httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"})
    async with streamable_http_client(url, http_client=client) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            result = await session.read_resource("skill://test-skill/SKILL.md")
            assert len(result.contents) == 1
            content = result.contents[0]
            assert content.uri == "skill://test-skill/SKILL.md"
            assert "# Test Skill" in content.text


@pytest.mark.asyncio
async def test_resources_read_scripts(server_env):
    """resources/read liest eine Datei aus scripts/."""
    url, token, _ = server_env
    import httpx2
    client = httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"})
    async with streamable_http_client(url, http_client=client) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            result = await session.read_resource("skill://test-skill/scripts/helper.py")
            assert len(result.contents) == 1
            assert "helper script" in result.contents[0].text


@pytest.mark.asyncio
async def test_resources_read_references(server_env):
    """resources/read liest eine Datei aus references/."""
    url, token, _ = server_env
    import httpx2
    client = httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"})
    async with streamable_http_client(url, http_client=client) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            result = await session.read_resource("skill://test-skill/references/GUIDE.md")
            assert len(result.contents) == 1
            assert "Reference documentation" in result.contents[0].text


@pytest.mark.asyncio
async def test_resources_read_nested_skill(server_env):
    """resources/read liest einen verschachtelten Skill."""
    url, token, _ = server_env
    import httpx2
    client = httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"})
    async with streamable_http_client(url, http_client=client) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            result = await session.read_resource("skill://outer/inner/SKILL.md")
            assert len(result.contents) == 1
            assert "# Inner Skill" in result.contents[0].text


@pytest.mark.asyncio
async def test_disabled_skill_denied(server_env):
    """Deaktivierter Skill ist weder über skills/get noch resources/read zugänglich."""
    url, token, skills_dir = server_env
    # Skill deaktivieren
    # (skill_states ist im Profil; wir testen über ein zweites Profil mit deaktiviertem Skill)
    # Hier: test-skill ist enabled, wir testen einen nicht gelisteten Skill
    # Stattdessen: Skill-Datei direkt löschen und prüfen, dass skills/get 404 gibt
    # Besser: wir testen mit einem Skill, der nicht im Profil erlaubt ist
    # Da skill_states nur test-skill und inner erlaubt, teste wir einen dritten Skill
    (skills_dir / "forbidden-skill").mkdir()
    (skills_dir / "forbidden-skill" / "SKILL.md").write_text(
        "---\nname: forbidden-skill\ndescription: forbidden\n---\n# Forbidden\n"
    )
    import httpx2
    client = httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"})
    async with streamable_http_client(url, http_client=client) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            # skills/get für nicht erlaubten Skill
            from mcp.shared.exceptions import MCPError
            req = types.Request(
                method="skills/get",
                params=types.ReadResourceRequestParams(uri="skill://forbidden-skill/SKILL.md"),
            )
            with pytest.raises(MCPError) as exc_info:
                await session.send_request(req, _DICT_ADAPTER)
            assert exc_info.value.code == -32602
            # resources/read für nicht erlaubten Skill
            with pytest.raises(MCPError) as exc_info:
                await session.read_resource("skill://forbidden-skill/SKILL.md")
            assert exc_info.value.code == -32602


@pytest.mark.asyncio
async def test_path_traversal_denied(server_env):
    """Path-Traversal wird abgelehnt."""
    url, token, _ = server_env
    import httpx2
    client = httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"})
    async with streamable_http_client(url, http_client=client) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            from mcp.shared.exceptions import MCPError
            with pytest.raises(MCPError) as exc_info:
                await session.read_resource("skill://test-skill/../../../etc/passwd")
            assert exc_info.value.code == -32602


@pytest.mark.asyncio
async def test_pagination(server_env):
    """skills/list Pagination funktioniert (cursor/nextCursor)."""
    url, token, _ = server_env
    import httpx2
    client = httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"})
    async with streamable_http_client(url, http_client=client) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            # Erste Seite
            req = types.Request(method="skills/list", params=types.PaginatedRequestParams())
            result = await session.send_request(req, _DICT_ADAPTER)
            assert result["resultType"] == "complete"
            # Bei wenigen Skills: kein nextCursor
            if "nextCursor" in result:
                # Zweite Seite anfordern
                req2 = types.Request(
                    method="skills/list",
                    params=types.PaginatedRequestParams(cursor=result["nextCursor"]),
                )
                result2 = await session.send_request(req2, dict)
                assert result2["resultType"] == "complete"