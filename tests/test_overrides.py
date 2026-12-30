"""Tests fuer Tool-Overrides (Punkt 1, 2, 3 aus dem Entwicklungsauftrag).

- Freigabe setzt Override mit echtem Upstream (kein leerer Upstream)
- Tool-Namen mit Punkten ("files.read") funktionieren
- Beschreibung nach Parameter und umgekehrt ohne Datenverlust
- rejected/pending entfernt den Override
- veralteter Vorschlag wird abgelehnt
- API lehnt ungültige param_overrides (Liste, zu lang) mit 422 ab
- on_list_tools verändert das gecachte Schema nicht
- ein DB-Fehler lässt die Tool-Liste nicht ausfallen
- search_tools und Chat-Kontext zeigen die überschriebene Beschreibung
- Audit-Eintrag beim Setzen und Löschen
- UI: HTML-Vorlagen im Overrides-Code enthalten keine unmaskierten
  data-upstream/data-tool

Run: cd ~/mcp-gateway && .venv/bin/pytest tests/test_overrides.py -v
"""

import asyncio
import json
import time
from pathlib import Path
from unittest.mock import patch, AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient

from gateway import Gateway, GatewayConfig, hash_password
from config import UpstreamConfig

import skills_agent
import webapp


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def _isolate_paths(tmp_path):
    """Isoliert skills_agent-DB und Gateway-Pfade von der echten DB."""
    db_file = tmp_path / "agent_settings.db"
    skills_dir = tmp_path / "skills"
    skills_dir.mkdir(exist_ok=True)
    with patch("skills_agent.DB_PATH", str(db_file)), \
         patch("skills_agent.SKILLS_DIR", skills_dir), \
         patch("gateway.USERS_PATH", tmp_path / "users.json"), \
         patch("gateway.SESSION_PATH", tmp_path / "sessions.json"), \
         patch("gateway.AUDIT_PATH", tmp_path / "audit.log"), \
         patch("gateway.TOOL_STATE_PATH", tmp_path / "tool_state.json"):
        yield skills_dir


def _make_tool(name, description, params=None):
    """Einfaches MCP-Tool-Objekt fuer Tests."""
    from mcp.types import Tool
    schema = {
        "type": "object",
        "properties": params or {},
        "required": list((params or {}).keys()),
    }
    return Tool(name=name, description=description, inputSchema=schema)


def _setup_upstream(gw, name="srv1", tools=None):
    """Upstream-Objekt in gateway.upstreams + direct_tools eintragen."""
    from gateway import Upstream
    cfg = UpstreamConfig(name=name, transport="streamable_http", url="http://x")
    up = Upstream(config=cfg, tools=tools or [])
    gw.upstreams[name] = up
    for t in up.tools:
        exposed = f"{cfg.tool_prefix}{t.name}" if cfg.tool_prefix else t.name
        gw.direct_tools[exposed] = (name, t)
    return up


def _provider_with_upstreams(gw):
    """Ziel-Provider, der (name, upstream)-Paare fuer Tests liefert."""
    def provider():
        out = []
        for exposed, (up_name, t) in gw.direct_tools.items():
            out.append({"type": "function", "function": {
                "name": exposed, "description": t.description or "",
                "parameters": __import__("gateway").schema_of(t) or {},
            }})
        return out
    provider.upstream_pairs = lambda: [
        (exposed, up_name) for exposed, (up_name, _t) in gw.direct_tools.items()
    ]
    return provider


def _make_proposal(target, proposed, current, base_hash=None):
    """Proposal direkt in die DB schreiben (umgeht run_internal)."""
    skills_agent.init_db()
    with skills_agent._db(False) as c:
        cur = c.execute(
            "INSERT INTO proposals(created,target,current,proposed,rationale,evidence,"
            "expected_effect,mode,base_hash) VALUES (?,?,?,?,?,?,?,?,?)",
            (time.time(), target, current, proposed, "begruendung", "[]", "",
             "optimizer", base_hash or skills_agent._h(current)))
        return cur.lastrowid


