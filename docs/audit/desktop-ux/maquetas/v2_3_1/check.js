#!/usr/bin/env node
/* Consistency self-check for the prototype v2.1 dataset and every rendered screen.
   Run: node check.js   (exit code 1 on any mismatch). Re-derives the numbers independently where it can.
   Sections: [unit] pure functions (Poisson tail, break-even, target coverage, chance) · [scenario] model identities per
   scenario · [render] every screen in every scenario. ALL DATA IS FICTITIOUS except the labelled historical case. */
"use strict";
const path = require("path");
globalThis.AF = require(path.join(__dirname, "assets/data.js"));
for (const f of ["ui-core.js", "screens-a.js", "screens-b.js", "screens-c.js"]) require(path.join(__dirname, "assets", f));
const AF = globalThis.AF, UI = globalThis.AFUI, CUT = AF.CUT, g = AF.fmt.g;
let fails = 0, checks = 0; const notes = [], groups = {};
let group = "misc";
const ok = (cond, msg) => { checks++; groups[group] = (groups[group] || 0) + 1; if (!cond) { fails++; console.log("FAIL", msg); } };
const eq = (a, b, msg, tol) => ok(Math.abs(a - b) <= (tol || 0), `${msg}: ${a} != ${b}`);
const net = gross => gross - Math.round(gross * CUT);

/* ---------- independent reference: Poisson tail by log-space summation (no gamma function) ---------- */
const LF = [0]; const lfact = k => { while (LF.length <= k) LF.push(LF[LF.length - 1] + Math.log(LF.length)); return LF[k]; };
function refTail(k, lam) {   // P(X >= k)
  k = Math.ceil(k); if (k <= 0) return 1; if (lam === 0) return 0;
  const lp = i => i * Math.log(lam) - lam - lfact(i);
  if (k > lam) { const m = lp(k); let s = 0; for (let i = k; ; i++) { const t = Math.exp(lp(i) - m); s += t; if (t < 1e-17 * s) break; } return Math.exp(m + Math.log(s)); }
  return 1 - refBelow(k, lam);
}
function refBelow(k, lam) {  // P(X < k)
  k = Math.ceil(k); if (k <= 0) return 0; if (lam === 0) return 1;
  const lp = i => i * Math.log(lam) - lam - lfact(i);
  if (k - 1 < lam) { const m = lp(k - 1); let s = 0; for (let i = k - 1; i >= 0; i--) { const t = Math.exp(lp(i) - m); s += t; if (t < 1e-17 * s) break; } return Math.exp(m + Math.log(s)); }
  return 1 - refTail(k, lam);
}
const close = (a, b, rel) => Math.abs(a - b) <= rel * Math.max(Math.abs(b), 1e-300) || Math.abs(a - b) < 1e-300;
// independent chance model (Help › Formulas): P(all) with the reference tail
function chance(sales, book, units, p, hours, skip) {
  let tx = 0, u = 0; sales.forEach(([q, uu, x]) => { if (q >= p) { tx += x; u += uu; } });
  if (tx < 3) return null; const ahead = book.reduce((a, [q, uu]) => a + (q < p && !(skip && q <= skip) ? uu : 0), 0);
  return refTail(Math.ceil((ahead + units) / (u / tx)), tx * hours / 24);
}
// independent break-even: smallest whole-copper price whose gross, minus a 5 % cut rounded UP, covers what is left
function refBE(toRecover, remaining) { if (toRecover <= 0) return null; let p = Math.floor(toRecover / (remaining * (1 - CUT))); if (p < 1) p = 1;
  while (remaining * p - Math.ceil(remaining * p * CUT) < toRecover) p++; return p; }

