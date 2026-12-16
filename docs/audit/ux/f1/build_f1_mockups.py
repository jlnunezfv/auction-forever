"""Build the F1 Sell UX mockups (HTML prototypes, not game screenshots).

python docs/audit/ux/f1/build_f1_mockups.py  -> writes f1_sell_mockups.html next to it.
Render to PNG with render_f1.js (Playwright). Values are illustrative.
"""
from __future__ import annotations

from pathlib import Path

HERE = Path(__file__).parent

CSS = r"""
:root{
  --bg:#0b0906; --panel:#15110b; --panel2:#1d1810; --inset:#0f0c08; --edge:#5a4a2a; --line:#2c2619;
  --gold:#ffd100; --text:#e9e3d3; --muted:#9a917e; --dim:#6f6858;
  --sell:#4dff4d; --wait:#ff8c1a; --own:#b99bff; --none:#9d9d9d; --info:#4fc3f7; --err:#ff6060; --warn:#ffb347;
  --q1:#ffffff; --q2:#1eff00; --q3:#0070dd; --q4:#a335ee;
}
*{box-sizing:border-box}
body{margin:0;background:#262626;color:var(--text);font:11px/1.35 "Friz Quadrata TT","Trebuchet MS",Arial,sans-serif}
.shot{padding:16px 18px;background:#2b2b2b;width:max-content}
.cap{color:#ccc;font:12px/1.4 "Segoe UI",Arial,sans-serif;margin:0 0 8px;max-width:1240px}
.cap b{color:#fff}
.proto{display:inline-block;font:10px "Segoe UI",Arial;color:#000;background:#ffd100;border-radius:3px;padding:0 5px;margin-right:6px}
.legend{color:#bbb;font:12px/1.45 "Segoe UI",Arial,sans-serif;margin-top:10px;max-width:1240px}
.legend b{color:#eee}
/* the AH frame, 800 x 538 like the modern AuctionHouseFrame */
.ah{margin-bottom:30px;width:800px;height:538px;background:var(--bg);border:3px solid #6b5630;border-radius:5px;position:relative;box-shadow:0 8px 28px #000c}
.ah .title{height:24px;line-height:22px;text-align:center;color:var(--gold);font-size:12px;border-bottom:1px solid #3b311e;background:#120e08}
.ah .close{position:absolute;right:6px;top:3px;width:16px;height:16px;border-radius:50%;background:#7a1a12;color:#ffd27a;font-size:10px;text-align:center;line-height:16px}
.tabs{position:absolute;left:8px;bottom:-26px;display:flex;gap:2px}
.tab{padding:4px 14px;color:var(--muted);background:#120e08;border:2px solid #4a3c22;border-top:none;border-radius:0 0 6px 6px;font-size:11px}
.tab.on{color:var(--gold);background:var(--panel);border-color:#6b5630}
.gold{position:absolute;left:10px;bottom:5px;color:#fff;font-size:11px}
.gold i{font-style:normal;color:var(--gold)}
.panel{position:absolute;left:8px;top:28px;right:6px;bottom:30px;display:flex;flex-direction:column;gap:3px}
.topbar{height:24px;display:flex;align-items:center;gap:4px;padding:0 4px;background:var(--panel2);border:1px solid var(--line)}
.chip{border:1px solid #4a3e28;background:#241e14;border-radius:9px;padding:0 7px;height:17px;line-height:15px;color:var(--text);white-space:nowrap}
.chip .v{color:#fff}
.chip.dd:after{content:" ▾";color:var(--muted)}
.grow{flex:1}
.mut{color:var(--muted)} .dim{color:var(--dim)}
.btn{display:inline-block;height:20px;line-height:18px;padding:0 9px;border:1px solid #a3402e;border-radius:3px;background:linear-gradient(#8a1f15,#540e08);color:#ffd27a;font-weight:600;white-space:nowrap;text-align:center}
.btn.sec{background:linear-gradient(#3a3224,#241e14);border-color:#5a4a2a;color:var(--text);font-weight:400}
.btn.link{background:none;border:none;color:var(--info);padding:0 2px;font-weight:400}
.btn.off{opacity:.38}
.btn.post{height:34px;line-height:32px;font-size:14px;width:100%}
.btn.post.sell{background:linear-gradient(#2f7a2f,#1b4a1b);border-color:#4d9a4d;color:#dfffdf}
.btn.post.wait{background:linear-gradient(#8a5a1a,#5a3a10);border-color:#c07a2a;color:#ffe8c8}
.body{flex:1;display:flex;gap:3px;min-height:0}
.col{background:var(--panel);border:1px solid var(--line);display:flex;flex-direction:column;min-height:0}
.list{width:214px}
.center{flex:1;min-width:0}
.ticket{width:236px;padding:6px 7px;gap:5px}
.search{margin:4px;height:18px;border:1px solid #555;background:#000;border-radius:2px;padding:0 5px;color:var(--dim);line-height:16px}
.sec{padding:2px 6px;color:var(--gold);font-size:10px;letter-spacing:.05em;background:#100c07;border-top:1px solid #241e14;border-bottom:1px solid #241e14}
.row{display:flex;align-items:center;height:18px;padding:0 6px;gap:4px;border-bottom:1px solid #1b160e}
.row.sel{background:#3a2f17;box-shadow:inset 2px 0 0 var(--gold)}
.row .n{flex:1;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ico{width:14px;height:14px;border:1px solid #555;background:linear-gradient(135deg,#6b5a3a,#2a2216);flex:none}
.ico.big{width:28px;height:28px}
.q1{color:var(--q1)} .q2{color:var(--q2)} .q3{color:var(--q3)} .q4{color:var(--q4)}
.v-sell{color:var(--sell)} .v-wait{color:var(--wait)} .v-own{color:var(--own)} .v-none{color:var(--none)}
.badge{font-size:9px;letter-spacing:.04em;border:1px solid;border-radius:2px;padding:0 3px;line-height:11px}
.badge.sell{color:var(--sell);border-color:#2f6b3a} .badge.wait{color:var(--wait);border-color:#7a5620} .badge.none{color:var(--none);border-color:#444}
.head{display:flex;align-items:center;gap:7px;padding:6px 7px 4px}
.head .nm{font-size:13px}
.rec{margin:0 7px;border:1px solid #2f6b3a;background:#0f2416;border-radius:3px;padding:5px 7px;display:flex;gap:8px;align-items:flex-start}
.rec .verb{font-size:17px;font-weight:800;line-height:20px;min-width:52px;flex:none}
.rec .l1{color:#fff;font-size:12px}
.rec .l2{color:var(--muted)}
.rec.wait{border-color:#7a5620;background:#26190a} .rec.wait .verb{color:var(--wait)}
.rec.sell .verb{color:var(--sell)}
.rec.none{border-color:#444;background:#161616} .rec.none .verb{color:var(--none)}
.rec.stale{border-style:dashed}
.lab{font-size:9px;letter-spacing:.06em;color:var(--muted);text-transform:uppercase}
.tabs2{display:flex;gap:0;margin:6px 7px 0;border-bottom:1px solid #3b311e}
.t2{padding:2px 9px;color:var(--muted);border:1px solid transparent;border-bottom:none}
.t2.on{color:var(--gold);border-color:#3b311e;background:var(--panel2);border-radius:3px 3px 0 0}
.ev{margin:0 7px 6px;flex:1;min-height:0;background:var(--panel2);border:1px solid #3b311e;border-top:none;padding:4px 6px;overflow:hidden}
table{border-collapse:collapse;width:100%}
td,th{padding:1px 3px;text-align:left;white-space:nowrap;border-bottom:1px solid #241e14;height:17px}
th{color:var(--dim);font-weight:400;font-size:10px}
td.r,th.r{text-align:right}
tr.mine td{color:var(--info)}
tr.hot td{background:#2a2414}
.tag{font-size:9px;border:1px solid;border-radius:2px;padding:0 3px;margin-left:3px;vertical-align:1px;letter-spacing:.03em}
.tag.live{color:var(--sell);border-color:#2f6b3a}
.tag.est{color:var(--own);border-color:#6a4aa8;border-style:dashed}
.tag.nr{color:#888;border-color:#555}
.tk-h{color:var(--gold);font-size:11px;letter-spacing:.05em;display:flex;justify-content:space-between}
.fld{display:flex;align-items:center;gap:5px}
.fld .k{width:52px;color:var(--muted)}
.in{height:18px;line-height:16px;border:1px solid #666;background:#000;border-radius:2px;padding:0 5px;color:#fff}
.money{display:flex;gap:3px}
.money .in{width:44px;text-align:right}
.money .g:after{content:"g";color:var(--gold);margin-left:1px}
.money .s:after{content:"s";color:#c0c0c0;margin-left:1px}
.money .c:after{content:"c";color:#e08040;margin-left:1px}
.src{display:flex;gap:6px;padding-left:57px;margin-top:-2px}
.seg{display:flex;border:1px solid #5a4a2a;border-radius:3px;overflow:hidden}
.seg span{padding:0 7px;height:18px;line-height:18px;border-right:1px solid #5a4a2a;color:var(--muted);background:#1a150e}
.seg span:last-child{border-right:none}
.seg span.on{background:#4a3a18;color:#fff}
.sum{border-top:1px solid #3b311e;padding-top:4px}
.sum div{display:flex;justify-content:space-between;height:16px}
.sum .big{font-size:12px;color:#fff}
.note{border-radius:3px;padding:3px 6px;border:1px solid;line-height:1.3}
.note.w{color:#ffd08a;border-color:#7a5620;background:#26190a}
.note.e{color:#ffb0b0;border-color:#8a2f2f;background:#2a0f0f}
.note.i{color:#bfe6ff;border-color:#2b5f80;background:#0d1d29}
.note.ok{color:#b6f0c0;border-color:#2f6b3a;background:#0f2416}
.status{font-size:10px;color:var(--muted);text-align:center;min-height:13px}
.foot{height:20px;display:flex;align-items:center;gap:6px;padding:0 5px;background:var(--panel2);border:1px solid var(--line)}
.dot{display:inline-block;width:8px;height:8px;border-radius:50%;flex:none}
.d-ok{background:var(--sell)} .d-warn{background:var(--wait)} .d-err{background:var(--err)} .d-off{background:#666} .d-busy{background:var(--info)}
.foot .btn{height:16px;line-height:14px;font-size:10px;padding:0 6px}
.bar{height:5px;background:#2a241a;border-radius:3px;overflow:hidden}
.bar i{display:block;height:100%}
/* crops: the center + ticket of the frame only */
.crop{width:560px;height:380px;background:var(--bg);border:2px solid #6b5630;border-radius:4px;display:flex;gap:3px;padding:3px}
.crop .center{display:flex;flex-direction:column}
.crops{display:grid;grid-template-columns:560px 560px;gap:14px 18px}
.cl{color:var(--gold);font:600 12px "Segoe UI",Arial;margin:0 0 4px}
/* test panel docked right of the AH frame */
.wrap{display:flex;gap:4px;align-items:flex-start}
.tp{width:300px;background:#0d1622;border:2px solid #4f8fd6;border-radius:4px;color:#dbe8ff}
.tp .h{height:26px;line-height:24px;padding:0 7px;background:#12243a;display:flex;gap:6px;align-items:center;font-size:11px}
.tp .b{padding:6px 8px;line-height:1.45}
.teststrip{height:18px;line-height:16px;padding:0 6px;background:#0c2340;border:1px solid #4f8fd6;color:#bcd8ff;display:flex;gap:8px}
/* before: today's layout */
.old .bar1{height:46px;background:var(--panel2);border:1px solid var(--line);padding:2px 4px;position:relative}
.callout{display:inline-block;width:16px;height:16px;border-radius:50%;background:#e03030;color:#fff;font:700 10px/16px Arial;text-align:center;box-shadow:0 0 0 2px #000}
.co{position:absolute;z-index:5}
/* concept wireframes */
.wf{width:390px;height:250px;background:#1b1b1b;border:2px solid #555;border-radius:4px;padding:4px;display:flex;flex-direction:column;gap:3px;font:10px "Segoe UI",Arial;color:#ccc}
.wf .b{border:1px dashed #777;border-radius:2px;padding:3px;color:#bbb}
.wf .hl{border-color:#ffd100;color:#ffe680}
.cmp{display:grid;grid-template-columns:390px 390px 390px;gap:16px}
.cmp h4{margin:6px 0 2px;color:#fff;font:600 13px "Segoe UI",Arial}
.cmp p{margin:0;color:#bbb;font:12px/1.4 "Segoe UI",Arial}
.tbl{border-collapse:collapse;font:12px/1.4 "Segoe UI",Arial;color:#ddd;background:#1e1e1e;width:1240px}
.tbl td,.tbl th{border:1px solid #444;padding:4px 7px;white-space:normal;height:auto;vertical-align:top}
.tbl th{color:#fff;background:#333;font-weight:600;font-size:12px}
.sw{display:inline-block;width:12px;height:12px;border-radius:2px;vertical-align:-2px;margin-right:4px;border:1px solid #000}
"""


