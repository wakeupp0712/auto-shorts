// node capture.js <workdir>: screenshots article passages (plain + highlighted) named in marks.json {url, marks:[{id, text}]}.
// Writes <id>_a.png, <id>_b.png and caps.json {id: {rects, w, h}}. A passage that isn't really visible is left out.
const {chromium} = require('playwright-core'), fs = require('fs'), path = require('path');
const dir = process.argv[2], job = JSON.parse(fs.readFileSync(path.join(dir, 'marks.json')));

function locate(mark) {
  const squash = s => s.replace(/[\u2018\u2019]/g, "'").replace(/[\u201c\u201d]/g, '"').replace(/\s+/g, '').toLowerCase();
  const want = squash(mark);
  if (want.length < 2) return null;
  const el = [...document.querySelectorAll('h1,h2,h3,h4,p,li,blockquote,td,dd,pre,figcaption,div,span')]
    .filter(e => e.getBoundingClientRect().width > 150 && squash(e.textContent).includes(want))
    .sort((a, b) => a.textContent.length - b.textContent.length)[0];
  if (!el) return null;
  // the phrase may span several text nodes (<b>, <a>): map every non-space character back to its node
  const at = [], walk = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
  for (let n; n = walk.nextNode();) [...n.data].reduce((i, ch) => { if (ch.trim()) at.push([n, i, i + ch.length]); return i + ch.length; }, 0);
  const i = squash(at.map(([n, a, z]) => n.data.slice(a, z)).join('')).indexOf(want);
  const first = at[i], last = at[i + want.length - 1];
  if (!first || !last) return null;
  const hit = new Range(); hit.setStart(first[0], first[1]); hit.setEnd(last[0], last[2]);
  const cs = getComputedStyle(el);  // tightly set headlines: each line's highlight would cover the letters above it
  if (parseFloat(cs.lineHeight) < 1.3 * parseFloat(cs.fontSize)) el.style.setProperty('line-height', '1.3', 'important');
  hit.startContainer.parentElement.scrollIntoView({block: 'center', behavior: 'instant'});
  window.HIT = new Highlight(hit); window.HIT_RANGE = hit; window.HIT_EL = el;
  return true;
}

function measure() {
  const el = window.HIT_EL, all = new Range(); all.selectNodeContents(el);
  const lines = [];  // merge fragment boxes into text lines, so the crop never cuts a line in half
  for (const r of [...all.getClientRects()].filter(r => r.width > 1 && r.height > 4).sort((a, b) => a.top - b.top)) {
    const l = lines[lines.length - 1];
    if (l && r.top < l.bottom - Math.min(r.height, l.bottom - l.top) * .5) l.bottom = Math.max(l.bottom, r.bottom);
    else lines.push({top: r.top, bottom: r.bottom});
  }
  const hits = [...window.HIT_RANGE.getClientRects()].filter(r => r.width > 1);
  if (!hits.length || !lines.length) return null;
  const mid = hits[0], seen = document.elementFromPoint(mid.x + mid.width / 2, mid.y + mid.height / 2);
  if (!seen || !(el.contains(seen) || seen.contains(el))) return null;  // covered by a popup or paywall
  const eb = el.getBoundingClientRect(), left = Math.max(0, eb.left - 12), width = Math.min(innerWidth, eb.right + 12) - left;
  const top = Math.min(...hits.map(h => h.top)), bottom = Math.max(...hits.map(h => h.bottom));
  let a = lines.findIndex(l => l.bottom > top + 2), z = lines.findLastIndex(l => l.top < bottom - 2);
  if (a < 0 || z < a) return null;
  const limit = width * .45;  // about 4-5 lines: more is unreadable on a phone
  if (lines[z].bottom - lines[a].top > width * .7) return null;  // a big headline may be taller: it is still readable
  for (let grew = true; grew;) {
    grew = false;
    if (z + 1 < lines.length && lines[z + 1].bottom - lines[a].top < limit) { z++; grew = true; }
    if (a > 0 && lines[z].bottom - lines[a - 1].top < limit) { a--; grew = true; }
  }
  // breathe up to 12px, but never into the neighbouring line
  const up = a ? Math.max(0, Math.min(12, (lines[a].top - lines[a - 1].bottom) / 2)) : 12;
  const down = z + 1 < lines.length ? Math.max(0, Math.min(12, (lines[z + 1].top - lines[z].bottom) / 2)) : 12;
  const c = {x: left, y: lines[a].top - up, width, height: lines[z].bottom - lines[a].top + up + down};
  if (c.y < 0 || c.y + c.height > innerHeight) return null;
  // the page behind the text; the card continues in this colour
  let bg = 'rgb(255, 255, 255)';
  for (let e = el; e; e = e.parentElement) { const b = getComputedStyle(e).backgroundColor; if (!/, 0\)$|transparent/.test(b)) { bg = b; break; } }
  // only the quoted passage is drawn, so no slivers of neighbouring text show at the edges
  [el, ...el.querySelectorAll('*')].forEach(e => e.classList.add('keep'));
  el.classList.add('shot');
  [document.documentElement, document.body].forEach(e => e.style.setProperty('background', bg, 'important'));
  document.documentElement.classList.add('solo');
  return {clip: c, bg, rects: hits.map(q => [(q.x - c.x) / c.width, (q.y - c.y) / c.height, q.width / c.width, q.height / c.height])};
}

(async () => {
  const b = await chromium.launch({channel: 'chrome', chromiumSandbox: true}), caps = {};
  try {
    const ctx = await b.newContext({viewport: {width: 320, height: 900}, deviceScaleFactor: 3, bypassCSP: true, acceptDownloads: false});
    const p = await ctx.newPage();
    await p.goto(job.url, {waitUntil: 'domcontentloaded', timeout: 30000});
    await p.waitForLoadState('load', {timeout: 10000}).catch(() => {});
    await p.waitForTimeout(1500);
    await p.addStyleTag({content: '::highlight(q){background:#FFD21F;color:#131313} html.solo body *:not(.keep){visibility:hidden!important} html.solo .keep{list-style:none!important} html.solo .shot{visibility:visible!important}'});
    for (const m of job.marks) {
      try {
        // sticky headers, cookie bars and newsletter popups
        await p.evaluate(() => document.querySelectorAll('body *').forEach(e => {
          if (/fixed|sticky/.test(getComputedStyle(e).position)) e.style.setProperty('display', 'none', 'important'); }));
        await p.evaluate(() => { document.documentElement.classList.remove('solo');
          document.querySelectorAll('.keep').forEach(e => e.classList.remove('keep', 'shot')); });
        const found = await p.evaluate(locate, m.text);
        if (found) await p.waitForTimeout(500);  // lazy content settles after the scroll
        const r = found && await p.evaluate(measure);
        if (!r) { console.log(`capture ${m.id}: not visible on the page`); continue; }
        await p.evaluate(() => CSS.highlights.delete('q'));
        await p.screenshot({path: path.join(dir, m.id + '_a.png'), clip: r.clip});
        await p.evaluate(() => CSS.highlights.set('q', window.HIT));
        await p.screenshot({path: path.join(dir, m.id + '_b.png'), clip: r.clip});
        caps[m.id] = {rects: r.rects, bg: r.bg, w: r.clip.width, h: r.clip.height};
        console.log(`capture ${m.id}: ok`);
      } catch (e) { console.log(`capture ${m.id}: ${e.message.split('\n')[0]}`); }
    }
  } catch (e) { console.log('capture: ' + e.message.split('\n')[0]); }
  await b.close();
  fs.writeFileSync(path.join(dir, 'caps.json'), JSON.stringify(caps));
})();
