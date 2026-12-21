// Automated layout check of the prototype window at small sizes (P-13). Not just "no JS errors":
//  1. no two visible interactive elements overlap (outside the open dialog, which is modal)
//  2. every button / interactive element is reachable: not cut by an overflow:hidden ancestor and, after scrolling it into
//     view, it is the element actually hit at its centre (not covered, still inside the window)
//  3. headers (page title, card titles, table headers, KPI labels, tabs, sub-navigation, section labels) not clipped/truncated
//  4. minimum font size (logical px, after the app text size) >= 10 px
//  5. list and detail panel never stacked (they must not fight for height): side by side, or the panel replaces the list
// usage: node layout_check.js [out.json] [--quick]
const { chromium } = require('playwright'); const path = require('path'); const fs = require('fs');
const URL = 'file://' + (process.env.PKG || path.resolve(__dirname, '../prototipo.html'));
const SIZES = [['1366x768@100', 1366, 768, 100], ['1366x768@125', 1366, 768, 125], ['1366x768@150', 1366, 768, 150], ['1280x720@100', 1280, 720, 100]];
const MINFONT = 10;
async function probe(page) {
  return page.evaluate((MINFONT) => {
    const win = document.querySelector('.win'); if (!win) return { overlap: [], covered: [], hcut: [], clipped: [], unreachable: [], headers: [], font: [], stacked: [], hscroll: [], minFont: 99, nowin: true }; const W0 = win.getBoundingClientRect(); const ts = +win.dataset.ts || 1;
    const out = { overlap: [], clipped: [], unreachable: [], headers: [], font: [], stacked: [], hscroll: [], minFont: 99 };
    const vis = el => { const r = el.getBoundingClientRect(); if (r.width < 1 || r.height < 1) return false; const cs = getComputedStyle(el); return cs.visibility !== 'hidden' && cs.display !== 'none' && (!el.checkVisibility || el.checkVisibility()); };
    const name = el => (el.tagName.toLowerCase() + (el.className && typeof el.className === 'string' ? '.' + el.className.trim().split(/\s+/).join('.') : '') + ' "' + (el.textContent || el.value || '').trim().replace(/\s+/g, ' ').slice(0, 40) + '"');
    const dlg = win.querySelector('.modal') || win.querySelector('.palette') || (win.classList.contains('side-open') && getComputedStyle(win.querySelector('.sideback')).display !== 'none' ? win.querySelector('.side') : null);
    const scope = dlg || win;
    const inter = [...scope.querySelectorAll('button, [data-go], [data-act], [data-pick]:not(tr), .lens span, .tabs span, .subnav span, input, select')].filter(vis);
    // 1 overlaps
    const rects = inter.map(e => e.getBoundingClientRect());
    for (let i = 0; i < inter.length; i++) for (let j = i + 1; j < inter.length; j++) {
      const a = inter[i], b = inter[j]; if (a.contains(b) || b.contains(a)) continue;
      const r1 = rects[i], r2 = rects[j]; const w = Math.min(r1.right, r2.right) - Math.max(r1.left, r2.left), h = Math.min(r1.bottom, r2.bottom) - Math.max(r1.top, r2.top);
      if (w > 2 && h > 2) out.overlap.push(name(a) + ' × ' + name(b));
    }
    // 2a clipped by an overflow:hidden ancestor (cannot be scrolled to)
    const clippedBy = el => { const r = el.getBoundingClientRect(); for (let p = el.parentElement; p && p !== win.parentElement; p = p.parentElement) { const cs = getComputedStyle(p), pr = p.getBoundingClientRect();
        const ox = r.left < pr.left - 1 || r.right > pr.right + 1, oy = r.top < pr.top - 1 || r.bottom > pr.bottom + 1;
        if ((ox && /auto|scroll/.test(cs.overflowX)) || (oy && /auto|scroll/.test(cs.overflowY))) return clippedBy(p);   // reachable by scrolling p, if p is
        if ((ox && /hidden|clip/.test(cs.overflowX)) || (oy && /hidden|clip/.test(cs.overflowY))) return p; if (p === win) break; } return null; };
    // visible part of an element given its scrolling/clipping ancestors
    const visRect = el => { const q = el.getBoundingClientRect(); let l = q.left, t = q.top, r = q.right, b = q.bottom;
      for (let p = el.parentElement; p && p !== win.parentElement; p = p.parentElement) { const cs = getComputedStyle(p); if (cs.overflowX !== 'visible' || cs.overflowY !== 'visible') { const pr = p.getBoundingClientRect(); l = Math.max(l, pr.left); t = Math.max(t, pr.top); r = Math.min(r, pr.right); b = Math.min(b, pr.bottom); } if (p === win) break; }
      return { l, t, r, b }; };
    for (const el of inter) { const p = clippedBy(el); if (p) out.clipped.push(name(el) + ' cut by ' + name(p).slice(0, 40)); }
    // 2b reachable: scroll into view, must be the element hit at its centre and inside the window
    const stage = document.getElementById('stage');
    for (const el of inter.filter(e => e.matches('button, .btn, [data-go], [data-act], .det'))) {
      el.scrollIntoView({ block: 'center', inline: 'center' }); const W1 = win.getBoundingClientRect(); const r = el.getBoundingClientRect();
      const moved = Math.abs(W1.left - W0.left) > 1 || Math.abs(W1.top - W0.top) > 1; if (moved) { stage.scrollTop = 0; stage.scrollLeft = 0; window.scrollTo(0, 0); }
      const cx = r.left + r.width / 2, cy = r.top + r.height / 2; const hit = document.elementFromPoint(cx, cy);
      const inside = cx >= W0.left && cx <= W0.right && cy >= W0.top && cy <= W0.bottom;
      if (moved || !inside || !hit || !(hit === el || el.contains(hit))) out.unreachable.push(name(el) + (moved ? ' (outside the window)' : hit ? ' (covered by ' + name(hit).slice(0, 50) + ')' : ''));
    }
    win.querySelectorAll('.page, .tw, .panel, .side, .subnav').forEach(e => { e.scrollTop = 0; e.scrollLeft = 0; });
    // 3 headers
    const heads = [...scope.querySelectorAll('.h1, .card h3, th, .kpi>span, .subnav span, .tabs span, .lv, .sect, .panel h2, .mh b, .side .it .lbl')].filter(vis);
    for (const el of heads) { const p = clippedBy(el); if (p) { out.headers.push(name(el) + ' cut by ' + name(p).slice(0, 40)); continue; }
      const cs = getComputedStyle(el); if (cs.display !== 'inline' && el.scrollWidth > el.clientWidth + 1 && /hidden|clip/.test(cs.overflowX)) out.headers.push(name(el) + ' truncated'); }
    // 3a table headers cut at the edge of their scroll box (column only reachable by horizontal scrolling)
    out.hcut = [];
    for (const el of [...scope.querySelectorAll('th')].filter(vis)) { const q = el.getBoundingClientRect(), v2 = visRect(el); if (q.right - v2.r > 2 || v2.l - q.left > 2) out.hcut.push(name(el).slice(0, 40)); }
    // 3b text covered by another element (sticky headers, panels or cards drawn over content) — visible part only
    out.covered = [];
    const texts = [...scope.querySelectorAll('*')].filter(e => [...e.childNodes].some(c => c.nodeType === 3 && c.textContent.trim()) && !e.closest('svg') && vis(e));
    for (const el of texts) { const v2 = visRect(el); if (v2.r - v2.l < 4 || v2.b - v2.t < 4) continue; const cx = (v2.l + v2.r) / 2, cy = (v2.t + v2.b) / 2;
      const hit = document.elementFromPoint(cx, cy); if (!hit || hit === el || el.contains(hit) || hit.contains(el)) continue;
      const th = hit.closest('th'); if (th && th.closest('table') === el.closest('table')) continue;   // own sticky header over a scrolled row
      if (hit.closest('.toast')) continue;
      out.covered.push(name(el).slice(0, 50) + ' under ' + name(hit).slice(0, 50)); }
    // 4 font size
    const walker = document.createTreeWalker(scope, NodeFilter.SHOW_TEXT); let tn;
    while ((tn = walker.nextNode())) { if (!tn.textContent.trim()) continue; const el = tn.parentElement; if (!el || !vis(el) || el.closest('svg')) continue;
      const fs = parseFloat(getComputedStyle(el).fontSize) * ts; if (fs < out.minFont) out.minFont = fs; if (fs < MINFONT - 0.01) out.font.push(name(el) + ' ' + fs.toFixed(1) + 'px'); }
    // 5 stacked list/detail
    win.querySelectorAll('.split').forEach(sp => { const l = sp.querySelector(':scope>.left'), pn = sp.querySelector(':scope>.panel'); if (l && pn && vis(l) && vis(pn)) { const a = l.getBoundingClientRect(), b = pn.getBoundingClientRect(); if (b.top >= a.bottom - 2) out.stacked.push('panel below list'); } });
    const pg = win.querySelector('.page'); if (pg && pg.scrollWidth > pg.clientWidth + 2) out.hscroll.push(`page ${pg.scrollWidth} > ${pg.clientWidth}`);
    return out;
  }, MINFONT);
}
(async () => {
  const outFile = process.argv[2] || path.join(__dirname, 'layout_report.json'); const quick = process.argv.includes('--quick');
  const b = await chromium.launch(); const errs = [];
  const keys = await (async () => { const p = await b.newPage(); await p.goto(URL + '#s=today'); const k = await p.evaluate(() => AFUI.SCREENS.map(s => s.key)); await p.close(); return k; })();
  let variants = keys.map(k => ['s=' + k + '&sc=recent', k]).concat([
    ['s=positions&sc=recent&d=1', 'positions+detail'], ['s=flips&sc=recent&d=1', 'flips+detail'], ['s=flips_held&sc=recent&d=1', 'flips_held+detail'],
    ['s=positions&sc=old&d=1', 'positions+detail (old)'], ['s=positions&sc=old', 'positions (old)'], ['s=today&sc=old', 'today (old)'], ['s=today&sc=aging', 'today (aging)'], ['s=today&sc=unknown', 'today (unknown)'],
    ['s=item&sc=old', 'item (old)'], ['s=queue&sc=manual', 'queue (manual)'], ['s=positions&sc=largeInv', 'positions (large)'], ['s=inventory&sc=largeInv', 'inventory (large)'],
    ['s=positions&sc=recent&cols=1', 'positions all columns'], ['s=positions&sc=recent&dn=compact', 'positions compact'], ['s=today&sc=recent&ts=125', 'today text 125 %'],
    ['s=positions&sc=recent&ts=125&d=1', 'positions+detail text 125 %'], ['s=today&sc=recent&side=1', 'today sidebar expanded'], ['s=queue&sc=recent&modal=exc:manual price 1s 46c for 1,206 Earthroot (entry Q4)', 'exception dialog']]);
  const report = {}; let n = 0;
  if (process.argv.includes('--matrix')) {   // every screen × every scenario at the smallest window
    const scs = await (async () => { const p = await b.newPage(); await p.goto(URL + '#s=today'); const k = await p.evaluate(() => AF.SCENARIOS.map(s => s[0])); await p.close(); return k; })();
    variants.length = 0; for (const sc of scs) for (const k of keys) variants.push(['s=' + k + '&sc=' + sc, k + ' (' + sc + ')']);
  }
  for (const [label, W, H, z] of (quick ? SIZES.slice(1, 2) : SIZES)) {
    const w = Math.round(W / (z / 100)), h = Math.round(H / (z / 100)) - 48;
    const ctx = await b.newContext({ viewport: { width: w, height: h }, deviceScaleFactor: 1 }); const page = await ctx.newPage();
    page.on('pageerror', e => errs.push(label + ': ' + e)); page.on('console', m => { if (m.type() === 'error') errs.push(label + ': ' + m.text()); });
    const res = { window: `${w}×${h}`, screens: 0, fail: {}, minFont: 99, hscroll: [], expected: [] };
    for (const [hash, vname] of variants) {
      await page.goto(`${URL}?bare=1&label=0&n=${n++}#${hash}&r=${W}x${H}&z=${z}`); await page.waitForTimeout(30);
      const o = await probe(page); res.screens++; res.minFont = Math.min(res.minFont, o.minFont);
      if (/all columns/.test(vname) && o.hcut.length) { res.expected.push(vname + ': horizontal scroll for ' + o.hcut.length + ' column(s), asked for by the user'); o.hcut = []; }
      for (const k of ['overlap', 'covered', 'hcut', 'clipped', 'unreachable', 'headers', 'font', 'stacked']) if (o[k].length) (res.fail[k] = res.fail[k] || []).push(vname + ': ' + o[k].slice(0, 4).join(' | ') + (o[k].length > 4 ? ` (+${o[k].length - 4})` : ''));
      if (o.hscroll.length) res.hscroll.push(vname);
    }
    report[label] = res; await ctx.close();
    console.log(label, res.window, 'screens', res.screens, 'failures:', Object.fromEntries(Object.entries(res.fail).map(([k, v]) => [k, v.length])), 'min font', res.minFont.toFixed(1), 'page h-scroll:', res.hscroll.length);
  }
  fs.writeFileSync(outFile, JSON.stringify({ report, pageErrors: errs }, null, 1));
  const total = Object.values(report).reduce((a, r) => a + Object.values(r.fail).reduce((x, v) => x + v.length, 0), 0);
  console.log(errs.length ? errs.slice(0, 5) : 'no page errors', '· total failing screen×check:', total);
  await b.close(); process.exit(total || errs.length ? 1 : 0);
})();
