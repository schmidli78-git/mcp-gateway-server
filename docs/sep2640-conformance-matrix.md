# SEP-2640 Konformitätsmatrix

**Projekt:** mcp-gateway-server  
**Phase:** 2.1 – SEP-2640-Konformitäts- und Sicherheitsprüfung  
**Datum:** 2026-12-30  
**Spezifikation:** https://github.com/modelcontextprotocol/modelcontextprotocol/blob/main/seps/2640-skills-extension.md

## Legende

- ✅ **Konform** – Anforderung erfüllt
- ⚠️ **Teilweise** – Anforderung teilweise erfüllt, Korrektur nötig
- ❌ **Nicht konform** – Anforderung nicht erfüllt, Korrektur nötig
- ℹ️ **N/A** – Nicht anwendbar für diese Implementierung

---

## 1. Extension-Registrierung

| Anforderung | Ist-Zustand | Abweichung | Massnahme |
|-------------|-------------|------------|-----------|
| Extension-ID `io.modelcontextprotocol/skills` | ✅ `SKILLS_EXTENSION_ID = "io.modelcontextprotocol/skills"` in `mcp_server.py:46` | Keine | Keine |
| Capability-Ankündigung unter `ServerCapabilities.extensions` | ✅ `server.extensions[SKILLS_EXTENSION_ID] = {}` in `mcp_server.py:267` | Keine | Keine |
| Request-Handler `skills/list` registriert | ✅ `server.add_request_handler("skills/list", ...)` in `mcp_server.py:263` | Keine | Keine |
| Request-Handler `skills/get` registriert | ✅ `server.add_request_handler("skills/get", ...)` in `mcp_server.py:264` | Keine | Keine |
| Kompatibilität mit MCP SDK | ✅ SDK 2.3.0 unterstützt `add_request_handler` und `extensions` | Keine | Keine |
| Keine Konflikte mit MCP-Core-Methoden | ✅ `skills/list` und `skills/get` sind keine Spec-Methoden | Keine | Keine |

---

## 2. `skills/list`

| Anforderung | Ist-Zustand | Abweichung | Massnahme |
|-------------|-------------|------------|-----------|
| Vollständige Skill-Auflistung | ✅ Listet Skills mit vollständigen Ressourcen-Manifesten | Keine | Keine |
| Korrektes Antwortformat gemäß Spezifikation | ✅ `{resultType: "complete", skills: [{uri, frontmatter, resources: [{uri, digest, size}]}]}` | Keine | Keine |
| Vollständige Ressourcenmanifeste | ✅ `resources`-Array mit `uri`, `digest`, `size` pro Datei | Keine | Keine |
| URI für jede veröffentlichte Datei | ✅ `skill://` URIs für jede Datei | Keine | Keine |
| SHA-256-Digest für jede Datei | ✅ `sha256:<hex>` Digest pro Datei | Keine | Keine |
| Dateigrößen | ✅ `size`-Felder pro Datei | Keine | Keine |
| Korrekte Behandlung verschachtelter Skills | ✅ Nested skills als eigene Skills, Enclosing-Skill listet nested files | Keine | Keine |
| Pagination | ✅ `cursor`/`nextCursor` implementiert, Einträge atomar | Keine | Keine |
| Korrekte Profilberechtigungen | ✅ `skill_allowed(profile, name)` Filterung | Keine | Keine |

---

## 3. `skills/get`

| Anforderung | Ist-Zustand | Abweichung | Massnahme |
|-------------|-------------|------------|-----------|
| Skill anhand seiner Identität abrufen | ✅ URI-basierte Abfrage (`params.uri`) | Keine | Keine |
| Korrektes Antwortformat | ✅ `{resultType: "complete", skill: {uri, frontmatter, resources}}` | Keine | Keine |
| Vollständige Skill-Metadaten | ✅ `frontmatter`-Objekt mit allen Feldern | Keine | Keine |
| Vollständiges Ressourcenmanifest | ✅ `resources`-Array mit `uri`, `digest`, `size` | Keine | Keine |
| Verhalten bei unbekannten Skills | ✅ `-32602` (Invalid params) | Keine | Keine |
| Verhalten bei deaktivierten Skills | ✅ `-32602` (Invalid params) | Keine | Keine |
| Direkte Anfragen ohne vorherige `skills/list` | ✅ Funktioniert (URI-basierte Abfrage möglich) | Keine | Keine |

