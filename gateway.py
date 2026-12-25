"""
MCP Gateway — aggregates multiple MCP upstream servers behind a single
streamable-HTTP endpoint.

Features:
  * Upstreams via stdio (spawned subprocess) or streamable HTTP.
  * Direct tool passthrough per upstream (prefixed tool names).
  * search_tools / execute_tool meta layer over ALL upstream tools.
  * Web UI for registering upstreams and selecting tools per upstream.
  * Audit log of every tool call.
"""
from __future__ import annotations

import asyncio
import json
import logging
import logging.handlers
import os
import queue
import re
import secrets
import time
import hmac
import ipaddress
import fnmatch
import hashlib
from dataclasses import dataclass, field
from pathlib import Path

import httpx
import uvicorn

from fastapi import Request

# Aktuelles MCP-Bearer-Token (pro Request gesetzt von MCPApp, für Profil-Filter)
# Shared ContextVar aus mcp_context.py (verhindert doppelte Modul-Instanz)
from mcp_context import _MCP_TOKEN


def _current_profile(gateway: "Gateway") -> dict | None:
    """Profil des aktuellen MCP-Clients (aus Token im Context)."""
    return gateway.profile_for_token(_MCP_TOKEN.get())


def _current_profile_name(gateway: "Gateway") -> str:
    """Profilname des aktuellen MCP-Clients; 'main' ohne Profil."""
    p = _current_profile(gateway)
    # Profile haben keinen "name"-Key; der Name ist der Key im profiles-Dict.
    # Wir müssen den Namen aus dem Token ermitteln.
    if p is None:
        return "main"
    token = _MCP_TOKEN.get()
    for name, profile in gateway.config.profiles.items():
        if profile.get("token") == token:
            return name
    return "?"


from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client
from mcp.types import Tool as MCPTool
import mcp.types as types

# Module (Modularisierung). Die lokalen Implementationen in dieser Datei
# sind maßgeblich; die Parallel-Implementationen auth.py/metrics.py/
# upstream.py wurden entfernt.
from config import GatewayConfig, UpstreamConfig, load_json_tolerant, is_placeholder_token
from mcp_server import build_mcp_server, GATEWAY_NAME, GATEWAY_VERSION, META_TOOL_NAMES

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("mcp-gateway")

# Eigener Logger für Audit-Ereignisse, getrennt von den System-Logs.
# Stderr-Handler wird entfernt, damit Audit-Einträge nicht ins
# System-Log (stderr) laufen — nur in die eigene Audit-Datei.
audit_log = logging.getLogger("mcp-gateway.audit")
audit_log.propagate = False
audit_log.setLevel(logging.INFO)
_audit_handler: logging.Handler | None = None

BASE_DIR = Path(__file__).parent
def _get_config_path() -> Path:
    return Path(os.environ.get("MCP_GATEWAY_CONFIG", BASE_DIR / "config.json"))

CONFIG_PATH = _get_config_path()
AUDIT_PATH = Path(os.environ.get("MCP_GATEWAY_AUDIT", BASE_DIR / "audit.log"))
# STATS_PATH entfernt — nicht verwendet
TOOL_STATE_PATH = Path(os.environ.get("MCP_GATEWAY_TOOL_STATE", BASE_DIR / "tool_state.json"))
SESSION_PATH = Path(os.environ.get("MCP_GATEWAY_SESSION", BASE_DIR / "sessions.json"))
# users.json: Pfad konfigurierbar (wie die übrigen Laufzeitdateien), damit
# Tests und der Service-User ein eigenes Datenverzeichnis setzen können.
USERS_PATH = Path(os.environ.get("MCP_GATEWAY_USERS", BASE_DIR / "users.json"))

def schema_of(t) -> dict:
    """Extract schema from MCP tool, handling both inputSchema and input_schema"""
    return getattr(t, "inputSchema", None) or getattr(t, "input_schema", None) or {}


def tools_fingerprint(tools: list) -> str:
    """Stable fingerprint of a tool list (names + descriptions + schemas).

    Used by the keepalive poll to detect tool changes on an upstream
    without a full reconnect.
    """
    parts = []
    for t in tools:
        parts.append(f"{t.name}|{t.description or ''}|{json.dumps(schema_of(t), sort_keys=True)}")
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------
# Upstream connection manager
# --------------------------------------------------------------------------

@dataclass
class Upstream:
    config: UpstreamConfig
    session: ClientSession | None = None
    tools: list[MCPTool] = field(default_factory=list)
    tools_fingerprint: str = ""          # fingerprint of the current tool list
    status: str = "disconnected"     # connected | disconnected | error
    last_error: str = ""
    server_info: dict = field(default_factory=dict)  # name/title/version/description aus initialize
    instructions: str = ""              # instructions aus initialize
    _task: asyncio.Task | None = None       # long-lived task hosting the connection
    _cancel: asyncio.Event | None = None    # signals the task to shut down

    def public_tools(self) -> list[MCPTool]:
        """Tools that are directly exposed for this upstream."""
        if not self.config.expose_direct:
            return []
        disabled = set(self.config.disabled_tools)
        search = set(self.config.search_tools)
        return [t for t in self.tools
                if t.name not in disabled
                and t.name not in search]


