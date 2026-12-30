// =========================================================================
// Nav-Profile Statistik: Statistik-Seite pro Profil + ECharts (C2-Modularisierung von app.js — reine Code-Verschiebung).
// =========================================================================
// Statistik-Seite pro Nav-Profil rendern
function renderMcpProfileStats(name) {
  const stats = statsData;
  const np = _mcpProfileByName(name);
  if (!stats || !np) return;
  // Nur Daten der Upstreams des Profils (wie frueher)
  const byTool = (stats.by_tool || []).filter(r => np.upstreams.includes(r.upstream));
  const cards = document.getElementById('mcpstats-cards-' + name);
  if (cards) {
    let calls = 0, errors = 0;
    byTool.forEach(r => { calls += r.calls || 0; errors += r.errors || 0; });
    cards.innerHTML = `<div class="stats-cards-group"><div class="stat"><strong>${calls}</strong> ${escHtml(t('stats_page.table_calls'))}</div><div class="stat"><strong>${errors}</strong> ${escHtml(t('stats_page.table_errors'))}</div></div>`;
  }
  const n = statsTableLimit();
  const setN = (id, val) => { const el = document.getElementById(id); if (el) el.textContent = val; };
  setN(`mcpstats-top-n-most-${name}`, n);
  setN(`mcpstats-top-n-errors-${name}`, n);
  setN(`mcpstats-bottom-n-${name}`, n);
  // Tabellen: Top N Tools, Top N Fehler, Bottom N, letzte Calls
  const fillTable = (id, rows) => {
    const tbody = document.querySelector(`#${id} tbody`);
    if (!tbody) return;
    tbody.innerHTML = '';
    rows.forEach(r => {
      const tr = document.createElement('tr');
      tr.innerHTML = `<td>${escHtml(r.tool)}</td><td>${escHtml(r.upstream)}</td><td>${r.calls ?? r.errors ?? ''}</td>`;
      tbody.appendChild(tr);
    });
  };
  fillTable(`mcpstats-top-tools-${name}`, byTool.slice(0, n));
  fillTable(`mcpstats-top-errors-${name}`, [...byTool].sort((a, b) => b.errors - a.errors).slice(0, n));
  fillTable(`mcpstats-bottom-tools-${name}`, [...byTool].sort((a, b) => a.calls - b.calls).slice(0, n));
  // Letzte Calls (neueste zuerst, Zeit statt Calls)
  const lastTbody = document.querySelector(`#mcpstats-last-used-${name} tbody`);
  if (lastTbody) {
    lastTbody.innerHTML = '';
    const recent = [...byTool].sort((a, b) => (b.last_used || 0) - (a.last_used || 0)).slice(0, n);
    recent.forEach(r => {
      const tr = document.createElement('tr');
      const last = r.last_used ? new Date(r.last_used * 1000).toLocaleString(localeTag(), {hour: '2-digit', minute: '2-digit', second: '2-digit'}) : '–';
      tr.innerHTML = `<td>${escHtml(r.tool)}</td><td>${escHtml(r.upstream)}</td><td>${escHtml(last)}</td>`;
      lastTbody.appendChild(tr);
    });
  }
  // Search-Tools / Direkt-Tools
  const toolStates = stats.tool_states || {};
  const searchRows = byTool.filter(r => (toolStates[`${r.upstream}:${r.tool}`] || 'active') === 'search_only');
  const directRows = byTool.filter(r => (toolStates[`${r.upstream}:${r.tool}`] || 'active') === 'active');
  fillTable(`mcpstats-search-tools-${name}`, searchRows.slice(0, n));
  fillTable(`mcpstats-direct-tools-${name}`, directRows.slice(0, n));
  // Nutzung pro Appstream (Balken mit Segmenten)
  const bars = document.getElementById('mcpstats-bars-' + name);
  if (bars) {
    bars.innerHTML = '';
    const usage = {};
    byTool.forEach(r => {
      const bucket = usage[r.upstream] || (usage[r.upstream] = { search: 0, direct: 0, disabled: 0 });
      const st = toolStates[`${r.upstream}:${r.tool}`] || 'active';
      if (st === 'search_only') bucket.search += r.calls;
      else if (st === 'disabled') bucket.disabled += r.calls;
      else bucket.direct += r.calls;
    });
    const names = Object.keys(usage).sort();
    if (!names.length) {
      bars.innerHTML = '<div class="empty-hint">' + escHtml(t('settings_page.no_data')) + '</div>';
    }
    for (const upName of names) {
      const b = usage[upName];
      const total = b.search + b.direct + b.disabled;
      const row = document.createElement('div');
      row.className = 'appstream-row';
      const pctSearch = total ? Math.round(b.search / total * 100) : 0;
      const pctDirect = total ? Math.round(b.direct / total * 100) : 0;
      const pctDisabled = total ? Math.round(b.disabled / total * 100) : 0;
      let barHtml = '';
      if (total > 0) {
        if (b.search) barHtml += `<div class="seg seg-search" data-seg="${pctSearch}" title="${escAttr(t('stats_page.seg_search').replace('{count}', b.search).replace('{pct}', pctSearch))}"></div>`;
        if (b.direct) barHtml += `<div class="seg seg-direct" data-seg="${pctDirect}" title="${escAttr(t('stats_page.seg_direct').replace('{count}', b.direct).replace('{pct}', pctDirect))}"></div>`;
        if (b.disabled) barHtml += `<div class="seg seg-disabled" data-seg="${pctDisabled}" title="${escAttr(t('stats_page.seg_disabled').replace('{count}', b.disabled).replace('{pct}', pctDisabled))}"></div>`;
        const filled = pctSearch + pctDirect + pctDisabled;
        if (filled < 100) barHtml += `<div class="seg seg-empty" data-seg="${100 - filled}" title="${escAttr(t('stats_page.seg_empty'))}"></div>`;
      }
      row.innerHTML =
        `<div class="appstream-name" title="${escHtml(upName)}">${escHtml(upName)}</div>` +
        `<div class="appstream-bar">${barHtml}</div>` +
        `<div class="appstream-count">${escHtml(t('stats_page.appstream_count').replace('{total}', total).replace('{search}', pctSearch).replace('{direct}', pctDirect))}</div>`;
      row.querySelectorAll('.seg[data-seg]').forEach(seg => {
        seg.style.setProperty('--seg-width', seg.dataset.seg + '%');
      });
      bars.appendChild(row);
    }
    // Dynamisch erzeugte Elemente: Übersetzungen anwenden
    updateUILanguage();
  }
  // Diagramme: Tool Calls pro Tag / Stunde (gefiltert auf Profil-Upstreams)
  const dayData = {};
  const hourData = {};
  const byDay = stats.by_day_upstream || {};
  Object.keys(byDay).forEach(day => {
    const filtered = {};
    Object.keys(byDay[day]).forEach(up => {
      if (np.upstreams.includes(up)) filtered[up] = byDay[day][up];
    });
    if (Object.keys(filtered).length) dayData[day] = filtered;
  });
  const byHour = stats.by_hour_upstream || {};
  Object.keys(byHour).forEach(hour => {
    const filtered = {};
    Object.keys(byHour[hour]).forEach(up => {
      if (np.upstreams.includes(up)) filtered[up] = byHour[hour][up];
    });
    if (Object.keys(filtered).length) hourData[hour] = filtered;
  });
  drawMcpProfileChart(`mcpstats-day-chart-${name}`, dayData, 'day');
  drawMcpProfileChart(`mcpstats-hour-chart-${name}`, hourData, 'hour');
}

