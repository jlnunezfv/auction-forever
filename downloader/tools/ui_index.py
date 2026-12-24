"""Static, self-contained HTML index of tools/ui_matrix.py captures (PR N-00 / N-13).

Reads the report.json of one capture run (``OUT/report.json``) or of a run
of both windows (``OUT/classic/report.json`` and ``OUT/new/report.json``,
``ui_matrix.py --shell both``) and writes ``OUT/index.html``:

- filters for window (classic / new / side by side), resolution, scaling,
  theme and page; classic and new side by side for the same page; click a
  capture to see it at full size (its real pixels);
- the checks derived from the reports, each row tagged with where it comes
  from: ``offscreen`` (Qt offscreen platform: modelled screen, no native
  frame), ``Windows real`` (Qt's real ``windows`` platform on a Windows
  runner) or ``manual`` (still needs a person: see MANUAL);
- the screen of each capture process (physical and logical size, available
  space, taskbar, devicePixelRatio, logical DPI, effective scaling, the
  window's inside).

Overflow is split in three (PO decision 1, 23-12): the WINDOW does not fit
the available space (px beyond it), the PAGE scrolls sideways (the page's own
scroll area, or a scroll area that is not a table), an INNER TABLE scrolls
sideways (its columns are wider than the table; px over).

The page has no external URL (no CDN, no font, no link out): CSS, script and
data are inline; the captures are the PNG files next to it, by relative path,
so it works from the unzipped artifact. Every text taken from a report is
set with textContent (never as HTML). Pure Python, no Qt.

    python tools/ui_index.py <out folder>
"""
from __future__ import annotations

import html
import json
import statistics
import sys
from pathlib import Path
from typing import Any

OFFSCREEN, WINDOWS, MANUAL_TAG = "offscreen", "Windows real", "manual"
TAGS = (OFFSCREEN, WINDOWS, MANUAL_TAG)
BUTTONS = ("QPushButton", "QToolButton")
DETAIL_MAX = 25        # items of each list kept per capture in the page
WINDOWS_SCREEN = "windows_screen.json"   # the runner's display as Windows reports it

# Still needs a person, whatever the platform of the run (plan 25 §7).
MANUAL: tuple[tuple[str, str], ...] = (
    ("real_scaling", "Real Windows display scaling 125 % / 150 % (system DPI, native frame and"
                     " fonts scaled by Windows): the runner is at 100 % and the job emulates the"
                     " scaling with QT_SCALE_FACTOR, whose native frame is not scaled."),
    ("real_monitors", "Physical 1280×720 and 1366×768 monitors: the runner has one screen; the 9"
                      " sizes are the window's size and a modelled available space on it."),
    ("taskbar", "Taskbar on the left / right / top, auto-hidden or taller than 48 px, and"
                " several monitors with different scalings (moving the window between them)."),
    ("text_size", "Windows \"Make text bigger\" (Accessibility > Text size) and high contrast"
                  " themes."),
    ("keyboard", "Keyboard only: focus order, every destination and dialog reachable with Tab /"
                 " shortcuts, focus visible."),
    ("screen_reader", "Screen reader (Narrator): names of controls, tables and dialogs."),
    ("visual", "Visual judgement of both themes (colours, contrast, alignment) and of the"
               " captures the checks flag: the checks are heuristics (see CAPTURES.md, limits)."),
    ("maximise", "Maximise / restore / snap (Win+arrows) and a saved geometry from another"
                 " screen."),
)


def source_of(platform: str | None) -> str:
    """The tag of a check measured on this Qt platform."""
    name = (platform or "").split(":")[0]
    if name == "windows":
        return WINDOWS
    if name in ("offscreen", "minimal", ""):
        return OFFSCREEN
    return f"{name} (real screen, not Windows)"


# -- reading the runs -----------------------------------------------------------

def load_runs(out: Path) -> list[dict]:
    """[{"shell", "base" (relative folder, "" or "classic/"), "report"}]."""
    found = []
    for sub in ("", "classic/", "new/"):
        path = out / sub / "report.json"
        if path.is_file():
            report = json.loads(path.read_text(encoding="utf-8"))
            shell = report.get("meta", {}).get("shell") or "classic"
            found.append({"shell": shell, "base": sub, "report": report})
    if not found:
        raise FileNotFoundError(f"no report.json in {out} (nor in classic/ or new/)")
    return found


def _scale_pct(size_id: str) -> int:
    return int(size_id.rsplit("@", 1)[1])


def overflow(c: dict) -> dict:
    """The three kinds of overflow of one capture (PO decision 1)."""
    aw, ah = c["available"]
    fw, fh = c.get("frame", [16, 39])
    w, h = c["actual_window"]
    window = [max(0, w - (aw - fw)), max(0, h - (ah - fh))]
    shell = c.get("shell") or {}
    page = max([shell.get("page_hscroll_px") or 0]
               + [x["range_px"] for x in c.get("hscroll", []) if x["kind"] != "table"])
    tables = [{"name": x.get("name") or x["class"], "px": x["range_px"]}
              for x in c.get("hscroll", []) if x["kind"] == "table"]
    return {"window_px": window, "page_px": page, "tables": tables}


def p1_visible(shell: dict) -> list[int] | None:
    """[tables with every P1 column visible, tables fitted by ColumnFit], or
    None when the capture has no such table (design 30 §2.6, N-25)."""
    tables = shell.get("fit_tables") or []
    if not tables:
        return None
    return [sum(not t["p1_missing"] for t in tables), len(tables)]


