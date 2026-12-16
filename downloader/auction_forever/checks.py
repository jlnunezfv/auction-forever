"""Checks of the method against what really happened (2026-12 review,
Formulas & methodology section 15). Each check writes its rows to
kpi_checks (stats.db) and may return a correction the statistics use.

D1 sale check: the API never says whether an auction sold; the app guesses
it (history.guess_outcome and the cancellation checks of section 1). Your
own auctions have the true answer in your mailbox (sold / expired /
cancelled), and the ones matched to an API auction show what the app
guessed for them. The auctions checked are your posts made with Price
Broker, which keeps the game's auction id, once all their mails came
(sellresults pairing). They are taken whatever happened to them: a sale
mail matched to an API auction by price (ingame._mail_auction) would only
add sales and push the factor up, so it is not used here.
Rows (part = guess -> truth, cases = auctions):

    sold -> sold            right
    sold -> expired/cancel  the app counted a sale that was not one
    relist/undercut -> sold the app took a real sale for a cancellation
    expired -> sold         the app took a real sale for an expiry
    unknown -> sold / ...   left out by the app

With at least SALE_CHECK_MIN checked auctions it calculates

    factor = true sales / sales the app counted       (candidate between 0.5 and 2)

among those auctions. It is a diagnostic only (PR 10F, audit report 25): the
check counts accepted id joins, not confirmed identities, its denominator is
not the statistics' own, and no evidence supports a global correction. So the
factor the statistics apply (D1_APPLIED) is always 1, whatever the count, and
no setting changes that. The total row records the raw ratio, the clamped
candidate, the applied factor, the count and a status saying why it is not
applied (sale_check_diagnostic).

D4 hidden flow: the API shows one picture an hour, so an auction posted and
bought (or taken back) between two pictures is never seen. An in-game scan
sees some of them: a listing of the scan that no API picture before or after
it holds. Their units per in-game scan against the units the app counts as
sold per hour give the share of the demand the API misses:

    hidden    = units of those listings x HIDDEN_SOLD_SHARE (the share bought)
    factor    = 1 + hidden per scan / units sold per hour

shown always; used to scale the demand only when HIDDEN_FLOW is on.
"""

from __future__ import annotations

import json
import sqlite3

# Settings (tuning.py, Calibration and my results)
SALE_CHECK_MIN = 30         # D1: checked auctions needed to calculate the factor
CHECK_DAYS = 30             # days of results / in-game scans looked at
HIDDEN_FLOW = False         # D4: add the demand the hourly API pictures miss
HIDDEN_SOLD_SHARE = 0.5     # D4: share of the hidden listings that were bought
FACTOR_LIMITS = (0.5, 2.0)
# D1 safety (PR 10F): the multiplier the statistics apply from the sale check.
# Fixed, not a setting: reaching SALE_CHECK_MIN never switches the factor on.
D1_APPLIED = 1.0
# Recorded with every diagnostic this code writes (D1 safety review P1-84): the
# application policy of the run that wrote the row. A row without it was
# written before the change; whether its factor was applied then is not known
# from the row (checks_guide reads it as unknown).
D1_POLICY = "neutral"
# Why the calculated factor is not applied (the total row's detail "status").
D1_STATUSES = {
    "unavailable": "the check could not read its evidence (no market house, or a table is"
                   " missing)",
    "no_observations": "no checked auction in the window",
    "below_minimum": "fewer checked auctions than SALE_CHECK_MIN: no candidate factor",
    "no_counted_sales": "the app counted no sale among the checked auctions: the ratio has no"
                        " denominator",
    "diagnostic_only": "calculated, never applied: the check counts accepted id joins, not"
                       " confirmed identities, and its denominator is not the statistics' own"
                       " (audit report 25)"}
HIDDEN_WINDOW = 2 * 3600  # D4: an API picture this soon after the scan shows the listing


def _in(houses) -> str:
    return f"IN ({','.join('?' * len(houses))})"


def _write(conn, region: str, scope: str, kind: str, rows: list, now: int) -> None:
    try:
        with conn:
            conn.execute("DELETE FROM kpi_checks WHERE region=? AND scope=? AND kind=?",
                         (region, scope, kind))
            conn.executemany(
                "INSERT INTO kpi_checks (region, scope, kind, part, cases, value, value2,"
                " detail, computed_at) VALUES (?,?,?,?,?,?,?,?,?)",
                [(region, scope, kind, *r, now) for r in rows])
    except sqlite3.OperationalError:
        pass


