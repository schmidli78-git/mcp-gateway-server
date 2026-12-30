"""Docker-MCP Prüfprototyp (Phase 1, Arbeitsschritt 2).

Eigenständiger Prototyp zur Erkennung und Prüfung der Docker-MCP-Umgebung.
Er unterscheidet die Zustände:
  - Docker MCP CLI fehlt
  - Docker MCP CLI ist nicht ausführbar
  - Docker MCP CLI funktioniert
  - Docker Engine ist nicht erreichbar
  - Docker Engine ist erreichbar
  - Berechtigungen fehlen
  - Docker MCP Toolkit ist einsatzbereit

Sicherheitsanforderungen:
  - Keine Shell-Ausführung mit shell=True
  - Argumente getrennt übergeben
  - Timeouts verwenden
  - Keine beliebigen Benutzereingaben ausführen
  - Keine Zugangsdaten protokollieren
"""
from __future__ import annotations

import os
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Optional

# ---------------------------------------------------------------------------
# Zustände
# ---------------------------------------------------------------------------

class CliState(Enum):
    """Zustand der Docker-MCP-CLI."""
    MISSING = "missing"                # CLI nicht gefunden
    NOT_EXECUTABLE = "not_executable"  # gefunden, aber nicht ausführbar
    OK = "ok"                          # gefunden und ausführbar
    ERROR = "error"                    # Ausführung fehlgeschlagen (z. B. Timeout)


class EngineState(Enum):
    """Zustand der Docker-Engine."""
    UNREACHABLE = "unreachable"        # Daemon nicht erreichbar
    NO_PERMISSION = "no_permission"    # Daemon erreichbar, aber Berechtigung fehlt
    OK = "ok"                          # Daemon erreichbar und Berechtigung vorhanden
    ERROR = "error"                    # Sonstiger Fehler


class ToolkitState(Enum):
    """Gesamtzustand des Docker MCP Toolkit."""
    NOT_READY = "not_ready"            # CLI oder Engine nicht einsatzbereit
    READY = "ready"                    # CLI + Engine einsatzbereit


# ---------------------------------------------------------------------------
# Datenmodelle
# ---------------------------------------------------------------------------

@dataclass
class CliInfo:
    """Ergebnis der CLI-Erkennung."""
    state: CliState = CliState.MISSING
    path: str = ""
    version: str = ""
    error: str = ""


@dataclass
class EngineInfo:
    """Ergebnis der Docker-Engine-Prüfung."""
    state: EngineState = EngineState.UNREACHABLE
    version: str = ""
    api_version: str = ""
    error: str = ""


@dataclass
class CheckResult:
    """Gesamtergebnis der Prüfung."""
    cli: CliInfo = field(default_factory=CliInfo)
    engine: EngineInfo = field(default_factory=EngineInfo)
    toolkit: ToolkitState = ToolkitState.NOT_READY
    message: str = ""


# ---------------------------------------------------------------------------
# Sichere Prozessausführung
# ---------------------------------------------------------------------------

def _run(args: list[str], timeout: float = 10.0) -> tuple[int, str, str]:
    """Führt einen Befehl sicher aus (kein shell=True, getrennte Argumente).

    Gibt (returncode, stdout, stderr) zurück. Bei Timeout oder Fehler
    wird ein Fehlertext zurückgegeben, keine Exception geworfen.
    """
    try:
        proc = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=timeout,
            # Keine Shell: Argumente werden direkt übergeben.
            shell=False,
        )
        return proc.returncode, proc.stdout, proc.stderr
    except subprocess.TimeoutExpired:
        return -1, "", f"timeout after {timeout}s"
    except FileNotFoundError:
        return -1, "", f"command not found: {args[0]}"
    except OSError as e:
        return -1, "", f"os error: {e}"


def _is_executable(path: str) -> bool:
    """Prüft, ob ein Pfad existiert und ausführbar ist."""
    p = Path(path)
    return p.exists() and os.access(p, os.X_OK)


# ---------------------------------------------------------------------------
# CLI-Erkennung
# ---------------------------------------------------------------------------

def detect_cli(cli_name: str = "docker-mcp", cli_path: Optional[str] = None) -> CliInfo:
    """Erkennt die Docker-MCP-CLI.

    - cli_path: expliziter Pfad (sonst Suche im PATH)
    - Prüft Existenz, Ausführbarkeit und Version.
    """
    info = CliInfo()

    # Pfad ermitteln
    if cli_path:
        resolved = cli_path
    else:
        resolved = shutil.which(cli_name) or ""

    if not resolved:
        info.state = CliState.MISSING
        info.error = f"CLI '{cli_name}' nicht im PATH gefunden"
        return info

    info.path = resolved

    # Ausführbarkeit prüfen
    if not _is_executable(resolved):
        info.state = CliState.NOT_EXECUTABLE
        info.error = f"CLI '{resolved}' ist nicht ausführbar"
        return info

    # Version ermitteln (typische Varianten: --version, version, -v)
    for version_arg in ("--version", "version", "-v"):
        rc, out, err = _run([resolved, version_arg], timeout=10.0)
        if rc == 0 and out.strip():
            info.state = CliState.OK
            info.version = out.strip().splitlines()[0]
            return info
        if rc == 0 and err.strip():
            # Manche CLIs geben die Version auf stderr aus
            info.state = CliState.OK
            info.version = err.strip().splitlines()[0]
            return info

    # Version nicht ermittelbar, aber CLI läuft (Help funktioniert)
    rc, out, err = _run([resolved, "--help"], timeout=10.0)
    if rc == 0:
        info.state = CliState.OK
        info.error = "Version nicht ermittelbar, CLI aber ausführbar"
        return info

    info.state = CliState.ERROR
    info.error = f"CLI '{resolved}' reagiert nicht (rc={rc}): {err.strip() or out.strip()}"
    return info


