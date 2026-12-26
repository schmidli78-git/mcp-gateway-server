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
// Gemeinsamer Modal-Baustein (Phase 7): genau eine Implementierung für alle
// Dialoge. Fokus auf das erste Feld, Escape schließt (Listener am document,
// solange offen), Fokus-Falle, Fokus zurück nach dem Schließen,
// role="dialog", aria-modal, aria-labelledby.
// =========================================================================
const _modalStack = [];

function openModal({ title, bodyHtml, buttons, onClose }) {
  const overlay = document.createElement('div');
  overlay.className = 'modal-overlay active';
  overlay.setAttribute('role', 'dialog');
  overlay.setAttribute('aria-modal', 'true');

  const titleId = 'gw-modal-title-' + Math.random().toString(36).slice(2);
  overlay.setAttribute('aria-labelledby', titleId);

  const dialog = document.createElement('div');
  dialog.className = 'modal';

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

  // Escape schließt (Listener am document, solange offen)
  const onKeydown = (e) => {
    if (e.key === 'Escape') {
      e.stopPropagation();
      close(null);
    } else if (e.key === 'Tab') {
      // Fokus-Falle im Dialog
      const focusables = dialog.querySelectorAll(
        'button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])');
      if (!focusables.length) return;
      const first = focusables[0];
      const last = focusables[focusables.length - 1];
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    }
  };
  document.addEventListener('keydown', onKeydown, true);

  // Klick auf Overlay schließt
  overlay.addEventListener('click', (e) => { if (e.target === overlay) close(null); });

  // Fokus auf das erste Feld (oder den ersten Button)
  const firstField = dialog.querySelector('input, select, textarea');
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
  });
  document.querySelectorAll('.system-subpage').forEach(p => p.classList.remove('active'));
  const tab = document.querySelector(`#system-tabs .agent-tab[data-subpage="${subpage}"]`);
  if (tab) {
    tab.classList.add('active');
    tab.setAttribute('aria-selected', 'true');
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

// =========================================================================
// Nav-Profile (Navigation + LLM-Zuordnung) — dynamische Gruppen und
// Seiten, analog zum Server-Baum (klappbar, localStorage-Restoration).
// =========================================================================
let _navProfiles = [];
let _expandedNavProfile = null;
let _activeNavProfile = null;

// Subpages eines Nav-Profils (Reihenfolge wie in der Navigation).
const NAV_PROFILE_SUBPAGES = ['overview', 'servers', 'tools', 'prompts', 'resources', 'overrides', 'logs', 'stats'];

async function loadNavProfiles() {
  try {
    const res = await api('/api/nav-profiles');
    _navProfiles = res.profiles || [];
  } catch (e) {
    _navProfiles = [];
  }
  // Aktiven Profil-Tab + Subpage merken, damit ein Reload (z.B. nach
  // Toggle) nicht zum Uebersichts-Tab zurueckspringt.
  let keepName = _activeNavProfile;
  let keepSub = null;
  if (keepName) {
    try { keepSub = localStorage.getItem('activeNavProfileSubpage:' + keepName); } catch (e) {}
  }
  renderNavProfiles();
  renderNavProfilePages();
  updateHomeStepStatus();
  // Gespeicherten dynamischen Tab nachladen (Profile waren beim
  // restoreTab() noch nicht geladen). Wichtig: NACH dem Render, damit
  // die frisch erzeugten Seiten existieren. Ein spaeterer
  // loadNavProfiles-Aufruf (z.B. nach Profil-Änderung) rendert die
  // Seiten neu — der Restore muss dann erneut greifen.
  try {
    const saved = localStorage.getItem('activeTab');
    if (saved && (saved.startsWith('navprofile:') || saved.startsWith('stats:'))) {
      const name = saved.split(':')[1];
      if (_navProfiles.some(p => p.name === name)) activateTab(saved);
    }
  } catch (e) { /* ignorieren */ }
  // Aktiven Tab + Subpage wiederherstellen (nach Toggle-Reload)
  if (keepName && _navProfiles.some(p => p.name === keepName)) {
    _activeNavProfile = keepName;
    if (keepSub && NAV_PROFILE_SUBPAGES.includes(keepSub)) {
      activateNavProfileSubpage(keepName, keepSub);
    }
  }
}

function _navProfileByName(name) {
  return _navProfiles.find(p => p.name === name) || null;
}

// Haupt-Nav: Ebene 1 = "Profile" (klappbar), Ebene 2 = je ein Eintrag
// pro Profil + "Neues Profil anlegen". Keine dritte Ebene: die
// Subpages laufen als Tabs im Inhaltsbereich.
function renderNavProfiles() {
  const container = document.getElementById('nav-profiles-container');
  if (!container) return;
  container.innerHTML = '';
  // Profile werden erst angezeigt, wenn mindestens ein Tool-Server
  // konfiguriert ist (Vorbedingung für Profile).
  if (!(_allUpstreams || []).length) return;
  const profiles = [..._navProfiles].sort((a, b) => a.name.localeCompare(b.name));
  const expanded = _expandedNavProfile !== null;
  // Ebene 1: "Profile"-Gruppentitel (klappbar, wie der Server-Baum)
  const groupLi = document.createElement('li');
  groupLi.className = 'nav-profile-group';
  const toggleBtn = document.createElement('button');
  toggleBtn.className = 'nav-item nav-profile-toggle';
  toggleBtn.title = t('nav.profiles');
  toggleBtn.innerHTML = `${iconSvg('i-server')}<span class="nav-label"></span>`;
  toggleBtn.querySelector('.nav-label').textContent = t('nav.profiles');
  toggleBtn.setAttribute('aria-expanded', expanded ? 'true' : 'false');
  toggleBtn.addEventListener('click', () => {
    _expandedNavProfile = expanded ? null : (_navProfiles[0]?.name || 'x');
    renderNavProfiles();
  });
  groupLi.appendChild(toggleBtn);
  container.appendChild(groupLi);
  if (!expanded) return;
  // Ebene 2: Profile + "Neues Profil anlegen"
  // "Neues Profil anlegen"-Button: nur wenn Upstreams konfiguriert sind
  // (Vorbedingung; das Backend antwortet sonst mit 422)
  if ((_allUpstreams || []).length) {
    const addLi = document.createElement('li');
    const addBtn = document.createElement('button');
    addBtn.className = 'nav-item nav-subitem';
    addBtn.id = 'add-nav-profile-btn';
    addBtn.classList.add('nav-subitem-profile');
    addBtn.title = t('nav_profile.add');
    addBtn.innerHTML = `${iconSvg('i-plus')}<span class="nav-label"></span>`;
    addBtn.querySelector('.nav-label').textContent = t('nav_profile.add');
    addBtn.addEventListener('click', () => showNavProfileModal(null));
    addLi.appendChild(addBtn);
    container.appendChild(addLi);
  }
  for (const p of profiles) {
    const li = document.createElement('li');
    const btn = document.createElement('button');
    btn.className = 'nav-item nav-subitem nav-subitem-profile' + (_activeNavProfile === p.name ? ' active' : '');
    btn.dataset.page = 'navprofile:' + p.name;
    btn.title = p.name;
    btn.innerHTML = `${iconSvg(p.icon || 'i-star')}<span class="nav-label"></span>`;
    btn.querySelector('.nav-label').textContent = p.name;
    btn.addEventListener('click', () => {
      _activeNavProfile = p.name;
      activateTab('navprofile:' + p.name);
      // Subpage mit speichern, damit F5 den aktiven Tab + Subpage
      // wiederherstellt (sonst springt F5 zum Uebersichts-Tab).
      try {
        const sub = _activeNavProfileSubpage(p.name);
        localStorage.setItem('activeTab', 'navprofile:' + p.name + ':' + sub);
      } catch (e) {}
    });
    btn.dataset.navProfile = p.name;
    li.appendChild(btn);
    // Keine dritte Nav-Ebene: Subpages laufen als Tabs im
    // Inhaltsbereich (activateNavProfileSubpage).
    container.appendChild(li);
  }
}

// Seiten der Nav-Profile (in #nav-profile-pages) erzeugen
function renderNavProfilePages() {
  const container = document.getElementById('nav-profile-pages');
  if (!container) return;
  container.innerHTML = '';
  for (const p of _navProfiles) {
    const page = document.createElement('div');
    page.className = 'page nav-profile-page';
    page.id = 'page-navprofile-' + p.name;
    const tabs = document.createElement('div');
    tabs.className = 'server-tabs';
    tabs.id = 'navp-' + p.name + '-tabs';
    tabs.setAttribute('role', 'tablist');
    for (const sub of NAV_PROFILE_SUBPAGES) {
      const tab = document.createElement('button');
      // Eigene Klasse (nicht .server-tab): sonst würde der
      // activateServerSubpage-Handler (Zeile ~1047) die Tabs überschreiben.
      tab.className = 'nav-profile-tab';
      tab.dataset.subpage = sub;
      tab.setAttribute('role', 'tab');
      tab.setAttribute('aria-selected', 'false');
      tab.textContent = t('nav_profile.' + (sub === 'resources' ? 'resources' : sub));
      tab.addEventListener('click', () => activateNavProfileSubpage(p.name, sub));
      tabs.appendChild(tab);
    }
    // Bearbeiten/Löschen-Icons im Top-Header (Reihe der Tabs),
    // rechtsbuendig — statt als Actions am Nav-Eintrag.
    const actions = document.createElement('div');
    actions.className = 'nav-profile-actions';
    const editBtn = document.createElement('button');
    editBtn.className = 'icon-btn';
    editBtn.title = t('nav_profile.edit');
    editBtn.setAttribute('aria-label', t('nav_profile.edit'));
    editBtn.innerHTML = iconSvg('i-edit');
    editBtn.addEventListener('click', () => showNavProfileModal(p));
    const delBtn = document.createElement('button');
    delBtn.className = 'icon-btn del';
    delBtn.title = t('nav_profile.delete');
    delBtn.setAttribute('aria-label', t('nav_profile.delete'));
    delBtn.innerHTML = iconSvg('i-trash');
    delBtn.addEventListener('click', () => deleteNavProfile(p.name));
    actions.appendChild(editBtn);
    actions.appendChild(delBtn);
    tabs.appendChild(actions);
    page.appendChild(tabs);
    // Vorbedingungs-Hinweis (keine Upstreams konfiguriert)
    const hint = document.createElement('div');
    hint.className = 'hint-box hidden';
    hint.id = 'navp-hint-no-upstreams-' + p.name;
    hint.dataset.i18n = 'nav_profile.hint_no_upstreams';
    hint.textContent = t('nav_profile.hint_no_upstreams');
    page.appendChild(hint);
    // Subpages
    for (const sub of NAV_PROFILE_SUBPAGES) {
      const sp = document.createElement('div');
      sp.className = 'nav-profile-subpage';
      sp.id = 'navp-' + p.name + '-' + sub;
      if (sub === 'overview') {
        sp.innerHTML = `
          <div class="settings-section">
            <div class="card-header"><h3>${escHtml(t('home.meta_tools'))}</h3></div>
            <div class="card-body"><div id="navp-meta-tools-${escAttr(p.name)}"></div></div>
          </div>
          <div class="settings-section">
            <div class="card-header"><h3>${escHtml(t('home.available_tools'))}</h3></div>
            <div class="card-body"><div id="navp-tools-${escAttr(p.name)}"></div></div>
          </div>`;
      } else if (sub === 'servers') {
        sp.innerHTML = `<div class="settings-section"><div class="card-header"><h3>${escHtml(t('nav_profile.servers'))}</h3></div><div class="card-body"><div class="search-bar"><input type="search" class="search-input" data-navp-search="servers" data-i18n-placeholder="server_tab.search_placeholder"></div><div id="navp-servers-${escAttr(p.name)}"></div><div class="pagination" id="navp-servers-pagination-${escAttr(p.name)}"></div></div></div>`;
      } else if (sub === 'tools') {
        sp.innerHTML = `<div class="settings-section"><div class="card-header"><h3>${escHtml(t('nav_profile.tools'))}</h3></div><div class="card-body"><div class="search-bar"><input type="search" class="search-input" data-navp-search="tools" data-i18n-placeholder="server_tab.tools_search_placeholder">${_navpServerFilterHtml(p.name)}</div><div id="navp-tools-list-${escAttr(p.name)}"></div><div class="pagination" id="navp-tools-pagination-${escAttr(p.name)}"></div></div></div>`;
      } else if (sub === 'prompts') {
        sp.innerHTML = `<div class="settings-section"><div class="card-header"><h3>${escHtml(t('nav_profile.prompts'))}</h3></div><div class="card-body"><div class="search-bar"><input type="search" class="search-input" data-navp-search="prompts" data-i18n-placeholder="server_tab.search_placeholder">${_navpServerFilterHtml(p.name)}</div><div id="navp-prompts-list-${escAttr(p.name)}"></div><div class="pagination" id="navp-prompts-pagination-${escAttr(p.name)}"></div></div></div>`;
      } else if (sub === 'resources') {
        sp.innerHTML = `<div class="settings-section"><div class="card-header"><h3>${escHtml(t('nav_profile.resources'))}</h3></div><div class="card-body"><div class="search-bar"><input type="search" class="search-input" data-navp-search="resources" data-i18n-placeholder="server_tab.search_placeholder">${_navpServerFilterHtml(p.name)}</div><div id="navp-resources-list-${escAttr(p.name)}"></div><div class="pagination" id="navp-resources-pagination-${escAttr(p.name)}"></div></div></div>`;
      } else if (sub === 'overrides') {
        sp.innerHTML = `
          <div class="settings-section">
            <div class="card-header"><h3>${escHtml(t('nav_profile.overrides'))}</h3></div>
            <div class="card-body">
              <div class="search-bar"><input type="search" class="search-input" data-navp-search="overrides" data-i18n-placeholder="server_tab.search_placeholder">${_navpServerFilterHtml(p.name)}</div>
              <div id="navp-overrides-list-${escAttr(p.name)}"></div>
              <div class="pagination" id="navp-overrides-pagination-${escAttr(p.name)}"></div>
            </div>
          </div>
          <div class="settings-section">
            <div class="card-header"><h3>${escHtml(t('overrides.proposals'))}</h3></div>
            <div class="card-body">
              <div class="search-bar"><input type="search" class="search-input" data-navp-search="proposals" data-i18n-placeholder="overrides.search_placeholder">${_navpServerFilterHtml(p.name, 'proposals')}</div>
              <div id="navp-proposals-list-${escAttr(p.name)}"></div>
              <div class="pagination" id="navp-proposals-pagination-${escAttr(p.name)}"></div>
            </div>
          </div>`;
      } else if (sub === 'stats') {
        sp.innerHTML = `
          <div class="settings-section">
            <div class="card-header"><h3>${escHtml(t('stats.title'))}</h3></div>
            <div class="card-body">
              <div id="navstats-cards-${escAttr(p.name)}" class="stats-cards-inner"></div>
              <div class="card-divider"></div>
              <h4 class="subheading" data-i18n="stats_page.tool_calls_per_day">Tool Calls pro Tag</h4>
              <div id="navstats-day-chart-${escAttr(p.name)}" style="width:100%;height:300px;margin:.5rem auto;"></div>
              <h4 class="subheading" data-i18n="stats_page.tool_calls_per_hour">Tool Calls pro Stunde</h4>
              <div id="navstats-hour-chart-${escAttr(p.name)}" style="width:100%;height:300px;margin:.5rem auto;"></div>
              <div class="card-divider"></div>
              <h4 class="subheading" data-i18n="stats_page.usage_per_appstream">Nutzung pro Appstream</h4>
              <div class="appstream-legend">
                <span><span class="swatch swatch-search"></span><span data-i18n="stats_page.search_tools">Search-Tools</span></span>
                <span><span class="swatch swatch-direct"></span><span data-i18n="stats_page.direct_tools">Direkt-Tools</span></span>
                <span><span class="swatch swatch-disabled"></span><span data-i18n="stats_page.disabled_tools">Deaktivierte Tools</span></span>
              </div>
              <div id="navstats-bars-${escAttr(p.name)}"></div>
              <div class="card-divider"></div>
              <div style="display:flex;gap:1rem;flex-wrap:wrap;">
                <div class="settings-section" style="flex:1;min-width:300px;">
                  <div class="card-header"><h3>${escHtml(t('stats_page.most_used_tools'))} <span class="subtitle">(${escHtml(t('stats_page.top_n'))} <span id="navstats-top-n-most-${escAttr(p.name)}"></span>)</span></h3></div>
                  <div class="card-body"><table id="navstats-top-tools-${escAttr(p.name)}"><thead><tr><th data-i18n="stats_page.table_tool">Tool</th><th data-i18n="stats_page.table_upstream">Upstream</th><th data-i18n="stats_page.table_calls">Aufrufe</th></tr></thead><tbody></tbody></table></div>
                </div>
                <div class="settings-section" style="flex:1;min-width:300px;">
                  <div class="card-header"><h3>${escHtml(t('stats_page.tools_with_most_errors'))} <span class="subtitle">(${escHtml(t('stats_page.top_n'))} <span id="navstats-top-n-errors-${escAttr(p.name)}"></span>)</span></h3></div>
                  <div class="card-body"><table id="navstats-top-errors-${escAttr(p.name)}"><thead><tr><th data-i18n="stats_page.table_tool">Tool</th><th data-i18n="stats_page.table_upstream">Upstream</th><th data-i18n="stats_page.table_errors">Fehler</th></tr></thead><tbody></tbody></table></div>
                </div>
              </div>
              <div style="display:flex;gap:1rem;flex-wrap:wrap;">
                <div class="settings-section" style="flex:1;min-width:300px;">
                  <div class="card-header"><h3>${escHtml(t('stats_page.least_used_tools'))} <span class="subtitle">(${escHtml(t('stats_page.bottom_n'))} <span id="navstats-bottom-n-${escAttr(p.name)}"></span>)</span></h3></div>
                  <div class="card-body"><table id="navstats-bottom-tools-${escAttr(p.name)}"><thead><tr><th data-i18n="stats_page.table_tool">Tool</th><th data-i18n="stats_page.table_upstream">Upstream</th><th data-i18n="stats_page.table_calls">Aufrufe</th></tr></thead><tbody></tbody></table></div>
                </div>
                <div class="settings-section" style="flex:1;min-width:300px;">
                  <div class="card-header"><h3>${escHtml(t('stats_page.last_calls'))}</h3></div>
                  <div class="card-body"><table id="navstats-last-used-${escAttr(p.name)}"><thead><tr><th data-i18n="stats_page.table_tool">Tool</th><th data-i18n="stats_page.table_upstream">Upstream</th><th data-i18n="stats_page.table_time">Zeit</th></tr></thead><tbody></tbody></table></div>
                </div>
              </div>
              <div style="display:flex;gap:1rem;flex-wrap:wrap;">
                <div class="settings-section" style="flex:1;min-width:300px;">
                  <div class="card-header"><h3>${escHtml(t('stats_page.search_tools_most'))} <span class="subtitle" data-i18n="stats_page.search_tools_most_subtitle">(meistgenutzt)</span></h3></div>
                  <div class="card-body"><table id="navstats-search-tools-${escAttr(p.name)}"><thead><tr><th data-i18n="stats_page.table_tool">Tool</th><th data-i18n="stats_page.table_upstream">Upstream</th><th data-i18n="stats_page.table_calls">Aufrufe</th></tr></thead><tbody></tbody></table></div>
                </div>
                <div class="settings-section" style="flex:1;min-width:300px;">
                  <div class="card-header"><h3>${escHtml(t('stats_page.direct_tools_least'))} <span class="subtitle" data-i18n="stats_page.direct_tools_least_subtitle">(am wenigsten genutzt)</span></h3></div>
                  <div class="card-body"><table id="navstats-direct-tools-${escAttr(p.name)}"><thead><tr><th data-i18n="stats_page.table_tool">Tool</th><th data-i18n="stats_page.table_upstream">Upstream</th><th data-i18n="stats_page.table_calls">Aufrufe</th></tr></thead><tbody></tbody></table></div>
                </div>
              </div>
            </div>
          </div>`;
      } else if (sub === 'logs') {
        sp.innerHTML = `
          <div class="settings-section">
            <div class="card-header"><h3>${escHtml(t('nav_profile.logs'))}</h3><span class="subtitle">${escHtml(t('server_tab.live_protocol'))}</span></div>
            <div class="card-body">
              <div class="search-bar">
                <input type="search" class="search-input" id="navp-log-search-${escAttr(p.name)}" data-i18n-placeholder="server_tab.log_search_placeholder">
                ${_navpServerFilterHtml(p.name)}
                <select class="filter-select" id="navp-log-level-${escAttr(p.name)}" aria-label="${escHtml(t('server_tab.all_levels'))}">
                  <option value="">${escHtml(t('server_tab.all_levels'))}</option>
                  <option value="info">${escHtml(t('server_tab.level_info'))}</option>
                  <option value="warn">${escHtml(t('server_tab.level_warn'))}</option>
                  <option value="error">${escHtml(t('server_tab.level_error'))}</option>
                </select>
              </div>
              <table class="settings-table" id="navp-log-table-${escAttr(p.name)}">
                <thead><tr><th>${escHtml(t('server_tab.log_time'))}</th><th>${escHtml(t('server_tab.log_level'))}</th><th>${escHtml(t('server_tab.log_server'))}</th><th>${escHtml(t('server_tab.log_message'))}</th></tr></thead>
                <tbody id="navp-log-tbody-${escAttr(p.name)}"></tbody>
              </table>
              <div class="pagination" id="navp-log-pagination-${escAttr(p.name)}"></div>
            </div>
          </div>`;
      }
      page.appendChild(sp);
    }
    container.appendChild(page);
  }
  // Search-Listener (delegiert, dynamische Elemente). Bei neuer Suche
  // nur die Seite DER JEWEILIGEN Box zurücksetzen — die Suche in einer
  // Box beeinflusst die andere nicht.
  container.querySelectorAll('[data-navp-search]').forEach(inp => {
    inp.addEventListener('input', () => {
      _navpResetBoxPage(inp);
      renderNavProfileLists();
    });
  });
  // Server-Filter-Listener (delegiert, dynamische Elemente). Bei neuem
  // Filter ebenfalls nur die Seite der jeweiligen Box zurücksetzen.
  container.querySelectorAll('[data-navp-server-filter]').forEach(sel => {
    sel.addEventListener('change', () => {
      _navpResetBoxPage(sel);
      renderNavProfileLists();
    });
  });
  // Log-Filter-Listener je Profil
  for (const p of _navProfiles) {
    const searchEl = document.getElementById('navp-log-search-' + p.name);
    if (searchEl) {
      searchEl.addEventListener('input', () => { _navpLogPage = 1; loadNavProfileLogs(p.name); });
    }
    const levelEl = document.getElementById('navp-log-level-' + p.name);
    if (levelEl) {
      levelEl.addEventListener('change', () => { _navpLogPage = 1; loadNavProfileLogs(p.name); });
    }
    const srvFilterEl = document.querySelector(`#nav-profile-pages [data-navp-server-filter="${p.name}"]`);
    if (srvFilterEl) {
      srvFilterEl.addEventListener('change', () => { _navpLogPage = 1; loadNavProfileLogs(p.name); });
    }
  }
}

// Übersicht: Meta-Tools + Tool-Liste der gewählten Server (kein Audit-Log)
function renderNavProfileOverview(name) {
  const np = _navProfileByName(name);
  if (!np) return;
  const meta = document.getElementById('navp-meta-tools-' + name);
  if (meta) {
    meta.innerHTML = '';
    for (const mt of META_TOOLS) {
      const d = document.createElement('div');
      d.className = 'meta-tool';
      const nameEl = document.createElement('div');
      nameEl.className = 'meta-tool-name';
      nameEl.textContent = mt.name;
      const descEl = document.createElement('div');
      descEl.className = 'meta-tool-desc';
      descEl.textContent = mt.desc;
      d.appendChild(nameEl);
      d.appendChild(descEl);
      meta.appendChild(d);
    }
  }
  const tools = document.getElementById('navp-tools-' + name);
  if (tools) {
    tools.innerHTML = '';
    const ups = (_allUpstreams || []).filter(u => np.upstreams.includes(u.name));
    const sorted = [...ups].sort((a, b) => a.name.localeCompare(b.name));
    for (const u of sorted) {
      const block = document.createElement('div');
      block.className = 'meta-tool';
      const visible = [...u.tools].filter(t => t.state !== 'disabled');
      const toolsDiv = document.createElement('div');
      toolsDiv.className = 'meta-tool-tools';
      visible.sort((a, b) => a.name.localeCompare(b.name)).forEach((t, i) => {
        const span = document.createElement('span');
        span.className = t.state === 'active' ? 'tool-state-active' : 'tool-state-search';
        span.textContent = t.name;
        toolsDiv.appendChild(span);
        if (i < visible.length - 1) toolsDiv.appendChild(document.createTextNode(', '));
      });
      const nameDiv = document.createElement('div');
      nameDiv.className = 'meta-tool-name';
      nameDiv.textContent = u.name + ' ';
      const countSpan = document.createElement('span');
      countSpan.className = 'count-muted';
      countSpan.textContent = `(${visible.length} Tools)`;
      nameDiv.appendChild(countSpan);
      block.appendChild(nameDiv);
      block.appendChild(toolsDiv);
      tools.appendChild(block);
    }
    if (!sorted.length) {
      tools.innerHTML = `<p class="small-text">${escHtml(t('nav_profile.no_upstreams'))}</p>`;
    }
  }
  _updateNavProfileHints(name);
}

// Server-Subpage: Ja/Nein je Upstream
function renderNavProfileServers(name) {
  const np = _navProfileByName(name);
  if (!np) return;
  const div = document.getElementById('navp-servers-' + name);
  if (!div) return;
  div.innerHTML = '';
  const ups = [...(_allUpstreams || [])].sort((a, b) => a.name.localeCompare(b.name));
  if (!ups.length) {
    div.innerHTML = `<p class="small-text">${escHtml(t('nav_profile.hint_no_upstreams'))}</p>`;
    _updateNavProfileHints(name);
    return;
  }
  // Server-Liste im Design von System → Tools (tool-card).
  // Toggle aktiviert/deaktiviert den Server im Profil (PUT).
  // Beschreibung (server_info.description, Fallback instructions) zwischen
  // Name und Badge, dunkelblauer Hintergrund (wie in der System-Server-Liste).
  div.className = 'tool-list';
  // Suche (Name + Beschreibung), wie unter System -> Tool-Server
  const q = _navpSearch('servers');
  let filtered = ups;
  if (q) {
    filtered = ups.filter(u => {
      const desc = (u.server_info && u.server_info.description) || u.instructions || '';
      return u.name.toLowerCase().includes(q) || desc.toLowerCase().includes(q);
    });
  }
  // Pagination (wie System -> Tool-Server)
  const total = filtered.length;
  const totalPages = Math.ceil(total / _navpServersPerPage) || 1;
  if (_navpServersPage > totalPages) _navpServersPage = totalPages;
  const start = (_navpServersPage - 1) * _navpServersPerPage;
  const pageItems = filtered.slice(start, start + _navpServersPerPage);
  for (const u of pageItems) {
    const desc = (u.server_info && u.server_info.description) || u.instructions || '';
    const card = document.createElement('div');
    card.className = 'tool-card';
    card.innerHTML = `
      <span class="tool-icon">${iconSvg('i-server')}</span>
      <span class="tool-name"></span>
      ${desc ? `<span class="server-desc">${escHtml(desc)}</span>` : ''}
      <span class="badge-transport">${u.transport === 'stdio' ? 'STDIO' : 'HTTP'}</span>
      <label class="switch" title="aktiviert">
        <input type="checkbox" class="navp-server-toggle" ${np.upstreams.includes(u.name) ? 'checked' : ''} aria-label="aktiviert">
        <span class="switch-slider"></span>
      </label>
    `;
    card.querySelector('.tool-name').textContent = u.name;
    // Toggle: Server im Profil aktivieren/deaktivieren (PUT)
    const toggle = card.querySelector('.navp-server-toggle');
    toggle.addEventListener('click', async (e) => {
      e.stopPropagation();
      const current = _navProfileByName(name);
      if (!current) return;
      let list = [...current.upstreams];
      if (toggle.checked) { if (!list.includes(u.name)) list.push(u.name); }
      else { list = list.filter(x => x !== u.name); }
      try {
        await api('/api/nav-profiles/' + encodeURIComponent(name), {
          method: 'PUT',
          body: JSON.stringify({
            upstreams: list,
            chat_profile_id: current.chat_profile_id,
            analysis_profile_id: current.analysis_profile_id,
            tool_states: current.tool_states || {},
            icon: current.icon,
            system_prompt: current.system_prompt,
            skill_server: current.skill_server,
          }),
        });
        await loadNavProfiles();
      } catch (err) { notifyError('Fehler: ' + err.message); }
    });
    div.appendChild(card);
  }
  if (!filtered.length) {
    div.innerHTML = `<p class="small-text">${escHtml(t('nav_profile.hint_no_upstreams'))}</p>`;
  }
  // Pagination-Container (wie System -> Tool-Server)
  const pagContainer = document.getElementById('navp-servers-pagination-' + name);
  if (pagContainer) {
    renderPagination(pagContainer, total, _navpServersPage, _navpServersPerPage, (p) => {
      _navpServersPage = p;
      renderNavProfileServers(name);
    }, (n) => {
      _navpServersPerPage = n;
      _navpServersPage = 1;
      renderNavProfileServers(name);
    });
  }
  _updateNavProfileHints(name);
}

// Assistent-Subpage: Chat-Modell + Analyse-Modell (LLM-Profile)
function renderNavProfileAssistant(name) {
  const np = _navProfileByName(name);
  if (!np) return;
  const table = document.getElementById('navp-assistant-table-' + name);
  if (!table) return;
  table.innerHTML = '';
  const enabledProfiles = _llmProfiles.filter(p => p.enabled);
  const mkRow = (labelKey, field) => {
    const tr = document.createElement('tr');
    const tdLabel = document.createElement('td');
    const label = document.createElement('label');
    label.textContent = t(labelKey);
    tdLabel.appendChild(label);
    const tdInput = document.createElement('td');
    const sel = document.createElement('select');
    sel.id = 'navp-assistant-' + field + '-' + name;
    const empty = document.createElement('option');
    empty.value = '';
    empty.textContent = '— —';
    sel.appendChild(empty);
    enabledProfiles.forEach(p => {
      const opt = document.createElement('option');
      opt.value = p.id;
      opt.textContent = `${p.name} (${p.model})`;
      sel.appendChild(opt);
    });
    sel.value = np[field] != null ? String(np[field]) : '';
    sel.addEventListener('change', async () => {
      const current = _navProfileByName(name);
      if (!current) return;
      const val = sel.value ? parseInt(sel.value, 10) : null;
      try {
        await api('/api/nav-profiles/' + encodeURIComponent(name), {
          method: 'PUT',
          body: JSON.stringify({ upstreams: current.upstreams, [field]: val,
            icon: current.icon, system_prompt: current.system_prompt,
            skill_server: current.skill_server }),
        });
        await loadNavProfiles();
        notify('✓ gespeichert');
      } catch (e) { notifyError('Fehler: ' + e.message); }
    });
    tdInput.appendChild(sel);
    tr.appendChild(tdLabel);
    tr.appendChild(tdInput);
    table.appendChild(tr);
  };
  mkRow('nav_profile.chat_profile', 'chat_profile_id');
  mkRow('nav_profile.analysis_profile', 'analysis_profile_id');
  _updateNavProfileHints(name);
}

// Vorbedingungs-Hinweise je Profilseite aktualisieren
function _updateNavProfileHints(name) {
  const np = _navProfileByName(name);
  if (!np) return;
  const hintUps = document.getElementById('navp-hint-no-upstreams-' + name);
  if (hintUps) hintUps.classList.toggle('hidden', (_allUpstreams || []).length > 0);
  const hintLlm = document.getElementById('navp-hint-no-llm-' + name);
  if (hintLlm) hintLlm.classList.toggle('hidden', _llmProfiles.length > 0);
}

// Startseite: Schritt-Status aktualisieren (Hinweise entfernt)
function updateHomeHints() {
  updateHomeStepStatus();
}

// Assistent-Nav-Eintrag: nur wenn support_enabled
function supportEnabled() {
  return !!(currentUser && _agentValues && _agentValues.support_enabled);
}

// Nav-Profil-Listen (Tools/Prompts/Ressources/Overrides/Logs) rendern
function renderNavProfileLists() {
  if (!_activeNavProfile) return;
  const name = _activeNavProfile;
  const np = _navProfileByName(name);
  if (!np) return;
  const activeSub = document.getElementById('navp-' + name + '-' + _activeNavProfileSubpage(name));
  if (!activeSub || !activeSub.classList.contains('active')) return;
  const sub = _activeNavProfileSubpage(name);
  if (sub === 'servers') renderNavProfileServers(name);
  if (sub === 'tools') renderNavProfileTools(name, np);
  if (sub === 'prompts') renderNavProfilePrompts(name, np);
  if (sub === 'resources') renderNavProfileResources(name, np);
  if (sub === 'overrides') { renderNavProfileOverrides(name, np); renderNavProfileProposals(name, np); }
  if (sub === 'logs') loadNavProfileLogs(name);
}

function _activeNavProfileSubpage(name) {
  try {
    const v = localStorage.getItem('activeNavProfileSubpage:' + name);
    if (v && NAV_PROFILE_SUBPAGES.includes(v)) return v;
  } catch (e) {}
  return 'overview';
}

function _navpSearch(kind) {
  const inp = document.querySelector(`#nav-profile-pages [data-navp-search="${kind}"]`);
  return inp ? inp.value.toLowerCase().trim() : '';
}

// Server-Filter-Dropdown (alle Server des Profils) für die Suche.
// key bestimmt den Selektor: ohne key = Profil-Name (bestehendes Verhalten,
// z.B. Tools/Prompts/Ressources/Overrides); mit key = eigener Filter
// (z.B. 'proposals' für die zweite Box), dann mit Profil-Namespace.
function _navpServerFilterHtml(name, key) {
  const np = _navProfileByName(name);
  if (!np) return '';
  const servers = (_allUpstreams || [])
    .filter(u => np.upstreams.includes(u.name))
    .map(u => u.name)
    .sort((a, b) => a.localeCompare(b));
  const opts = servers.map(s => `<option value="${escAttr(s)}">${escHtml(s)}</option>`).join('');
  const selKey = key ? escAttr(key) : escAttr(name);
  const nsAttr = key ? ` data-navp-server-filter-profile="${escAttr(name)}"` : '';
  return `<select class="filter-select" data-navp-server-filter="${selKey}"${nsAttr} aria-label="${escHtml(t('server_tab.all_servers'))}"><option value="">${escHtml(t('server_tab.all_servers'))}</option>${opts}</select>`;
}

// Server-Filter-Wert (leer = alle). kind = Selektor-Suffix (Profil-Name
// oder z.B. 'proposals'); optional mit Profil-Namespace.
function _navpServerFilter(kind, profile) {
  const sel = document.querySelector(`#nav-profile-pages [data-navp-server-filter="${kind}"]` +
    (profile ? `[data-navp-server-filter-profile="${profile}"]` : ''));
  return sel ? sel.value : '';
}

// Seite nur der Box zurücksetzen, die das Steuerelement (Suchfeld oder
// Server-Filter) enthält — so beeinflusst eine Suche/der Filter in einer
// Box die Pagination der anderen Box nicht.
function _navpResetBoxPage(el) {
  const section = el.closest('.settings-section');
  if (!section) return;
  if (section.querySelector('[id^="navp-servers-pagination-"]')) _navpServersPage = 1;
  else if (section.querySelector('[id^="navp-tools-pagination-"]')) _navpToolsPage = 1;
  else if (section.querySelector('[id^="navp-prompts-pagination-"]')) _navpPromptsPage = 1;
  else if (section.querySelector('[id^="navp-resources-pagination-"]')) _navpResourcesPage = 1;
  else if (section.querySelector('[id^="navp-overrides-pagination-"]')) _navpOverridesPage = 1;
  else if (section.querySelector('[id^="navp-proposals-pagination-"]')) _navpProposalsPage = 1;
}

// Pagination-State für Profil-Listen (Server/Tools/Prompts/Ressources),
// wie unter System -> Tool-Server.
let _navpServersPage = 1;
let _navpServersPerPage = 25;
let _navpToolsPage = 1;
let _navpToolsPerPage = 25;
let _navpPromptsPage = 1;
let _navpPromptsPerPage = 25;
let _navpResourcesPage = 1;
let _navpResourcesPerPage = 25;
let _navpOverridesPage = 1;
let _navpOverridesPerPage = 25;
let _navpProposalsPage = 1;
let _navpProposalsPerPage = 25;

// Aufgeklapptes Tool in der Profil-Tools-Liste (wie System-Toolserver)
let _expandedNavpTool = null;

function renderNavProfileTools(name, np) {
  const list = document.getElementById('navp-tools-list-' + name);
  if (!list) return;
  list.innerHTML = '';
  // Tool-Liste im tool-list-Container (gap zwischen den Boxen)
  list.className = 'tool-list';
  let allTools = [];
  (_allUpstreams || []).filter(u => np.upstreams.includes(u.name)).forEach(u => {
    u.tools.forEach(t => allTools.push({ ...t, server: u.name }));
  });
  const q = _navpSearch('tools');
  if (q) allTools = allTools.filter(t => t.name.toLowerCase().includes(q));
  const srvFilter = _navpServerFilter(name);
  if (srvFilter) allTools = allTools.filter(t => t.server === srvFilter);
  allTools.sort((a, b) => a.name.localeCompare(b.name));
  // Pagination (wie System -> Tool-Server)
  const total = allTools.length;
  const totalPages = Math.ceil(total / _navpToolsPerPage) || 1;
  if (_navpToolsPage > totalPages) _navpToolsPage = totalPages;
  const start = (_navpToolsPage - 1) * _navpToolsPerPage;
  const pageItems = allTools.slice(start, start + _navpToolsPerPage);
  const states = np.tool_states || {};
  pageItems.forEach(t => {
    const key = t.server + ':' + t.name;
    const state = states[key] || 'active';
    const expanded = _expandedNavpTool === key;
    const card = document.createElement('div');
    card.className = 'tool-card';
    if (expanded) card.classList.add('expanded');
    card.innerHTML = `
      <span class="tool-icon">${iconSvg('i-tool')}</span>
      <span class="tool-name"></span>
      <span class="badge-transport"></span>
      <label class="switch" title="aktivieren/deaktivieren">
        <input type="checkbox" class="navp-tool-toggle" ${state !== 'disabled' ? 'checked' : ''} aria-label="aktiv">
        <span class="switch-slider"></span>
      </label>
      <label class="switch" title="nur über Suche verfügbar">
        <input type="checkbox" class="navp-tool-search-toggle" ${state === 'search' ? 'checked' : ''} aria-label="nur Suche">
        <span class="switch-slider"></span>
      </label>
    `;
    card.querySelector('.tool-name').textContent = t.name;
    card.querySelector('.badge-transport').textContent = t.server;
    // Direkter Tool-Toggle: aktiv (checked) / deaktiviert
    const toggle = card.querySelector('.navp-tool-toggle');
    toggle.addEventListener('click', async (e) => {
      e.stopPropagation();
      const current = _navProfileByName(name);
      if (!current) return;
      const newStates = { ...(current.tool_states || {}) };
      newStates[key] = toggle.checked ? 'active' : 'disabled';
      try {
        await api('/api/nav-profiles/' + encodeURIComponent(name), {
          method: 'PUT',
          body: JSON.stringify({
            upstreams: current.upstreams,
            chat_profile_id: current.chat_profile_id,
            analysis_profile_id: current.analysis_profile_id,
            tool_states: newStates,
            icon: current.icon,
            system_prompt: current.system_prompt,
            skill_server: current.skill_server,
          }),
        });
        await loadNavProfiles();
      } catch (err) { notifyError('Fehler: ' + err.message); }
    });
    // 2. Toggle: nur über Suche verfügbar (search_only)
    const searchToggle = card.querySelector('.navp-tool-search-toggle');
    searchToggle.addEventListener('click', async (e) => {
      e.stopPropagation();
      const current = _navProfileByName(name);
      if (!current) return;
      const newStates = { ...(current.tool_states || {}) };
      newStates[key] = searchToggle.checked ? 'search' : 'active';
      try {
        await api('/api/nav-profiles/' + encodeURIComponent(name), {
          method: 'PUT',
          body: JSON.stringify({
            upstreams: current.upstreams,
            chat_profile_id: current.chat_profile_id,
            analysis_profile_id: current.analysis_profile_id,
            tool_states: newStates,
            icon: current.icon,
            system_prompt: current.system_prompt,
            skill_server: current.skill_server,
          }),
        });
        await loadNavProfiles();
      } catch (err) { notifyError('Fehler: ' + err.message); }
    });
    // Klick auf die Box klappt das Tool auf/zu (Details: description, schema).
    // Toggles (label.switch) und ihre Inputs sind ausgeschlossen — sonst
    // würde ein Toggle-Klick zusätzlich die Box auf-/zuklappen.
    card.addEventListener('click', (e) => {
      if (e.target.closest('.switch') || e.target.closest('input')) return;
      _expandedNavpTool = (_expandedNavpTool === key) ? null : key;
      renderNavProfileTools(name, np);
    });
    list.appendChild(card);
    // Aufgeklappt: Detail-Bereich (description + schema)
    if (expanded) {
      const detail = document.createElement('div');
      detail.className = 'tool-expanded-detail';
      const desc = t.description || '';
      const schema = t.schema ? JSON.stringify(t.schema, null, 2) : '';
      detail.innerHTML = `
        ${desc ? `<div class="tool-detail-kv"><strong>Beschreibung:</strong> ${escHtml(desc)}</div>` : ''}
        ${schema ? `<pre class="tool-detail-schema">${escHtml(schema)}</pre>` : ''}
      `;
      detail.addEventListener('click', (e) => e.stopPropagation());
      list.appendChild(detail);
    }
  });
  if (!allTools.length) list.innerHTML = `<p class="small-text">${escHtml(t('nav_profile.no_upstreams'))}</p>`;
  // Pagination-Container (wie System -> Tool-Server)
  const pagContainer = document.getElementById('navp-tools-pagination-' + name);
  if (pagContainer) {
    renderPagination(pagContainer, total, _navpToolsPage, _navpToolsPerPage, (p) => {
      _navpToolsPage = p;
      renderNavProfileTools(name, np);
    }, (n) => {
      _navpToolsPerPage = n;
      _navpToolsPage = 1;
      renderNavProfileTools(name, np);
    });
  }
}

function renderNavProfilePrompts(name, np) {
  const list = document.getElementById('navp-prompts-list-' + name);
  if (!list) return;
  list.innerHTML = '';
  let items = (_promptsData.prompts || []).filter(p => np.upstreams.includes(p.server));
  const q = _navpSearch('prompts');
  if (q) items = items.filter(p => (p.name || '').toLowerCase().includes(q) || (p.description || '').toLowerCase().includes(q));
  const srvFilter = _navpServerFilter(name);
  if (srvFilter) items = items.filter(p => p.server === srvFilter);
  items.sort((a, b) => a.name.localeCompare(b.name));
  // Pagination (wie System -> Tool-Server)
  const total = items.length;
  const totalPages = Math.ceil(total / _navpPromptsPerPage) || 1;
  if (_navpPromptsPage > totalPages) _navpPromptsPage = totalPages;
  const start = (_navpPromptsPage - 1) * _navpPromptsPerPage;
  const pageItems = items.slice(start, start + _navpPromptsPerPage);
  pageItems.forEach(p => {
    const card = document.createElement('div');
    card.className = 'tool-card';
    card.innerHTML = `<span class="tool-icon">${iconSvg('i-prompt')}</span><span class="tool-name"></span><span class="badge-transport"></span>`;
    card.querySelector('.tool-name').textContent = p.name;
    card.querySelector('.badge-transport').textContent = p.server;
    list.appendChild(card);
  });
  if (!items.length) list.innerHTML = '<p class="small-text">Keine Prompts verfügbar.</p>';
  // Pagination-Container (wie System -> Tool-Server)
  const pagContainer = document.getElementById('navp-prompts-pagination-' + name);
  if (pagContainer) {
    renderPagination(pagContainer, total, _navpPromptsPage, _navpPromptsPerPage, (p) => {
      _navpPromptsPage = p;
      renderNavProfilePrompts(name, np);
    }, (n) => {
      _navpPromptsPerPage = n;
      _navpPromptsPage = 1;
      renderNavProfilePrompts(name, np);
    });
  }
}

function renderNavProfileResources(name, np) {
  const list = document.getElementById('navp-resources-list-' + name);
  if (!list) return;
  list.innerHTML = '';
  let items = (_promptsData.resources || []).filter(r => np.upstreams.includes(r.server));
  const q = _navpSearch('resources');
  if (q) items = items.filter(r => (r.name || '').toLowerCase().includes(q) || (r.uri || '').toLowerCase().includes(q));
  const srvFilter = _navpServerFilter(name);
  if (srvFilter) items = items.filter(r => r.server === srvFilter);
  items.sort((a, b) => a.name.localeCompare(b.name));
  // Pagination (wie System -> Tool-Server)
  const total = items.length;
  const totalPages = Math.ceil(total / _navpResourcesPerPage) || 1;
  if (_navpResourcesPage > totalPages) _navpResourcesPage = totalPages;
  const start = (_navpResourcesPage - 1) * _navpResourcesPerPage;
  const pageItems = items.slice(start, start + _navpResourcesPerPage);
  pageItems.forEach(r => {
    const card = document.createElement('div');
    card.className = 'tool-card';
    card.innerHTML = `<span class="tool-icon">${iconSvg('i-resource')}</span><span class="tool-name"></span><span class="badge-transport"></span>`;
    card.querySelector('.tool-name').textContent = r.name;
    card.querySelector('.badge-transport').textContent = r.server;
    list.appendChild(card);
  });
  if (!items.length) list.innerHTML = '<p class="small-text">Keine Resources verfügbar.</p>';
  // Pagination-Container (wie System -> Tool-Server)
  const pagContainer = document.getElementById('navp-resources-pagination-' + name);
  if (pagContainer) {
    renderPagination(pagContainer, total, _navpResourcesPage, _navpResourcesPerPage, (p) => {
      _navpResourcesPage = p;
      renderNavProfileResources(name, np);
    }, (n) => {
      _navpResourcesPerPage = n;
      _navpResourcesPage = 1;
      renderNavProfileResources(name, np);
    });
  }
}

// Overrides laden (für die Nav-Profil-Overrides-Liste)
let _overridesData = [];

async function loadOverrides() {
  try {
    const res = await api('/api/agent/tool-overrides');
    _overridesData = res.overrides || [];
    if (_activeNavProfile) renderNavProfileOverrides(_activeNavProfile, _navProfileByName(_activeNavProfile));
  } catch (e) {
    console.error('Fehler beim Laden der Overrides:', e);
  }
}

function renderNavProfileOverrides(name, np) {
  const list = document.getElementById('navp-overrides-list-' + name);
  if (!list) return;
  list.innerHTML = '';
  // Tool-Liste im tool-list-Container (gap zwischen den Boxen, wie Server/Tools)
  list.className = 'tool-list';
  let items = _overridesData.filter(o => np.upstreams.includes(o.upstream));
  const q = _navpSearch('overrides');
  if (q) items = items.filter(o => (o.tool_name || '').toLowerCase().includes(q) || (o.description || '').toLowerCase().includes(q));
  const srvFilter = _navpServerFilter(name);
  if (srvFilter) items = items.filter(o => o.upstream === srvFilter);
  // Pagination (wie System -> Tool-Server)
  const total = items.length;
  const totalPages = Math.ceil(total / _navpOverridesPerPage) || 1;
  if (_navpOverridesPage > totalPages) _navpOverridesPage = totalPages;
  const start = (_navpOverridesPage - 1) * _navpOverridesPerPage;
  const pageItems = items.slice(start, start + _navpOverridesPerPage);
  pageItems.forEach(o => {
    const card = document.createElement('div');
    card.className = 'tool-card';
    card.innerHTML = `<span class="tool-icon">${iconSvg('i-tool')}</span><span class="tool-name"></span><span class="badge-transport"></span>`;
    card.querySelector('.tool-name').textContent = o.tool_name;
    card.querySelector('.badge-transport').textContent = o.upstream;
    list.appendChild(card);
  });
  if (!items.length) list.innerHTML = `<p class="small-text">${escHtml(t('overrides.no_overrides'))}</p>`;
  // Pagination-Container (wie System -> Tool-Server)
  const pagContainer = document.getElementById('navp-overrides-pagination-' + name);
  if (pagContainer) {
    renderPagination(pagContainer, total, _navpOverridesPage, _navpOverridesPerPage, (p) => {
      _navpOverridesPage = p;
      renderNavProfileOverrides(name, np);
    }, (n) => {
      _navpOverridesPerPage = n;
      _navpOverridesPage = 1;
      renderNavProfileOverrides(name, np);
    });
  }
}

// Vorschläge (Proposals) laden + rendern — zweite Box unter Overrides
let _proposalsData = [];

async function loadProposals() {
  try {
    const res = await api('/api/agent/proposals?limit=100');
    _proposalsData = res.items || [];
    if (_activeNavProfile) renderNavProfileProposals(_activeNavProfile, _navProfileByName(_activeNavProfile));
  } catch (e) {
    console.error('Fehler beim Laden der Vorschläge:', e);
  }
}

// Ziel-ID eines Vorschlags parsen: "tool:<name>.description" oder
// "tool:<name>.param:<p>" -> Tool-Name (letztes Vorkommen von ".param:"
// bzw. Suffix ".description" entscheidet, wie skills_agent._parse_tool_target).
function _proposalToolName(target) {
  if (!target || !target.startsWith('tool:')) return null;
  const rest = target.slice(5);
  if (rest.endsWith('.description')) return rest.slice(0, -'.description'.length) || null;
  const idx = rest.lastIndexOf('.param:');
  if (idx > 0) return rest.slice(0, idx) || null;
  return null;
}

function renderNavProfileProposals(name, np) {
  const list = document.getElementById('navp-proposals-list-' + name);
  if (!list) return;
  list.innerHTML = '';
  // Tool-Liste im tool-list-Container (gap zwischen den Boxen, wie Server/Tools)
  list.className = 'tool-list';
  // Nur Vorschläge, deren Ziel-Tool zu einem Upstream des Profils gehört
  const toolUpstreams = {};
  (_allUpstreams || []).filter(u => np.upstreams.includes(u.name)).forEach(u => {
    (u.tools || []).forEach(t => { toolUpstreams[t.name] = u.name; });
  });
  let items = _proposalsData.filter(p => {
    const tn = _proposalToolName(p.target);
    return tn && toolUpstreams[tn];
  });
  const q = _navpSearch('proposals');
  if (q) items = items.filter(p =>
    (p.target || '').toLowerCase().includes(q) ||
    (p.rationale || '').toLowerCase().includes(q) ||
    (p.proposed || '').toLowerCase().includes(q));
  // Server-Filter (eigener Dropdown in der Proposals-Box, leer = alle)
  const srvFilter = _navpServerFilter('proposals', name);
  if (srvFilter) items = items.filter(p => toolUpstreams[_proposalToolName(p.target)] === srvFilter);
  // Pagination (wie System -> Tool-Server)
  const total = items.length;
  const totalPages = Math.ceil(total / _navpProposalsPerPage) || 1;
  if (_navpProposalsPage > totalPages) _navpProposalsPage = totalPages;
  const start = (_navpProposalsPage - 1) * _navpProposalsPerPage;
  const pageItems = items.slice(start, start + _navpProposalsPerPage);
  pageItems.forEach(p => {
    const card = document.createElement('div');
    card.className = 'tool-card';
    card.innerHTML = `
      <span class="tool-icon">${iconSvg('i-tool')}</span>
      <span class="tool-name"></span>
      <span class="badge-transport"></span>
      <span class="small-text proposal-rationale"></span>
      <span class="badge-status"></span>
    `;
    card.querySelector('.tool-name').textContent = p.target || '—';
    card.querySelector('.badge-transport').textContent = toolUpstreams[_proposalToolName(p.target)] || '';
    card.querySelector('.proposal-rationale').textContent = p.rationale || '';
    const statusEl = card.querySelector('.badge-status');
    statusEl.textContent = p.status || '';
    list.appendChild(card);
  });
  if (!items.length) list.innerHTML = `<p class="small-text">${escHtml(t('overrides.no_proposals'))}</p>`;
  // Pagination-Container (wie System -> Tool-Server)
  const pagContainer = document.getElementById('navp-proposals-pagination-' + name);
  if (pagContainer) {
    renderPagination(pagContainer, total, _navpProposalsPage, _navpProposalsPerPage, (p) => {
      _navpProposalsPage = p;
      renderNavProfileProposals(name, np);
    }, (n) => {
      _navpProposalsPerPage = n;
      _navpProposalsPage = 1;
      renderNavProfileProposals(name, np);
    });
  }
}

// Logs: nur Logs der gewählten Server (Audit-Log, server-Filter je Profil)
let _navpLogPage = 1;
let _navpLogPerPage = 25;

async function loadNavProfileLogs(name) {
  const np = _navProfileByName(name);
  if (!np) return;
  try {
    const params = new URLSearchParams();
    params.set('limit', _navpLogPerPage);
    params.set('offset', (_navpLogPage - 1) * _navpLogPerPage);
    const levelEl = document.getElementById('navp-log-level-' + name);
    if (levelEl && levelEl.value) params.set('level', levelEl.value);
    const searchEl = document.getElementById('navp-log-search-' + name);
    if (searchEl && searchEl.value) params.set('query', searchEl.value.trim());
    // Server-Filter: nur die Upstreams des Profils (partial match je Server)
    const resp = await fetch('/api/audit?' + params.toString());
    if (!resp.ok) throw new Error('Audit-API fehlgeschlagen');
    const data = await resp.json();
    // Client-seitig auf Profil-Server filtern (API filtert nur einen Server)
    let filtered = (data.entries || []).filter(e => np.upstreams.includes(e.upstream));
    // Server-Filter-Dropdown (leer = alle)
    const srvFilter = _navpServerFilter(name);
    if (srvFilter) filtered = filtered.filter(e => e.upstream === srvFilter);
    renderNavProfileLogsTable(name, { entries: filtered, total: filtered.length });
  } catch (e) {
    console.error('loadNavProfileLogs fehlgeschlagen:', e.message);
  }
}

function renderNavProfileLogsTable(name, data) {
  const tbody = document.getElementById('navp-log-tbody-' + name);
  if (!tbody) return;
  tbody.innerHTML = '';
  (data.entries || []).forEach(e => {
    const tr = document.createElement('tr');
    const ts = new Date(e.ts * 1000);
    const level = _entryLevel(e);
    const levelClass = level === 'info' ? 'log-info' : (level === 'warn' ? 'log-warn' : 'log-error');
    tr.innerHTML = `<td class="log-time"></td><td><span class="log-level ${levelClass}"></span></td><td class="log-server"></td><td class="log-msg"></td>`;
    tr.querySelector('.log-time').textContent = ts.toLocaleTimeString();
    tr.querySelector('.log-level').textContent = level.toUpperCase();
    tr.querySelector('.log-server').textContent = e.upstream || '—';
    tr.querySelector('.log-msg').textContent = e.tool || e.error || '—';
    tbody.appendChild(tr);
  });
  const pagContainer = document.getElementById('navp-log-pagination-' + name);
  if (pagContainer) {
    renderPagination(pagContainer, data.total || 0, _navpLogPage, _navpLogPerPage, (p) => {
      _navpLogPage = p;
      loadNavProfileLogs(name);
    }, (n) => {
      _navpLogPerPage = n;
      _navpLogPage = 1;
      loadNavProfileLogs(name);
    });
  }
}

// Statistik-Seite pro Nav-Profil rendern
function renderNavProfileStats(name) {
  const stats = statsData;
  const np = _navProfileByName(name);
  if (!stats || !np) return;
  // Nur Daten der Upstreams des Profils (wie frueher)
  const byTool = (stats.by_tool || []).filter(r => np.upstreams.includes(r.upstream));
  const cards = document.getElementById('navstats-cards-' + name);
  if (cards) {
    let calls = 0, errors = 0;
    byTool.forEach(r => { calls += r.calls || 0; errors += r.errors || 0; });
    cards.innerHTML = `<div class="stats-cards-group"><div class="stat"><strong>${calls}</strong> Calls</div><div class="stat"><strong>${errors}</strong> Errors</div></div>`;
  }
  const n = statsTableLimit();
  const setN = (id, val) => { const el = document.getElementById(id); if (el) el.textContent = val; };
  setN(`navstats-top-n-most-${name}`, n);
  setN(`navstats-top-n-errors-${name}`, n);
  setN(`navstats-bottom-n-${name}`, n);
  // Tabellen: Top N Tools, Top N Fehler, Bottom N, letzte Calls
  const fillTable = (id, rows) => {
    const tbody = document.querySelector(`#${id} tbody`);
    if (!tbody) return;
    tbody.innerHTML = '';
    rows.forEach(r => {
      const tr = document.createElement('tr');
      tr.innerHTML = `<td>${escHtml(r.tool)}</td><td>${escHtml(r.upstream)}</td><td>${r.calls ?? r.errors ?? ''}</td>`;
      tbody.appendChild(tr);
    });
  };
  fillTable(`navstats-top-tools-${name}`, byTool.slice(0, n));
  fillTable(`navstats-top-errors-${name}`, [...byTool].sort((a, b) => b.errors - a.errors).slice(0, n));
  fillTable(`navstats-bottom-tools-${name}`, [...byTool].sort((a, b) => a.calls - b.calls).slice(0, n));
  // Letzte Calls (neueste zuerst, Zeit statt Calls)
  const lastTbody = document.querySelector(`#navstats-last-used-${name} tbody`);
  if (lastTbody) {
    lastTbody.innerHTML = '';
    const recent = [...byTool].sort((a, b) => (b.last_used || 0) - (a.last_used || 0)).slice(0, n);
    recent.forEach(r => {
      const tr = document.createElement('tr');
      const last = r.last_used ? new Date(r.last_used * 1000).toLocaleString(localeTag(), {hour: '2-digit', minute: '2-digit', second: '2-digit'}) : '–';
      tr.innerHTML = `<td>${escHtml(r.tool)}</td><td>${escHtml(r.upstream)}</td><td>${escHtml(last)}</td>`;
      lastTbody.appendChild(tr);
    });
  }
  // Search-Tools / Direkt-Tools
  const toolStates = stats.tool_states || {};
  const searchRows = byTool.filter(r => (toolStates[`${r.upstream}:${r.tool}`] || 'active') === 'search_only');
  const directRows = byTool.filter(r => (toolStates[`${r.upstream}:${r.tool}`] || 'active') === 'active');
  fillTable(`navstats-search-tools-${name}`, searchRows.slice(0, n));
  fillTable(`navstats-direct-tools-${name}`, directRows.slice(0, n));
  // Nutzung pro Appstream (Balken mit Segmenten)
  const bars = document.getElementById('navstats-bars-' + name);
  if (bars) {
    bars.innerHTML = '';
    const usage = {};
    byTool.forEach(r => {
      const bucket = usage[r.upstream] || (usage[r.upstream] = { search: 0, direct: 0, disabled: 0 });
      const st = toolStates[`${r.upstream}:${r.tool}`] || 'active';
      if (st === 'search_only') bucket.search += r.calls;
      else if (st === 'disabled') bucket.disabled += r.calls;
      else bucket.direct += r.calls;
    });
    const names = Object.keys(usage).sort();
    if (!names.length) {
      bars.innerHTML = '<div class="empty-hint">Keine Daten vorhanden.</div>';
    }
    for (const upName of names) {
      const b = usage[upName];
      const total = b.search + b.direct + b.disabled;
      const row = document.createElement('div');
      row.className = 'appstream-row';
      const pctSearch = total ? Math.round(b.search / total * 100) : 0;
      const pctDirect = total ? Math.round(b.direct / total * 100) : 0;
      const pctDisabled = total ? Math.round(b.disabled / total * 100) : 0;
      let barHtml = '';
      if (total > 0) {
        if (b.search) barHtml += `<div class="seg seg-search" data-seg="${pctSearch}" title="Search: ${b.search} Aufrufe (${pctSearch}%)"></div>`;
        if (b.direct) barHtml += `<div class="seg seg-direct" data-seg="${pctDirect}" title="Direkt: ${b.direct} Aufrufe (${pctDirect}%)"></div>`;
        if (b.disabled) barHtml += `<div class="seg seg-disabled" data-seg="${pctDisabled}" title="Deaktiviert: ${b.disabled} Aufrufe (${pctDisabled}%)"></div>`;
        const filled = pctSearch + pctDirect + pctDisabled;
        if (filled < 100) barHtml += `<div class="seg seg-empty" data-seg="${100 - filled}" title="Keine Aufrufe"></div>`;
      }
      row.innerHTML =
        `<div class="appstream-name" title="${escHtml(upName)}">${escHtml(upName)}</div>` +
        `<div class="appstream-bar">${barHtml}</div>` +
        `<div class="appstream-count">${total} Calls &middot; ${pctSearch}% Search / ${pctDirect}% Direkt</div>`;
      row.querySelectorAll('.seg[data-seg]').forEach(seg => {
        seg.style.setProperty('--seg-width', seg.dataset.seg + '%');
      });
      bars.appendChild(row);
    }
  }
  // Diagramme: Tool Calls pro Tag / Stunde (gefiltert auf Profil-Upstreams)
  const dayData = {};
  const hourData = {};
  const byDay = stats.by_day_upstream || {};
  Object.keys(byDay).forEach(day => {
    const filtered = {};
    Object.keys(byDay[day]).forEach(up => {
      if (np.upstreams.includes(up)) filtered[up] = byDay[day][up];
    });
    if (Object.keys(filtered).length) dayData[day] = filtered;
  });
  const byHour = stats.by_hour_upstream || {};
  Object.keys(byHour).forEach(hour => {
    const filtered = {};
    Object.keys(byHour[hour]).forEach(up => {
      if (np.upstreams.includes(up)) filtered[up] = byHour[hour][up];
    });
    if (Object.keys(filtered).length) hourData[hour] = filtered;
  });
  drawNavProfileChart(`navstats-day-chart-${name}`, dayData, 'day');
  drawNavProfileChart(`navstats-hour-chart-${name}`, hourData, 'hour');
}

// ECharts pro Profil-Statistik-Subpage (je ein Chart pro Container)
const _navProfileCharts = {};
function drawNavProfileChart(containerId, data, kind) {
  const container = document.getElementById(containerId);
  if (!container) return;
  // Chart initialisieren, wenn noch nicht vorhanden ODER der gespeicherte
  // Chart an ein VERWORFENES Element gebunden ist (Subpage wurde neu
  // gerendert — renderNavProfilePages ersetzt die Container). Ein
  // alter Chart auf einem detached Element rendert nichts.
  const stored = _navProfileCharts[containerId];
  const stale = !stored || stored._dom !== container;
  if (stale) {
    // Breite und Höhe sicherstellen: der Container kann beim Render
    // noch 0x0 sein (Subpage unsichtbar) — ohne feste Größe rendert
    // echarts nichts.
    if (container.offsetWidth === 0) container.style.width = '100%';
    if (container.offsetHeight === 0) container.style.height = '300px';
    _navProfileCharts[containerId] = echarts.init(container);
  }
  const chart = _navProfileCharts[containerId];
  if (!data || Object.keys(data).length === 0) {
    chart.clear();
    return;
  }
  const keys = Object.keys(data).sort();
  const upstreams = [...new Set(Object.values(data).flatMap(d => Object.keys(d)))];
  const colors = chartColors();
  const series = upstreams.map((up, i) => ({
    name: up,
    type: 'line',
    stack: 'total',
    areaStyle: {},
    emphasis: { focus: 'series' },
    data: keys.map(k => data[k][up] || 0),
    itemStyle: { color: colors[i % colors.length] }
  }));
  chart.setOption({
    tooltip: { trigger: 'axis' },
    legend: { data: upstreams, textStyle: { color: chartTextColor() }, bottom: 0 },
    grid: { bottom: 60 },
    xAxis: { type: 'category', data: keys, axisLabel: { color: chartTextColor() } },
    yAxis: { type: 'value', axisLabel: { color: chartTextColor() }, splitLine: { lineStyle: { color: chartGridColor() } } },
    dataZoom: [{ type: 'inside' }],
    series: series
  }, true);
}

// Nav-Profil CRUD (Modal)
// Verfügbare Icons für Nav-Profile (Symbol-IDs aus dem Sprite).
// Nur Icons, die NICHT bereits in der Navigation/sonstige UI verwendet werden.
const NAV_PROFILE_ICONS = ['i-star', 'i-heart', 'i-bolt', 'i-bell', 'i-flag',
  'i-book', 'i-calendar', 'i-clock', 'i-globe', 'i-tag', 'i-briefcase',
  'i-camera', 'i-music', 'i-rocket', 'i-shield', 'i-cloud', 'i-bulb', 'i-target'];

function showNavProfileModal(profile) {
  const isNew = !profile;
  const ups = [...(_allUpstreams || [])].sort((a, b) => a.name.localeCompare(b.name));
  // Default: erstes Icon aus der Auswahl (alle Picker-Icons sind Auswahl-Icons)
  const curIcon = profile && profile.icon && NAV_PROFILE_ICONS.includes(profile.icon)
    ? profile.icon : NAV_PROFILE_ICONS[0];
  const iconOpts = NAV_PROFILE_ICONS.map(id =>
    `<button type="button" class="navp-icon-opt${id === curIcon ? ' selected' : ''}" data-icon="${escAttr(id)}" title="${escAttr(id)}" aria-label="${escAttr(id)}">${iconSvg(id)}</button>`).join('');
  const bodyHtml = `
    <label for="navp-name">${escHtml(t('nav_profile.name'))}:</label>
    <input id="navp-name" type="text" maxlength="20" value="${escAttr(profile ? profile.name : '')}" ${isNew ? '' : 'readonly'} placeholder="z.B. familie">
    <label>${escHtml(t('nav_profile.icon'))}:</label>
    <div id="navp-icon-picker" class="navp-icon-picker">${iconOpts}</div>
    <label>${escHtml(t('nav_profile.upstreams'))}:</label>
    <div id="navp-upstreams-checks">
      ${ups.map(u => `<label class="checkbox-label"><input type="checkbox" data-navp-up="${escAttr(u.name)}" ${profile && profile.upstreams.includes(u.name) ? 'checked' : ''}> ${escHtml(u.name)}</label>`).join('')}
    </div>
    <label for="navp-skill-server">${escHtml(t('nav_profile.skill_server'))}:</label>
    <select id="navp-skill-server">
      <option value="">— ${escHtml(t('nav_profile.skill_server_none'))} —</option>
      ${ups.map(u => `<option value="${escAttr(u.name)}" ${profile && profile.skill_server === u.name ? 'selected' : ''}>${escHtml(u.name)}</option>`).join('')}
    </select>
    <p class="small-text">${escHtml(t('nav_profile.skill_server_hint'))}</p>
    <label for="navp-system-prompt">${escHtml(t('nav_profile.system_prompt'))}:</label>
    <textarea id="navp-system-prompt" rows="4" placeholder="${escAttr(t('nav_profile.system_prompt_placeholder'))}">${escHtml(profile ? (profile.system_prompt || '') : '')}</textarea>`;
  const prevFocus = document.activeElement;
  const m = openModal({
    title: isNew ? t('nav_profile.add') : t('nav_profile.edit'),
    bodyHtml,
    buttons: [
      { label: t('settings_page.save'), primary: true, onClick: async () => {
        const name = document.getElementById('navp-name').value.trim();
        if (!name) { notifyError('Name erforderlich'); return; }
        if (name.length > 20) { notifyError(t('nav_profile.name_too_long')); return; }
        const upstreams = [...document.querySelectorAll('#navp-upstreams-checks input[data-navp-up]:checked')].map(cb => cb.dataset.navpUp);
        // Icon-Picker im Modal-Body suchen (nicht über geschlossene Variable,
        // sonst ReferenceError beim Speichern → leere Seite).
        const picker = m.body.querySelector('#navp-icon-picker');
        const selIcon = picker ? picker.querySelector('.navp-icon-opt.selected') : null;
        const payload = {
          upstreams,
          icon: selIcon ? selIcon.dataset.icon : 'i-profile',
          system_prompt: document.getElementById('navp-system-prompt').value,
          skill_server: document.getElementById('navp-skill-server').value,
          // Bestehende Modell-Zuordnungen beibehalten (keine Auswahl mehr im Formular)
          chat_profile_id: profile ? profile.chat_profile_id : null,
          analysis_profile_id: profile ? profile.analysis_profile_id : null,
        };
        try {
          if (isNew) {
            payload.name = name;
            await api('/api/nav-profiles', { method: 'POST', body: JSON.stringify(payload) });
          } else {
            await api('/api/nav-profiles/' + encodeURIComponent(profile.name), { method: 'PUT', body: JSON.stringify(payload) });
          }
          m.close(true);
          await loadNavProfiles();
          // Aktive Profil-Seite nach dem Re-Render wieder aktivieren
          // (renderNavProfilePages ersetzt die Seiten und verliert damit
          // den active-Zustand — sonst bleibt die Seite leer).
          if (_activeNavProfile && _navProfiles.some(p => p.name === _activeNavProfile)) {
            activateTab('navprofile:' + _activeNavProfile);
          }
          notify('✓ Profil gespeichert');
        } catch (e) { notifyError('Fehler: ' + e.message); }
      } },
      { label: t('chat.cancel'), onClick: () => m.close(false) },
    ],
    onClose: () => { if (prevFocus && prevFocus.focus) prevFocus.focus(); },
  });
  // Icon-Auswahl: Klick wählt das Symbol (Radio-Verhalten).
  // Listener erst NACH openModal (Element existiert dann im DOM).
  const iconPicker = m.body.querySelector('#navp-icon-picker');
  if (iconPicker) {
    iconPicker.addEventListener('click', (e) => {
      const btn = e.target.closest('.navp-icon-opt');
      if (!btn) return;
      iconPicker.querySelectorAll('.navp-icon-opt').forEach(b => b.classList.remove('selected'));
      btn.classList.add('selected');
    });
  }
}

async function deleteNavProfile(name) {
  // Warnhinweis-Popup mit Bestaetigung (showConfirm liefert true/false)
  const ok = await showConfirm(t('nav_profile.delete_confirm').replace('{name}', name));
  if (!ok) return;
  try {
    await api('/api/nav-profiles/' + encodeURIComponent(name), { method: 'DELETE' });
    if (_activeNavProfile === name) { _activeNavProfile = null; activateTab('home'); }
    await loadNavProfiles();
    notify('✓ Profil gelöscht');
  } catch (e) { notifyError('Fehler: ' + e.message); }
}

// System → Assistent: Support-Formular + Hinweis ohne LLM-Profil
function renderSystemAssistentForm() {
  const container = document.getElementById('system-assistent-form');
  if (!container) return;
  container.innerHTML = '';
  // Support-Felder aus dem Schema (Gruppe "support")
  const schema = (_agentSchema || []).find(g => g.id === 'support');
  if (schema) {
    const section = document.createElement('div');
    section.className = 'settings-section';
    section.innerHTML = `<div class="card-header"><h3></h3></div><div class="card-body"></div>`;
    section.querySelector('h3').textContent = schema.title;
    // Speichern-Button als Icon INS card-header (rechte Seite, wie Gateway)
    const headerBtn = document.createElement('button');
    headerBtn.className = 'icon-btn';
    headerBtn.id = 'save-support-btn';
    headerBtn.title = t('settings_page.save');
    headerBtn.setAttribute('aria-label', t('settings_page.save'));
    headerBtn.innerHTML = iconSvg('i-save');
    headerBtn.addEventListener('click', saveAgentSettings);
    section.querySelector('.card-header').appendChild(headerBtn);
    const body = section.querySelector('.card-body');
    schema.fields.forEach(f => {
      const table = document.createElement('table');
      table.className = 'form-table';
      const val = _agentValues ? _agentValues[f.key] : f.default;
      let input;
      if (f.type === 'bool') {
        input = document.createElement('input');
        input.type = 'checkbox';
        input.checked = !!val;
      } else if (f.type === 'text') {
        input = document.createElement('textarea');
        input.value = val != null ? val : '';
        input.rows = 10;
        input.className = 'form-textarea';
      } else if (f.type === 'str' && f.options) {
        input = document.createElement('select');
        f.options.forEach(opt => {
          const option = document.createElement('option');
          option.value = opt;
          option.textContent = opt === 'content' ? 'Inhaltsbereich' : 'Rechte Spalte';
          if (opt === val) option.selected = true;
          input.appendChild(option);
        });
      } else {
        input = document.createElement('input');
        input.type = f.type === 'int' || f.type === 'float' ? 'number' : 'text';
        input.value = val != null ? val : '';
      }
      input.id = 'agent-field-' + f.key;
      const row1 = document.createElement('tr');
      const labelCell = document.createElement('td');
      const label = document.createElement('label');
      label.textContent = f.label;
      label.setAttribute('for', input.id);
      labelCell.appendChild(label);
      labelCell.className = 'form-label-cell';
      const inputCell = document.createElement('td');
      inputCell.appendChild(input);
      inputCell.className = 'form-input-cell';
      input.className = 'form-input';
      if (f.type === 'bool') {
        inputCell.className = 'form-input-cell checkbox-cell';
        input.className = 'form-checkbox';
      }
      row1.appendChild(labelCell);
      row1.appendChild(inputCell);
      const row2 = document.createElement('tr');
      const emptyCell = document.createElement('td');
      emptyCell.className = 'form-empty-cell';
      const hintCell = document.createElement('td');
      hintCell.className = 'form-hint-cell';
      if (f.hint) {
        const hint = document.createElement('p');
        hint.className = 'hint-text';
        hint.textContent = f.hint;
        hintCell.appendChild(hint);
      }
      row2.appendChild(emptyCell);
      row2.appendChild(hintCell);
      table.appendChild(row1);
      table.appendChild(row2);
      body.appendChild(table);
    });
    // Modell-Auswahl für den Support (pro Box im Assistente-Tab)
    const modelTable = document.createElement('table');
    modelTable.className = 'form-table';
    const mRow1 = document.createElement('tr');
    const mLabelCell = document.createElement('td');
    const mLabel = document.createElement('label');
    mLabel.textContent = t('settings_page.support_model');
    mLabel.setAttribute('for', 'model-support_profile_id');
    mLabelCell.appendChild(mLabel);
    mLabelCell.className = 'form-label-cell';
    const mInputCell = document.createElement('td');
    const mSelect = document.createElement('select');
    mSelect.id = 'model-support_profile_id';
    const mEmpty = document.createElement('option');
    mEmpty.value = '';
    mEmpty.textContent = '— —';
    mSelect.appendChild(mEmpty);
    _llmProfiles.filter(p => p.enabled).forEach(p => {
      const opt = document.createElement('option');
      opt.value = p.id;
      opt.textContent = `${p.name} (${p.model})`;
      mSelect.appendChild(opt);
    });
    mSelect.value = _agentValues && _agentValues.support_profile_id != null ? String(_agentValues.support_profile_id) : '';
    mInputCell.appendChild(mSelect);
    mInputCell.className = 'form-input-cell';
    mRow1.appendChild(mLabelCell);
    mRow1.appendChild(mInputCell);
    const mRow2 = document.createElement('tr');
    const mEmptyCell = document.createElement('td');
    mEmptyCell.className = 'form-empty-cell';
    const mHintCell = document.createElement('td');
    mHintCell.className = 'form-hint-cell';
    const mHint = document.createElement('p');
    mHint.className = 'hint-text';
    mHint.textContent = t('settings_page.support_model_hint');
    mHintCell.appendChild(mHint);
    mRow2.appendChild(mEmptyCell);
    mRow2.appendChild(mHintCell);
    modelTable.appendChild(mRow1);
    modelTable.appendChild(mRow2);
    body.appendChild(modelTable);
    container.appendChild(section);
  }
}

// System → Assistent-Formular initial rendern (nach loadAgentSettings)
function _renderSystemAssistentIfVisible() {
  if (document.getElementById('settings-system-assistent')?.classList.contains('active')) {
    renderSystemAssistentForm();
    renderAgentSettingsForm(_agentSchema || []);
  }
}

// Statistik-Seiten neu rendern (nach loadStats)
function _renderAllNavProfileStats() {
  for (const p of _navProfiles) renderNavProfileStats(p.name);
}

document.querySelectorAll('#system-tabs .agent-tab[data-subpage]').forEach(tab => {
  tab.addEventListener('click', () => activateSystemSubpage(tab.dataset.subpage));
});

// Nav-Profil-Sub-Tabs: eigenes Muster (Klassen .nav-profile-tab /
// .nav-profile-subpage), um keine Konflikte mit .server-tab /
// .server-subpage (andere Klick-Handler) zu bekommen.
function activateNavProfileSubpage(name, subpage) {
  const page = document.getElementById(`navp-${name}-${subpage}`);
  if (!page) return;
  // Nur die Subpages dieses Profils zuruecksetzen. Wichtig: der
  // Seiten-Container selbst hat die Klasse .nav-profile-page und
  // muss AKTIV bleiben (sonst verschwindet die ganze Seite beim
  // Tab-Klick).
  document.querySelectorAll(`#nav-profile-pages .nav-profile-subpage.active`).forEach(p => p.classList.remove('active'));
  // Andere Profil-Seiten deaktivieren (nur eine Seite aktiv)
  document.querySelectorAll(`#nav-profile-pages .nav-profile-page`).forEach(p => {
    if (p.id !== 'page-navprofile-' + name) p.classList.remove('active');
  });
  const profilePage = document.getElementById('page-navprofile-' + name);
  if (profilePage) profilePage.classList.add('active');
  page.classList.add('active');
  const tabs = document.querySelectorAll(`#navp-${name}-tabs .nav-profile-tab`);
  tabs.forEach(t => {
    const active = t.dataset.subpage === subpage;
    t.classList.toggle('active', active);
    t.setAttribute('aria-selected', active ? 'true' : 'false');
  });
  // Subpage in localStorage speichern (F5 restoration).
  // activeTab mit Subpage aktualisieren, damit F5 den aktiven Tab +
  // Subpage wiederherstellt (sonst springt F5 zum Uebersichts-Tab).
  try {
    localStorage.setItem('activeNavProfileSubpage:' + name, subpage);
    localStorage.setItem('activeTab', 'navprofile:' + name + ':' + subpage);
  } catch (e) {}
  // Daten lazy laden (gefiltert auf die Upstreams des Profils)
  const np = _navProfileByName(name);
  if (subpage === 'overview') renderNavProfileOverview(name);
  if (subpage === 'servers') renderNavProfileServers(name);
  if (subpage === 'tools' && np) renderNavProfileTools(name, np);
  if (subpage === 'prompts' && np) renderNavProfilePrompts(name, np);
  if (subpage === 'resources' && np) renderNavProfileResources(name, np);
  if (subpage === 'overrides') { loadOverrides(); loadProposals(); if (np) { renderNavProfileOverrides(name, np); renderNavProfileProposals(name, np); } }
  if (subpage === 'logs') loadNavProfileLogs(name);
  if (subpage === 'stats') { loadStats(); renderNavProfileStats(name); }
}

// Nav-Profil-Tabs: Listener wird bei jedem Render neu gesetzt
// (siehe renderNavProfilePages) — kein statischer Handler nötig.

// Load users on page load
document.addEventListener('DOMContentLoaded', function() {
  loadCurrentUser().then(() => {

    // Agent-Einstellungen + LLM-Profile frueh laden, damit Chat-Status
    // (Online/Offline) und Chat-Sichtbarkeit sofort korrekt sind.
    // loadAgentSettings() ist idempotent und wird auch beim Oeffnen des
    // Agent-Tabs erneut aufgerufen.
    if (currentUser) loadAgentSettings();
  });
});

// i18n - Internationalisierung
let currentLang = (() => { try { return localStorage.getItem('lang') || 'de'; } catch (e) { return 'de'; } })();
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
    const translated = t(key);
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
  if (total <= perPage && !onPerPageChange) { container.style.display = 'none'; return; }
  container.style.display = 'flex';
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
    label.textContent = 'Zeilen pro Seite:';
    selCell.appendChild(label);
    const sel = document.createElement('select');
    sel.className = 'pagination-per-page';
    sel.setAttribute('aria-label', 'Ergebnisse pro Seite');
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
  prev.setAttribute('aria-label', 'Vorherige Seite');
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
    btn.setAttribute('aria-label', `Seite ${n}`);
    if (n === page) btn.setAttribute('aria-current', 'page');
    btn.addEventListener('click', () => onChange(n));
    pages.appendChild(btn);
  }
  container.appendChild(pages);

  // Weiter-Pfeil
  const next = document.createElement('button');
  next.className = 'pagination-btn';
  next.innerHTML = '<svg class="icon" aria-hidden="true"><use href="#i-chevron"></use></svg>';
  next.setAttribute('aria-label', 'Nächste Seite');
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
function showConfirm(message, onConfirm) {
  if (_confirmResolve) return; // bereits offen
  const prevFocus = document.activeElement;
  // Rückgabe via Promise für bequeme await-Nutzung
  let _confirmResolveRef = null;
  const m = openModal({
    title: 'Bestätigen',
    bodyHtml: `<p class="confirm-message"></p>`,
    buttons: [
      { label: 'Bestätigen', primary: true, onClick: () => { m.close(true); if (onConfirm) onConfirm(); } },
      { label: 'Abbrechen', onClick: () => m.close(false) },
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

function showPrompt(title, placeholder, onPrompt, inputType) {
  if (_confirmResolve) return; // Modal-System: nur ein Dialog gleichzeitig
  const prevFocus = document.activeElement;
  const m = openModal({
    title,
    bodyHtml: `
      <label for="gw-prompt-input">Eingabe:</label>
      <input id="gw-prompt-input" type="${inputType || 'text'}" placeholder="" autocomplete="off">`,
    buttons: [
      { label: 'OK', primary: true, onClick: () => {
        const v = m.body.querySelector('input').value;
        m.close(v || null);
      } },
      { label: 'Abbrechen', onClick: () => m.close(null) },
    ],
    onClose: (value) => {
      if (prevFocus && prevFocus.focus) prevFocus.focus();
      onPrompt(value);
    },
  });
  m.body.querySelector('input').placeholder = placeholder || '';
  // Enter bestätigt
  m.body.querySelector('input').addEventListener('keydown', (e) => {
    if (e.key === 'Enter') {
      const v = m.body.querySelector('input').value;
      m.close(v || null);
    }
  });
}


const META_TOOLS = [
  { name: 'search_tools', desc: 'Suche alle registrierten MCP-Tools über alle Upstreams hinweg nach Name oder Beschreibung.' },
  { name: 'execute_tool', desc: 'Führe ein Tool auf einem benannten Upstream-Server durch exakten Tool-Namen aus.' },
  { name: 'list_servers', desc: 'Listet Upstream-Server und ihren Status auf.' }
];
// Nur ein Server kann gleichzeitig aufgeklappt sein (Phase 8)
let _expandedServer = null;
let currentEdit = null;

// =========================================================================
// Navigation (Phase 7): Sidebar ersetzt die obere Tab-Leiste.
// Einträge: Home, Tool-Server, Profile, Statistiken, Settings, Help, Logout.
// =========================================================================
function activateTab(page) {
  document.querySelectorAll('.nav-item[data-page]').forEach(t => {
    t.classList.remove('active');
    t.removeAttribute('aria-current');
  });
  document.querySelectorAll('.page').forEach(p => p.classList.remove('active'));
  // Dynamische Seiten: navprofile:<name>:<subpage> und stats:<name>
  let pageId = null;
  let titleText = null;
  if (page.startsWith('navprofile:')) {
    const parts = page.split(':');
    const name = parts[1];
    const sub = parts[2] || 'overview';
    pageId = 'page-navprofile-' + name;
    titleText = name;
    _activeNavProfile = name;
    activateNavProfileSubpage(name, sub);
  } else if (page.startsWith('stats:')) {
    // Legacy: stats:<name> -> Statistik-Subtab des Profils
    const name = page.split(':')[1];
    pageId = 'page-navprofile-' + name;
    titleText = name;
    _activeNavProfile = name;
    activateNavProfileSubpage(name, 'stats');
  } else {
    pageId = 'page-' + page;
  }
  const tab = document.querySelector(`.nav-item[data-page="${page}"]`);
  const pageEl = document.getElementById(pageId);
  if (!pageEl) return;
  if (tab) {
    tab.classList.add('active');
    tab.setAttribute('aria-current', 'page');
  }
  pageEl.classList.add('active');
  // Titel-Karte und mobile Leiste: Name der aktuellen Seite
  if (titleText === null) {
    const label = tab ? tab.querySelector('.nav-label') : null;
    titleText = label ? label.textContent : page;
  }
  const pageTitle = document.getElementById('page-title');
  if (pageTitle) pageTitle.textContent = titleText;
  const mobileTitle = document.getElementById('mobile-title');
  if (mobileTitle) mobileTitle.textContent = titleText;
  if (page === 'profiles') loadProfiles();
  if (page === 'help') updateHelpToc();
  if (page === 'chat') {
    // Chat-Seite: Modell-Label aktualisieren und Nachrichten neu rendern
    updateChatModelLabel();
    renderChatHistory();
    const input = document.getElementById('chat-input');
    if (input) input.focus();
  }
  // Mobil: Drawer nach Auswahl schließen
  if (window.innerWidth < 768) closeDrawer();
}

// Hilfe-Subtabs (Allgemein / API): Klick schaltet die Subpage um.
// Die Buttons haben data-hnav="general"|"api", die Subpages
// #help-general / #help-api (Klassen .help-subpage, .active).
document.querySelectorAll('#help-nav-tabs .server-tab[data-hnav]').forEach(tab => {
  tab.addEventListener('click', () => {
    const name = tab.dataset.hnav;
    document.querySelectorAll('#help-nav-tabs .server-tab').forEach(t => {
      const active = t.dataset.hnav === name;
      t.classList.toggle('active', active);
      t.setAttribute('aria-selected', active ? 'true' : 'false');
    });
    document.querySelectorAll('#page-help .help-subpage').forEach(p => {
      p.classList.toggle('active', p.id === 'help-' + name);
    });
  });
});

// Help TOC functionality
const helpToc = document.getElementById('help-toc');
const helpSections = [...document.querySelectorAll('#page-help .gh-section')];
function updateHelpToc() {
  if (!helpToc || !helpSections.length) return;
  const links = helpToc.querySelectorAll('a');
  links.forEach((link, i) => {
    const section = helpSections[i];
    if (section) {
      const rect = section.getBoundingClientRect();
      const isVisible = rect.top >= 0 && rect.top < window.innerHeight;
      link.classList.toggle('gh-toc-active', isVisible);
    }
  });
}
window.addEventListener('scroll', () => {
  if (document.getElementById('page-help').classList.contains('active')) {
    updateHelpToc();
  }
});
helpSections.forEach(section => {
  section.addEventListener('scroll', updateHelpToc);
});
// helpToc kann null sein (das alte #help-toc-Element wurde beim
// Hilfe-Umbau entfernt) — ohne Guard bricht der gesamte Script-Load
// ab (Navigation bleibt leer).
if (helpToc) {
  helpToc.querySelectorAll('a').forEach(link => {
    link.addEventListener('click', (e) => {
      e.preventDefault();
      const targetId = link.getAttribute('href').slice(1);
      const target = document.getElementById(targetId);
      if (target) {
        target.scrollIntoView({ behavior: 'smooth' });
      }
    });
  });
}
document.querySelectorAll('.nav-item[data-page]').forEach(item => {
  item.addEventListener('click', () => {
    activateTab(item.dataset.page);
    try { localStorage.setItem('activeTab', item.dataset.page); } catch (e) {}
  });
});
// Tastaturbedienung (Pfeiltasten navigieren, Phase 6.2)
document.querySelectorAll('.nav-item[data-page]').forEach(item => {
  item.addEventListener('keydown', (e) => {
    const items = [...document.querySelectorAll('.nav-item[data-page]')];
    const idx = items.indexOf(item);
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      const next = e.key === 'ArrowDown' ? (idx + 1) % items.length : (idx - 1 + items.length) % items.length;
      items[next].focus();
    }
  });
});

// =========================================================================
// Einklappbare Navigation (Desktop, ab 768 px) — Zustand in localStorage
// (gw_nav_collapsed). Standard: ausgeklappt ab 1024 px, eingeklappt
// 768–1023 px. Mobil (<768 px) gilt nur der Drawer.
// =========================================================================
const NAV_COLLAPSE_KEY = 'gw_nav_collapsed';

function navDefaultCollapsed() {
  return window.innerWidth >= 768 && window.innerWidth < 1024;
}

function navStoredCollapsed() {
  try {
    const v = localStorage.getItem(NAV_COLLAPSE_KEY);
    if (v === 'true') return true;
    if (v === 'false') return false;
  } catch (e) { /* ignorieren */ }
  return null;
}

function applyNavCollapsed(collapsed) {
  const sidebar = document.getElementById('sidebar');
  const btn = document.getElementById('nav-collapse-btn');
  if (!sidebar || !btn) return;
  sidebar.classList.toggle('collapsed', collapsed);
  btn.setAttribute('aria-expanded', collapsed ? 'false' : 'true');
  const key = collapsed ? 'nav.expand' : 'nav.collapse';
  const label = t(key);
  btn.title = label !== key ? label : (collapsed ? 'Navigation ausklappen' : 'Navigation einklappen');
  btn.setAttribute('aria-label', btn.title);
  btn.innerHTML = iconSvg(collapsed ? 'i-expand' : 'i-collapse');
}

function toggleNavCollapsed() {
  const sidebar = document.getElementById('sidebar');
  if (!sidebar) return;
  const collapsed = !sidebar.classList.contains('collapsed');
  applyNavCollapsed(collapsed);
  try { localStorage.setItem(NAV_COLLAPSE_KEY, collapsed ? 'true' : 'false'); } catch (e) {}
}

// =========================================================================
// Drawer (mobil, unter 768 px): Sidebar als Drawer von links über einem
// abgedunkelten Hintergrund. Fokus-Falle, Escape, Hintergrund-Tippen und
// Schließen-Button; Fokus zurück auf den Hamburger-Button.
// =========================================================================
let _drawerOpen = false;
let _drawerPrevFocus = null;

function openDrawer() {
  const sidebar = document.getElementById('sidebar');
  const backdrop = document.getElementById('drawer-backdrop');
  const menuBtn = document.getElementById('menu-btn');
  if (!sidebar || !backdrop || !menuBtn) return;
  _drawerPrevFocus = document.activeElement;
  _drawerOpen = true;
  sidebar.classList.add('drawer-open');
  backdrop.classList.add('active');
  menuBtn.setAttribute('aria-expanded', 'true');
  menuBtn.setAttribute('aria-label', t('nav.menu_close') !== 'nav.menu_close' ? t('nav.menu_close') : 'Menü schließen');
  // Seite dahinter inert/aria-hidden und nicht scrollbar
  document.getElementById('main-content').setAttribute('aria-hidden', 'true');
  document.body.style.overflow = 'hidden';
  // Fokus in den Drawer
  const firstItem = sidebar.querySelector('.nav-item');
  if (firstItem) firstItem.focus();
}

function closeDrawer() {
  const sidebar = document.getElementById('sidebar');
  const backdrop = document.getElementById('drawer-backdrop');
  const menuBtn = document.getElementById('menu-btn');
  if (!sidebar || !backdrop || !menuBtn) return;
  _drawerOpen = false;
  sidebar.classList.remove('drawer-open');
  backdrop.classList.remove('active');
  menuBtn.setAttribute('aria-expanded', 'false');
  menuBtn.setAttribute('aria-label', t('nav.menu_open') !== 'nav.menu_open' ? t('nav.menu_open') : 'Menü öffnen');
  document.getElementById('main-content').removeAttribute('aria-hidden');
  document.body.style.overflow = '';
  // Fokus zurück auf den Hamburger-Button
  menuBtn.focus();
}

// Fokus-Falle im offenen Drawer (Tab bleibt im Drawer)
document.addEventListener('keydown', (e) => {
  if (!_drawerOpen || e.key !== 'Tab') return;
  const sidebar = document.getElementById('sidebar');
  if (!sidebar) return;
  const focusables = sidebar.querySelectorAll('button, a[href], [tabindex]:not([tabindex="-1"])');
  if (!focusables.length) return;
  const first = focusables[0];
  const last = focusables[focusables.length - 1];
  if (e.shiftKey && document.activeElement === first) {
    e.preventDefault();
    last.focus();
  } else if (!e.shiftKey && document.activeElement === last) {
    e.preventDefault();
    first.focus();
  }
});

// Escape schließt den Drawer
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && _drawerOpen) closeDrawer();
});

