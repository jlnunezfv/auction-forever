"""PR 10E.2 report aggregation (Phase 0, offline): the label runs of the PR 7B
engine and the retention-safe runs, read and compared. docs/audit/24 §14,
methodology section 37.

Nothing here computes a scenario: the runs are made by
`correctionimpact.run_scenario` (full rebuild) and
`labelintegrity.run_retention_scenario` (complete days only). This module
reads them, one at a time (fourteen 7B result files at once exhaust a 16 GB
machine), and only after it has established, per run set:

- its provenance: the package tree that made the runs hashes to the code
  hash every run file records (nothing recorded is rewritten);
- its execution compatibility with the code making the report
  (`codeidentity.require_compatible`): every definition reachable from the
  scenario roots is identical, so the report-only differences are listed
  and a change to scenario generation is refused (review P0-71b).

The report keeps every denominator explicit (review P1-75): all statistics
rows, market rows, the projected export entries (the market rows the
addon's Data.lua would hold, never the historical file), entries added or
removed. A probability change is given in absolute points and relative
terms. The own sale-mail score is a recognition count of mailed sales, not
a classifier accuracy. An exported chance is not a forecast shown to the
player, and a changed decision field is not a changed player decision.

Cross-scenario robustness (review P1-76) is descriptive across the tested
assumptions, never a proof of optimality.
"""
from __future__ import annotations

import json
from pathlib import Path

from . import codeidentity as cid
from . import correctionimpact as ci
from . import kpis
from . import labelintegrity as li
from . import markets

LABELIMPACT_VERSION = 3
# A row is missing_entry when its exported entry is absent in the baseline or
# in a run; value_appears_or_disappears when the dimension's representative
# field (rec, c8) is empty on one side only: a recommendation or a chance
# that one assumption produces and another does not.
RELIST_RUNS = ("LS", "LU")
UNKNOWN_RUNS = ("LZ", "LN")
A201_RUNS = ("S1",)
OFFSET_TRIPLES = (("LS", "LZ", "C1"), ("LU", "LZ", "C2"))   # component, component, cumulative
DIMENSIONS = ("price", "chance", "recommendation")
SIGN_FIELD = {"price": "rec", "chance": "c8"}
PROB_FIELDS = ("prob_2h", "prob_8h", "prob_24h", "rec_prob_2h", "rec_prob_8h", "rec_prob_24h",
               "model_prob_2h", "model_prob_8h", "model_prob_24h")
SENSITIVE = ("relist_only", "unknown_only", "both", "cumulative_or_a201_only")


class LabelImpactError(Exception):
    pass


def _is_market(key: str) -> bool:
    return markets.is_market(key.split("|", 1)[0])


# -- identities ---------------------------------------------------------------------------------
def run_set_identity(work: Path, engine_root: Path | None, roots, commit: str | None = None,
                     current_root: Path | None = None) -> dict:
    """The execution identity of one run set, checked: the recorded code hash
    of the work folder equals the hash of the tree named as its engine, and
    that tree is execution-compatible with the current code (or is it)."""
    current = Path(current_root or ci.package_root())
    engine = Path(engine_root) if engine_root else current
    recorded = json.loads((Path(work) / "inputs.json").read_text(encoding="utf-8"))
    engine_sha = ci.package_hash(engine)
    if recorded.get("code_sha256") != engine_sha:
        raise LabelImpactError(
            f"the runs in {work} were not made by {engine}: recorded code"
            f" {recorded.get('code_sha256')}, tree {engine_sha}")
    compat = cid.require_compatible(engine, current, roots)
    return {"work": str(Path(work).resolve()), "engine_tree": str(engine.resolve()),
            "engine_commit": commit, "engine_package_sha256": engine_sha,
            "recorded_code_sha256": recorded["code_sha256"],
            "report_package_sha256": ci.package_hash(current),
            "execution_compatibility": compat}


