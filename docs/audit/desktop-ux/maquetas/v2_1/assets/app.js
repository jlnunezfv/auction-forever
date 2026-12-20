/* Prototype runtime: navigation, scenario/resolution switchers, interactions. Not product code. */
(function () {
"use strict";
const AF = window.AF, UI = window.AFUI;
const RES = [[1280, 720], [1366, 768], [1920, 1080], [2560, 1440], [3840, 2160]], SCALES = [100, 125, 150], TASKBAR = 48;
const CURRENT = [["today_today", "Today"], ["buy_flips", "Buy › Flips"], ["buy_list", "Buy › Buy list"], ["buy_crafting", "Buy › Crafting"], ["sell_auctions", "Sell › My auctions"], ["sell_bags", "Sell › In your bags"], ["sell_queue", "Sell › Sell queue"],
  ["results_profit", "Results › Profit"], ["results_myflips", "Results › My flips"], ["results_accuracy", "Results › App accuracy"], ["item_earthroot_0_sell", "Item sheet: Earthroot"], ["data_synchealth", "Data & health › Sync & health"], ["data_validation", "Data & health › Validation Center"], ["settings_settings", "Settings"]];
const qs = new URLSearchParams(location.search);
const st = { s: "landing", sc: "recent", r: "1920x1080", z: 100, theme: "dark", cmp: false, fit: true, dev: false, scheme: "new", preset: "normal", sel: {}, lens: null, shopTab: null, item: 2449, modal: null, excl: null, toast: null, hist: [], ts: 100, density: "comfortable", sideOpen: false, allCols: false, detail: false, flipTab: null, scroll: {} };
function readHash() { const h = new URLSearchParams(location.hash.slice(1));
  if (h.get("s")) st.s = h.get("s"); if (h.get("sc")) st.sc = h.get("sc"); if (h.get("r")) st.r = h.get("r"); if (h.get("z")) st.z = +h.get("z");
  if (h.get("t")) st.theme = h.get("t"); st.cmp = h.get("cmp") === "1"; if (h.get("dev")) st.dev = h.get("dev") === "1"; if (h.get("k")) st.scheme = h.get("k");
  if (h.get("item")) st.item = +h.get("item"); if (h.get("w")) st.forceW = +h.get("w"); if (h.get("h")) st.forceH = +h.get("h"); if (h.get("pos")) st.sel.pos = h.get("pos");
  if (h.get("ts")) st.ts = +h.get("ts"); if (h.get("dn")) st.density = h.get("dn"); st.detail = h.get("d") === "1"; st.sideOpen = h.get("side") === "1"; st.allCols = h.get("cols") === "1"; if (h.get("ft")) st.flipTab = h.get("ft"); if (h.get("lens")) st.lens = h.get("lens"); if (h.get("modal")) st.modal = h.get("modal"); }
function writeHash() { const h = new URLSearchParams({ s: st.s, sc: st.sc, r: st.r, z: st.z, t: st.theme }); if (st.cmp) h.set("cmp", "1"); if (st.dev) h.set("dev", "1"); if (st.scheme !== "new") h.set("k", st.scheme);
  if (st.s === "item") h.set("item", st.item); if (st.forceW) { h.set("w", st.forceW); h.set("h", st.forceH); }
  if (st.ts !== 100) h.set("ts", st.ts); if (st.density !== "comfortable") h.set("dn", st.density); if (st.detail) h.set("d", "1"); if (st.sideOpen) h.set("side", "1"); if (st.allCols) h.set("cols", "1"); if (st.flipTab) h.set("ft", st.flipTab); if (st.sel.pos) h.set("pos", st.sel.pos); const nh = "#" + h.toString(); if (location.hash !== nh) history.replaceState(null, "", nh); }
readHash();
if (qs.get("bare") === "1") document.body.classList.add("bare");
const screen = k => UI.SCREENS.find(x => x.key === k);
function winSize() { if (st.forceW) return [st.forceW, st.forceH]; const [W, H] = st.r.split("x").map(Number), z = st.z / 100; return [Math.round(W / z), Math.round(H / z) - TASKBAR]; }
function go(k, push) { if (push !== false && st.s !== k) st.hist.push(st.s); if (st.s !== k) { st.detail = false; st.flipTab = null; } st.s = k; st.modal = null; st.sideOpen = false; render(); }

/* ---------- nav ---------- */
function nav() {
  const groups = {}; UI.SCREENS.forEach(s => (groups[s.group] = groups[s.group] || []).push(s));
  const opt = (arr, cur) => arr.map(([v, l]) => `<option value="${v}"${String(v) === String(cur) ? " selected" : ""}>${l}</option>`).join("");
  const [w, h] = winSize();
  let html = `<h1>Auction Forever · UX v2</h1><p>Navigable prototype. ALL DATA IS FICTITIOUS.</p>
   <a data-nav="landing" class="${st.s === "landing" ? "on" : ""}">Start</a><a data-nav="guide" class="${st.s === "guide" ? "on" : ""}">Guía de navegación (ES)</a>
   <label>Scenario</label><select id="sc">${opt(AF.SCENARIOS.map(s => [s[0], s[1]]), st.sc)}</select>
   <label>Resolution · Windows scale</label><div class="row2"><select id="res">${opt(RES.map(([a, b]) => [a + "x" + b, a + "×" + b]), st.r)}</select><select id="z">${opt(SCALES.map(x => [x, x + " %"]), st.z)}</select></div>
   <div style="color:#8a909a;margin-top:3px">Window ${w}×${h} logical px · BROWSER SIMULATION</div>
   <label>App text size · density (Preferences)</label><div class="row2"><select id="ts">${opt([90, 100, 110, 125, 150].map(x => [x, x + " %"]), st.ts)}</select><select id="dn">${opt([["comfortable", "Comfortable"], ["compact", "Compact"]], st.density)}</select></div>
   <div class="row2"><button id="fit" class="${st.fit ? "on" : ""}">${st.fit ? "Fit" : "1:1"}</button><button id="theme">${st.theme === "dark" ? "Dark" : "Light"}</button><button id="cmpbtn" class="${st.cmp ? "on" : ""}">Compare with current</button></div>
   <div class="row2"><button id="devbtn" class="${st.dev ? "on" : ""}">Developer tools ${st.dev ? "on" : "off"}</button></div>`;
  for (const g of Object.keys(groups)) html += `<h2>${g}</h2>` + groups[g].map(s => `<a data-nav="${s.key}" class="${s.key === st.s ? "on" : ""}">${s.label}</a>`).join("");
  html += `<h2>Current app (main e010d83)</h2>` + CURRENT.map(([f, l]) => `<a data-nav="cur:${f}" class="${st.s === "cur:" + f ? "on" : ""}">${l}</a>`).join("");
  document.getElementById("nav").innerHTML = html;
  document.getElementById("sc").onchange = e => { st.sc = e.target.value; render(); };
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
function render() {
  writeHash(); if (!document.body.classList.contains("bare")) nav();
  const stage = document.getElementById("stage");
  if (st.s === "landing") { stage.innerHTML = UI.landing(); return; }
  if (st.s === "guide") { stage.innerHTML = UI.guide(); return; }
  const [w, h] = winSize(), dir = st.theme === "dark" ? "1920-oscuro" : "1920-claro";
  if (st.s.startsWith("cur:")) { const f = st.s.slice(4); stage.innerHTML = `<p class="cap"><b>Current state</b> — real screenshot of main (e010d83) with the fictitious test database, 1920×1080.</p><img src="assets/current/${dir}/${f}.webp" style="max-width:100%;border:1px solid #000" alt="${f}">`; return; }
  const scr = screen(st.s) || screen("today");
  const sc = scr.force || st.sc;
  const R = AF.build(sc, { preset: st.preset, exclusions: st.excl || undefined });
  const view = Object.assign({}, st, { w, h, lens: st.lens });
  // keep the list's scroll position across re-renders (P-13: back from the detail panel returns to the same place)
  const prevPage = document.querySelector("#stage .page"); if (prevPage && st.lastScreen) { st.scroll[st.lastScreen] = { page: prevPage.scrollTop, tw: [...document.querySelectorAll("#stage .left .tw")].map(t => t.scrollTop) }; }
  let out = scr.render(view, R);
  if (st.modal && st.modal.startsWith("exc:")) out.modal = UI.exceptionModal(st.modal.slice(4));
  if (st.modal === "preset") out.modal = UI.presetModal(view, R, st.pendingPreset);
  if (st.modal === "maint") out.modal = UI.maintModal(R);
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
  if (bare) { stage.innerHTML = (qs.get("label") === "0" ? "" : label) + `<div id="wwrap">${win}</div>`; restoreScroll(); return; }
  if (st.cmp) {
    const f = scr.cmp || "today_today";
    stage.innerHTML = cap + label + `<div class="cmpgrid"><div><h4>Prototype v2</h4><div class="fitwrap" id="fw">${win}</div></div><div><h4>Current app (main e010d83) · ${f}</h4><img src="assets/current/${dir}/${f}.webp" alt="current ${f}"></div></div>`;
  } else stage.innerHTML = cap + label + `<div class="fitwrap" id="fw">${win}</div>`;
  const fw = document.getElementById("fw"), wEl = fw.querySelector(".win");
  const avail = fw.parentElement.clientWidth - 2, sc2 = st.fit ? Math.min(1, avail / w, (st.cmp ? 9e9 : (window.innerHeight - 90) / h)) : 1;
  wEl.style.transform = `scale(${sc2})`; fw.style.width = Math.ceil(w * sc2) + "px"; fw.style.height = Math.ceil(h * sc2) + "px";
  restoreScroll();
}
function restoreScroll() { const sv = st.scroll[st.s]; if (!sv) return; const pg = document.querySelector("#stage .page"); if (pg && !st.detail) pg.scrollTop = sv.page;
  document.querySelectorAll("#stage .left .tw").forEach((t, i) => { if (sv.tw[i] !== undefined) t.scrollTop = sv.tw[i]; }); }

/* ---------- interactions ---------- */
document.addEventListener("click", e => {
  const n = e.target.closest("[data-nav]"); if (n) { e.preventDefault(); go(n.dataset.nav); return; }
  const a = e.target.closest("[data-act]"), gEl = e.target.closest("[data-go]"), p = e.target.closest("[data-pick]");
  if (a) {
    const act = a.dataset.act, arg = a.dataset.arg;
    const A = {
      back: () => { if (st.hist.length) go(st.hist.pop(), false); },
      palette: () => go("palette"), closeModal: () => { st.modal = null; const base = { preset_diff: "essentials", maintenance_preview: "maintenance", exclusions: "flips", palette: "today", whatmoved: "today" }[st.s]; if (base) st.s = base; render(); },
      toast: () => { if (st.modal && String(st.modal).startsWith("exc:")) st.modal = null; st.toast = arg; render(); setTimeout(() => { st.toast = null; render(); }, 2200); },
      lens: () => { st.lens = arg; if (st.s !== "flips") st.s = "flips"; render(); }, shopTab: () => { st.shopTab = arg; render(); },
      exclude: () => { st.modal = "exclude:" + arg; render(); },
      doExclude: () => { const R = AF.build(st.sc); const ex = (st.excl || R.led.exclusions).slice(); const r = document.getElementById("exReason"); ex.push({ itemId: +arg, reason: r ? r.value : "", at: AF.NOW }); st.excl = ex; st.modal = null; st.lens = "excluded"; render(); },
      reenable: () => { const R = AF.build(st.sc); st.excl = (st.excl || R.led.exclusions).filter(x => x.itemId !== +arg); st.toast = "Re-enabled: it is checked again like any other flip."; render(); setTimeout(() => { st.toast = null; render(); }, 2200); },
      preset: () => { if (arg === st.preset) return; st.pendingPreset = arg; st.modal = "preset"; render(); },
      applyPreset: () => { st.preset = arg; st.modal = null; if (st.s === "preset_diff") st.s = "essentials"; render(); },
      dev: () => { st.dev = !st.dev; render(); }, theme: () => { st.theme = arg; render(); }, scheme: () => { st.scheme = arg; render(); },
      item: () => { st.item = +arg; render(); }, modal: () => { st.modal = arg; render(); }, noop: () => {},
      side: () => { st.sideOpen = !st.sideOpen; render(); }, cols: () => { st.allCols = !st.allCols; render(); }, detailClose: () => { st.detail = false; render(); },
      flipTab: () => { st.flipTab = arg; st.detail = false; render(); }, ts: () => { st.ts = +arg; render(); }, density: () => { st.density = arg; render(); },
      exception: () => { st.modal = "exc:" + arg; render(); },
    };
    if (A[act]) A[act]();
    if (gEl && gEl.dataset.go) { /* both act and go */ }
    else return;
  }
  if (gEl) { const k = gEl.dataset.go, arg = gEl.dataset.arg; if (k === "item" && arg) st.item = +arg; if (k === "positions" && arg) st.sel.pos = arg; if (k === "lab_accuracy" && !st.dev) st.dev = true; go(screen(k) ? k : "today"); return; }
  if (p) { const [kind, id] = p.dataset.pick.split(":"); if (kind === "pos") st.sel.pos = id; if (kind === "q") st.sel.q = id; if (kind === "flip") st.sel.flip = id; if (kind === "pos" || kind === "flip") st.detail = true; render(); }
});
const DEST_FIRST = Object.fromEntries(UI.DESTS.map(d => [d[0], d[3][0][0]]));
const HELP_FOR = { sell: "formulas", buy: "formulas", results: "glossary", settings: "formulas", data: "workflow", today: "start" };
document.addEventListener("keydown", e => {
  if (e.key === "Escape" && !st.modal && st.detail) { st.detail = false; render(); return; }
  if (e.key === "Escape" && st.sideOpen && !st.modal) { st.sideOpen = false; render(); return; }
  if (e.key === "Escape" && (st.modal || ["preset_diff", "maintenance_preview", "exclusions", "palette", "whatmoved"].includes(st.s))) { document.querySelector('[data-act="closeModal"]') ? document.querySelector('[data-act="closeModal"]').click() : go("today"); return; }
  if (e.ctrlKey && (e.key === "k" || e.key === "K")) { e.preventDefault(); go("palette"); return; }
  if (e.altKey && e.key === "ArrowLeft") { e.preventDefault(); if (st.hist.length) go(st.hist.pop(), false); return; }
  const map = UI.SHORTCUTS[st.scheme];
  if (e.key === "F1") { e.preventDefault(); if (st.scheme === "new") { const sc = screen(st.s); go((sc && HELP_FOR[sc.dest]) || "start"); } else go("shortcuts"); return; }
  if (e.ctrlKey && /^[1-8]$/.test(e.key)) { const dest = Object.keys(map).find(d => map[d] === "Ctrl+" + e.key); if (dest) { e.preventDefault(); go(DEST_FIRST[dest]); } }
});
document.addEventListener("change", e => { if (e.target.id === "mconf") { const b = document.getElementById("mdel"); if (b) b.disabled = !e.target.checked; }
  if (e.target.dataset && e.target.dataset.enable) { const b = document.getElementById(e.target.dataset.enable); if (b) b.disabled = !e.target.checked; } });
window.addEventListener("resize", () => { if (!st.s.startsWith("cur:") && st.s !== "landing" && st.s !== "guide") render(); });
render();
})();
