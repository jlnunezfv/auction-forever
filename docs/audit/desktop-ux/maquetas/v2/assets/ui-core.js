/* UI helpers + window shell. Pure string rendering (also runs in node for check.js). FICTITIOUS DATA. */
(function (root) {
"use strict";
const AF = root.AF;
const { g, n, pct, age, clock, day, when } = AF.fmt;
const UI = root.AFUI = root.AFUI || {};
const esc = s => String(s === null || s === undefined ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const VCLS = { SELL: "sell", BUY: "buy", OFFERED: "buy", WAIT: "wait", REPOST: "repost", KEEP: "keep", HOLD: "keep", SKIP: "skip", HELD: "skip", CHECKING: "chk", LISTED: "keep", DONE: "keep", EXCLUDED: "excl", "HELD BACK": "skip" };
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
function table(head, rows, o) { o = o || {};
  return `<div class="tw${o.scroll ? " scroll" : ""}"${o.style ? ` style="${o.style}"` : ""}><table><thead><tr>${head.map(h => { const num = h.startsWith("#"); return `<th${num ? ' class="n"' : ""}>${num ? h.slice(1) : h}</th>`; }).join("")}</tr></thead><tbody>${rows.join("") || `<tr><td colspan="${head.length}" class="empty">${o.empty || "Nothing here."}</td></tr>`}</tbody></table></div>`; }
function tr(cells, o) { o = o || {};
  return `<tr${o.sel ? ' class="sel"' : o.cls ? ` class="${o.cls}"` : ""}${o.pick ? ` data-pick="${esc(o.pick)}"` : ""}>${cells.map(c => { if (c && typeof c === "object" && "n" in c) return `<td class="n${c.cls ? " " + c.cls : ""}">${c.n}</td>`; return `<td>${c === undefined ? "" : c}</td>`; }).join("")}</tr>`; }
const N = (x, cls) => ({ n: x, cls });
const kv = pairs => `<div class="kv">${pairs.map(([k, val]) => `<div>${k}</div><div>${val}</div>`).join("")}</div>`;
const sect = (t, right) => `<div class="secthead"><span class="sect">${t}</span>${right || ""}</div>`;
const card = (title, body, o) => `<section class="card${o && o.cls ? " " + o.cls : ""}"${o && o.area ? ` style="grid-area:${o.area}"` : ""}>${title ? `<h3>${title}</h3>` : ""}${body}</section>`;
const chanceTxt = r => !r ? '<span class="muted">—</span>' : r.chance === null || r.chance === undefined ? `<span class="muted" title="${esc(r.why || "")}">— ${esc(r.why || "")}</span>` : pct(r.chance);
const dim = (R, html) => (R.ctx.dataAge === null || R.ctx.dataAge > 60 * AF.MIN) ? `<span class="old" title="Computed from old data">${html}</span>` : html;
const empty = (what, why, action) => `<div class="emptystate"><b>${what}</b><div class="muted">${why}</div>${action || ""}</div>`;
Object.assign(UI, { esc, v, conf, btn, est, m, kpis, banner, table, tr, N, kv, sect, card, chanceTxt, dim, empty, g, n, pct, age, clock, day, when });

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
  let side = "", lastGrp = null;
  for (const d of dests) {
    const grp = d[4] || "main";
    if (grp !== lastGrp && grp !== "main") side += `<div class="grp">${grp === "app" ? "APP" : "DEVELOPER"}</div>`;
    lastGrp = grp;
    const badge = d[0] === "today" && o.badge ? `<span class="badge">${o.badge}</span>` : "";
    side += `<div class="it${d[0] === o.dest ? " on" : ""}" data-go="${d[3][0][0]}" title="${d[1]} ${keys[d[0]] || ""}"><span class="ico">${d[2]}</span><span class="lbl">${d[1]}</span>${badge}<small>${keys[d[0]] || ""}</small></div>`;
  }
  const subs = dest && dest[3].length > 1 ? `<div class="subnav">${dest[3].map(([k, l]) => `<span class="${k === o.sub ? "on" : ""}" data-go="${k}">${l}</span>`).join("")}</div>` : "";
  const sc = AF.SCENARIOS.find(s => s[0] === R.ctx.scenario);
  return `<div class="win" data-theme="${st.theme}" style="width:${st.w}px;height:${st.h}px">
<div class="titlebar">Auction Forever 2.1 — ${esc(R.me.market)} · ${esc(R.me.region)}-${esc(R.me.realm)}<span class="proto-tag">PROTOTYPE v2 · FICTITIOUS DATA</span><span class="dots">— ☐ ✕</span></div>
<div class="topbar"><span class="navbtn" data-act="back" title="Back (Alt+←)">◀</span><span class="navbtn" title="Forward (Alt+→)">▶</span>
<span class="search" data-act="palette">Search items and pages…<kbd>Ctrl+K</kbd></span><span class="chip house">${esc(R.me.market)} · ${esc(R.me.region)} ▾</span>
<span class="ctx">${signals(R)}</span></div>
<div class="body"><nav class="side">${side}<div class="foot">Price Broker 2.12.0 ✓<br>Scanner 1.10.0 ✓</div></nav>
<div class="main">${subs}<div class="page${o.wide ? " wide" : ""}">${o.content}</div></div></div>
<div class="statusbar"><span>Scenario: <b>${esc(sc ? sc[1] : "")}</b></span><span>Risk preset: ${esc(AF.PRESETS[R.ctx.preset] ? R.ctx.preset[0].toUpperCase() + R.ctx.preset.slice(1) : "")}</span><span>Now: Sun 20 Dec ${clock(R.NOW)}</span><span class="grow"></span><span class="fict">FICTITIOUS DATA</span></div>
${o.modal || ""}</div>`;
};
UI.head = (title, sub, right) => `<div class="phead"><h1 class="h1">${title}</h1>${sub ? `<span class="sub">${sub}</span>` : ""}<span class="grow"></span>${right || ""}</div>`;
UI.modal = (title, body, foot, o) => `<div class="modal-bg"><div class="modal${o && o.wide ? " wide" : ""}" role="dialog" aria-label="${esc(title)}"><div class="mh"><b>${title}</b><span class="grow"></span><span class="x" data-act="closeModal">✕</span></div><div class="mb">${body}</div><div class="mf">${foot}</div></div></div>`;
UI.dataBanner = function (R) {
  const c = R.ctx;
  if (c.dataAge === null) return banner("bad", "?", "<b>Market data age unknown.</b> The last download has no timestamp, so the app shows no chances and offers no flips.", btn("Download now (Ctrl+D)", { act: "noop" }));
  if (c.dataAge > 6 * AF.H) return banner("warn", "!", `<b>Market data is ${age(c.dataAge)} old</b> (scan ${clock(R.snapshotAt)}). Values are dimmed; flips need data under 6 h.`, btn("Download now (Ctrl+D)", { act: "noop" }));
  if (c.dataAge > 60 * AF.MIN) return banner("warn", "!", `Market data is ${age(c.dataAge)} old. Values are dimmed.`, btn("Download now", { act: "noop" }));
  return "";
};
UI.syncBanner = function (R) {
  const c = R.ctx;
  if (c.sync === "pending") return banner("info", "i", `Saved ${clock(c.saved)} · written to Data.lua ${clock(c.written)} (${c.pendingChanges} changes). Type <b>/reload</b> in the game to load them. <span class="muted">Whether the game loaded it is not shown yet.</span>`);
  if (c.sync === "error") return banner("bad", "✕", `<b>Saved in the app, but Data.lua could not be written.</b> ${esc(c.writeError)} The game still has the previous file.`, btn("Retry now", { act: "noop" }));
  return "";
};
})(typeof window !== "undefined" ? window : globalThis);