let _lastUpstreamNames = '';
var _allUpstreams = []; // gecacht für Nav-Profil-Listen (var: kein TDZ, hoisted)

async function loadUpstreams() {
  try {
    const ups = await api('/api/upstreams');
    _allUpstreams = ups;
    renderTree(ups);
    // Sofort rendern, auch wenn Übersetzungen noch nicht geladen sind
    // (renderHomeServerList hat einen Guard für translations)
    renderHomeServerList(ups);
    updateStatusBar(ups);
    // Alte Server-Seite entfernt — Nav-Profil-Tools aktualisieren,
    // wenn ein Profil aktiv ist
    if (_activeNavProfile) renderNavProfileLists();
    // Nav-Profile nur neu rendern, wenn sich die Upstream-Liste geändert hat
    // (sonst würde der 10s-Refresh die Navigation stören)
    const names = ups.map(u => u.name).sort().join(',');
    if (names !== _lastUpstreamNames) {
      _lastUpstreamNames = names;
      renderNavProfiles();
      updateHomeHints();
    }
  } catch (e) {
    console.error('loadUpstreams fehlgeschlagen:', e.message);
  }
}

function updateStatusBar(ups) {
  const servers = ups.length;
  const enabledUps = ups.filter(u => u.enabled !== false);
  const connected = enabledUps.filter(u => u.status === 'connected').length;
  const tools = ups.reduce((sum, u) => sum + u.tools.length, 0);
  const activeTools = ups.reduce((sum, u) => sum + u.tools.filter(t => t.state === 'active').length, 0);
  const dotClass = connected === enabledUps.length ? 'connected' : (connected > 0 ? 'error' : 'disconnected');
  const dot = document.getElementById('stat-dot');
  if (dot) dot.className = `status-dot ${dotClass}`;
  const serversEl = document.getElementById('stat-servers');
  if (serversEl) serversEl.textContent = `${connected}/${servers}`;
  const toolsEl = document.getElementById('stat-tools');
  if (toolsEl) toolsEl.textContent = `${activeTools}/${tools}`;
  const connectedEl = document.getElementById('stat-connected');
  if (connectedEl) connectedEl.textContent = '';
  updateStatTime();
  // Vorbedingungs-Hinweise aktualisieren
  updateHomeHints();
}

