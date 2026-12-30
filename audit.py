"""Audit-Modul: Audit-Log, Hintergrund-Writer und Statistik-Aggregation.

Aus gateway.py ausgelagert (T9-Modularisierung). gateway.py importiert die
Namen wieder (AuditMixin, audit_admin, audit_admin_for, aggregate_audit,
_audit_files, _SECURITY_TOOLS, audit_log, _audit_handler, AUDIT_PATH),
damit bestehende Aufrufer und Tests unverändert bleiben.

AUDIT_PATH bleibt in gateway.py definiert (Tests patchen gateway.AUDIT_PATH);
die Funktionen hier lesen den Wert zur Laufzeit aus dem gateway-Modul.
"""
from __future__ import annotations

import asyncio
import json
import logging
import logging.handlers
import queue
import time
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from gateway import Gateway

# Eigener Logger für Audit-Ereignisse, getrennt von den System-Logs.
# Stderr-Handler wird entfernt, damit Audit-Einträge nicht ins
# System-Log (stderr) laufen — nur in die eigene Audit-Datei.
audit_log = logging.getLogger("mcp-gateway.audit")
audit_log.propagate = False
audit_log.setLevel(logging.INFO)
_audit_handler: logging.Handler | None = None

# System-Logger für Warnungen (derselbe Logger wie in gateway.py).
log = logging.getLogger("mcp-gateway")


def _audit_path() -> Path:
    """AUDIT_PATH aus dem gateway-Modul auflösen (zur Laufzeit).

    Tests patchen gateway.AUDIT_PATH; die Aufrufe hier müssen den
    aktuellen Wert sehen, deshalb keine eigene Kopie des Pfads.
    """
    import gateway
    return gateway.AUDIT_PATH