class Gateway:
    def __init__(self, config: GatewayConfig):
        self.config = config
        self.upstreams: dict[str, Upstream] = {}
        self.direct_tools: dict[str, tuple[str, MCPTool]] = {}  # exposed name -> (upstream, tool)
        self._running = False
        # Audit-Queue + Hintergrund-Writer. Die Queue ist begrenzt
        # (maxsize): bei Überlauf wird der Eintrag verworfen und gezählt,
        # statt den Event-Loop zu blockieren oder Speicher zu sprengen.
        self._audit_queue: queue.Queue = queue.Queue(maxsize=1000)
        self._audit_dropped = 0
        self._audit_writer_task: asyncio.Task | None = None
        self._audit_stop = asyncio.Event()
        # Rate-Limit-Daten für Security-Events: ip -> {count, window_start, suppressed}
        self._security_rate: dict[str, dict] = {}
        # Hinweis: MCP-Server läuft im Stateless-Modus (stateless=True).
        # Server->Client-Notifications (tools/list_changed) sind im
        # Stateless-Modus nicht möglich — der Client ruft tools/list
        # erneut auf, um Tool-Änderungen zu sehen.

    # -- profile access control -----------------------------------------

    def profile_for_token(self, token: str) -> dict | None:
        """Profil für einen MCP-Bearer-Token. Main-Token = None (kein Profil).

        Profile sind unter dem Namen gespeichert (profiles[name] = {..., "token": ...}).
        Der Token-Vergleich ist konstant-zeitig (hmac.compare_digest) und
        läuft über ALLE Profile ohne Early-Exit (kein Timing-Leak).
        """
        found = None
        # Main-Token prüfen (konstant-zeitig, bytes-Vergleich für Nicht-ASCII)
        if token and hmac.compare_digest(token.encode("utf-8"), self.config.mcp_token.encode("utf-8")):
            found = None
        # Token in Profil-Dicts suchen — über alle Profile, ohne Early-Exit
        for name, profile in self.config.profiles.items():
            stored = profile.get("token", "")
            if token and hmac.compare_digest(token.encode("utf-8"), stored.encode("utf-8")):
                found = profile
        return found

    @staticmethod
    def _pattern_matches(pattern: str, name: str) -> bool:
        """Exakter Name oder Glob-Muster.

        fnmatch übersetzt * zu .* — dafür ersetzen wir * durch ? (ein
        Zeichen) nicht, sondern nutzen translate-Matching mit casefold.
        Muster wie assist.* oder *delete* funktionieren wie erwartet.
        """
        if pattern == name:
            return True
        return fnmatch.fnmatch(name.lower(), pattern.lower())

    # Verbotene Interpreter-Flags in args (für python/node/npm)
    _FORBIDDEN_INTERPRETER_FLAGS = frozenset({
        '-c', '-m', '-e', '--eval', '-p', '--print', '-r', '--require',
        '--import', '--loader',
    })
    _FORBIDDEN_FLAG_PREFIXES = ('--inspect',)
    
    # Env-Namen für stdio-Upstreams: Muster + verbotene Präfixe (Punkt 7).
    # Wird bei Anlegen/Ändern von stdio-Upstreams in der API geprüft (400)
    # und beim Spawn erneut gefiltert.
    _ENV_NAME_RE = re.compile(r'^[A-Z][A-Z0-9_]{0,63}$')
    _ENV_FORBIDDEN_PREFIXES = ('LD_', 'DYLD_', 'PYTHON', 'NODE_', 'BASH_', 'ENV')
    
    def _validate_stdio_env(self, env: dict) -> None:
        """Env-Namen für stdio-Upstreams validieren (API-Validierung, 400).
        
        Ablehnung mit ValueError für:
        - Namen, die nicht ^[A-Z][A-Z0-9_]{0,63}$ entsprechen (ungültiges Muster)
        - Namen mit Präfix LD_, DYLD_, PYTHON, NODE_, BASH_, ENV
        """
        if not isinstance(env, dict):
            raise ValueError("env must be an object of key/value pairs")
        for key in env:
            key = str(key)
            if not self._ENV_NAME_RE.match(key):
                raise ValueError(f"ungültiger env-Name: '{key}' "
                                 "(erwartet: ^[A-Z][A-Z0-9_]{0,63}$)")
            if key.startswith(self._ENV_FORBIDDEN_PREFIXES):
                raise ValueError(f"env-Name '{key}' ist nicht erlaubt "
                                 "(Präfixe LD_, DYLD_, PYTHON, NODE_, BASH_, ENV verboten)")
    
    def _validate_stdio_command(self, command: str, args: list[str]) -> None:
        """Validiere stdio-Kommando und Argumente für Sicherheitsprüfungen.
        
        Allowlist-Ansatz:
        - Command muss ein exakter, absoluter Pfad aus der Konfig-Option
          stdio_allowed_commands sein (Default leer = stdio deaktiviert).
        - Der Pfad muss existieren und nach Auflösung von Symlinks mit dem
          Listeneintrag übereinstimmen.
        - Alternativ: Skriptpfad aus stdio_script_dir (absolute Skriptpfade).
        - Verbotene Interpreter-Flags (-c, -m, -e, --eval, -p, --print,
          -r, --require, --import, --loader, --inspect*) in args.
        
        Hinweis: Ein Shell-Zeichenfilter ist wirkungslos, da ohne Shell
        gestartet wird (kein shell=True) — er wurde entfernt.
        """
        allowed = list(getattr(self.config, "stdio_allowed_commands", []) or [])
        if not allowed:
            raise ValueError("stdio ist deaktiviert: 'stdio_allowed_commands' ist leer "
                             "(absolute Pfade in der Konfiguration erlauben)")
        # Command: exakter, absoluter Pfad aus der Allowlist
        if not command.startswith('/'):
            raise ValueError(f"stdio command must be an absolute path (allowed: {', '.join(allowed)})")
        try:
            real = os.path.realpath(command)
        except OSError as e:
            raise ValueError(f"stdio command not resolvable: {command}: {e}")
        matched = False
        for entry in allowed:
            entry = str(entry)
            if not entry.startswith('/'):
                continue  # ungültiger Listeneintrag (nicht absolut) — ignorieren
            if entry == command and os.path.exists(entry) and os.path.realpath(entry) == real:
                matched = True
                break
        if not matched:
            # Alternative: Skriptpfad aus stdio_script_dir
            script_dir = str(getattr(self.config, "stdio_script_dir", "") or "")
            if script_dir and command.startswith(os.path.realpath(script_dir) + os.sep):
                if not os.path.exists(command):
                    raise ValueError(f"stdio script does not exist: {command}")
                matched = True
        if not matched:
            raise ValueError(f"stdio command not in stdio_allowed_commands: {command}")
        # Verbotene Interpreter-Flags in args
        for arg in args:
            if arg in self._FORBIDDEN_INTERPRETER_FLAGS or arg.startswith(self._FORBIDDEN_FLAG_PREFIXES):
                raise ValueError(f"stdio argument contains forbidden interpreter flag: {arg}")
    
    def _validate_tool_name(self, name: str) -> None:
        """Tool-Name validieren: ≤ 64 Zeichen, nur erlaubte Sonderzeichen."""
        if len(name) > 64:
            raise ValueError(f"tool name too long (max 64): {name}")
        if not re.match(r'^[A-Za-z0-9_-]+$', name):
            raise ValueError(f"tool name contains invalid characters: {name}")

    def tool_allowed(self, profile: dict | None, exposed_name: str, upstream: str,
                     *, tool_name: str | None = None, direct: bool = True) -> bool:
        """Prüft, ob ein Tool für ein Profil erlaubt ist.

        Ohne Profil (Main-Token) ist alles erlaubt. Ein Profil kann:
          - "upstreams_disabled": Liste von Upstream-Namen (ganzer Server aus)
          - "tool_states": {"upstream:tool": active|search|disabled}
            explizite Zustände gewinnen immer gegenüber Modus/Mustern
          - "allow"/"deny": Muster für Tools OHNE expliziten Zustand
          - "deny_all": true -> nur allow-Liste, alles andere blockiert

        direct=True bedeutet Aufruf als direktes Tool; direct=False
        (search_tools/execute_tool) erlaubt auch Tools im Zustand "search".
        """
        if profile is None:
            return True
        # Server-Abschaltung im Profil
        if upstream in (profile.get("upstreams_disabled") or []):
            return False
        # Expliziter Tool-Zustand (Gewinn over Modus/Muster)
        raw = tool_name or exposed_name
        state = (profile.get("tool_states") or {}).get(f"{upstream}:{raw}")
        if state == "disabled":
            return False
        if state == "search" and direct:
            return False
        if state == "active":
            return True
        # Muster werden gegen ALLE Namensformen geprüft (konsistent für
        # direct und execute_tool/search_tools):
        #   roher Name, präfixierter Name, "upstream:roh", "upstream:präfixiert"
        raw = tool_name or exposed_name
        prefix = ""
        up_obj = self.upstreams.get(upstream)
        if up_obj is not None:
            prefix = up_obj.config.tool_prefix or ""
        prefixed = f"{prefix}{raw}" if prefix else raw
        names = {raw, prefixed, f"{upstream}:{raw}", f"{upstream}:{prefixed}"}
        
        deny = profile.get("deny", []) or []
        for p in deny:
            if any(self._pattern_matches(p, n) for n in names):
                return False
        allow = profile.get("allow", []) or []
        if profile.get("deny_all"):
            for p in allow:
                if any(self._pattern_matches(p, n) for n in names):
                    return True
            return False
        if not allow:
            return True
        for p in allow:
            if any(self._pattern_matches(p, n) for n in names):
                return True
        return False

    # -- tool state (per-upstream disabled tools, persisted) ----------------

    def load_tool_state(self) -> None:
        # Robust: leer/defekt -> Default (Start wird nicht abgebrochen;
        # defekte Datei wird als *.broken gesichert, Warnung geloggt).
        state = load_json_tolerant(TOOL_STATE_PATH, {})
        if not isinstance(state, dict):
            log.warning("tool_state.json enthält kein Objekt — starte mit Default")
            return
        for u in self.config.upstreams:
            st = state.get(u.name, {})
            if isinstance(st, dict):
                u.disabled_tools = st.get("disabled_tools", [])
                u.search_tools = st.get("search_tools", [])

    def save_tool_state(self) -> None:
        state = {
            u.name: {"disabled_tools": u.disabled_tools, "search_tools": u.search_tools}
            for u in self.config.upstreams
        }
        # Atomares Schreiben
        tmp = TOOL_STATE_PATH.with_suffix('.tmp')
        tmp.write_text(json.dumps(state, indent=2))
        os.replace(tmp, TOOL_STATE_PATH)

    # -- connecting ----------------------------------------------------------

    async def _keepalive(self, up: Upstream, session: ClientSession) -> None:
        """Poll the upstream periodically to detect dead connections
        and to pick up tool-list changes (added/removed/modified tools)
        without requiring a reconnect.
        """
        while True:
            try:
                await asyncio.wait_for(up._cancel.wait(), timeout=self.config.keepalive_interval)
                break  # cancelled -> exit cleanly
            except asyncio.TimeoutError:
                pass
            try:
                # Keepalive-Ping, um zu prüfen ob die Verbindung noch lebt
                try:
                    await session.send_ping()
                except Exception:
                    pass  # Ping-Fehler werden unten beim list_tools sichtbar
                tools_result = await session.list_tools()
                new_fp = tools_fingerprint(tools_result.tools)
                if new_fp != up.tools_fingerprint:
                    old_names = {t.name for t in up.tools}
                    new_names = {t.name for t in tools_result.tools}
                    added = sorted(new_names - old_names)
                    removed = sorted(old_names - new_names)
                    up.tools = tools_result.tools
                    up.tools_fingerprint = new_fp
                    self.rebuild_direct_tools()
                    log.info(
                        "upstream %s tool list changed: %d tools "
                        "(added: %s, removed: %s, modified: yes)",
                        up.config.name, len(up.tools),
                        ", ".join(added) or "-",
                        ", ".join(removed) or "-",
                    )
                    # Stateless-Modus: keine Notification möglich,
                    # Client ruft tools/list erneut auf.
            except Exception as e:
                up.status = "error"
                up.last_error = f"keepalive failed: {e}"
                log.warning("upstream %s keepalive failed: %s", up.config.name, e)
                break


    async def _run_upstream(self, up: Upstream) -> None:
        """Host an upstream connection for the lifetime of the gateway.

        Runs in its own task so that anyio cancel scopes are entered and
        exited in the same task (required by the MCP client transports).
        On connection loss the task reconnects with exponential backoff
        when the upstream has reconnect enabled.
        """
        u = up.config
        attempt = 0
        http_client = None
        while True:
            try:
                if u.transport == "streamable_http":
                    http_client = None
                    if u.token:
                        http_client = httpx.AsyncClient(
                            headers={"Authorization": f"Bearer {u.token}"},
                            timeout=30.0,
                        )
                    client_cm = streamable_http_client(u.url, http_client=http_client)
                    # Client nach Gebrauch schließen (kein Leak pro Reconnect)
                elif u.transport == "stdio":
                    # Sicherheitsvalidierung für stdio-Kommando
                    try:
                        self._validate_stdio_command(u.command, u.args)
                    except ValueError as e:
                        up.status = "error"
                        up.last_error = f"stdio validation failed: {e}"
                        log.error("upstream %s: stdio validation failed: %s", u.name, e)
                        return
                    
                    # Audit-Log beim Subprozess-Start (kind=lifecycle —
                    # kein Tool-Call, zählt nicht in Stats/Metrics)
                    self.audit("stdio_spawn", u.name, {"command": u.command, "args": u.args}, True, "",
                               kind="lifecycle")
                    
                    # Env: Allowlist statt Blacklist. Erlaubt sind
                    # PATH/HOME/USER/LANG/LC_ALL aus dem Gateway plus vom
                    # Admin gesetzte Variablen, wenn der Name
                    # ^[A-Z][A-Z0-9_]{0,63}$ erfüllt und NICHT mit
                    # LD_, DYLD_, PYTHON, NODE_, BASH_, ENV beginnt.
                    safe_env = {k: v for k, v in os.environ.items()
                                if k in ('PATH', 'HOME', 'USER', 'LANG', 'LC_ALL')}
                    _env_name_re = re.compile(r'^[A-Z][A-Z0-9_]{0,63}$')
                    _env_prefixes = ('LD_', 'DYLD_', 'PYTHON', 'NODE_', 'BASH_', 'ENV')
                    for key, value in u.env.items():
                        if not _env_name_re.match(str(key)) or str(key).startswith(_env_prefixes):
                            log.warning("upstream %s: env variable %s rejected (allowlist)", u.name, key)
                            continue
                        safe_env[str(key)] = str(value)
                    
                    params = StdioServerParameters(
                        command=u.command, args=u.args,
                        env=safe_env,
                    )
                    client_cm = stdio_client(params)
                else:
                    up.status = "error"
                    up.last_error = f"unknown transport: {u.transport}"
                    log.error("upstream %s: unknown transport %s", u.name, u.transport)
                    return

                try:
                    async with client_cm as (read, write):
                        async with ClientSession(read, write) as session:
                            init_result = await session.initialize()
                            up.session = session
                            # server_info + instructions aus initialize speichern
                            # (Beschreibung des angezapften Servers)
                            si = init_result.server_info
                            up.server_info = {
                                "name": getattr(si, "name", "") or "",
                                "title": getattr(si, "title", "") or "",
                                "version": getattr(si, "version", "") or "",
                                "description": getattr(si, "description", "") or "",
                            }
                            up.instructions = init_result.instructions or ""
                            tools_result = await session.list_tools()
                            up.tools = tools_result.tools
                            up.tools_fingerprint = tools_fingerprint(tools_result.tools)
                            up.status = "connected"
                            up.last_error = ""
                            connect_time = time.time()
                            log.info("upstream %s connected (%d tools)", u.name, len(up.tools))
                            # direct_tools neu aufbauen nach Auto-Reconnect
                            self.rebuild_direct_tools()
                            await self._keepalive(up, session)
                            # If connection was stable (>60s), reset backoff
                            if time.time() - connect_time > 60:
                                attempt = 0
                            # keepalive returned -> connection lost, try reconnect
                            if not u.reconnect:
                                break
                finally:
                    # httpx-Client schließen, sonst Leak pro Reconnect
                    if http_client is not None:
                        try:
                            await http_client.aclose()
                        except Exception:
                            pass
                # connection lost (keepalive ended or transport closed)
                if not u.reconnect:
                    break
            except asyncio.CancelledError:
                break
            except Exception as e:
                # Fehler IMMER loggen und last_error aktualisieren.
                # ExceptionGroups rekursiv entpacken (tiefe Ursache + Typ),
                # Secrets (Bearer-Token, URL-Query) entfernen.
                up.status = "error"
                up.last_error = _flatten_exception(e)
                log.error("upstream %s failed: %s", u.name, up.last_error)
                if not u.reconnect:
                    break
            finally:
                up.session = None
                if up.status == "connected":
                    up.status = "disconnected"

            # backoff before reconnect
            if not u.reconnect:
                break
            attempt += 1
            if u.reconnect_max_attempts and attempt >= u.reconnect_max_attempts:
                # Schnelle Retries erschöpft: langsamer periodischer Retry,
                # damit der Upstream bei Wiederauftauchenpicked wird —
                # bis er gekündigt wird (kein endgültiges Aufgeben).
                delay = u.reconnect_slow_delay
                log.info("upstream %s: fast retries exhausted, slow retry every %.1fs",
                         u.name, delay)
            else:
                delay = u.reconnect_base_delay * (2 ** (attempt - 1))
                delay = min(delay, 60.0)
                log.info("upstream %s: reconnecting in %.1fs (attempt %d)", u.name, delay, attempt)
            try:
                await asyncio.wait_for(up._cancel.wait(), timeout=delay)
                break  # cancelled while waiting
            except asyncio.TimeoutError:
                pass

    async def connect_upstream(self, u: UpstreamConfig) -> bool:
        # stop any existing task for this upstream first
        old = self.upstreams.get(u.name)
        if old:
            if old._cancel:
                old._cancel.set()
            if old._task:
                try:
                    await asyncio.wait_for(old._task, timeout=5)
                except asyncio.CancelledError:
                    raise
                except Exception:
                    old._task.cancel()
        up = Upstream(config=u, _cancel=asyncio.Event())
        self.upstreams[u.name] = up
        up._task = asyncio.create_task(self._run_upstream(up))
        # wait briefly for connection result
        for _ in range(100):
            if up.status in ("connected", "error"):
                break
            await asyncio.sleep(0.1)
        return up.status == "connected"

    async def disconnect_all(self) -> None:
        tasks = []
        for up in self.upstreams.values():
            if up._cancel:
                up._cancel.set()
            if up._task:
                tasks.append(up._task)
        for t in tasks:
            try:
                await asyncio.wait_for(t, timeout=5)
            except asyncio.CancelledError:
                raise
            except asyncio.TimeoutError:
                t.cancel()
                try:
                    await asyncio.wait_for(t, timeout=2)
                except (asyncio.TimeoutError, Exception):
                    log.warning("upstream task did not terminate cleanly")
            except Exception as e:
                log.warning("upstream task ended with error: %s", e)
        self.upstreams.clear()

    async def reconnect_upstream(self, name: str) -> None:
        """Reconnect only the affected upstream — no full teardown of others."""
        old = self.upstreams.get(name)
        if old:
            if old._cancel:
                old._cancel.set()
            if old._task:
                try:
                    await asyncio.wait_for(old._task, timeout=5)
                except asyncio.CancelledError:
                    raise
                except Exception:
                    old._task.cancel()
            # Upstream aus Dict entfernen erst nach dem Abbruch
            self.upstreams.pop(name, None)
        u = next((x for x in self.config.upstreams if x.name == name), None)
        if u and u.enabled:
            await self.connect_upstream(u)
        self.rebuild_direct_tools()

    def _rename_upstream_refs(self, old_name: str, new_name: str) -> None:
        """Referenzen eines Upstreams beim Umbenennen mitziehen.

        - tool_state.json: Eintrag des alten Namens auf den neuen Namen
        - Profile: upstreams_disabled-Einträge und tool_states-Keys
          ("upstream:tool") umschreiben
        """
        # tool_state.json (persistiert, wird bei load_tool_state gelesen)
        if TOOL_STATE_PATH.exists():
            try:
                state = json.loads(TOOL_STATE_PATH.read_text())
                if old_name in state:
                    state[new_name] = state.pop(old_name)
                    tmp = TOOL_STATE_PATH.with_suffix('.tmp')
                    tmp.write_text(json.dumps(state, indent=2))
                    os.replace(tmp, TOOL_STATE_PATH)
            except Exception as e:
                log.warning("could not rename tool_state entry: %s", e)
        # Profile-Referenzen
        for profile in self.config.profiles.values():
            ups_disabled = profile.get("upstreams_disabled") or []
            profile["upstreams_disabled"] = [
                new_name if s == old_name else s for s in ups_disabled
            ]
            states = profile.get("tool_states") or {}
            new_states = {}
            for key, val in states.items():
                if key.startswith(f"{old_name}:"):
                    new_states[f"{new_name}:{key[len(old_name) + 1:]}"] = val
                else:
                    new_states[key] = val
            profile["tool_states"] = new_states

    def _cleanup_upstream_refs(self, name: str) -> None:
        """Referenzen eines gelöschten Upstreams entfernen.

        - tool_state.json: Eintrag des Upstreams löschen
        - Profile: upstreams_disabled-Einträge und tool_states-Keys
          ("upstream:tool") des Upstreams entfernen
        """
        # tool_state.json
        if TOOL_STATE_PATH.exists():
            try:
                state = json.loads(TOOL_STATE_PATH.read_text())
                if name in state:
                    state.pop(name)
                    tmp = TOOL_STATE_PATH.with_suffix('.tmp')
                    tmp.write_text(json.dumps(state, indent=2))
                    os.replace(tmp, TOOL_STATE_PATH)
            except Exception as e:
                log.warning("could not clean tool_state entry: %s", e)
        # Profile-Referenzen
        prefix = f"{name}:"
        for profile in self.config.profiles.values():
            ups_disabled = profile.get("upstreams_disabled") or []
            profile["upstreams_disabled"] = [s for s in ups_disabled if s != name]
            states = profile.get("tool_states") or {}
            profile["tool_states"] = {
                k: v for k, v in states.items() if not k.startswith(prefix)
            }

    def rebuild_direct_tools(self) -> None:
        self.direct_tools.clear()
        for up in self.upstreams.values():
            prefix = up.config.tool_prefix
            for t in up.public_tools():
                exposed = f"{prefix}{t.name}" if prefix else t.name
                if exposed in META_TOOL_NAMES or exposed in self.direct_tools:
                    # Kollision mit Meta-Tool oder anderem Upstream-Tool:
                    # Name mit Upstream-Suffix entzoern, damit das
                    # Meta-Tool (search_tools/execute_tool/list_servers)
                    # nicht ueberschattet wird.
                    exposed = f"{exposed}__{up.config.name}"
                self.direct_tools[exposed] = (up.config.name, t)

    # -- audit ----------------------------------------------------------------

    def _ensure_audit_handler(self) -> None:
        """Datei-Handler für audit_log einrichten (einmalig, idempotent).
        
        RotatingFileHandler: Rotation über maxBytes/backupCount — der
        Dateideskriptor wird beim Rotieren korrekt neu geöffnet, sodass
        nach der Rotation in die NEUE audit.log geschrieben wird
        (der alte Bug: rename() ließ den Handler auf die rotierte Datei zeigen).
        Handler wird neu erstellt, wenn sich der Pfad ändert (z.B. in Tests).
        """
        global _audit_handler
        # Prüfen ob Handler existiert und zum aktuellen Pfad passt
        if _audit_handler is not None:
            if hasattr(_audit_handler, 'baseFilename') and _audit_handler.baseFilename == str(AUDIT_PATH):
                return
            # Pfad hat sich geändert — alten Handler entfernen und schließen
            audit_log.removeHandler(_audit_handler)
            try:
                _audit_handler.close()
            except Exception:
                pass
            _audit_handler = None
        try:
            AUDIT_PATH.parent.mkdir(parents=True, exist_ok=True)
            handler = logging.handlers.RotatingFileHandler(
                AUDIT_PATH, maxBytes=15 * 1024 * 1024, backupCount=5, encoding="utf-8")
            handler.setFormatter(logging.Formatter("%(message)s"))
            audit_log.addHandler(handler)
            _audit_handler = handler
        except Exception as e:
            log.warning("audit handler setup failed: %s", e)

    def audit(self, tool: str, upstream: str, args: dict, ok: bool, err: str = "",
              profile: str = "", kind: str = "tool_call", client_ip: str = "") -> None:
        """Audit-Ereignis schreiben.
        
        kind: "tool_call" | "security" | "lifecycle". Security-Events werden
        pro Client-IP rate-limitiert (config.audit_rate_limit_per_minute);
        darüber wird nur ein Sammeleintrag "suppressed: n" geschrieben.
        Der Eintrag landet in einer Queue; ein Hintergrund-Writer (Task)
        schreibt sie in die Datei — der Event-Loop wird nicht blockiert.
        """
        # Redaction: sensible Felder in args maskieren (rekursiv, Substring-Match)
        SENSITIVE_PATTERNS = ('password', 'passwd', 'secret', 'token', 'api_key', 'apikey', 'authorization', 'credential')
        def redact_dict(d: dict) -> dict:
            result = {}
            for k, v in d.items():
                kl = str(k).lower()
                # Substring-Match für sensible Felder
                if any(p in kl for p in SENSITIVE_PATTERNS) or kl == 'key':
                    result[k] = '***'
                elif isinstance(v, dict):
                    result[k] = redact_dict(v)
                elif isinstance(v, list):
                    result[k] = [redact_dict(item) if isinstance(item, dict) else item for item in v]
                else:
                    result[k] = v
            return result
        
        redacted = redact_dict(args or {})
        entry = {
            "ts": time.time(),
            "kind": kind,
            "tool": tool,
            "upstream": upstream,
            "args": redacted,
            "ok": ok,
            "error": err if not ok else None,
        }
        if profile:
            entry["profile"] = profile
        
        # Security-Events rate-limitieren (pro Client-IP, Fenster = 1 Minute).
        # Beim Überschreiten wird NICHT pro Ereignis geschrieben — nur gezählt.
        # Ein Sammeleintrag "audit_suppressed" entsteht genau einmal pro IP
        # und Fenster (beim Fensterwechsel) bzw. beim Shutdown.
        if kind == "security" and not self._security_event_allowed(client_ip):
            return
        
        # Asynchron über die begrenzte Queue (nie synchron im Event-Loop
        # schreiben). Bei Überlauf: Eintrag verwerfen und zählen.
        # Zuerst einreihen, dann Writer sicherstellen — sonst würde der
        # synchrone Fallback (kein Event-Loop, z.B. Tests) eine leere
        # Queue abarbeiten und der Eintrag bliebe dauerhaft liegen.
        self._enqueue_audit(entry)
        self._ensure_audit_writer()
    
    def _security_event_allowed(self, client_ip: str) -> bool:
        """Rate-Limit für Security-Events: pro IP max. N Einträge/Minute.
        
        Wird das Limit überschritten, wird nur gezählt (kein Schreiben pro
        Ereignis, nie synchron im Event-Loop). Ein Sammeleintrag
        "audit_suppressed" wird genau einmal pro IP und Fenster geschrieben
        — beim Fensterwechsel oder beim Shutdown (siehe flush_suppressed).
        Die Datenstruktur ist speicherbegrenzt (max. 1000 IPs).
        """
        ip = client_ip or "unknown"
        now = time.time()
        # Speicherbegrenzung: alte IPs verwerfen
        if len(self._security_rate) > 1000:
            for old_ip in list(self._security_rate.keys())[:200]:
                self._security_rate.pop(old_ip, None)
        rec = self._security_rate.setdefault(ip, {"count": 0, "window_start": now, "suppressed": 0})
        # Fenster (1 Minute) zurücksetzen — Sammeleintrag für das alte Fenster
        # genau EINMAL (über die Queue, nicht synchron im Event-Loop).
        if now - rec["window_start"] >= 60.0:
            if rec["suppressed"] > 0:
                self._enqueue_audit({
                    "ts": now, "kind": "security", "tool": "audit_suppressed",
                    "upstream": "", "args": {"ip": ip, "window_start": rec["window_start"],
                                             "suppressed": rec["suppressed"]},
                    "ok": False, "error": "rate limited",
                })
            rec["count"] = 0
            rec["window_start"] = now
            rec["suppressed"] = 0
        limit = max(1, int(getattr(self.config, "audit_rate_limit_per_minute", 10)))
        if rec["count"] < limit:
            rec["count"] += 1
            return True
        rec["suppressed"] += 1
        return False
    
    def flush_suppressed(self) -> None:
        """Offene 'audit_suppressed'-Zähler der Security-Rate-Limits schreiben.
        
        Genau ein Sammeleintrag pro IP und Fenster; wird beim Fensterwechsel
        (in _security_event_allowed) und beim Shutdown aufgerufen.
        """
        now = time.time()
        for ip, rec in self._security_rate.items():
            if rec["suppressed"] > 0:
                self._enqueue_audit({
                    "ts": now, "kind": "security", "tool": "audit_suppressed",
                    "upstream": "", "args": {"ip": ip, "window_start": rec["window_start"],
                                             "suppressed": rec["suppressed"]},
                    "ok": False, "error": "rate limited",
                })
                rec["suppressed"] = 0
    
    def _enqueue_audit(self, entry: dict) -> None:
        """Audit-Eintrag in die begrenzte Queue legen (nie synchron schreiben).
        
        Bei Überlauf (queue.Full) wird der Eintrag verworfen und gezählt.
        """
        try:
            self._audit_queue.put_nowait(entry)
        except queue.Full:
            self._audit_dropped += 1
    
    def _ensure_audit_writer(self) -> None:
        """Hintergrund-Writer-Task starten (Referenz wird gehalten).
        
        Läuft kein Event-Loop (z.B. in Tests/skriptartigen Aufrufen), wird
        die Queue direkt abgearbeitet (synchroner Fallback außerhalb des
        laufenden Servers).
        """
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            self._drain_audit_queue()
            return
        if self._audit_writer_task is not None and not self._audit_writer_task.done():
            return
        self._audit_writer_task = loop.create_task(self._audit_writer())
    
    def _drain_audit_queue(self) -> None:
        """Queue synchron abarbeiten (Fallback ohne Event-Loop / Tests)."""
        while True:
            try:
                entry = self._audit_queue.get_nowait()
            except queue.Empty:
                break
            if entry is not None:
                self._write_audit_sync(entry)
    
    async def _audit_writer(self) -> None:
        """Verarbeitet die Audit-Queue im Hintergrund (to_thread für Datei-I/O)."""
        while True:
            entry = await asyncio.to_thread(self._audit_queue.get)
            if entry is None:  # Stop-Signal
                break
            await asyncio.to_thread(self._write_audit_sync, entry)
    
    async def shutdown_audit(self) -> None:
        """Audit-Queue beim Shutdown leeren und Writer-Task beenden.
        
        Offene 'audit_suppressed'-Zähler werden vorher in die Queue
        geschrieben (genau ein Sammeleintrag pro IP und Fenster).
        """
        self.flush_suppressed()
        if self._audit_writer_task is not None and not self._audit_writer_task.done():
            # Writer-Task sauber beenden (Stop-Signal nach der Queue)
            self._audit_queue.put_nowait(None)
            try:
                await asyncio.wait_for(self._audit_writer_task, timeout=10)
            except (asyncio.TimeoutError, asyncio.CancelledError, Exception):
                self._audit_writer_task.cancel()
            self._audit_writer_task = None
        else:
            # Kein Writer-Task (z.B. Tests ohne Event-Loop): Queue abarbeiten
            self._drain_audit_queue()
        # Handler schließen
        global _audit_handler
        if _audit_handler is not None:
            audit_log.removeHandler(_audit_handler)
            try:
                _audit_handler.close()
            except Exception:
                pass
            _audit_handler = None
    
    def _write_audit_sync(self, entry: dict) -> None:
        """Audit-Eintrag synchron in Datei schreiben.
        
        Rotation übernimmt der RotatingFileHandler (maxBytes=15MB,
        backupCount=5) — keine manuelle rename()-Logik mehr.
        """
        # Write über separaten Logger (Datei-Handler, nicht System-Log)
        self._ensure_audit_handler()
        audit_log.info(json.dumps(entry))

    # -- tool calls -----------------------------------------------------------

    async def call_tool(self, upstream_name: str, tool_name: str, arguments: dict) -> types.CallToolResult:
        """Tool aufrufen mit konfigurierbarem Timeout."""
        up = self.upstreams.get(upstream_name)
        if not up or not up.session:
            raise RuntimeError(f"upstream {upstream_name} not connected")
        # Timeout aus Config (default 60s)
        timeout = getattr(self.config, 'tool_call_timeout', 60.0)
        try:
            result = await asyncio.wait_for(up.session.call_tool(tool_name, arguments), timeout=timeout)
        except asyncio.TimeoutError:
            raise RuntimeError(f"upstream {upstream_name} tool call timed out ({timeout}s)")
        # Result direkt zurückgeben (mit isError)
        return result

    async def call_direct(self, exposed_name: str, arguments: dict) -> types.CallToolResult:
        entry = self.direct_tools.get(exposed_name)
        if not entry:
            raise RuntimeError(f"unknown tool: {exposed_name}")
        upstream_name, tool = entry
        try:
            result = await self.call_tool(upstream_name, tool.name, arguments)
            is_error = bool(getattr(result, "isError", False))
            self.audit(exposed_name, upstream_name, arguments, not is_error,
                       "" if not is_error else "upstream reported error",
                       profile=_current_profile_name(self))
            return result
        except Exception as e:
            self.audit(exposed_name, upstream_name, arguments, False, str(e),
                       profile=_current_profile_name(self))
            raise

    async def search_tools(self, query: str = "", upstream: str = "", limit: int = 20) -> list[dict]:
        q = query.lower().strip()
        # Multi-Wort-Substring: alle Wörter müssen vorkommen
        words = q.split() if q else []
        # Overrides einmal laden (eine DB-Abfrage, async); bei Fehler leer.
        import skills_agent
        try:
            overrides = await asyncio.to_thread(skills_agent.load_all_overrides)
        except Exception as e:
            log.warning("override loading failed in search_tools: %s", e)
            overrides = {}
        results = []
        for up in self.upstreams.values():
            if upstream and up.config.name != upstream:
                continue
            if up.status != "connected":
                continue
            public_names = {t.name for t in up.public_tools()}
            disabled = set(up.config.disabled_tools)
            for t in up.tools:
                if t.name in disabled:
                    continue  # disabled tools nicht suchbar
                # Tool-Dict mit angewandtem Override (Kopie, Original bleibt)
                override = overrides.get(t.name)
                tool_dict = {"type": "function", "function": {
                    "name": t.name,
                    "description": t.description or "",
                    "parameters": schema_of(t),
                }}
                if override:
                    tool_dict = skills_agent.apply_override(tool_dict, override)
                fn = tool_dict["function"]
                name_lower = fn["name"].lower()
                desc_lower = (fn.get("description") or "").lower()
                # Alle Wörter müssen in name oder description vorkommen
                if words and not all(w in name_lower or w in desc_lower for w in words):
                    continue
                results.append({
                    "name": fn["name"],
                    "server": up.config.name,
                    "description": fn.get("description") or "",
                    "exposed_direct": t.name in public_names,
                    "input_schema": fn.get("parameters") or {},
                })
        results.sort(key=lambda r: (r["name"], r["server"]))
        return results[:limit]

    def find_tool_by_name(self, tool_name: str) -> tuple[str, str]:
        """Find a tool globally by exact name.
        
        Returns (server, tool) or ('', ''). Bei Mehrdeutigkeit (Tool auf
        mehreren Servern) wird ('', '') zurückgegeben — der Caller muss
        den Server explizit angeben (keine stille Auswahl des ersten).
        """
        matches = []
        for name, up in self.upstreams.items():
            if up.status != "connected":
                continue
            # disabled_tools: nicht suchbar (off = komplett deaktiviert)
            if tool_name in up.config.disabled_tools:
                continue
            for t in up.tools:
                if t.name == tool_name:
                    matches.append(name)
        if len(matches) == 1:
            return (matches[0], tool_name)
        return ("", "")

    async def execute_tool(self, server: str, tool: str, arguments: dict) -> types.CallToolResult:
        # Klare Fehler: kein Tool angegeben / Tool nirgends gefunden /
        # Mehrdeutigkeit (Server angeben)
        if not tool:
            raise RuntimeError("execute_tool: no tool specified (parameter 'tool' required)")
        if server:
            up = self.upstreams.get(server)
            if not up or up.status != "connected":
                raise RuntimeError(f"server {server} not connected")
            # disabled_tools: Tool nicht ausführen (off = komplett deaktiviert)
            if tool in up.config.disabled_tools:
                raise RuntimeError(f"tool {tool} on {server} is disabled")
            names = [t.name for t in up.tools]
            if tool not in names:
                raise RuntimeError(f"tool {tool} not found on {server} (available: {', '.join(names[:10])})")
        else:
            # Global suchen: Mehrdeutigkeit ist ein Fehler (kein stilles
            # Auswählen des ersten Servers)
            matches = []
            for name, up in self.upstreams.items():
                if up.status != "connected":
                    continue
                if tool in up.config.disabled_tools:
                    continue
                if any(t.name == tool for t in up.tools):
                    matches.append(name)
            if not matches:
                raise RuntimeError(f"tool not found on any connected server: {tool}")
            if len(matches) > 1:
                raise RuntimeError(
                    f"tool {tool} found on multiple servers ({', '.join(sorted(matches))}); "
                    "please specify the 'server' parameter")
            server = matches[0]
        try:
            result = await self.call_tool(server, tool, arguments)
            is_error = bool(getattr(result, "isError", False))
            self.audit(tool, server, arguments, not is_error,
                       "" if not is_error else "upstream reported error",
                       profile=_current_profile_name(self))
            return result
        except Exception as e:
            self.audit(tool, server, arguments, False, str(e),
                       profile=_current_profile_name(self))
            raise


