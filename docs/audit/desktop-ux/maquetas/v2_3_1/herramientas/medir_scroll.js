/* Scroll (logical px) needed on Today before the first "Queue" button of Sell opportunities is fully visible, 9 sizes.
   node medir_scroll.js <pkg> [scenario]   → JSON line per size (fictitious data, browser simulation) */
const { chromium } = require("playwright"); const path = require("path");
const [PKG, SC = "recent"] = process.argv.slice(2);
const SIZES = [["1280x720", 100], ["1280x720", 125], ["1280x720", 150], ["1366x768", 100], ["1366x768", 125], ["1366x768", 150], ["1920x1080", 100], ["1920x1080", 125], ["1920x1080", 150]];
(async () => { const b = await chromium.launch(); const p = await b.newPage({ viewport: { width: 2000, height: 1200 } }); const out = {};
  for (const [r, z] of SIZES) { await p.goto(`file://${path.resolve(PKG, "prototipo.html")}?bare=1&fresh=1&label=0#s=today&sc=${SC}&r=${r}&z=${z}`); await p.reload(); await p.waitForTimeout(150);
    out[`${r}@${z}`] = await p.evaluate(() => { const pg = document.querySelector("#stage .page"); const q = [...document.querySelectorAll("#stage .a-sell button")].find(x => /Queue/.test(x.innerText) && x.checkVisibility());
      if (!q) return null; return Math.round(Math.max(0, q.getBoundingClientRect().bottom - pg.getBoundingClientRect().bottom)); }); }
  await b.close(); console.log(JSON.stringify(out)); })();