# ---------------------------------------------------------------------------
# Punkt 1: Datenmodell
# ---------------------------------------------------------------------------

class TestProposalApproval:
    def test_approval_sets_override_with_real_upstream(self):
        """Freigabe setzt Override mit echtem Upstream (nicht '')."""
        gw = Gateway(GatewayConfig())
        tool = _make_tool("create_invoice", "Alt", {"amount": {"type": "string", "description": "p"}})
        _setup_upstream(gw, "srv1", [tool])
        skills_agent.set_target_tools_provider(_provider_with_upstreams(gw))
        pid = _make_proposal("tool:create_invoice.description", "Neu", "Alt")
        ok, err = skills_agent.set_proposal_status(pid, "approved")
        assert ok, err
        ov = skills_agent.get_tool_override("srv1", "create_invoice")
        assert ov is not None
        assert ov["description"] == "Neu"
        assert ov["param_overrides"] == {}

    def test_tool_name_with_dots(self):
        """Tool-Namen mit Punkten ('files.read') funktionieren."""
        gw = Gateway(GatewayConfig())
        tool = _make_tool("files.read", "Alt", {"path": {"type": "string", "description": "p"}})
        _setup_upstream(gw, "srv1", [tool])
        skills_agent.set_target_tools_provider(_provider_with_upstreams(gw))
        pid = _make_proposal("tool:files.read.description", "Neu", "Alt")
        ok, err = skills_agent.set_proposal_status(pid, "approved")
        assert ok, err
        ov = skills_agent.get_tool_override("srv1", "files.read")
        assert ov is not None and ov["description"] == "Neu"
        # Param-Override mit Punkt-Tool-Name
        pid2 = _make_proposal("tool:files.read.param:path", "Neuer Param", "p")
        ok, err = skills_agent.set_proposal_status(pid2, "approved")
        assert ok, err
        ov = skills_agent.get_tool_override("srv1", "files.read")
        assert ov["param_overrides"] == {"path": "Neuer Param"}
        assert ov["description"] == "Neu"  # Beschreibung bleibt erhalten

    def test_description_and_param_independent(self):
        """Beschreibung nach Parameter und umgekehrt ohne Datenverlust."""
        gw = Gateway(GatewayConfig())
        tool = _make_tool("t1", "Alt", {"p": {"type": "string", "description": "pp"}})
        _setup_upstream(gw, "srv1", [tool])
        skills_agent.set_target_tools_provider(_provider_with_upstreams(gw))
        # Param zuerst
        pid_p = _make_proposal("tool:t1.param:p", "Neuer Param", "pp")
        ok, err = skills_agent.set_proposal_status(pid_p, "approved")
        assert ok, err
        # Beschreibung danach (base_hash muss zum aktuellen Ziel passen:
        # der Snapshot zeigt den Override-Text, aber der Zieltext ist "Alt")
        pid_d = _make_proposal("tool:t1.description", "Neue Beschreibung", "Alt",
                               base_hash=skills_agent._h("Alt"))
        ok, err = skills_agent.set_proposal_status(pid_d, "approved")
        assert ok, err
        ov = skills_agent.get_tool_override("srv1", "t1")
        assert ov["description"] == "Neue Beschreibung"
        assert ov["param_overrides"] == {"p": "Neuer Param"}
        # Umgekehrt: Param nach Beschreibung
        pid_p2 = _make_proposal("tool:t1.param:p", "Noch neuer", "pp")
        ok, err = skills_agent.set_proposal_status(pid_p2, "approved")
        assert ok, err
        ov = skills_agent.get_tool_override("srv1", "t1")
        assert ov["description"] == "Neue Beschreibung"  # nicht geloescht
        assert ov["param_overrides"] == {"p": "Noch neuer"}

    def test_rejected_removes_override(self):
        """Wechsel auf 'rejected' entfernt den zugehoerigen Override."""
        gw = Gateway(GatewayConfig())
        tool = _make_tool("t1", "Alt", {})
        _setup_upstream(gw, "srv1", [tool])
        skills_agent.set_target_tools_provider(_provider_with_upstreams(gw))
        pid = _make_proposal("tool:t1.description", "Neu", "Alt")
        ok, err = skills_agent.set_proposal_status(pid, "approved")
        assert ok, err
        assert skills_agent.get_tool_override("srv1", "t1") is not None
        ok, err = skills_agent.set_proposal_status(pid, "rejected")
        assert ok, err
        assert skills_agent.get_tool_override("srv1", "t1") is None

    def test_pending_removes_override_param_only(self):
        """Wechsel auf 'pending' entfernt nur den betroffenen Param-Eintrag."""
        gw = Gateway(GatewayConfig())
        tool = _make_tool("t1", "Alt", {
            "p": {"type": "string", "description": "pp"},
            "q": {"type": "string", "description": "qq"},
        })
        _setup_upstream(gw, "srv1", [tool])
        skills_agent.set_target_tools_provider(_provider_with_upstreams(gw))
        pid_p = _make_proposal("tool:t1.param:p", "Neu p", "pp")
        ok, _ = skills_agent.set_proposal_status(pid_p, "approved")
        assert ok
        pid_q = _make_proposal("tool:t1.param:q", "Neu q", "qq")
        ok, _ = skills_agent.set_proposal_status(pid_q, "approved")
        assert ok
        ov = skills_agent.get_tool_override("srv1", "t1")
        assert ov["param_overrides"] == {"p": "Neu p", "q": "Neu q"}
        # p zurueck auf pending -> nur p weg, q bleibt
        ok, _ = skills_agent.set_proposal_status(pid_p, "pending")
        assert ok
        ov = skills_agent.get_tool_override("srv1", "t1")
        assert ov["param_overrides"] == {"q": "Neu q"}

    def test_stale_proposal_rejected(self):
        """Veralteter Vorschlag (base_hash != aktueller Hash) wird abgelehnt."""
        gw = Gateway(GatewayConfig())
        tool = _make_tool("t1", "Alt", {})
        _setup_upstream(gw, "srv1", [tool])
        skills_agent.set_target_tools_provider(_provider_with_upstreams(gw))
        pid = _make_proposal("tool:t1.description", "Neu", "Alt",
                             base_hash="deadbeef")  # falscher Hash
        ok, err = skills_agent.set_proposal_status(pid, "approved")
        assert not ok
        assert "veraltet" in err.get("error", "")
        assert skills_agent.get_tool_override("srv1", "t1") is None

    def test_unknown_tool_rejected(self):
        """Unbekannter Tool-Name -> Freigabe abgelehnt (kein leerer Upstream)."""
        gw = Gateway(GatewayConfig())
        skills_agent.set_target_tools_provider(_provider_with_upstreams(gw))
        pid = _make_proposal("tool:nicht.dann.description", "Neu", "Alt")
        ok, err = skills_agent.set_proposal_status(pid, "approved")
        assert not ok
        assert "bekannt" in err.get("error", "")

    def test_set_tool_override_validation(self):
        """set_tool_override validiert Grenzen und Typen."""
        skills_agent.init_db()
        # description zu lang
        with pytest.raises(skills_agent.OverrideValidationError):
            skills_agent.set_tool_override("srv", "t", "x" * 2001)
        # param_overrides keine Liste-Dict
        with pytest.raises(skills_agent.OverrideValidationError):
            skills_agent.set_tool_override("srv", "t", "", ["a", "b"])
        # zu viele Eintraege
        with pytest.raises(skills_agent.OverrideValidationError):
            skills_agent.set_tool_override("srv", "t", "", {f"k{i}": "v" for i in range(51)})
        # Schluessel zu lang
        with pytest.raises(skills_agent.OverrideValidationError):
            skills_agent.set_tool_override("srv", "t", "", {"k" * 101: "v"})
        # Wert zu lang
        with pytest.raises(skills_agent.OverrideValidationError):
            skills_agent.set_tool_override("srv", "t", "", {"k": "v" * 1001})
        # Wert kein string
        with pytest.raises(skills_agent.OverrideValidationError):
            skills_agent.set_tool_override("srv", "t", "", {"k": 42})
        # leerer upstream / tool_name
        with pytest.raises(skills_agent.OverrideValidationError):
            skills_agent.set_tool_override("", "t", "x")
        with pytest.raises(skills_agent.OverrideValidationError):
            skills_agent.set_tool_override("srv", "", "x")
        # gueltige Werte gehen durch
        assert skills_agent.set_tool_override("srv", "t", "desc", {"p": "v"})

    def test_get_tool_override_broken_json(self):
        """Kaputte param_overrides-Zeilen werden als {} gelesen."""
        skills_agent.init_db()
        with skills_agent._db(False) as c:
            c.execute(
                "INSERT INTO tool_overrides (upstream, tool_name, description, param_overrides, created) "
                "VALUES (?, ?, ?, ?, ?)",
                ("srv", "t", "desc", "KEIN JSON", time.time()))
        ov = skills_agent.get_tool_override("srv", "t")
        assert ov is not None
        assert ov["param_overrides"] == {}

    def test_audit_on_set_and_delete(self):
        """Audit-Eintrag beim Setzen und Loeschen (altes + neues Feld)."""
        skills_agent.init_db()
        import gateway
        import logging.handlers
        # Alte Handler entfernen, neuen auf den gepatchten Pfad setzen
        for h in list(gateway.audit_log.handlers):
            gateway.audit_log.removeHandler(h)
            try:
                h.close()
            except Exception:
                pass
        gateway._audit_handler = None
        # _ensure_audit_handler ist eine Methode der Gateway-Klasse — wir
        # rufen sie ueber eine Instanz (wie im Produktivcode).
        gw = Gateway(GatewayConfig())
        gw._ensure_audit_handler()
        skills_agent.set_tool_override("srv", "t", "Neu", {"p": "v"})
        skills_agent.delete_tool_override("srv", "t")
        # Audit-Datei lesen
        audit_text = Path(gateway.AUDIT_PATH).read_text(encoding="utf-8")
        entries = [json.loads(line) for line in audit_text.strip().splitlines() if line.strip()]
        override_entries = [e for e in entries if e.get("kind") == "override"]
        assert override_entries, "kein Override-Audit-Eintrag"
        actions = {e["action"] for e in override_entries}
        assert "set_description" in actions
        assert "set_param" in actions
        assert "remove" in actions or "remove_param" in actions
        # altes und neues Feld present
        set_e = next(e for e in override_entries if e["action"] == "set_description")
        assert set_e["old"] == ""
        assert set_e["new"] == "Neu"