// ECharts pro Profil-Statistik-Subpage (je ein Chart pro Container)
const _navProfileCharts = {};
function drawMcpProfileChart(containerId, data, kind) {
  const container = document.getElementById(containerId);
  if (!container) return;
  // Chart initialisieren, wenn noch nicht vorhanden ODER der gespeicherte
  // Chart an ein VERWORFENES Element gebunden ist (Subpage wurde neu
  // gerendert — renderMcpProfilePages ersetzt die Container). Ein
  // alter Chart auf einem detached Element rendert nichts.
  const stored = _navProfileCharts[containerId];
  const stale = !stored || stored._dom !== container;
  if (stale) {
    // Breite und Höhe sicherstellen: der Container kann beim Render
    // noch 0x0 sein (Subpage unsichtbar) — ohne feste Größe rendert
    // echarts nichts.
    if (container.offsetWidth === 0) container.style.width = '100%';
    if (container.offsetHeight === 0) container.style.height = '300px';
    _navProfileCharts[containerId] = echarts.init(container);
  }
  const chart = _navProfileCharts[containerId];
  if (!data || Object.keys(data).length === 0) {
    chart.clear();
    return;
  }
  const keys = Object.keys(data).sort();
  const upstreams = [...new Set(Object.values(data).flatMap(d => Object.keys(d)))];
  const colors = chartColors();
  const series = upstreams.map((up, i) => ({
    name: up,
    type: 'line',
    stack: 'total',
    areaStyle: {},
    emphasis: { focus: 'series' },
    data: keys.map(k => data[k][up] || 0),
    itemStyle: { color: colors[i % colors.length] }
  }));
  chart.setOption({
    tooltip: { trigger: 'axis' },
    legend: { data: upstreams, textStyle: { color: chartTextColor() }, bottom: 0 },
    grid: { bottom: 60 },
    xAxis: { type: 'category', data: keys, axisLabel: { color: chartTextColor() } },
    yAxis: { type: 'value', axisLabel: { color: chartTextColor() }, splitLine: { lineStyle: { color: chartGridColor() } } },
    dataZoom: [{ type: 'inside' }],
    series: series
  }, true);
}

