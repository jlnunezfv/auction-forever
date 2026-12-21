/* Before/after captures: the same situation in v2.2 and v2.3 (browser simulation, fictitious data).
   node comparar.js <v2.2 pkg> <v2.3 pkg> <outdir>   → <outdir>/<n>_<name>_v22.png and _v23.png (DSF 1) */
const { chromium } = require("playwright"); const path = require("path"); const fs = require("fs");
const [P22, P23, OUT] = process.argv.slice(2); fs.mkdirSync(OUT, { recursive: true });
const acceptArthas = async p => { await p.locator('#stage tr[data-pick="flip:8836"]').first().click({ timeout: 1500 }).catch(() => {});
  await p.locator("#stage .panel button", { hasText: "Accept" }).first().click({ timeout: 1500 }).catch(() => {}); await p.waitForTimeout(400);
  await p.locator('#stage .win [data-go="shopping"]:visible').first().click({ timeout: 1500 }).catch(() => {}); await p.waitForTimeout(200); };
const S = [
  ["01_today_1366x768_150", "s=today&sc=recent&r=1366x768&z=150"],
  ["02_today_1920x1080_100", "s=today&sc=recent&r=1920x1080&z=100"],
  ["03_today_syncError_1366x768_150", "s=today&sc=syncError&r=1366x768&z=150"],
  ["04_today_oldData_1366x768_150", "s=today&sc=old&r=1366x768&z=150"],
  ["05_accept_arthas_then_shopping_1920", "s=flips&sc=recent&r=1920x1080&z=100", acceptArthas],
  ["06_shopping_partialBuy_1366x768_125", "s=shopping&sc=partialBuy&r=1366x768&z=125"],
  ["07_shopping_wildSteelbloom_1280x720_100", "s=shopping&sc=recent&r=1280x720&z=100"],
  ["08_b2a_installation_dialog_1366x768_100", "s=capacity_confirm&sc=recent&r=1366x768&z=100"],
  ["09_ctrlK_arthas_1366x768_100", "s=today&sc=recent&r=1366x768&z=100", async p => { await p.keyboard.press("Control+k"); await p.waitForTimeout(100); await p.keyboard.type("arthas"); await p.waitForTimeout(100); }],
  ["10_queue_invalidated_earthroot_1366x768_125", "s=queue&sc=invalidated&r=1366x768&z=125"],
  ["11_item_earthroot_1366x768_150", "s=item&item=2449&sc=recent&r=1366x768&z=150"],
  ["12_positions_1920", "s=positions&sc=recent&r=1920x1080&z=100"],
  ["13_maintenance_1920", "s=maintenance&sc=recent&r=1920x1080&z=100"],
  ["14_settings_essentials_1920", "s=essentials&sc=recent&r=1920x1080&z=100"],
];
(async () => { const b = await chromium.launch();
  for (const [pkg, tag] of [[P22, "v22"], [P23, "v23"]]) for (const [name, hash, act] of S) {
    const p = await b.newPage({ viewport: { width: 2000, height: 1200 } });
    await p.goto("file://" + path.resolve(pkg, "prototipo.html") + "?bare=1&fresh=1&label=0&writems=200#" + hash); await p.waitForTimeout(200);
    if (act) await act(p);
    const w = await p.$("#stage .win"); await w.screenshot({ path: path.join(OUT, `${name}_${tag}.png`) }); await p.close(); }
  await b.close(); console.log("ok", S.length, "pairs"); })();