def frame(list_html, center_html, ticket_html, foot_html, title="Auction House", tab="Sell", extra=""):
    tabs = "".join(f'<div class="tab{" on" if t == tab else ""}">{t}</div>'
                   for t in ["Browse", "Auctions", "Sell", "Buy"])
    return f"""
<div class="ah">{extra}
  <div class="title">{title}</div><div class="close">✕</div>
  <div class="panel">
    {topbar()}
    <div class="body">
      <div class="col list">{list_html}</div>
      <div class="col center">{center_html}</div>
      <div class="col ticket">{ticket_html}</div>
    </div>
    {foot_html}
  </div>
  <div class="gold">1,204<i>g</i> 33<i style="color:#c0c0c0">s</i> 10<i style="color:#e08040">c</i></div>
  <div class="tabs">{tabs}</div>
</div>"""


def crop(center_html, ticket_html):
    return f"""<div class="crop"><div class="col center">{center_html}</div><div class="col ticket">{ticket_html}</div></div>"""


def topbar(age="2 h old", dot="d-ok", extra=""):
    return f"""<div class="topbar">
      <span class="chip dd"><span class="mut">Price</span> <span class="v">Smart</span></span>
      <span class="chip dd"><span class="mut">Sell within</span> <span class="v">8 h</span></span>
      <span class="chip dd"><span class="mut">Duration</span> <span class="v">Auto</span></span>
      <span class="chip"><span class="v">PvE Horde</span></span>
      <span class="grow"></span>{extra}
      <span class="dot {dot}"></span><span class="mut">app prices {age}</span>
      <span class="btn sec" style="height:18px;line-height:16px">⚙</span><span class="btn sec" style="height:18px;line-height:16px">AF</span>
    </div>"""


