# Release Notes

## v0.1.1 (2026-12-26)

### Startseite
- Release Notes Box (Markdown-Rendering)
- Spaltenbreite 60/40 (links/rechts)
- Gateway Status Box mit allen Details
- Sequentielle Aktivierung der Schritte
- Nummerierung der Schritte
- Abschlusszeilen (Gateway/Assistent eingerichtet)

### Login
- Fehlermeldung hübsch formatiert (Hintergrund + Rahmen)
- Abstand von den Rändern

### Assistent
- Klammern-Text in Schritten entfernt

### Release Notes
- Neue Box auf der Startseite
- Markdown-Rendering via window.MarkdownRender

## v0.1.0 (2026-12-26)

### Erste Schritte
- Tool-Server konfigurieren (System → Tool-Server)
- Profil anlegen (Profile)

### Assistent einrichten
- LLM-Profil konfigurieren (System → LLM)
- Assistent aktivieren (System → Assistent)
- Optimierer aktivieren (System → Assistent)
- Systemprompt im Profil erfassen (Profile)
- Skill Server konfigurieren (System → Tool-Server)

### Gateway Status
- Server-Status (running/not running)
- Repository-Link
- Version (installiert + aktuell)
- Assistant/Optimizer-Status
- Connected Tool-Servers
- Available Tools
- LLMs connected

### Neu in dieser Version
- First-Run-Setup: Passwortänderungs-Maske, Auto-Login
- Login-Maske mit dunkelblauem Header + Sprachauswahl
- Nav-Profile erst nach erstem Tool-Server
- UI-Anpassungen: Assistent standardmäßig deaktiviert
- Startseite bereinigt
- Tool-Server-Modal ohne Token-Generator
- API-Key-Verschlüsselung
- NavProfile-Persistenz
- Portables Reset-Skript
- MIT-Lizenz, Doku, Erststart-Konfiguration
- Release-Workflow