# --------------------------------------------------------------------------
# Statistik-Aggregation über das Audit-Log (keine eigene Datenbank)
# --------------------------------------------------------------------------

def _audit_files() -> list[Path]:
    """Audit-Log plus rotierte Dateien, älteste zuerst.
    
    Namenskonvention des RotatingFileHandler: audit.log.1 ... audit.log.5
    (1 = älteste Rotation). Zusätzlich wird das alte Format
    audit.<ts>.log unterstützt (Altbestände).
    """
    stem = AUDIT_PATH.name
    rotated = sorted(AUDIT_PATH.parent.glob(f"{stem}.*"),
                     key=lambda p: p.name)
    files = rotated + ([AUDIT_PATH] if AUDIT_PATH.exists() else [])
    return files


def aggregate_audit(since: float | None = None, until: float | None = None) -> dict:
    """Aggregiert Tool-Nutzungen aus dem Audit-Log.

    Liest audit.log (+ rotierte Dateien) und zählt pro Tool/Upstream:
    Aufrufe, Fehler, letzter Aufruf sowie Tages-Sums. Kein eigener State —
    die Daten stammen ausschließlich aus dem vorhandenen Audit-Log.
    """
    by_tool: dict[str, dict] = {}
    by_day: dict[str, dict] = {}
    by_day_upstream: dict[str, dict[str, int]] = {}
    by_hour_upstream: dict[str, dict[str, int]] = {}
    # Aggregation pro Profil ("main" = Main-Token ohne Profil)
    by_profile: dict[str, dict] = {}
    profile_by_tool: dict[str, dict[str, dict]] = {}
    profile_by_day: dict[str, dict[str, dict]] = {}
    profile_by_day_upstream: dict[str, dict[str, dict[str, int]]] = {}
    profile_by_hour_upstream: dict[str, dict[str, dict[str, int]]] = {}
    total = errors = 0
    for path in _audit_files():
        try:
            with path.open("r") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        entry = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    ts = entry.get("ts")
                    if not isinstance(ts, (int, float)):
                        continue
                    if since is not None and ts < since:
                        continue
                    if until is not None and ts > until:
                        continue
                    tool = entry.get("tool", "?")
                    upstream = entry.get("upstream", "?")
                    profile = entry.get("profile") or "main"
                    # Nur "tool_call"-Einträge zählen. Altzeilen ohne "kind"
                    # gelten als tool_call, außer Security-Events
                    # (mcp_auth_failed, stdio_spawn, audit_suppressed).
                    kind = entry.get("kind", "tool_call")
                    if kind != "tool_call" or tool in _SECURITY_TOOLS:
                        continue
                    key = f"{upstream}:{tool}"
                    ok = bool(entry.get("ok", True))
                    rec = by_tool.setdefault(key, {
                        "tool": tool, "upstream": upstream,
                        "calls": 0, "errors": 0, "last_used": 0.0,
                    })
                    rec["calls"] += 1
                    rec["last_used"] = max(rec["last_used"], ts)
                    if not ok:
                        rec["errors"] += 1
                    day = time.strftime("%Y-%m-%d", time.gmtime(ts))
                    drec = by_day.setdefault(day, {"day": day, "calls": 0, "errors": 0})
                    drec["calls"] += 1
                    if not ok:
                        drec["errors"] += 1
                    # Aufschlüsselung pro Tag + Upstream
                    day_up = by_day_upstream.setdefault(day, {})
                    day_up[upstream] = day_up.get(upstream, 0) + 1
                    # Aufschlüsselung pro Stunde + Upstream (Stunde als "YYYY-MM-DDTHH")
                    hour = time.strftime("%Y-%m-%dT%H", time.gmtime(ts))
                    hour_up = by_hour_upstream.setdefault(hour, {})
                    hour_up[upstream] = hour_up.get(upstream, 0) + 1
                    # Pro Profil: Summen, Tool-Aufrufe, Tages-/Stunden-Sums
                    prec = by_profile.setdefault(profile, {
                        "profile": profile, "calls": 0, "errors": 0, "last_used": 0.0,
                    })
                    prec["calls"] += 1
                    prec["last_used"] = max(prec["last_used"], ts)
                    if not ok:
                        prec["errors"] += 1
                    ptool = profile_by_tool.setdefault(profile, {})
                    ptrec = ptool.setdefault(f"{upstream}:{tool}", {
                        "tool": tool, "upstream": upstream,
                        "calls": 0, "errors": 0, "last_used": 0.0,
                    })
                    ptrec["calls"] += 1
                    ptrec["last_used"] = max(ptrec["last_used"], ts)
                    if not ok:
                        ptrec["errors"] += 1
                    pday = profile_by_day.setdefault(profile, {})
                    pdrec = pday.setdefault(day, {"day": day, "calls": 0, "errors": 0})
                    pdrec["calls"] += 1
                    if not ok:
                        pdrec["errors"] += 1
                    pd_up = profile_by_day_upstream.setdefault(profile, {}).setdefault(day, {})
                    pd_up[upstream] = pd_up.get(upstream, 0) + 1
                    ph_up = profile_by_hour_upstream.setdefault(profile, {}).setdefault(hour, {})
                    ph_up[upstream] = ph_up.get(upstream, 0) + 1
                    total += 1
                    if not ok:
                        errors += 1
        except OSError as e:
            log.warning("stats: could not read %s: %s", path, e)
    tools_out = sorted(by_tool.values(), key=lambda r: (-r["calls"], r["tool"]))
    days_out = sorted(by_day.values(), key=lambda r: r["day"])
    profiles_out = sorted(by_profile.values(), key=lambda r: (-r["calls"], r["profile"]))
    return {
        "since": since,
        "until": until,
        "total_calls": total,
        "errors": errors,
        "by_tool": tools_out,
        "by_day": days_out,
        "by_day_upstream": {k: by_day_upstream[k] for k in sorted(by_day_upstream)},
        "by_hour_upstream": {k: by_hour_upstream[k] for k in sorted(by_hour_upstream)},
        "by_profile": profiles_out,
        "profile_by_tool": {
            p: sorted(recs.values(), key=lambda r: (-r["calls"], r["tool"]))
            for p, recs in profile_by_tool.items()
        },
        "profile_by_day": {
            p: sorted(recs.values(), key=lambda r: r["day"])
            for p, recs in profile_by_day.items()
        },
        "profile_by_day_upstream": {
            p: {k: profile_by_day_upstream[p][k] for k in sorted(profile_by_day_upstream[p])}
            for p in profile_by_day_upstream
        },
        "profile_by_hour_upstream": {
            p: {k: profile_by_hour_upstream[p][k] for k in sorted(profile_by_hour_upstream[p])}
            for p in profile_by_hour_upstream
        },
    }


