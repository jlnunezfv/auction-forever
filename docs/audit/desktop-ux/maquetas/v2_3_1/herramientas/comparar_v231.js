/* Before/after captures for the five v2.3.1 issues: the same situation in v2.3 and v2.3.1 (browser simulation, fictitious data).
   node comparar_v231.js <v2.3 pkg> <v2.3.1 pkg> <outdir>   → <outdir>/<n>_<name>_A.png (v2.3) and _B.png (v2.3.1), DSF 1 */
const { chromium } = require("playwright"); const path = require("path"); const fs = require("fs");
const [PA, PB, OUT] = process.argv.slice(2); fs.mkdirSync(OUT, { recursive: true });
const go = async (p, key) => { await p.locator(`#stage .win [data-go="${key}"]:visible`).first().click({ timeout: 1500 }).catch(() => {}); await p.waitForTimeout(150); };
const acceptArthas = async p => { await go(p, "flips"); await p.locator('#stage tr[data-pick="flip:8836"]').first().click({ timeout: 1500 }).catch(() => {});
  await p.locator("#stage .panel button", { hasText: "Accept" }).first().click({ timeout: 1500 }).catch(() => {}); await p.waitForTimeout(200); };
const S = [
  ["01_today_1280x720_150", "s=today&sc=recent&r=1280x720&z=150"],
  ["02_today_1366x768_150", "s=today&sc=recent&r=1366x768&z=150"],
  ["03_today_1366x768_100", "s=today&sc=recent&r=1366x768&z=100"],
  ["04_change_limit_5g_after_3s", "s=flips&sc=recent&r=1366x768&z=100", async p => { await acceptArthas(p); await go(p, "shopping");
    await p.locator('#stage [data-fid="openCap"]').first().click({ timeout: 1500 }).catch(() => {}); await p.fill("#capIn", "5").catch(() => {}); await p.waitForTimeout(3000); }],
  ["05_change_limit_negative", "s=shopping&sc=recent&r=1366x768&z=100", async p => {
    await p.locator('#stage [data-fid="openCap"]').first().click({ timeout: 1500 }).catch(() => {}); await p.fill("#capIn", "-3").catch(() => {}); await p.waitForTimeout(200); }],
  ["06_today_syncError_1366x768_100", "s=today&sc=syncError&r=1366x768&z=100"],
  ["07_today_while_writing_1920", "s=flips&sc=recent&r=1920x1080&z=100", async p => { await acceptArthas(p); await go(p, "today"); }],
  ["08_addon_sync_after_accept_1920", "s=flips&sc=recent&r=1920x1080&z=100", async p => { await acceptArthas(p); await p.waitForTimeout(3500); await go(p, "addonsync"); }],
  ["09_partialBuy_enter_wildSteelbloom_1366x768_150", "s=shopping&sc=partialBuy&r=1366x768&z=150", async p => {
    const row = p.locator("#stage tbody tr", { hasText: "Wild Steelbloom" }).first(); await row.scrollIntoViewIfNeeded().catch(() => {}); await row.focus().catch(() => {});
    await p.keyboard.press("Enter"); await p.waitForTimeout(200); }],
  ["10_today_manual_risk_1366x768_100", "s=today&sc=manual&r=1366x768&z=100"],
];
(async () => { const b = await chromium.launch();
  for (const [pkg, tag] of [[PA, "A"], [PB, "B"]]) for (const [name, hash, act] of S) {
    const p = await b.newPage({ viewport: { width: 2000, height: 1200 } });
    await p.goto("file://" + path.resolve(pkg, "prototipo.html") + "?bare=1&fresh=1&label=0&writems=3000#" + hash); await p.waitForTimeout(200);
    if (act) await act(p);
    const w = await p.$("#stage .win"); await w.screenshot({ path: path.join(OUT, `${name}_${tag}.png`) }); await p.close(); }
  await b.close(); console.log("ok", S.length, "pairs"); })();
