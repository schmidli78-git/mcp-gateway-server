"""Dokumentations-Suche und -Referenz fuer den Support-Chat.

Enthaelt:
- load_docs(): docs/*.md einlesen, Frontmatter parsen, in Abschnitte teilen
  (gecacht pro Prozess, neu bei geaenderter Datei).
- search_docs(): BM25-aehnliches Ranking ueber Abschnitte.
- read_doc(): einen Abschnitt (oder die Abschnittsliste) liefern.
- docs_index_prompt(): kurzer Index fuer den Systemprompt.
- api_reference(): kompakte API-Beschreibung aus app.openapi().
- tool_catalog(): Server und Tools passend zur Frage.

Das Gateway hat ein Konto (admin) und keine Rollen — es gibt daher
keinen Rollen- oder Zielgruppenfilter in der Suche.

Keine neuen Abhängigkeiten (nur Standardbibliothek).
"""
from __future__ import annotations

import json
import math
import os
import re
import time
from pathlib import Path

BASE_DIR = Path(__file__).parent
DOCS_DIR = Path(os.environ.get("MCP_GATEWAY_DOCS_DIR", str(BASE_DIR / "docs")))

# Grenzen
MAX_SNIPPET = 200
MAX_SECTION_CHARS = 3000
MAX_INDEX_CHARS = 3000
MAX_API_FIELDS = 15
MAX_API_DESC = 5
MAX_TOOL_DESC = 10

# Ausnahmen aus der API-Referenz: statische Dateien und der Chat-Endpunkt.
_API_EXCLUDED_PREFIXES = ("/static", "/api/agent/chat")


# --------------------------------------------------------------------------
# Schritt 2: Dokumente laden und durchsuchen
# --------------------------------------------------------------------------

_FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", re.S)


def _parse_frontmatter(text: str) -> tuple[dict, str]:
    """Frontmatter parsen (einfach, ohne neue Bibliothek)."""
    m = _FRONTMATTER_RE.match(text)
    if not m:
        return {}, text
    meta = {}
    for line in m.group(1).splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip()
    return meta, m.group(2)


def _slug(text: str) -> str:
    """Slug fuer Abschnitts-IDs: Kleinbuchstaben, Umlaute normalisiert,
    nur [a-z0-9-]."""
    t = _normalize(text)
    t = re.sub(r"[^a-z0-9]+", "-", t)
    return t.strip("-") or "section"


def _normalize(text: str) -> str:
    """Kleinbuchstaben + Umlaute/ß normalisieren fuer Tokenisierung."""
    t = text.lower()
    t = t.replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")
    return t


def _tokenize(text: str) -> list[str]:
    """Tokenisierung: Kleinbuchstaben, Umlaute normalisiert, nur
    alphanumerische Tokens."""
    return re.findall(r"[a-z0-9]+", _normalize(text))


# Cache: (mtime_max, docs) pro Prozess
_CACHE: dict = {"mtime": 0.0, "docs": []}


def load_docs(force: bool = False) -> list[dict]:
    """docs/*.md einlesen und in Abschnitte teilen.

    Ergebnis wird pro Prozess zwischengespeichert und nur bei geinderter
    Änderungszeit neu geladen.

    Nur Dateien mit Frontmatter (--- ... ---) werden beruecksichtigt;
    Planungs-Dateien ohne Frontmatter werden uebersprungen.
    """
    if not force and DOCS_DIR.exists():
        mtimes = [p.stat().st_mtime for p in DOCS_DIR.glob("*.md")]
        mtime_max = max(mtimes) if mtimes else 0.0
        if mtime_max == _CACHE.get("mtime") and _CACHE.get("docs") is not None:
            return _CACHE["docs"]

    docs = []
    if DOCS_DIR.exists():
        for path in sorted(DOCS_DIR.glob("*.md")):
            text = path.read_text(encoding="utf-8")
            meta, body = _parse_frontmatter(text)
            # Nur Dateien mit Frontmatter beruecksichtigen
            if not meta:
                continue
            doc = {
                "file": path.name,
                "title": meta.get("title", path.stem),
                "summary": meta.get("summary", ""),
                "keywords": meta.get("keywords", ""),
                "sections": _split_sections(path.stem, body),
            }
            docs.append(doc)

    mtimes = [p.stat().st_mtime for p in DOCS_DIR.glob("*.md")] if DOCS_DIR.exists() else []
    _CACHE["mtime"] = max(mtimes) if mtimes else 0.0
    _CACHE["docs"] = docs
    return docs


