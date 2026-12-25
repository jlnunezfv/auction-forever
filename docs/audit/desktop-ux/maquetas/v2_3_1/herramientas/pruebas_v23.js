/* Automated interaction tests for the UX prototype (v2.3 brief of the PO, 21-12).
   Run the SAME tests against v2.2 and v2.3:   node pruebas_v23.js <pkg-dir> <label> [out.json]
   Each test drives the browser like a user (clicks, keys) on FICTITIOUS data. Browser simulation of the window size;
   not a PySide6-on-Windows test and not a test with users. */
const { chromium } = require("playwright");
const path = require("path"), fs = require("fs");
const PKG = path.resolve(process.argv[2] || "../pkg"), LABEL = process.argv[3] || path.basename(path.dirname(PKG)), OUT = process.argv[4];
const URL = "file://" + path.join(PKG, "prototipo.html");
const T = [];
const test = (id, title, fn, o) => T.push({ id, title, fn, guard: !!(o && o.guard) });

let page, errors = [];
async function open(hash, { r = "1920x1080", z = 100 } = {}) {
  await page.goto(`${URL}?bare=1&fresh=1&writems=150&label=0#${hash}&r=${r}&z=${z}`);
  await page.evaluate(() => { try { sessionStorage.clear(); } catch (e) {} });
  await page.reload(); await page.waitForTimeout(120);
}
const txt = sel => page.evaluate(s => { const e = document.querySelector(s); return e ? e.innerText : ""; }, sel);
const page_ = () => txt("#stage .page");
async function click(sel, o) { const el = typeof sel === "string" ? page.locator(sel).first() : sel; await el.click({ timeout: 1500, ...(o || {}) }); await page.waitForTimeout(80); }
async function nav(key) { // as a user: the sidebar / sub-navigation / quick bar entry for that page; else its destination first
  let el = page.locator(`#stage .win [data-go="${key}"]:visible`).first();
  if (!(await el.count())) { const first = await page.evaluate(k => { const d = AFUI.DESTS.find(d => d[3].some(x => x[0] === k)); return d ? d[3][0][0] : null; }, key);
    if (first) { await page.locator(`#stage .side [data-go="${first}"]`).first().click({ timeout: 1500 }); await page.waitForTimeout(80); }
    el = page.locator(`#stage .win [data-go="${key}"]:visible`).first(); }
  await el.click({ timeout: 1500 }); await page.waitForTimeout(80); }
const countRows = (re) => page.evaluate(src => { const re = new RegExp(src); return [...document.querySelectorAll("#stage .page tbody tr")].filter(tr => re.test(tr.innerText)).length; }, re);
function expect(c, msg) { if (!c) throw new Error(msg); }
const visibleInPage = sel => page.evaluate(s => { const pg = document.querySelector("#stage .page"), els = [...document.querySelectorAll(s)];
  if (!pg || !els.length) return { found: false };
  const P = pg.getBoundingClientRect();
  const e = els.find(x => x.offsetParent !== null) || els[0], r = e.getBoundingClientRect();
  return { found: true, shown: e.offsetParent !== null && r.width > 0, inView: r.top >= P.top - 1 && r.bottom <= P.bottom + 1 && r.left >= P.left - 1 && r.right <= P.right + 1, scrollTop: pg.scrollTop }; }, sel);

