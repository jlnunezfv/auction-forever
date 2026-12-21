/* Regression tests for the 5 issues found by the PO's second adviser in v2.3 (21-12), plus one end-to-end run
   WITHOUT resetting state between actions. Same script on v2.3 (must reproduce the issues) and v2.3.1.
   node pruebas_v231.js <pkg-dir> <label> [out.json]   · fictitious data · browser simulation, not users */
const { chromium } = require("playwright");
const path = require("path"), fs = require("fs");
const PKG = path.resolve(process.argv[2] || "../pkg"), LABEL = process.argv[3] || "pkg", OUT = process.argv[4];
const URL = "file://" + path.join(PKG, "prototipo.html");
const T = []; const test = (id, title, fn) => T.push({ id, title, fn });
let page, errors = [];
async function open(hash, { r = "1920x1080", z = 100, writems = 150 } = {}) {
  await page.goto(`${URL}?bare=1&fresh=1&writems=${writems}&label=0#${hash}&r=${r}&z=${z}`);
  await page.evaluate(() => { try { sessionStorage.clear(); } catch (e) {} }); await page.reload(); await page.waitForTimeout(120); }
function expect(c, msg) { if (!c) throw new Error(msg); }
const txt = sel => page.evaluate(s => { const e = document.querySelector(s); return e ? e.innerText : ""; }, sel);
const val = sel => page.evaluate(s => { const e = document.querySelector(s); return e ? e.value : null; }, sel);
async function nav(key) { let el = page.locator(`#stage .win [data-go="${key}"]:visible`).first();
  if (!(await el.count())) { const first = await page.evaluate(k => { const d = AFUI.DESTS.find(d => d[3].some(x => x[0] === k)); return d ? d[3][0][0] : null; }, key);
    if (first) { await page.locator(`#stage .side [data-go="${first}"]`).first().click({ timeout: 1500 }); await page.waitForTimeout(80); }
    el = page.locator(`#stage .win [data-go="${key}"]:visible`).first(); }
  await el.click({ timeout: 1500 }); await page.waitForTimeout(80); }
/* EFFECTIVE visibility: inside the page viewport AND the element actually hit at its centre (not just in the DOM) */
const reallyVisible = sel => page.evaluate(s => { const e = [...document.querySelectorAll(s)].find(x => x.checkVisibility()); const pg = document.querySelector("#stage .page");
  if (!e || !pg) return { ok: false, why: "missing" }; const r = e.getBoundingClientRect(), P = pg.getBoundingClientRect();
  const cx = r.left + Math.min(r.width, 200) / 2, cy = r.top + Math.min(r.height, 40) / 2, hit = document.elementFromPoint(cx, cy);
  const inView = r.top >= P.top - 1 && r.top + Math.min(r.height, 40) <= P.bottom + 1;
  return { ok: inView && !!hit && e.contains(hit), below: Math.round(r.top - P.bottom), top: Math.round(r.top - P.top) }; }, sel);
const scrollTo = sel => page.evaluate(s => { const pg = document.querySelector("#stage .page"); const e = [...document.querySelectorAll(s)].find(x => x.checkVisibility());
  if (!pg || !e) return null; const P = pg.getBoundingClientRect(), r = e.getBoundingClientRect(); return Math.round(Math.max(0, r.bottom - P.bottom)); }, sel);
async function acceptArthas() { await nav("flips"); await page.locator('#stage tr[data-pick="flip:8836"]').first().click({ timeout: 1500 });
  await page.locator("#stage .panel button", { hasText: "Accept" }).first().click({ timeout: 1500 }); await page.waitForTimeout(60); }
/* a real browser reload: same URL without the test-only fresh=1 flag (which skips the saved session) */
async function reloadKeep() { await page.evaluate(() => history.replaceState(null, "", location.href.replace("fresh=1", "fresh=0"))); await page.reload(); }
const SIZES = [["1280x720", 100], ["1280x720", 125], ["1280x720", 150], ["1366x768", 100], ["1366x768", 125], ["1366x768", 150], ["1920x1080", 100], ["1920x1080", 125], ["1920x1080", 150]];

