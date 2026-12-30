// =========================================================================
// Core (C2-Modularisierung von app.js — reine Code-Verschiebung):
// globale Variablen, Modal-Baustein, System-Subtabs, i18n,
// Escaping, Pagination, Toast/Confirm und API-Helfer.
// =========================================================================
// Globale Variablen (TDZ-Fix: Deklarationen vor Verwendung)
let statsData = null;
let statsProfile = null; // null = alle Profile
let dayUpstreamChart = null;

// User Management
let currentUser = null;

async function loadCurrentUser() {
  try {
    const response = await fetch('/api/me');
    if (response.ok) {
      currentUser = await response.json();
    }
  } catch (e) {
    console.error('Failed to load current user:', e);
  }
}

// Icon-Hilfsfunktion: SVG aus dem Sprite (aria-hidden, dekorativ)
function iconSvg(id) {
  return `<svg class="icon" aria-hidden="true"><use href="#${id}"></use></svg>`;
}

// =========================================================================
// Barrierefreiheit (Q5): Tastatur-Helfer für dynamisch gerenderte Elemente.
// =========================================================================

// Klickbare Elemente (div/span mit click-Listener) erhalten
// role="button" + tabindex="0" + Enter/Space-Bedienung.
function makeKeyboardClickable(el, onClick) {
  el.setAttribute('role', 'button');
  el.setAttribute('tabindex', '0');
  el.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' || e.key === ' ' || e.key === 'Spacebar') {
      e.preventDefault();
      onClick(e);
    }
  });
  el.addEventListener('click', onClick);
}

// Roving-Tabindex + Pfeiltasten/Home/End für eine role="tablist".
// Die aktiven Tabs haben tabindex="0", inaktive "-1"; Pfeiltasten
// verschieben den Fokus, Enter/Space aktiviert (Klick-Handler wirkt).
function initTablistKeyboard(tablist) {
  if (!tablist) return;
  const tabs = [...tablist.querySelectorAll('[role="tab"]')];
  tabs.forEach((t, i) => t.setAttribute('tabindex', t.getAttribute('aria-selected') === 'true' ? '0' : '-1'));
  tablist.addEventListener('keydown', (e) => {
    const idx = tabs.indexOf(document.activeElement);
    if (idx === -1) return;
    let next = null;
    if (e.key === 'ArrowRight') next = (idx + 1) % tabs.length;
    else if (e.key === 'ArrowLeft') next = (idx - 1 + tabs.length) % tabs.length;
    else if (e.key === 'Home') next = 0;
    else if (e.key === 'End') next = tabs.length - 1;
    if (next !== null) {
      e.preventDefault();
      tabs.forEach((t, i) => t.setAttribute('tabindex', i === next ? '0' : '-1'));
      tabs[next].focus();
    }
  });
}



// =========================================================================
// Gemeinsamer Modal-Baustein (Phase 7): genau eine Implementierung für alle
// Dialoge. Fokus auf das erste Feld, Escape schließt (Listener am document,
// solange offen), Fokus-Falle, Fokus zurück nach dem Schließen,
// role="dialog", aria-modal, aria-labelledby.
//
// Barrierefreiheit (Q5):
// - Nur der oberste Dialog reagiert auf Escape/Tab (verschachtelte
//   Bestätigungen: Escape schließt zuerst den obersten).
// - Der Dialog-Container selbst ist fokussierbar (tabindex="-1"), damit
//   der Fokus immer in den Dialog hinein gelandet ist.
// - Fokus wird vor dem Schließen auf den Auslöser zurückgegeben
//   (onClose), auch bei verschachtelten Dialogen (Stack-Ordnung).
// =========================================================================
const _modalStack = [];

// Fokus-Falle: nur für den obersten Dialog-Stack-Eintrag
function _modalFocusTrap(dialog, e) {
  const focusables = [...dialog.querySelectorAll(
    'button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])')]
    .filter(el => !el.disabled && el.offsetParent !== null);
  if (!focusables.length) { e.preventDefault(); dialog.focus(); return; }
  const first = focusables[0];
  const last = focusables[focusables.length - 1];
  const active = document.activeElement;
  if (!dialog.contains(active)) { e.preventDefault(); first.focus(); return; }
  if (e.shiftKey && active === first) {
    e.preventDefault();
    last.focus();
  } else if (!e.shiftKey && active === last) {
    e.preventDefault();
    first.focus();
  }
}

