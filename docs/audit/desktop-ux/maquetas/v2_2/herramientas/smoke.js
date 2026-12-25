const { chromium } = require('playwright'); const path = require('path');
(async () => {
  const b = await chromium.launch(); const p = await b.newPage({ viewport: { width: 1700, height: 1000 } });
  const errs = []; p.on('pageerror', e => errs.push(String(e))); p.on('console', m => { if (m.type() === 'error') errs.push(m.text()); });
  const url = 'file://' + path.resolve(process.argv[2] || ''+path.resolve(__dirname,'../prototipo.html')+'');
  await p.goto(url + '#s=today'); await p.waitForTimeout(300);
  const keys = await p.evaluate(() => AFUI.SCREENS.map(s => s.key));
  const scs = await p.evaluate(() => AF.SCENARIOS.map(s => s[0]));
  for (const sc of scs) for (const k of keys) { await p.evaluate(([k, sc]) => { location.hash = `s=${k}&sc=${sc}`; }, [k, sc]); await p.evaluate(() => new Promise(r => setTimeout(r, 0)));
    await p.reload(); const t = await p.evaluate(() => document.getElementById('stage').innerText); if (/undefined|NaN/.test(t)) errs.push(`${sc}/${k}: undefined/NaN in text`); }
  console.log(keys.length, 'screens x', scs.length, 'scenarios;', errs.length ? errs.slice(0, 20) : 'no errors');
  await b.close();
})();
