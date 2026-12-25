---
name: suggestion-generator
description: Erzeugt aus EINEM Befund (target, problem, aktueller Text) einen konkreten Verbesserungsvorschlag als JSON.
modes: support,optimizer
version: 2
---

# Suggestion-Generator

Eingabe ist EIN Befund: target, problem und der aktuelle Text.
Ausgabe ist JSON:
{"proposed": "<konkreter Verbesserungstext>", "rationale": "<Begruendung>"}

Kein Markdown-Freitext, keine Liste. Der Server ruft das Modell pro Befund
mit nur diesem Befund und dem aktuellen Text auf (kleiner Kontext).
