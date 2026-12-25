---
name: description-review
description: Prueft Tool-, Skill- und Prompt-Beschreibungen (nicht Code) auf logische Probleme, Unklarheiten, Widersprueche und Namens-/Format-Konsistenz.
modes: support,optimizer
version: 2
---

# Description-Review

Dieser Skill definiert, wie Beschreibungen von Tools, Skills und Systemprompts
geprueft werden. Er prueft KEINEN Code — nur Text.

## Pruefregeln (logische Probleme)
1. Widersprueche zwischen Tool-Beschreibung und Parametern
2. Aussagen, die sich in mehreren Beschreibungen widersprechen
3. Bedingungen oder Aufrufreihenfolgen, die unklar oder unmoeglich sind
4. Beschreibungen, die etwas versprechen, das die Parameter nicht hergeben

## Pruefregeln (Konsistenz)
1. Unterschiedliche Namenskonventionen (Bindestrich vs. Unterstrich, Grosse Schreibweise)
2. Gleiches Parameter-Schema mit unterschiedlichen Beschreibungen
3. Inkonsistente Formate in Beschreibungen (z.B. mal Beispiel, mal nicht)
4. Beschreibungen, die auf unterschiedliche Art aufgerufen werden sollen (immer vs. nur bei X)

## Ausgabeformat
JSON-Liste, ein Eintrag pro Befund:
{"target": "<ID aus den Daten>", "problem": "<konkretes Problem>",
 "proposed": "<konkreter Verbesserungstext>", "rationale": "<Begruendung>",
 "prioritaet": "hoch|mittel|niedrig"}
Leere Liste [] wenn nichts gefunden.