---

## 4. MCP Resources

| Anforderung | Ist-Zustand | Abweichung | Massnahme |
|-------------|-------------|------------|-----------|
| Standardkonforme `skill://`-URI-Konvention | ✅ `skill://<skill-path>/<file>` implementiert | Keine | Keine |
| Abruf der `SKILL.md` über `resources/read` | ✅ `resources/read`-Handler für `skill://` URIs | Keine | Keine |
| Abruf sämtlicher unterstützender Dateien | ✅ `resources/read` für scripts/, references/, assets/ | Keine | Keine |
| Zugriff auf Scripts, References und Assets | ✅ `resources/read`-Handler | Keine | Keine |
| Korrekte Zuordnung von URI und physischem Dateipfad | ✅ URI-Zuordnung zu physischen Pfaden | Keine | Keine |
| Konsistente Behandlung verschachtelter Verzeichnisse | ✅ Rekursive Discovery + URI-Semantik | Keine | Keine |
| Keine unberechtigten Dateizugriffe | ✅ Whitelist-basierte Zugriffskontrolle | Keine | Keine |

---

## 5. `resources/directory/read`

| Anforderung | Ist-Zustand | Abweichung | Massnahme |
|-------------|-------------|------------|-----------|
| Optional, gated behind `directoryRead` | ℹ️ Nicht implementiert | Nicht erforderlich (optional) | Keine |
| Verzeichnis-URI-Konvention | ℹ️ Nicht implementiert | Nicht erforderlich | Keine |
| Pagination | ℹ️ Nicht implementiert | Nicht erforderlich | Keine |

**Entscheidung:** `resources/directory/read` ist optional und wird nicht implementiert, da die SEP-2640-Spezifikation dies als optionale Erweiterung definiert.

---

## 6. Sicherheitsprüfung

| Anforderung | Ist-Zustand | Abweichung | Massnahme |
|-------------|-------------|------------|-----------|
| Deaktivierter Skill nicht über `skills/get` abrufbar | ✅ `-32602` Error-Code | Keine | Keine |
| Deaktivierter Skill nicht über Resource-URI abrufbar | ✅ `-32602` Error-Code | Keine | Keine |
| Unterstützende Dateien keine Umgehung der Skill-Berechtigungen | ✅ Profil-Check in `resources/read` | Keine | Keine |
| Path-Traversal auf allen Zugriffspfaden verhindert | ✅ `_is_safe_path` Prüfung | Keine | Keine |
| Symlinks keine Zugriffe außerhalb des Skill-Verzeichnisses | ✅ Symlink-Ablehnung in Discovery + `resources/read` | Keine | Keine |
| Dateigrößen- und Verzeichnislimits auch beim direkten Abruf | ✅ Limits in `_collect_skill_files` + `resources/read` | Keine | Keine |
| Checksums mit tatsächlichem Dateiinhalt übereinstimmend | ✅ SHA-256-Digest pro Datei im Manifest | Keine | Keine |
| Änderungen an Dateien während eines Abrufs keine inkonsistenten Manifeste | ⚠️ Keine Manifest-Caching | Point-in-time Snapshot | Keine |
| Profilisolation vollständig erhalten | ✅ `skill_allowed` mit Profil-Kontext | Keine | Keine |

---

## 7. Interoperabilitätstests

