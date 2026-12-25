"""Qualitaetspruefung der Suche (Schritt 5).

Misst die Top-3-Trefferquote von search_docs ohne LLM.
Scheitert unter 85 Prozent. Gib die Fehlschlaege mit Frage und
gefundenen IDs aus.
"""
import json
from pathlib import Path

import pytest

import docs_agent


EVAL_FILE = Path(__file__).parent / "docs_eval.json"


@pytest.fixture
def eval_questions():
    """30 Fragen mit erwarteter Dokument-ID laden."""
    with open(EVAL_FILE, encoding="utf-8") as f:
        return json.load(f)


def test_top3_hit_rate(eval_questions, tmp_path, monkeypatch):
    """Top-3-Trefferquote von search_docs, ohne LLM.

    Scheitert unter 85 Prozent. Gib die Fehlschlaege mit Frage und
    gefundenen IDs aus.
    """
    # Docs-Verzeichnis auf das echte docs/ setzen (nicht tmp_path)
    real_docs = Path(__file__).parent.parent / "docs"
    monkeypatch.setattr(docs_agent, "DOCS_DIR", real_docs)
    docs_agent.load_docs(force=True)

    hits = 0
    misses = []
    for item in eval_questions:
        question = item["question"]
        expected = item["expected"]
        results = docs_agent.search_docs(question, limit=3)
        found_ids = [r["id"] for r in results]
        # Treffer, wenn eine der gefundenen IDs mit expected beginnt
        hit = any(fid.startswith(expected + "#") for fid in found_ids)
        if hit:
            hits += 1
        else:
            misses.append({"question": question, "expected": expected,
                           "found": found_ids})

    hit_rate = hits / len(eval_questions)
    if hit_rate < 0.85:
        # Fehlschlaege ausgeben
        miss_lines = "\n".join(
            f"  - '{m['question']}' (erwartet: {m['expected']}, gefunden: {m['found']})"
            for m in misses
        )
        pytest.fail(
            f"Top-3-Trefferquote {hit_rate:.1%} unter 85%.\n"
            f"Fehlschlaege ({len(misses)}):\n{miss_lines}"
        )