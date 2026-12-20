// Unzips prototipo_v2_1.zip into a temp dir and checks it offline via file://
const { chromium } = require('playwright'); const path = require('path'); const fs = require('fs'); const os = require('os'); const { execSync } = require('child_process');
(async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'protov21-')); execSync(`unzip -q ${path.resolve(__dirname, '../prototipo_v2_1.zip')} -d ${dir}`);
  const root = path.join(dir, 'prototipo_v2_1'); const b = await chromium.launch(); const p = await b.newPage({ viewport: { width: 1600, height: 1000 } });
  const errs = [], net = [];
  p.on('pageerror', e => errs.push(String(e))); p.on('console', m => { if (m.type() === 'error') errs.push(m.text()); });
  p.on('request', r => { if (!r.url().startsWith('file://') && !r.url().startsWith('data:')) net.push(r.url()); });
  p.on('requestfailed', r => errs.push('failed: ' + r.url()));
  await p.goto('file://' + path.join(root, 'ABRIR_PROTOTIPO.html')); await p.waitForTimeout(1200);
  const landing = await p.evaluate(() => location.pathname.endsWith('prototipo.html') && document.querySelector('.doc h1') && document.querySelector('.doc h1').textContent);
  const keys = await p.evaluate(() => AFUI.SCREENS.map(s => s.key));
  let bad = [];
  for (const k of keys) { await p.evaluate(k => { location.hash = 's=' + k + '&sc=recent'; }, k); await p.reload(); await p.waitForTimeout(60);
    const t = await p.evaluate(() => document.getElementById('stage').innerText); if (!t.includes('FICTITIOUS') || /undefined|NaN/.test(t)) bad.push(k); }
  await p.evaluate(() => { location.hash = 's=today&sc=recent'; }); await p.reload(); await p.waitForTimeout(100);
  await p.keyboard.press('Control+3'); const k1 = await p.evaluate(() => location.hash);
  await p.keyboard.press('F1'); const k2 = await p.evaluate(() => location.hash);
  await p.keyboard.press('Control+k'); const k3 = await p.evaluate(() => location.hash);
  await p.evaluate(() => { location.hash = 's=positions&sc=recent&cmp=1'; }); await p.reload(); await p.waitForTimeout(400);
  const imgOk = await p.evaluate(() => [...document.images].every(i => i.complete && i.naturalWidth > 0) && document.images.length > 0);
  await p.evaluate(() => { location.hash = 's=guide'; }); await p.reload(); const guide = await p.evaluate(() => document.querySelector('.doc h1').textContent);
  // also run check.js from the unzipped copy, and the exception + small-window paths
  await p.setViewportSize({ width: 911, height: 600 });
  await p.evaluate(() => { location.hash = 's=positions&sc=old&r=1366x768&z=150&d=1'; }); await p.reload(); await p.waitForTimeout(200);
  const small = await p.evaluate(() => !!document.querySelector('.win.detail-on, .win .pback'));
  const chk = execSync('node check.js', { cwd: root }).toString().trim().split('\n').pop();
  const files = fs.readdirSync(root);
  console.log(JSON.stringify({ dir: root, files, landing, screens: keys.length, badScreens: bad, shortcuts: { ctrl3: k1.split('&')[0], f1: k2.split('&')[0], ctrlK: k3.split('&')[0] }, compareImageLoaded: imgOk, guide, small, check: chk, pngCount: fs.readdirSync(path.join(root, 'png')).length, consoleErrors: errs, networkRequests: net }, null, 1));
  await b.close(); process.exit(errs.length || net.length || bad.length || !imgOk || !landing ? 1 : 0);
})();
