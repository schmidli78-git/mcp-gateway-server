// =========================================================================
// Navigation: Sidebar, Hilfe-Subtabs, Collapse, Drawer (C2-Modularisierung von app.js — reine Code-Verschiebung).
// =========================================================================

const META_TOOLS = [
  { name: 'search_tools' },
  { name: 'execute_tool' },
  { name: 'list_servers' }
];
// Nur ein Server kann gleichzeitig aufgeklappt sein (Phase 8)
let _expandedServer = null;
let currentEdit = null;

// =========================================================================
// Navigation (Phase 7): Sidebar ersetzt die obere Tab-Leiste.
// Einträge: Home, Tool-Server, Profile, Statistiken, Settings, Help, Logout.
// =========================================================================
function activateTab(page) {
  document.querySelectorAll('.nav-item[data-page]').forEach(t => {
    t.classList.remove('active');
    t.removeAttribute('aria-current');
  });
  document.querySelectorAll('.page').forEach(p => p.classList.remove('active'));
  // Dynamische Seiten: mcpprofile:<name>:<subpage> und stats:<name>
  let pageId = null;
  let titleText = null;
  if (page.startsWith('mcpprofile:')) {
    const parts = page.split(':');
    const name = parts[1];
    const sub = parts[2] || 'overview';
    pageId = 'page-mcpprofile-' + name;
    titleText = name;
    _activeMcpProfile = name;
    activateMcpProfileSubpage(name, sub);
  } else if (page.startsWith('stats:')) {
    // Legacy: stats:<name> -> Statistik-Subtab des Profils
    const name = page.split(':')[1];
    pageId = 'page-mcpprofile-' + name;
    titleText = name;
    _activeMcpProfile = name;
    activateMcpProfileSubpage(name, 'stats');
  } else {
    pageId = 'page-' + page;
  }
  const tab = document.querySelector(`.nav-item[data-page="${page}"]`);
  const pageEl = document.getElementById(pageId);
  if (!pageEl) return;
  if (tab) {
    tab.classList.add('active');
    tab.setAttribute('aria-current', 'page');
  }
  pageEl.classList.add('active');
  // Titel-Karte und mobile Leiste: Name der aktuellen Seite
  if (titleText === null) {
    const label = tab ? tab.querySelector('.nav-label') : null;
    titleText = label ? label.textContent : page;
  }
  const pageTitle = document.getElementById('page-title');
  if (pageTitle) pageTitle.textContent = titleText;
  const mobileTitle = document.getElementById('mobile-title');
  if (mobileTitle) mobileTitle.textContent = titleText;
  if (page === 'help') updateHelpToc();
  if (page === 'chat') {
    // Chat-Seite: Modell-Label aktualisieren und Nachrichten neu rendern
    updateChatModelLabel();
    renderChatHistory();
    const input = document.getElementById('chat-input');
    if (input) input.focus();
  }
  // Mobil: Drawer nach Auswahl schließen
  if (window.innerWidth < 768) closeDrawer();
}

// Hilfe-Subtabs (Allgemein / API): Klick schaltet die Subpage um.
// Die Buttons haben data-hnav="general"|"api", die Subpages
// #help-general / #help-api (Klassen .help-subpage, .active).
// Barrierefreiheit (Q5): Roving-Tabindex + Pfeiltasten im Tablist.
document.querySelectorAll('#help-nav-tabs .server-tab[data-hnav]').forEach(tab => {
  tab.addEventListener('click', () => {
    const name = tab.dataset.hnav;
    document.querySelectorAll('#help-nav-tabs .server-tab').forEach(t => {
      const active = t.dataset.hnav === name;
      t.classList.toggle('active', active);
      t.setAttribute('aria-selected', active ? 'true' : 'false');
      t.setAttribute('tabindex', active ? '0' : '-1');
    });
    document.querySelectorAll('#page-help .help-subpage').forEach(p => {
      p.classList.toggle('active', p.id === 'help-' + name);
    });
  });
});
initTablistKeyboard(document.getElementById('help-nav-tabs'));

// Help TOC functionality
const helpToc = document.getElementById('help-toc');
const helpSections = [...document.querySelectorAll('#page-help .gh-section')];
function updateHelpToc() {
  if (!helpToc || !helpSections.length) return;
  const links = helpToc.querySelectorAll('a');
  links.forEach((link, i) => {
    const section = helpSections[i];
    if (section) {
      const rect = section.getBoundingClientRect();
      const isVisible = rect.top >= 0 && rect.top < window.innerHeight;
      link.classList.toggle('gh-toc-active', isVisible);
    }
  });
}
window.addEventListener('scroll', () => {
  if (document.getElementById('page-help').classList.contains('active')) {
    updateHelpToc();
  }
});
helpSections.forEach(section => {
  section.addEventListener('scroll', updateHelpToc);
});
// helpToc kann null sein (das alte #help-toc-Element wurde beim
// Hilfe-Umbau entfernt) — ohne Guard bricht der gesamte Script-Load
// ab (Navigation bleibt leer).
if (helpToc) {
  helpToc.querySelectorAll('a').forEach(link => {
    link.addEventListener('click', (e) => {
      e.preventDefault();
      const targetId = link.getAttribute('href').slice(1);
      const target = document.getElementById(targetId);
      if (target) {
        target.scrollIntoView({ behavior: 'smooth' });
      }
    });
  });
}
document.querySelectorAll('.nav-item[data-page]').forEach(item => {
  item.addEventListener('click', () => {
    activateTab(item.dataset.page);
    try { localStorage.setItem('activeTab', item.dataset.page); } catch (e) {}
  });
});
// Tastaturbedienung (Pfeiltasten navigieren, Phase 6.2)
document.querySelectorAll('.nav-item[data-page]').forEach(item => {
  item.addEventListener('keydown', (e) => {
    const items = [...document.querySelectorAll('.nav-item[data-page]')];
    const idx = items.indexOf(item);
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      const next = e.key === 'ArrowDown' ? (idx + 1) % items.length : (idx - 1 + items.length) % items.length;
      items[next].focus();
    }
  });
});

