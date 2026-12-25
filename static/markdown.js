/* Markdown-Renderer fuer Chat-Antworten (window.MarkdownRender.render).
 *
 * Sicherheit: Es werden ausschliesslich DOM-Knoten gebaut; Text immer ueber
 * createTextNode/textContent. Kein innerHTML/outerHTML/insertAdjacentHTML/
 * document.write/eval/.style. Links nur http(s):// und mailto:. Bilder werden
 * nie geladen. Ausrichtung ueber CSS-Klassen (CSP style-src 'self').
 */
(function () {
  'use strict';

  var MAX_PLAIN = 100000; // Laengerer Input wird nicht geparst (Klasse md-plain)

  function tr(key, fallback) {
    try {
      if (typeof window.t === 'function') {
        var v = window.t(key);
        if (typeof v === 'string' && v !== key) return v;
      }
    } catch (e) { /* Fallback */ }
    return fallback;
  }

  function safeUrl(url) {
    return /^(?:https?:\/\/|mailto:)/i.test(url || '');
  }

  // Freie URL: Satzzeichen am Ende und unpaarige ) oder ] nicht zur URL zaehlen
  function trimUrl(u) {
    while (u.length > 0) {
      var last = u.charAt(u.length - 1);
      if (".,;:!?'\"".indexOf(last) !== -1) { u = u.slice(0, -1); continue; }
      if (last === ')') {
        var open = (u.match(/\(/g) || []).length;
        var close = (u.match(/\)/g) || []).length;
        if (close > open) { u = u.slice(0, -1); continue; }
        break;
      }
      if (last === ']') {
        var o2 = (u.match(/\[/g) || []).length;
        var c2 = (u.match(/\]/g) || []).length;
        if (c2 > o2) { u = u.slice(0, -1); continue; }
        break;
      }
      break;
    }
    return u;
  }

  function makeLink(url, textNodes, title) {
    var a = document.createElement('a');
    a.setAttribute('href', url);
    a.setAttribute('target', '_blank');
    a.setAttribute('rel', 'noopener noreferrer nofollow');
    if (title) a.setAttribute('title', title);
    for (var i = 0; i < textNodes.length; i++) a.appendChild(textNodes[i]);
    return a;
  }

  // ----------------------------------------------------------------------
  // Inline-Parsing. Der Regex wird pro Aufruf neu erzeugt (rekursive
  // Aufrufe mit lokalem lastIndex).
  // ----------------------------------------------------------------------
  function inline(text, noLinks) {
    var nodes = [];
    // Der Regex wird pro Aufruf neu erzeugt (lokales lastIndex), weil die
    // Funktion rekursiv aufgerufen wird. Achtung: die Gruppennummern
    // folgen der Reihenfolge der Alternativen IM Regex (mehrfach-Gruppe
    // pro Alternative), nicht der Nummer der Alternative.
    var re = new RegExp([
      '\\\\([!-/:-@\\[-`{-~])', // Gruppe 1: Backslash-Escape
      '(`+)([\\s\\S]*?)\\2(?!`)', // Gruppen 2-3: Code-Spans (``a`b``)
      '!\\[([^\\]]*)\\]\\(([^)\\s]*)(?:\\s+"([^"]*)")?\\)', // Gruppen 4-6: Bild
      '\\[([^\\]]*)\\]\\(([^)\\s]*)(?:\\s+"([^"]*)")?\\)', // Gruppen 7-9: Link
      '<(https?://[^>\\s]+)>', // Gruppe 10: Autolink
      '(https?://[^\\s<>]+)', // Gruppe 11: freie URL
      '\\*\\*(\\S[\\s\\S]*?)\\*\\*', // Gruppe 12: fett
      '(?<![A-Za-z0-9_])__(?!_)(\\S[\\s\\S]*?)__(?![A-Za-z0-9_])', // Gruppe 13: fett (Unterstriche)
      '~~(\\S[\\s\\S]*?)~~', // Gruppe 14: durchgestrichen
      '\\*([^*\\s][^*]*?)\\*', // Gruppe 15: kursiv
      '(?<![A-Za-z0-9_])_(?!_)([^_\\s][^_]*?)_(?![A-Za-z0-9_])' // Gruppe 16: kursiv (Unterstriche), Wortgrenzen
    ].join('|'), 'g');

    var last = 0;
    var m;
    while ((m = re.exec(text)) !== null) {
      if (m.index > last) nodes.push(document.createTextNode(text.slice(last, m.index)));
      last = re.lastIndex;
      if (m[1] !== undefined) {
        nodes.push(document.createTextNode(m[1])); // Escape
      } else if (m[2] !== undefined) {
        var code = document.createElement('code');
        code.textContent = m[3];
        nodes.push(code);
      } else if (m[4] !== undefined) {
        // Bild: nie geladen — normaler Link mit alt-Text
        var alt = m[4];
        var imgurl = m[5];
        if (safeUrl(imgurl)) {
          nodes.push(makeLink(imgurl, [document.createTextNode(alt)], m[6] || ''));
        } else {
          nodes.push(document.createTextNode(alt + ' (' + imgurl + ')'));
        }
      } else if (m[7] !== undefined) {
        var ltext = m[7];
        var lurl = m[8];
        if (safeUrl(lurl)) {
          var inner = inline(ltext, true); // keine Links in Links
          nodes.push(makeLink(lurl, inner, m[9] || ''));
        } else {
          nodes.push(document.createTextNode(ltext + ' (' + lurl + ')'));
        }
      } else if (m[10] !== undefined && !noLinks) {
        nodes.push(makeLink(m[10], [document.createTextNode(m[10])], ''));
      } else if (m[11] !== undefined && !noLinks) {
        var url = trimUrl(m[11]);
        if (url) nodes.push(makeLink(url, [document.createTextNode(url)], ''));
      } else if (m[12] !== undefined) {
        var strong = document.createElement('strong');
        strong.textContent = m[12];
        nodes.push(strong);
      } else if (m[13] !== undefined) {
        var strong2 = document.createElement('strong');
        strong2.textContent = m[13];
        nodes.push(strong2);
      } else if (m[14] !== undefined) {
        var del = document.createElement('del');
        del.textContent = m[14];
        nodes.push(del);
      } else if (m[15] !== undefined) {
        var em = document.createElement('em');
        em.textContent = m[15];
        nodes.push(em);
      } else if (m[16] !== undefined) {
        var em2 = document.createElement('em');
        em2.textContent = m[16];
        nodes.push(em2);
      } else {
        nodes.push(document.createTextNode(m[0]));
      }
    }
    if (last < text.length) nodes.push(document.createTextNode(text.slice(last)));
    return nodes;
  }

  // ----------------------------------------------------------------------
  // Block-Parsing
  // ----------------------------------------------------------------------
  function matchItem(line) {
    var m = line.match(/^(\s*)([-*+]|\d{1,}[.)])\s+([\s\S]*)$/);
    if (!m) return null;
    var marker = m[2];
    var numbered = /^\d/.test(marker);
    return {
      indent: m[1],
      marker: marker,
      numbered: numbered,
      num: numbered ? parseInt(marker.replace(/[.)]/, ''), 10) : 0,
      rest: m[3]
    };
  }

  function isSeparator(line) {
    if (!line || line.indexOf('-') === -1) return false;
    return /^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$/.test(line);
  }

  function splitCells(line) {
    var s = line.trim();
    if (s.charAt(0) === '|') s = s.slice(1);
    if (s.charAt(s.length - 1) === '|') s = s.slice(0, -1);
    return s.split('|').map(function (c) { return c.trim(); });
  }

  function buildCodeblock(langName, content) {
    var wrap = document.createElement('div');
    wrap.className = 'md-codeblock';
    var head = document.createElement('div');
    head.className = 'md-codehead';
    var lang = document.createElement('span');
    lang.className = 'md-lang';
    lang.textContent = langName || '';
    var btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'md-copy';
    btn.textContent = tr('chat.copy_code', 'Kopieren');
    head.appendChild(lang);
    head.appendChild(btn);
    var pre = document.createElement('pre');
    var code = document.createElement('code');
    code.textContent = content;
    pre.appendChild(code);
    wrap.appendChild(head);
    wrap.appendChild(pre);
    return wrap;
  }

  function parseList(lines, noLinks) {
    var items = [];
    var i = 0;
    while (i < lines.length) {
      var m = matchItem(lines[i]);
      if (!m) { i++; continue; }
      var indent = m.indent.length;
      var contentIndent = indent + m.marker.length + 1;
      var itemLines = [m.rest];
      var j = i + 1;
      while (j < lines.length) {
        var line = lines[j];
        if (line.trim() === '') break;
        var lead = line.length - line.trimStart().length;
        if (lead >= contentIndent) {
          itemLines.push(line.slice(contentIndent));
          j++;
        } else if (matchItem(line)) {
          break;
        } else {
          itemLines.push(line.trimStart());
          j++;
        }
      }
      items.push({ indent: indent, m: m, itemLines: itemLines });
      i = j;
    }
    var result = [];
    var k = 0;
    while (k < items.length) {
      var groupIndent = items[k].indent;
      var group = [];
      while (k < items.length && items[k].indent === groupIndent) {
        group.push(items[k]);
        k++;
      }
      var isOl = group[0].m.numbered;
      var listEl = document.createElement(isOl ? 'ol' : 'ul');
      if (isOl && group[0].m.num !== 1) listEl.setAttribute('start', String(group[0].m.num));
      for (var n = 0; n < group.length; n++) {
        var it = group[n];
        var li = document.createElement('li');
        var contentLines = it.itemLines;
        var tm = contentLines[0].match(/^\[([ xX])\]\s+([\s\S]*)$/);
        if (tm) {
          li.className = 'md-task';
          var cb = document.createElement('input');
          cb.type = 'checkbox';
          cb.disabled = true;
          cb.checked = tm[1].toLowerCase() === 'x';
          li.appendChild(cb);
          contentLines = [tm[2], ...contentLines.slice(1)];
        }
        var blocks = parseBlocks(contentLines, noLinks);
        if (blocks.length === 1 && blocks[0].tagName === 'P') {
          while (blocks[0].firstChild) li.appendChild(blocks[0].firstChild);
        } else {
          for (var b = 0; b < blocks.length; b++) li.appendChild(blocks[b]);
        }
        listEl.appendChild(li);
      }
      result.push(listEl);
    }
    return result;
  }

  function parseBlocks(lines, noLinks) {
    var out = [];
    var i = 0;
    while (i < lines.length) {
      var line = lines[i];
      if (line.trim() === '') { i++; continue; }

      // Codeblock (``` oder ~~~, optional Sprache; ungeschlossen bis Ende)
      var fm = line.match(/^( {0,3})(```+|~~~+)\s*([^\s`]*)\s*$/);
      if (fm) {
        var fence = fm[2];
        var fenceChar = fence.charAt(0);
        var langName = fm[3] || '';
        var content = [];
        var j = i + 1;
        var closed = false;
        while (j < lines.length) {
          var cl = lines[j].match(/^ {0,3}(```+|~~~+)\s*$/);
          if (cl && cl[1].charAt(0) === fenceChar && cl[1].length >= fence.length) {
            closed = true;
            j++;
            break;
          }
          content.push(lines[j]);
          j++;
        }
        out.push(buildCodeblock(langName, content.join('\n')));
        i = closed ? j : lines.length;
        continue;
      }

      // Ueberschrift (# bis ###### -> h3 bis h6)
      var hm = line.match(/^ {0,3}(#{1,6})\s+(.*)$/);
      if (hm) {
        var level = Math.min(hm[1].length + 2, 6);
        var h = document.createElement('h' + level);
        h.className = 'md-h';
        var hnodes = inline(hm[2], noLinks);
        for (var hi = 0; hi < hnodes.length; hi++) h.appendChild(hnodes[hi]);
        out.push(h);
        i++;
        continue;
      }

      // Trennlinie (---, ***, ___)
      if (/^ {0,3}(?:(?:-\s*){3,}|(?:\*\s*){3,}|(?:_\s*){3,})$/.test(line)) {
        out.push(document.createElement('hr'));
        i++;
        continue;
      }

      // Zitat (> ...), rekursiv
      if (/^ {0,3}>/.test(line)) {
        var quoteLines = [];
        var qj = i;
        while (qj < lines.length && /^ {0,3}>/.test(lines[qj])) {
          quoteLines.push(lines[qj].replace(/^ {0,3}>\s?/, ''));
          qj++;
        }
        var bq = document.createElement('blockquote');
        var qblocks = parseBlocks(quoteLines, noLinks);
        for (var qi = 0; qi < qblocks.length; qi++) bq.appendChild(qblocks[qi]);
        out.push(bq);
        i = qj;
        continue;
      }

      // Tabelle (Kopf + Trennzeile, gleiche Spaltenzahl)
      if (i + 1 < lines.length && line.indexOf('|') !== -1 && isSeparator(lines[i + 1])) {
        var headerCells = splitCells(line);
        var sepCells = splitCells(lines[i + 1]);
        if (headerCells.length === sepCells.length) {
          var aligns = sepCells.map(function (c) {
            var left = c.indexOf(':') === 0;
            var right = c.charAt(c.length - 1) === ':';
            if (left && right) return 'align-center';
            if (right) return 'align-right';
            return '';
          });
          var tableWrap = document.createElement('div');
          tableWrap.className = 'md-table';
          var table = document.createElement('table');
          var thead = document.createElement('thead');
          var trH = document.createElement('tr');
          for (var hc = 0; hc < headerCells.length; hc++) {
            var th = document.createElement('th');
            if (aligns[hc]) th.className = aligns[hc];
            var hnodes2 = inline(headerCells[hc], noLinks);
            for (var hn = 0; hn < hnodes2.length; hn++) th.appendChild(hnodes2[hn]);
            trH.appendChild(th);
          }
          thead.appendChild(trH);
          table.appendChild(thead);
          var tbody = document.createElement('tbody');
          var tj = i + 2;
          while (tj < lines.length && lines[tj].indexOf('|') !== -1 && lines[tj].trim() !== '') {
            var cells = splitCells(lines[tj]);
            if (cells.length !== headerCells.length) break;
            var trR = document.createElement('tr');
            for (var cc = 0; cc < cells.length; cc++) {
              var td = document.createElement('td');
              if (aligns[cc]) td.className = aligns[cc];
              var cnodes = inline(cells[cc], noLinks);
              for (var cn = 0; cn < cnodes.length; cn++) td.appendChild(cnodes[cn]);
              trR.appendChild(td);
            }
            tbody.appendChild(trR);
            tj++;
          }
          table.appendChild(tbody);
          tableWrap.appendChild(table);
          out.push(tableWrap);
          i = tj;
          continue;
        }
      }

      // Liste (-, *, + und nummeriert). Eine nummerierte Zeile zaehlt nur als
      // Liste, wenn weitere nummerierte Zeilen folgen (sonst bleibt
      // "2024. Jahr" ein Absatz).
      var lm = matchItem(line);
      if (lm && (!lm.numbered || startsNumberedList(lines, i))) {
        var listLines = [];
        var lj = i;
        while (lj < lines.length) {
          var lline = lines[lj];
          if (lline.trim() === '') break;
          if (matchItem(lline)) { listLines.push(lline); lj++; continue; }
          var lead2 = lline.length - lline.trimStart().length;
          if (lead2 > 0) { listLines.push(lline); lj++; continue; }
          break;
        }
        var listBlocks = parseList(listLines, noLinks);
        for (var li = 0; li < listBlocks.length; li++) out.push(listBlocks[li]);
        i = lj;
        continue;
      }

      // Absatz (einfache Zeilenumbruecke -> <br>)
      var paraLines = [line];
      var pj = i + 1;
      while (pj < lines.length) {
        var pl = lines[pj];
        if (pl.trim() === '') break;
        if (isBlockStart(pl, lines[pj + 1])) break;
        paraLines.push(pl);
        pj++;
      }
      var p = document.createElement('p');
      for (var pi = 0; pi < paraLines.length; pi++) {
        if (pi > 0) p.appendChild(document.createElement('br'));
        var pnodes = inline(paraLines[pi], noLinks);
        for (var pn = 0; pn < pnodes.length; pn++) p.appendChild(pnodes[pn]);
      }
      out.push(p);
      i = pj;
    }
    return out;
  }

  function startsNumberedList(lines, i) {
    var count = 0;
    for (var k = i; k < lines.length; k++) {
      var m = matchItem(lines[k]);
      if (!m || !m.numbered) break;
      count++;
    }
    return count >= 2;
  }

  function isBlockStart(line, nextLine) {
    if (/^ {0,3}#{1,6}\s+/.test(line)) return true;
    if (/^( {0,3})(```+|~~~+)/.test(line)) return true;
    if (/^ {0,3}(?:(?:-\s*){3,}|(?:\*\s*){3,}|(?:_\s*){3,})$/.test(line)) return true;
    if (/^ {0,3}>/.test(line)) return true;
    var m = matchItem(line);
    if (m && !m.numbered) return true;
    if (nextLine && line.indexOf('|') !== -1 && isSeparator(nextLine)) return true;
    return false;
  }

  // ----------------------------------------------------------------------
  // Kopieren-Button: EIN delegierter Listener auf document (cloneNode
  // verliert Listener an den Knoten).
  // ----------------------------------------------------------------------
  var copyListenerInstalled = false;

  function installCopyListener() {
    if (copyListenerInstalled) return;
    copyListenerInstalled = true;
    document.addEventListener('click', function (e) {
      var target = e.target;
      if (!target || typeof target.closest !== 'function') return;
      var btn = target.closest('.md-copy');
      if (!btn) return;
      var block = btn.closest('.md-codeblock');
      var codeEl = block ? block.querySelector('code') : null;
      var text = codeEl ? codeEl.textContent : '';
      var done = function () {
        btn.textContent = tr('chat.code_copied', 'Kopiert');
        window.setTimeout(function () {
          btn.textContent = tr('chat.copy_code', 'Kopieren');
        }, 1500);
      };
      var clip = window.navigator ? window.navigator.clipboard : null;
      if (clip && clip.writeText) {
        clip.writeText(text).then(done, function () {
          fallbackCopy(text, done);
        });
      } else {
        fallbackCopy(text, done);
      }
    });
  }

  function fallbackCopy(text, done) {
    var ta = document.createElement('textarea');
    ta.className = 'md-copy-buffer';
    ta.value = text;
    document.body.appendChild(ta);
    ta.select();
    try { document.execCommand('copy'); } catch (e) { /* ignoriere */ }
    document.body.removeChild(ta);
    done();
  }

  installCopyListener();

  // ----------------------------------------------------------------------
  // Oeffentliche API
  // ----------------------------------------------------------------------
  function render(text) {
    var frag = document.createDocumentFragment();
    if (text === null || text === undefined) return frag;
    var s = String(text).replace(/\r\n/g, '\n').replace(/\r/g, '\n');
    if (s.length > MAX_PLAIN) {
      var plain = document.createElement('div');
      plain.className = 'md-plain';
      plain.textContent = s;
      frag.appendChild(plain);
      return frag;
    }
    var blocks = parseBlocks(s.split('\n'), false);
    for (var i = 0; i < blocks.length; i++) frag.appendChild(blocks[i]);
    return frag;
  }

  window.MarkdownRender = { render: render };
})();