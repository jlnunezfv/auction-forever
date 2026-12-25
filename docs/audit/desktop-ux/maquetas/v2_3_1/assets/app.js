/* Prototype runtime: navigation, scenario/resolution switchers, interactions. Not product code. */
(function () {
"use strict";
const AF = window.AF, UI = window.AFUI;
const RES = [[1280, 720], [1366, 768], [1920, 1080], [2560, 1440], [3840, 2160]], SCALES = [100, 125, 150], TASKBAR = 48;
const CURRENT = [["today_today", "Today"], ["buy_flips", "Buy › Flips"], ["buy_list", "Buy › Buy list"], ["buy_crafting", "Buy › Crafting"], ["sell_auctions", "Sell › My auctions"], ["sell_bags", "Sell › In your bags"], ["sell_queue", "Sell › Sell queue"],
  ["results_profit", "Results › Profit"], ["results_myflips", "Results › My flips"], ["results_accuracy", "Results › App accuracy"], ["item_earthroot_0_sell", "Item sheet: Earthroot"], ["data_synchealth", "Data & health › Sync & health"], ["data_validation", "Data & health › Validation Center"], ["settings_settings", "Settings"]];
const qs = new URLSearchParams(location.search);
const st = { s: "landing", sc: "recent", r: "1920x1080", z: 100, theme: "dark", cmp: false, fit: true, dev: false, scheme: "new", preset: "normal", sel: {}, lens: null, shopTab: null, item: 2449, modal: null, excl: null, toast: null, hist: [], ts: 100, density: "comfortable", sideOpen: false, allCols: false, detail: false, flipTab: null, scroll: {},
  /* v2.3 session state (survives navigation; kept in sessionStorage; reset when the scenario changes) */
  acc: [], qadd: [], sync: null, failNext: false, audit: [], install: null, autoCap: 0, pal: null, shopSel: null, draft: {} };
const SKEYS = ["acc", "qadd", "sync", "failNext", "audit", "install", "autoCap", "excl"];
function saveSession() { try { const o = { sc: st.sc }; SKEYS.forEach(k => o[k] = st[k]); sessionStorage.setItem("af23", JSON.stringify(o)); } catch (e) { /* storage may be refused */ } }
function loadSession() { try { const o = JSON.parse(sessionStorage.getItem("af23") || "null"); if (o && o.sc === st.sc) SKEYS.forEach(k => { if (o[k] !== undefined) st[k] = o[k]; }); } catch (e) { /* ignore */ } }
function resetSession() { st.acc = []; st.qadd = []; st.sync = null; st.failNext = false; st.audit = []; st.install = null; st.autoCap = 0; st.excl = null; st.pal = null; saveSession(); }
const opts = () => ({ preset: st.preset, exclusions: st.excl || undefined, accept: st.acc, queueAdd: st.qadd, syncSim: st.sync || undefined, install: st.install, autoCap: st.autoCap });
function readHash() { const h = new URLSearchParams(location.hash.slice(1));
  if (h.get("s")) st.s = h.get("s"); if (h.get("sc")) st.sc = h.get("sc"); if (h.get("r")) st.r = h.get("r"); if (h.get("z")) st.z = +h.get("z");
  if (h.get("t")) st.theme = h.get("t"); st.cmp = h.get("cmp") === "1"; if (h.get("dev")) st.dev = h.get("dev") === "1"; if (h.get("k")) st.scheme = h.get("k");
  if (h.get("item")) st.item = +h.get("item"); if (h.get("w")) st.forceW = +h.get("w"); if (h.get("h")) st.forceH = +h.get("h"); if (h.get("pos")) st.sel.pos = h.get("pos");
  if (h.get("ts")) st.ts = +h.get("ts"); if (h.get("dn")) st.density = h.get("dn"); st.detail = h.get("d") === "1"; st.sideOpen = h.get("side") === "1"; st.allCols = h.get("cols") === "1"; if (h.get("ft")) st.flipTab = h.get("ft"); if (h.get("lens")) st.lens = h.get("lens"); if (h.get("modal")) st.modal = h.get("modal"); }
function writeHash() { const h = new URLSearchParams({ s: st.s, sc: st.sc, r: st.r, z: st.z, t: st.theme }); if (st.cmp) h.set("cmp", "1"); if (st.dev) h.set("dev", "1"); if (st.scheme !== "new") h.set("k", st.scheme);
  if (st.s === "item") h.set("item", st.item); if (st.forceW) { h.set("w", st.forceW); h.set("h", st.forceH); }
  if (st.ts !== 100) h.set("ts", st.ts); if (st.density !== "comfortable") h.set("dn", st.density); if (st.detail) h.set("d", "1"); if (st.sideOpen) h.set("side", "1"); if (st.allCols) h.set("cols", "1"); if (st.flipTab) h.set("ft", st.flipTab); if (st.sel.pos) h.set("pos", st.sel.pos); const nh = "#" + h.toString(); if (location.hash !== nh) history.replaceState(null, "", nh); }
readHash();
if (qs.get("fresh") !== "1") loadSession();
setTimeout(resumeInterruptedWrite, 0);
if (qs.get("bare") === "1") document.body.classList.add("bare");
const screen = k => UI.SCREENS.find(x => x.key === k);
function winSize() { if (st.forceW) return [st.forceW, st.forceH]; const [W, H] = st.r.split("x").map(Number), z = st.z / 100; return [Math.round(W / z), Math.round(H / z) - TASKBAR]; }
function snap() { const pg = document.querySelector("#stage .page");
  return { s: st.s, sel: Object.assign({}, st.sel), lens: st.lens, shopTab: st.shopTab, flipTab: st.flipTab, detail: st.detail, item: st.item, allCols: st.allCols, shopSel: st.shopSel,
    scroll: pg ? { page: pg.scrollTop, tw: [...document.querySelectorAll("#stage .left .tw, #stage .page .tw")].map(t => t.scrollTop) } : null, focus: focusKey(document.activeElement) }; }
function go(k, push) { if (push !== false && st.s !== k) st.hist.push(snap()); if (st.s !== k) { st.detail = false; st.flipTab = null; } st.s = k; st.modal = null; st.sideOpen = false; st.pal = null; render(); }
function back() { const o = st.hist.pop(); if (!o) return false; if (typeof o === "string") { go(o, false); return true; }
  Object.assign(st, { s: o.s, sel: o.sel, lens: o.lens, shopTab: o.shopTab, flipTab: o.flipTab, detail: o.detail, item: o.item, allCols: o.allCols, shopSel: o.shopSel, modal: null, sideOpen: false, pal: null });
  if (o.scroll) st.scroll[o.s] = o.scroll; st.restoreFocus = o.focus; render(); return true; }
/* focus identity survives re-rendering (strings are re-generated) */
function focusKey(el) { if (!el || el === document.body || !el.closest || !el.closest("#stage")) return null;
  const a = ["data-fid", "data-go", "data-act", "data-arg", "data-pick", "data-nav", "id"].map(k => el.getAttribute(k) || "").join("|"); return a.replace(/\|/g, "") ? a : null; }
function findByKey(k) { if (!k) return null; return [...document.querySelectorAll("#stage [tabindex], #stage button, #stage input, #stage summary")].find(e => focusKey(e) === k) || null; }

/* ---------- nav ---------- */
function nav() {
  const groups = {}; UI.SCREENS.forEach(s => (groups[s.group] = groups[s.group] || []).push(s));
  const opt = (arr, cur) => arr.map(([v, l]) => `<option value="${v}"${String(v) === String(cur) ? " selected" : ""}>${l}</option>`).join("");
  const [w, h] = winSize();
  let html = `<h1>Auction Forever · UX v2.3</h1><p>Navigable prototype. ALL DATA IS FICTITIOUS.</p>
   <a data-nav="landing" class="${st.s === "landing" ? "on" : ""}">Start</a><a data-nav="guide" class="${st.s === "guide" ? "on" : ""}">Guía de navegación (ES)</a>
   <label>Scenario</label><select id="sc">${opt(AF.SCENARIOS.map(s => [s[0], s[1]]), st.sc)}</select>
   <label>Resolution · Windows scale</label><div class="row2"><select id="res">${opt(RES.map(([a, b]) => [a + "x" + b, a + "×" + b]), st.r)}</select><select id="z">${opt(SCALES.map(x => [x, x + " %"]), st.z)}</select></div>
   <div style="color:#8a909a;margin-top:3px">Window ${w}×${h} logical px · BROWSER SIMULATION</div>
   <label>App text size · density (Preferences)</label><div class="row2"><select id="ts">${opt([90, 100, 110, 125, 150].map(x => [x, x + " %"]), st.ts)}</select><select id="dn">${opt([["comfortable", "Comfortable"], ["compact", "Compact"]], st.density)}</select></div>
   <div class="row2"><button id="fit" class="${st.fit ? "on" : ""}">${st.fit ? "Fit" : "1:1"}</button><button id="theme">${st.theme === "dark" ? "Dark" : "Light"}</button><button id="cmpbtn" class="${st.cmp ? "on" : ""}">Compare with current</button></div>
   <div class="row2"><button id="devbtn" class="${st.dev ? "on" : ""}">Developer tools ${st.dev ? "on" : "off"}</button></div>`;
  for (const g of Object.keys(groups)) html += `<h2>${g}</h2>` + groups[g].map(s => `<a data-nav="${s.key}" class="${s.key === st.s ? "on" : ""}">${s.label}</a>`).join("");
  html += `<h2>Historical captures (main e010d83, before phase 1)</h2><p class="hist-note">HISTORICAL: not the verified base 2.0.619 (beec461). Kept only to compare with v2.</p>` + CURRENT.map(([f, l]) => `<a data-nav="cur:${f}" class="${st.s === "cur:" + f ? "on" : ""}">${l}</a>`).join("");
  document.getElementById("nav").innerHTML = html;
  document.getElementById("sc").onchange = e => { st.sc = e.target.value; resetSession(); render(); };
  document.getElementById("res").onchange = e => { st.r = e.target.value; st.forceW = 0; render(); };
  document.getElementById("z").onchange = e => { st.z = +e.target.value; st.forceW = 0; render(); };
  document.getElementById("ts").onchange = e => { st.ts = +e.target.value; render(); };
  document.getElementById("dn").onchange = e => { st.density = e.target.value; render(); };
  document.getElementById("fit").onclick = () => { st.fit = !st.fit; render(); };
  document.getElementById("theme").onclick = () => { st.theme = st.theme === "dark" ? "light" : "dark"; render(); };
  document.getElementById("cmpbtn").onclick = () => { st.cmp = !st.cmp; render(); };
  document.getElementById("devbtn").onclick = () => { st.dev = !st.dev; render(); };
}

/* ---------- render ---------- */
/* v2.3.1: an asynchronous re-render (sync timer, toast) must never lose what the user is typing or has chosen in an open
   dialog: values, checks, focus and text selection are carried over when the same dialog is still open. */
function captureForm() { const pal = document.querySelector("#stage .palette"), pa = document.activeElement;
  if (pal) return pa && pa.id === "palq" ? { pal: 1, sel: [pa.selectionStart, pa.selectionEnd] } : null; /* Ctrl+K: keep caret and selection */
  const md = document.querySelector("#stage .modal"); if (!md) return null; const a = document.activeElement, vals = {};
  md.querySelectorAll("input, textarea, select").forEach((i, n) => { vals[i.id || i.name + ":" + (i.type === "radio" ? i.value : n)] = { v: i.value, c: i.checked }; });
  let sel = null; try { if (a && md.contains(a) && a.selectionStart !== null && a.selectionStart !== undefined) sel = [a.selectionStart, a.selectionEnd]; } catch (e) { /* not a text field */ }
  return { modal: st.modal, vals, focus: a && md.contains(a) ? (a.id || a.name + ":" + a.value) : null, sel }; }
function restoreForm(f) { if (!f || !st.modal || f.modal !== st.modal) return; const md = document.querySelector("#stage .modal"); if (!md) return;
  md.querySelectorAll("input, textarea, select").forEach((i, n) => { const o = f.vals[i.id || i.name + ":" + (i.type === "radio" ? i.value : n)]; if (!o) return;
    if (i.type === "checkbox" || i.type === "radio") i.checked = o.c; else i.value = o.v;
    if (i.dataset.enable) { const b = document.getElementById(i.dataset.enable); if (b) b.disabled = !i.checked; } if (i.id === "mconf") { const b = document.getElementById("mdel"); if (b) b.disabled = !i.checked; } });
  if (f.focus) { const el = md.querySelector(`[id="${f.focus}"]`) || [...md.querySelectorAll("input")].find(i => i.name + ":" + i.value === f.focus); if (el) { el.focus({ preventScroll: true }); if (f.sel) try { el.setSelectionRange(f.sel[0], f.sel[1]); } catch (e) { /* ignore */ } } }
  return true; }
function render() {
  const form = captureForm();
  const fk = st.restoreFocus !== undefined ? st.restoreFocus : focusKey(document.activeElement); st.restoreFocus = undefined;
  writeHash(); if (!document.body.classList.contains("bare")) nav();
  const stage = document.getElementById("stage");
  if (st.s === "landing") { stage.innerHTML = UI.landing(); return; }
  if (st.s === "guide") { stage.innerHTML = UI.guide(); return; }
  const [w, h] = winSize(), dir = st.theme === "dark" ? "1920-oscuro" : "1920-claro";
  if (st.s.startsWith("cur:")) { const f = st.s.slice(4); stage.innerHTML = `<p class="cap"><b>HISTORICAL capture</b> — main e010d83 (19-12, before phase 1) with the fictitious test database, 1920×1080. <b>Not the verified base 2.0.619 (beec461)</b>: phase 1 changed Shopping list, Sell queue and sync since.</p><img src="assets/current/${dir}/${f}.webp" style="max-width:100%;border:1px solid #000" alt="${f}">`; return; }
  const scr = screen(st.s) || screen("today");
  const sc = scr.force || st.sc;
  const R = AF.build(sc, opts()); st.lastR = R;
  const view = Object.assign({}, st, { w, h, lens: st.lens });
  // keep the list's scroll position across re-renders (P-13: back from the detail panel returns to the same place)
  const prevPage = document.querySelector("#stage .page"); if (prevPage && st.lastScreen) { st.scroll[st.lastScreen] = { page: prevPage.scrollTop, tw: [...document.querySelectorAll("#stage .left .tw")].map(t => t.scrollTop) }; }
  let out = scr.render(view, R);
  if (st.modal && st.modal.startsWith("exc:")) out.modal = UI.exceptionModal(st.modal.slice(4));
  if (st.modal === "preset") out.modal = UI.presetModal(view, R, st.pendingPreset);
  if (st.modal === "maint") out.modal = UI.maintModal(R);
  if (st.modal === "install") out.modal = UI.installModal(R, view);
  if (st.modal === "cap") out.modal = UI.capModal(R, view);
  if (st.pal) out.modal = UI.paletteBox(R, st.pal, view);
  if (st.modal && st.modal.startsWith("exclude:")) { const id = +st.modal.slice(8);
    out.modal = UI.modal(`Exclude ${UI.esc(R.items[id].name)} from flips`, `<p class="muted">It stays visible in Flips as "Excluded by you" with this reason, and never enters the Shopping list as a flip. You can re-enable it at any time.</p><label>Reason <input id="exReason" value="I farm it myself" style="width:100%"></label>`,
      UI.btn("Cancel", { act: "closeModal" }) + UI.btn("Exclude", { p: 1, act: "doExclude", arg: id })); }
  let win = UI.win(view, R, { dest: scr.dest, sub: scr.sub, content: out.content, modal: out.modal, badge: out.badge });
  if (st.toast) win = win.replace(/<\/div>\s*$/, `<div class="toast">${UI.esc(st.toast)}</div></div>`);
  const z = st.z / 100, label = `<span class="simlabel">BROWSER SIMULATION — ${st.forceW ? `window ${w}×${h} logical px (design size)` : `${st.r.replace("x", "×")} at ${st.z} % Windows scaling → window ${w}×${h} logical px`} · not a PySide6-on-Windows test</span>`;
  const scen = AF.SCENARIOS.find(s => s[0] === sc);
  const cap = `<p class="cap"><b>${scr.label}</b> · scenario <b>${scen[1]}</b>${scr.force ? " (forced by this state screen)" : ""}${scr.note ? " · " + scr.note : ""}</p>`;
  const bare = document.body.classList.contains("bare");
  st.lastScreen = st.s;
  if (bare) { stage.innerHTML = (qs.get("label") === "0" ? "" : label) + `<div id="wwrap">${win}</div>`; restoreScroll(); post(fk, form); return; }
  if (st.cmp) {
    const f = scr.cmp || "today_today";
    stage.innerHTML = cap + label + `<div class="cmpgrid"><div><h4>Prototype v2.3</h4><div class="fitwrap" id="fw">${win}</div></div><div><h4>HISTORICAL capture · main e010d83 (before phase 1) · ${f}</h4><img src="assets/current/${dir}/${f}.webp" alt="current ${f}"></div></div>`;
  } else stage.innerHTML = cap + label + `<div class="fitwrap" id="fw">${win}</div>`;
  const fw = document.getElementById("fw"), wEl = fw.querySelector(".win");
  const avail = fw.parentElement.clientWidth - 2, sc2 = st.fit ? Math.min(1, avail / w, (st.cmp ? 9e9 : (window.innerHeight - 90) / h)) : 1;
  wEl.style.transform = `scale(${sc2})`; fw.style.width = Math.ceil(w * sc2) + "px"; fw.style.height = Math.ceil(h * sc2) + "px";
  restoreScroll(); post(fk, form);
}
/* v2.3 keyboard: every clickable element of the window is reachable with Tab, has a role and a visible focus;
   focus is kept across re-renders, moved into an open dialog and returned to the control that opened it. */
function post(fk, form) {
  saveSession();
  if (restoreForm(form)) return;
  document.querySelectorAll("#stage [data-go], #stage [data-act], #stage [data-pick]").forEach(el => {
    if (/^(BUTTON|INPUT|SELECT|A|SUMMARY|TEXTAREA)$/.test(el.tagName) || el.hasAttribute("tabindex")) return;
    if (el.classList.contains("sideback") || el.classList.contains("pal-bg")) return;
    el.tabIndex = 0; if (!el.getAttribute("role") && el.tagName !== "TR") el.setAttribute("role", "button"); });
  const md = document.querySelector("#stage .modal, #stage .palette");
  if (md && form && form.pal) { const q = document.getElementById("palq"); if (q) { q.focus({ preventScroll: true }); try { q.setSelectionRange(form.sel[0], form.sel[1]); } catch (e) { /* not a text field */ } return; } }
  if (md) { if (!md.contains(document.activeElement)) { const f = md.querySelector("[data-autofocus], input:not([type=checkbox]):not([type=radio]), input, button:not([disabled])"); if (f) f.focus({ preventScroll: true }); } return; }
  if (st.revealDetail) { st.revealDetail = false; const d = document.querySelector('#stage [data-detail="shop"]');
    if (d) { const h = d.querySelector("h3"), pg = document.querySelector("#stage .page"), P = pg ? pg.getBoundingClientRect() : null, r = (h || d).getBoundingClientRect();
      if (!P || r.top < P.top || r.bottom > P.bottom) d.scrollIntoView({ block: "start", inline: "nearest" });
      if (h) h.focus({ preventScroll: true }); return; } }
  if (st.focusSel) { const el = document.querySelector("#stage " + st.focusSel); st.focusSel = null; if (el) { el.focus({ preventScroll: true }); return; } }
  const el = findByKey(fk); if (el) el.focus({ preventScroll: true });
}
/* ---------- v2.3 simulated sync: Saved → writing → written (pending /reload) → loaded (receipt) or error ---------- */
const WRITE_MS = +(qs.get("writems") || 700), SAVE_MS = 250;
/* v2.3.1: stages saved → writing → written (pending /reload) | error. The pending changes are a list (deduplicated), so a
   retry or a reload of the window never adds an operation twice. A write interrupted by a reload is resumed once. */
function startSync(desc) {
  const base = st.sync && st.sync.stage !== "loaded" ? st.sync.list : ((st.lastR && st.lastR.ctx.changesList) || []);
  const list = base.slice(); if (desc && !list.includes(desc)) list.push(desc);
  const tok = Math.random(); st.sync = { stage: "saved", list, tok, at: Date.now() };
  render(); runWrite(tok, SAVE_MS);
}
function runWrite(tok, delay) {
  setTimeout(() => { if (!st.sync || st.sync.tok !== tok) return; st.sync.stage = "writing"; render();
    setTimeout(() => { if (!st.sync || st.sync.tok !== tok) return; if (st.failNext) { st.sync.stage = "error"; st.failNext = false; } else st.sync.stage = "pending"; st.sync.resumed = false; render(); }, WRITE_MS);
  }, delay); }
function resumeInterruptedWrite() { if (st.sync && (st.sync.stage === "saved" || st.sync.stage === "writing")) { const tok = Math.random(); st.sync.tok = tok; st.sync.stage = "writing"; st.sync.resumed = true; runWrite(tok, 0); } }
function flash(t) { st.toast = t; render(); clearTimeout(flash.t); flash.t = setTimeout(() => { st.toast = null; render(); }, 2600); }
function logAudit(t) { st.audit.push({ at: Date.now(), t }); }
function restoreScroll() { const sv = st.scroll[st.s]; if (!sv) return; const pg = document.querySelector("#stage .page"); if (pg && !st.detail) pg.scrollTop = sv.page;
  document.querySelectorAll("#stage .left .tw").forEach((t, i) => { if (sv.tw[i] !== undefined) t.scrollTop = sv.tw[i]; }); }

/* ---------- interactions ---------- */
document.addEventListener("click", e => {
  const n = e.target.closest("[data-nav]"); if (n) { e.preventDefault(); go(n.dataset.nav); return; }
  const a = e.target.closest("[data-act]"), gEl = e.target.closest("[data-go]"), p = e.target.closest("[data-pick]");
  if (a) {
    const act = a.dataset.act, arg = a.dataset.arg;
    const A = {
      back: () => back(),
      palette: () => openPalette(a), closeModal: () => closeModal(),
      toast: () => { if (st.modal && String(st.modal).startsWith("exc:")) st.modal = null; st.toast = arg; render(); setTimeout(() => { st.toast = null; render(); }, 2200); },
      lens: () => { st.lens = arg; if (st.s !== "flips") st.s = "flips"; render(); }, shopTab: () => { st.shopTab = arg; render(); },
      exclude: () => { st.modal = "exclude:" + arg; render(); },
      doExclude: () => { const R = AF.build(st.sc, opts()); const ex = (st.excl || R.led.exclusions).slice(); const r = document.getElementById("exReason"); ex.push({ itemId: +arg, reason: r ? r.value : "", at: AF.NOW }); st.excl = ex; st.modal = null; st.lens = "excluded"; render(); },
      reenable: () => { const R = AF.build(st.sc, opts()); st.excl = (st.excl || R.led.exclusions).filter(x => x.itemId !== +arg); st.toast = "Re-enabled: it is checked again like any other flip."; render(); setTimeout(() => { st.toast = null; render(); }, 2200); },
      preset: () => { if (arg === st.preset) return; st.pendingPreset = arg; st.modal = "preset"; render(); },
      applyPreset: () => { st.preset = arg; st.modal = null; if (st.s === "preset_diff") st.s = "essentials"; render(); },
      dev: () => { st.dev = !st.dev; render(); }, theme: () => { st.theme = arg; render(); }, scheme: () => { st.scheme = arg; render(); },
      item: () => { st.item = +arg; render(); }, modal: () => { st.modal = arg; render(); }, noop: () => {},
      side: () => { st.sideOpen = !st.sideOpen; render(); }, cols: () => { st.allCols = !st.allCols; render(); }, detailClose: () => { st.detail = false; render(); },
      flipTab: () => { st.flipTab = arg; st.detail = false; render(); }, ts: () => { st.ts = +arg; render(); }, density: () => { st.density = arg; render(); },
      exception: () => { st.modal = "exc:" + arg; render(); },
      accept: () => { const id = +arg, R = st.lastR || AF.build(st.sc, opts());
        if (st.acc.includes(id) || R.shopping.some(x => x.kind === "flip" && x.itemId === id)) { flash("Already in the Shopping list: not added twice."); return; }
        st.acc.push(id); st.toast = `Accepted: ${R.items[id].name} added to the Shopping list (once). Saved in the app.`; startSync(`Shopping list: ${R.items[id].name} (accepted flip)`); clearTimeout(flash.t); flash.t = setTimeout(() => { st.toast = null; render(); }, 2600); },
      queueAdd: () => { const id = +arg, R = st.lastR || AF.build(st.sc, opts());
        if (st.qadd.includes(id) || R.queue.some(q => q.itemId === id)) { flash("Already in the Sell queue: not added twice."); return; }
        st.qadd.push(id); st.toast = `${R.items[id].name} added to the Sell queue (Live price). Saved in the app.`; startSync(`Sell queue: ${R.items[id].name} · Live`); clearTimeout(flash.t); flash.t = setTimeout(() => { st.toast = null; render(); }, 2600); },
      syncRetry: () => { if (st.sync && (st.sync.stage === "saved" || st.sync.stage === "writing")) return; startSync(null); },
      syncLoaded: () => { if (st.sync && st.sync.stage === "pending") { st.sync.stage = "loaded"; render(); } },
      failNext: () => { st.failNext = !st.failNext; render(); },
      openInstall: () => { st.draft = {}; st.modalOrigin = '[data-fid="openInstall"]'; st.modal = "install"; render(); },
      openCap: () => { st.draft = {}; st.modalOrigin = '[data-fid="openCap"]'; st.modal = "cap"; render(); },
      confirmInstall: () => { const v = st.draft.inst !== undefined ? st.draft.inst : st.install;
        if (v && v !== st.install) logAudit(`Installation allowed for automatic purchases: ${st.install || "none"} → ${v} (spending limit unchanged: ${AF.fmt.g(st.autoCap)})`);
        st.install = v || st.install; closeModal(); },
      confirmCap: () => { const c = UI.capPreview(st); if (!c.p.ok) return;   // invalid: nothing is saved, the message stays
        if (c.changed) logAudit(`Automatic spending limit per 24 h: ${AF.fmt.g(st.autoCap)} → ${AF.fmt.g(c.p.copper)} (installation unchanged: ${st.install || "none"})`);
        st.autoCap = c.p.copper; closeModal(); },
      palOpen: () => { const it = st.palHits && st.palHits[+arg]; if (it) openHit(it); },
      palClose: () => { st.pal = null; st.focusSel = st.palOrigin || null; render(); },
      ret: () => { st.ret = +arg; render(); },
      shopPick: () => { st.shopSel = st.shopSel === arg ? null : arg; render(); },
    };
    if (A[act]) A[act]();
    if (gEl && gEl.dataset.go) { /* both act and go */ }
    else return;
  }
  if (gEl) { const k = gEl.dataset.go, arg = gEl.dataset.arg; if (k === "item" && arg) st.item = +arg; if (k === "positions" && arg) st.sel.pos = arg; if (k === "queue" && arg) st.sel.q = arg; if (k === "lab_accuracy" && !st.dev) st.dev = true; go(screen(k) ? k : "today"); return; }
  if (p) { const [kind, id] = p.dataset.pick.split(":"); if (kind === "pos") st.sel.pos = id; if (kind === "q") st.sel.q = id; if (kind === "flip") st.sel.flip = id; if (kind === "shop") { if (st.shopSel === id) { closeShopDetail(); return; } const pg = document.querySelector("#stage .page"), sc = document.querySelector("#stage .scrollcol");
      st.shopOrigin = { id, page: pg ? pg.scrollTop : 0, col: sc ? sc.scrollTop : 0 }; st.shopSel = id; st.revealDetail = true; render(); return; } if (kind === "pos" || kind === "flip") st.detail = true; render(); }
});
function closeShopDetail() { const o = st.shopOrigin; st.shopSel = null; st.revealDetail = false; st.restoreFocus = null; render();
  if (o) { const pg = document.querySelector("#stage .page"), sc = document.querySelector("#stage .scrollcol"); if (pg) pg.scrollTop = o.page; if (sc) sc.scrollTop = o.col;
    const r = document.querySelector(`#stage tr[data-pick="shop:${o.id}"]`); if (r) r.focus({ preventScroll: true }); } st.shopOrigin = null; }
function closeModal() { st.modal = null; st.draft = {}; const base = { preset_diff: "essentials", maintenance_preview: "maintenance", exclusions: "flips", palette: "today", whatmoved: "today", capacity_confirm: "shopping" }[st.s]; if (base) st.s = base;
  st.focusSel = st.modalOrigin || null; st.modalOrigin = null; render(); }
function openPalette(from) { st.palOrigin = from && from.dataset && from.dataset.fid ? `[data-fid="${from.dataset.fid}"]` : '[data-act="palette"]'; st.pal = { q: "", sel: 0 }; render(); }
function openHit(it) { const from = st.s; st.pal = null;
  if (it.act === "accept") { go("flips"); st.sel.flip = String(it.arg); render(); return; }
  if (it.go === "item") { st.hist.push(snap()); st.item = it.item; st.s = "item"; st.detail = false; render(); return; }
  go(it.go); if (from === st.s) render(); }
function palRefresh() { const box = document.getElementById("pallist"); if (!box) return; box.outerHTML = UI.palList(st.lastR, st.pal, st); }
const DEST_FIRST = Object.fromEntries(UI.DESTS.map(d => [d[0], d[3][0][0]]));
const HELP_FOR = { sell: "formulas", buy: "formulas", results: "glossary", settings: "formulas", data: "workflow", today: "start" };
const inStage = el => el && el.closest && el.closest("#stage");
function moveFocus(list, el, d) { const i = list.indexOf(el); if (i < 0) return false; const nx = list[Math.max(0, Math.min(list.length - 1, i + d))]; if (nx) nx.focus(); return true; }
document.addEventListener("keydown", e => {
  const ae = document.activeElement;
  if (st.pal) {   // command palette: filter, choose with arrows, Enter opens, Esc returns to where it was opened
    if (e.key === "Escape") { e.preventDefault(); st.pal = null; st.focusSel = st.palOrigin || null; render(); return; }
    if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); const nHits = (st.palHits || []).length; st.pal.sel = Math.max(0, Math.min(nHits - 1, st.pal.sel + (e.key === "ArrowDown" ? 1 : -1))); palRefresh(); return; }
    if (e.key === "Enter") { e.preventDefault(); const it = (st.palHits || [])[st.pal.sel]; if (it) openHit(it); return; }
    if (e.key === "Tab") { e.preventDefault(); return; }
    return;
  }
  if (e.ctrlKey && (e.key === "k" || e.key === "K")) { e.preventDefault(); if (!st.s.startsWith("cur:") && st.s !== "landing" && st.s !== "guide") openPalette(); return; }
  if (st.modal || ["preset_diff", "maintenance_preview", "exclusions", "palette", "whatmoved", "capacity_confirm"].includes(st.s) && document.querySelector('#stage [data-act="closeModal"]')) {
    if (e.key === "Escape") { e.preventDefault(); closeModal(); return; }
    if (e.key === "Tab") { const md = document.querySelector("#stage .modal"); if (md) { const f = [...md.querySelectorAll("button:not([disabled]), input, [tabindex]")]; if (f.length) { const i = f.indexOf(ae); if (e.shiftKey && (i <= 0)) { e.preventDefault(); f[f.length - 1].focus(); } else if (!e.shiftKey && (i === f.length - 1 || i < 0)) { e.preventDefault(); f[0].focus(); } } } }
    return;
  }
  if (e.key === "Escape" && st.detail) { st.detail = false; render(); return; }
  if (e.key === "Escape" && st.sideOpen) { st.sideOpen = false; st.focusSel = '[data-act="side"]'; render(); return; }
  if (e.key === "Escape" && st.shopSel) { closeShopDetail(); return; }
  if (e.key === "Escape" && !/^(INPUT|SELECT|TEXTAREA)$/.test(ae && ae.tagName || "")) { if (back()) { e.preventDefault(); } return; }
  if (e.altKey && e.key === "ArrowLeft") { e.preventDefault(); back(); return; }
  // activation and arrow keys on focusable non-button elements
  if (inStage(ae) && ae.getAttribute("tabindex") === "0" && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); ae.click(); return; }
  if (inStage(ae) && /^Arrow/.test(e.key) && !/^(INPUT|SELECT|TEXTAREA)$/.test(ae.tagName)) {
    const grp = ae.closest(".side, .subnav, .tabs, .lens, .quick, tbody");
    if (grp) { const sel = grp.tagName === "TBODY" ? "tr[tabindex]" : grp.classList.contains("side") ? ".it[tabindex]" : "[tabindex]";
      const list = [...grp.querySelectorAll(sel)].filter(x => x.offsetParent !== null);
      const vertical = grp.tagName === "TBODY" || grp.classList.contains("side");
      const d = vertical ? (e.key === "ArrowDown" ? 1 : e.key === "ArrowUp" ? -1 : 0) : (e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0);
      if (d && moveFocus(list, ae, d)) { e.preventDefault(); return; } }
  }
  const map = UI.SHORTCUTS[st.scheme];
  if (e.key === "F1") { e.preventDefault(); if (st.scheme === "new") { const sc = screen(st.s); go((sc && HELP_FOR[sc.dest]) || "start"); } else go("shortcuts"); return; }
  if (e.ctrlKey && /^[1-8]$/.test(e.key)) { const dest = Object.keys(map).find(d => map[d] === "Ctrl+" + e.key); if (dest) { e.preventDefault(); go(DEST_FIRST[dest]); } }
});
document.addEventListener("input", e => { if (e.target.id === "palq" && st.pal) { st.pal.q = e.target.value; st.pal.sel = 0; palRefresh(); }
  if (e.target.id === "capIn") { st.draft.cap = e.target.value; capRefresh(); } });
document.addEventListener("change", e => { if (e.target.name === "inst") { st.draft.inst = e.target.value; const a = document.querySelector("[data-after-inst]"); if (a) a.textContent = e.target.value; } });
function capRefresh() { const c = UI.capPreview(st), err = document.querySelector("[data-caperr]"), af = document.querySelector("[data-after]"), b = document.getElementById("confCap");
  if (err) err.textContent = c.p.ok ? "" : c.p.err; if (af) af.innerHTML = c.after; if (b) { b.disabled = !c.p.ok; b.title = c.p.ok ? "" : c.p.err; } }
document.addEventListener("change", e => { if (e.target.id === "mconf") { const b = document.getElementById("mdel"); if (b) b.disabled = !e.target.checked; }
  if (e.target.dataset && e.target.dataset.enable) { const b = document.getElementById(e.target.dataset.enable); if (b) b.disabled = !e.target.checked; } });
window.addEventListener("resize", () => { if (!st.s.startsWith("cur:") && st.s !== "landing" && st.s !== "guide") render(); });
render();
})();