/* ---------------- 1. Today ---------------- */
test("T01", "Today 1366×768 al 150 %: sincronización, riesgo prioritario y siguiente acción segura sin desplazamiento", async () => {
  await open("s=today&sc=recent", { r: "1366x768", z: 150 });
  for (const c of ["sync", "risk", "next"]) { const v = await visibleInPage(`[data-cell="${c}"]`); expect(v.found, `no hay celda ${c}`); expect(v.inView, `la celda ${c} necesita desplazamiento`); }
});
test("T02", "Today: tres indicadores visibles (realizado, flujo de caja, a coste) y el resto en un desglose cerrado", async () => {
  await open("s=today&sc=recent", { r: "1366x768", z: 150 });
  const k = await page.evaluate(() => [...document.querySelectorAll("#stage .page .kpi")].filter(e => e.checkVisibility() && e.getBoundingClientRect().height > 0).map(e => e.innerText));
  expect(k.length === 3, `${k.length} indicadores visibles`);
  expect(/REALISED/.test(k[0]) && /CASH FLOW/.test(k[1]), "las etiquetas no separan realizado y flujo de caja");
  const closed = await page.evaluate(() => { const d = document.querySelector('[data-today="breakdown"]'); return d && !d.open; });
  expect(closed, "no hay desglose cerrado");
});
test("T03", "Today: con fallo de Data.lua la siguiente acción es recuperar; con datos caducados, actualizar", async () => {
  await open("s=today&sc=syncError"); let t = await txt('[data-cell="next"]'); expect(/Recover/.test(t), "syncError: " + (t || "sin celda"));
  await open("s=today&sc=old"); t = await txt('[data-cell="next"]'); expect(/Update market data/.test(t), "old: " + (t || "sin celda"));
});
/* ---------------- 2. Flips → Shopping list → AF-Buy ---------------- */
async function acceptArthas(noOpen) {
  if (noOpen) await nav("flips"); else await open("s=flips&sc=recent");
  await click('#stage tr[data-pick="flip:8836"]');
  const b = page.locator("#stage .panel button", { hasText: "Accept" }).first();
  await b.click({ timeout: 1500 }); await page.waitForTimeout(60);
  if (await b.count()) { try { await b.click({ timeout: 300 }); } catch (e) { /* replaced by ✓ */ } }  // a second click must not duplicate
}
test("T04", "Flips: aceptar Arthas' Tears (dos clics) deja UNA entrada en Shopping list que persiste al navegar", async () => {
  await open("s=shopping&sc=recent"); const before = await countRows("Arthas");
  await acceptArthas();
  await nav("today"); await nav("shopping");
  const after = await countRows("Arthas");
  expect(after === before + 1 && after === 1, `filas de Arthas' Tears: antes ${before}, después ${after}`);
});
test("T05", "Shopping list: los totales cambian al aceptar (no basta un mensaje)", async () => {
  await open("s=shopping&sc=recent"); const t0 = await page_();
  await acceptArthas(); await nav("shopping"); const t1 = await page_();
  const num = (t, re) => { const m = t.match(re); return m ? m[1] : null; };
  const c0 = num(t0, /To buy \((\d+)\)/), c1 = num(t1, /To buy \((\d+)\)/);
  expect(c0 !== null && +c1 === +c0 + 1, `To buy ${c0} → ${c1}`);
  const m0 = await page.evaluate(() => (document.querySelector('[data-fig="list"]') || {}).innerText);
  expect(m0 !== undefined, "no hay cifra 'Max cost of this list'");
  expect(t0 !== t1, "el texto no cambió");
});
test("T06", "Sincronización: guardado → escrito (pendiente de /reload); «cargado» solo con el recibo del addon", async () => {
  await acceptArthas();
  let st = await page.evaluate(() => (document.querySelector("[data-sync]") || {}).dataset ? document.querySelector("[data-sync]").dataset.sync : null);
  expect(st === "saved", "etapa inicial " + st);
  await page.waitForTimeout(400);
  st = await page.evaluate(() => document.querySelector("[data-sync]").dataset.sync); expect(st === "pending", "tras escribir " + st);
  expect(!/Loaded \(receipt\)/.test(await page_()), "dice cargado sin recibo");
  await nav("today"); await click('#stage [data-act="syncLoaded"]');
  st = await page.evaluate(() => document.querySelector("[data-sync]").dataset.sync); expect(st === "loaded", "tras el recibo " + st);
});
test("T07", "Retry: ensayo de fallo de escritura y recuperación", async () => {
  await open("s=shopping&sc=recent");
  await click('#stage [data-act="failNext"]');
  await acceptArthas(true); await page.waitForTimeout(400);
  await nav("today");
  let t = await txt('[data-cell="next"]'); expect(/Recover/.test(t), "sin recuperación tras el fallo: " + t);
  await click('#stage [data-cell="next"] [data-act="syncRetry"]'); await page.waitForTimeout(400);
  const st = await page.evaluate(() => document.querySelector("[data-sync]").dataset.sync); expect(st === "pending", "tras Retry " + st);
});
test("T08", "Today → Queue → Sell queue: una sola entrada, persiste y sale de oportunidades de venta", async () => {
  await open("s=today&sc=recent");
  const row = page.locator("#stage .a-sell tbody tr", { hasText: "Khadgar" }).first();
  expect(await row.count(), "Khadgar's Whisker no está en ventas");
  await row.locator("button", { hasText: "Queue" }).click({ timeout: 1500 }); await page.waitForTimeout(80);
  const still = await page.locator("#stage .a-sell tbody tr", { hasText: "Khadgar" }).count();
  expect(still === 0, "sigue en oportunidades de venta");
  await nav("queue"); await nav("today"); await nav("queue");
  expect(await countRows("^\\d+\\s+Khadgar") === 1 || await countRows("Khadgar's Whisker\\s+(NEW\\s+)?PvE") === 1, "entradas en Sell queue: " + await countRows("Khadgar"));
});
/* ---------------- 3. Compras ---------------- */
test("T09", "Partial buys: 220 autorizadas, 140 compradas, quedan 80 (dicho en la fila)", async () => {
  await open("s=shopping&sc=partialBuy", { r: "1366x768", z: 150 });
  const t = await page_(); expect(/140 of 220 bought · 80 left/.test(t), "no aparece «140 of 220 bought · 80 left»");
});
for (const [r, z] of [["1280x720", 100], ["1280x720", 125], ["1280x720", 150], ["1366x768", 100], ["1366x768", 125], ["1366x768", 150]])
  test("T10-" + r + "@" + z, `Wild Steelbloom muestra las 60 compradas antes, sin «All columns», a ${r} al ${z} %`, async () => {
    await open("s=shopping&sc=recent", { r, z });
    const ok = await page.evaluate(() => [...document.querySelectorAll("#stage .page tbody tr")].filter(tr => /Wild Steelbloom/.test(tr.innerText)).some(tr => [...tr.querySelectorAll("*")].some(e => e.offsetParent !== null && e.children.length === 0 && /\b60\b/.test(e.innerText) && e.getBoundingClientRect().width > 0)));
    expect(ok, "las 60 unidades no son visibles");
  });