def _split_sections(doc_name: str, body: str) -> list[dict]:
    """Body an den ## Überschriften in Abschnitte teilen.

    Jeder Abschnitt: id = "<dateiname>#<abschnitts-slug>", Text, Überschrift.
    Text vor der ersten ## Überschrift bleibt als Einleitung im Dokument
    (id = "<dateiname>#einleitung").
    """
    sections = []
    lines = body.splitlines()
    current_heading = "Einleitung"
    current_lines: list[str] = []
    intro = True

    def flush():
        nonlocal current_lines
        text = "\n".join(current_lines).strip()
        if not text and not intro:
            return
        slug = _slug(current_heading)
        sections.append({
            "id": f"{doc_name}#{slug}",
            "heading": current_heading,
            "text": text,
        })

    for line in lines:
        if line.startswith("## "):
            flush()
            current_heading = line[3:].strip()
            current_lines = []
            intro = False
        else:
            current_lines.append(line)
    flush()
    return sections


def _bm25_score(query_tokens: list[str], doc_tokens: list[str],
                title_tokens: list[str], heading_tokens: list[str],
                keyword_tokens: list[str], avg_len: float, n_docs: int,
                df: dict) -> float:
    """BM25-aehnliches Ranking.

    Gewicht Titel und Überschrift x3, Keywords x2. Präfix-Treffer zaehlen.
    """
    k1 = 1.5
    b = 0.75
    doc_len = len(doc_tokens)
    if doc_len == 0:
        return 0.0
    score = 0.0
    for qt in query_tokens:
        # Dokumenttext
        tf = doc_tokens.count(qt)
        if tf == 0:
            # Präfix-Treffer im Text
            tf = sum(1 for dt in doc_tokens if dt.startswith(qt))
        if tf:
            idf = math.log((n_docs - df.get(qt, 0) + 0.5) / (df.get(qt, 0) + 0.5) + 1)
            norm = tf * (k1 + 1) / (tf + k1 * (1 - b + b * doc_len / avg_len))
            score += idf * norm
        # Titel x3
        tf_t = title_tokens.count(qt)
        if tf_t == 0:
            tf_t = sum(1 for dt in title_tokens if dt.startswith(qt))
        if tf_t:
            score += 3 * tf_t
        # Überschrift x3
        tf_h = heading_tokens.count(qt)
        if tf_h == 0:
            tf_h = sum(1 for dt in heading_tokens if dt.startswith(qt))
        if tf_h:
            score += 3 * tf_h
        # Keywords x2
        tf_k = keyword_tokens.count(qt)
        if tf_k == 0:
            tf_k = sum(1 for dt in keyword_tokens if dt.startswith(qt))
        if tf_k:
            score += 2 * tf_k
    return score


def search_docs(query: str, limit: int = 3) -> list[dict]:
    """BM25-aehnliches Ranking ueber Abschnitte.

    Ergebnis: Liste von {id, title, section, snippet, score}.
    """
    docs = load_docs()
    query_tokens = _tokenize(query)
    if not query_tokens:
        return []

    # Korpus: alle Abschnitte aller Dokumente
    corpus = []
    for doc in docs:
        for sec in doc["sections"]:
            corpus.append((doc, sec))

    if not corpus:
        return []

    # Dokumentlaengen und df
    lengths = []
    df: dict = {}
    for doc, sec in corpus:
        tokens = _tokenize(sec["text"])
        lengths.append(len(tokens))
        for tok in set(tokens):
            df[tok] = df.get(tok, 0) + 1
    avg_len = sum(lengths) / len(lengths) if lengths else 1.0
    n_docs = len(corpus)

    results = []
    for (doc, sec), length in zip(corpus, lengths):
        title_tokens = _tokenize(doc["title"])
        heading_tokens = _tokenize(sec["heading"])
        keyword_tokens = _tokenize(doc["keywords"])
        doc_tokens = _tokenize(sec["text"])
        score = _bm25_score(query_tokens, doc_tokens, title_tokens,
                            heading_tokens, keyword_tokens, avg_len, n_docs, df)
        if score <= 0:
            continue
        snippet = _make_snippet(sec["text"], query_tokens)
        results.append({
            "id": sec["id"],
            "title": doc["title"],
            "section": sec["heading"],
            "snippet": snippet,
            "score": round(score, 3),
        })

    results.sort(key=lambda r: r["score"], reverse=True)
    return results[:limit]


