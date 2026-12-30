// =========================================================================
// Agent/LLM: Assistent-Formular, LLM-Profile, Skills, Agent-Settings (C2-Modularisierung von app.js — reine Code-Verschiebung).
// =========================================================================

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
    headerBtn.setAttribute('data-i18n-aria', 'settings_page.save');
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

// Statistik-Seiten neu rendern (nach loadStats)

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
    renderMcpProfiles();
    renderMcpProfilePages();
    updateHomeStepStatus();
    // Aktive Profil-Seite nach dem Re-Render wieder aktivieren
    // (renderMcpProfilePages ersetzt die Seiten und verliert damit
    // den active-Zustand).
    try {
      const saved = localStorage.getItem('activeTab');
      if (saved && (saved.startsWith('mcpprofile:') || saved.startsWith('stats:'))) {
        const name = saved.split(':')[1];
        if (_mcpProfiles.some(p => p.name === name)) activateTab(saved);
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
    notifyError(t('common.error') + ': ' + e.message);
  }
}

// Kurzfassung der Limits eines Profils fuer die Profilliste.
// Strukturiert (Badge-Elemente) statt nur als Text — die Werte werden
// als Labels/Badges gerendert, damit sie in der LLM-Konfiguration
// sichtbar sind (nicht nur als Fließtext). Jeder Badge ist ein
// Button, der das Edit-Formular des Profils öffnet (konfigurierbar).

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
    notify('✓ ' + t('settings_page.agent_settings_saved'));
    loadAgentSettings();
  } catch (e) { notifyError(t('common.error') + ': ' + e.message); }
}

// Agent-Buttons verdrahten (null-sicher)
const _saveAgentBtn = document.getElementById('save-agent-settings-btn');
if (_saveAgentBtn) _saveAgentBtn.addEventListener('click', saveAgentSettings);
const _addLlmBtn = document.getElementById('add-llm-profile-btn');
if (_addLlmBtn) _addLlmBtn.addEventListener('click', () => showLlmProfileModal(null));
// System → Tool-Server: Neuen Toolserver anlegen (Modal)
const _addUpBtn = document.getElementById('add-upstream-btn');
if (_addUpBtn) _addUpBtn.addEventListener('click', () => showAddModal());