class AuditMixin:
    """Audit-Funktionen für Gateway-Instanzen (Mixin).

    Die Methoden wurden unverändert aus der Gateway-Klasse in
    gateway.py ausgelagert; Gateway erbt von diesem Mixin.
"""

    def _ensure_audit_handler(self) -> None:
        """Datei-Handler für audit_log einrichten (einmalig, idempotent).
        
        RotatingFileHandler: Rotation über maxBytes/backupCount — der
        Dateideskriptor wird beim Rotieren korrekt neu geöffnet, sodass
        nach der Rotation in die NEUE audit.log geschrieben wird
        (der alte Bug: rename() ließ den Handler auf die rotierte Datei zeigen).
        Handler wird neu erstellt, wenn sich der Pfad ändert (z.B. in Tests).
        """
        global _audit_handler
        # Prüfen ob Handler existiert und zum aktuellen Pfad passt
        if _audit_handler is not None:
            if hasattr(_audit_handler, 'baseFilename') and _audit_handler.baseFilename == str(_audit_path()):
                return
            # Pfad hat sich geändert — alten Handler entfernen und schließen
            audit_log.removeHandler(_audit_handler)
            try:
                _audit_handler.close()
            except Exception:
                pass
            _audit_handler = None
        try:
            _audit_path().parent.mkdir(parents=True, exist_ok=True)
            handler = logging.handlers.RotatingFileHandler(
                _audit_path(), maxBytes=15 * 1024 * 1024, backupCount=5, encoding="utf-8")
            handler.setFormatter(logging.Formatter("%(message)s"))
            audit_log.addHandler(handler)
            _audit_handler = handler
        except Exception as e:
            log.warning("audit handler setup failed: %s", e)

    def audit(self, tool: str, upstream: str, args: dict, ok: bool, err: str = "",
              profile: str = "", kind: str = "tool_call", client_ip: str = "") -> None:
        """Audit-Ereignis schreiben.
        
        kind: "tool_call" | "security" | "lifecycle". Security-Events werden
        pro Client-IP rate-limitiert (config.audit_rate_limit_per_minute);
        darüber wird nur ein Sammeleintrag "suppressed: n" geschrieben.
        Der Eintrag landet in einer Queue; ein Hintergrund-Writer (Task)
        schreibt sie in die Datei — der Event-Loop wird nicht blockiert.
        """
        # Redaction: sensible Felder in args maskieren (rekursiv, Substring-Match)
        SENSITIVE_PATTERNS = ('password', 'passwd', 'secret', 'token', 'api_key', 'apikey', 'authorization', 'credential')
        def redact_dict(d: dict) -> dict:
            result = {}
            for k, v in d.items():
                kl = str(k).lower()
                # Substring-Match für sensible Felder
                if any(p in kl for p in SENSITIVE_PATTERNS) or kl == 'key':
                    result[k] = '***'
                elif isinstance(v, dict):
                    result[k] = redact_dict(v)
                elif isinstance(v, list):
                    result[k] = [redact_dict(item) if isinstance(item, dict) else item for item in v]
                else:
                    result[k] = v
            return result
        
        redacted = redact_dict(args or {})
        entry = {
            "ts": time.time(),
            "kind": kind,
            "tool": tool,
            "upstream": upstream,
            "args": redacted,
            "ok": ok,
            "error": err if not ok else None,
        }
        if profile:
            entry["profile"] = profile
        
        # Security-Events rate-limitieren (pro Client-IP, Fenster = 1 Minute).
        # Beim Überschreiten wird NICHT pro Ereignis geschrieben — nur gezählt.
        # Ein Sammeleintrag "audit_suppressed" entsteht genau einmal pro IP
        # und Fenster (beim Fensterwechsel) bzw. beim Shutdown.
        if kind == "security" and not self._security_event_allowed(client_ip):
            return
        
        # Asynchron über die begrenzte Queue (nie synchron im Event-Loop
        # schreiben). Bei Überlauf: Eintrag verwerfen und zählen.
        # Zuerst einreihen, dann Writer sicherstellen — sonst würde der
        # synchrone Fallback (kein Event-Loop, z.B. Tests) eine leere
        # Queue abarbeiten und der Eintrag bliebe dauerhaft liegen.
        self._enqueue_audit(entry)
        self._ensure_audit_writer()
    
    def _security_event_allowed(self, client_ip: str) -> bool:
        """Rate-Limit für Security-Events: pro IP max. N Einträge/Minute.
        
        Wird das Limit überschritten, wird nur gezählt (kein Schreiben pro
        Ereignis, nie synchron im Event-Loop). Ein Sammeleintrag
        "audit_suppressed" wird genau einmal pro IP und Fenster geschrieben
        — beim Fensterwechsel oder beim Shutdown (siehe flush_suppressed).
        Die Datenstruktur ist speicherbegrenzt (max. 1000 IPs).
        """
        ip = client_ip or "unknown"
        now = time.time()
        # Speicherbegrenzung: alte IPs verwerfen
        if len(self._security_rate) > 1000:
            for old_ip in list(self._security_rate.keys())[:200]:
                self._security_rate.pop(old_ip, None)
        rec = self._security_rate.setdefault(ip, {"count": 0, "window_start": now, "suppressed": 0})
        # Fenster (1 Minute) zurücksetzen — Sammeleintrag für das alte Fenster
        # genau EINMAL (über die Queue, nicht synchron im Event-Loop).
        if now - rec["window_start"] >= 60.0:
            if rec["suppressed"] > 0:
                self._enqueue_audit({
                    "ts": now, "kind": "security", "tool": "audit_suppressed",
                    "upstream": "", "args": {"ip": ip, "window_start": rec["window_start"],
                                             "suppressed": rec["suppressed"]},
                    "ok": False, "error": "rate limited",
                })
            rec["count"] = 0
            rec["window_start"] = now
            rec["suppressed"] = 0
        limit = max(1, int(getattr(self.config, "audit_rate_limit_per_minute", 10)))
        if rec["count"] < limit:
            rec["count"] += 1
            return True
        rec["suppressed"] += 1
        return False
    
    def flush_suppressed(self) -> None:
        """Offene 'audit_suppressed'-Zähler der Security-Rate-Limits schreiben.
        
        Genau ein Sammeleintrag pro IP und Fenster; wird beim Fensterwechsel
        (in _security_event_allowed) und beim Shutdown aufgerufen.
        """
        now = time.time()
        for ip, rec in self._security_rate.items():
            if rec["suppressed"] > 0:
                self._enqueue_audit({
                    "ts": now, "kind": "security", "tool": "audit_suppressed",
                    "upstream": "", "args": {"ip": ip, "window_start": rec["window_start"],
                                             "suppressed": rec["suppressed"]},
                    "ok": False, "error": "rate limited",
                })
                rec["suppressed"] = 0
    
    def _enqueue_audit(self, entry: dict) -> None:
        """Audit-Eintrag in die begrenzte Queue legen (nie synchron schreiben).
        
        Bei Überlauf (queue.Full) wird der Eintrag verworfen und gezählt.
        """
        try:
            self._audit_queue.put_nowait(entry)
        except queue.Full:
            self._audit_dropped += 1
    
    def _ensure_audit_writer(self) -> None:
        """Hintergrund-Writer-Task starten (Referenz wird gehalten).
        
        Läuft kein Event-Loop (z.B. in Tests/skriptartigen Aufrufen), wird
        die Queue direkt abgearbeitet (synchroner Fallback außerhalb des
        laufenden Servers).
        """
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            self._drain_audit_queue()
            return
        if self._audit_writer_task is not None and not self._audit_writer_task.done():
            return
        self._audit_writer_task = loop.create_task(self._audit_writer())
    
    def _drain_audit_queue(self) -> None:
        """Queue synchron abarbeiten (Fallback ohne Event-Loop / Tests)."""
        while True:
            try:
                entry = self._audit_queue.get_nowait()
            except queue.Empty:
                break
            if entry is not None:
                self._write_audit_sync(entry)
    
    async def _audit_writer(self) -> None:
        """Verarbeitet die Audit-Queue im Hintergrund (to_thread für Datei-I/O)."""
        while True:
            # Mit Timeout warten: ein unbegrenzt blockierender Worker-Thread
            # verhindert sonst das Beenden des Event-Loops.
            try:
                entry = await asyncio.to_thread(self._audit_queue.get, True, 0.5)
            except queue.Empty:
                continue
            if entry is None:  # Stop-Signal
                break
            await asyncio.to_thread(self._write_audit_sync, entry)
    
    async def shutdown_audit(self) -> None:
        """Audit-Queue beim Shutdown leeren und Writer-Task beenden.
        
        Offene 'audit_suppressed'-Zähler werden vorher in die Queue
        geschrieben (genau ein Sammeleintrag pro IP und Fenster).
        """
        self.flush_suppressed()
        if self._audit_writer_task is not None and not self._audit_writer_task.done():
            # Writer-Task sauber beenden (Stop-Signal nach der Queue)
            self._audit_queue.put_nowait(None)
            try:
                await asyncio.wait_for(self._audit_writer_task, timeout=10)
            except (asyncio.TimeoutError, asyncio.CancelledError, Exception):
                self._audit_writer_task.cancel()
            self._audit_writer_task = None
        else:
            # Kein Writer-Task (z.B. Tests ohne Event-Loop): Queue abarbeiten
            self._drain_audit_queue()
        # Handler schließen
        global _audit_handler
        if _audit_handler is not None:
            audit_log.removeHandler(_audit_handler)
            try:
                _audit_handler.close()
            except Exception:
                pass
            _audit_handler = None
    
    def _write_audit_sync(self, entry: dict) -> None:
        """Audit-Eintrag synchron in Datei schreiben.
        
        Rotation übernimmt der RotatingFileHandler (maxBytes=15MB,
        backupCount=5) — keine manuelle rename()-Logik mehr.
        """
        # Write über separaten Logger (Datei-Handler, nicht System-Log)
        self._ensure_audit_handler()
        audit_log.info(json.dumps(entry))