def foot(text="Scanner [OK] full scan 14:02 · sent to the app · next possible in 6 min", dot="d-ok", action="Scan now",
         action_off=True):
    return f"""<div class="foot"><span class="dot {dot}"></span><span class="mut" style="flex:1">{text}</span>
      <span class="btn sec{' off' if action_off else ''}">{action}</span><span class="btn sec">Send to the app ⟳</span></div>"""


def baglist(selected="Linen Cloth"):
    rows = [
        ("sec", "SELL QUEUE (3)"),
        ("Linen Cloth", "×60", "q1", "SELL", "sell"),
        ("Sungrass", "×14", "q1", "SELL", "sell"),
        ("Bracers of the Bear", "", "q2", "WAIT", "wait"),
        ("sec", "TRADE GOODS"),
        ("Wildvine", "×6", "q1", "WAIT", "wait"),
        ("Frost Oil", "×3", "q1", "NO PRICE", "none"),
        ("Red Power Crystal", "×2", "q1", "SELL", "sell"),
        ("sec", "ARMOR"),
        ("Bracers of the Bear", "", "q2", "WAIT", "wait"),
        ("Ironforge Breastplate", "", "q3", "SELL", "sell"),
        ("sec", "CONSUMABLES"),
        ("Healing Potion", "×20", "q1", "SELL", "sell"),
        ("Elixir of Wisdom", "×4", "q1", "SELL", "sell"),
        ("Mana Potion", "×8", "q1", "SELL", "sell"),
        ("sec", "RECIPES ▸ (collapsed)"),
    ]
    out = ['<div class="search">Search your bags…</div>']
    seen = False
    for r in rows:
        if r[0] == "sec":
            out.append(f'<div class="sec">{r[1]}</div>')
            continue
        name, cnt, q, verb, cls = r
        sel = " sel" if (name == selected and not seen) else ""
        if sel:
            seen = True
        out.append(f'<div class="row{sel}"><span class="ico"></span><span class="n {q}">{name} '
                   f'<span class="mut">{cnt}</span></span><span class="badge {cls}">{verb}</span></div>')
    out.append('<div class="row dim" style="border:none">☐ Priced only</div>')
    return "".join(out)


def head(name, q="q1", owned="60 in bags", extra=""):
    return f"""<div class="head"><span class="ico big"></span><div style="flex:1;min-width:0">
      <div class="nm {q}">{name}</div><div class="mut">{owned}{extra}</div></div></div>"""