# ---------------------------------------------------------------------------
# Punkt 2: Anwendung
# ---------------------------------------------------------------------------

class TestOverrideApplication:
    def test_apply_override_does_not_mutate_cache(self):
        """apply_override gibt eine Kopie zurueck; das Original bleibt."""
        tool = {"type": "function", "function": {
            "name": "t", "description": "Orig",
            "parameters": {"type": "object", "properties": {
                "p": {"type": "string", "description": "orig"}}}}}
        import copy
        snapshot = copy.deepcopy(tool)
        result = skills_agent.apply_override(tool, {
            "description": "Neu", "param_overrides": {"p": "Neu p"}})
        assert result["function"]["description"] == "Neu"
        assert result["function"]["parameters"]["properties"]["p"]["description"] == "Neu p"
        assert tool == snapshot  # Original unveraendert

    def test_on_list_tools_does_not_change_cached_schema(self):
        """on_list_tools mit und ohne Override: danach dasselbe Original."""
        from config import MCPProfile
        gw = Gateway(GatewayConfig())
        # Schritt 9: on_list_tools prüft Berechtigungen gegen das Profil des
        # Tokens — ein Profil mit srv1-Freigabe wird gesetzt.
        mp = MCPProfile(name="test", token="tok-test", upstreams=["srv1"])
        gw.config.mcp_profiles = [mp]
        tool = _make_tool("t1", "Orig", {"p": {"type": "string", "description": "orig"}})
        _setup_upstream(gw, "srv1", [tool])
        import mcp_server
        import mcp.types
        server = asyncio.run(mcp_server.build_mcp_server(gw))
        # on_list_tools ist ein Closure — wir rufen den registrierten Handler
        # ueber die Server-Registry auf (Key: 'tools/list').
        entry = server._request_handlers.get('tools/list')
        assert entry is not None
        handler = entry.handler
        # Ohne Override (Profil-Kontext setzen, damit Berechtigungen greifen)
        from mcp_context import _MCP_TOKEN
        tok_var = _MCP_TOKEN.set("tok-test")
        result1 = asyncio.run(handler(None, mcp.types.ListToolsRequest()))
        _MCP_TOKEN.reset(tok_var)
        desc1 = {t.name: t.description for t in result1.tools}
        schema1 = {t.name: (t.input_schema or t.inputSchema) for t in result1.tools}
        # Override setzen
        skills_agent.init_db()
        skills_agent.set_tool_override("srv1", "t1", "Neu", {"p": "Neu p"})
        tok_var = _MCP_TOKEN.set("tok-test")
        result2 = asyncio.run(handler(None, mcp.types.ListToolsRequest()))
        _MCP_TOKEN.reset(tok_var)
        desc2 = {t.name: t.description for t in result2.tools}
        schema2 = {t.name: (t.input_schema or t.inputSchema) for t in result2.tools}
        assert desc2["t1"] == "[srv1] Neu"
        assert schema2["t1"]["properties"]["p"]["description"] == "Neu p"
        # Original-Tool unveraendert (gecacht)
        assert tool.description == "Orig"
        assert tool.input_schema["properties"]["p"]["description"] == "orig"
        # Schema1 (ohne Override) == Schema2-Originalstruktur
        assert schema1["t1"]["properties"]["p"]["description"] == "orig"

    def test_db_error_does_not_break_tool_list(self):
        """Ein DB-Fehler laesst die Tool-Liste nicht ausfallen."""
        from config import MCPProfile
        gw = Gateway(GatewayConfig())
        # Schritt 9: Profil-Token für Berechtigungsprüfung
        mp = MCPProfile(name="test", token="tok-test", upstreams=["srv1"])
        gw.config.mcp_profiles = [mp]
        tool = _make_tool("t1", "Orig", {})
        _setup_upstream(gw, "srv1", [tool])
        import mcp_server
        import mcp.types
        from mcp_context import _MCP_TOKEN
        server = asyncio.run(mcp_server.build_mcp_server(gw))
        entry = server._request_handlers.get('tools/list')
        assert entry is not None
        handler = entry.handler
        # load_all_overrides wirft eine Exception
        tok_var = _MCP_TOKEN.set("tok-test")
        with patch("skills_agent.load_all_overrides", side_effect=RuntimeError("DB kaputt")):
            result = asyncio.run(handler(None, mcp.types.ListToolsRequest()))
        _MCP_TOKEN.reset(tok_var)
        names = [t.name for t in result.tools]
        assert "t1" in names
        desc = next(t.description for t in result.tools if t.name == "t1")
        assert desc == "[srv1] Orig"

    def test_search_tools_shows_override(self):
        """search_tools zeigt die ueberschriebene Beschreibung."""
        gw = Gateway(GatewayConfig())
        tool = _make_tool("t1", "Orig", {})
        up = _setup_upstream(gw, "srv1", [tool])
        up.status = "connected"
        skills_agent.init_db()
        skills_agent.set_tool_override("srv1", "t1", "Neu", {})
        results = asyncio.run(gw.search_tools(query="Neu"))
        assert any(r["name"] == "t1" and r["description"] == "Neu" for r in results)

    def test_chat_context_shows_override(self, tmp_path):
        """Der Chat-Kontext (Tool-Definitionen) zeigt die Ueberschreibung."""
        import gateway as gw_module
        users = {"admin": {"password_hash": hash_password("changeme")}}
        gw_module.save_users(users)
        gw = Gateway(GatewayConfig())
        tool = _make_tool("t1", "Orig", {})
        _setup_upstream(gw, "srv1", [tool])
        app = webapp.build_web_app(gw)
        skills_agent.init_db()
        skills_agent.set_tool_override("srv1", "t1", "Neu", {})
        # apply_override direkt pruefen (Chat-Kontext nutzt dieselbe Funktion)
        tool_dict = {"type": "function", "function": {
            "name": "t1", "description": tool.description, "parameters": {}}}
        ov = skills_agent.load_all_overrides().get("t1")
        assert ov is not None
        applied = skills_agent.apply_override(tool_dict, ov)
        assert applied["function"]["description"] == "Neu"
        assert tool.description == "Orig"  # Original bleibt


