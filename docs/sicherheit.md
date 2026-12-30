---
title: Sicherheit
summary: Konto, CSRF, Sessions und Authentifizierung.
keywords: sicherheit, konto, admin, csrf, sessions, authentifizierung, login, token
---

## Konto

Das Gateway hat genau ein Konto: `admin`. Es gibt keine Rollen — jede
gültige Sitzung gehört dem Admin. `users.json` enthält nur diesen einen
Eintrag; weitere Einträge werden beim Laden ignoriert (und einmal im Log
gemeldet). Das Feld `role` wird nicht mehr ausgewertet.

## Bootstrap und Passwort

`users.json` wird nicht mitgeliefert. Beim ersten Start erzeugt der
Bootstrap einen `admin`-Benutzer mit einem zufälligen Einmalpasswort
(`must_change_password=true`). Bis das Passwort über die Web-UI geändert
wird, sind alle Endpunkte außer `/api/me`,
`PUT /api/users/admin/password`, `/logout`, `/login`, `/health` und
statische Dateien mit 403 gesperrt.

Passwörter werden mit PBKDF2 gehasht (Produktionsparameter 600000
Iterationen).

## Sessions

Die Web-UI nutzt einen Session-Cookie `gw_session`. Sessions werden in
`sessions.json` persistiert (mit Ablaufdatum) und überleben Neustarts.
Abgelaufene Sessions werden beim Start und periodisch (alle 5 Minuten)
entfernt. Für API-Pfade gibt unauthentifizierter Zugriff 401 JSON zurück;
für die Web-UI einen Redirect zu `/login`.

## CSRF-Schutz

CSRF wird über einen Origin-Check geschützt: Bei nicht-lesenden Methoden
(alle außer GET/HEAD/OPTIONS) muss der Origin oder Referer zum Host passen.
`X-Forwarded-Host` wird nur ausgewertet, wenn `trust_proxy` gesetzt ist und
der direkte Client in `trusted_proxies` liegt (kein XFH-Spoofing).

## MCP-Authentifizierung

Der MCP-Endpunkt `/mcp` wird über das Bearer-Token eines MCP-Profils
(`config.json` → `mcp_profiles[].token`) authentifiziert, nicht über die
UI-Session. Jeder Token gehört genau einem MCP-Profil; es gibt keinen
globalen Token-Fallback. Ungültige und fehlende Tokens werden abgewiesen.
Alle Tool-Berechtigungen werden gegen das zugeordnete Profil geprüft.

## Security-Header

Alle Antworten erhalten Security-Header: Content-Security-Policy,
`X-Content-Type-Options: nosniff` und `X-Frame-Options: DENY`.

## Login-Rate-Limit

Login-Versuche sind rate-limitiert (max. 5 Versuche pro 5 Minuten pro
Schlüssel).