function renderTree(ups) {
  try {
  const ul = document.getElementById('tree');
  if (!ul) return;
  ul.innerHTML = '';
  // Suchfilter anwenden
  const query = _serverSearch.toLowerCase().trim();
  let filtered = [...ups].sort((a, b) => a.name.localeCompare(b.name));
  if (query) {
    filtered = filtered.filter(u =>
      u.name.toLowerCase().includes(query) ||
      (u.url && u.url.toLowerCase().includes(query))
    );
  }
  // Pagination
  const total = filtered.length;
  const totalPages = Math.ceil(total / _serverPerPage) || 1;
  if (_serverPage > totalPages) _serverPage = totalPages;
  const start = (_serverPage - 1) * _serverPerPage;
  const pageItems = filtered.slice(start, start + _serverPerPage);

  // Offene Edit-Formular-Werte sichern (Auto-Refresh darf keine
  // Benutzereingaben verwerfen)
  const prevFormValues = _captureEditFormValues();

  for (const u of pageItems) {
    const li = document.createElement('li');
    const node = document.createElement('div');
    node.className = 'tree-node server-card';
    // Nur ein Server kann aufgeklappt sein
    const expanded = _expandedServer === u.name;
    if (expanded) node.classList.add('expanded');
    const transport = u.transport === 'stdio' ? 'STDIO' : 'HTTP';
    // Beschreibung des angezapften Servers (server_info.description, Fallback
    // instructions aus initialize) zwischen Name und Badge, dunkelblauer Hintergrund.
    const desc = (u.server_info && u.server_info.description) || u.instructions || '';
    node.innerHTML = `
      <span class="server-icon">${iconSvg('i-server')}</span>
      <span class="server-name"></span>
      ${desc ? `<span class="server-desc">${escHtml(desc)}</span>` : ''}
      <span class="badge-transport">${transport}</span>
      <span class="actions">
        <button class="icon-btn ${u.enabled ? 'btn-on' : 'btn-off'}" title="${u.enabled ? 'deaktivieren' : 'aktivieren'}" aria-label="${escAttr(u.name)} ${u.enabled ? 'deaktivieren' : 'aktivieren'}">${iconSvg('i-power')}</button>
        <button class="icon-btn reconnect" title="neu verbinden" aria-label="${escAttr(u.name)} neu verbinden">${iconSvg('i-refresh')}</button>
        <button class="icon-btn del" title="löschen" aria-label="${escAttr(u.name)} löschen">${iconSvg('i-trash')}</button>
      </span>
    `;
    node.querySelector('.server-name').textContent = u.name;
    const [toggleBtn, reconnectBtn, delBtn] = node.querySelectorAll('.actions .icon-btn');
    toggleBtn.addEventListener('click', (e) => { e.stopPropagation(); toggleUp(u.name); });
    reconnectBtn.addEventListener('click', (e) => { e.stopPropagation(); reconnectUp(u.name); });
    delBtn.addEventListener('click', (e) => { e.stopPropagation(); delUp(u.name); });
    node.addEventListener('click', () => toggleServer(u.name));
    li.appendChild(node);
    if (expanded) {
      // Aufgeklappter Bereich: inline Edit-Formular (kein Popup).
      // Speichern-Button als Icon INS card-header (rechte Seite, wie
      // die anderen Icons). Keine generieren-/abbrechen-Buttons.
      const wrap = document.createElement('div');
      wrap.className = 'table-wrap detail-panel server-edit-panel';
      wrap.innerHTML = buildEditFormHtml(u);
      currentEdit = u;
      wrap.querySelector('#edit-transport').value = u.transport;
      wrap.querySelector('#edit-reconnect').value = String(u.reconnect !== false);
      // Gesicherte Werte zurückspielen (Auto-Refresh)
      if (prevFormValues && prevFormValues.name === u.name) {
        restoreEditFormValues(wrap, prevFormValues);
      }
      // Speichern-Icon im card-header der Box
      const saveIcon = document.createElement('button');
      saveIcon.className = 'icon-btn';
      saveIcon.title = 'speichern';
      saveIcon.setAttribute('aria-label', 'speichern');
      saveIcon.innerHTML = iconSvg('i-save');
      saveIcon.addEventListener('click', (e) => {
        e.stopPropagation(); saveEdit(u.name);
      });
      node.querySelector('.actions').appendChild(saveIcon);
      // Klicks im Formular dürfen den Server nicht wieder zuklappen
      wrap.addEventListener('click', (e) => e.stopPropagation());
      li.appendChild(wrap);
    }
    ul.appendChild(li);
  }

  // Pagination-Container
  const pagContainer = document.getElementById('server-pagination');
  if (pagContainer) {
    renderPagination(pagContainer, total, _serverPage, _serverPerPage, (p) => {
      _serverPage = p;
      loadUpstreams();
    }, (n) => {
      _serverPerPage = n;
      _serverPage = 1;
      loadUpstreams();
    });
  }
  } catch (e) {
    console.error('renderTree Fehler:', e.message, e.stack);
  }
}