def expected_inputs(base_inputs: dict, identity: dict) -> dict:
    """The inputs every run of the set must carry: the report's inputs with
    the engine's own (verified) code hash; every other field must match."""
    return dict(base_inputs, code_sha256=identity["engine_package_sha256"])


# -- per-row dimensions -------------------------------------------------------------------------
def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def dims(a: list | None, b: list | None) -> dict:
    """Per dimension (price, chance, recommendation) of one exported entry:
    (above threshold, sign of the change of its representative field, or 0)
    with the analytical thresholds of PR 7B; 'missing' when the entry exists
    on one side only; 'undefined' when the representative field is empty on
    one side."""
    if a is None or b is None:
        return {d: "missing" for d in DIMENSIONS}
    names = ci._fields()
    out: dict = {}
    for dim, group in (("price", ci.EFFECTIVE_PRICES), ("chance", ci.EFFECTIVE_CHANCES),
                       ("recommendation", ci.EFFECTIVE_DECISIONS)):
        above = False
        for i, f in enumerate(names):
            if f not in group:
                continue
            x = a[i] if i < len(a) else None
            y = b[i] if i < len(b) else None
            if x == y:
                continue
            if dim == "price":
                r = ci._rel(x, y)
                above |= (1.0 if r is None else r) >= ci.RELEVANT_PRICE
            elif dim == "chance":
                d = abs(float(y) - float(x)) if _num(x) and _num(y) else 1.0  # type: ignore[arg-type]
                above |= d >= ci.RELEVANT_CHANCE
            else:
                above = True
        sign = 0
        field = SIGN_FIELD.get(dim)
        if field is not None:
            i = names.index(field)
            x = a[i] if i < len(a) else None
            y = b[i] if i < len(b) else None
            if (x is None) != (y is None):
                out[dim] = "undefined"
                continue
            if _num(x) and _num(y):
                sign = (y > x) - (y < x)  # type: ignore[operator]
        out[dim] = (above, sign)
    return out


class Robustness:
    """A compact per-market-row state across runs, filled one run at a time."""

    def __init__(self, s0r: dict, classes: dict[str, int]):
        self.base = s0r["export"]
        self.keys = sorted(k for k in s0r["kpis"] if _is_market(k))
        liq, _b = ci.liquidity_cohorts(s0r)
        self.segment: dict[str, dict[str, str]] = {}
        for k in self.keys:
            _scope, item, suffix = (k.split("|") + ["", ""])[:3]
            kind = "gear" if suffix or classes.get(item) in ci.GEAR_CLASSES else "commodity"
            fam = str((s0r["kpis"].get(k) or {}).get("rec_prob_src") or "none")
            self.segment[k] = {"kind": kind, "liquidity": liq.get(k, "not_in_baseline"),
                               "model_family": fam}
        self.state: dict[str, dict[str, dict]] = {k: {} for k in self.keys}
        self.runs: list[str] = []

    def add(self, name: str, run: dict) -> None:
        self.runs.append(name)
        exp = run["export"]
        for k in self.keys:
            self.state[k][name] = dims(self.base.get(k), exp.get(k))

    def classify(self, key: str, dim: str, runs: tuple | None = None) -> tuple[str, bool]:
        st = self.state[key]
        names = [r for r in self.runs if runs is None or r in runs]
        vals = {r: st[r][dim] for r in names if r in st}
        if self.base.get(key) is None or any(v == "missing" for v in vals.values()):
            return "missing_entry", False
        if any(v == "undefined" for v in vals.values()):
            return "value_appears_or_disappears", False
        changed = {r for r, v in vals.items() if v[0]}
        if not changed:
            cat = "stable"
        elif changed & set(RELIST_RUNS) and changed & set(UNKNOWN_RUNS):
            cat = "both"
        elif changed & set(RELIST_RUNS):
            cat = "relist_only"
        elif changed & set(UNKNOWN_RUNS):
            cat = "unknown_only"
        else:
            cat = "cumulative_or_a201_only"
        offset = False
        for x, y, c in OFFSET_TRIPLES:
            if x in vals and y in vals and c in vals and vals[x][0] and vals[y][0] \
                    and not vals[c][0]:
                sx, sy = vals[x][1], vals[y][1]
                if dim == "recommendation" or (sx and sy and sx != sy):
                    offset = True
        return cat, offset

    def report(self) -> dict:
        without_ln = tuple(r for r in self.runs if r != "LN")
        out: dict = {"runs": list(self.runs), "market_rows": len(self.keys),
                     "categories": ["stable", *SENSITIVE, "value_appears_or_disappears",
                                    "missing_entry"],
                     "note": "descriptive robustness across the tested assumptions; not a"
                             " proof that any value is right or optimal"}
        for label, runs in (("all_runs", None), ("without_LN", without_ln)):
            block: dict = {}
            for dim in DIMENSIONS:
                seg: dict = {}
                for k in self.keys:
                    cat, off = self.classify(k, dim, runs)
                    for sname in ("all",) + tuple(f"{d}:{v}" for d, v in self.segment[k].items()):
                        c = seg.setdefault(sname, {"n": 0, "offsetting": 0})
                        c["n"] += 1
                        c[cat] = c.get(cat, 0) + 1
                        c["offsetting"] += off
                block[dim] = dict(sorted(seg.items()))
            joint: dict = {"stable_all_three": 0, "price_stable_only": 0}
            for k in self.keys:
                cats = {d: self.classify(k, d, runs)[0] for d in DIMENSIONS}
                joint["stable_all_three"] += all(c == "stable" for c in cats.values())
                joint["price_stable_only"] += (cats["price"] == "stable"
                                               and cats["chance"] != "stable")
            block["joint"] = joint
            out[label] = block
        return out