def _guess(outcome: str | None, signal: str | None) -> str:
    if outcome == "sold":
        return signal if signal in ("relist", "undercut") else "sold"
    return outcome or "listed"


# The tables the sale check's evidence comes from. sellresults reads a missing
# table as empty, so they are checked first: unreadable evidence is not an
# empty sample (D1 safety review P1-85).
EVIDENCE_TABLES = ("my_posts", "my_auction_results", "auctions")


def _post_rows(conn, region: str, houses: tuple, now: int, since: int) -> list:
    """(auction id, truth, app outcome, cancel signal) of your posts made with
    Price Broker whose game auction id is an ended API auction and whose
    mails all came (sellresults pairing), sold or not. Raises
    sqlite3.OperationalError when the evidence cannot be read."""
    from . import sellresults

    for table in EVIDENCE_TABLES:
        conn.execute(f"SELECT 1 FROM {table} LIMIT 0").fetchall()
    posts = [p for p in sellresults.load(conn, region, now, days=CHECK_DAYS).posts
             if p.get("auction_id") and p["posted_at"] >= since
             and p.get("status") in ("sold", "expired", "cancelled")]
    if not posts:
        return []
    out = []
    for p in posts:
        row = conn.execute(
            "SELECT outcome, cancel_signal FROM auctions WHERE region=? AND auction_id=?"
            f" AND house_id {_in(houses)} AND ended_at IS NOT NULL",
            (region, p["auction_id"], *houses)).fetchone()
        if row:
            out.append((p["auction_id"], p["status"], row[0], row[1]))
    return out


def sale_check_diagnostic(conn, region: str, scope: str, houses, now: int) -> dict:
    """D1 as a diagnostic: compares what the app guessed for your own auctions
    with your mailbox, writes the rows and returns the total: n, true and
    counted sales, raw ratio, clamped candidate, the applied factor (always
    D1_APPLIED) and the status saying why the candidate is not applied."""
    houses = tuple(houses)
    out: dict = {"n": 0, "true_sold": 0, "counted_sold": 0, "raw": None, "candidate": None,
                 "applied": D1_APPLIED, "application_policy": D1_POLICY,
                 "minimum": SALE_CHECK_MIN,
                 "limits": list(FACTOR_LIMITS), "status": "unavailable"}
    rows = None
    if houses:
        try:
            rows = [r[1:] for r in _post_rows(conn, region, houses, now,
                                               now - CHECK_DAYS * 86400)]
        except sqlite3.OperationalError:
            rows = None
    if rows is None:
        out["why"] = D1_STATUSES["unavailable"]
        _write(conn, region, scope, "sale_check",
               [("total", 0, None, None, json.dumps(out, sort_keys=True))], now)
        return out
    counts: dict = {}
    true_sold = counted_sold = 0
    for truth, outcome, signal in rows:
        guess = _guess(outcome, signal)
        counts[(guess, truth)] = counts.get((guess, truth), 0) + 1
        true_sold += truth == "sold"
        counted_sold += guess == "sold"
    n = sum(counts.values())
    if n == 0:
        status = "no_observations"
    elif n < SALE_CHECK_MIN:
        status = "below_minimum"
    elif not counted_sold:
        status = "no_counted_sales"
    else:
        status = "diagnostic_only"
    # the raw ratio whenever it has a denominator; the clamped candidate only
    # from SALE_CHECK_MIN on. Neither is applied.
    raw = true_sold / counted_sold if counted_sold else None
    candidate = (min(max(raw, FACTOR_LIMITS[0]), FACTOR_LIMITS[1])
                 if raw is not None and status == "diagnostic_only" else None)
    out.update(n=n, true_sold=true_sold, counted_sold=counted_sold, raw=raw,
               candidate=candidate, status=status, why=D1_STATUSES[status])
    rws = [(f"{g} -> {t}", c, c / n if n else None, None, None)
           for (g, t), c in sorted(counts.items(), key=lambda kv: -kv[1])]
    right = sum(c for (g, t), c in counts.items()
                if (g == "sold") == (t == "sold") and g != "unknown")
    rws.append(("total", n, right / n if n else None, candidate,
                json.dumps(out, sort_keys=True)))
    _write(conn, region, scope, "sale_check", rws, now)
    return out


def sale_check(conn, region: str, scope: str, houses, now: int) -> float:
    """D1 as the statistics apply it (analysis.market_v2): records the
    diagnostic (sale_check_diagnostic) and returns the applied multiplier,
    D1_APPLIED, never the calculated candidate."""
    sale_check_diagnostic(conn, region, scope, houses, now)
    return D1_APPLIED


