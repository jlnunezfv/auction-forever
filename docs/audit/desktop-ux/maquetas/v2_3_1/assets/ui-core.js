/* UI helpers + window shell. Pure string rendering (also runs in node for check.js). FICTITIOUS DATA. */
(function (root) {
"use strict";
const AF = root.AF;
const { g, n, pct, age, clock, day, when } = AF.fmt;
const UI = root.AFUI = root.AFUI || {};
const esc = s => String(s === null || s === undefined ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const VCLS = { "NO ADVICE": "excl", SELL: "sell", BUY: "buy", OFFERED: "buy", WAIT: "wait", REPOST: "repost", KEEP: "keep", HOLD: "keep", SKIP: "skip", HELD: "skip", CHECKING: "chk", LISTED: "keep", DONE: "keep", EXCLUDED: "excl", "HELD BACK": "skip" };
/* v2.3: while the live market is being checked the advice stays WAIT (do not act) and no price is shown */
const v = x => x === "CHECKING" ? `<span class="v wait" data-adv="WAIT">WAIT</span><span class="chk small" data-checking="1"> checking live market…</span>` : `<span class="v ${VCLS[x] || "keep"}" data-adv="${esc(x)}">${esc(x)}</span>`;
const conf = c => `<span class="conf ${c}" title="${c === "A" ? "reliable" : c === "B" ? "approximate" : "little data"}">${c}</span>`;
function btn(label, o) { o = o || {};
  // v2.3: a button with no real effect in the prototype (noop / toast) is marked SIMULATED, never shown as operative
  const sim = o.sim || o.act === "noop" || o.act === "toast";
  const cls = "btn" + (o.p ? " p" : "") + (o.d ? " d" : "") + (o.g ? " g" : "") + (sim ? " simbtn" : "");
  const at = (o.go ? ` data-go="${esc(o.go)}"` : "") + (o.act ? ` data-act="${esc(o.act)}"` : "") + (o.fid ? ` data-fid="${esc(o.fid)}"` : "") + (o.sell ? ` data-sell="1"` : "") +
    (o.disabled ? " disabled" : "") + (o.id ? ` id="${esc(o.id)}"` : "") + ` title="${esc((o.title || "") + (sim ? (o.title ? " · " : "") + "Simulated in the prototype: no real effect" : ""))}"` + (o.arg !== undefined ? ` data-arg="${esc(o.arg)}"` : "");
  return `<button class="${cls}"${at}>${label}${sim ? '<sup class="simtag" aria-label="simulated">SIM</sup>' : ""}</button>`; }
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
UI.adviceOf = (R, id) => { const h = (R.inventory || []).find(x => x.itemId === id && x.here) || (R.inventory || []).find(x => x.itemId === id); return h ? h.decision : null; };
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
UI.QUICK = [["today", "Today"], ["queue", "Sell queue"], ["flips", "Flips"], ["shopping", "Shopping list"], ["overview", "Results"]];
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
  const sy = UI.syncModel(R);
  out.push(`<span class="sig ${sy.cls}" data-go="addonsync" title="App → Data.lua → /reload → game"><i class="dot d-${sy.dot}"></i>${sy.short}</span>`);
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
    side += `<div class="it${d[0] === o.dest ? " on" : ""}" role="link" aria-current="${d[0] === o.dest ? "page" : "false"}" aria-label="${d[1]}" data-go="${d[3][0][0]}" title="${d[1]} ${keys[d[0]] || ""}"><span class="ico">${d[2]}</span><span class="lbl">${d[1]}</span>${badge}<small>${keys[d[0]] || ""}</small></div>`;
  }
  const subs = dest && dest[3].length > 1 ? `<div class="subnav" role="tablist" aria-label="${esc(dest[1])} pages">${dest[3].map(([k, l]) => `<span role="tab" aria-selected="${k === o.sub}" class="${k === o.sub ? "on" : ""}" data-go="${k}">${l}</span>`).join("")}</div>` : "";
  // v2.3: in narrow windows (sidebar reduced to icons) a compact bar keeps the NAMES of the frequent tasks visible
  const quick = `<div class="quick" role="toolbar" aria-label="Frequent tasks">${UI.QUICK.map(([k, l, d]) => `<span class="${o.sub === k || (k === "today" && o.dest === "today") ? "on" : ""}" data-go="${k}" title="${esc(l)}">${l}</span>`).join("")}<span class="more" data-act="side" title="All destinations">More ☰</span></div>`;
  const sc = AF.SCENARIOS.find(s => s[0] === R.ctx.scenario);
  // P-02: app text size multiplies the Windows scaling (it never replaces it). Simulated as zoom of the window content.
  const ts = (st.ts || 100) / 100, cls = ["win", st.density === "compact" ? "dense" : "", st.sideOpen ? "side-open" : "", st.allCols ? "allcols" : "", st.detail ? "detail-on" : ""].filter(Boolean).join(" ");
  const wz = ts === 1 ? `width:${st.w}px;height:${st.h}px` : `width:${Math.floor(st.w / ts)}px;height:${Math.floor(st.h / ts)}px;zoom:${ts}`;
  return `<div class="${cls}" data-theme="${st.theme}" data-ts="${ts}" style="${wz}">
<div class="titlebar">Auction Forever 2.1 — ${esc(R.me.market)} · ${esc(R.me.region)}-${esc(R.me.realm)}<span class="proto-tag">PROTOTYPE v2.3.1 · FICTITIOUS DATA</span><span class="dots">— ☐ ✕</span></div>
<div class="topbar"><span class="navbtn" data-act="back" title="Back (Alt+←)">◀</span><span class="navbtn" title="Forward (Alt+→)">▶</span>
<span class="search" data-act="palette">Search items and pages…<kbd>Ctrl+K</kbd></span><span class="chip house">${esc(R.me.market)} · ${esc(R.me.region)} ▾</span>
<span class="ctx">${signals(R)}</span></div>
<div class="body"><div class="sideback" data-act="side" title="Close navigation"></div><nav class="side" aria-label="Destinations">${side}<div class="foot">Price Broker 2.13.0 ✓<br>Scanner 1.10.0 ✓</div></nav>
<div class="main">${quick}${subs}<div class="page${o.wide ? " wide" : ""}">${o.content}</div></div></div>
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
/* v2.3: one model of the App → Data.lua → /reload → game stages, used by every view (top bar, Today, Shopping list,
   Sell queue, Addon sync). "Loaded in game" is said only with evidence (the addon's receipt), never inferred. */
UI.syncModel = function (R) {
  const c = R.ctx, ch = c.pendingChanges || 0, chs = `${ch} change${ch === 1 ? "" : "s"}`, sim = c.sim ? ' <span class="synth" title="Simulated in this prototype">SIMULATED</span>' : "";
  // v2.3.1: six distinct stages; "loaded" only with the addon's receipt, never inferred
  const S = {
    saved:   { cls: "info", dot: "info", short: "Saved in the app · not written yet", steps: ["done", "", "", ""], text: `Saved in the app ${clock(c.saved)} (${chs}). Data.lua is not written yet.` },
    writing: { cls: "info", dot: "info", short: "Writing Data.lua…", steps: ["done", "now", "", ""], text: `Saved in the app (${chs}). Writing Data.lua…${c.resumed ? " (the write was interrupted by a reload of the window and is checked again; nothing is added twice)" : ""}` },
    pending: { cls: "info", dot: "info", short: `Written ${clock(c.written)} · type /reload`, steps: ["done", "done", "now", ""], text: `Saved and written to Data.lua ${clock(c.written)} (${chs}). Type <b>/reload</b> in the game to load them. Loaded in game: <b>not confirmed yet</b> (no receipt from the addon).` },
    error:   { cls: "bad", dot: "bad", short: "Data.lua not written — Retry", steps: ["done", "bad", "", ""], text: `<b>Saved in the app, but Data.lua could not be written</b> (${chs} waiting). ${esc(c.writeError || "")} The game still has the previous file.` },
    loaded:  { cls: "", dot: "ok", short: `Loaded in game ${clock(c.loadedAt)} (receipt)`, steps: ["done", "done", "done", "done"], text: `Loaded in game ${clock(c.loadedAt)}: Price Broker reported this file in its receipt. No changes waiting.` },
    ok:      { cls: "", dot: "ok", short: `Data.lua written ${clock(c.written)} · loaded: unknown`, steps: ["done", "done", "", "unk"], text: `Data.lua written ${clock(c.written)}. Whether the game loaded it is unknown (no receipt yet).` },
  };
  const m = Object.assign({}, S[c.sync] || S.ok);
  m.stage = S[c.sync] ? c.sync : "ok"; m.sim = sim;
  m.labels = ["Saved in the app", m.stage === "error" ? "Data.lua NOT written" : m.stage === "saved" ? "Data.lua not written yet" : m.stage === "writing" ? "Writing Data.lua…" : "Written to Data.lua", m.stage === "pending" ? "Type /reload" : "/reload", m.stage === "loaded" ? "Loaded (receipt)" : "Loaded in game: " + (m.stage === "ok" ? "unknown" : "not yet")];
  return m;
};
/* v2.3.1: Today's recommendations that need the current Data.lua in the game wait while it is not written or not loaded */
UI.syncBlocks = R => ["saved", "writing", "pending", "error"].includes(R.ctx.sync);
UI.rehearse = st => `<button class="btn g rehearse${st && st.failNext ? " on" : ""}" data-act="failNext" data-fid="failNext" title="Rehearsal: the next write of Data.lua fails, so you can try Retry">${st && st.failNext ? "✓ Next write will fail (rehearsal)" : "Rehearse: next write fails"}</button>`;
UI.syncSteps = R => { const m = UI.syncModel(R);
  return `<div class="steps" data-sync="${m.stage}" aria-label="Sync stages">${m.labels.map((l, i) => `<span class="${m.steps[i] === "unk" ? "" : m.steps[i]}">${l}</span>`).join("")}${m.sim}</div>`; };
UI.syncBanner = function (R) {
  const m = UI.syncModel(R), c = R.ctx;
  if (m.stage === "ok") return "";
  const right = m.stage === "error" ? btn("Retry now", { act: "syncRetry", p: 1 }) : m.stage === "pending" && c.sim ? btn("Simulate: addon receipt arrives", { act: "syncLoaded", g: 1, title: "Simulated evidence: the game reports it loaded this Data.lua" }) : "";
  return banner(m.stage === "error" ? "bad" : m.stage === "loaded" ? "ok" : "info", m.stage === "error" ? "✕" : m.stage === "loaded" ? "✓" : "i", m.text + m.sim, right);
};
/* v2.3: command palette with real filtering. Results: items (open the item sheet), pages, a few actions. */
UI.palHits = function (R, q, dev) {
  const toks = String(q || "").toLowerCase().split(/\s+/).filter(Boolean), hit = l => toks.every(t => l.toLowerCase().includes(t));
  const out = [];
  const inv = {}; (R.inventory || []).forEach(h => { inv[h.itemId] = inv[h.itemId] || { u: 0, d: h.decision }; inv[h.itemId].u += h.units; });
  Object.keys(R.items).map(Number).forEach(id => { const it = R.items[id]; if (it && it.name && hit(it.name)) out.push({ kind: "Item", label: it.name, extra: inv[id] ? `${inv[id].d} · ${n(inv[id].u)} held` : "item sheet", go: "item", item: id }); });
  (UI.SCREENS || []).filter(s => s.group !== "States & dialogs" && (s.dest !== "lab" || dev) && !/·/.test(s.label)).forEach(s => { if (hit(s.label + " " + s.group)) out.push({ kind: "Page", label: s.label, extra: s.group, go: s.key }); });
  (R.offered || []).forEach(f => { if (!f.accepted && hit("accept flip " + f.name)) out.push({ kind: "Action", label: `Accept flip: ${f.name}`, extra: "opens it in Flips", act: "accept", arg: f.itemId }); });
  const rank = x => (toks.length && x.label.toLowerCase().startsWith(toks[0]) ? 0 : 1) + (x.kind === "Item" ? 0 : x.kind === "Page" ? 0.5 : 0.8);
  return (toks.length ? out.sort((a, b) => rank(a) - rank(b)) : out.filter(x => x.kind === "Page")).slice(0, 8);
};
UI.palList = function (R, pal, st) {
  const hits = UI.palHits(R, pal.q, st && st.dev); if (st) st.palHits = hits;
  const sel = Math.min(pal.sel || 0, Math.max(0, hits.length - 1));
  return `<div id="pallist" role="listbox" aria-label="Results">${hits.length ? hits.map((x, i) => `<div role="option" aria-selected="${i === sel}" class="${i === sel ? "sel" : ""}" data-act="palOpen" data-arg="${i}" data-kind="${x.kind}">${esc(x.label)} <span class="muted">· ${x.kind}${x.extra ? " · " + esc(x.extra) : ""}</span></div>`).join("") : '<div class="muted">No results.</div>'}</div>`;
};
UI.paletteBox = (R, pal, st) => `<div class="pal-bg" data-act="palClose"></div><div class="palette" role="dialog" aria-label="Search items, pages and actions">
  <input id="palq" data-autofocus="1" role="combobox" aria-expanded="true" aria-controls="pallist" autocomplete="off" value="${esc(pal.q)}" placeholder="Search items, pages and actions…">${UI.palList(R, pal, st)}
  <div class="muted small">↑ ↓ choose · <b>Enter</b> opens · <b>Esc</b> returns to the screen you were on</div></div>`;

/* v2.3: B2a future scenario. Installation and spending limit are SEPARATE decisions: choosing an installation never
   raises the limit. Cancel, ✕ and Esc close without saving; Confirm only changes the displayed value and logs one
   simulated audit entry. Automatic flips stay LOCKED whatever is chosen. */
UI.installModal = (R, st) => { const d = st.draft && st.draft.inst !== undefined ? st.draft.inst : st.install;
  const opt = (v, l, x) => `<label class="radio"><input type="radio" name="inst" value="${esc(v)}" ${d === v ? "checked" : ""}> <b>${l}</b> <span class="muted small">${x}</span></label>`;
  return UI.modal("Installation allowed for automatic purchases <span class=\"synth\">B2a · SIMULATED</span>",
  `<p class="muted">Only one installation may make automatic purchases for this account and region. This choice does <b>not</b> change the spending limit (now ${g(st.autoCap || 0)} per 24 h).</p>
   ${opt("I7Q2 (this PC)", "I7Q2 — this PC", "checked 20-12 19:40")}${opt("K2M9 (laptop)", "K2M9 — laptop", "last seen 12-12")}
   ${kv([["Before", `<b>${esc(st.install || "none")}</b>`], ["After", `<b data-after-inst>${esc(d || "none")}</b>`], ["Spending limit", `${g(st.autoCap || 0)} per 24 h · unchanged`]])}${UI.locked({ compact: 1 })}`,
  btn("Cancel", { g: 1, act: "closeModal" }) + btn("Confirm installation", { p: 1, act: "confirmInstall", id: "confInst" })); };
/* gold amount typed by the user → copper. Never rounds: more precision than 1 copper (4 decimals) is refused. */
UI.parseGold = raw => { const t = String(raw === undefined || raw === null ? "" : raw).trim().replace(",", ".");
  if (t === "") return { ok: false, err: "Enter an amount in gold (0 = no automatic purchase)." };
  if (/^-/.test(t)) return { ok: false, err: "The limit cannot be negative." };
  const r0 = String(raw).trim();
  if ((r0.match(/[,.]/g) || []).length > 1) return { ok: false, err: "No thousands separators: type 1000, not 1,000 or 1.000." };
  if (/^[1-9]\d{0,2}[,.]\d{3}$/.test(r0)) return { ok: false, err: "Ambiguous: thousands or decimals? Type 1000 for a thousand, or 1.5 (no thousands separator)." };
  if (!/^\d+(\.\d+)?$/.test(t)) return { ok: false, err: "Use digits only, for example 20 or 2.5." };
  const [i, f = ""] = t.split(".");
  if (f.length > 4 && /[1-9]/.test(f.slice(4))) return { ok: false, err: "More precise than 1 copper: not rounded. Use at most 4 decimals (1c = 0.0001g)." };
  if (i.replace(/^0+/, "").length > 7) return { ok: false, err: "Too large: at most 9,999,999g." };
  const copper = (+i) * 10000 + (+((f + "0000").slice(0, 4)));
  return { ok: true, copper }; };
UI.capPreview = (st) => { const raw = st.draft && st.draft.cap !== undefined ? st.draft.cap : String((st.autoCap || 0) / 10000), p = UI.parseGold(raw);
  return { raw, p, after: p.ok ? g(p.copper) : "—", changed: p.ok && p.copper !== (st.autoCap || 0) }; };
UI.capModal = (R, st) => { const c = UI.capPreview(st);
  return UI.modal("Automatic spending limit per 24 h <span class=\"synth\">B2a · SIMULATED</span>",
  `<p class="muted">The most automatic purchases may spend in a rolling 24 h window for this account and region. Raising it makes more buying possible, so the before/after is shown and the change is logged. It does <b>not</b> choose an installation.</p>
   <label>New limit (gold) <input id="capIn" type="text" inputmode="decimal" autocomplete="off" value="${esc(c.raw)}" style="width:110px" aria-describedby="capErr"></label>
   <div id="capErr" class="neg small" data-caperr="1" role="alert">${c.p.ok ? "" : esc(c.p.err)}</div>
   ${kv([["Before", `<b>${g(st.autoCap || 0)}</b> per 24 h`], ["After", `<b data-after="1">${c.after}</b> per 24 h${c.p.ok && !c.changed ? ' <span class="muted">(no change: nothing is logged)</span>' : ""}`], ["Installation", `${esc(st.install || "none")} · unchanged`], ["Already spent in the window", g(0)]])}${UI.locked({ compact: 1 })}`,
  btn("Cancel", { g: 1, act: "closeModal" }) + btn("Confirm limit", { p: 1, act: "confirmCap", id: "confCap", disabled: !c.p.ok, title: c.p.ok ? "" : c.p.err })); };
/* v2.3: ONE component for the automatic-flip lock, used unchanged in Today, Flips, Shopping list, Settings and Help.
   No interaction in the prototype can change it: it reads no state. */
UI.LOCK_TEXT = "No setting, imported configuration, installation choice or spending limit can turn them on. Unlocking is a product-owner decision after B2a and B2b are finished and reviewed.";
UI.locked = (o) => `<div class="locked${o && o.compact ? " compact" : ""}" data-locked="auto-flips" role="status"><span class="lk">🔒 Automatic flips: LOCKED</span><span class="muted small">${UI.LOCK_TEXT}</span></div>`;
/* v2.3: availability of what a screen shows (PO item 6) */
UI.AVAIL = { app: ["av-app", "Available in 2.0.619"], b2a: ["av-b2a", "Proposed in B2a (#165, not merged)"], b2b: ["av-b2b", "Depends on B2b (not built)"], fifo: ["av-fifo", "Depends on FIFO fix ECO-04 (demonstration)"], ux: ["av-ux", "Proposed UX (prototype only)"] };
UI.avail = k => `<span class="avail ${UI.AVAIL[k][0]}">${UI.AVAIL[k][1]}</span>`;
})(typeof window !== "undefined" ? window : globalThis);
