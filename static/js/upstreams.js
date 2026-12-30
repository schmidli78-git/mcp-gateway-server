// =========================================================================
// Upstreams: Server-Liste, Tree, Inline-Edit, Statusleiste (C2-Modularisierung von app.js — reine Code-Verschiebung).
// =========================================================================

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
    if (_activeMcpProfile) renderMcpProfileLists();
    // Nav-Profile nur neu rendern, wenn sich die Upstream-Liste geändert hat
    // (sonst würde der 10s-Refresh die Navigation stören)
    const names = ups.map(u => u.name).sort().join(',');
    if (names !== _lastUpstreamNames) {
      _lastUpstreamNames = names;
      renderMcpProfiles();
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
  // Offene Edit-Formular-Werte VOR dem Leeren sichern, danach ist das
  // Formular weg (Auto-Refresh darf keine Benutzereingaben verwerfen)
  const prevFormValues = _captureEditFormValues();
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
        <button class="icon-btn ${u.enabled ? 'btn-on' : 'btn-off'}" data-i18n-title="${u.enabled ? 'upstreams.disable' : 'upstreams.enable'}" data-i18n-aria="${u.enabled ? 'upstreams.disable_aria' : 'upstreams.enable_aria'}" data-i18n-aria-name="${escAttr(u.name)}" title="${escHtml(t(u.enabled ? 'upstreams.disable' : 'upstreams.enable'))}" aria-label="${escAttr(t(u.enabled ? 'upstreams.disable_aria' : 'upstreams.enable_aria').replace('{name}', u.name))}">${iconSvg('i-power')}</button>
        <button class="icon-btn reconnect" data-i18n-title="upstreams.reconnect" data-i18n-aria="upstreams.reconnect_aria" data-i18n-aria-name="${escAttr(u.name)}" title="${escHtml(t('upstreams.reconnect'))}" aria-label="${escAttr(t('upstreams.reconnect_aria').replace('{name}', u.name))}">${iconSvg('i-refresh')}</button>
        <button class="icon-btn del" data-i18n-title="upstreams.delete" data-i18n-aria="upstreams.delete_aria" data-i18n-aria-name="${escAttr(u.name)}" title="${escHtml(t('upstreams.delete'))}" aria-label="${escAttr(t('upstreams.delete_aria').replace('{name}', u.name))}">${iconSvg('i-trash')}</button>
      </span>
    `;
    node.querySelector('.server-name').textContent = u.name;
    const [toggleBtn, reconnectBtn, delBtn] = node.querySelectorAll('.actions .icon-btn');
    toggleBtn.addEventListener('click', (e) => { e.stopPropagation(); toggleUp(u.name); });
    reconnectBtn.addEventListener('click', (e) => { e.stopPropagation(); reconnectUp(u.name); });
    delBtn.addEventListener('click', (e) => { e.stopPropagation(); delUp(u.name); });
    // Barrierefreiheit (Q5): die Server-Box ist ein bedienbares Element
    // (tabindex + Enter/Space) statt eines reinen divs.
    // NICHT role="button", da sie interaktive Kinder hat (axe: nested-interactive).
    node.setAttribute('tabindex', '0');
    node.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' || e.key === ' ' || e.key === 'Spacebar') {
        e.preventDefault();
        toggleServer(u.name);
      }
    });
    node.addEventListener('click', () => {
      toggleServer(u.name);
    });
    li.appendChild(node);
    if (expanded) {
      // Aufgeklappter Bereich: inline Edit-Formular (kein Popup).
      // Speichern-Button als Icon INS card-header (rechte Seite, wie
      // die anderen Icons). Keine generieren-/abbrechen-Buttons.
      const wrap = document.createElement('div');
      wrap.className = 'table-wrap detail-panel server-edit-panel';
      // Barrierefreiheit (Q5): scrollbare Region per Tastatur erreichbar.
      wrap.setAttribute('tabindex', '0');
      wrap.innerHTML = buildEditFormHtml(u);
      currentEdit = u;
      wrap.querySelector('#edit-transport').value = u.transport;
      wrap.querySelector('#edit-reconnect').value = String(u.reconnect !== false);
      
      // Env-Liste initialisieren (nur für stdio)
      if (u.transport === 'stdio') {
        const envList = wrap.querySelector('#edit-env-list');
        const envAddBtn = wrap.querySelector('#edit-env-add');
        if (envList && envAddBtn) {
          // Bestehende Variablen anzeigen (nur Keys, Werte werden bei Bedarf geladen)
          for (const key of (u.env_keys || [])) {
            _addEnvRow(envList, key, '', key);
          }
          // "Variable hinzufügen" Button
          envAddBtn.addEventListener('click', () => {
            _addEnvRow(envList, '', '');
          });
        }
      }
      
      // Gesicherte Werte zurückspielen (Auto-Refresh)
      if (prevFormValues && prevFormValues.name === u.name) {
        restoreEditFormValues(wrap, prevFormValues);
      }
      // Speichern-Icon im card-header der Box
      const saveIcon = document.createElement('button');
      saveIcon.className = 'icon-btn save-btn';
      saveIcon.title = t('upstreams.save');
      saveIcon.setAttribute('aria-label', t('upstreams.save'));
      saveIcon.setAttribute('data-i18n-title', 'upstreams.save');
      saveIcon.setAttribute('data-i18n-aria', 'upstreams.save');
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
        <label for="edit-name" data-i18n="upstreams.form_name">${escHtml(t('upstreams.form_name'))}</label>
        <input id="edit-name" value="${escAttr(name)}" data-i18n-placeholder="upstreams.placeholder_name" placeholder="${escAttr(t('upstreams.placeholder_name'))}">
      </div>
      <div class="form-row">
        <label for="edit-transport" data-i18n="upstreams.form_transport">${escHtml(t('upstreams.form_transport'))}</label>
        <select id="edit-transport" disabled>
          <option value="streamable_http">streamable_http</option>
          <option value="stdio">stdio</option>
        </select>
      </div>
      ${isHttp ? `
      <div class="form-row">
        <label for="edit-url" data-i18n="upstreams.form_url">${escHtml(t('upstreams.form_url'))}</label>
        <input id="edit-url" value="${escAttr(u.url || '')}" placeholder="http://host:port/mcp">
      </div>` : ''}
      ${isStdio ? `
      <div class="form-row">
        <label for="edit-command" data-i18n="upstreams.form_command">${escHtml(t('upstreams.form_command'))}</label>
        <input id="edit-command" value="${escAttr(u.command || '')}" data-i18n-placeholder="upstreams.placeholder_command" placeholder="${escAttr(t('upstreams.placeholder_command'))}">
      </div>
      <div class="form-row">
        <label for="edit-args" data-i18n="upstreams.form_args">${escHtml(t('upstreams.form_args'))}</label>
        <textarea id="edit-args" rows="3" placeholder="--flag&#10;--port=1234">${escAttr((u.args || []).join('\n'))}</textarea>
      </div>
      <div class="form-row">
        <span class="env-list-label" data-i18n="upstreams.form_env_vars">${escHtml(t('upstreams.form_env_vars'))}</span>
        <div id="edit-env-list" class="env-list"></div>
        <button type="button" id="edit-env-add" class="btn btn-sm" data-i18n="upstreams.form_add_var">${escHtml(t('upstreams.form_add_var'))}</button>
      </div>` : ''}
      <div class="form-row">
        <label for="edit-prefix" data-i18n="upstreams.form_prefix">${escHtml(t('upstreams.form_prefix'))}</label>
        <input id="edit-prefix" value="${escAttr(u.tool_prefix || '')}" placeholder="auto: ${escAttr(name)}_">
      </div>
      <div class="form-row">
        <label for="edit-reconnect" data-i18n="upstreams.form_reconnect">${escHtml(t('upstreams.form_reconnect'))}</label>
        <select id="edit-reconnect">
          <option value="true" data-i18n="upstreams.option_enabled">${escHtml(t('upstreams.option_enabled'))}</option>
          <option value="false" data-i18n="upstreams.option_disabled">${escHtml(t('upstreams.option_disabled'))}</option>
        </select>
      </div>
      <div class="form-row">
        <label for="edit-max" data-i18n="upstreams.form_max_attempts">${escHtml(t('upstreams.form_max_attempts'))}</label>
        <input id="edit-max" type="number" value="${u.reconnect_max_attempts ?? 5}">
      </div>
      <div class="form-row">
        <label for="edit-delay" data-i18n="upstreams.form_base_delay">${escHtml(t('upstreams.form_base_delay'))}</label>
        <input id="edit-delay" type="number" step="0.1" value="${u.reconnect_base_delay ?? 2.0}">
      </div>
      <div class="form-row">
        <label for="edit-slow" data-i18n="upstreams.form_slow_retry">${escHtml(t('upstreams.form_slow_retry'))}</label>
        <input id="edit-slow" type="number" step="1" value="${u.reconnect_slow_delay ?? 60}" data-i18n-title="upstreams.form_slow_retry_hint" title="${escHtml(t('upstreams.form_slow_retry_hint'))}">
      </div>
      <div class="form-row">
        <label for="edit-git-repo" data-i18n="upstreams.form_git_repo">${escHtml(t('upstreams.form_git_repo'))}</label>
        <input id="edit-git-repo" value="${escAttr(u.git_repo || '')}" placeholder="https://github.com/org/repo">
      </div>
      <div class="form-row">
        <label for="edit-token" data-i18n="upstreams.form_token">${escHtml(t('upstreams.form_token'))}</label>
        <input id="edit-token" type="password" value="" data-i18n-placeholder="${u.has_token ? 'upstreams.token_set' : 'upstreams.placeholder_optional'}" placeholder="${escAttr(u.has_token ? t('upstreams.token_set') : t('upstreams.placeholder_optional'))}">
      </div>
    </form>
  `;
}

