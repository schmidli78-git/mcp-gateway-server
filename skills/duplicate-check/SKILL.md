---
name: duplicate-check
description: Prueft Tool-, Skill- und Prompt-Definitionen (nicht Code) auf doppelte oder redundante Eintraege.
modes: support,optimizer
version: 2
---

# Duplicate-Check

Dieser Skill definiert, wie doppelte oder redundante Definitionen erkannt
werden. Er prueft KEINEN Code — nur Text.

## Pruefregeln
1. Zwei Tools mit gleichem Zweck
2. Beschreibungen, die zu mehr als der Haelfte uebereinstimmen
3. Parameter mit gleichem Namen und gleicher Bedeutung in mehreren Tools
4. Skills oder Prompt-Abschnitte, die denselben Inhalt doppeln

## Ausgabeformat
JSON-Liste, ein Eintrag pro Befund:
{"target": "<ID aus den Daten>", "problem": "<konkretes Problem>",
 "proposed": "<konkreter Verbesserungstext>", "rationale": "<Begruendung>",
 "prioritaet": "hoch|mittel|niedrig"}
Leere Liste [] wenn nichts gefunden.