// =========================================================================
// Einklappbare Navigation (Desktop, ab 768 px) — Zustand in localStorage
// (gw_nav_collapsed). Standard: ausgeklappt ab 1024 px, eingeklappt
// 768–1023 px. Mobil (<768 px) gilt nur der Drawer.
// =========================================================================
const NAV_COLLAPSE_KEY = 'gw_nav_collapsed';

function navDefaultCollapsed() {
  return window.innerWidth >= 768 && window.innerWidth < 1024;
}

function navStoredCollapsed() {
  try {
    const v = localStorage.getItem(NAV_COLLAPSE_KEY);
    if (v === 'true') return true;
    if (v === 'false') return false;
  } catch (e) { /* ignorieren */ }
  return null;
}

function applyNavCollapsed(collapsed) {
  const sidebar = document.getElementById('sidebar');
  const btn = document.getElementById('nav-collapse-btn');
  if (!sidebar || !btn) return;
  sidebar.classList.toggle('collapsed', collapsed);
  btn.setAttribute('aria-expanded', collapsed ? 'false' : 'true');
  const key = collapsed ? 'nav.expand' : 'nav.collapse';
  btn.title = t(key);
  btn.setAttribute('data-i18n-title', key);
  btn.setAttribute('aria-label', btn.title);
  btn.innerHTML = iconSvg(collapsed ? 'i-expand' : 'i-collapse');
}

function toggleNavCollapsed() {
  const sidebar = document.getElementById('sidebar');
  if (!sidebar) return;
  const collapsed = !sidebar.classList.contains('collapsed');
  applyNavCollapsed(collapsed);
  try { localStorage.setItem(NAV_COLLAPSE_KEY, collapsed ? 'true' : 'false'); } catch (e) {}
}

// =========================================================================
// Drawer (mobil, unter 768 px): Sidebar als Drawer von links über einem
// abgedunkelten Hintergrund. Fokus-Falle, Escape, Hintergrund-Tippen und
// Schließen-Button; Fokus zurück auf den Hamburger-Button.
// =========================================================================
let _drawerOpen = false;
let _drawerPrevFocus = null;

function openDrawer() {
  const sidebar = document.getElementById('sidebar');
  const backdrop = document.getElementById('drawer-backdrop');
  const menuBtn = document.getElementById('menu-btn');
  if (!sidebar || !backdrop || !menuBtn) return;
  _drawerPrevFocus = document.activeElement;
  _drawerOpen = true;
  sidebar.classList.add('drawer-open');
  // Barrierefreiheit (Q5): Drawer ist scrollbar — per Tastatur erreichbar.
  sidebar.setAttribute('tabindex', '0');
  backdrop.classList.add('active');
  menuBtn.setAttribute('aria-expanded', 'true');
  menuBtn.setAttribute('aria-label', t('nav.menu_close') !== 'nav.menu_close' ? t('nav.menu_close') : 'Menü schließen');
  // Seite dahinter inert/aria-hidden und nicht scrollbar
  document.getElementById('main-content').setAttribute('aria-hidden', 'true');
  document.body.style.overflow = 'hidden';
  // Fokus in den Drawer
  const firstItem = sidebar.querySelector('.nav-item');
  if (firstItem) firstItem.focus();
}

function closeDrawer() {
  const sidebar = document.getElementById('sidebar');
  const backdrop = document.getElementById('drawer-backdrop');
  const menuBtn = document.getElementById('menu-btn');
  if (!sidebar || !backdrop || !menuBtn) return;
  _drawerOpen = false;
  sidebar.classList.remove('drawer-open');
  sidebar.removeAttribute('tabindex');
  backdrop.classList.remove('active');
  menuBtn.setAttribute('aria-expanded', 'false');
  menuBtn.setAttribute('aria-label', t('nav.menu_open') !== 'nav.menu_open' ? t('nav.menu_open') : 'Menü öffnen');
  document.getElementById('main-content').removeAttribute('aria-hidden');
  document.body.style.overflow = '';
  // Fokus zurück auf den Hamburger-Button
  menuBtn.focus();
}

// Fokus-Falle im offenen Drawer (Tab bleibt im Drawer)
document.addEventListener('keydown', (e) => {
  if (!_drawerOpen || e.key !== 'Tab') return;
  const sidebar = document.getElementById('sidebar');
  if (!sidebar) return;
  const focusables = sidebar.querySelectorAll('button, a[href], [tabindex]:not([tabindex="-1"])');
  if (!focusables.length) return;
  const first = focusables[0];
  const last = focusables[focusables.length - 1];
  if (e.shiftKey && document.activeElement === first) {
    e.preventDefault();
    last.focus();
  } else if (!e.shiftKey && document.activeElement === last) {
    e.preventDefault();
    first.focus();
  }
});

// Escape schließt den Drawer
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && _drawerOpen) closeDrawer();
});
