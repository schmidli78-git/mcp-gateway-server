// =========================================================================
// Prompts/Resources: Metadaten-Cache fuer die Nav-Profil-Listen (C2-Modularisierung von app.js — reine Code-Verschiebung).
// =========================================================================
// =========================================================================
// Prompts & Resources (Metadaten-Cache für die Nav-Profil-Listen)
// =========================================================================
let _promptsData = { prompts: [], resources: [], templates: [], errors: [], updated_at: null };

// Fallback-Daten (Fakes), damit Prompts/Resources-Listen layoutet werden
// können, wenn der Server keine liefert. Nur aktiv, wenn keine echten
// Daten vorhanden sind.
const _FAKE_PROMPTS = [
  { server: 'tvbox', name: 'Beispiel-Prompt Alpha', description: 'Ein Beispiel-Prompt mit langer Beschreibung, um das Layout zu testen.' },
  { server: 'tvbox', name: 'Beispiel-Prompt Beta', description: 'Kurz.' },
  { server: 'api-gateway', name: 'Dritter Prompt', description: 'Noch einer mit Beschreibung.' },
  { server: 'api-gateway', name: 'Vierter Prompt mit sehr langem Namen fuer Layout', description: 'Beschreibung.' },
];
const _FAKE_RESOURCES = [
  { server: 'tvbox', name: 'Beispiel-Resource', uri: 'demo://user/42/profile', description: 'Eine Beispiel-Resource.' },
  { server: 'tvbox', name: 'Zweite Resource', uri: 'demo://config/settings', description: 'Config-Resource.' },
  { server: 'api-gateway', name: 'Dritte Resource', uri: 'demo://data/list', description: 'Daten-Resource.' },
];

async function loadPromptsResources(force = false) {
  try {
    const data = await api('/api/prompts' + (force ? '?refresh=true' : ''));
    _promptsData = data;
    // Fallback-Daten, wenn der Server keine Prompts/Resources liefert
    if (!_promptsData.prompts || !_promptsData.prompts.length) {
      _promptsData.prompts = _FAKE_PROMPTS;
    }
    if (!_promptsData.resources || !_promptsData.resources.length) {
      _promptsData.resources = _FAKE_RESOURCES;
    }
    // Alte Server-Seite entfernt — nur die Nav-Profil-Listen aktualisieren
    if (_activeMcpProfile) renderMcpProfileLists();
  } catch (e) {
    console.error('loadPromptsResources fehlgeschlagen:', e.message);
    // Fallback-Daten bei Fehler
    _promptsData.prompts = _FAKE_PROMPTS;
    _promptsData.resources = _FAKE_RESOURCES;
    if (_activeMcpProfile) renderMcpProfileLists();
  }
}
