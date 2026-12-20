"""The buy list sent to Price Broker Forever: what goes, what is held back and
why (PR B1, report 45 decisions 2, 7, 10 and 13; Formulas & methodology,
"Buy list: automatic flips").

The Buy tab of the game gets, in this order of precedence:

* "Added by you" (my_shopping): what you put on the buy list yourself,
  including the flips you accepted from Buy, Flips. Never blocked by a flip
  check; a flip the app had marked Skip that you add anyway keeps the reason
  in its note (a manual exception).
* "For crafting" (crafting.shopping_entries): the auction house reagents of
  the craft list. A separate intent: never blocked by a flip check or by an
  exclusion of the resale intent.
* "Flips (automatic)": LOCKED for now (autoflip_lock.py, report 45 §18): none
  is sent whatever the settings say; each candidate is held back with the
  lock as its reason. The rules below apply once the lock is lifted. Only
  with Settings > Flipping > "Send clear flips to the Buy tab by themselves" on (off by default since PR B1, also for
  existing installations). A flip goes only when it passes every guarantee
  at once (auto_checks): your own auction house, confidence A, flip_ok,
  recent support of the resale price (flipsupport, PR #148) confirmed,
  market data no older than AUTO_MAX_AGE_H, a known number of units, within
  the budget for automatic flips, no entry of yours for the same item (an
  automatic flip never widens a limit you set) and no exclusion of yours.

Exclusions (buy_exclusions): removing an entry of the buy list records
"I no longer want this trade" for its market + item + suffix + intent. The
automatic flip of that key is not sent while the exclusion lasts. It ends
when you add the item again yourself (EXCLUDE_DAYS = 0, the default: it
never ends by itself, report 45 decisions 7 and 10), or after EXCLUDE_DAYS
when that setting is above 0. It does NOT end when the statistics change: a new run of
the statistics is not new evidence you have seen and accepted (decision 7:
what you turned down never comes back by itself as a recommendation).

Data age (report 45 F9, PR A0): the scan the statistics run that computed
the flip read (item_kpis.snapshot_at, through broker_export._scan_of, the
same value Data.lua carries as marketSnapshotAt). Never looked up among the
scans of the database afterwards: a scan downloaded after the run, even one
taken before it, is not the run's. Unknown (rows computed before PR A0): the
flip is held back.
"""

from __future__ import annotations

import sqlite3
import time

from . import autoflip_lock, markets

# Settings (tuning.py, Flipping)
AUTO_MAX_AGE_H = 6.0   # automatic flips: market data no older than this (hours)
AUTO_BUDGET = 0        # automatic flips: most gold in total (copper); 0 = none is sent
AUTO_GRADES = ("A",)   # fixed (decision 2): confidence A only
EXCLUDE_DAYS = 0       # a removed entry keeps its automatic flip away this long; 0 = until re-added

RESALE, CRAFT = "resale", "craft"

EXCLUDE_SQL = ("INSERT OR REPLACE INTO buy_exclusions (region, market, item_id, suffix, intent,"
               " excluded_at, reason) VALUES (?,?,?,?,?,?,?)")
UNEXCLUDE_SQL = ("DELETE FROM buy_exclusions WHERE region = ? AND market = ? AND item_id = ?"
                 " AND suffix = ? AND intent = ?")

# The groups of the "Prepared for addon" view, in order.
GROUPS = (("list", "Added by you"), ("craft", "For crafting"), ("flip", "Flips (automatic)"),
          ("blocked", "Held back (not sent)"))


def exclusion_note() -> str:
    """What removing an entry does to its automatic flip, for the remove
    dialogs and messages of the buy list (independent review of PR B1, P2-4)."""
    days = float(EXCLUDE_DAYS or 0)
    until = (f"until you add the item again yourself or for {days:g} days" if days > 0
             else "until you add the item again yourself")
    return ("Removing an entry means you no longer want that trade: an automatic flip of the"
            f" same item is not sent again {until} (Settings, Flipping). Crafting reagents"
            " are not affected.")


