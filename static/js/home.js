// =========================================================================
// Home: Startseite (Server-Liste, Release Notes, Erste Schritte) (C2-Modularisierung von app.js — reine Code-Verschiebung).
// =========================================================================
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
  // Version: nur die Gateway-Version (aus /api/me, GATEWAY_VERSION).
  // Keine zweite Angabe: die Version des ersten Tool-Servers
  // (server_info.version) ist nicht die Gateway-Version und wird
  // nicht als "aktuelle Version" angezeigt.
  const installed = (currentUser && currentUser.version) || '';
  if (installed) {
    const row = document.createElement('div');
    row.className = 'home-server-row';
    const lab = document.createElement('span');
    lab.className = 'home-server-label';
    lab.textContent = t('home.version') + ':';
    row.appendChild(lab);
    const val = document.createElement('span');
    val.className = 'home-server-value';
    val.textContent = installed;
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
      // Barrierefreiheit (Q5): scrollbare Region per Tastatur erreichbar.
      container.setAttribute('tabindex', '0');
      container.setAttribute('role', 'region');
      container.setAttribute('aria-label', t('home.release_notes'));
      const frag = window.MarkdownRender.render(text);
      container.appendChild(frag);
      div.innerHTML = '';
      div.appendChild(container);
    } else {
      // Fallback: vorformatierter Text
      // Barrierefreiheit (Q5): scrollbare Region per Tastatur erreichbar.
      div.innerHTML = `<pre class="release-notes-content" tabindex="0" role="region" aria-label="${escAttr(t('home.release_notes'))}">${escHtml(text)}</pre>`;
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
      } else if (goto === 'mcpprofile') {
        // Nav-Profil-Gruppe aufklappen + erstes Profil öffnen (oder anlegen)
        _expandedMcpProfile = _mcpProfiles[0]?.name || 'x';
        renderMcpProfiles();
        if (_mcpProfiles.length) {
          _activeMcpProfile = _mcpProfiles[0].name;
          activateTab('mcpprofile:' + _mcpProfiles[0].name);
        } else {
          showMcpProfileModal(null);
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
  const profileOk = (_mcpProfiles || []).length > 0;
  set('profile', profileOk);
  // AI Assistent
  const supportOk = !!(currentUser && _agentValues && _agentValues.support_enabled);
  set('support', supportOk);
  const optimizerOk = !!(currentUser && _agentValues && _agentValues.optimizer_enabled);
  set('optimizer', optimizerOk);
  const llmOk = (_llmProfiles || []).length > 0;
  set('llm', llmOk);
  // Systemprompt im Profil: mind. ein Profil mit nicht-leerem Systemprompt
  const syspromptOk = (_mcpProfiles || []).some(p => (p.system_prompt || '').trim().length > 0);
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