// Formularwerte sichern und wiederherstellen (Auto-Refresh alle 10 s)
function _captureEditFormValues() {
  const form = document.getElementById('server-edit-form');
  if (!form || !_expandedServer) return null;
  const ids = ['edit-name', 'edit-url', 'edit-command', 'edit-args',
               'edit-prefix', 'edit-max', 'edit-delay', 'edit-slow', 'edit-git-repo',
               'edit-reconnect', 'edit-token'];
  const values = { name: _expandedServer };
  for (const id of ids) {
    const el = form.querySelector('#' + id);
    if (el) values[id] = el.value;
  }
  // Env-Variablen sichern (ungenespeicherte Eingaben überstehen Auto-Refresh)
  const envList = document.getElementById('edit-env-list');
  if (envList) {
    values.env_rows = [];
    for (const row of envList.querySelectorAll('.env-row')) {
      const keyInput = row.querySelector('.env-key');
      const valueInput = row.querySelector('.env-value');
      if (keyInput && valueInput) {
        values.env_rows.push({ key: keyInput.value, value: valueInput.value,
                               stored: row.dataset.stored || '',
                               touched: row.dataset.touched === '1' });
      }
    }
  }
  return values;
}

function restoreEditFormValues(wrap, values) {
  for (const id of ['edit-name', 'edit-url', 'edit-command', 'edit-args',
                    'edit-prefix', 'edit-max', 'edit-delay', 'edit-slow', 'edit-git-repo',
                    'edit-reconnect', 'edit-token']) {
    const el = wrap.querySelector('#' + id);
    if (el && values[id] !== undefined) el.value = values[id];
  }
  // Env-Variablen wiederherstellen
  const envList = wrap.querySelector('#edit-env-list');
  if (envList && values.env_rows) {
    envList.innerHTML = '';
    for (const row of values.env_rows) {
      _addEnvRow(envList, row.key, row.value, row.stored, row.touched);
    }
  }
}