def rec(verb, cls, l1, l2, extra_cls=""):
    return f"""<div class="rec {cls} {extra_cls}"><span class="verb">{verb}</span><div style="min-width:0">
      <div class="lab">The app recommends</div><div class="l1">{l1}</div><div class="l2">{l2}</div></div></div>"""


def evtabs(active="Auctions", count="7"):
    names = [f"Auctions ({count})", "Prices", "My history", "Why"]
    out = []
    for n in names:
        on = " on" if n.startswith(active) else ""
        out.append(f'<span class="t2{on}">{n}</span>')
    return f'<div class="tabs2">{"".join(out)}</div>'


def auctions_table(rows, live="live, 14:31"):
    trs = []
    for r in rows:
        price, qty, left, seller, cls = (list(r) + [""])[:5]
        trs.append(f'<tr class="{cls}"><td>{price}</td><td class="r">{qty}</td><td>{left}</td><td>{seller}</td></tr>')
    return f"""<div class="ev"><div class="mut" style="display:flex;justify-content:space-between">
      <span>Click a row to undercut it · <span style="color:var(--info)">⟳ Refresh</span></span><span class="tag live">{live}</span></div>
      <table><tr><th>Unit price</th><th class="r">Qty</th><th>Time left</th><th>Seller</th></tr>{''.join(trs)}</table></div>"""


STD_AUCTIONS = [("22c", "200", "> 12 h", "Grumthak"), ("22c", "40", "2 - 12 h", "Lirael"),
                ("24c", "120", "> 12 h", "You", "mine"), ("25c", "60", "> 12 h", "Morv"),
                ("27c", "20", "30 min - 2 h", "Tessa"), ("30c", "200", "> 12 h", "Grumthak"),
                ("34c", "12", "> 12 h", "Pell")]


def ticket(qty="20", of="60", price=("", "", "21"), src_on="Suggested", dur="Auto · 8 h", seg_on="Auto",
           rows=None, notes="", post="Post", post_off=False, tone="sell", status="", head_right="", src_note="", cmp="vs the app: same price (21c)"):
    g, s, c = price
    rows = rows or [("Total", "4s 20c", True), ("Deposit (lost if unsold)", "3c", False),
                    ("You get after the 5 % cut", "3s 99c", False)]
    sums = "".join(f'<div{" class=big" if b else ""}><span>{k}</span><span>{v}</span></div>' for k, v, b in rows)
    srcs = "".join(f'<span class="btn link"{" style=color:#fff;text-decoration:underline" if s_ == src_on else ""}>{s_}</span>'
                   for s_ in ["Suggested", "Last", "Flip"])
    segs = "".join(f'<span{" class=on" if x == seg_on else ""}>{x}</span>' for x in ["Auto", "2 h", "8 h", "24 h"])
    return f"""
    <div class="tk-h"><span>YOUR POST</span><span class="mut">{head_right}</span></div>
    <div class="fld"><span class="k">Quantity</span><span class="in" style="width:40px;text-align:right">{qty}</span>
      <span class="mut">of {of}</span><span class="btn sec" style="height:18px;line-height:16px;padding:0 5px">Max</span></div>
    <div class="fld"><span class="k">Unit price</span><span class="money"><span class="in g">{g}</span><span class="in s">{s}</span><span class="in c">{c}</span></span></div>
    <div class="src">{srcs}</div>{src_note}
    <div class="fld"><span class="k">Duration</span><span class="seg">{segs}</span></div>
    <div class="mut" style="padding-left:57px;margin-top:-3px">{dur}</div>
    <div class="sum">{sums}</div>
    <div class="mut" style="font-size:10px">{cmp}</div>
    <div style="flex:1;display:flex;flex-direction:column;gap:4px;justify-content:flex-end">{notes}</div>
    <span class="btn post {tone}{' off' if post_off else ''}">{post}</span>
    <div class="status">{status}</div>"""


def center_std(name="Linen Cloth", q="q1", owned="60 in bags", recbox=None, tabs=None, ev=None):
    recbox = recbox or rec("SELL", "sell", "21c each · sell within 8 h",
                           'chance 81 % for 20 at 21c in 8 h <span class="tag est">estimated</span> · cheapest other 22c <span class="tag live">live</span>')
    return head(name, q, owned) + recbox + (tabs if tabs is not None else evtabs()) + (ev or auctions_table(STD_AUCTIONS))


