// =========================================================================
// Settings: Tab-Wiederherstellung, Settings, Login, MCP, Token, Keepalive (C2-Modularisierung von app.js — reine Code-Verschiebung).
// =========================================================================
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
  // Nav-Profil-Tab? (mcpprofile:<name>:<subpage> oder stats:<name>).
  // Die Profile werden von loadMcpProfiles() nachgeladen und dann
  // erneut versucht (siehe dort).
  if (saved.startsWith('mcpprofile:') || saved.startsWith('stats:')) {
    loadStats();
    return;
  }
  // Gespeicherter Tab 'profiles' (alter App-Profile-Wizard) existiert
  // nicht mehr — stattdessen zur Startseite.
  if (saved === 'profiles') {
    try { localStorage.setItem('activeTab', 'home'); } catch (e) {}
    activateTab('home');
  } else if (document.querySelector(`.nav-item[data-page="${saved}"]`)) {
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
    // Stdio-Whitelist befüllen
    const stdioCommands = settings.stdio_allowed_commands || [];
    renderStdioCommands(stdioCommands);
    const stdioScriptDir = document.getElementById('set-stdio-script-dir');
    if (stdioScriptDir) stdioScriptDir.value = settings.stdio_script_dir || '';
  } catch (e) {
    console.error('Failed to load settings:', e);
  }
}

// Stdio-Whitelist-Liste rendern
function renderStdioCommands(commands) {
  const list = document.getElementById('stdio-commands-list');
  if (!list) return;
  list.innerHTML = '';
  for (const cmd of commands) {
    const li = document.createElement('li');
    li.className = 'tree-node';
    const code = document.createElement('code');
    code.textContent = cmd;
    li.appendChild(code);
    const btn = document.createElement('button');
    btn.className = 'icon-btn';
    btn.setAttribute('aria-label', t('settings_page.stdio_remove'));
    btn.innerHTML = iconSvg('i-trash');
    btn.addEventListener('click', () => removeStdioCommand(cmd));
    li.appendChild(btn);
    list.appendChild(li);
  }
}

// Stdio-Befehl entfernen (aus der UI-Liste, wird beim Speichern übernommen)
function removeStdioCommand(cmd) {
  const list = document.getElementById('stdio-commands-list');
  if (!list) return;
  for (const li of list.children) {
    const code = li.querySelector('code');
    if (code && code.textContent === cmd) {
      li.remove();
      break;
    }
  }
}

// Stdio-Befehl hinzufügen (zu UI-Liste, wird beim Speichern übernommen)
function addStdioCommand() {
  const input = document.getElementById('set-stdio-command');
  if (!input) return;
  const cmd = input.value.trim();
  if (!cmd) {
    notifyError(t('common.error') + ': ' + t('settings_page.command_empty'));
    return;
  }
  if (!cmd.startsWith('/')) {
    notifyError(t('common.error') + ': ' + t('settings_page.stdio_command_must_be_absolute'));
    return;
  }
  const list = document.getElementById('stdio-commands-list');
  if (!list) return;
  // Duplikat prüfen
  for (const li of list.children) {
    const code = li.querySelector('code');
    if (code && code.textContent === cmd) {
      notifyError(t('common.error') + ': ' + t('settings_page.stdio_command_already_exists'));
      return;
    }
  }
  const li = document.createElement('li');
  li.className = 'tree-node';
  const code = document.createElement('code');
  code.textContent = cmd;
  li.appendChild(code);
  const btn = document.createElement('button');
  btn.className = 'icon-btn';
  btn.setAttribute('aria-label', t('settings_page.stdio_remove'));
  btn.innerHTML = iconSvg('i-trash');
  btn.addEventListener('click', () => removeStdioCommand(cmd));
  li.appendChild(btn);
  list.appendChild(li);
  input.value = '';
}

// Stdio-Einstellungen speichern
async function saveStdioSettings() {
  const list = document.getElementById('stdio-commands-list');
  const scriptDirEl = document.getElementById('set-stdio-script-dir');
  if (!list || !scriptDirEl) {
    notifyError(t('common.error') + ': ' + t('settings_page.stdio_fields_unavailable'));
    return;
  }
  const commands = [];
  for (const li of list.children) {
    const code = li.querySelector('code');
    if (code) commands.push(code.textContent);
  }
  const scriptDir = scriptDirEl.value.trim();
  // Bestätigung mit Warnung
  const ok = await showConfirm(t('settings_page.stdio_confirm'));
  if (!ok) return;
  try {
    await api('/api/settings', { method: 'PUT', body: JSON.stringify({
      stdio_allowed_commands: commands,
      stdio_script_dir: scriptDir,
    }) });
    loadSettings();
    notify('✓ ' + t('settings_page.stdio_saved'));
  } catch (e) {
    notifyError(t('common.error') + ': ' + e.message);
  }
}