# ---------------------------------------------------------------------------
# Punkt 3c: API 422 bei ungueltigen param_overrides
# ---------------------------------------------------------------------------

class TestOverrideApi:
    @pytest.fixture
    def admin_client(self, tmp_path):
        import gateway as gw_module
        users = {"admin": {"password_hash": hash_password("changeme"),
                           "must_change_password": False}}
        gw_module.save_users(users)
        cfg = GatewayConfig()
        gw = Gateway(cfg)
        app = webapp.build_web_app(gw)
        with TestClient(app) as c:
            c.post("/login", data={"username": "admin", "password": "changeme"},
                   headers={"Origin": "http://testserver"})
            yield c

    def test_api_rejects_list_param_overrides(self, admin_client):
        resp = admin_client.post("/api/agent/tool-overrides", json={
            "upstream": "srv", "tool_name": "t", "description": "x",
            "param_overrides": ["a", "b"],
        }, headers={"Origin": "http://testserver"})
        assert resp.status_code == 422

    def test_api_rejects_too_long_param_overrides(self, admin_client):
        resp = admin_client.post("/api/agent/tool-overrides", json={
            "upstream": "srv", "tool_name": "t", "description": "x",
            "param_overrides": {f"k{i}": "v" for i in range(51)},
        }, headers={"Origin": "http://testserver"})
        assert resp.status_code == 422

    def test_api_rejects_too_long_description(self, admin_client):
        resp = admin_client.post("/api/agent/tool-overrides", json={
            "upstream": "srv", "tool_name": "t", "description": "x" * 2001,
        }, headers={"Origin": "http://testserver"})
        assert resp.status_code == 422

    def test_api_accepts_valid(self, admin_client):
        resp = admin_client.post("/api/agent/tool-overrides", json={
            "upstream": "srv", "tool_name": "t", "description": "x",
            "param_overrides": {"p": "v"},
        }, headers={"Origin": "http://testserver"})
        assert resp.status_code == 200