def hidden_buttons(c: dict) -> list[dict]:
    """Buttons that cannot be clicked as shown: outside the visible area,
    partly cut, or under another widget."""
    out = []
    for key, why in (("outside", "outside"), ("clipped", "cut"), ("covered", "covered")):
        for item in c.get(key, []):
            if item["class"] in BUTTONS:
                out.append({"text": item.get("text") or item.get("name") or item["class"],
                            "why": why})
    return out


def _brief(items: list[dict], keys=("class", "name", "text")) -> list[str]:
    out = []
    for i in items[:DETAIL_MAX]:
        out.append(" ".join(str(i.get(k)) for k in keys if i.get(k)))
    if len(items) > DETAIL_MAX:
        out.append(f"... and {len(items) - DETAIL_MAX} more")
    return out


def _png(run: dict, c: dict) -> str:
    return (f"{run['base']}captures/{c['size']}/{c['theme']}/"
            f"{c['page'].replace('/', '_')}.png")


def captures(runs: list[dict]) -> list[dict]:
    """One entry per capture, small enough to be inlined in the page."""
    out = []
    for run in runs:
        report = run["report"]
        source = source_of(report["meta"].get("platform"))
        for c in report["captures"]:
            ov = overflow(c)
            shell = c.get("shell") or {}
            res, _, _pct = c["size"].partition("@")
            out.append({
                "shell": run["shell"], "size": c["size"], "res": res,
                "scale": _scale_pct(c["size"]), "theme": c["theme"], "page": c["page"],
                "label": c.get("label", ""), "png": _png(run, c),
                "png_px": c.get("png_px"), "window": c["actual_window"],
                "available": c["available"], "fits": c["fits"], "source": source,
                "outside": len(c["outside"]), "clipped": len(c["clipped"]),
                "covered": len(c.get("covered", [])), "truncated": len(c["truncated"]),
                "overlaps": (len(c["overlaps"]) if "overlaps" in c else None),
                "hidden_buttons": hidden_buttons(c), "overflow": ov,
                "destinations": ([shell["destinations_visible"], shell["destinations"]]
                                 if "destinations" in shell else None),
                # N-25: [ColumnFit tables showing every P1 column, ColumnFit tables]
                "p1": p1_visible(shell),
                "switch_ms": c.get("switch_ms"), "first_visit": c.get("first_visit"),
                "loaded": c.get("loaded", True), "errors": len(c.get("app_errors", [])),
                "detail": {
                    "outside": _brief(c["outside"]), "clipped": _brief(c["clipped"]),
                    "covered": _brief(c.get("covered", [])),
                    "truncated": _brief(c["truncated"]),
                    "overlaps": [" / ".join(_brief([a, b])) for a, b in
                                 ((o["a"], o["b"]) for o in c.get("overlaps", [])[:DETAIL_MAX])],
                },
            })
    return out


def dialog_captures(runs: list[dict], out_dir: Path) -> list[dict]:
    """The dialogs, one entry per size and theme (classic: one PNG per scaling)."""
    out = []
    for run in runs:
        report = run["report"]
        source = source_of(report["meta"].get("platform"))
        qt = report["meta"].get("scaling") == "qt"
        for d in report.get("dialogs", []):
            for size_id, e in d.get("per_size", {}).items():
                if run["shell"] == "new":
                    rel = f"captures/dialogs/{size_id}/{d['theme']}/{d['name']}.png"
                else:
                    pct = _scale_pct(size_id) if qt else 100
                    rel = f"captures/dialogs/scale{pct}/{d['theme']}/{d['name']}.png"
                png = run["base"] + rel
                res = size_id.partition("@")[0]
                out.append({
                    "shell": run["shell"], "size": size_id, "res": res,
                    "scale": _scale_pct(size_id), "theme": d["theme"],
                    "page": f"dialog/{d['name']}", "label": d.get("title", d["name"]),
                    "png": png if (out_dir / png).is_file() else None,
                    "source": source, "fits": e.get("fits"),
                    "size_px": e.get("size") or d.get("size"),
                    "off_px": e.get("off_px"), "buttons_visible": e.get("buttons_visible"),
                    "outside": len(e.get("outside", [])), "clipped": len(e.get("clipped", [])),
                })
    return out


# -- screen, theme and performance ----------------------------------------------

def screens(runs: list[dict]) -> list[dict]:
    """The screen of each capture process (one per scaling and theme)."""
    rows = []
    for run in runs:
        report = run["report"]
        caps = report["captures"]
        for r in report.get("runs", []):
            s = r.get("screen") or {}
            g, a = s.get("geometry"), s.get("available")
            dpr = s.get("device_pixel_ratio") or 1
            taskbar = None
            if g and a:
                edges = {"top": a[1] - g[1], "left": a[0] - g[0],
                         "bottom": (g[1] + g[3]) - (a[1] + a[3]),
                         "right": (g[0] + g[2]) - (a[0] + a[2])}
                side = max(edges, key=lambda k: edges[k])
                taskbar = {"side": side if edges[side] > 0 else "none",
                           "px": edges[side], "edges": edges}
            inner = sorted({f"{c['size']}: {c['actual_window'][0]}×{c['actual_window'][1]}"
                            for c in caps if c["theme"] == r["theme"]
                            and _scale_matches(c["size"], r.get("process"),
                                               report["meta"].get("scaling"))})
            rows.append({
                "shell": run["shell"], "source": source_of(r.get("platform")
                                                           or report["meta"].get("platform")),
                "platform": r.get("platform") or report["meta"].get("platform"),
                "process": r.get("process"), "theme": r["theme"],
                "logical": g[2:] if g else None, "available": a,
                "physical": [round(g[2] * dpr), round(g[3] * dpr)] if g else None,
                "dpr": dpr, "logical_dpi": s.get("logical_dpi"),
                "physical_dpi": s.get("physical_dpi"), "name": s.get("name"),
                "effective_scale": f"{round(dpr * 100)} %", "taskbar": taskbar,
                "frame": r.get("frame"), "frame_source": r.get("frame_source"),
                "default_window": r.get("default_window"),
                "minimum_window": r.get("minimum_window"), "inner": inner})
    return rows