# Security-Event-Tools: erscheinen NICHT als Tool-Calls in Stats/Metrics
_SECURITY_TOOLS = frozenset({"mcp_auth_failed", "stdio_spawn", "audit_suppressed",
                             "login_failed"})


def _flatten_exception(e: BaseException) -> str:
    """ExceptionGroup rekursiv entpacken: tiefste Ursache + Typ.
    
    Beispiel: "ConnectError: connection refused (127.0.0.1:9)".
    Secrets (Bearer-Token, URL-Query) werden entfernt.
    """
    # ExceptionGroups rekursiv entpacken
    while isinstance(e, BaseExceptionGroup) and e.exceptions:
        e = e.exceptions[0]
    msg = f"{type(e).__name__}: {e}"
    # Secrets entfernen: Bearer-Token, URL-Query-Strings
    msg = re.sub(r'Bearer\s+\S+', 'Bearer ***', msg)
    msg = re.sub(r'https?://[^\s]*\?[^\s]*', lambda m: m.group(0).split('?')[0] + '?***', msg)
    msg = re.sub(r'token=[^\s&]+', 'token=***', msg)
    return msg


def _metrics_auth(request: Request, gateway: Gateway) -> bool:
    """/metrics-Zugriff: metrics_token (Bearer) ODER UI-Session.

    Das Gateway hat genau ein Konto (admin) und keine Rollen: jede gültige
    Session gehört dem Admin. Benutzer mit must_change_password bekommen
    KEinen Zugriff über die Session — /metrics ist dann nur mit
    metrics_token erreichbar.
    """
    token = gateway.config.metrics_token
    if token:
        auth = request.headers.get("authorization", "")
        if auth.startswith("Bearer ") and secrets.compare_digest(auth[7:].encode(), token.encode()):
            return True
    # Fallback: UI-Login (Session-Cookie) — nur das Konto admin,
    # solange kein Passwortwechsel erzwungen wird.
    cookie = request.cookies.get("gw_session")
    if cookie and cookie in _ACTIVE_SESSIONS:
        users = load_users()
        username = _SESSION_USER.get(cookie)
        udata = users.get(username, {})
        if udata.get("must_change_password"):
            return False
        if username == _ADMIN_USER:
            return True
    return False


