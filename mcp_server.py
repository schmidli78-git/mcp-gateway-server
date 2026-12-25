"""MCP-Server: build_mcp_server, on_list_tools, on_call_tool."""
import asyncio
import json
import logging
from typing import Any

from mcp.server import Server
from mcp.types import Tool as MCPTool
import mcp.types as types

log = logging.getLogger("mcp-gateway")

# Aktuelles MCP-Bearer-Token (pro Request von MCPApp in gateway.py gesetzt).
# Deferred Import in den Funktionen, um den zirkulären Import zu vermeiden:
# gateway.py importiert mcp_server, mcp_server importiert gateway nicht beim Laden.
def _get_token() -> str:
    from mcp_context import _MCP_TOKEN
    return _MCP_TOKEN.get()

def _schema_of(t) -> dict:
    """Extract schema from MCP tool (inputSchema oder input_schema)."""
    return getattr(t, "inputSchema", None) or getattr(t, "input_schema", None) or {}


def _current_profile(gateway):
    """Profil des aktuellen MCP-Clients (aus Token im Context)."""
    return gateway.profile_for_token(_get_token())


def _profile_name(gateway, profile) -> str:
    """Profilname aus Token ermitteln; 'main' ohne Profil.

    Profile haben keinen "name"-Key; der Name ist der Key im profiles-Dict.
    """
    if profile is None:
        return "main"
    token = _get_token()
    for name, pdata in gateway.config.profiles.items():
        if pdata.get("token") == token:
            return name
    return "?"

GATEWAY_NAME = "mcp-gateway"
GATEWAY_VERSION = "0.1.0"
META_TOOL_NAMES = frozenset({"search_tools", "execute_tool", "list_servers"})


async def build_mcp_server(gateway) -> Server:
    """MCP-Server erstellen und Routen registrieren."""
    async def on_list_tools(ctx, params) -> types.ListToolsResult:
        """Tools auflisten."""
        token = _get_token()
        profile = _current_profile(gateway)
        # Overrides einmal pro Aufruf laden (eine DB-Abfrage, async).
        # Bei Fehler: Originalbeschreibungen, die Liste bricht nicht ab.
        import skills_agent
        try:
            overrides = await asyncio.to_thread(skills_agent.load_all_overrides)
        except Exception as e:
            log.warning("override loading failed, using originals: %s", e)
            overrides = {}
        tools = []
        # direkt exponierte Upstream-Tools zuerst
        for exposed, (up_name, t) in gateway.direct_tools.items():
            if not gateway.tool_allowed(profile, exposed, up_name, tool_name=t.name, direct=True):
                continue
            # Override anwenden, wenn vorhanden (Kopie — gecachtes Tool bleibt)
            override = overrides.get(t.name)
            description = t.description or ''
            input_schema = _schema_of(t)
            if override:
                if override.get('description'):
                    description = override['description']
                # Param-Overrides anwenden (auf der Kopie, nie am Original)
                param_overrides = override.get('param_overrides') or {}
                if param_overrides and input_schema:
                    input_schema = json.loads(json.dumps(input_schema))
                    props = input_schema.get('properties', {})
                    for param_name, param_desc in param_overrides.items():
                        if param_name in props:
                            props[param_name]['description'] = param_desc
            tools.append(types.Tool(
                name=exposed,
                description=f"[{up_name}] {description}",
                inputSchema=input_schema,
            ))
        # dann meta tools
        tools.append(types.Tool(
            name="search_tools",
            description="Search all registered MCP tools across upstream servers by name or description.",
            inputSchema={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "search term (name/description)"},
                    "server": {"type": "string", "description": "restrict to one upstream server"},
                    "limit": {"type": "integer", "description": "max results (default 20)"},
                },
            },
        ))
        tools.append(types.Tool(
            name="execute_tool",
            description="Execute a tool by name. Server is optional: if omitted, the tool is looked up globally across all connected servers.",
            inputSchema={
                "type": "object",
                "properties": {
                    "tool": {"type": "string", "description": "exact tool name (required)"},
                    "server": {"type": "string", "description": "upstream server name (optional — auto-detected if omitted)"},
                    "arguments": {"type": "object", "description": "tool arguments"},
                },
                "required": ["tool"],
            },
        ))
        tools.append(types.Tool(
            name="list_servers",
            description="List upstream servers and their status.",
            inputSchema={"type": "object", "properties": {}},
        ))
        return types.ListToolsResult(tools=tools)
    
    async def on_call_tool(ctx, params) -> types.CallToolResult:
        """Tool aufrufen."""
        name = params.name
        arguments = params.arguments or {}
        profile = _current_profile(gateway)
        
        # Profil-Check für Direct-Tools und execute_tool
        if name in gateway.direct_tools:
            up_name, t = gateway.direct_tools[name]
            if not gateway.tool_allowed(profile, name, up_name, tool_name=t.name, direct=True):
                # Audit: Profil-Ablehnung loggen
                profile_name = _profile_name(gateway, profile)
                gateway.audit(name, up_name, arguments, False, f"not allowed for profile {profile_name}", profile_name)
                raise ValueError(f"tool '{name}' is not allowed for this profile")
        
        if name == "execute_tool":
            tool_name = arguments.get("tool", "") or arguments.get("tool_name", "")
            server = arguments.get("server", "")
            if tool_name and not server:
                server, _ = gateway.find_tool_by_name(tool_name)
            if tool_name and server:
                # direct=False: search-Tools sind über execute_tool erlaubt
                if not gateway.tool_allowed(profile, tool_name, server, tool_name=tool_name, direct=False):
                    # Audit: Profil-Ablehnung loggen
                    profile_name = _profile_name(gateway, profile)
                    gateway.audit(tool_name, server, arguments, False, f"not allowed for profile {profile_name}", profile_name)
                    raise ValueError(f"tool '{tool_name}' is not allowed for this profile")
            result = await gateway.execute_tool(server, tool_name, arguments.get("arguments", {}) or arguments.get("args", {}) or {})
            return result
        
        if name == "search_tools":
            results = await gateway.search_tools(
                query=arguments.get("query", ""),
                upstream=arguments.get("server", ""),
                limit=int(arguments.get("limit", 20)),
            )
            # Ergebnisse nach Profil filtern (search-Tools sind hier erlaubt)
            results = [r for r in results
                       if gateway.tool_allowed(profile, r["name"], r["server"],
                                               tool_name=r["name"], direct=False)]
            return types.CallToolResult(content=[types.TextContent(type="text", text=json.dumps(results, indent=2))])
        
        if name == "list_servers":
            # Profil-aware: nur Server anzeigen, für die das Profil Zugriff hat
            info = {}
            for n, up in gateway.upstreams.items():
                # Prüfen ob Server im Profil deaktiviert ist
                if profile and n in (profile.get("upstreams_disabled") or []):
                    continue
                # Tool-Zählung: nur erlaubte Tools
                allowed_tools = 0
                for t in up.tools:
                    if gateway.tool_allowed(profile, t.name, n, tool_name=t.name, direct=True):
                        allowed_tools += 1
                info[n] = {"status": up.status, "tools": allowed_tools}
            return types.CallToolResult(content=[types.TextContent(type="text", text=json.dumps(info, indent=2))])
        
        # direct passthrough
        if name in gateway.direct_tools:
            return await gateway.call_direct(name, arguments)
        
        raise ValueError(f"unknown gateway tool: {name}")
    
    return Server(GATEWAY_NAME, version=GATEWAY_VERSION,
                  on_list_tools=on_list_tools, on_call_tool=on_call_tool)