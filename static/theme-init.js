// Theme-Initialisierung (Phase 7): wird vor dem ersten Rendern geladen,
// setzt data-theme auf <html> und bereinigt alte localStorage-Schlüssel.
// Kein Inline-Skript (CSP), keine festen Farben.
(function () {
  'use strict';

  var VALID_THEMES = ['dark', 'light', 'ocean', 'forest', 'sunset', 'auto'];

  function readTheme() {
    try {
      var stored = localStorage.getItem('gw_theme');
      if (stored && VALID_THEMES.indexOf(stored) !== -1) return stored;
    } catch (e) { /* localStorage nicht verfügbar */ }
    return 'auto';
  }

  // Einmalige Bereinigung alter Schlüssel (Template-/Layout-System entfernt)
  function cleanupLegacyKeys() {
    try {
      localStorage.removeItem('gw_nav');
      localStorage.removeItem('gw_layout');
      localStorage.removeItem('gw_template');
    } catch (e) { /* ignorieren */ }
  }

  var theme = readTheme();
  document.documentElement.setAttribute('data-theme', theme);
  cleanupLegacyKeys();

  // Bei "auto" auf System-Theme-Wechsel reagieren
  try {
    var mq = window.matchMedia('(prefers-color-scheme: dark)');
    var onChange = function () {
      if (readTheme() === 'auto') {
        document.documentElement.setAttribute('data-theme', 'auto');
      }
    };
    if (mq.addEventListener) mq.addEventListener('change', onChange);
    else if (mq.addListener) mq.addListener(onChange);
  } catch (e) { /* ignorieren */ }
})();