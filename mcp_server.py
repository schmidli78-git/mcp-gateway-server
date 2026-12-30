"""MCP-Server: build_mcp_server, on_list_tools, on_call_tool."""
import asyncio
import json
import logging

from mcp.server import Server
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

    MCPProfile trägt den Namen direkt als Feld.
    """
    if profile is None:
        return "main"
    # MCPProfile-Objekt: name-Feld direkt
    if hasattr(profile, "name"):
        return profile.name or "?"
    # Dict (temporaler Adapter): name-Key
    return profile.get("name", "?") or "?"

GATEWAY_NAME = "mcp-gateway"
GATEWAY_VERSION = "0.1.5"
META_TOOL_NAMES = frozenset({"search_tools", "execute_tool", "list_servers", "list_skills"})

# SEP-2640 Skills Extension identifier
SKILLS_EXTENSION_ID = "io.modelcontextprotocol/skills"

# Interner Skill-Server: protected, nicht löschbar/umbenennbar/deaktivierbar
INTERNAL_SKILL_SERVER = "internal-skills"


async def build_mcp_server(gateway) -> Server:
    """MCP-Server erstellen und Routen registrieren."""
    async def on_list_tools(ctx, params) -> types.ListToolsResult:
        """Tools auflisten."""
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
        tools.append(types.Tool(
            name="list_skills",
            description="List available skills from the skills directory.",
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
                # Tool-Zählung: nur erlaubte Tools (tool_allowed prüft die Allowlist)
                allowed_tools = 0
                for t in up.tools:
                    if gateway.tool_allowed(profile, t.name, n, tool_name=t.name, direct=True):
                        allowed_tools += 1
                info[n] = {"status": up.status, "tools": allowed_tools}
            return types.CallToolResult(content=[types.TextContent(type="text", text=json.dumps(info, indent=2))])
        
        if name == "list_skills":
            # Skills aus skills_agent auflisten
            import skills_agent
            try:
                skills = skills_agent.discover_skills()
                # Skills als Liste von Dicts mit name und description zurückgeben
                skills_list = [{"name": name, "description": skill.description} 
                               for name, skill in skills.items()]
                return types.CallToolResult(content=[types.TextContent(
                    type="text", 
                    text=json.dumps({"skills_index": "\n".join([f"- {s['name']}: {s['description']}" for s in skills_list])}, indent=2)
                )])
            except Exception as e:
                log.warning("list_skills failed: %s", e)
                return types.CallToolResult(content=[types.TextContent(type="text", text=json.dumps({"skills_index": ""}))])
        
        # direct passthrough
        if name in gateway.direct_tools:
            return await gateway.call_direct(name, arguments)
        
        raise ValueError(f"unknown gateway tool: {name}")
    
    # Phase 2.1: SEP-2640 Skills Extension (skills/list, skills/get, resources/read)
    from mcp.shared.exceptions import MCPError
    from mcp_types import INVALID_PARAMS

    async def on_skills_list(ctx, params) -> dict:
        """List available skills (SEP-2640 skills/list).

        Antwortformat gemäß SEP-2640:
        {resultType: "complete", skills: [{uri, frontmatter, resources: [{uri, digest, size}]}], nextCursor?}
        Pagination: cursor/nextCursor, Einträge werden nie über Seiten gesplittet.
        """
        import skills_agent
        profile = _current_profile(gateway)
        skills = skills_agent.discover_skills()
        # Filter by profile permission
        allowed = {name: s for name, s in skills.items()
                   if skills_agent.skill_allowed(profile, name)}

        # SEP-2640 Entries bauen (mit Limits-Check)
        entries = []
        for s in allowed.values():
            entry = skills_agent.build_skill_entry(s)
            if entry is not None:
                entries.append(entry)

        # Pagination: cursor-basiert, Einträge atomar
        cursor = getattr(params, "cursor", None)
        page_size = 50  # Einträge pro Seite
        if cursor:
            try:
                offset = int(cursor)
            except (ValueError, TypeError):
                offset = 0
        else:
            offset = 0
        page = entries[offset:offset + page_size]
        next_cursor = None
        if offset + page_size < len(entries):
            next_cursor = str(offset + page_size)

        result = {
            "resultType": "complete",
            "skills": page,
        }
        if next_cursor:
            result["nextCursor"] = next_cursor
        return result

    async def on_skills_get(ctx, params) -> dict:
        """Get a specific skill (SEP-2640 skills/get).

        params.uri: URI der SKILL.md (z.B. skill://pdf-processing/SKILL.md)
        Antwort: {resultType: "complete", skill: {uri, frontmatter, resources}}
        Fehler: -32602 (INVALID_PARAMS) für unbekannte/deaktivierte Skills.
        """
        import skills_agent
        profile = _current_profile(gateway)
        uri = getattr(params, "uri", None)
        if not uri:
            raise MCPError(code=INVALID_PARAMS, message="params.uri required")

        # URI in Skill-Name und Pfad auflösen
        # URI-Form: skill://<skill-path>/SKILL.md
        if not uri.startswith("skill://"):
            raise MCPError(code=INVALID_PARAMS, message=f"invalid skill URI scheme: {uri}")
        path = uri[len("skill://"):]
        # Letztes Segment muss SKILL.md sein
        if not path.endswith("/SKILL.md") and path != "SKILL.md":
            raise MCPError(code=INVALID_PARAMS, message=f"URI must point to SKILL.md: {uri}")
        # Skill-Verzeichnis aus URI ableiten
        skill_rel = path.rsplit("/SKILL.md", 1)[0] if "/" in path else ""
        skill_dir = skills_agent.SKILLS_DIR / skill_rel if skill_rel else skills_agent.SKILLS_DIR

        # Skill finden: discover_skills durchsuchen nach Pfad
        skills = skills_agent.discover_skills()
        found = None
        for name, s in skills.items():
            if s.path == skill_dir:
                found = s
                break
        if found is None:
            raise MCPError(code=INVALID_PARAMS, message=f"unknown skill: {uri}")

        # Profile permission check
        if not skills_agent.skill_allowed(profile, found.name):
            raise MCPError(code=INVALID_PARAMS, message=f"skill '{found.name}' is not available for this profile")

        entry = skills_agent.build_skill_entry(found)
        if entry is None:
            raise MCPError(code=INVALID_PARAMS, message=f"skill '{found.name}' exceeds SEP-2640 limits")

        return {"resultType": "complete", "skill": entry}

    async def on_read_resource(ctx, params) -> types.ReadResourceResult:
        """Read a skill file via resources/read (SEP-2640).

        Unterstützt skill://<skill-path>/<file> URIs.
        Sicherheitsprüfungen: Profil, Path-Traversal, Symlinks, Limits.
        """
        import skills_agent
        profile = _current_profile(gateway)
        uri = params.uri
        if not uri or not uri.startswith("skill://"):
            raise MCPError(code=INVALID_PARAMS, message=f"unsupported resource URI: {uri}")

        path = uri[len("skill://"):]
        if not path:
            raise MCPError(code=INVALID_PARAMS, message=f"empty skill URI: {uri}")

        # Physischen Pfad ableiten
        fpath = skills_agent.SKILLS_DIR / path

        # Sicherheitsprüfungen
        if not skills_agent._is_safe_path(fpath, skills_agent.SKILLS_DIR):
            raise MCPError(code=INVALID_PARAMS, message=f"path traversal denied: {uri}")
        if fpath.is_symlink():
            raise MCPError(code=INVALID_PARAMS, message=f"symlink denied: {uri}")
        if not fpath.is_file():
            raise MCPError(code=INVALID_PARAMS, message=f"file not found: {uri}")

        # Dateigröße prüfen
        try:
            size = fpath.stat().st_size
        except OSError:
            raise MCPError(code=INVALID_PARAMS, message=f"cannot stat: {uri}")
        if size > skills_agent.MAX_SKILL_FILE_SIZE:
            raise MCPError(code=INVALID_PARAMS, message=f"file too large: {uri}")

        # Profil-Check: Skill-Berechtigung für den Skill dieses Pfades
        # Finde den Skill, zu dem dieser Pfad gehört
        skills = skills_agent.discover_skills()
        skill_allowed = False
        for name, s in skills.items():
            try:
                fpath.relative_to(s.path)
                skill_allowed = skills_agent.skill_allowed(profile, name)
                break
            except ValueError:
                continue
        if not skill_allowed:
            raise MCPError(code=INVALID_PARAMS, message=f"skill not available for this profile: {uri}")

        # Datei lesen
        try:
            data = fpath.read_bytes()
        except OSError as e:
            raise MCPError(code=INVALID_PARAMS, message=f"cannot read: {uri}")

        # MIME-Typ bestimmen
        mime = "text/plain"
        if path.endswith(".md"):
            mime = "text/markdown"
        elif path.endswith(".py"):
            mime = "text/x-python"
        elif path.endswith(".json"):
            mime = "application/json"
        elif path.endswith(".yaml") or path.endswith(".yml"):
            mime = "text/yaml"

        return types.ReadResourceResult(
            contents=[types.TextResourceContents(
                uri=uri,
                mime_type=mime,
                text=data.decode("utf-8", errors="replace"),
            )]
        )

    async def on_list_resources(ctx, params) -> types.ListResourcesResult:
        """List skill resources (SEP-2640 requires resources capability).

        Listet alle Skill-Dateien als MCP-Ressourcen.
        """
        import skills_agent
        profile = _current_profile(gateway)
        skills = skills_agent.discover_skills()
        resources = []
        for name, s in skills.items():
            if not skills_agent.skill_allowed(profile, name):
                continue
            entry = skills_agent.build_skill_entry(s)
            if entry is None:
                continue
            for r in entry["resources"]:
                resources.append(types.Resource(
                    name=r["uri"].rsplit("/", 1)[-1],
                    uri=r["uri"],
                    mime_type="text/markdown" if r["uri"].endswith(".md") else "text/plain",
                    size=r["size"],
                ))
        return types.ListResourcesResult(resources=resources)

    server = Server(GATEWAY_NAME, version=GATEWAY_VERSION,
                    on_list_tools=on_list_tools, on_call_tool=on_call_tool,
                    on_list_resources=on_list_resources,
                    on_read_resource=on_read_resource)

    # Register skills extension methods (SEP-2640)
    # skills/list: paginated params (cursor optional)
    server.add_request_handler("skills/list", types.PaginatedRequestParams, on_skills_list)
    # skills/get: uri required
    server.add_request_handler("skills/get", types.ReadResourceRequestParams, on_skills_get)

    # Advertise the skills extension capability (SEP-2640)
    # Leeres Objekt: Extension unterstützt, keine optionalen Features (directoryRead=false)
    server.extensions[SKILLS_EXTENSION_ID] = {}

    return server