// Inline Edit-Formular (ersetzt das frühere Edit-Popup).
// Nur die Felder des jeweiligen Transports werden angezeigt:
// streamable_http -> URL; stdio -> Command/Args/Env.
function buildEditFormHtml(u) {
  const name = u.name;
  const isHttp = u.transport === 'streamable_http';
  const isStdio = u.transport === 'stdio';
  return `
    <form class="server-edit-form" id="server-edit-form" autocomplete="off">
      <div class="form-row">
        <label for="edit-name">Name:</label>
        <input id="edit-name" value="${escAttr(name)}" placeholder="z.B. mein_server">
      </div>
      <div class="form-row">
        <label for="edit-transport">Transport:</label>
        <select id="edit-transport" disabled>
          <option value="streamable_http">streamable_http</option>
          <option value="stdio">stdio</option>
        </select>
      </div>
      ${isHttp ? `
      <div class="form-row">
        <label for="edit-url">URL:</label>
        <input id="edit-url" value="${escAttr(u.url || '')}" placeholder="http://host:port/mcp">
      </div>` : ''}
      ${isStdio ? `
      <div class="form-row">
        <label for="edit-command">Command:</label>
        <input id="edit-command" value="${escAttr(u.command || '')}" placeholder="z.B. /usr/bin/mcp-server oder npx">
      </div>
      <div class="form-row">
        <label for="edit-args">Args (eine pro Zeile):</label>
        <textarea id="edit-args" rows="3" placeholder="--flag&#10;--port=1234">${escAttr((u.args || []).join('\n'))}</textarea>
      </div>
      <div class="form-row">
        <label for="edit-env">Env (KEY=VALUE, eine pro Zeile):</label>
        <textarea id="edit-env" rows="3" placeholder="(env-Werte werden aus Sicherheitsgründen nicht angezeigt)"></textarea>
      </div>` : ''}
      <div class="form-row">
        <label for="edit-prefix">Tool-Prefix:</label>
        <input id="edit-prefix" value="${escAttr(u.tool_prefix || '')}" placeholder="auto: ${escAttr(name)}_">
      </div>
      <div class="form-row">
        <label for="edit-reconnect">Reconnect:</label>
        <select id="edit-reconnect">
          <option value="true">aktiviert</option>
          <option value="false">deaktiviert</option>
        </select>
      </div>
      <div class="form-row">
        <label for="edit-max">Max attempts:</label>
        <input id="edit-max" type="number" value="${u.reconnect_max_attempts ?? 5}">
      </div>
      <div class="form-row">
        <label for="edit-delay">Base delay (s):</label>
        <input id="edit-delay" type="number" step="0.1" value="${u.reconnect_base_delay ?? 2.0}">
      </div>
      <div class="form-row">
        <label for="edit-slow">Slow retry (s):</label>
        <input id="edit-slow" type="number" step="1" value="${u.reconnect_slow_delay ?? 60}" title="Intervall für Retry, wenn schnelle Versuche erschöpft sind">
      </div>
      <div class="form-row">
        <label for="edit-git-repo">Git Repo:</label>
        <input id="edit-git-repo" value="${escAttr(u.git_repo || '')}" placeholder="https://github.com/org/repo">
      </div>
      <div class="form-row">
        <label for="edit-token">Token (Bearer):</label>
        <input id="edit-token" type="password" value="" placeholder="${u.has_token ? '●●●●●●●● (gesetzt)' : 'optional'}">
      </div>
    </form>
  `;
}

// Formularwerte sichern und wiederherstellen (Auto-Refresh alle 10 s)
function _captureEditFormValues() {
  const form = document.getElementById('server-edit-form');
  if (!form || !_expandedServer) return null;
  const ids = ['edit-name', 'edit-url', 'edit-command', 'edit-args', 'edit-env',
               'edit-prefix', 'edit-max', 'edit-delay', 'edit-slow', 'edit-git-repo'];
  const values = { name: _expandedServer };
  for (const id of ids) {
    const el = form.querySelector('#' + id);
    if (el) values[id] = el.value;
  }
  return values;
}

function restoreEditFormValues(wrap, values) {
  for (const id of ['edit-name', 'edit-url', 'edit-command', 'edit-args', 'edit-env',
                    'edit-prefix', 'edit-max', 'edit-delay', 'edit-slow']) {
    const el = wrap.querySelector('#' + id);
    if (el && values[id] !== undefined) el.value = values[id];
  }
}

function toggleServer(name) {
  // Nur ein Server aufgeklappt: neuer Klick klappt den anderen zu
  _expandedServer = (_expandedServer === name) ? null : name;
  loadUpstreams();
}

// Startseite: Gateway-Status-Box (Server, Repository, Version, Assistent,
// Optimizer, Tool-Server, Tools, LLMs)
const GATEWAY_REPO_URL = 'https://github.com/schmidli78-git/mcp-gateway-server';

function renderHomeServerList(ups) {
  const div = document.getElementById('home-server-list');
  if (!div) return;
  // Warten bis Übersetzungen geladen sind (sonst würde t() den Schlüssel
  // zurückgeben und der Nutzer würde 'home.status_not_running' etc. sehen)
  if (!translations || Object.keys(translations).length === 0) return;
  div.innerHTML = '';
  const sorted = [...ups].sort((a, b) => a.name.localeCompare(b.name));
  // Auch ohne Server die gesamte Liste anzeigen (0/0, 0 Tools, etc.)
  let totalTools = 0;
  let connectedCount = 0;
  for (const u of sorted) {
    totalTools += u.tools.length;
    if (u.status === 'connected') connectedCount++;
  }
  const addRow = (label, value, opts = {}) => {
    const row = document.createElement('div');
    row.className = 'home-server-row';
    const lab = document.createElement('span');
    lab.className = 'home-server-label';
    lab.textContent = label + ':';
    row.appendChild(lab);
    if (opts.href) {
      const link = document.createElement('a');
      link.className = 'home-server-link';
      link.href = opts.href;
      if (opts.external) { link.target = '_blank'; link.rel = 'noopener'; }
      link.textContent = value;
      row.appendChild(link);
    } else {
      const val = document.createElement('span');
      val.className = 'home-server-value';
      if (opts.statusClass) val.className += ' ' + opts.statusClass;
      val.textContent = value;
      row.appendChild(val);
    }
    div.appendChild(row);
  };
  // Server: running (grün) wenn mind. ein Upstream verbunden ist
  const anyConnected = sorted.some(u => u.status === 'connected');
  addRow(t('home.server_status'), anyConnected ? t('home.status_running') : t('home.status_not_running'),
    { statusClass: anyConnected ? 'status-running' : 'status-stopped' });
  // Repository (kurzer Text: schmidli78-git/mcp-gateway-server)
  addRow(t('home.repository'), 'schmidli78-git/mcp-gateway-server', { href: GATEWAY_REPO_URL, external: true });
  // Version: installiert (aus /api/me) + aktuell (verlinkt zur Downloadseite im Repo)
  const installed = (currentUser && currentUser.version) || '';
  const actual = (sorted.length > 0 && sorted[0].server_info && sorted[0].server_info.version) || '';
  if (installed || actual) {
    const row = document.createElement('div');
    row.className = 'home-server-row';
    const lab = document.createElement('span');
    lab.className = 'home-server-label';
    lab.textContent = t('home.version') + ':';
    row.appendChild(lab);
    const val = document.createElement('span');
    val.className = 'home-server-value';
    if (installed && actual && installed !== actual) {
      val.textContent = installed + ' ';
      const link = document.createElement('a');
      link.className = 'home-server-link';
      link.href = GATEWAY_REPO_URL + '/releases';
      link.target = '_blank';
      link.rel = 'noopener';
      link.textContent = actual;
      val.appendChild(link);
    } else {
      val.textContent = installed || actual;
    }
    row.appendChild(val);
    div.appendChild(row);
  }
  // Assistant: active (grün) / inactive (rot) — nur anzeigen wenn Agent-Settings geladen sind
  if (_agentValues) {
    const assistantActive = !!(currentUser && _agentValues.support_enabled);
    addRow(t('home.assistant'), assistantActive ? t('home.status_active') : t('home.status_inactive'),
      { statusClass: assistantActive ? 'status-running' : 'status-stopped' });
    // Optimizer: active (grün) / inactive (rot)
    const optimizerActive = !!(currentUser && _agentValues.optimizer_enabled);
    addRow(t('home.optimizer'), optimizerActive ? t('home.status_active') : t('home.status_inactive'),
      { statusClass: optimizerActive ? 'status-running' : 'status-stopped' });
  }
  // Connected Tool-Servers: 5/9 — grün wenn alle verbunden, rot wenn nicht
  const allConnected = connectedCount === sorted.length;
  addRow(t('home.connected_servers'), `${connectedCount}/${sorted.length}`,
    { statusClass: allConnected ? 'status-running' : 'status-stopped' });
  // Available Tools
  addRow(t('home.available_tools'), String(totalTools));
  // LLMs connected
  const llmCount = (_llmProfiles || []).filter(p => p.enabled).length;
  addRow(t('home.llms_connected'), String(llmCount));
}

// Release Notes laden und als Markdown rendern
async function loadReleaseNotes() {
  const div = document.getElementById('home-release-notes');
  if (!div) return;
  try {
    const response = await fetch('/static/RELEASE_NOTES.md');
    if (!response.ok) {
      div.innerHTML = `<p class="small-text">${escHtml(t('home.no_release_notes'))}</p>`;
      return;
    }
    const text = await response.text();
    // Markdown rendern (window.MarkdownRender.render aus markdown.js)
    // render() gibt ein DocumentFragment zurück, nicht in einen Container schreiben
    if (window.MarkdownRender && typeof window.MarkdownRender.render === 'function') {
      const container = document.createElement('div');
      container.className = 'release-notes-content';
      const frag = window.MarkdownRender.render(text);
      container.appendChild(frag);
      div.innerHTML = '';
      div.appendChild(container);
    } else {
      // Fallback: vorformatierter Text
      div.innerHTML = `<pre class="release-notes-content">${escHtml(text)}</pre>`;
    }
  } catch (e) {
    div.innerHTML = `<p class="small-text">${escHtml(t('home.no_release_notes'))}</p>`;
  }
}

// Startseite: "Erste Schritte"-Links + AI-Assistent-Box-Sichtbarkeit
function initHomeSteps() {
  document.querySelectorAll('.home-step-link').forEach(btn => {
    btn.addEventListener('click', () => {
      const goto = btn.dataset.goto;
      if (goto.startsWith('settings:')) {
        const sub = goto.split(':')[1];
        activateTab('settings');
        activateSystemSubpage(sub);
      } else if (goto === 'navprofile') {
        // Nav-Profil-Gruppe aufklappen + erstes Profil öffnen (oder anlegen)
        _expandedNavProfile = _navProfiles[0]?.name || 'x';
        renderNavProfiles();
        if (_navProfiles.length) {
          _activeNavProfile = _navProfiles[0].name;
          activateTab('navprofile:' + _navProfiles[0].name);
        } else {
          showNavProfileModal(null);
        }
      }
    });
  });
  // AI-Assistent-Box: Nav-Eintrag verbergen, wenn Assistent im Side-Modus
  // sichtbar ist (dann ist die Box überflüssig)
  const aiBox = document.getElementById('home-ai-box');
  if (aiBox) {
    const update = () => {
      const sideVisible = chatEnabled() && chatDisplayMode() === 'side';
      aiBox.classList.toggle('hidden', sideVisible);
    };
    update();
    // bei späteren Settings-Änderungen neu prüfen
    const origApply = applyChatVisibility;
    applyChatVisibility = function() { origApply(); update(); };
  }
  updateHomeStepStatus();
}

// Status-Symbole (grüner Haken / rotes X) für die Schritt-Tabellen
// + sequentielle Aktivierung: ein Link ist aktiv, wenn alle vorherigen Punkte erledigt sind
function updateHomeStepStatus() {
  const set = (step, ok) => {
    const cell = document.querySelector(`#page-home tr[data-step="${step}"] .home-step-status`);
    if (!cell) return;
    cell.innerHTML = ok
      ? `<span class="step-ok" title="${escAttr(t('home.step_done'))}">${iconSvg('i-check')}</span>`
      : `<span class="step-missing" title="${escAttr(t('home.step_missing'))}">${iconSvg('i-x')}</span>`;
  };
  // Erste Schritte (Daten können noch nicht geladen sein → Default false)
  const serverOk = (_allUpstreams || []).length > 0;
  set('server', serverOk);
  // Skill Server: ein Upstream, dessen Name 'skill' enthält
  const skillOk = (_allUpstreams || []).some(u => (u.name || '').toLowerCase().includes('skill'));
  set('skill', skillOk);
  const profileOk = (_navProfiles || []).length > 0;
  set('profile', profileOk);
  // AI Assistent
  const supportOk = !!(currentUser && _agentValues && _agentValues.support_enabled);
  set('support', supportOk);
  const optimizerOk = !!(currentUser && _agentValues && _agentValues.optimizer_enabled);
  set('optimizer', optimizerOk);
  const llmOk = (_llmProfiles || []).length > 0;
  set('llm', llmOk);
  // Systemprompt im Profil: mind. ein Profil mit nicht-leerem Systemprompt
  const syspromptOk = (_navProfiles || []).some(p => (p.system_prompt || '').trim().length > 0);
  set('sysprompt', syspromptOk);
  // Sequentielle Aktivierung: Gateway einrichten (server → profile)
  // Erster Eintrag immer klickbar, zweite erst wenn erster erledigt
  setStepEnabled('server', true);
  setStepEnabled('profile', serverOk);
  // Sequentielle Aktivierung: Assistent einrichten (llm → support → optimizer → sysprompt → skill)
  // Erster Eintrag immer klickbar, weitere erst wenn vorherige erledigt
  setStepEnabled('llm', true);
  setStepEnabled('support', llmOk);
  setStepEnabled('optimizer', llmOk && supportOk);
  setStepEnabled('sysprompt', llmOk && supportOk && optimizerOk);
  setStepEnabled('skill', llmOk && supportOk && optimizerOk && syspromptOk);
  // Abschlusszeilen: grüner Haken wenn alle Punkte erledigt, sonst rotes X
  set('gateway-done', serverOk && profileOk);
  set('assistant-done', llmOk && supportOk && optimizerOk && syspromptOk && skillOk);
}

// Link aktivieren/deaktivieren (data-step → Button in der jeweiligen Box)
function setStepEnabled(step, enabled) {
  const row = document.querySelector(`#page-home tr[data-step="${step}"]`);
  if (!row) return;
  const btn = row.querySelector('.home-step-link');
  if (!btn) return;
  btn.disabled = !enabled;
  btn.classList.toggle('step-disabled', !enabled);
}

function showAddModal() {
  const prevFocus = document.activeElement;
  const m = openModal({
    title: 'Neuen Toolserver anlegen',
    bodyHtml: `
      <label for="add-name">Name:</label>
      <input id="add-name" placeholder="z.B. mein_server">
      <label for="add-transport">Transport:</label>
      <select id="add-transport">
        <option value="streamable_http">streamable_http</option>
        <option value="stdio">stdio</option>
      </select>
      <div id="add-http-fields">
        <label for="add-url">URL:</label>
        <input id="add-url" placeholder="http://host:port/mcp">
      </div>
      <div id="add-stdio-fields" class="hidden">
        <label for="add-command">Command:</label>
        <input id="add-command" placeholder="z.B. /usr/bin/mcp-server oder npx">
        <label for="add-args">Args (eine pro Zeile):</label>
        <textarea id="add-args" rows="3" placeholder="--flag&#10;--port=1234"></textarea>
        <label for="add-env">Env (KEY=VALUE, eine pro Zeile):</label>
        <textarea id="add-env" rows="3" placeholder="API_KEY=abc&#10;DEBUG=1"></textarea>
      </div>
      <label for="add-prefix">Tool-Prefix:</label>
      <input id="add-prefix" placeholder="optional (leer = auto aus Name)">
      <label for="add-token">Token (Bearer):</label>
      <input id="add-token" type="password" placeholder="optional">`,
    buttons: [
      { label: 'anlegen & verbinden', primary: true, onClick: () => saveAdd() },
      { label: 'abbrechen', onClick: () => closeAddModal() },
    ],
    onClose: () => { if (prevFocus && prevFocus.focus) prevFocus.focus(); },
  });
  m.overlay.id = 'add-modal';
  document.getElementById('add-transport').addEventListener('change', toggleAddTransport);
}

function closeAddModal() {
  const overlay = document.getElementById('add-modal');
  if (overlay) overlay.remove();
}

function toggleAddTransport() {
  const t = document.getElementById('add-transport').value;
  const stdio = t === 'stdio';
  document.getElementById('add-stdio-fields').classList.toggle('hidden', !stdio);
  document.getElementById('add-http-fields').classList.toggle('hidden', stdio);
}

async function saveAdd() {
  const transport = document.getElementById('add-transport').value;
  const body = {
    name: document.getElementById('add-name').value,
    transport: transport,
    tool_prefix: document.getElementById('add-prefix').value || undefined,
    token: document.getElementById('add-token').value || undefined,
  };
  if (transport === 'stdio') {
    body.command = document.getElementById('add-command').value.trim();
    if (!body.command) { notifyError('Fehler: Command darf nicht leer sein'); return; }
    body.args = document.getElementById('add-args').value.split('\n').map(s => s.trim()).filter(Boolean);
    const env = {};
    for (const line of document.getElementById('add-env').value.split('\n')) {
      const s = line.trim();
      if (!s) continue;
      const idx = s.indexOf('=');
      if (idx <= 0) { notifyError('Fehler: Env-Zeile muss KEY=VALUE sein: ' + s); return; }
      env[s.slice(0, idx).trim()] = s.slice(idx + 1).trim();
    }
    body.env = env;
  } else {
    body.url = document.getElementById('add-url').value || undefined;
  }
  try { await api('/api/upstreams', { method: 'POST', body: JSON.stringify(body) }); closeAddModal(); loadUpstreams(); } catch (e) { notifyError('Fehler: ' + e.message); }
}

// Edit-Formular ist inline im aufgeklappten Server-Bereich (kein Popup).
// showEditModal/closeEditModal entfallen — das Formular wird von
// buildEditFormHtml() erzeugt und über die Buttons im Panel bedient.

async function saveEdit(name) {

  const v = id => document.getElementById(id).value;
  const max = parseInt(v('edit-max'), 10), delay = parseFloat(v('edit-delay'));
  const slow = parseFloat(v('edit-slow'));
  if (Number.isNaN(max) || max < 0 || Number.isNaN(delay) || delay <= 0) {
    notifyError('Fehler: ungültige Reconnect-Werte'); return;
  }
  if (Number.isNaN(slow) || slow < 5 || slow > 3600) {
    notifyError('Fehler: Slow retry muss 5-3600 Sekunden sein'); return;
  }
  const newName = v('edit-name').trim();
  if (!newName) { notifyError('Fehler: Name darf nicht leer sein'); return; }
  if (!/^[A-Za-z0-9_-]{1,64}$/.test(newName)) {
    notifyError('Fehler: Name nur mit Buchstaben, Zahlen, - und _ (max. 64)'); return;
  }
  const body = {
    tool_prefix: v('edit-prefix'),
    reconnect: v('edit-reconnect') === 'true',
    reconnect_max_attempts: parseInt(v('edit-max'), 10),
    reconnect_base_delay: parseFloat(v('edit-delay')),
    reconnect_slow_delay: slow,
  };
  // Namen mitsenden, wenn er sich geändert hat (Backend zieht Referenzen mit)
  if (newName !== name) body.new_name = newName;
  // URL senden, wenn sie sich geändert hat (nur bei streamable_http)
  if (currentEdit.transport === 'streamable_http' && v('edit-url') !== (currentEdit.url || '')) body.url = v('edit-url');
  // stdio-Felder senden, wenn sie sich geändert haben
  if (currentEdit.transport === 'stdio') {
    const cmd = v('edit-command').trim();
    if (!cmd) { notifyError('Fehler: Command darf nicht leer sein'); return; }
    if (cmd !== (currentEdit.command || '')) body.command = cmd;
    const args = v('edit-args').split('\n').map(s => s.trim()).filter(Boolean);
    if (JSON.stringify(args) !== JSON.stringify(currentEdit.args || [])) body.args = args;
    const env = {};
    for (const line of v('edit-env').split('\n')) {
      const s = line.trim();
      if (!s) continue;
      const idx = s.indexOf('=');
      if (idx <= 0) { notifyError('Fehler: Env-Zeile muss KEY=VALUE sein: ' + s); return; }
      env[s.slice(0, idx).trim()] = s.slice(idx + 1).trim();
    }
    if (JSON.stringify(env) !== JSON.stringify(currentEdit.env || {})) body.env = env;
  }
  // Git Repo senden, wenn es sich geändert hat
  if (v('edit-git-repo') !== (currentEdit.git_repo || '')) body.git_repo = v('edit-git-repo');
  // transport wird nicht gesendet (Backend sperrt die Änderung)
  // Token nur senden, wenn es eingegeben wurde oder explizit gelöscht werden soll
  if (v('edit-token')) body.token = v('edit-token');

  try {
    await api(`/api/upstreams/${enc(name)}`, { method: 'PUT', body: JSON.stringify(body) });
    // Bei Umbenennung: aufgeklappten Server mitführen
    if (body.new_name && _expandedServer === name) _expandedServer = body.new_name;
    loadUpstreams();
  } catch (e) { notifyError('Fehler: ' + e.message); }
}

// Hinweis: _expandedServer bleibt nach Umbenennen gültig, da der Name im
// Baum aus den geladenen Upstreams kommt (kein stale State).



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
function showOptimizerDisabled() {
  const overlay = document.createElement('div');
  overlay.className = 'modal-overlay active';
  overlay.setAttribute('role', 'dialog');
  overlay.setAttribute('aria-modal', 'true');
  const dialog = document.createElement('div');
  dialog.className = 'modal';
  const h3 = document.createElement('h3');
  h3.textContent = t('chat.optimizer_disabled_title');
  dialog.appendChild(h3);
  const body = document.createElement('div');
  body.className = 'modal-body';
  const p = document.createElement('p');
  p.textContent = t('chat.optimizer_disabled');
  body.appendChild(p);
  const link = document.createElement('a');
  link.href = '#';
  link.textContent = t('chat.optimizer_settings_link');
  link.addEventListener('click', (e) => {
    e.preventDefault();
    overlay.remove();
    activateTab('settings');
    activateSystemSubpage('system-assistent');
  });
  body.appendChild(link);
  dialog.appendChild(body);
  const btnRow = document.createElement('div');
  btnRow.className = 'modal-buttons';
  const closeBtn = document.createElement('button');
  closeBtn.className = 'btn';
  closeBtn.textContent = t('chat.cancel');
  closeBtn.addEventListener('click', () => overlay.remove());
  btnRow.appendChild(closeBtn);
  dialog.appendChild(btnRow);
  overlay.appendChild(dialog);
  document.body.appendChild(overlay);
}
async function act(fn) { try { await fn(); } catch (e) { notifyError('Fehler: ' + e.message); } loadUpstreams(); }
const toggleUp = n => act(() => api(`/api/upstreams/${enc(n)}/toggle`, { method: 'POST' }));
const delUp = async (n) => {
  const ok = await showConfirm(`Upstream "${n}" wirklich löschen?`);
  if (ok) await act(() => api(`/api/upstreams/${enc(n)}`, { method: 'DELETE' }));
};
const reconnectUp = n => act(() => api(`/api/upstreams/${enc(n)}/reconnect`, { method: 'POST' }));
const setToolState = (s, t, st) => act(() => api(`/api/tools/${enc(s)}/set`, { method: 'POST', body: JSON.stringify({ tool: t, state: st }) }));

// =========================================================================
// Theme-System (Phase 7): Themes ändern ausschließlich Farben.
// data-theme auf <html>, gespeichert in localStorage (gw_theme, try/catch).
// ECharts liest seine Farben aus den CSS-Variablen und wird bei
// Theme-Wechsel neu gezeichnet.
// =========================================================================
const THEME_NAMES = ['auto', 'dark', 'light', 'ocean', 'forest', 'sunset'];

let currentTheme = (() => {
  try {
    const stored = localStorage.getItem('gw_theme');
    if (stored && THEME_NAMES.indexOf(stored) !== -1) return stored;
  } catch (e) { /* ignorieren */ }
  return 'auto';
})();

function applyTheme(themeName) {
  if (THEME_NAMES.indexOf(themeName) === -1) themeName = 'auto';
  currentTheme = themeName;
  document.documentElement.setAttribute('data-theme', themeName);
  try { localStorage.setItem('gw_theme', themeName); } catch (e) {}
  const select = document.getElementById('theme-select');
  if (select) select.value = themeName;
  // ECharts neu zeichnen (Farben aus CSS-Variablen)
  redrawCharts();
}

function redrawCharts() {
  if (!statsData) return;
  const p = statsProfile;
  const dayUpstream = p ? (statsData.profile_by_day_upstream || {})[p] || {} : statsData.by_day_upstream || {};
  const hourUpstream = p ? (statsData.profile_by_hour_upstream || {})[p] || {} : statsData.by_hour_upstream || {};
  drawDayUpstreamChart(dayUpstream);
  drawHourUpstreamChart(hourUpstream);
}

// System-Theme-Erkennung (nur für "auto" relevant; theme-init.js setzt
// bereits data-theme, hier nur Reaktion auf prefers-color-scheme-Wechsel)
function detectSystemTheme() {
  const darkModeQuery = window.matchMedia('(prefers-color-scheme: dark)');
  darkModeQuery.addEventListener('change', () => {
    if (currentTheme === 'auto') {
      document.documentElement.setAttribute('data-theme', 'auto');
      redrawCharts();
    }
  });
}

// Initialisierung
detectSystemTheme();
applyTheme(currentTheme);

// Navigation: Einklapp-Zustand initialisieren (Desktop)
const _storedNav = navStoredCollapsed();
applyNavCollapsed(_storedNav !== null ? _storedNav : navDefaultCollapsed());

// Null-sicherer Listener-Helfer: fehlt ein Element (z.B. nach einem Umbau
// der Einstellungen-Seite), wird es uebersprungen statt einen TypeError zu
// werfen. Ein TypeError hier wuerde das gesamte Skript abbrechen und damit
// loadUpstreams()/loadSettings()/loadMetaTools()/loadPromptsResources().
function on(id, event, handler) {
  const el = document.getElementById(id);
  if (el) el.addEventListener(event, handler);
  return el;
}

on('nav-collapse-btn', 'click', toggleNavCollapsed);

// Drawer (mobil)
on('menu-btn', 'click', () => {
  if (_drawerOpen) closeDrawer(); else openDrawer();
});
on('drawer-backdrop', 'click', closeDrawer);
on('drawer-close-btn', 'click', closeDrawer);

// Sprach- und Theme-Auswahl
on('language-select', 'change', (e) => loadTranslations(e.target.value));
on('theme-select', 'change', (e) => applyTheme(e.target.value));
// Explizite Speichern-Buttons für Anzeige (Sprache/Theme) — die Werte
// werden bereits beim Ändern gespeichert, der Button macht es deutlich.
on('save-anzeige-btn', 'click', saveAnzeige);

// Buttons der Einstellungen (Event-Listener statt inline onclick)
on('save-login-btn', 'click', saveLogin);

