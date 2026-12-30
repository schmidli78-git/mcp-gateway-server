"""Konfiguration: Laden, Speichern, Datenklassen."""
import json
import logging
import os
import secrets
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

log = logging.getLogger("mcp-gateway.config")

BASE_DIR = Path(__file__).parent

# Mindestlänge für Tokens (Platzhalter wie "changeme" oder "original-token"
# sind kürzer und werden beim Start abgelehnt + neu generiert).
MIN_TOKEN_LENGTH = 24
# Bekannte Platzhalter-Tokens, die niemals akzeptiert werden.
_PLACEHOLDER_TOKENS = frozenset({"original-token", "changeme"})


def is_placeholder_token(token: str) -> bool:
    """True, wenn ein Token ein bekannter Platzhalter ist oder zu kurz.

    Platzhalter: "original-token", "changeme", leer oder kürzer als
    MIN_TOKEN_LENGTH Zeichen. Der Wert wird NIEMALS geloggt.
    """
    if not token or len(token) < MIN_TOKEN_LENGTH:
        return True
    return token.strip().lower() in _PLACEHOLDER_TOKENS


def _quarantine_broken(path: Path) -> None:
    """Defekte Datei als *.broken sichern (Best effort)."""
    try:
        shutil.copy2(path, path.with_suffix(path.suffix + ".broken"))
    except Exception as e:
        log.warning("konnte defekte Datei %s nicht sichern: %s", path, e)


def load_json_tolerant(path: Path, default: Any) -> Any:
    """JSON-Datei robust laden.

    - Datei fehlt oder ist leer  -> default (kein Fehler)
    - Datei ist defekt (kein gültiges JSON) -> Datei als *.broken sichern,
      Warnung loggen, mit default weitermachen (Start wird nicht abgebrochen).
    """
    if not path.exists():
        return default
    try:
        raw = path.read_text()
        if not raw.strip():
            return default
        return json.loads(raw)
    except Exception as e:
        log.warning("%s ist defekt (%s) — als %s.broken gesichert, starte mit Default",
                    path.name, e, path.name)
        _quarantine_broken(path)
        return default


def _get_config_path() -> Path:
    """Konfigurationspfad aus Umgebungsvariable oder Standard."""
    return Path(os.environ.get("MCP_GATEWAY_CONFIG", BASE_DIR / "config.json"))


CONFIG_PATH = _get_config_path()


@dataclass
class UpstreamConfig:
    """Konfiguration eines Upstreams."""
    name: str
    transport: str  # "streamable_http" or "stdio"
    url: str | None = None
    command: str | None = None
    args: list[str] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)
    enabled: bool = True
    expose_direct: bool = True
    tool_prefix: str = ""
    disabled_tools: list[str] = field(default_factory=list)
    search_tools: list[str] = field(default_factory=list)
    reconnect: bool = True
    reconnect_max_attempts: int = 5
    reconnect_base_delay: float = 2.0
    reconnect_slow_delay: float = 60.0
    token: str | None = None
    git_repo: str = ""  # Git-Repo-URL des Servers (wird in der Server-Box angezeigt)


