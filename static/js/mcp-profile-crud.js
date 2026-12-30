// =========================================================================
// Nav-Profile CRUD: Modal zum Anlegen/Bearbeiten und Loeschen (C2-Modularisierung von app.js — reine Code-Verschiebung).
// =========================================================================
// Nav-Profil CRUD (Modal)
// Verfügbare Icons für Nav-Profile (Symbol-IDs aus dem Sprite).
// Nur Icons, die NICHT bereits in der Navigation/sonstige UI verwendet werden.
const MCP_PROFILE_ICONS = ['i-star', 'i-heart', 'i-bolt', 'i-bell', 'i-flag',
  'i-book', 'i-calendar', 'i-clock', 'i-globe', 'i-tag', 'i-briefcase',
  'i-camera', 'i-music', 'i-rocket', 'i-shield', 'i-cloud', 'i-bulb', 'i-target'];

function showMcpProfileModal(profile) {
  const isNew = !profile;
  const ups = [...(_allUpstreams || [])].sort((a, b) => a.name.localeCompare(b.name));
  // Default: erstes Icon aus der Auswahl (alle Picker-Icons sind Auswahl-Icons)
  const curIcon = profile && profile.icon && MCP_PROFILE_ICONS.includes(profile.icon)
    ? profile.icon : MCP_PROFILE_ICONS[0];
  // Barrierefreiheit (Q5): Icon-Auswahl als Radiogruppe (role="radiogroup",
  // role="radio" + aria-checked, Pfeiltasten bedienbar).
  const iconOpts = MCP_PROFILE_ICONS.map(id =>
    `<button type="button" class="mcpp-icon-opt${id === curIcon ? ' selected' : ''}" data-icon="${escAttr(id)}" role="radio" aria-checked="${id === curIcon ? 'true' : 'false'}" tabindex="${id === curIcon ? '0' : '-1'}" title="${escAttr(id)}" aria-label="${escAttr(id)}">${iconSvg(id)}</button>`).join('');
  const bodyHtml = `
    <label for="mcpp-name">${escHtml(t('mcp_profile.name'))}:</label>
    <input id="mcpp-name" type="text" maxlength="20" value="${escAttr(profile ? profile.name : '')}" ${isNew ? '' : 'readonly'} data-i18n-placeholder="mcp_profile.placeholder_name" placeholder="${escAttr(t('mcp_profile.placeholder_name'))}">
    ${profile && profile.is_default ? `<p class="small-text">${escHtml(t('mcp_profile.default_profile_hint'))}</p>` : ''}
    <label for="mcpp-description">${escHtml(t('mcp_profile.description'))}:</label>
    <input id="mcpp-description" type="text" maxlength="200" value="${escAttr(profile ? (profile.description || '') : '')}" data-i18n-placeholder="mcp_profile.description_placeholder" placeholder="${escAttr(t('mcp_profile.description_placeholder'))}">
    <span class="icon-picker-label" id="mcpp-icon-label">${escHtml(t('mcp_profile.icon'))}:</span>
    <div id="mcpp-icon-picker" class="mcpp-icon-picker" role="radiogroup" aria-labelledby="mcpp-icon-label">${iconOpts}</div>
    <span class="icon-picker-label" id="mcpp-upstreams-label">${escHtml(t('mcp_profile.upstreams'))}:</span>
    <div id="mcpp-upstreams-checks" role="group" aria-labelledby="mcpp-upstreams-label">
      ${ups.map(u => `<label class="checkbox-label"><input type="checkbox" data-mcpp-up="${escAttr(u.name)}" ${profile && profile.upstreams.includes(u.name) ? 'checked' : ''}> ${escHtml(u.name)}</label>`).join('')}
    </div>
    <span class="form-row-label" id="mcpp-permissions-label">${escHtml(t('mcp_profile.permissions'))}:</span>
    <label for="mcpp-allow">${escHtml(t('mcp_profile.allow'))}:</label>
    <input id="mcpp-allow" type="text" value="${escAttr(profile ? (profile.allow || []).join(', ') : '')}" placeholder="${escAttr(t('mcp_profile.allow_hint'))}">
    <label for="mcpp-deny">${escHtml(t('mcp_profile.deny'))}:</label>
    <input id="mcpp-deny" type="text" value="${escAttr(profile ? (profile.deny || []).join(', ') : '')}" placeholder="${escAttr(t('mcp_profile.deny_hint'))}">
    <label class="checkbox-label"><input type="checkbox" id="mcpp-deny-all" ${profile && profile.deny_all ? 'checked' : ''}> ${escHtml(t('mcp_profile.deny_all'))}</label>
    <p class="small-text">${escHtml(t('mcp_profile.deny_all_hint'))}</p>
    <label for="mcpp-skill-server">${escHtml(t('mcp_profile.skill_server'))}:</label>
    <select id="mcpp-skill-server">
      <option value="">— ${escHtml(t('mcp_profile.skill_server_none'))} —</option>
      ${ups.map(u => `<option value="${escAttr(u.name)}" ${profile && profile.skill_server === u.name ? 'selected' : ''}>${escHtml(u.name)}</option>`).join('')}
    </select>
    <p class="small-text">${escHtml(t('mcp_profile.skill_server_hint'))}</p>
    <label for="mcpp-system-prompt">${escHtml(t('mcp_profile.system_prompt'))}:</label>
    <textarea id="mcpp-system-prompt" rows="4" placeholder="${escAttr(t('mcp_profile.system_prompt_placeholder'))}">${escHtml(profile ? (profile.system_prompt || '') : '')}</textarea>` +
    // Verbindungs-Sektion: nur im Bearbeiten-Modus (Token vorhanden)
    // Barrierefreiheit (Q5): Beschriftung ohne Steuerelement = span.
    (!isNew ? `
    <span class="form-row-label">${escHtml(t('mcp_profile.connection'))}:</span>
    <div class="mcpp-connection">
      <div class="mcpp-token-row">
        <code id="mcpp-token-masked">${escHtml(profile.token_masked || '')}</code>
        <button type="button" class="icon-btn" id="mcpp-token-eye" title="${escAttr(t('mcp_profile.show_token'))}" aria-label="${escAttr(t('mcp_profile.show_token_aria').replace('{name}', profile.name))}">${iconSvg('i-eye')}</button>
        <button type="button" class="icon-btn" id="mcpp-token-regen" title="${escAttr(t('mcp_profile.new_token'))}" aria-label="${escAttr(t('mcp_profile.new_token_aria').replace('{name}', profile.name))}">${iconSvg('i-refresh')}</button>
      </div>
      <div class="mcpp-url-row">
        <code id="mcpp-url-display">${escHtml(location.origin)}/mcp/…</code>
        <button type="button" class="icon-btn" id="mcpp-url-copy" title="${escAttr(t('profiles.copy_url'))}" aria-label="${escAttr(t('profiles.copy_url_aria').replace('{name}', profile.name))}">${iconSvg('i-copy')}</button>
      </div>
    </div>` : '');
  const prevFocus = document.activeElement;
  const m = openModal({
    title: isNew ? t('mcp_profile.add') : t('mcp_profile.edit'),
    bodyHtml,
    buttons: [
      { label: t('settings_page.save'), primary: true, onClick: async () => {
        const name = document.getElementById('mcpp-name').value.trim();
        if (!name) { notifyError(t('common.name_required')); return; }
        if (name.length > 20) { notifyError(t('mcp_profile.name_too_long')); return; }
        const upstreams = [...document.querySelectorAll('#mcpp-upstreams-checks input[data-mcpp-up]:checked')].map(cb => cb.dataset.mcppUp);
        // Icon-Picker im Modal-Body suchen (nicht über geschlossene Variable,
        // sonst ReferenceError beim Speichern → leere Seite).
        const picker = m.body.querySelector('#mcpp-icon-picker');
        const selIcon = picker ? picker.querySelector('.mcpp-icon-opt.selected') : null;
        const payload = {
          upstreams,
          description: document.getElementById('mcpp-description').value,
          icon: selIcon ? selIcon.dataset.icon : 'i-profile',
          allow: document.getElementById('mcpp-allow').value.split(',').map(s => s.trim()).filter(Boolean),
          deny: document.getElementById('mcpp-deny').value.split(',').map(s => s.trim()).filter(Boolean),
          deny_all: document.getElementById('mcpp-deny-all').checked,
          system_prompt: document.getElementById('mcpp-system-prompt').value,
          skill_server: document.getElementById('mcpp-skill-server').value,
          // Bestehende Modell-Zuordnungen beibehalten (keine Auswahl mehr im Formular)
          chat_profile_id: profile ? profile.chat_profile_id : null,
          analysis_profile_id: profile ? profile.analysis_profile_id : null,
        };
        try {
          let createdToken = null;
          if (isNew) {
            payload.name = name;
            const res = await api('/api/mcp-profiles', { method: 'POST', body: JSON.stringify(payload) });
            createdToken = res && res.token ? res.token : null;
          } else {
            await api('/api/mcp-profiles/' + encodeURIComponent(profile.name), { method: 'PUT', body: JSON.stringify(payload) });
          }
          m.close(true);
          await loadMcpProfiles();
          // Token einmalig anzeigen (nur beim Anlegen)
          if (createdToken) {
            showTokenModal(t('mcp_profile.token_created_title'), createdToken, 'mcpp-token-display');
          }
          // Aktive Profil-Seite nach dem Re-Render wieder aktivieren
          // (renderMcpProfilePages ersetzt die Seiten und verliert damit
          // den active-Zustand — sonst bleibt die Seite leer).
          if (_activeMcpProfile && _mcpProfiles.some(p => p.name === _activeMcpProfile)) {
            activateTab('mcpprofile:' + _activeMcpProfile);
          }
          notify('✓ ' + t('profiles.saved'));
        } catch (e) { notifyError(t('common.error') + ': ' + e.message); }
      } },
      { label: t('chat.cancel'), onClick: () => m.close(false) },
    ],
    onClose: () => { if (prevFocus && prevFocus.focus) prevFocus.focus(); },
  });
  // Icon-Auswahl: Klick wählt das Symbol (Radio-Verhalten).
  // Listener erst NACH openModal (Element existiert dann im DOM).
  // Barrierefreiheit (Q5): Pfeiltasten/Home/End wählen das Icon (Radio).
  const iconPicker = m.body.querySelector('#mcpp-icon-picker');
  if (iconPicker) {
    const selectIcon = (btn) => {
      iconPicker.querySelectorAll('.mcpp-icon-opt').forEach(b => {
        b.classList.remove('selected');
        b.setAttribute('aria-checked', 'false');
        b.setAttribute('tabindex', '-1');
      });
      btn.classList.add('selected');
      btn.setAttribute('aria-checked', 'true');
      btn.setAttribute('tabindex', '0');
    };
    iconPicker.addEventListener('click', (e) => {
      const btn = e.target.closest('.mcpp-icon-opt');
      if (!btn) return;
      selectIcon(btn);
    });
    iconPicker.addEventListener('keydown', (e) => {
      const btns = [...iconPicker.querySelectorAll('.mcpp-icon-opt')];
      const idx = btns.indexOf(document.activeElement);
      if (idx === -1) return;
      let next = null;
      if (e.key === 'ArrowRight' || e.key === 'ArrowDown') next = (idx + 1) % btns.length;
      else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') next = (idx - 1 + btns.length) % btns.length;
      else if (e.key === 'Home') next = 0;
      else if (e.key === 'End') next = btns.length - 1;
      if (next !== null) {
        e.preventDefault();
        selectIcon(btns[next]);
        btns[next].focus();
      }
    });
  }
  // Verbindungs-Sektion (nur Edit-Modus): Token anzeigen/verbergen,
  // Verbindungs-URL laden und kopieren, Token neu erzeugen.
  if (!isNew && profile) {
    const eyeBtn = m.body.querySelector('#mcpp-token-eye');
    const tokenEl = m.body.querySelector('#mcpp-token-masked');
    const urlEl = m.body.querySelector('#mcpp-url-display');
    const copyBtn = m.body.querySelector('#mcpp-url-copy');
    const regenBtn = m.body.querySelector('#mcpp-token-regen');
    let _mcppTokenPlain = null;
    if (eyeBtn && tokenEl) {
      eyeBtn.addEventListener('click', async () => {
        if (_mcppTokenPlain === null) {
          try {
            const res = await api('/api/mcp-profiles/' + encodeURIComponent(profile.name) + '/token');
            _mcppTokenPlain = res.token || '';
          } catch (e) { _mcppTokenPlain = ''; }
        }
        if (_mcppTokenPlain) {
          tokenEl.textContent = _mcppTokenPlain;
          eyeBtn.innerHTML = iconSvg('i-eye-off');
          if (urlEl) urlEl.textContent = location.origin + '/mcp/' + _mcppTokenPlain;
        }
      });
    }
    if (copyBtn) {
      copyBtn.addEventListener('click', () => {
        const url = urlEl ? urlEl.textContent : '';
        if (url && url.endsWith('/mcp/…')) { notifyError(t('mcp_profile.no_token')); return; }
        copyMcpUrl(url);
      });
    }
    if (regenBtn) {
      regenBtn.addEventListener('click', async () => {
        const ok = await showConfirm(t('mcp_profile.new_token_confirm').replace('{name}', profile.name));
        if (!ok) return;
        try {
          const res = await api('/api/mcp-profiles/' + encodeURIComponent(profile.name) + '/regenerate-token', { method: 'POST', headers: { 'Origin': location.origin } });
          m.close(false);
          await loadMcpProfiles();
          showTokenModal(t('mcp_profile.new_token'), res.token, 'mcpp-token-display');
        } catch (e) { notifyError(t('common.error') + ': ' + e.message); }
      });
    }
    // URL asynchron mit dem echten Token füllen (falls vorhanden)
    if (urlEl && profile.has_token) {
      api('/api/mcp-profiles/' + encodeURIComponent(profile.name) + '/token')
        .then(res => { if (res && res.token) urlEl.textContent = location.origin + '/mcp/' + res.token; })
        .catch(() => {});
    }
  }
}

