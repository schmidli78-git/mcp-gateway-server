// First-Run-Setup-Maske (erzwungene Admin-Passwortänderung).
//
// Wird NUR ausgeliefert, wenn der Server must_change_password=true meldet
// (Zustandssteuerung im Backend, /login liefert die Setup-Maske statt der
// normalen Login-Maske). Die Maske ersetzt die normale Login-Maske
// vollständig — kein Overlay, kein Wechsel zur normalen Login-Maske.
//
// Die Passwortänderung läuft über den bestehenden Endpunkt
// PUT /api/users/admin/password (serverseitige Validierung + Hashing).
// Die Maske ist ohne Anmeldung bedienbar: der Endpunkt akzeptiert den
// Initial-Passwort-Login (must_change_password) direkt — der Benutzer
// muss das Einmalpasswort niemals verwenden.
//
// Texte werden aus den Locale-Dateien geladen (Fallback: de).
// Die Sprache ist über ein Select im Header auswählbar und wird in
// localStorage ('lang') gespeichert — dieselbe Quelle wie die Haupt-UI.
(function () {
  'use strict';

  var FALLBACK = {
    title: 'Administrator-Passwort ändern',
    intro: 'Das initiale Passwort des Benutzers "admin" muss geändert werden, bevor Sie auf das Gateway zugreifen können.',
    language: 'Sprache:',
    new_password: 'Neues Passwort:',
    repeat_password: 'Passwort bestätigen:',
    criteria_title: 'Anforderungen:',
    criteria_length: 'Mindestens 8 Zeichen',
    criteria_case: 'Gross- und Kleinschreibung',
    criteria_digit: 'Mindestens 1 Zahl',
    criteria_special: 'Sonderzeichen',
    criteria_ok: 'erfüllt',
    criteria_missing: 'nicht erfüllt',
    match_ok: 'Identisches Passwort',
    match_missing: 'Passwörter stimmen nicht überein',
    submit: 'Passwort ändern',
    err_empty: 'Bitte ein Passwort eingeben.',
    err_short: 'Das Passwort muss mindestens 8 Zeichen haben.',
    err_case: 'Das Passwort muss Gross- und Kleinschreibung enthalten.',
    err_digit: 'Das Passwort muss mindestens eine Zahl enthalten.',
    err_special: 'Das Passwort muss mindestens ein Sonderzeichen enthalten.',
    err_mismatch: 'Die Passwörter stimmen nicht überein.',
    err_change: 'Passwortänderung fehlgeschlagen:'
  };

  var translations = FALLBACK;
  var currentLang = 'de';

  function t(key) {
    var value = translations;
    var keys = key.split('.');
    for (var i = 0; i < keys.length; i++) {
      if (value && typeof value === 'object' && keys[i] in value) {
        value = value[keys[i]];
      } else {
        return FALLBACK[key] || key;
      }
    }
    return (typeof value === 'string') ? value : (FALLBACK[key] || key);
  }

  function loadTranslations(lang) {
    if (!lang) lang = 'de';
    fetch('/locales/' + lang + '.json')
      .then(function (res) {
        if (!res.ok && lang !== 'de') return fetch('/locales/de.json');
        return res;
      })
      .then(function (res) { return res.json(); })
      .then(function (data) {
        // Locale-Dateien nested unter 'setup' — flachen Teil verwenden,
        // damit t('intro') etc. funktioniert (sonst bleibt der deutsche
        // Fallback aktiv, egal welche Sprache gewaehlt wird).
        translations = (data && data.setup) || data || FALLBACK;
        currentLang = lang;
        try { localStorage.setItem('lang', lang); } catch (e) { /* ignorieren */ }
        applyTexts();
      })
      .catch(function () {
        translations = FALLBACK;
        currentLang = lang;
        applyTexts();
      });
  }

  function applyTexts() {
    document.title = 'MCP Gateway – ' + t('title');
    var intro = document.getElementById('setup-intro');
    if (intro) intro.textContent = t('intro');
    var langLabel = document.getElementById('setup-lang-label');
    if (langLabel) langLabel.textContent = t('language');
    var labelNew = document.getElementById('setup-label-new');
    if (labelNew) labelNew.textContent = t('new_password');
    var labelRepeat = document.getElementById('setup-label-repeat');
    if (labelRepeat) labelRepeat.textContent = t('repeat_password');
    var submit = document.getElementById('setup-submit');
    if (submit) submit.textContent = t('submit');
    var langSelect = document.getElementById('setup-lang');
    if (langSelect) langSelect.value = currentLang;
    updateCriteria();
    updateMatch();
  }

  // Kriterien-Prüfung (client-seitig; der Server-Endpunkt prüft dieselben
  // Kriterien beim Submit zusätzlich serverseitig).
  function checkCriteria(pw) {
    return {
      length: pw.length >= 8,
      case: /[a-z]/.test(pw) && /[A-Z]/.test(pw),
      digit: /\d/.test(pw),
      special: /[^A-Za-z0-9]/.test(pw)
    };
  }

  function updateCriteria() {
    var list = document.getElementById('setup-criteria');
    if (!list) return;
    var pwInput = document.getElementById('setup-password');
    var pw = pwInput ? pwInput.value : '';
    var results = checkCriteria(pw);
    var items = [
      { key: 'criteria_length', ok: results.length },
      { key: 'criteria_case', ok: results.case },
      { key: 'criteria_digit', ok: results.digit },
      { key: 'criteria_special', ok: results.special }
    ];
    // Liste neu aufbauen (kein innerHTML — nur textContent)
    list.textContent = '';
    items.forEach(function (item) {
      var li = document.createElement('li');
      li.className = 'setup-criterion ' + (item.ok ? 'ok' : 'missing');
      var icon = document.createElement('span');
      icon.className = 'setup-criterion-icon';
      icon.textContent = item.ok ? '✓' : '✗';
      icon.setAttribute('aria-hidden', 'true');
      var label = document.createElement('span');
      label.textContent = t(item.key);
      var status = document.createElement('span');
      status.className = 'setup-criterion-status';
      status.textContent = item.ok ? t('criteria_ok') : t('criteria_missing');
      li.appendChild(icon);
      li.appendChild(label);
      li.appendChild(status);
      // Screenreader: Zustand mitteilen
      li.setAttribute('aria-label', t(item.key) + ': ' + (item.ok ? t('criteria_ok') : t('criteria_missing')));
      list.appendChild(li);
    });
  }

  // Passwort-Bestätigung: unter dem Feld "Passwort bestätigen" anzeigen,
  // ob die Eingabe identisch ist (nur wenn beide Felder befüllt sind).
  // Gleicher Anzeige-Stil wie die anderen Anforderungen (Icon + Text + Status).
  function updateMatch() {
    var el = document.getElementById('setup-match');
    if (!el) return;
    var pwInput = document.getElementById('setup-password');
    var pwRepeatInput = document.getElementById('setup-password-repeat');
    var pw = pwInput ? pwInput.value : '';
    var pwRepeat = pwRepeatInput ? pwRepeatInput.value : '';
    if (!pw || !pwRepeat) {
      el.style.display = 'none';
      el.textContent = '';
      return;
    }
    var ok = pw === pwRepeat;
    // Struktur wie .setup-criterion: Icon + Label + Status
    el.textContent = '';
    el.className = 'setup-match setup-criterion ' + (ok ? 'ok' : 'missing');
    var icon = document.createElement('span');
    icon.className = 'setup-criterion-icon';
    icon.textContent = ok ? '✓' : '✗';
    icon.setAttribute('aria-hidden', 'true');
    var label = document.createElement('span');
    label.textContent = t(ok ? 'match_ok' : 'match_missing');
    var status = document.createElement('span');
    status.className = 'setup-criterion-status';
    status.textContent = t(ok ? 'criteria_ok' : 'criteria_missing');
    el.appendChild(icon);
    el.appendChild(label);
    el.appendChild(status);
    el.setAttribute('aria-label', t(ok ? 'match_ok' : 'match_missing') + ': ' + (ok ? t('criteria_ok') : t('criteria_missing')));
    el.style.display = 'flex';
  }

  function showErr(msg) {
    var err = document.getElementById('setup-error');
    if (!err) return;
    err.textContent = msg; // nur textContent, kein innerHTML
    err.style.display = 'block';
  }

  function hideErr() {
    var err = document.getElementById('setup-error');
    if (err) err.style.display = 'none';
  }

  function submit() {
    var pwInput = document.getElementById('setup-password');
    var pwRepeatInput = document.getElementById('setup-password-repeat');
    var submitBtn = document.getElementById('setup-submit');
    var pw = pwInput.value;
    var pwRepeat = pwRepeatInput.value;
    hideErr();

    // Client-seitige Vorabprüfung (serverseitig wird zusätzlich validiert)
    if (!pw) { showErr(t('err_empty')); return; }
    var results = checkCriteria(pw);
    if (!results.length) { showErr(t('err_short')); return; }
    if (!results.case) { showErr(t('err_case')); return; }
    if (!results.digit) { showErr(t('err_digit')); return; }
    if (!results.special) { showErr(t('err_special')); return; }
    if (pw !== pwRepeat) { showErr(t('err_mismatch')); return; }

    submitBtn.disabled = true;
    fetch('/api/users/admin/password', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ new_password: pw, confirm_password: pwRepeat })
    })
      .then(function (res) {
        if (res.ok) {
          // Erfolg: der Endpunkt hat den Benutzer direkt mit dem neuen
          // Passwort angemeldet (Auto-Login, Session-Cookie gesetzt).
          // Wir navigieren zur Haupt-UI — kein erneuter Login noetig.
          location.href = '/';
          return null;
        }
        return res.json().catch(function () { return {}; }).then(function (body) {
          submitBtn.disabled = false;
          showErr(t('err_change') + ' ' + (body.detail || body.error || res.statusText));
        });
      })
      .catch(function (e) {
        submitBtn.disabled = false;
        showErr(t('err_change') + ' ' + e.message);
      });
  }

  document.addEventListener('DOMContentLoaded', function () {
    // Sprache: localStorage-Wert (geteilt mit der Haupt-UI), Fallback de
    var lang = 'de';
    try { lang = localStorage.getItem('lang') || 'de'; } catch (e) { /* ignorieren */ }
    if (['de', 'en', 'fr', 'it'].indexOf(lang) === -1) lang = 'de';
    loadTranslations(lang);

    // Sprachauswahl: Select im Header
    var langSelect = document.getElementById('setup-lang');
    if (langSelect) {
      langSelect.addEventListener('change', function (e) {
        loadTranslations(e.target.value);
      });
    }

    var pwInput = document.getElementById('setup-password');
    if (pwInput) {
      pwInput.addEventListener('input', updateCriteria);
    }
    var pwRepeatInput = document.getElementById('setup-password-repeat');
    if (pwRepeatInput) {
      pwRepeatInput.addEventListener('input', updateMatch);
    }

    var form = document.getElementById('setup-form');
    if (form) {
      form.addEventListener('submit', function (e) {
        e.preventDefault();
        submit();
      });
    }

    // Fokus auf das erste Feld
    if (pwInput) pwInput.focus();
  });
})();