/* ======================= [unit] P-11 Poisson tail ======================= */
group = "P-11 poisson";
ok(AF.poissonTail(2000, 1000) < 1e-100, `P-11 v2 bug: poissonTail(2000, 1000) must be ~0, got ${AF.poissonTail(2000, 1000)}`);
ok(AF.poissonTail(1000, 2000) >= 1 - 1e-15 && AF.poissonBelow(1000, 2000) < 1e-100, "P-11 poissonTail(1000, 2000) ~ 1");
const cases = [[1, 0.5], [2, 1], [3, 2], [5, 5], [10, 3], [20, 25], [50, 40], [100, 100], [150, 100], [500, 520], [1000, 1000], [2000, 1000], [1000, 2000], [60, 20], [5, 60], [7, 0.01], [40000, 40500], [3, 1e-6]];
for (const [k, lam] of cases) {
  const t = AF.poissonTail(k, lam), b = AF.poissonBelow(k, lam), rt = refTail(k, lam), rb = refBelow(k, lam);
  ok(t >= 0 && t <= 1 && b >= 0 && b <= 1, `P-11 (${k}, ${lam}) in [0,1]`);
  ok(Math.abs(t + b - 1) < 1e-12, `P-11 (${k}, ${lam}) tail + below = 1`);
  const tol = k > 5000 ? 1e-7 : 1e-9;   // the reference's running sum of logs loses ~1e-9 relative beyond 10^4 terms
  if (rt < 0.5) ok(close(t, rt, tol), `P-11 (${k}, ${lam}) tail ${t} vs reference ${rt}`); else ok(close(b, rb, tol), `P-11 (${k}, ${lam}) below ${b} vs reference ${rb}`);
}
ok(close(AF.poissonTail(1, 0.5), 1 - Math.exp(-0.5), 1e-14), "P-11 small: P(X>=1 | 0.5) = 1 − e^−0.5");
ok(close(AF.poissonTail(3, 2), 1 - Math.exp(-2) * (1 + 2 + 2), 1e-13), "P-11 small: P(X>=3 | 2) closed form");
ok(AF.poissonTail(0, 5) === 1 && AF.poissonTail(-3, 5) === 1, "P-11 extreme: k <= 0 → 1");
ok(AF.poissonTail(1, 0) === 0 && AF.poissonTail(5, 0) === 0, "P-11 extreme: λ = 0 → 0");
ok(AF.poissonTail(1e6, 10) === 0 || AF.poissonTail(1e6, 10) < 1e-300, "P-11 extreme: k huge → 0");
ok(AF.poissonTail(10, 1e6) === 1, "P-11 extreme: λ huge → 1");
ok(AF.poissonTail(2.2, 3) === AF.poissonTail(3, 3), "P-11 non-integer k is rounded up");
const near0 = AF.poissonTail(60, 20); ok(near0 > 0 && near0 < 1e-10 && close(near0, refTail(60, 20), 1e-9), `P-11 near 0: ${near0}`);
const near1 = AF.poissonBelow(5, 60); ok(near1 > 0 && near1 < 1e-15 && close(near1, refBelow(5, 60), 1e-9), `P-11 near 1: complement ${near1}`);
for (const lam of [3, 40, 1000]) { let prev = 2; for (let k = 0; k <= lam * 2 + 10; k += Math.max(1, Math.round(lam / 25))) { const t = AF.poissonTail(k, lam); ok(t <= prev + 1e-15, `P-11 monotonic non-increasing in k (λ ${lam}, k ${k})`); prev = t; } }
for (const k of [3, 40, 1000]) { let prev = -1; for (let lam = 0; lam <= k * 2; lam += Math.max(0.5, k / 25)) { const t = AF.poissonTail(k, lam); ok(t >= prev - 1e-15, `P-11 monotonic non-decreasing in λ (k ${k}, λ ${lam})`); prev = t; } }
{ let prev = 2; for (let ahead = 0; ahead <= 4000; ahead += 100) { const c = AF.chanceFromInputs({ tx: 60, unitsSold: 3000, ahead, units: 500, hours: 24 }).chance; ok(c <= prev + 1e-15, `P-11 chance non-increasing in competing volume (ahead ${ahead})`); prev = c; } }

/* ======================= [unit] P-04 chance ======================= */
group = "P-04 chance";
{ const c = AF.chanceFromInputs({ tx: 20, unitsSold: 400, ahead: 300, units: 200, hours: 24 });
  ok(c.chance !== null && c.chanceSome !== null && c.chanceSome >= c.chance, "P-04 P(some) ≥ P(all) (different questions)");
  ok(c.k === Math.ceil(500 / 20) && c.kSome === Math.ceil(301 / 20), "P-04 k for all = ⌈(ahead + units) ÷ avg⌉; for some = ⌈(ahead + 1) ÷ avg⌉");
  ok(AF.chanceFromInputs({ tx: 2, unitsSold: 400, ahead: 0, units: 10, hours: 24 }).chance === null, "P-04 fewer than 3 sales → no probability (Not enough data)"); }

/* ======================= [unit] P-03 break-even ======================= */
group = "P-03 break-even";
{ const H = AF.HISTORICAL, b = AF.breakEven({ acq: H.acq, lostDep: H.lostDep, netSales: H.netSales, remaining: H.units, cut: H.cut });
  eq(H.acq, 159174, "P-03 historical Earthroot acquisition 4,302 × 37c");
  eq(b.toRecover, 167778, "P-03 historical Earthroot still to recover = 159,174c + 8,604c");
  ok(Math.abs(b.raw - 167778 / (4302 * 0.95)) < 1e-9, `P-03 historical raw break-even ${b.raw}`);
  eq(b.price, 42, "P-03 historical Earthroot break-even (report 45): 41.05c rounded UP = 42c");
  eq(b.price, H.expectedBreakEven, "P-03 historical expected value");
  ok(4302 * 42 - Math.ceil(4302 * 42 * 0.05) >= 167778 && 4302 * 41 - Math.floor(4302 * 41 * 0.05) < 167778, "P-03 42c recovers under the 5 % cut on gross; 41c does not (any rounding)"); }