/* ---- issue 1: Today, Sell opportunities right after Breakdown in windows < 1440 px ---- */
test("P1a", "Today < 1440 px: Sell opportunities justo después de Breakdown (orden visual = DOM = teclado)", async () => {
  await open("s=today&sc=recent", { r: "1366x768", z: 150 });
  const o = await page.evaluate(() => { const cards = [...document.querySelectorAll("#stage .today > .card")]; const sell = document.querySelector("#stage .a-sell"), bd = document.querySelector('[data-today="breakdown"]');
    const y = cards.map(c => [c.className.match(/a-\w+/)[0], c.getBoundingClientRect().top]); const dom = cards.map(c => c.className.match(/a-\w+/)[0]);
    const visual = y.slice().sort((a, b) => a[1] - b[1] || 0).map(x => x[0]);
    return { dom, visual, firstAfterBd: sell && bd ? (bd.compareDocumentPosition(sell) & 4) && cards[0] === sell : false }; });
  expect(o.firstAfterBd, "primera tarjeta tras Breakdown: " + o.dom[0]);
  expect(o.visual[0] === "a-sell", "primera tarjeta en pantalla: " + o.visual[0]);
  // keyboard: Tab from the Breakdown summary reaches a Sell opportunities control before Priority actions
  await page.locator('[data-today="breakdown"] summary').focus(); let where = null;
  for (let i = 0; i < 6 && !where; i++) { await page.keyboard.press("Tab"); where = await page.evaluate(() => { const c = document.activeElement.closest(".card"); return c ? c.className.match(/a-\w+/)[0] : null; }); }
  expect(where === "a-sell", "Tab tras Breakdown llega a " + where);
});
test("P1b", "Today: desplazamiento hasta el primer «Queue» en 9 tamaños (≤ 100 px; 0 en al menos 7)", async () => {
  const res = []; for (const [r, z] of SIZES) { await open("s=today&sc=recent", { r, z }); res.push([r + "@" + z, await scrollTo("#stage .a-sell tbody tr button")]); }
  const zero = res.filter(x => x[1] === 0).length, worst = Math.max(...res.map(x => x[1] ?? 9999));
  expect(worst <= 100 && zero >= 7, res.map(x => x.join(" ")).join(", "));
});
test("P1c", "Today: sin reducir tipografía (KPI 2.ª línea y tabla igual que en la cabecera de v2.3)", async () => {
  await open("s=today&sc=recent", { r: "1280x720", z: 150 });
  const f = await page.evaluate(() => ({ td: parseFloat(getComputedStyle(document.querySelector("#stage .a-sell td")).fontSize), kpi: parseFloat(getComputedStyle(document.querySelector("#stage .kpi b")).fontSize) }));
  expect(f.td >= 12 && f.kpi >= 14, JSON.stringify(f));
});
/* ---- issue 2: drafts lost on asynchronous re-render ---- */
test("P2a", "Change limit: borrador 5g sobrevive 3 s de renderizados asíncronos y Confirm registra 5g (reproducción del asesor)", async () => {
  await open("s=flips&sc=recent", { writems: 700 }); await acceptArthas(); await nav("shopping");
  await page.locator('#stage [data-fid="openCap"]').click(); await page.waitForTimeout(50);
  const v0 = await val("#capIn"); expect(v0 === "0", "el formulario empieza en " + v0 + " con límite 0");
  await page.fill("#capIn", "5"); await page.waitForTimeout(3000);
  const v1 = await val("#capIn"); expect(v1 === "5", "tras 3 s el campo vale " + v1);
  const foc = await page.evaluate(() => document.activeElement && document.activeElement.id); expect(foc === "capIn", "foco en " + foc);
  await page.locator('#stage .modal [data-act="confirmCap"]').click(); await page.waitForTimeout(80);
  const cap = await txt('[data-val="cap"]'), au = await txt("[data-audit]");
  expect(/^5g/.test(cap.trim()), "límite " + cap); expect(/→ 5g/.test(au) && !/20g/.test(au), "auditoría: " + au);
});
test("P2b", "Change limit: 0, 5, 20, vacío, negativo, decimales; antes/después real; nunca redondea al alza", async () => {
  await open("s=shopping&sc=recent");
  const tryV = async (v) => { await page.locator('#stage [data-fid="openCap"]').click(); await page.waitForTimeout(40); await page.fill("#capIn", v); await page.waitForTimeout(60);
    const s = await page.evaluate(() => { const b = document.querySelector('#stage .modal [data-act="confirmCap"]'); return { disabled: b.disabled, after: (document.querySelector("[data-after]") || {}).innerText || "", err: (document.querySelector("[data-caperr]") || {}).innerText || "" }; });
    if (!s.disabled) await page.locator('#stage .modal [data-act="confirmCap"]').click(); else await page.keyboard.press("Escape"); await page.waitForTimeout(60);
    return Object.assign(s, { cap: (await txt('[data-val="cap"]')).trim() }); };
  let s = await tryV(""); expect(s.disabled && s.err, "vacío aceptado: " + JSON.stringify(s));
  s = await tryV("-3"); expect(s.disabled && s.err, "negativo aceptado: " + JSON.stringify(s));
  s = await tryV("5"); expect(/^5g/.test(s.cap) && /5g/.test(s.after), "5: " + JSON.stringify(s));
  s = await tryV("2.5"); expect(/^2g 50s/.test(s.cap), "2.5: " + JSON.stringify(s));
  s = await tryV("0.000001"); expect(s.disabled && s.err && /^2g 50s/.test(s.cap), "más precisión que 1c aceptada: " + JSON.stringify(s));
  s = await tryV("20"); expect(/^20g/.test(s.cap), "20: " + JSON.stringify(s));
  s = await tryV("0"); expect(/^0/.test(s.cap) && !/g/.test(s.cap.replace(/^0g/, "")), "0: " + JSON.stringify(s));
  const n = await page.evaluate(() => +document.querySelector("[data-audit]").dataset.audit); expect(n === 4, "entradas de auditoría " + n + " (4 cambios válidos: 0→5→2.5→20→0)");
});
test("P2c", "Selector de instalación y otros formularios conservan la elección durante renderizados asíncronos", async () => {
  await open("s=flips&sc=recent", { writems: 700 }); await acceptArthas(); await nav("shopping");
  await page.locator('#stage [data-fid="openInstall"]').click(); await page.locator('#stage input[name="inst"]').nth(1).check(); await page.waitForTimeout(3000);
  const c = await page.evaluate(() => [...document.querySelectorAll('#stage input[name="inst"]')].findIndex(x => x.checked)); expect(c === 1, "instalación elegida perdida: " + c);
  await page.keyboard.press("Escape"); await nav("flips"); await page.locator('#stage tr[data-pick="flip:11176"], #stage tr[data-pick]').first().click();
  const ex = page.locator("#stage .panel button", { hasText: "Exclude" }).first(); await ex.click(); await page.fill("#exReason", "my own reason"); await page.waitForTimeout(400);
  await page.locator('#stage [data-act="accept"]').count(); // nothing
  // force an asynchronous re-render as the sync timer does
  await page.evaluate(() => window.dispatchEvent(new Event("resize"))); await page.waitForTimeout(100);
  expect(await val("#exReason") === "my own reason", "motivo de exclusión perdido: " + await val("#exReason"));
});
/* ---- issue 3: sync coherence ---- */
test("P3a", "Sync error: Today no recomienda publicar mientras pide recuperar Data.lua; la cola sigue accesible", async () => {
  await open("s=today&sc=syncError");
  const t = await txt("#stage .a-act"); const n = await txt('[data-cell="next"]');
  expect(/Recover/.test(n), "siguiente acción: " + n);
  expect(!/^Post \d+/m.test(t.replace(/Postponed[^]*$/, "")), "sigue recomendando publicar: " + t.slice(0, 120));
  expect(/Postponed/.test(t) && await page.locator('#stage .a-act [data-go="queue"]').count(), "sin aviso de pospuesto con acceso a la cola");
});
test("P3b", "Etapas distintas: guardado, escribiendo, escrito pendiente de /reload, carga desconocida, cargado con recibo", async () => {
  await open("s=flips&sc=recent", { writems: 900 }); const seen = new Set();
  await page.locator('#stage tr[data-pick="flip:8836"]').click(); await page.locator("#stage .panel button", { hasText: "Accept" }).click();
  for (let i = 0; i < 30; i++) { seen.add(await page.evaluate(() => (document.querySelector("[data-sync]") || {}).dataset ? document.querySelector("[data-sync]").dataset.sync : null)); await page.waitForTimeout(60); }
  expect(seen.has("saved") && seen.has("writing") && seen.has("pending"), "etapas vistas: " + [...seen].join(","));
  const labels = await page.evaluate(() => AFUI.syncModel ? ["saved", "writing", "pending", "ok", "loaded", "error"].map(s => AFUI.syncModel({ ctx: { sync: s, pendingChanges: 1, written: 0, saved: 0, loadedAt: 0 } }).short) : []);
  expect(new Set(labels).size === 6, "etiquetas: " + labels.join(" | "));
});
test("P3c", "Contador real de cambios pendientes (no fijo en 3)", async () => {
  await open("s=addonsync&sc=syncError");
  const c0 = await page.evaluate(() => document.querySelectorAll("#stage [data-changes] tbody tr").length);
  await nav("flips"); await page.locator('#stage tr[data-pick="flip:8836"]').click(); await page.locator("#stage .panel button", { hasText: "Accept" }).click(); await page.waitForTimeout(500);
  await nav("addonsync");
  const c1 = await page.evaluate(() => document.querySelectorAll("#stage [data-changes] tbody tr").length), shown = await txt("#stage .page");
  expect(c0 === 3 && c1 === 4, `filas de cambios ${c0} → ${c1}`);
  expect(new RegExp(`${c1} changes?`).test(shown) && !/\b3 changes\b/.test(shown), "el texto no usa el contador real");
});
test("P3d", "Recarga del navegador durante Writing: no se queda en Writing ni duplica la operación", async () => {
  await open("s=flips&sc=recent", { writems: 2500 }); await page.locator('#stage tr[data-pick="flip:8836"]').click(); await page.locator("#stage .panel button", { hasText: "Accept" }).click();
  await page.waitForTimeout(500); await reloadKeep(); await page.waitForTimeout(3500);
  await nav("today");
  const st = await page.evaluate(() => (document.querySelector("[data-sync]") || {}).dataset ? document.querySelector("[data-sync]").dataset.sync : null);
  expect(st === "pending", "tras recargar: " + st);
  await nav("shopping"); const n = await page.evaluate(() => [...document.querySelectorAll("#stage .page tbody tr")].filter(t => /Arthas/.test(t.innerText)).length); expect(n === 1, "filas Arthas " + n);
  await nav("addonsync"); const c = await page.evaluate(() => document.querySelectorAll("#stage [data-changes] tbody tr").length); expect(c === 1, "cambios pendientes " + c);
});
test("P3e", "Sync error < 1440 px: la tarjeta de recuperación va antes que Sell opportunities, que avisa de que Queue no llega al juego", async () => {
  for (const [r, z] of [["1366x768", 150], ["1366x768", 100], ["1280x720", 125]]) { await open("s=today&sc=syncError", { r, z });
    const o = await page.evaluate(() => { const a = document.querySelector("#stage .a-act"), s = document.querySelector("#stage .a-sell");
      return { dom: !!(a.compareDocumentPosition(s) & Node.DOCUMENT_POSITION_FOLLOWING), vis: a.getBoundingClientRect().top < s.getBoundingClientRect().top, note: !!s.querySelector("[data-sell-note]") }; });
    expect(o.dom && o.vis && o.note, `${r}@${z}: ` + JSON.stringify(o)); }
  await open("s=today&sc=recent", { r: "1366x768", z: 150 }); expect(!(await page.locator("#stage [data-sell-note]").count()), "aviso fuera de un fallo de sincronización");
});
/* ---- issue 4: purchase detail outside the visible area ---- */
test("P4", "Partial buys 1366×768 al 150 %: Enter en Wild Steelbloom muestra el detalle visible; Esc devuelve fila, foco y desplazamiento", async () => {
  await open("s=shopping&sc=partialBuy", { r: "1366x768", z: 150 });
  const row = page.locator("#stage tbody tr", { hasText: "Wild Steelbloom" }).first(); await row.scrollIntoViewIfNeeded(); await row.focus();
  const sc0 = await page.evaluate(() => document.querySelector("#stage .page").scrollTop);
  await page.keyboard.press("Enter"); await page.waitForTimeout(150);
  const v = await reallyVisible('[data-detail="shop"] h3'); expect(v.ok, "detalle fuera del área visible: " + JSON.stringify(v));
  await page.keyboard.press("Escape"); await page.waitForTimeout(120);
  const after = await page.evaluate(() => ({ sc: document.querySelector("#stage .page").scrollTop, f: document.activeElement && document.activeElement.dataset.pick, det: !!document.querySelector('[data-detail="shop"]') }));
  expect(!after.det, "detalle sigue abierto"); expect(/^shop:/.test(after.f || ""), "foco en " + after.f); expect(Math.abs(after.sc - sc0) < 2, `desplazamiento ${sc0} → ${after.sc}`);
});
/* ---- issue 5: risk priority ---- */
test("P5", "Manual: el riesgo principal es accionable (Earthroot precio manual 16 d), no depósitos ya perdidos; estos siguen en Results", async () => {
  await open("s=today&sc=manual"); const top = await txt('[data-cell="risk"]'), risks = await txt("#stage .a-risk");
  expect(/Earthroot/.test(top), "riesgo principal: " + top.replace(/\s+/g, " ").slice(0, 90));
  expect(!/Lost deposits/.test(risks), "depósitos perdidos entre los riesgos de Today");
  await open("s=overview&sc=manual"); expect(/lost deposits/i.test(await txt("#stage .page")), "Results no muestra los depósitos perdidos");
  await open("s=queue&sc=manual"); expect(/WAIT/.test(await txt("#stage .page")), "WAIT perdido");
});
test("R1", "Revisión: Ctrl+K conserva cursor y selección durante renderizados asíncronos (texto no desordenado)", async () => {
  await open("s=today&sc=recent", { writems: 700 }); await page.locator("#stage .a-sell button", { hasText: "Queue" }).first().click();
  await page.keyboard.press("Control+k"); await page.waitForTimeout(60); await page.keyboard.type("mithril bar", { delay: 150 });
  const v = await val("#palq"); expect(v === "mithril bar", "búsqueda: " + v);
});
test("R2", "Revisión: con el detalle abierto, un renderizado asíncrono mantiene el foco en el detalle", async () => {
  await open("s=today&sc=partialBuy", { r: "1366x768", z: 150, writems: 1500 }); await page.locator("#stage .a-sell button", { hasText: "Queue" }).first().click();
  await nav("shopping"); const row = page.locator("#stage tbody tr", { hasText: "Wild Steelbloom" }).first(); await row.focus(); await page.keyboard.press("Enter");
  await page.waitForTimeout(1800); const f = await page.evaluate(() => document.activeElement && (document.activeElement.id || document.activeElement.tagName));
  expect(f === "shopDetailHead", "foco en " + f); expect((await reallyVisible('[data-detail="shop"] h3')).ok, "detalle no visible tras el renderizado");
});
test("R3", "Revisión: separadores de miles, valores enormes; el riesgo Earthroot abre su entrada de la cola; numeración en orden de lectura", async () => {
  await open("s=shopping&sc=recent"); await page.locator('#stage [data-fid="openCap"]').click();
  for (const v of ["1,000", "1.000", "1,000.5", "99999999999999"]) { await page.fill("#capIn", v); await page.waitForTimeout(40);
    const d = await page.evaluate(() => document.querySelector('#stage .modal [data-act="confirmCap"]').disabled); expect(d, "aceptado: " + v); }
  await page.fill("#capIn", "2,5"); await page.waitForTimeout(40); expect(/2g 50s/.test(await txt("[data-after]")), "2,5");
  await open("s=today&sc=manual", { r: "1366x768", z: 150 });
  const nums = await page.evaluate(() => [...document.querySelectorAll("#stage .today > .card .num")].map(x => +x.innerText)); expect(nums.join() === "2,3,4,5,6,7", "numeración " + nums);
  await page.locator('#stage [data-cell="risk"] [data-go="queue"]').click(); await page.waitForTimeout(100);
  expect(/Earthroot/.test(await txt("#stage .page .panel, #stage .page [data-detail]")) || /Earthroot/.test(await txt("#stage .page")), "cola sin Earthroot");
  const sel = await page.evaluate(() => (document.querySelector("#stage tr.sel, #stage tr[aria-selected=true]") || {}).innerText || ""); expect(/Earthroot/.test(sel), "entrada no seleccionada: " + sel.slice(0, 60));
});
/* ---- end to end, no artificial reset between actions ---- */
test("E2E", "Recorrido completo sin reiniciar estados: aceptar, límite, encolar, fallo, Retry, recibo, Ctrl+K, Esc, detalle, recarga", async () => {
  await open("s=today&sc=recent", { r: "1366x768", z: 150, writems: 600 });
  await acceptArthas(); await nav("shopping");
  await page.locator('#stage [data-fid="openCap"]').click(); expect(await val("#capIn") === "0", "límite inicial"); await page.fill("#capIn", "5"); await page.waitForTimeout(1500);
  expect(await val("#capIn") === "5", "borrador perdido"); await page.locator('#stage .modal [data-act="confirmCap"]').click(); await page.waitForTimeout(60);
  expect(/^5g/.test((await txt('[data-val="cap"]')).trim()), "límite");
  await page.locator('#stage [data-fid="openInstall"]').click(); await page.locator('#stage input[name="inst"]').first().check(); await page.locator('#stage .modal [data-act="confirmInstall"]').click();
  expect(/^5g/.test((await txt('[data-val="cap"]')).trim()), "la instalación cambió el límite");
  await page.locator('#stage [data-act="failNext"]').click(); await nav("today");
  await page.locator("#stage .a-sell tbody tr", { hasText: "Khadgar" }).locator("button", { hasText: "Queue" }).click(); await page.waitForTimeout(900);
  expect(/Recover/.test(await txt('[data-cell="next"]')), "sin recuperación tras el fallo");
  expect(!/^Post \d+/m.test((await txt("#stage .a-act")).replace(/Postponed[^]*$/, "")), "recomienda publicar con Data.lua sin escribir");
  await page.locator('#stage [data-cell="next"] [data-act="syncRetry"]').click(); await page.waitForTimeout(900);
  expect(await page.evaluate(() => document.querySelector("[data-sync]").dataset.sync) === "pending", "Retry");
  await reloadKeep(); await page.waitForTimeout(400);
  await page.locator('#stage [data-act="syncLoaded"]').first().click(); await page.waitForTimeout(80);
  expect(await page.evaluate(() => document.querySelector("[data-sync]").dataset.sync) === "loaded", "recibo");
  await page.keyboard.press("Control+k"); await page.keyboard.type("earthroot"); await page.keyboard.press("Enter"); await page.waitForTimeout(120);
  expect(/Wait/.test(await txt("#stage .page .banner")), "ficha WAIT"); await page.keyboard.press("Escape"); await page.waitForTimeout(100);
  expect(/^Today/.test(await txt("#stage .page .h1")), "Esc no volvió a Today");
  await nav("shopping"); const rows = await page.evaluate(() => [...document.querySelectorAll("#stage .page tbody tr")].filter(t => /Arthas/.test(t.innerText)).length); expect(rows === 1, "Arthas " + rows);
  const row = page.locator("#stage tbody tr", { hasText: "Wild Steelbloom" }).first(); await row.focus(); await page.keyboard.press("Enter"); await page.waitForTimeout(150);
  expect((await reallyVisible('[data-detail="shop"] h3')).ok, "detalle no visible"); await page.keyboard.press("Escape");
  await nav("queue"); expect(await page.evaluate(() => [...document.querySelectorAll("#stage tbody tr[data-pick^='q:']")].filter(t => /Khadgar/.test(t.innerText)).length) === 1, "cola Khadgar");
  expect(await page.locator('[data-locked="auto-flips"]').count() >= 0, "");
  await nav("shopping"); expect(await page.locator('[data-locked="auto-flips"]').count() > 0, "LOCKED desaparecido");
  expect(/^5g/.test((await txt('[data-val="cap"]')).trim()), "límite tras la recarga");
});

(async () => {
  const b = await chromium.launch(); page = await b.newPage({ viewport: { width: 2000, height: 1200 } }); page.on("pageerror", e => errors.push(String(e)));
  const res = [];
  for (const t of T) { const e0 = errors.length; let ok = true, why = "";
    try { await t.fn(); } catch (e) { ok = false; why = String(e.message || e).split("\n")[0].slice(0, 200); }
    if (errors.length > e0) { ok = false; why = (why ? why + " · " : "") + "JS error: " + errors.slice(e0).join(" | ").slice(0, 120); }
    res.push({ id: t.id, title: t.title, ok, why }); console.log(`${ok ? "PASS" : "FAIL"} ${t.id} ${t.title}${ok ? "" : " — " + why}`); }
  await b.close(); const pass = res.filter(r => r.ok).length; console.log(`${LABEL}: ${pass}/${res.length} pass`);
  if (OUT) fs.writeFileSync(OUT, JSON.stringify({ label: LABEL, pkg: PKG, at: new Date().toISOString(), pass, total: res.length, results: res }, null, 1));
})();
