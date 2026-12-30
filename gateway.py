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
from audit import (AuditMixin, audit_admin, audit_admin_for,
                   aggregate_audit, _audit_files, _SECURITY_TOOLS,
                   audit_log, _audit_handler)


def _current_profile(gateway: "Gateway") -> dict | None:
    """Profil des aktuellen MCP-Clients (aus Token im Context)."""
    return gateway.profile_for_token(_MCP_TOKEN.get())


def _current_profile_name(gateway: "Gateway") -> str:
    """Profilname des aktuellen MCP-Clients; 'main' ohne Profil."""
    p = _current_profile(gateway)
    if p is None:
        return "main"
    # MCPProfile trägt den Namen direkt als Feld.
    return getattr(p, "name", "?") or "?"


from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client
from mcp.types import Tool as MCPTool
import mcp.types as types

# Module (Modularisierung). Die lokalen Implementationen in dieser Datei
# sind maßgeblich; die Parallel-Implementationen auth.py/metrics.py/
# upstream.py wurden entfernt.
from config import GatewayConfig, UpstreamConfig, MCPProfile, load_json_tolerant, is_placeholder_token
from mcp_server import build_mcp_server, META_TOOL_NAMES

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("mcp-gateway")


BASE_DIR = Path(__file__).parent
def _get_config_path() -> Path:
    return Path(os.environ.get("MCP_GATEWAY_CONFIG", BASE_DIR / "config.json"))

CONFIG_PATH = _get_config_path()
# AUDIT_PATH: bleibt in gateway.py definiert (Tests patchen
# gateway.AUDIT_PATH); audit.py liest den Wert zur Laufzeit hierher.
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


# Interner Skill-Server: protected, nicht löschbar/umbenennbar/deaktivierbar
INTERNAL_SKILL_SERVER = "internal-skills"