@dataclass
class MCPProfile:
    """Einheitliches MCP-Profil (ersetzt NavProfile und das alte App-Profil-Dict).

    Vereinigt beide bisherigen Modelle:
    - Zugriffskontrolle: allow/deny/deny_all, tool_states, upstreams (Allowlist)
    - Navigation/LLM: chat_profile_id, analysis_profile_id, icon
    - Verbindung: token (MCP-Token für /mcp/<token>)
    - Beschreibung: description, system_prompt, skill_server

    Vollständig serialisierbar (see to_dict/from_dict).
    """
    name: str
    description: str = ""                # Freie Beschreibung (max. 200 Zeichen)
    upstreams: list[str] = field(default_factory=list)  # Allowlist bekannter Upstreams
    allow: list[str] = field(default_factory=list)      # Glob-Muster für erlaubte Tools
    deny: list[str] = field(default_factory=list)       # Glob-Muster für verbotene Tools
    deny_all: bool = False                                 # Nur allow-Liste wirksam
    tool_states: dict[str, str] = field(default_factory=dict)  # "upstream:tool" -> active|search|disabled
    skill_states: dict[str, str] = field(default_factory=dict)  # "skill-name" -> enabled|disabled (Phase 2)
    icon: str = "i-star"                 # Symbol-ID aus dem Icon-Sprite (web_ui.html)
    system_prompt: str = ""              # Systemprompt für den Chat (max. 8000 Zeichen)
    skill_server: str = ""               # Skill-Server (Upstream-Name) — Grundlage für den Optimierer
    chat_profile_id: int | None = None   # LLM-Profil für den Chat (support-Modus)
    analysis_profile_id: int | None = None  # LLM-Profil für die Analyse (optimizer-Modus)
    token: str = ""                      # MCP-Token für /mcp/<token> (leer = kein Token)
    is_default: bool = False             # Default-Profil: nicht umbenennbar/löschbar

    def to_dict(self) -> dict:
        """Vollständige Serialisierung (alle Felder)."""
        return {
            "name": self.name,
            "description": self.description,
            "upstreams": list(self.upstreams),
            "allow": list(self.allow),
            "deny": list(self.deny),
            "deny_all": self.deny_all,
            "tool_states": dict(self.tool_states),
            "skill_states": dict(self.skill_states),
            "icon": self.icon,
            "system_prompt": self.system_prompt,
            "skill_server": self.skill_server,
            "chat_profile_id": self.chat_profile_id,
            "analysis_profile_id": self.analysis_profile_id,
            "token": self.token,
            "is_default": self.is_default,
        }

    @staticmethod
    def from_dict(data: dict) -> "MCPProfile":
        """Deserialisierung aus Dict (robust: fehlende Felder -> Defaults)."""
        return MCPProfile(
            name=str(data.get("name", "")).strip(),
            description=str(data.get("description") or "")[:200],
            upstreams=[str(u) for u in (data.get("upstreams") or [])],
            allow=[str(a) for a in (data.get("allow") or [])],
            deny=[str(d) for d in (data.get("deny") or [])],
            deny_all=bool(data.get("deny_all", False)),
            tool_states={str(k): str(v) for k, v in (data.get("tool_states") or {}).items()},
            skill_states={str(k): str(v) for k, v in (data.get("skill_states") or {}).items()},
            icon=str(data.get("icon") or "").strip() or "i-star",
            system_prompt=str(data.get("system_prompt") or "")[:8000],
            skill_server=str(data.get("skill_server") or "").strip(),
            chat_profile_id=int(data["chat_profile_id"]) if data.get("chat_profile_id") is not None else None,
            analysis_profile_id=int(data["analysis_profile_id"]) if data.get("analysis_profile_id") is not None else None,
            token=str(data.get("token") or "").strip(),
            is_default=bool(data.get("is_default", False)),
        )


@dataclass
class GatewayConfig:
    """Gesamtkonfiguration des Gateways."""
    host: str = "0.0.0.0"
    port: int = 8765
    upstreams: list[UpstreamConfig] = field(default_factory=list)
    trust_proxy: bool = False
    mcp_allowed_networks: list[str] = field(default_factory=list)
    # CIDR-Netze von Reverse-Proxys, deren X-Forwarded-For/-Host vertraut wird.
    # Leer = XFF/XFH wird ignoriert (auch wenn trust_proxy=true).
    trusted_proxies: list[str] = field(default_factory=list)
    # Allowlist für stdio-Upstreams: absolute Pfade zu Executables.
    # Leer = stdio-Upstreams komplett deaktiviert (Fail-closed).
    stdio_allowed_commands: list[str] = field(default_factory=list)
    # Optional: Verzeichnis, aus dem stdio-Skriptpfade stammen dürfen.
    stdio_script_dir: str = ""
    # Rate-Limit für Security-Audit-Events pro Client-IP (Einträge/Minute).
    audit_rate_limit_per_minute: int = 10
    metrics_token: str = ""
    keepalive_interval: float = 30.0
    tool_call_timeout: float = 60.0  # Timeout für Tool-Aufrufe (Sekunden)
    # Einheitliche MCP-Profile (ersetzt profiles + nav_profiles).
    mcp_profiles: list[MCPProfile] = field(default_factory=list)


