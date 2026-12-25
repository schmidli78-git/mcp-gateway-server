// Markdown-Renderer-Tests (node + jsdom).
// Exit-Code 77, wenn jsdom nicht installiert ist (pytest skippt dann).
'use strict';

let JSDOM;
try {
  JSDOM = require('jsdom').JSDOM;
} catch (e) {
  process.exit(77);
}

const fs = require('fs');
const path = require('path');

const dom = new JSDOM('<!doctype html><html><body></body></html>', { url: 'http://localhost/' });
global.window = dom.window;
global.document = dom.window.document;
try { global.navigator = dom.window.navigator; } catch (e) {
  // Node >=21: global.navigator ist ein Getter — nicht gesetzt werden.
}

// markdown.js laden (setzt window.MarkdownRender)
const src = fs.readFileSync(path.join(__dirname, '..', '..', 'static', 'markdown.js'), 'utf8');
eval(src);

const { render } = window.MarkdownRender;

let failures = 0;
let passed = 0;

function check(name, fn) {
  try {
    fn();
    passed++;
  } catch (e) {
    failures++;
    console.error('FAIL: ' + name + ' — ' + e.message);
  }
}

function assert(cond, msg) {
  if (!cond) throw new Error(msg || 'Assertion fehlgeschlagen');
}

function eq(actual, expected, msg) {
  if (actual !== expected) {
    throw new Error((msg || '') + ' expected ' + JSON.stringify(expected) + ', got ' + JSON.stringify(actual));
  }
}

function html(frag) {
  const div = document.createElement('div');
  div.appendChild(frag);
  return div.innerHTML;
}

function renderToDoc(text) {
  const div = document.createElement('div');
  div.appendChild(render(text));
  return div;
}

// ---------------------------------------------------------------------------
// Sicherheit: rohes HTML bleibt Text
// ---------------------------------------------------------------------------
check('<script> erzeugt keine Elemente', () => {
  const d = renderToDoc('<script>alert(1)</script>');
  eq(d.querySelectorAll('script').length, 0);
  eq(d.querySelectorAll('p').length, 1);
  assert(d.textContent.includes('<script>'));
});

check('<img onerror> erzeugt keine Elemente', () => {
  const d = renderToDoc('<img src=x onerror=alert(1)>');
  eq(d.querySelectorAll('img').length, 0);
  assert(d.textContent.includes('<img'));
});

check('javascript:-Link ist kein Link', () => {
  const d = renderToDoc('[klick](javascript:alert(1))');
  eq(d.querySelectorAll('a').length, 0);
  assert(d.textContent.includes('javascript:alert(1)'));
});

check('data:-Link ist kein Link', () => {
  const d = renderToDoc('[klick](data:text/html,<script>)');
  eq(d.querySelectorAll('a').length, 0);
});

check('vbscript:-Link ist kein Link', () => {
  const d = renderToDoc('[klick](vbscript:msgbox)');
  eq(d.querySelectorAll('a').length, 0);
});

check('protokollrelle //host ist kein Link', () => {
  const d = renderToDoc('[klick](//evil.example/x)');
  eq(d.querySelectorAll('a').length, 0);
  assert(d.textContent.includes('//evil.example/x'));
});

check('Gross-/Kleinschreibung bei Protokollen', () => {
  const d = renderToDoc('[klick](HTTPS://example.com)');
  eq(d.querySelectorAll('a').length, 1);
  const a = d.querySelector('a');
  eq(a.getAttribute('href'), 'HTTPS://example.com');
});

check('https-Link mit rel/target/title', () => {
  const d = renderToDoc('[Text](https://example.com "Titel")');
  const a = d.querySelector('a');
  assert(a, 'kein Link');
  eq(a.getAttribute('href'), 'https://example.com');
  eq(a.getAttribute('target'), '_blank');
  eq(a.getAttribute('rel'), 'noopener noreferrer nofollow');
  eq(a.getAttribute('title'), 'Titel');
});

check('Bild-Syntax laedt kein <img>', () => {
  const d = renderToDoc('![alt](https://example.com/x.png)');
  eq(d.querySelectorAll('img').length, 0);
  const a = d.querySelector('a');
  assert(a, 'Bild wird zu Link');
  eq(a.getAttribute('href'), 'https://example.com/x.png');
  eq(a.textContent, 'alt');
});

// ---------------------------------------------------------------------------
// Inline
// ---------------------------------------------------------------------------
check('fett/kursiv/durch/code', () => {
  const d = renderToDoc('**fett** _kursiv_ ~~durch~~ `code` __auch__ *starke*');
  eq(d.querySelectorAll('strong').length, 2);
  eq(d.querySelectorAll('em').length, 2);
  eq(d.querySelectorAll('del').length, 1);
  eq(d.querySelectorAll('code').length, 1);
});