class Gateway(AuditMixin):
    def __init__(self, config: GatewayConfig):
        self.config = config
        self.upstreams: dict[str, Upstream] = {}
        self.direct_tools: dict[str, tuple[str, MCPTool]] = {}  # exposed name -> (upstream, tool)
        # Audit-Queue + Hintergrund-Writer. Die Queue ist begrenzt
        # (maxsize): bei Überlauf wird der Eintrag verworfen und gezählt,
        # statt den Event-Loop zu blockieren oder Speicher zu sprengen.
        self._audit_queue: queue.Queue = queue.Queue(maxsize=1000)
        self._audit_dropped = 0
        self._audit_writer_task: asyncio.Task | None = None
        # Rate-Limit-Daten für Security-Events: ip -> {count, window_start, suppressed}
        self._security_rate: dict[str, dict] = {}
        # Hinweis: MCP-Server läuft im Stateless-Modus (stateless=True).
        # Server->Client-Notifications (tools/list_changed) sind im
        # Stateless-Modus nicht möglich — der Client ruft tools/list
        # erneut auf, um Tool-Änderungen zu sehen.
        # Phase 2: Internen Skill-Server in jedes Profil aufnehmen
        self._ensure_internal_skill_server()

    # -- internal skill server (Phase 2) --------------------------------

    def _ensure_internal_skill_server(self) -> None:
        """Stellt sicher, dass der interne Skill-Server in jedem Profil
        als Upstream-Eintrag vorhanden ist (protected).

        Der interne Skill-Server ist nicht als normaler Upstream konfiguriert,
        sondern wird automatisch in jedes Profil aufgenommen. Er kann nicht
        gelöscht, umbenannt oder deaktiviert werden.
        """
        for mp in self.config.mcp_profiles:
            if INTERNAL_SKILL_SERVER not in mp.upstreams:
                mp.upstreams.append(INTERNAL_SKILL_SERVER)

    def is_internal_skill_server(self, name: str) -> bool:
        """Prüft, ob ein Name der interne Skill-Server ist."""
        return name == INTERNAL_SKILL_SERVER

    # -- profile access control -----------------------------------------

    def profile_for_token(self, token: str) -> "MCPProfile | None":
        """MCPProfile für einen MCP-Bearer-Token. Main-Token = None (kein Profil).

        Sucht den Token in config.mcp_profiles (eine Liste). Der
        Token-Vergleich ist konstant-zeitig (hmac.compare_digest) und
        läuft über alle Profile ohne Early-Exit (kein Timing-Leak).
        """
        if not token:
            return None
        found = None
        for mp in self.config.mcp_profiles:
            stored = mp.token or ""
            if stored and hmac.compare_digest(token.encode("utf-8"), stored.encode("utf-8")):
                found = mp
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
          Listeneintrag übereinstimmen (commonpath-Prüfung gegen Symlink-Umgehungen).
        - Alternativ: Skriptpfad aus stdio_script_dir (absolute Skriptpfade,
          commonpath-Prüfung gegen Pfad-Umgehungen wie ../../../).
        - Verbotene Interpreter-Flags (-c, -m, -e, --eval, -p, --print,
          -r, --require, --import, --loader, --inspect*) in args,
          auch angehängt (-cX, -eX, -mX, -pX, -rX), mit = (--eval=X) und
          gebündelt (-Ic). Legitime Argumente wie --port=1234 bleiben erlaubt.
        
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
        
        # Symlink-Umgehungen abweisen: realpath muss in einem der erlaubten
        # Verzeichnisse liegen (commonpath-Prüfung)
        matched = False
        for entry in allowed:
            entry = str(entry)
            if not entry.startswith('/'):
                continue  # ungültiger Listeneintrag (nicht absolut) — ignorieren
            entry_real = os.path.realpath(entry)
            # commonpath: beide Pfade müssen im selben Verzeichnis liegen
            try:
                common = os.path.commonpath([real, entry_real])
            except ValueError:
                continue  # unterschiedliche Laufwerke oder leerer Pfad
            # Der echte Pfad muss mit dem Listeneintrag übereinstimmen oder
            # in einem Unterverzeichnis davon liegen
            if real == entry_real or real.startswith(entry_real + os.sep):
                if os.path.exists(entry):
                    matched = True
                    break
        
        if not matched:
            # Alternative: Skriptpfad aus stdio_script_dir
            script_dir = str(getattr(self.config, "stdio_script_dir", "") or "")
            if script_dir:
                script_dir_real = os.path.realpath(script_dir)
                # commonpath-Prüfung: command muss in script_dir liegen
                # (nicht ausserhalb durch ../../../ oder Symlinks)
                try:
                    common = os.path.commonpath([real, script_dir_real])
                except ValueError:
                    common = ""
                if common == script_dir_real and real != script_dir_real:
                    if not os.path.exists(command):
                        raise ValueError(f"stdio script does not exist: {command}")
                    matched = True
        
        if not matched:
            raise ValueError(f"stdio command not in stdio_allowed_commands: {command}")
        
        # Verbotene Interpreter-Flags in args
        # Auch angehängt (-cX, -eX, -mX, -pX, -rX), mit = (--eval=X) und
        # gebündelt (-Ic) abweisen. Legitime Argumente wie --port=1234 bleiben erlaubt.
        for arg in args:
            # Exakte Übereinstimmung mit verbotenen Flags
            if arg in self._FORBIDDEN_INTERPRETER_FLAGS:
                raise ValueError(f"stdio argument contains forbidden interpreter flag: {arg}")
            # Angehängte Flags: -cCODE, -eCODE, -mCODE, -pCODE, -rCODE
            # (nur ein einzelner Buchstabe am Anfang, gefolgt von Code)
            if len(arg) > 2 and arg[0] == '-' and arg[1] in ('c', 'e', 'm', 'p', 'r') and not arg.startswith('--'):
                raise ValueError(f"stdio argument contains forbidden interpreter flag: {arg}")
            # Flags mit =: --eval=CODE, --print=CODE, etc.
            # Nur wenn der Flag-Teil ein verbotenes Flag ist
            if '=' in arg and arg.startswith('--'):
                flag_part = arg.split('=', 1)[0]
                if flag_part in self._FORBIDDEN_INTERPRETER_FLAGS:
                    raise ValueError(f"stdio argument contains forbidden interpreter flag: {arg}")
            # Gebündelte Flags: -Ic, -Ie, etc. (Inspector-Flags mit Buchstabe)
            # -I ist ein Inspector-Flag, das mit verbotenen Buchstaben kombiniert werden kann
            if arg.startswith('-I') and len(arg) > 2:
                # Prüfe, ob ein verbotener Buchstabe enthalten ist
                for i in range(2, len(arg)):
                    if arg[i] in ('c', 'e', 'm', 'p', 'r'):
                        raise ValueError(f"stdio argument contains forbidden interpreter flag: {arg}")
            if arg.startswith(self._FORBIDDEN_FLAG_PREFIXES):
                raise ValueError(f"stdio argument contains forbidden interpreter flag: {arg}")
    
    def _validate_tool_name(self, name: str) -> None:
        """Tool-Name validieren: ≤ 64 Zeichen, nur erlaubte Sonderzeichen."""
        if len(name) > 64:
            raise ValueError(f"tool name too long (max 64): {name}")
        if not re.match(r'^[A-Za-z0-9_-]+$', name):
            raise ValueError(f"tool name contains invalid characters: {name}")

    def tool_allowed(self, profile: "MCPProfile | None", exposed_name: str, upstream: str,
                     *, tool_name: str | None = None, direct: bool = True) -> bool:
        """Prüft, ob ein Tool für ein MCP-Profil erlaubt ist.

        Verbindliche Berechtigungspriorität (Schritt 4):
          1. Upstream-Allowlist: upstream nicht in profile.upstreams → ablehnen.
             (active darf niemals einen nicht freigegebenen Upstream öffnen.)
          2. tool_states: disabled → ablehnen; search bei direct → ablehnen;
             active → erlauben (gewinnt gegenüber deny/allow-Mustern).
          3. deny-Muster: Treffer → ablehnen.
          4. deny_all: nur bei passendem allow-Muster erlaubt.
          5. allow leer (und deny_all aus) → erlaubt.
          6. allow-Muster: mindestens ein Treffer nötig.

        Muster werden gegen ALLE Namensformen geprüft:
          roher Name, präfixierter Name, "upstream:roh", "upstream:präfixiert".

        profile=None: wird abgelehnt (Schritt 9: kein anonymer oder
        unprofilierter Zugriff — jeder Token gehört genau einem MCPProfile).

        direct=True bedeutet Aufruf als direktes Tool; direct=False
        (search_tools/execute_tool) erlaubt auch Tools im Zustand "search".
        """
        # Schritt 9: kein anonymer/unprofilierter Zugriff.
        if profile is None:
            return False
        # 1. Upstream-Allowlist (hat immer Vorrang)
        if upstream not in (profile.upstreams or []):
            return False
        # 2. Expliziter Tool-Zustand (Gewinn über Muster)
        raw = tool_name or exposed_name
        state = (profile.tool_states or {}).get(f"{upstream}:{raw}")
        if state == "disabled":
            return False
        if state == "search" and direct:
            return False
        if state == "active":
            return True
        # 3./4./5./6. Muster gegen alle Namensformen
        prefix = ""
        up_obj = self.upstreams.get(upstream)
        if up_obj is not None:
            prefix = up_obj.config.tool_prefix or ""
        prefixed = f"{prefix}{raw}" if prefix else raw
        names = {raw, prefixed, f"{upstream}:{raw}", f"{upstream}:{prefixed}"}

        for p in (profile.deny or []):
            if any(self._pattern_matches(p, n) for n in names):
                return False
        allow = profile.allow or []
        if profile.deny_all:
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

    def _rename_profile_refs(self, old_name: str, new_name: str) -> None:
        """Referenzen eines Profils beim Umbenennen mitziehen.

        Der Profilname selbst ist in MCPProfile.name bereits umgestellt;
        hier werden nur externe Referenzen nachgezogen (z. B. Audit-Log
        ist nicht umbenennbar — keine Aktion nötig). Die Methode existiert
        als Haken für spätere Schritte (Default-Profil, Statistik).
        """
        pass

    def _rename_upstream_refs(self, old_name: str, new_name: str) -> None:
        """Referenzen eines Upstreams beim Umbenennen mitziehen.

        - tool_state.json: Eintrag des alten Namens auf den neuen Namen
        - MCPProfile: upstreams (Allowlist), tool_states-Keys
          ("upstream:tool") und skill_server umschreiben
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
        # MCPProfile-Referenzen
        for mp in self.config.mcp_profiles:
            mp.upstreams = [new_name if s == old_name else s for s in mp.upstreams]
            states = mp.tool_states or {}
            new_states = {}
            for key, val in states.items():
                if key.startswith(f"{old_name}:"):
                    new_states[f"{new_name}:{key[len(old_name) + 1:]}"] = val
                else:
                    new_states[key] = val
            mp.tool_states = new_states
            if mp.skill_server == old_name:
                mp.skill_server = new_name

    def _cleanup_upstream_refs(self, name: str) -> None:
        """Referenzen eines gelöschten Upstreams entfernen.

        - tool_state.json: Eintrag des Upstreams löschen
        - MCPProfile: upstreams (Allowlist), tool_states-Keys
          ("upstream:tool") und skill_server des Upstreams entfernen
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
        # MCPProfile-Referenzen
        prefix = f"{name}:"
        for mp in self.config.mcp_profiles:
            mp.upstreams = [s for s in mp.upstreams if s != name]
            mp.tool_states = {
                k: v for k, v in (mp.tool_states or {}).items() if not k.startswith(prefix)
            }
            if mp.skill_server == name:
                mp.skill_server = ""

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