def _audit_files() -> list[Path]:
    """Audit-Log plus rotierte Dateien, älteste zuerst.
    
    Namenskonvention des RotatingFileHandler: audit.log.1 ... audit.log.5
    (1 = älteste Rotation). Zusätzlich wird das alte Format
    audit.<ts>.log unterstützt (Altbestände).
    """
    audit_path = _audit_path()
    stem = audit_path.name
    rotated = sorted(audit_path.parent.glob(f"{stem}.*"),
                     key=lambda p: p.name)
    files = rotated + ([audit_path] if audit_path.exists() else [])
    return files


def aggregate_audit(since: float | None = None, until: float | None = None) -> dict:
    """Aggregiert Tool-Nutzungen aus dem Audit-Log.

    Liest audit.log (+ rotierte Dateien) und zählt pro Tool/Upstream:
    Aufrufe, Fehler, letzter Aufruf sowie Tages-Sums. Kein eigener State —
    die Daten stammen ausschließlich aus dem vorhandenen Audit-Log.
    """
    by_tool: dict[str, dict] = {}
    by_day: dict[str, dict] = {}
    by_day_upstream: dict[str, dict[str, int]] = {}
    by_hour_upstream: dict[str, dict[str, int]] = {}
    # Aggregation pro Profil ("main" = Main-Token ohne Profil)
    by_profile: dict[str, dict] = {}
    profile_by_tool: dict[str, dict[str, dict]] = {}
    profile_by_day: dict[str, dict[str, dict]] = {}
    profile_by_day_upstream: dict[str, dict[str, dict[str, int]]] = {}
    profile_by_hour_upstream: dict[str, dict[str, dict[str, int]]] = {}
    total = errors = 0
    for path in _audit_files():
        try:
            with path.open("r") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        entry = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    ts = entry.get("ts")
                    if not isinstance(ts, (int, float)):
                        continue
                    if since is not None and ts < since:
                        continue
                    if until is not None and ts > until:
                        continue
                    tool = entry.get("tool", "?")
                    upstream = entry.get("upstream", "?")
                    profile = entry.get("profile") or "main"
                    # Nur "tool_call"-Einträge zählen. Altzeilen ohne "kind"
                    # gelten als tool_call, außer Security-Events
                    # (mcp_auth_failed, stdio_spawn, audit_suppressed).
                    kind = entry.get("kind", "tool_call")
                    if kind != "tool_call" or tool in _SECURITY_TOOLS:
                        continue
                    key = f"{upstream}:{tool}"
                    ok = bool(entry.get("ok", True))
                    rec = by_tool.setdefault(key, {
                        "tool": tool, "upstream": upstream,
                        "calls": 0, "errors": 0, "last_used": 0.0,
                    })
                    rec["calls"] += 1
                    rec["last_used"] = max(rec["last_used"], ts)
                    if not ok:
                        rec["errors"] += 1
                    day = time.strftime("%Y-%m-%d", time.gmtime(ts))
                    drec = by_day.setdefault(day, {"day": day, "calls": 0, "errors": 0})
                    drec["calls"] += 1
                    if not ok:
                        drec["errors"] += 1
                    # Aufschlüsselung pro Tag + Upstream
                    day_up = by_day_upstream.setdefault(day, {})
                    day_up[upstream] = day_up.get(upstream, 0) + 1
                    # Aufschlüsselung pro Stunde + Upstream (Stunde als "YYYY-MM-DDTHH")
                    hour = time.strftime("%Y-%m-%dT%H", time.gmtime(ts))
                    hour_up = by_hour_upstream.setdefault(hour, {})
                    hour_up[upstream] = hour_up.get(upstream, 0) + 1
                    # Pro Profil: Summen, Tool-Aufrufe, Tages-/Stunden-Sums
                    prec = by_profile.setdefault(profile, {
                        "profile": profile, "calls": 0, "errors": 0, "last_used": 0.0,
                    })
                    prec["calls"] += 1
                    prec["last_used"] = max(prec["last_used"], ts)
                    if not ok:
                        prec["errors"] += 1
                    ptool = profile_by_tool.setdefault(profile, {})
                    ptrec = ptool.setdefault(f"{upstream}:{tool}", {
                        "tool": tool, "upstream": upstream,
                        "calls": 0, "errors": 0, "last_used": 0.0,
                    })
                    ptrec["calls"] += 1
                    ptrec["last_used"] = max(ptrec["last_used"], ts)
                    if not ok:
                        ptrec["errors"] += 1
                    pday = profile_by_day.setdefault(profile, {})
                    pdrec = pday.setdefault(day, {"day": day, "calls": 0, "errors": 0})
                    pdrec["calls"] += 1
                    if not ok:
                        pdrec["errors"] += 1
                    pd_up = profile_by_day_upstream.setdefault(profile, {}).setdefault(day, {})
                    pd_up[upstream] = pd_up.get(upstream, 0) + 1
                    ph_up = profile_by_hour_upstream.setdefault(profile, {}).setdefault(hour, {})
                    ph_up[upstream] = ph_up.get(upstream, 0) + 1
                    total += 1
                    if not ok:
                        errors += 1
        except OSError as e:
            log.warning("stats: could not read %s: %s", path, e)
    tools_out = sorted(by_tool.values(), key=lambda r: (-r["calls"], r["tool"]))
    days_out = sorted(by_day.values(), key=lambda r: r["day"])
    profiles_out = sorted(by_profile.values(), key=lambda r: (-r["calls"], r["profile"]))
    return {
        "since": since,
        "until": until,
        "total_calls": total,
        "errors": errors,
        "by_tool": tools_out,
        "by_day": days_out,
        "by_day_upstream": {k: by_day_upstream[k] for k in sorted(by_day_upstream)},
        "by_hour_upstream": {k: by_hour_upstream[k] for k in sorted(by_hour_upstream)},
        "by_profile": profiles_out,
        "profile_by_tool": {
            p: sorted(recs.values(), key=lambda r: (-r["calls"], r["tool"]))
            for p, recs in profile_by_tool.items()
        },
        "profile_by_day": {
            p: sorted(recs.values(), key=lambda r: r["day"])
            for p, recs in profile_by_day.items()
        },
        "profile_by_day_upstream": {
            p: {k: profile_by_day_upstream[p][k] for k in sorted(profile_by_day_upstream[p])}
            for p in profile_by_day_upstream
        },
        "profile_by_hour_upstream": {
            p: {k: profile_by_hour_upstream[p][k] for k in sorted(profile_by_hour_upstream[p])}
            for p in profile_by_hour_upstream
        },
    }