def _make_snippet(text: str, query_tokens: list[str]) -> str:
    """Snippet: max. 200 Zeichen um den ersten Treffer."""
    text = text.strip()
    if not text:
        return ""
    # Ersten Treffer finden (Präfix-Treffer)
    pos = -1
    for qt in query_tokens:
        idx = text.lower().find(qt)
        if idx != -1 and (pos == -1 or idx < pos):
            pos = idx
    if pos == -1:
        pos = 0
    start = max(0, pos - 40)
    end = min(len(text), start + MAX_SNIPPET)
    return text[start:end].strip()


def read_doc(doc_id: str) -> str:
    """Einen Abschnitt liefern (max. 3000 Zeichen).

    Ohne Abschnittsteil in der id: die Abschnittsliste des Dokuments
    (Überschriften). Unbekannte id -> Fehlermeldung mit den vorhandenen
    Dokument-IDs.
    """
    docs = load_docs()
    # id-Format: "<dateiname>#<abschnitts-slug>" oder "<dateiname>"
    if "#" in doc_id:
        doc_name, slug = doc_id.split("#", 1)
    else:
        doc_name, slug = doc_id, None

    doc = next((d for d in docs if d["file"] == doc_name), None)
    if doc is None:
        # Auch ohne .md-Suffix versuchen (id kann 'doc' statt 'doc.md' sein)
        doc = next((d for d in docs if d["file"] == doc_name + ".md"), None)
    if doc is None:
        known = ", ".join(d["file"] for d in docs)
        return f"Error: unbekannte Dokument-ID '{doc_id}'. Vorhandene IDs: {known}"

    if slug is None:
        # Abschnittsliste
        lines = [f"Dokument: {doc['title']} ({doc['file']})"]
        lines.append(f"Zusammenfassung: {doc['summary']}")
        lines.append("Abschnitte:")
        for sec in doc["sections"]:
            lines.append(f"- {sec['id']}: {sec['heading']}")
        return "\n".join(lines)

    sec = next((s for s in doc["sections"] if s["id"] == doc_id), None)
    if sec is None:
        known = ", ".join(s["id"] for s in doc["sections"])
        return (f"Error: unbekannter Abschnitt '{doc_id}'. "
                f"Vorhandene Abschnitte: {known}")
    return sec["text"][:MAX_SECTION_CHARS]


def docs_index_prompt() -> str:
    """Kurzer Index 'id: Titel – Einzeiler' fuer den Systemprompt,
    max. 3000 Zeichen."""
    docs = load_docs()
    lines = []
    for doc in docs:
        lines.append(f"{doc['file']}: {doc['title']} – {doc['summary']}")
    text = "\n".join(lines)
    if len(text) > MAX_INDEX_CHARS:
        text = text[:MAX_INDEX_CHARS]
    return text


# --------------------------------------------------------------------------
# Schritt 3: API-Referenz und Tool-Katalog
# --------------------------------------------------------------------------

def _build_api_schema(app) -> dict:
    """app.openapi() einmal pro Prozess bauen (gecacht)."""
    cached = getattr(app, "_docs_api_schema", None)
    if cached is not None:
        return cached
    schema = app.openapi()
    app._docs_api_schema = schema
    return schema


