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
class NavProfile:
    """Nav-Profil: Auswahl der Upstreams + LLM-Zuordnung für Chat/Analyse.

    Getrennt von den App-Profilen (config.profiles mit allow/deny/token),
    die unverändert bleiben.
    """
    name: str
    upstreams: list[str] = field(default_factory=list)  # Namen bekannter Upstreams
    chat_profile_id: int | None = None   # LLM-Profil für den Chat (support-Modus)
    analysis_profile_id: int | None = None  # LLM-Profil für die Analyse (optimizer-Modus)
    tool_states: dict[str, str] = field(default_factory=dict)  # "upstream:tool" -> active|search|disabled
    icon: str = "i-star"                 # Symbol-ID aus dem Icon-Sprite (web_ui.html)
    system_prompt: str = ""              # Systemprompt für den Chat dieses Profils
    skill_server: str = ""               # Skill-Server (Upstream-Name) — Grundlage für den Optimierer


@dataclass
class GatewayConfig:
    """Gesamtkonfiguration des Gateways."""
    host: str = "0.0.0.0"
    port: int = 8765
    upstreams: list[UpstreamConfig] = field(default_factory=list)
    mcp_token: str = ""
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
    profiles: dict[str, dict[str, Any]] = field(default_factory=dict)
    # Nav-Profiles (Navigation + LLM-Zuordnung), unabhängig von den
    # App-Profilen (profiles).
    nav_profiles: list[NavProfile] = field(default_factory=list)


def load() -> GatewayConfig:
    """Konfiguration aus Datei laden (robust: leer/defekt -> Default)."""
    data = load_json_tolerant(CONFIG_PATH, {})
    if not isinstance(data, dict):
        log.warning("config.json enthält kein Objekt — starte mit Default")
        data = {}
    
    cfg = GatewayConfig()
    cfg.host = data.get("host", "0.0.0.0")
    cfg.port = data.get("port", 8765)
    # Platzhalter-/zu kurze Tokens ablehnen und neu generieren
    # (einmal warnen, Wert wird nicht geloggt).
    # Das generierte Token wird sofort persistiert, damit es
    # bei Neustarts erhalten bleibt (nicht nur im Speicher).
    token = data.get("mcp_token", "")
    token_was_generated = False
    if is_placeholder_token(token):
        if token:
            log.warning("mcp_token ist ein bekannter Platzhalter oder zu kurz "
                        "(< %d Zeichen) — wird neu generiert", MIN_TOKEN_LENGTH)
        token = secrets.token_urlsafe(32)
        token_was_generated = True
    cfg.mcp_token = token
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
    cfg.profiles = data.get("profiles", {})

    # Nav-Profile: robust laden (defekte Einträge werden übersprungen).
    for np_data in data.get("nav_profiles", []) or []:
        if not isinstance(np_data, dict):
            continue
        name = str(np_data.get("name", "")).strip()
        if not name:
            continue
        upstreams = [str(u) for u in (np_data.get("upstreams") or [])]
        chat_pid = np_data.get("chat_profile_id")
        analysis_pid = np_data.get("analysis_profile_id")
        # Optionale Felder (Altbestand ohne diese Felder -> Defaults)
        tool_states_raw = np_data.get("tool_states") or {}
        tool_states = {str(k): str(v) for k, v in tool_states_raw.items()}
        icon = str(np_data.get("icon") or "").strip() or "i-star"
        system_prompt = str(np_data.get("system_prompt") or "")
        skill_server = str(np_data.get("skill_server") or "").strip()
        cfg.nav_profiles.append(NavProfile(
            name=name,
            upstreams=upstreams,
            chat_profile_id=int(chat_pid) if chat_pid is not None else None,
            analysis_profile_id=int(analysis_pid) if analysis_pid is not None else None,
            tool_states=tool_states,
            icon=icon,
            system_prompt=system_prompt,
            skill_server=skill_server,
        ))
    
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
        # mcp_token wird persistiert (das generierte Token uebersteht
        # Neustarts). Die GEPACKTE config.json enthaelt kein mcp_token —
        # es wird beim ersten Start generiert und hier ergaenzt.
        "mcp_token": cfg.mcp_token,
        "trust_proxy": cfg.trust_proxy,
        "mcp_allowed_networks": cfg.mcp_allowed_networks,
        "trusted_proxies": cfg.trusted_proxies,
        "stdio_allowed_commands": cfg.stdio_allowed_commands,
        "stdio_script_dir": cfg.stdio_script_dir,
        "audit_rate_limit_per_minute": cfg.audit_rate_limit_per_minute,
        "metrics_token": cfg.metrics_token,
        "keepalive_interval": cfg.keepalive_interval,
        "tool_call_timeout": cfg.tool_call_timeout,
        "profiles": cfg.profiles,
        "nav_profiles": [
            {
                "name": np.name,
                "upstreams": np.upstreams,
                "chat_profile_id": np.chat_profile_id,
                "analysis_profile_id": np.analysis_profile_id,
                "tool_states": np.tool_states,
                "icon": np.icon,
                "system_prompt": np.system_prompt,
                "skill_server": np.skill_server,
            }
            for np in cfg.nav_profiles
        ],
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
