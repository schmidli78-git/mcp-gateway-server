"""
Web UI und Management-API des MCP Gateways.

Ausgelagert aus gateway.py (Modularisierung, Phase 7). Enthält die
FastAPI-App mit Login/Session-Verwaltung, Upstream-, Tool-, Profil- und
Benutzer-Verwaltung sowie Statistik-/Audit-Endpunkte.

Wichtig: Dieses Modul darf NICHT aus gateway.py importieren (zirkulärer
Import). Shared-State (Pfade, Logger, _ACTIVE_SESSIONS) wird daher zur
Laufzeit über das gateway-Modul aufgelöst, damit Tests, die
gateway.USERS_PATH & Co. patchen, weiterhin wirken.
"""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import TYPE_CHECKING

from fastapi import FastAPI, Request

from mcp_server import GATEWAY_VERSION
import skills_agent

if TYPE_CHECKING:  # nur für Type-Annotationen — kein Laufzeit-Import
    from gateway import Gateway


# --------------------------------------------------------------------------
# Shared-State-Zugriff
#
# Pfade, Logger und _ACTIVE_SESSIONS werden zur Laufzeit über das
# gateway-Modul aufgelöst. Damit funktionieren die Tests weiterhin, die
# gateway.USERS_PATH / SESSION_PATH / TOOL_STATE_PATH / AUDIT_PATH patchen.
# Ein Import von gateway ist nicht möglich (zirkulärer Import), deshalb
# geschieht das lazy innerhalb von build_web_app().
# --------------------------------------------------------------------------


def _gw():
    """Das gateway-Modul (lazy, um den zirkulären Import zu vermeiden)."""
    import gateway as _gateway_module
    return _gateway_module


def _entry_level(entry: dict) -> str:
    """Level aus Audit-Eintrag ableiten: ok=True -> info, ok=False -> error."""
    if entry.get("ok", False):
        return "info"
    err = str(entry.get("error", "")).lower()
    if "timeout" in err or "warn" in err:
        return "warn"
    return "error"