# Security-Event-Tools: erscheinen NICHT als Tool-Calls in Stats/Metrics
_SECURITY_TOOLS = frozenset({"mcp_auth_failed", "stdio_spawn", "audit_suppressed",
                             "login_failed"})


def audit_admin_for(gateway: "Gateway", action: str, target: str, old=None, new=None) -> None:
    """Audit-Eintrag für eine konkrete Gateway-Instanz schreiben.
    
    Wie audit_admin(), aber ohne globale Referenz: der Eintrag wird
    direkt über die Queue der übergebenen Instanz einreiht. Damit
    funktioniert die Protokollierung auch, wenn _gateway_instance
    nicht gesetzt ist (Dependency Injection).
    """
    if gateway is None:
        log.warning("audit_admin_for aufgerufen, aber Gateway-Instanz nicht verfügbar")
        return
    _write_audit_entry(gateway, action, target, old, new)


def audit_admin(action: str, target: str, old=None, new=None) -> None:
    """Audit-Eintrag für Admin-Aktionen schreiben.
    
    kind="admin", mit Redaction für sensible Felder.
    Maskierung erfolgt nach Feldnamen (nicht nach String-Länge):
    - Felder mit sensitiven Namen (password, token, api_key, ...) werden
      zu '***' — auch bei kurzen Werten.
    - Das Feld 'env' (dict): alle Werte werden maskiert (Secrets-Leak).
    - Andere Werte (Namen, Pfade) bleiben sichtbar.
    """
    # Die globale Referenz bleibt in gateway.py (dort wird sie gesetzt);
    # audit.py liest sie zur Laufzeit aus dem gateway-Modul.
    import gateway as _gw_module
    if _gw_module._gateway_instance is None:
        log.warning("audit_admin aufgerufen, aber Gateway-Instanz nicht verfügbar")
        return
    _write_audit_entry(_gw_module._gateway_instance, action, target, old, new)