def _scale_matches(size_id: str, process: str | None, scaling: str | None) -> bool:
    if scaling != "qt":
        return True
    return abs(float(process or 1) * 100 - _scale_pct(size_id)) < 1


LAYOUT_KEYS = ("window", "fits", "outside", "clipped", "covered", "truncated", "overlaps")


def theme_differences(caps: list[dict]) -> list[dict]:
    """Same window, size and page, light vs dark: the layout should not move."""
    groups: dict[tuple, dict[str, dict]] = {}
    for c in caps:
        groups.setdefault((c["shell"], c["size"], c["page"]), {})[c["theme"]] = c
    rows = []
    for (shell, size, page), by in sorted(groups.items()):
        if len(by) < 2:
            continue
        light, dark = by.get("light"), by.get("dark")
        if light is None or dark is None:
            continue
        diff = {k: [light[k], dark[k]] for k in LAYOUT_KEYS if light[k] != dark[k]}
        if light["overflow"]["page_px"] != dark["overflow"]["page_px"]:
            diff["page overflow px"] = [light["overflow"]["page_px"],
                                        dark["overflow"]["page_px"]]
        lt = max((t["px"] for t in light["overflow"]["tables"]), default=0)
        dt = max((t["px"] for t in dark["overflow"]["tables"]), default=0)
        if lt != dt:
            diff["table overflow px"] = [lt, dt]
        if diff:
            rows.append({"shell": shell, "size": size, "page": page, "diff": diff})
    return rows


def _median(values: list[float]) -> float | None:
    return round(statistics.median(values)) if values else None


def performance(runs: list[dict], caps: list[dict]) -> dict:
    """Start-up and page switch times per window and theme, and per size."""
    rows = []
    for run in runs:
        for r in run["report"].get("runs", []):
            mine = [c for c in caps if c["shell"] == run["shell"] and c["theme"] == r["theme"]]
            rows.append({"shell": run["shell"], "theme": r["theme"],
                         "process": r.get("process"), "build_ms": r.get("build_ms"),
                         "startup_ms": r.get("startup_ms"),
                         "first_visit_ms": _median([c["switch_ms"] for c in mine
                                                    if c["first_visit"]]),
                         "switch_ms": _median([c["switch_ms"] for c in mine
                                               if not c["first_visit"]])})
    by_size: dict[str, dict[str, Any]] = {}
    for c in caps:
        if c["first_visit"] is False and c["switch_ms"] is not None:
            by_size.setdefault(c["size"], {}).setdefault(c["shell"], []).append(c["switch_ms"])
    sizes = {s: {k: _median(v) for k, v in d.items()} for s, d in by_size.items()}
    return {"runs": rows, "switch_by_size": sizes}


# -- the checks -----------------------------------------------------------------

def _count(caps: list[dict], pred) -> tuple[int, int]:
    hit = [c for c in caps if pred(c)]
    return len(hit), len(caps)


