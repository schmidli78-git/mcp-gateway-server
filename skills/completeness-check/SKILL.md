---
name: completeness-check
description: Prueft Tool-, Skill- und Prompt-Definitionen (nicht Code) auf fehlende Beschreibungen und unvollstaendige Schemas.
modes: support,optimizer
version: 2
---

# Completeness-Check

Dieser Skill definiert, wie Vollstaendigkeit geprueft wird. Er prueft
KEINEN Code — nur Text.

## Pruefregeln
1. Tool ohne Beschreibung oder unter 40 Zeichen
2. Parameter ohne Beschreibung
3. Pflichtparameter ohne Beispiel
4. Beschreibung nennt nicht, WANN das Tool zu nutzen ist
5. Skill ohne Beschreibung oder ohne Inhalt

## Ausgabeformat
JSON-Liste, ein Eintrag pro Befund:
{"target": "<ID aus den Daten>", "problem": "<konkretes Problem>",
 "proposed": "<konkreter Verbesserungstext>", "rationale": "<Begruendung>",
 "prioritaet": "hoch|mittel|niedrig"}
Leere Liste [] wenn nichts gefunden.