def _write_audit_entry(gateway: "Gateway", action: str, target: str, old=None, new=None) -> None:
    """Gemeinsamer Kern von audit_admin()/audit_admin_for(): Redaction + Queue."""
    # Redaction: sensible Felder NACH FELDNAMEN maskieren
    SENSITIVE_PATTERNS = ('password', 'passwd', 'secret', 'token', 'api_key', 'apikey', 'authorization', 'credential')
    
    def _is_sensitive_name(name: str) -> bool:
        kl = str(name).lower()
        return kl == 'key' or any(p in kl for p in SENSITIVE_PATTERNS)
    
    def redact_value(v, field_name: str = ""):
        if v is None:
            return None
        if isinstance(v, str):
            # Reiner String-Wert ohne Feldnamen-Kontext (old/new direkt als
            # String übergeben): kein Feldname vorhanden. Ein als Token
            # erkennbarer Wert (lang, kein Leerzeichen, kein Pfad/Name) wird
            # maskiert; Namen und Pfade bleiben sichtbar.
            # Phase 2: Interner Skill-Server-Name ist kein Secret
            if v == "internal-skills":
                return v
            if len(v) > 10 and ' ' not in v and not v.startswith('/'):
                return '***'
            return v
        if isinstance(v, dict):
            result = {}
            for k, val in v.items():
                kl = str(k).lower()
                # env-Feld: alle Werte maskieren (Secrets-Leak)
                if kl == 'env':
                    result[k] = {kk: '***' for kk in (val if isinstance(val, dict) else [])}
                elif _is_sensitive_name(kl):
                    result[k] = '***'
                else:
                    result[k] = redact_value(val, kl)
            return result
        if isinstance(v, list):
            return [redact_value(item, field_name) for item in v]
        return v
    
    redacted_old = redact_value(old)
    redacted_new = redact_value(new)
    
    entry = {
        "ts": time.time(),
        "kind": "admin",
        "action": action,
        "target": target,
        "old": redacted_old,
        "new": redacted_new,
    }
    
    # Eintrag über die begrenzte Queue einreihen und Writer sicherstellen
    # (nie direkt in die Queue — sonst könnte der Eintrag bei Überlauf
    # verloren gehen und der Writer läuft nicht an).
    gateway._enqueue_audit(entry)
    gateway._ensure_audit_writer()
