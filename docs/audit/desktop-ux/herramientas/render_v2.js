// Renders PNG shots of the prototype (bare mode). Output PNGs go to argv[2]; convert to WebP afterwards.
const { chromium } = require('playwright'); const path = require('path');
const URL = 'file://' + path.resolve(__dirname, '../maquetas/v2/prototipo.html');
const SC = ['recent','old','unknown','syncPending','syncError','emptyInv','largeInv','profitPos','losingPos','blocked','invalidated','manual','accepted','partialBuy','partialSell'];
const SCREEN_FOR = { recent:'today', old:'flips', unknown:'positions', syncPending:'queue', syncError:'addonsync', emptyInv:'inventory', largeInv:'positions', profitPos:'positions', losingPos:'positions',
  blocked:'flips_held', invalidated:'queue', manual:'shopping', accepted:'shopping', partialBuy:'positions', partialSell:'queue' };
(async () => {
  const out = process.argv[2]; const b = await chromium.launch(); const errs = [];
  async function shot(name, hash, w, h, dsf) {
    const ctx = await b.newContext({ viewport: { width: w, height: h + 30 }, deviceScaleFactor: dsf }); const p = await ctx.newPage();
    p.on('pageerror', e => errs.push(name + ': ' + e)); p.on('console', m => { if (m.type() === 'error') errs.push(name + ': ' + m.text()); });
    await p.goto(URL + '?bare=1#' + hash); await p.waitForTimeout(150); await p.screenshot({ path: path.join(out, name + '.png') }); await ctx.close();
  }
  const keys = await (async () => { const ctx = await b.newContext(); const p = await ctx.newPage(); await p.goto(URL + '#s=today'); const k = await p.evaluate(() => AFUI.SCREENS.map(s => s.key)); await ctx.close(); return k; })();
  // A) every screen, 1920x1080 @100 % (window 1920x1032), for humans at DSF 2
  for (const k of keys) await shot('screen_' + k, `s=${k}&sc=recent&r=1920x1080&z=100`, 1920, 1032, 2);
  await shot('screen_item_khadgar', 's=item&item=3358&sc=recent&r=1920x1080&z=100', 1920, 1032, 2);
  await shot('screen_today_light', 's=today&sc=recent&r=1920x1080&z=100&t=light', 1920, 1032, 2);
  // B) each scenario on the screen where it shows most + Today
  for (const sc of SC) { await shot(`scenario_${sc}_today`, `s=today&sc=${sc}&r=1920x1080&z=100`, 1920, 1032, 2); await shot(`scenario_${sc}_${SCREEN_FOR[sc]}`, `s=${SCREEN_FOR[sc]}&sc=${sc}&r=1920x1080&z=100`, 1920, 1032, 2); }
  // C) resolution x Windows scaling matrix: physical pixels (DSF = Windows scale)
  for (const [W, H] of [[1366, 768], [1920, 1080], [2560, 1440], [3840, 2160]]) for (const z of [100, 125, 150]) for (const k of ['today', 'positions']) {
    const w = Math.round(W / (z / 100)), h = Math.round(H / (z / 100)) - 48; await shot(`res_${W}x${H}_${z}_${k}`, `s=${k}&sc=recent&r=${W}x${H}&z=${z}`, w, h, z / 100); }
  console.log(errs.length ? errs : 'no page errors'); await b.close();
})();