# -- denominators -------------------------------------------------------------------------------
def denominators(base: dict, run: dict, cmp: dict) -> dict:
    """Every denominator of one comparison (review P1-75)."""
    keys = set(base["kpis"]) | set(run["kpis"])
    market = sum(1 for k in keys if _is_market(k))
    eb, er = set(base["export"]), set(run["export"])
    above = cmp["layers"]["export_fields_above_threshold"]
    prob = {}
    for c in PROB_FIELDS:
        col = cmp["columns"].get(c)
        if not col:
            continue
        ab, rel = col["abs_change"], col["rel_change"]
        prob[c] = {"rows_changed": col["rows"],
                   "abs_points_median": None if ab["median"] is None else round(100 * ab["median"], 3),
                   "abs_points_p90": None if ab["p90"] is None else round(100 * ab["p90"], 3),
                   "rel_median": rel["median"], "rel_n": rel["n"]}
    return {"statistics_rows": len(keys), "market_rows": market,
            "region_rows": len(keys) - market,
            "export_entries_base": len(eb), "export_entries_run": len(er),
            "export_entries_added": len(er - eb), "export_entries_removed": len(eb - er),
            "export_entries_changed": cmp["layers"]["export_fields_changed"],
            "export_above_threshold": above,
            "share_above_of_market_rows": round(above / market, 4) if market else None,
            "share_above_of_export_entries": round(above / len(eb | er), 4) if eb | er else None,
            "statistics_rows_changed": cmp["rows_changed"],
            "probability_changes": prob}


def sale_mail_recognition(run: dict) -> dict:
    """The 7B own sale-mail score, named for what it is: every scored own
    auction has a sale mail, so it counts how many mailed sales the labels
    recognise as sold; it is not an accuracy or a precision of the
    classifier (no confirmed expiry or cancellation is scored)."""
    m = ci.l1_score(run)
    rec = m["tp"] + m["fn"]
    return {"mailed_sales_scored": m["n"], "labelled_sold": m["tp"],
            "labelled_not_sold": m["fn"], "labelled_unknown_or_listed": m["unknown"] + m["listed"],
            "decided": m["decided"],
            "recognition_among_decided": round(m["tp"] / rec, 4) if rec else None,
            "decided_coverage": round(m["decided"] / m["n"], 4) if m["n"] else None,
            "non_sales_scored": m["fp"] + m["tn"]}