// Ein einzelnes Unterstrich-Paar am Wortanfang (wie __init__) ist strukturell
// nicht von echtem Unterstrich-fett (__bold__) zu unterscheiden; die
// Wortgrenzen-Regel (kein Buchstabe/Zahl/_ davor/danach) laesst __init__ als
// <strong> zu — das ist CommonMark-Verhalten. snake_case (einzelne _) bleibt
// trotzdem Text.
check('snake_case bleibt Text', () => {
  const d = renderToDoc('snake_case_name und foo_bar Wert');
  eq(d.querySelectorAll('em').length, 0);
  eq(d.querySelectorAll('strong').length, 0);
  assert(d.textContent.includes('snake_case_name'));
});

check('freie URL ohne Schlusspunkt und ohne unpaarige Klammer', () => {
  const d = renderToDoc('Siehe https://example.com/page. und (https://en.wikipedia.org/wiki/A_(B)) Ende.');
  const links = d.querySelectorAll('a');
  eq(links.length, 2);
  eq(links[0].getAttribute('href'), 'https://example.com/page');
  eq(links[1].getAttribute('href'), 'https://en.wikipedia.org/wiki/A_(B)');
});

check('Escapes', () => {
  const d = renderToDoc('\\*nicht\\* \\_kursiv\\_ \\`code\\`');
  eq(d.querySelectorAll('em').length, 0);
  eq(d.querySelectorAll('code').length, 0);
  assert(d.textContent.includes('*nicht*'));
});

check('Doppel-Backtick-Code', () => {
  const d = renderToDoc('``a`b``');
  const code = d.querySelector('code');
  assert(code, 'kein code-Element');
  eq(code.textContent, 'a`b');
});

check('Keine Links in Links', () => {
  const d = renderToDoc('[**fett** https://a.example](https://b.example)');
  const a = d.querySelector('a');
  eq(a.querySelectorAll('a').length, 0);
  eq(a.querySelectorAll('strong').length, 1);
});

// ---------------------------------------------------------------------------
// Blockelemente
// ---------------------------------------------------------------------------
check('Ueberschriften h3/h4/h6', () => {
  const d = renderToDoc('# Eins\n## Zwei\n###### Sechs');
  eq(d.querySelectorAll('h3').length, 1);
  eq(d.querySelectorAll('h4').length, 1);
  eq(d.querySelectorAll('h6').length, 1);
  eq(d.querySelectorAll('.md-h').length, 3);
});

check('Absatz mit <br>', () => {
  const d = renderToDoc('Zeile eins\nZeile zwei');
  const p = d.querySelector('p');
  assert(p, 'kein p');
  eq(p.querySelectorAll('br').length, 1);
});

check('Zitat', () => {
  const d = renderToDoc('> **fett** im Zitat');
  const bq = d.querySelector('blockquote');
  assert(bq, 'kein blockquote');
  eq(bq.querySelectorAll('strong').length, 1);
});

check('Trennlinie', () => {
  const d = renderToDoc('---\n***\n___');
  eq(d.querySelectorAll('hr').length, 3);
});

check('verschachtelte Liste (ul > li > ul)', () => {
  const d = renderToDoc('- eins\n  - tief\n- zwei');
  const uls = d.querySelectorAll('ul');
  eq(uls.length, 2);
  const inner = d.querySelector('li ul');
  assert(inner, 'keine verschachtelte ul');
  eq(inner.querySelectorAll('li').length, 1);
});

check('ol mit start="3"', () => {
  const d = renderToDoc('3. drei\n4. vier');
  const ol = d.querySelector('ol');
  assert(ol, 'kein ol');
  eq(ol.getAttribute('start'), '3');
});

check('ol mit Unterliste', () => {
  const d = renderToDoc('1. eins\n   - tief\n2. zwei');
  eq(d.querySelectorAll('ol').length, 1);
  eq(d.querySelectorAll('ul').length, 1);
});

check('"2024. Jahr" ist keine Liste', () => {
  const d = renderToDoc('2024. Jahr war spannend');
  eq(d.querySelectorAll('ol').length, 0);
  eq(d.querySelectorAll('p').length, 1);
});

check('Aufgabenliste mit Checkboxen', () => {
  const d = renderToDoc('- [ ] offen\n- [x] erledigt');
  eq(d.querySelectorAll('li.md-task').length, 2);
  const boxes = d.querySelectorAll('input[type="checkbox"]');
  eq(boxes.length, 2);
  eq(boxes[0].disabled, true);
  eq(boxes[1].checked, true);
});

