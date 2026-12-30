// =========================================================================
// app.js — Einstiegspunkt (C2-Modularisierung).
//
// Die Module unter static/js/ werden in Abhaengigkeitsreihenfolge in
// templates/web_ui.html eingebunden (klassische Skripte, gemeinsame
// globale lexikalische Umgebung — kein Import noetig). Diese Datei
// enthaelt nur noch die Initialisierung/Verdrahtung am Ende.
// =========================================================================

// Nav-Profil-Tabs: Listener wird bei jedem Render neu gesetzt
// (siehe renderMcpProfilePages) — kein statischer Handler nötig.

// Load users on page load
document.addEventListener('DOMContentLoaded', function() {
  loadCurrentUser().then(() => {

    // Agent-Einstellungen + LLM-Profile frueh laden, damit Chat-Status
    // (Online/Offline) und Chat-Sichtbarkeit sofort korrekt sind.
    // loadAgentSettings() ist idempotent und wird auch beim Oeffnen des
    // Agent-Tabs erneut aufgerufen.
    if (currentUser) loadAgentSettings();
  });
});


// Initialisierung
detectSystemTheme();
applyTheme(currentTheme);

// Navigation: Einklapp-Zustand initialisieren (Desktop)
const _storedNav = navStoredCollapsed();
applyNavCollapsed(_storedNav !== null ? _storedNav : navDefaultCollapsed());

// Null-sicherer Listener-Helfer: fehlt ein Element (z.B. nach einem Umbau
// der Einstellungen-Seite), wird es uebersprungen statt einen TypeError zu
// werfen. Ein TypeError hier wuerde das gesamte Skript abbrechen und damit
// loadUpstreams()/loadSettings()/loadMetaTools()/loadPromptsResources().
function on(id, event, handler) {
  const el = document.getElementById(id);
  if (el) el.addEventListener(event, handler);
  return el;
}

on('nav-collapse-btn', 'click', toggleNavCollapsed);

// Drawer (mobil)
on('menu-btn', 'click', () => {
  if (_drawerOpen) closeDrawer(); else openDrawer();
});
on('drawer-backdrop', 'click', closeDrawer);
on('drawer-close-btn', 'click', closeDrawer);

// Sprach- und Theme-Auswahl
on('language-select', 'change', (e) => loadTranslations(e.target.value));
on('theme-select', 'change', (e) => applyTheme(e.target.value));
// Explizite Speichern-Buttons für Anzeige (Sprache/Theme) — die Werte
// werden bereits beim Ändern gespeichert, der Button macht es deutlich.
on('save-anzeige-btn', 'click', saveAnzeige);

// Buttons der Einstellungen (Event-Listener statt inline onclick)
on('save-login-btn', 'click', saveLogin);

on('save-keepalive-btn', 'click', saveKeepalive);
on('save-mcp-btn', 'click', saveMcpSettings);
on('save-metrics-btn', 'click', saveMetricsToken);
on('generate-metrics-btn', 'click', generateMetricsToken);
on('stats-table-limit', 'change', (e) => setStatsTableLimit(e.target.value));
on('save-stats-limit-btn', 'click', saveStatsTableLimit);

loadUpstreams(); loadSettings(); loadMcpProfiles(); initHomeSteps(); loadReleaseNotes();
// Prompts/Resources-Metadaten laden (für die Nav-Profil-Listen)
loadPromptsResources();
// Auto-Refresh nur wenn Tab sichtbar (Visibility-Check)
setInterval(() => {
  if (!document.hidden) loadUpstreams();
}, 10000);

// Server-Suche (Phase 3)
const serverSearchInput = document.getElementById('server-search');
if (serverSearchInput) {
  serverSearchInput.addEventListener('input', (e) => {
    _serverSearch = e.target.value;
    _serverPage = 1;
    loadUpstreams();
  });
}

