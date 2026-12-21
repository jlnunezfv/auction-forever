/* Auction Forever – UX prototype v2 – ONE fictitious dataset + the model that derives every number.
   ALL DATA IS FICTITIOUS. Money is integer copper (1g = 100s = 10000c). Nothing on any screen is typed by hand:
   screens call AF.build(scenario) and print what it returns. node check.js re-derives and asserts it. */
(function (root) {
"use strict";
const CUT = 0.05;                                   // auction house cut on the sale price
const DEP_RATE = { 12: 0.15, 24: 0.30, 48: 0.60 };  // deposit = vendor price x rate, per unit (fictitious model)
const NOW = Date.UTC(2026, 11, 20, 14, 10);          // Sunday 20 Dec 2026 14:10 (shown as local time)
const H = 3600e3, D = 24 * H, MIN = 60e3;
const t = (d, h, m) => Date.UTC(2026, 11, d, h, m || 0);

/* ---------------- formatting ---------------- */
function g(c, o) {
  if (c === null || c === undefined || Number.isNaN(c)) return "—";
  c = Math.round(c); const neg = c < 0; c = Math.abs(c);
  const G = Math.floor(c / 10000), S = Math.floor((c % 10000) / 100), C = c % 100;
  let s = G ? `${G.toLocaleString("en")}g ${String(S).padStart(2, "0")}s ${String(C).padStart(2, "0")}c`
            : S ? `${S}s ${String(C).padStart(2, "0")}c` : `${C}c`;
  const sign = neg ? "−" : (o && o.sign && c > 0 ? "+" : "");
  return sign + s;
}
const n = x => (x === null || x === undefined) ? "—" : Math.round(x).toLocaleString("en");
function pct(x, dp) { if (x === null || x === undefined) return "—"; const v = x * 100;
  if (dp === undefined) { if (v > 99 && v < 100) return "> 99 %"; if (v < 1 && v > 0) return "< 1 %"; }
  return (dp ? v.toFixed(dp) : Math.round(v)) + " %"; }
function age(ms) { if (ms === null || ms === undefined) return "age unknown"; const m = Math.round(ms / MIN);
  if (m < 60) return m + " min"; if (m < 48 * 60) { const h = Math.floor(m / 60), r = m % 60; return h + " h" + (r ? " " + r + " min" : ""); }
  return Math.round(m / 1440) + " d"; }
function clock(ts) { const d = new Date(ts); return String(d.getUTCHours()).padStart(2, "0") + ":" + String(d.getUTCMinutes()).padStart(2, "0"); }
function day(ts) { const d = new Date(ts); return String(d.getUTCDate()).padStart(2, "0") + "-" + String(d.getUTCMonth() + 1).padStart(2, "0"); }
function when(ts) { return day(ts) + " " + clock(ts); }

/* ---------------- evidence tiers (P-06) ----------------
   Age of the market snapshot the estimates were computed from. NOT the 24 h window of sales the model reads.
   fresh  <= 1 h : normal · aging 1–6 h : shown with age + visible warning · stale > 6 h : market-sensitive estimates
   become "last historical calculation" (timestamped, never a current price or action) · unknown : no automatic economic advice. */
function dataTier(ageMs) { if (ageMs === null || ageMs === undefined) return "unknown"; if (ageMs <= H) return "fresh"; if (ageMs <= 6 * H) return "aging"; return "stale"; }
/* Thresholds that are DESIGN HYPOTHESES of this prototype (not validated, not production values). Shown as such in the UI. */
const HYP = { exitMinChance: 0.5, exitHorizon: 24, targetMinTrades: 3, targetPartShare: 0.25, scenarios: [["Fast", 2], ["Balanced", 24], ["Patient", 48]] };

/* ---------------- deterministic PRNG (large inventory, forecasts) ---------------- */
function rng(seed) { let s = seed >>> 0; return () => { s = (s * 1664525 + 1013904223) >>> 0; return s / 4294967296; }; }

/* ---------------- base inputs ---------------- */
// sales: last 24 h of observed sales [price, units, transactions]; book: listings of OTHER sellers now [price, units]
function baseItems() {
  return {
    8836:  { name: "Arthas' Tears", cat: "Herb", vendor: 30, hist: 30, fair: 268, sd: 22, trend: 0.02,
             sales: [[245, 300, 11], [255, 700, 25], [262, 800, 27], [266, 900, 31], [272, 600, 21], [285, 250, 8]],
             book: [[175, 60], [182, 160], [249, 140], [256, 420], [262, 700], [268, 500], [275, 600]] },
    11176: { name: "Vision Dust", cat: "Enchanting", vendor: 100, hist: 30, fair: 520, sd: 33, trend: -0.01,
             sales: [[470, 40, 4], [495, 60, 6], [510, 120, 8], [520, 100, 7], [535, 60, 3]],
             book: [[405, 25], [412, 35], [480, 60], [498, 90], [515, 120], [530, 80]] },
    3820:  { name: "Stranglekelp", cat: "Herb", vendor: 10, hist: 21, fair: 118, sd: 6, trend: 0.00,
             sales: [[100, 500, 22], [108, 700, 30], [113, 600, 24], [118, 500, 20], [124, 200, 7]],
             book: [[96, 180], [99, 120], [107, 300], [111, 600], [116, 400], [121, 300]] },
    2449:  { name: "Earthroot", cat: "Herb", vendor: 5, hist: 30, fair: 92, sd: 9, trend: -0.31,
             sales: [[36, 4000, 62], [38, 3500, 54], [40, 3000, 41], [43, 2000, 25], [50, 600, 7], [60, 200, 2]],
             book: [[35, 800], [37, 2500], [39, 3000], [42, 4000], [45, 5000], [55, 6000]] },
    3355:  { name: "Wild Steelbloom", cat: "Herb", vendor: 20, hist: 30, fair: 104, sd: 7, trend: -0.18,
             sales: [[70, 400, 14], [76, 350, 12], [82, 200, 7], [90, 80, 3]],
             book: [[61, 300], [66, 200], [72, 500], [78, 400], [85, 300]] },
    4306:  { name: "Silk Cloth", cat: "Cloth", vendor: 37, hist: 4, fair: 71, sd: 5, trend: 0.01,
             sales: [[64, 300, 9], [68, 260, 8], [71, 200, 6], [74, 80, 2]],
             book: [[52, 240], [55, 160], [66, 400], [69, 300], [72, 300]] },
    2452:  { name: "Swiftthistle", cat: "Herb", vendor: 15, hist: 30, fair: 64, sd: 4, trend: 0.0,
             sales: [[58, 300, 12], [62, 400, 15], [65, 300, 11], [68, 100, 4]],
             book: [[44, 80], [47, 60], [60, 300], [63, 200], [66, 200]] },
    4338:  { name: "Mageweave Cloth", cat: "Cloth", vendor: 25, hist: 30, fair: 121, sd: 6, trend: 0.0,
             sales: [[112, 400, 16], [116, 520, 21], [118, 700, 28], [121, 520, 20], [126, 200, 7]],
             book: [[115, 500], [117, 400], [119, 520], [122, 600], [128, 400]] },
    3821:  { name: "Goldthorn", cat: "Herb", vendor: 15, hist: 30, fair: 80, sd: 5, trend: 0.01,
             sales: [[72, 300, 12], [76, 500, 19], [78, 450, 17], [81, 300, 11], [86, 120, 4]],
             book: [[74, 150], [77, 300], [79, 400], [82, 300], [88, 200]] },
    4304:  { name: "Thick Leather", cat: "Leather", vendor: 50, hist: 30, fair: 128, sd: 8, trend: 0.01,
             sales: [[118, 150, 9], [124, 220, 13], [129, 120, 10], [134, 90, 5]],
             book: [[120, 60], [126, 140], [131, 200], [137, 150]] },
    3818:  { name: "Fadeleaf", cat: "Herb", vendor: 15, hist: 30, fair: 30, sd: 3, trend: 0.0,
             sales: [[27, 300, 12], [29, 400, 15], [31, 300, 10]], book: [[28, 200], [30, 300], [33, 300]] },
    8949:  { name: "Elixir of Agility", cat: "Potion", vendor: 100, hist: 30, fair: 410, sd: 30, trend: -0.02,
             sales: [[380, 12, 5], [395, 18, 7], [405, 14, 5], [420, 6, 2]], book: [[390, 10], [399, 12], [415, 20], [440, 15]] },
    1710:  { name: "Greater Healing Potion", cat: "Potion", vendor: 100, hist: 30, fair: 102, sd: 6, trend: 0.0,
             sales: [[96, 60, 14], [100, 80, 18], [104, 50, 11], [108, 20, 4]], book: [[99, 40], [101, 80], [106, 120]] },
    3825:  { name: "Elixir of Fortitude", cat: "Potion", vendor: 110, hist: 30, fair: 220, sd: 14, trend: -0.03,
             sales: [[205, 6, 3], [215, 6, 2], [225, 3, 1]], book: [[210, 8], [219, 10], [230, 12]] },
    3358:  { name: "Khadgar's Whisker", cat: "Herb", vendor: 30, hist: 30, fair: 112, sd: 7, trend: 0.0,
             sales: [[104, 200, 8], [110, 300, 11], [114, 200, 7]], book: [[108, 100], [112, 300], [118, 200]] },
    3858:  { name: "Mithril Ore", cat: "Ore", vendor: 25, hist: 30, fair: 245, sd: 15, trend: 0.03,
             sales: [[230, 300, 15], [242, 400, 18], [250, 300, 13], [260, 100, 4]], book: [[236, 200], [244, 300], [252, 300]] },
    3860:  { name: "Mithril Bar", cat: "Bar", vendor: 100, hist: 30, fair: 300, sd: 18, trend: 0.02,
             sales: [[285, 200, 10], [298, 260, 12], [306, 150, 6]], book: [[290, 100], [299, 200], [310, 200]] },
    2772:  { name: "Iron Ore", cat: "Ore", vendor: 15, hist: 30, fair: 98, sd: 6, trend: 0.0,
             sales: [[90, 300, 13], [96, 300, 12], [101, 200, 7]], book: [[93, 200], [97, 300], [103, 200]] },
    3575:  { name: "Iron Bar", cat: "Bar", vendor: 50, hist: 30, fair: 110, sd: 7, trend: 0.0,
             sales: [[103, 200, 9], [108, 250, 10], [113, 100, 4]], book: [[105, 150], [109, 200], [115, 200]] },
    5637:  { name: "Large Fang", cat: "Trade goods", vendor: 250, hist: 30, fair: 380, sd: 30, trend: 0.0,
             sales: [[360, 40, 8], [380, 60, 12], [395, 30, 6]], book: [[180, 12], [240, 5], [372, 30], [390, 40]] },
    3371:  { name: "Leaded Vial", cat: "Vendor", vendor: 10, vendorBuy: 32, hist: 0, fair: 32, sd: 0, trend: 0, sales: [], book: [] },
    13468: { name: "Black Lotus", cat: "Herb", vendor: 1000, hist: 30, fair: 415000, sd: 20000, trend: 0.0,
             sales: [[395000, 2, 2], [410000, 3, 3], [420000, 1, 1]], book: [[380000, 1], [399000, 2], [425000, 3]] },
    12363: { name: "Arcane Crystal", cat: "Gem", vendor: 2000, hist: 30, fair: 121000, sd: 6000, trend: 0.04,
             sales: [[96000, 4, 4], [105000, 6, 5], [118000, 5, 4]], book: [[98000, 3], [104000, 5], [119000, 6]] },
  };
}
/* Between auction houses (P-08): the same character buys here and posts at the neutral house. Neutral cut 15 %.
   Deposit multiplier at the neutral house is a PROTOTYPE ASSUMPTION (×5), not verified in game. Fictitious book. */
const NEUTRAL = { market: "Neutral AH (Booty Bay)", cut: 0.15, depMult: 5,
  items: { 12363: { sales: [[128000, 4, 4], [132000, 5, 4], [136000, 3, 2]], book: [[131000, 2], [134000, 4]] } } };
const XAH_CANDS = [{ itemId: 12363, payAtMost: 100000, target: 130000 }];
const VENDOR_CANDS = [{ itemId: 5637, payAtMost: 249 }];
const ME = { realm: "Zuljin", market: "PvE Horde", region: "EU", chars: ["Brakka", "Mossvein"] };

// Flip candidates found by the last scan: cheap listings (part of the book) + the resale target the model proposes
function baseFlipCands() {
  return [
    { itemId: 8836, payAtMost: 190, target: 265 },
    { itemId: 11176, payAtMost: 425, target: 510 },
    { itemId: 3820, payAtMost: 99, target: 113 },
    { itemId: 2449, payAtMost: 36, target: 146 },
    { itemId: 3355, payAtMost: 70, target: 104 },
    { itemId: 4306, payAtMost: 55, target: 71 },
    { itemId: 2452, payAtMost: 47, target: 62 },
  ];
}
// Lots = what you bought (or crafted). Posts = what you listed. Sales are part of posts (confirmed by mail or not yet).
function baseLedger() {
  const lots = [
    { id: "L1", itemId: 8836, at: t(18, 10, 20), units: 120, unitCost: 179, source: "Flip (accepted)", where: "Bags", char: "Brakka", target: 265, pos: "P1" },
    { id: "L2", itemId: 2449, at: t(18, 9, 0), units: 4302, unitCost: 37, source: "Flip (accepted)", where: "Mail", locs: { Bags: 300 }, char: "Brakka", target: 146, pos: "P2" },
    { id: "L3", itemId: 3821, at: t(16, 18, 0), units: 300, unitCost: 55, source: "Flip (accepted)", where: "Bags", char: "Brakka", target: 78, pos: "P3" },
    { id: "L4", itemId: 4304, at: t(19, 21, 5), units: 40, unitCost: 95, source: "Shopping list (added by you)", where: "Bags", char: "Mossvein", target: 128, pos: "P4" },
    // closed trades (inside the last 30 days)
    { id: "L5", itemId: 4306, at: t(5, 12, 0), units: 200, unitCost: 52, source: "Flip (accepted)", where: "—", char: "Brakka", target: 71, pos: "P5" },
    { id: "L6", itemId: 3355, at: t(9, 20, 0), units: 100, unitCost: 61, source: "Shopping list (added anyway)", where: "—", char: "Brakka", target: 104, pos: "P6" },
    { id: "L7", itemId: 8836, at: t(2, 9, 0), units: 150, unitCost: 182, source: "Flip (accepted)", where: "—", char: "Brakka", target: 262, pos: "P7" },
    // not investments: looted / crafting reserve / crafted
    { id: "H1", itemId: 4338, at: t(19, 22, 0), units: 200, unitCost: null, source: "Looted", where: "Bags", char: "Brakka" },
    { id: "H2", itemId: 3818, at: t(15, 17, 0), units: 40, unitCost: 22, source: "For crafting", where: "Bank", char: "Mossvein" },
    { id: "H4", itemId: 3358, at: t(19, 23, 0), units: 60, unitCost: null, source: "Looted", where: "Bags", char: "Brakka" },
    { id: "H5", itemId: 3575, at: t(18, 20, 0), units: 40, unitCost: 96, source: "Crafted", where: "Bank", char: "Mossvein" },
    { id: "H6", itemId: 3858, at: t(19, 21, 30), units: 80, unitCost: null, source: "Looted (mining)", where: "Bags", char: "Brakka" },
    { id: "H7", itemId: 2772, at: t(18, 16, 0), units: 120, unitCost: null, source: "Looted (mining)", where: "Bank", char: "Mossvein" },
    { id: "H8", itemId: 4306, at: t(19, 20, 0), units: 60, unitCost: null, source: "Looted", where: "Bags", char: "Brakka" },
    { id: "H9", itemId: 2452, at: t(17, 20, 0), units: 45, unitCost: null, source: "Looted (herbalism)", where: "Bags", char: "Brakka" },
    { id: "H10", itemId: 11176, at: t(16, 20, 0), units: 12, unitCost: null, source: "Disenchanted", where: "Bank", char: "Mossvein" },
    { id: "H11", itemId: 1710, at: t(15, 20, 0), units: 20, unitCost: 98, source: "Crafted", where: "Bags", char: "Brakka" },
    { id: "H12", itemId: 3860, at: t(18, 21, 0), units: 20, unitCost: 245, source: "Crafted (smelted)", where: "Bank", char: "Mossvein" },
    { id: "H3", itemId: 8949, at: t(17, 19, 0), units: 16, unitCost: 184, source: "Crafted", where: "Bags", char: "Brakka" },
  ];
  // status: active | expired | sold. soldC = sold & confirmed by mail; soldP = sold, mail not collected yet
  const posts = [
    { id: "A1", itemId: 8836, lot: "L1", entry: null, at: t(18, 19, 0), units: 20, price: 268, hours: 24, status: "sold", soldC: 20, soldP: 0, soldAt: t(19, 7, 40) },
    { id: "A2", itemId: 8836, lot: "L1", entry: null, at: t(19, 20, 0), units: 100, price: 265, hours: 24, status: "active", soldC: 0, soldP: 0 },
    { id: "E1", itemId: 2449, lot: "L2", entry: null, at: t(18, 12, 0), units: 402, price: 146, hours: 12, status: "expired", soldC: 0, soldP: 0 },
    { id: "E2", itemId: 2449, lot: "L2", entry: null, at: t(19, 1, 0), units: 402, price: 146, hours: 12, status: "expired", soldC: 0, soldP: 0 },
    { id: "E3", itemId: 2449, lot: "L2", entry: "Q4", at: t(20, 3, 5), units: 402, price: 146, hours: 12, status: "active", soldC: 0, soldP: 0 },
    { id: "G1", itemId: 3821, lot: "L3", entry: null, at: t(19, 10, 0), units: 300, price: 78, hours: 48, status: "active", soldC: 180, soldP: 40, soldAt: t(20, 9, 15) },
    { id: "S1", itemId: 4306, lot: "L5", entry: null, at: t(6, 10, 0), units: 200, price: 70, hours: 24, status: "sold", soldC: 200, soldP: 0, soldAt: t(7, 2, 0) },
    { id: "W1", itemId: 3355, lot: "L6", entry: null, at: t(10, 9, 0), units: 100, price: 98, hours: 24, status: "expired", soldC: 0, soldP: 0 },
    { id: "W2", itemId: 3355, lot: "L6", entry: null, at: t(11, 10, 0), units: 100, price: 52, hours: 24, status: "sold", soldC: 100, soldP: 0, soldAt: t(11, 22, 0) },
    { id: "T1", itemId: 8836, lot: "L7", entry: null, at: t(2, 18, 0), units: 150, price: 262, hours: 24, status: "sold", soldC: 150, soldP: 0, soldAt: t(3, 11, 0) },
    { id: "X1", itemId: 8949, lot: "H3", entry: null, at: t(20, 12, 0), units: 8, price: 420, hours: 12, status: "active", soldC: 0, soldP: 0 },
  ];
  const queue = [
    { id: "Q1", itemId: 4338, market: "PvE Horde", units: 200, mode: "Live", minimum: null, manual: null, manualAt: null, addedAt: t(20, 13, 50) },
    { id: "Q2", itemId: 4304, market: "PvE Horde", units: 40, mode: "Minimum", minimum: 135, manual: null, manualAt: null, addedAt: t(20, 9, 30) },
    { id: "Q3", itemId: 8949, market: "PvE Horde", units: 8, mode: "Manual", minimum: null, manual: 420, manualAt: t(17, 11, 0), addedAt: t(17, 11, 0) },
    { id: "Q4", itemId: 2449, market: "PvE Horde", units: 1206, mode: "Manual", minimum: null, manual: 146, manualAt: t(18, 11, 30), addedAt: t(18, 11, 30) },
  ];
  // Shopping list (what the next Data.lua gives AF-Buy). kind: manual | flip | craft
  const shopping = [
    { id: "B1", kind: "manual", itemId: 4304, payAtMost: 100, authorised: 80, bought: 40, boughtBefore: 0, addedAt: t(19, 18, 0), note: "" },
    { id: "B2", kind: "manual", itemId: 3355, payAtMost: 70, authorised: 100, bought: 0, boughtBefore: 60, addedAt: t(20, 13, 5), note: "Added anyway · held back in Flips: price falling" },
    { id: "B3", kind: "flip", itemId: 11176, payAtMost: 425, authorised: null, bought: 0, addedAt: t(20, 13, 30), recheckedAt: t(20, 14, 7) },
    { id: "B4", kind: "craft", itemId: 3818, payAtMost: 30, authorised: 20, bought: 0, addedAt: t(20, 12, 0), forCraft: "Elixir of Agility ×30" },
    { id: "B5", kind: "craft", itemId: 3820, payAtMost: 115, authorised: 30, bought: 0, addedAt: t(20, 12, 0), forCraft: "Elixir of Agility ×30" },
  ];
  const exclusions = [
    { itemId: 2452, reason: "I farm it myself", at: t(12, 16, 0) },
  ];
  // Gold ledger: other movements (not trading). Trading movements are derived from lots and posts.
  const other = [
    { at: t(1, 10, 0), kind: "Quest & loot gold", amount: 186500 },
    { at: t(8, 21, 0), kind: "Repairs", amount: -24300 },
    { at: t(14, 20, 0), kind: "Quest & loot gold", amount: 98200 },
    { at: t(18, 22, 0), kind: "Vendor sales", amount: 31840 },
    { at: t(19, 23, 0), kind: "Repairs", amount: -12650 },
  ];
  return { lots, posts, queue, shopping, exclusions, other, startBalance: 3842000, startAt: t(20, 14, 10) - 30 * D };
}
const RECIPES = [
  { product: 8949, name: "Elixir of Agility", mats: [[3818, 2], [3820, 1], [3371, 1]], skill: "Alchemy 185" },
  { product: 1710, name: "Greater Healing Potion", mats: [[3358, 1], [3818, 1], [3371, 1]], skill: "Alchemy 155" },
  { product: 3825, name: "Elixir of Fortitude", mats: [[3355, 2], [3821, 1], [3371, 1]], skill: "Alchemy 175" },
];
const CRAFT_LIST = [{ product: 8949, crafts: 30 }];
const SHUFFLES = [{ from: 3858, to: 3860, ratio: 1, label: "Smelt" }, { from: 2772, to: 3575, ratio: 1, label: "Smelt" }];
const WATCH = [
  { itemId: 13468, rule: "below", price: 360000 }, { itemId: 2449, rule: "above", price: 90 },
  { itemId: 12363, rule: "below", price: 100000 }, { itemId: 8836, rule: "below", price: 185 },
];
const MARKETS = [
  { name: "PvE Horde", region: "EU", mine: true, records: 18420311, from: t(20, 0) - 412 * D, mb: 2210, files: 9870, filesMb: 6120, chars: "Brakka, Mossvein" },
  { name: "PvE Alliance", region: "EU", mine: true, records: 6210044, from: t(20, 0) - 160 * D, mb: 744, files: 3810, filesMb: 2280, chars: "Lunetta" },
  { name: "PvP Horde", region: "EU", mine: false, records: 9133870, from: t(20, 0) - 395 * D, to: t(20, 0) - 41 * D, mb: 1096, files: 6600, filesMb: 3950, chars: "none" },
  { name: "Hardcore Neutral", region: "EU", mine: false, records: 2108412, from: t(20, 0) - 220 * D, to: t(20, 0) - 120 * D, mb: 253, files: 2100, filesMb: 1240, chars: "none" },
];

/* ---------------- risk presets (values from riskpreset.py / tuning.py) ---------------- */
const PRESETS = {
  careful: { flip_z: 3.5, flip_min_roi: 0.20, flip_fdr: 0.05, flip_kelly: 0.15, flip_item_share: 0.15, flip_demand_share: 0.20, budget_min_prob: 0.70, budget_risk_weight: 1.0 },
  normal:  { flip_z: 3.0, flip_min_roi: 0.10, flip_fdr: 0.10, flip_kelly: 0.25, flip_item_share: 0.25, flip_demand_share: 0.30, budget_min_prob: 0.50, budget_risk_weight: 0.5 },
  bold:    { flip_z: 2.5, flip_min_roi: 0.05, flip_fdr: 0.20, flip_kelly: 0.40, flip_item_share: 0.40, flip_demand_share: 0.50, budget_min_prob: 0.35, budget_risk_weight: 0.25 },
};
const PARAM_LABEL = {
  flip_z: ["Cheaper than fair value by (z)", "x"], flip_min_roi: ["Minimum return after cut", "%"], flip_fdr: ["False flips allowed (share)", "%"],
  flip_kelly: ["Stake size (Kelly fraction)", "%"], flip_item_share: ["At most per item (share of capital)", "%"],
  flip_demand_share: ["Buy at most (share of a day's sales)", "%"], budget_min_prob: ["Chance to sell at least", "%"], budget_risk_weight: ["Weight of the worst case", "x"],
};

// P-08: which preset parameters this prototype actually simulates (true) and which it only displays (false)
const PARAM_SIM = { flip_z: [true, "discount check in Flips"], flip_min_roi: [true, "return check in Flips"], flip_fdr: [false, "statistical false-discovery control: NOT modelled in this prototype"],
  flip_kelly: [true, "caps units per flip"], flip_item_share: [true, "caps units per flip"], flip_demand_share: [true, "caps units per flip"],
  budget_min_prob: [true, "budget picker only (never holds a flip back)"], budget_risk_weight: [true, "budget picker ranking only"] };

/* P-03: HISTORICAL reference case (report 45, real figures of the Earthroot position). It is NOT part of the fictitious
   prototype dataset: it is used only by check.js and by the labelled card in Help › Formulas. */
const HISTORICAL = { source: "Report 45 (historical case, real figures)", item: "Earthroot", units: 4302, unitCost: 37, acq: 4302 * 37, lostDep: 8604, netSales: 0, cut: 0.05,
  target: 146, soldAtTarget: 0, expectedBreakEven: 42 };

/* ---------------- scenarios ---------------- */
/* the 3 changes of the syncPending / syncError scenarios (fictitious) */
const BASE_CHANGES = ["Sell queue: Mageweave Cloth 200 · Live", "Shopping list: Vision Dust 60 (accepted flip)", "Shopping list: Wild Steelbloom 100 (added anyway)"];
const SCENARIOS = [
  ["recent", "Recent data", "Healthy default: data 8 min old, everything written to Data.lua."],
  ["aging", "Aging data", "Market data 2 h 30 min old (1–6 h): estimates shown with their age and a visible warning."],
  ["old", "Old data", "Market data 7 h 40 min old (> 6 h): estimates become 'last historical calculation'; no current price or action."],
  ["unknown", "Unknown data age", "The snapshot has no timestamp: no chances, no flips, 'age unknown'."],
  ["syncPending", "Sync pending", "3 changes written to Data.lua 14:07; the game needs /reload."],
  ["syncError", "Sync error", "Saved in the app, but Data.lua could not be written."],
  ["emptyInv", "Empty inventory", "Nothing held, listed or queued: empty states."],
  ["largeInv", "Large inventory", "1,200+ inventory rows and 40 extra positions on 6 characters."],
  ["profitPos", "Profitable positions", "Prices recovered: liquidation above break-even."],
  ["losingPos", "Losing positions", "Prices fell further: liquidation below break-even."],
  ["blocked", "Blocked recommendations", "Every flip held back; several sell decisions are WAIT."],
  ["invalidated", "Invalidated resale targets", "Targets no longer valid: 'Checking live market…', no provisional price."],
  ["manual", "Manual entries", "Several manual shopping entries and manual queue prices (72 h / 14 d)."],
  ["accepted", "Accepted opportunities", "Arthas' Tears and Stranglekelp accepted from Flips."],
  ["partialBuy", "Partial buys", "Accepted flip 140 of 220 bought; a new lot joins the position."],
  ["partialSell", "Partial sales", "Queue entry partly posted; posts partly sold; some sales not yet confirmed."],
];

function applyScenario(key, X) {
  const { items, led, ctx } = X;
  const S = {
    aging: () => { ctx.dataAge = 150 * MIN; },
    old: () => { ctx.dataAge = 460 * MIN; },
    unknown: () => { ctx.dataAge = null; },
    syncPending: () => { ctx.sync = "pending"; },
    syncError: () => { ctx.sync = "error"; },
    emptyInv: () => {
      led.lots = led.lots.filter(l => ["L5", "L6", "L7"].includes(l.id)); led.posts = led.posts.filter(p => ["S1", "W1", "W2", "T1"].includes(p.id));
      led.queue = []; led.shopping = led.shopping.filter(s => s.kind !== "manual");
    },
    largeInv: () => { large(items, led); },
    profitPos: () => { shiftMarket(items, [2449], 1.32); shiftMarket(items, [8836, 3821, 4304], 1.06); },
    losingPos: () => { shiftMarket(items, [2449], 0.78); shiftMarket(items, [8836, 3821, 4304], 0.86); },
    blocked: () => { items[8836].trend = -0.22; items[11176].hist = 5; items[3820].sd = 14; shiftMarket(items, [4338], 0.93, true); },
    invalidated: () => { ctx.invalid = [8836, 2449]; },
    manual: () => {
      led.shopping.push({ id: "B6", kind: "manual", itemId: 3358, payAtMost: 108, authorised: 60, bought: 0, addedAt: t(4, 10, 0), note: "" });
      led.shopping.push({ id: "B7", kind: "manual", itemId: 3858, payAtMost: 240, authorised: 100, bought: 35, addedAt: t(19, 9, 0), note: "" });
      const q1 = led.queue.find(q => q.id === "Q1"); q1.mode = "Manual"; q1.manual = 125; q1.manualAt = t(20, 11, 0);
      const q4 = led.queue.find(q => q.id === "Q4"); q4.manualAt = t(4, 11, 30); // 16 days: reconfirm
    },
    accepted: () => {
      led.shopping.push({ id: "B8", kind: "flip", itemId: 8836, payAtMost: 190, authorised: null, bought: 0, addedAt: t(20, 14, 2), recheckedAt: t(20, 14, 7) });
      led.shopping.push({ id: "B9", kind: "flip", itemId: 3820, payAtMost: 99, authorised: null, bought: 0, addedAt: t(20, 14, 3), recheckedAt: t(20, 14, 7) });
    },
    partialBuy: () => {
      led.shopping.push({ id: "B8", kind: "flip", itemId: 8836, payAtMost: 190, authorised: null, bought: 140, addedAt: t(20, 12, 2), recheckedAt: t(20, 14, 7),
        boughtLots: [{ units: 60, unitCost: 175 }, { units: 80, unitCost: 182 }] });
      // the 140 units AF-Buy bought are no longer listed by others
      items[8836].book = items[8836].book.map(([p, u]) => p === 175 ? [p, 0] : p === 182 ? [p, 80] : [p, u]).filter(([, u]) => u > 0);
    },
    partialSell: () => {
      led.posts.push({ id: "M1", itemId: 4338, lot: "H1", entry: "Q1", at: t(20, 12, 30), units: 100, price: 118, hours: 24, status: "active", soldC: 60, soldP: 0, soldAt: t(20, 13, 40) });
      const g1 = led.posts.find(p => p.id === "G1"); g1.soldC = 120; g1.soldP = 60; g1.soldAt = t(20, 9, 15);
      const a2 = led.posts.find(p => p.id === "A2"); a2.soldC = 35; a2.soldAt = t(20, 11, 0);
    },
  };
  if (S[key]) S[key]();
  // partial buys create real lots from the shopping entry's purchases (what was bought, at what it cost)
  for (const s of led.shopping) if (s.boughtLots) s.boughtLots.forEach((b, i) => led.lots.push({ id: s.id + "-" + (i + 1), itemId: s.itemId, at: t(20, 13, 20 + i * 10),
    units: b.units, unitCost: b.unitCost, source: "Flip (accepted) · AF-Buy", where: "Bags", char: "Brakka", target: 265, pos: "P1", fromShop: s.id }));
}
function shiftMarket(items, ids, f, keepTrend) {
  for (const id of ids) { const it = items[id];
    it.sales = it.sales.map(([p, u, x]) => [Math.round(p * f), u, x]); it.book = it.book.map(([p, u]) => [Math.round(p * f), u]);
    if (!keepTrend) it.trend = +(it.trend + (f - 1)).toFixed(2); }
}
function large(items, led) {
  const R = rng(20261220);
  const pool = ["Runecloth", "Thorium Ore", "Thorium Bar", "Heavy Leather", "Rugged Leather", "Purple Lotus", "Sungrass", "Dreamfoil", "Mountain Silversage",
    "Plaguebloom", "Ghost Mushroom", "Gromsblood", "Firebloom", "Iron Ore", "Gold Ore", "Truesilver Ore", "Star Ruby", "Large Brilliant Shard",
    "Small Brilliant Shard", "Greater Eternal Essence", "Illusion Dust", "Dream Dust", "Strange Dust", "Felcloth", "Wool Cloth", "Linen Cloth",
    "Elemental Fire", "Essence of Earth", "Essence of Water", "Living Essence", "Righteous Orb", "Arcanite Bar", "Enchanted Thorium Bar",
    "Mooncloth", "Cured Rugged Hide", "Deeprock Salt", "Raw Mithril Head Trout", "Stonescale Eel", "Raw Whitescale Salmon", "Nightfin Snapper"];
  const chars = ["Brakka", "Mossvein", "Lunetta", "Grimtusk", "Sarya", "Velk"], wh = ["Bags", "Bank", "Mail"];
  let id = 900000;
  for (let i = 0; i < 1212; i++) {
    const name = pool[i % pool.length] + (i >= pool.length ? "" : ""), base = Math.round(20 + R() * 900);
    const iid = id++;
    items[iid] = { name, cat: "Mixed", vendor: Math.round(base * 0.2), hist: 30, fair: base, sd: Math.max(2, Math.round(base * 0.06)), trend: +(R() * 0.2 - 0.1).toFixed(2),
      sales: [[Math.round(base * 0.95), 200, 8], [base, 300, 11], [Math.round(base * 1.04), 120, 4]], book: [[Math.round(base * 0.97), 150], [base + 1, 300], [Math.round(base * 1.06), 200]], gen: true };
    const pos = i < 40;
    led.lots.push({ id: "G" + i, itemId: iid, at: NOW - Math.round(R() * 9 * D) - H, units: 1 + Math.floor(R() * 120), unitCost: pos ? Math.round(base * (0.75 + R() * 0.3)) : null,
      source: pos ? "Flip (accepted)" : (R() < 0.7 ? "Looted" : "Crafted"), where: wh[i % 3], char: chars[i % 6], target: pos ? Math.round(base * 1.02) : undefined, pos: pos ? "PG" + i : undefined });
  }
}

/* ---------------- market functions ---------------- */
/* Chance model (PROTOTYPE-ONLY SIMULATION, not the production model): sales at >= p arrive as a Poisson stream of
   transactions (rate = transactions at >= p in the last 24 h). To sell ALL your units the stream must absorb the units
   other sellers list below p plus yours: k = ceil((ahead + units) / avg units per sale). P(all) = P(Poisson(λ) >= k).
   P(some) (secondary, never the headline) = P(at least one of your units sells) = P(Poisson(λ) >= ceil((ahead + 1) / avg)). */
function chanceFromInputs(inp) {
  const { tx, unitsSold, ahead, units, hours } = inp;
  if (tx < HYP.targetMinTrades) return Object.assign({}, inp, { chance: null, chanceSome: null, why: tx === 0 ? "no sales at or above this price in 24 h" : "too few sales (" + tx + ") to estimate" });
  const avg = unitsSold / tx, k = Math.ceil((ahead + units) / avg), kSome = Math.ceil((ahead + 1) / avg), lam = tx * hours / 24;
  return Object.assign({}, inp, { avg, k, kSome, lam, chance: poissonTail(k, lam), chanceSome: poissonTail(kSome, lam), why: "" });
}
function chanceOn(sales, book, units, p, hours, skip, ctx) {
  const tx = sales.reduce((a, [q, , x]) => a + (q >= p ? x : 0), 0), u = sales.reduce((a, [q, uu]) => a + (q >= p ? uu : 0), 0);
  const ahead = book.reduce((a, [q, uu]) => a + (q < p && !(skip && q <= skip) ? uu : 0), 0);
  const inp = { price: p, hours, tx, unitsSold: u, ahead, units };
  if (ctx.dataAge === null) return Object.assign(inp, { chance: null, chanceSome: null, why: "data age unknown" });
  return chanceFromInputs(inp);
}
function mk(items, ctx) {
  const M = {};
  M.unitsAtOrAbove = (id, p) => items[id].sales.reduce((a, [q, u]) => a + (q >= p ? u : 0), 0);
  M.txAtOrAbove = (id, p) => items[id].sales.reduce((a, [q, , x]) => a + (q >= p ? x : 0), 0);
  M.cheapest = id => items[id].book.length ? items[id].book[0][0] : null;
  M.sold24 = id => items[id].sales.reduce((a, [, u]) => a + u, 0);
  M.tx24 = id => items[id].sales.reduce((a, [, , x]) => a + x, 0);
  M.quantile = (id, q) => { const s = items[id].sales.slice().sort((a, b) => a[0] - b[0]); const tot = s.reduce((a, r) => a + r[1], 0);
    if (!tot) return null; let c = 0; for (const [p, u] of s) { c += u; if (c >= q * tot) return p; } return s[s.length - 1][0]; };
  M.median24 = id => M.quantile(id, 0.5);
  M.low24 = id => M.quantile(id, 0.1);
  M.ahead = (id, p, skipAtOrBelow) => items[id].book.reduce((a, [q, u]) => a + (q < p && !(skipAtOrBelow && q <= skipAtOrBelow) ? u : 0), 0);
  M.grade = id => { const it = items[id], x = M.tx24(id); return it.hist >= 14 && x >= 30 ? "A" : it.hist >= 7 && x >= 10 ? "B" : "C"; };
  M.tier = () => dataTier(ctx.dataAge);
  M.fresh = () => M.tier() === "fresh";
  M.current = () => M.tier() === "fresh" || M.tier() === "aging";      // estimates may be shown as current (with age when aging)
  M.usable = M.current;
  // Chance to sell ALL `units` at price p within `hours` (see chanceFromInputs). Adds market, lot size and data quality.
  M.chance = (id, units, p, hours, skip) => Object.assign(chanceOn(items[id].sales, items[id].book, units, p, hours, skip, ctx),
    { market: ctx.market, grade: M.grade(id), tier: M.tier() });
  // Highest price at which the chance to sell ALL `units` within `hours` is at least `minChance`
  M.sellAt = (id, units, hours, minChance, skip) => {
    const it = items[id]; const c = new Set();
    it.sales.forEach(([p]) => c.add(p)); it.book.forEach(([p]) => c.add(p - 1));
    const cands = [...c].filter(p => p > 0).sort((a, b) => b - a);
    for (const p of cands) { const r = M.chance(id, units, p, hours, skip); if (r.chance !== null && r.chance >= minChance) return r; }
    return null;
  };
  return M;
}
/* Numerically stable Poisson upper tail P(X >= k), X ~ Poisson(lam) = regularized lower incomplete gamma P(k, lam).
   (v2 summed exp(-lam) terms: exp(-1000) underflows and poissonTail(2000, 1000) returned 1.) */
function lgamma(x) { // Lanczos (g = 7, n = 9), relative error ~1e-15 for x > 0
  const c = [0.99999999999980993, 676.5203681218851, -1259.1392167224028, 771.32342877765313, -176.61502916214059, 12.507343278686905, -0.13857109526572012, 9.9843695780195716e-6, 1.5056327351493116e-7];
  if (x < 0.5) return Math.log(Math.PI / Math.abs(Math.sin(Math.PI * x))) - lgamma(1 - x);
  x -= 1; let a = c[0]; const t = x + 7.5; for (let i = 1; i < 9; i++) a += c[i] / (x + i);
  return 0.5 * Math.log(2 * Math.PI) + (x + 0.5) * Math.log(t) - t + Math.log(a);
}
function gammaPQ(a, x) { // returns [P, Q] regularized incomplete gamma, computed in log space
  if (x <= 0) return [0, 1];
  const lpre = -x + a * Math.log(x) - lgamma(a);
  if (x < a + 1) { // series for P
    let ap = a, del = 1 / a, sum = del;
    for (let n = 0; n < 1e6; n++) { ap += 1; del *= x / ap; sum += del; if (Math.abs(del) < Math.abs(sum) * 1e-16) break; }
    const P = Math.min(1, Math.exp(Math.log(sum) + lpre)); return [P, 1 - P];
  }
  // continued fraction for Q (modified Lentz)
  const FP = 1e-300; let b = x + 1 - a, c = 1 / FP, d = 1 / b, h = d;
  for (let i = 1; i < 1e6; i++) { const an = -i * (i - a); b += 2; d = an * d + b; if (Math.abs(d) < FP) d = FP; c = b + an / c; if (Math.abs(c) < FP) c = FP; d = 1 / d; const del = d * c; h *= del; if (Math.abs(del - 1) < 1e-16) break; }
  const Q = Math.min(1, Math.exp(Math.log(h) + lpre)); return [1 - Q, Q];
}
function poissonTail(k, lam) { k = Math.ceil(k); if (k <= 0) return 1; if (!(lam > 0)) return 0; return Math.max(0, Math.min(1, gammaPQ(k, lam)[0])); }
function poissonBelow(k, lam) { k = Math.ceil(k); if (k <= 0) return 0; if (!(lam > 0)) return 1; return Math.max(0, Math.min(1, gammaPQ(k, lam)[1])); } // P(X < k)
const depositPer = (items, id, hours) => items[id].vendor * DEP_RATE[hours];
const deposit = (items, id, units, hours) => Math.round(units * items[id].vendor * DEP_RATE[hours]);
const net = gross => gross - Math.round(gross * CUT);   // what reaches your mail after the 5 % cut

/* ---------------- break-even (P-03, canonical) ----------------
   break_even_unit = (acquisition_cost + confirmed_lost_deposits - confirmed_net_sales) / (remaining_units * (1 - ah_cut)),
   rounded UP to whole copper and verified against the cut rule (cut = 5 % of the gross, rounded UP here so the price is
   safe whatever rounding the game uses). Recoverable deposits (on listings still active) are NOT losses and are not in it.
   Future lost deposits are a separate risk estimate, never added. Pass netSales = confirmed + pending for the estimate. */
function breakEven(o) {
  const cut = o.cut === undefined ? CUT : o.cut;
  if (o.acq === null || o.acq === undefined) return { status: "unknown-cost", price: null, toRecover: null };
  if (!o.remaining) return { status: "n/a", price: null, toRecover: o.acq + o.lostDep - o.netSales };
  const toRecover = o.acq + o.lostDep - o.netSales;
  if (toRecover <= 0) return { status: "recovered", price: null, toRecover, surplus: -toRecover };
  const raw = toRecover / (o.remaining * (1 - cut));
  let price = Math.max(1, Math.ceil(raw - 1e-9));
  const netSafe = gross => gross - Math.ceil(gross * cut);
  while (netSafe(o.remaining * price) < toRecover) price++;
  return { status: "ok", price, raw, toRecover };
}
/* ---------------- resale target validation (P-10) ----------------
   Replaces v2's `sold >= min(remaining, 50)`. Coverage = units of YOURS the observed demand at/above the target could absorb
   in the horizon after the competing volume listed below the target: supported = max(0, sold - ahead).
   Thresholds (3 trades, 25 % "part") are a DESIGN HYPOTHESIS of this prototype. */
const TSTATE = { CHECK: "Checking live market…", OLD: "Data out of date", NOEV: "Not enough evidence", NONE: "No sales observed", SOME: "Some sales observed",
  INSUFF: "Insufficient volume for your position", PART: "Target supported for part of the position", FULL: "Target supported for the proposed quantity", CLOSED: "Closed" };
function targetCoverage(o) {
  const units = o.units, sold = o.soldAtTarget || 0, trades = o.trades || 0, ahead = o.ahead || 0;
  const supported = Math.max(0, sold - ahead), coverage = units > 0 ? supported / units : null;
  const quality = o.tier === "unknown" ? "unknown age" : `confidence ${o.grade || "?"} · ${trades} trade${trades === 1 ? "" : "s"} · data ${o.tier || "?"}`;
  const base = { units, soldAtTarget: sold, trades, ahead, supported, coverage, horizon: o.horizon || 24, quality, lowEvidence: trades < 5 };
  let state;
  if (o.invalid) state = "CHECK";
  else if (!units) state = "CLOSED";
  else if (o.tier === "stale") state = "OLD";
  else if (o.tier === "unknown") state = "NOEV";
  else if (sold === 0) state = "NONE";
  else if (o.grade === "C") state = "NOEV";
  else if (trades < HYP.targetMinTrades) state = "SOME";
  else if (supported >= units) state = "FULL";
  else if (supported >= Math.max(1, HYP.targetPartShare * units)) state = "PART";
  else state = "INSUFF";
  return Object.assign(base, { state, label: TSTATE[state], ok: state === "FULL" });
}

/* ---------------- flips ---------------- */
function evalFlips(items, M, ctx, cands, P, exclusions, budget, accepted) {
  const out = [];
  for (const c of cands) {
    const it = items[c.itemId], id = c.itemId;
    const cheap = it.book.filter(([p]) => p <= c.payAtMost);
    const avail = cheap.reduce((a, [, u]) => a + u, 0);
    const support = M.unitsAtOrAbove(id, c.target);
    const capUnits = Math.floor(Math.min(P.flip_item_share, P.flip_kelly) * budget / Math.max(1, cheap.length ? cheap[0][0] : 1));
    let units = Math.min(avail, Math.floor(P.flip_demand_share * support), capUnits);
    // cost of buying `units` cheapest-first
    let left = units, cost = 0; for (const [p, u] of cheap) { const k = Math.min(left, u); cost += k * p; left -= k; }
    const buyAvg = units ? cost / units : (cheap[0] ? cheap[0][0] : null);
    const grossIfSold = units * c.target, netIfSold = net(grossIfSold), gain = netIfSold - cost;
    const low = M.low24(id);
    const dep = deposit(items, id, units, 24);
    const worst = low === null ? null : net(units * low) - cost - dep;
    const roi = cost ? gain / cost : null;
    const z = it.sd ? (it.fair - (buyAvg || 0)) / it.sd : null;
    const inval = ctx.invalid.includes(id);
    let ch = inval ? { chance: null, why: "resale target invalidated · checking live market…" } : units ? M.chance(id, units, c.target, 24, c.payAtMost) : { chance: null, why: "nothing to buy" };
    if (M.tier() === "stale" && ch.chance !== null && ch.chance !== undefined) ch = { chance: null, chanceSome: null, why: "market data " + age(ctx.dataAge) + " old: the last calculation is historical", hist: ch };
    const grade = M.grade(id);
    const reasons = [];
    const ex = exclusions.find(e => e.itemId === id);
    if (inval) reasons.push(["Checking live market…", "The resale target was invalidated by a newer scan; no price or gain until the in-game scan answers."]);
    if (ctx.dataAge === null) reasons.push(["? Data age unknown", "The snapshot has no time; nothing can be offered until a dated download."]);
    else if (ctx.dataAge > 6 * H) reasons.push(["! Data too old", "Data is " + age(ctx.dataAge) + " old; flips need data under 6 h."]);
    const tc = targetCoverage({ units: Math.max(units, 1), soldAtTarget: support, trades: M.txAtOrAbove(id, c.target), ahead: M.ahead(id, c.target, c.payAtMost), tier: "fresh", grade: M.grade(id) });
    if (!["FULL", "NOEV"].includes(tc.state)) reasons.push(["✕ " + tc.label, `${n(support)} units sold at or above the target ${g(c.target)} in 24 h (${M.txAtOrAbove(id, c.target)} sales); ${n(tc.ahead)} listed below it by others; covers ${n(tc.supported)} of the ${n(Math.max(units, 1))} proposed.`]);
    if (grade === "C") reasons.push(["? Too little data", `Confidence C: ${it.hist} days of history, ${M.tx24(id)} sales in 24 h.`]);
    if (it.trend <= -0.15) reasons.push(["▼ Price falling", `Price ${pct(it.trend)} in 2 days.`]);
    if (z !== null && z < P.flip_z) reasons.push(["Not cheap enough", `Buy price is ${z.toFixed(1)}× the usual swing under fair value; needs ${P.flip_z}×.`]);
    if (roi !== null && units && roi < P.flip_min_roi) reasons.push(["Return too low", `Return after cut ${pct(roi)}; your minimum is ${pct(P.flip_min_roi)}.`]);
    // budget_min_prob only filters the budget picker (it does not hold a flip back): kept apart from the reasons
    const pickerSkip = ch.chance !== null && ch.chance !== undefined && ch.chance < P.budget_min_prob
      ? `Budget picker skips it: chance to sell all in 24 h ${pct(ch.chance)}, picker minimum ${pct(P.budget_min_prob)}.` : null;
    if (!units && !reasons.length) reasons.push(["Stake too small", "The budget rules allow less than one unit."]);
    const state = ex ? "excluded" : reasons.length ? "held" : "offered";
    const exp = ch.chance === null || ch.chance === undefined || worst === null ? null : Math.round(ch.chance * gain + (1 - ch.chance) * worst);
    const marginal = state === "offered" && roi < P.flip_min_roi + 0.05;
    const score = exp === null ? -1e12 : exp - P.budget_risk_weight * Math.max(0, -worst);
    out.push({ itemId: id, name: it.name, grade, payAtMost: c.payAtMost, target: c.target, avail, units, cost, buyAvg, grossIfSold, netIfSold, cut: grossIfSold - netIfSold,
      gain, worst, dep, low, roi, z, chance: ch, exp, reasons, state, marginal, excl: ex || null, support, score, accepted: !!accepted[id], pickerSkip });
  }
  // budget picker: offered flips by score until the export budget is used
  let used = 0;
  out.filter(f => f.state === "offered").sort((a, b) => b.score - a.score).forEach(f => { if (used + f.cost <= budget) { f.inBudget = true; used += f.cost; } else f.inBudget = false; });
  return out;
}

/* Vendor flips (P-08): AH listings priced under what a vendor pays. No AH cut and no deposit; the risk is that the
   listing is gone when you reach the AH. Between auction houses: buy here, post at the neutral house (15 % cut). */
function evalVendorFlips(items, M, ctx) {
  return VENDOR_CANDS.map(c => {
    const it = items[c.itemId], cheap = it.book.filter(([p]) => p <= c.payAtMost);
    const units = cheap.reduce((a, [, u]) => a + u, 0), cost = cheap.reduce((a, [p, u]) => a + p * u, 0), vendorPays = units * it.vendor, gain = vendorPays - cost;
    const reasons = [];
    if (M.tier() === "unknown") reasons.push(["? Data age unknown", "The listings may no longer exist."]);
    else if (M.tier() === "stale") reasons.push(["! Data too old", "Listings seen " + age(ctx.dataAge) + " ago may be gone."]);
    if (!units) reasons.push(["Nothing under the vendor price", ""]);
    return { itemId: c.itemId, name: it.name, units, cost, vendorPays, vendorUnit: it.vendor, gain, roi: cost ? gain / cost : null, cheap, reasons, state: reasons.length ? "held" : "offered", grade: M.grade(c.itemId) };
  });
}
function evalXahFlips(items, M, ctx, P) {
  return XAH_CANDS.map(c => {
    const it = items[c.itemId], nx = NEUTRAL.items[c.itemId], cheap = it.book.filter(([p]) => p <= c.payAtMost);
    const units = cheap.reduce((a, [, u]) => a + u, 0), cost = cheap.reduce((a, [p, u]) => a + p * u, 0);
    const gross = units * c.target, netv = gross - Math.round(gross * NEUTRAL.cut), dep = Math.round(units * it.vendor * DEP_RATE[24] * NEUTRAL.depMult);
    const low = nx.sales.slice().sort((a, b) => a[0] - b[0])[0][0], netLow = units * low - Math.round(units * low * NEUTRAL.cut);
    let ch = Object.assign(chanceOn(nx.sales, nx.book, units, c.target, 24, null, ctx), { market: NEUTRAL.market });
    if (M.tier() === "stale" && ch.chance !== null) ch = { chance: null, why: "market data " + age(ctx.dataAge) + " old: the last calculation is historical", hist: ch };
    const gain = netv - cost, worst = netLow - cost - dep, exp = ch.chance === null ? null : Math.round(ch.chance * gain + (1 - ch.chance) * worst);
    const reasons = [];
    if (M.tier() === "unknown") reasons.push(["? Data age unknown", ""]); else if (M.tier() === "stale") reasons.push(["! Data too old", "Both houses' data is " + age(ctx.dataAge) + " old."]);
    if (ch.chance !== null && ch.chance < P.budget_min_prob) reasons.push(["Chance too low", ""]);
    return { itemId: c.itemId, name: it.name, units, cost, buyMarket: ctx.market, sellMarket: NEUTRAL.market, target: c.target, gross, cut: gross - netv, netv, dep, low, gain, worst, exp, chance: ch,
      reasons, state: reasons.length ? "held" : "offered", cutRate: NEUTRAL.cut, depMult: NEUTRAL.depMult };
  });
}

/* ---------------- build everything for one scenario ---------------- */
function build(key, opts) {
  opts = opts || {};
  const items = baseItems(), led = baseLedger();
  const ctx = { now: NOW, dataAge: 8 * MIN, sync: "ok", invalid: [], scanInGame: t(20, 13, 40), written: t(20, 13, 20), budget: 600000, preset: opts.preset || "normal", scenario: key || "recent", market: ME.market + " · " + ME.region };
  applyScenario(ctx.scenario, { items, led, ctx });
  if (opts.exclusions) led.exclusions = opts.exclusions;
  // v2.3: what the user did in this session of the prototype (simulated, kept while navigating). One entry per item:
  // accepting a flip twice, or queueing an item already queued, never adds a second entry.
  (opts.accept || []).forEach(id => { if (!led.shopping.some(s => s.kind === "flip" && s.itemId === id)) led.shopping.push({ id: "N" + id, kind: "flip", itemId: id, payAtMost: null, authorised: null, bought: 0, addedAt: NOW, recheckedAt: null, sim: 1 }); });
  (opts.queueAdd || []).forEach(id => { if (!led.queue.some(q => q.itemId === id)) led.queue.push({ id: "Q" + id, itemId: id, market: "PvE Horde", units: null, mode: "Live", minimum: null, manual: null, manualAt: null, addedAt: NOW, sim: 1 }); });
  // test hook (P-§5): the mail confirming the pending sales arrives — they must move to realised without double counting
  if (opts.confirmPending) led.posts.forEach(p => { if (p.soldP) { p.soldC += p.soldP; p.soldP = 0; } });
  // v2.3: the save → write → /reload → load stages of the changes made in this prototype session (simulated)
  // v2.3.1: the pending changes are a real list (not a fixed "3"): the scenario's own changes + the ones made in this session
  ctx.changesList = (ctx.sync === "pending" || ctx.sync === "error") ? BASE_CHANGES.slice() : [];
  // v2.3: the save → write → /reload → load stages of the changes made in this prototype session (simulated)
  if (opts.syncSim) { ctx.sync = opts.syncSim.stage; ctx.sim = true; ctx.saved = NOW; ctx.changesList = (opts.syncSim.list || []).slice();
    if (ctx.sync === "pending" || ctx.sync === "loaded") ctx.written = NOW; if (ctx.sync === "loaded") { ctx.loadedAt = NOW; ctx.changesList = []; }
    if (ctx.sync === "error") ctx.writeError = "Data.lua is locked by another program (rehearsed failure)."; ctx.resumed = !!opts.syncSim.resumed; }
  ctx.install = opts.install || null; ctx.autoCap = opts.autoCap || 0;
  if (ctx.sync === "pending" && !ctx.sim) { ctx.saved = t(20, 14, 6); ctx.written = t(20, 14, 7); }
  if (ctx.sync === "error" && !ctx.sim) { ctx.saved = t(20, 14, 6); ctx.writeError = "Data.lua is locked by another program (WoW may be writing it)."; }
  ctx.pendingChanges = ctx.changesList.length;
  const M = mk(items, ctx); ctx.tier = M.tier();
  const P = PRESETS[ctx.preset];
  const accepted = {}; led.shopping.filter(s => s.kind === "flip").forEach(s => accepted[s.itemId] = s);
  const flips = evalFlips(items, M, ctx, baseFlipCands(), P, led.exclusions, ctx.budget, accepted);
  const R = { CUT, NOW, ctx, items, M, P, led, flips, me: ME, tier: ctx.tier, HYP, TSTATE };
  R.snapshotAt = ctx.dataAge === null ? null : NOW - ctx.dataAge;
  R.vendorFlips = evalVendorFlips(items, M, ctx); R.xahFlips = evalXahFlips(items, M, ctx, P);

  /* posts */
  const posts = led.posts.map(p => {
    const dep = deposit(items, p.itemId, p.units, p.hours);
    const sold = p.soldC + p.soldP, unsold = p.units - sold;
    const grossC = p.soldC * p.price, netC = net(grossC), grossP = p.soldP * p.price, netP = net(grossP);
    const depReturned = p.status === "expired" ? 0 : Math.round(dep * p.soldC / p.units);   // returned with each confirmed sale
    const depLost = p.status === "expired" ? dep : 0;
    const depHeld = p.status === "active" ? dep - depReturned : 0;
    const ends = p.at + p.hours * H, left = p.status === "active" ? ends - NOW : null;
    return Object.assign({}, p, { dep, sold, unsold: p.status === "active" ? unsold : 0, grossC, netC, grossP, netP, depReturned, depLost, depHeld, ends, left, name: items[p.itemId].name });
  });
  R.posts = posts;

  /* where the unlisted units of a lot are (bags / bank / mail). lot.locs lists known amounts; the rest is in lot.where */
  const splitLoc = (l, here) => { const out = { Bags: 0, Bank: 0, Mail: 0 }; let left = here;
    for (const [k, v] of Object.entries(l.locs || {})) { const tk = Math.min(v, left); out[k] += tk; left -= tk; }
    if (left > 0) out[out[l.where] !== undefined ? l.where : "Bags"] += left; return out; };
  const cur = M.current(), stale = ctx.tier === "stale";

  /* positions (investments: lots with pos) */
  const posIds = [...new Set(led.lots.filter(l => l.pos).map(l => l.pos))];
  R.positions = posIds.map(pid => {
    const lots = led.lots.filter(l => l.pos === pid).sort((a, b) => a.at - b.at);
    const id = lots[0].itemId, it = items[id], lotIds = new Set(lots.map(l => l.id));
    const ps = posts.filter(p => lotIds.has(p.lot));
    const bought = lots.reduce((a, l) => a + l.units, 0);
    const costKnown = lots.every(l => l.unitCost !== null && l.unitCost !== undefined);
    const costBasis = costKnown ? lots.reduce((a, l) => a + l.units * l.unitCost, 0) : null;
    const soldC = ps.reduce((a, p) => a + p.soldC, 0), soldP = ps.reduce((a, p) => a + p.soldP, 0);
    const netC = ps.reduce((a, p) => a + p.netC, 0), grossC = ps.reduce((a, p) => a + p.grossC, 0), netP = ps.reduce((a, p) => a + p.netP, 0), grossP = ps.reduce((a, p) => a + p.grossP, 0);
    const depLost = ps.reduce((a, p) => a + p.depLost, 0), depHeld = ps.reduce((a, p) => a + p.depHeld, 0), depPaid = ps.reduce((a, p) => a + p.dep, 0), depReturned = ps.reduce((a, p) => a + p.depReturned, 0);
    const fifo = (from, k) => { if (!costKnown) return null; let skip = from, need = k, c = 0; for (const l of lots) { let u = l.units; const s = Math.min(skip, u); skip -= s; u -= s; const tk = Math.min(need, u); c += tk * l.unitCost; need -= tk; } return c; };
    const costSoldC = fifo(0, soldC), costSoldP = fifo(soldC, soldP);
    const remaining = bought - soldC - soldP, remainingCost = costKnown ? costBasis - costSoldC - costSoldP : null;
    const listed = ps.reduce((a, p) => a + p.unsold, 0), available = remaining - listed;
    // P-07: where every unit is; no unit counted twice
    const loc = { Bags: 0, Bank: 0, Mail: 0 };
    for (const l of lots) { const lp = ps.filter(p => p.lot === l.id); const rem = l.units - lp.reduce((a, p) => a + p.soldC + p.soldP, 0), lis = lp.reduce((a, p) => a + p.unsold, 0);
      const sp = splitLoc(l, rem - lis); for (const k in sp) loc[k] += sp[k]; }
    const qty = { acquired: bought, soldC, soldP, bags: loc.Bags, bank: loc.Bank, mail: loc.Mail, posted: listed, available, remaining };
    // §5 vocabulary
    const realisedTrading = costKnown ? netC - costSoldC : null;                       // Realised trading profit before lost deposits
    const realised = costKnown ? realisedTrading - depLost : null;                     // Net realised profit
    const cashFlow = costKnown ? netC + depReturned - costBasis - depPaid : null;       // purchases + deposits paid out, net sales + deposits back in
    const capitalAtCost = costKnown ? remainingCost + costSoldP : null;                 // units not confirmed sold, at cost (pending-sale units stay here until the mail)
    const beC = breakEven({ acq: costBasis, lostDep: depLost, netSales: netC, remaining });          // canonical, confirmed facts only
    const beE = breakEven({ acq: costBasis, lostDep: depLost, netSales: netC + netP, remaining });   // estimate: pending sales arrive
    const be = beC.status === "ok" ? beC.price : null, beEst = beE.status === "ok" ? beE.price : null;
    const invalid = ctx.invalid.includes(id);
    const exitRaw = remaining > 0 && !invalid ? M.sellAt(id, remaining, HYP.exitHorizon, HYP.exitMinChance) : null;
    const exitQ = cur ? exitRaw : null;
    const exitPrice = exitQ ? exitQ.price : null, exit = exitPrice !== null ? net(remaining * exitPrice) : null;
    const estTotal = exit !== null && costKnown ? netC + netP + exit - costBasis - depLost : null;   // Estimated total result
    const unrealised = estTotal !== null ? estTotal - realised : null;
    const hist = stale && exitRaw && costKnown ? { price: exitRaw.price, chance: exitRaw.chance, exit: net(remaining * exitRaw.price), at: NOW - ctx.dataAge,
      estTotal: netC + netP + net(remaining * exitRaw.price) - costBasis - depLost } : null;
    const scen = cur && remaining > 0 && !invalid ? HYP.scenarios.map(([label, hours]) => { const r = M.sellAt(id, remaining, hours, HYP.exitMinChance); return { label, hours, r, exit: r ? net(remaining * r.price) : null }; }) : [];
    const depNext = remaining > 0 ? deposit(items, id, remaining, 24) : 0, depRisk = exitQ ? Math.round(depNext * (1 - exitQ.chance)) : null;
    const target = lots[0].target;
    const tgtSales = M.unitsAtOrAbove(id, target), tgtTx = M.txAtOrAbove(id, target), tgtAhead = M.ahead(id, target);
    const tc = targetCoverage({ units: remaining, soldAtTarget: tgtSales, trades: tgtTx, ahead: tgtAhead, tier: ctx.tier, grade: M.grade(id), invalid });
    const expired = ps.filter(p => p.status === "expired").length;
    const stage = remaining === 0 && soldP === 0 ? "Sold" : ps.length === 0 ? "Bought" : (soldC + soldP) > 0 ? "Partly sold" : listed > 0 ? "Posted" : "Bought";
    const open = remaining > 0 || soldP > 0;
    const firstAt = lots[0].at, lastSale = ps.filter(p => p.soldAt && p.soldC).reduce((a, p) => Math.max(a, p.soldAt), 0);
    return { id: pid, itemId: id, name: it.name, lots, posts: ps, bought, costKnown, costBasis, avgCost: costKnown ? costBasis / bought : null, soldC, soldP, grossC, netC, grossP, netP,
      depLost, depHeld, depPaid, depReturned, costSoldC, costSoldP, remaining, remainingCost, listed, available, qty, realisedTrading, realised, cashFlow, capitalAtCost,
      beC, beE, be, beEst, toRecover: beC.toRecover, toRecoverEst: beE.toRecover, exitQ, exitPrice, exit, estTotal, unrealised, hist, scen, depNext, depRisk,
      target, tgtSales, tgtTx, tgtAhead, tc, tstatus: tc.state, invalid, expired, stage, open, firstAt, lastSale, gen: !!it.gen };
  });
  R.open = R.positions.filter(p => p.open);
  R.closed = R.positions.filter(p => !p.open);

  /* realised events (only confirmed sales and lost deposits) */
  R.realEvents = [];
  for (const p of R.positions) {
    let cum = 0;
    p.posts.slice().sort((a, b) => a.at - b.at).forEach(ps => {
      if (ps.soldC) { const lotsArr = p.lots; const fifo = (from, k) => { let skip = from, need = k, c = 0; for (const l of lotsArr) { let u = l.units; const s = Math.min(skip, u); skip -= s; u -= s; const tk = Math.min(need, u); c += tk * l.unitCost; need -= tk; } return c; };
        const c = fifo(cum, ps.soldC); cum += ps.soldC; R.realEvents.push({ at: ps.soldAt, itemId: p.itemId, kind: "sale", amount: ps.netC - c, net: ps.netC, gross: ps.grossC, cost: c, units: ps.soldC }); }
      if (ps.depLost) R.realEvents.push({ at: ps.ends, itemId: p.itemId, kind: "deposit", amount: -ps.depLost });
    });
  }
  const evSum = (since, f) => R.realEvents.filter(e => e.at >= since && f(e)).reduce((a, e) => a + e.amount, 0);
  const realisedSince = since => evSum(since, () => true);
  R.realised7 = realisedSince(NOW - 7 * D); R.realised30 = realisedSince(NOW - 30 * D);                          // Net realised profit
  R.trading7 = evSum(NOW - 7 * D, e => e.kind === "sale"); R.trading30 = evSum(NOW - 30 * D, e => e.kind === "sale"); // before lost deposits
  R.lost7 = -evSum(NOW - 7 * D, e => e.kind === "deposit"); R.lost30 = -evSum(NOW - 30 * D, e => e.kind === "deposit");
  R.grossSales30 = R.realEvents.filter(e => e.kind === "sale" && e.at >= NOW - 30 * D).reduce((a, e) => a + e.gross, 0);
  R.netSales30 = R.realEvents.filter(e => e.kind === "sale" && e.at >= NOW - 30 * D).reduce((a, e) => a + e.net, 0);

  /* gold ledger */
  const L = [];
  for (const l of led.lots) if (l.unitCost !== null && l.unitCost !== undefined && !l.source.startsWith("Crafted") && !l.gen) L.push({ at: l.at, kind: "Purchase", item: items[l.itemId].name, amount: -l.units * l.unitCost, trading: true });
  for (const p of posts) {
    L.push({ at: p.at, kind: "Deposit paid", item: p.name, amount: -p.dep, trading: true });
    if (p.netC) L.push({ at: p.soldAt, kind: "Net sale (after 5 % cut)", item: p.name, amount: p.netC, trading: true });
    if (p.depReturned) L.push({ at: p.soldAt, kind: "Deposit returned", item: p.name, amount: p.depReturned, trading: true });
  }
  for (const o of led.other) L.push({ at: o.at, kind: o.kind, item: "", amount: o.amount, trading: false });
  L.sort((a, b) => a.at - b.at);
  let bal = led.startBalance; L.forEach(e => { bal += e.amount; e.balance = bal; });
  R.ledger = L; R.goldNow = bal; R.goldStart = led.startBalance;
  R.cash7 = L.filter(e => e.trading && e.at >= NOW - 7 * D).reduce((a, e) => a + e.amount, 0);
  R.cash30 = L.filter(e => e.trading && e.at >= NOW - 30 * D).reduce((a, e) => a + e.amount, 0);

  /* holdings / inventory (everything you own and have not sold) */
  R.inventory = [];
  for (const l of led.lots) {
    const ps = posts.filter(p => p.lot === l.id);
    let units = l.units - ps.reduce((a, p) => a + p.soldC + p.soldP, 0);
    if (units <= 0) continue;
    const listed = ps.reduce((a, p) => a + p.unsold, 0), here = units - listed;
    const q = queueFor(l.itemId);
    const liveRaw = M.sellAt(l.itemId, Math.max(1, here || units), HYP.exitHorizon, HYP.exitMinChance);
    R.inventory.push({ lot: l, itemId: l.itemId, name: items[l.itemId].name, units, listed, here, locs: splitLoc(l, here), where: l.where, char: l.char, source: l.source, unitCost: l.unitCost,
      ageMs: NOW - l.at, pos: l.pos || null, live: cur ? liveRaw : null, hist: stale ? liveRaw : null, queued: !!q, gen: !!items[l.itemId].gen });
  }
  function queueFor(id) { return led.queue.find(q => q.itemId === id); }
  const tierWhy = () => ctx.tier === "unknown" ? "Market data age unknown: no automatic economic recommendation" :
    `Market data ${age(ctx.dataAge)} old: the last calculation (${when(NOW - ctx.dataAge)}) is historical — download before deciding`;
  const agingNote = () => ctx.tier === "aging" ? ` · data ${age(ctx.dataAge)} old` : "";

  /* sell decisions for held units (not listed, not queued) */
  R.posById = {}; R.positions.forEach(p => R.posById[p.itemId] = R.posById[p.itemId] || p);
  R.inventory.forEach(h => {
    const pos = h.pos ? R.positions.find(p => p.id === h.pos) : null;
    if (h.source === "For crafting") { h.decision = "KEEP"; h.why = "Reserved for Elixir of Agility ×30 (Craft list)"; return; }
    if (pos && pos.invalid) { h.decision = "CHECKING"; h.why = "Resale target no longer valid · checking live market…"; return; }
    if (!h.here) { h.decision = "LISTED"; h.why = "All listed"; return; }
    if (!cur) { h.decision = "NO ADVICE"; h.why = tierWhy(); return; }
    if (!h.live) { h.decision = "WAIT"; h.why = "Not enough data to price " + n(h.here) + " units"; return; }
    if (pos && pos.be !== null && h.live.price < pos.be) { h.decision = "WAIT"; h.why = `Sells in 24 h at ${g(h.live.price)}, below your break-even ${g(pos.be)}` + agingNote(); return; }
    if (items[h.itemId].trend <= -0.15) { h.decision = "WAIT"; h.why = "Price falling " + pct(items[h.itemId].trend) + " in 2 days" + agingNote(); return; }
    h.decision = "SELL"; h.why = `All ${n(h.here)} sell in 24 h at ${g(h.live.price)} (chance ${pct(h.live.chance)})` + agingNote();
    h.gross = h.here * h.live.price; h.net = net(h.gross); h.cut = h.gross - h.net;
    h.gain = h.unitCost === null ? null : h.net - Math.round(h.here * h.unitCost);
  });

  // v2.3: an entry queued in this session takes the units you hold and have not listed
  led.queue.forEach(q => { if (q.units === null) q.units = R.inventory.filter(h => h.itemId === q.itemId).reduce((a, h) => a + h.here, 0); });
  /* sell queue */
  R.queue = led.queue.map(q => {
    const it = items[q.itemId], ps = posts.filter(p => p.entry === q.id);
    const posted = ps.reduce((a, p) => a + p.units, 0), remaining = q.units - posted;
    const pos = R.positions.find(p => p.itemId === q.itemId && p.open) || null;
    const invalid = ctx.invalid.includes(q.itemId);
    const live = cur && !invalid && remaining > 0 ? M.sellAt(q.itemId, remaining, HYP.exitHorizon, HYP.exitMinChance) : null;
    let adv, advPrice = null, why = "", priceUsed = null;
    const manualAge = q.manualAt ? NOW - q.manualAt : null;
    if (remaining <= 0) { adv = "DONE"; why = "All units posted from this entry"; }
    else if (invalid) { adv = "CHECKING"; why = "Resale target invalidated · checking live market…"; }
    else if (!cur) { adv = "NO ADVICE"; why = tierWhy(); }
    else if (!live) { adv = "WAIT"; why = "Not enough data to price " + n(remaining) + " units"; }
    else if (pos && pos.be !== null && live.price < pos.be) { adv = "WAIT"; advPrice = live.price; why = `Live price ${g(live.price)} is below your break-even ${g(pos.be)}`; }
    else if (q.mode === "Minimum" && live.price < q.minimum) { adv = "WAIT"; advPrice = live.price; why = `Advice ${g(live.price)} is ${g(q.minimum - live.price)} under your minimum ${g(q.minimum)}`; }
    else if (it.trend <= -0.15) { adv = "WAIT"; advPrice = live.price; why = "Price falling " + pct(it.trend) + " in 2 days"; }
    else { adv = "SELL"; advPrice = live.price; why = `All ${n(remaining)} sell in 24 h at ${g(live.price)} · chance ${pct(live.chance)}`; }
    if (adv === "SELL" || adv === "WAIT") why += agingNote();
    // decision 4: on WAIT (or while checking / without advice) the price box stays EMPTY, whatever the mode
    priceUsed = adv !== "SELL" ? null : q.mode === "Manual" ? q.manual : advPrice;
    const manualChance = q.mode === "Manual" && cur && !invalid && remaining > 0 ? M.chance(q.itemId, remaining, q.manual, 24) : null;
    // a manual price is only turned into gold figures when the data can justify a chance to sell at it
    const manualNoSales = q.mode === "Manual" && manualChance && (manualChance.chance === null || manualChance.chance < 0.05);
    const gross = priceUsed !== null && remaining > 0 && !manualNoSales ? remaining * priceUsed : null;
    return Object.assign({}, q, { name: it.name, posts: ps, posted, remaining, pos, invalid, live, adv, advPrice, why, priceUsed, gross, net: gross === null ? null : net(gross),
      cut: gross === null ? null : Math.round(gross * CUT), manualNoSales, manualAge, manualWarn: manualAge !== null && manualAge > 72 * H, manualReconfirm: manualAge !== null && manualAge > 14 * D, manualChance });
  });
  // posts NOT made from a queue entry (they never consume one)
  R.postsOutsideQueue = posts.filter(p => p.status === "active" && !p.entry);

  /* My auctions */
  R.auctions = posts.filter(p => p.status === "active").map(p => {
    const ch = M.cheapest(p.itemId), pos = R.positions.find(x => x.lots.some(l => l.id === p.lot)) || null;
    const invalid = ctx.invalid.includes(p.itemId);
    let dec, why;
    if (invalid) { dec = "CHECKING"; why = "Resale target invalidated · checking live market…"; }
    else if (!cur) { dec = "NO ADVICE"; why = ctx.tier === "unknown" ? "Market data age unknown: cannot tell whether you are undercut" : `Market data ${age(ctx.dataAge)} old: undercuts are not current`; }
    else if (ch === null || p.price <= ch) { dec = "KEEP"; why = "You are the cheapest" + agingNote(); }
    else {
      const rp = ch - 1;
      if (pos && pos.be !== null && rp < pos.be) { dec = "WAIT"; why = `Undercut (cheapest ${g(ch)}); reposting at ${g(rp)} is below your break-even ${g(pos.be)}`; }
      else if (p.left < 3 * H) { dec = "REPOST"; why = `Undercut by ${g(p.price - ch)} · ${age(p.left)} left · repost at ${g(rp)} costs ${g(deposit(items, p.itemId, p.unsold, p.hours))} deposit`; }
      else { dec = "KEEP"; why = `Undercut by ${g(p.price - ch)}; ${age(p.left)} left, check again later`; }
    }
    return Object.assign({}, p, { cheapest: ch, dec, why, pos, valueGross: p.unsold * p.price, valueNet: net(p.unsold * p.price) });
  });

  /* shopping list */
  R.shopping = led.shopping.map(s => {
    const f = flips.find(x => x.itemId === s.itemId);
    let recommended = null, authorised = s.authorised, status = "";
    if (s.kind === "flip") {
      recommended = f ? f.units : 0;
      // a flip you accepted is re-checked at every export; if it is no longer offered it is NOT exported
      const ok = f && f.state === "offered";
      authorised = ok ? s.bought + recommended : s.bought;   // already bought + what is still recommended now
      status = ok ? "✓ re-checked at export " + clock(s.recheckedAt) : "Held at export: " + (f ? f.reasons[0][0] : "not found");
      s._ok = ok;
    }
    if (s.payAtMost === null) s.payAtMost = f ? f.payAtMost : 0;   // v2.3: accepted now: the flip's "pay at most"
    if (s.sim && s.kind === "flip") status = s._ok ? "✓ accepted now · checked again at the next export" : status;
    const remaining = Math.max(0, authorised - s.bought);
    const maxSpend = remaining * s.payAtMost;
    const cheapest = M.cheapest(s.itemId);
    let note = s.note;
    if (note && note.startsWith("Added anyway")) note = "Added anyway" + (f && f.state === "held" ? " · held back in Flips: " + f.reasons.map(r => r[0]).join(", ") : "");
    return Object.assign({}, s, { note, name: items[s.itemId].name, recommended, authorised, remaining, maxSpend, status, cheapest, grade: M.grade(s.itemId), flip: f || null, ageMs: NOW - s.addedAt });
  });
  R.shopMaxSpend = R.shopping.reduce((a, s) => a + s.maxSpend, 0);
  R.purchases = led.lots.filter(l => l.unitCost && !l.source.startsWith("Crafted") && !items[l.itemId].gen).map(l => ({ at: l.at, name: items[l.itemId].name, units: l.units, unitCost: l.unitCost, total: l.units * l.unitCost, source: l.source, pos: l.pos }))
    .sort((a, b) => b.at - a.at);

  /* craft */
  const matPrice = id => items[id].vendorBuy ? { price: items[id].vendorBuy, src: "vendor" } : { price: M.cheapest(id), src: "cheapest now" };
  R.recipes = RECIPES.map(r => {
    const mats = r.mats.map(([id, q]) => Object.assign({ id, q, name: items[id].name }, matPrice(id)));
    const cost = mats.reduce((a, m) => a + m.q * m.price, 0);
    const batch = 10, liveRaw = M.sellAt(r.product, batch, 24, HYP.exitMinChance), live = cur ? liveRaw : null;
    const sellNet = live ? net(live.price) : null, profit = live ? sellNet - cost : null;
    const oldMat = r.product === 3825 ? "Wild Steelbloom price 2 d old" : null;
    return Object.assign({}, r, { mats, cost, batch, live, hist: stale ? liveRaw : null, sellNet, profit, oldMat, sold24: M.sold24(r.product) });
  });
  R.craftList = CRAFT_LIST.map(c => {
    const r = R.recipes.find(x => x.product === c.product);
    const needs = r.mats.map(m => { const have = m.id === 3818 ? (led.lots.find(l => l.id === "H2") ? 40 : 0) : 0; const need = m.q * c.crafts;
      return { name: m.name, id: m.id, need, have, buy: Math.max(0, need - have), vendor: m.src === "vendor" }; });
    return { name: r.name, crafts: c.crafts, needs, recipe: r };
  });
  R.shuffles = SHUFFLES.map(s => { const buy = M.cheapest(s.from); const liveRaw = M.sellAt(s.to, 20, 24, HYP.exitMinChance), live = cur ? liveRaw : null;
    const per = live ? net(live.price) - buy * s.ratio : null; return Object.assign({}, s, { fromName: items[s.from].name, toName: items[s.to].name, buy, live, per }); });

  /* market & watch */
  R.marketRows = Object.keys(items).map(Number).filter(id => !items[id].gen && items[id].sales.length).map(id => ({ id, name: items[id].name, cat: items[id].cat,
    cheapest: M.cheapest(id), fair: items[id].fair, median: M.median24(id), sold24: M.sold24(id), trend: items[id].trend, grade: M.grade(id) }));
  R.watch = WATCH.map(w => { const ch = M.cheapest(w.itemId); const hit = w.rule === "below" ? ch < w.price : ch > w.price;
    return Object.assign({}, w, { name: items[w.itemId].name, cheapest: ch, fair: items[w.itemId].fair, trend: items[w.itemId].trend, hit }); });

  /* App accuracy: SYNTHETIC forecasts (P-08) — generated by a fixed PRNG, they are not anybody's real forecasts */
  const rr = rng(77); R.forecasts = [];
  for (let i = 0; i < 48; i++) { const c = 0.35 + rr() * 0.6; R.forecasts.push({ chance: c, sold: rr() < c - 0.05 }); }
  R.acc = { synthetic: true, count: R.forecasts.length, said: R.forecasts.reduce((a, f) => a + f.chance, 0) / R.forecasts.length, happened: R.forecasts.filter(f => f.sold).length };

  /* data & markets */
  R.markets = MARKETS;

  /* totals for Today / Results (always sums of the rows above) */
  const sumOpen = (k, f) => R.open.filter(f || (() => true)).reduce((a, p) => a + (p[k] || 0), 0);
  R.capitalAtCost = sumOpen("capitalAtCost");
  R.exitTotal = sumOpen("exit", p => p.exit !== null);
  R.exitCostCovered = sumOpen("remainingCost", p => p.exit !== null);
  R.exitMissing = R.open.filter(p => p.exit === null && p.remaining > 0);
  R.exitHistTotal = stale ? R.open.reduce((a, p) => a + (p.hist ? p.hist.exit : 0), 0) : null;
  R.depHeld = posts.reduce((a, p) => a + p.depHeld, 0);
  R.pendingConfirm = posts.reduce((a, p) => a + p.netP, 0);
  R.pendingUnits = posts.reduce((a, p) => a + p.soldP, 0);
  R.listedGross = R.auctions.reduce((a, x) => a + x.valueGross, 0);
  R.offered = flips.filter(f => f.state === "offered"); R.held = flips.filter(f => f.state === "held"); R.excluded = flips.filter(f => f.state === "excluded");
  R.sellNow = R.inventory.filter(h => h.decision === "SELL" && !h.queued);
  R.attention = R.open.filter(p => p.invalid || (p.remaining > 0 && p.tc.state !== "FULL") || (p.estTotal !== null && p.estTotal < 0) || p.expired > 0);
  return R;
}

/* preset diff: what changes if you pick another preset (computed on the same data) */
function presetDiff(scenario, from, to) {
  const A = build(scenario, { preset: from }), B = build(scenario, { preset: to });
  const params = Object.keys(PRESETS.normal).map(k => ({ key: k, label: PARAM_LABEL[k][0], unit: PARAM_LABEL[k][1], old: PRESETS[from][k], nw: PRESETS[to][k] }));
  const offA = A.offered.map(f => f.name), offB = B.offered.map(f => f.name);
  const sum = (R, k) => R.offered.reduce((a, f) => a + (f[k] || 0), 0);
  return { params, offA, offB, added: offB.filter(x => !offA.includes(x)), removed: offA.filter(x => !offB.includes(x)),
    spendA: sum(A, "cost"), spendB: sum(B, "cost"), expA: sum(A, "exp"), expB: sum(B, "exp"), unitsA: sum(A, "units"), unitsB: sum(B, "units"), A, B };
}

const AF = { BASE_CHANGES, build, presetDiff, SCENARIOS, PRESETS, PARAM_LABEL, PARAM_SIM, CUT, DEP_RATE, NOW, H, D, MIN, fmt: { g, n, pct, age, clock, day, when }, poissonTail, poissonBelow, lgamma,
  chanceFromInputs, breakEven, targetCoverage, TSTATE, HYP, dataTier, NEUTRAL, HISTORICAL, net, depositPer, ME };
if (typeof module !== "undefined" && module.exports) module.exports = AF; else root.AF = AF;
})(typeof window !== "undefined" ? window : globalThis);
