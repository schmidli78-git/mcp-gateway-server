// =========================================================================
// Nav-Profile Listen: Tools, Prompts, Resources, Overrides, Proposals, Logs (C2-Modularisierung von app.js — reine Code-Verschiebung).
// =========================================================================
// Aufgeklapptes Tool in der Profil-Tools-Liste (wie System-Toolserver)
let _expandedNavpTool = null;

function renderMcpProfileTools(name, np) {
  const list = document.getElementById('mcpp-tools-list-' + name);
  if (!list) return;
  list.innerHTML = '';
  // Tool-Liste im tool-list-Container (gap zwischen den Boxen)
  list.className = 'tool-list';
  let allTools = [];
  (_allUpstreams || []).filter(u => np.upstreams.includes(u.name)).forEach(u => {
    u.tools.forEach(t => allTools.push({ ...t, server: u.name }));
  });
  const q = _mcppSearch('tools');
  if (q) allTools = allTools.filter(t => t.name.toLowerCase().includes(q));
  const srvFilter = _mcppServerFilter(name);
  if (srvFilter) allTools = allTools.filter(t => t.server === srvFilter);
  allTools.sort((a, b) => a.name.localeCompare(b.name));
  // Pagination (wie System -> Tool-Server)
  const total = allTools.length;
  const totalPages = Math.ceil(total / _mcppToolsPerPage) || 1;
  if (_mcppToolsPage > totalPages) _mcppToolsPage = totalPages;
  const start = (_mcppToolsPage - 1) * _mcppToolsPerPage;
  const pageItems = allTools.slice(start, start + _mcppToolsPerPage);
  const states = np.tool_states || {};
  pageItems.forEach(tool => {
    const key = tool.server + ':' + tool.name;
    const state = states[key] || 'active';
    const expanded = _expandedNavpTool === key;
    const card = document.createElement('div');
    card.className = 'tool-card';
    if (expanded) card.classList.add('expanded');
    card.innerHTML = `
      <span class="tool-icon">${iconSvg('i-tool')}</span>
      <span class="tool-name"></span>
      <span class="badge-transport"></span>
      <label class="switch" data-i18n-title="upstreams.enable_disable" title="${escHtml(t('upstreams.enable_disable'))}">
        <input type="checkbox" class="mcpp-tool-toggle" ${state !== 'disabled' ? 'checked' : ''} data-i18n-aria="upstreams.tool_active_aria" data-i18n-aria-tool="${escAttr(tool.name)}" data-i18n-aria-server="${escAttr(tool.server)}" aria-label="${escAttr(t('upstreams.tool_active_aria').replace('{tool}', tool.name).replace('{server}', tool.server))}">
        <span class="switch-slider"></span>
      </label>
      <label class="switch" data-i18n-title="upstreams.search_only" title="${escHtml(t('upstreams.search_only'))}">
        <input type="checkbox" class="mcpp-tool-search-toggle" ${state === 'search' ? 'checked' : ''} data-i18n-aria="upstreams.tool_search_aria" data-i18n-aria-tool="${escAttr(tool.name)}" data-i18n-aria-server="${escAttr(tool.server)}" aria-label="${escAttr(t('upstreams.tool_search_aria').replace('{tool}', tool.name).replace('{server}', tool.server))}">
        <span class="switch-slider"></span>
      </label>
    `;
    card.querySelector('.tool-name').textContent = tool.name;
    card.querySelector('.badge-transport').textContent = tool.server;
    // Direkter Tool-Toggle: aktiv (checked) / deaktiviert
    const toggle = card.querySelector('.mcpp-tool-toggle');
    // Barrierefreiheit (Q5): zugänglicher Name mit Tool- und Servernamen
    // (aria-label steht bereits im Markup; hier nur konsistent halten).
    toggle.setAttribute('aria-label', t('upstreams.tool_active_aria').replace('{tool}', tool.name).replace('{server}', tool.server));
    toggle.addEventListener('click', async (e) => {
      e.stopPropagation();
      const current = _mcpProfileByName(name);
      if (!current) return;
      const newStates = { ...(current.tool_states || {}) };
      newStates[key] = toggle.checked ? 'active' : 'disabled';
      try {
        await api('/api/mcp-profiles/' + encodeURIComponent(name), {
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
        await loadMcpProfiles();
      } catch (err) { notifyError(t('common.error') + ': ' + err.message); }
    });
    // 2. Toggle: nur über Suche verfügbar (search_only)
    const searchToggle = card.querySelector('.mcpp-tool-search-toggle');
    // Barrierefreiheit (Q5): zugänglicher Name mit Tool- und Servernamen
    // (aria-label steht bereits im Markup; hier nur konsistent halten).
    searchToggle.setAttribute('aria-label', t('upstreams.tool_search_aria').replace('{tool}', tool.name).replace('{server}', tool.server));
    searchToggle.addEventListener('click', async (e) => {
      e.stopPropagation();
      const current = _mcpProfileByName(name);
      if (!current) return;
      const newStates = { ...(current.tool_states || {}) };
      newStates[key] = searchToggle.checked ? 'search' : 'active';
      try {
        await api('/api/mcp-profiles/' + encodeURIComponent(name), {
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
        await loadMcpProfiles();
      } catch (err) { notifyError(t('common.error') + ': ' + err.message); }
    });
    // Klick auf die Box klappt das Tool auf/zu (Details: description, schema).
    // Toggles (label.switch) und ihre Inputs sind ausgeschlossen — sonst
    // würde ein Toggle-Klick zusätzlich die Box auf-/zuklappen.
    // Barrierefreiheit (Q5): Card ist bedienbar (tabindex + Enter/Space),
    // aber NICHT role="button", da sie interaktive Kinder hat (axe: nested-interactive).
    card.setAttribute('tabindex', '0');
    card.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' || e.key === ' ' || e.key === 'Spacebar') {
        e.preventDefault();
        if (e.target.closest('.switch') || e.target.closest('input')) return;
        _expandedNavpTool = (_expandedNavpTool === key) ? null : key;
        renderMcpProfileTools(name, np);
      }
    });
    card.addEventListener('click', (e) => {
      if (e.target.closest('.switch') || e.target.closest('input')) return;
      _expandedNavpTool = (_expandedNavpTool === key) ? null : key;
      renderMcpProfileTools(name, np);
    });
    list.appendChild(card);
    // Aufgeklappt: Detail-Bereich (description + schema)
    if (expanded) {
      const detail = document.createElement('div');
      detail.className = 'tool-expanded-detail';
      const desc = tool.description || '';
      const schema = tool.schema ? JSON.stringify(tool.schema, null, 2) : '';
      detail.innerHTML = `
        ${desc ? `<div class="tool-detail-kv"><strong data-i18n="upstreams.description_label">${escHtml(t('upstreams.description_label'))}</strong> ${escHtml(desc)}</div>` : ''}
        ${schema ? `<pre class="tool-detail-schema">${escHtml(schema)}</pre>` : ''}
      `;
      detail.addEventListener('click', (e) => e.stopPropagation());
      list.appendChild(detail);
    }
  });
  if (!allTools.length) list.innerHTML = `<p class="small-text">${escHtml(t('mcp_profile.no_upstreams'))}</p>`;
  // Pagination-Container (wie System -> Tool-Server)
  const pagContainer = document.getElementById('mcpp-tools-pagination-' + name);
  if (pagContainer) {
    renderPagination(pagContainer, total, _mcppToolsPage, _mcppToolsPerPage, (p) => {
      _mcppToolsPage = p;
      renderMcpProfileTools(name, np);
    }, (n) => {
      _mcppToolsPerPage = n;
      _mcppToolsPage = 1;
      renderMcpProfileTools(name, np);
    });
  }
}

function renderMcpProfilePrompts(name, np) {
  const list = document.getElementById('mcpp-prompts-list-' + name);
  if (!list) return;
  list.innerHTML = '';
  let items = (_promptsData.prompts || []).filter(p => np.upstreams.includes(p.server));
  const q = _mcppSearch('prompts');
  if (q) items = items.filter(p => (p.name || '').toLowerCase().includes(q) || (p.description || '').toLowerCase().includes(q));
  const srvFilter = _mcppServerFilter(name);
  if (srvFilter) items = items.filter(p => p.server === srvFilter);
  items.sort((a, b) => a.name.localeCompare(b.name));
  // Pagination (wie System -> Tool-Server)
  const total = items.length;
  const totalPages = Math.ceil(total / _mcppPromptsPerPage) || 1;
  if (_mcppPromptsPage > totalPages) _mcppPromptsPage = totalPages;
  const start = (_mcppPromptsPage - 1) * _mcppPromptsPerPage;
  const pageItems = items.slice(start, start + _mcppPromptsPerPage);
  pageItems.forEach(p => {
    const card = document.createElement('div');
    card.className = 'tool-card';
    card.innerHTML = `<span class="tool-icon">${iconSvg('i-prompt')}</span><span class="tool-name"></span><span class="badge-transport"></span>`;
    card.querySelector('.tool-name').textContent = p.name;
    card.querySelector('.badge-transport').textContent = p.server;
    // Barrierefreiheit (Q5): role="button" + tabindex + Enter/Space.
    makeKeyboardClickable(card, () => {});
    list.appendChild(card);
  });
  if (!items.length) list.innerHTML = '<p class="small-text">' + escHtml(t('lists.no_prompts')) + '</p>';
  // Pagination-Container (wie System -> Tool-Server)
  const pagContainer = document.getElementById('mcpp-prompts-pagination-' + name);
  if (pagContainer) {
    renderPagination(pagContainer, total, _mcppPromptsPage, _mcppPromptsPerPage, (p) => {
      _mcppPromptsPage = p;
      renderMcpProfilePrompts(name, np);
    }, (n) => {
      _mcppPromptsPerPage = n;
      _mcppPromptsPage = 1;
      renderMcpProfilePrompts(name, np);
    });
  }
}

function renderMcpProfileResources(name, np) {
  const list = document.getElementById('mcpp-resources-list-' + name);
  if (!list) return;
  list.innerHTML = '';
  let items = (_promptsData.resources || []).filter(r => np.upstreams.includes(r.server));
  const q = _mcppSearch('resources');
  if (q) items = items.filter(r => (r.name || '').toLowerCase().includes(q) || (r.uri || '').toLowerCase().includes(q));
  const srvFilter = _mcppServerFilter(name);
  if (srvFilter) items = items.filter(r => r.server === srvFilter);
  items.sort((a, b) => a.name.localeCompare(b.name));
  // Pagination (wie System -> Tool-Server)
  const total = items.length;
  const totalPages = Math.ceil(total / _mcppResourcesPerPage) || 1;
  if (_mcppResourcesPage > totalPages) _mcppResourcesPage = totalPages;
  const start = (_mcppResourcesPage - 1) * _mcppResourcesPerPage;
  const pageItems = items.slice(start, start + _mcppResourcesPerPage);
  pageItems.forEach(r => {
    const card = document.createElement('div');
    card.className = 'tool-card';
    card.innerHTML = `<span class="tool-icon">${iconSvg('i-resource')}</span><span class="tool-name"></span><span class="badge-transport"></span>`;
    card.querySelector('.tool-name').textContent = r.name;
    card.querySelector('.badge-transport').textContent = r.server;
    // Barrierefreiheit (Q5): role="button" + tabindex + Enter/Space.
    makeKeyboardClickable(card, () => {});
    list.appendChild(card);
  });
  if (!items.length) list.innerHTML = '<p class="small-text">' + escHtml(t('lists.no_resources')) + '</p>';
  // Pagination-Container (wie System -> Tool-Server)
  const pagContainer = document.getElementById('mcpp-resources-pagination-' + name);
  if (pagContainer) {
    renderPagination(pagContainer, total, _mcppResourcesPage, _mcppResourcesPerPage, (p) => {
      _mcppResourcesPage = p;
      renderMcpProfileResources(name, np);
    }, (n) => {
      _mcppResourcesPerPage = n;
      _mcppResourcesPage = 1;
      renderMcpProfileResources(name, np);
    });
  }
}

// Overrides laden (für die Nav-Profil-Overrides-Liste)
let _overridesData = [];

async function loadOverrides() {
  try {
    const res = await api('/api/agent/tool-overrides');
    _overridesData = res.overrides || [];
    if (_activeMcpProfile) renderMcpProfileOverrides(_activeMcpProfile, _mcpProfileByName(_activeMcpProfile));
  } catch (e) {
    console.error('Fehler beim Laden der Overrides:', e);
  }
}

function renderMcpProfileOverrides(name, np) {
  const list = document.getElementById('mcpp-overrides-list-' + name);
  if (!list) return;
  list.innerHTML = '';
  // Tool-Liste im tool-list-Container (gap zwischen den Boxen, wie Server/Tools)
  list.className = 'tool-list';
  let items = _overridesData.filter(o => np.upstreams.includes(o.upstream));
  const q = _mcppSearch('overrides');
  if (q) items = items.filter(o => (o.tool_name || '').toLowerCase().includes(q) || (o.description || '').toLowerCase().includes(q));
  const srvFilter = _mcppServerFilter(name);
  if (srvFilter) items = items.filter(o => o.upstream === srvFilter);
  // Pagination (wie System -> Tool-Server)
  const total = items.length;
  const totalPages = Math.ceil(total / _mcppOverridesPerPage) || 1;
  if (_mcppOverridesPage > totalPages) _mcppOverridesPage = totalPages;
  const start = (_mcppOverridesPage - 1) * _mcppOverridesPerPage;
  const pageItems = items.slice(start, start + _mcppOverridesPerPage);
  pageItems.forEach(o => {
    const card = document.createElement('div');
    card.className = 'tool-card';
    card.innerHTML = `<span class="tool-icon">${iconSvg('i-tool')}</span><span class="tool-name"></span><span class="badge-transport"></span>`;
    card.querySelector('.tool-name').textContent = o.tool_name;
    card.querySelector('.badge-transport').textContent = o.upstream;
    // Barrierefreiheit (Q5): role="button" + tabindex + Enter/Space.
    makeKeyboardClickable(card, () => {});
    list.appendChild(card);
  });
  if (!items.length) list.innerHTML = `<p class="small-text">${escHtml(t('overrides.no_overrides'))}</p>`;
  // Pagination-Container (wie System -> Tool-Server)
  const pagContainer = document.getElementById('mcpp-overrides-pagination-' + name);
  if (pagContainer) {
    renderPagination(pagContainer, total, _mcppOverridesPage, _mcppOverridesPerPage, (p) => {
      _mcppOverridesPage = p;
      renderMcpProfileOverrides(name, np);
    }, (n) => {
      _mcppOverridesPerPage = n;
      _mcppOverridesPage = 1;
      renderMcpProfileOverrides(name, np);
    });
  }
}

// Vorschläge (Proposals) laden + rendern — zweite Box unter Overrides
let _proposalsData = [];

async function loadProposals() {
  try {
    const res = await api('/api/agent/proposals?limit=100');
    _proposalsData = res.items || [];
    if (_activeMcpProfile) renderMcpProfileProposals(_activeMcpProfile, _mcpProfileByName(_activeMcpProfile));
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

function renderMcpProfileProposals(name, np) {
  const list = document.getElementById('mcpp-proposals-list-' + name);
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
  const q = _mcppSearch('proposals');
  if (q) items = items.filter(p =>
    (p.target || '').toLowerCase().includes(q) ||
    (p.rationale || '').toLowerCase().includes(q) ||
    (p.proposed || '').toLowerCase().includes(q));
  // Server-Filter (eigener Dropdown in der Proposals-Box, leer = alle)
  const srvFilter = _mcppServerFilter('proposals', name);
  if (srvFilter) items = items.filter(p => toolUpstreams[_proposalToolName(p.target)] === srvFilter);
  // Pagination (wie System -> Tool-Server)
  const total = items.length;
  const totalPages = Math.ceil(total / _mcppProposalsPerPage) || 1;
  if (_mcppProposalsPage > totalPages) _mcppProposalsPage = totalPages;
  const start = (_mcppProposalsPage - 1) * _mcppProposalsPerPage;
  const pageItems = items.slice(start, start + _mcppProposalsPerPage);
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
    // Barrierefreiheit (Q5): role="button" + tabindex + Enter/Space.
    makeKeyboardClickable(card, () => {});
    list.appendChild(card);
  });
  if (!items.length) list.innerHTML = `<p class="small-text">${escHtml(t('overrides.no_proposals'))}</p>`;
  // Pagination-Container (wie System -> Tool-Server)
  const pagContainer = document.getElementById('mcpp-proposals-pagination-' + name);
  if (pagContainer) {
    renderPagination(pagContainer, total, _mcppProposalsPage, _mcppProposalsPerPage, (p) => {
      _mcppProposalsPage = p;
      renderMcpProfileProposals(name, np);
    }, (n) => {
      _mcppProposalsPerPage = n;
      _mcppProposalsPage = 1;
      renderMcpProfileProposals(name, np);
    });
  }
}

// Logs: nur Logs der gewählten Server (Audit-Log, server-Filter je Profil)
let _mcppLogPage = 1;
let _mcppLogPerPage = 25;

async function loadMcpProfileLogs(name) {
  const np = _mcpProfileByName(name);
  if (!np) return;
  try {
    const params = new URLSearchParams();
    params.set('limit', _mcppLogPerPage);
    params.set('offset', (_mcppLogPage - 1) * _mcppLogPerPage);
    const levelEl = document.getElementById('mcpp-log-level-' + name);
    if (levelEl && levelEl.value) params.set('level', levelEl.value);
    const searchEl = document.getElementById('mcpp-log-search-' + name);
    if (searchEl && searchEl.value) params.set('query', searchEl.value.trim());
    // Server-Filter: nur die Upstreams des Profils (partial match je Server)
    const resp = await fetch('/api/audit?' + params.toString());
    if (!resp.ok) throw new Error('Audit-API fehlgeschlagen');
    const data = await resp.json();
    // Client-seitig auf Profil-Server filtern (API filtert nur einen Server)
    let filtered = (data.entries || []).filter(e => np.upstreams.includes(e.upstream));
    // Server-Filter-Dropdown (leer = alle)
    const srvFilter = _mcppServerFilter(name);
    if (srvFilter) filtered = filtered.filter(e => e.upstream === srvFilter);
    renderMcpProfileLogsTable(name, { entries: filtered, total: filtered.length });
  } catch (e) {
    console.error('loadMcpProfileLogs fehlgeschlagen:', e.message);
  }
}

function renderMcpProfileLogsTable(name, data) {
  const tbody = document.getElementById('mcpp-log-tbody-' + name);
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
  const pagContainer = document.getElementById('mcpp-log-pagination-' + name);
  if (pagContainer) {
    renderPagination(pagContainer, data.total || 0, _mcppLogPage, _mcppLogPerPage, (p) => {
      _mcppLogPage = p;
      loadMcpProfileLogs(name);
    }, (n) => {
      _mcppLogPerPage = n;
      _mcppLogPage = 1;
      loadMcpProfileLogs(name);
    });
  }
}

