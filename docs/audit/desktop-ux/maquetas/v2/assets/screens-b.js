/* Screens: Craft, Results, Market (+ item sheet), Data. FICTITIOUS DATA. */
(function (root) {
"use strict";
const AF = root.AF, UI = root.AFUI;
const { esc, v, conf, btn, est, m, kpis, banner, table, tr, N, kv, sect, card, chanceTxt, dim, empty, g, n, pct, age, clock, day, when, def } = UI;

/* ===================== CRAFT ===================== */
def("recipes", "Craft", "Recipes", "craft", "recipes", (st, R) => {
  const rows = R.recipes.map((r, i) => tr([v(r.profit === null ? "WAIT" : r.profit > 0 && r.live.chance >= 0.5 ? "SELL" : "SKIP"), esc(r.name), r.mats.map(x => `${x.q}× ${esc(x.name)} @ ${g(x.price)}${x.src === "vendor" ? " (vendor)" : ""}`).join("<br>"), N(g(r.cost)),
    N(r.live ? dim(R, g(r.live.price)) : "—"), N(r.live ? dim(R, pct(r.live.chance)) : "—"), N(r.sellNet === null ? "—" : dim(R, g(r.sellNet))), N(r.profit === null ? "—" : dim(R, m(r.profit, { sign: 1, color: 1 }))), N(n(r.sold24)),
    r.oldMat ? `<span class="warn">[!] ${esc(r.oldMat)}</span>` : '<span class="pos">All priced</span>', r.profit > 0 ? btn("Add to Craft list", { act: "toast", arg: "Added to Craft list." }) : ""], { sel: i === 0 }));
  return { content: UI.head("Recipes", "What your characters can craft for profit. Chance = selling a batch of 10 within 24 h.", '<span class="chip">Brakka · Alchemy 225</span>') + UI.dataBanner(R) +
    table(["Decision", "Recipe", "Materials (price used)", "#Cost / craft", "#Sells in 24 h at", "#Chance (batch 10)", "#Net after cut", "#Profit / craft", "#Sold 24 h", "Prices", ""], rows) +
    `<div class="muted small">Profit / craft = sale price × ${1 - AF.CUT} − materials. No fixed probability is used: each chance is computed from that item's sales and listings.</div>` };
}, { cmp: "buy_crafting" });
def("shuffle", "Craft", "Shuffle", "craft", "shuffle", (st, R) => ({ content: UI.head("Shuffle", "Turn one item into another and sell it (smelting, milling…).") +
  table(["Chain", "#Buy at (cheapest)", "#Sells in 24 h at", "#Chance (20)", "#Net per unit after cut", "#Profit per unit"], R.shuffles.map(s => tr([`${esc(s.fromName)} → ${s.label} → ${esc(s.toName)}`, N(g(s.buy)), N(s.live ? dim(R, g(s.live.price)) : "—"), N(s.live ? pct(s.live.chance) : "—"), N(s.live ? g(AF.net(s.live.price)) : "—"), N(m(s.per, { sign: 1, color: 1 }))]))) }), { cmp: "buy_shuffle" });
def("craftlist", "Craft", "Craft list", "craft", "craftlist", (st, R) => {
  const c = R.craftList[0];
  return { content: UI.head("Craft list", "What you plan to craft and what it needs. Missing materials go to Shopping list › For crafting.") +
    card(`${esc(c.name)} × ${c.crafts}`, table(["Material", "#Needed", "#You have", "#To buy", "Where it goes"], c.needs.map(x => tr([esc(x.name), N(n(x.need)), N(n(x.have)), N(n(x.buy)), x.vendor ? "Buy from a vendor" : "Shopping list › For crafting (own counter)"])))
      + `<div class="muted small" style="margin-top:6px">Expected profit ${dim(R, m(c.recipe.profit === null ? null : c.recipe.profit * c.crafts, { sign: 1, color: 1 }))} ${est} = ${c.crafts} × ${g(c.recipe.profit)} per craft at today's prices.</div>`) };
});

/* ===================== RESULTS ===================== */
def("overview", "Results", "Results · Overview (with App accuracy)", "results", "overview", (st, R) => {
  const a = R.acc;
  return { content: UI.head("Overview", "Last 30 days · all characters · only auction trading") +
    `<div class="grid4">${card("Realised profit, 30 d", `<div class="big ${R.realised30 >= 0 ? "pos" : "neg"}">${g(R.realised30, { sign: 1 })}</div><div class="muted small">confirmed sales after cut − FIFO cost − lost deposits</div>`)}
     ${card("Cash flow, 30 d", `<div class="big">${g(R.cash30, { sign: 1 })}</div><div class="muted small">trading gold in − out (buying makes it negative)</div>`)}
     ${card("Capital at work", `<div class="big">${g(R.capitalAtWork)}</div><div class="muted small">${R.open.length} open positions, at cost</div>`)}
     ${card("If liquidated now " + est, `<div class="big muted">${dim(R, g(R.liqTotal))}</div><div class="muted small">not gold · vs ${g(R.liqCostCovered)} at cost</div>`)}</div>
    <div class="grid2">${card("Closed trades (30 d)", table(["Item", "#Units", "#Result", "Days"], R.closed.map(p => tr([esc(p.name), N(n(p.bought)), N(m(p.realised, { sign: 1, color: 1 })), ((p.lastSale - p.firstAt) / AF.D).toFixed(1)])).concat([tr(['<span class="muted">Mithril Ore (paper trade)</span>', N("—"), N('<span class="muted">not real, not counted</span>'), ""])])))}
    ${card("App accuracy", `<div class="kv"><div>Forecasts checked</div><div>${a.count}</div><div>They said, on average</div><div>${pct(a.said)} chance to sell in time</div><div>What happened</div><div>${a.happened} of ${a.count} sold in time (${pct(a.happened / a.count)})</div></div>
      <div class="muted small" style="margin-top:6px">${a.happened / a.count < a.said ? "Forecasts were a little optimistic." : "Forecasts were about right."} The full calibration is in Lab (Developer tools).</div>`)}</div>
    <div class="grid2">${(() => { const since = R.NOW - 30 * AF.D, kinds = {}; R.ledger.filter(e => e.trading && e.at >= since).forEach(e => kinds[e.kind] = (kinds[e.kind] || 0) + e.amount);
      return card("Where the trading gold went (30 d)", table(["Movement", "#Amount"], Object.keys(kinds).map(k => tr([k, N(m(kinds[k], { sign: 1, color: 1 }))])).concat([tr(["<b>= Cash flow, 30 d</b>", N(`<b>${g(R.cash30, { sign: 1 })}</b>`)], { cls: "tot" })])) +
        `<div class="muted small">Cash flow is negative while gold sits in positions (capital at work ${g(R.capitalAtWork)}).</div>`); })()}
     ${card("Realised profit by item (30 d)", table(["Item", "#Realised"], Object.entries(R.realEvents.filter(e => e.at >= R.NOW - 30 * AF.D).reduce((o, e) => { const k = R.items[e.itemId].name; o[k] = (o[k] || 0) + e.amount; return o; }, {})).map(([k, v2]) => tr([esc(k), N(m(v2, { sign: 1, color: 1 }))])).concat([tr(["<b>Total</b>", N(`<b>${g(R.realised30, { sign: 1 })}</b>`)], { cls: "tot" })])))}</div>` };
}, { cmp: "results_profit" });
def("trades", "Results", "Trades", "results", "trades", (st, R) => ({ content: UI.head("Trades", "Every position, closed or open. Realised = confirmed sales only.") +
  table(["Item", "Status", "#Bought", "#Sold (confirmed)", "#Cost basis", "#Net sales after cut", "#Deposits lost", "#Realised"], R.positions.map(p => tr([esc(p.name), p.open ? "open" : "closed", N(n(p.bought)), N(n(p.soldC)), N(g(p.costBasis)), N(g(p.netC)), N(g(p.depLost)), N(m(p.realised, { sign: 1, color: 1 }))])), { scroll: 1 }) }), { cmp: "results_myflips" });
def("profit", "Results", "Profit by item", "results", "profit", (st, R) => {
  const by = {}; R.realEvents.filter(e => e.at >= R.NOW - 30 * AF.D).forEach(e => { const k = R.items[e.itemId].name; by[k] = by[k] || { sale: 0, dep: 0, units: 0 }; if (e.kind === "sale") { by[k].sale += e.amount; by[k].units += e.units; } else by[k].dep += e.amount; });
  const rows = Object.keys(by).map(k => tr([esc(k), N(n(by[k].units)), N(m(by[k].sale, { sign: 1, color: 1 })), N(m(by[k].dep, { color: 1 })), N(m(by[k].sale + by[k].dep, { sign: 1, color: 1 }))]));
  return { content: UI.head("Profit", "Only auction trading. Gold from quests or vendors is in the Gold ledger.") + table(["Item", "#Units sold", "#Profit on sales", "#Deposits lost", "#Realised"], rows) +
    `<div class="row"><span class="grow"></span><b>Total realised, 30 d: ${m(R.realised30, { sign: 1, color: 1 })}</b></div>` };
}, { cmp: "results_profit" });
def("ledger", "Results", "Gold ledger", "results", "ledger", (st, R) => {
  const rows = R.ledger.slice().reverse().slice(0, 80).map(e => tr([when(e.at), esc(e.kind), esc(e.item), N(m(e.amount, { sign: 1, color: 1 })), N(g(e.balance)), e.trading ? "trading" : '<span class="muted">other</span>']));
  return { content: UI.head("Gold ledger", "All gold in and out. Balance = start + every line.") + kpis([{ l: "Balance 30 d ago", v: g(R.goldStart) }, { l: "Gold now", v: g(R.goldNow) }, { l: "Cash flow 7 d (trading)", v: g(R.cash7, { sign: 1 }) }, { l: "Cash flow 30 d (trading)", v: g(R.cash30, { sign: 1 }) }]) +
    table(["When", "What", "Item", "#Amount", "#Balance", "Kind"], rows, { scroll: 1 }) };
}, { cmp: "results_gold" });

/* ===================== MARKET ===================== */
def("items", "Market", "Market › Items", "market", "items", (st, R) => ({ content: UI.head("Items", "Every item on your auction house.", '<span class="chip">All ▾</span><span class="chip">Sold > 100 / day</span>') + UI.dataBanner(R) +
  table(["Item", "Type", "Conf.", "#Cheapest now", "#Fair (30 d)", "#Median sale 24 h", "#Sold 24 h", "Trend 2 d", "Data age", ""], R.marketRows.map(r => tr([esc(r.name), r.cat, conf(r.grade), N(dim(R, g(r.cheapest))), N(g(r.fair)), N(dim(R, g(r.median))), N(n(r.sold24)), `<span class="${r.trend < -0.1 ? "neg" : r.trend > 0.02 ? "pos" : "muted"}">${r.trend < 0 ? "▼" : r.trend > 0 ? "▲" : "—"} ${pct(r.trend)}</span>`, R.ctx.dataAge === null ? '<span class="neg">unknown</span>' : age(R.ctx.dataAge), btn("Open", { g: 1, go: "item", arg: r.id })])), { scroll: 1 }) }), { cmp: "explore_market" });
def("watchlist", "Market", "Watchlist", "market", "watchlist", (st, R) => ({ content: UI.head("Watchlist", "Items you watch. Triggered alerts appear in Today.") +
  table(["Item", "#Cheapest now", "#Fair (30 d)", "Trend 2 d", "Alert", "Status"], R.watch.map(w => tr([esc(w.name), N(dim(R, g(w.cheapest))), N(g(w.fair)), pct(w.trend), `${w.rule} ${g(w.price)}`, w.hit ? `<span class="pos">✓ triggered</span>` : '<span class="muted">waiting</span>']))) }), { cmp: "buy_watchlist" });

def("item", "Market", "Item sheet (Earthroot, WAIT)", "market", "items", (st, R) => {
  const id = +(st.item || 2449), it = R.items[id], M = R.M;
  const held = R.inventory.filter(h => h.itemId === id), units = held.reduce((s, h) => s + h.here, 0);
  const pos = R.open.find(p => p.itemId === id) || null;
  const h0 = held.find(h => h.here) || held[0];
  const dec = h0 ? h0.decision : "—", why = h0 ? h0.why : "You hold none.";
  const q = R.queue.find(x => x.itemId === id);
  let line;
  if (dec === "SELL") line = banner("ok", "SELL", `<b>Sell: ${why}.</b> ${n(units)} held.`, q ? btn("Open in Sell queue", { go: "queue" }) : btn("Add to Sell queue (live price)", { p: 1, act: "toast", arg: "Added to Sell queue (Live).", sell: 1 }));
  else if (dec === "WAIT") line = banner("warn", "WAIT", `<b>Wait: ${why}.</b> Keeping costs nothing.`, (pos ? btn("Open position", { go: "positions", arg: pos.id }) : "") + btn("Alert me when it recovers", { act: "toast", arg: "Alert added to Watchlist." }));
  else if (dec === "CHECKING") line = banner("info", "…", `<b>Checking live market…</b> The resale target is no longer valid. No provisional price is shown until the in-game scan answers.`, "");
  else line = banner("info", "i", `${esc(why)}`);
  const pu = units || held.reduce((s, h) => s + h.units, 0);
  const hz = [2, 8, 24, 48].map(hh => { const r = pu && !(pos && pos.invalid) ? M.sellAt(id, pu, hh, 0.5) : null;
    return tr([hh + " h", N(r ? dim(R, g(r.price)) : "—"), N(r ? dim(R, pct(r.chance)) : '<span class="muted">not enough sales</span>'), N(r ? dim(R, g(AF.net(r.price))) : "—"),
      !r ? '<span class="muted">—</span>' : pos && pos.be !== null ? (r.price >= pos.be ? `<span class="pos">≥ break-even ${g(Math.ceil(pos.be))}</span>` : `<span class="neg">below break-even ${g(Math.ceil(pos.be))}</span>`) : '<span class="muted">no cost basis</span>']); });
  // illustrative 14-day history derived from fair value → today's median (fictitious)
  const med = M.median24(id) || it.fair, pts = [];
  for (let i = 0; i <= 14; i++) { const k = i / 14, p = it.fair + (med - it.fair) * Math.pow(k, 2.2) + Math.sin(i * 1.7) * it.sd * 0.25; pts.push(p); }
  const tgt = pos ? pos.target : null, be = pos && pos.be !== null ? pos.be : null;
  const hi = Math.max(...pts, tgt || 0, be || 0) * 1.08, lo = Math.min(...pts, be || Infinity) * 0.85, Y = p => 140 - (p - lo) / (hi - lo) * 130;
  const svg = `<svg viewBox="0 0 1000 150" preserveAspectRatio="none" class="chart"><polyline fill="none" stroke="var(--chart-1)" stroke-width="2" points="${pts.map((p, i) => `${i * 1000 / 14},${Y(p).toFixed(1)}`).join(" ")}"/>
   ${tgt ? `<line x1="0" x2="1000" y1="${Y(tgt)}" y2="${Y(tgt)}" stroke="var(--accent)" stroke-dasharray="6 4"/><text x="8" y="${Y(tgt) - 4}" fill="var(--text-muted)" font-size="12">resale target ${g(tgt)}</text>` : ""}
   ${be ? `<line x1="0" x2="1000" y1="${Y(be)}" y2="${Y(be)}" stroke="var(--negative)" stroke-dasharray="2 3"/><text x="8" y="${Y(be) + 14}" fill="var(--text-muted)" font-size="12">your break-even ${g(Math.ceil(be))}</text>` : ""}</svg>`;
  const pick = [[2449, "Earthroot"], [3358, "Khadgar's Whisker"], [8836, "Arthas' Tears"]].map(([k, l]) => `<span class="${k === id ? "on" : ""}" data-act="item" data-arg="${k}">${l}</span>`).join("");
  return { content: UI.head(esc(it.name), conf(M.grade(id)) + ` <span class="chip">${it.cat}</span>`, `<div class="lens">${pick}</div>`) + UI.dataBanner(R) + line +
    kpis([{ l: "Cheapest now", v: dim(R, g(M.cheapest(id))) }, { l: "Fair (30 d)", v: g(it.fair) }, { l: "Median sale 24 h", v: dim(R, g(M.median24(id))) }, { l: "Sold 24 h", v: n(M.sold24(id)) + " u." }, { l: "You hold", v: n(held.reduce((s, h) => s + h.units, 0)) + (pos ? ` @ ${g(Math.round(pos.avgCost))}` : "") }, { l: "Break-even", v: pos && pos.be !== null ? g(Math.ceil(pos.be)) : "—" }]) +
    `<div class="tabs"><span class="on">Sell</span><span>Chart</span><span>Order book</span><span>Analysis</span><span>Compare</span></div>
    <div class="grid2"><div>${table(["Sell all within", "#Price", "#Chance", "#Net / unit after cut", "vs break-even"], hz)}<div class="muted small">Price = highest price with ≥ 50 % chance to sell all ${n(pu)} units in that time${pos && pos.invalid ? " (not shown while checking the live market)" : ""}. Computed per item; never a fixed percentage.</div>
    ${dec === "WAIT" ? `<div class="exception" style="margin-top:8px"><div class="sect">Manual exception</div><div class="muted small">Against the advice; logged in the Journal.</div>${btn("Queue anyway at live price…", { g: 1, act: "toast", arg: "Logged: queued against WAIT.", sell: 1 })}</div>` : ""}</div>
    <div>${svg}<div class="muted small">Illustrative 14-day history (fictitious).</div></div></div>
    <div class="grid2"><div>${sect("Sales in the last 24 h (the chance model's input)")}${table(["#Price", "#Units", "#Sales"], it.sales.slice().reverse().map(([p, u, x]) => tr([N(dim(R, g(p))), N(n(u)), N(x)])), { empty: "No sales." })}</div>
    <div>${sect("Listed by others now")}${table(["#Price", "#Units", "#Units at or below"], it.book.map(([p, u], i) => tr([N(dim(R, g(p))), N(n(u)), N(n(it.book.slice(0, i + 1).reduce((s, b) => s + b[1], 0)))])), { empty: "Nothing listed." })}</div></div>` };
}, { cmp: "item_earthroot_0_sell", note: "Decision line rules every tab. WAIT shows no primary sell/queue action." });

/* ===================== DATA ===================== */
def("status", "Data", "Data › Status", "data", "status", (st, R) => {
  const c = R.ctx;
  return { content: UI.head("Status", "Is the app's picture of the market and of the game current?") + UI.syncBanner(R) + UI.dataBanner(R) +
    `<div class="grid3">${card("Blizzard → app", kv([["Last download", c.dataAge === null ? "unknown time" : clock(R.snapshotAt)], ["Age", c.dataAge === null ? '<span class="neg">age unknown</span>' : age(c.dataAge)], ["Market", "PvE Horde · EU"], ["Next automatic", "every 60 min"]]))}
    ${card("Game → app", kv([["In-game scan read", clock(c.scanInGame)], ["Bags, bank, mail", "Brakka, Mossvein"], ["Sales confirmed by mail", n(R.posts.reduce((s, p) => s + p.soldC, 0)) + " units"], ["Awaiting confirmation", n(R.posts.reduce((s, p) => s + p.soldP, 0)) + " units"]]))}
    ${card("App → game", kv([["Saved in the app", c.saved ? clock(c.saved) : clock(c.written)], ["Data.lua", c.sync === "error" ? '<span class="neg">not written</span>' : `written ${clock(c.written)}`], ["Loaded in game", c.sync === "pending" ? '<span class="info">needs /reload</span>' : "unknown (not reported by the addon yet)"]]))}</div>` };
}, { cmp: "data_synchealth" });
def("downloads", "Data", "Downloads", "data", "downloads", (st, R) => ({ content: UI.head("Downloads", "Market snapshots downloaded from the Blizzard API.") +
  table(["Market", "Yours", "Last download", "#Records", "Status"], R.markets.map(mk => tr([mk.name + " · " + mk.region, mk.mine ? "✓" : '<span class="muted">no</span>', mk.mine ? (R.ctx.dataAge === null ? "unknown" : when(R.snapshotAt)) : day(mk.to), N(n(mk.records)), mk.mine ? "downloading hourly" : '<span class="muted">not downloaded (your preference)</span>']))) +
  `<div class="muted small">Preference: <b>Download only my markets</b>. Changing it never deletes stored history — deleting is only in Data › Maintenance.</div>` }), { cmp: "data_downloads" });
def("ingame", "Data", "In-game scans", "data", "ingame", (st, R) => ({ content: UI.head("In-game scans", "What the Scanner addon read in the game.") +
  table(["Read", "Character", "What", "#Rows"], [tr([when(R.ctx.scanInGame), "Brakka", "AH full scan + bags + mail", N("18,204")]), tr(["20-12 09:15", "Brakka", "Mail (sales confirmed)", N("6")]), tr(["19-12 22:10", "Mossvein", "Bags + bank", N("212")])]) }), { cmp: "data_ingame" });
def("addonsync", "Data", "Addon sync", "data", "addonsync", (st, R) => {
  const c = R.ctx;
  const changes = [["Sell queue", "Mageweave Cloth 200 · Live"], ["Shopping list", "Vision Dust 60 (accepted flip)"], ["Shopping list", "Wild Steelbloom 100 (added anyway)"]];
  return { content: UI.head("Addon sync", "App → Data.lua → /reload → game. Said only with the evidence we have.") + UI.syncBanner(R) +
    `<div class="steps big"><span class="done">Saved in app${c.saved ? " " + clock(c.saved) : ""}</span><span class="${c.sync === "error" ? "bad" : "done"}">${c.sync === "error" ? "Data.lua NOT written" : "Written to Data.lua " + clock(c.written)}</span><span class="${c.sync === "pending" ? "now" : ""}">${c.sync === "pending" ? "Type /reload" : "/reload"}</span><span>Loaded in game: unknown</span></div>` +
    (c.sync !== "ok" ? sect("Changes not yet in the game") + table(["Where", "Change"], changes.map(x => tr(x))) + (c.sync === "error" ? `<div class="grid2">${card("In the app", "3 changes saved 14:06")}${card("In Data.lua (what the game has)", "Previous file, written 13:20")}</div>` : "") : `<div class="muted">No changes waiting.</div>`) };
}, { cmp: "data_synchealth" });
def("log", "Data", "Log", "data", "log", (st, R) => ({ content: UI.head("Log", "What the app did, newest first.") + `<pre class="log">${[`${clock(R.NOW)} Today refreshed`, `${clock(R.ctx.written)} Data.lua ${R.ctx.sync === "error" ? "write FAILED: file locked" : "written (3 sections)"}`, `${clock(R.ctx.scanInGame)} In-game scan imported (18,204 rows)`, R.ctx.dataAge === null ? "14:02 Download: snapshot has no timestamp" : `${clock(R.snapshotAt)} Download PvE Horde EU ok`].map(esc).join("\n")}</pre>` }), { cmp: "data_log" });

UI.maintModal = function (R) {
  const del = R.markets.filter(x => !x.mine), keep = R.markets.filter(x => x.mine);
  const sum = (a, k) => a.reduce((s, x) => s + x[k], 0);
  return UI.modal("Delete history of other markets — preview", `
   <p>This deletes stored price history for markets where you have <b>no characters</b>. Your own markets are not touched.</p>
   ${table(["Market", "Action", "Period", "#Records", "#Database space", "#Original files"], del.map(x => tr([x.name + " · " + x.region, '<span class="neg">Delete</span>', `${day(x.from)}-${new Date(x.from).getUTCFullYear()} → ${day(x.to)}-${new Date(x.to).getUTCFullYear()}`, N(n(x.records)), N(n(x.mb) + " MB"), N(`${n(x.files)} files · ${n(x.filesMb)} MB`)]))
     .concat(keep.map(x => tr([x.name + " · " + x.region, '<span class="pos">Keep</span>', `${day(x.from)}-${new Date(x.from).getUTCFullYear()} → today`, N(n(x.records)), N(n(x.mb) + " MB"), N(`${n(x.files)} files`)]))))}
   ${kv([["Will be deleted", `<b>${n(sum(del, "records"))} records</b> · frees ${n(sum(del, "mb"))} MB · original download files: ${n(sum(del, "files"))} (${n(sum(del, "filesMb"))} MB), moved with the backup`],
     ["Kept", `${n(sum(keep, "records"))} records of your markets · your trades, positions, ledger and settings`],
     ["Backup first", "Documents\\AuctionForever\\Backups\\2026-12-20_other-markets.zip (only the deleted markets + their original files)"],
     ["Recoverable?", "Yes, by restoring that backup (Maintenance › Restore). Without the backup it cannot be recovered: Blizzard does not serve old snapshots."],
     ["Download preference", "Not changed. The preference only decides what is downloaded; it never deletes."]])}
   <label class="confirm"><input type="checkbox" id="mconf"> I understand that ${del.length} markets' history (${n(sum(del, "records"))} records) will be deleted after the backup.</label>`,
   btn("Cancel", { act: "closeModal" }) + btn(`Back up and delete ${del.length} markets`, { d: 1, act: "toast", arg: "Prototype: nothing is deleted.", disabled: 1, title: "Tick the confirmation first" }).replace("<button", '<button id="mdel"'), { wide: 1 });
};
def("maintenance", "Data", "Maintenance", "data", "maintenance", (st, R) => ({ content: UI.head("Maintenance", "Database size, backups and cleaning.") +
  table(["Market", "Yours", "Period", "#Records", "#Space"], R.markets.map(x => tr([x.name + " · " + x.region, x.mine ? "✓" : '<span class="muted">no characters</span>', `${day(x.from)} → ${x.to ? day(x.to) : "today"}`, N(n(x.records)), N(n(x.mb) + " MB")]))) +
  `<div class="grid2">${card("Delete history of other markets", `<div class="muted">Markets where you have no characters: ${R.markets.filter(x => !x.mine).map(x => x.name).join(", ")}. A full preview is shown before anything happens.</div><div style="margin-top:6px">${btn("Delete history of other markets…", { d: 1, act: "modal", arg: "maint" })}</div>`)}
   ${card("Backups", `<div class="muted">Last automatic backup 20-12 03:00 · 3 kept.</div><div style="margin-top:6px">${btn("Back up now", { act: "noop" })}${btn("Restore…", { g: 1, act: "noop" })}</div>`)}</div>` }), { cmp: "data_database" });
def("maintenance_preview", "Data", "Maintenance · Delete other markets (preview)", "data", "maintenance", (st, R) => {
  const r = UI.SCREENS.find(s => s.key === "maintenance").render(st, R); r.modal = UI.maintModal(R); return r; }, { cmp: "data_database" });
})(typeof window !== "undefined" ? window : globalThis);