def page():
    parts = [f"<!DOCTYPE html><html lang=en><head><meta charset=utf-8><title>10G.2-F1 Sell UX mockups (prototypes, not game screenshots)</title><style>{CSS}</style></head><body>"]

    # ---------------------------------------------------------------- S0 before
    parts.append("""<div class="shot" id="s0"><p class="cap"><span class="proto">PROTOTYPE</span><b>S0 · Today's Sell tab (2.11.0), redrawn for the audit.</b> Approximate positions taken from UI.lua (bar 2 rows, list 270 px, card under Details, auctions, post box 76 px). Red numbers = findings in F1_SELL_UX.md §2.</p>
<div class="ah old" style="position:relative">
  <div class="title">Auction House</div><div class="close">✕</div>
  <div class="panel">
    <div class="bar1"><span class="btn sec">Settings</span> <span class="mut">Smart, 8 h, duration Auto</span><span style="position:absolute;right:6px;top:4px" class="mut">PvE Horde (auto) · prices 2 h old</span>
      <div style="margin-top:6px;display:flex;gap:6px"><span class="mut" style="flex:1">Full scan: 29 min ago, 412,330 auctions (Horde). Sent to the app.</span><span class="btn sec">Scan now</span><span class="btn sec">Send to the app (reloads the game UI)</span></div></div>
    <div class="body">
      <div class="col" style="width:270px">""" + baglist() + """</div>
      <div class="col center" style="padding:6px;gap:3px">
        <div style="display:flex;gap:6px"><span class="ico big"></span><div style="flex:1"><div class="nm q1" style="font-size:13px">Linen Cloth</div><div class="mut">In your bags: 60</div></div><span class="btn sec">Details</span></div>
        <div><span class="v-sell">SELL</span> 20 at 21c · 81 % in 8 h (measured on market data) · ~3s 99c after the cut</div>
        <div class="mut">Why: app price for 8 h (smart: no cheaper auction)</div>
        <div style="display:flex;justify-content:space-between;margin-top:4px"><span style="color:var(--gold)">Current auctions</span><span class="mut">440 on sale</span><span class="btn sec">Refresh</span></div>
        <table><tr><th>Unit price</th><th class="r">Quantity</th><th>Time left</th><th>Seller</th></tr>
        <tr><td>22c</td><td class="r">200</td><td>&gt; 12 h</td><td>Grumthak</td></tr><tr><td>22c</td><td class="r">40</td><td>2 - 12 h</td><td>Lirael</td></tr>
        <tr class="mine"><td>24c</td><td class="r">120</td><td>&gt; 12 h</td><td>You</td></tr><tr><td>25c</td><td class="r">60</td><td>&gt; 12 h</td><td>Morv</td></tr>
        <tr><td>27c</td><td class="r">20</td><td>30 min - 2 h</td><td>Tessa</td></tr><tr><td>30c</td><td class="r">200</td><td>&gt; 12 h</td><td>Grumthak</td></tr></table>
        <div style="flex:1"></div>
        <div style="border-top:1px solid #6b5a20;background:#120f0a;padding:5px;display:flex;flex-direction:column;gap:4px">
          <div style="display:flex;gap:6px;align-items:center">Quantity <span class="in">20</span><span class="btn sec">Max</span> Unit price <span class="in">0g 0s 21c</span><span class="grow"></span><span class="btn" style="background:linear-gradient(#2f7a2f,#1b4a1b);border-color:#4d9a4d;color:#dfffdf">Post now</span></div>
          <div style="display:flex;gap:4px;align-items:center">Use <span class="btn sec">Suggested</span><span class="btn sec">Last price</span><span class="btn sec off">Flip price</span><span class="btn sec">8 h (auto)</span></div>
          <div class="mut" style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis">Duration 8 h (app advice) · total 4s 20c · deposit 3c · 20 is more than the 14 units sold on a usual day: it may take days; post…</div>
        </div>
      </div>
    </div>
  </div>
  <div class="tabs"><div class="tab">Browse</div><div class="tab">Auctions</div><div class="tab on">Sell</div><div class="tab">Buy</div></div>
  <span class="co callout" style="left:44px;top:46px">1</span>
  <span class="co callout" style="left:610px;top:26px">2</span>
  <span class="co callout" style="left:272px;top:136px">3</span>
  <span class="co callout" style="left:760px;top:112px">4</span>
  <span class="co callout" style="left:770px;top:436px">5</span>
  <span class="co callout" style="left:292px;top:476px">6</span>
  <span class="co callout" style="left:770px;top:490px">7</span>
  <span class="co callout" style="left:700px;top:178px">8</span>
</div>
<div class="legend"><b>1</b> settings live in a box that pushes the whole tab down; changing "Sell within" takes 3 clicks. <b>2</b> the scanner takes a full 22 px row of the selling screen. <b>3</b> the decision line is built from the typed price and quantity: the app's own recommendation is not visible next to what you post. <b>4</b> Details reflows the auctions list (rows disappear). <b>5</b> the Post button changes its words and colour with the advice ("Post now" green / "Post (wait)" orange). <b>6</b> price source and duration share one row; duration is a button you cycle. <b>7</b> deposit and warnings share one line cut with "…": the stack warning can be hidden. <b>8</b> your own auctions are only the word "You" in the seller column.</div></div>""")

    # ---------------------------------------------------------------- concepts
    parts.append("""<div class="shot" id="s1"><p class="cap"><span class="proto">WIREFRAMES</span><b>S1 · Three layouts evaluated</b> (same 800 × 538 auction house window).</p><div class="cmp">
<div><div class="wf"><div class="b" style="height:22px">chips · data age</div><div style="display:flex;gap:3px;flex:1">
  <div class="b" style="width:120px">bags / queue</div><div style="flex:1;display:flex;flex-direction:column;gap:3px">
  <div class="b hl" style="height:40px">decision</div><div class="b" style="flex:1">evidence (auctions / prices)</div><div class="b hl" style="height:60px">post box: terms + Post</div></div></div>
  <div class="b" style="height:16px">scanner</div></div>
<h4>A · Decision stack (refine today)</h4><p>Smallest change. Recommendation and post terms are 200 px apart vertically; evidence is squeezed between them and shrinks when warnings grow. Terms box must stay small to keep the auction list useful.</p></div>
<div><div class="wf"><div class="b" style="height:22px">chips · data age</div><div style="display:flex;gap:3px;flex:1">
  <div class="b" style="width:100px">bags / queue</div><div style="flex:1;display:flex;flex-direction:column;gap:3px">
  <div class="b hl" style="height:40px">recommendation</div><div class="b" style="flex:1">evidence tabs</div></div>
  <div class="b hl" style="width:112px">YOUR POST ticket: qty, price, duration, totals, warnings, Post</div></div>
  <div class="b" style="height:16px">scanner</div></div>
<h4>B · Order ticket (recommended)</h4><p>Left: what you own. Middle: what the app recommends and why. Right: exactly what Post sends, with its warnings next to the button. Recommendation vs actual terms are separated by place, not only by colour. Warnings never push the evidence away.</p></div>
<div><div class="wf"><div class="b" style="height:22px">queue: Linen · Sungrass · Bracers ▸ (horizontal)</div>
  <div class="b hl" style="height:70px">one big card: SELL 21c · terms · Post</div><div class="b" style="flex:1">evidence (expandable)</div>
  <div class="b" style="height:16px">scanner</div></div>
<h4>C · Queue runner</h4><p>Fastest for a long sell queue, but bags outside the queue need a second view, and gear (many single items) fits badly in a horizontal strip. Kept as a possible "Queue mode" later, not now.</p></div>
</div></div>""")

    # ---------------------------------------------------------------- 1 standard commodity
    parts.append(f"""<div class="shot" id="s2"><p class="cap"><span class="proto">PROTOTYPE</span><b>F1-01 · Standard commodity sale</b> (layout B, real frame size 800 × 538). The middle says what the app recommends; the right column is exactly what Post will send. Values are illustrative.</p>
{frame(baglist(), center_std(), ticket(status="Next after Post: Sungrass (sell queue)"), foot())}
<div class="legend"><b>Order of reading:</b> item → recommendation (verb, price, horizon, chance only where estimated) → evidence tabs → your post (quantity, unit price, source, duration, total, deposit, net) → warnings → Post. The Post button always says "Post" and takes the advice colour (green SELL, orange WAIT; PO decision 16-12); the advice never relabels or disables it. Chips open a small menu (2 clicks to change "Sell within", was 3). The scanner moves to a one-line footer (its texts come from the Scanner addon, F3).</div></div>""")

    # ---------------------------------------------------------------- 2 gear
    gear_rec = rec("SELL", "sell", "3g 80s · sell within 24 h",
                   'this item + suffix sold 6 of 9 times within 24 h in its history <span class="tag est">history</span> · no chance at this price')
    gear_ev = auctions_table([("3g 95s", "1", "> 12 h", "Morv"), ("4g 20s", "1", "> 12 h", "Lirael"),
                              ("4g 50s", "1", "2 - 12 h", "Pell"), ("5g", "1", "> 12 h", "Tessa")])
    gear_center = head("Bracers of the Bear", "q2", "item level 32 · of the Bear · 1 in bags") + gear_rec + evtabs(count="4") + gear_ev
    gear_ticket = ticket(qty="1", of="1", price=("3", "80", "0"), dur="Auto · 24 h (app advice)", seg_on="Auto", cmp="vs the app: same price (3g 80s)",
                         rows=[("Total", "3g 80s", True), ("Deposit (lost if unsold)", "12s", False),
                               ("You get after the 5 % cut", "3g 61s", False)],
                         notes='<div class="note i">[i] Gear: one auction per item. The history is for this item + suffix, not a chance at 3g 80s.</div>')
    parts.append(f"""<div class="shot" id="s3"><p class="cap"><span class="proto">PROTOTYPE</span><b>F1-02 · Gear sale.</b> Same layout, different hierarchy: no stack quantity, the deposit matters more, and the "chance" is the item's own history (never shown as a chance at this price).</p>
{frame(baglist("Ironforge Breastplate").replace('Bracers of the Bear <span class="mut"></span></span><span class="badge wait">WAIT</span></div><div class="sec">TRADE', 'Bracers of the Bear <span class="mut"></span></span><span class="badge wait">WAIT</span></div><div class="sec">TRADE'), gear_center, gear_ticket, foot())}
<div class="legend"><b>Differences gear vs commodity:</b> quantity fixed at 1 (Max hidden); the recommendation line names the suffix; the evidence tab lists single auctions of the same item + suffix; a note explains what the history means. Prices and the duration advice come from the same functions as today.</div></div>""")

    # ---------------------------------------------------------------- 3 WAIT
    wait_rec = rec("WAIT", "wait", "Wait about 6 h, until 20:30",
                   'cheapest other auction 28c <span class="tag live">live</span> is below your floor 34c <span class="tag est">app</span>')
    wait_ev = auctions_table([("28c", "200", "2 - 12 h", "Grumthak", "hot"), ("29c", "40", "> 12 h", "Lirael", "hot"),
                              ("33c", "60", "> 12 h", "Morv", "hot"), ("36c", "20", "> 12 h", "Tessa"),
                              ("40c", "200", "> 12 h", "Pell")])
    wait_ticket = ticket(qty="6", of="6", price=("", "", ""), src_on="", dur="Auto · 24 h", cmp="the app recommends WAIT: no price",
                         rows=[("Total", "—", True), ("Deposit (lost if unsold)", "—", False), ("You get after the 5 % cut", "—", False)],
                         notes='<div class="note w">[!] No price on purpose (WAIT). Type one to post anyway: it is recorded as your choice.</div>',
                         post="Type a price", post_off=True, tone="wait")
    parts.append(f"""<div class="shot" id="s4"><p class="cap"><span class="proto">PROTOTYPE</span><b>F1-03 · WAIT.</b> The recommendation says how long; the post ticket stays empty until you type a price. Auctions under your floor are marked.</p>
{frame(baglist("Wildvine"), head("Wildvine", "q1", "6 in bags") + wait_rec + evtabs(count="5") + wait_ev, wait_ticket, foot())}
<div class="legend"><b>Unchanged semantics:</b> WAIT leaves the price empty (waitAboveCheapest), you can still type a price, and that post is journaled as your override. Post keeps the orange WAIT tint (PO decision 16-12) and says why it is off ("Type a price", the empty price, not the advice). Type a price and it says "Post" again, still orange.</div></div>""")

    # ---------------------------------------------------------------- crops 4..11
    def cropbox(label, center, tk, note):
        return f'<div><p class="cl">{label}</p>{crop(center, tk)}<p class="legend" style="width:560px;margin-top:5px">{note}</p></div>'

    c = []
    # 4 override
    c.append(cropbox("F1-04 · Your price (override)",
        center_std(),
        ticket(price=("", "", "25"), src_on="", cmp="vs the app: 4c above its 21c", rows=[("Total", "5s", True), ("Deposit (lost if unsold)", "3c", False), ("You get after the 5 % cut", "4s 75c", False)],
               src_note='<div class="mut" style="padding-left:57px;color:var(--own)">Your price · app said 21c</div>',
               notes='<div class="note w">[!] 3c above the cheapest other auction (22c, live).</div><div class="note i">[i] No chance estimated at 25c.</div>'),
        "The recommendation stays on screen (middle) while the ticket shows your price in neutral purple, labelled \"Your price\". \"Suggested\" brings back the add-on's suggestion; it is a plain link, not a highlighted button."))
    # 5 different stack quantity
    c.append(cropbox("F1-05 · Different quantity than the estimate",
        center_std(recbox=rec("SELL", "sell", "21c each · sell within 8 h", 'chance 81 % was estimated for 20 units <span class="tag est">estimated</span>, not for 60')),
        ticket(qty="60", rows=[("Total", "12s 60c", True), ("Deposit (lost if unsold)", "9c", False), ("You get after the 5 % cut", "11s 97c", False)],
               notes='<div class="note w">[!] 60 is more than the 14 sold on a usual day: it may take days. Post part of it?</div><div class="note i">[i] No chance estimated for 60 units.</div>'),
        "A chance is shown only for the price, quantity and horizon it was estimated for (Data.ChanceFor). Otherwise the box says which quantity it was for. The stack warning (Data.StackWarning) is never cut off any more."))
    # 6 missing probability
    c.append(cropbox("F1-06 · No chance estimated",
        center_std(recbox=rec("SELL", "sell", "1s 4c each · sell within 8 h", 'chance not estimated (too few sales) · cheapest other 1s 6c <span class="tag live">live</span>')),
        ticket(qty="14", of="14", price=("", "1", "4"), cmp="vs the app: same price (1s 4c)", rows=[("Total", "14s 56c", True), ("Deposit (lost if unsold)", "6c", False), ("You get after the 5 % cut", "13s 83c", False)]),
        "\"Chance not estimated\" is said once, in words, never as 0 % or a grey bar that looks like a value."))
    # 7 stale data
    c.append(cropbox("F1-07 · Stale market data",
        center_std(recbox=rec("SELL", "sell", "21c each · sell within 8 h", 'app prices are <b style="color:var(--warn)">31 h old</b> · cheapest other 22c <span class="tag live">live</span>', "stale")),
        ticket(notes='<div class="note w">[!] App prices 31 h old: open the app and press Download API, then Import in-game.</div>'),
        "The top bar dot turns orange ([!] + words, not colour only); the recommendation box gets a dashed edge; the live auctions still come from the game now. Post is not blocked, as today."))
    # 8 no market data
    c.append(cropbox("F1-08 · No app data for this item",
        head("Frost Oil", "q1", "3 in bags") + rec("NO PRICE", "none", "The app has no price for Frost Oil", 'cheapest other auction 1s 2c <span class="tag live">live</span>') + evtabs(count="3")
        + auctions_table([("1s 2c", "5", "> 12 h", "Morv"), ("1s 10c", "20", "> 12 h", "Pell"), ("1s 40c", "2", "2 - 12 h", "Tessa")]),
        ticket(qty="3", of="3", price=("", "", ""), src_on="", tone="", cmp="no app price to compare", rows=[("Total", "—", True), ("Deposit", "—", False), ("After the cut", "—", False)],
               notes='<div class="note i">[i] Type a price, or click an auction to undercut it.</div>', post="Type a price", post_off=True),
        "No invented numbers: the Prices tab says \"no app data\"; the live auctions are still shown."))
    # 9 own competing auctions
    c.append(cropbox("F1-09 · You already have auctions of this item",
        center_std(ev=auctions_table([("22c", "200", "> 12 h", "Grumthak"), ("24c", "120", "> 12 h", "You", "mine"), ("24c", "60", "2 - 12 h", "You", "mine"),
                                      ("25c", "60", "> 12 h", "Morv"), ("27c", "20", "30 min - 2 h", "Tessa")])),
        ticket(notes='<div class="note i">[i] You have 180 listed (24c). The app does not count them as competition; this post adds to them.</div>'),
        "Your rows are blue with \"You\"; the note is the card's existing note (e.mine) moved next to Post. No new rule: nothing stops or changes the post."))
    # 10 posting pending
    c.append(cropbox("F1-10 · Post sent, waiting",
        center_std(),
        ticket(notes='<div class="note i">[...] Confirm the post in the game\'s dialog.</div>', post="Post", post_off=True,
               status="Waiting for your answer in the game's dialog"),
        "Two waits are told apart: the game's own warning dialog (AUCTION_HOUSE_POST_WARNING, needs your click there) and \"Sent · waiting for the auction house\" until AUCTION_HOUSE_AUCTION_CREATED arrives; then \"[OK] Listed 14:33\". Today the tab says \"Posted\" as soon as it is sent."))
    # 11 posting failed
    c.append(cropbox("F1-11 · Post failed",
        center_std(),
        ticket(notes='<div class="note e">[X] The auction house refused the post (not enough gold for the deposit, or the item moved). Nothing was listed.</div>',
               status="Failed 14:34 · the items are still in your bags"),
        "Shown from AUCTION_HOUSE_SHOW_ERROR after a post of this tab (the journal already records it; the tab will read the same event). Post is enabled again; no automatic retry."))
    parts.append(f'<div class="shot" id="s5"><p class="cap"><span class="proto">PROTOTYPE</span><b>F1-04 … F1-11 · States of the middle and right columns</b> (the list and the bars are the same as F1-01).</p><div class="crops">{"".join(c)}</div></div>')

    # ---------------------------------------------------------------- 12 with test panel
    test_extra = ""
    ah = frame(baglist(), head("Linen Cloth", "q1", "60 in bags") + '<div class="teststrip" style="margin:0 7px 4px">▣ TEST J-12 · step 2 of 3 · 01:42<span class="grow"></span>Stop</div>'
               + rec("SELL", "sell", "21c each · sell within 8 h", 'chance 81 % for 20 at 21c <span class="tag est">estimated</span>') + evtabs() + auctions_table(STD_AUCTIONS[:5]),
               ticket(), foot())
    tp = """<div class="tp"><div class="h">▣ Test Center<span class="grow"></span>— ⇱ ✕</div><div class="b">
<b>J-12 · Post a stack and see it listed</b><br><span class="mut">Session A · 16-12</span><br>
[OK] journal on<br>[OK] Linen Cloth ×60 in bags<br>☐ auction house open (you)<br>
<b>Steps</b><br>1 [OK] open Linen Cloth in Sell<br>2 ▶ post 20 at any price<br>3 ○ reload (button)<br>
<span class="mut">The panel never covers Post, Buy or Confirm.</span></div></div>"""
    parts.append(f"""<div class="shot" id="s6"><p class="cap"><span class="proto">PROTOTYPE</span><b>F1-12 · Selling with the Test Center panel visible.</b> The panel (300 × 196, TestUI.lua) docks outside the auction house frame; the test strip is a line in the middle column, so the ticket and Post keep their place.</p>
<div class="wrap">{ah}{tp}</div>
<div class="legend">The Sell layout does not change in a test: same recommendation, same Post. The strip only adds one 18 px line above the recommendation (owned by TestUI; Sell only leaves room for it).</div></div>""")

    # ---------------------------------------------------------------- tokens
    parts.append("""<div class="shot" id="s7"><p class="cap"><b>Shared visual conventions (proposal for F1, F2, F3 and E).</b> In game they become ns.Style (Price Broker) and a small copy in the Scanner, so neither addon needs the other.</p>
<table class="tbl">
<tr><th>Thing</th><th>Rule</th></tr>
<tr><td>Verbs and their colours</td><td><span class="sw" style="background:#4dff4d"></span>SELL / BUY <span class="sw" style="background:#ff8c1a"></span>WAIT <span class="sw" style="background:#b99bff"></span>YOUR PRICE <span class="sw" style="background:#9d9d9d"></span>NO PRICE <span class="sw" style="background:#ff6060"></span>UNKNOWN / failed. Always the word too: colour never carries meaning alone.</td></tr>
<tr><td>Messages</td><td>[X] error (red box) · [!] warning (orange) · [i] information (blue) · [OK] done (green) · [...] waiting. Glyph + words; next to the button they are about.</td></tr>
<tr><td>Provenance tags</td><td><span class="tag live">live</span> observed in the game now · <span class="tag est">estimated</span> by the app (dashed) · <span class="tag nr">not recorded</span>.</td></tr>
<tr><td>Buttons</td><td>One primary (red Blizzard button) per view: Post, Ask price/Confirm, Scan. Secondary: plain grey. Links (blue text) for sources and "Details". Disabled = 38 % opacity and the button says why (e.g. "Type a price"). Exception (PO decision 16-12): Post takes the advice colour, green SELL / orange WAIT, but always says "Post" and the advice never disables it.</td></tr>
<tr><td>Text sizes</td><td>GameFontNormalLarge item name · GameFontNormal verb box line · GameFontHighlightSmall body · GameFontDisableSmall labels. No text smaller than the game's small font.</td></tr>
<tr><td>Spacing</td><td>4 px grid; rows 18 px; bars 24 px; primary button 34 px high. Columns separated by 3 px.</td></tr>
<tr><td>Progressive disclosure</td><td>Decision and the terms of the action are always visible. Evidence in tabs (Auctions · Prices · My history · Why). Diagnostics in the AF window (E). Nothing that changes what a button sends is hidden.</td></tr>
<tr><td>Window placement</td><td>Inside the auction house frame only; side panels dock outside it and are clamped to the screen. Layout anchored to the frame edges so UI scale 0.64 – 1.15 keeps all controls (checked in game in the release session).</td></tr>
</table></div>""")

    # ---------------------------------------------------------------- clicks
    parts.append("""<div class="shot" id="s8"><p class="cap"><b>Interactions per task, counted from the code</b> (today 2.11.0 vs layout B). Counted, not measured: in-game measurement follows in the acceptance session.</p>
<table class="tbl">
<tr><th>Task</th><th>Today</th><th>Layout B</th><th>Note</th></tr>
<tr><td>Post the selected queue item at the suggestion</td><td>Post (1) + game dialog when it appears (0–1)</td><td>same</td><td>Post stays an explicit click; no reduction on purpose.</td></tr>
<tr><td>See the app's price next to the price you typed</td><td>Details (1) and read the card</td><td>0</td><td>Recommendation box stays visible.</td></tr>
<tr><td>Change "Sell within"</td><td>Settings, 2/8/24 h, Close (3)</td><td>chip, choice (2)</td><td></td></tr>
<tr><td>Choose the duration of this post</td><td>click the cycling button 1–3 times</td><td>1</td><td>segmented Auto/2/8/24 h</td></tr>
<tr><td>See deposit and every warning</td><td>hover the cut line when it ends in "…"</td><td>0</td><td>totals rows + warnings stack</td></tr>
<tr><td>Know the post was listed</td><td>not shown (chat says "Posted" at send)</td><td>0</td><td>status line from AUCTION_CREATED / SHOW_ERROR</td></tr>
<tr><td>See your own auctions of the item</td><td>scan the list for "You"</td><td>0</td><td>note next to Post + blue rows</td></tr>
<tr><td>App price history and sales per hour</td><td>Details (1), layout reflows</td><td>Prices tab (1), no reflow</td><td></td></tr>
</table></div>""")
    parts.append("</body></html>")
    return "\n".join(parts)


if __name__ == "__main__":
    (HERE / "f1_sell_mockups.html").write_text(page(), encoding="utf-8")
    print("wrote", HERE / "f1_sell_mockups.html")