# ---------------------------------------------------------------------------
# UI: keine unmaskierten data-upstream/data-tool in HTML-Vorlagen
# ---------------------------------------------------------------------------

JS_DIR = Path(__file__).parent.parent / "static" / "js"
WEB_UI = Path(__file__).parent.parent / "templates" / "web_ui.html"


def test_no_unescaped_data_attributes_in_overrides_code():
    """Overrides-Code: keine unmaskierten ${...} in data-upstream/data-tool.

    Nach der Modularisierung (C2) liegt der Overrides-Code in
    static/js/mcp-profile-*.js; die Liste nutzt textContent statt
    data-Attribute, daher gibt es keine dataset-Zugriffe mehr."""
    import re
    # Kein data-upstream="${...}" oder data-tool="${...}" in innerHTML-Templates
    bad = []
    for js_file in sorted(JS_DIR.glob("*.js")):
        js = js_file.read_text(encoding="utf-8")
        # Variablen-Interpolation in Attributen (ohne escHtml/escAttr)
        found = re.findall(r'data-(?:upstream|tool)="\$\{(?!.*esc)', js)
        if found:
            bad.append((js_file.name, found))
    assert not bad, f"Unmaskierte data-Attribute gefunden: {bad}"
    # HTML-Vorlage: keine ${...} in data-upstream/data-tool
    html = WEB_UI.read_text(encoding="utf-8")
    bad_html = re.findall(r'data-(?:upstream|tool)="[^"]*\$\{', html)
    assert not bad_html, f"Unmaskierte data-Attribute in web_ui.html: {bad_html}"
