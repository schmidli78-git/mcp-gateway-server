// Login-Fehlercodes übersetzen (kein Freitext aus der URL, kein Inline-Skript).
(function () {
  'use strict';
  var el = document.querySelector('.error[data-error-code]');
  if (!el) return;
  var codes = {
    'invalid': 'Ungültige Anmeldedaten',
    'missing': 'Benutzer und Passwort erforderlich',
    'rate': 'Zu viele Anmeldeversuche'
  };
  var code = el.getAttribute('data-error-code');
  el.textContent = codes[code] || 'Unbekannter Fehler';
})();