async function deleteMcpProfile(name) {
  // Warnhinweis-Popup mit Bestaetigung (showConfirm liefert true/false)
  const ok = await showConfirm(t('mcp_profile.delete_confirm').replace('{name}', name));
  if (!ok) return;
  try {
    await api('/api/mcp-profiles/' + encodeURIComponent(name), { method: 'DELETE' });
    if (_activeMcpProfile === name) { _activeMcpProfile = null; activateTab('home'); }
    await loadMcpProfiles();
    notify('✓ ' + t('profiles.deleted'));
  } catch (e) { notifyError(t('common.error') + ': ' + e.message); }
}

async function copyMcpProfile(name) {
  // Kopier-Dialog: Name eingeben (Schritt 8)
  const newName = await showPrompt(t('mcp_profile.copy_name_prompt').replace('{name}', name), t('mcp_profile.copy_name_placeholder'));
  if (!newName) return;
  try {
    const res = await api('/api/mcp-profiles/' + encodeURIComponent(name) + '/copy', {
      method: 'POST', body: JSON.stringify({ name: newName })
    });
    await loadMcpProfiles();
    // Neues Token einmalig im Klartext anzeigen
    if (res && res.token) {
      showTokenModal(t('mcp_profile.token_created_title'), res.token, 'mcpp-token-display');
    }
    notify('✓ ' + t('profiles.saved'));
  } catch (e) { notifyError(t('common.error') + ': ' + e.message); }
}