check('Codeblock mit HTML im Inhalt bleibt Text, Sprachlabel, Kopieren-Button, Text danach als <p>', () => {
  const d = renderToDoc('```python\n<script>alert(1)</script>\n```\nDanach');
  const block = d.querySelector('.md-codeblock');
  assert(block, 'kein md-codeblock');
  eq(block.querySelectorAll('script').length, 0);
  eq(block.querySelector('code').textContent, '<script>alert(1)</script>');
  eq(block.querySelector('.md-lang').textContent, 'python');
  const btn = block.querySelector('button.md-copy');
  assert(btn, 'kein Kopieren-Button');
  eq(btn.getAttribute('type'), 'button');
  eq(d.querySelectorAll('p').length, 1);
});

check('ungeschlossener Block laeuft bis zum Ende', () => {
  const d = renderToDoc('```\nzeile 1\nzeile 2');
  const block = d.querySelector('.md-codeblock');
  assert(block, 'kein md-codeblock');
  eq(block.querySelector('code').textContent, 'zeile 1\nzeile 2');
});

check('Tilde-Block', () => {
  const d = renderToDoc('~~~js\nx=1\n~~~');
  const block = d.querySelector('.md-codeblock');
  assert(block, 'kein md-codeblock');
  eq(block.querySelector('.md-lang').textContent, 'js');
  eq(block.querySelector('code').textContent, 'x=1');
});

check('Tabelle mit Ausrichtung', () => {
  const d = renderToDoc('| a | b | c |\n|:--|--:|:-:|\n| 1 | 2 | 3 |');
  const wrap = d.querySelector('.md-table');
  assert(wrap, 'kein md-table');
  const table = wrap.querySelector('table');
  assert(table, 'keine table');
  eq(table.querySelectorAll('th').length, 3);
  eq(table.querySelectorAll('tbody tr').length, 1);
  const cells = table.querySelectorAll('tbody td');
  eq(cells[0].className, '');
  eq(cells[1].className, 'align-right');
  eq(cells[2].className, 'align-center');
});

check('Pipe ohne Trennzeile ist keine Tabelle', () => {
  const d = renderToDoc('| a | b |\n| 1 | 2 |');
  eq(d.querySelectorAll('table').length, 0);
  eq(d.querySelectorAll('p').length, 1);
});

check('leer/null', () => {
  eq(render(null).childNodes.length, 0);
  eq(render(undefined).childNodes.length, 0);
  eq(render('').childNodes.length, 0);
});

check('100001 Zeichen -> md-plain', () => {
  const big = 'x'.repeat(100001);
  const d = renderToDoc(big);
  eq(d.querySelectorAll('.md-plain').length, 1);
  eq(d.querySelector('.md-plain').textContent.length, 100001);
});

check('2000 Listenpunkte in unter 2 s', () => {
  const lines = [];
  for (let i = 0; i < 2000; i++) lines.push('- item ' + i);
  const t0 = Date.now();
  const d = renderToDoc(lines.join('\n'));
  const dt = Date.now() - t0;
  eq(d.querySelectorAll('li').length, 2000);
  assert(dt < 2000, 'zu langsam: ' + dt + 'ms');
});

check('CRLF wird normalisiert', () => {
  const d = renderToDoc('Zeile 1\r\nZeile 2\r\n\r\n## Kopf');
  eq(d.querySelectorAll('h4').length, 1);
  const p = d.querySelector('p');
  eq(p.querySelectorAll('br').length, 1);
});

const asyncChecks = [];

check('Kopieren funktioniert auf geklonte Nachricht', () => {
  // window.navigator.clipboard mocken
  let copied = null;
  dom.window.navigator.clipboard = {
    writeText: (t) => { copied = t; return Promise.resolve(); },
  };
  const d = document.createElement('div');
  d.appendChild(render('```js\nx=42\n```'));
  const clone = d.cloneNode(true);
  document.body.appendChild(clone);
  const btn = clone.querySelector('.md-copy');
  assert(btn, 'kein Button in der Klonen');
  btn.dispatchEvent(new dom.window.MouseEvent('click', { bubbles: true }));
  asyncChecks.push(new Promise((resolve) => {
    setTimeout(() => {
      try {
        eq(copied, 'x=42');
        passed++;
      } catch (e) {
        failures++;
        console.error('FAIL: Kopieren — ' + e.message);
      }
      document.body.removeChild(clone);
      resolve();
    }, 10);
  }));
});

// ---------------------------------------------------------------------------
// Ergebnis
// ---------------------------------------------------------------------------
Promise.all(asyncChecks).then(() => {
  console.log(`markdown_test: ${passed} bestanden, ${failures} fehlgeschlagen`);
  process.exit(failures > 0 ? 1 : 0);
});