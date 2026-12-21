/* Task metrics per resolution (automated, browser simulation, fictitious data). NOT a test with users.
   node metricas_v23.js <pkg-dir> <label> <out.json>
   For each of 9 window sizes (1280×720, 1366×768, 1920×1080 at 100/125/150 %) and each task: steps (clicks + keys the
   script needed), scroll (px the user must scroll to see the target, 0 = visible at once), errors (failed expectations
   + JS errors), ok. The same script runs on v2.2 and v2.3. */
const { chromium } = require("playwright");
const path = require("path"), fs = require("fs");
const PKG = path.resolve(process.argv[2]), LABEL = process.argv[3], OUT = process.argv[4];
const URL = "file://" + path.join(PKG, "prototipo.html");
const RES = [["1280x720", 100], ["1280x720", 125], ["1280x720", 150], ["1366x768", 100], ["1366x768", 125], ["1366x768", 150], ["1920x1080", 100], ["1920x1080", 125], ["1920x1080", 150]];
let page, jsErr = [];
async function open(hash, r, z) { await page.goto(`${URL}?bare=1&fresh=1&writems=100&label=0#${hash}&r=${r}&z=${z}`); await page.evaluate(() => { try { sessionStorage.clear(); } catch (e) {} }); await page.reload(); await page.waitForTimeout(100); }
/* px to scroll (down or right) before the element is fully inside the page viewport; null if not found / not shown */
const scrollNeed = sel => page.evaluate(s => { const pg = document.querySelector("#stage .page"); const e = [...document.querySelectorAll(s)].find(x => x.checkVisibility && x.checkVisibility());
  if (!pg || !e) return null; const P = pg.getBoundingClientRect(), r = e.getBoundingClientRect(); let tw = e.closest(".tw"), extra = 0;
  if (tw) { const T = tw.getBoundingClientRect(); extra = Math.max(0, r.bottom - T.bottom) + Math.max(0, r.right - T.right); }
  return Math.round(Math.max(0, r.bottom - P.bottom) + Math.max(0, r.right - P.right) + extra); }, sel);
async function tryClick(loc, m) { try { await loc.first().click({ timeout: 1200 }); m.steps++; await page.waitForTimeout(70); return true; } catch (e) { m.errors.push("cannot click " + (m.cur || "")); return false; } }
async function navTo(key, m) { let el = page.locator(`#stage .win [data-go="${key}"]:visible`);
  if (!(await el.count())) { const first = await page.evaluate(k => { const d = AFUI.DESTS.find(d => d[3].some(x => x[0] === k)); return d ? d[3][0][0] : null; }, key);
    if (first) await tryClick(page.locator(`#stage .side [data-go="${first}"]`), m); el = page.locator(`#stage .win [data-go="${key}"]:visible`); }
  m.cur = "nav " + key; return tryClick(el, m); }
