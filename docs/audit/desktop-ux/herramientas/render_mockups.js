const { chromium } = require('playwright');
const path = require('path');
(async () => {
  const [file, outDir, dsf] = process.argv.slice(2);
  const b = await chromium.launch();
  const p = await b.newPage({ viewport: { width: 1500, height: 960 }, deviceScaleFactor: Number(dsf || 2) });
  const errs = [];
  p.on('pageerror', e => errs.push(String(e)));
  const url = 'file://' + path.resolve(file);
  await p.goto(url + '?bare=1#B_main');
  const keys = await p.$$eval('.nav a', as => as.map(a => a.dataset.k));
  for (const k of keys) {
    await p.goto(url + '?bare=1#' + k); await p.waitForTimeout(150);
    const el = await p.$('#screen > *');
    await el.screenshot({ path: path.join(outDir, k + '.png') });
  }
  console.log(keys.length, 'shots', errs.length ? errs : 'no errors');
  await b.close();
})();