def hidden_flow(conn, region: str, scope: str, houses, now: int,
                sold_per_hour: float | None) -> float | None:
    """D4: the demand the hourly API pictures miss, from the in-game scans
    (see the module text). Writes the rows and returns the factor when
    HIDDEN_FLOW is on, else None."""
    houses = tuple(houses)
    if not houses:
        return None
    since = now - CHECK_DAYS * 86400
    try:
        scans = conn.execute(
            "SELECT scan_id, api_house_id, started_at FROM addon_scans WHERE region = ?"
            f" AND api_house_id {_in(houses)} AND api_final = 1 AND started_at >= ?"
            " AND import_state = 'complete'",  # review P0-14: whole scans only
            (region, *houses, since)).fetchall()
    except sqlite3.OperationalError:
        return None
    # The units of a scan never change once the API pictures of the two hours
    # after it are in: kept in kpi_checks (kind hidden_scan, part = scan) and
    # not counted again (about half a minute per run with a month of scans).
    try:
        kept = {part: (int(h), int(v)) for part, h, v in conn.execute(
            "SELECT part, cases, value FROM kpi_checks WHERE region = ? AND scope = ?"
            " AND kind = 'hidden_scan'", (region, scope))}
    except sqlite3.OperationalError:
        kept = {}
    hidden_units = seen_units = 0
    keep = []
    for scan_id, house, at in scans:
        units = kept.get(scan_id)
        if units is None:
            units = _scan_units(conn, region, house, scan_id, at)
            if units is None:
                continue
        hidden_units += units[0]
        seen_units += units[1]
        if now > at + HIDDEN_WINDOW:  # the pictures after it are all in
            keep.append((scan_id, units[0], units[1], None, None))
    _write(conn, region, scope, "hidden_scan", keep, now)
    n = len(scans)
    per_scan = hidden_units * HIDDEN_SOLD_SHARE / n if n else None
    factor = None
    if per_scan is not None and sold_per_hour:
        factor = min(1 + per_scan / sold_per_hour, FACTOR_LIMITS[1])
    _write(conn, region, scope, "hidden_flow",
           [("total", n, hidden_units / seen_units if seen_units else None, factor,
             json.dumps({"hidden_units": hidden_units, "seen_units": seen_units,
                         "sold_per_hour": sold_per_hour}))], now)
    return factor if HIDDEN_FLOW else None


def _scan_units(conn, region: str, house: int, scan_id: str, at: int) -> tuple | None:
    """(hidden units, seen units) of one in-game scan for hidden_flow: a
    listing is hidden when no auction of the same item, suffix, stack and
    unit price was first seen by the API within HIDDEN_WINDOW after it."""
    try:
        seen, = conn.execute(
            "SELECT TOTAL(quantity) FROM addon_auctions WHERE scan_id = ?"
            " AND match IN ('matched', 'ambiguous', 'not_found')", (scan_id,)).fetchone()
        rows = conn.execute(
            "SELECT item_id, suffix, quantity, unit_price FROM addon_auctions"
            " WHERE scan_id = ? AND match = 'not_found' AND unit_price",
            (scan_id,)).fetchall()
    except sqlite3.OperationalError:
        return None
    hidden = 0
    # one query per item (not per listing, 5x fewer): the auctions first
    # seen in the window, as (suffix, stack, unit price)
    by_item: dict = {}
    for item, sfx, qty, unit in rows:
        by_item.setdefault(item, []).append((sfx or "", qty, unit))
    for item, listings in by_item.items():
        later = set(conn.execute(
            "SELECT COALESCE(suffix, ''), start_quantity, unit_price"
            " FROM auctions INDEXED BY ix_auctions_item WHERE region = ?"
            " AND house_id = ? AND item_id = ? AND first_seen > ? AND first_seen <= ?",
            (region, house, item, at, at + HIDDEN_WINDOW)).fetchall())
        for key in listings:
            if key not in later:
                hidden += key[1] or 0
    return hidden, int(seen)


def rows(conn, region: str, scope: str, kind: str) -> list[dict]:
    """The stored rows of one check, for the window."""
    try:
        cur = conn.execute(
            "SELECT part, cases, value, value2, detail, computed_at FROM kpi_checks"
            " WHERE region=? AND scope=? AND kind=? ORDER BY cases DESC",
            (region, scope, kind))
    except sqlite3.OperationalError:
        return []
    return [{"part": p, "cases": c, "value": v, "value2": v2,
             "detail": json.loads(d) if d else {}, "computed_at": at}
            for p, c, v, v2, d, at in cur]