test("T11", "Shopping list: cuatro cifras con etiquetas distintas", async () => {
  await open("s=shopping&sc=recent"); const t = await page_();
  const need = ["Export limit", "Max cost of this list", "Automatic spending this period", "Open exposure"];
  const miss = need.filter(x => !t.includes(x)); expect(!miss.length, "faltan: " + miss.join(", "));
  const vals = await page.evaluate(() => [...document.querySelectorAll("[data-fig]")].map(e => e.dataset.fig)); expect(vals.length === 4, "cifras etiquetadas: " + vals.length);
});
test("T12", "Shopping list: detalle accesible de una fila con todos los campos", async () => {
  await open("s=shopping&sc=recent");
  const row = page.locator("#stage tbody tr", { hasText: "Wild Steelbloom" }).first();
  await row.focus(); await page.keyboard.press("Enter"); await page.waitForTimeout(80);
  const t = await txt('[data-detail="shop"]'); expect(/Bought before this entry/.test(t), "sin detalle por teclado");
});
/* ---------------- 4. LOCKED y decisiones B2a ---------------- */
test("T13", "LOCKED idéntico en Today, Flips, Shopping list, Settings y ayuda", async () => {
  const texts = [];
  for (const k of ["today", "flips", "shopping", "essentials", "glossary"]) { await open(`s=${k}&sc=recent`);
    const t = await page.evaluate(() => { const e = document.querySelector('[data-locked="auto-flips"]'); return e ? e.innerText : null; }); expect(t, "sin LOCKED en " + k); texts.push(t); }
  expect(new Set(texts).size === 1, "el texto de LOCKED varía");
});
test("T14", "Elegir instalación no sube el presupuesto; Cancel, ✕ y Esc no guardan; Confirm cambia y registra una vez; foco al origen", async () => {
  await open("s=shopping&sc=recent");
  await click('#stage [data-fid="openInstall"]'); await page.locator('#stage input[name="inst"]').first().check(); await click('#stage .modal [data-act="confirmInstall"]');
  let cap = await txt('[data-val="cap"]'); expect(/^0g|^0c|0g 00s/.test(cap) || cap.trim() === "0c", "límite tras elegir instalación: " + cap);
  let f = await page.evaluate(() => document.activeElement && document.activeElement.dataset.fid); expect(f === "openInstall", "foco tras Confirm: " + f);
  const audit1 = await page.evaluate(() => +document.querySelector("[data-audit]").dataset.audit); expect(audit1 === 1, "entradas de auditoría " + audit1);
  for (const how of ["cancel", "x", "esc"]) {
    await click('#stage [data-fid="openCap"]'); await page.fill("#capIn", "500");
    if (how === "cancel") await click('#stage .modal .mf [data-act="closeModal"]'); else if (how === "x") await click('#stage .modal .x'); else await page.keyboard.press("Escape");
    await page.waitForTimeout(60);
    cap = await txt('[data-val="cap"]'); expect(!/500/.test(cap), `${how} guardó: ${cap}`);
    f = await page.evaluate(() => document.activeElement && document.activeElement.dataset.fid); expect(f === "openCap", `${how}: foco en ${f}`);
  }
  await click('#stage [data-fid="openCap"]'); await page.fill("#capIn", "20"); await click('#stage .modal [data-act="confirmCap"]');
  cap = await txt('[data-val="cap"]'); expect(/20g/.test(cap), "Confirm no cambió: " + cap);
  const audit2 = await page.evaluate(() => +document.querySelector("[data-audit]").dataset.audit); expect(audit2 === 2, "auditoría " + audit2);
  const inst = await txt('[data-val="install"]'); expect(/I7Q2|K2M9/.test(inst), "instalación " + inst);
  expect(await page.locator('[data-locked="auto-flips"]').count() > 0, "LOCKED desapareció");
});
test("T15", "Ninguna interacción activa las compras automáticas", async () => {
  await open("s=shopping&sc=recent");
  await click('#stage [data-fid="openCap"]'); await page.fill("#capIn", "999"); await click('#stage .modal [data-act="confirmCap"]');
  for (const k of ["today", "flips", "essentials"]) { await nav(k === "essentials" ? "essentials" : k).catch(() => open(`s=${k}&sc=recent`));
    const t = await page_(); expect(!/Automatic flips:? (On|ON|enabled)/.test(t), "texto de activación en " + k); }
  await open("s=essentials&sc=recent"); expect(await page.locator('[data-locked="auto-flips"]').count() > 0, "Settings sin LOCKED");
}, { guard: true });
/* ---------------- teclado, Ctrl+K, Esc ---------------- */
test("T16", "Ctrl+K busca y Enter abre el resultado (Arthas' Tears)", async () => {
  await open("s=today&sc=recent");
  await page.keyboard.press("Control+k"); await page.waitForTimeout(60);
  await page.keyboard.type("arthas"); await page.waitForTimeout(60); await page.keyboard.press("Enter"); await page.waitForTimeout(120);
  const h = await txt("#stage .page .h1"); expect(/Arthas' Tears/.test(h), "abrió: " + h);
});
test("T17", "Esc vuelve a la pantalla de origen conservando selección, filtro y desplazamiento", async () => {
  await open("s=flips&sc=recent", { r: "1366x768", z: 100 });
  await click('#stage [data-act="lens"][data-arg="all"]');
  await click('#stage tr[data-pick="flip:3358"]').catch(() => {});
  const sel0 = await page.evaluate(() => { const r = document.querySelector("#stage tr.sel"); return r ? r.dataset.pick : null; });
  await page.evaluate(() => { const t = document.querySelector("#stage .left .tw"); if (t) t.scrollTop = 120; });
  const sc0 = await page.evaluate(() => { const t = document.querySelector("#stage .left .tw"); return t ? t.scrollTop : 0; });
  await nav("shopping"); await page.keyboard.press("Escape"); await page.waitForTimeout(120);
  const h = await txt("#stage .page .h1"); expect(/Flips/.test(h), "Esc llevó a: " + h);
  const lens = await page.evaluate(() => { const e = document.querySelector("#stage .lens span.on"); return e ? e.dataset.arg : null; }); expect(lens === "all", "filtro " + lens);
  const sel1 = await page.evaluate(() => { const r = document.querySelector("#stage tr.sel"); return r ? r.dataset.pick : null; }); expect(sel1 === sel0, `selección ${sel0} → ${sel1}`);
  const sc1 = await page.evaluate(() => { const t = document.querySelector("#stage .left .tw"); return t ? t.scrollTop : 0; }); expect(Math.abs(sc1 - sc0) < 2, `desplazamiento ${sc0} → ${sc1}`);
});
test("T18", "Teclado: el menú lateral se alcanza con Tab, el foco es visible, flechas y Enter navegan", async () => {
  await open("s=today&sc=recent");
  let ok = false;
  for (let i = 0; i < 25 && !ok; i++) { await page.keyboard.press("Tab"); ok = await page.evaluate(() => !!(document.activeElement && document.activeElement.closest && document.activeElement.closest(".side .it"))); }
  expect(ok, "Tab no llega al menú lateral");
  const out = await page.evaluate(() => { const s = getComputedStyle(document.activeElement); return s.outlineStyle !== "none" && parseFloat(s.outlineWidth) >= 1; }); expect(out, "foco no visible");
  const a = await page.evaluate(() => document.activeElement.getAttribute("aria-label")); await page.keyboard.press("ArrowDown");
  const b = await page.evaluate(() => document.activeElement.getAttribute("aria-label")); expect(a !== b, "ArrowDown no movió el foco");
  await page.keyboard.press("Enter"); await page.waitForTimeout(100);
  const h = await txt("#stage .page .h1"); expect(h && !/^Today/.test(h), "Enter no navegó: " + h);
});
test("T19", "Pestañas y filas utilizables con teclado (flechas + Enter)", async () => {
  await open("s=flips&sc=recent");
  await page.locator('#stage .lens [data-arg="offered"]').focus(); await page.keyboard.press("ArrowRight"); await page.keyboard.press("Enter"); await page.waitForTimeout(80);
  const lens = await page.evaluate(() => document.querySelector("#stage .lens span.on").dataset.arg); expect(lens === "held", "lente " + lens);
  await page.locator("#stage tbody tr[data-pick]").first().focus(); await page.keyboard.press("ArrowDown"); await page.keyboard.press("Enter"); await page.waitForTimeout(80);
  const sel = await page.evaluate(() => (document.querySelectorAll("#stage tbody tr[data-pick]")[1] || {}).className); expect(/sel/.test(sel), "fila no seleccionada");
});
test("T20", "Barra compacta con nombres de tareas frecuentes en ventana estrecha (1366×768 al 150 %)", async () => {
  await open("s=today&sc=recent", { r: "1366x768", z: 150 });
  const t = await page.evaluate(() => { const q = document.querySelector("#stage .quick"); return q && q.offsetParent !== null ? q.innerText : ""; });
  for (const w of ["Today", "Sell queue", "Flips", "Shopping list"]) expect(t.includes(w), "falta " + w);
});
/* ---------------- 5. Venta ---------------- */
test("T21", "Earthroot: WAIT en Today, Inventory, ficha y Sell queue; sin precio accionable durante la comprobación", async () => {
  for (const sc of ["recent", "invalidated"]) for (const k of ["today", "inventory", "queue"]) { await open(`s=${k}&sc=${sc}`);
    const rows = await page.evaluate(() => [...document.querySelectorAll("#stage .page tbody tr")].filter(t => /Earthroot/.test(t.innerText) && /^\s*(\d+\s+)?(WAIT|SELL|CHECKING|NO ADVICE|Earthroot)/.test(t.innerText)).map(t => t.innerText.replace(/\s+/g, " ")));
    expect(rows.length, `${sc}/${k}: Earthroot no aparece`);
    expect(rows.some(r => /WAIT/.test(r)), `${sc}/${k}: sin WAIT: ${rows[0].slice(0, 90)}`);
    if (sc === "invalidated" && k !== "today") expect(rows.every(r => !/WAIT[^]*\b\d+c\b[^]*(below|above)/.test(r)), `${sc}/${k}: precio durante la comprobación`); }
  for (const sc of ["recent", "invalidated"]) { await open(`s=item&sc=${sc}&item=2449`); const t = await txt("#stage .page .banner"); expect(/Wait/.test(t), `${sc}/ficha: ${t.slice(0, 60)}`); }
});
test("T22", "Excepción manual separada del consejo del modelo (sin botones sin efecto)", async () => {
  await open("s=queue&sc=recent"); const ex = await txt('[data-exception]'); expect(/advice stays WAIT/.test(ex), "texto de la excepción");
  const noop = await page.evaluate(() => [...document.querySelectorAll('#stage [data-exception] button')].filter(b => !b.classList.contains("simbtn") && /noop|toast/.test(b.dataset.act || "")).length); expect(noop === 0, "botón sin efecto presentado como operativo");
});
test("T23", "Positions y FIFO identificados como demostración", async () => {
  await open("s=positions&sc=recent"); expect(/Demonstration/.test(await page_()), "sin aviso de demostración");
});
test("T24", "Maintenance separa conservar, archivar, restaurar y eliminar; retención 0 y 3 días", async () => {
  await open("s=maintenance&sc=recent");
  for (const k of ["keep", "archive", "restore", "delete"]) expect(await page.locator(`#stage [data-op="${k}"]`).count(), "falta " + k);
  const t3 = await page_(); await click('#stage [data-act="ret"][data-arg="0"]'); const t0 = await page_();
  expect(/Retention 3/.test(t3) && t0 !== t3 && /0 days/.test(t0), "retención 0/3");
});
/* ---------------- 6. Guía y comparación ---------------- */
test("T25", "Botones sin efecto marcados como simulados", async () => {
  let bad = 0;
  for (const k of ["today", "flips", "shopping", "queue", "item", "maintenance", "auctions"]) { await open(`s=${k}&sc=recent`);
    bad += await page.evaluate(() => [...document.querySelectorAll('#stage button[data-act="noop"], #stage button[data-act="toast"]')].filter(b => !b.classList.contains("simbtn")).length); }
  expect(bad === 0, bad + " botones sin efecto sin marcar");
});
test("T26", "Capturas e010d83 identificadas como históricas", async () => {
  await page.goto(`${URL}?fresh=1#s=today&sc=recent`); await page.waitForTimeout(150);
  expect(/Historical/i.test(await txt("#nav")), "la lista no dice histórico");
  await page.goto(`${URL}?fresh=1#s=cur:today_today`); await page.reload(); await page.waitForTimeout(150);
  expect(/HISTORICAL/.test(await txt("#stage")), "la captura no dice histórico");
});
test("T27", "Disponibilidad separada: 2.0.619, propuesto en B2a, depende de B2b / FIFO", async () => {
  await open("s=shopping&sc=recent"); const t = await page_();
  for (const w of ["Available in 2.0.619", "Proposed in B2a", "Depends on B2b"]) expect(t.includes(w), "falta " + w);
  await open("s=positions&sc=recent"); expect((await page_()).includes("FIFO"), "falta FIFO");
});

(async () => {
  const b = await chromium.launch();
  page = await b.newPage({ viewport: { width: 2000, height: 1200 } });
  page.on("pageerror", e => errors.push(String(e)));
  const res = [];
  for (const t of T) {
    const e0 = errors.length; let ok = true, why = "";
    try { await t.fn(); } catch (e) { ok = false; why = String(e.message || e).split("\n")[0].slice(0, 160); if (process.env.DBG) console.log(e.stack); }
    if (errors.length > e0) { ok = false; why = (why ? why + " · " : "") + "JS error: " + errors.slice(e0).join(" | ").slice(0, 120); }
    res.push({ id: t.id, title: t.title, ok, why, guard: t.guard });
    console.log(`${ok ? "PASS" : "FAIL"} ${t.id} ${t.title}${ok ? "" : " — " + why}`);
  }
  await b.close();
  const pass = res.filter(r => r.ok).length;
  console.log(`${LABEL}: ${pass}/${res.length} pass`);
  if (OUT) fs.writeFileSync(OUT, JSON.stringify({ label: LABEL, pkg: PKG, at: new Date().toISOString(), pass, total: res.length, results: res }, null, 1));
})();
