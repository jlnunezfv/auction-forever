/* UI helpers + window shell. Pure string rendering (also runs in node for check.js). FICTITIOUS DATA. */
(function (root) {
"use strict";
const AF = root.AF;
const { g, n, pct, age, clock, day, when } = AF.fmt;
const UI = root.AFUI = root.AFUI || {};
const esc = s => String(s === null || s === undefined ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const VCLS = { "NO ADVICE": "excl", SELL: "sell", BUY: "buy", OFFERED: "buy", WAIT: "wait", REPOST: "repost", KEEP: "keep", HOLD: "keep", SKIP: "skip", HELD: "skip", CHECKING: "chk", LISTED: "keep", DONE: "keep", EXCLUDED: "excl", "HELD BACK": "skip" };
const v = x => `<span class="v ${VCLS[x] || "keep"}">${esc(x)}</span>`;
const conf = c => `<span class="conf ${c}" title="${c === "A" ? "reliable" : c === "B" ? "approximate" : "little data"}">${c}</span>`;
function btn(label, o) { o = o || {};
  const cls = "btn" + (o.p ? " p" : "") + (o.d ? " d" : "") + (o.g ? " g" : "");
  const at = (o.go ? ` data-go="${esc(o.go)}"` : "") + (o.act ? ` data-act="${esc(o.act)}"` : "") + (o.sell ? ` data-sell="1"` : "") +
    (o.disabled ? " disabled" : "") + (o.title ? ` title="${esc(o.title)}"` : "") + (o.arg !== undefined ? ` data-arg="${esc(o.arg)}"` : "");
  return `<button class="${cls}"${at}>${label}</button>`; }
const est = '<span class="est" title="Estimate, not gold">(est.)</span>';
const m = (c, o) => c === null || c === undefined ? '<span class="muted">—</span>' : `<span class="${(o && o.cls) || (o && o.color ? (c > 0 ? "pos" : c < 0 ? "neg" : "") : "")}">${g(c, o)}</span>`;
function kpis(list) { return `<div class="kpis">${list.map(k => `<div class="kpi${k.cls ? " " + k.cls : ""}"${k.title ? ` title="${esc(k.title)}"` : ""}><span>${k.l}</span><b>${k.v}</b>${k.s ? `<small>${k.s}</small>` : ""}</div>`).join("")}</div>`; }
function banner(type, ic, text, right) { return `<div class="banner b-${type}"><span class="ic">${ic}</span><span class="bt">${text}</span>${right || ""}</div>`; }
/* table(): a header starting with "~" marks a SECONDARY column (P-01/P-13): hidden in small windows unless the user
   asks for all columns. "#" marks a numeric column. Secondary cells are tagged by position (rows without colspan). */
function table(head, rows, o) { o = o || {};
  const sec = head.map(h => h.startsWith("~")), hd = head.map(h => h.replace(/^~/, ""));
  let body = rows.join("");
  if (sec.some(Boolean)) body = rows.map(r => /colspan/.test(r) ? r : (() => { let i = -1; return r.replace(/<td(?=[ >])/g, m => { i++; return sec[i] ? '<td data-c2="1"' : m; }); })()).join("");
  return `<div class="tw${o.scroll ? " scroll" : ""}${sec.some(Boolean) ? " has-c2" : ""}"${o.style ? ` style="${o.style}"` : ""}><table><thead><tr>${hd.map((h, i) => { const num = h.startsWith("#"); return `<th${num ? ' class="n"' : ""}${sec[i] ? ' data-c2="1"' : ""}>${num ? h.slice(1) : h}</th>`; }).join("")}</tr></thead><tbody>${body || `<tr><td colspan="${head.length}" class="empty">${o.empty || "Nothing here."}</td></tr>`}</tbody></table></div>`; }
function tr(cells, o) { o = o || {};
  return `<tr${o.sel ? ' class="sel"' : o.cls ? ` class="${o.cls}"` : ""}${o.pick ? ` data-pick="${esc(o.pick)}"` : ""}>${cells.map(c => { if (c && typeof c === "object" && "n" in c) return `<td class="n${c.cls ? " " + c.cls : ""}">${c.n}</td>`; return `<td>${c === undefined ? "" : c}</td>`; }).join("")}</tr>`; }
const N = (x, cls) => ({ n: x, cls });
const kv = pairs => `<div class="kv">${pairs.map(([k, val]) => `<div>${k}</div><div>${val}</div>`).join("")}</div>`;
const sect = (t, right) => `<div class="secthead"><span class="sect">${t}</span>${right || ""}</div>`;
const card = (title, body, o) => `<section class="card${o && o.cls ? " " + o.cls : ""}"${o && o.area ? ` style="grid-area:${o.area}"` : ""}>${title ? `<h3>${title}</h3>` : ""}${body}</section>`;
// P-04: no valid probability => "Not enough data" (with the reason), never a number
const chanceTxt = r => !r ? '<span class="muted">—</span>' : r.chance === null || r.chance === undefined ? `<span class="muted" title="${esc(r.why || "")}">Not enough data${r.why ? " · " + esc(r.why) : ""}</span>` : pct(r.chance);
// P-06: aging (1–6 h) values carry their age; stale/unknown values that are still shown (observed prices) are dimmed
const dim = (R, html) => R.tier === "aging" ? `<span class="aged" title="Computed from market data ${age(R.ctx.dataAge)} old">${html}</span>` :
  (R.tier === "stale" || R.tier === "unknown") ? `<span class="old" title="Seen in a snapshot that is not current">${html}</span>` : html;
// P-06: a market-sensitive value from a stale snapshot is shown only as a timestamped historical calculation
const hist = (R, html) => `<span class="hist" title="Last historical calculation (${when(R.snapshotAt)}), not a current price">${html} <small>last calc. ${when(R.snapshotAt)} · historical</small></span>`;
const empty = (what, why, action) => `<div class="emptystate"><b>${what}</b><div class="muted">${why}</div>${action || ""}</div>`;
Object.assign(UI, { esc, v, conf, btn, est, m, kpis, banner, table, tr, N, kv, sect, card, chanceTxt, dim, hist, empty, g, n, pct, age, clock, day, when });

/* ---------------- information architecture (UX-PO-01) ---------------- */
UI.DESTS = [
  ["today", "Today", "⌂", [["today", "Today"]]],
  ["sell", "Sell", "$", [["auctions", "My auctions"], ["inventory", "Inventory"], ["positions", "Positions"], ["queue", "Sell queue"]]],
  ["buy", "Buy", "+", [["flips", "Flips"], ["shopping", "Shopping list"]]],
  ["craft", "Craft", "⚗", [["recipes", "Recipes"], ["shuffle", "Shuffle"], ["craftlist", "Craft list"]]],
  ["results", "Results", "◎", [["overview", "Overview"], ["trades", "Trades"], ["profit", "Profit"], ["ledger", "Gold ledger"]]],
  ["market", "Market", "▦", [["items", "Items"], ["watchlist", "Watchlist"]]],
  ["data", "Data", "≡", [["status", "Status"], ["downloads", "Downloads"], ["ingame", "In-game scans"], ["addonsync", "Addon sync"], ["log", "Log"], ["maintenance", "Maintenance"]], "app"],
  ["settings", "Settings", "⚙", [["essentials", "Essentials"], ["preferences", "Preferences"], ["strategy", "Strategy"], ["advanced", "Advanced"], ["files", "Files & addons"]], "app"],
  ["help", "Help", "?", [["start", "Getting started"], ["workflow", "Game and app workflow"], ["glossary", "Glossary"], ["formulas", "Formulas & methodology"], ["shortcuts", "Shortcuts"], ["release", "Release notes"]], "app"],
  ["lab", "Lab", "⚑", [["lab_accuracy", "App accuracy"], ["lab_validation", "Validation Center"], ["lab_profiling", "Profiling"]], "dev"],
];
UI.SHORTCUTS = {
  classic: { today: "Ctrl+1", sell: "Ctrl+2", buy: "Ctrl+3", results: "Ctrl+4", market: "Ctrl+5", data: "Ctrl+6", settings: "Ctrl+7", help: "Ctrl+8" },
  "new": { today: "Ctrl+1", sell: "Ctrl+2", buy: "Ctrl+3", craft: "Ctrl+4", results: "Ctrl+5", market: "Ctrl+6", data: "Ctrl+7", settings: "Ctrl+8", help: "F1" },
};

/* ---------------- shell ---------------- */
function signals(R) {
  const c = R.ctx, out = [];
  if (c.dataAge === null) out.push(`<span class="sig bad" title="The downloaded snapshot has no timestamp"><i class="dot d-bad"></i>Data: age unknown</span>`);
  else if (c.dataAge > 6 * AF.H) out.push(`<span class="sig bad" title="Estimates are historical"><i class="dot d-bad"></i>Data ${age(c.dataAge)} old (scan ${clock(R.snapshotAt)})</span>`);
  else if (c.dataAge > 60 * AF.MIN) out.push(`<span class="sig warn"><i class="dot d-warn"></i>Data ${age(c.dataAge)} old (scan ${clock(R.snapshotAt)})</span>`);
  else out.push(`<span class="sig"><i class="dot d-ok"></i>Data ${age(c.dataAge)} (scan ${clock(R.snapshotAt)})</span>`);
  out.push(`<span class="sig">In-game scan ${clock(c.scanInGame)}</span>`);
  if (c.sync === "pending") out.push(`<span class="sig info" data-go="addonsync">Written to Data.lua ${clock(c.written)} — type /reload</span>`);
  else if (c.sync === "error") out.push(`<span class="sig bad" data-go="addonsync"><i class="dot d-bad"></i>Data.lua not written — Retry</span>`);
  else out.push(`<span class="sig" title="Whether the game has loaded it cannot be known yet">Data.lua written ${clock(c.written)} · loaded in game: unknown</span>`);
  return out.join('<span class="sep">·</span>');
}
UI.win = function (st, R, o) {
  const dests = UI.DESTS.filter(d => d[4] !== "dev" || st.dev);
  const keys = UI.SHORTCUTS[st.scheme || "new"];
  const dest = UI.DESTS.find(d => d[0] === o.dest);
  let side = `<div class="it tog" data-act="side" title="${st.sideOpen ? "Collapse" : "Expand"} navigation"><span class="ico">${st.sideOpen ? "«" : "☰"}</span><span class="lbl">${st.sideOpen ? "Collapse" : "Menu"}</span></div>`, lastGrp = null;
  for (const d of dests) {
    const grp = d[4] || "main";
    if (grp !== lastGrp && grp !== "main") side += `<div class="grp">${grp === "app" ? "APP" : "DEVELOPER"}</div>`;
    lastGrp = grp;
    const badge = d[0] === "today" && o.badge ? `<span class="badge">${o.badge}</span>` : "";
    side += `<div class="it${d[0] === o.dest ? " on" : ""}" data-go="${d[3][0][0]}" title="${d[1]} ${keys[d[0]] || ""}"><span class="ico">${d[2]}</span><span class="lbl">${d[1]}</span>${badge}<small>${keys[d[0]] || ""}</small></div>`;
  }
  const subs = dest && dest[3].length > 1 ? `<div class="subnav">${dest[3].map(([k, l]) => `<span class="${k === o.sub ? "on" : ""}" data-go="${k}">${l}</span>`).join("")}</div>` : "";
  const sc = AF.SCENARIOS.find(s => s[0] === R.ctx.scenario);
  // P-02: app text size multiplies the Windows scaling (it never replaces it). Simulated as zoom of the window content.
  const ts = (st.ts || 100) / 100, cls = ["win", st.density === "compact" ? "dense" : "", st.sideOpen ? "side-open" : "", st.allCols ? "allcols" : "", st.detail ? "detail-on" : ""].filter(Boolean).join(" ");
  const wz = ts === 1 ? `width:${st.w}px;height:${st.h}px` : `width:${Math.floor(st.w / ts)}px;height:${Math.floor(st.h / ts)}px;zoom:${ts}`;
  return `<div class="${cls}" data-theme="${st.theme}" data-ts="${ts}" style="${wz}">
<div class="titlebar">Auction Forever 2.1 — ${esc(R.me.market)} · ${esc(R.me.region)}-${esc(R.me.realm)}<span class="proto-tag">PROTOTYPE v2.2 · FICTITIOUS DATA</span><span class="dots">— ☐ ✕</span></div>
<div class="topbar"><span class="navbtn" data-act="back" title="Back (Alt+←)">◀</span><span class="navbtn" title="Forward (Alt+→)">▶</span>
<span class="search" data-act="palette">Search items and pages…<kbd>Ctrl+K</kbd></span><span class="chip house">${esc(R.me.market)} · ${esc(R.me.region)} ▾</span>
<span class="ctx">${signals(R)}</span></div>
<div class="body"><div class="sideback" data-act="side" title="Close navigation"></div><nav class="side">${side}<div class="foot">Price Broker 2.13.0 ✓<br>Scanner 1.10.0 ✓</div></nav>
<div class="main">${subs}<div class="page${o.wide ? " wide" : ""}">${o.content}</div></div></div>
<div class="statusbar"><span>Scenario: <b>${esc(sc ? sc[1] : "")}</b></span><span class="sb2">Risk preset: ${esc(AF.PRESETS[R.ctx.preset] ? R.ctx.preset[0].toUpperCase() + R.ctx.preset.slice(1) : "")}</span><span class="sb2">Now: Sun 20 Dec ${clock(R.NOW)}</span><span class="grow"></span><span class="fict">FICTITIOUS DATA</span></div>
${o.modal || ""}</div>`;
};
UI.head = (title, sub, right) => `<div class="phead"><h1 class="h1">${title}</h1>${sub ? `<span class="sub">${sub}</span>` : ""}<span class="grow"></span>${right || ""}</div>`;
UI.modal = (title, body, foot, o) => `<div class="modal-bg"><div class="modal${o && o.wide ? " wide" : ""}" role="dialog" aria-label="${esc(title)}"><div class="mh"><b>${title}</b><span class="grow"></span><span class="x" data-act="closeModal">✕</span></div><div class="mb">${body}</div><div class="mf">${foot}</div></div></div>`;
UI.dataBanner = function (R) {
  const c = R.ctx, keep = '<span class="muted"> Costs, purchases, confirmed sales and history are unaffected.</span>';
  if (R.tier === "unknown") return banner("bad", "?", "<b>Market data age unknown.</b> No automatic economic recommendation: no chances, no exit values, no flips and no sell advice until a dated download." + keep, btn("Download now (Ctrl+D)", { act: "noop" }));
  if (R.tier === "stale") return banner("bad", "!", `<b>Market data is ${age(c.dataAge)} old</b> (snapshot ${when(R.snapshotAt)}). Market-sensitive estimates are shown only as the <b>last historical calculation</b> with its time — never as a current price or action. Flips need data under 6 h.` + keep, btn("Download now (Ctrl+D)", { act: "noop" }));
  if (R.tier === "aging") return banner("warn", "!", `<b>Market data is ${age(c.dataAge)} old</b> (snapshot ${clock(R.snapshotAt)}). Prices, chances and exit values below are computed from it: check before acting.`, btn("Download now", { act: "noop" }));
  return "";
};
UI.syncBanner = function (R) {
  const c = R.ctx;
  if (c.sync === "pending") return banner("info", "i", `Saved ${clock(c.saved)} · written to Data.lua ${clock(c.written)} (${c.pendingChanges} changes). Type <b>/reload</b> in the game to load them. <span class="muted">Whether the game loaded it is not shown yet.</span>`);
  if (c.sync === "error") return banner("bad", "✕", `<b>Saved in the app, but Data.lua could not be written.</b> ${esc(c.writeError)} The game still has the previous file.`, btn("Retry now", { act: "noop" }));
  return "";
};
})(typeof window !== "undefined" ? window : globalThis);