function openModal({ title, bodyHtml, buttons, onClose }) {
  const overlay = document.createElement('div');
  overlay.className = 'modal-overlay active';
  overlay.setAttribute('role', 'dialog');
  overlay.setAttribute('aria-modal', 'true');

  const titleId = 'gw-modal-title-' + Math.random().toString(36).slice(2);
  overlay.setAttribute('aria-labelledby', titleId);

  const dialog = document.createElement('div');
  dialog.className = 'modal';
  // Fokus kann auf den Dialog-Container selbst gesetzt werden (Fallback,
  // wenn der Body keine Bedienelemente enthält).
  dialog.setAttribute('tabindex', '-1');

  const h3 = document.createElement('h3');
  h3.id = titleId;
  h3.textContent = title;
  dialog.appendChild(h3);

  const body = document.createElement('div');
  body.className = 'modal-body';
  body.innerHTML = bodyHtml;
  dialog.appendChild(body);

  if (buttons && buttons.length) {
    const btnRow = document.createElement('div');
    btnRow.className = 'modal-buttons';
    for (const b of buttons) {
      const btn = document.createElement('button');
      btn.className = b.primary ? 'btn btn-primary' : 'btn';
      btn.textContent = b.label;
      if (b.icon) btn.innerHTML = iconSvg(b.icon) + '<span></span>';
      if (b.icon) btn.querySelector('span').textContent = b.label;
      btn.addEventListener('click', b.onClick);
      btnRow.appendChild(btn);
    }
    dialog.appendChild(btnRow);
  }

  overlay.appendChild(dialog);
  document.body.appendChild(overlay);

  const entry = { overlay, onClose };
  _modalStack.push(entry);

  const close = (result) => {
    const idx = _modalStack.indexOf(entry);
    if (idx === -1) return;
    _modalStack.splice(idx, 1);
    document.removeEventListener('keydown', onKeydown, true);
    overlay.remove();
    if (onClose) onClose(result);
  };

  // Escape/Tab: nur der oberste Dialog im Stack reagiert — bei
  // verschachtelten Bestätigungen schließt Escape zuerst den obersten.
  const onKeydown = (e) => {
    if (_modalStack[_modalStack.length - 1] !== entry) return;
    if (e.key === 'Escape') {
      e.stopPropagation();
      e.preventDefault();
      close(null);
    } else if (e.key === 'Tab') {
      // Fokus-Falle im Dialog
      _modalFocusTrap(dialog, e);
    }
  };
  document.addEventListener('keydown', onKeydown, true);

  // Klick auf Overlay schließt
  overlay.addEventListener('click', (e) => { if (e.target === overlay) close(null); });

  // Fokus auf das erste Feld (oder den ersten Button, sonst den Dialog)
  const firstField = dialog.querySelector('input:not([type="hidden"]), select, textarea');
  const firstBtn = dialog.querySelector('.modal-buttons .btn');
  (firstField || firstBtn || dialog).focus();

  return { overlay, dialog, body, close };
}











// Settings Sub-Tabs: Haupt-Tab-Leiste (#settings-tabs) wurde entfernt —
// nur noch die System-Subtabs (.agent-tab) mit activateSystemSubpage().

