// =========================================================================
// Chat: Chat-Client, Sichtbarkeit, Nachrichten-Rendering, Versand (C2-Modularisierung von app.js — reine Code-Verschiebung).
// =========================================================================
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
    if (_activeMcpProfile) body.mcp_profile = _activeMcpProfile;
    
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