def _prometheus_text(agg: dict, tool_states: dict[str, str] | None = None,
                     registered_tools: dict[str, int] | None = None,
                     tool_states_by_upstream: dict[str, dict[str, int]] | None = None) -> str:
    """Aggregat als Prometheus-Textformat.

    tool_states: optional {"upstream:tool": "active"|"search"|"disabled"}
    — wird als `state`-Label an die Tool-Metriken angehängt.
    registered_tools: optional {"upstream": count} — Anzahl registrierter Tools pro Upstream
    tool_states_by_upstream: optional {"upstream": {"active": n, "search": n, "disabled": n}}
    """
    # (Label-Werte werden über _prom_escape() gesichert)
    lines = [
        "# HELP mcp_gateway_tool_calls_total Tool-Aufrufe gesamt",
        "# TYPE mcp_gateway_tool_calls_total counter",
        "# HELP mcp_gateway_tool_errors_total Tool-Fehler gesamt",
        "# TYPE mcp_gateway_tool_errors_total counter",
        "# HELP mcp_gateway_tool_last_used_timestamp Sekunden seit letzter Nutzung (UNIX-Zeitstempel)",
        "# TYPE mcp_gateway_tool_last_used_timestamp gauge",
        "# HELP mcp_gateway_tools_registered Anzahl registrierter Tools pro Upstream",
        "# TYPE mcp_gateway_tools_registered gauge",
        "# HELP mcp_gateway_tools_by_state Anzahl Tools pro Upstream und Zustand (active|search|disabled)",
        "# TYPE mcp_gateway_tools_by_state gauge",
    ]
    
    # Registered tools gauge
    if registered_tools:
        for upstream, count in registered_tools.items():
            lines.append(f'mcp_gateway_tools_registered{{upstream="{_prom_escape(upstream)}"}} {count}')
    
    # Tools by state gauge
    if tool_states_by_upstream:
        for upstream, states in tool_states_by_upstream.items():
            for state, count in states.items():
                lines.append(f'mcp_gateway_tools_by_state{{upstream="{_prom_escape(upstream)}",state="{_prom_escape(state)}"}} {count}')
    for r in agg["by_tool"]:
        # state-Label: expliziter Eintrag gewinnt; sonst "active" (Standardfall)
        state = "active"
        if tool_states:
            state = tool_states.get(f"{r['upstream']}:{r['tool']}", "active")
        labels = f'tool="{_prom_escape(r["tool"])}",upstream="{_prom_escape(r["upstream"])}",state="{_prom_escape(state)}"'
        lines.append(f'mcp_gateway_tool_calls_total{{{labels}}} {r["calls"]}')
        lines.append(f'mcp_gateway_tool_errors_total{{{labels}}} {r["errors"]}')
        lines.append(f'mcp_gateway_tool_last_used_timestamp{{{labels}}} {r["last_used"]}')
    lines.append("# HELP mcp_gateway_calls_per_day Tool-Aufrufe pro Tag")
    lines.append("# TYPE mcp_gateway_calls_per_day gauge")
    lines.append("# HELP mcp_gateway_errors_per_day Fehler pro Tag")
    lines.append("# TYPE mcp_gateway_errors_per_day gauge")
    for d in agg["by_day"]:
        lines.append(f'mcp_gateway_calls_per_day{{day="{_prom_escape(d["day"])}"}} {d["calls"]}')
        lines.append(f'mcp_gateway_errors_per_day{{day="{_prom_escape(d["day"])}"}} {d["errors"]}')
    return "\n".join(lines) + "\n"