ok(AF.breakEven({ acq: 10000, lostDep: 0, netSales: 12000, remaining: 10 }).status === "recovered" && AF.breakEven({ acq: 10000, lostDep: 0, netSales: 12000, remaining: 10 }).price === null, "P-03 already recovered → no (negative) price");
ok(AF.breakEven({ acq: 10000, lostDep: 0, netSales: 10000, remaining: 10 }).status === "recovered", "P-03 exactly recovered → recovered");
ok(AF.breakEven({ acq: 10000, lostDep: 500, netSales: 0, remaining: 0 }).status === "n/a", "P-03 no remaining units → not applicable");
ok(AF.breakEven({ acq: null, lostDep: 500, netSales: 0, remaining: 10 }).status === "unknown-cost" && AF.breakEven({ acq: null, lostDep: 0, netSales: 0, remaining: 10 }).price === null, "P-03 unknown cost → no break-even");
ok(AF.breakEven({ acq: 1000, lostDep: 0, netSales: 0, remaining: 10 }).price === AF.breakEven({ acq: 1000, lostDep: 0, netSales: 0, remaining: 10 }).price, "P-03 deterministic");
{ const a = AF.breakEven({ acq: 10000, lostDep: 0, netSales: 0, remaining: 100 }), b = AF.breakEven({ acq: 10000, lostDep: 400, netSales: 0, remaining: 100 });
  ok(b.price >= a.price && b.toRecover === a.toRecover + 400, "P-03 confirmed lost deposits are added once (no double count)"); }
{ const R0 = AF.rng ? null : null; let seed = 7; const rnd = () => (seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648;
  for (let i = 0; i < 300; i++) { const acq = Math.round(rnd() * 5e6), dep = Math.round(rnd() * 2e4), sales = Math.round(rnd() * 3e6), rem = 1 + Math.floor(rnd() * 5000);
    const b = AF.breakEven({ acq, lostDep: dep, netSales: sales, remaining: rem }), tr0 = acq + dep - sales;
    if (tr0 <= 0) ok(b.status === "recovered" && b.price === null, `P-03 random ${i}: recovered`);
    else { const r = refBE(tr0, rem); ok(b.price === r && b.price >= b.raw - 1e-9 && b.price > 0, `P-03 random ${i}: ${b.price} vs reference ${r}`); } } }

/* ======================= [unit] P-10 target coverage ======================= */
group = "P-10 target";
{ const base = { units: 4302, ahead: 0, tier: "fresh", grade: "B" };
  const t1 = AF.targetCoverage(Object.assign({}, base, { soldAtTarget: 0, trades: 0 }));
  ok(t1.state === "NONE" && t1.label === "No sales observed", `P-10 test 1: Earthroot 4,302 with 0 units at target → No sales observed (${t1.label})`);
  const t2 = AF.targetCoverage(Object.assign({}, base, { soldAtTarget: 49, trades: 3 }));
  ok(t2.state !== "NONE" && ["SOME", "INSUFF"].includes(t2.state), `P-10 test 2: 49 units in 3 trades → not "No sales" (${t2.label})`);
  const t3 = AF.targetCoverage(Object.assign({}, base, { soldAtTarget: 50, trades: 3 }));
  ok(!["FULL", "PART"].includes(t3.state) && !t3.ok, `P-10 test 3: 50 units in 3 trades → NOT supported for a 4,302 position (${t3.label}); v2 said "selling"`);
  const t4 = AF.targetCoverage(Object.assign({}, base, { soldAtTarget: 4302, trades: 3 }));
  ok(t4.state === "FULL" && t4.lowEvidence, `P-10 test 4: 4,302 units in 3 trades → supported for the proposed quantity, flagged low evidence (${t4.label})`);
  // justification checks around the thresholds
  ok(AF.targetCoverage(Object.assign({}, base, { soldAtTarget: 4302, trades: 3, ahead: 1000 })).state === "PART", "P-10 competing volume ahead reduces coverage to part");
  ok(AF.targetCoverage(Object.assign({}, base, { soldAtTarget: 900, trades: 2 })).state === "SOME", "P-10 1–2 trades → Some sales observed");
  ok(AF.targetCoverage(Object.assign({}, base, { soldAtTarget: 4302, trades: 30, tier: "stale" })).state === "OLD", "P-10 data > 6 h → Data out of date");
  ok(AF.targetCoverage(Object.assign({}, base, { soldAtTarget: 4302, trades: 30, tier: "unknown" })).state === "NOEV", "P-10 unknown age → Not enough evidence");
  ok(AF.targetCoverage(Object.assign({}, base, { soldAtTarget: 4302, trades: 30, grade: "C" })).state === "NOEV", "P-10 confidence C → Not enough evidence");
  // the v2 rule `sold >= min(remaining, 50)` must never mark a position supported unless the volume covers it
  for (const sold of [50, 100, 500, 1000, 4301]) ok(!AF.targetCoverage(Object.assign({}, base, { soldAtTarget: sold, trades: 10 })).ok, `P-10 ${sold} sold does not support 4,302`); }

/* ======================= [unit] P-06 tiers ======================= */
group = "P-06 tiers";
ok(AF.dataTier(8 * AF.MIN) === "fresh" && AF.dataTier(AF.H) === "fresh" && AF.dataTier(AF.H + 1) === "aging" && AF.dataTier(6 * AF.H) === "aging" && AF.dataTier(6 * AF.H + 1) === "stale" && AF.dataTier(null) === "unknown", "P-06 tier boundaries ≤1 h / 1–6 h / >6 h / unknown");

/* ======================= [scenario] model identities ======================= */
const BANNED = [[/liquidat/i, "liquidation wording"], [/immediate/i, "'immediate'"], [/Capital at work/, "'Capital at work'"], [/Result if sold now/i, "'Result if sold now'"], [/Deposits lost/, "'Deposits lost' (use 'Lost deposits')"], [/\bRealised profit\b/, "bare 'Realised profit'"], [/Sold, awaiting mail/, "old pending label"], [/Cost basis/, "'Cost basis' (use acquisition cost / capital at cost)"]];
for (const [sc] of AF.SCENARIOS) {
  const R = AF.build(sc), L = `[${sc}]`, cur = R.M.current();
  group = "scenario";
  // queue
  for (const q of R.queue) {
    eq(q.posted, R.posts.filter(p => p.entry === q.id).reduce((a, p) => a + p.units, 0), `${L} queue ${q.id} consumed only by its own posts`);
    eq(q.remaining, q.units - q.posted, `${L} queue ${q.id} remaining`);
    if (q.adv !== "SELL") ok(q.priceUsed === null && q.gross === null, `${L} queue ${q.id}: ${q.adv} must leave the price box empty and show no gold`);
    if (q.gross !== null) { eq(q.gross, q.remaining * q.priceUsed, `${L} queue ${q.id} gross`); eq(q.net, net(q.gross), `${L} queue ${q.id} net after cut`); eq(q.cut, q.gross - q.net, `${L} queue ${q.id} cut`); }
    if (q.invalid) ok(q.adv === "CHECKING" && q.priceUsed === null && !q.live, `${L} queue ${q.id} invalidated → Checking, no provisional price`);
    const here = R.inventory.filter(h => h.itemId === q.itemId).reduce((a, h) => a + h.here, 0);
    ok(q.remaining <= here, `${L} queue ${q.id} remaining ${q.remaining} ≤ units available ${here}`);
  }
  for (const h of R.inventory.filter(h => h.decision === "SELL")) { eq(h.gross, h.here * h.live.price, `${L} inv ${h.name} gross`); eq(h.net, net(h.gross), `${L} inv ${h.name} net`); }
  for (const p of R.posts) { eq(p.netC, net(p.soldC * p.price), `${L} post ${p.id} net`); ok(p.soldC + p.soldP <= p.units, `${L} post ${p.id} sold ≤ posted`); }
  const mw = R.queue.find(q => q.itemId === 4338);
  if (mw && mw.gross !== null && mw.priceUsed === 118 && mw.remaining === 200) { eq(mw.gross, 23600, `${L} Mageweave gross 2g 36s`); eq(mw.net, 22420, `${L} Mageweave net 2g 24s 20c`); }
  // positions
  for (const p of R.positions) {
    const P = `${L} pos ${p.id} ${p.name}`;
    group = "scenario";
    eq(p.bought, p.lots.reduce((a, l) => a + l.units, 0), `${P} acquired = Σ lots`);
    eq(p.costBasis, p.lots.reduce((a, l) => a + l.units * l.unitCost, 0), `${P} acquisition cost = Σ lots`);
    eq(p.soldC, p.posts.reduce((a, x) => a + x.soldC, 0), `${P} confirmed sold = Σ confirmed sales`);
    eq(p.remaining, p.bought - p.soldC - p.soldP, `${P} remaining = acquired − confirmed − pending`);
    ok(p.listed <= p.remaining, `${P} posted ≤ remaining`);
    eq(p.costSoldC + p.costSoldP + p.remainingCost, p.costBasis, `${P} FIFO split = acquisition cost`);
    // P-07 quantities: every unit once
    group = "P-07 quantities";
    const q = p.qty;
    eq(q.acquired, q.soldC + q.soldP + q.remaining, `${P} acquired = confirmed sold + pending sale + remaining`);
    eq(q.remaining, q.bags + q.bank + q.mail + q.posted, `${P} remaining = bags + bank + mail + posted`);
    eq(q.available, q.bags + q.bank + q.mail, `${P} available to post = bags + bank + mail`);
    ok([q.bags, q.bank, q.mail, q.posted, q.available].every(x => x >= 0), `${P} no negative location`);
    const inv = R.inventory.filter(h => h.pos === p.id);
    eq(inv.reduce((a, h) => a + h.units, 0), p.remaining, `${P} inventory rows = position remaining (no double count)`);
    eq(inv.reduce((a, h) => a + h.here, 0), q.available, `${P} inventory available = position available`);
    // §5 vocabulary identities
    group = "§5 results";
    eq(p.realisedTrading, p.netC - p.costSoldC, `${P} realised trading profit before lost deposits = net sales − FIFO cost`);
    eq(p.realised, p.realisedTrading - p.depLost, `${P} net realised profit = trading − lost deposits`);
    eq(p.cashFlow, p.netC + p.depReturned - p.costBasis - p.depPaid, `${P} cash flow`);
    eq(p.capitalAtCost, p.remainingCost + p.costSoldP, `${P} capital at cost = units not confirmed sold`);
    eq(p.depPaid, p.depLost + p.depHeld + p.depReturned, `${P} deposits paid = lost + recoverable + returned`);
    ok(p.realised === p.netC - p.costSoldC - p.depLost, `${P} purchase of unsold stock is not a realised loss`);
    // P-03 break-even (canonical, confirmed facts only)
    group = "P-03 break-even";
    eq(p.toRecover, p.costBasis + p.depLost - p.netC, `${P} still to recover (confirmed) excludes recoverable deposits and pending sales`);
    if (p.remaining > 0 && p.toRecover > 0) {
      ok(p.beC.status === "ok" && p.be === refBE(p.toRecover, p.remaining), `${P} break-even ${p.be} = reference ${refBE(p.toRecover, p.remaining)}`);
      ok(p.be >= p.toRecover / (p.remaining * (1 - CUT)) - 1e-9, `${P} break-even rounded up`);
      ok(p.remaining * p.be - Math.ceil(p.remaining * p.be * CUT) >= p.toRecover, `${P} break-even recovers under the cut rule`);
      if (p.be > 1) ok((p.be - 1) * p.remaining * (1 - CUT) < p.toRecover, `${P} one copper less does not recover`);
    } else if (p.remaining > 0) ok(p.beC.status === "recovered" && p.be === null, `${P} recovered → no price`);
    else ok(p.beC.status === "n/a" && p.be === null, `${P} no remaining units → not applicable`);
    if (p.remaining > 0) ok(p.beEst === null || p.be === null || p.beEst <= p.be, `${P} pending sales can only lower the ESTIMATED break-even`);
    if (p.netP) eq(p.toRecoverEst, p.toRecover - p.netP, `${P} estimate = confirmed − pending (separate figure)`);
    // exit value and P-06 / P-12
    group = "P-06/P-12 evidence";
    if (p.invalid) ok(p.exit === null && p.exitPrice === null && p.estTotal === null && !p.hist, `${P} invalidated → no provisional price`);
    if (!cur) ok(p.exit === null && p.exitQ === null && p.estTotal === null && p.scen.length === 0, `${P} ${R.tier} data → no current exit value or total`);
    if (R.tier === "stale" && p.remaining > 0 && !p.invalid) ok(p.hist && p.hist.at === R.snapshotAt && p.hist.exit > 0, `${P} stale → last historical calculation with its timestamp`);
    if (R.tier !== "stale") ok(!p.hist, `${P} no historical value outside stale data`);
    if (p.exit !== null) {
      ok(cur, `${P} exit value only with current data`);
      eq(p.exit, net(p.remaining * p.exitPrice), `${P} estimated exit value = remaining × price after cut`);
      eq(p.estTotal, p.netC + p.netP + p.exit - p.costBasis - p.depLost, `${P} estimated total result from cash`);
      eq(p.estTotal, p.realised + p.unrealised, `${P} net realised + estimated part = estimated total`);
      if (p.exitPrice >= p.be) ok(p.estTotal >= -1, `${P} exit at/above confirmed break-even → total not negative`);
      const c = chance(R.items[p.itemId].sales, R.items[p.itemId].book, p.remaining, p.exitPrice, 24);
      ok(c !== null && Math.abs(c - p.exitQ.chance) < 1e-9 && c >= R.HYP.exitMinChance, `${P} exit price has ≥ 50 % chance to sell ALL (recomputed)`);
    }
    // P-10 target status of the position
    group = "P-10 target";
    eq(p.tc.supported, Math.max(0, p.tgtSales - p.tgtAhead), `${P} coverage = sold at target − listed below`);
    if (p.tc.state === "FULL") ok(p.tc.supported >= p.remaining, `${P} supported only if volume covers the position`);
    if (p.tgtSales >= Math.min(p.remaining, 50) && p.tgtSales - p.tgtAhead < p.remaining && p.remaining) ok(p.tc.state !== "FULL", `${P} v2 '≥ min(remaining, 50)' regression`);
  }
  group = "scenario";
  eq(R.capitalAtCost, R.open.reduce((a, p) => a + p.capitalAtCost, 0), `${L} capital at cost = Σ open positions`);
  eq(R.exitTotal, R.open.filter(p => p.exit !== null).reduce((a, p) => a + p.exit, 0), `${L} estimated exit value = Σ positions`);
  eq(R.realEvents.reduce((a, e) => a + e.amount, 0), R.positions.reduce((a, p) => a + p.realised, 0), `${L} realised events = Σ positions net realised`);
  eq(R.realised30, R.positions.reduce((a, p) => a + p.realised, 0), `${L} net realised 30 d (all trades are inside 30 d)`);
  eq(R.realised30, R.trading30 - R.lost30, `${L} net realised = trading − lost deposits`);
  eq(R.netSales30, R.realEvents.filter(e => e.kind === "sale").reduce((a, e) => a + e.net, 0), `${L} net sales 30 d`);
  eq(R.grossSales30 - R.netSales30, R.realEvents.filter(e => e.kind === "sale").reduce((a, e) => a + (e.gross - e.net), 0), `${L} gross − net = AH cut`);
  eq(R.goldNow, R.goldStart + R.ledger.reduce((a, e) => a + e.amount, 0), `${L} gold now = start + Σ ledger`);
  const trading = R.ledger.filter(e => e.trading).reduce((a, e) => a + e.amount, 0);
  const sales = R.posts.reduce((a, p) => a + p.netC, 0), depRet = R.posts.reduce((a, p) => a + p.depReturned, 0), depPaid = R.posts.reduce((a, p) => a + p.dep, 0);
  const bought = R.led.lots.filter(l => l.unitCost && !l.source.startsWith("Crafted")).reduce((a, l) => a + l.units * l.unitCost, 0);
  eq(trading, sales + depRet - bought - depPaid, `${L} cash flow identity (net sales + deposits back − purchases − deposits paid)`);
  for (const p of R.posts) eq(p.dep, p.status === "expired" ? p.depLost : p.status === "active" ? p.depHeld + p.depReturned : p.depReturned, `${L} post ${p.id} deposit = returned + lost + still held`);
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
      ok(cur, `${F} chance only with current data`);
      const c = chance(R.items[f.itemId].sales, R.items[f.itemId].book, f.units, f.target, 24, f.payAtMost); ok(Math.abs(c - f.chance.chance) < 1e-9, `${F} chance recomputed from inputs (reference Poisson)`); chances.add(f.chance.chance.toFixed(4));
      eq(f.exp, Math.round(f.chance.chance * f.gain + (1 - f.chance.chance) * f.worst), `${F} expected`);
      ok(f.chance.chanceSome >= f.chance.chance, `${F} P(some) ≥ P(all)`);
    }
    if (f.state === "offered") ok(!f.reasons.length, `${F} offered has no block`);
    if (R.led.exclusions.some(e => e.itemId === f.itemId)) ok(f.state === "excluded", `${F} excluded but still listed`);
  }
  if (chances.size) ok(chances.size > 1 || R.flips.filter(f => f.chance && f.chance.chance != null).length < 2, `${L} chances are per item, not one fixed value`);
  // P-08 vendor and between-AH flips
  group = "P-08 examples";
  for (const f of R.vendorFlips) { eq(f.gain, f.units * R.items[f.itemId].vendor - f.cost, `${L} vendor flip ${f.name}: vendor pays − cost (no cut, no deposit)`); ok(f.cheap.every(([p]) => p < R.items[f.itemId].vendor), `${L} vendor flip buys only under the vendor price`); if (!cur) ok(f.state === "held", `${L} vendor flip held without current data`); }
  for (const f of R.xahFlips) { eq(f.netv, f.gross - Math.round(f.gross * 0.15), `${L} between-AH: 15 % neutral cut`); eq(f.gain, f.netv - f.cost, `${L} between-AH gain`); if (f.chance.chance !== null) ok(Math.abs(chance(AF.NEUTRAL.items[f.itemId].sales, AF.NEUTRAL.items[f.itemId].book, f.units, f.target, 24) - f.chance.chance) < 1e-9, `${L} between-AH chance recomputed`); if (!cur) ok(f.state === "held" && f.chance.chance === null, `${L} between-AH held without current data`); }
  ok(R.acc.synthetic === true, `${L} App accuracy forecasts flagged synthetic`);
  // P-06 / P-12 scenario-wide evidence rules
  group = "P-06/P-12 evidence";
  if (!cur) {
    ok(R.offered.length === 0 && R.flips.every(f => !f.chance || f.chance.chance === null || f.chance.chance === undefined), `${L} ${R.tier}: no flips, no chances`);
    ok(R.inventory.every(h => h.live === null && h.decision !== "SELL"), `${L} ${R.tier}: no current sell price or SELL`);
    ok(R.queue.every(q => q.live === null && q.adv !== "SELL" && q.priceUsed === null && q.manualChance === null), `${L} ${R.tier}: queue gives no price or action`);
    ok(R.auctions.every(a => ["NO ADVICE", "CHECKING"].includes(a.dec)), `${L} ${R.tier}: auctions get no repost/keep advice from old prices`);
    ok(R.recipes.every(r => r.profit === null && r.live === null) && R.shuffles.every(s => s.per === null), `${L} ${R.tier}: no craft profit`);
    ok(R.exitTotal === 0 && R.sellNow.length === 0, `${L} ${R.tier}: no current exit total, nothing to sell`);
    ok(R.inventory.filter(h => h.here && h.source !== "For crafting" && h.decision !== "CHECKING").every(h => h.decision === "NO ADVICE"), `${L} ${R.tier}: inventory says NO ADVICE`);
  } else ok(R.inventory.every(h => h.hist === null) && R.exitHistTotal === null, `${L} ${R.tier}: nothing marked historical`);
  if (R.tier === "stale") eq(R.exitHistTotal, R.open.reduce((a, p) => a + (p.hist ? p.hist.exit : 0), 0), `${L} historical exit total = Σ positions`);
  if (sc === "unknown") ok(R.offered.length === 0, `${L} unknown data age → no flips`);
  if (sc === "old") { ok(R.offered.length === 0, `${L} data > 6 h → no flips offered`); const e = R.open.find(p => p.itemId === 2449);
    ok(e.exitPrice === null && e.exit === null && e.hist && e.hist.price === 38, `${L} P-12: Earthroot 38c only as last historical calculation`); }
  if (sc === "aging") ok(R.tier === "aging" && R.open.some(p => p.exit !== null), `${L} 1–6 h: estimates kept, with age`);
  if (sc === "blocked") ok(R.offered.length === 0, `${L} blocked → nothing offered`);

  /* ---- rendered screens ---- */
  group = "render";
  const base = { theme: "dark", w: 1920, h: 1032, sel: {}, dev: false, scheme: "new", item: 2449, z: 100, r: "1920x1080" };
  for (const s of UI.SCREENS) {
    const RR = s.force ? AF.build(s.force) : R;
    for (const item of s.key === "item" ? [2449, 3358, 8836, 4338] : [2449]) {
      const out = s.render(Object.assign({}, base, { item }), RR);
      const html = UI.win(base, RR, { dest: s.dest, sub: s.sub, content: out.content, modal: out.modal, badge: out.badge });
      const text = html.replace(/<[^>]*>/g, " ");
      const S = `${L} screen ${s.key}${s.key === "item" ? "/" + item : ""}`;
      ok(!/undefined|NaN|Infinity|\[object/.test(text), `${S} has undefined/NaN text`);
      ok(html.includes("FICTITIOUS DATA"), `${S} marked fictitious`);
      for (const [re, what] of BANNED) ok(!re.test(text), `${S} uses ${what}`);
      (html.match(/<tr[^>]*>(?:(?!<\/tr>).)*<\/tr>/gs) || []).filter(r => /class="v wait"/.test(r)).forEach(r => ok(!/data-sell/.test(r), `${S} WAIT row offers a sell/queue button`));
      (html.match(/<div class="banner[^"]*">(?:(?!<\/div>).)*<\/div>/gs) || []).filter(r => />WAIT</.test(r)).forEach(r => ok(!/class="btn p"[^>]*data-sell/.test(r), `${S} WAIT banner next to a primary sell action`));
      html.split(/<div class="card"|<section class="card/).filter(c => /class="v wait"|>WAIT</.test(c)).forEach(c => ok(!/class="btn p"[^>]*data-sell/.test(c), `${S} WAIT card with a primary sell action`));
      (html.match(/<tr[^>]*>(?:(?!<\/tr>).)*HELD BACK(?:(?!<\/tr>).)*<\/tr>/gs) || []).forEach(row => ok(!/class="(pos|neg)">[+−]?\d/.test(row), `${S} held-back row shows a gain`));
      // P-05: exceptions are secondary, deliberate, logged as user intervention, never a recommendation
      (html.match(/<div class="exception">(?:(?!<\/div><\/div>).)*<\/div><\/div>/gs) || []).forEach(x => { group = "P-05 exceptions"; ok(!/class="btn p"/.test(x) && /user intervention/.test(x) && /not the app's/.test(x) && /data-act="exception"/.test(x), `${S} manual exception is secondary, deliberate and logged`); group = "render"; });
      // P-06 / P-12: with stale data no current exit value is printed outside a "last calc." marker
      if (RR.tier === "stale") { group = "P-06/P-12 evidence";
        const outside = html.replace(/<span class="hist"[^>]*>(?:(?!<\/small><\/span>).)*<\/small><\/span>/gs, "");
        if (["today", "positions", "overview", "item", "state_old"].includes(s.key)) for (const p of RR.open.filter(p => p.hist)) { ok(!outside.includes(">" + g(p.hist.exit) + "<") && !outside.includes(" " + g(p.hist.exit) + " "), `${S} stale exit value of ${p.name} shown as current`); }
        ok(!/All [\d,]+ sell in 24 h at/.test(text), `${S} stale data shows a current sell price`);
        group = "render"; }
      if (RR.tier === "unknown") { group = "P-06/P-12 evidence"; ok(!/All [\d,]+ sell in 24 h at/.test(text) && !/P\(sell all/.test(text), `${S} unknown age shows a probability or sell price`); group = "render"; }
      if (s.key === "today") { ok(!/<button[^>]*>Accept/.test(out.content), `${S} Today must not duplicate Flips (no Accept)`); ok(!/class="v buy"/.test(out.content), `${S} Today must not list flips`);
        ok(out.content.includes(g(RR.capitalAtCost)) && out.content.includes(g(RR.goldNow)), `${S} Today KPIs equal the source totals`);
        if (RR.tier === "stale") ok(/Estimated exit value — 24 h[\s\S]*last calc\./.test(out.content), `${S} Today exit KPI is historical`);
        if (RR.tier === "aging") ok(/Market data (is )?2 h 30 min old/.test(out.content), `${S} aging: visible warning with age`); }
      if (s.key === "positions" && RR.open.length) { ok(out.content.includes(g(RR.capitalAtCost)), `${S} Positions capital equals Today's`);
        group = "P-07 quantities"; ok(/Available to post/.test(out.content) && /Pending sale/.test(out.content) && /Total remaining/.test(out.content), `${S} panel distinguishes quantities`); group = "render"; }
      if (s.key === "item" && item === 2449 && RR.open.find(p => p.itemId === 2449)) { group = "P-07 quantities"; const pe = RR.open.find(p => p.itemId === 2449);
        ok(text.includes(`Quantity used on this sheet: ${AF.fmt.n(pe.qty.available)} units`) && text.includes(`position total ${AF.fmt.n(pe.remaining)} remaining`), `${S} item sheet says which quantity it uses and links the position`); group = "render"; }
      if (["overview", "lab_accuracy"].includes(s.key)) { group = "P-08 examples"; ok(/SYNTHETIC/.test(html), `${S} App accuracy labelled synthetic`); group = "render"; }
      if (s.key === "advanced") { group = "P-08 examples"; ok(/not modelled/.test(html) && /simulated/.test(html), `${S} presets say what is simulated`); group = "render"; }
      if (/P\(sell all/.test(text)) { group = "P-04 chance"; ok(/prototype-only simulation/.test(text), `${S} Poisson model labelled prototype-only`); group = "render"; }
    }
  }
}
/* ---- §5 pending sales reconcile on confirmation without double counting ---- */
group = "§5 results";
{ const A = AF.build("partialSell"), B = AF.build("partialSell", { confirmPending: true });
  ok(A.pendingConfirm > 0 && B.pendingConfirm === 0, "§5 partialSell has pending sales; confirmation clears them");
  for (const pa of A.positions) { const pb = B.positions.find(x => x.id === pa.id); const P = `§5 ${pa.name}`;
    eq(pb.netC, pa.netC + pa.netP, `${P} net sales after confirmation = confirmed + pending (once)`);
    eq(pb.realised, pa.realised + pa.netP - pa.costSoldP, `${P} pending moves into net realised once`);
    eq(pb.toRecover, pa.toRecover - pa.netP, `${P} confirmed still-to-recover drops only on confirmation`);
    eq(pb.capitalAtCost, pa.capitalAtCost - pa.costSoldP, `${P} capital at cost drops only on confirmation`);
    if (pa.netP) ok(pb.be === pa.beEst || (pb.be === null && pa.beEst === null), `${P} new break-even = previous estimate`);
    if (pa.estTotal !== null) eq(pb.estTotal, pa.estTotal, `${P} estimated total result unchanged (no double counting)`); } }
/* ---- P-05 exception dialog ---- */
group = "P-05 exceptions";
{ const h = UI.exceptionModal("manual price 1s 46c for 1,206 Earthroot (entry Q4)"); ok(/not a recommendation/.test(h) && /user intervention/.test(h) && /id="excgo" disabled|<button id="excgo"[^>]*disabled/.test(h.replace(/class="[^"]*" /, "")) && /data-enable="excgo"/.test(h), "P-05 exception needs an explicit confirmation and is logged as user intervention"); }
// preset diff equals separate builds
group = "misc";
for (const to of ["careful", "bold"]) { const d = AF.presetDiff("recent", "normal", to); eq(d.offB.length, AF.build("recent", { preset: to }).offered.length, `preset diff normal→${to} offered count`); }
const RD = AF.build("recent"), er = RD.positions.find(p => p.itemId === 2449), HB = AF.breakEven({ acq: AF.HISTORICAL.acq, lostDep: AF.HISTORICAL.lostDep, netSales: 0, remaining: AF.HISTORICAL.units });
console.log(`Example: Mageweave queue ${g(RD.queue[0].gross)} gross → ${g(RD.queue[0].net)} after cut.`);
console.log(`Break-even: historical Earthroot (report 45, real) ${HB.raw.toFixed(4)}c → ${HB.price}c · fictitious prototype Earthroot ${er.beC.raw.toFixed(4)}c → ${er.be}c.`);
console.log(`P-11: poissonTail(2000, 1000) = ${AF.poissonTail(2000, 1000).toExponential(3)} (v2 returned 1).`);
console.log(`Flip P(all) (recent): ${RD.flips.filter(f => f.chance && f.chance.chance != null).map(f => f.name + " " + AF.fmt.pct(f.chance.chance)).join(", ")}`);
console.log("Checks by group: " + Object.entries(groups).map(([k, v]) => `${k} ${v}`).join(" · "));
console.log(`${checks} checks, ${fails} failures, ${AF.SCENARIOS.length} scenarios, ${UI.SCREENS.length} screens rendered per scenario.`);
process.exit(fails ? 1 : 0);
