#!/usr/bin/env python3
"""
Skript zum Zurücksetzen des admin-Kontos.

Löscht users.json und sessions.json im konfigurierten Datenverzeichnis
nach Rückfrage ("ja"). Meldet Einmalpasswort-Log-Hinweis.
Ändert keine anderen Dateien, gibt keine Passwörter aus.
"""

import os
import sys
from pathlib import Path

# Datenverzeichnis: Standard ist das Installationsverzeichnis (wie das
# Gateway selbst). In der Produktion zeigt MCP_GATEWAY_USERS/
# MCP_GATEWAY_SESSION auf /var/lib/mcp-gateway.
# Die Auflösung erfolgt zur Laufzeit (resolve_paths), damit Tests und
# Aufrufer die Pfade explizit setzen können.
DEFAULT_DATA_DIR = Path(__file__).resolve().parent.parent


def resolve_paths(env=None):
    """(users_file, sessions_file) aus Umgebungsvariablen oder Default.

    Reihenfolge: MCP_GATEWAY_USERS / MCP_GATEWAY_SESSION (explizit),
    sonst MCP_GATEWAY_DATA_DIR/users.json bzw. .../sessions.json,
    sonst Installationsverzeichnis.
    """
    import os as _os
    env = env if env is not None else _os.environ
    data_dir = Path(env.get("MCP_GATEWAY_DATA_DIR", DEFAULT_DATA_DIR))
    users = Path(env.get("MCP_GATEWAY_USERS", data_dir / "users.json"))
    sessions = Path(env.get("MCP_GATEWAY_SESSION", data_dir / "sessions.json"))
    return users, sessions


def main():
    users_file, sessions_file = resolve_paths()
    print("MCP Gateway - Admin zurücksetzen")
    print("=" * 50)
    print()
    print("Dieses Skript löscht:")
    print(f"  - {users_file}")
    print(f"  - {sessions_file}")
    print()
    print("Nach dem Löschen wird beim nächsten Start des Gateways")
    print("ein neues Einmalpasswort im Log ausgegeben.")
    print()
    
    # Rückfrage
    response = input("Wirklich löschen? (ja/nein): ").strip().lower()
    if response != "ja":
        print("Abgebrochen.")
        return
    
    # Dateien löschen (nur die beiden genannten; keine anderen Dateien)
    try:
        if users_file.exists():
            users_file.unlink()
            print(f"✓ {users_file} gelöscht")
        else:
            print(f"- {users_file} existiert nicht")
    except OSError as e:
        print(f"Fehler beim Löschen von {users_file}: {e}", file=sys.stderr)
        return 1
    
    try:
        if sessions_file.exists():
            sessions_file.unlink()
            print(f"✓ {sessions_file} gelöscht")
        else:
            print(f"- {sessions_file} existiert nicht")
    except OSError as e:
        print(f"Fehler beim Löschen von {sessions_file}: {e}", file=sys.stderr)
        return 1
    
    print()
    print("Fertig. Beim nächsten Start des Gateways wird ein neues")
    print("Einmalpasswort im Log ausgegeben. Bitte sofort ändern!")
    return 0


if __name__ == "__main__":
    main()