on('add-profile-btn', 'click', showAddProfile);
on('rotate-token-btn', 'click', rotateToken);
on('save-keepalive-btn', 'click', saveKeepalive);
on('save-mcp-btn', 'click', saveMcpSettings);
on('save-metrics-btn', 'click', saveMetricsToken);
on('generate-metrics-btn', 'click', generateMetricsToken);
on('stats-table-limit', 'change', (e) => setStatsTableLimit(e.target.value));
on('save-stats-limit-btn', 'click', saveStatsTableLimit);

loadUpstreams(); loadSettings(); loadNavProfiles(); initHomeSteps(); loadReleaseNotes();
// Prompts/Resources-Metadaten laden (für die Nav-Profil-Listen)
loadPromptsResources();
// Auto-Refresh nur wenn Tab sichtbar (Visibility-Check)
setInterval(() => {
  if (!document.hidden) loadUpstreams();
}, 10000);

// Server-Suche (Phase 3)
const serverSearchInput = document.getElementById('server-search');
if (serverSearchInput) {
  serverSearchInput.addEventListener('input', (e) => {
    _serverSearch = e.target.value;
    _serverPage = 1;
    loadUpstreams();
  });
}

// =========================================================================
// Prompts & Resources (Metadaten-Cache für die Nav-Profil-Listen)
// =========================================================================
let _promptsData = { prompts: [], resources: [], templates: [], errors: [], updated_at: null };

// Fallback-Daten (Fakes), damit Prompts/Resources-Listen layoutet werden
// können, wenn der Server keine liefert. Nur aktiv, wenn keine echten
// Daten vorhanden sind.
const _FAKE_PROMPTS = [
  { server: 'tvbox', name: 'Beispiel-Prompt Alpha', description: 'Ein Beispiel-Prompt mit langer Beschreibung, um das Layout zu testen.' },
  { server: 'tvbox', name: 'Beispiel-Prompt Beta', description: 'Kurz.' },
  { server: 'api-gateway', name: 'Dritter Prompt', description: 'Noch einer mit Beschreibung.' },
  { server: 'api-gateway', name: 'Vierter Prompt mit sehr langem Namen fuer Layout', description: 'Beschreibung.' },
];
const _FAKE_RESOURCES = [
  { server: 'tvbox', name: 'Beispiel-Resource', uri: 'demo://user/42/profile', description: 'Eine Beispiel-Resource.' },
  { server: 'tvbox', name: 'Zweite Resource', uri: 'demo://config/settings', description: 'Config-Resource.' },
  { server: 'api-gateway', name: 'Dritte Resource', uri: 'demo://data/list', description: 'Daten-Resource.' },
];

async function loadPromptsResources(force = false) {
  try {
    const data = await api('/api/prompts' + (force ? '?refresh=true' : ''));
    _promptsData = data;
    // Fallback-Daten, wenn der Server keine Prompts/Resources liefert
    if (!_promptsData.prompts || !_promptsData.prompts.length) {
      _promptsData.prompts = _FAKE_PROMPTS;
    }
    if (!_promptsData.resources || !_promptsData.resources.length) {
      _promptsData.resources = _FAKE_RESOURCES;
    }
    // Alte Server-Seite entfernt — nur die Nav-Profil-Listen aktualisieren
    if (_activeNavProfile) renderNavProfileLists();
  } catch (e) {
    console.error('loadPromptsResources fehlgeschlagen:', e.message);
    // Fallback-Daten bei Fehler
    _promptsData.prompts = _FAKE_PROMPTS;
    _promptsData.resources = _FAKE_RESOURCES;
    if (_activeNavProfile) renderNavProfileLists();
  }
}

// =========================================================================
// Log-Seite (Phase 4): Audit-Log mit Filtern und Pagination
// =========================================================================
let _logSearch = '';
let _logLevel = '';
let _logServer = '';
let _logPage = 1;
let _logPerPage = 25;
// Aufgeklappter Log-Eintrag (Schlüssel ts + tool) für Detail-Panel
let _expandedLog = null;

async function loadLogs() {
  try {
    const params = new URLSearchParams();
    params.set('limit', _logPerPage);
    params.set('offset', (_logPage - 1) * _logPerPage);
    if (_logLevel) params.set('level', _logLevel);
    if (_logSearch) params.set('query', _logSearch);
    const resp = await fetch('/api/audit?' + params.toString());
    if (!resp.ok) throw new Error('Audit-API fehlgeschlagen');
    const data = await resp.json();
    // System → Logs zeigt nur System-Logs (kind != 'tool_call'),
    // keine Tool-Aufrufe. Altzeilen ohne 'kind' gelten als tool_call
    // (siehe gateway.py: entry.get("kind", "tool_call")).
    data.entries = (data.entries || []).filter(e => e.kind && e.kind !== 'tool_call');
    data.total = data.entries.length;
    renderLogs(data);
  } catch (e) {
    console.error('loadLogs fehlgeschlagen:', e.message);
  }
}

function renderLogs(data) {
  const tbody = document.getElementById('system-log-tbody');
  if (tbody) {
    tbody.innerHTML = '';
    data.entries.forEach(e => {
      const key = e.ts + ':' + (e.tool || e.error || '');
      const expanded = _expandedLog === key;
      const tr = document.createElement('tr');
      tr.className = 'log-row';
      tr.setAttribute('aria-expanded', expanded ? 'true' : 'false');
      const ts = new Date(e.ts * 1000);
      const timeStr = ts.toLocaleTimeString();
      const level = _entryLevel(e);
      const levelClass = level === 'info' ? 'log-info' : (level === 'warn' ? 'log-warn' : 'log-error');
      const msg = e.tool || e.error || '—';
      tr.innerHTML = `
        <td class="log-time"></td>
        <td><span class="log-level ${levelClass}"></span></td>
        <td class="log-server"></td>
        <td class="log-msg"><span class="log-icon">${iconSvg('i-log')}</span><span class="log-msg-text"></span></td>
      `;
      tr.querySelector('.log-time').textContent = timeStr;
      tr.querySelector('.log-level').textContent = level.toUpperCase();
      tr.querySelector('.log-server').textContent = e.upstream || '—';
      tr.querySelector('.log-msg-text').textContent = msg;
      // Ganze Zeile anklickbar (wie Server-Karten): Klick klappt Details auf
      tr.addEventListener('click', () => {
        _expandedLog = expanded ? null : key;
        renderLogs(data);
      });
      tbody.appendChild(tr);
      if (expanded) {
        // Detail-Zeile über die ganze Breite: fm/args, upstream, profile, error
        const detailTr = document.createElement('tr');
        detailTr.className = 'log-detail-row';
        const detailTd = document.createElement('td');
        detailTd.colSpan = 4;
        let argsStr = '—';
        if (e.args && Object.keys(e.args).length) {
          try { argsStr = JSON.stringify(e.args); } catch { argsStr = String(e.args); }
        }
        detailTd.innerHTML = `
          <div class="log-detail-panel">
            <div class="log-detail-field"><strong>Zeit:</strong> ${escHtml(ts.toLocaleString())}</div>
            <div class="log-detail-field"><strong>Upstream:</strong> ${escHtml(e.upstream || '—')}</div>
            <div class="log-detail-field"><strong>Tool:</strong> ${escHtml(e.tool || '—')}</div>
            <div class="log-detail-field"><strong>Typ:</strong> ${escHtml(e.kind || '—')}</div>
            ${e.profile ? `<div class="log-detail-field"><strong>Profil:</strong> ${escHtml(e.profile)}</div>` : ''}
            <div class="log-detail-field"><strong>Argumente:</strong> ${escHtml(argsStr)}</div>
            ${e.error ? `<div class="log-detail-field log-error-field"><strong>Fehler:</strong> ${escHtml(e.error)}</div>` : ''}
          </div>
        `;
        detailTr.appendChild(detailTd);
        tbody.appendChild(detailTr);
      }
    });
  }
  // Pagination
  const pagContainer = document.getElementById('system-log-pagination');
  if (pagContainer) {
    renderPagination(pagContainer, data.total, _logPage, _logPerPage, (p) => {
      _logPage = p;
      loadLogs();
    }, (n) => {
      _logPerPage = n;
      _logPage = 1;
      loadLogs();
    });
  }
}

function _entryLevel(entry) {
  if (entry.ok) return 'info';
  const err = String(entry.error || '').toLowerCase();
  if (err.includes('timeout') || err.includes('warn')) return 'warn';
  return 'error';
}

// Log-Filter-Listener (System → Logs)
const systemLogSearchInput = document.getElementById('system-log-search');
if (systemLogSearchInput) {
  systemLogSearchInput.addEventListener('input', (e) => {
    _logSearch = e.target.value;
    _logPage = 1;
    loadLogs();
  });
}
const systemLogLevelFilter = document.getElementById('system-log-level-filter');
if (systemLogLevelFilter) {
  systemLogLevelFilter.addEventListener('change', (e) => {
    _logLevel = e.target.value;
    _logPage = 1;
    loadLogs();
  });
}

// Tab-Wiederherstellung am Ende (nach allen Initialisierungen).
// Alte Werte werden gemappt: "users" entfällt, "servers" → "tool-server",
// "system-appearance" → "system-anzeige".
const SYSTEM_SUBPAGES = ['system-assistent', 'system-logs', 'system-llm', 'system-gateway', 'system-tool-server'];
const LEGACY_SYSTEM_SUBPAGES = {
  'system-server': 'system-tool-server',
  'system-security': 'system-gateway',
  'system-sicherheit': 'system-gateway',
  'system-prometheus': 'system-gateway',
  'system-statistiken': 'system-gateway',
  'system-appearance': 'system-gateway',
  'system-anzeige': 'system-gateway',
};

function restoreTab() {
  const saved = localStorage.getItem('activeTab');
  if (!saved) { loadStats(); return; }
  // Nav-Profil-Tab? (navprofile:<name>:<subpage> oder stats:<name>).
  // Die Profile werden von loadNavProfiles() nachgeladen und dann
  // erneut versucht (siehe dort).
  if (saved.startsWith('navprofile:') || saved.startsWith('stats:')) {
    loadStats();
    return;
  }
  if (document.querySelector(`.nav-item[data-page="${saved}"]`)) {
    activateTab(saved);
    // Settings-Subpage wiederherstellen (Haupt-Tab 'system' entfällt;
    // der gespeicherte Wert wird direkt als System-Subtab genutzt)
    if (saved === 'settings') {
      let sub = localStorage.getItem('activeSystemSubpage');
      if (!sub) sub = localStorage.getItem('activeSettingsSubpage');
      if (sub && LEGACY_SYSTEM_SUBPAGES[sub]) sub = LEGACY_SYSTEM_SUBPAGES[sub];
      if (sub && SYSTEM_SUBPAGES.includes(sub)) activateSystemSubpage(sub);
    }
  } else {
    loadStats();
  }
}
try {
  restoreTab();
} catch (e) {
  loadStats();
}

async function loadSettings() {
  try {
    const settings = await api('/api/settings');
    // cfg-webui entfernt (Element existiert nicht im HTML)
    // Metrics-URL: echte IP durch Platzhalter ersetzen
    // (http://<server>:8765/metrics → http://<IP>:<PORT>/metrics)
    const metricsUrl = document.getElementById('metrics-url');
    if (metricsUrl) metricsUrl.textContent = location.origin.replace(/\/\/[^:/]+/, '//<IP>').replace(/:\d+$/, ':<PORT>') + '/metrics';
    const cfgHost = document.getElementById('cfg-host');
    if (cfgHost) cfgHost.textContent = settings.host;
    const cfgPort = document.getElementById('cfg-port');
    if (cfgPort) cfgPort.textContent = settings.port;
    // MCP-Token-Status anzeigen
    const tokenStatus = document.getElementById('mcp-token-status');
    if (tokenStatus) {
      tokenStatus.textContent = settings.has_mcp_token ? '✓ konfiguriert' : '✗ nicht konfiguriert';
      tokenStatus.className = settings.has_mcp_token ? 'status-ok' : 'status-warn';
    }
    // Default-Passwort-Warnung anzeigen (Klasse statt style.display)
    const passwordWarning = document.getElementById('password-warning');
    if (passwordWarning) {
      passwordWarning.classList.toggle('visible', !!settings.default_password_warning);
    }
    // Login-Felder: Passwort-Felder werden nicht befüllt (sicherheitsrelevant)
    // Metrics-Token-Status
    const metricsStatus = document.getElementById('metrics-token-status');
    if (metricsStatus) {
      metricsStatus.textContent = settings.has_metrics_token ? '✓ konfiguriert' : '✗ nicht konfiguriert (nur UI-Login)';
    }
    // Keepalive-Intervall
    const keepaliveInput = document.getElementById('set-keepalive');
    if (keepaliveInput) keepaliveInput.value = settings.keepalive_interval ?? 30;
    // Tabellen-Zeilen-Anzahl
    const limitInput = document.getElementById('stats-table-limit');
    if (limitInput) limitInput.value = statsTableLimit();
    // trust_proxy Checkbox
    const trustProxy = document.getElementById('set-trust-proxy');
    if (trustProxy) trustProxy.checked = !!settings.trust_proxy;
    // Allowlist befüllen
    const nets = settings.mcp_allowed_networks || [];
    const allowlist = document.getElementById('set-allowlist');
    if (allowlist) allowlist.value = nets.join('\n');
  } catch (e) {
    console.error('Failed to load settings:', e);
  }
}

async function saveLogin() {
  const pwEl = document.getElementById('set-ui-password');
  const pwRepeatEl = document.getElementById('set-ui-password-repeat');
  if (!pwEl || !pwRepeatEl) {
    notifyError('Fehler: Passwort-Felder sind nicht verfuegbar');
    return;
  }
  const pw = pwEl.value;
  const pwRepeat = pwRepeatEl.value;

  if (!pw) {
    notifyError('Bitte ein Passwort eingeben');
    return;
  }
  if (pw !== pwRepeat) {
    notifyError('Passwörter stimmen nicht überein');
    return;
  }
  if (pw.length < 8) {
    notifyError('Passwort muss mindestens 8 Zeichen haben');
    return;
  }
  if (!(/[a-z]/.test(pw) && /[A-Z]/.test(pw))) {
    notifyError('Passwort muss Gross- und Kleinschreibung enthalten');
    return;
  }
  if (!/[^A-Za-z0-9]/.test(pw)) {
    notifyError('Passwort muss mindestens ein Sonderzeichen enthalten');
    return;
  }

  try {
    // Passwort über /api/users/admin/password ändern
    // (Bestätigung serverseitig geprüft — mitsenden)
    await api(`/api/users/admin/password`, {
      method: 'PUT',
      body: JSON.stringify({ new_password: pw, confirm_password: pwRepeat })
    });

    pwEl.value = '';
    pwRepeatEl.value = '';
    notify('✓ Passwort geändert');
  } catch (e) {
    notifyError('Fehler: ' + e.message);
  }
}

async function saveMcpSettings() {
  const trustProxyEl = document.getElementById('set-trust-proxy');
  const allowlistEl = document.getElementById('set-allowlist');
  if (!trustProxyEl || !allowlistEl) {
    notifyError('Fehler: MCP-Einstellungen sind nicht verfuegbar');
    return;
  }
  const trustProxy = trustProxyEl.checked;
  const allowlistText = allowlistEl.value;
  const nets = allowlistText.split('\n').map(s => s.trim()).filter(s => s);
  try {
    await api('/api/settings', { method: 'PUT', body: JSON.stringify({
      trust_proxy: trustProxy,
      mcp_allowed_networks: nets,
    }) });
    loadSettings();
    notify('✓ MCP-Einstellungen gespeichert');
  } catch (e) { notifyError('Fehler: ' + e.message); }
}

async function rotateToken() {
  const ok = await showConfirm('MCP-Token wirklich neu generieren? Alle Clients müssen das neue Token eintragen.');
  if (!ok) return;
  try {
    const result = await api('/api/settings', { method: 'PUT', body: JSON.stringify({ regenerate_token: true }) });
    loadSettings();
    // Token einmalig in der Antwort anzeigen (Phase 4.4)
    if (result && result.new_token) {
      showTokenModal('Neues MCP-Token generiert', result.new_token, 'mcp-token-display');
    } else {
      notify('✓ Neues Token generiert');
    }
  } catch (e) { notifyError('Fehler: ' + e.message); }
}

// Einheitliches Token-Anzeige-Modal (aria, Escape, Kopieren) — Baustein
function showTokenModal(title, token, inputId) {
  const prevFocus = document.activeElement;
  const m = openModal({
    title: '✓ ' + title,
    bodyHtml: `
      <p class="token-hint">Kopiere den Token jetzt — er wird nicht erneut angezeigt.</p>
      <div class="token-row">
        <input id="${inputId}" value="${escAttr(token)}" readonly>
        <button class="btn" id="token-copy-btn">Kopieren</button>
      </div>`,
    buttons: [
      { label: 'Schliessen', primary: true, onClick: () => m.close(null) },
    ],
    onClose: () => { if (prevFocus && prevFocus.focus) prevFocus.focus(); },
  });
  document.getElementById('token-copy-btn').addEventListener('click', function () {
    navigator.clipboard.writeText(document.getElementById(inputId).value);
    this.textContent = '✓ Kopiert';
    setTimeout(() => { this.textContent = 'Kopieren'; }, 2000);
  });
}

// -- Profile (Rollen-basierte Tool-Einschränkung) --
let profileData = null;

function showModal(title, formHtml, onSave) {
  const prevFocus = document.activeElement;
  const m = openModal({
    title,
    bodyHtml: formHtml,
    buttons: [
      { label: 'speichern', primary: true, onClick: async () => {
        const ok = await onSave();
        if (ok) closeProfileModal();
      } },
      { label: 'abbrechen', onClick: () => closeProfileModal() },
    ],
    onClose: () => { if (prevFocus && prevFocus.focus) prevFocus.focus(); },
  });
  m.overlay.id = 'profile-modal';
}

function closeProfileModal() {
  const overlay = document.getElementById('profile-modal');
  if (overlay) overlay.remove();
}

async function loadProfiles() {
  try {
    profileData = await api('/api/profiles');
    renderProfiles();
  } catch (e) { console.error('profiles failed:', e); }
}

function renderProfiles() {
  const el = document.getElementById('profiles-list');
  el.innerHTML = '';
  const profiles = profileData.profiles || [];
  if (!profiles.length) {
    el.innerHTML = '<p class="empty-hint">Noch keine Profile. Main-Token hat vollen Zugriff.</p>';
    return;
  }
  for (const p of profiles) {
    const wrapper = document.createElement('div');
    wrapper.className = 'profile-row';
    const node = document.createElement('div');
    node.className = 'profile-row-inner';
    node.innerHTML = `
      <span class="name">${escHtml(p.name)}</span>
      <span class="desc">${escHtml(p.description || '')}</span>
      <span id="ptoken-${escAttr(p.name)}" class="profile-token">
        <code id="ptoken-val-${escAttr(p.name)}"></code>
      </span>
      <span class="actions">
        <button class="icon-btn" id="eye-toggle-${escAttr(p.name)}" title="Token anzeigen/verbergen" aria-label="Token von ${escAttr(p.name)} anzeigen oder verbergen">${iconSvg('i-eye')}</button>
        <button class="icon-btn reconnect" title="neues Token generieren" aria-label="neues Token für ${escAttr(p.name)} generieren">${iconSvg('i-refresh')}</button>
        <button class="icon-btn" title="bearbeiten" aria-label="Profil ${escAttr(p.name)} bearbeiten">${iconSvg('i-edit')}</button>
        <button class="icon-btn del" title="löschen" aria-label="Profil ${escAttr(p.name)} löschen">${iconSvg('i-trash')}</button>
      </span>`;
    // Event-Listener statt inline onclick
    node.querySelector(`#eye-toggle-${CSS.escape(p.name)}`).addEventListener('click', () => toggleProfileToken(p.name));
    node.querySelector(`#eye-toggle-${CSS.escape(p.name)}`).nextElementSibling.addEventListener('click', () => regenerateProfileToken(p.name));
    node.querySelectorAll('.actions .icon-btn')[2].addEventListener('click', () => showEditProfile(p.name));
    node.querySelectorAll('.actions .icon-btn')[3].addEventListener('click', () => deleteProfile(p.name));
    wrapper.appendChild(node);
    el.appendChild(wrapper);
  }
}

async function toggleProfileToken(name) {
  const el = document.getElementById('ptoken-' + name);
  const val = document.getElementById('ptoken-val-' + name);
  const btn = document.getElementById('eye-toggle-' + name);
  const visible = el.classList.contains('visible');
  if (!visible) {
    try {
      const p = (profileData.profiles || []).find(x => x.name === name);
      val.textContent = p ? p.token_masked : '(unbekannt)';
      el.classList.add('visible');
      btn.innerHTML = iconSvg('i-eye-off');
    } catch (e) { notifyError('Fehler: ' + e.message); }
  } else {
    el.classList.remove('visible');
    btn.innerHTML = iconSvg('i-eye');
  }
}

// -- Wizard-Zustand --
let wizard = null;

function wizardStart(profile) {
  wizard = {
    step: 1,
    profile: profile || null,
    name: profile ? profile.name : '',
    description: profile ? (profile.description || '') : '',
    system_prompt: profile ? (profile.system_prompt || '') : '',
    skill_server: profile ? (profile.skill_server || '') : '',
    deny_all: profile ? !!profile.deny_all : false,
    upstreams_disabled: profile ? [...(profile.upstreams_disabled || [])] : [],
    tool_states: profile ? {...(profile.tool_states || {})} : {},
    allow: profile ? [...(profile.allow || [])] : [],
    deny: profile ? [...(profile.deny || [])] : [],
  };
  renderWizard();
}

function wizardRenderStep() {
  const w = wizard;
  if (w.step === 1) {
    // Nur aktive Server (nicht in upstreams_disabled) für Skill-Server-Auswahl
    const allUps = (profileData && profileData.upstreams) || [];
    const activeUps = allUps.filter(u => !w.upstreams_disabled.includes(u));
    let html = `
      <h3>Profil — Schritt 1: Basis</h3>
      <label for="pf-name">Name:</label>
      <input id="pf-name" value="${escAttr(w.name)}" ${w.profile ? 'readonly' : ''} placeholder="z.B. familie">
      <label for="pf-desc">Beschreibung:</label>
      <input id="pf-desc" value="${escAttr(w.description)}" placeholder="z.B. Smart Home nur">
      <label for="pf-system-prompt">Systemprompt (optional):</label>
      <textarea id="pf-system-prompt" rows="4" placeholder="z.B. Du bist der Support-Assistent für Smart Home.">${escHtml(w.system_prompt)}</textarea>
      <label for="pf-skill-server">Skill-Server (optional):</label>
      <select id="pf-skill-server">
        <option value="">— kein Skill-Server —</option>
        ${activeUps.map(u => `<option value="${escAttr(u)}" ${w.skill_server === u ? 'selected' : ''}>${escHtml(u)}</option>`).join('')}
      </select>
      <p class="hint-text">Der Name identifiziert das Profil. Beim Speichern wird ein eigener MCP-Token generiert. Der Skill-Server wird für Skills verwendet (nur aktive Server).</p>`;
    return html;
  }
  if (w.step === 2) {
    const ups = (profileData && profileData.upstreams) || [];
    let html = `<h3>Profil — Schritt 2: Server</h3>`;
    html += `<p class="hint-text">Welche Server sind für dieses Profil verfügbar? Abgeschaltete Server sind im nächsten Schritt nicht mehr sichtbar.</p>`;
    for (const upName of ups) {
      const tools = (profileData.all_tools || []).filter(t => t.upstream === upName);
      const disabled = w.upstreams_disabled.includes(upName);
      html += `<label class="wizard-server-label">
        <input type="checkbox" data-up="${escAttr(upName)}" ${disabled ? '' : 'checked'}>
        <strong>${escHtml(upName)}</strong>
        <span class="count-muted">(${tools.length} Tools)</span>
      </label>`;
      if (disabled) {
        html += `<div class="wizard-server-disabled">→ Server deaktiviert, Tools nicht verfügbar</div>`;
      }
    }
    return html;
  }
  if (w.step === 3) {
    const ups = (profileData && profileData.upstreams) || [];
    const tools = (profileData && profileData.all_tools) || [];
    let html = `<h3>Profil — Schritt 3: Tools</h3>`;
    html += `<p class="hint-text">Nur für aktive Server. Pro Tool: direkt / nur-Suche / deaktiviert. Neue Tools sind standardmäßig deaktiviert.</p>`;
    for (const upName of ups) {
      if (w.upstreams_disabled.includes(upName)) continue;
      const upTools = tools.filter(t => t.upstream === upName);
      html += `<div class="wizard-upstream-block">`;
      html += `<strong>${escHtml(upName)}</strong> <span class="count-muted">(${upTools.length} Tools)</span>`;
      for (const t of upTools) {
        const key = upName + ':' + t.name;
        // Default: globaler Zustand des Tools (Upstreams-Ansicht)
        const state = w.tool_states[key] || t.global_state || 'active';
        const isNew = !w.tool_states.hasOwnProperty(key);
        const badge = state === 'active' ? '🟢 direkt' : state === 'search_only' ? '🟡 nur-Suche' : '⚪ deaktiviert';
        html += `<div class="wizard-tool-row">`;
        html += `<span class="tool-label">${escHtml(t.name)}${isNew ? ' <span class="wizard-tool-new">neu</span>' : ''}</span>`;
        html += `<button class="icon-btn" data-tool-state="${escAttr(key)}" data-state="${state}" title="Zyklus: direkt → nur-Suche → deaktiviert">${badge}</button>`;
        html += `</div>`;
      }
      html += `</div>`;
    }
    // Effektive Zustände zählen (Defaults aus global_state mitzählen)
    let allowed = 0, visible = 0;
    for (const t of tools) {
      if (w.upstreams_disabled.includes(t.upstream)) continue;
      visible++;
      const state = w.tool_states[t.upstream + ':' + t.name] || t.global_state || 'active';
      if (state !== 'disabled') allowed++;
    }
    html += `<p class="hint-text">${allowed} von ${visible} Tools erlaubt</p>`;
    return html;
  }
  if (w.step === 4) {
    let html = `<h3>Profil — Schritt 4: Zusammenfassung</h3>`;
    html += `<p><strong>${escHtml(w.name)}</strong> ${w.description ? '— ' + escHtml(w.description) : ''}</p>`;
    if (w.upstreams_disabled.length) {
      html += `<p>Deaktivierte Server: <code>${w.upstreams_disabled.join(', ')}</code></p>`;
    }
    const states = Object.entries(w.tool_states).filter(([, s]) => s !== 'active');
    if (states.length) {
      html += `<p>Nicht-direkte Tools: ${states.map(([k, s]) => `${escHtml(k)} (${s})`).join(', ')}</p>`;
    }
    html += `<p class="hint-text">Beim Speichern wird ein Token generiert und einmalig angezeigt.</p>`;
    return html;
  }
  return '';
}

function renderWizard() {
  const overlay = document.getElementById('profile-modal');
  if (!overlay) return;
  const w = wizard;
  const pct = (w.step / 4) * 100;
  const dialog = overlay.querySelector('.modal');
  dialog.innerHTML = `
    <div class="wizard-progress">
      <div class="wizard-progress-track">
        <div class="wizard-progress-fill"></div>
      </div>
      <div class="wizard-progress-label">Schritt ${w.step} von 4</div>
    </div>
    ${wizardRenderStep()}
    <div class="modal-buttons">
      ${w.step > 1 ? '<button class="btn" data-wizard-action="back">zurück</button>' : ''}
      ${w.step < 4 ? '<button class="btn btn-primary" data-wizard-action="next">weiter</button>' : '<button class="btn btn-primary" data-wizard-action="save">speichern</button>'}
      <button class="btn" data-wizard-action="cancel">abbrechen</button>
    </div>`;
  // Fortschrittsbalken: Breite über CSS-Variable (kein style-Attribut)
  const fill = dialog.querySelector('.wizard-progress-fill');
  if (fill) fill.style.setProperty('--wizard-progress', pct + '%');
  // Wizard-Buttons: Event-Listener statt inline onclick
  dialog.querySelectorAll('[data-wizard-action]').forEach(btn => {
    btn.addEventListener('click', () => {
      const action = btn.dataset.wizardAction;
      if (action === 'back') wizardBack();
      else if (action === 'next') wizardNext();
      else if (action === 'save') wizardSave();
      else if (action === 'cancel') closeProfileModal();
    });
  });
  // Tool-State-Buttons: Klick zyklisiert
  dialog.querySelectorAll('[data-tool-state]').forEach(btn => {
    btn.addEventListener('click', () => {
      const key = btn.dataset.toolState;
      const cur = btn.dataset.state;
      const next = cur === 'active' ? 'search_only' : cur === 'search_only' ? 'disabled' : 'active';
      wizard.tool_states[key] = next;
      renderWizard();
    });
  });
  // Server-Checkboxen
  dialog.querySelectorAll('[data-up]').forEach(cb => {
    cb.addEventListener('change', () => {
      const name = cb.dataset.up;
      if (cb.checked) {
        wizard.upstreams_disabled = wizard.upstreams_disabled.filter(x => x !== name);
      } else if (!wizard.upstreams_disabled.includes(name)) {
        wizard.upstreams_disabled.push(name);
      }
      renderWizard();
    });
  });
  // Radio-Buttons entfernt — deny_all wird nicht mehr über UI gesetzt
}

function wizardNext() {
  const w = wizard;
  if (w.step === 1) {
    w.name = document.getElementById('pf-name').value.trim();
    w.description = document.getElementById('pf-desc').value.trim();
    if (!w.name) { notifyError('Name erforderlich'); return; }
    if (!w.profile && !/^[A-Za-z0-9_-]{1,64}$/.test(w.name)) { notifyError('Name: nur Buchstaben, Zahlen, - und _'); return; }
  }
  w.step++;
  renderWizard();
}

function wizardBack() {
  wizard.step--;
  renderWizard();
}

async function wizardSave() {
  const w = wizard;
  // Systemprompt und Skill-Server aus Formular lesen (Schritt 1)
  const sysPromptEl = document.getElementById('pf-system-prompt');
  const skillServerEl = document.getElementById('pf-skill-server');
  if (sysPromptEl) w.system_prompt = sysPromptEl.value.trim();
  if (skillServerEl) w.skill_server = skillServerEl.value;
  
  const body = {
    name: w.name,
    description: w.description,
    system_prompt: w.system_prompt,
    skill_server: w.skill_server,
    deny_all: w.deny_all,
    upstreams_disabled: w.upstreams_disabled,
    tool_states: w.tool_states,
    allow: w.allow,
    deny: w.deny,
  };
  try {
    if (w.profile) {
      await api('/api/profiles/' + w.profile.name, { method: 'PUT', body: JSON.stringify(body), headers: { 'Origin': location.origin } });
      notify('✓ Profil aktualisiert');
    } else {
      const res = await api('/api/profiles', { method: 'POST', body: JSON.stringify(body), headers: { 'Origin': location.origin } });
      closeProfileModal();
      showTokenModal('Profil erstellt', res.token, 'profile-token-display');
      loadProfiles();
      return;
    }
    closeProfileModal();
    loadProfiles();
  } catch (e) { notifyError('Fehler: ' + e.message); }
}

function showAddProfile() {
  // Wizard-Container über den gemeinsamen Baustein openModal
  const prevFocus = document.activeElement;
  const m = openModal({
    title: 'Neues Profil',
    bodyHtml: '<div class="modal"></div>',
    onClose: () => { if (prevFocus && prevFocus.focus) prevFocus.focus(); },
  });
  m.overlay.id = 'profile-modal';
  wizardStart(null);
}

function showEditProfile(name) {
  const p = (profileData.profiles || []).find(x => x.name === name);
  if (!p) return;
  const prevFocus = document.activeElement;
  const m = openModal({
    title: `Profil bearbeiten: ${name}`,
    bodyHtml: '<div class="modal"></div>',
    onClose: () => { if (prevFocus && prevFocus.focus) prevFocus.focus(); },
  });
  m.overlay.id = 'profile-modal';
  wizardStart(p);
}