def _run_summary(base: dict, r: dict, cmp: dict, touched: set, classes: dict) -> dict:
    direct = [k for k in cmp["changed_keys"] if k.split("|")[1] in touched]
    return {
        "flags": r["flags"],
        "comparison": ci._strip(cmp),
        "denominators": denominators(base, r, cmp),
        "direct_vs_market_wide": {"rows_changed": len(cmp["changed_keys"]),
                                  "direct": len(direct),
                                  "market_wide": len(cmp["changed_keys"]) - len(direct)},
        "key_fields": {c: cmp["columns"][c] for c in li.KEY_FIELDS if c in cmp["columns"]},
        "zero_moves": {c: li._zero_moves(base, r, c) for c in ("sold_units", "velocity_per_hour")},
        "cohorts": ci.cohorts(base, cmp, touched, classes),
        "near_threshold": ci.near_threshold(cmp),
        "rows_changed_without_own_input_change": ci.calibration_path(cmp),
        "sale_mail_recognition": sale_mail_recognition(r)}


def _touched(r: dict) -> set:
    touched = {str(i) for t in r["touched"].values() if isinstance(t, dict)
               for i in t.get("items", [])}
    for t in r["touched"].get("labels", {}).values():
        if isinstance(t, dict):
            touched |= {str(i) for i in t.get("items", [])}
    return touched


def _touched_counts(r: dict) -> dict:
    return {c: ({k: v for k, v in t.items() if k != "items"} | {"items": len(t["items"])}
                if isinstance(t, dict) and "items" in t else
                {f: ({k: v for k, v in x.items() if k != "items"} | {"items": len(x["items"])})
                 if isinstance(x, dict) and "items" in x else x for f, x in t.items()})
            for c, t in r["touched"].items()}


def _above(cmp: dict) -> set:
    return {k for k, d in cmp["_rows"].items() if d["class"] == "export_changed_above_threshold"}


def _overlap(full: set, ret: set) -> dict:
    both = full & ret
    union = full | ret
    return {"full_rebuild": len(full), "retention_safe": len(ret), "both": len(both),
            "full_only": len(full - ret), "retention_only": len(ret - full),
            "jaccard": round(len(both) / len(union), 4) if union else None}


