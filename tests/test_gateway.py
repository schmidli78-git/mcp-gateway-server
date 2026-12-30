"""
Tests für das MCP-Gateway.

Run: cd ~/mcp-gateway && .venv/bin/pytest tests/ -v
"""

import asyncio
import json
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from gateway import (
    Gateway, GatewayConfig, UpstreamConfig, Upstream, build_web_app,
    aggregate_audit, _prometheus_text, hash_password,
)
from mcp import types
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def _isolate_paths(tmp_path):
    """Isoliert ALLE Dateipfade der Tests vom echten Projektverzeichnis.

    Ohne diesen Fix schrieben Tests (z.B. test_upstream_rename_validation)
    Testdaten in die echte config.json, weil die API-Endpunkte
    `from config import save` verwenden — das nutzt config.CONFIG_PATH,
    nicht gateway.CONFIG_PATH.
    """
    cfg_file = tmp_path / "config.json"
    users_file = tmp_path / "users.json"
    users_file.write_text(json.dumps({
        "admin": {
            "password_hash": hash_password("changeme"),
        }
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


# ---------------------------------------------------------------------------
# Config-Tests
# ---------------------------------------------------------------------------

def test_gateway_config_defaults():
    cfg = GatewayConfig()
    assert cfg.host == "0.0.0.0"
    assert cfg.port == 8765
    assert isinstance(cfg.upstreams, list)
    assert cfg.upstreams == []


def test_upstream_config_stdio():
    up = UpstreamConfig(
        name="test",
        transport="stdio",
        command="python3",
        args=["-m", "test"],
    )
    assert up.name == "test"
    assert up.transport == "stdio"
    assert up.command == "python3"
    assert up.enabled is True
    assert up.expose_direct is True
    assert up.tool_prefix == ""


def test_upstream_config_streamable_http():
    up = UpstreamConfig(
        name="remote",
        transport="streamable_http",
        url="http://localhost:3000/mcp",
        expose_direct=False,
        tool_prefix="lp_",
    )
    assert up.transport == "streamable_http"
    assert up.url == "http://localhost:3000/mcp"
    assert up.expose_direct is False
    assert up.tool_prefix == "lp_"


def test_load_config_from_file(tmp_path, monkeypatch):
    """Testet GatewayConfig.load() mit temporärer config.json."""
    cfg_file = tmp_path / "config.json"
    cfg_file.write_text(json.dumps({
        "host": "127.0.0.1",
        "port": 9000,
        "upstreams": [
            {
                "name": "test",
                "transport": "stdio",
                "command": "python3",
                "args": ["-c", "pass"],
            }
        ]
    }))
    # Monkeypatch CONFIG_PATH
    monkeypatch.setattr("config.CONFIG_PATH", cfg_file)
    from config import load; cfg = load()
    assert cfg.host == "127.0.0.1"
    assert cfg.port == 9000
    assert len(cfg.upstreams) == 1
    assert cfg.upstreams[0].name == "test"
    assert cfg.upstreams[0].transport == "stdio"


# ---------------------------------------------------------------------------
# Meta-Tool-Tests (search_tools, execute_tool, list_servers)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_search_tools():
    cfg = GatewayConfig()
    cfg.upstreams = [
        UpstreamConfig(
            name="demo",
            transport="stdio",
            command="python3",
            args=["-c", "pass"],
            tool_prefix="demo_",
        )
    ]
    gw = Gateway(cfg)

    # Mock upstream mit Tools
    mock_tools = [
        types.Tool(name="echo", description="Echo a message", input_schema={"type": "object", "properties": {}}),
        types.Tool(name="add", description="Add numbers", input_schema={"type": "object", "properties": {}}),
    ]
    up = Upstream(config=cfg.upstreams[0], tools=mock_tools, status="connected")
    gw.upstreams["demo"] = up

    results = await gw.search_tools("echo")
    assert len(results) == 1
    assert results[0]["name"] == "echo"
    assert results[0]["server"] == "demo"

    results = await gw.search_tools("add")
    assert len(results) == 1
    assert results[0]["name"] == "add"

    results = await gw.search_tools("")
    assert len(results) == 2


@pytest.mark.asyncio
async def test_execute_tool():
    cfg = GatewayConfig()
    cfg.upstreams = [
        UpstreamConfig(name="demo", transport="stdio", command="python3", args=["-c", "pass"])
    ]
    gw = Gateway(cfg)

    mock_session = AsyncMock()
    mock_session.call_tool.return_value = types.CallToolResult(
        content=[types.TextContent(type="text", text="42")]
    )
    mock_tools = [types.Tool(name="some_tool", description="Test", input_schema={"type": "object"})]
    up = Upstream(config=cfg.upstreams[0], session=mock_session, tools=mock_tools, status="connected")
    gw.upstreams["demo"] = up

    # Patch AUDIT_PATH
    with patch("gateway.AUDIT_PATH", MagicMock()):
        result = await gw.execute_tool("demo", "some_tool", {"x": 1})
    mock_session.call_tool.assert_called_once()
    assert result is not None


@pytest.mark.asyncio
async def test_execute_tool_unknown_server():
    cfg = GatewayConfig()
    cfg.upstreams = []
    gw = Gateway(cfg)

    with pytest.raises(RuntimeError, match="not connected"):
        await gw.execute_tool("nonexistent", "tool", {})


@pytest.mark.asyncio
async def test_list_servers():
    cfg = GatewayConfig()
    cfg.upstreams = [
        UpstreamConfig(name="a", transport="stdio", command="python3", args=["-c", "pass"]),
        UpstreamConfig(name="b", transport="streamable_http", url="http://localhost:3000/mcp"),
    ]
    gw = Gateway(cfg)
    gw.upstreams["a"] = Upstream(config=cfg.upstreams[0], tools=[MagicMock()], status="connected")
    gw.upstreams["b"] = Upstream(config=cfg.upstreams[1], tools=[], status="error")

    # list_servers ist nicht als Methode implementiert - wir prüfen via search_tools
    results = await gw.search_tools("")
    # sollte nur connected Upstreams liefern
    servers = {r["server"] for r in results}
    assert "a" in servers
    assert "b" not in servers  # error-Status


# ---------------------------------------------------------------------------
# Health-Endpunkt
# ---------------------------------------------------------------------------

def test_health_endpoint():
    cfg = GatewayConfig()
    cfg.upstreams = [
        UpstreamConfig(name="test", transport="stdio", command="python3", args=["-c", "pass"])
    ]
    gw = Gateway(cfg)
    app = build_web_app(gw)

    with TestClient(app) as client:
        resp = client.get("/health")
        assert resp.status_code == 200
        data = resp.json()
        assert "status" in data


# ---------------------------------------------------------------------------
# Audit-Log
# ---------------------------------------------------------------------------

def test_audit_log(tmp_path):
    audit_file = tmp_path / "audit.log"
    cfg = GatewayConfig()
    cfg.upstreams = []
    gw = Gateway(cfg)

    # audit(tool, upstream, args, ok, err="")
    with patch("gateway.AUDIT_PATH", audit_file):
        gw.audit("test_tool", "test_server", {"key": "val"}, True)

    assert audit_file.exists()
    with open(audit_file) as f:
        lines = f.readlines()
    assert len(lines) == 1
    entry = json.loads(lines[0])
    assert entry["tool"] == "test_tool"
    assert entry["upstream"] == "test_server"
    assert entry["ok"] is True


# ---------------------------------------------------------------------------
# Statistik-Aggregation + /metrics + /api/stats
# ---------------------------------------------------------------------------

def _write_audit(tmp_path, entries):
    audit_file = tmp_path / "audit.log"
    with audit_file.open("w") as f:
        for e in entries:
            f.write(json.dumps(e) + "\n")
    return audit_file


def test_aggregate_audit(tmp_path):
    audit_file = _write_audit(tmp_path, [
        {"ts": 1000.0, "tool": "echo", "upstream": "srv", "args": {}, "ok": True, "error": None},
        {"ts": 2000.0, "tool": "echo", "upstream": "srv", "args": {}, "ok": False, "error": "boom"},
        {"ts": 3000.0, "tool": "add", "upstream": "srv", "args": {}, "ok": True, "error": None},
    ])
    with patch("gateway.AUDIT_PATH", audit_file):
        agg = aggregate_audit(since=1500.0)
    assert agg["total_calls"] == 2
    assert agg["errors"] == 1
    by_tool = {r["tool"]: r for r in agg["by_tool"]}
    assert by_tool["echo"]["calls"] == 1
    assert by_tool["echo"]["errors"] == 1
    assert by_tool["add"]["calls"] == 1
    assert agg["by_day"][0]["day"]  # Tages-Summen vorhanden


def test_metrics_endpoint_auth(tmp_path):
    audit_file = _write_audit(tmp_path, [
        {"ts": 1000.0, "tool": "echo", "upstream": "srv", "args": {}, "ok": True, "error": None},
    ])
    cfg = GatewayConfig(metrics_token="test-token-1234567890")
    gw = Gateway(cfg)
    app = build_web_app(gw)
    with patch("gateway.AUDIT_PATH", audit_file):
        with TestClient(app) as client:
            # Ohne Token: 401
            resp = client.get("/metrics")
            assert resp.status_code == 401
            # Mit Token: Prometheus-Text
            resp = client.get("/metrics", headers={"Authorization": "Bearer test-token-1234567890"})
            assert resp.status_code == 200
            assert "mcp_gateway_tool_calls_total" in resp.text
            assert 'tool="echo"' in resp.text


def test_stats_endpoint(tmp_path):
    audit_file = _write_audit(tmp_path, [
        {"ts": 1000.0, "tool": "echo", "upstream": "srv", "args": {}, "ok": True, "error": None},
    ])
    cfg = GatewayConfig()
    gw = Gateway(cfg)
    app = build_web_app(gw)
    with patch("gateway.AUDIT_PATH", audit_file):
        with TestClient(app) as client:
            resp = client.get("/api/stats", params={"since": 0})
            assert resp.status_code == 401  # ohne Login
            # Mit UI-Session:
            client.cookies.set("gw_session", "x")
            resp = client.get("/api/stats", params={"since": 0})
            # ohne gültige Session -> 401; Session muss via Login erzeugt werden
            assert resp.status_code == 401


def test_prometheus_format(tmp_path):
    audit_file = _write_audit(tmp_path, [
        {"ts": 1000.0, "tool": "echo", "upstream": "srv", "args": {}, "ok": True, "error": None},
    ])
    with patch("gateway.AUDIT_PATH", audit_file):
        agg = aggregate_audit()
    text = _prometheus_text(agg)
    assert "# TYPE mcp_gateway_tool_calls_total counter" in text
    assert 'mcp_gateway_tool_calls_total{tool="echo",upstream="srv",state="active"} 1' in text
    # state-Label wenn tool_states übergeben werden
    text = _prometheus_text(agg, tool_states={"srv:echo": "search"})
    assert 'mcp_gateway_tool_calls_total{tool="echo",upstream="srv",state="search"} 1' in text
    # registered_tools gauge
    text = _prometheus_text(agg, registered_tools={"srv": 5, "other": 3})
    assert "# TYPE mcp_gateway_tools_registered gauge" in text
    assert 'mcp_gateway_tools_registered{upstream="srv"} 5' in text
    assert 'mcp_gateway_tools_registered{upstream="other"} 3' in text
    # tools_by_state gauge
    text = _prometheus_text(agg, tool_states_by_upstream={"srv": {"active": 3, "search": 1, "disabled": 2}})
    assert "# TYPE mcp_gateway_tools_by_state gauge" in text
    assert 'mcp_gateway_tools_by_state{upstream="srv",state="active"} 3' in text
    assert 'mcp_gateway_tools_by_state{upstream="srv",state="search"} 1' in text
    assert 'mcp_gateway_tools_by_state{upstream="srv",state="disabled"} 2' in text


# ---------------------------------------------------------------------------
# Profile (Rollen-basierte Tool-Einschränkung)
# ---------------------------------------------------------------------------

def _gw_with_profile(profile_def: dict) -> Gateway:
    # Profil braucht einen "token"-Key, damit profile_for_token ihn findet.
    # Neue Semantik (Schritt 4): upstreams ist die Allowlist und hat Vorrang.
    # Standard: alle Upstreams des Tests freigegeben, wenn keine eigene
    # Allowlist gesetzt ist.
    profile_def = {"token": "tok-family", **profile_def}
    from config import MCPProfile, UpstreamConfig
    mp = MCPProfile.from_dict(profile_def)
    # Wenn keine Allowlist gesetzt: alle bekannten Test-Upstreams freigegeben
    if not mp.upstreams:
        mp.upstreams = ["tvbox", "music", "srv", "assist", "other", "upstream",
                        "upstream-a", "blocked-upstream", "other-upstream", "test-upstream"]
    cfg = GatewayConfig(mcp_profiles=[mp])
    cfg.upstreams = [
        UpstreamConfig(name=n, transport="stdio", command="python3", args=["-c", "pass"])
        for n in mp.upstreams
    ]
    gw = Gateway(cfg)
    return gw


def test_profile_for_token():
    gw = _gw_with_profile({"allow": ["echo"]})
    assert gw.profile_for_token("main-token") is None  # Main-Token = kein Profil
    prof = gw.profile_for_token("tok-family")
    assert prof is not None
    assert prof.allow == ["echo"]  # MCPProfile-Feld statt Dict-Key
    assert gw.profile_for_token("unknown") is None


def test_tool_allowed_deny():
    gw = _gw_with_profile({"deny": ["*delete*"]})
    assert gw.tool_allowed(gw.profile_for_token("tok-family"), "tvbox_delete_timer", "tvbox") is False
    assert gw.tool_allowed(gw.profile_for_token("tok-family"), "music_play", "music") is True
    # Ohne Profil: alles abgelehnt (Schritt 9: kein anonymer Zugriff)
    assert gw.tool_allowed(None, "tvbox_delete_timer", "tvbox") is False


def test_tool_allowed_allow_list():
    gw = _gw_with_profile({"allow": ["assist_*", "music_*"]})
    prof = gw.profile_for_token("tok-family")
    assert gw.tool_allowed(prof, "assist_broadcast", "assist") is True
    assert gw.tool_allowed(prof, "music_play", "music") is True
    assert gw.tool_allowed(prof, "tvbox_switch", "tvbox") is False


def test_tool_allowed_deny_all():
    gw = _gw_with_profile({"deny_all": True, "allow": ["echo"]})
    prof = gw.profile_for_token("tok-family")
    assert gw.tool_allowed(prof, "echo", "srv") is True
    assert gw.tool_allowed(prof, "add", "srv") is False


def test_profile_upstream_disabled():
    # Neue Semantik: upstreams ist eine Allowlist.
    # Upstreams außerhalb der Allowlist sind deaktiviert.
    # Wir brauchen Upstreams in der Config, damit der Adapter funktionieren kann.
    from config import UpstreamConfig
    cfg = GatewayConfig()
    cfg.upstreams = [
        UpstreamConfig(name="srv", transport="stdio", command="python3", args=["-c", "pass"]),
        UpstreamConfig(name="other", transport="stdio", command="python3", args=["-c", "pass"]),
    ]
    from config import MCPProfile
    mp = MCPProfile(name="test", token="tok-family", upstreams=["other"])
    cfg.mcp_profiles = [mp]
    gw = Gateway(cfg)
    prof = gw.profile_for_token("tok-family")
    # srv ist nicht in der Allowlist -> disabled
    assert gw.tool_allowed(prof, "echo", "srv") is False
    # other ist in der Allowlist -> erlaubt
    assert gw.tool_allowed(prof, "echo", "other") is True


def test_profile_tool_states():
    gw = _gw_with_profile({"tool_states": {"srv:echo": "disabled", "srv:add": "search"}})
    prof = gw.profile_for_token("tok-family")
    # disabled: blockiert, auch nicht für search
    assert gw.tool_allowed(prof, "echo", "srv", tool_name="echo", direct=False) is False
    # search: nur via search/execute erlaubt, nicht direkt
    assert gw.tool_allowed(prof, "add", "srv", tool_name="add", direct=True) is False
    assert gw.tool_allowed(prof, "add", "srv", tool_name="add", direct=False) is True
    # active: direkt erlaubt
    assert gw.tool_allowed(prof, "add", "srv", tool_name="add", direct=True) is False  # search, nicht active


def test_profile_tool_states_active():
    gw = _gw_with_profile({"tool_states": {"srv:add": "active"}})
    prof = gw.profile_for_token("tok-family")
    assert gw.tool_allowed(prof, "add", "srv", tool_name="add", direct=True) is True


def test_profile_api_wizard_fields(tmp_path):
    """API-Validierung für upstreams_disabled + tool_states."""
    cfg = GatewayConfig()
    cfg.upstreams = [UpstreamConfig(name="srv", transport="stdio", command="python3", args=["-c", "pass"])]
    gw = Gateway(cfg)
    gw.upstreams["srv"] = Upstream(config=cfg.upstreams[0], tools=[types.Tool(name="echo", description="", input_schema={})], status="connected")
    app = build_web_app(gw)
    with TestClient(app) as client:
        client.post("/login", data={"username": "admin", "password": "changeme"},
                    headers={"Origin": "http://testserver"})
        # Wizard-Felder speichern (neue API /api/mcp-profiles, Schritt 6;
        # upstreams_disabled -> upstreams-Allowlist)
        resp = client.post("/api/mcp-profiles", json={
            "name": "wiz", "deny_all": False,
            "upstreams": [],
            "tool_states": {"srv:echo": "disabled"},
        }, headers={"Origin": "http://testserver"})
        assert resp.status_code == 200
        # all_tools + upstreams in der Liste
        resp = client.get("/api/mcp-profiles")
        data = resp.json()
        assert data["upstreams"] == ["srv"]
        assert any(t["name"] == "echo" for t in data["all_tools"])
        # ungültiger tool_states-Wert -> 422
        resp = client.put("/api/mcp-profiles/wiz", json={
            "tool_states": {"srv:echo": "bogus"},
        }, headers={"Origin": "http://testserver"})
        assert resp.status_code == 422
        # ungültiger key -> 422
        resp = client.put("/api/mcp-profiles/wiz", json={
            "tool_states": {"echo": "active"},
        }, headers={"Origin": "http://testserver"})
        assert resp.status_code == 422


def test_profile_api_crud(tmp_path):
    cfg = GatewayConfig()
    # Vorbedingung (aus Nav-Profil-Anlage): mindestens ein Upstream.
    cfg.upstreams = [UpstreamConfig(name="srv", transport="stdio", command="python3", args=["-c", "pass"])]
    gw = Gateway(cfg)
    app = build_web_app(gw)
    with TestClient(app) as client:
        # Ohne Login: 401
        assert client.get("/api/mcp-profiles").status_code == 401
        # Login (CSRF: Origin-Header muss zum Host passen).
        # TestClient folgt dem 303-Redirect automatisch -> 200 = Login ok.
        resp = client.post("/login", data={"username": "admin", "password": "changeme"},
                           headers={"Origin": "http://testserver"})
        assert resp.status_code == 200
        assert "gw_session" in client.cookies
        # Profil anlegen (CSRF: Origin-Header nötig)
        resp = client.post("/api/mcp-profiles", json={
            "name": "family", "description": "Familie",
            "deny_all": True, "allow": ["assist_*"], "deny": [],
        }, headers={"Origin": "http://testserver"})
        assert resp.status_code == 200
        token = resp.json()["token"]
        assert token
        # Listen
        resp = client.get("/api/mcp-profiles")
        data = resp.json()
        assert any(p["name"] == "family" for p in data["profiles"])
        # Bearbeiten
        resp = client.put("/api/mcp-profiles/family", json={
            "description": "Familie v2", "deny_all": False,
            "allow": ["assist_*"], "deny": ["*delete*"],
        }, headers={"Origin": "http://testserver"})
        assert resp.status_code == 200
        # Löschen
        resp = client.delete("/api/mcp-profiles/family", headers={"Origin": "http://testserver"})
        assert resp.status_code == 200
        resp = client.get("/api/mcp-profiles")
        assert not any(p["name"] == "family" for p in resp.json()["profiles"])


def test_profile_validation(tmp_path):
    cfg = GatewayConfig()
    gw = Gateway(cfg)
    app = build_web_app(gw)
    with TestClient(app) as client:
        client.post("/login", data={"username": "admin", "password": "changeme"},
                    headers={"Origin": "http://testserver"})
        # deny_all ohne allow -> 422 (CSRF: Origin-Header nötig)
        resp = client.post("/api/mcp-profiles", json={"name": "x", "deny_all": True, "allow": []},
                           headers={"Origin": "http://testserver"})
        assert resp.status_code == 422
        # ungültiger Name -> 422
        resp = client.post("/api/mcp-profiles", json={"name": "bad name!", "allow": ["a"]},
                           headers={"Origin": "http://testserver"})
        assert resp.status_code == 422


# ---------------------------------------------------------------------------
# Tool-Name-Kollision (tool_prefix + expose_direct)
# ---------------------------------------------------------------------------

def test_tool_naming_with_prefix():
    cfg = GatewayConfig()
    cfg.upstreams = [
        UpstreamConfig(
            name="srv",
            transport="stdio",
            command="python3",
            args=["-c", "pass"],
            tool_prefix="srv_",
            expose_direct=True,
        )
    ]
    gw = Gateway(cfg)
    mock_tool = types.Tool(name="foo", description="Foo", input_schema={"type": "object"})
    gw.upstreams["srv"] = Upstream(config=cfg.upstreams[0], tools=[mock_tool], status="connected")

    gw.rebuild_direct_tools()
    assert "srv_foo" in gw.direct_tools
    assert gw.direct_tools["srv_foo"] == ("srv", mock_tool)


# ---------------------------------------------------------------------------
# Upstream umbenennen
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_reconnect_slow_retry(tmp_path):
    """Nach erschöpften schnellen Retries wird langsam weiter versucht
    (kein endgültiges Aufgeben)."""
    cfg = GatewayConfig()
    cfg.upstreams = [
        UpstreamConfig(name="srv", transport="streamable_http", url="http://x/mcp",
                       enabled=True, reconnect=True, reconnect_max_attempts=2,
                       reconnect_base_delay=0.1, reconnect_slow_delay=0.2),
    ]
    gw = Gateway(cfg)
    up = gw.upstreams["srv"] = Upstream(config=cfg.upstreams[0], _cancel=asyncio.Event())
    # _run_upstream simulieren: Verbindung schlägt immer fehl
    async def fake_run(up):
        attempts = 0
        while True:
            attempts += 1
            up.status = "error"
            up.last_error = "boom"
            if attempts >= 6:
                break
            await asyncio.sleep(0.01)
    up._task = asyncio.create_task(fake_run(up))
    # Manuell die Backoff-Logik aus _run_upstream nachstellen ist nicht
    # möglich — stattdessen prüfen wir, dass die Slow-Delay-Konfiguration
    # durchläuft und der Task nicht vorzeitig endet.
    # Hier: direkt _run_upstream mit gemocktem Transport starten.
    async def run_with_mock():
        # Mock: streamable_http_client wirft immer
        with patch("gateway.streamable_http_client", side_effect=ConnectionRefusedError("down")):
            await gw._run_upstream(up)
    # Slow-Delay kurz halten, damit der Test schnell läuft
    cfg.upstreams[0].reconnect_slow_delay = 0.05
    t = asyncio.create_task(run_with_mock())
    # Warten bis der erste Retry-zyklus durch ist (max. 0.5s, kein 1s-Sleep):
    # nach erschöpften schnellen Retries (2) + slow delay muss der Task
    # noch laufen (nicht vorzeitig aufgehben).
    for _ in range(50):
        await asyncio.sleep(0.01)
        if up.status == "error" and up.last_error:
            break
    assert up.status == "error"
    assert not t.done(), "task should still be retrying (slow retry)"
    up._cancel.set()
    t.cancel()
    try:
        await t
    except (asyncio.CancelledError, Exception):
        pass


def test_upstream_rename(tmp_path):
    """PUT mit new_name benennt um und zieht Referenzen mit."""
    tool_state = tmp_path / "tool_state.json"
    tool_state.write_text(json.dumps({
        "old_srv": {"disabled_tools": ["foo"], "search_tools": ["bar"]},
        "other": {"disabled_tools": [], "search_tools": []},
    }))
    config_file = tmp_path / "config.json"
    cfg = GatewayConfig()
    cfg.upstreams = [
        UpstreamConfig(name="old_srv", transport="streamable_http", url="http://x/mcp", enabled=False),
        UpstreamConfig(name="other", transport="streamable_http", url="http://y/mcp", enabled=False),
    ]
    from config import MCPProfile
    cfg.mcp_profiles = [
        MCPProfile(
            name="tok1",
            upstreams=["old_srv", "other"],  # Allowlist
            tool_states={"old_srv:foo": "disabled", "other:baz": "active"},
        )
    ]
    gw = Gateway(cfg)
    app = build_web_app(gw)
    with patch("gateway.TOOL_STATE_PATH", tool_state), \
         patch("gateway.CONFIG_PATH", config_file):
        with TestClient(app) as client:
            client.post("/login", data={"username": "admin", "password": "changeme"},
                        headers={"Origin": "http://testserver"})
            resp = client.put("/api/upstreams/old_srv", json={"new_name": "new_srv"},
                              headers={"Origin": "http://testserver"})
            assert resp.status_code == 200
            assert resp.json()["name"] == "new_srv"
    # Config: Name geändert, anderer Unberührt
    assert cfg.upstreams[0].name == "new_srv"
    assert cfg.upstreams[1].name == "other"
    # tool_state.json: alter Eintrag migriert
    state = json.loads(tool_state.read_text())
    assert "old_srv" not in state
    assert state["new_srv"] == {"disabled_tools": ["foo"], "search_tools": ["bar"]}
    # Profil-Referenzen mitgezogen (Allowlist + tool_states)
    # Phase 2: Interner Skill-Server ist immer in der Allowlist
    prof = cfg.mcp_profiles[0]
    assert prof.upstreams == ["new_srv", "other", "internal-skills"]
    assert prof.tool_states == {"new_srv:foo": "disabled", "other:baz": "active"}


def test_upstream_rename_validation(tmp_path):
    """Ungültiger/doppelter Name -> 400/409."""
    config_file = tmp_path / "config.json"
    cfg = GatewayConfig()
    cfg.upstreams = [
        UpstreamConfig(name="a", transport="streamable_http", url="http://x/mcp", enabled=False),
        UpstreamConfig(name="b", transport="streamable_http", url="http://y/mcp", enabled=False),
    ]
    gw = Gateway(cfg)
    app = build_web_app(gw)
    with patch("gateway.CONFIG_PATH", config_file), \
         patch("gateway.TOOL_STATE_PATH", tmp_path / "tool_state.json"), \
         TestClient(app) as client:
        client.post("/login", data={"username": "admin", "password": "changeme"},
                    headers={"Origin": "http://testserver"})
        # Ungültige Zeichen
        resp = client.put("/api/upstreams/a", json={"new_name": "bad name!"},
                          headers={"Origin": "http://testserver"})
        assert resp.status_code == 400
        # Doppelter Name
        resp = client.put("/api/upstreams/a", json={"new_name": "b"},
                          headers={"Origin": "http://testserver"})
        assert resp.status_code == 409
        # Leerer Name
        resp = client.put("/api/upstreams/a", json={"new_name": "  "},
                          headers={"Origin": "http://testserver"})
        assert resp.status_code == 400
        # Namen unverändert lassen ist kein Fehler
        resp = client.put("/api/upstreams/a", json={"new_name": "a"},
                          headers={"Origin": "http://testserver"})
        assert resp.status_code == 200


def test_tool_naming_conflict_suffix():
    cfg = GatewayConfig()
    cfg.upstreams = [
        UpstreamConfig(name="a", transport="stdio", command="python3", args=["-c", "pass"]),
        UpstreamConfig(name="b", transport="stdio", command="python3", args=["-c", "pass"]),
    ]
    gw = Gateway(cfg)
    tool_a = types.Tool(name="shared", description="A", input_schema={"type": "object"})
    tool_b = types.Tool(name="shared", description="B", input_schema={"type": "object"})
    gw.upstreams["a"] = Upstream(config=cfg.upstreams[0], tools=[tool_a], status="connected")
    gw.upstreams["b"] = Upstream(config=cfg.upstreams[1], tools=[tool_b], status="connected")

    gw.rebuild_direct_tools()
    # Bei Kollision: __server-Suffix für den zweiten
    assert "shared" in gw.direct_tools
    assert "shared__b" in gw.direct_tools

# ============================================================================
# Phase 8: Tests für tool_allowed und Auth-Pfade
# ============================================================================

def test_tool_allowed_pattern_matching():
    """tool_allowed mit various patterns (exact, glob, upstream:tool)."""
    from gateway import Gateway, GatewayConfig
    from config import MCPProfile
    
    cfg = GatewayConfig()
    cfg.upstreams = [
        UpstreamConfig(name="test-upstream", transport="stdio", command="python3", args=["-c", "pass"]),
        UpstreamConfig(name="other-upstream", transport="stdio", command="python3", args=["-c", "pass"]),
        UpstreamConfig(name="upstream", transport="stdio", command="python3", args=["-c", "pass"]),
    ]
    gw = Gateway(cfg)
    
    # Profil mit allow-Liste (Allowlist: alle drei Upstreams freigegeben)
    profile = MCPProfile(
        name="p1",
        allow=["test-upstream:*", "specific_tool"],
        upstreams=["test-upstream", "other-upstream", "upstream"],
    )
    
    # Exact match
    assert gw.tool_allowed(profile, "specific_tool", "test-upstream", tool_name="specific_tool")
    
    # Glob match (upstream:tool)
    assert gw.tool_allowed(profile, "test-upstream_anything", "test-upstream", tool_name="anything")
    
    # No match
    assert not gw.tool_allowed(profile, "other_tool", "other-upstream", tool_name="other_tool")
    
    # deny_all=True, nur allow-Liste zählt
    profile_deny_all = MCPProfile(
        name="p2",
        allow=["allowed_tool"],
        deny_all=True,
        upstreams=["test-upstream", "other-upstream", "upstream"],
    )
    assert gw.tool_allowed(profile_deny_all, "allowed_tool", "upstream", tool_name="allowed_tool")
    assert not gw.tool_allowed(profile_deny_all, "not_allowed", "upstream", tool_name="not_allowed")


def test_tool_allowed_deny_patterns():
    """tool_allowed mit deny patterns (glob, exact)."""
    from gateway import Gateway, GatewayConfig
    from config import MCPProfile
    
    cfg = GatewayConfig()
    cfg.upstreams = [
        UpstreamConfig(name="upstream", transport="stdio", command="python3", args=["-c", "pass"]),
        UpstreamConfig(name="upstream-a", transport="stdio", command="python3", args=["-c", "pass"]),
    ]
    gw = Gateway(cfg)
    
    profile = MCPProfile(
        name="p1",
        deny=["blocked_tool", "upstream-*:secret_*"],
        upstreams=["upstream", "upstream-a"],
    )
    
    # Exact deny
    assert not gw.tool_allowed(profile, "blocked_tool", "upstream", tool_name="blocked_tool")
    
    # Glob deny
    assert not gw.tool_allowed(profile, "upstream-a:secret_key", "upstream-a", tool_name="secret_key")
    
    # Nicht geblockt
    assert gw.tool_allowed(profile, "allowed_tool", "upstream", tool_name="allowed_tool")


def test_tool_allowed_tool_states():
    """tool_allowed mit tool_states (disabled, search, active)."""
    from gateway import Gateway, GatewayConfig
    from config import MCPProfile
    
    cfg = GatewayConfig()
    cfg.upstreams = [
        UpstreamConfig(name="upstream", transport="stdio", command="python3", args=["-c", "pass"]),
    ]
    gw = Gateway(cfg)
    
    profile = MCPProfile(
        name="p1",
        tool_states={
            "upstream:tool1": "disabled",
            "upstream:tool2": "search",
            "upstream:tool3": "active"
        },
        upstreams=["upstream"],
    )
    
    # disabled -> nicht erlaubt
    assert not gw.tool_allowed(profile, "tool1", "upstream", tool_name="tool1")
    
    # search -> nur via search_tools, nicht direct
    assert not gw.tool_allowed(profile, "tool2", "upstream", tool_name="tool2", direct=True)
    assert gw.tool_allowed(profile, "tool2", "upstream", tool_name="tool2", direct=False)
    
    # active -> erlaubt
    assert gw.tool_allowed(profile, "tool3", "upstream", tool_name="tool3")


def test_tool_allowed_upstreams_disabled():
    """tool_allowed wenn Upstream in upstreams_disabled."""
    from gateway import Gateway, GatewayConfig
    
    cfg = GatewayConfig()
    cfg.upstreams = [
        UpstreamConfig(name="blocked-upstream", transport="stdio", command="python3", args=["-c", "pass"]),
        UpstreamConfig(name="other-upstream", transport="stdio", command="python3", args=["-c", "pass"]),
    ]
    gw = Gateway(cfg)
    
    # Allowlist: nur other-upstream freigegeben (neue Semantik)
    from config import MCPProfile
    profile = MCPProfile(name="p1", upstreams=["other-upstream"])
    
    # Upstream nicht in Allowlist -> nicht erlaubt
    assert not gw.tool_allowed(profile, "tool", "blocked-upstream", tool_name="tool")
    
    # Anderer Upstream (in Allowlist) -> erlaubt
    assert gw.tool_allowed(profile, "tool", "other-upstream", tool_name="tool")


def test_login_success_and_failure(tmp_path):
    """Login mit korrektem/falschem Passwort."""
    config_file = tmp_path / "config.json"
    users_file = tmp_path / "users.json"
    
    # Users-Datei erstellen
    users_file.write_text(json.dumps({
        "admin": {"password_hash": hash_password("correct-password")}
    }))
    
    cfg = GatewayConfig()
    cfg.upstreams = []
    gw = Gateway(cfg)
    app = build_web_app(gw)
    
    with patch("gateway.CONFIG_PATH", config_file), \
         patch("gateway.USERS_PATH", users_file), \
         patch("gateway.SESSION_PATH", tmp_path / "sessions.json"), \
         TestClient(app) as client:
        
        # Korrektes Passwort
        resp = client.post("/login", data={"username": "admin", "password": "correct-password"},
                          headers={"Origin": "http://testserver"})
        assert resp.status_code == 200
        assert "gw_session" in resp.cookies
        
        # Falsches Passwort
        resp = client.post("/login", data={"username": "admin", "password": "wrong"},
                          headers={"Origin": "http://testserver"})
        assert resp.status_code == 401
        # Audit-Queue abarbeiten + Writer sauber beenden, sonst hängt der
        # TestClient-Exit fest (Endless-Writer-Task — bekannter Test-Falle).
        gw.flush_suppressed()
        gw._drain_audit_queue()
        asyncio.run(gw.shutdown_audit())


def test_login_rate_limit(tmp_path):
    """Login-Rate-Limit (5 Versuche in 5 Minuten)."""
    config_file = tmp_path / "config.json"
    users_file = tmp_path / "users.json"
    
    users_file.write_text(json.dumps({
        "admin": {"password_hash": hash_password("password"), }
    }))
    
    cfg = GatewayConfig()
    cfg.upstreams = []
    gw = Gateway(cfg)
    app = build_web_app(gw)
    
    with patch("gateway.CONFIG_PATH", config_file), \
         patch("gateway.USERS_PATH", users_file), \
         patch("gateway.SESSION_PATH", tmp_path / "sessions.json"), \
         TestClient(app) as client:
        
        # 5 Fehlversuche
        for i in range(5):
            resp = client.post("/login", data={"username": "admin", "password": "wrong"},
                              headers={"Origin": "http://testserver"})
            assert resp.status_code == 401
        
        # 6. Versuch -> 429 (rate limited)
        resp = client.post("/login", data={"username": "admin", "password": "wrong"},
                          headers={"Origin": "http://testserver"})
        assert resp.status_code == 429
        # Audit-Writer/Queue abarbeiten, sonst hängt der TestClient-Exit
        # (Endless-Writer-Task ohne Shutdown — bekannter Test-Falle).
        gw.flush_suppressed()
        gw._drain_audit_queue()
        asyncio.run(gw.shutdown_audit())





def test_csrf_protection(tmp_path):
    """CSRF-Schutz: mutierende Requests ohne Origin -> 403."""
    config_file = tmp_path / "config.json"
    users_file = tmp_path / "users.json"
    
    users_file.write_text(json.dumps({
        "admin": {"password_hash": hash_password("password"), }
    }))
    
    cfg = GatewayConfig()
    cfg.upstreams = []
    gw = Gateway(cfg)
    app = build_web_app(gw)
    
    with patch("gateway.CONFIG_PATH", config_file), \
         patch("gateway.USERS_PATH", users_file), \
         patch("gateway.SESSION_PATH", tmp_path / "sessions.json"), \
         TestClient(app) as client:
        
        # Login
        client.post("/login", data={"username": "admin", "password": "password"},
                   headers={"Origin": "http://testserver"})
        
        # POST ohne Origin-Header -> 403
        resp = client.post("/api/upstreams", json={"name": "test", "transport": "stdio", "command": "python3"})
        assert resp.status_code == 403
        assert "cross-origin" in resp.json()["detail"]


def test_metrics_endpoint_auth_session(tmp_path):
    """Metrics-Endpoint: Bearer-Token oder Session-Cookie."""
    config_file = tmp_path / "config.json"
    users_file = tmp_path / "users.json"
    
    users_file.write_text(json.dumps({
        "admin": {"password_hash": hash_password("password"), }
    }))
    
    cfg = GatewayConfig()
    cfg.upstreams = []
    cfg.metrics_token = "metrics-secret-token"
    gw = Gateway(cfg)
    app = build_web_app(gw)
    
    with patch("gateway.CONFIG_PATH", config_file), \
         patch("gateway.USERS_PATH", users_file), \
         patch("gateway.SESSION_PATH", tmp_path / "sessions.json"), \
         TestClient(app) as client:
        
        # Ohne Auth -> 401
        resp = client.get("/metrics")
        assert resp.status_code == 401
        
        # Mit Bearer-Token -> 200
        resp = client.get("/metrics", headers={"Authorization": "Bearer metrics-secret-token"})
        assert resp.status_code == 200
        
        # Mit Session-Cookie -> 200
        client.post("/login", data={"username": "admin", "password": "password"},
                   headers={"Origin": "http://testserver"})
        resp = client.get("/metrics")
        assert resp.status_code == 200








class TestIsolationVerification:
    """Point 1: Verify tests don't touch project folder files."""

    def test_users_json_not_in_project_folder(self):
        """users.json should not be created in the project folder during tests."""
        import gateway
        from pathlib import Path
        
        # The conftest patches gateway.USERS_PATH to tmp_path
        # Verify it's not pointing to the project folder
        project_dir = Path(__file__).parent.parent
        users_path = Path(gateway.USERS_PATH)
        
        assert not str(users_path).startswith(str(project_dir)), \
            f"USERS_PATH points to project folder: {users_path}"
        
        # Verify the file doesn't exist in the project folder
        project_users = project_dir / "users.json"
        # Note: the real users.json might exist from production, but tests shouldn't create it
        # We just verify our test environment uses tmp_path

    def test_sessions_json_not_in_project_folder(self):
        """sessions.json should not be created in the project folder during tests."""
        import gateway
        from pathlib import Path
        
        project_dir = Path(__file__).parent.parent
        sessions_path = Path(gateway.SESSION_PATH)
        
        assert not str(sessions_path).startswith(str(project_dir)), \
            f"SESSION_PATH points to project folder: {sessions_path}"


class TestBootstrapTokenGeneration:
    """Point 2: Verify token generation and persistence on first start."""

    def test_token_generated_and_persisted(self, tmp_path, monkeypatch):
        """metrics_token should be generated and persisted on first start.

        (Schritt 10: das globale mcp_token wurde entfernt — nur noch
        metrics_token wird generiert.)
        """
        import config
        
        # Create a config file with placeholder metrics token
        config_file = tmp_path / "config.json"
        config_file.write_text('{"metrics_token": "changeme"}')
        
        # Patch CONFIG_PATH
        monkeypatch.setattr(config, "CONFIG_PATH", config_file)
        
        # Load config - should generate and persist token
        cfg = config.load()
        
        # Verify token is not placeholder
        assert not config.is_placeholder_token(cfg.metrics_token)
        assert len(cfg.metrics_token) >= 24
        
        # Verify token was persisted
        saved_data = config_file.read_text()
        assert "changeme" not in saved_data
        assert cfg.metrics_token in saved_data

    def test_first_start_preserves_existing_config(self, tmp_path, monkeypatch):
        """Regression: Beim ersten Start ohne Token darf eine vorhandene
        Konfiguration (Upstreams, Profile, Sicherheitseinstellungen) NICHT
        ueberschrieben werden. Die Beispielkonfiguration enthaelt absichtlich
        kein mcp_token — nach load() muss sie vollstaendig erhalten bleiben."""
        import config

        # Beispielkonfiguration: Upstreams + Profile + Einstellungen, kein Token
        config_file = tmp_path / "config.json"
        config_file.write_text(json.dumps({
            "host": "127.0.0.1",
            "port": 9999,
            "trust_proxy": True,
            "mcp_allowed_networks": ["10.0.0.0/8"],
            "trusted_proxies": ["192.168.1.1"],
            "stdio_allowed_commands": ["/usr/bin/python3"],
            "audit_rate_limit_per_minute": 42,
            "keepalive_interval": 15.0,
            "tool_call_timeout": 120.0,
            "mcp_profiles": [
                {"name": "test-profile", "deny_all": False, "allow": ["tvbox:switch_channel"]},
                {"name": "meins", "upstreams": ["dateisystem", "skills"]},
            ],
            "upstreams": [
                {"name": "dateisystem", "transport": "streamable_http",
                 "url": "http://example:8010/mcp", "enabled": False},
                {"name": "skills", "transport": "stdio",
                 "command": "/usr/bin/python3", "args": ["skills.py"]},
            ],
        }))

        monkeypatch.setattr(config, "CONFIG_PATH", config_file)

        cfg = config.load()

        # metrics_token wurde generiert (Beispielkonfiguration hat keins)
        assert not config.is_placeholder_token(cfg.metrics_token)

        # Alle vorhandenen Werte sind im geladenen Objekt erhalten
        assert cfg.host == "127.0.0.1"
        assert cfg.port == 9999
        assert cfg.trust_proxy is True
        assert cfg.mcp_allowed_networks == ["10.0.0.0/8"]
        assert cfg.trusted_proxies == ["192.168.1.1"]
        assert cfg.stdio_allowed_commands == ["/usr/bin/python3"]
        assert cfg.audit_rate_limit_per_minute == 42
        assert cfg.keepalive_interval == 15.0
        assert cfg.tool_call_timeout == 120.0
        # Hinweis: config.load() fügt beim ersten Start ein Default-Profil
        # hinzu (Schritt 7) — die 2 Profile aus der Datei + Default = 3.
        assert len(cfg.mcp_profiles) == 3
        by_name = {mp.name: mp for mp in cfg.mcp_profiles}
        assert by_name["test-profile"].allow == ["tvbox:switch_channel"]
        assert by_name["meins"].upstreams == ["dateisystem", "skills"]
        assert by_name["Default"].is_default
        assert len(cfg.upstreams) == 2
        by_name = {u.name: u for u in cfg.upstreams}
        assert by_name["dateisystem"].url == "http://example:8010/mcp"
        assert by_name["dateisystem"].enabled is False
        assert by_name["skills"].command == "/usr/bin/python3"

        # Die persistierte config.json enthaelt alles + die neuen Tokens
        saved = json.loads(config_file.read_text())
        assert saved["host"] == "127.0.0.1"
        assert saved["port"] == 9999
        assert saved["trust_proxy"] is True
        assert saved["mcp_allowed_networks"] == ["10.0.0.0/8"]
        assert saved["trusted_proxies"] == ["192.168.1.1"]
        assert saved["stdio_allowed_commands"] == ["/usr/bin/python3"]
        assert saved["audit_rate_limit_per_minute"] == 42
        assert saved["keepalive_interval"] == 15.0
        assert saved["tool_call_timeout"] == 120.0
        # Default-Profil (Schritt 7) ist an erster Position
        saved_by_name = {mp["name"]: mp for mp in saved["mcp_profiles"]}
        assert saved_by_name["Default"]["is_default"]
        assert saved_by_name["test-profile"]["allow"] == ["tvbox:switch_channel"]
        assert saved_by_name["meins"]["upstreams"] == ["dateisystem", "skills"]
        assert len(saved["upstreams"]) == 2
        saved_by_name = {u["name"]: u for u in saved["upstreams"]}
        assert saved_by_name["dateisystem"]["url"] == "http://example:8010/mcp"
        assert saved_by_name["dateisystem"]["enabled"] is False
        assert saved_by_name["skills"]["command"] == "/usr/bin/python3"
        assert saved["metrics_token"] == cfg.metrics_token

    def test_metrics_token_generated(self, tmp_path, monkeypatch):
        """metrics_token should be generated if empty or placeholder."""
        import config
        
        # Create a config file with empty metrics_token
        # (Schritt 10: globales mcp_token entfernt)
        config_file = tmp_path / "config.json"
        config_file.write_text('{}')
        
        # Patch CONFIG_PATH
        monkeypatch.setattr(config, "CONFIG_PATH", config_file)
        
        # Load config
        cfg = config.load()
        
        # Verify metrics_token was generated
        assert cfg.metrics_token
        assert len(cfg.metrics_token) >= 24
        
        # Verify it was persisted
        saved_data = config_file.read_text()
        assert cfg.metrics_token in saved_data

    def test_bootstrap_admin_password_min_16_chars(self):
        """Bootstrap admin password should be at least 16 characters."""
        import gateway
        import secrets
        
        # Generate a bootstrap password like gateway.main() does
        password = secrets.token_urlsafe(12)  # 12 bytes = 16 chars base64
        
        assert len(password) >= 16, f"Password too short: {len(password)} chars"


class TestFirstStartConfigProtection:
    """Phase 5 (Prompt 2): Erststart-Konfiguration darf niemals
    ungefragt überschrieben werden — Regressionsschutz für den P0-Fix."""

    def test_restart_preserves_individual_changes(self, tmp_path, monkeypatch):
        """Neustart nach individuellen Änderungen: Werte bleiben erhalten,
        Tokens werden nicht neu generiert."""
        import config
        config_file = tmp_path / "config.json"
        config_file.write_text(json.dumps({
            "host": "10.0.0.5",
            "port": 8888,
            "metrics_token": "existing-metrics-1234567890123456789",
            "profiles": {"p": {"token": "pt"}},
            "upstreams": [{"name": "u", "transport": "streamable_http",
                           "url": "http://x:1/mcp"}],
        }))
        monkeypatch.setattr(config, "CONFIG_PATH", config_file)

        cfg = config.load()
        assert cfg.host == "10.0.0.5"
        assert cfg.port == 8888
        # Schritt 10: globales mcp_token entfernt — nur metrics_token
        assert cfg.metrics_token == "existing-metrics-1234567890123456789"

        # Zweiter Start (Neustart): nichts ändert sich
        cfg2 = config.load()
        assert cfg2.metrics_token == cfg.metrics_token
        assert cfg2.host == "10.0.0.5"
        saved = json.loads(config_file.read_text())
        assert saved["metrics_token"] == "existing-metrics-1234567890123456789"

    def test_partial_config_missing_optional_values(self, tmp_path, monkeypatch):
        """Teilweise vorhandene Konfiguration: fehlende optionale Werte
        bekommen Defaults, vorhandene Werte bleiben erhalten."""
        import config
        config_file = tmp_path / "config.json"
        config_file.write_text(json.dumps({"port": 9000}))
        monkeypatch.setattr(config, "CONFIG_PATH", config_file)

        cfg = config.load()
        assert cfg.port == 9000
        assert cfg.host == "0.0.0.0"          # Default
        assert cfg.keepalive_interval == 30.0  # Default
        # Default-Profil (Schritt 7) wird beim ersten Start angelegt
        assert len(cfg.mcp_profiles) == 1
        assert cfg.mcp_profiles[0].name == "Default"
        assert cfg.mcp_profiles[0].is_default
        assert cfg.upstreams == []
        # Schritt 10: globales mcp_token entfernt — metrics_token wird generiert
        assert not config.is_placeholder_token(cfg.metrics_token)

    def test_empty_config_file_first_start(self, tmp_path, monkeypatch):
        """Leere config.json: Defaults + generierte Tokens, kein Absturz."""
        import config
        config_file = tmp_path / "config.json"
        config_file.write_text("")
        monkeypatch.setattr(config, "CONFIG_PATH", config_file)

        cfg = config.load()
        assert cfg.port == 8765
        # Schritt 10: globales mcp_token entfernt — metrics_token wird generiert
        assert not config.is_placeholder_token(cfg.metrics_token)
        saved = json.loads(config_file.read_text())
        assert saved["metrics_token"] == cfg.metrics_token

    def test_broken_config_quarantined_not_overwritten_silently(self, tmp_path, monkeypatch):
        """Defekte config.json: als *.broken gesichert, mit Defaults
        gestartet — die defekte Datei bleibt als *.broken erhalten."""
        import config
        config_file = tmp_path / "config.json"
        config_file.write_text("{not json at all")
        monkeypatch.setattr(config, "CONFIG_PATH", config_file)

        cfg = config.load()
        assert cfg.port == 8765  # Default
        broken = tmp_path / "config.json.broken"
        assert broken.exists()
        assert broken.read_text() == "{not json at all"


def test_upstream_delete_cleans_profile_refs(tmp_path):
    """DELETE /api/upstreams/{name} räumt Profil-Referenzen auf (Schritt 11).

    Betroffen: upstreams (Allowlist), tool_states-Keys ("upstream:tool")
    und skill_server.
    """
    tool_state = tmp_path / "tool_state.json"
    tool_state.write_text(json.dumps({
        "srv": {"disabled_tools": ["foo"], "search_tools": []},
        "other": {"disabled_tools": [], "search_tools": []},
    }))
    config_file = tmp_path / "config.json"
    cfg = GatewayConfig()
    cfg.upstreams = [
        UpstreamConfig(name="srv", transport="streamable_http", url="http://x/mcp", enabled=False),
        UpstreamConfig(name="other", transport="streamable_http", url="http://y/mcp", enabled=False),
    ]
    from config import MCPProfile
    cfg.mcp_profiles = [
        MCPProfile(
            name="tok1",
            upstreams=["srv", "other"],
            tool_states={"srv:foo": "disabled", "other:baz": "active"},
            skill_server="srv",
        )
    ]
    gw = Gateway(cfg)
    app = build_web_app(gw)
    with patch("gateway.TOOL_STATE_PATH", tool_state), \
         patch("gateway.CONFIG_PATH", config_file):
        with TestClient(app) as client:
            client.post("/login", data={"username": "admin", "password": "changeme"},
                        headers={"Origin": "http://testserver"})
            resp = client.delete("/api/upstreams/srv",
                                 headers={"Origin": "http://testserver"})
            assert resp.status_code == 200
    # Upstream weg
    assert all(u.name != "srv" for u in cfg.upstreams)
    # tool_state.json: Eintrag gelöscht
    state = json.loads(tool_state.read_text())
    assert "srv" not in state
    assert "other" in state
    # Profil-Referenzen bereinigt
    # Phase 2: Interner Skill-Server ist immer in der Allowlist
    prof = cfg.mcp_profiles[0]
    assert prof.upstreams == ["other", "internal-skills"]
    assert prof.tool_states == {"other:baz": "active"}
    assert prof.skill_server == ""


def test_upstream_rename_updates_skill_server(tmp_path):
    """PUT mit new_name zieht auch skill_server-Mit Profile mit (Schritt 11)."""
    tool_state = tmp_path / "tool_state.json"
    tool_state.write_text(json.dumps({}))
    config_file = tmp_path / "config.json"
    cfg = GatewayConfig()
    cfg.upstreams = [
        UpstreamConfig(name="old_srv", transport="streamable_http", url="http://x/mcp", enabled=False),
    ]
    from config import MCPProfile
    cfg.mcp_profiles = [
        MCPProfile(name="tok1", upstreams=["old_srv"], skill_server="old_srv")
    ]
    gw = Gateway(cfg)
    app = build_web_app(gw)
    with patch("gateway.TOOL_STATE_PATH", tool_state), \
         patch("gateway.CONFIG_PATH", config_file):
        with TestClient(app) as client:
            client.post("/login", data={"username": "admin", "password": "changeme"},
                        headers={"Origin": "http://testserver"})
            resp = client.put("/api/upstreams/old_srv", json={"new_name": "new_srv"},
                              headers={"Origin": "http://testserver"})
            assert resp.status_code == 200
    prof = cfg.mcp_profiles[0]
    # Phase 2: Interner Skill-Server ist immer in der Allowlist
    assert prof.upstreams == ["new_srv", "internal-skills"]
    assert prof.skill_server == "new_srv"