async function regenerateProfileToken(name) {
  const ok = await showConfirm('Neues Token für Profil ' + name + ' generieren? Der alte Token funktioniert dann nicht mehr. Alle Clients müssen das neue Token eintragen.');
  if (!ok) return;
  try {
    const res = await api('/api/profiles/' + name + '/regenerate-token', { method: 'POST', headers: { 'Origin': location.origin } });
    showTokenModal('Neues Token generiert', res.token, 'profile-token-display');
    loadProfiles();
  } catch (e) { notifyError('Fehler: ' + e.message); }
}

async function deleteProfile(name) {
  const ok = await showConfirm('Profil ' + name + ' wirklich löschen? Der Token funktioniert dann nicht mehr.');
  if (!ok) return;
  try {
    await api('/api/profiles/' + name, { method: 'DELETE' });
    loadProfiles();
  } catch (e) { notifyError('Fehler: ' + e.message); }
}

// -- Statistiken (aus Audit-Log) --
// statsData und statsProfile sind bereits am Anfang deklariert (TDZ-Fix)

// Anzahl Zeilen für Tool-Tabellen (konfigurierbar, 1–100, Default 10)
function statsTableLimit() {
  let v;
  try { v = parseInt(localStorage.getItem('statsTableLimit'), 10); } catch (e) {}
  if (Number.isNaN(v) || v < 1 || v > 100) v = 10;
  return v;
}

function setStatsTableLimit(val) {
  const n = parseInt(val, 10);
  if (Number.isNaN(n) || n < 1 || n > 100) { notifyError('Fehler: 1–100 Zeilen'); return; }
  try { localStorage.setItem('statsTableLimit', String(n)); } catch (e) {}
  renderStats();
}

// Speichern-Button für die Statistik-Tabellen-Größe (System → Statistiken)
function saveStatsTableLimit() {
  const el = document.getElementById('stats-table-limit');
  if (!el) { notifyError('Fehler: Feld ist nicht verfügbar'); return; }
  setStatsTableLimit(el.value);
  notify('✓ Anzahl Listeneinträge gespeichert');
}

// Speichern-Button für Anzeige (System → Anzeige): Sprache + Theme.
// Die Werte werden bereits beim Ändern gespeichert (loadTranslations /
// applyTheme); der Button bestätigt den aktuellen Stand.
function saveAnzeige() {
  const lang = document.getElementById('language-select');
  const theme = document.getElementById('theme-select');
  if (lang) loadTranslations(lang.value);
  if (theme) applyTheme(theme.value);
  notify('✓ Anzeige-Einstellungen gespeichert');
}

// Profil-Auswahl aus localStorage wiederherstellen
try {
  const savedProfile = localStorage.getItem('statsProfile');
  if (savedProfile) statsProfile = savedProfile;
} catch (e) {}

function renderProfileSelect() {
  const el = document.getElementById('stats-profile-select');
  if (!el) return;
  el.innerHTML = '';
  const profiles = (statsData && statsData.by_profile) || [];
  const label = document.createElement('span');
  label.className = 'profile-select-label';
  label.textContent = 'Profil:';
  el.appendChild(label);
  const mkBtn = (name, text) => {
    const b = document.createElement('span');
    b.className = 'profile-chip' + (statsProfile === name ? ' active' : '');
    b.textContent = text;
    b.addEventListener('click', () => {
      statsProfile = name;
      try { localStorage.setItem('statsProfile', name || ''); } catch (e) {}
      renderStats();
    });
    return b;
  };
  el.appendChild(mkBtn(null, 'Alle'));
  for (const p of profiles) {
    el.appendChild(mkBtn(p.profile, `${p.profile} (${p.calls})`));
  }
}

async function loadStats() {
  try {
    statsData = await api('/api/stats');
    // Metrics-URL: echte IP durch Platzhalter ersetzen
    const metricsUrl = document.getElementById('metrics-url');
    if (metricsUrl) metricsUrl.textContent = location.origin.replace(/\/\/[^:/]+/, '//<IP>').replace(/:\d+$/, ':<PORT>') + '/metrics';
    // Ausgewähltes Profil prüfen (falls geloescht, zurueck zu 'Alle')
    if (statsProfile !== null && !(statsData.by_profile || []).some(p => p.profile === statsProfile)) {
      statsProfile = null;
    }
    const profileSelect = document.getElementById('stats-profile-select');
    if (profileSelect) renderProfileSelect();
    // Alte Statistik-Seite (Elemente entfernt) nur rendern, wenn vorhanden
    if (document.getElementById('stats-tool-cards')) renderStats();
    // Statistik-Seiten der Nav-Profile rendern
    _renderAllNavProfileStats();
  } catch (e) { console.error('stats failed:', e); }
}

function renderStats() {
  const stats = statsData;
  if (!stats) return;
  // Alte Statistik-Seite entfernt (Elemente existieren nicht mehr)
  if (!document.getElementById('stats-tool-cards')) return;
  // Daten des gewählten Profils (oder alle)
  const p = statsProfile;
  const byTool = p ? (stats.profile_by_tool || {})[p] || [] : stats.by_tool || [];
  const totalCalls = p
    ? ((stats.by_profile || []).find(x => x.profile === p) || {}).calls || 0
    : stats.total_calls;
  const totalErrors = p
    ? ((stats.by_profile || []).find(x => x.profile === p) || {}).errors || 0
    : stats.errors;
  const dayUpstream = p ? (stats.profile_by_day_upstream || {})[p] || {} : stats.by_day_upstream || {};
  const hourUpstream = p ? (stats.profile_by_hour_upstream || {})[p] || {} : stats.by_hour_upstream || {};

  // Tool-Zählung: Total / Active / Search / Disabled
  let totalTools = 0, activeTools = 0, searchTools = 0, disabledTools = 0;
  for (const up of Object.values(stats.tool_states_by_upstream || {})) {
    totalTools += (up.active || 0) + (up.search || 0) + (up.disabled || 0);
    activeTools += up.active || 0;
    searchTools += up.search || 0;
    disabledTools += up.disabled || 0;
  }
  document.getElementById('stats-tool-cards').innerHTML =
    `<div class="stats-cards-inner">` +
    `<div class="stats-cards-group">` +
    `<div class="stat"><strong class="stat-strong-primary">${totalTools}</strong> Tools total</div>` +
    `<div class="stat"><strong class="stat-strong-success">${activeTools}</strong> Active</div>` +
    `<div class="stat"><strong class="stat-strong-warn">${searchTools}</strong> Search</div>` +
    `<div class="stat"><strong class="stat-strong-danger">${disabledTools}</strong> Disabled</div>` +
    `</div>` +
    `<div class="stats-cards-group">` +
    `<div class="stat"><strong>${totalCalls}</strong> Calls</div>` +
    `<div class="stat"><strong>${totalErrors}</strong> Errors</div>` +
    `</div>` +
    `</div>`;
  // Top N Tools (Anzahl konfigurierbar)
  const n = statsTableLimit();
  document.querySelectorAll('#stats-top-n-most, #stats-top-n-errors, #stats-bottom-n').forEach(el => el.textContent = n);
  const topTbody = document.querySelector('#stats-top-tools tbody');
  topTbody.innerHTML = '';
  for (const r of byTool.slice(0, n)) {
    const tr = document.createElement('tr');
    tr.innerHTML = `<td>${escHtml(r.tool)}</td><td>${escHtml(r.upstream)}</td><td>${r.calls}</td>`;
    topTbody.appendChild(tr);
  }
  // Top N Fehler
  const topErrTbody = document.querySelector('#stats-top-errors tbody');
  topErrTbody.innerHTML = '';
  const sortedByErrors = [...byTool].sort((a, b) => b.errors - a.errors);
  for (const r of sortedByErrors.slice(0, n)) {
    const tr = document.createElement('tr');
    tr.innerHTML = `<td>${escHtml(r.tool)}</td><td>${escHtml(r.upstream)}</td><td>${r.errors}</td>`;
    topErrTbody.appendChild(tr);
  }
  // Bottom N Tools
  const bottomTbody = document.querySelector('#stats-bottom-tools tbody');
  bottomTbody.innerHTML = '';
  const sortedByCalls = [...byTool].sort((a, b) => a.calls - b.calls);
  for (const r of sortedByCalls.slice(0, n)) {
    const tr = document.createElement('tr');
    tr.innerHTML = `<td>${escHtml(r.tool)}</td><td>${escHtml(r.upstream)}</td><td>${r.calls}</td>`;
    bottomTbody.appendChild(tr);
  }
  // Letzte Calls (letzte N Einträge)
  const lastUsedTbody = document.querySelector('#stats-last-used tbody');
  lastUsedTbody.innerHTML = '';
  // Verwende die bereits geladenen stats-Daten, sortiert nach last_used (neueste zuerst)
  const recentCalls = stats.by_tool ?
    [...stats.by_tool].sort((a, b) => (b.last_used || 0) - (a.last_used || 0)).slice(0, n) : [];
  for (const r of recentCalls) {
    const tr = document.createElement('tr');
    const last = r.last_used ? new Date(r.last_used * 1000).toLocaleString(localeTag(), {hour: '2-digit', minute: '2-digit', second: '2-digit'}) : '–';
    tr.innerHTML = `<td>${escHtml(r.tool)}</td><td>${escHtml(r.upstream)}</td><td>${escHtml(last)}</td>`;
    lastUsedTbody.appendChild(tr);
  }
  // Nutzung pro Appstream: Search vs. Direkt (Balken)
  const toolStates = stats.tool_states || {};
  const usageByUpstream = {};
  for (const r of byTool) {
    const st = toolStates[`${r.upstream}:${r.tool}`] || 'active';
    const bucket = usageByUpstream[r.upstream] || (usageByUpstream[r.upstream] = { search: 0, direct: 0, disabled: 0 });
    if (st === 'search_only') bucket.search += r.calls;
    else if (st === 'disabled') bucket.disabled += r.calls;
    else bucket.direct += r.calls;
  }
  // Auch Appstreams ohne Aufrufe anzeigen (aus registrierten Tools)
  for (const upName of Object.keys(stats.tool_states_by_upstream || {})) {
    if (!usageByUpstream[upName]) usageByUpstream[upName] = { search: 0, direct: 0, disabled: 0 };
  }
  const barContainer = document.getElementById('stats-appstream-bars');
  barContainer.innerHTML = '';
  const upNames = Object.keys(usageByUpstream).sort();
  if (!upNames.length) {
    barContainer.innerHTML = '<div class="empty-hint">Keine Daten vorhanden.</div>';
  }
  for (const name of upNames) {
    const b = usageByUpstream[name];
    const total = b.search + b.direct + b.disabled;
    const row = document.createElement('div');
    row.className = 'appstream-row';
    const pctSearch = total ? Math.round(b.search / total * 100) : 0;
    const pctDirect = total ? Math.round(b.direct / total * 100) : 0;
    const pctDisabled = total ? Math.round(b.disabled / total * 100) : 0;
    let barHtml = '';
    if (total > 0) {
      if (b.search) barHtml += `<div class="seg seg-search" data-seg="${pctSearch}" title="Search: ${b.search} Aufrufe (${pctSearch}%)"></div>`;
      if (b.direct) barHtml += `<div class="seg seg-direct" data-seg="${pctDirect}" title="Direkt: ${b.direct} Aufrufe (${pctDirect}%)"></div>`;
      if (b.disabled) barHtml += `<div class="seg seg-disabled" data-seg="${pctDisabled}" title="Deaktiviert: ${b.disabled} Aufrufe (${pctDisabled}%)"></div>`;
      const filled = pctSearch + pctDirect + pctDisabled;
      if (filled < 100) barHtml += `<div class="seg seg-empty" data-seg="${100 - filled}" title="Keine Aufrufe"></div>`;
    }
    row.innerHTML =
      `<div class="appstream-name" title="${escHtml(name)}">${escHtml(name)}</div>` +
      `<div class="appstream-bar">${barHtml}</div>` +
      `<div class="appstream-count">${total} Calls &middot; ${pctSearch}% Search / ${pctDirect}% Direkt</div>`;
    // Segmentbreiten über CSS-Variable (kein style-Attribut)
    row.querySelectorAll('.seg[data-seg]').forEach(seg => {
      seg.style.setProperty('--seg-width', seg.dataset.seg + '%');
    });
    barContainer.appendChild(row);
  }
  // Search-Tools (nach Tool-State filtern)
  const searchTbody = document.querySelector('#stats-search-tools tbody');
  searchTbody.innerHTML = '';
  const searchToolRows = byTool.filter(r => {
    const state = toolStates[`${r.upstream}:${r.tool}`] || 'active';
    return state === 'search_only';
  });
  for (const r of searchToolRows.slice(0, n)) {
    const tr = document.createElement('tr');
    tr.innerHTML = `<td>${escHtml(r.tool)}</td><td>${escHtml(r.upstream)}</td><td>${r.calls}</td>`;
    searchTbody.appendChild(tr);
  }
  // Direkt-Tools (nach Tool-State filtern)
  const directTbody = document.querySelector('#stats-direct-tools tbody');
  directTbody.innerHTML = '';
  const directTools = byTool.filter(r => {
    const state = toolStates[`${r.upstream}:${r.tool}`] || 'active';
    return state === 'active';
  });
  for (const r of directTools.slice(0, n)) {
    const tr = document.createElement('tr');
    tr.innerHTML = `<td>${escHtml(r.tool)}</td><td>${escHtml(r.upstream)}</td><td>${r.calls}</td>`;
    directTbody.appendChild(tr);
  }
  drawDayUpstreamChart(dayUpstream);
  drawHourUpstreamChart(hourUpstream);
}

// -- ECharts Diagramme --
// dayUpstreamChart ist bereits am Anfang deklariert (TDZ-Fix)
let hourUpstreamChart = null;

// Chart-Farben aus CSS-Variablen (Theme-aware, Phase 7)
function chartTextColor() {
  const c = getComputedStyle(document.documentElement).getPropertyValue('--text').trim();
  return c || '#e0e0e0';
}
function chartGridColor() {
  const c = getComputedStyle(document.documentElement).getPropertyValue('--border').trim();
  return c || '#444';
}
function chartColors() {
  const cs = getComputedStyle(document.documentElement);
  const pick = (name, fallback) => {
    const v = cs.getPropertyValue(name).trim();
    return v || fallback;
  };
  return [
    pick('--primary', '#007bff'),
    pick('--success', '#28a745'),
    pick('--warn', '#ffc107'),
    pick('--danger', '#dc3545'),
    pick('--focus-ring', '#6f42c1'),
    pick('--button-border', '#fd7e14'),
    pick('--nav-active-bg', '#20c997'),
    pick('--surface-title', '#e83e8d'),
  ];
}

function drawDayUpstreamChart(byDayUpstream) {
  const container = document.getElementById('stats-day-upstream-chart');
  if (!container) return;
  // Chart neu initialisieren, wenn Container unsichtbar war (display:none)
  if (!dayUpstreamChart || container.offsetWidth === 0) {
    dayUpstreamChart = echarts.init(container);
  }
  if (!byDayUpstream || Object.keys(byDayUpstream).length === 0) {
    dayUpstreamChart.clear();
    return;
  }

  const days = Object.keys(byDayUpstream).sort();
  const upstreams = [...new Set(Object.values(byDayUpstream).flatMap(d => Object.keys(d)))];
  const colors = chartColors();

  const series = upstreams.map((up, i) => ({
    name: up,
    type: 'line',
    stack: 'total',
    areaStyle: {},
    emphasis: { focus: 'series' },
    data: days.map(day => byDayUpstream[day][up] || 0),
    itemStyle: { color: colors[i % colors.length] }
  }));

  dayUpstreamChart.setOption({
    tooltip: { trigger: 'axis' },
    legend: { data: upstreams, textStyle: { color: chartTextColor() }, bottom: 0 },
    grid: { bottom: 60 },
    xAxis: { type: 'category', data: days, axisLabel: { color: chartTextColor() } },
    yAxis: { type: 'value', axisLabel: { color: chartTextColor() }, splitLine: { lineStyle: { color: chartGridColor() } } },
    dataZoom: [{ type: 'inside' }],
    series: series
  }, true);
}

function drawHourUpstreamChart(byHourUpstream) {
  const container = document.getElementById('stats-hour-upstream-chart');
  if (!container) return;
  // Chart neu initialisieren, wenn Container unsichtbar war (display:none)
  if (!hourUpstreamChart || container.offsetWidth === 0) {
    hourUpstreamChart = echarts.init(container);
  }
  if (!byHourUpstream || Object.keys(byHourUpstream).length === 0) {
    hourUpstreamChart.clear();
    return;
  }

  const hours = Object.keys(byHourUpstream).sort();
  const upstreams = [...new Set(Object.values(byHourUpstream).flatMap(h => Object.keys(h)))];
  const colors = chartColors();

  const series = upstreams.map((up, i) => ({
    name: up,
    type: 'line',
    stack: 'total',
    areaStyle: {},
    emphasis: { focus: 'series' },
    data: hours.map(hour => byHourUpstream[hour][up] || 0),
    itemStyle: { color: colors[i % colors.length] }
  }));

  hourUpstreamChart.setOption({
    tooltip: { trigger: 'axis' },
    legend: { data: upstreams, textStyle: { color: chartTextColor() }, bottom: 0 },
    grid: { bottom: 60 },
    xAxis: { type: 'category', data: hours, axisLabel: { color: chartTextColor() } },
    yAxis: { type: 'value', axisLabel: { color: chartTextColor() }, splitLine: { lineStyle: { color: chartGridColor() } } },
    dataZoom: [{ type: 'inside' }],
    series: series
  }, true);
}

// Resize-Handler für ECharts (auch Profil-Statistik-Charts)
window.addEventListener('resize', () => {
  if (dayUpstreamChart) dayUpstreamChart.resize();
  if (hourUpstreamChart) hourUpstreamChart.resize();
  Object.values(_navProfileCharts).forEach(c => c.resize());
});



async function saveKeepalive() {
  const keepaliveEl = document.getElementById('set-keepalive');
  if (!keepaliveEl) {
    notifyError('Fehler: Keepalive-Feld ist nicht verfuegbar');
    return;
  }
  const val = parseFloat(keepaliveEl.value);
  if (Number.isNaN(val) || val < 5 || val > 600) { notifyError('Fehler: Intervall muss zwischen 5 und 600 Sekunden liegen'); return; }
  try {
    await api('/api/settings', { method: 'PUT', body: JSON.stringify({ keepalive_interval: val }) });
    loadSettings();
    notify('✓ Keepalive-Intervall gespeichert — wird beim nächsten Verbinden aller Upstreams wirksam');
  } catch (e) { notifyError('Fehler: ' + e.message); }
}

async function saveMetricsToken() {
  const metricsEl = document.getElementById('set-metrics-token');
  if (!metricsEl) {
    notifyError('Fehler: Metrics-Token-Feld ist nicht verfuegbar');
    return;
  }
  const tok = metricsEl.value.trim();
  if (!tok) { notifyError('Bitte Token eingeben (min. 16 Zeichen) oder leer lassen zum Entfernen.'); return; }
  if (tok.length < 16) { notifyError('Token muss mindestens 16 Zeichen haben.'); return; }
  try {
    await api('/api/settings', { method: 'PUT', body: JSON.stringify({ metrics_token: tok }) });
    metricsEl.value = '';
    loadSettings();
    notify('✓ Metrics-Token gespeichert');
  } catch (e) { notifyError('Fehler: ' + e.message); }
}

async function generateMetricsToken() {
  const tok = Array.from(crypto.getRandomValues(new Uint8Array(24))).map(b => b.toString(16).padStart(2, '0')).join('');
  try {
    await api('/api/settings', { method: 'PUT', body: JSON.stringify({ metrics_token: tok }) });
    const metricsEl2 = document.getElementById('set-metrics-token');
    if (metricsEl2) metricsEl2.value = '';
    loadSettings();
    // Token anzeigen — zum Kopieren (Phase 6.1: einheitliches Modal)
    showTokenModal('Metrics-Token generiert', tok, 'metrics-token-display');
  } catch (e) { notifyError('Fehler: ' + e.message); }
}

// =========================================================================
// Agent-Settings (LLM-Profile, primaeres/sekundaeres Modell, Fallback)
// =========================================================================
// var statt let: diese Variablen werden von Funktionen aufgerufen, die
// vor dieser Stelle definiert sind (activateTab, applyChatVisibility,
// chatAllowed, ...). Ein "let" würde einen TDZ-Fehler werfen
// ("can't access lexical declaration before initialization"), wenn
// activateTab('chat') oder applyChatVisibility() vor der let-Zeile
// ausgefuehrt wird. var ist hier absichtlich gewaehlt.
var _llmProfiles = [];
var _agentValues = null;
var _agentSchema = [];
var _skills = [];

async function loadAgentSettings() {
  try {
    const [profRes, setRes, skillsRes] = await Promise.all([
      api('/api/agent/llm-profiles'),
      api('/api/agent/settings'),
      api('/api/skills').catch(() => ({ skills: [] })),
    ]);
    _llmProfiles = profRes.profiles || [];
    _agentValues = setRes.values || {};
    _agentSchema = setRes.schema || [];
    _skills = skillsRes.skills || [];
    renderLlmProfiles();
    renderSkills();
    renderModelSelection();
    renderSystemAssistentForm();
    renderAgentSettingsForm(_agentSchema);
    renderNavProfiles();
    renderNavProfilePages();
    updateHomeStepStatus();
    // Aktive Profil-Seite nach dem Re-Render wieder aktivieren
    // (renderNavProfilePages ersetzt die Seiten und verliert damit
    // den active-Zustand).
    try {
      const saved = localStorage.getItem('activeTab');
      if (saved && (saved.startsWith('navprofile:') || saved.startsWith('stats:'))) {
        const name = saved.split(':')[1];
        if (_navProfiles.some(p => p.name === name)) activateTab(saved);
      }
    } catch (e) { /* ignorieren */ }
    updateHomeHints();
    // Chat-Sichtbarkeit aktualisieren (Flags koennen geaendert worden sein)
    applyChatVisibility();
    // Startseite neu rendern (Assistant/Optimizer-Status jetzt verfügbar)
    if (_allUpstreams && _allUpstreams.length) renderHomeServerList(_allUpstreams);
    // Optimizer-Sichtbarkeit aktualisieren
    applyOptimizerVisibility();
    // Optimizer-Konfiguration laden
    loadOptimizerConfig();
  } catch (e) {
    notifyError('Fehler: ' + e.message);
  }
}

function renderLlmProfiles() {
  const list = document.getElementById('llm-profile-list');
  if (!list) return;
  list.innerHTML = '';
  if (!_llmProfiles.length) {
    list.innerHTML = `<p class="small-text">${escHtml(t('settings_page.no_llm_profiles'))}</p>`;
    return;
  }
  _llmProfiles.forEach(p => {
    const card = document.createElement('div');
    card.className = 'tool-card';
    card.innerHTML = `
      <span class="tool-icon">${iconSvg('i-settings')}</span>
      <span class="tool-name"></span>
      <label class="switch" title="aktivieren/deaktivieren">
        <input type="checkbox" class="llm-enabled-toggle" ${p.enabled ? 'checked' : ''} aria-label="Aktiv">
        <span class="switch-slider"></span>
      </label>
      <button class="icon-btn llm-test-btn" title="${escHtml(t('settings_page.llm_profile_test'))}">
        ${iconSvg('i-refresh')}
      </button>
      <button class="icon-btn llm-delete-btn" title="${escHtml(t('settings_page.llm_profile_delete'))}">
        ${iconSvg('i-trash')}
      </button>
    `;
    card.querySelector('.tool-name').textContent = p.name;
    const toggle = card.querySelector('.llm-enabled-toggle');
    toggle.addEventListener('click', async (e) => {
      e.stopPropagation();
      try {
        await api(`/api/agent/llm-profiles/${p.id}`, { method: 'PUT', body: JSON.stringify({ enabled: toggle.checked }) });
        loadAgentSettings();
      } catch (err) { notifyError('Fehler: ' + err.message); }
    });
    card.querySelector('.llm-test-btn').addEventListener('click', async (e) => {
      e.stopPropagation();
      try {
        const res = await api(`/api/agent/llm-profiles/${p.id}/test`, { method: 'POST' });
        const steps = res.steps || [];
        const ok = steps.every(s => s.ok);
        showToast(ok ? '✓ Verbindung ok' : '✗ ' + steps.map(s => s.name + ': ' + s.detail).join('; '), !ok);
      } catch (err) { notifyError('Fehler: ' + err.message); }
    });
    // Aufklappen: Klick auf die Box klappt das Formular auf/zu
    // (wie Server-Box). Speichern-Icon im Header.
    card.addEventListener('click', () => {
      toggleLlmProfileForm(p, card);
    });
    card.querySelector('.llm-delete-btn').addEventListener('click', async (e) => {
      e.stopPropagation();
      const ok = await showConfirm(`Profil "${p.name}" wirklich löschen?`);
      if (!ok) return;
      try {
        await api(`/api/agent/llm-profiles/${p.id}`, { method: 'DELETE' });
        loadAgentSettings();
      } catch (err) { notifyError('Fehler: ' + err.message); }
    });
    list.appendChild(card);
  });
}

// Skills-Liste (gleiches Listenlayout wie die LLM-Profile):
// Karte pro Skill mit Name, Beschreibung, Modi + Aufklappen für Details.
function renderSkills() {
  const list = document.getElementById('skills-list');
  if (!list) return;
  list.innerHTML = '';
  if (!_skills.length) {
    list.innerHTML = `<p class="small-text">${escHtml(t('settings_page.no_skills'))}</p>`;
    return;
  }
  _skills.forEach(s => {
    const card = document.createElement('div');
    card.className = 'tool-card';
    card.innerHTML = `
      <span class="tool-icon">${iconSvg('i-prompt')}</span>
      <span class="tool-name"></span>
      <span class="count-muted skill-modes"></span>
      <button class="icon-btn skill-delete-btn" title="${escHtml(t('settings_page.skill_delete'))}" aria-label="${escHtml(t('settings_page.skill_delete'))}">
        ${iconSvg('i-trash')}
      </button>
    `;
    card.querySelector('.tool-name').textContent = s.name;
    const modes = card.querySelector('.skill-modes');
    modes.textContent = (s.modes || []).join(', ');
    card.title = s.description || '';
    // Aufklappen: Klick auf die Karte zeigt Details (wie LLM-Profile)
    card.addEventListener('click', () => toggleSkillDetail(s, card));
    card.querySelector('.skill-delete-btn').addEventListener('click', async (e) => {
      e.stopPropagation();
      const ok = await showConfirm(t('settings_page.skill_delete_confirm').replace('{name}', s.name));
      if (!ok) return;
      try {
        await api('/api/skills/' + encodeURIComponent(s.name), { method: 'DELETE' });
        await loadAgentSettings();
        notify('✓ Skill gelöscht');
      } catch (err) { notifyError('Fehler: ' + err.message); }
    });
    list.appendChild(card);
  });
}

// Aufgeklapptes Skill: Detail-Panel inline unter der Karte
let _expandedSkill = null;
function toggleSkillDetail(s, card) {
  const list = document.getElementById('skills-list');
  if (!list) return;
  list.querySelectorAll('.skill-detail-panel').forEach(el => el.remove());
  list.querySelectorAll('.tool-card.expanded').forEach(el => {
    el.classList.remove('expanded');
  });
  if (_expandedSkill === s.name) { _expandedSkill = null; return; }
  _expandedSkill = s.name;
  card.classList.add('expanded');
  const wrap = document.createElement('div');
  wrap.className = 'table-wrap detail-panel skill-detail-panel';
  wrap.innerHTML = `
    <div class="form-row">
      <label>${escHtml(t('settings_page.skill_description'))}:</label>
      <span class="skill-desc-text"></span>
    </div>
    <div class="form-row">
      <label>${escHtml(t('settings_page.skill_version'))}:</label>
      <span class="skill-version-text"></span>
    </div>
    <div class="form-row">
      <label>${escHtml(t('settings_page.skill_files'))}:</label>
      <span class="skill-files-text"></span>
    </div>
    <div class="form-row">
      <label>${escHtml(t('settings_page.skill_body'))}:</label>
      <pre class="skill-body-text"></pre>
    </div>
  `;
  wrap.querySelector('.skill-desc-text').textContent = s.description || '—';
  wrap.querySelector('.skill-version-text').textContent = s.version || '—';
  wrap.querySelector('.skill-files-text').textContent = (s.files || []).join(', ') || '—';
  // Body (SKILL.md-Inhalt) nachladen
  api('/api/skills/' + encodeURIComponent(s.name)).then(d => {
    wrap.querySelector('.skill-body-text').textContent = d.body || '—';
  }).catch(() => {
    wrap.querySelector('.skill-body-text').textContent = '—';
  });
  wrap.addEventListener('click', (e) => e.stopPropagation());
  card.after(wrap);
}

// Aufgeklapptes LLM-Profil: Formular inline unter der Karte
// (wie Server-Box). Edit-Button klappt auf/zu; Speichern-Icon im
// Header der Karte. Nur ein Profil kann aufgeklappt sein.
let _expandedLlm = null;
function toggleLlmProfileForm(p, card) {
  const list = document.getElementById('llm-profile-list');
  if (!list) return;
  // Alle aufgeklappten Formulare entfernen (auch das Speichern-Icon,
  // sonst verdoppelt es sich beim erneuten Aufklappen)
  list.querySelectorAll('.llm-edit-panel').forEach(el => el.remove());
  list.querySelectorAll('.tool-card.expanded').forEach(el => {
    el.classList.remove('expanded');
    el.querySelectorAll('.icon-btn.llm-save-icon').forEach(b => b.remove());
  });
  if (_expandedLlm === p.id) { _expandedLlm = null; return; }
  _expandedLlm = p.id;
  card.classList.add('expanded');
  const wrap = document.createElement('div');
  wrap.className = 'table-wrap detail-panel llm-edit-panel';
  wrap.innerHTML = buildLlmProfileFormHtml(p);
  // Speichern-Icon im Header der Karte (mit Klasse für Cleanup)
  const saveIcon = document.createElement('button');
  saveIcon.className = 'icon-btn llm-save-icon';
  saveIcon.title = t('settings_page.save');
  saveIcon.setAttribute('aria-label', t('settings_page.save'));
  saveIcon.innerHTML = iconSvg('i-save');
  saveIcon.addEventListener('click', (e) => {
    e.stopPropagation();
    saveLlmProfileForm(p, wrap);
  });
  card.appendChild(saveIcon);
  // Klicks im Formular dürfen die Karte nicht zuklappen
  wrap.addEventListener('click', (e) => e.stopPropagation());
  card.after(wrap);
}