// System-Sub-Tabs (Assistent | Anzeige | Logs | LLM | Optimimizer |
// Sicherheit | Statistiken | Tool-Server) — gleiches Muster wie die
// Server-Sub-Tabs.
function activateSystemSubpage(subpage) {
  document.querySelectorAll('#system-tabs .agent-tab').forEach(t => {
    t.classList.remove('active');
    t.setAttribute('aria-selected', 'false');
    t.setAttribute('tabindex', '-1');
  });
  document.querySelectorAll('.system-subpage').forEach(p => p.classList.remove('active'));
  const tab = document.querySelector(`#system-tabs .agent-tab[data-subpage="${subpage}"]`);
  if (tab) {
    tab.classList.add('active');
    tab.setAttribute('aria-selected', 'true');
    tab.setAttribute('tabindex', '0');
  }
  const page = document.getElementById('settings-' + subpage);
  if (page) page.classList.add('active');
  // Subpage in localStorage speichern (F5 restoration)
  try { localStorage.setItem('activeSystemSubpage', subpage); } catch (e) {}
  // Daten lazy laden
  if (subpage === 'system-assistent') {
    renderSystemAssistentForm();
    // Optimizer-Box mitintegrieren (System → Assistent)
    renderAgentSettingsForm(_agentSchema || []);
  }
  if (subpage === 'system-llm') loadAgentSettings();
  if (subpage === 'system-logs') loadLogs();
}


// i18n - Internationalisierung
let currentLang = (() => { try { const l = localStorage.getItem('lang') || 'de'; return ['de', 'en'].includes(l) ? l : 'de'; } catch (e) { return 'de'; } })();
let translations = {};

// Sprachdateien laden (Fallback auf de, Phase 6.4)
async function loadTranslations(lang) {
  if (!lang) lang = 'de';
  try {
    let response = await fetch(`/locales/${lang}.json`);
    if (!response.ok && lang !== 'de') {
      // Fallback: Deutsche Locale laden
      response = await fetch('/locales/de.json');
      lang = 'de';
    }
    translations = await response.json();
    currentLang = lang;
    try { localStorage.setItem('lang', lang); } catch (e) {}
    updateUILanguage();
    // Startseite neu rendern, jetzt wo Übersetzungen verfügbar sind
    // (auch wenn keine Upstreams konfiguriert sind — leere Liste anzeigen)
    renderHomeServerList(_allUpstreams || []);
    // Initialize language select
    const langSelect = document.getElementById('language-select');
    if (langSelect) langSelect.value = lang;
  } catch (error) {
    console.error('Failed to load translations:', error);
  }
}

// Übersetzung holen (Bugfix: ""/0 gültige Werte, Phase 6.4)
function t(key) {
  const keys = key.split('.');
  let value = translations;
  for (const k of keys) {
    if (value && typeof value === 'object' && k in value) {
      value = value[k];
    } else {
      return key; // Fallback: Schlüssel zurückgeben
    }
  }
  return (typeof value === 'string') ? value : key;
}

// UI-Sprache aktualisieren (Kindelemente bleiben erhalten, Phase 6.4)
function updateUILanguage() {
  // Alle Elemente mit data-i18n Attribut übersetzen
  document.querySelectorAll('[data-i18n]').forEach(el => {
    const key = el.getAttribute('data-i18n');
    const translated = t(key);
    // Nur setzen wenn übersetzt (nicht der Schlüssel selbst) und
    // wenn das Element keine übersetzten Kindelemente enthält
    if (translated !== key && !el.querySelector('[data-i18n]')) {
      el.textContent = translated;
    }
  });

  // Alle Elemente mit data-i18n-placeholder Attribut übersetzen
  document.querySelectorAll('[data-i18n-placeholder]').forEach(el => {
    const key = el.getAttribute('data-i18n-placeholder');
    const translated = t(key);
    if (translated !== key) {
      el.placeholder = translated;
    }
  });

  // data-i18n-title / data-i18n-aria: title und aria-label übersetzen
  document.querySelectorAll('[data-i18n-title]').forEach(el => {
    const key = el.getAttribute('data-i18n-title');
    const translated = t(key);
    if (translated !== key) el.title = translated;
  });
  document.querySelectorAll('[data-i18n-aria]').forEach(el => {
    const key = el.getAttribute('data-i18n-aria');
    let translated = t(key);
    // Platzhalter wie {name}, {tool}, {server} ersetzen
    // (z.B. "{name} löschen" oder "{tool} ({server}) aktiv")
    if (translated !== key) {
      const name = el.getAttribute('data-i18n-aria-name');
      if (name !== null) translated = translated.replace('{name}', name);
      const tool = el.getAttribute('data-i18n-aria-tool');
      if (tool !== null) translated = translated.replace('{tool}', tool);
      const server = el.getAttribute('data-i18n-aria-server');
      if (server !== null) translated = translated.replace('{server}', server);
    }
    if (translated !== key) el.setAttribute('aria-label', translated);
  });

  // html lang Attribut setzen
  document.documentElement.lang = currentLang;

  // Datumsformat sprachabhängig (Phase 6.4)
  updateStatTime();
}

