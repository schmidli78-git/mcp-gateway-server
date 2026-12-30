// =========================================================================
// Statistiken: Tabellen-Limits, Profil-Auswahl, loadStats, ECharts (C2-Modularisierung von app.js — reine Code-Verschiebung).
// =========================================================================

// -- Statistiken (aus Audit-Log) --
// statsData und statsProfile sind bereits am Anfang deklariert (TDZ-Fix)

// Anzahl Zeilen für Tool-Tabellen (konfigurierbar, 1–100, Default 10)
function statsTableLimit() {
  let v;
  try { v = parseInt(localStorage.getItem('statsTableLimit'), 10); } catch (e) {}
  if (Number.isNaN(v) || v < 1 || v > 100) v = 10;
  return v;
}

function setStatsTableLimit(val) {
  const n = parseInt(val, 10);
  if (Number.isNaN(n) || n < 1 || n > 100) { notifyError(t('common.error') + ': ' + t('common.rows_1_100')); return; }
  try { localStorage.setItem('statsTableLimit', String(n)); } catch (e) {}
}

// Speichern-Button für die Statistik-Tabellen-Größe (System → Statistiken)
function saveStatsTableLimit() {
  const el = document.getElementById('stats-table-limit');
  if (!el) { notifyError(t('common.error') + ': ' + t('common.field_unavailable')); return; }
  setStatsTableLimit(el.value);
  notify('✓ ' + t('settings_page.list_count_saved'));
}

// Speichern-Button für Anzeige (System → Anzeige): Sprache + Theme.
// Die Werte werden bereits beim Ändern gespeichert (loadTranslations /
// applyTheme); der Button bestätigt den aktuellen Stand.
function saveAnzeige() {
  const lang = document.getElementById('language-select');
  const theme = document.getElementById('theme-select');
  if (lang) loadTranslations(lang.value);
  if (theme) applyTheme(theme.value);
  notify('✓ ' + t('settings_page.display_settings_saved'));
}

// Profil-Auswahl aus localStorage wiederherstellen
try {
  const savedProfile = localStorage.getItem('statsProfile');
  if (savedProfile) statsProfile = savedProfile;
} catch (e) {}

function renderProfileSelect() {
  const el = document.getElementById('stats-profile-select');
  if (!el) return;
  el.innerHTML = '';
  const profiles = (statsData && statsData.by_profile) || [];
  const label = document.createElement('span');
  label.className = 'profile-select-label';
  label.textContent = t('stats_page.profile_label');
  el.appendChild(label);
  // Barrierefreiheit (Q5): Chips sind Buttons (statt spans) mit
  // aria-pressed — per Tastatur bedienbar.
  const mkBtn = (name, text) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'profile-chip' + (statsProfile === name ? ' active' : '');
    b.textContent = text;
    b.setAttribute('aria-pressed', statsProfile === name ? 'true' : 'false');
    b.addEventListener('click', () => {
      statsProfile = name;
      try { localStorage.setItem('statsProfile', name || ''); } catch (e) {}
      // Alle Chips neu rendern (aria-pressed aktualisieren)
      renderProfileSelect();
    });
    return b;
  };
  el.appendChild(mkBtn(null, 'Alle'));
  for (const p of profiles) {
    el.appendChild(mkBtn(p.profile, `${p.profile} (${p.calls})`));
  }
}

async function loadStats() {
  try {
    statsData = await api('/api/stats');
    // Metrics-URL: echte IP durch Platzhalter ersetzen
    const metricsUrl = document.getElementById('metrics-url');
    if (metricsUrl) metricsUrl.textContent = location.origin.replace(/\/\/[^:/]+/, '//<IP>').replace(/:\d+$/, ':<PORT>') + '/metrics';
    // Ausgewähltes Profil prüfen (falls geloescht, zurueck zu 'Alle')
    if (statsProfile !== null && !(statsData.by_profile || []).some(p => p.profile === statsProfile)) {
      statsProfile = null;
    }
    const profileSelect = document.getElementById('stats-profile-select');
    if (profileSelect) renderProfileSelect();
    _renderAllMcpProfileStats();
  } catch (e) { console.error('stats failed:', e); }
}


// -- ECharts Diagramme --
// dayUpstreamChart ist bereits am Anfang deklariert (TDZ-Fix)
let hourUpstreamChart = null;