# -- the report ---------------------------------------------------------------------------------
def impact_report(folder: Path, stamp: str, work: Path, region: str = li.REGION,
                  settings: dict | None = None, engine_code: Path | None = None,
                  engine_commit: str | None = None, retention_work: Path | None = None,
                  retention_code: Path | None = None,
                  retention_commit: str | None = None) -> dict:
    """10E.2: the label runs against S0r, the retention-safe runs against R0
    and against their full-rebuild counterparts, cross-scenario robustness.
    Each run set is read only under its verified execution identity."""
    from . import pitbacktest
    conn = pitbacktest.open_backup(folder, stamp)
    try:
        run = ci.stored_run(conn, region, settings)
        base_inputs = ci.inputs_of(conn, folder, stamp, region, run, None, None)
        stored = ci.kpi_rows(conn, region)
        classes = ci.item_classes(conn)
        days: dict = {}
        for (h,) in conn.execute("SELECT DISTINCT house_id FROM snapshots WHERE region = ?",
                                 (region,)).fetchall():
            for day in range(run["now"] // 86400 - kpis.ENGINE_DAYS - 1, run["now"] // 86400 + 1):
                st = kpis.day_status(conn, region, h, day)
                days[st] = days.get(st, 0) + 1
    finally:
        conn.close()
    ident = {"full_rebuild": run_set_identity(work, engine_code, cid.EXECUTION_ROOTS,
                                              engine_commit)}
    inputs = expected_inputs(base_inputs, ident["full_rebuild"])
    names = ["S0", "S0r", "S1"] + [n for n, _f, _r in li.LABEL_RUNS]
    heads: dict = {}

    def load(w: Path, n: str, inp: dict) -> dict:
        r = ci.load_scenario(Path(w), n, inp)
        if r is None:
            raise LabelImpactError(f"run {n} not computed in {w}")
        heads[n] = {"flags": r["flags"], "seconds": r.get("seconds"),
                    "rollups_rebuilt": r.get("rollups_rebuilt"),
                    "retention": r.get("retention"),
                    "content_sha256": r["content_sha256"]}
        return r

    out: dict = {}
    above_sets: dict[str, set] = {}
    retention: dict | None = None
    with ci.settings_in_effect(run):
        s0, s0r = load(work, "S0", inputs), load(work, "S0r", inputs)
        acceptance = {"S0_equals_stored": ci.stored_equal(stored, s0),
                      "rollup_rebuild_S0_vs_S0r": ci._strip(ci.compare(s0, s0r)),
                      "sale_mail_recognition_S0r": sale_mail_recognition(s0r),
                      "export_entries": {"S0": len(s0["export"]), "S0r": len(s0r["export"])}}
        del s0, stored
        robust = Robustness(s0r, classes)
        for n in names[2:]:
            r = load(work, n, inputs)
            cmp = ci.compare(s0r, r)
            out[n] = _run_summary(s0r, r, cmp, _touched(r), classes)
            out[n]["touched"] = _touched_counts(r)
            if n in {f for _r, f in li.RETENTION_PAIRS}:
                above_sets[n] = _above(cmp)
            robust.add(n, r)
            del r, cmp
        if retention_work is not None:
            ident["retention_safe"] = run_set_identity(retention_work, retention_code,
                                                       cid.RETENTION_ROOTS, retention_commit)
            rinputs = expected_inputs(base_inputs, ident["retention_safe"])
            r0 = load(retention_work, "R0", rinputs)
            retention = {"R0_vs_S0r": ci._strip(ci.compare(s0r, r0)),
                         "R0_rebuild": r0.get("retention"), "runs": {}}
            del s0r
            for rn, full in li.RETENTION_PAIRS:
                r = load(retention_work, rn, rinputs)
                cmp = ci.compare(r0, r)
                summ = _run_summary(r0, r, cmp, _touched(r), classes)
                summ["against_full_rebuild"] = {"full_run": full,
                                                "above_threshold": _overlap(above_sets[full],
                                                                            _above(cmp))}
                retention["runs"][rn] = summ
                del r, cmp
    results = {"acceptance": acceptance, "runs": out, "retention_safe": retention,
               "robustness": robust.report(),
               "day_status_in_engine_window": dict(sorted(days.items())),
               "thresholds": {"relevant_price_rel": ci.RELEVANT_PRICE,
                              "relevant_chance_abs": ci.RELEVANT_CHANCE,
                              "relevant_demand_rel": li.RELEVANT_CHANGE},
               "not_evaluated": "predictive accuracy and economic improvement: no recorded"
                                " forecasts, no replay. An exported chance is not a forecast"
                                " shown to the player; a changed decision field is not a"
                                " changed player decision (7B POLICY_NOTE)",
               "market_level_note": "rows_changed_without_own_input_change counts rows whose"
                                    " labels, demand and percentiles did not change: they move"
                                    " through market-level figures, which this report does"
                                    " not separate into calibration and other inputs"}
    header = {"version": LABELIMPACT_VERSION, "inputs": base_inputs,
              "settings_effective": ci.effective_settings(run["settings"]),
              "identities": ident, "runs": heads, "production_unchanged": True}
    return {"header": header, "results": results,
            "results_sha256": li.ts.sha(json.dumps(results, sort_keys=True, default=str))}