def exclude_args(region: str, market: str, item_id: int, suffix: str = "",
                 intent: str = RESALE, reason: str = "removed from the buy list",
                 now: float | None = None) -> tuple:
    return (region, market, int(item_id), suffix or "", intent, int(now or time.time()), reason)


def unexclude_args(region: str, market: str, item_id: int, suffix: str = "",
                   intent: str = RESALE) -> tuple:
    return (region, market, int(item_id), suffix or "", intent)


def exclusions(conn: sqlite3.Connection, region: str, now: float | None = None) -> dict:
    """(market, item, suffix, intent) -> (excluded_at, reason, ends_at or None)
    of the exclusions still in force."""
    now = int(now or time.time())
    days = float(EXCLUDE_DAYS or 0)
    out = {}
    try:
        rows = conn.execute("SELECT market, item_id, suffix, intent, excluded_at, reason FROM"
                            " buy_exclusions WHERE region = ?", (region,)).fetchall()
    except sqlite3.Error:
        return {}
    for market, item, sfx, intent, at, reason in rows:
        ends = int(at + days * 86400) if days > 0 else None
        if ends is None or ends > now:
            out[(market, int(item), sfx or "", intent)] = (int(at), reason, ends)
    return out


def _hours(seconds: float) -> str:
    h = seconds / 3600
    return f"{h:.1f} h" if h < 10 else f"{h:.0f} h"


def _money(copper: int) -> str:
    from . import fmt
    return fmt.format_money(int(copper))


def auto_checks(row: dict, home: str, now: int, data_at: int | None) -> str | None:
    """Why an automatic flip is held back (None: it passes every guarantee but
    the budget, the entries of yours and the exclusions, checked by plan)."""
    from . import flipsupport
    market = row["market"]
    if market != home:
        return (f"Not your auction house ({markets.name(market)}): automatic flips go only for"
                f" {markets.name(home)}")
    grade = row.get("grade") or "?"
    if grade not in AUTO_GRADES:
        return f"Confidence {grade}: only confidence A is sent automatically"
    if not flipsupport.ENABLED:
        return ("Recent support cannot be checked (Settings, Flipping, \"Resale price must have"
                " sold recently\" is off): no flip is sent automatically")
    if row.get("support") != flipsupport.SUPPORTED:
        return f"Recent support of the resale price not confirmed ({row.get('support') or 'unknown'})"
    if data_at is None:
        return ("Age of the market data unknown (computed before the app recorded the scan"
                " each statistics run used; the next run records it)")
    age = now - data_at
    if age > float(AUTO_MAX_AGE_H) * 3600:
        return (f"Market data {_hours(age)} old (automatic flips: at most"
                f" {_hours(float(AUTO_MAX_AGE_H) * 3600)})")
    if not row.get("units") or int(row["units"]) <= 0:
        return "No number of units to buy"
    return None


def _flip_candidates(conn, region: str) -> list[dict]:
    from .broker_export import _scan_of
    try:
        rows = conn.execute(
            "SELECT scope, item_id, suffix, flip_max_buy, flip_units, flip_resell, grade,"
            " flip_support, computed_at, flip_profit, snapshot_at FROM item_kpis"
            " WHERE region = ? AND flip_ok = 1 AND flip_max_buy > 0", (region,)).fetchall()
    except sqlite3.Error:
        return []
    out = []
    for (market, item, sfx, max_buy, units, resell, grade, support, computed, profit,
         snapshot) in rows:
        if markets.is_market(market):
            out.append({"market": market, "itemID": int(item), "suffix": sfx or "",
                        "maxPrice": int(max_buy), "units": units, "resell": resell,
                        "grade": grade, "support": support, "computed_at": computed,
                        "profit": profit or 0,
                        # the scan this run read (report 45 F9), None = unknown
                        "data_at": _scan_of(snapshot, computed)})
    out.sort(key=lambda r: (-(r["profit"] or 0), r["market"], r["itemID"], r["suffix"]))
    return out