def build_web_app(gateway: Gateway) -> FastAPI:
    """Erstellt die FastAPI-App mit allen Routern und Middleware.
    
    Die eigentliche Logik ist in routes/ ausgelagert. Diese Funktion
    setzt nur noch App, Middleware und Router zusammen.
    """
    app = FastAPI(title="MCP Gateway", version=GATEWAY_VERSION)
    
    # Gateway-Instanz an app.state haengen (Dependency Injection fuer die
    # Router; routes/common.py:get_gateway liefert sie pro App-Instanz).
    # Shared-State aus gateway.py (lazy, damit gepatchte Pfade wirken)
    _g = _gw()
    app.state.gateway = gateway
    
    # FastAPI-App-Referenz für routes.chat.set_app() setzen
    from routes.chat import set_app
    set_app(app)
    
    # Router aus routes/ importieren und registrieren
    from routes.auth import router as auth_router, _session_cleanup, _log_cleanup
    from routes.settings import router as settings_router
    from routes.upstreams import router as upstreams_router
    from routes.mcp_profiles import router as mcp_profiles_router
    from routes.agent import router as agent_router
    from routes.analysis import router as analysis_router
    from routes.chat import router as chat_router
    from routes.skills import router as skills_router
    from routes.overrides import router as overrides_router
    from routes.prompts import router as prompts_router
    from routes.users import router as users_router
    from routes.stats import router as stats_router
    from routes.static import router as static_router
    
    # Router registrieren (Reihenfolge wie in webapp.py)
    app.include_router(auth_router)
    app.include_router(settings_router)
    app.include_router(upstreams_router)
    app.include_router(mcp_profiles_router)
    app.include_router(agent_router)
    app.include_router(analysis_router)
    app.include_router(chat_router)
    app.include_router(skills_router)
    app.include_router(overrides_router)
    app.include_router(prompts_router)
    app.include_router(users_router)
    app.include_router(stats_router)
    app.include_router(static_router)
    
    # Skills-Agent: Ziel-Tools registrieren (exakt die, die der Support-Chat sieht)
    def _gateway_target_tools():
        out = []
        for exposed, (upstream_name, t) in gateway.direct_tools.items():
            out.append({
                "type": "function",
                "function": {
                    "name": exposed,
                    "description": t.description or "",
                    "parameters": _g.schema_of(t) or {},
                },
            })
        return out
    
    def _gateway_target_tool_pairs():
        """(exposed_name, upstream)-Paare fuer die Override-Freigabe (1a)."""
        return [(exposed, up_name) for exposed, (up_name, _t) in gateway.direct_tools.items()]
    
    _gateway_target_tools.upstream_pairs = _gateway_target_tool_pairs
    skills_agent.set_target_tools_provider(_gateway_target_tools)
    skills_agent.init_db()
    
    # Sessions und Login-Attempts zuruecksetzen (pro App-Instanz,
    # damit Tests nicht ueber App-Grenzen hinweg State teilen)
    from routes.auth import sessions, login_attempts, load_sessions
    sessions.clear()
    login_attempts.clear()
    load_sessions()

    # Middleware registrieren (Reihenfolge wie in der Original-webapp.py:
    # auth_middleware zuerst, security_headers zuletzt = aeussere Schicht)
    from routes.auth import make_auth_middleware
    app.middleware("http")(make_auth_middleware(gateway))

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        """Add security headers to all responses (zuletzt registriert = aeussere Schicht)"""
        response = await call_next(request)
        # Content-Security-Policy (ohne 'unsafe-inline' — keine Inline-Handler)
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self'; "
            "style-src 'self'; "
            "img-src 'self' data:; "
            "connect-src 'self'"
        )
        # X-Content-Type-Options
        response.headers["X-Content-Type-Options"] = "nosniff"
        # X-Frame-Options
        response.headers["X-Frame-Options"] = "DENY"
        return response
    
    # Session-Cleanup Task starten (Referenz an app.state für Shutdown).
    # Der Task wird bei App-Shutdown abgebrochen — sonst hängt der
    # Endless-Loop (sleep 300) den Prozess bei TestClient-Exit fest.
    #
    # Wichtig: build_web_app() läuft oft OHNE laufenden Event-Loop
    # (z.B. Tests, die TestClient nutzen). Die Tasks und der Shutdown-
    # Handler werden deshalb über lifespan IM Loop-Kontext gestartet.
    from contextlib import asynccontextmanager
    
    @asynccontextmanager
    async def _lifespan(_app):
        loop = asyncio.get_running_loop()
        _app.state.cleanup_task = loop.create_task(_session_cleanup())
        _app.state.log_cleanup_task = loop.create_task(_log_cleanup())
        yield
        for attr in ("cleanup_task", "log_cleanup_task"):
            task = getattr(_app.state, attr, None)
            if task is not None and not task.done():
                task.cancel()
                try:
                    await task
                except (asyncio.CancelledError, Exception):
                    pass
        # Audit-Writer sauber beenden: sonst blockiert der
        # Endless-Loop (to_thread(queue.get)) den Prozess-Exit,
        # weil das Threadpool auf den Writer wartet.
        await gateway.shutdown_audit()
    
    app.router.lifespan_context = _lifespan
    
    return app

# --------------------------------------------------------------------------
# Templates
# --------------------------------------------------------------------------

def load_template(name: str) -> str:
    """Template-Datei aus templates/ laden."""
    template_path = Path(__file__).parent / "templates" / name
    if template_path.exists():
        return template_path.read_text()
    raise FileNotFoundError(f"Template {name} not found")


LOGIN_HTML = load_template("login.html")
SETUP_HTML = load_template("setup.html")
WEB_UI = load_template("web_ui.html")