// Inline-Edit-Formular für ein LLM-Profil (wie Server-Box).
function buildLlmProfileFormHtml(p) {
  return `
    <form class="llm-edit-form" id="llm-edit-form" autocomplete="off">
      <div class="form-row">
        <label for="llm-edit-name">Name:</label>
        <input id="llm-edit-name" value="${escAttr(p.name)}" placeholder="z.B. mein_llm">
      </div>
      <div class="form-row">
        <label for="llm-edit-base-url">Base-URL:</label>
        <input id="llm-edit-base-url" value="${escAttr(p.base_url)}" placeholder="http://host:port">
      </div>
      <div class="form-row">
        <label for="llm-edit-model">Modell:</label>
        <input id="llm-edit-model" value="${escAttr(p.model)}" placeholder="z.B. gpt-4">
      </div>
      <div class="form-row">
        <label for="llm-edit-api-key">API-Key:</label>
        <input id="llm-edit-api-key" type="password" value="" placeholder="${p.api_key_set ? '●●●●●●●● (gesetzt)' : 'optional'}">
      </div>
      <div class="form-row">
        <label for="llm-edit-timeout">Timeout (s):</label>
        <input id="llm-edit-timeout" type="number" min="10" max="3600" value="${p.request_timeout ?? 600}">
      </div>
      <div class="form-row">
        <label for="llm-edit-temperature">Temperature:</label>
        <input id="llm-edit-temperature" type="number" min="0" max="2" step="0.05" value="${p.temperature ?? 0.7}">
      </div>
      <div class="form-row">
        <label for="llm-edit-top-p">Top-P:</label>
        <input id="llm-edit-top-p" type="number" min="0" max="1" step="0.05" value="${p.top_p ?? 0.8}">
      </div>
      <div class="form-row">
        <label for="llm-edit-top-k">Top-K:</label>
        <input id="llm-edit-top-k" type="number" min="0" max="200" value="${p.top_k ?? 20}">
      </div>
      <div class="form-row">
        <label for="llm-edit-min-p">Min-P:</label>
        <input id="llm-edit-min-p" type="number" min="0" max="1" step="0.05" value="${p.min_p ?? 0.0}">
      </div>
      <div class="form-row">
        <label for="llm-edit-presence-penalty">Presence-Penalty:</label>
        <input id="llm-edit-presence-penalty" type="number" min="-2" max="2" step="0.1" value="${p.presence_penalty ?? 1.5}">
      </div>
      <hr class="card-divider">
      <h4 class="subheading">Support</h4>
      <div class="form-row">
        <label for="llm-edit-support-max-steps">Maximale Schritte:</label>
        <input id="llm-edit-support-max-steps" type="number" min="1" max="30" value="${p.support_max_steps ?? 10}">
      </div>
      <div class="form-row">
        <label for="llm-edit-support-max-tokens">Maximale Tokens:</label>
        <input id="llm-edit-support-max-tokens" type="number" min="256" max="32768" value="${p.support_max_tokens ?? 4096}">
      </div>
      <div class="form-row">
        <label for="llm-edit-support-total-timeout">Gesamtzeitlimit (s):</label>
        <input id="llm-edit-support-total-timeout" type="number" min="10" max="1800" value="${p.support_total_timeout ?? 120}">
      </div>
      <label class="checkbox-label">
        <input type="checkbox" id="llm-edit-support-thinking" ${p.support_thinking ? 'checked' : ''}> Denkmodus
      </label>
      <hr class="card-divider">
      <h4 class="subheading">Optimizer</h4>
      <div class="form-row">
        <label for="llm-edit-optimizer-max-tokens">Maximale Tokens:</label>
        <input id="llm-edit-optimizer-max-tokens" type="number" min="1024" max="131072" value="${p.optimizer_max_tokens ?? 32768}">
      </div>
      <label class="checkbox-label">
        <input type="checkbox" id="llm-edit-optimizer-thinking" ${p.optimizer_thinking ? 'checked' : ''}> Denkmodus
      </label>
    </form>
  `;
}

// Speichern des Inline-Formulars (PUT /api/agent/llm-profiles/{id}).
async function saveLlmProfileForm(p, wrap) {
  const v = (id) => wrap.querySelector('#' + id);
  const payload = {
    name: v('llm-edit-name').value.trim(),
    base_url: v('llm-edit-base-url').value.trim(),
    model: v('llm-edit-model').value.trim(),
    request_timeout: parseInt(v('llm-edit-timeout').value, 10) || 600,
    temperature: parseFloat(v('llm-edit-temperature').value) || 0.7,
    top_p: parseFloat(v('llm-edit-top-p').value) || 0.8,
    top_k: parseInt(v('llm-edit-top-k').value, 10) || 20,
    min_p: parseFloat(v('llm-edit-min-p').value) || 0.0,
    presence_penalty: parseFloat(v('llm-edit-presence-penalty').value) || 1.5,
    support_max_steps: parseInt(v('llm-edit-support-max-steps').value, 10) || 10,
    support_max_tokens: parseInt(v('llm-edit-support-max-tokens').value, 10) || 4096,
    support_total_timeout: parseInt(v('llm-edit-support-total-timeout').value, 10) || 120,
    support_thinking: v('llm-edit-support-thinking').checked,
    optimizer_max_tokens: parseInt(v('llm-edit-optimizer-max-tokens').value, 10) || 32768,
    optimizer_thinking: v('llm-edit-optimizer-thinking').checked,
  };
  const key = v('llm-edit-api-key').value;
  if (key) payload.api_key = key;
  if (!payload.name) { notifyError('Bitte einen Namen eingeben.'); return; }
  if (!payload.model) { notifyError('Bitte ein Modell waehlen.'); return; }
  try {
    await api(`/api/agent/llm-profiles/${p.id}`, { method: 'PUT', body: JSON.stringify(payload) });
    notify('✓ Profil gespeichert');
    loadAgentSettings();
  } catch (e) { notifyError('Fehler: ' + e.message); }
}

// Kurzfassung der Limits eines Profils fuer die Profilliste.
// Strukturiert (Badge-Elemente) statt nur als Text — die Werte werden
// als Labels/Badges gerendert, damit sie in der LLM-Konfiguration
// sichtbar sind (nicht nur als Fließtext). Jeder Badge ist ein
// Button, der das Edit-Formular des Profils öffnet (konfigurierbar).
function llmProfileSummary(p) {
  const wrap = document.createElement('span');
  wrap.className = 'llm-limit-summary';
  const items = [
    { label: t('settings_page.llm_profile_support_max_steps'), value: p.support_max_steps },
    { label: t('settings_page.llm_profile_support_max_tokens'), value: p.support_max_tokens },
    { label: t('settings_page.llm_profile_support_total_timeout'), value: p.support_total_timeout + ' s' },
    { label: t('settings_page.llm_profile_support_thinking'), value: p.support_thinking ? t('settings_page.thinking_on') : t('settings_page.thinking_off') },
  ];
  items.forEach(it => {
    const badge = document.createElement('button');
    badge.type = 'button';
    badge.className = 'llm-limit-badge';
    badge.title = t('settings_page.llm_profile_edit');
    const lbl = document.createElement('span');
    lbl.className = 'llm-limit-label';
    lbl.textContent = it.label;
    const val = document.createElement('span');
    val.className = 'llm-limit-value';
    val.textContent = it.value;
    badge.appendChild(lbl);
    badge.appendChild(val);
    // Klick öffnet das Edit-Formular (Schritt 2 mit allen Limits)
    badge.addEventListener('click', (e) => {
      e.stopPropagation();
      showLlmProfileStep2(p, { base_url: p.base_url, api_key: '' }, null);
    });
    wrap.appendChild(badge);
  });
  return wrap;
}

function renderModelSelection() {
  const container = document.getElementById('model-selection-container');
  if (!container) return;
  container.innerHTML = '';
  
  const fields = [
    { key: 'primary_profile_id', label: t('settings_page.primary_model'), type: 'select', value: _agentValues.primary_profile_id },
    { key: 'secondary_profile_id', label: t('settings_page.secondary_model'), type: 'select', value: _agentValues.secondary_profile_id },
    { key: 'fallback_enabled', label: t('settings_page.fallback'), type: 'checkbox', value: _agentValues.fallback_enabled }
  ];
  
  fields.forEach(f => {
    const table = document.createElement('table');
    table.className = 'form-table';
    
    // Zeile 1: LABEL | FELD
    const row1 = document.createElement('tr');
    const labelCell = document.createElement('td');
    const label = document.createElement('label');
    label.textContent = f.label;
    label.setAttribute('for', 'model-' + f.key);
    labelCell.appendChild(label);
    labelCell.className = 'form-label-cell';
    
    const inputCell = document.createElement('td');
    let input;
    if (f.type === 'select') {
      input = document.createElement('select');
      input.id = 'model-' + f.key;
      const empty = document.createElement('option');
      empty.value = '';
      empty.textContent = '— —';
      input.appendChild(empty);
      _llmProfiles.filter(p => p.enabled).forEach(p => {
        const opt = document.createElement('option');
        opt.value = p.id;
        opt.textContent = `${p.name} (${p.model})`;
        input.appendChild(opt);
      });
      input.value = f.value != null ? String(f.value) : '';
    } else {
      input = document.createElement('input');
      input.type = 'checkbox';
      input.id = 'model-' + f.key;
      input.checked = !!f.value;
      inputCell.className = 'form-input-cell checkbox-cell';
      input.className = 'form-checkbox';
    }
    inputCell.appendChild(input);
    if (!inputCell.className) inputCell.className = 'form-input-cell';
    
    row1.appendChild(labelCell);
    row1.appendChild(inputCell);
    
    // Zeile 2: LEER | HILFETEXT (Hinweis beim Fallback: die Limits des
    // sekundären Modells gelten zusätzlich; im ungünstigsten Fall
    // addieren sich die Zeitlimits.)
    const row2 = document.createElement('tr');
    const emptyCell = document.createElement('td');
    emptyCell.className = 'form-empty-cell';
    
    const hintCell = document.createElement('td');
    hintCell.className = 'form-hint-cell';
    if (f.key === 'fallback_enabled') {
      const hint = document.createElement('p');
      hint.className = 'hint-text';
      hint.textContent = t('settings_page.fallback_hint');
      hintCell.appendChild(hint);
    }
    
    row2.appendChild(emptyCell);
    row2.appendChild(hintCell);
    
    table.appendChild(row1);
    table.appendChild(row2);
    container.appendChild(table);
  });
}

// Rendert die Agent-Settings-Formular-Gruppen. Die Optimierer-Gruppe
// wird als eigene Box INS Assistente-Tab integriert
// (#system-assistent-form, nach der Support-Gruppe). Die
// Support-Gruppe wird über renderSystemAssistentForm() gerendert;
// die privacy-Gruppe entfällt (altes Container-Element existiert nicht mehr).
function renderAgentSettingsForm(schema) {
  const container = document.getElementById('system-assistent-form');
  if (!container) return;
  // Alte Optimizer-Box entfernen (bei erneutem Render)
  const old = document.getElementById('agent-settings-form-optimizer');
  if (old) old.remove();
  schema.forEach(group => {
    if (group.id !== 'optimizer') return;
    const section = document.createElement('div');
    section.className = 'settings-section';
    section.id = 'agent-settings-form-optimizer';
    section.innerHTML = `
      <div class="card-header"><h3></h3></div>
      <div class="card-body"></div>
    `;
    section.querySelector('h3').textContent = group.title;
    const body = section.querySelector('.card-body');
    // Limits werden je Modell eingestellt: Hinweis mit Link zum Reiter LLM.
    const note = document.createElement('p');
    note.className = 'hint-text limits-per-model-note';
    note.textContent = t('settings_page.limits_per_model_hint');
    const link = document.createElement('a');
    link.href = '#';
    link.className = 'limits-per-model-link';
    link.textContent = t('settings_page.limits_per_model_link');
    link.addEventListener('click', (e) => {
      e.preventDefault();
      activateSystemSubpage('system-llm');
    });
    note.appendChild(document.createTextNode(' '));
    note.appendChild(link);
    body.appendChild(note);
    group.fields.forEach(f => {
      const table = document.createElement('table');
      table.className = 'form-table';
      
      const val = _agentValues ? _agentValues[f.key] : f.default;
      let input;
      if (f.type === 'bool') {
        input = document.createElement('input');
        input.type = 'checkbox';
        input.checked = !!val;
        // "Optimierer aktivieren" bleibt disabled, solange der Assistent
        // ausgeschaltet ist (der Optimierer läuft im Chat).
        if (f.key === 'optimizer_enabled' && !(_agentValues && _agentValues.support_enabled)) {
          input.disabled = true;
        }
      } else if (f.type === 'secret') {
        input = document.createElement('input');
        input.type = 'password';
        input.placeholder = _agentValues && _agentValues.api_key_set ? '••••••••' : '';
      } else if (f.type === 'text') {
        input = document.createElement('textarea');
        input.value = val != null ? val : '';
        input.rows = 10;
        input.className = 'form-textarea';
      } else if (f.type === 'str' && f.options) {
        input = document.createElement('select');
        f.options.forEach(opt => {
          const option = document.createElement('option');
          option.value = opt;
          option.textContent = opt === 'content' ? 'Inhaltsbereich' : 'Rechte Spalte';
          if (opt === val) option.selected = true;
          input.appendChild(option);
        });
      } else {
        input = document.createElement('input');
        input.type = f.type === 'int' || f.type === 'float' ? 'number' : 'text';
        if (f.min != null) input.min = f.min;
        if (f.max != null) input.max = f.max;
        if (f.step != null) input.step = f.step;
        input.value = val != null ? val : '';
      }
      input.id = 'agent-field-' + f.key;
      
      // Zeile 1: LABEL | FELD
      const row1 = document.createElement('tr');
      const labelCell = document.createElement('td');
      const label = document.createElement('label');
      label.textContent = f.label;
      label.setAttribute('for', input.id);
      labelCell.appendChild(label);
      labelCell.className = 'form-label-cell';
      
      const inputCell = document.createElement('td');
      inputCell.appendChild(input);
      inputCell.className = 'form-input-cell';
      
      // Input-Felder sollen gleiche Breite haben
      input.className = 'form-input';
      
      // Checkboxen am linken Rand ihrer Spalte
      if (f.type === 'bool') {
        inputCell.className = 'form-input-cell checkbox-cell';
        input.className = 'form-checkbox';
      }
      
      row1.appendChild(labelCell);
      row1.appendChild(inputCell);
      
      // Zeile 2: LEER | HILFETEXT
      const row2 = document.createElement('tr');
      const emptyCell = document.createElement('td');
      emptyCell.className = 'form-empty-cell';
      
      const hintCell = document.createElement('td');
      hintCell.className = 'form-hint-cell';
      if (f.hint) {
        const hint = document.createElement('p');
        hint.className = 'hint-text';
        hint.textContent = f.hint;
        hintCell.appendChild(hint);
      }
      // Hinweis, warum der Optimierer-Schalter disabled ist
      if (f.key === 'optimizer_enabled' && !(_agentValues && _agentValues.support_enabled)) {
        const hint = document.createElement('p');
        hint.className = 'hint-text';
        hint.textContent = t('settings_page.optimizer_disabled_hint');
        hintCell.appendChild(hint);
      }
      
      row2.appendChild(emptyCell);
      row2.appendChild(hintCell);
      
      table.appendChild(row1);
      table.appendChild(row2);
      body.appendChild(table);
    });
    // Modell-Auswahl für den Optimizer (pro Box im Assistente-Tab)
    const modelTable = document.createElement('table');
    modelTable.className = 'form-table';
    const mRow1 = document.createElement('tr');
    const mLabelCell = document.createElement('td');
    const mLabel = document.createElement('label');
    mLabel.textContent = t('settings_page.optimizer_model');
    mLabel.setAttribute('for', 'model-optimizer_profile_id');
    mLabelCell.appendChild(mLabel);
    mLabelCell.className = 'form-label-cell';
    const mInputCell = document.createElement('td');
    const mSelect = document.createElement('select');
    mSelect.id = 'model-optimizer_profile_id';
    const mEmpty = document.createElement('option');
    mEmpty.value = '';
    mEmpty.textContent = '— —';
    mSelect.appendChild(mEmpty);
    _llmProfiles.filter(p => p.enabled).forEach(p => {
      const opt = document.createElement('option');
      opt.value = p.id;
      opt.textContent = `${p.name} (${p.model})`;
      mSelect.appendChild(opt);
    });
    mSelect.value = _agentValues && _agentValues.optimizer_profile_id != null ? String(_agentValues.optimizer_profile_id) : '';
    mInputCell.appendChild(mSelect);
    mInputCell.className = 'form-input-cell';
    mRow1.appendChild(mLabelCell);
    mRow1.appendChild(mInputCell);
    const mRow2 = document.createElement('tr');
    const mEmptyCell = document.createElement('td');
    mEmptyCell.className = 'form-empty-cell';
    const mHintCell = document.createElement('td');
    mHintCell.className = 'form-hint-cell';
    const mHint = document.createElement('p');
    mHint.className = 'hint-text';
    mHint.textContent = t('settings_page.optimizer_model_hint');
    mHintCell.appendChild(mHint);
    mRow2.appendChild(mEmptyCell);
    mRow2.appendChild(mHintCell);
    modelTable.appendChild(mRow1);
    modelTable.appendChild(mRow2);
    body.appendChild(modelTable);
    container.appendChild(section);
  });
}

async function saveAgentSettings() {
  const payload = {};
  document.querySelectorAll('[id^="agent-field-"]').forEach(input => {
    const key = input.id.replace('agent-field-', '');
    if (input.type === 'checkbox') payload[key] = input.checked;
    else if (input.type === 'password') {
      if (input.value) payload[key] = input.value;
    } else if (input.value !== '') payload[key] = input.value;
  });
  const primary = document.getElementById('model-primary_profile_id');
  const secondary = document.getElementById('model-secondary_profile_id');
  const fallback = document.getElementById('model-fallback_enabled');
  const support = document.getElementById('model-support_profile_id');
  const optimizer = document.getElementById('model-optimizer_profile_id');
  payload.primary_profile_id = primary && primary.value ? parseInt(primary.value, 10) : null;
  payload.secondary_profile_id = secondary && secondary.value ? parseInt(secondary.value, 10) : null;
  payload.fallback_enabled = !!(fallback && fallback.checked);
  payload.support_profile_id = support && support.value ? parseInt(support.value, 10) : null;
  payload.optimizer_profile_id = optimizer && optimizer.value ? parseInt(optimizer.value, 10) : null;
  try {
    await api('/api/agent/settings', { method: 'PUT', body: JSON.stringify(payload) });
    notify('✓ Agent-Einstellungen gespeichert');
    loadAgentSettings();
  } catch (e) { notifyError('Fehler: ' + e.message); }
}

// 2-Schritt-Prozess fuer LLM-Profile:
// Schritt 1: URL + optional Key -> Server-Test -> Modelle auflisten
// Schritt 2: Name, Modell (aus Server-Ergebnis vorbefüllt), Timeout
function showLlmProfileModal(profile) {
  const isNew = !profile;
  // Schritt-1-Zustand (bei Bearbeiten vorbefüllt)
  let step1 = {
    base_url: profile ? profile.base_url : '',
    api_key: '',
  };
  let probeResult = null; // {ok, models, detail}

  // Schritt 1: Server-Verbindung
  const m1 = openModal({
    title: t('settings_page.llm_profile_step1_title'),
    bodyHtml: `
      <label for="llm-p-url">${escHtml(t('settings_page.llm_profile_base_url'))}:</label>
      <input id="llm-p-url" type="text" value="${escHtml(step1.base_url)}" placeholder="http://host:8080">
      <label for="llm-p-key">${escHtml(t('settings_page.llm_profile_api_key'))} (optional):</label>
      <input id="llm-p-key" type="password" placeholder="${profile && profile.api_key_set ? '•••••••• (leer = unveraendert)' : ''}">
      <div id="llm-probe-result" class="hint-text"></div>
    `,
    buttons: [
      { label: t('settings_page.llm_profile_probe'), primary: true, onClick: async () => {
        const url = m1.dialog.querySelector('#llm-p-url').value.trim();
        const key = m1.dialog.querySelector('#llm-p-key').value;
        const resultEl = m1.dialog.querySelector('#llm-probe-result');
        if (!url) { resultEl.textContent = t('settings_page.llm_profile_probe_fail'); return; }
        resultEl.textContent = '…';
        try {
          const res = await api('/api/agent/llm-probe', {
            method: 'POST', body: JSON.stringify({ base_url: url, api_key: key }),
          });
          probeResult = res;
          step1.base_url = url;
          step1.api_key = key;
          if (res.ok) {
            resultEl.textContent = t('settings_page.llm_profile_probe_ok') + ' — ' + res.detail;
          } else {
            resultEl.textContent = t('settings_page.llm_profile_probe_fail') + ' — ' + res.detail;
          }
        } catch (e) {
          resultEl.textContent = t('settings_page.llm_profile_probe_fail') + ' — ' + e.message;
        }
      }},
      { label: t('settings_page.llm_profile_next'), primary: true, onClick: () => {
        const url = m1.dialog.querySelector('#llm-p-url').value.trim();
        if (!url) { notifyError('Bitte eine Adresse eingeben.'); return; }
        step1.base_url = url;
        step1.api_key = m1.dialog.querySelector('#llm-p-key').value;
        m1.close(true);
        showLlmProfileStep2(profile, step1, probeResult);
      }},
      { label: t('settings_page.llm_profile_cancel'), onClick: () => m1.close(false) },
    ],
  });
}

// Schritt 2: Name, Modell (vorbefüllt aus Server-Ergebnis), Timeout,
// Verbindung + Antwortverhalten (pro Server, vorbefüllt aus Server-Defaults)
function showLlmProfileStep2(profile, step1, probeResult) {
  const models = (probeResult && probeResult.models) || [];
  const defaults = (probeResult && probeResult.defaults) || {};
  const currentModel = profile ? profile.model : (models[0] || '');
  // Defaults: Profil-Werte > Server-Defaults > Schema-Defaults
  const def = (key, fallback) => {
    if (profile && profile[key] != null) return profile[key];
    if (defaults[key] != null) return defaults[key];
    return fallback;
  };
  const m2 = openModal({
    title: t('settings_page.llm_profile_step2_title'),
    bodyHtml: `
      <label for="llm-p-name">${escHtml(t('settings_page.llm_profile_name'))}:</label>
      <input id="llm-p-name" type="text" value="${profile ? escHtml(profile.name) : ''}">
      <label for="llm-p-model">${escHtml(t('settings_page.llm_profile_model'))}:</label>
      ${models.length ? `
        <select id="llm-p-model">
          ${models.map(m => `<option value="${escHtml(m)}" ${m === currentModel ? 'selected' : ''}>${escHtml(m)}</option>`).join('')}
        </select>
      ` : `
        <input id="llm-p-model" type="text" value="${escHtml(currentModel)}" placeholder="${escHtml(t('settings_page.llm_profile_models'))}">
      `}
      <label for="llm-p-timeout">${escHtml(t('settings_page.llm_profile_timeout'))}:</label>
      <input id="llm-p-timeout" type="number" min="10" max="3600" value="${profile ? profile.request_timeout : 600}">
      <hr class="card-divider">
      <h4 class="subheading">${escHtml(t('settings_page.llm_profile_generation'))}</h4>
      <label for="llm-p-temperature">${escHtml(t('settings_page.llm_profile_temperature'))}:</label>
      <input id="llm-p-temperature" type="number" min="0" max="2" step="0.05" value="${def('temperature', 0.7)}">
      <label for="llm-p-top-p">${escHtml(t('settings_page.llm_profile_top_p'))}:</label>
      <input id="llm-p-top-p" type="number" min="0" max="1" step="0.05" value="${def('top_p', 0.8)}">
      <label for="llm-p-top-k">${escHtml(t('settings_page.llm_profile_top_k'))}:</label>
      <input id="llm-p-top-k" type="number" min="0" max="200" value="${def('top_k', 20)}">
      <label for="llm-p-min-p">${escHtml(t('settings_page.llm_profile_min_p'))}:</label>
      <input id="llm-p-min-p" type="number" min="0" max="1" step="0.05" value="${def('min_p', 0.0)}">
      <label for="llm-p-presence-penalty">${escHtml(t('settings_page.llm_profile_presence_penalty'))}:</label>
      <input id="llm-p-presence-penalty" type="number" min="-2" max="2" step="0.1" value="${def('presence_penalty', 1.5)}">
      <hr class="card-divider">
      <h4 class="subheading">${escHtml(t('settings_page.llm_profile_section_support'))}</h4>
      <label for="llm-p-support-max-steps">${escHtml(t('settings_page.llm_profile_support_max_steps'))}:</label>
      <input id="llm-p-support-max-steps" type="number" min="1" max="30" value="${def('support_max_steps', 10)}">
      <p class="hint-text">${escHtml(t('settings_page.llm_profile_support_max_steps_hint'))}</p>
      <label for="llm-p-support-max-tokens">${escHtml(t('settings_page.llm_profile_support_max_tokens'))}:</label>
      <input id="llm-p-support-max-tokens" type="number" min="256" max="32768" value="${def('support_max_tokens', 4096)}">
      <p class="hint-text">${escHtml(t('settings_page.llm_profile_support_max_tokens_hint'))}</p>
      <label for="llm-p-support-total-timeout">${escHtml(t('settings_page.llm_profile_support_total_timeout'))}:</label>
      <input id="llm-p-support-total-timeout" type="number" min="10" max="1800" value="${def('support_total_timeout', 120)}">
      <p class="hint-text">${escHtml(t('settings_page.llm_profile_support_total_timeout_hint'))}</p>
      <label for="llm-p-support-thinking">${escHtml(t('settings_page.llm_profile_support_thinking'))}:</label>
      <input id="llm-p-support-thinking" type="checkbox" ${def('support_thinking', false) ? 'checked' : ''}>
      <p class="hint-text">${escHtml(t('settings_page.llm_profile_support_thinking_hint'))}</p>
      <hr class="card-divider">
      <h4 class="subheading">${escHtml(t('settings_page.llm_profile_section_optimizer'))}</h4>
      <label for="llm-p-optimizer-max-tokens">${escHtml(t('settings_page.llm_profile_optimizer_max_tokens'))}:</label>
      <input id="llm-p-optimizer-max-tokens" type="number" min="1024" max="131072" value="${def('optimizer_max_tokens', 32768)}">
      <p class="hint-text">${escHtml(t('settings_page.llm_profile_optimizer_max_tokens_hint'))}</p>
      <label for="llm-p-optimizer-thinking">${escHtml(t('settings_page.llm_profile_optimizer_thinking'))}:</label>
      <input id="llm-p-optimizer-thinking" type="checkbox" ${def('optimizer_thinking', true) ? 'checked' : ''}>
      <p class="hint-text">${escHtml(t('settings_page.llm_profile_optimizer_thinking_hint'))}</p>
    `,
    buttons: [
      { label: t('settings_page.llm_profile_save'), primary: true, onClick: async () => {
        const payload = {
          name: m2.dialog.querySelector('#llm-p-name').value.trim(),
          base_url: step1.base_url,
          model: m2.dialog.querySelector('#llm-p-model').value.trim(),
          request_timeout: parseInt(m2.dialog.querySelector('#llm-p-timeout').value, 10) || 600,
          temperature: parseFloat(m2.dialog.querySelector('#llm-p-temperature').value) || 0.7,
          top_p: parseFloat(m2.dialog.querySelector('#llm-p-top-p').value) || 0.8,
          top_k: parseInt(m2.dialog.querySelector('#llm-p-top-k').value, 10) || 20,
          min_p: parseFloat(m2.dialog.querySelector('#llm-p-min-p').value) || 0.0,
          presence_penalty: parseFloat(m2.dialog.querySelector('#llm-p-presence-penalty').value) || 1.5,
          support_max_steps: parseInt(m2.dialog.querySelector('#llm-p-support-max-steps').value, 10) || 10,
          support_max_tokens: parseInt(m2.dialog.querySelector('#llm-p-support-max-tokens').value, 10) || 4096,
          support_total_timeout: parseInt(m2.dialog.querySelector('#llm-p-support-total-timeout').value, 10) || 120,
          support_thinking: m2.dialog.querySelector('#llm-p-support-thinking').checked,
          optimizer_max_tokens: parseInt(m2.dialog.querySelector('#llm-p-optimizer-max-tokens').value, 10) || 32768,
          optimizer_thinking: m2.dialog.querySelector('#llm-p-optimizer-thinking').checked,
        };
        if (step1.api_key) payload.api_key = step1.api_key;
        if (!payload.name) { notifyError('Bitte einen Namen eingeben.'); return; }
        if (!payload.model) { notifyError('Bitte ein Modell waehlen.'); return; }
        try {
          if (profile) {
            await api(`/api/agent/llm-profiles/${profile.id}`, { method: 'PUT', body: JSON.stringify(payload) });
          } else {
            await api('/api/agent/llm-profiles', { method: 'POST', body: JSON.stringify(payload) });
          }
          m2.close(true);
          loadAgentSettings();
          notify('✓ Profil gespeichert');
        } catch (e) { notifyError('Fehler: ' + e.message); }
      }},
      { label: t('settings_page.llm_profile_back'), onClick: () => {
        m2.close(false);
        showLlmProfileModal(profile);
      }},
      { label: t('settings_page.llm_profile_cancel'), onClick: () => m2.close(false) },
    ],
  });
}

// Agent-Buttons verdrahten (null-sicher)
const _saveAgentBtn = document.getElementById('save-agent-settings-btn');
if (_saveAgentBtn) _saveAgentBtn.addEventListener('click', saveAgentSettings);
const _addLlmBtn = document.getElementById('add-llm-profile-btn');
if (_addLlmBtn) _addLlmBtn.addEventListener('click', () => showLlmProfileModal(null));
// System → Tool-Server: Neuen Toolserver anlegen (Modal)
const _addUpBtn = document.getElementById('add-upstream-btn');
if (_addUpBtn) _addUpBtn.addEventListener('click', () => showAddModal());

// =========================================================================
// Chat-Client: ein Flag + Anzeigemodus in den Agent-Einstellungen:
//   support_enabled     -> Assistent (Chat) aktivieren
//   chat_display_mode   -> "content" (eigene Seite) oder "side" (rechte Spalte)
// Nur fuer Admins und nur wenn der Assistent aktiv ist.
// Auf Mobilgeräten wird immer "content" verwendet.
// =========================================================================
// var statt let: werden von Funktionen aufgerufen, die vor dieser Stelle
// definiert sind (activateTab -> renderChatHistory, sendChatMessage).
// Ein "let" wuerde einen TDZ-Fehler werfen.
var _chatMessages = []; // {role: 'user'|'assistant'|'error', text: str}
var _chatBusy = false;

// Chat-Konfiguration: Profil, Skill, Tool, Analyse-Art
let _chatConfig = {
  profile: '',        // Profil-Name (leer = kein Profil)
  skill: '',          // Skill-Name (leer = alle Skills)
  tool: '',           // Tool-Name (leer = alle Tools)
  analysisType: '',   // Analyse-Art (leer = keine Analyse)
};

function chatAllowed() {
  return !!(currentUser && _agentValues && _agentValues.support_enabled);
}

function chatEnabled() {
  return !!(currentUser && _agentValues && _agentValues.support_enabled);
}

function chatDisplayMode() {
  // Auf Mobilgeräten immer "content"
  if (window.innerWidth < 768) return 'content';
  return (_agentValues && _agentValues.chat_display_mode) || 'content';
}

// Konfig-Menü öffnen
function buildAnalysisChatMessage(res) {
  const findings = res.findings || [];
  const errors = res.errors || [];
  const parts = [];
  
  if (findings.length) {
    parts.push('### Analyse-Ergebnis (' + findings.length + ' Findings)');
    findings.forEach(f => {
      parts.push('**[' + (f.prioritaet || '?') + '] ' + (f.target || '') + '**');
      parts.push('- Problem: ' + (f.problem || ''));
      if (f.proposed) parts.push('- Vorschlag: ' + f.proposed);
      if (f.rationale) parts.push('- Begruendung: ' + f.rationale);
      parts.push('');
    });
  } else {
    parts.push('### Analyse abgeschlossen — keine Findings.');
  }
  
  if (errors.length) {
    parts.push('### Fehler (' + errors.length + ')');
    errors.forEach(e => {
      parts.push('- **Block ' + (e.block || '?') + '**: ' + (e.error || ''));
    });
    parts.push('');
  }
  
  parts.push('---');
  parts.push('**Gespeichert:** ' + (res.saved || 0) + ' · **Abgelehnt:** ' + (res.rejected || 0) + ' · **Gekuerzt:** ' + (res.truncated || 0));
  
  return parts.join('\n');
}

