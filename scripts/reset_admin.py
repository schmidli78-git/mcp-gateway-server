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
DATA_DIR = Path(os.environ.get("MCP_GATEWAY_DATA_DIR", Path(__file__).resolve().parent.parent))
USERS_FILE = Path(os.environ.get("MCP_GATEWAY_USERS", DATA_DIR / "users.json"))
SESSIONS_FILE = Path(os.environ.get("MCP_GATEWAY_SESSION", DATA_DIR / "sessions.json"))


def main():
    print("MCP Gateway - Admin zurücksetzen")
    print("=" * 50)
    print()
    print("Dieses Skript löscht:")
    print(f"  - {USERS_FILE}")
    print(f"  - {SESSIONS_FILE}")
    print()
    print("Nach dem Löschen wird beim nächsten Start des Gateways")
    print("ein neues Einmalpasswort im Log ausgegeben.")
    print()
    
    # Rückfrage
    response = input("Wirklich löschen? (ja/nein): ").strip().lower()
    if response != "ja":
        print("Abgebrochen.")
        return
    
    # Dateien löschen
    if USERS_FILE.exists():
        USERS_FILE.unlink()
        print(f"✓ {USERS_FILE} gelöscht")
    else:
        print(f"- {USERS_FILE} existiert nicht")
    
    if SESSIONS_FILE.exists():
        SESSIONS_FILE.unlink()
        print(f"✓ {SESSIONS_FILE} gelöscht")
    else:
        print(f"- {SESSIONS_FILE} existiert nicht")
    
    print()
    print("Fertig. Beim nächsten Start des Gateways wird ein neues")
    print("Einmalpasswort im Log ausgegeben. Bitte sofort ändern!")


if __name__ == "__main__":
    main()