def plan(conn: sqlite3.Connection, region: str, home: str = "",
         now: float | None = None) -> tuple[list[dict], list[dict]]:
    """(entries sent, entries held back). The entries sent are exactly what
    broker_export.shopping writes to Data.lua (it calls this). Each held
    back entry has a reason."""
    from . import broker_export, flipping
    now = int(now or time.time())
    home = broker_export.home_market(conn, region, home)
    out: dict = {}
    blocked: list[dict] = []
    try:
        mine = conn.execute(
            "SELECT market, item_id, suffix, max_price, units, resell, added_at, note, intent_id"
            " FROM my_shopping WHERE region = ?", (region,)).fetchall()
    except sqlite3.Error:
        return [], []
    for market, item, sfx, max_price, units, resell, added, note, intent in mine:
        out[(market, item, sfx or "")] = {
            "market": market, "itemID": item, "suffix": sfx or "", "maxPrice": int(max_price),
            "units": units, "resell": resell, "source": "list", "added": added,
            "note": note or ""}
        if intent:   # report 45 B2a (Q1): the intent the addon counts the units against
            out[(market, item, sfx or "")]["intentId"] = intent
    excluded = exclusions(conn, region, now)
    if flipping.AUTO_BUY_LIST:
        budget = max(0, int(AUTO_BUDGET or 0))
        left = budget
        for f in _flip_candidates(conn, region):
            key = (f["market"], f["itemID"], f["suffix"])
            # the lock first (report 45 §18): nothing else can let a flip through
            why = (autoflip_lock.LOCKED_REASON if autoflip_lock.LOCKED
                   else auto_checks(f, home, now, f["data_at"]))
            if why is None and key in out:
                why = ("You have your own entry for this item: an automatic flip never widens"
                       " a limit you set")
            ex = excluded.get((*key, RESALE))
            if why is None and ex:
                until = (f"until {time.strftime('%d %b %H:%M', time.localtime(ex[2]))} or"
                         if ex[2] else "until") + " you add it again"
                why = (f"You removed it from the buy list"
                       f" {time.strftime('%d %b %H:%M', time.localtime(ex[0]))}: not sent {until}")
            cost = int(f["maxPrice"]) * int(f["units"] or 0)
            if why is None and not budget:
                why = ("No budget for automatic flips (Settings, Flipping, \"Automatic flips:"
                       " budget\")")
            elif why is None and cost > left:
                why = (f"Over the budget for automatic flips: costs up to {_money(cost)},"
                       f" {_money(left)} left of {_money(budget)}")
            entry = {"market": f["market"], "itemID": f["itemID"], "suffix": f["suffix"],
                     "maxPrice": f["maxPrice"], "units": f["units"], "resell": f["resell"],
                     "source": "flip"}
            if why is None:
                left -= cost
                out[key] = entry
            else:
                blocked.append({**entry, "reason": why, "grade": f["grade"]})
    seen = {(b["market"], b["itemID"], b["suffix"]) for b in blocked}
    for (market, item, sfx, intent), (at, _reason, ends) in excluded.items():
        if (market, item, sfx) in seen or (market, item, sfx) in out:
            continue
        until = (f"until {time.strftime('%d %b %H:%M', time.localtime(ends))} or"
                 if ends else "until") + " you add it again"
        blocked.append({"market": market, "itemID": item, "suffix": sfx, "maxPrice": None,
                        "units": None, "resell": None, "source": "excluded",
                        "reason": (f"You removed it from the buy list"
                                   f" {time.strftime('%d %b %H:%M', time.localtime(at))}:"
                                   f" no automatic flip {until} ({intent})")})
    names = broker_export.item_names(conn)
    try:
        from . import crafting
        for e in crafting.shopping_entries(conn, region)[0]:
            out[(e["market"], e["itemID"], "craft")] = e
    except sqlite3.Error as exc:
        broker_export.log.warning("The craft list could not be read: %s", exc)
    rows = sorted(out.values(), key=lambda r: (r["market"], names.get(r["itemID"]) or ""))
    for r in rows + blocked:
        r["name"] = names.get(r["itemID"]) or r.get("name") or ""
    for r in rows:
        r.pop("note", None)   # Data.lua does not carry the note (B2)
    if autoflip_lock.LOCKED:   # report 45 §18: a second guard, whatever happened above
        rows = [r for r in rows if r.get("source") != "flip"]
    return rows, blocked