| Anforderung | Ist-Zustand | Abweichung | Massnahme |
|-------------|-------------|------------|-----------|
| Client verbindet sich mit dem Gateway | ✅ Standard MCP-Verbindung | Keine | Keine |
| Client erkennt die Skills Extension | ✅ Capability-Ankündigung + skills/list aufrufbar | Keine | Keine |
| Client ruft `skills/list` auf | ✅ SEP-2640-konformes Format | Keine | Keine |
| Client ruft `skills/get` auf | ✅ SEP-2640-konformes Format | Keine | Keine |
| Client liest `SKILL.md` über MCP Resources | ✅ `resources/read`-Handler | Keine | Keine |
| Client liest zusätzliche Datei aus `scripts/` | ✅ `resources/read`-Handler | Keine | Keine |
| Client liest Datei aus `references/` | ✅ `resources/read`-Handler | Keine | Keine |
| Client versucht Zugriff auf deaktivierten Skill | ✅ `-32602` Error-Code | Keine | Keine |
| Client versucht nicht autorisierter direkter Resource-Zugriff | ✅ `-32602` Error-Code | Keine | Keine |
| Client ruft verschachtelten Skill ab | ✅ Nested-Skill-Semantik | Keine | Keine |

---

## Zusammenfassung

### Konform (✅)
- Extension-Registrierung (ID, Capability, Handler)
- `skills/list`: SEP-2640-konformes Format mit Ressourcen-Manifesten
- `skills/get`: URI-basierte Abfrage mit `-32602` Error-Code
- MCP Resources: `skill://` URI-Handler mit Sicherheitsprüfungen
- Path-Traversal-Schutz
- Symlink-Ablehnung
- Dateigrößen- und Verzeichnislimits
- SHA-256-Digests pro Datei
- Profilisolation
- Pagination (cursor/nextCursor)
- Nested-Skill-Semantik

### Teilweise konform (⚠️)
- Manifest-Caching: Point-in-time Snapshot, kein Caching (SEP-2640-konform)

### Nicht konform (❌)
- Keine

### Nicht anwendbar (ℹ️)
- `resources/directory/read`: Optional, nicht implementiert

---

## Erforderliche Korrekturen (abgeschlossen)

1. **`skills/list` Antwortformat korrigieren:** ✅
   - `uri` statt `name` als Identifier
   - `frontmatter` statt `description`, `version`, `modes`
   - `resources`-Array mit `uri`, `digest`, `size` pro Datei

2. **`skills/get` Antwortformat korrigieren:** ✅
   - `uri` als Identifier (statt `name`)
   - `skill`-Objekt mit `uri`, `frontmatter`, `resources`

3. **Error-Codes korrigieren:** ✅
   - `-32602` (Invalid params) statt `ValueError` für unbekannte/deaktivierte Skills

4. **`skill://` Resource-Handler implementieren:** ✅
   - `resources/read` für `skill://<skill-path>/SKILL.md`
   - `resources/read` für `skill://<skill-path>/<file-path>`
   - URI-Zuordnung zu physischen Dateipfaden
   - Sicherheitsprüfungen (Path-Traversal, Symlinks, Limits)

5. **Pagination implementieren:** ✅
   - `skills/list` mit `cursor` und `nextCursor`

6. **Nested-Skill-Semantik implementiert:** ✅
   - Nested skills als eigene Skills in `skills/list`
   - Enclosing skill's `resources` enthält nested skill files

7. **Checksummen pro Datei berechnet:** ✅
   - SHA-256-Digest für jede Datei im `resources`-Array

---

## Bekannte Einschränkungen

1. **Protocol-Version 2025-11-25:** Die `extensions`-Capability wird auf 
   Protocol-Version 2025-11-25 nicht über `ServerCapabilities.extensions` 
   angekündigt (das Wire-Model dieser Version hat kein `extensions`-Feld).
   Die Extension-Discovery funktioniert über `skills/list`/`skills/get`.
   Für Protocol-Version 2026-07-28+ wird die Extension über 
   `ServerCapabilities.extensions` angekündigt.

2. **Manifest-Caching:** SEP-2640 definiert Point-in-time Snapshots.
   Änderungen an Skill-Dateien nach dem Abruf eines Manifests führen 
   zu Digest-Mismatches. Der Client muss `skills/get` oder `skills/list` 
   erneut aufrufen, um aktuelle Digests zu erhalten.