// Analyse-Ergebnis als Liste anzeigen (nur textContent, nie innerHTML fuer Texte)
function renderAnalysisResults(res) {
  const findings = res.findings || [];
  const overlay = document.createElement('div');
  overlay.className = 'modal-overlay active';
  overlay.setAttribute('role', 'dialog');
  overlay.setAttribute('aria-modal', 'true');

  const dialog = document.createElement('div');
  dialog.className = 'modal';
  const h3 = document.createElement('h3');
  h3.textContent = t('chat.analysis_results');
  dialog.appendChild(h3);

  const body = document.createElement('div');
  body.className = 'modal-body';

  if (!findings.length) {
    const p = document.createElement('p');
    p.className = 'small-text';
    p.textContent = t('chat.analysis_no_findings');
    body.appendChild(p);
  } else {
    const list = document.createElement('div');
    list.className = 'analysis-findings';
    findings.forEach(f => {
      const card = document.createElement('div');
      card.className = 'tool-card';
      const prio = document.createElement('span');
      prio.className = 'badge-transport';
      prio.textContent = f.prioritaet;
      const target = document.createElement('span');
      target.className = 'tool-name';
      target.textContent = f.target;
      const problem = document.createElement('span');
      problem.className = 'small-text';
      problem.textContent = f.problem;
      const proposed = document.createElement('span');
      proposed.className = 'small-text';
      proposed.textContent = t('chat.proposed') + ': ' + f.proposed;
      const rationale = document.createElement('span');
      rationale.className = 'small-text';
      rationale.textContent = t('chat.rationale') + ': ' + f.rationale;
      card.append(prio, target, problem, proposed, rationale);
      list.appendChild(card);
    });
    body.appendChild(list);
  }

  // Fehler einzelner Bloecke anzeigen (nur textContent)
  const errors = res.errors || [];
  if (errors.length) {
    const errBox = document.createElement('div');
    const errTitle = document.createElement('p');
    errTitle.className = 'small-text';
    errTitle.textContent = t('chat.analysis_errors');
    errBox.appendChild(errTitle);
    errors.forEach(e => {
      const p = document.createElement('p');
      p.className = 'small-text';
      p.textContent = `Block ${e.block}: ${e.error}`;
      errBox.appendChild(p);
    });
    body.appendChild(errBox);
  }

  // Statistik + Link zur Vorschlagsansicht
  const stats = document.createElement('p');
  stats.className = 'small-text';
  stats.textContent = `${t('chat.saved')}: ${res.saved || 0} · ${t('chat.rejected')}: ${res.rejected || 0} · ${t('chat.truncated')}: ${res.truncated || 0}`;
  body.appendChild(stats);

  const link = document.createElement('a');
  link.href = '#';
  link.textContent = t('chat.view_proposals');
  link.addEventListener('click', (e) => {
    e.preventDefault();
    overlay.remove();
    activateTab('settings');
    activateSystemSubpage('system-assistent');
  });
  body.appendChild(link);

  dialog.appendChild(body);
  const btnRow = document.createElement('div');
  btnRow.className = 'modal-buttons';
  const closeBtn = document.createElement('button');
  closeBtn.className = 'btn';
  closeBtn.textContent = t('chat.cancel');
  closeBtn.addEventListener('click', () => overlay.remove());
  btnRow.appendChild(closeBtn);
  dialog.appendChild(btnRow);

  overlay.appendChild(dialog);
  document.body.appendChild(overlay);
}

// Konfig-Buttons verdrahten (Spalte + Seite): Optimizer-Panel ein/ausblenden
// TDZ-Fix: var statt const, damit applyChatVisibility() frueher darauf zugreifen kann
var _chatConfigBtn = document.getElementById('chat-config-btn');
if (_chatConfigBtn) _chatConfigBtn.addEventListener('click', toggleOptimizerPanel);
var _chatConfigBtnPage = document.getElementById('chat-config-btn-page');
if (_chatConfigBtnPage) _chatConfigBtnPage.addEventListener('click', toggleOptimizerPanel);

// Sichtbarkeit steuern: Nav-Eintrag (content-Modus) oder rechte Spalte (side-Modus).
function applyChatVisibility() {
  const enabled = chatEnabled();
  const mode = chatDisplayMode();
  const navItem = document.querySelector('.chat-nav-item');
  const sideEl = document.getElementById('chat-side');
  const layout = document.querySelector('.app-layout');
  // Nav-Eintrag "Assistent" nur wenn support_enabled UND content-Modus
  if (navItem) navItem.classList.toggle('hidden', !enabled || mode !== 'content');
  if (sideEl) sideEl.classList.toggle('visible', enabled && mode === 'side');
  if (layout) layout.classList.toggle('chat-side-visible', enabled && mode === 'side');
  // Wenn die Chat-Seite aktiv ist, aber nicht mehr erlaubt: zurueck zu Home
  if (!enabled || mode !== 'content') {
    if (document.getElementById('page-chat').classList.contains('active')) {
      activateTab('home');
    }
  }
  // Config-Button (Analyst) nur wenn Optimizer aktiviert
  const optimizerOn = !!(_agentValues && _agentValues.optimizer_enabled);
  if (_chatConfigBtn) _chatConfigBtn.style.display = optimizerOn ? '' : 'none';
  if (_chatConfigBtnPage) _chatConfigBtnPage.style.display = optimizerOn ? '' : 'none';
  // Modell-Label aktualisieren
  updateChatModelLabel();
}

function updateChatModelLabel() {
  const label = document.getElementById('chat-model-label');
  const sideLabel = document.getElementById('chat-side-model-label');
  const status = document.getElementById('chat-status');
  const sideStatus = document.getElementById('chat-side-status');
  let name = '';
  if (_agentValues && _agentValues.primary_profile_id && _llmProfiles.length) {
    const p = _llmProfiles.find(x => x.id === _agentValues.primary_profile_id);
    if (p) name = p.name + ' · ' + p.model;
  }
  if (label) label.textContent = name;
  if (sideLabel) sideLabel.textContent = name;
  const overlayLabel = document.getElementById('optimizer-overlay-model-label');
  if (overlayLabel) overlayLabel.textContent = name;
  const online = !!(name && _agentValues && _agentValues.support_enabled);
  [status, sideStatus].forEach(el => {
    if (!el) return;
    el.textContent = online ? 'Online' : 'Offline';
    el.className = 'chat-status ' + (online ? 'online' : 'offline');
  });
  const overlayStatus = document.getElementById('optimizer-overlay-status');
  if (overlayStatus) {
    overlayStatus.textContent = online ? 'Online' : 'Offline';
    overlayStatus.className = 'chat-status ' + (online ? 'online' : 'offline');
  }
}

// Optimizer-Spalte: Sichtbarkeit und Konfiguration
// var statt let: werden von Funktionen aufgerufen, die vor dieser Stelle
// definiert sind (sendChatMessage, activateTab).
var _optimizerBusy = false;

function optimizerEnabled() {
  return !!(currentUser && _agentValues && _agentValues.optimizer_enabled);
}

// "content"-Modus: Optimizer als eigene Spalte (#optimizer-side).
// "side"-Modus: Optimizer als Overlay ueber der Chat-Spalte (#optimizer-overlay).
// Beide Panels haben getrennte IDs; sichtbar ist immer nur eines.
function optimizerPanelId() {
  return chatDisplayMode() === 'side' ? 'optimizer-overlay' : 'optimizer-side';
}

function applyOptimizerVisibility() {
  const enabled = optimizerEnabled();
  const mode = chatDisplayMode();
  const sideEl = document.getElementById('optimizer-side');
  const overlayEl = document.getElementById('optimizer-overlay');
  const layout = document.querySelector('.app-layout');
  // Seiten-Panel: nur im content-Modus
  if (sideEl) sideEl.classList.toggle('visible', enabled && mode !== 'side');
  if (layout) layout.classList.toggle('optimizer-side-visible', enabled && mode !== 'side');
  // Overlay: nur im side-Modus, und nur wenn Optimizer aktiv ist
  if (overlayEl) {
    const showOverlay = enabled && mode === 'side' && overlayEl.dataset.open === '1';
    overlayEl.classList.toggle('hidden', !showOverlay);
  }
}

function toggleOptimizerPanel() {
  const id = optimizerPanelId();
  if (id === 'optimizer-overlay') {
    const overlayEl = document.getElementById('optimizer-overlay');
    if (!overlayEl) return;
    const open = overlayEl.dataset.open !== '1';
    overlayEl.dataset.open = open ? '1' : '0';
    overlayEl.classList.toggle('hidden', !open);
  } else {
    const sideEl = document.getElementById('optimizer-side');
    if (!sideEl) return;
    sideEl.classList.toggle('visible');
  }
}



// Initialisiert ein Optimizer-Panel (Seiten-Panel ODER Overlay-Panel).
// prefix bestimmt die ID-Präfixe: 'optimizer-' bzw. 'optimizer-overlay-'.
async function initOptimizerPanel(prefix) {
  const profileSelect = document.getElementById(prefix + 'profile');
  const analysisSelect = document.getElementById(prefix + 'analysis');
  if (!profileSelect || !analysisSelect) return null;
  
  // Multi-Select Komponenten initialisieren
  const serverMultiSelect = initMultiSelect(prefix + 'server-select', prefix + 'server-options', prefix + 'server-selected');
  const toolMultiSelect = initMultiSelect(prefix + 'tool-select', prefix + 'tool-options', prefix + 'tool-selected');
  const skillMultiSelect = initMultiSelect(prefix + 'skill-select', prefix + 'skill-options', prefix + 'skill-selected');
  
  // Multi-Select Instanzen speichern (nur für das Seiten-Panel, damit
  // runOptimizerAnalysis() die bestehenden Referenzen findet)
  if (prefix === 'optimizer-') {
    window._optimizerServerMultiSelect = serverMultiSelect;
    window._optimizerToolMultiSelect = toolMultiSelect;
    window._optimizerSkillMultiSelect = skillMultiSelect;
  }
  
  // Profile laden
  let profiles = [];
  let currentProfile = null;
  try {
    const res = await api('/api/profiles');
    profiles = res.profiles || [];
    profileSelect.innerHTML = '<option value="" disabled>— Profil wählen —</option>' +
      profiles.map(p => `<option value="${escAttr(p.name)}">${escHtml(p.name)}</option>`).join('');
  } catch (e) {
    // Ignorieren
  }
  
  // Analyse-Typen laden
  try {
    const res = await api('/api/analysis-types');
    const types = res.analysis_types || {};
    analysisSelect.innerHTML = '<option value="">— Analyse wählen —</option>' +
      Object.entries(types).map(([key, val]) => `<option value="${escAttr(key)}">${escHtml(val.name)}</option>`).join('');
  } catch (e) {
    // Ignorieren
  }
  
  // Server und Tools werden basierend auf Profil geladen
  let allUpstreams = [];
  
  function loadServersAndToolsForProfile(profileName) {
    if (!profileName) {
      serverMultiSelect.setOptions([]);
      toolMultiSelect.setOptions([]);
      return;
    }
    
    const profile = profiles.find(p => p.name === profileName);
    if (!profile) {
      serverMultiSelect.setOptions([]);
      toolMultiSelect.setOptions([]);
      return;
    }
    
    // Server aus allen Upstreams laden, aber deaktivierte ausblenden
    const disabledUpstreams = profile.upstreams_disabled || [];
    const serverOptions = allUpstreams
      .filter(u => u.enabled && !disabledUpstreams.includes(u.name))
      .map(u => ({ value: u.name, label: u.name }));
    serverMultiSelect.setOptions(serverOptions);
    
    // Tools werden erst nach Server-Auswahl geladen
    toolMultiSelect.setOptions([]);
  }
  
  // Alle Upstreams laden (für Tool-Infos)
  try {
    const res = await api('/api/upstreams');
    allUpstreams = res || [];
  } catch (e) {
    // Ignorieren
  }
  
  // Skills laden (vom Skill-Server des Profils; ohne Profil keine Anfrage,
  // sonst 404 in der Konsole)
  const _skillServer = (allUpstreams.find(u => u.enabled) || {}).name || '';
  if (_skillServer) {
    try {
      const res = await api(`/api/skills-server/${encodeURIComponent(_skillServer)}/skills`);
      const skills = res.skills || [];
      const skillOptions = skills.map(s => ({ value: s.name, label: `${s.name} — ${s.description}` }));
      skillMultiSelect.setOptions(skillOptions);
    } catch (e) {
      // Ignorieren
    }
  }
  
  // Profil-Aenderungen: Server und Tools aktualisieren
  profileSelect.addEventListener('change', () => {
    const profileName = profileSelect.value;
    loadServersAndToolsForProfile(profileName);
    updateContextBox();
  });
  
  // Server-Aenderungen: Tools filtern
  serverMultiSelect.onChange(() => {
    const selectedServers = serverMultiSelect.getSelected();
    filterToolsByServers(selectedServers);
    updateContextBox();
  });
  
  // Tool- und Skill-Aenderungen: Context-Box aktualisieren
  toolMultiSelect.onChange(() => updateContextBox());
  skillMultiSelect.onChange(() => updateContextBox());
  
  // Tools nach Server filtern
  function filterToolsByServers(selectedServers) {
    if (selectedServers.length === 0) {
      // Keine Tools anzeigen, wenn keine Server gewählt sind
      toolMultiSelect.setOptions([]);
    } else {
      // Nur Tools der ausgewählten Server
      const toolOptions = [];
      for (const serverName of selectedServers) {
        const upstream = allUpstreams.find(u => u.name === serverName);
        if (upstream) {
          for (const t of (upstream.tools || [])) {
            toolOptions.push({ value: t.name, label: `${t.name} (${serverName})` });
          }
        }
      }
      // Meta-Tools immer hinzufügen
      const metaTools = [
        'list_upstreams',
        'get_upstream_info',
        'list_tools',
        'get_tool_info',
        'call_tool',
        'list_prompts',
        'get_prompt',
        'list_resources',
        'read_resource',
        'list_resource_templates'
      ];
      for (const tool of metaTools) {
        toolOptions.push({ value: tool, label: `${tool} (meta)` });
      }
      toolMultiSelect.setOptions(toolOptions);
    }
  }
  
  // Context-Box aktualisieren
  function updateContextBox() {
    const profileName = profileSelect.value;
    const contextDiv = document.getElementById(prefix + 'context');
    const contextText = document.getElementById(prefix + 'context-text');
    
    if (!contextDiv || !contextText) return;
    
    if (!profileName) {
      contextDiv.classList.add('hidden');
      return;
    }
    
    const profile = profiles.find(p => p.name === profileName);
    let contextParts = [];
    
    // Systemprompt
    if (profile && profile.system_prompt) {
      contextParts.push('Systemprompt:\n' + profile.system_prompt);
    }
    
    // Ausgewählte Tools
    const selectedTools = toolMultiSelect.getSelected();
    if (selectedTools.length > 0) {
      contextParts.push('Verfügbare Tools:\n' + selectedTools.join(', '));
    }
    
    // Ausgewählte Skills
    const selectedSkills = skillMultiSelect.getSelected();
    if (selectedSkills.length > 0) {
      contextParts.push('Verfügbare Skills:\n' + selectedSkills.join(', '));
    }
    
    if (contextParts.length > 0) {
      contextText.textContent = contextParts.join('\n\n');
      contextDiv.classList.remove('hidden');
    } else {
      contextDiv.classList.add('hidden');
    }
  }
  
  // Initiale Anzeige
  updateContextBox();
  
  return { profileSelect, analysisSelect, serverMultiSelect, toolMultiSelect, skillMultiSelect };
}

async function loadOptimizerConfig() {
  // Seiten-Panel initialisieren
  await initOptimizerPanel('optimizer-');
  // Overlay-Panel initialisieren ("rechte Spalte"-Modus)
  await initOptimizerPanel('optimizer-overlay-');
}

// Multi-Select Komponente initialisieren
function initMultiSelect(containerId, optionsId, selectedId) {
  const container = document.getElementById(containerId);
  const optionsContainer = document.getElementById(optionsId);
  const selectedContainer = document.getElementById(selectedId);
  const searchInput = container.querySelector('.optimizer-search');
  
  let options = [];
  let selected = new Set();
  
  function renderOptions(filter = '') {
    const filtered = options.filter(opt => 
      opt.label.toLowerCase().includes(filter.toLowerCase())
    );
    
    optionsContainer.innerHTML = filtered.map(opt => `
      <div class="optimizer-option" data-value="${escAttr(opt.value)}">
        <input type="checkbox" ${selected.has(opt.value) ? 'checked' : ''}>
        <span>${escHtml(opt.label)}</span>
      </div>
    `).join('');
    
    // Checkbox-Events
    optionsContainer.querySelectorAll('.optimizer-option').forEach(el => {
      const checkbox = el.querySelector('input[type="checkbox"]');
      const value = el.dataset.value;
      
      checkbox.addEventListener('change', () => {
        if (checkbox.checked) {
          selected.add(value);
        } else {
          selected.delete(value);
        }
        renderSelected();
      });
      
      el.addEventListener('click', (e) => {
        if (e.target !== checkbox) {
          checkbox.checked = !checkbox.checked;
          checkbox.dispatchEvent(new Event('change'));
        }
      });
    });
  }
  
  function renderSelected() {
    selectedContainer.innerHTML = Array.from(selected).map(value => `
      <span class="optimizer-tag">
        ${escHtml(value)}
        <span class="optimizer-tag-remove" data-value="${escAttr(value)}">×</span>
      </span>
    `).join('');
    
    // Remove-Events
    selectedContainer.querySelectorAll('.optimizer-tag-remove').forEach(el => {
      el.addEventListener('click', () => {
        const value = el.dataset.value;
        selected.delete(value);
        renderOptions(searchInput.value);
        renderSelected();
      });
    });
  }
  
  // Search-Event
  searchInput.addEventListener('input', () => {
    renderOptions(searchInput.value);
  });
  
  // Action-Button (toggle-all)
  const actionsContainer = container.querySelector('.optimizer-actions');
  if (actionsContainer) {
    actionsContainer.querySelectorAll('.optimizer-btn').forEach(btn => {
      const action = btn.dataset.action;
      btn.addEventListener('click', () => {
        if (action === 'toggle-all') {
          // Wenn alle ausgewählt sind, abwählen; sonst alle auswählen
          if (selected.size === options.length) {
            selected.clear();
          } else {
            options.forEach(opt => selected.add(opt.value));
          }
        }
        renderOptions(searchInput.value);
        renderSelected();
      });
    });
  }
  
  return {
    setOptions(newOptions) {
      options = newOptions;
      renderOptions();
      renderSelected();
    },
    getSelected() {
      return Array.from(selected);
    },
    clear() {
      selected.clear();
      renderOptions();
      renderSelected();
    },
    onChange(callback) {
      // Callback wird aufgerufen, wenn sich die Auswahl ändert
      const originalRenderSelected = renderSelected;
      renderSelected = function() {
        originalRenderSelected();
        if (callback) callback();
      };
    }
  };
}

async function runOptimizerAnalysis() {
  if (_chatBusy || _optimizerBusy) return;
  
  // Das aktive Panel bestimmen: im "side"-Modus das Overlay, sonst das Seiten-Panel.
  const prefix = optimizerPanelId() === 'optimizer-overlay' ? 'optimizer-overlay-' : 'optimizer-';
  const profileSelect = document.getElementById(prefix + 'profile');
  const analysisSelect = document.getElementById(prefix + 'analysis');
  const extraInput = document.getElementById(prefix + 'extra');
  const runBtn = document.getElementById(prefix + 'run-btn');
  
  const profile = profileSelect ? profileSelect.value : '';
  const analysisType = analysisSelect ? analysisSelect.value : '';
  const extra = (extraInput ? extraInput.value : '').trim().slice(0, 500);
  
  // Multi-Select Werte abrufen
  const serverMultiSelect = window._optimizerServerMultiSelect;
  const toolMultiSelect = window._optimizerToolMultiSelect;
  const skillMultiSelect = window._optimizerSkillMultiSelect;
  
  const server = serverMultiSelect ? serverMultiSelect.getSelected().join(',') : '';
  const tool = toolMultiSelect ? toolMultiSelect.getSelected().join(',') : '';
  const skill = skillMultiSelect ? skillMultiSelect.getSelected().join(',') : '';
  
  if (!analysisType) {
    notifyError(t('optimizer.choose_analysis'));
    return;
  }
  
  _chatBusy = true;
  _optimizerBusy = true;
  if (runBtn) runBtn.disabled = true;
  
  // Anfrage als Nachricht schreiben
  const requestParts = ['Analyse: ' + (analysisSelect.options[analysisSelect.selectedIndex]?.textContent || analysisType)];
  if (profile) requestParts.push('Profil: ' + profile);
  if (server) requestParts.push('Server: ' + server);
  if (tool) requestParts.push('Tool: ' + tool);
  if (skill) requestParts.push('Skill: ' + skill);
  if (extra) requestParts.push('Zusatz: ' + extra);
  const requestText = requestParts.join('\n');
  _chatMessages.push({ role: 'user', text: requestText });
  renderChatMessage('user', requestText, _CHAT_CONTAINERS);
  
  // Thinking-Bubble anzeigen
  const runId = 'optimizer-' + Date.now();
  renderChatThinking(_CHAT_CONTAINERS, runId);
  
  try {
    const body = {
      analysis_type: analysisType,
      profile: profile,
      server: server,
      tool: tool,
      skill: skill,
      extra: extra,
    };
    // Nav-Profil-Kontext: Analyse-Modell des Profils verwenden
    if (_activeNavProfile) body.nav_profile = _activeNavProfile;
    const res = await api('/api/agent/analysis', {
      method: 'POST',
      body: JSON.stringify(body),
    });
    
    // Hintergrundjob (mehrere Bloecke): alle 2 Sekunden pollern
    if (res.job_id) {
      pollOptimizerJob(res.job_id, runBtn, runId);
      return;
    }
    
    // Thinking-Bubble entfernen und Ergebnis schreiben
    removeChatThinking(_CHAT_CONTAINERS, runId);
    const analysisText = buildAnalysisChatMessage(res);
    _chatMessages.push({ role: 'assistant', text: analysisText });
    renderChatMessage('assistant', analysisText, _CHAT_CONTAINERS);
    notify(t('chat.analysis_done') + ` (${res.saved || 0} ${escHtml(t('chat.saved'))}, ${res.rejected || 0} ${escHtml(t('chat.rejected'))})`);
  } catch (e) {
    removeChatThinking(_CHAT_CONTAINERS, runId);
    if (e.status === 403) {
      // Der Server unterscheidet "Optimierer aus" und "Assistent aus";
      // die Meldung ist bereits verständlich (e.message).
      const msg = e.message || t('chat.optimizer_disabled');
      notifyError(msg);
      _chatMessages.push({ role: 'error', text: msg });
      renderChatMessage('error', msg, _CHAT_CONTAINERS);
    } else {
      notifyError(t('optimizer.err_send') + ': ' + e.message);
      _chatMessages.push({ role: 'error', text: t('optimizer.err_send') + ': ' + e.message });
      renderChatMessage('error', t('optimizer.err_send') + ': ' + e.message, _CHAT_CONTAINERS);
    }
  } finally {
    _chatBusy = false;
    _optimizerBusy = false;
    if (runBtn) runBtn.disabled = false;
  }
}

function pollOptimizerJob(jobId, runBtn, runId) {
  const poll = async () => {
    try {
      const job = await api(`/api/agent/analysis/${encodeURIComponent(jobId)}`);
      if (job.status === 'done') {
        const r = job.result || {};
        removeChatThinking(_CHAT_CONTAINERS, runId);
        const analysisText = buildAnalysisChatMessage(r);
        _chatMessages.push({ role: 'assistant', text: analysisText });
        renderChatMessage('assistant', analysisText, _CHAT_CONTAINERS);
        notify(t('chat.analysis_done') + ` (${r.saved || 0} ${escHtml(t('chat.saved'))}, ${r.rejected || 0} ${escHtml(t('chat.rejected'))})`);
        if (runBtn) runBtn.disabled = false;
        _chatBusy = false;
        _optimizerBusy = false;
        return;
      }
      if (job.status === 'error') {
        removeChatThinking(_CHAT_CONTAINERS, runId);
        if (runBtn) runBtn.disabled = false;
        _chatBusy = false;
        _optimizerBusy = false;
        notifyError(t('optimizer.err_job') + ': ' + (job.error || ''));
        _chatMessages.push({ role: 'error', text: t('optimizer.err_job') + ': ' + (job.error || '') });
        renderChatMessage('error', t('optimizer.err_job') + ': ' + (job.error || ''), _CHAT_CONTAINERS);
        return;
      }
      // running: erneut pollern
      setTimeout(poll, 2000);
    } catch (e) {
      removeChatThinking(_CHAT_CONTAINERS, runId);
      if (runBtn) runBtn.disabled = false;
      _chatBusy = false;
      _optimizerBusy = false;
      notifyError(t('optimizer.err_poll') + ': ' + e.message);
      _chatMessages.push({ role: 'error', text: t('optimizer.err_poll') + ': ' + e.message });
      renderChatMessage('error', t('optimizer.err_poll') + ': ' + e.message, _CHAT_CONTAINERS);
    }
  };
  poll();
}

// Optimizer-Buttons verdrahten (Seiten-Panel + Overlay)
const _optimizerRunBtn = document.getElementById('optimizer-run-btn');
if (_optimizerRunBtn) _optimizerRunBtn.addEventListener('click', runOptimizerAnalysis);
const _optimizerOverlayRunBtn = document.getElementById('optimizer-overlay-run-btn');
if (_optimizerOverlayRunBtn) _optimizerOverlayRunBtn.addEventListener('click', runOptimizerAnalysis);

// Overlay-Schliessen-Button
const _optimizerOverlayClose = document.getElementById('optimizer-overlay-close');
if (_optimizerOverlayClose) _optimizerOverlayClose.addEventListener('click', () => {
  const overlayEl = document.getElementById('optimizer-overlay');
  if (!overlayEl) return;
  overlayEl.dataset.open = '0';
  overlayEl.classList.add('hidden');
});

// Eine Nachricht rendern (in beide Container, wenn sichtbar)
function renderChatMessage(role, text, containerIds) {
  const msg = document.createElement('div');
  msg.className = 'chat-msg' + (role === 'user' ? ' user' : '') + (role === 'error' ? ' error' : '');
  const avatar = document.createElement('span');
  avatar.className = 'chat-avatar';
  avatar.innerHTML = iconSvg(role === 'user' ? 'i-profile' : 'i-chat');
  const bubble = document.createElement('div');
  bubble.className = 'chat-bubble';
  // Markdown nur fuer Assistant-Antworten, wenn der Renderer geladen ist.
  if (role === 'assistant' && window.MarkdownRender) {
    try {
      bubble.classList.add('md');
      bubble.appendChild(window.MarkdownRender.render(text));
    } catch (e) {
      // Fallback: Markdown-Klasse entfernen, Bubble zuruecksetzen, Klartext
      bubble.classList.remove('md');
      bubble.textContent = '';
      bubble.textContent = text;
    }
  } else {
    bubble.textContent = text;
  }
  msg.appendChild(avatar);
  msg.appendChild(bubble);
  containerIds.forEach(id => {
    const c = document.getElementById(id);
    if (c) {
      c.appendChild(msg.cloneNode(true));
      c.scrollTop = c.scrollHeight;
    }
  });
  return msg;
}

// "Denkt"-Platzhalter (animiertes Icon) in beide Container
function renderChatThinking(containerIds, runId) {
  const msg = document.createElement('div');
  msg.className = 'chat-msg thinking-msg';
  msg.dataset.thinking = '1';
  if (runId) msg.dataset.runId = runId;
  const avatar = document.createElement('span');
  avatar.className = 'chat-avatar thinking';
  avatar.innerHTML = iconSvg('i-chat');
  const bubble = document.createElement('span');
  bubble.className = 'chat-bubble';
  bubble.textContent = '…';
  msg.appendChild(avatar);
  msg.appendChild(bubble);
  containerIds.forEach(id => {
    const c = document.getElementById(id);
    if (c) {
      c.appendChild(msg.cloneNode(true));
      c.scrollTop = c.scrollHeight;
    }
  });
}

function removeChatThinking(containerIds, runId) {
  containerIds.forEach(id => {
    const c = document.getElementById(id);
    if (c) {
      const selector = runId ? `[data-thinking="1"][data-run-id="${runId}"]` : '[data-thinking="1"]';
      const el = c.querySelector(selector);
      if (el) el.remove();
    }
  });
}

// var statt const: wird von renderChatHistory aufgerufen, die vor dieser
// Stelle definiert ist (activateTab -> renderChatHistory). Ein "const"
// wuerde einen TDZ-Fehler werfen.
var _CHAT_CONTAINERS = ['chat-messages', 'chat-side-messages'];

async function sendChatMessage() {
  if (_chatBusy || _optimizerBusy) return;
  const input = document.getElementById('chat-input');
  const sideInput = document.getElementById('chat-side-input');
  // Nur das aktive Eingabefeld auswerten (im side-Modus ist #chat-input
  // ausgeblendet und leer — sonst würde die Nachricht verworfen).
  const activeInput = (input && input.offsetParent !== null) ? input
    : ((sideInput && sideInput.offsetParent !== null) ? sideInput : null);
  const text = activeInput ? activeInput.value.trim() : '';
  if (!text) return;
  if (input) input.value = '';
  if (sideInput) sideInput.value = '';

  _chatMessages.push({ role: 'user', text });
  renderChatMessage('user', text, _CHAT_CONTAINERS);

  _chatBusy = true;
  renderChatThinking(_CHAT_CONTAINERS);
  try {
    // Chat-Konfiguration mit senden
    const body = { message: text };
    if (_chatConfig.profile) body.profile = _chatConfig.profile;
    if (_chatConfig.skill) body.skill = _chatConfig.skill;
    if (_chatConfig.tool) body.tool = _chatConfig.tool;
    // Nav-Profil-Kontext: Modell des Profils verwenden (chat_profile_id)
    if (_activeNavProfile) body.nav_profile = _activeNavProfile;
    
    const res = await api('/api/agent/chat', {
      method: 'POST', body: JSON.stringify(body),
    });
    removeChatThinking(_CHAT_CONTAINERS);
    const reply = res.reply || '';
    _chatMessages.push({ role: 'assistant', text: reply });
    renderChatMessage('assistant', reply, _CHAT_CONTAINERS);
    // Hinweis unter der Antwort, wenn das Limit erreicht wurde
    if (res.truncated) {
      const key = res.truncated === 'timeout' ? 'chat.truncated_timeout' : 'chat.truncated_max_steps';
      const note = document.createElement('p');
      note.className = 'chat-truncated-note';
      note.textContent = t(key);
      _CHAT_CONTAINERS.forEach(id => {
        const c = document.getElementById(id);
        if (c) c.appendChild(note.cloneNode(true));
      });
    }
  } catch (e) {
    removeChatThinking(_CHAT_CONTAINERS);
    const msg = e.message || 'Fehler';
    _chatMessages.push({ role: 'error', text: msg });
    renderChatMessage('error', msg, _CHAT_CONTAINERS);
  } finally {
    _chatBusy = false;
  }
}

// Chat-Buttons verdrahten
const _chatSendBtn = document.getElementById('chat-send-btn');
if (_chatSendBtn) _chatSendBtn.addEventListener('click', sendChatMessage);
const _chatSideSendBtn = document.getElementById('chat-side-send-btn');
if (_chatSideSendBtn) _chatSideSendBtn.addEventListener('click', sendChatMessage);

// Enter sendet (Shift+Enter = Zeilenumbruch)
['chat-input', 'chat-side-input'].forEach(id => {
  const el = document.getElementById(id);
  if (el) el.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      sendChatMessage();
    }
  });
});

// Chat-Verlauf initial rendern (beide Container)
function renderChatHistory() {
  _CHAT_CONTAINERS.forEach(id => {
    const c = document.getElementById(id);
    if (c) c.innerHTML = '';
  });
  _chatMessages.forEach(m => renderChatMessage(m.role, m.text, _CHAT_CONTAINERS));
}

// Chat-Sichtbarkeit beim Start anwenden (nachdem currentUser + Agent-Settings geladen sind).
// applyChatVisibility wird zusaetzlich in loadAgentSettings() aufgerufen (s.o.).
document.addEventListener('DOMContentLoaded', () => {
  // Kurze Verzögerung, damit loadCurrentUser() abgeschlossen ist
  setTimeout(() => applyChatVisibility(), 500);
});