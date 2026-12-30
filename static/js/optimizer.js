// =========================================================================
// Optimizer: Optimizer-Panel, Konfiguration, Analyse, Polling (C2-Modularisierung von app.js — reine Code-Verschiebung).
// =========================================================================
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
    // Nav-Profile (Navigation + LLM-Zuordnung) statt App-Profile
    const res = await api('/api/mcp-profiles');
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
    
    // Server aus den Upstreams des Nav-Profils (Allowlist)
    const allowedUpstreams = profile.upstreams || [];
    const serverOptions = allUpstreams
      .filter(u => u.enabled && allowedUpstreams.includes(u.name))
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
  
  // Skills laden (vom Skill-Server des Profils; ohne Profil keine Anfrage)
  async function loadSkillsForProfile(profileName) {
    if (!profileName) {
      skillMultiSelect.setOptions([]);
      return;
    }
    
    const profile = profiles.find(p => p.name === profileName);
    if (!profile || !profile.skill_server) {
      skillMultiSelect.setOptions([]);
      return;
    }
    
    const skillServer = profile.skill_server;
    try {
      const res = await api(`/api/skills-server/${encodeURIComponent(skillServer)}/skills`);
      const skills = res.skills || [];
      const skillOptions = skills.map(s => ({ value: s.name, label: `${s.name} — ${s.description}` }));
      skillMultiSelect.setOptions(skillOptions);
    } catch (e) {
      // Ignorieren
    }
  }
  
  // Skills initial laden (falls Profil bereits gewählt)
  if (profileSelect.value) {
    await loadSkillsForProfile(profileSelect.value);
  } else {
    skillMultiSelect.setOptions([]);
  }
  
  // Profil-Aenderungen: Server, Tools und Skills aktualisieren
  profileSelect.addEventListener('change', () => {
    const profileName = profileSelect.value;
    loadServersAndToolsForProfile(profileName);
    loadSkillsForProfile(profileName);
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
        <input type="checkbox" ${selected.has(opt.value) ? 'checked' : ''} aria-label="${escAttr(opt.label)}">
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
        <button type="button" class="optimizer-tag-remove" data-value="${escAttr(value)}" data-i18n-aria="optimizer.tag_remove_aria" data-i18n-aria-name="${escAttr(value)}" aria-label="${escAttr(t('optimizer.tag_remove_aria').replace('{value}', value))}">×</button>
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
    // Dynamisch erzeugte Elemente: Übersetzungen anwenden
    updateUILanguage();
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
  const requestParts = [t('settings_page.chat_analysis_label') + ' ' + (analysisSelect.options[analysisSelect.selectedIndex]?.textContent || analysisType)];
  if (profile) requestParts.push(t('settings_page.chat_profile_label') + ' ' + profile);
  if (server) requestParts.push(t('settings_page.chat_server_label') + ' ' + server);
  if (tool) requestParts.push(t('settings_page.chat_tool_label') + ' ' + tool);
  if (skill) requestParts.push(t('settings_page.chat_skill_label') + ' ' + skill);
  if (extra) requestParts.push(t('settings_page.chat_extra_label') + ' ' + extra);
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
    if (_activeMcpProfile) body.mcp_profile = _activeMcpProfile;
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
