// Login-Maske: Fehlercodes übersetzen + Sprachauswahl (wie die Setup-Maske).
// Kein Freitext aus der URL, kein Inline-Skript.
(function () {
  'use strict';

  var FALLBACK = {
    username: 'Benutzer:',
    password: 'Passwort:',
    language: 'Sprache:',
    submit: 'Anmelden',
    err_invalid: 'Ungültige Anmeldedaten',
    err_missing: 'Benutzer und Passwort erforderlich',
    err_rate: 'Zu viele Anmeldeversuche'
  };

  var translations = FALLBACK;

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

  function applyTexts() {
    var labelUser = document.getElementById('login-label-username');
    if (labelUser) labelUser.textContent = t('username');
    var labelPw = document.getElementById('login-label-password');
    if (labelPw) labelPw.textContent = t('password');
    var labelLang = document.getElementById('login-lang-label');
    if (labelLang) labelLang.textContent = t('language');
    var submit = document.getElementById('login-submit');
    if (submit) submit.textContent = t('submit');
    // Fehlermeldung übersetzen
    var err = document.querySelector('.error[data-error-code]');
    if (err) {
      var code = err.getAttribute('data-error-code');
      var map = { invalid: 'err_invalid', missing: 'err_missing', rate: 'err_rate' };
      err.textContent = t(map[code] || 'err_invalid');
    }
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
        // Locale-Dateien nested unter 'login' — flachen Teil verwenden
        translations = (data && data.login) || data || FALLBACK;
        try { localStorage.setItem('lang', lang); } catch (e) { /* ignorieren */ }
        applyTexts();
      })
      .catch(function () {
        translations = FALLBACK;
        applyTexts();
      });
  }

  document.addEventListener('DOMContentLoaded', function () {
    // Sprache: localStorage-Wert (geteilt mit der Haupt-UI und Setup-Maske)
    var lang = 'de';
    try { lang = localStorage.getItem('lang') || 'de'; } catch (e) { /* ignorieren */ }
    if (['de', 'en', 'fr', 'it'].indexOf(lang) === -1) lang = 'de';
    loadTranslations(lang);

    // Sprachauswahl: Select im Formular
    var langSelect = document.getElementById('login-lang');
    if (langSelect) {
      langSelect.value = lang;
      langSelect.addEventListener('change', function (e) {
        loadTranslations(e.target.value);
      });
    }

    applyTexts();
  });
})();