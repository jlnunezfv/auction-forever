/* Screens: Settings, Help, Lab, states and dialogs. FICTITIOUS DATA. */
(function (root) {
"use strict";
const AF = root.AF, UI = root.AFUI;
const { esc, v, conf, btn, est, m, kpis, banner, table, tr, N, kv, sect, card, chanceTxt, dim, empty, g, n, pct, age, clock, day, when, def } = UI;
const fmtP = (val, u) => u === "%" ? pct(val) : String(val);
const cap = s => s[0].toUpperCase() + s.slice(1);

/* ===================== SETTINGS ===================== */
def("essentials", "Settings", "Settings › Essentials (risk preset)", "settings", "essentials", (st, R) => {
  const cur = R.ctx.preset;
  const presets = ["careful", "normal", "bold"].map(p => `<label class="radio${p === cur ? " on" : ""}" data-act="preset" data-arg="${p}"><input type="radio" ${p === cur ? "checked" : ""}> <b>${cap(p)}</b><div class="muted small">${{ careful: "Fewer, safer flips: deeper discount, higher return and chance to sell, smaller stakes.", normal: "The recommended values the method was designed and tested with.", bold: "More flips: smaller discount and return are enough, bigger stakes, more risk." }[p]}</div></label>`).join("");
  return { content: UI.head("Essentials", "The settings most players need. Plain language; details in Advanced.") +
    `<div class="grid2">${card("Risk preset", `<div class="presets">${presets}</div><div class="muted small">Choosing a preset first shows which settings change, old → new values and the impact on today's flips. Nothing is saved until you confirm.</div>`)}
     ${card("Flips and the Shopping list", kv([["Automatic flips to the Shopping list", "<b>Off</b> (default) <span class='muted'>· On only when all 7 checks pass</span>"], ["Budget per export", `${g(R.ctx.budget)} <span class="muted">· the most one export authorises AF-Buy to spend; not a promise to spend it</span>`], ["Excluded items", `${R.led.exclusions.length} · ${btn("Manage exclusions", { g: 1, go: "exclusions" })}`]]))}
     ${card("Selling", kv([["Default price mode for the Sell queue", "<b>Live</b> <span class='muted'>(Minimum and Manual are per entry, never a default)</span>"], ["Manual price warnings", "72 h warning · reconfirm after 14 d"]]))}
     ${card("Data", kv([["Download", "<b>Only my markets</b> <span class='muted'>· never deletes stored history (Data › Maintenance does)</span>"], ["Developer tools", `${st.dev ? "<b>On</b>" : "<b>Off</b>"} <span class="muted">· shows Lab (validation, profiling)</span> ${btn(st.dev ? "Turn off" : "Turn on", { g: 1, act: "dev" })}`]]))}</div>` };
}, { cmp: "settings_settings" });
UI.presetModal = function (st, R, to) {
  const from = R.ctx.preset, d = AF.presetDiff(R.ctx.scenario, from, to);
  const rows = d.params.map(p => tr([esc(p.label), N(fmtP(p.old, p.unit)), "→", N(`<b>${fmtP(p.nw, p.unit)}</b>`), p.old === p.nw ? '<span class="muted">same</span>' : p.key === "flip_fdr" ? '<span class="muted">changes statistical tests (not modelled in this prototype)</span>' : ""], { cls: p.old === p.nw ? "dim" : "" }));
  return UI.modal(`Change risk preset: ${cap(from)} → ${cap(to)}`,
    `${sect(`${d.params.filter(p => p.old !== p.nw).length} settings change`)}${table(["Setting", `#${cap(from)} (now)`, "", `#${cap(to)}`, "Note"], rows)}
     ${sect("Impact on today's flips (same data, recomputed)")}
     ${kv([["Offered flips", `${d.offA.length} → <b>${d.offB.length}</b>${d.removed.length ? ` · no longer offered: ${d.removed.map(esc).join(", ")}` : ""}${d.added.length ? ` · newly offered: ${d.added.map(esc).join(", ")}` : ""}`],
       ["Units to buy", `${n(d.unitsA)} → <b>${n(d.unitsB)}</b>`], ["Cost if all bought", `${g(d.spendA)} → <b>${g(d.spendB)}</b>`], ["Expected result " + est, `${g(d.expA, { sign: 1 })} → <b>${g(d.expB, { sign: 1 })}</b>`],
       ["Flips you already accepted", (() => { const acc = R.shopping.filter(s => s.kind === "flip").map(s => s.name); const hit = acc.filter(x => d.removed.includes(x)); return acc.length ? `${acc.map(esc).join(", ")}: re-checked at the next export${hit.length ? ` · <span class="warn">${hit.map(esc).join(", ")} would be held back and not exported</span>` : " · all still pass"}` : "none"; })()]])}`,
    btn("Cancel", { act: "closeModal" }) + btn(`Save ${cap(to)}`, { p: 1, act: "applyPreset", arg: to }), { wide: 1 });
};
def("preset_diff", "Settings", "Risk preset change (diff before save)", "settings", "essentials", (st, R) => {
  const r = UI.SCREENS.find(s => s.key === "essentials").render(st, R); r.modal = UI.presetModal(st, R, st.pendingPreset || (R.ctx.preset === "careful" ? "normal" : "careful")); return r; }, { cmp: "settings_settings" });
def("preferences", "Settings", "Preferences", "settings", "preferences", (st, R) => ({ content: UI.head("Preferences", "How the app looks and behaves.") +
  `<div class="grid2">${card("Appearance", kv([["Theme", `${btn("Dark", { act: "theme", arg: "dark", g: st.theme !== "dark" })}${btn("Light", { act: "theme", arg: "light", g: st.theme !== "light" })}`], ["Text size", "100 % (90–150 %)"], ["Density", "Comfortable · Compact"]]))}
  ${card("Keyboard", kv([["Shortcuts", `${btn("Classic shortcuts", { act: "scheme", arg: "classic", g: st.scheme !== "classic" })}${btn("New shortcuts", { act: "scheme", arg: "new", g: st.scheme !== "new" })}`], ["While switching", "show a reminder toast when a classic shortcut is used (2 weeks)"]]) + `<div style="margin-top:6px">${btn("See all shortcuts", { g: 1, go: "shortcuts" })}</div>`)}
  ${card("Start", kv([["Open at", "Today"], ["Remember last sub-page", "Yes"]]))}</div>` }), { cmp: "settings_settings" });
def("strategy", "Settings", "Strategy", "settings", "strategy", (st, R) => ({ content: UI.head("Strategy", "How the advice is computed for you.") +
  card("Selling", kv([["Horizon for 'Sells in'", "24 h"], ["Price = highest price with chance at least", "50 %"], ["Listing duration", "24 h (deposit = vendor price × 30 % per unit)"], ["AH cut", pct(AF.CUT) + " of the sale price"]])) +
  card("Buying", kv(Object.keys(R.P).map(k => [AF.PARAM_LABEL[k][0], fmtP(R.P[k], AF.PARAM_LABEL[k][1])]))) }), { cmp: "settings_advanced" });
def("advanced", "Settings", "Advanced", "settings", "advanced", (st, R) => ({ content: UI.head("Advanced", "Every setting a preset moves, one by one. Values matching no preset show as Custom.") +
  table(["Setting", "#Careful", "#Normal", "#Bold", "#Current"], Object.keys(AF.PRESETS.normal).map(k => tr([AF.PARAM_LABEL[k][0], ...["careful", "normal", "bold"].map(p => N(fmtP(AF.PRESETS[p][k], AF.PARAM_LABEL[k][1]))), N(`<b>${fmtP(R.P[k], AF.PARAM_LABEL[k][1])}</b>`)]))) }), { cmp: "settings_advanced" });
def("files", "Settings", "Files & addons", "settings", "files", (st, R) => ({ content: UI.head("Files & addons", "Where the app reads and writes.") +
  card("", kv([["WoW folder", "C:\\Games\\World of Warcraft\\_classic_era_"], ["Price Broker", "2.12.0 ✓ installed"], ["Scanner", "1.10.0 ✓ installed"], ["Data.lua (written by the app)", "…\\Interface\\AddOns\\PriceBrokerForever\\Data.lua"], ["SavedVariables (read by the app)", "…\\WTF\\Account\\…\\SavedVariables\\AuctionForeverScanner.lua"], ["App data", "Documents\\AuctionForever"]])) }), { cmp: "settings_settings" });

/* ===================== HELP ===================== */
def("start", "Help", "Getting started", "help", "start", (st, R) => ({ content: UI.head("Getting started", "Five steps, about 10 minutes.") +
  `<ol class="steps-list"><li class="ok">Choose your WoW folder <span class="muted">— done</span></li><li class="ok">Install Price Broker and Scanner <span class="muted">— done</span></li><li class="ok">Pick your market (PvE Horde · EU) <span class="muted">— done</span></li><li>Log in and type <b>/reload</b> once, so the Scanner reads your bags and mail</li><li>Open <a data-go="today">Today</a>: it tells you what to do next</li></ol>` }), { cmp: "dialog_setup_wizard" });
def("workflow", "Help", "Game and app workflow", "help", "workflow", (st, R) => ({ content: UI.head("Game and app workflow", "How information moves between the game and the app.") +
  `<div class="loop">${["Blizzard API → app: market snapshot (hourly)", "App: decides (Today, Flips, Sell queue, Shopping list)", "App → Data.lua: written when you save", "Game: type /reload → Price Broker and AF-Buy load it", "Game: post, buy, collect mail", "Scanner → SavedVariables → app: bags, mail, sales confirmed"].map((x, i) => `<div class="lstep"><span class="num">${i + 1}</span>${x}</div>`).join('<div class="arrow">→</div>')}</div>
  <div class="muted">The app can show "Written to Data.lua". It cannot yet know whether the game loaded it, so it says "loaded in game: unknown".</div>` }));
def("glossary", "Help", "Glossary", "help", "glossary", (st, R) => {
  const G = [["Gross", "Units × price, before the AH cut."], ["AH cut", pct(AF.CUT) + " of the sale price, kept by the auction house."], ["Net after cut", "Gross − AH cut. What reaches your mail."], ["Deposit", "Paid when you post; returned if it sells; lost if it expires."],
    ["Cost basis", "What you paid for the units of a position (sum of its lots)."], ["Realised profit", "Only from sales confirmed by mail: net after cut − FIFO cost − lost deposits."], ["Capital at work", "Cost of the units you still hold in open positions."],
    ["Capital pending", "Invested (cost + lost deposits) − recovered (confirmed net sales)."], ["Break-even", "Price per held unit at which the whole position ends at zero: still to recover ÷ (held × 0.95)."],
    ["Liquidation value (est.)", "Held units × the highest price with ≥ 50 % chance to sell them all in 24 h × 0.95. Not gold."], ["Paper value (est.)", "Inventory at 24 h prices after cut. Not gold; never green."],
    ["Chance to sell", "Computed per item from its recent sales and the listings ahead of you (Formulas)."], ["Expected (est.)", "chance × gain + (1 − chance) × worst case."], ["Held back", "A flip that fails a check; no gain is shown."], ["Excluded by you", "A flip you turned off, with your reason; still visible in Flips."],
    ["Checking live market…", "A resale target became invalid; no price is shown until the in-game scan answers."]];
  return { content: UI.head("Glossary", "One name per concept, the same in the app and the addons.") + table(["Term", "Meaning"], G.map(x => tr([`<b>${x[0]}</b>`, x[1]]))) };
});
def("formulas", "Help", "Formulas & methodology", "help", "formulas", (st, R) => {
  const mw = R.queue.find(q => q.itemId === 4338), er = R.positions.find(p => p.itemId === 2449), f = R.flips.find(x => x.state === "offered");
  return { content: UI.head("Formulas & methodology", "Every figure in the app, with a worked example from your data.") +
    `<div class="grid2">${card("Gross, cut and net", `<div class="formula">net = gross − round(gross × ${AF.CUT})</div>${mw && mw.gross ? `<div>Example: ${n(mw.remaining)} Mageweave Cloth × ${g(mw.priceUsed)} = gross ${g(mw.gross)}; cut ${g(mw.cut)}; <b>net ${g(mw.net)}</b>.</div>` : ""}`)}
    ${card("Break-even", `<div class="formula">break-even = (cost basis + deposits lost − confirmed net sales − unconfirmed net sales) ÷ (units held × (1 − cut))<br>with no sales yet: = cost/unit ÷ (1 − cut) + deposits lost/unit ÷ (1 − cut)</div>${er ? `<div>Example Earthroot: (${g(er.costBasis)} + ${g(er.depLost)} − ${g(er.recovered)} − ${g(er.netP)}) ÷ (${n(er.remaining)} × 0.95) = <b>${er.be.toFixed(2)}c</b> → ${g(Math.ceil(er.be))}</div>` : ""}`)}
    ${card("Chance to sell", `<div class="formula">tx = sales at ≥ price in 24 h · avg = units in those sales ÷ tx<br>k = ⌈(units listed below the price + your units) ÷ avg⌉ · λ = tx × hours ÷ 24<br>chance = P(Poisson(λ) ≥ k). No chance is shown with fewer than 3 sales or with data of unknown age.</div>${f && f.chance.chance !== null && f.chance.chance !== undefined ? `<div>Example ${esc(f.name)} at ${g(f.target)}: tx ${f.chance.tx}, avg ${f.chance.avg.toFixed(1)}, k ${f.chance.k}, λ ${f.chance.lam.toFixed(1)} → <b>${pct(f.chance.chance)}</b>.</div>` : ""}`)}
    ${card("Flip checks (preset " + esc(R.ctx.preset) + ")", `<div class="formula">Held back if any: data ≥ 6 h or unknown · &lt; 50 units or &lt; 3 sales at the target in 24 h · confidence C · price −15 % in 2 d · discount &lt; ${R.P.flip_z}× usual swing · return after cut &lt; ${pct(R.P.flip_min_roi)} · chance &lt; ${pct(R.P.budget_min_prob)}</div><div>Units = min(available, ${pct(R.P.flip_demand_share)} of a day's sales at the target, ${pct(Math.min(R.P.flip_item_share, R.P.flip_kelly))} of the budget ÷ price).</div>`)}
    ${card("Confidence", `<div class="formula">A: ≥ 14 days of history and ≥ 30 sales in 24 h · B: ≥ 7 days and ≥ 10 sales · C: otherwise</div>`)}
    ${card("Liquidation value", `<div class="formula">liquidation = held × p × (1 − cut), p = highest price with chance ≥ 50 % to sell all held in 24 h · result if sold now = liquidation − still to recover</div>`)}</div>` };
}, { cmp: "help_methodology" });
UI.SHORT_ROWS = [
  ["Today", "Ctrl+1", "Ctrl+1"], ["Sell", "Ctrl+2", "Ctrl+2"], ["Buy", "Ctrl+3", "Ctrl+3"], ["Craft", "— (was in Buy)", "Ctrl+4"], ["Results", "Ctrl+4", "Ctrl+5"], ["Market (was Explore)", "Ctrl+5", "Ctrl+6"],
  ["Data", "Ctrl+6", "Ctrl+7"], ["Settings", "Ctrl+7", "Ctrl+8"], ["Help", "Ctrl+8", "F1 (help for this page)"], ["Shortcuts list", "F1", "Help › Shortcuts · Ctrl+/"], ["Search items and pages", "Ctrl+F", "Ctrl+K (Ctrl+F still works)"],
  ["Refresh", "F5", "F5"], ["Download now", "Ctrl+D", "Ctrl+D"], ["Export table", "Ctrl+E", "Ctrl+E"], ["Back / Forward", "Alt+←", "Alt+← / Alt+→"], ["Light / dark", "Ctrl+L", "Ctrl+L"], ["Quit", "Ctrl+Q", "Ctrl+Q"]];
def("shortcuts", "Help", "Shortcuts (Classic / New)", "help", "shortcuts", (st, R) => {
  const s = st.scheme || "new";
  return { content: UI.head("Shortcuts", "Keyboard shortcuts. You can keep the classic ones while you get used to the new layout.") +
    `<div class="card"><div class="row"><b>Use:</b>${btn("Classic shortcuts", { act: "scheme", arg: "classic", p: s === "classic", g: s !== "classic" })}${btn("New shortcuts", { act: "scheme", arg: "new", p: s === "new", g: s !== "new" })}<span class="muted small">Active: <b>${s === "new" ? "New" : "Classic"}</b>. Try them in this prototype (Ctrl+1…8, F1, Ctrl+K).</span></div>
     <div class="muted small">During the transition, using a classic shortcut that changed shows a toast for two weeks: "Results is now Ctrl+5".</div></div>` +
    table(["Action", "Classic shortcuts", "New shortcuts", ""], UI.SHORT_ROWS.map(r => tr([r[0], `<kbd>${r[1]}</kbd>`, `<kbd>${r[2]}</kbd>`, r[1] !== r[2] ? '<span class="warn">changes</span>' : ""], { cls: (s === "new" ? 2 : 1) ? "" : "" }))) };
});
def("release", "Help", "Release notes", "help", "release", (st, R) => ({ content: UI.head("Release notes", "2.1 (prototype)") +
  `<ul><li>New layout: Today · Sell · Buy · Craft · Results · Market · Data · Settings · Help.</li><li>Positions: every investment with cost basis, break-even and liquidation value, reconciled.</li><li>Flips is the single opportunities inbox; exclusions keep their reason.</li><li>Sell queue entries are consumed only by posts made from them.</li><li>New shortcuts (classic ones available), F1 opens Help.</li></ul>` }));

/* ===================== LAB ===================== */
def("lab_gate", "Lab", "Lab gate (Developer tools off)", "settings", "advanced", (st, R) => ({ content: UI.head("Lab is hidden", "Validation Center, internal validation and profiling are tools for development.") +
  card("", `<p>Lab appears in the sidebar only when <b>Settings › Essentials › Developer tools</b> is on. Players see a simple <b>App accuracy</b> card in Results › Overview instead.</p><div class="row">${btn(st.dev ? "Developer tools are on — open Lab" : "Turn on Developer tools", { act: st.dev ? "noop" : "dev", go: st.dev ? "lab_accuracy" : undefined })}${btn("Results › Overview", { g: 1, go: "overview" })}</div>`) }));
function labGuard(st, html) { return st.dev ? html : banner("warn", "!", "Developer tools are off: Lab would not be visible. Shown here for review only.") + html; }
def("lab_accuracy", "Lab", "Lab › App accuracy (full)", "lab", "lab_accuracy", (st, R) => {
  const bins = [[0.3, 0.5], [0.5, 0.7], [0.7, 0.95]].map(([a, b]) => { const f = R.forecasts.filter(x => x.chance >= a && x.chance < b); return { a, b, k: f.length, said: f.reduce((s, x) => s + x.chance, 0) / (f.length || 1), hap: f.filter(x => x.sold).length }; });
  return { content: labGuard(st, UI.head("App accuracy", "Calibration of the chance to sell (48 past forecasts).") + table(["Forecast band", "#Forecasts", "#Said (avg)", "#Happened"], bins.map(b => tr([`${pct(b.a)}–${pct(b.b)}`, N(b.k), N(pct(b.said)), N(`${b.hap} (${pct(b.hap / (b.k || 1))})`)])))) };
}, { cmp: "results_accuracy" });
def("lab_validation", "Lab", "Lab › Validation Center", "lab", "lab_validation", (st, R) => ({ content: labGuard(st, UI.head("Validation Center", "Internal checks of the method (moved out of Data).") + table(["Check", "Result"], [tr(["Flip support (PR #148)", '<span class="pos">pass</span>']), tr(["FIFO cost (ECO-04)", '<span class="warn">known issue — Positions depend on it</span>']), tr(["Data freshness", R.ctx.dataAge === null ? '<span class="neg">fail</span>' : '<span class="pos">pass</span>'])])) }), { cmp: "data_validation" });
def("lab_profiling", "Lab", "Lab › Profiling", "lab", "lab_profiling", (st, R) => ({ content: labGuard(st, UI.head("Profiling", "Timing of the last refresh (fictitious).") + table(["Step", "#ms"], [["Load snapshot", 420], ["Flip checks", 180], ["Positions", 35], ["Today", 22]].map(r => tr([r[0], N(r[1])])))) }));

/* ===================== STATES & DIALOGS ===================== */
def("state_checking", "States & dialogs", "State: Checking live market (invalidated target)", "sell", "positions", (st, R) => {
  const p = R.open.find(x => x.invalid) || R.open[0];
  return UI.SCREENS.find(s => s.key === "positions").render(Object.assign({}, st, { sel: Object.assign({}, st.sel, { pos: p && p.id }) }), R);
}, { force: "invalidated", cmp: "results_myflips" });
def("state_syncerr", "States & dialogs", "State: Sync error", "data", "addonsync", (st, R) => UI.SCREENS.find(s => s.key === "addonsync").render(st, R), { force: "syncError", cmp: "data_synchealth" });
def("state_old", "States & dialogs", "State: Old data (Flips)", "buy", "flips", (st, R) => UI.SCREENS.find(s => s.key === "flips").render(Object.assign({}, st, { lens: "held" }), R), { force: "old", cmp: "buy_flips" });
def("state_empty", "States & dialogs", "State: Empty inventory (Today)", "today", "today", (st, R) => UI.SCREENS.find(s => s.key === "today").render(st, R), { force: "emptyInv", cmp: "today_today" });
def("palette", "States & dialogs", "Command palette (Ctrl+K)", "today", "today", (st, R) => {
  const r = UI.SCREENS.find(s => s.key === "today").render(st, R);
  r.modal = `<div class="palette"><input value="earth" aria-label="Search"><div class="sel">Earthroot — item sheet <span class="muted">· WAIT · 4,302 held</span></div><div>Earthroot — position <span class="muted">· Sell › Positions</span></div><div>Earthroot — Sell queue entry <span class="muted">· Manual</span></div><div class="muted small">Pages · Items · Actions — Enter opens · Esc closes</div></div>`;
  return r;
});
def("whatmoved", "States & dialogs", "First run: What moved", "today", "today", (st, R) => {
  const r = UI.SCREENS.find(s => s.key === "today").render(st, R);
  r.modal = UI.modal("What moved in 2.1", table(["Was", "Now"], [["Buy › Crafting, Crafting Shuffle", "Craft › Recipes, Shuffle (Ctrl+4)"], ["Buy › Watchlist", "Market › Watchlist"], ["Explore", "Market (Ctrl+6)"], ["Results › App accuracy", "Results › Overview (summary) · Lab (Developer tools)"], ["Data & health › Validation Center", "Lab (Developer tools)"], ["Buy list", "Buy › Shopping list"], ["In your bags", "Sell › Inventory"], ["—", "Sell › Positions (new)"], ["F1 = shortcuts", "F1 = Help · shortcuts in Help › Shortcuts"]].map(x => tr(x))) + `<p class="muted">Your column settings and last pages are kept.</p>`,
    btn("Keep classic shortcuts", { act: "scheme", arg: "classic" }) + btn("Got it", { p: 1, act: "closeModal" }), { wide: 1 });
  return r;
});
})(typeof window !== "undefined" ? window : globalThis);