def prepared(conn: sqlite3.Connection, region: str, home: str = "",
             now: float | None = None) -> dict:
    """The "Prepared for addon" view (Buy list): what the next export sends,
    grouped by GROUPS, plus the last Data.lua the app wrote."""
    from . import flipping
    rows, blocked = plan(conn, region, home, now)
    groups: dict = {key: [] for key, _ in GROUPS}
    for r in rows:
        groups.get(r.get("source") or "list", groups["list"]).append(r)
    groups["blocked"] = blocked
    return {"rows": rows, "groups": groups,
            "auto": autoflip_lock.allowed(flipping.AUTO_BUY_LIST),
            "auto_setting": bool(flipping.AUTO_BUY_LIST), "locked": autoflip_lock.LOCKED,
            "last_written": last_written(conn), "spend": _spend_status(conn, region, now)}


def _spend_status(conn, region, now) -> dict:
    """Report 45 B2a: the automatic spending limit (autospend.py)."""
    from . import autospend
    try:
        return autospend.status(conn, region, now)
    except sqlite3.Error as exc:
        from . import broker_export
        broker_export.log.warning("Automatic spending not read: %s", exc)
        return {}


def last_written(conn: sqlite3.Connection) -> int | None:
    """When the app last wrote Data.lua (sync_publish_log), or None. Written
    is not loaded: the game reads it at the next /reload or log in."""
    try:
        row = conn.execute("SELECT MAX(written_at) FROM sync_publish_log"
                           " WHERE outcome = 'written'").fetchone()
    except sqlite3.Error:
        return None
    return int(row[0]) if row and row[0] else None


# -- the one-time notice of PR B1 (decision 13) ------------------------------------------
PREF_KEY = "auto_buy_list_b1"   # prefs.json: the change of PR B1 was applied (and told)

NOTICE_TITLE = "Automatic flips are no longer sent to the game"
NOTICE_TEXT = (
    "This version turns off \"Send clear flips to the Buy tab by themselves\", also if it"
    " was on before.\n\n"
    "Why: flips the app found by itself went to the game's Buy tab without being shown in"
    " the app's buy list, also for other auction houses, lower confidence and old data."
    " Some of them were not supported by recent sales.\n\n"
    "Unchanged: what you add to the buy list yourself (including flips you add from Buy,"
    " Flips) and the crafting reagents are sent as before.\n\n"
    "Automatic flips are now locked: none is sent, whatever the setting says, until the"
    " protections of the next phase are built and accepted. Your setting is kept. Flips"
    " stays available to look at, and you can add any flip you want yourself.\n\n"
    "The game keeps the old list until it gets new data: click Send to addon (Settings,"
    " Addons) or wait for the next download, then type /reload in the game.\n\n"
    "Buy, Buy list, \"Prepared for addon\" shows exactly what the next export sends.")


def migrate(analysis: dict, prefs_done: bool) -> tuple[dict, bool]:
    """One-time switch of PR B1. Returns (analysis settings to keep, changed).
    The automatic list goes off for everybody once (a value stored before
    this version cannot be told from the old default); after the switch an
    ON you choose in Settings is stored (it differs from the new default) and
    stays."""
    if prefs_done or "flip_auto_buy_list" not in analysis:
        return analysis, False
    kept = {k: v for k, v in analysis.items() if k != "flip_auto_buy_list"}
    return kept, True