def checks(runs: list[dict], caps: list[dict], dialogs: list[dict]) -> list[dict]:
    """The automatic checks, one row per window and platform."""
    rows: list[dict] = []
    for run in runs:
        shell = run["shell"]
        source = source_of(run["report"]["meta"].get("platform"))
        mine = [c for c in caps if c["shell"] == shell]
        dl = [d for d in dialogs if d["shell"] == shell]

        def row(check: str, title: str, hit: int, total: int, detail: str = "",
                measured: bool = True, shell: str = shell, source: str = source,
                unmeasured: str = "not measured by this version of the tool") -> None:
            rows.append({"check": check, "title": title, "shell": shell, "source": source,
                         "status": ("n/a" if not measured else "ok" if hit == 0 else "warn"),
                         "result": (unmeasured if not measured
                                    else f"{hit} of {total} captures" if total else "-"),
                         "detail": detail})

        hit, n = _count(mine, lambda c: any(c["overflow"]["window_px"]))
        worst = max((c["overflow"]["window_px"] for c in mine), default=[0, 0],
                    key=lambda v: v[0] + v[1])
        row("window_overflow", "Window overflow: the window is larger than the available space",
            hit, n, f"largest: {worst[0]} px wide, {worst[1]} px high beyond it" if hit else "")
        hit, n = _count(mine, lambda c: c["overflow"]["page_px"] > 0)
        pages = sorted({c["page"] for c in mine if c["overflow"]["page_px"] > 0})
        row("page_overflow", "Page overflow: the page (or a scroll area that is not a table)"
            " scrolls sideways", hit, n, ", ".join(pages))
        hit, n = _count(mine, lambda c: bool(c["overflow"]["tables"]))
        wide = sorted({(c["page"], max(t["px"] for t in c["overflow"]["tables"]))
                       for c in mine if c["overflow"]["tables"]}, key=lambda x: -x[1])[:8]
        row("table_overflow", "Inner table overflow: a table's columns are wider than the table"
            " (horizontal scroll bar)", hit, n, ", ".join(f"{p} {px} px" for p, px in wide))
        hit, n = _count(mine, lambda c: c["outside"] + c["clipped"] + c["covered"] > 0)
        row("inaccessible", "Inaccessible controls: outside the visible area, cut, or covered",
            hit, n, ", ".join(sorted({c["page"] for c in mine
                                       if c["outside"] + c["clipped"] + c["covered"]}))[:400])
        hit, n = _count(mine, lambda c: c["truncated"] > 0)
        row("truncated", "Truncated texts (label / button / check box narrower than its text)",
            hit, n, f"{sum(c['truncated'] for c in mine)} texts")
        measured = any(c["overlaps"] is not None for c in mine)
        hit, n = _count(mine, lambda c: bool(c["overlaps"]))
        row("overlaps", "Overlaps: two visible controls or texts drawn over each other", hit, n,
            f"{sum(c['overlaps'] or 0 for c in mine)} pairs" if measured else "",
            measured=measured)
        hit, n = _count(mine, lambda c: bool(c["hidden_buttons"]))
        row("hidden_buttons", "Hidden buttons: a button outside, cut or covered", hit, n,
            ", ".join(sorted({b["text"] for c in mine for b in c["hidden_buttons"]}))[:400])
        hit, n = _count(dl, lambda d: d["fits"] is False)
        big = sorted({d["page"][7:] + " @ " + d["size"] for d in dl if d["fits"] is False})
        row("dialogs", "Dialogs that exceed the available space (by size or by position)",
            hit, n, ", ".join(big)[:400])
        with_buttons = [d for d in dl if d.get("buttons_visible") is not None]
        if with_buttons:
            hit, n = _count(with_buttons, lambda d: d["buttons_visible"] is False)
            row("dialog_buttons", "Dialog buttons not visible without scrolling", hit, n)
        dest = [c for c in mine if c["destinations"] is not None]
        if dest:
            hit, n = _count(dest, lambda c: c["destinations"][0] < c["destinations"][1])
            row("destinations", "Every destination visible in the sidebar (or its ☰ overlay)",
                hit, n)
        fitted = [c for c in mine if c.get("p1") is not None]
        hit, n = _count(fitted, lambda c: c["p1"][0] < c["p1"][1])
        row("p1_visible", "P1 columns visible: in every table fitted by ColumnFit, each P1"
            " column shown, not cut, at least its minimum width (design 30 §2.6)", hit, n,
            ", ".join(sorted({c["page"] for c in fitted if c["p1"][0] < c["p1"][1]}))
            if fitted else "", measured=bool(fitted),
            unmeasured="no table fitted by ColumnFit in these captures (pages adopt it from"
            " N-20 / N-23 on)")
        hit, n = _count(mine, lambda c: not c["loaded"] or c["errors"] > 0)
        row("pages_load", "Every page opens and loads its data in 30 s with no app error", hit, n,
            ", ".join(sorted({c["page"] for c in mine if not c["loaded"] or c["errors"]})))
    diffs = theme_differences(caps)
    for run in runs:
        shell = run["shell"]
        mine = [d for d in diffs if d["shell"] == shell]
        pairs = len({(c["size"], c["page"]) for c in caps if c["shell"] == shell})
        rows.append({"check": "theme_diff", "title": "Differences between themes (layout of"
                     " light vs dark at the same size and page)", "shell": shell,
                     "source": source_of(run["report"]["meta"].get("platform")),
                     "status": "ok" if not mine else "warn",
                     "result": f"{len(mine)} of {pairs} size × page pairs differ",
                     "detail": "; ".join(f"{d['size']} {d['page']}: " + ", ".join(
                         f"{k} {v[0]}→{v[1]}" for k, v in d["diff"].items())
                         for d in mine[:10])})
    perf = performance(runs, caps)
    for r in perf["runs"]:
        rows.append({"check": "performance", "title": "Performance: start-up, first visit and"
                     " page switch (median ms)", "shell": r["shell"],
                     "source": source_of(next(x["report"]["meta"].get("platform")
                                              for x in runs if x["shell"] == r["shell"])),
                     "status": "info",
                     "result": f"{r['theme']}, QT_SCALE_FACTOR {r['process'] or 1}: start-up"
                     f" {r['startup_ms']} ms, first visit {r['first_visit_ms']} ms, switch"
                     f" {r['switch_ms']} ms", "detail": ""})
    for check, text in MANUAL:
        rows.append({"check": f"manual_{check}", "title": text, "shell": "both",
                     "source": MANUAL_TAG, "status": "manual",
                     "result": "to be tested by a person", "detail": ""})
    return rows


# -- the page -------------------------------------------------------------------

CSS = """
:root{--bg:#f6f7f9;--fg:#1b1f24;--muted:#5b6470;--card:#fff;--line:#d8dde3;--ok:#1a7f37;
--warn:#b35900;--info:#0b5cad;--man:#7a3db8}
*{box-sizing:border-box}body{margin:0;font:14px/1.4 system-ui,"Segoe UI",sans-serif;
background:var(--bg);color:var(--fg)}header{padding:12px 16px;background:#1b1f24;color:#fff}
header h1{font-size:18px;margin:0 0 4px}header p{margin:0;color:#c9d1d9;font-size:12px}
nav.tabs{display:flex;gap:4px;padding:8px 16px 0}nav.tabs button{border:1px solid var(--line);
border-bottom:0;background:#e9edf1;padding:6px 12px;cursor:pointer;border-radius:6px 6px 0 0}
nav.tabs button.on{background:var(--card);font-weight:600}section{display:none;padding:12px 16px;
background:var(--card);border-top:1px solid var(--line)}section.on{display:block}
.filters{display:flex;flex-wrap:wrap;gap:12px;align-items:end;margin-bottom:12px}
.filters label{display:flex;flex-direction:column;font-size:12px;color:var(--muted)}
select{font:inherit;padding:3px}.grid{display:grid;grid-template-columns:repeat(auto-fill,
minmax(340px,1fr));gap:12px}.pair{display:grid;grid-template-columns:1fr 1fr;gap:8px;
border:1px solid var(--line);border-radius:6px;padding:8px;margin-bottom:12px}
.pair h3{grid-column:1/3;margin:0;font-size:14px}.card{border:1px solid var(--line);
border-radius:6px;padding:6px;background:var(--card);min-width:0}.card img{width:100%;
height:auto;cursor:zoom-in;border:1px solid var(--line);display:block}.card .t{font-weight:600}
.card .m{font-size:12px;color:var(--muted)}.empty{color:var(--muted);font-style:italic;
padding:24px;text-align:center;border:1px dashed var(--line)}.badge{display:inline-block;
font-size:11px;padding:0 6px;border-radius:9px;border:1px solid;margin:1px 2px 1px 0;
white-space:nowrap}.b-ok{color:var(--ok)}.b-warn{color:var(--warn)}.b-info{color:var(--info)}
.b-manual,.tag-manual{color:var(--man)}.tag-offscreen{color:var(--info)}.tag-windows{color:var(--ok)}
table{border-collapse:collapse;width:100%;font-size:13px}th,td{border:1px solid var(--line);
padding:4px 6px;text-align:left;vertical-align:top}th{background:#eef1f4}
details{font-size:12px}#box{position:fixed;inset:0;background:rgba(0,0,0,.85);display:none;
overflow:auto;z-index:9}#box.on{display:block}#box img{display:block;margin:40px auto;
max-width:none;image-rendering:pixelated}#box p{position:fixed;top:0;left:0;right:0;margin:0;
padding:8px 16px;background:#000;color:#fff;font-size:13px}
"""