# Aktive UI-Sessions für /metrics-Auth (von build_web_app befüllt)
_ACTIVE_SESSIONS: dict[str, float] = {}
# Zuordnung Session-Token -> Benutzername (für den Admin-Fallback bei /metrics)
_SESSION_USER: dict[str, str] = {}


def _prom_escape(s: str) -> str:
    """Label-Werte für Prometheus escapen (\\, \", \n)."""
    return str(s).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


# PBKDF2-Iterationen: ~600k für SHA-256 (empfohlen für Passwort-Hashing)
PBKDF2_ITERATIONS = 600000

def hash_password(password: str) -> str:
    """Passwort hashen mit PBKDF2 (SHA-256, 600k Iterationen).
    
    Neues Format: "pbkdf2_sha256$<iter>$salt$hash" (mit Iterationszahl).
    """
    salt = secrets.token_hex(16)
    password_hash = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt.encode('utf-8'), PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt}${password_hash.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Passwort gegen Hash überprüfen (Timing-Leak-fix: immer hashen).
    
    Unterstützt zwei Formate:
    - "pbkdf2_sha256$<iter>$salt$hash" (neu, mit Iterationszahl)
    - "salt$hash" (alt, ohne Iterationszahl) — wird mit 600000 geprüft;
      webapp.py migriert beim nächsten erfolgreichen Login auf das neue Format.
    """
    if stored_hash.startswith("pbkdf2_sha256$"):
        parts = stored_hash.split('$', 3)
        if len(parts) != 4:
            hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), b'invalid', PBKDF2_ITERATIONS)
            return False
        _, iter_str, salt, hash_hex = parts
        try:
            iterations = int(iter_str)
        except ValueError:
            iterations = PBKDF2_ITERATIONS
        password_hash = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt.encode('utf-8'), iterations)
        return secrets.compare_digest(password_hash.hex(), hash_hex)
    if '$' not in stored_hash:
        # Invalides Format — trotzdem hashen für Timing-Konsistenz
        hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), b'invalid', PBKDF2_ITERATIONS)
        return False
    # Altformat: salt$hash ohne Iterationszahl — mit 600000 prüfen
    salt, hash_hex = stored_hash.split('$', 1)
    password_hash = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt.encode('utf-8'), PBKDF2_ITERATIONS)
    return secrets.compare_digest(password_hash.hex(), hash_hex)


def needs_hash_migration(stored_hash: str) -> bool:
    """True, wenn der Hash das alte Format (salt$hash) hat."""
    return bool(stored_hash) and '$' in stored_hash and not stored_hash.startswith("pbkdf2_sha256$")


# Ein Konto: nur "admin" zählt. Weitere Einträge in users.json werden
# ignoriert (nicht gelöscht) und einmal im Log gemeldet. Das Feld "role"
# wird nicht mehr ausgewertet.
_ADMIN_USER = "admin"
_warned_extra_users = False


def load_users() -> dict:
    """Benutzer aus users.json laden (robust: leer/defekt -> Default {}).

    Das Gateway hat genau ein Konto: "admin". Alle weiteren Einträge werden
    ignoriert (nicht gelöscht) und beim ersten Mal im Log gemeldet.
    """
    global _warned_extra_users
    users = load_json_tolerant(USERS_PATH, {})
    if not isinstance(users, dict):
        log.warning("users.json enthält kein Objekt — starte mit Default")
        return {}
    admin = users.get(_ADMIN_USER)
    if not isinstance(admin, dict):
        # Kein gültiger admin-Eintrag: leeres Dict (Bootstrap legt es an).
        return {}
    extra = [name for name in users if name != _ADMIN_USER]
    if extra and not _warned_extra_users:
        log.warning("users.json enthält weitere Einträge (%s) — werden ignoriert; "
                    "das Gateway hat nur das Konto 'admin'", ", ".join(sorted(extra)))
        _warned_extra_users = True
    return {_ADMIN_USER: admin}


def save_users(users: dict):
    """Benutzer in users.json speichern (atomar)"""
    tmp = USERS_PATH.with_suffix('.tmp')
    with open(tmp, 'w') as f:
        json.dump(users, f, indent=2)
    os.chmod(tmp, 0o600)
    os.replace(tmp, USERS_PATH)


# --------------------------------------------------------------------------
# Web UI / Management-API
# --------------------------------------------------------------------------

# build_web_app liegt in webapp.py (Modularisierung, Phase 7).
# Re-Export, damit bestehende Importe (z.B. tests/test_gateway.py)
# weiterhin "from gateway import build_web_app" verwenden können.
from webapp import build_web_app, WEB_UI  # noqa: F401


# --------------------------------------------------------------------------
# Entrypoint
# --------------------------------------------------------------------------

async def main():
    from config import load; config = load()
    # Fail-closed: mcp_token generieren wenn nicht gesetzt ODER ein
    # bekannter Platzhalter/zu kurz ist (nicht loggen — Secrets-Leak).
    # load() generiert bereits; hier zusätzlich für direkt erzeugte Configs.
    if is_placeholder_token(config.mcp_token):
        config.mcp_token = secrets.token_urlsafe(32)
        from config import save; save(config)
        log.info("generated mcp_token (stored in config.json)")
    
    # Bootstrap: users.json erstellen wenn nicht vorhanden.
    # Zufälliges Einmalpasswort, EINMAL ins Log (ausdrückliche Ausnahme
    # von "keine Secrets loggen") und must_change_password=true.
    users = load_users()
    if not users:
        bootstrap_password = secrets.token_urlsafe(12)
        users[_ADMIN_USER] = {
            "password_hash": hash_password(bootstrap_password),
            "must_change_password": True,
        }
        save_users(users)
        log.warning("Bootstrap-Benutzer 'admin' angelegt — Einmalpasswort: %s "
                    "(bitte sofort ändern; wird nicht erneut angezeigt)", bootstrap_password)
    
    # LLM-API-Keys migrieren: vorhandene Klartext-Keys in agent_settings.db
    # idempotent verschlüsseln (nur wenn AGENT_SECRET_KEY gesetzt und gültig).
    # Kein stiller Klartext-Fallback; Fehler wird geloggt, der Start
    # wird nicht abgebrochen (Daten bleiben erhalten).
    try:
        import agent_settings
        n = agent_settings.migrate_plaintext_api_keys()
        if n:
            log.info("%d Klartext-LLM-API-Key(s) verschlüsselt (agent_settings.db)", n)
    except agent_settings.SecretKeyError as e:
        log.warning("LLM-API-Key-Migration übersprungen: %s", e)
    
    gateway = Gateway(config)
    gateway._mcp_nets = []  # wird von MCPApp.__init__ befüllt
    gateway.load_tool_state()

    # connect upstreams concurrently
    tasks = [gateway.connect_upstream(u) for u in config.upstreams if u.enabled]
    await asyncio.gather(*tasks)
    gateway.rebuild_direct_tools()
    log.info("gateway connected upstreams: %s",
             {n: up.status for n, up in gateway.upstreams.items()})
    log.info("webui: http://%s:%s", config.host, config.port)
    log.info("mcp endpoint: http://%s:%s/mcp", config.host, config.port)

    server = await build_mcp_server(gateway)
    app = build_web_app(gateway)
    
    # Warnung: trust_proxy ohne trusted_proxies — XFF wird ignoriert
    if gateway.config.trust_proxy and not gateway.config.trusted_proxies:
        log.warning("trust_proxy=true, aber 'trusted_proxies' ist leer — "
                    "X-Forwarded-For/-Host wird ignoriert (XFF-Spoofing-Schutz). "
                    "Bitte trusted_proxies in der Konfiguration setzen.")

    # Mount the MCP streamable-HTTP manager directly as an ASGI sub-app at /mcp
    from mcp.server.streamable_http_manager import StreamableHTTPSessionManager

    session_manager = StreamableHTTPSessionManager(
        app=server,
        json_response=True,
        stateless=True,
    )

    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def lifespan(_app):
        async with session_manager.run():
            yield
        # Cleanup-Task beim Shutdown abbrechen
        if hasattr(_app.state, 'cleanup_task'):
            _app.state.cleanup_task.cancel()
            try:
                await _app.state.cleanup_task
            except asyncio.CancelledError:
                pass

    app.router.lifespan_context = lifespan

    # Serve /mcp directly via a dedicated ASGI app (no Starlette route wrapping,
    # no redirect from /mcp to /mcp/ that mount() would produce).
    class MCPApp:
        def __init__(self):
            # Allowlist validieren: klare Fehlermeldung statt kryptischem ValueError
            gateway._mcp_nets = []
            for n in gateway.config.mcp_allowed_networks:
                try:
                    gateway._mcp_nets.append(ipaddress.ip_network(n, strict=False))
                except ValueError as e:
                    log.error("mcp_allowed_networks: ungültige CIDR '%s': %s", n, e)
                    raise SystemExit(f"mcp_allowed_networks: ungültige CIDR '{n}'") from e
            # trusted_proxies validieren (XFF nur von diesen Proxys)
            gateway._trusted_proxy_nets = []
            for n in gateway.config.trusted_proxies:
                try:
                    gateway._trusted_proxy_nets.append(ipaddress.ip_network(n, strict=False))
                except ValueError as e:
                    log.error("trusted_proxies: ungültige CIDR '%s': %s", n, e)
                    raise SystemExit(f"trusted_proxies: ungültige CIDR '{n}'") from e

        def _ip_ok(self, scope) -> bool:
            if not gateway._mcp_nets:
                return True
            client = scope.get('client')
            client_ip = None
            if client:
                try:
                    client_ip = ipaddress.ip_address(client[0])
                except ValueError:
                    client_ip = None
            # X-Forwarded-For nur wenn trust_proxy gesetzt UND der direkte
            # Client in trusted_proxies liegt (sonst XFF-Spoofing).
            if gateway.config.trust_proxy and getattr(gateway, '_trusted_proxy_nets', None) \
                    and client_ip and any(client_ip in n for n in gateway._trusted_proxy_nets):
                hdrs = dict(scope.get('headers', []))
                xff = hdrs.get(b'x-forwarded-for', b'').decode('utf-8', 'replace')
                if xff:
                    # XFF-Liste von RECHTS durchgehen: erste IP, die nicht
                    # in trusted_proxies liegt. Ungültige Einträge -> ablehnen.
                    entries = [e.strip() for e in xff.split(',')]
                    for ip_str in reversed(entries):
                        try:
                            ip = ipaddress.ip_address(ip_str)
                        except ValueError:
                            return False  # ungültiger Eintrag -> ablehnen
                        if not any(ip in n for n in gateway._trusted_proxy_nets):
                            return any(ip in n for n in gateway._mcp_nets)
                    # Alle Einträge sind vertrauenswürdige Proxys: direkt
                    # Client-IP verwenden (kein echter Client-Wert im Header)
            # Fallback: Client-IP aus scope
            if client_ip is None:
                return False
            return any(client_ip in n for n in gateway._mcp_nets)

        async def _deny(self, send):
            # Bewusst 404 statt 401/403: ein 401 würde bei Clients Discovery auslösen,
            # und 404 verrät Scannern nichts.
            await send({'type': 'http.response.start', 'status': 404,
                        'headers': [[b'content-type', b'application/json']]})
            await send({'type': 'http.response.body', 'body': b'{"error":"not_found"}'})

        async def __call__(self, scope, receive, send):
            if scope['type'] != 'http':
                raise RuntimeError('MCP endpoint only supports HTTP')

            # 1. IP-Allowlist (leer = deaktiviert)
            if not self._ip_ok(scope):
                return await self._deny(send)

            # 2. Auth: Bearer-Header ODER Token im Pfad (/mcp/<token>)
            # Prüft gegen Main-Token UND Profil-Tokens
            hdrs = dict(scope.get('headers', []))
            auth = hdrs.get(b'authorization', b'').decode('utf-8', 'replace')
            bearer = auth[7:].encode() if auth.startswith('Bearer ') else b''
            path = scope.get('path', '').rstrip('/')
            path_token = path[len('/mcp/'):].encode() if path.startswith('/mcp/') else b''
            
            # Token ermitteln (Bearer oder Pfad)
            token = bearer.decode('utf-8', 'replace') if bearer else path_token.decode('utf-8', 'replace')
            
            # Gegen Main-Token und Profil-Tokens prüfen
            main_token = gateway.config.mcp_token.encode()
            is_valid = False
            if token:
                # Main-Token?
                if hmac.compare_digest(token.encode(), main_token):
                    is_valid = True
                # Profil-Token?
                else:
                    profile = gateway.profile_for_token(token)
                    if profile is not None:
                        is_valid = True
            
            if not is_valid:
                # Fehlgeschlagene MCP-Auth loggen (Audit, kind=security, mit
                # Client-IP für das Rate-Limit) — nur Fingerprint, kein Klartext-Token
                fingerprint = hashlib.sha256(token.encode()).hexdigest()[:12] if token else ""
                client_ip = scope['client'][0] if scope.get('client') else ""
                gateway.audit("mcp_auth_failed", "", {"fingerprint": fingerprint}, False,
                              "invalid token", kind="security", client_ip=client_ip)
                return await self._deny(send)

            # 3. Token nicht an den SDK-Handler weiterreichen
            scope = dict(scope)
            scope['path'] = '/mcp'
            scope['raw_path'] = b'/mcp'

            # 4. Accept-Header normalisieren (das SDK verlangt beide Typen)
            acc = hdrs.get(b'accept', b'').decode('utf-8', 'replace')
            if 'application/json' not in acc or 'text/event-stream' not in acc:
                scope['headers'] = [(k, v) for k, v in scope['headers'] if k != b'accept'] \
                                   + [(b'accept', b'application/json, text/event-stream')]

            # 5. Aktuelles Token für Profil-Filter im Context setzen
            token = bearer.decode('utf-8', 'replace') if bearer else path_token.decode('utf-8', 'replace')
            tok_var = _MCP_TOKEN.set(token)
            try:
                await session_manager.handle_request(scope, receive, send)
            finally:
                _MCP_TOKEN.reset(tok_var)

    mcp_app = MCPApp()

    # Wrap the whole Starlette app so /mcp goes to the MCP handler directly
    original_app = app

    class Router:
        async def __call__(self, scope, receive, send):
            if scope['type'] == 'http':
                path = scope.get('path', '').rstrip('/')
                
                if path == '/mcp' or path.startswith('/mcp/'):
                    await mcp_app(scope, receive, send)
                else:
                    await original_app(scope, receive, send)
            else:
                await original_app(scope, receive, send)

    router = Router()
    
    uvicorn_config = uvicorn.Config(router, host=config.host, port=config.port,
                                    log_level="info", access_log=False,
                                    proxy_headers=False)  # nur trusted_proxies gilt
    srv = uvicorn.Server(uvicorn_config)
    try:
        await srv.serve()
    finally:
        await gateway.disconnect_all()
        await gateway.shutdown_audit()


# Globale Referenz auf die Gateway-Instanz (für audit_admin)
_gateway_instance = None


def audit_admin(action: str, target: str, old=None, new=None) -> None:
    """Audit-Eintrag für Admin-Aktionen schreiben.
    
    kind="admin", mit Redaction für sensible Felder.
    """
    global _gateway_instance
    if _gateway_instance is None:
        log.warning("audit_admin aufgerufen, aber Gateway-Instanz nicht verfügbar")
        return
    
    # Redaction: sensible Felder in old/new maskieren
    SENSITIVE_PATTERNS = ('password', 'passwd', 'secret', 'token', 'api_key', 'apikey', 'authorization', 'credential')
    
    def redact_value(v):
        if v is None:
            return None
        if isinstance(v, dict):
            result = {}
            for k, val in v.items():
                kl = str(k).lower()
                if any(p in kl for p in SENSITIVE_PATTERNS) or kl == 'key':
                    result[k] = '***'
                else:
                    result[k] = redact_value(val)
            return result
        if isinstance(v, list):
            return [redact_value(item) for item in v]
        # Für Strings: prüfen ob sie wie ein Token aussehen
        if isinstance(v, str):
            # Einfache Heuristik: wenn der String lang ist und keine Leerzeichen enthält
            if len(v) > 10 and ' ' not in v:
                return '***'
        return v
    
    redacted_old = redact_value(old)
    redacted_new = redact_value(new)
    
    entry = {
        "ts": time.time(),
        "kind": "admin",
        "action": action,
        "target": target,
        "old": redacted_old,
        "new": redacted_new,
    }
    
    # Eintrag in die Queue schreiben
    _gateway_instance._audit_queue.put(entry)


if __name__ == "__main__":
    asyncio.run(main())