# Aktive UI-Sessions und Benutzer-/Passwort-Funktionen liegen in
# auth_store.py (T10-Modularisierung). Re-Import, damit bestehende
# Aufrufer und Tests (z.B. gateway._ACTIVE_SESSIONS) unverändert bleiben.
from auth_store import (hash_password, verify_password,
                        needs_hash_migration, load_users, save_users,
                        _ADMIN_USER, _ACTIVE_SESSIONS, _SESSION_USER)


def _prom_escape(s: str) -> str:
    """Label-Werte für Prometheus escapen (\\, \", \n)."""
    return str(s).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


# PBKDF2_ITERATIONS bleibt hier definiert (Tests patchen
# gateway.PBKDF2_ITERATIONS); auth_store liest den Wert zur Laufzeit.
PBKDF2_ITERATIONS = 600000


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

    # Globale Referenz für audit_admin() (Admin-Aktions-Protokollierung).
    # Fallback für Aufrufe ohne Request-Kontext; die Router holen ihr
    # Gateway per Dependency Injection aus app.state (routes/common.py).
    global _gateway_instance
    _gateway_instance = gateway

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
            # Prüft gegen Profil-Tokens (Schritt 9: kein Main-Token-Fallback)
            hdrs = dict(scope.get('headers', []))
            auth = hdrs.get(b'authorization', b'').decode('utf-8', 'replace')
            bearer = auth[7:].encode() if auth.startswith('Bearer ') else b''
            path = scope.get('path', '').rstrip('/')
            path_token = path[len('/mcp/'):].encode() if path.startswith('/mcp/') else b''
            
            # Token ermitteln (Bearer oder Pfad)
            token = bearer.decode('utf-8', 'replace') if bearer else path_token.decode('utf-8', 'replace')
            
            # Gegen Profil-Tokens prüfen (Schritt 9: kein globaler
            # Main-Token-Fallback, kein anonymer Zugriff).
            is_valid = False
            if token:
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


if __name__ == "__main__":
    asyncio.run(main())