JS = r"""
const D = JSON.parse(document.getElementById('data').textContent);
const $ = (s) => document.querySelector(s);
function el(tag, cls, text){const e=document.createElement(tag);if(cls)e.className=cls;
  if(text!==undefined&&text!==null)e.textContent=String(text);return e;}
function tagClass(src){return src==='manual'?'tag-manual':src==='Windows real'?'tag-windows'
  :'tag-offscreen';}
function badge(text, cls){return el('span','badge '+cls,text);}
const all = D.captures.concat(D.dialogs);
function opts(sel, values, labels){values.forEach((v)=>{const o=el('option',null,
  labels?labels(v):v);o.value=v;sel.appendChild(o);});}
const uniq = (k) => [...new Set(all.map((c)=>c[k]))].sort((a,b)=>
  (typeof a==='number'?a-b:String(a).localeCompare(String(b))));
const shells = [...new Set(D.captures.map((c)=>c.shell))];
const fShell=$('#f-shell'), fRes=$('#f-res'), fScale=$('#f-scale'), fTheme=$('#f-theme'),
  fPage=$('#f-page'), fProb=$('#f-prob'), fKind=$('#f-kind');
opts(fShell, (shells.length>1?['side']:[]).concat(shells), (v)=>v==='side'?
  'classic and new side by side':v);
opts(fRes, ['all'].concat(uniq('res')));
opts(fScale, ['all'].concat(uniq('scale').map(String)), (v)=>v==='all'?'all':v+' %');
opts(fTheme, ['all'].concat(uniq('theme')));
function pages(){const k=fKind.value;return [...new Set(all.filter((c)=>k==='all'||
  (k==='dialogs')===c.page.startsWith('dialog/')).map((c)=>c.page))].sort();}
function fillPages(){const keep=fPage.value;fPage.textContent='';opts(fPage,['all'].concat(pages()));
  if([...fPage.options].some((o)=>o.value===keep))fPage.value=keep;}
fillPages();
function problems(c){if(c.page.startsWith('dialog/'))return c.fits===false||
  c.buttons_visible===false||c.outside+c.clipped>0;
  const o=c.overflow;return !c.fits||o.page_px>0||o.tables.length>0||c.outside+c.clipped+
  c.covered+c.truncated>0||(c.overlaps||0)>0||c.hidden_buttons.length>0;}
function keep(c){const k=fKind.value;if(k!=='all'&&(k==='dialogs')!==c.page.startsWith('dialog/'))
  return false;if(fRes.value!=='all'&&c.res!==fRes.value)return false;
  if(fScale.value!=='all'&&String(c.scale)!==fScale.value)return false;
  if(fTheme.value!=='all'&&c.theme!==fTheme.value)return false;
  if(fProb.checked&&!problems(c))return false;return true;}
function pageOk(page){return fPage.value==='all'||page===fPage.value;}
function card(c){const d=el('div','card');
  d.appendChild(el('div','t',c.shell+' · '+c.size+' · '+c.theme));
  d.appendChild(el('div','m',c.page+(c.label?' — '+c.label:'')));
  if(c.png){const i=el('img');i.loading='lazy';i.alt=c.page+' '+c.size+' '+c.theme;
    i.src=c.png;i.addEventListener('click',()=>zoom(c));d.appendChild(i);}
  else d.appendChild(el('div','empty','no capture file'));
  const b=el('div');b.appendChild(badge(c.source,tagClass(c.source)));
  if(c.page.startsWith('dialog/')){b.appendChild(badge(c.fits?'fits':'exceeds the space',
      c.fits?'b-ok':'b-warn'));
    if(c.buttons_visible===false)b.appendChild(badge('buttons hidden','b-warn'));
    if(c.size_px)b.appendChild(badge(c.size_px.join('×'),'b-info'));}
  else{const o=c.overflow;
    b.appendChild(badge(c.fits?'window fits':'window +'+o.window_px.join('/')+' px',
      c.fits?'b-ok':'b-warn'));
    if(o.page_px)b.appendChild(badge('page h-scroll '+o.page_px+' px','b-warn'));
    o.tables.forEach((t)=>b.appendChild(badge('table '+t.px+' px','b-warn')));
    [['outside','outside'],['clipped','cut'],['covered','covered'],['truncated','cut texts'],
     ['overlaps','overlaps']].forEach(([k,l])=>{if(c[k])b.appendChild(badge(c[k]+' '+l,'b-warn'));});
    if(c.hidden_buttons.length)b.appendChild(badge(c.hidden_buttons.length+' hidden buttons','b-warn'));
    if(c.p1&&c.p1[0]<c.p1[1])b.appendChild(badge('P1 hidden '+c.p1.join('/'),'b-warn'));
    if(c.destinations&&c.destinations[0]<c.destinations[1])b.appendChild(
      badge('destinations '+c.destinations.join('/'),'b-warn'));
    if(c.switch_ms!==null&&c.switch_ms!==undefined)b.appendChild(badge(c.switch_ms+' ms','b-info'));
    b.appendChild(badge(c.window.join('×')+' in '+c.available.join('×'),'b-info'));}
  d.appendChild(b);
  if(c.detail){const det=el('details');det.appendChild(el('summary',null,'details'));
    Object.entries(c.detail).forEach(([k,v])=>{if(v.length){det.appendChild(el('b',null,k));
      const ul=el('ul');v.forEach((x)=>ul.appendChild(el('li',null,x)));det.appendChild(ul);}});
    c.hidden_buttons.forEach((h)=>det.appendChild(el('div',null,'button '+h.text+': '+h.why)));
    d.appendChild(det);}
  return d;}
function render(){const v=$('#view');v.textContent='';let shown=0;
  if(fShell.value==='side'){const groups=new Map();
    all.filter(keep).forEach((c)=>{const key=c.size+'|'+c.theme+'|'+(c.shell==='classic'?
      (D.pairs[c.page]||c.page):c.page);if(!groups.has(key))groups.set(key,{});
      groups.get(key)[c.shell]=c;});
    [...groups.entries()].sort().forEach(([key,g])=>{const cl=g.classic,nw=g.new;
      if(!pageOk((cl&&cl.page))&&!pageOk(nw&&nw.page))return;
      const p=el('div','pair');const [size,theme,page]=key.split('|');
      p.appendChild(el('h3',null,size+' · '+theme+' · new '+page+(cl&&cl.page!==page?
        ' (classic '+cl.page+')':'')));
      p.appendChild(cl?card(cl):el('div','empty','no classic capture for this page'));
      p.appendChild(nw?card(nw):el('div','empty','no new capture for this page'));
      v.appendChild(p);shown++;});}
  else{const g=el('div','grid');all.filter((c)=>c.shell===fShell.value&&keep(c)&&pageOk(c.page))
      .forEach((c)=>{g.appendChild(card(c));shown++;});v.appendChild(g);}
  $('#count').textContent=shown+' shown';}
function zoom(c){const box=$('#box');box.textContent='';
  box.appendChild(el('p',null,c.shell+' · '+c.size+' · '+c.theme+' · '+c.page+
    (c.png_px?' · '+c.png_px.join('×')+' px (real size)':'')+' — click or Esc to close'));
  const i=el('img');i.src=c.png;i.alt=c.page;box.appendChild(i);box.classList.add('on');}
$('#box').addEventListener('click',()=>$('#box').classList.remove('on'));
document.addEventListener('keydown',(e)=>{if(e.key==='Escape')$('#box').classList.remove('on');});
[fShell,fRes,fScale,fTheme,fPage,fProb].forEach((s)=>s.addEventListener('change',render));
fKind.addEventListener('change',()=>{fillPages();render();});
document.querySelectorAll('nav.tabs button').forEach((b)=>b.addEventListener('click',()=>{
  document.querySelectorAll('nav.tabs button,section').forEach((x)=>x.classList.remove('on'));
  b.classList.add('on');document.getElementById(b.dataset.tab).classList.add('on');}));
function table(target, cols, rows){const t=el('table');const h=el('tr');
  cols.forEach(([,l])=>h.appendChild(el('th',null,l)));t.appendChild(h);
  rows.forEach((r)=>{const tr=el('tr');cols.forEach(([k])=>{const td=el('td');
    const v=typeof k==='function'?k(r):r[k];
    if(v instanceof Node)td.appendChild(v);else td.textContent=v===null||v===undefined?'-':
      (Array.isArray(v)?v.join('×'):String(v));tr.appendChild(td);});t.appendChild(tr);});
  target.appendChild(t);}
const fSrc=$('#f-src');opts(fSrc,['all'].concat([...new Set(D.checks.map((r)=>r.source))]));
function renderChecks(){const t=$('#checks-table');t.textContent='';
  table(t,[[(r)=>badge(r.source,tagClass(r.source)),'Source'],['shell','Window'],
    [(r)=>badge(r.status,'b-'+(r.status==='n/a'?'info':r.status)),'Status'],['title','Check'],
    ['result','Result'],['detail','Detail']],
    D.checks.filter((r)=>fSrc.value==='all'||r.source===fSrc.value));}
fSrc.addEventListener('change',renderChecks);renderChecks();
table($('#screens-table'),[[(r)=>badge(r.source,tagClass(r.source)),'Source'],['shell','Window'],
  ['platform','Qt platform'],['process','QT_SCALE_FACTOR'],['theme','Theme'],
  ['physical','Physical px'],['logical','Logical px'],['available','Available (x, y, w, h)'],
  [(r)=>r.taskbar?r.taskbar.side+' '+r.taskbar.px+' px':'-','Taskbar'],
  ['dpr','devicePixelRatio'],['logical_dpi','Logical DPI'],['effective_scale','Effective scaling'],
  ['frame','Frame px'],['frame_source','Frame'],['default_window','First window'],
  ['minimum_window','Minimum window'],[(r)=>r.inner.join('; '),'Window inside per size']],D.screens);
if(D.windows_screen){const w=$('#windows-screen');
  w.appendChild(el('h3',null,'The runner\'s display as Windows reports it (outside Qt)'));
  w.appendChild(badge('Windows real','tag-windows'));
  table(w,[['k','Property'],['v','Value']],Object.entries(D.windows_screen).map(([k,v])=>({k:k,
    v:typeof v==='object'?JSON.stringify(v):v})));}
table($('#perf-table'),[['shell','Window'],['theme','Theme'],['process','QT_SCALE_FACTOR'],
  ['build_ms','Built ms'],['startup_ms','Start-up ms'],['first_visit_ms','First visit (median ms)'],
  ['switch_ms','Switch, cached (median ms)']],D.performance.runs);
table($('#perf-size'),[['size','Size'],[(r)=>r.classic,'Classic switch ms'],[(r)=>r.new,
  'New switch ms']],Object.entries(D.performance.switch_by_size).map(([s,v])=>
  Object.assign({size:s},v)));
table($('#theme-table'),[['shell','Window'],['size','Size'],['page','Page'],
  [(r)=>Object.entries(r.diff).map(([k,v])=>k+': '+JSON.stringify(v[0])+' → '+
  JSON.stringify(v[1])).join('; '),'Light → dark']],D.theme_diffs);
render();
"""


