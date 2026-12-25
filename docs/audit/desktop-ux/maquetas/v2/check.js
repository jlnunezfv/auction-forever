#!/usr/bin/env node
/* Consistency self-check for the prototype dataset and every rendered screen.
   Run: node check.js   (exit code 1 on any mismatch). Re-derives the numbers independently where it can. */
"use strict";
const path = require("path");
globalThis.AF = require(path.join(__dirname, "assets/data.js"));
for (const f of ["ui-core.js", "screens-a.js", "screens-b.js", "screens-c.js"]) require(path.join(__dirname, "assets", f));
const AF = globalThis.AF, UI = globalThis.AFUI, CUT = AF.CUT;
let fails = 0, checks = 0; const notes = [];
const ok = (cond, msg) => { checks++; if (!cond) { fails++; console.log("FAIL", msg); } };
const eq = (a, b, msg, tol) => ok(Math.abs(a - b) <= (tol || 0), `${msg}: ${a} != ${b}`);
const net = gross => gross - Math.round(gross * CUT);
// independent re-implementation of the chance model (Help › Formulas)
function chance(items, id, units, p, hours, skip) {
  const it = items[id]; let tx = 0, u = 0; it.sales.forEach(([q, uu, x]) => { if (q >= p) { tx += x; u += uu; } });
  if (tx < 3) return null; const ahead = it.book.reduce((a, [q, uu]) => a + (q < p && !(skip && q <= skip) ? uu : 0), 0);
  const k = Math.ceil((ahead + units) / (u / tx)), lam = tx * hours / 24; let term = Math.exp(-lam), cdf = term; for (let i = 1; i < k; i++) { term *= lam / i; cdf += term; } return k <= 0 ? 1 : Math.max(0, 1 - cdf);
}