def load() -> GatewayConfig:
    """Konfiguration aus Datei laden (robust: leer/defekt -> Default)."""
    data = load_json_tolerant(CONFIG_PATH, {})
    if not isinstance(data, dict):
        log.warning("config.json enthält kein Objekt — starte mit Default")
        data = {}
    
    cfg = GatewayConfig()
    cfg.host = data.get("host", "0.0.0.0")
    cfg.port = data.get("port", 8765)
    token_was_generated = False
    # metrics_token: auch generieren wenn leer/Platzhalter
    metrics_token = data.get("metrics_token", "")
    if is_placeholder_token(metrics_token):
        metrics_token = secrets.token_urlsafe(32)
        token_was_generated = True
    cfg.metrics_token = metrics_token
    # Hinweis: Ein etwa generiertes Token wird NICHT sofort persistiert.
    # save(cfg) muss erst am Ende von load() laufen, wenn der vollstaendige
    # Zustand (Upstreams, Profile, Sicherheitseinstellungen) geladen ist —
    # sonst wird eine vorhandene Konfiguration beim ersten Start ueberschrieben.
    cfg.trust_proxy = data.get("trust_proxy", False)
    cfg.mcp_allowed_networks = data.get("mcp_allowed_networks", [])
    cfg.trusted_proxies = data.get("trusted_proxies", [])
    cfg.stdio_allowed_commands = data.get("stdio_allowed_commands", [])
    cfg.stdio_script_dir = data.get("stdio_script_dir", "")
    cfg.audit_rate_limit_per_minute = int(data.get("audit_rate_limit_per_minute", 10))
    cfg.keepalive_interval = data.get("keepalive_interval", 30.0)
    cfg.tool_call_timeout = data.get("tool_call_timeout", 60.0)
    # MCP-Profile: robust laden (defekte Einträge werden übersprungen).
    for mp_data in data.get("mcp_profiles", []) or []:
        if not isinstance(mp_data, dict):
            continue
        name = str(mp_data.get("name", "")).strip()
        if not name:
            continue
        cfg.mcp_profiles.append(MCPProfile.from_dict(mp_data))

    for up_data in data.get("upstreams", []):
        up = UpstreamConfig(
            name=up_data["name"],
            transport=up_data["transport"],
            url=up_data.get("url"),
            command=up_data.get("command"),
            args=up_data.get("args", []),
            env=up_data.get("env", {}),
            enabled=up_data.get("enabled", True),
            expose_direct=up_data.get("expose_direct", True),
            tool_prefix=up_data.get("tool_prefix", ""),
            disabled_tools=up_data.get("disabled_tools", []),
            search_tools=up_data.get("search_tools", []),
            reconnect=up_data.get("reconnect", True),
            reconnect_max_attempts=up_data.get("reconnect_max_attempts", 5),
            reconnect_base_delay=up_data.get("reconnect_base_delay", 2.0),
            reconnect_slow_delay=up_data.get("reconnect_slow_delay", 60.0),
            token=up_data.get("token"),
            git_repo=up_data.get("git_repo", ""),
        )
        cfg.upstreams.append(up)

    # Default-Profil (Schritt 7): beim ersten Start automatisch anlegen.
    # - Sicher generiertes Token
    # - Alle bereits konfigurierten Upstreams (Allowlist)
    # - Existiert auch ohne konfigurierte Upstreams
    # - Nicht umbenennbar/löschbar (is_default=True)
    # - Normales MCP-Profil, kein Sonderweg bei der Authentifizierung
    if not any(mp.is_default for mp in cfg.mcp_profiles):
        cfg.mcp_profiles.insert(0, MCPProfile(
            name="Default",
            upstreams=[u.name for u in cfg.upstreams],
            token=secrets.token_urlsafe(24),
            is_default=True,
        ))
        token_was_generated = True  # Default-Profil persistieren

    # Wenn Tokens generiert wurden: einmalig den VOLLSTAENDIGEN Zustand
    # persistieren (alle Werte sind jetzt geladen).
    if token_was_generated:
        save(cfg)
    
    return cfg


def save(cfg: GatewayConfig) -> None:
    """Konfiguration atomar speichern."""
    data = {
        "host": cfg.host,
        "port": cfg.port,
        "trust_proxy": cfg.trust_proxy,
        "mcp_allowed_networks": cfg.mcp_allowed_networks,
        "trusted_proxies": cfg.trusted_proxies,
        "stdio_allowed_commands": cfg.stdio_allowed_commands,
        "stdio_script_dir": cfg.stdio_script_dir,
        "audit_rate_limit_per_minute": cfg.audit_rate_limit_per_minute,
        "metrics_token": cfg.metrics_token,
        "keepalive_interval": cfg.keepalive_interval,
        "tool_call_timeout": cfg.tool_call_timeout,
        "mcp_profiles": [mp.to_dict() for mp in cfg.mcp_profiles],
        "upstreams": [],
    }
    
    for up in cfg.upstreams:
        up_data = {
            "name": up.name,
            "transport": up.transport,
            "enabled": up.enabled,
            "expose_direct": up.expose_direct,
            "tool_prefix": up.tool_prefix,
            "disabled_tools": up.disabled_tools,
            "search_tools": up.search_tools,
            "reconnect": up.reconnect,
            "reconnect_max_attempts": up.reconnect_max_attempts,
            "reconnect_base_delay": up.reconnect_base_delay,
            "reconnect_slow_delay": up.reconnect_slow_delay,
        }
        if up.git_repo:
            up_data["git_repo"] = up.git_repo
        if up.url:
            up_data["url"] = up.url
        if up.command:
            up_data["command"] = up.command
            up_data["args"] = up.args
            if up.env:
                up_data["env"] = up.env
        if up.token:
            up_data["token"] = up.token
        
        # Leere Felder entfernen
        up_data = {k: v for k, v in up_data.items() if v is not None and v != [] and v != {}}
        data["upstreams"].append(up_data)
    
    # Atomic write
    tmp_path = CONFIG_PATH.with_suffix(".tmp")
    with open(tmp_path, "w") as f:
        json.dump(data, f, indent=2)
    os.chmod(tmp_path, 0o600)
    os.replace(tmp_path, CONFIG_PATH)