# ---------------------------------------------------------------------------
# Docker-Engine-Prüfung (unabhängig von der CLI)
# ---------------------------------------------------------------------------

def check_engine(docker_path: str = "docker") -> EngineInfo:
    """Prüft die Docker-Engine (CLI + Daemon + Berechtigung).

    Unabhängig von der Docker-MCP-CLI.
    """
    info = EngineInfo()

    # Docker CLI vorhanden?
    docker_bin = shutil.which(docker_path)
    if not docker_bin:
        info.state = EngineState.UNREACHABLE
        info.error = f"Docker CLI '{docker_path}' nicht im PATH gefunden"
        return info

    # Daemon erreichbar? (docker info)
    rc, out, err = _run([docker_bin, "info"], timeout=15.0)
    combined = (out + err).lower()

    if "permission denied" in combined or "cannot connect" in combined:
        # Daemon läuft evtl., aber Berechtigung fehlt
        info.state = EngineState.NO_PERMISSION
        info.error = "Berechtigung fehlt: " + (err.strip() or out.strip())
        # Version trotzdem ermitteln (Client-Teil funktioniert)
        rc2, out2, _ = _run([docker_bin, "version", "--format", "{{.Client.Version}}"], timeout=10.0)
        if rc2 == 0:
            info.version = out2.strip()
        return info

    if rc != 0:
        info.state = EngineState.UNREACHABLE
        info.error = err.strip() or out.strip() or f"docker info fehlgeschlagen (rc={rc})"
        return info

    # Daemon erreichbar und Berechtigung vorhanden
    info.state = EngineState.OK
    # Version ermitteln
    rc2, out2, _ = _run([docker_bin, "version", "--format", "{{.Server.Version}}"], timeout=10.0)
    if rc2 == 0:
        info.version = out2.strip()
    rc3, out3, _ = _run([docker_bin, "version", "--format", "{{.Client.Version}}"], timeout=10.0)
    if rc3 == 0:
        info.api_version = out3.strip()
    return info


# ---------------------------------------------------------------------------
# Gesamte Prüfung
# ---------------------------------------------------------------------------

def check_all(cli_name: str = "docker-mcp", cli_path: Optional[str] = None,
              docker_path: str = "docker") -> CheckResult:
    """Führt alle Prüfungen durch und bestimmt den Gesamtzustand."""
    result = CheckResult()

    # CLI prüfen
    result.cli = detect_cli(cli_name, cli_path)

    # Engine prüfen (unabhängig)
    result.engine = check_engine(docker_path)

    # Gesamtzustand
    cli_ok = result.cli.state == CliState.OK
    engine_ok = result.engine.state == EngineState.OK

    if cli_ok and engine_ok:
        result.toolkit = ToolkitState.READY
        result.message = "Docker MCP Toolkit ist einsatzbereit"
    elif not cli_ok:
        result.toolkit = ToolkitState.NOT_READY
        result.message = f"Docker MCP CLI nicht einsatzbereit: {result.cli.error}"
    elif result.engine.state == EngineState.NO_PERMISSION:
        result.toolkit = ToolkitState.NOT_READY
        result.message = f"Docker-Berechtigung fehlt: {result.engine.error}"
    else:
        result.toolkit = ToolkitState.NOT_READY
        result.message = f"Docker Engine nicht erreichbar: {result.engine.error}"

    return result


# ---------------------------------------------------------------------------
# CLI-Einbindung (Manueller Aufruf für Tests)
# ---------------------------------------------------------------------------

def main() -> None:
    """Führt die Prüfung aus und gibt das Ergebnis als Text aus."""
    import argparse
    parser = argparse.ArgumentParser(description="Docker-MCP Prüfprototyp")
    parser.add_argument("--cli", default="docker-mcp", help="Name der Docker-MCP-CLI")
    parser.add_argument("--cli-path", default=None, help="Expliziter Pfad zur CLI")
    parser.add_argument("--docker", default="docker", help="Pfad/Name der Docker-CLI")
    args = parser.parse_args()

    result = check_all(args.cli, args.cli_path, args.docker)

    print("=== Docker MCP Prüfprototyp ===")
    print(f"CLI:    {result.cli.state.value}  (Pfad: {result.cli.path or '-'}, Version: {result.cli.version or '-'})")
    if result.cli.error:
        print(f"        Fehler: {result.cli.error}")
    print(f"Engine: {result.engine.state.value}  (Version: {result.engine.version or '-'}, API: {result.engine.api_version or '-'})")
    if result.engine.error:
        print(f"        Fehler: {result.engine.error}")
    print(f"Toolkit: {result.toolkit.value}")
    print(f"Message: {result.message}")


if __name__ == "__main__":
    main()