// Datumsformat sprachabhängig (Locale-Code aus currentLang)
function localeTag() {
  const map = { de: 'de-DE', en: 'en-US', fr: 'fr-FR', it: 'it-IT' };
  return map[currentLang] || 'de-DE';
}

function updateStatTime() {
  const el = document.getElementById('stat-time');
  if (!el) return;
  const now = new Date();
  el.textContent = now.toLocaleDateString(localeTag()) + ' ' + now.toLocaleTimeString(localeTag());
}

// Initial laden
loadTranslations(currentLang);

function escHtml(s) { return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;'); }
function escAttr(s) { return escHtml(s); }

// =========================================================================
// Pagination-Komponente (Phase 3): wiederverwendbar für Server, Tools, Logs.
// Zeigt maximal MAX_PAGE_BUTTONS Seitenzahlen aufs Mal; bei mehr Seiten
// wird ein "…"-Marker gesetzt. Optionaler Dropdown für die Anzahl
// Resultate pro Seite (25/50/100) via onPerPageChange.
const MAX_PAGE_BUTTONS = 15;
const PER_PAGE_OPTIONS = [25, 50, 100];

function renderPagination(container, total, page, perPage, onChange, onPerPageChange) {
  if (!container) return;
  container.innerHTML = '';
  if (total <= perPage && !onPerPageChange) { container.classList.add('pagination-hidden'); return; }
  container.classList.remove('pagination-hidden');
  const totalPages = Math.ceil(total / perPage) || 1;
  const start = total === 0 ? 0 : (page - 1) * perPage + 1;
  const end = Math.min(page * perPage, total);

  // Info-Text + Dropdown in einer gemeinsamen Zeile. Jedes Element in
  // einem eigenen div mit fester Breite — so hat der Info-Text genug
  // Platz, ohne dass die Zeile umbricht.
  const leftGroup = document.createElement('div');
  leftGroup.className = 'pagination-left';

  const infoCell = document.createElement('div');
  infoCell.className = 'pagination-info-cell';
  const info = document.createElement('span');
  info.className = 'pagination-info';
  info.textContent = `${start}–${end} von ${total}`;
  infoCell.appendChild(info);
  leftGroup.appendChild(infoCell);

  // Dropdown: Anzahl Resultate pro Seite — direkt neben dem Info-Text
  // in derselben Zeile, eigenes div mit fester Breite. Label davor.
  if (onPerPageChange) {
    const selCell = document.createElement('div');
    selCell.className = 'pagination-per-page-cell';
    const label = document.createElement('span');
    label.className = 'pagination-per-page-label';
    label.textContent = t('settings_page.rows_per_page');
    selCell.appendChild(label);
    const sel = document.createElement('select');
    sel.className = 'pagination-per-page';
    sel.setAttribute('aria-label', t('settings_page.results_per_page'));
    for (const n of PER_PAGE_OPTIONS) {
      const opt = document.createElement('option');
      opt.value = String(n);
      opt.textContent = String(n);
      if (n === perPage) opt.selected = true;
      sel.appendChild(opt);
    }
    sel.addEventListener('change', () => onPerPageChange(parseInt(sel.value, 10)));
    selCell.appendChild(sel);
    leftGroup.appendChild(selCell);
  }
  container.appendChild(leftGroup);

  // Zurück-Pfeil
  const prev = document.createElement('button');
  prev.className = 'pagination-btn';
  prev.innerHTML = '<svg class="icon" aria-hidden="true"><use href="#i-chevron"></use></svg>';
  prev.setAttribute('data-i18n-aria', 'common.prev_page');
  prev.setAttribute('aria-label', t('common.prev_page'));
  prev.disabled = page <= 1;
  prev.addEventListener('click', () => { if (page > 1) onChange(page - 1); });
  container.appendChild(prev);

  // Seitenzahlen: maximal MAX_PAGE_BUTTONS, mit "…"-Marker bei mehr Seiten.
  // Fenster um die aktuelle Seite, immer erste und letzte Seite zeigen.
  const pages = document.createElement('div');
  pages.className = 'pagination-pages';
  const nums = [];
  if (totalPages <= MAX_PAGE_BUTTONS) {
    for (let i = 1; i <= totalPages; i++) nums.push(i);
  } else {
    // Fenster: innere Seiten + erste/letzte Seite, insgesamt maximal
    // MAX_PAGE_BUTTONS Buttons (ohne "…"-Marker).
    const inner = MAX_PAGE_BUTTONS - 2;
    let lo = Math.max(2, page - Math.floor(inner / 2));
    let hi = Math.min(totalPages - 1, lo + inner - 1);
    lo = Math.max(2, hi - inner + 1);
    const set = new Set([1, totalPages]);
    for (let i = lo; i <= hi; i++) set.add(i);
    const sorted = Array.from(set).sort((a, b) => a - b);
    let prevNum = 0;
    for (const n of sorted) {
      if (n - prevNum > 1) nums.push('…');
      nums.push(n);
      prevNum = n;
    }
  }
  for (const n of nums) {
    if (n === '…') {
      const span = document.createElement('span');
      span.className = 'pagination-ellipsis';
      span.textContent = '…';
      pages.appendChild(span);
      continue;
    }
    const btn = document.createElement('button');
    btn.className = 'pagination-page' + (n === page ? ' active' : '');
    btn.textContent = n;
    btn.setAttribute('data-i18n-aria', 'common.page_aria');
    btn.setAttribute('data-i18n-aria-name', String(n));
    btn.setAttribute('aria-label', t('common.page_aria').replace('{n}', n));
    if (n === page) btn.setAttribute('aria-current', 'page');
    btn.addEventListener('click', () => onChange(n));
    pages.appendChild(btn);
  }
  container.appendChild(pages);

  // Weiter-Pfeil
  const next = document.createElement('button');
  next.className = 'pagination-btn';
  next.innerHTML = '<svg class="icon" aria-hidden="true"><use href="#i-chevron"></use></svg>';
  next.setAttribute('aria-label', t('lists.next_page'));
  next.disabled = page >= totalPages;
  next.addEventListener('click', () => { if (page < totalPages) onChange(page + 1); });
  container.appendChild(next);
}

// Suchfilter-State für Server/Tools/Logs
let _serverSearch = '';
let _serverPage = 1;
let _serverPerPage = 25;

// =========================================================================
// Modal-System (Phase 6.1): ersetzt alert/confirm/prompt — nutzt den
// gemeinsamen Baustein openModal
// =========================================================================
let _toastTimer = null;
function showToast(message, isError = false) {
  let t = document.getElementById('gw-toast');
  if (!t) {
    t = document.createElement('div');
    t.id = 'gw-toast';
    t.setAttribute('role', 'status');
    t.setAttribute('aria-live', 'polite');
    document.body.appendChild(t);
  }
  t.textContent = message;
  t.className = isError ? 'toast-error' : '';
  t.style.display = 'block';
  if (_toastTimer) clearTimeout(_toastTimer);
  _toastTimer = setTimeout(() => { t.style.display = 'none'; }, 4000);
}
const notify = (msg) => showToast(msg, false);
const notifyError = (msg) => showToast(msg, true);

let _confirmResolve = null;
// Prompt-Dialog: Texteingabe (für Kopier-Dialog, Schritt 8)
function showPrompt(message, placeholder) {
  const prevFocus = document.activeElement;
  let _promptResolveRef = null;
  const m = openModal({
    title: t('common.confirm'),
    bodyHtml: `<p class="confirm-message"></p><input type="text" class="prompt-input" placeholder="">`,
    buttons: [
      { label: t('common.confirm'), primary: true, onClick: () => {
        const val = m.body.querySelector('.prompt-input').value.trim();
        m.close(val || null);
      } },
      { label: t('common.cancel'), onClick: () => m.close(null) },
    ],
    onClose: (result) => {
      if (prevFocus && prevFocus.focus) prevFocus.focus();
      const resolve = _promptResolveRef;
      _promptResolveRef = null;
      if (resolve) resolve(result);
    },
  });
  m.body.querySelector('.confirm-message').textContent = message;
  m.body.querySelector('.prompt-input').placeholder = placeholder || '';
  return new Promise((resolve) => { _promptResolveRef = resolve; });
}

function showConfirm(message, onConfirm) {
  if (_confirmResolve) return; // bereits offen
  const prevFocus = document.activeElement;
  // Rückgabe via Promise für bequeme await-Nutzung
  let _confirmResolveRef = null;
  const m = openModal({
    title: t('common.confirm'),
    bodyHtml: `<p class="confirm-message"></p>`,
    buttons: [
      { label: t('common.confirm'), primary: true, onClick: () => { m.close(true); if (onConfirm) onConfirm(); } },
      { label: t('common.cancel'), onClick: () => m.close(false) },
    ],
    onClose: (result) => {
      _confirmResolve = null;
      if (prevFocus && prevFocus.focus) prevFocus.focus();
      const resolve = _confirmResolveRef;
      _confirmResolveRef = null;
      if (resolve) resolve(result);
    },
  });
  m.body.querySelector('.confirm-message').textContent = message;
  _confirmResolve = (result) => {};
  return new Promise((resolve) => { _confirmResolveRef = resolve; });
}



const enc = encodeURIComponent;
async function api(path, opts = {}) {
  // Origin-Header wird vom Browser automatisch gesetzt — nicht manuell hinzufügen
  const res = await fetch(path, { ...opts,
    headers: { 'Content-Type': 'application/json', ...(opts.headers || {}) } });
  if (res.status === 401) { location.href = '/login'; throw new Error('Sitzung abgelaufen'); }
  let body = null; try { body = await res.json(); } catch {}
  if (!res.ok) {
    // FastAPI-Fehler: detail kann string ODER object sein (z.B. {"error": "..."}).
    // Objekte als lesbaren Text darstellen, sonst "Object object" im Toast.
    let msg = (body && (body.detail || body.error)) || res.statusText;
    if (msg && typeof msg === 'object') {
      msg = msg.error || msg.detail || JSON.stringify(msg);
    }
    const err = new Error(String(msg));
    err.status = res.status;
    throw err;
  }
  return body;
}

// 403 wegen deaktiviertem Optimierer: Erklaerung + Link zu den Agent-Einstellungen.
// Alle Texte nur per textContent (kein innerHTML fuer Nutzdaten).
async function act(fn) { try { await fn(); } catch (e) { notifyError(t('common.error') + ': ' + e.message); } loadUpstreams(); }
const toggleUp = n => act(() => api(`/api/upstreams/${enc(n)}/toggle`, { method: 'POST' }));
const delUp = async (n) => {
  const ok = await showConfirm(t('settings_page.upstream_delete_confirm').replace('{name}', n));
  if (ok) await act(() => api(`/api/upstreams/${enc(n)}`, { method: 'DELETE' }));
};
const reconnectUp = n => act(() => api(`/api/upstreams/${enc(n)}/reconnect`, { method: 'POST' }));

// Kopieren, auch über http:// im LAN (dort gibt es navigator.clipboard nicht)
function copyMcpUrl(text) {
  const ok = () => showToast(t('profiles.url_copied'));
  const fail = () => notifyError(t('profiles.copy_error'));
  if (navigator.clipboard && window.isSecureContext) {
    navigator.clipboard.writeText(text).then(ok, fail);
    return;
  }
  const area = document.createElement('textarea');
  area.value = text;
  (document.activeElement?.closest('[role="dialog"]') || document.body).appendChild(area);
  area.select();
  const done = document.execCommand('copy');
  area.remove();
  done ? ok() : fail();
}

// Barrierefreiheit (Q5): showConfirm und openModal auf window exponieren,
// damit sie von page.evaluate (Playwright-Tests) ausaccessible sind.
window.showConfirm = showConfirm;
window.showPrompt = showPrompt;
window.openModal = openModal;