// Chart-Farben aus CSS-Variablen (Theme-aware, Phase 7)
function chartTextColor() {
  const c = getComputedStyle(document.documentElement).getPropertyValue('--text').trim();
  return c || '#e0e0e0';
}
function chartGridColor() {
  const c = getComputedStyle(document.documentElement).getPropertyValue('--border').trim();
  return c || '#444';
}
function chartColors() {
  const cs = getComputedStyle(document.documentElement);
  const pick = (name, fallback) => {
    const v = cs.getPropertyValue(name).trim();
    return v || fallback;
  };
  return [
    pick('--primary', '#007bff'),
    pick('--success', '#28a745'),
    pick('--warn', '#ffc107'),
    pick('--danger', '#dc3545'),
    pick('--focus-ring', '#6f42c1'),
    pick('--button-border', '#fd7e14'),
    pick('--nav-active-bg', '#20c997'),
    pick('--surface-title', '#e83e8d'),
  ];
}

function drawDayUpstreamChart(byDayUpstream) {
  const container = document.getElementById('stats-day-upstream-chart');
  if (!container) return;
  // Chart neu initialisieren, wenn Container unsichtbar war (display:none)
  if (!dayUpstreamChart || container.offsetWidth === 0) {
    dayUpstreamChart = echarts.init(container);
  }
  if (!byDayUpstream || Object.keys(byDayUpstream).length === 0) {
    dayUpstreamChart.clear();
    return;
  }

  const days = Object.keys(byDayUpstream).sort();
  const upstreams = [...new Set(Object.values(byDayUpstream).flatMap(d => Object.keys(d)))];
  const colors = chartColors();

  const series = upstreams.map((up, i) => ({
    name: up,
    type: 'line',
    stack: 'total',
    areaStyle: {},
    emphasis: { focus: 'series' },
    data: days.map(day => byDayUpstream[day][up] || 0),
    itemStyle: { color: colors[i % colors.length] }
  }));

  dayUpstreamChart.setOption({
    tooltip: { trigger: 'axis' },
    legend: { data: upstreams, textStyle: { color: chartTextColor() }, bottom: 0 },
    grid: { bottom: 60 },
    xAxis: { type: 'category', data: days, axisLabel: { color: chartTextColor() } },
    yAxis: { type: 'value', axisLabel: { color: chartTextColor() }, splitLine: { lineStyle: { color: chartGridColor() } } },
    dataZoom: [{ type: 'inside' }],
    series: series
  }, true);
}

function drawHourUpstreamChart(byHourUpstream) {
  const container = document.getElementById('stats-hour-upstream-chart');
  if (!container) return;
  // Chart neu initialisieren, wenn Container unsichtbar war (display:none)
  if (!hourUpstreamChart || container.offsetWidth === 0) {
    hourUpstreamChart = echarts.init(container);
  }
  if (!byHourUpstream || Object.keys(byHourUpstream).length === 0) {
    hourUpstreamChart.clear();
    return;
  }

  const hours = Object.keys(byHourUpstream).sort();
  const upstreams = [...new Set(Object.values(byHourUpstream).flatMap(h => Object.keys(h)))];
  const colors = chartColors();

  const series = upstreams.map((up, i) => ({
    name: up,
    type: 'line',
    stack: 'total',
    areaStyle: {},
    emphasis: { focus: 'series' },
    data: hours.map(hour => byHourUpstream[hour][up] || 0),
    itemStyle: { color: colors[i % colors.length] }
  }));

  hourUpstreamChart.setOption({
    tooltip: { trigger: 'axis' },
    legend: { data: upstreams, textStyle: { color: chartTextColor() }, bottom: 0 },
    grid: { bottom: 60 },
    xAxis: { type: 'category', data: hours, axisLabel: { color: chartTextColor() } },
    yAxis: { type: 'value', axisLabel: { color: chartTextColor() }, splitLine: { lineStyle: { color: chartGridColor() } } },
    dataZoom: [{ type: 'inside' }],
    series: series
  }, true);
}

// Resize-Handler für ECharts (auch Profil-Statistik-Charts)
window.addEventListener('resize', () => {
  if (dayUpstreamChart) dayUpstreamChart.resize();
  if (hourUpstreamChart) hourUpstreamChart.resize();
  Object.values(_navProfileCharts).forEach(c => c.resize());
});