def api_reference(query: str, app, limit: int = 5) -> list[dict]:
    """Kompakte Beschreibung pro Endpunkt aus app.openapi().

    Methode, Pfad, summary/Docstring, Parameter, Body-Felder. Alle Routen
    ausser /static und den OpenAPI-Routen. Suche ueber Pfad, summary,
    Parameter und Feldnamen.
    """
    schema = _build_api_schema(app)
    paths = schema.get("paths", {})
    components = schema.get("components", {}).get("schemas", {})

    query_tokens = _tokenize(query)
    results = []
    for path, methods in paths.items():
        # Ausnahmen: statische Dateien und OpenAPI-Routen
        if path.startswith("/openapi") or any(path.startswith(p) for p in _API_EXCLUDED_PREFIXES):
            continue

        for method, op in methods.items():
            if method not in ("get", "post", "put", "delete", "patch"):
                continue
            summary = op.get("summary", "") or (op.get("description", "") or "").split("\n")[0]
            params = op.get("parameters", [])
            body_fields = _extract_body_fields(op, components)

            # Suchtext aufbauen
            search_text = " ".join([
                path, summary,
                " ".join(p.get("name", "") for p in params),
                " ".join(f.get("name", "") for f in body_fields),
            ])
            search_tokens = _tokenize(search_text)

            score = 0.0
            for qt in query_tokens:
                if qt in search_tokens:
                    score += 1.0
                elif any(st.startswith(qt) for st in search_tokens):
                    score += 0.5
            if score <= 0:
                continue

            results.append({
                "method": method.upper(),
                "path": path,
                "summary": summary,
                "params": params,
                "body_fields": body_fields,
                "score": score,
            })

    results.sort(key=lambda r: r["score"], reverse=True)
    return results[:limit]


def _extract_body_fields(op: dict, components: dict) -> list[dict]:
    """Body-Felder aus dem Schema (max. 15 Felder)."""
    req = op.get("requestBody")
    if not req:
        return []
    content = req.get("content", {})
    schema = None
    for ctype in ("application/json",):
        if ctype in content:
            schema = content[ctype].get("schema", {})
            break
    if not schema:
        return []
    # $ref aufloesen
    ref = schema.get("$ref")
    if ref:
        name = ref.split("/")[-1]
        schema = components.get(name, {})
    properties = schema.get("properties", {})
    required = set(schema.get("required", []))
    fields = []
    for name, spec in list(properties.items())[:MAX_API_FIELDS]:
        fields.append({
            "name": name,
            "type": spec.get("type", ""),
            "required": name in required,
        })
    return fields


def tool_catalog(query: str, gateway, limit: int = 10) -> list[dict]:
    """Server und Tools passend zur Frage (Name, Beschreibung mit wirksamem
    Text inkl. Overrides, Parameter, in welchen Profilen freigegeben).

    Keine Zugangsdaten, keine Aufrufargumente.
    """
    import skills_agent
    overrides = skills_agent.load_all_overrides()

    query_tokens = _tokenize(query)
    results = []
    for up_name, up in gateway.upstreams.items():
        for t in up.tools:
            # Wirksamer Text: Override-Beschreibung oder Original
            ov = overrides.get(t.name)
            description = t.description or ""
            if ov and ov.get("description"):
                description = ov["description"]
            # Parameter
            schema = getattr(t, "inputSchema", None) or getattr(t, "input_schema", None) or {}
            params = list((schema.get("properties") or {}).keys())
            # Profile, in denen das Tool freigegeben ist
            profiles = []
            for pname, pdata in gateway.config.profiles.items():
                if gateway.tool_allowed(pdata, t.name, up_name,
                                        tool_name=t.name, direct=True):
                    profiles.append(pname)

            search_text = " ".join([up_name, t.name, description] + params)
            search_tokens = _tokenize(search_text)
            score = 0.0
            for qt in query_tokens:
                if qt in search_tokens:
                    score += 1.0
                elif any(st.startswith(qt) for st in search_tokens):
                    score += 0.5
            if score <= 0:
                continue

            results.append({
                "server": up_name,
                "name": t.name,
                "description": description,
                "params": params,
                "profiles": profiles,
                "score": score,
            })

    results.sort(key=lambda r: r["score"], reverse=True)
    return results[:limit]