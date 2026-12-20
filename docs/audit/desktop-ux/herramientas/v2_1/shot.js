// usage: node shot.js out.png "s=today&sc=recent&r=1920x1080&z=100" [dsf] [label]
const { chromium } = require('playwright'); const path = require('path');
(async () => {
  const [out, hash, dsf, label] = process.argv.slice(2);
  const h = new URLSearchParams(hash); const [W, H] = (h.get('r') || '1920x1080').split('x').map(Number); const z = +(h.get('z') || 100) / 100;
  const w = +(h.get('w')) || Math.round(W / z), hh = +(h.get('h')) || Math.round(H / z) - 48;
  const b = await chromium.launch(); const p = await b.newPage({ viewport: { width: w, height: hh + (label === '0' ? 0 : 30) }, deviceScaleFactor: Number(dsf || 2) });
  const errs = []; p.on('pageerror', e => errs.push(String(e)));
  await p.goto('file://' + path.resolve(__dirname, '../pkg/prototipo.html') + '?bare=1' + (label === '0' ? '&label=0' : '') + '#' + hash); await p.waitForTimeout(250);
  await p.screenshot({ path: out }); if (errs.length) console.log(errs); await b.close();
})();
