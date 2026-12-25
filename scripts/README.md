# Skripte — manuelle Werkzeuge

Diese Skripte sind **manuell auszuführende Werkzeuge** und Teil der
regulären pytest-Testsuite (`tests/`).

| Skript | Zweck | Ausführung |
|--------|-------|------------|
| `reset_admin.py` | Admin-Konto zurücksetzen (löscht `users.json` + `sessions.json` nach Rückfrage; beim nächsten Start wird ein neues Einmalpasswort im Log ausgegeben) | `python scripts/reset_admin.py` — Pfade via `MCP_GATEWAY_USERS`/`MCP_GATEWAY_SESSION`/`MCP_GATEWAY_DATA_DIR` |
| `smoke_test.py` | Manueller Smoke-Test gegen ein laufendes Gateway | `python scripts/smoke_test.py` (Gateway muss laufen) |
| `debug_overflow.py` | Debug-Hilfsskript (UI-Overflow) | bei Bedarf |
| `test_security_live.py` | **Manuell**: Sicherheits-Tests (stdio-Validierung) gegen ein *laufendes* Gateway auf `localhost:8765`; benötigt eine Session-Cookie-Datei unter `/tmp/gw_cookies.txt` und das Paket `requests`. Die automatisierte Variante dieser Prüfungen ist in `tests/test_hardening.py` (`test_stdio_command_validation_400`, `test_stdio_env_sanitizing_allowlist`). | `python scripts/test_security_live.py` |
| `test_env_sanitizing.py` | **Manuell**: illustriert das Env-Sanitizing für stdio-Upstreams (Print-Test, kein pytest-Test). Automatisiert in `tests/test_hardening.py`. | `python scripts/test_env_sanitizing.py` |
| `test_simple_stdio.py`, `test_stdio_server.py` | Beispiel-MCP-Server über stdio (für manuelle Upstream-Tests) | `python scripts/test_stdio_server.py` |

## Hinweis

`test_security_live.py` und `test_env_sanitizing.py` sind bewusst **nicht**
in die pytest-Suite integriert: Sie testen gegen ein laufendes
Produktionssystem bzw. sind Illustrationen. Die deckungsgleichen
automatisierten Prüfungen liegen in `tests/test_hardening.py`.