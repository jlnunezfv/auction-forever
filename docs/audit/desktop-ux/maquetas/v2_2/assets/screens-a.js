/* Screens: Today, Sell, Buy. Every figure comes from R = AF.build(scenario). FICTITIOUS DATA. */
(function (root) {
"use strict";
const AF = root.AF, UI = root.AFUI;
const { esc, v, conf, btn, est, m, kpis, banner, table, tr, N, kv, sect, card, chanceTxt, dim, empty, g, n, pct, age, clock, day, when } = UI;
UI.SCREENS = UI.SCREENS || [];
const def = (key, group, label, dest, sub, render, o) => UI.SCREENS.push(Object.assign({ key, group, label, dest, sub, render }, o || {}));
UI.def = def;
const CUTP = pct(AF.CUT);

/* ---------- shared fragments ---------- */
UI.grossNet = (gross, netv, o) => `gross ${g(gross)} · AH cut ${CUTP} −${g(gross - netv)} · <b>net after cut ${g(netv)}</b>`;
// back bar of the detail panel: visible only in small windows, where the panel replaces the list (P-13)
UI.pback = (label) => `<div class="pback">${btn("◀ Back to " + label + " <kbd>Esc</kbd>", { act: "detailClose" })}<span class="muted small">Filters, selection and scroll of the list are kept.</span></div>`;
UI.beTxt = (b, o) => !b ? "—" : b.status === "ok" ? g(b.price) : b.status === "recovered" ? `<span class="pos">${o && o.short ? "recovered" : "cost already recovered (+" + g(b.surplus) + ")"}</span>` : b.status === "n/a" ? '<span class="muted">not applicable</span>' : '<span class="warn">cost unknown</span>';
UI.tcTxt = (p, o) => { const t = p.tc; const cls = { FULL: "pos", PART: "warn", CHECK: "chk", OLD: "neg", NOEV: "muted", CLOSED: "muted" }[t.state] || "neg";
  return `<span class="why ${cls}">${t.state === "FULL" ? "✓ " : t.state === "PART" ? "◐ " : t.state === "CHECK" || t.state === "NOEV" || t.state === "CLOSED" ? "" : "✕ "}${esc(t.label)}</span>${o && o.short ? "" : t.state === "PART" ? ` <span class="muted small">(${n(t.supported)} of ${n(t.units)})</span>` : ""}`; };
UI.qtyBlock = (p) => { const q = p.qty;
  return `<div class="qty">${[["Acquired", q.acquired], ["Confirmed sold", q.soldC], ["Pending sale (awaiting mail)", q.soldP], ["Bags", q.bags], ["Bank", q.bank], ["Mail", q.mail], ["Posted (listed)", q.posted], ["Available to post", q.available], ["Total remaining", q.remaining]]
    .map(([k, v2], i) => `<div class="${i === 8 ? "b" : ""}"><span>${k}</span><b>${n(v2)}</b></div>`).join("")}</div>
   <div class="muted small">Acquired ${n(q.acquired)} = confirmed sold ${n(q.soldC)} + pending sale ${n(q.soldP)} + remaining ${n(q.remaining)} · remaining = bags + bank + mail + posted. Each unit is counted once.</div>`; };
UI.posPanel = function (R, p) {
  if (!p) return `<div class="panel">${empty("No position selected", "Pick a row.")}</div>`;
  const lots = p.lots.map(l => `<tr><td>${when(l.at)}</td><td>${esc(l.source)}</td><td class="n">${n(l.units)}</td><td class="n">${g(l.unitCost)}</td><td class="n">${l.unitCost === null ? "—" : g(l.units * l.unitCost)}</td></tr>`).join("");
  const sales = p.posts.filter(x => x.soldC || x.soldP).map(x => `<tr><td>${when(x.at)} · ${x.hours} h</td><td class="n">${n(x.soldC)}${x.soldP ? ` <span class="muted">+${n(x.soldP)} pending</span>` : ""}</td><td class="n">${g(x.price)}</td><td class="n">${g(x.netC)}</td></tr>`).join("");
  const posts = p.posts.map(x => `${x.id}: ${n(x.units)} @ ${g(x.price)} ${x.hours} h · ${x.status === "expired" ? `<span class="neg">expired, deposit lost ${g(x.depLost)}</span>` : x.status === "active" ? `listed, ${n(x.unsold)} unsold, ${age(x.left)} left · deposit ${g(x.depHeld)} recoverable` : "sold"}`).join("<br>");
  const checking = p.invalid;
  // exit value: current (fresh/aging), historical (stale) or none
  let exitHtml;
  if (checking) exitHtml = `<span class="chk">Checking live market…</span> <span class="muted">no provisional price is shown</span>`;
  else if (!p.remaining) exitHtml = '<span class="muted">nothing left</span>';
  else if (p.exit !== null) exitHtml = dim(R, `<div class="recon">
     <div>Units considered</div><div class="n">${n(p.remaining)} <span class="muted small">(total remaining)</span></div>
     <div>Price · horizon</div><div class="n">${g(p.exitPrice)} · 24 h</div>
     <div>Chance to sell ALL ${n(p.remaining)} in 24 h ${est}</div><div class="n">${pct(p.exitQ.chance)}</div>
     <div class="muted small">P(some units sell) — secondary</div><div class="n small muted">${pct(p.exitQ.chanceSome)}</div>
     <div>Lot size (avg units per sale) · market · data</div><div class="n small">${p.exitQ.avg.toFixed(1)} · ${esc(p.exitQ.market)} · conf. ${p.exitQ.grade}${R.tier === "aging" ? " · " + age(R.ctx.dataAge) + " old" : ""}</div>
     <div class="b">Estimated exit value — 24 h ${est}</div><div class="n b">${n(p.remaining)} × ${g(p.exitPrice)} × ${1 - AF.CUT} = ${g(p.exit)}</div></div>
     <div class="muted small">Exit price = highest price with ≥ ${pct(R.HYP.exitMinChance)} chance to sell all units in 24 h. The 50 % threshold is a <b>design hypothesis</b> of this prototype; this is an estimate over 24 h, not a price you get right now.</div>
     ${p.scen.length ? table(["Exit scenario (display only)", "#Horizon", "#Price", "#Chance (all)", "#Estimated exit value"], p.scen.map(x => tr([x.label, N(x.hours + " h"), N(x.r ? g(x.r.price) : "—"), N(x.r ? pct(x.r.chance) : '<span class="muted">Not enough data</span>'), N(x.exit === null ? "—" : g(x.exit))]))) : ""}`);
  else if (p.hist) exitHtml = `<div class="recon"><div>Estimated exit value — 24 h</div><div class="n">${hist(R, g(p.hist.exit))}</div><div>Exit price then</div><div class="n">${hist(R, g(p.hist.price))}</div><div>Estimated total result then</div><div class="n">${hist(R, g(p.hist.estTotal, { sign: 1 }))}</div></div><div class="small neg">Market data is ${age(R.ctx.dataAge)} old: these are the last historical calculation, not a current price, and no action is suggested from them.</div>`;
  else exitHtml = `<span class="muted">Not enough data${R.tier === "unknown" ? " · market data age unknown" : " to price " + n(p.remaining) + " units"}</span>`;
  const bC = p.beC, bE = p.beE;
  const tc = p.tc;
  return `<div class="panel">${UI.pback("Positions")}<div class="lv">L2 · Position detail</div><h2>${esc(p.name)} <span class="muted small">${p.id}</span></h2>
  <div class="steps">${["Bought", "Posted", "Partly sold", "Sold"].map(s => `<span class="${s === p.stage ? "now" : ["Bought", "Posted", "Partly sold", "Sold"].indexOf(s) < ["Bought", "Posted", "Partly sold", "Sold"].indexOf(p.stage) ? "done" : ""}">${s}</span>`).join("")}${p.expired ? `<span class="bad">Expired ×${p.expired}</span>` : ""}</div>
  ${sect("Quantities (full exposure)")}${UI.qtyBlock(p)}
  <div class="row">${btn("Item sheet: " + n(p.qty.available) + " available to post", { go: "item", arg: p.itemId, title: "The item sheet computes for the units available to post" })}${btn("My auctions: " + n(p.qty.posted) + " posted", { go: "auctions", g: 1 })}</div>
  ${sect("Lots (acquisition cost = sum of lots)")}${table(["Bought", "From", "#Units", "#Unit cost", "#Total"], [lots + `<tr class="tot"><td colspan="2">Acquisition cost</td><td class="n">${n(p.bought)}</td><td class="n">${p.avgCost === null ? "—" : g(Math.round(p.avgCost)) + " avg"}</td><td class="n">${g(p.costBasis)}</td></tr>`])}
  ${sales ? sect("Sales") + table(["Post", "#Sold (confirmed)", "#Price", "#Net sales"], [sales]) : ""}
  <div class="small muted">${posts || "Not posted yet."}</div>
  ${sect("Break-even (confirmed facts only)")}
  <div class="recon">
   <div>Acquisition cost</div><div class="n">${g(p.costBasis)}</div>
   <div>+ Lost deposits (expired listings, confirmed)</div><div class="n">${g(p.depLost)}</div>
   <div>− Net sales (confirmed by mail)</div><div class="n">${g(p.netC)}</div>
   <div class="b">= Still to recover (confirmed)</div><div class="n b">${bC.toRecover === null ? "—" : g(bC.toRecover)}</div>
   <div>÷ (total remaining ${n(p.remaining)} × ${1 - AF.CUT})</div><div class="n"></div>
   <div class="b">Break-even per unit (rounded up)</div><div class="n b">${UI.beTxt(bC)}</div>
   <div class="muted small" style="grid-column:1/3">${bC.status === "ok" ? `${g(bC.toRecover)} ÷ (${n(p.remaining)} × ${1 - AF.CUT}) = ${bC.raw.toFixed(2)}c → <b>${g(bC.price)}</b>; checked: ${n(p.remaining)} × ${g(bC.price)} − 5 % cut ≥ ${g(bC.toRecover)}.` : bC.status === "recovered" ? "Confirmed net sales already cover the acquisition cost and lost deposits: no break-even price is needed (never a negative price)." : bC.status === "n/a" ? "No remaining units: break-even does not apply." : "The acquisition cost is unknown: no break-even is computed."}
   Deposits on active listings (${g(p.depHeld)}) are recoverable, not losses, and are not included.</div>
  </div>
  ${p.netP ? `<div class="recon"><div>Pending sales (awaiting mail, not realised) ${est}</div><div class="n">${n(p.soldP)} units · ${g(p.netP)} net</div>
   <div>Break-even if they are confirmed ${est}</div><div class="n">${UI.beTxt(bE)}</div><div class="muted small" style="grid-column:1/3">Pending sales may reduce the estimated recovery; the confirmed amount still to recover above does not change until the mail arrives. On confirmation they move to net sales once (no double counting).</div></div>` : ""}
  ${p.remaining ? `<div class="small muted">Risk estimate, not included: if the next 24 h listing of all ${n(p.remaining)} expired, ${g(p.depNext)} deposit would be lost${p.depRisk !== null ? ` (expected ≈ ${g(p.depRisk)} at the exit price's chance)` : ""}.</div>` : ""}
  ${sect("Results")}
  <div class="recon">
   <div>Gross sales (confirmed)</div><div class="n">${g(p.grossC)}</div>
   <div>Net sales (after ${CUTP} cut)</div><div class="n">${g(p.netC)}</div>
   <div>Realised trading profit before lost deposits</div><div class="n">${m(p.realisedTrading, { sign: 1, color: 1 })}</div>
   <div>Lost deposits</div><div class="n">${m(-p.depLost, { color: 1 })}</div>
   <div class="b">Net realised profit</div><div class="n b">${m(p.realised, { sign: 1, color: 1 })}</div>
   <div>Cash flow (net sales + deposits back − purchases − deposits paid)</div><div class="n">${m(p.cashFlow, { sign: 1 })}</div>
   <div>Capital at cost (units not confirmed sold)</div><div class="n">${g(p.capitalAtCost)}</div>
  </div>
  <div class="muted small">Buying stock is never a realised loss: it is capital at cost until the units are sold or written off.</div>
  ${sect("Estimated exit value — 24 h")}${exitHtml}
  ${p.estTotal !== null ? `<div class="recon"><div>Net realised profit</div><div class="n">${m(p.realised, { sign: 1, color: 1 })}</div>
   <div>+ Pending sales − their cost ${est}</div><div class="n">${m(p.netP - p.costSoldP, { sign: 1 })}</div>
   <div>+ Estimated exit value − capital at cost of remaining units ${est}</div><div class="n">${m(p.exit - p.remainingCost, { sign: 1 })}</div>
   <div class="b">= Estimated total result ${est}</div><div class="n b ${p.estTotal >= 0 ? "pos" : "neg"}">${g(p.estTotal, { sign: 1 })}</div></div>
   ${bC.status === "ok" ? `<div class="small ${p.exitPrice >= bC.price ? "pos" : "neg"}">Exit price ${g(p.exitPrice)} is ${p.exitPrice >= bC.price ? "at or above" : "below"} the break-even ${g(bC.price)}${p.exitPrice >= bC.price ? "" : ": exiting at it would lock in a loss"}.</div>` : ""}` : ""}
  ${sect("Resale target · " + g(p.target))}<div>${UI.tcTxt(p)}</div>
  ${tc.state === "CHECK" ? "" : `<div class="kv small"><div>Units sold at/above target (24 h)</div><div>${n(tc.soldAtTarget)} in ${tc.trades} trade${tc.trades === 1 ? "" : "s"}</div><div>Position size</div><div>${n(tc.units)} remaining</div>
   <div>Competing volume ahead (listed below target)</div><div>${n(tc.ahead)}</div><div>Horizon</div><div>${tc.horizon} h</div><div>Relative coverage</div><div>${tc.coverage === null ? "—" : `${n(tc.supported)} of ${n(tc.units)} (${pct(Math.min(1, tc.coverage))})`}</div><div>Evidence quality</div><div>${esc(tc.quality)}${tc.lowEvidence && tc.trades ? ' · <span class="warn">few trades</span>' : ""}</div></div>
   <div class="muted small">Coverage = max(0, sold at/above target − volume listed below it) ÷ remaining. Thresholds (≥ 3 trades, "part" from 25 %) are a design hypothesis of this prototype.</div>`}
  <div class="muted small">The app does not decide for you. Options: keep (no cost), post at the live price, or wait.</div></div>`;
};

// one place decides how an exit estimate is shown (P-06 / P-12): current, historical with timestamp, or "Not enough data"
UI.exitCell = (R, p, what) => {
  if (p.invalid) return '<span class="chk" title="Checking live market… no provisional price">Checking…</span>';
  if (!p.remaining) return '<span class="muted">—</span>';
  if (p.exit !== null) return what === "price" ? dim(R, g(p.exitPrice)) : what === "value" ? dim(R, g(p.exit)) : dim(R, m(p.estTotal, { sign: 1, color: 1 }) + " " + est);
  if (p.hist) return hist(R, what === "price" ? g(p.hist.price) : what === "value" ? g(p.hist.exit) : g(p.hist.estTotal, { sign: 1 }));
  return '<span class="muted">Not enough data</span>';
};
UI.exitKpi = R => ({ l: "Estimated exit value — 24 h " + est,
  v: R.tier === "stale" ? hist(R, g(R.exitHistTotal)) : R.tier === "unknown" ? '<span class="muted">Not enough data</span>' : `<span class="muted">${dim(R, g(R.exitTotal))}</span>`,
  s: R.tier === "stale" ? "not a current value" : R.tier === "unknown" ? "data age unknown" : (R.exitMissing.length ? `${R.exitMissing.length} position(s) not priced · ` : "") + `vs ${g(R.exitCostCovered)} at cost · all units, ≥ 50 % chance` });
const hist = UI.hist;

/* ===================== TODAY ===================== */
def("today", "Today", "Today (operational centre)", "today", "today", (st, R) => {
  const c = R.ctx;
  const sellQ = R.queue.filter(q => q.adv === "SELL" && q.net !== null);
  // 2. priority actions (ranked by gold at stake)
  const acts = [];
  if (c.sync === "error") acts.push({ stake: Infinity, ic: "✕", cls: "bad", t: "Data.lua could not be written", d: "Your last 3 changes are saved in the app but the game still has the old file.", b: btn("Retry now", { act: "noop" }) });
  if (c.sync === "pending") acts.push({ stake: Infinity, ic: "i", cls: "info", t: "Type /reload in the game", d: `${c.pendingChanges} changes written to Data.lua ${clock(c.written)} are not loaded until you reload.`, b: btn("What changed", { go: "addonsync" }) });
  if (R.tier === "unknown" || R.tier === "stale") acts.push({ stake: Infinity, ic: "!", cls: "warn", t: "Download fresh market data", d: R.tier === "unknown" ? "Data age unknown: no automatic economic recommendation until a dated download." : `Data is ${age(c.dataAge)} old: estimates are historical and no sell or buy advice is given.`, b: btn("Download now", { act: "noop" }) });
  sellQ.forEach(q => acts.push({ stake: q.net, ic: "▲", cls: "pos", t: `Post ${n(q.remaining)} ${esc(q.name)} from the Sell queue`, d: `${q.mode} price · all ${n(q.remaining)} sell in 24 h at ${g(q.priceUsed)} each (chance ${pct((q.mode === "Manual" ? q.manualChance : q.live).chance)})${R.tier === "aging" ? " · data " + age(c.dataAge) + " old" : ""} · ${UI.grossNet(q.gross, q.net)}${q.pos ? "" : " · no cost basis (looted or crafted)"}`, b: btn("Open Sell queue", { go: "queue" }) }));
  R.auctions.filter(a => a.dec === "REPOST").forEach(a => acts.push({ stake: a.valueNet, ic: "↻", cls: "warn", t: `Repost ${esc(a.name)}`, d: esc(a.why), b: btn("Open in My auctions", { go: "auctions" }) }));
  R.posts.filter(p => p.soldP).forEach(p => acts.push({ stake: p.netP, ic: "✉", cls: "info", t: `Collect mail: ${n(p.soldP)} ${esc(p.name)} sold`, d: `${n(p.soldP)} × ${g(p.price)} → ${UI.grossNet(p.grossP, p.netP)}. Pending sale: counted as realised only after the mail is read by the addon.`, b: "" }));
  acts.sort((a, b) => b.stake - a.stake);
  const actHtml = acts.length ? acts.map(a => `<div class="act"><span class="aic ${a.cls}">${a.ic}</span><div class="grow"><div class="t">${a.t}</div><div class="muted small">${a.d}</div></div>${a.b}</div>`).join("") : empty("Nothing urgent", "No queued sale, repost or sync problem right now.");
  // 3. risks / problems (not positions)
  const risks = [];
  if (R.tier === "unknown") risks.push(["bad", "Data age unknown", "No chances, exit values, flips or sell advice."]);
  else if (R.tier === "stale") risks.push(["bad", `Market data ${age(c.dataAge)} old`, "Estimates are the last historical calculation (" + when(R.snapshotAt) + "), not current."]);
  else if (R.tier === "aging") risks.push(["warn", `Market data ${age(c.dataAge)} old`, "Estimates carry their age; check before acting."]);
  if (c.sync === "error") risks.push(["bad", "Addon file out of date", "The game may act on the previous Sell queue and Shopping list."]);
  R.queue.filter(q => q.manualReconfirm).forEach(q => risks.push(["warn", `${esc(q.name)}: manual price ${g(q.manual)} set ${age(q.manualAge)} ago`, "Older than 14 days: reconfirm before it is used."]));
  R.queue.filter(q => q.manualWarn && !q.manualReconfirm).forEach(q => risks.push(["warn", `${esc(q.name)}: manual price ${g(q.manual)} set ${age(q.manualAge)} ago`, "Older than 72 h: check it against the market."]));
  const lost7 = R.realEvents.filter(e => e.kind === "deposit" && e.at >= R.NOW - 7 * AF.D).reduce((a, e) => a + e.amount, 0);
  if (lost7) risks.push(["neg", `Lost deposits in 7 days: ${g(-lost7)}`, "From listings that expired unsold (a realised expense)."]);
  R.shopping.filter(s => s.kind === "flip" && !s._ok).forEach(s => risks.push(["warn", `Accepted flip not exported: ${esc(s.name)}`, esc(s.status)]));
  const riskHtml = risks.length ? risks.map(([cl, t, d]) => `<div class="risk"><span class="dot d-${cl === "neg" ? "bad" : cl}"></span><div><b>${t}</b><div class="muted small">${d}</div></div></div>`).join("") : '<div class="muted">No open risks.</div>';
  // 4. buy opportunities: summary only (Flips is the single inbox)
  const best = R.offered.slice().sort((a, b) => (b.exp || 0) - (a.exp || 0))[0];
  const acc = R.shopping.filter(s => s.kind === "flip");
  const buyHtml = `<div class="kv"><div>Flips</div><div><b>${R.offered.length} offered</b> · ${R.held.length} held back · ${R.excluded.length} excluded</div>
   <div>Best by expected result</div><div>${best ? esc(best.name) + " " + conf(best.grade) : '<span class="muted">none offered</span>'}</div>
   <div>Accepted, waiting for AF-Buy</div><div>${acc.length ? acc.map(s => `${esc(s.name)} ${n(s.remaining)} left`).join(" · ") : '<span class="muted">none</span>'}</div>
   <div>Watchlist alerts</div><div>${R.watch.filter(w => w.hit).map(w => `${esc(w.name)} <span class="muted">(${w.rule} ${g(w.price)})</span>`).join(" · ") || '<span class="muted">none triggered</span>'}</div>
   <div>Shopping list can spend</div><div>at most ${g(R.shopMaxSpend)} <span class="muted">(budget per export ${g(R.ctx.budget)})</span></div></div>
   <div class="row" style="margin-top:6px">${btn("Open Flips ›", { go: "flips" })}${btn("Shopping list ›", { go: "shopping", g: 1 })}<span class="muted small">Accept or reject flips only in Flips.</span></div>`;
  // 5. sell opportunities: SELL decisions not yet queued (never WAIT)
  const sellRows = R.sellNow.slice(0, 40).map(h => tr([esc(h.name), N(n(h.here)), N(dim(R, `${g(h.live.price)} <span class="muted small">${pct(h.live.chance)}</span>`)), N(dim(R, g(h.gross))), N(dim(R, "−" + g(h.cut))), N(dim(R, `<b>${g(h.net)}</b>`)), N(h.gain === null ? '<span class="muted">no cost</span>' : m(h.gain, { sign: 1, color: 1 })), btn("Queue", { act: "toast", arg: "Added to Sell queue (Live price). Written at next save.", sell: 1, title: "Add to Sell queue at the live price" })]));
  const waitN = R.inventory.filter(h => h.decision === "WAIT").length, noAdv = R.inventory.filter(h => h.decision === "NO ADVICE").length;
  const sellHtml = table(["Item (all SELL)", "#Available", "#All sell in 24 h at · chance", "~#Gross", `~#AH cut ${CUTP}`, "#Net after cut", "~#vs cost", ""], sellRows, { empty: !R.inventory.length ? "Your inventory is empty." : noAdv ? "No sell advice: market data is not current." : "Nothing to sell right now.", scroll: 1 }) +
    `<div class="muted small">${R.sellNow.length > 40 ? `Showing 40 of ${n(R.sellNow.length)} · ` : ""}${noAdv ? `${noAdv} item(s) without advice (data not current) · ` : ""}${waitN} item${waitN === 1 ? " is" : "s are"} on WAIT and not listed here (see Inventory). Units = available to post (not listed). Already queued items are under Priority actions.</div>`;
  // 6. investments needing attention
  const att = new Set(R.attention.map(p => p.id));
  const invList = R.attention.concat(R.open.filter(p => !att.has(p.id)));
  const invRows = invList.slice(0, 40).map(p => tr([`<span class="det" data-go="positions" data-arg="${p.id}" title="Open position">${esc(p.name)}</span>`, p.stage + (p.expired ? ` <span class="neg">· expired ×${p.expired}</span>` : ""), N(n(p.remaining)), N(UI.beTxt(p.beC, { short: 1 })),
    N(UI.exitCell(R, p, "price")), N(UI.exitCell(R, p, "total")),
    !att.has(p.id) ? '<span class="muted">on track</span>' : p.invalid ? '<span class="warn">Target invalidated</span>' : p.tc.state !== "FULL" ? UI.tcTxt(p, { short: 1 }) : p.estTotal < 0 ? '<span class="warn">Below break-even</span>' : '<span class="warn">Listings expired</span>',
    btn("Open", { go: "positions", arg: p.id, title: "Open position" })], { pick: "pos:" + p.id }));
  const invHtml = table(["Item", "~Stage", "#Remaining", "#Break-even", "#Exit price 24 h", "#Est. total result", "Status", "~"], invRows, { empty: "No open investments.", scroll: 1 }) + (R.open.length > 40 ? `<div class="muted small">Showing 40 of ${n(R.open.length)} · needing attention first.</div>` : "");
  // 7. sync status
  const syncHtml = kv([["Market data", c.dataAge === null ? '<span class="neg">age unknown</span>' : `${age(c.dataAge)} · scan ${clock(R.snapshotAt)}${R.tier === "stale" ? ' · <span class="neg">estimates historical</span>' : ""}`], ["Game → app", `In-game scan read ${clock(c.scanInGame)}`],
    ["App → game", c.sync === "error" ? '<span class="neg">Data.lua not written</span>' : c.sync === "pending" ? `<span class="info">Written ${clock(c.written)} — type /reload</span>` : `Written ${clock(c.written)} · loaded: unknown`], ["Addons", "Price Broker 2.13.0 · Scanner 1.10.0"]]) + `<div style="margin-top:6px">${btn("Data › Status", { go: "status", g: 1 })}</div>`;
  // 1. economic situation
  const eco = kpis([
    { l: "Gold now", v: g(R.goldNow), s: "all characters · Gold ledger" },
    { l: "Net realised profit, 7 d", v: m(R.realised7, { sign: 1, color: 1 }), s: "confirmed net sales − cost − lost deposits" },
    { l: "Cash flow, 7 d", v: m(R.cash7, { sign: 1 }), s: "trading gold in − out" },
    { l: "Capital at cost", v: g(R.capitalAtCost), s: `${R.open.length} open positions` },
    UI.exitKpi(R),
    { l: "Listed at your prices", v: `<span class="muted">${g(R.listedGross)}</span>`, s: `gross · ${R.auctions.length} auctions` },
    { l: "Pending sales (awaiting mail)", v: `<span class="muted">${g(R.pendingConfirm)}</span>`, s: `${n(R.pendingUnits)} units · after cut · not realised` },
  ]);
  const content = UI.head("Today", `Sunday 20 Dec · ${R.me.realm} (Horde) · what needs you now`) + UI.dataBanner(R) + UI.syncBanner(R) +
    `<div class="eco" data-area="1">${eco}</div>
    <div class="today">
     ${card(`<span class="num">2</span>Priority actions <span class="muted">(${acts.length})</span>`, actHtml, { cls: "a-act" })}
     ${card(`<span class="num">3</span>Risks and problems <span class="muted">(${risks.length})</span>`, riskHtml, { cls: "a-risk" })}
     ${card(`<span class="num">4</span>Buy opportunities`, buyHtml, { cls: "a-buy" })}
     ${card(`<span class="num">5</span>Sell opportunities <span class="muted">(${R.sellNow.length})</span>`, sellHtml, { cls: "a-sell" })}
     ${card(`<span class="num">6</span>Investments <span class="muted">(${R.attention.length} need attention of ${R.open.length})</span>`, invHtml, { cls: "a-inv" })}
     ${card(`<span class="num">7</span>Sync status`, syncHtml, { cls: "a-sync" })}
    </div>`;
  return { content, badge: acts.length || null };
}, { cmp: "today_today", note: "Hierarchy 1–7 as the PO asked. Flips appears only as a summary (no rows, no accept)." });

/* ===================== SELL ===================== */
def("auctions", "Sell", "My auctions", "sell", "auctions", (st, R) => {
  const rows = R.auctions.map((a, i) => tr([v(a.dec), esc(a.name), `${n(a.units)} (${n(a.unsold)} unsold)`, N(g(a.price)), N(a.dec === "CHECKING" ? '<span class="chk">checking…</span>' : dim(R, g(a.cheapest))), N(g(a.valueGross)), N(g(a.valueNet)), `<span class="why ${a.dec === "REPOST" || a.dec === "WAIT" ? "warn" : a.dec === "NO ADVICE" ? "muted" : ""}">${a.why}</span>`, age(a.left), a.entry ? a.entry : '<span class="muted">direct</span>',
    a.dec === "REPOST" ? btn("Repost in game", { act: "toast", arg: "Marked for repost: Price Broker will offer it first." }) : a.pos ? btn("Position", { go: "positions", arg: a.pos.id, g: 1 }) : ""], { sel: i === 0 }));
  const depHeld = R.auctions.reduce((s, a) => s + a.depHeld, 0);
  return { content: UI.head("My auctions", "What you have listed and what to do with each.") + UI.dataBanner(R) +
    kpis([{ l: "Listed", v: n(R.auctions.length) + " auctions" }, { l: "At your prices (gross)", v: g(R.listedGross) }, { l: "After cut, if all sell", v: g(R.auctions.reduce((s, a) => s + a.valueNet, 0)) }, { l: "Deposits on these listings", v: g(depHeld), s: "recoverable: returned when they sell · not a loss" }, { l: "To repost", v: n(R.auctions.filter(a => a.dec === "REPOST").length) }]) +
    table(["Decision", "Item", "~Units", "#Your price", "#Cheapest of others", "~#Value (gross)", "#After cut", "Why", "~Time left", "~From queue", ""], rows, { empty: "Nothing listed.", scroll: 1 }) +
    `<div class="muted small">WAIT here means: being undercut, but reposting lower would sell below your break-even. No sell button is offered next to it.</div>` };
}, { cmp: "sell_auctions" });

def("inventory", "Sell", "Inventory", "sell", "inventory", (st, R) => {
  const inv = R.inventory, LIM = 60;
  const atCost = inv.reduce((s, h) => s + (h.unitCost ? h.units * h.unitCost : 0), 0);
  const paper = R.M.current() ? inv.reduce((s, h) => s + (h.live ? AF.net(h.units * h.live.price) : 0), 0) : null;
  const locTxt = h => `<span class="wrapc">${Object.entries(h.locs).filter(([, u]) => u).map(([k, u]) => `${k} ${n(u)}`).join(" · ") || '<span class="muted">—</span>'}</span>`;
  const rows = inv.slice(0, LIM).map(h => tr([v(h.decision), esc(h.name), esc(h.char), locTxt(h), N(n(h.units)), N(h.listed ? n(h.listed) : ""), N(n(h.here)), esc(h.source), N(h.unitCost ? g(h.unitCost) : '<span class="muted">—</span>'), N(h.decision === "CHECKING" ? '<span class="chk">checking…</span>' : h.live ? dim(R, g(h.live.price)) : h.hist ? hist(R, g(h.hist.price)) : '<span class="muted">Not enough data</span>'), `<span class="why ${h.decision === "WAIT" ? "warn" : "muted"}">${h.why}</span>`, age(h.ageMs),
    h.decision === "SELL" && !h.queued ? btn("Queue", { act: "toast", arg: "Added to Sell queue (Live).", sell: 1, title: "Add to Sell queue at the live price" }) : h.queued ? '<span class="muted">queued</span>' : ""]));
  return { content: UI.head("Inventory", "Everything you hold on all characters: bags, bank, mail and listed.", `<span class="chip">All characters ▾</span><span class="chip">Search…</span>`) + UI.dataBanner(R) +
    kpis([{ l: "Rows", v: n(inv.length) }, { l: "Units", v: n(inv.reduce((s, h) => s + h.units, 0)) }, { l: "At cost (where known)", v: g(atCost) }, { l: "Paper value " + est, v: paper === null ? '<span class="muted">Not enough data</span>' : `<span class="muted">${dim(R, g(paper))}</span>`, s: paper === null ? "market data not current" : "after cut, at 24 h prices · not gold" }]) +
    (inv.length ? table(["Decision", "Item", "~Character", "Where (not listed)", "#Remaining", "~#Posted", "#Available", "~From", "~#Cost / unit", "#Sells all (24 h) at", "Why", "~Age", ""], rows, { scroll: 1 }) +
      `<div class="muted small">${inv.length > LIM ? `Showing ${LIM} of ${n(inv.length)} rows (virtual scrolling in the app) · totals above cover all rows.` : `${inv.length} rows.`}</div>`
      : empty("Your inventory is empty", "Nothing in bags, bank or mail on the characters the Scanner has read.", btn("How to scan your bags", { go: "workflow" }))) };
}, { cmp: "sell_bags" });

def("positions", "Sell", "Positions (investments)", "sell", "positions", (st, R) => {
  const open = R.open, LIM = 50;
  const selId = st.sel.pos && open.find(p => p.id === st.sel.pos) ? st.sel.pos : (open.find(p => p.itemId === 2449) || open[0] || {}).id;
  const rows = open.slice(0, LIM).map(p => tr([esc(p.name), p.stage, N(n(p.bought)), N(n(p.soldC) + (p.soldP ? `<span class="muted"> +${n(p.soldP)}</span>` : "")), N(n(p.remaining)), N(g(p.capitalAtCost)), N(m(p.realised, { sign: 1, color: 1 })),
    N(UI.beTxt(p.beC, { short: 1 })), N(UI.exitCell(R, p, "price")), N(UI.exitCell(R, p, "value")), N(UI.exitCell(R, p, "total")),
    UI.tcTxt(p, { short: 1 }), `<span class="det" data-pick="pos:${p.id}" data-detail="1">Details ›</span>`], { sel: p.id === selId, pick: "pos:" + p.id }));
  const sum = k => open.reduce((s, p) => s + (p[k] || 0), 0);
  return { content: UI.head("Positions", "Open investments: bought to resell, not fully sold. Full exposure: every remaining unit, posted or not.", `<span class="chip">Open ▾</span>${UI.colsBtn(st)}`) + UI.dataBanner(R) +
    kpis([{ l: "Capital at cost", v: g(R.capitalAtCost), s: "units not confirmed sold" }, { l: "Net sales (confirmed)", v: g(sum("netC")) }, { l: "Net realised profit (open positions)", v: m(sum("realised"), { sign: 1, color: 1 }) },
      { l: "Pending sales (awaiting mail)", v: g(sum("netP")), s: "not realised" }, UI.exitKpi(R)]) +
    (open.length ? `<div class="split${st.detail ? " detail-open" : ""}"><div class="left">${table(["Item", "~Stage", "~#Acquired", "~#Sold", "#Remaining", "~#Capital at cost", "~#Net realised", "#Break-even", "#Exit price 24 h", "~#Est. exit value", "#Est. total result", "Target", ""], rows, { scroll: 1 })}
      <div class="muted small">${open.length > LIM ? `Showing ${LIM} of ${open.length}. ` : ""}Click a row: the panel shows quantities, break-even, results and the exit estimate.${R.tier === "stale" ? " Exit figures marked “last calc.” are historical." : ""}</div>
      ${sect("Closed in the last 30 days")}${table(["Item", "#Acquired", "~#Acquisition cost", "~#Gross sales", "#Net sales", "#Lost deposits", "#Net realised profit", "Closed"], R.closed.map(p => tr([esc(p.name), N(n(p.bought)), N(g(p.costBasis)), N(g(p.grossC)), N(g(p.netC)), N(g(p.depLost)), N(m(p.realised, { sign: 1, color: 1 })), day(p.lastSale)])), { empty: "None." })}</div>${UI.posPanel(R, open.find(p => p.id === selId))}</div>`
      : empty("No open positions", "When you buy to resell (accepted flips or your own shopping entries), each purchase becomes a position here.", btn("Open Flips", { go: "flips" }))) };
}, { cmp: "results_myflips" });
UI.colsBtn = st => `<span class="colsbtn">${btn(st.allCols ? "Essential columns" : "All columns", { g: 1, act: "cols", title: "Small windows show essential columns; show the secondary ones on demand" })}</span>`;

def("queue", "Sell", "Sell queue", "sell", "queue", (st, R) => {
  const Q = R.queue;
  const selId = st.sel.q && Q.find(q => q.id === st.sel.q) ? st.sel.q : (Q.find(q => q.adv === "WAIT" && q.mode === "Manual") || Q[0] || {}).id;
  const rows = Q.map((q, i) => tr([i + 1, esc(q.name), esc(q.market), N(n(q.units)), N(n(q.posted)), N(n(q.remaining)), `<span class="chip">${q.mode} ▾</span>`,
    `<span class="wrapc">${q.priceUsed === null ? '<span class="muted">empty</span>' + (q.mode === "Manual" ? ` <span class="muted small">(your ${g(q.manual)} kept)</span>` : "") : g(q.priceUsed)}${q.manualReconfirm ? ' <span class="warn small">reconfirm (&gt; 14 d)</span>' : q.manualWarn ? ' <span class="warn small">price &gt; 72 h old</span>' : ""}</span>`,
    q.adv === "CHECKING" ? '<span class="chk">Checking live market…</span>' : `${v(q.adv)} <span class="why small${q.adv === "NO ADVICE" ? " muted" : ""}">${q.why}</span>`,
    N(q.net === null ? `<span class="why muted">${q.manualNoSales ? "not shown: no recent sales at your price" : "—"}</span>` : `<span class="wrapc">${g(q.gross)} → <b>${g(q.net)}</b></span>`)], { sel: q.id === selId, pick: "q:" + q.id }));
  const q = Q.find(x => x.id === selId);
  let detail = "";
  if (q) {
    const chM = q.manualChance;
    detail = `<div class="card"><h3>${esc(q.name)} · entry ${q.id} · ${q.mode}${q.adv === "WAIT" ? ' <span class="muted">(price box left empty)</span>' : ""}</h3>
    <div class="grid2"><div>${kv([["Advice now", q.adv === "CHECKING" ? '<span class="chk">Checking live market… no provisional price</span>' : `${v(q.adv)} ${q.why}`],
      ["Units", `${n(q.units)} queued · ${n(q.posted)} posted from this entry · <b>${n(q.remaining)} remaining</b>`],
      ["Posts from this entry", q.posts.length ? q.posts.map(p => `${p.id} ${n(p.units)} @ ${g(p.price)}`).join(", ") : "none yet"],
      q.mode === "Manual" ? ["Your manual price", `${g(q.manual)} · set ${age(q.manualAge)} ago${q.manualReconfirm ? ' · <span class="warn">older than 14 d: reconfirm before use</span>' : q.manualWarn ? ' · <span class="warn">older than 72 h</span>' : ""}`] : q.mode === "Minimum" ? ["Your minimum", g(q.minimum)] : ["Price", "decided live at the AH by Price Broker"],
      q.mode === "Manual" && q.adv !== "CHECKING" ? ["Chance at your price", chM ? chanceTxt(chM) + (chM.chance !== null ? ` (all ${n(q.remaining)} within 24 h)` : "") : R.M.current() ? "—" : '<span class="muted">Not enough data · market data not current</span>'] : ["", ""],
      q.pos ? ["Break-even (position)", UI.beTxt(q.pos.beC)] : ["Acquisition cost", "none (looted or crafted)"],
      ["If posted at the price used", q.net === null ? '<span class="muted">nothing shown: no price is used while the advice is not SELL' + (q.manualNoSales ? " / no recent sales at your price" : "") + "</span>" : UI.grossNet(q.gross, q.net)]])}</div>
    <div>${q.adv === "WAIT" && q.mode !== "Live" ? UI.exceptionBox(q.mode === "Manual" ? `Use my price ${g(q.manual)} anyway…` : `Use my minimum ${g(q.minimum)} anyway…`, `${q.mode === "Manual" ? "manual price " + g(q.manual) : "minimum " + g(q.minimum)} for ${n(q.remaining)} ${q.name} (entry ${q.id})`) : ""}
      ${q.adv === "WAIT" ? `<div class="muted small" style="margin-top:6px">WAIT: the price box stays empty. Keeping the units costs nothing.</div>` : q.adv === "NO ADVICE" ? `<div class="muted small" style="margin-top:6px">No advice while market data is not current. Your entry and price are kept unchanged.</div>` : ""}</div></div></div>`;
  }
  const outside = R.postsOutsideQueue.map(p => `${esc(p.name)} ${n(p.units)} (${p.id})`).join(" · ");
  const fromQ = R.posts.filter(p => p.entry), postRow = p => tr([p.id, esc(p.name), when(p.at), N(n(p.units)), N(g(p.price)), p.status === "active" ? `listed · ${age(p.left)} left` : p.status, N(n(p.soldC) + (p.soldP ? ` <span class="muted">+${n(p.soldP)}</span>` : "")), p.entry || '<span class="muted">none</span>']);
  const postsHtml = `<div class="grid2"><div>${sect("Posts made from queue entries (they consume the entry)")}${table(["Post", "Item", "Posted", "#Units", "#Price", "Status", "#Sold", "Entry"], fromQ.map(postRow), { empty: "None yet." })}</div>
    <div>${sect("Posted directly (never consume an entry)")}${table(["Post", "Item", "Posted", "#Units", "#Price", "Status", "#Sold", "Entry"], R.postsOutsideQueue.map(postRow), { empty: "None." })}</div></div>`;
  return { content: UI.head("Sell queue", "What Price Broker offers first at the AH. Live price is the default.") + UI.syncBanner(R) + UI.dataBanner(R) +
    (Q.length ? table(["~#", "Item", "~Market", "~#Queued", "~#Posted from entry", "#Remaining", "Price mode", "Price used", "Advice now", "#If posted: gross → net"], rows, { scroll: 1 }) + detail +
    `<div class="muted small"><b>An entry is consumed only by posts made from that entry.</b> Posted directly, not consuming any entry: ${outside || "none"}. · <b>Live</b> (default): decided at the AH, can say WAIT. · <b>Minimum</b>: live, never below your minimum. · <b>Manual</b>: per entry, never a default; age shown, warning at 72 h, reconfirm after 14 d.</div>` + postsHtml
    : empty("The Sell queue is empty", "Add items from Today, Inventory or an item sheet. Nothing is queued without your click.", btn("Open Inventory", { go: "inventory" }))) };
}, { cmp: "sell_queue" });

/* P-05: a manual exception against WAIT is kept, secondary and deliberate: it opens a confirmation, is logged as a USER
   INTERVENTION in the Journal and is never shown as a recommendation. */
UI.exceptionBox = (label, what) => `<div class="exception"><div class="sect">Manual exception · your decision, not the app's</div><div class="muted small">The app's advice stays WAIT. If you go ahead it is logged in the Journal as a user intervention. Nothing changes until you confirm; your price is kept and never drops silently.</div>
  <div class="row">${btn(label, { act: "exception", arg: what, sell: 1 })}${btn("Switch to Live", { g: 1, act: "noop" })}</div></div>`;
UI.exceptionModal = what => UI.modal("Manual exception against WAIT", `<p>You are about to use <b>${esc(what)}</b> although the app advises <b>WAIT</b>.</p>
  <ul class="reasons"><li>This is <b>not a recommendation</b>: the advice stays WAIT and is shown next to your entry.</li><li>It is logged in the Journal as a <b>user intervention</b> with the time, the price and the advice at that moment.</li><li>You can undo it from the Sell queue at any time.</li></ul>
  <label class="confirm"><input type="checkbox" data-enable="excgo"> I understand this goes against the app's advice.</label>`,
  btn("Cancel", { act: "closeModal" }) + btn("Log my intervention and use it", { act: "toast", arg: "Logged in the Journal as a user intervention (not an app recommendation).", disabled: 1, title: "Tick the confirmation first" }).replace("<button", '<button id="excgo"'));

/* ===================== BUY ===================== */
UI.chanceBlock = (R, ch) => {
  if (ch.chance === null || ch.chance === undefined) return `<div class="muted"><b>Not enough data</b>: ${esc(ch.why || "no valid probability")}.</div>` +
    (ch.hist && ch.hist.chance !== null ? `<div class="small">${hist(R, `P(all) was ${pct(ch.hist.chance)}`)}</div>` : "");
  return `<div class="formula">Units considered <b>${n(ch.units)}</b> · price <b>${g(ch.price)}</b> · horizon <b>${ch.hours} h</b> · market <b>${esc(ch.market || "")}</b> · data quality <b>${ch.grade ? "conf. " + ch.grade : ""}${R.ctx.dataAge !== null ? ", " + age(R.ctx.dataAge) + " old" : ""}</b><br>
   Sales at ≥ ${g(ch.price)} in 24 h: <b>${ch.tx}</b> (${n(ch.unitsSold)} units, lot size avg ${ch.avg.toFixed(1)} per sale)<br>Listed below ${g(ch.price)} by others: <b>${n(ch.ahead)}</b> · yours: <b>${n(ch.units)}</b><br>
   Sales needed k = ⌈(${n(ch.ahead)} + ${n(ch.units)}) ÷ ${ch.avg.toFixed(1)}⌉ = <b>${ch.k}</b> · expected in ${ch.hours} h λ = <b>${ch.lam.toFixed(1)}</b><br>
   <b>P(sell all ${n(ch.units)}) = P(Poisson(λ) ≥ k) = ${pct(ch.chance)}</b><br><span class="muted">Secondary — P(at least one of yours sells) = ${pct(ch.chanceSome)}. Not the same question.</span></div>
   <div class="muted small">Poisson model = <b>prototype-only simulation</b>, not the production model.</div>`;
};
UI.flipPanel = function (R, f) {
  if (!f) return empty("Nothing selected", "Pick a row.");
  const ch = f.chance || {};
  const held = f.state !== "offered";
  const top = f.state === "excluded" ? banner("info", "i", `<b>Excluded by you</b> · ${esc(f.excl.reason)} · since ${day(f.excl.at)}`, btn("Re-enable", { act: "reenable", arg: f.itemId })) :
    held ? banner("bad", "✕", `<b>Held back.</b> ${esc(f.reasons[0][0])}`) : f.marginal ? banner("warn", "!", `<b>Marginal:</b> return ${pct(f.roi)} is close to your minimum ${pct(R.P.flip_min_roi)}.`) : "";
  const why = f.reasons.length ? `<ul class="reasons">${f.reasons.map(([a, b]) => `<li><b>${esc(a)}</b> — ${esc(b)}</li>`).join("")}</ul>` : `<div class="pos">All checks pass at preset ${esc(R.ctx.preset)}.</div>`;
  const chanceBlock = UI.chanceBlock(R, ch);
  const money = held && f.state !== "excluded" ? `<div class="muted">No gain is shown for a held-back flip.</div>` : !f.units ? "" :
    `<div class="recon"><div>Buy ${n(f.units)} (cheapest first, ≤ ${g(f.payAtMost)})</div><div class="n">−${g(f.cost)}</div>
     <div>Sell ${n(f.units)} × ${g(f.target)} (gross)</div><div class="n">${g(f.grossIfSold)}</div><div>AH cut ${CUTP}</div><div class="n">−${g(f.cut)}</div>
     <div class="b">Gain after cut, if all sell</div><div class="n b">${m(f.gain, { sign: 1, color: 1 })}</div>
     <div>Worst case: one expiry (deposit ${g(f.dep)}) then sell at ${g(f.low)} (24 h low)</div><div class="n">${m(f.worst, { sign: 1, color: 1 })}</div>
     <div class="b">Expected ${est} = chance × gain + (1 − chance) × worst</div><div class="n b">${f.exp === null ? "—" : m(f.exp, { sign: 1, color: 1 })}</div></div>`;
  return `<div class="panel">${UI.pback("Flips")}<div class="lv">L2 · Flip detail</div><h2>${esc(f.name)} ${conf(f.grade)}</h2>${top}
   ${sect("Why")}${why}
   ${sect("Need")}<div>${f.units ? `${n(f.units)} units at ≤ ${g(f.payAtMost)} (avg ${g(Math.round(f.buyAvg))}) · ${n(f.avail)} available` : `${n(f.avail)} available at ≤ ${g(f.payAtMost)}; 0 allowed by your limits`}</div>
   ${sect(`Chance to sell ALL ${n(f.units)} within 24 h at ${g(f.target)}`)}${dim(R, chanceBlock)}
   ${sect("Gold")}${dim(R, money)}
   ${sect("Recent sales")}<div>${n(f.support)} units at or above ${g(f.target)} in 24 h · 24 h low ${g(f.low)} · fair value ${g(R.items[f.itemId].fair)} · trend 2 d ${pct(R.items[f.itemId].trend)}</div>
   ${sect("Data age")}<div>${R.ctx.dataAge === null ? '<span class="neg">unknown</span>' : age(R.ctx.dataAge) + (R.tier === "stale" ? ' · <span class="neg">historical</span>' : R.tier === "aging" ? ' · <span class="warn">check before acting</span>' : "")}</div>
   <div class="row" style="margin-top:auto">${f.state === "offered" ? (f.accepted ? '<span class="pos">✓ Accepted · in Shopping list</span>' : btn("Accept → Shopping list", { p: 1, act: "toast", arg: "Accepted: re-checked at every export." })) + btn("Exclude…", { act: "exclude", arg: f.itemId }) :
     f.state === "held" ? btn("Add anyway… (manual exception)", { act: "toast", arg: "Added anyway: the block reason stays visible in the app and the addon." }) + btn("Exclude…", { act: "exclude", arg: f.itemId, g: 1 }) : ""}</div></div>`;
};
function flipsScreen(st, R, lens) {
  const L = lens || st.lens || "offered";
  const list = L === "offered" ? R.offered : L === "held" ? R.held : L === "excluded" ? R.excluded : R.flips;
  const selId = st.sel.flip && list.find(f => f.itemId === +st.sel.flip) ? +st.sel.flip : (L === "held" ? (list.find(f => f.itemId === 2449) || list[0] || {}).itemId : (list[0] || {}).itemId);
  const rows = list.map(f => {
    const hide = f.state === "held";
    return tr([f.state === "offered" ? v(f.marginal ? "BUY" : "BUY") + (f.marginal ? ' <span class="warn small">marginal</span>' : "") : f.state === "excluded" ? v("EXCLUDED") : v("HELD BACK"), esc(f.name), conf(f.grade),
      N(f.units ? `${n(f.units)} × ${g(Math.round(f.buyAvg))}` : '<span class="muted">0</span>'), N(g(f.target)), N(hide ? "—" : dim(R, chanceTxt(f.chance))),
      N(hide ? "—" : dim(R, m(f.gain, { sign: 1, color: 1 }))), N(hide ? "—" : dim(R, m(f.worst, { sign: 1, color: 1 }))), N(hide || f.exp === null ? "—" : dim(R, m(f.exp, { sign: 1, color: 1 }) + " " + est)),
      f.state === "excluded" ? `<span class="muted">${esc(f.excl.reason)} · ${day(f.excl.at)}</span>` : hide ? `<span class="neg">${esc(f.reasons[0][0])}</span>${f.reasons.length > 1 ? ` <span class="muted">+${f.reasons.length - 1}</span>` : ""}` : f.accepted ? '<span class="pos">✓ accepted</span>' : (f.inBudget ? "fits budget" : '<span class="muted">over budget</span>'),
      `<span class="det" data-pick="flip:${f.itemId}" data-detail="1">Details ›</span>`],
      { sel: f.itemId === selId, pick: "flip:" + f.itemId });
  });
  const lensHtml = `<div class="lens">${[["offered", "Offered", R.offered.length], ["held", "Held back", R.held.length], ["excluded", "Excluded by you", R.excluded.length], ["all", "All", R.flips.length]].map(([k, l, c]) => `<span class="${k === L ? "on" : ""}" data-act="lens" data-arg="${k}">${l} ${c}</span>`).join("")}</div>`;
  const tab = st.flipTab || "resale";
  const tabs = `<div class="tabs">${[["resale", "Resale"], ["vendor", "Vendor"], ["xah", "Between auction houses"]].map(([k, l]) => `<span class="${k === tab ? "on" : ""}" data-act="flipTab" data-arg="${k}">${l}</span>`).join("")}<span class="grow"></span><span class="muted small">Preset ${esc(R.ctx.preset)} · budget per export ${g(R.ctx.budget)} · chances computed per item (Help › Formulas)</span></div>`;
  if (tab !== "resale") return { content: UI.head("Flips", "The single opportunities inbox. Accept or reject here only.", lensHtml) + UI.dataBanner(R) + tabs + (tab === "vendor" ? UI.vendorTab(R) : UI.xahTab(R)) };
  return { content: UI.head("Flips", "The single opportunities inbox: cheap listings you can resell. Accept or reject here only.", lensHtml) + UI.dataBanner(R) + tabs +
    `<div class="split${st.detail ? " detail-open" : ""}"><div class="left">${table(["Decision", "Item", "~Conf.", "#Buy", "#Resale target", "#Chance (all) 24 h", "#Gain after cut", "~#Worst case", "~#Expected", "Status", ""], rows, { empty: L === "offered" ? "No flips offered right now." + (R.held.length ? ` ${R.held.length} are held back — see why in Held back.` : "") : "Nothing in this list.", scroll: 1 })}
    ${L === "offered" && R.held.length ? banner("info", "i", `${R.held.length} flips held back. No gain is shown for them.`, btn("Show held back", { act: "lens", arg: "held" })) : ""}
    ${L === "excluded" ? `<div class="muted small">Excluded items stay visible here with their reason and date. Re-enable them one by one.</div>` : ""}</div>${UI.flipPanel(R, R.flips.find(f => f.itemId === selId))}</div>` };
}
UI.vendorTab = R => {
  const rows = R.vendorFlips.map(f => tr([f.state === "offered" ? v("BUY") : v("HELD BACK"), esc(f.name), N(n(f.units)), N(g(f.cost)), N(g(f.vendorUnit)), N(f.state === "offered" ? g(f.vendorPays) : "—"), N(f.state === "offered" ? m(f.gain, { sign: 1, color: 1 }) : "—"), f.reasons.length ? `<span class="neg">${esc(f.reasons[0][0])}</span>` : '<span class="muted">listings: ' + f.cheap.map(([p, u]) => `${n(u)} @ ${g(p)}`).join(", ") + "</span>",
    f.state === "offered" ? btn("Accept → Shopping list", { act: "toast", arg: "Accepted: re-checked at every export." }) : ""]));
  return table(["Decision", "Item", "#Units", "#Buy cost", "~#Vendor pays / unit", "#Vendor pays", "#Gain", "~Status", ""], rows) +
    `<div class="muted small">Vendor flip: buy AH listings priced under what a vendor pays and sell them to the vendor. <b>No AH cut and no deposit</b>; the vendor price is fixed by the game, so there is no market risk once bought. The only risk is that the listings are gone when you reach the AH (data ${R.ctx.dataAge === null ? "age unknown" : age(R.ctx.dataAge) + " old"}). Fictitious example.</div>`;
};
UI.xahTab = R => {
  const rows = R.xahFlips.map(f => tr([f.state === "offered" ? v("BUY") : v("HELD BACK"), esc(f.name), `<span class="why">${esc(f.buyMarket)} → ${esc(f.sellMarket)}</span>`, N(`${n(f.units)} × ${g(Math.round(f.cost / f.units))}`), N(g(f.target)), N(f.state === "offered" ? chanceTxt(f.chance) : "—"),
    N(f.state === "offered" ? m(f.gain, { sign: 1, color: 1 }) : "—"), N(f.state === "offered" ? m(f.worst, { sign: 1, color: 1 }) : "—"), f.reasons.length ? `<span class="neg">${esc(f.reasons[0][0])}</span>` : ""]));
  const f = R.xahFlips[0];
  return table(["Decision", "Item", "Route", "#Buy", "#Sell target", "#Chance (all) 24 h", "#Gain after cut", "~#Worst case", "~Status"], rows) +
    (f ? `<div class="recon"><div>Buy ${n(f.units)} on ${esc(f.buyMarket)}</div><div class="n">−${g(f.cost)}</div><div>Sell ${n(f.units)} × ${g(f.target)} on ${esc(f.sellMarket)} (gross)</div><div class="n">${g(f.gross)}</div>
      <div>Neutral house cut ${pct(f.cutRate)}</div><div class="n">−${g(f.cut)}</div><div class="b">Gain after cut, if all sell</div><div class="n b">${m(f.gain, { sign: 1, color: 1 })}</div>
      <div>Worst case: one expiry (deposit ${g(f.dep)}) then sell at ${g(f.low)}</div><div class="n">${m(f.worst, { sign: 1, color: 1 })}</div></div>` : "") +
    `<div class="muted small">The same character buys here and posts at the neutral house: cut 15 % instead of 5 %. The neutral deposit multiplier (×${f ? f.depMult : 5}) is a <b>prototype assumption</b>, not checked in game; travel time is not modelled. Both books are fictitious.</div>`;
};
def("flips", "Buy", "Flips (offered, detail panel)", "buy", "flips", (st, R) => flipsScreen(st, R), { cmp: "buy_flips" });
def("flips_held", "Buy", "Flips · Held back (Earthroot)", "buy", "flips", (st, R) => flipsScreen(st, R, "held"), { cmp: "buy_flips" });
def("flips_vendor", "Buy", "Flips · Vendor", "buy", "flips", (st, R) => flipsScreen(Object.assign({}, st, { flipTab: "vendor" }), R), { cmp: "buy_flips" });
def("flips_xah", "Buy", "Flips · Between auction houses", "buy", "flips", (st, R) => flipsScreen(Object.assign({}, st, { flipTab: "xah" }), R), { cmp: "buy_flips" });
def("exclusions", "Buy", "Flips · Excluded by you (exclusions list)", "buy", "flips", (st, R) => {
  const r = flipsScreen(st, R, "excluded");
  const rows = R.led.exclusions.map(e => tr([esc(R.items[e.itemId].name), esc(e.reason), day(e.at), (R.flips.find(f => f.itemId === e.itemId) || {}).state === "excluded" ? "Still listed in Flips (Excluded by you)" : "Not in the current scan", btn("Re-enable", { act: "reenable", arg: e.itemId })]));
  r.modal = UI.modal("Exclusions", `<p class="muted">Items you excluded from flips. They never enter the Shopping list as flips and never turn on automatic flips. Your own shopping entries for them are not affected.</p>` +
    table(["Item", "Reason", "Since", "In Flips", ""], rows, { empty: "No exclusions." }), btn("Close", { act: "closeModal" }), { wide: 1 });
  return r;
}, { cmp: "buy_flips" });

def("shopping", "Buy", "Shopping list (prepared for addon)", "buy", "shopping", (st, R) => {
  const S = R.shopping, tab = st.shopTab || "tobuy";
  const sec = (kind, title, note, head, f) => { const rows = S.filter(s => s.kind === kind).map(f); return sect(`${title} (${rows.length}) <span class="muted">· ${note}</span>`) + table(head, rows, { empty: "None." }); };
  const tobuy = sec("manual", "Added by you", "kept until you change them · age shown, no expiry", ["Item", "~Market", "#Pay at most", "~#Cheapest now", "#Authorised", "#Bought", "~#Bought before", "#Remaining", "~#Most it can spend", "~Added", "Note", ""],
      s => tr([esc(s.name), "PvE Horde", N(g(s.payAtMost)), N(dim(R, g(s.cheapest))), N(n(s.authorised)), N(n(s.bought)), N(s.boughtBefore ? `<span class="warn" title="Bought in the 30 days before this entry was added (removed and added again = a new intent)">${n(s.boughtBefore)}</span>` : '<span class="muted">0</span>'), N(n(s.remaining)), N(g(s.maxSpend)), age(s.ageMs) + " ago", s.note ? `<span class="why warn">${esc(s.note)}</span>` : "", btn("Edit", { g: 1, act: "noop" })])) +
    sec("flip", "Flips you accepted", "re-checked at every export · warning after 12 h", ["Item", "~Conf.", "#Pay at most", "~#Recommended now", "#Authorised", "#Bought", "#Remaining", "~#Most it can spend", "Re-check"],
      s => tr([esc(s.name), conf(s.grade), N(g(s.payAtMost)), N(n(s.recommended)), N(n(s.authorised)), N(n(s.bought) + (s.bought && s.remaining ? ' <span class="warn small">partial</span>' : "")), N(n(s.remaining)), N(g(s.maxSpend)), s._ok ? `<span class="why pos">${esc(s.status)}</span>` : `<span class="why warn">${esc(s.status)}</span>`])) +
    sec("craft", "For crafting", "never blocked by flip checks · own counter", ["Item", "For", "#Pay at most", "#Authorised", "#Bought", "#Remaining", "~#Most it can spend"],
      s => tr([esc(s.name), esc(s.forCraft), N(g(s.payAtMost)), N(n(s.authorised)), N(n(s.bought)), N(n(s.remaining)), N(g(s.maxSpend))])) +
    `<div class="card"><div class="row"><b>Automatic flips: <span class="warn">LOCKED</span></b><span class="muted">(app and Price Broker; no setting, imported config or Data.lua can turn them on)</span></div><div class="muted small">They can only be unlocked by a product-owner decision after B2a and B2b are finished and reviewed. When unlocked, a flip enters only when all 7 hold: your market · confidence A · all flip checks pass · recent sales at the target · data under 6 h · within quantity and budget limits · not excluded by you.</div></div>` +
    `<div class="card"><div class="row"><b>Automatic spending</b><span class="muted">(B2a · account + region, every character and market)</span></div>` +
    kv([["Export limit", `${g(R.shopMaxSpend)} <span class="muted small">most this Data.lua lets AF-Buy spend if every unit is bought</span>`],
        ["Spent in the period", `${g(0)} of ${g(0)} in the last 24 h <span class="muted small">rolling window, never reset (character, market, /reload, export); 0 = no automatic purchase</span>`],
        ["Open exposure", `<span class="muted">shown with B2b (bought, not yet sold)</span>`],
        ["Installation allowed", `<span class="muted">none</span> ${btn("Choose installation…", { g: 1, go: "capacity_confirm" })}`],
        ["Pauses", `<span class="muted">none · a gold drop without a record, a purchase conflict or two installations in the window pause automatic purchases (manual and craft buys go on)</span>`]]) +
    `<div class="muted small">Manual purchases never use this limit; they are listed apart. Every change that makes more buying possible asks for a before/after confirmation and is written to the audit log. Not guaranteed: a game closed without saving (with income that session), a restored SavedVariables file, or two PCs with two apps can exceed it.</div></div>`;
  const purch = table(["Bought", "Item", "#Units", "#Unit cost", "#Total", "From", "Position"], R.purchases.map(p => tr([when(p.at), esc(p.name), N(n(p.units)), N(g(p.unitCost)), N(g(p.total)), esc(p.source), p.pos || ""])), { scroll: 1 });
  return { content: UI.head("Shopping list", "Prepared for addon: exactly what the next Data.lua contains for AF-Buy.") + UI.syncBanner(R) +
    banner("info", "i", `<b>Export limit: ${g(R.ctx.budget)}.</b> The most this export authorises AF-Buy to spend: ${g(R.shopMaxSpend)} if every remaining unit were bought at its "pay at most". It is a ceiling per export, not the spending in the period (see Automatic spending below): prices move, AF-Buy may buy less, and purchases you make by hand are not counted.`) +
    `<div class="tabs"><span class="${tab === "tobuy" ? "on" : ""}" data-act="shopTab" data-arg="tobuy">To buy (${S.length})</span><span class="${tab === "purch" ? "on" : ""}" data-act="shopTab" data-arg="purch">Purchases (${R.purchases.length})</span></div>` +
    (tab === "tobuy" ? `<div class="scrollcol">${tobuy}</div>` : purch) };
}, { cmp: "buy_list" });
def("purchases", "Buy", "Shopping list · Purchases", "buy", "shopping", (st, R) => UI.SCREENS.find(s => s.key === "shopping").render(Object.assign({}, st, { shopTab: "purch" }), R), { cmp: "buy_list" });
})(typeof window !== "undefined" ? window : globalThis);