def _json_for_script(data: Any) -> str:
    """JSON safe inside <script type="application/json"> (no "</", no "<!--")."""
    return (json.dumps(data, ensure_ascii=False)
            .replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"))


def build_data(out: Path) -> dict:
    runs = load_runs(out)
    caps = captures(runs)
    dialogs = dialog_captures(runs, out)
    pairs: dict[str, str] = {}
    for run in runs:
        pairs.update(run["report"].get("meta", {}).get("pairs") or {})
    meta = [{"shell": r["shell"], **{k: v for k, v in r["report"]["meta"].items()
                                     if k != "pairs"}} for r in runs]
    windows = out / WINDOWS_SCREEN   # written by the ui-captures job (PowerShell, .NET)
    return {"meta": meta, "pairs": pairs, "captures": caps, "dialogs": dialogs,
            "windows_screen": (json.loads(windows.read_text(encoding="utf-8-sig"))
                               if windows.is_file() else None),
            "checks": checks(runs, caps, dialogs), "screens": screens(runs),
            "theme_diffs": theme_differences(caps), "performance": performance(runs, caps)}


def render(data: dict) -> str:
    meta = data["meta"]
    runs_text = "; ".join(
        f"{m['shell']}: platform {m.get('platform')}, scaling {m.get('scaling')},"
        f" {m.get('pages')} pages, themes {m.get('themes')}, generated {m.get('generated')}"
        for m in meta)
    esc = html.escape
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>UI captures (fictitious data)</title><style>{CSS}</style></head><body>
<header><h1>UI captures: classic and new window (FICTITIOUS DATA)</h1>
<p>{esc(runs_text)}. Every number and name is invented (tools/ui_fake_data.py). Generated by
downloader/tools/ui_index.py. Check sources: <b>offscreen</b> = Qt offscreen platform (modelled
screen, assumed frame); <b>Windows real</b> = Qt's real windows platform on a Windows runner;
<b>manual</b> = still needs a person.</p></header>
<nav class="tabs"><button class="on" data-tab="s-caps">Captures</button>
<button data-tab="s-checks">Checks</button><button data-tab="s-screens">Screen</button>
<button data-tab="s-perf">Performance</button><button data-tab="s-themes">Themes</button></nav>
<section id="s-caps" class="on"><div class="filters">
<label>Window<select id="f-shell"></select></label>
<label>Show<select id="f-kind"><option value="pages">pages</option>
<option value="dialogs">dialogs</option><option value="all">pages and dialogs</option></select></label>
<label>Resolution<select id="f-res"></select></label>
<label>Scaling<select id="f-scale"></select></label>
<label>Theme<select id="f-theme"></select></label>
<label>Page<select id="f-page"></select></label>
<label><span>Only with problems</span><input type="checkbox" id="f-prob"></label>
<span id="count"></span></div><div id="view"></div></section>
<section id="s-checks"><div class="filters"><label>Source<select id="f-src"></select></label>
</div><div id="checks-table"></div>
<p>Overflow, three kinds: <b>window</b> (the window is larger than the available space: px
beyond it), <b>page</b> (the page itself, or a scroll area that is not a table, scrolls
sideways), <b>inner table</b> (a table's columns are wider than the table: px over).</p></section>
<section id="s-screens"><p>One row per capture process. Physical = logical × devicePixelRatio.
Taskbar = the side where the available space is smaller than the screen. Under QT_SCALE_FACTOR
the effective scaling is the devicePixelRatio (Windows scaling × QT_SCALE_FACTOR).</p>
<div id="screens-table"></div><div id="windows-screen"></div></section>
<section id="s-perf"><div id="perf-table"></div><h3>Page switch per size (cached, median ms)</h3>
<div id="perf-size"></div></section>
<section id="s-themes"><p>Same window, size and page in light and dark: what changes in the
layout (it should be nothing).</p><div id="theme-table"></div></section>
<div id="box"></div>
<script type="application/json" id="data">{_json_for_script(data)}</script>
<script>{JS}</script></body></html>
"""


def build(out: Path) -> Path:
    """Write OUT/index.html (and OUT/checks.json) from the report(s) in OUT."""
    out = Path(out)
    data = build_data(out)
    (out / "checks.json").write_text(json.dumps(
        {"checks": data["checks"], "screens": data["screens"],
         "theme_diffs": data["theme_diffs"], "performance": data["performance"]},
        indent=1, ensure_ascii=False), encoding="utf-8")
    path = out / "index.html"
    path.write_text(render(data), encoding="utf-8")
    return path


TOP_FLAGGED = 20       # captures listed under each warning of the job's summary


def flagged(check: str, shell: str, data: dict) -> list[tuple[int, dict, str]]:
    """The captures (or dialogs, or size × page pairs) a check flags, largest
    first: (measure, capture, what was measured)."""
    caps = [c for c in data["captures"] if c["shell"] == shell]
    dialogs = [d for d in data["dialogs"] if d["shell"] == shell]
    out: list[tuple[int, dict, str]] = []
    for c in caps:
        ov, det = c["overflow"], c["detail"]
        if check == "window_overflow" and any(ov["window_px"]):
            w, h = ov["window_px"]
            out.append((w + h, c, f"{w} px wide, {h} px high beyond the available space"))
        elif check == "page_overflow" and ov["page_px"] > 0:
            out.append((ov["page_px"], c, f"{ov['page_px']} px sideways"))
        elif check == "table_overflow" and ov["tables"]:
            t = max(ov["tables"], key=lambda t: t["px"])
            more = f" (and {len(ov['tables']) - 1} more tables)" if len(ov["tables"]) > 1 else ""
            out.append((t["px"], c, f"{t['name']} {t['px']} px{more}"))
        elif check == "inaccessible" and c["outside"] + c["clipped"] + c["covered"]:
            items = (det["outside"] + det["clipped"] + det["covered"])[:3]
            out.append((c["outside"] + c["clipped"] + c["covered"], c,
                        f"{c['outside']} outside, {c['clipped']} cut, {c['covered']} covered: "
                        + "; ".join(items)))
        elif check == "truncated" and c["truncated"]:
            out.append((c["truncated"], c, f"{c['truncated']}: " + "; ".join(det["truncated"][:3])))
        elif check == "overlaps" and c["overlaps"]:
            out.append((c["overlaps"], c, f"{c['overlaps']}: " + "; ".join(det["overlaps"][:2])))
        elif check == "hidden_buttons" and c["hidden_buttons"]:
            out.append((len(c["hidden_buttons"]), c, ", ".join(
                f"{b['text']} ({b['why']})" for b in c["hidden_buttons"][:5])))
        elif check == "destinations" and c["destinations"] is not None \
                and c["destinations"][0] < c["destinations"][1]:
            shown, every = c["destinations"]
            out.append((every - shown, c, f"{shown} of {every} destinations visible"))
        elif check == "p1_visible" and c.get("p1") and c["p1"][0] < c["p1"][1]:
            ok, every = c["p1"]
            out.append((every - ok, c, f"{every - ok} of {every} tables hide a P1 column"))
        elif check == "pages_load" and (not c["loaded"] or c["errors"]):
            out.append((c["errors"], c, "not loaded in 30 s" if not c["loaded"]
                        else f"{c['errors']} app error(s)"))
    for d in dialogs:
        if check == "dialogs" and d["fits"] is False:
            out.append((0, d, f"size {d['size_px']}, beyond the area {d['off_px']}"))
        elif check == "dialog_buttons" and d.get("buttons_visible") is False:
            out.append((0, d, "its buttons are not visible without scrolling"))
    if check == "theme_diff":
        for t in data["theme_diffs"]:
            if t["shell"] == shell:
                out.append((0, dict(t, theme="light / dark"), ", ".join(
                    f"{k} {v[0]}→{v[1]}" for k, v in t["diff"].items())))
    out.sort(key=lambda x: (-x[0], x[1]["size"], x[1].get("theme", ""), x[1]["page"]))
    return out


def _cell(text: Any) -> str:
    return html.escape(str(text), quote=False).replace("|", "/").replace("\n", " ")


def checks_markdown(out: Path) -> str:
    """The checks as a Markdown table (for the job's summary), then, for every
    warning, its TOP_FLAGGED largest captures: the summary says which pages
    and sizes without downloading the ZIP."""
    data = build_data(Path(out))
    lines = ["| Source | Window | Status | Check | Result |", "|---|---|---|---|---|"]
    for r in data["checks"]:
        lines.append(f"| {r['source']} | {r['shell']} | {r['status']} |"
                     f" {r['title'].replace('|', '/')} | {r['result']} |")
    for r in data["checks"]:
        if r["status"] != "warn":
            continue
        found = flagged(r["check"], r["shell"], data)
        if not found:
            continue
        lines += ["", f"**{_cell(r['source'])} · {_cell(r['shell'])} · {_cell(r['title'])}**:"
                      f" {_cell(r['result'])}; the {min(TOP_FLAGGED, len(found))} largest:", "",
                  "| Window | Size | Theme | Page | Measured |", "|---|---|---|---|---|"]
        for _score, c, text in found[:TOP_FLAGGED]:
            lines.append(f"| {_cell(r['shell'])} | {_cell(c['size'])} |"
                         f" {_cell(c.get('theme', ''))} | {_cell(c['page'])} | {_cell(text)} |")
        if len(found) > TOP_FLAGGED:
            lines += ["", f"... and {len(found) - TOP_FLAGGED} more (index.html of the ZIP)."]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("out", help="the --out folder of ui_matrix.py")
    parser.add_argument("--markdown", action="store_true",
                        help="also print the checks as a Markdown table")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):   # Windows: a redirected stdout is not UTF-8
        sys.stdout.reconfigure(encoding="utf-8")
    path = build(Path(args.out))
    print(f"ui_index: {path}")
    if args.markdown:
        print(checks_markdown(Path(args.out)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