for (const [sc] of AF.SCENARIOS) {
  const R = AF.build(sc), L = `[${sc}]`;
  // gross vs net after cut
  for (const q of R.queue) {
    eq(q.posted, R.posts.filter(p => p.entry === q.id).reduce((a, p) => a + p.units, 0), `${L} queue ${q.id} consumed only by its own posts`);
    eq(q.remaining, q.units - q.posted, `${L} queue ${q.id} remaining`);
    if (q.adv !== "SELL") ok(q.priceUsed === null && q.gross === null, `${L} queue ${q.id}: ${q.adv} must leave the price box empty and show no gold`);
    if (q.gross !== null) { eq(q.gross, q.remaining * q.priceUsed, `${L} queue ${q.id} gross`); eq(q.net, net(q.gross), `${L} queue ${q.id} net after cut`); eq(q.cut, q.gross - q.net, `${L} queue ${q.id} cut`); }
    if (q.invalid) ok(q.adv === "CHECKING" && q.priceUsed === null && !q.live, `${L} queue ${q.id} invalidated → Checking, no provisional price`);
    const here = R.inventory.filter(h => h.itemId === q.itemId).reduce((a, h) => a + h.here, 0);
    ok(q.remaining <= here, `${L} queue ${q.id} remaining ${q.remaining} ≤ units held and not listed ${here}`);
  }
  for (const h of R.inventory.filter(h => h.decision === "SELL")) { eq(h.gross, h.here * h.live.price, `${L} inv ${h.name} gross`); eq(h.net, net(h.gross), `${L} inv ${h.name} net`); }
  for (const p of R.posts) { eq(p.netC, net(p.soldC * p.price), `${L} post ${p.id} net`); ok(p.soldC + p.soldP <= p.units, `${L} post ${p.id} sold ≤ posted`); }
  // advisor issue 1: 200 Mageweave at 1s 18c = 2g 36s gross, 2g 24s 20c after cut
  const mw = R.queue.find(q => q.itemId === 4338);
  if (mw && mw.gross !== null && mw.priceUsed === 118 && mw.remaining === 200) { eq(mw.gross, 23600, `${L} Mageweave gross 2g 36s`); eq(mw.net, 22420, `${L} Mageweave net 2g 24s 20c`); }
  // positions
  for (const p of R.positions) {
    const P = `${L} pos ${p.id} ${p.name}`;
    eq(p.bought, p.lots.reduce((a, l) => a + l.units, 0), `${P} bought = Σ lots`);
    eq(p.costBasis, p.lots.reduce((a, l) => a + l.units * l.unitCost, 0), `${P} cost basis = Σ lots`);
    eq(p.soldC, p.posts.reduce((a, x) => a + x.soldC, 0), `${P} sold = Σ confirmed sales`);
    eq(p.remaining, p.bought - p.soldC - p.soldP, `${P} held = bought − sold − unconfirmed`);
    ok(p.listed <= p.remaining, `${P} listed ≤ held`);
    eq(p.costSoldC + p.costSoldP + p.remainingCost, p.costBasis, `${P} FIFO split = cost basis`);
    eq(p.realised, p.netC - p.costSoldC - p.depLost, `${P} realised from confirmed sales only`);
    eq(p.pending, p.costBasis + p.depLost - p.netC, `${P} pending = invested − recovered`);
    eq(p.toRecover, p.pending - p.netP, `${P} still to recover`);
    if (p.remaining > 0) {
      eq(p.be * p.remaining * (1 - CUT), p.toRecover, `${P} break-even × held × (1 − cut) = still to recover`, 1e-6);
      if (p.soldC === 0 && p.soldP === 0) {
        eq(p.be, (p.costBasis / p.bought + p.depLost / p.bought) / (1 - CUT), `${P} break-even = cost/(1−cut) + deposits/(1−cut) per unit`, 1e-9);
        const brief = p.costBasis / p.bought / (1 - CUT) + p.depLost / p.bought;
        if (Math.abs(brief - p.be) > 0.005) notes.push(`${P}: brief's literal formula cost/(1−cut)+deposits/unit = ${brief.toFixed(4)}c vs ${p.be.toFixed(4)}c (deposits also need the cut grossed up)`);
      }
    } else ok(p.be === null, `${P} no break-even without held units`);
    if (p.invalid) ok(p.liq === null && p.liqPrice === null && p.estTotal === null, `${P} invalidated → no provisional price`);
    if (p.liq !== null) {
      eq(p.liq, net(p.remaining * p.liqPrice), `${P} liquidation = held × price after cut`);
      eq(p.estTotal, p.liq - p.toRecover, `${P} result if sold now = liquidation − still to recover`);
      eq(p.estTotal, p.realised + p.unrealised, `${P} realised + unrealised = estimated total`);
      eq(p.estTotal, p.netC + p.netP + p.liq - p.costBasis - p.depLost, `${P} estimated total from cash`);
      if (Math.abs(p.estTotal) > 2) ok((p.liqPrice >= p.be) === (p.estTotal >= 0), `${P} liquidation price vs break-even agrees with result sign`);
      const c = chance(R.items, p.itemId, p.remaining, p.liqPrice, 24); ok(c !== null && Math.abs(c - p.liqQ.chance) < 1e-12 && c >= 0.5, `${P} liquidation price has ≥ 50 % chance (recomputed)`);
    }
  }
  eq(R.capitalAtWork, R.open.reduce((a, p) => a + p.remainingCost, 0), `${L} capital at work = Σ open positions`);
  eq(R.liqTotal, R.open.filter(p => p.liq !== null).reduce((a, p) => a + p.liq, 0), `${L} liquidation total = Σ positions`);
  eq(R.realEvents.reduce((a, e) => a + e.amount, 0), R.positions.reduce((a, p) => a + p.realised, 0), `${L} realised events = Σ positions realised`);
  eq(R.realised30, R.positions.reduce((a, p) => a + p.realised, 0), `${L} realised 30 d (all trades are inside 30 d)`);
  // gold ledger and cash flow
  eq(R.goldNow, R.goldStart + R.ledger.reduce((a, e) => a + e.amount, 0), `${L} gold now = start + Σ ledger`);
  const trading = R.ledger.filter(e => e.trading).reduce((a, e) => a + e.amount, 0);
  const sales = R.posts.reduce((a, p) => a + p.netC, 0), depRet = R.posts.reduce((a, p) => a + p.depReturned, 0), depPaid = R.posts.reduce((a, p) => a + p.dep, 0);
  const bought = R.led.lots.filter(l => l.unitCost && !l.source.startsWith("Crafted")).reduce((a, l) => a + l.units * l.unitCost, 0);
  eq(trading, sales + depRet - bought - depPaid, `${L} cash flow identity (sales + deposits back − purchases − deposits paid)`);
  for (const p of R.posts) eq(p.dep, p.status === "expired" ? p.depLost : p.status === "active" ? p.depHeld + p.depReturned : p.depReturned, `${L} post ${p.id} deposit = returned + lost + still held`, p.status === "sold" ? 0 : 0);
  // shopping list and partial buys
  for (const s of R.shopping) {
    ok(s.bought <= s.authorised, `${L} shop ${s.id} bought ≤ authorised`); eq(s.remaining, s.authorised - s.bought, `${L} shop ${s.id} remaining`); eq(s.maxSpend, s.remaining * s.payAtMost, `${L} shop ${s.id} max spend`);
    if (s.boughtLots) { const lots = R.led.lots.filter(l => l.fromShop === s.id); eq(lots.reduce((a, l) => a + l.units, 0), s.bought, `${L} shop ${s.id} purchases became lots`); }
    if (s.kind === "flip" && !s._ok) eq(s.authorised, s.bought, `${L} shop ${s.id} held at export → nothing more authorised`);
  }
  eq(R.shopMaxSpend, R.shopping.reduce((a, s) => a + s.maxSpend, 0), `${L} shopping total`);
  // flips
  const chances = new Set();
  for (const f of R.flips) {
    const F = `${L} flip ${f.name}`;
    ok(f.units <= f.avail, `${F} units ≤ available`);
    let left = f.units, cost = 0; for (const [p, u] of R.items[f.itemId].book.filter(([p]) => p <= f.payAtMost)) { const k = Math.min(left, u); cost += k * p; left -= k; }
    eq(f.cost, cost, `${F} cost cheapest-first`); eq(f.netIfSold, net(f.units * f.target), `${F} net if sold`); eq(f.gain, f.netIfSold - f.cost, `${F} gain after cut`);
    if (f.chance && f.chance.chance !== null && f.chance.chance !== undefined) {
      const c = chance(R.items, f.itemId, f.units, f.target, 24, f.payAtMost); ok(Math.abs(c - f.chance.chance) < 1e-12, `${F} chance recomputed from inputs`); chances.add(f.chance.chance.toFixed(4));
      eq(f.exp, Math.round(f.chance.chance * f.gain + (1 - f.chance.chance) * f.worst), `${F} expected`);
    }
    if (f.state === "offered") ok(!f.reasons.length, `${F} offered has no block`);
    if (R.led.exclusions.some(e => e.itemId === f.itemId)) ok(f.state === "excluded", `${F} excluded but still listed`);
  }
  if (chances.size) ok(chances.size > 1 || R.flips.filter(f => f.chance && f.chance.chance != null).length < 2, `${L} chances are per item, not one fixed value`);
  if (sc === "unknown") ok(R.flips.every(f => !f.chance || f.chance.chance === null || f.chance.chance === undefined) && R.offered.length === 0, `${L} unknown data age → no chances, no flips`);
  if (sc === "old") ok(R.offered.length === 0, `${L} data > 6 h → no flips offered`);
  if (sc === "blocked") ok(R.offered.length === 0, `${L} blocked → nothing offered`);

  /* ---- rendered screens ---- */
  const base = { theme: "dark", w: 1920, h: 1032, sel: {}, dev: false, scheme: "new", item: 2449 };
  for (const s of UI.SCREENS) {
    const RR = s.force ? AF.build(s.force) : R;
    for (const item of s.key === "item" ? [2449, 3358, 8836, 4338] : [2449]) {
      const out = s.render(Object.assign({}, base, { item }), RR);
      const html = UI.win(base, RR, { dest: s.dest, sub: s.sub, content: out.content, modal: out.modal, badge: out.badge });
      const S = `${L} screen ${s.key}${s.key === "item" ? "/" + item : ""}`;
      ok(!/undefined|NaN|Infinity|\[object/.test(html.replace(/<[^>]*>/g, " ")), `${S} has undefined/NaN text`);
      ok(html.includes("FICTITIOUS DATA"), `${S} marked fictitious`);
      // WAIT never next to a primary action that sells/queues the item
      (html.match(/<tr[^>]*>(?:(?!<\/tr>).)*<\/tr>/gs) || []).filter(r => /class="v wait"/.test(r)).forEach(r => ok(!/data-sell/.test(r), `${S} WAIT row offers a sell/queue button`));
      (html.match(/<div class="banner[^"]*">(?:(?!<\/div>).)*<\/div>/gs) || []).filter(r => />WAIT</.test(r)).forEach(r => ok(!/class="btn p"[^>]*data-sell/.test(r), `${S} WAIT banner next to a primary sell action`));
      html.split(/<div class="card"|<section class="card/).filter(c => /class="v wait"|>WAIT</.test(c)).forEach(c => ok(!/class="btn p"[^>]*data-sell/.test(c), `${S} WAIT card with a primary sell action`));
      // held-back rows never show gold
      (html.match(/<tr[^>]*>(?:(?!<\/tr>).)*HELD BACK(?:(?!<\/tr>).)*<\/tr>/gs) || []).forEach(row => ok(!/class="(pos|neg)">[+−]?\d/.test(row), `${S} held-back row shows a gain`));
      if (s.key === "today") { ok(!/<button[^>]*>Accept/.test(out.content), `${S} Today must not duplicate Flips (no Accept)`); ok(!/class="v buy"/.test(out.content), `${S} Today must not list flips`);
        ok(out.content.includes(AF.fmt.g(RR.capitalAtWork)) && out.content.includes(AF.fmt.g(RR.goldNow)), `${S} Today KPIs equal the source totals`); }
      if (s.key === "positions" && RR.open.length) ok(out.content.includes(AF.fmt.g(RR.capitalAtWork)), `${S} Positions capital equals Today's`);
    }
  }
}
// preset diff equals separate builds
for (const to of ["careful", "bold"]) { const d = AF.presetDiff("recent", "normal", to); eq(d.offB.length, AF.build("recent", { preset: to }).offered.length, `preset diff normal→${to} offered count`); }
const RD = AF.build("recent"); console.log(`Example: Mageweave queue ${AF.fmt.g(RD.queue[0].gross)} gross → ${AF.fmt.g(RD.queue[0].net)} after cut; Earthroot break-even ${RD.positions.find(p => p.itemId === 2449).be.toFixed(3)}c.`);
console.log(`Flip chances (recent): ${RD.flips.filter(f => f.chance && f.chance.chance != null).map(f => f.name + " " + AF.fmt.pct(f.chance.chance)).join(", ")}`);
[...new Set(notes.map(x => x.replace(/^\[\w+\] /, "")))].slice(0, 6).forEach(n => console.log("NOTE", n));
console.log(`${checks} checks, ${fails} failures, ${AF.SCENARIOS.length} scenarios, ${UI.SCREENS.length} screens rendered per scenario.`);
process.exit(fails ? 1 : 0);