// Env-Zeile hinzufügen (mit Schlüssel, Wert und Anzeigen-Button)
function _addEnvRow(container, key, value, stored, touched) {
  const row = document.createElement('div');
  row.className = 'env-row';
  // stored: Name einer bereits gespeicherten Variable (Wert liegt nur im Server)
  if (stored) row.dataset.stored = stored;
  if (touched) row.dataset.touched = '1';
  // Barrierefreiheit (Q5): jedes Feld einen zugänglichen Namen, die
  // Icon-Buttons aria-labels (SVG-Icons statt Emoji, aria-hidden).
  row.innerHTML = `
    <input type="text" class="env-key" placeholder="KEY" value="${escAttr(key || '')}" data-i18n-aria="upstreams.env_key_aria" aria-label="${escAttr(t('upstreams.env_key_aria'))}">
    <input type="password" class="env-value" placeholder="VALUE" value="${escAttr(value || '')}" data-i18n-aria="upstreams.env_value_aria" aria-label="${escAttr(t('upstreams.env_value_aria'))}">
    <button type="button" class="btn btn-sm env-show" data-i18n-title="upstreams.env_show_title" data-i18n-aria="upstreams.env_show_aria" title="${escHtml(t('upstreams.env_show_title'))}" aria-label="${escAttr(t('upstreams.env_show_aria'))}" aria-pressed="false">${iconSvg('i-eye')}</button>
    <button type="button" class="btn btn-sm env-delete" data-i18n-title="upstreams.env_delete_title" data-i18n-aria="upstreams.env_delete_aria" title="${escHtml(t('upstreams.env_delete_title'))}" aria-label="${escAttr(t('upstreams.env_delete_aria'))}">${iconSvg('i-trash')}</button>
  `;
  // Anzeigen-Button: Wert ein-/ausblenden
  const showBtn = row.querySelector('.env-show');
  const valueInput = row.querySelector('.env-value');
  valueInput.addEventListener('input', () => { row.dataset.touched = '1'; });
  showBtn.addEventListener('click', async () => {
    // Gespeicherten Wert erst auf Verlangen laden
    if (row.dataset.stored && row.dataset.touched !== '1' && !valueInput.value) {
      try {
        valueInput.value = await _storedEnvValue(row.dataset.stored);
      } catch (e) {
        notifyError(t('common.error') + ': ' + e.message);
        return;
      }
    }
    if (valueInput.type === 'password') {
      valueInput.type = 'text';
      showBtn.innerHTML = iconSvg('i-eye-off');
      showBtn.setAttribute('aria-pressed', 'true');
    } else {
      valueInput.type = 'password';
      showBtn.innerHTML = iconSvg('i-eye');
      showBtn.setAttribute('aria-pressed', 'false');
    }
  });
  // Löschen-Button: Zeile entfernen
  const deleteBtn = row.querySelector('.env-delete');
  deleteBtn.addEventListener('click', () => {
    row.remove();
  });
  container.appendChild(row);
  // Dynamisch erzeugte Elemente: Übersetzungen anwenden
  updateUILanguage();
}

async function _storedEnvValue(key) {
  const res = await api(`/api/upstreams/${encodeURIComponent(currentEdit.name)}/env/${encodeURIComponent(key)}`);
  return res.value;
}

function toggleServer(name) {
  // Nur ein Server aufgeklappt: neuer Klick klappt den anderen zu
  _expandedServer = (_expandedServer === name) ? null : name;
  loadUpstreams();
}