const TASKS = {
  "1 Today: sync, risk, next action": async (r, z) => { const m = { steps: 0, errors: [] }; await open("s=today&sc=recent", r, z);
    const sels = (await page.locator("[data-cell]").count()) ? ['[data-cell="sync"]', '[data-cell="risk"]', '[data-cell="next"]'] : [".a-sync", ".a-risk .risk", ".a-act .act"];
    let sc = 0; for (const s of sels) { const v = await scrollNeed(s); if (v === null) m.errors.push("missing " + s); else sc = Math.max(sc, v); }
    m.scroll = sc; m.ok = !m.errors.length && sc === 0; return m; },
  "2 Accept Arthas' Tears → Shopping list": async (r, z) => { const m = { steps: 0, errors: [] }; await open("s=today&sc=recent", r, z);
    await navTo("flips", m); m.cur = "row"; await tryClick(page.locator('#stage tr[data-pick="flip:8836"]'), m);
    m.cur = "accept"; await tryClick(page.locator("#stage .panel button", { hasText: "Accept" }), m);
    await page.waitForTimeout(250); await navTo("shopping", m);
    const n = await page.evaluate(() => [...document.querySelectorAll("#stage .page tbody tr")].filter(t => /Arthas/.test(t.innerText)).length);
    if (n !== 1) m.errors.push(`Arthas' Tears rows: ${n}`);
    m.scroll = n ? await scrollNeed("#stage .page tbody tr.newrow, #stage .page tbody tr") : null;
    const synced = await page.evaluate(() => { const e = document.querySelector("[data-sync]"); return e ? e.dataset.sync : null; }); if (synced !== "pending") m.errors.push("sync stage " + synced);
    m.ok = !m.errors.length; return m; },
  "3 Today → Queue (Khadgar's Whisker) → Sell queue": async (r, z) => { const m = { steps: 0, errors: [] }; await open("s=today&sc=recent", r, z);
    const row = page.locator("#stage .a-sell tbody tr", { hasText: "Khadgar" }); m.scroll = await scrollNeed(".a-sell tbody tr button");
    m.cur = "queue"; await tryClick(row.locator("button", { hasText: "Queue" }), m);
    await navTo("queue", m);
    const n = await page.evaluate(() => [...document.querySelectorAll("#stage .page tbody tr")].filter(t => /Khadgar/.test(t.innerText) && /^q:/.test(t.dataset.pick || "")).length);
    if (n !== 1) m.errors.push(`queue entries: ${n}`); m.ok = !m.errors.length; return m; },
  "4 Wild Steelbloom: 60 bought before": async (r, z) => { const m = { steps: 0, errors: [] }; await open("s=today&sc=recent", r, z); await navTo("shopping", m);
    const vis = () => page.evaluate(() => { const tr = [...document.querySelectorAll("#stage .page tbody tr")].find(t => /Wild Steelbloom/.test(t.innerText)); if (!tr) return false;
      return [...tr.querySelectorAll("*")].some(e => e.children.length === 0 && /\b60\b/.test(e.innerText) && e.checkVisibility() && e.getBoundingClientRect().width > 0); });
    if (!(await vis())) { m.cur = "All columns"; await tryClick(page.locator('#stage [data-act="cols"]'), m); if (!(await vis())) m.errors.push("60 not visible"); }
    m.scroll = await scrollNeed("[data-before], #stage .page tbody tr"); m.ok = !m.errors.length; return m; },
  "5 Partial buys 220/140/80": async (r, z) => { const m = { steps: 0, errors: [] }; await open("s=today&sc=partialBuy", r, z); await navTo("shopping", m);
    const t = await page.evaluate(() => document.querySelector("#stage .page").innerText);
    if (!/140 of 220 bought · 80 left/.test(t)) { const row = await page.evaluate(() => { const tr = [...document.querySelectorAll("#stage .page tbody tr")].find(t => /\b220\b/.test(t.innerText) && /\b140\b/.test(t.innerText)); return tr ? [...tr.querySelectorAll("td")].filter(td => td.checkVisibility()).map(td => td.innerText).join("|") : ""; });
      if (!(/\b220\b/.test(row) && /\b140\b/.test(row) && /\b80\b/.test(row))) m.errors.push("220/140/80 not all visible in the row"); }
    m.scroll = await scrollNeed("[data-partial], #stage .page tbody tr"); m.ok = !m.errors.length; return m; },
  "6 Earthroot: Today → sheet → Sell queue, WAIT kept": async (r, z) => { const m = { steps: 0, errors: [] }; await open("s=today&sc=recent", r, z);
    await page.keyboard.press("Control+k"); await page.keyboard.type("earthroot"); await page.keyboard.press("Enter"); m.steps += 3; await page.waitForTimeout(120);
    let h = await page.evaluate(() => (document.querySelector("#stage .page .h1") || {}).innerText || "");
    if (!/Earthroot/.test(h)) { m.errors.push("Ctrl+K did not open the sheet"); await open("s=item&sc=recent&item=2449", r, z); m.steps += 4; }
    const b = await page.evaluate(() => (document.querySelector("#stage .page .banner") || {}).innerText || ""); if (!/Wait/.test(b)) m.errors.push("sheet not WAIT");
    await navTo("queue", m);
    const q = await page.evaluate(() => { const tr = [...document.querySelectorAll("#stage .page tbody tr")].find(t => /Earthroot/.test(t.innerText) && /^q:/.test(t.dataset.pick || "")); return tr ? tr.innerText : ""; });
    if (!/WAIT/.test(q)) m.errors.push("queue not WAIT"); m.scroll = await scrollNeed("#stage .page tbody tr.sel"); m.ok = !m.errors.length; return m; },
  "7 B2a: choose installation, limit stays 0g": async (r, z) => { const m = { steps: 0, errors: [] }; await open("s=today&sc=recent", r, z); await navTo("shopping", m);
    m.scroll = await scrollNeed('[data-fid="openInstall"], .card .btn'); m.cur = "Choose installation";
    if (await tryClick(page.locator('#stage [data-fid="openInstall"], #stage button:has-text("Choose installation")'), m)) {
      const radio = page.locator('#stage input[name="inst"]'); if (await radio.count()) { await radio.first().check(); m.steps++; } else m.errors.push("no separate installation choice");
      m.cur = "Confirm"; await tryClick(page.locator("#stage .modal .mf button", { hasText: "Confirm" }), m);
      const cap = await page.evaluate(() => (document.querySelector('[data-val="cap"]') || {}).innerText || null); if (cap === null || /20g/.test(cap)) m.errors.push("limit " + cap); }
    m.ok = !m.errors.length; return m; },
};
(async () => {
  const b = await chromium.launch(); page = await b.newPage({ viewport: { width: 2000, height: 1200 } }); page.on("pageerror", e => jsErr.push(String(e)));
  const out = [];
  for (const [r, z] of RES) for (const [name, fn] of Object.entries(TASKS)) { const e0 = jsErr.length; let m;
    try { m = await fn(r, z); } catch (e) { m = { ok: false, steps: null, scroll: null, errors: [String(e.message).split("\n")[0].slice(0, 100)] }; }
    if (jsErr.length > e0) { m.errors.push("JS: " + jsErr.slice(e0).join(" | ").slice(0, 100)); m.ok = false; }
    delete m.cur; out.push(Object.assign({ res: r, zoom: z, task: name }, m)); process.stdout.write(m.ok ? "." : "x"); }
  await b.close(); console.log("");
  fs.writeFileSync(OUT, JSON.stringify({ label: LABEL, at: new Date().toISOString(), rows: out }, null, 1));
  const ok = out.filter(x => x.ok).length; console.log(`${LABEL}: ${ok}/${out.length} task runs ok`);
})();