async function saveLogin() {
  const pwEl = document.getElementById('set-ui-password');
  const pwRepeatEl = document.getElementById('set-ui-password-repeat');
  if (!pwEl || !pwRepeatEl) {
    notifyError(t('common.error') + ': ' + t('settings_page.password_fields_unavailable'));
    return;
  }
  const pw = pwEl.value;
  const pwRepeat = pwRepeatEl.value;

  if (!pw) {
    notifyError(t('common.enter_password'));
    return;
  }
  if (pw !== pwRepeat) {
    notifyError(t('common.passwords_mismatch'));
    return;
  }
  if (pw.length < 8) {
    notifyError(t('common.password_min_length'));
    return;
  }
  if (!(/[a-z]/.test(pw) && /[A-Z]/.test(pw))) {
    notifyError(t('common.password_case'));
    return;
  }
  if (!/[^A-Za-z0-9]/.test(pw)) {
    notifyError(t('common.password_special'));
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
    notify('✓ ' + t('common.password_changed'));
  } catch (e) {
    notifyError(t('common.error') + ': ' + e.message);
  }
}

async function saveMcpSettings() {
  const trustProxyEl = document.getElementById('set-trust-proxy');
  const allowlistEl = document.getElementById('set-allowlist');
  if (!trustProxyEl || !allowlistEl) {
    notifyError(t('common.error') + ': ' + t('settings_page.mcp_settings_unavailable'));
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
    notify('✓ ' + t('settings_page.mcp_settings_saved'));
  } catch (e) { notifyError(t('common.error') + ': ' + e.message); }
}

// Stdio-Whitelist-Buttons verdrahten (DOMContentLoaded, damit on() aus app.js verfügbar ist)
document.addEventListener('DOMContentLoaded', function() {
  const addBtn = document.getElementById('add-stdio-btn');
  const saveBtn = document.getElementById('save-stdio-btn');
  if (addBtn) addBtn.addEventListener('click', addStdioCommand);
  if (saveBtn) saveBtn.addEventListener('click', saveStdioSettings);
});

// Einheitliches Token-Anzeige-Modal (aria, Escape, Kopieren) — Baustein
function showTokenModal(title, token, inputId) {
  const prevFocus = document.activeElement;
  const mcpUrl = `${location.origin}/mcp/${token || ''}`;
  const m = openModal({
    title: '✓ ' + title,
    bodyHtml: `
      <p class="token-hint">${escHtml(t('profiles.token_hint'))}</p>
      <div class="token-row">
        <input id="${inputId}" value="${escAttr(token)}" readonly>
        <button class="btn" id="token-copy-btn">${escHtml(t('profiles.copy'))}</button>
      </div>
      <div class="token-url-row">
        <code id="token-url-display">${escHtml(mcpUrl)}</code>
        <button class="icon-btn" id="token-url-copy-btn" title="${escAttr(t('profiles.copy_url'))}" aria-label="${escAttr(t('profiles.copy_url'))}">${iconSvg('i-copy')}</button>
      </div>`,
    buttons: [
      { label: t('profiles.close'), primary: true, onClick: () => m.close(null) },
    ],
    onClose: () => { if (prevFocus && prevFocus.focus) prevFocus.focus(); },
  });
  document.getElementById('token-copy-btn').addEventListener('click', function () {
    copyMcpUrl(document.getElementById(inputId).value);
    this.textContent = '✓ ' + t('profiles.copied');
    setTimeout(() => { this.textContent = t('profiles.copy'); }, 2000);
  });
  document.getElementById('token-url-copy-btn').addEventListener('click', function () {
    copyMcpUrl(mcpUrl);
  });
}



async function saveKeepalive() {
  const keepaliveEl = document.getElementById('set-keepalive');
  if (!keepaliveEl) {
    notifyError(t('common.error') + ': ' + t('settings_page.keepalive_field_unavailable'));
    return;
  }
  const val = parseFloat(keepaliveEl.value);
  if (Number.isNaN(val) || val < 5 || val > 600) { notifyError(t('common.error') + ': ' + t('settings_page.keepalive_interval_range')); return; }
  try {
    await api('/api/settings', { method: 'PUT', body: JSON.stringify({ keepalive_interval: val }) });
    loadSettings();
    notify('✓ ' + t('settings_page.keepalive_saved'));
  } catch (e) { notifyError(t('common.error') + ': ' + e.message); }
}

async function saveMetricsToken() {
  const metricsEl = document.getElementById('set-metrics-token');
  if (!metricsEl) {
    notifyError(t('common.error') + ': ' + t('settings_page.metrics_token_field_unavailable'));
    return;
  }
  const tok = metricsEl.value.trim();
  if (!tok) { notifyError(t('settings_page.metrics_token_hint')); return; }
  if (tok.length < 16) { notifyError(t('settings_page.metrics_token_min')); return; }
  try {
    await api('/api/settings', { method: 'PUT', body: JSON.stringify({ metrics_token: tok }) });
    metricsEl.value = '';
    loadSettings();
    notify('✓ ' + t('settings_page.metrics_token_saved'));
  } catch (e) { notifyError(t('common.error') + ': ' + e.message); }
}

async function generateMetricsToken() {
  const tok = Array.from(crypto.getRandomValues(new Uint8Array(24))).map(b => b.toString(16).padStart(2, '0')).join('');
  try {
    await api('/api/settings', { method: 'PUT', body: JSON.stringify({ metrics_token: tok }) });
    const metricsEl2 = document.getElementById('set-metrics-token');
    if (metricsEl2) metricsEl2.value = '';
    loadSettings();
    // Token anzeigen — zum Kopieren (Phase 6.1: einheitliches Modal)
    showTokenModal(t('settings_page.metrics_token_generated'), tok, 'metrics-token-display');
  } catch (e) { notifyError(t('common.error') + ': ' + e.message); }
}
