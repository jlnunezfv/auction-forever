// Renders PNG shots of the prototype v2.1 (bare mode). Output PNGs go to argv[2]; convert to WebP afterwards (to_webp.py).
const { chromium } = require('playwright'); const path = require('path');
const URL = 'file://' + path.resolve(__dirname, '../pkg/prototipo.html');
const SC = ['recent', 'aging', 'old', 'unknown', 'syncPending', 'syncError', 'emptyInv', 'largeInv', 'profitPos', 'losingPos', 'blocked', 'invalidated', 'manual', 'accepted', 'partialBuy', 'partialSell'];
const SCREEN_FOR = { recent: 'positions', aging: 'positions', old: 'positions', unknown: 'positions', syncPending: 'queue', syncError: 'addonsync', emptyInv: 'inventory', largeInv: 'positions', profitPos: 'positions', losingPos: 'positions',
  blocked: 'flips_held', invalidated: 'queue', manual: 'shopping', accepted: 'shopping', partialBuy: 'positions', partialSell: 'positions' };
(async () => {
  const out = process.argv[2]; const b = await chromium.launch(); const errs = []; let n = 0;
  async function shot(name, hash, w, h, dsf) {
    const ctx = await b.newContext({ viewport: { width: w, height: h + 30 }, deviceScaleFactor: dsf }); const p = await ctx.newPage();
    p.on('pageerror', e => errs.push(name + ': ' + e)); p.on('console', m => { if (m.type() === 'error') errs.push(name + ': ' + m.text()); });
    await p.goto(URL + '?bare=1&n=' + (n++) + '#' + hash); await p.waitForTimeout(150); await p.screenshot({ path: path.join(out, name + '.png') }); await ctx.close();
  }
  const keys = await (async () => { const ctx = await b.newContext(); const p = await ctx.newPage(); await p.goto(URL + '#s=today'); const k = await p.evaluate(() => AFUI.SCREENS.map(s => s.key)); await ctx.close(); return k; })();
  // A) every screen, 1920x1080 @100 % (window 1920x1032), DSF 2
  for (const k of keys) await shot('screen_' + k, `s=${k}&sc=recent&r=1920x1080&z=100`, 1920, 1032, 2);
  await shot('screen_item_khadgar', 's=item&item=3358&sc=recent&r=1920x1080&z=100', 1920, 1032, 2);
  await shot('screen_today_light', 's=today&sc=recent&r=1920x1080&z=100&t=light', 1920, 1032, 2);
  // B) each scenario on the screen where it shows most + Today
  for (const sc of SC) { await shot(`scenario_${sc}_today`, `s=today&sc=${sc}&r=1920x1080&z=100`, 1920, 1032, 2); await shot(`scenario_${sc}_${SCREEN_FOR[sc]}`, `s=${SCREEN_FOR[sc]}&sc=${sc}&r=1920x1080&z=100`, 1920, 1032, 2); }
  await shot('scenario_old_item', 's=item&sc=old&r=1920x1080&z=100', 1920, 1032, 2);
  await shot('scenario_old_inventory', 's=inventory&sc=old&r=1920x1080&z=100', 1920, 1032, 2);
  await shot('scenario_aging_item', 's=item&sc=aging&r=1920x1080&z=100', 1920, 1032, 2);
  // C) resolution x Windows scaling matrix: physical pixels (DSF = Windows scale)
  for (const [W, H] of [[1280, 720], [1366, 768], [1920, 1080], [2560, 1440], [3840, 2160]]) for (const z of [100, 125, 150]) for (const k of ['today', 'positions']) {
    const w = Math.round(W / (z / 100)), h = Math.round(H / (z / 100)) - 48; await shot(`res_${W}x${H}_${z}_${k}`, `s=${k}&sc=recent&r=${W}x${H}&z=${z}`, w, h, z / 100); }
  // D) small windows: the list ↔ detail pattern, sidebar, columns, text size, density (P-01, P-02, P-13)
  const small = [['1366x768', 125], ['1366x768', 150], ['1280x720', 100], ['1366x768', 100]];
  for (const [r, z] of small) { const [W, H] = r.split('x').map(Number), w = Math.round(W / (z / 100)), h = Math.round(H / (z / 100)) - 48;
    await shot(`small_${r}_${z}_positions_detail`, `s=positions&sc=recent&d=1&r=${r}&z=${z}`, w, h, z / 100);
    await shot(`small_${r}_${z}_flips_detail`, `s=flips&sc=recent&d=1&r=${r}&z=${z}`, w, h, z / 100);
    await shot(`small_${r}_${z}_queue`, `s=queue&sc=recent&r=${r}&z=${z}`, w, h, z / 100);
    await shot(`small_${r}_${z}_inventory`, `s=inventory&sc=recent&r=${r}&z=${z}`, w, h, z / 100); }
  await shot('small_1366x768_125_positions_allcolumns', 's=positions&sc=recent&cols=1&r=1366x768&z=125', 1093, 518, 1.25);
  await shot('small_1366x768_125_today_sidebar_expanded', 's=today&sc=recent&side=1&r=1366x768&z=125', 1093, 518, 1.25);
  await shot('small_1366x768_125_positions_old_detail', 's=positions&sc=old&d=1&r=1366x768&z=125', 1093, 518, 1.25);
  await shot('pref_1920x1080_100_today_text125', 's=today&sc=recent&ts=125&r=1920x1080&z=100', 1920, 1032, 1);
  await shot('pref_1920x1080_100_positions_compact', 's=positions&sc=recent&dn=compact&r=1920x1080&z=100', 1920, 1032, 1);
  await shot('pref_3840x2160_100_preferences', 's=preferences&sc=recent&r=3840x2160&z=100', 3840, 2112, 1);
  await shot('dialog_exception_wait', 's=queue&sc=recent&modal=exc:manual price 1s 46c for 804 Earthroot (entry Q4)&r=1920x1080&z=100', 1920, 1032, 2);
  console.log(errs.length ? errs : 'no page errors', n, 'shots'); await b.close();
})();
