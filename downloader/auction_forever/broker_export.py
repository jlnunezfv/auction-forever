"""Sends the recommended prices to the Price Broker Forever addon.

WoW addons cannot read files while the game runs: they only get what WoW
loads at login or /reload, that is their own .lua files and their
SavedVariables. So the app writes the prices as a small separate addon,
PriceBrokerForever_Data (a .toc and Data.lua, in the AddOns folder by
default, see Config.broker_data_path), which defines the global table
PriceBrokerForever_AppData. Price Broker Forever lists it as an optional
dependency, so WoW loads it first.

Why a separate folder: the addon's own data (settings, last prices, the log
of posted auctions) lives in WoW's SavedVariables file
PriceBrokerForeverDB, which only WoW writes. The app never touches that file,
and installing a new version of the addon (which replaces the folder
PriceBrokerForever) never deletes the prices. Each side owns one file.

The data is one table per market ("pve_horde"...: every auction house of a
server type and faction, markets.py) with, per item, the 2 / 8 / 24 h prices
at 80 %, the listing time and the sell now / wait advice (section 13) and a few
statistics from item_kpis (Formulas & methodology (methodology.py)).
"""

from __future__ import annotations

import contextlib
import json
import logging
import math
import os
import re
import sqlite3
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from . import autospend, decisionjournal, listsync, luacheck, markets, selltiming, synchealth, testcenter
from . import sellmodel as sm
from .suffixes import BONUS_SUFFIXES

log = logging.getLogger(__name__)

ADDON = "PriceBrokerForever"
DATA_ADDON = "PriceBrokerForever_Data"
FORMAT_VERSION = 1
DEFAULT_INTERFACE = "16001"

# Short name in the addon -> item_kpis column. The order is the order of the
# values of every item in Data.lua (the addon reads it from `fields`).
FIELDS = (
    ("p2", "price_2h_80"),        # copper per unit, sells within 2 h with 80 % chance
    ("p8", "price_8h_80"),
    ("p24", "price_24h_80"),
    ("floor", "sell_floor"),      # lowest price worth posting at (reserve / min price, P4)
    ("p50", "p50"),               # usual sale price
    ("max", "max_price"),         # recommended maximum
    ("grade", "grade"),           # confidence A / B / C
    ("vel", "velocity_per_hour"),  # units sold per hour
    ("stack", "stack_size"),      # usual stack posted
    ("minNow", "min_price_now"),  # lowest price listed at the last download
    # 13 duration and timing (selltiming.py)
    ("l2", "listing_2h"),         # listing time (hours) recommended for the 2 h price
    ("l8", "listing_8h"),
    ("l24", "listing_24h"),
    ("when", "sell_when"),        # now / later / days / queue / stuck (for timingHours)
    ("waitH", "sell_wait_h"),     # hours to wait (0 = sell now)
    ("at", "sell_at"),            # unix time to sell at
    ("gain", "sell_gain"),        # expected price change of waiting (0.06 = +6 %)
    ("then", "sell_price_then"),  # expected price then (copper)
    ("unsold", "my_unsold_streak"),  # your auctions back unsold in a row since the last sale
    ("expired", "my_expired"),    # your expired / cancelled / sold auctions (mailbox)
    ("cancelled", "my_cancelled"),
    ("sold", "my_sold"),
    ("listed", "listed_units"),   # units listed at the last download
    # 2026-12 review (Price Broker Forever 1.10.0)
    ("p25", "floor_price"),       # min price: P25 of genuine sales
    ("rec", "rec_price"),         # P3 / P5: the one recommended price
    ("recL", "rec_listing"),      # its listing time (hours)
    ("c2", "rec_prob_2h"),        # its chance to sell within 2 / 8 / 24 h
    ("c8", "rec_prob_8h"),
    ("c24", "rec_prob_24h"),
    ("why", "rec_why"),           # chance / gold per hour / balanced
    ("up", "followed_up"),        # 1 = the price follows a market dearer than P90
    ("mine", "my_listed_units"),  # your own units listed (left out of the queue, P1)
    ("d8", "demand_8h_p50"),      # P6: units bought in a usual 8 h / 24 h
    ("d24", "demand_24h_p50"),
    ("res", "reserve_price"),     # P4: what holding the item is worth
    # 2026-12-12 pricing phase 1: gear by item + suffix (gearprice.py, section 21)
    ("gpr", "gear_price"),        # gear: price (just under the same suffix, capped)
    ("gref", "gear_ref"),         # gear: usual price of the item + suffix
    ("gcap", "gear_cap"),         # gear: highest price (P75 of sales)
    ("g2", "gear_chance_2h"),     # gear: chance to sell in a 2 / 8 / 24 h listing
    ("g8", "gear_chance_8h"),
    ("g24", "gear_chance_24h"),
    ("gsx", "gear_sfx_effect"),   # gear: sell rate of the suffix vs its item (0.08 = +8 pts)
    ("gvend", "gear_vendor"),     # gear: what a vendor pays
    ("gde", "gear_de"),           # gear: its disenchanting materials after the cut
    ("gst", "gear_streak"),       # gear: your auctions of it back unsold in a row
    # 2026-12-12 pricing phase 2: the wall rule for materials (wallrule.py, section 22)
    ("p75", "p75"),               # P75 of the sales (cap of the wall price)
    # 2026-12-12 pricing phase 4: A/B test of the new rules (rulesab.py, section 24)
    ("abOld", "rules_arm"),       # 1 = this item is priced the old way during the test
    # PR 4 (truthful display): what c2 / c8 / c24 are (model / market / market+own /
    # variant[+own][+default-timing], kpis.V2_TYPES rec_prob_src)
    ("cs", "rec_prob_src"),
    # report 45 decision 12 (PR A2a): the evidence Price Broker checks a flip's
    # original resale target against (flipsupport.py): the recent support state,
    # the resale price it was checked at and the newest scan it read. Sent only
    # with a state; kept last so items without a check carry none of them.
    ("fs", "flip_support"),
    ("fsR", "flip_resell"),
    ("fsAt", "flip_support_at"),
)
FLIP_EVIDENCE = ("fs", "fsR", "fsAt")
INT_FIELDS = {"p2", "p8", "p24", "floor", "p50", "max", "stack", "minNow", "l2", "l8", "l24",
              "at", "then", "unsold", "expired", "cancelled", "sold", "listed",
              "p25", "rec", "recL", "up", "mine", "res", "gpr", "gref", "gcap", "gvend",
              "gde", "gst", "p75", "fsR", "fsAt"}
OBJECTIVE_NAMES = {0: "chance", 1: "gold per hour", 2: "balanced"}
JOURNAL = True        # T3: keep what the app told the addon, for the items you follow
JOURNAL_DAYS = 90     # T3: days kept
# The longest wait for the journal's own short write after an export from a
# read-only connection (the window's): the prices are written by then, so a
# busy database leaves the journal for the next export of the same data time.
JOURNAL_WAIT_SECONDS = 10
# The same wait for the last export when the app quits: it runs on the
# window's thread, so a busy database must not hold the window longer.
JOURNAL_WAIT_AT_QUIT_SECONDS = 1


class ExportError(Exception):
    """A problem the window shows as it is."""


@dataclass
class ExportResult:
    folder: Path
    markets: int
    items: int
    generated_at: int
    constants: int = 0   # different values in Data.lua (the game refuses > 262,143)
    stamp: listsync.Stamp | None = None   # what it was made from (report 45 C1)
    # The recommendation journal (T3), apart from the export: the rows added
    # (None: journal off, or not recorded) and why it was not recorded. A
    # journal problem never makes the export a failure.
    journal_rows: int | None = None
    journal_error: str = ""

    def text(self) -> str:
        when = time.strftime("%Y-%m-%d %H:%M", time.localtime(self.generated_at))
        text = (f"Prices sent at {when}: {self.items:,} item(s) in {self.markets} market(s),"
                f" to {self.folder}. In the game type /reload to load them.")
        if self.journal_error:
            text += " " + journal_problem_text(self.journal_error)
        return text


def journal_problem_text(error: str) -> str:
    return ("The prices reached the addon, but the recommendation journal was not recorded: "
            + error)


# -- where -------------------------------------------------------------------
def data_folder(broker_data_path: str, wow_addons_path: str) -> Path | None:
    """The PriceBrokerForever_Data folder: the setting, else inside the AddOns
    folder; None when neither is set."""
    if broker_data_path:
        return Path(broker_data_path)
    if wow_addons_path:
        return Path(wow_addons_path) / DATA_ADDON
    return None


def check_folder(folder: Path | None) -> str:
    """"" when the app may write the prices there, else what is wrong."""
    if folder is None:
        return ("Choose the AddOns folder of WoW: Forever (or a folder for the Price Broker"
                " data) first.")
    if folder.name.lower() == ADDON.lower():
        return (f"The data folder must not be the addon's own folder {ADDON}: installing a"
                f" new version would delete the prices. Use {DATA_ADDON}.")
    if folder.name.lower() != DATA_ADDON.lower():
        return (f"WoW only loads the prices from a folder named {DATA_ADDON} inside"
                r" ...\_forever_\Interface\AddOns.")
    if folder.parent.name.lower() != "addons" or folder.parent.parent.name.lower() != "interface":
        return (f"{folder} is not inside an AddOns folder, so WoW would never load it. Use"
                r" ...\_forever_\Interface\AddOns\PriceBrokerForever_Data (or leave the field"
                " empty to use the AddOns folder above).")
    if not folder.parent.is_dir():
        return f"The folder {folder.parent} does not exist."
    return ""


def interface_of(addons_dir: Path) -> str:
    """The `## Interface:` of the installed Price Broker Forever (so both
    addons always match the game version), else the default."""
    try:
        text = (addons_dir / ADDON / f"{ADDON}.toc").read_text(encoding="utf-8-sig",
                                                                 errors="replace")
    except OSError:
        return DEFAULT_INTERFACE
    m = re.search(r"^##\s*Interface:\s*([\d, ]+?)\s*$", text, re.M)
    return m.group(1) if m else DEFAULT_INTERFACE


# -- what --------------------------------------------------------------------
def home_market(conn: sqlite3.Connection, region: str, preferred: str = "") -> str:
    """The app's "My auction house": the setting, else the market of the
    latest in-game scan, else PvE Horde."""
    if preferred and markets.is_market(preferred):
        return preferred
    try:
        row = conn.execute(
            f"SELECT {markets.MARKET_SQL} FROM addon_scans s JOIN houses h"
            " ON h.region = s.region AND h.house_id = s.api_house_id WHERE s.region = ?"
            " ORDER BY s.started_at DESC LIMIT 1", (region,)).fetchone()
    except sqlite3.Error:
        row = None
    return row[0] if row else markets.DEFAULT_MARKET


def realm_types(conn: sqlite3.Connection, region: str) -> dict[str, str]:
    """Realm name -> server type, learnt from the in-game scans matched to a
    house (the addon knows the realm, the API knows the house's server type)."""
    out: dict[str, str] = {}
    try:
        cur = conn.execute(
            "SELECT s.realm, COALESCE(h.server_type, 'pve') FROM addon_scans s JOIN houses h"
            " ON h.region = s.region AND h.house_id = s.api_house_id"
            " WHERE s.region = ? AND s.realm IS NOT NULL AND s.realm != ''"
            " ORDER BY s.started_at", (region,))
        for realm, server_type in cur:
            out[realm] = server_type  # newest scan wins
    except sqlite3.Error:
        return {}
    return out


def wall_settings() -> dict:
    """Settings of the wall rule for materials (section 22)."""
    from . import wallrule as w
    return {"on": bool(w.ENABLED), "levels": int(w.LEVELS), "guard": float(w.GUARD),
            "capP75": bool(w.CAP_P75), "batch": bool(w.BATCH), "duration": bool(w.DURATION),
            "cover": float(w.COVER)}


def gear_settings() -> dict:
    """Settings of the gear prices Price Broker Forever needs (section 21)."""
    from . import gearprice
    return {"on": bool(gearprice.ENABLED), "vendorAdvice": bool(gearprice.VENDOR_ADVICE),
            "minMargin": int(gearprice.MIN_MARGIN), "dump": float(gearprice.DUMP),
            "stepAfter": int(gearprice.STEP_AFTER)}


def _value(short: str, value):
    if value is None:
        return None
    if short == "abOld":
        return 1 if value == "old" else None
    if short in INT_FIELDS:
        return int(round(value))
    if short in ("vel", "gain", "c2", "c8", "c24", "g2", "g8", "g24", "gsx"):
        return round(float(value), 3)
    if short in ("d8", "d24"):
        return round(float(value), 1)
    if short == "waitH":
        return round(float(value), 1)
    return value


def item_names(conn: sqlite3.Connection) -> dict[int, str]:
    """Every item name the app knows: Blizzard's (items), else Wowhead's,
    else the one Price Broker Forever saw in the game (game_items)."""
    names: dict[int, str] = {}
    for table in ("game_items", "wowhead_names", "items"):   # later ones win
        try:
            names.update({i: n for i, n in conn.execute(
                f"SELECT item_id, name FROM {table} WHERE name IS NOT NULL AND name != ''")})
        except sqlite3.Error:
            pass
    return names


def shopping(conn: sqlite3.Connection, region: str, preferred_home: str = "",
             now: float | None = None) -> list[dict]:
    """The buy list (buylist.plan): what you added (my_shopping, source
    "list"), the auction house reagents of the craft list (crafting.py,
    source "craft"; next to a list or flip entry of the same item) and, only
    when Settings allow it, the automatic flips of your own auction house
    that pass every guarantee (source "flip"; off by default, PR B1)."""
    from . import buylist
    return buylist.plan(conn, region, preferred_home, now)[0]


# Settings (tuning.py, Market statistics): a scan time (Blizzard's clock) a
# little after the run that read it (this PC's clock) is taken as clock skew.
CLOCK_TOLERANCE_H = 0.25
_skew_logged: set = set()


def _scan_of(snapshot_at, computed_at) -> int | None:
    """Report 45 F9 (PR A0): the newest auction scan the statistics run read for
    a row (item_kpis.snapshot_at, written by that run). None = unknown: a row
    computed before PR A0, or a value that cannot be the run's (after the run
    computed it by more than CLOCK_TOLERANCE_H: the scan time is Blizzard's
    clock, computed_at this PC's, so up to that much later is clock skew and
    counts as computed_at). Never looked up among the scans of the database:
    a scan downloaded later is not the one the figures were computed from."""
    try:
        at = int(snapshot_at or 0)
    except (TypeError, ValueError):
        return None
    if at <= 0:
        return None
    if computed_at and at > int(computed_at):
        late = at - int(computed_at)
        if late <= float(CLOCK_TOLERANCE_H or 0) * 3600:
            return int(computed_at)
        if int(computed_at) not in _skew_logged:
            _skew_logged.add(int(computed_at))
            log.warning("Scan time %s is %.0f min after the statistics run (%s), beyond the"
                        " clock tolerance: age of that market's data unknown. Is this PC's"
                        " clock right?", at, late / 60, int(computed_at))
        return None
    return at


_FS = [i for i, (short, _) in enumerate(FIELDS) if short in FLIP_EVIDENCE]


def _flip_evidence(entry: list) -> None:
    """The flip-target evidence goes as a whole or not at all: a state with the
    price it was checked at and the time of its scan (decision 12). Without
    them Price Broker says the original target "cannot be checked"."""
    if any(entry[i] is None for i in _FS):
        for i in _FS:
            entry[i] = None


def flip_target_settings() -> dict:
    """Report 45 decision 12: how old the evidence may be in the game (hours)."""
    from . import flipsupport
    return {"maxAgeH": float(flipsupport.TARGET_MAX_AGE_H)}


def auto_flip_settings() -> dict:
    """Review R-02: the age limit of automatic flips (buylist.AUTO_MAX_AGE_H),
    checked again by Price Broker at Ask price and at Confirm, so an automatic
    flip cannot be bought after its market data grew older than the limit while
    the Data.lua stayed loaded."""
    from . import autoflip_lock, buylist
    return {"maxAgeH": float(buylist.AUTO_MAX_AGE_H), "locked": bool(autoflip_lock.LOCKED)}


def collect(conn: sqlite3.Connection, region: str, preferred_home: str = "",
            now: float | None = None, budget: int = 0, prune: bool = True) -> dict:
    """Everything Data.lua holds, as a dict. prune=False: the sell queue's
    posted entries are left out without being deleted (export() prunes them
    before its read transaction)."""
    now = int(now or time.time())   # one data generation (generatedAt, sync.gen)
    cols = ", ".join(c for _, c in FIELDS)
    by_market: dict[str, dict] = {}
    try:
        cur = conn.execute(f"SELECT scope, item_id, suffix, computed_at, snapshot_at, {cols}"
                           " FROM item_kpis WHERE region = ?", (region,))
        rows = cur.fetchall()
    except sqlite3.Error as exc:
        raise ExportError(f"The selling statistics could not be read: {exc}") from exc
    scans: dict[str, set] = {}
    for scope, item_id, suffix, computed_at, snapshot_at, *values in rows:
        if not markets.is_market(scope):
            continue
        entry = [_value(short, v) for (short, _), v in zip(FIELDS, values)]
        if not any(entry[i] for i in range(5)):  # no price at all
            continue
        _flip_evidence(entry)
        while entry and entry[-1] is None:      # the addon reads a missing value as nil
            entry.pop()
        m = by_market.setdefault(scope, {"name": markets.name(scope), "dataAt": 0,
                                         "items": {}, "variants": {}})
        m["dataAt"] = max(m["dataAt"], int(computed_at or 0))
        scans.setdefault(scope, set()).add(_scan_of(snapshot_at, computed_at))
        if suffix:
            m["variants"].setdefault(int(item_id), {})[suffix] = entry
        else:
            m["items"][int(item_id)] = entry
    for scope, m in by_market.items():   # review P1-22: this market's own run
        m.update(_journal_part(lambda c, r, s=scope, at=m["dataAt"]:
                               decisionjournal.market_provenance(c, r, s, at), conn, region, {}))
        # report 45 F9: the scan behind every exported value of the market,
        # recorded by the run that computed them; unknown for any -> none sent
        if None not in scans[scope]:
            m["marketSnapshotAt"] = min(scans[scope])
    return {
        "formatVersion": FORMAT_VERSION,
        "generatedAt": int(now or time.time()),
        # PR A0: this file states each market's scan time whenever it is known;
        # a market without marketSnapshotAt then has an unknown age
        "snapshotTimes": True,
        "region": region,
        "homeMarket": home_market(conn, region, preferred_home),
        "realms": realm_types(conn, region),
        "suffixes": dict(BONUS_SUFFIXES),
        "fields": [short for short, _ in FIELDS],
        "timingHours": selltiming.PLAN_HORIZON,
        "waitMaxH": selltiming.QUEUE_MAX_H,          # longest wait Price Broker shows
        "waitRecheckH": selltiming.QUEUE_RECHECK_H,  # wait when it cannot be counted
        "objective": OBJECTIVE_NAMES.get(int(sm.OBJECTIVE), "chance"),
        "gear": gear_settings(),
        "wall": wall_settings(),
        "flipTarget": flip_target_settings(),
        "autoFlip": auto_flip_settings(),
        "markets": by_market,
        "shopping": shopping(conn, region, preferred_home, now),
        "craftVendor": craft_vendor(conn, region),
        "craftList": craft_list(conn, region),
        "ledger": ledger_settings(),
        # PR 4: the auction house cut by faction (Settings, Selling), for every
        # net, profit and expected gold the addon works out
        "cut": {"faction": float(sm.CUT_FACTION), "neutral": float(sm.CUT_NEUTRAL)},
        "craftFloor": craft_floor(conn, region, home_market(conn, region, preferred_home)),
        "sellQueue": sell_queue(conn, region, prune),
        # Broker Buy header: the budget of the budget picker (Buy, Flips)
        "budget": max(0, int(budget or 0)),
        # PR 6 (decision journal): the app writing this file (each market
        # names its own statistics run), and the records this database has
        # stored (the addon removes only those)
        "prov": _journal_part(decisionjournal.provenance, conn, region, {}),
        "journalAck": _journal_part(lambda c, r: decisionjournal.ack_ranges(c, r, now), conn,
                                    region, {}),
        # 10G.2-B (testcenter.py): the prepared test session and the receipt
        # of the Test Center evidence this database has stored
        "tests": _test_part(lambda c: testcenter.plan_for_game(c), conn),
        "receipt": _test_part(lambda c: testcenter.receipt(c, now), conn),
        # 10G.2-C (verdicts.py): what the app concluded about the newest runs,
        # shown read-only in the game (TestVerdicts.lua)
        "verdicts": _verdicts_part(conn, region, now),
        # 10G.2-D (synchealth.py): what the game's Sync & health section shows;
        # it acknowledges nothing (only the receipt does)
        "sync": _test_part(lambda c: synchealth.for_game(c, now, region), conn),
        # report 45 B2a (autospend.py): the automatic spending limit and the
        # purchases this database holds (the addon drops only those rows)
        "autoSpend": _spend_part(lambda c, r: autospend.for_game(c, r, now), conn, region),
        "buyAck": _spend_part(autospend.ack_ranges, conn, region),
    }


def _spend_part(fn, conn, region):
    """Missing, the addon makes no automatic purchase and keeps its rows."""
    try:
        return fn(conn, region)
    except sqlite3.Error as exc:
        log.warning("Automatic spending data not sent to the addon: %s", exc)
        return {}


def _verdicts_part(conn, region: str, now) -> dict:
    """The verdicts never stop the prices from being sent, whatever fails."""
    try:
        from . import verdicts
        return verdicts.for_game(conn, region, now)
    except Exception as exc:  # display data only
        log.warning("Test verdicts not sent to the addon: %s", exc)
        return {}


def _test_part(fn, conn):
    """The Test Center's parts never stop the prices from being sent."""
    try:
        return fn(conn)
    except (sqlite3.Error, ValueError) as exc:
        log.warning("Test Center data not sent to the addon: %s", exc)
        return {}


# per market (review P1-22): the statistics run that published its figures
MARKET_PROV = ("runId", "computedAt", "publishedAt", "settingsHash")


def _journal_part(fn, conn, region, empty):
    """The journal's parts never stop the prices from being sent."""
    try:
        return fn(conn, region)
    except sqlite3.Error as exc:
        log.warning("Decision journal data not sent to the addon: %s", exc)
        return empty


def sell_queue(conn: sqlite3.Connection, region: str, prune: bool = True) -> list[dict]:
    """The sell queue (sellqueue.py), in order; posted entries are taken off
    first (prune) and never sent."""
    from . import sellqueue
    if prune:
        _prune_queue(conn, region)
    try:
        return sellqueue.export_entries(conn, region)
    except sqlite3.Error as exc:
        log.warning("The sell queue could not be read: %s", exc)
        return []


def _prune_queue(conn: sqlite3.Connection, region: str) -> None:
    from . import sellqueue
    try:
        sellqueue.prune_posted(conn, region)
    except sqlite3.Error as exc:   # read-only or busy: the posted entries are left out
        log.info("The sell queue could not be pruned: %s", exc)


def _note_spend_settings(conn: sqlite3.Connection, region: str) -> None:
    """Fourth review P2-7: a limit or window changed outside the GUI (config
    edited by hand, an export without the window open) is recorded before the
    addon gets it, so a shortened window is held here too."""
    try:
        if conn.in_transaction:
            autospend.note_settings(conn, region)
        else:
            with conn:
                autospend.note_settings(conn, region)
    except sqlite3.Error as exc:   # read-only or busy: recorded at the next export or start
        log.info("Automatic spending settings not recorded now: %s", exc)


def craft_floor(conn: sqlite3.Connection, region: str, market: str) -> dict:
    """The crafting cost floor's rules and today's crafting costs (craftfloor.py)."""
    from . import craftfloor
    return craftfloor.collect(conn, region, market)


def ledger_settings() -> dict:
    """The gold ledger's settings of the addon (Settings, Gold tab)."""
    from . import goldledger
    return {"matchSeconds": int(goldledger.ADDON_MATCH_SECONDS),
            "keepDays": int(goldledger.ADDON_KEEP_DAYS),
            "maxRows": int(goldledger.ADDON_MAX_ROWS)}


def craft_list(conn: sqlite3.Connection, region: str) -> list[dict]:
    """What to craft (the craft list), named by the addon at the profession window."""
    try:
        from . import crafting
        return crafting.craft_entries(conn, region)
    except sqlite3.Error as exc:
        log.warning("The craft list could not be read: %s", exc)
        return []


def craft_vendor(conn: sqlite3.Connection, region: str) -> list[dict]:
    """Reagents of the craft list to buy from a vendor (the addon reminds you
    of them when you talk to a vendor that sells them)."""
    try:
        from . import crafting
        return crafting.shopping_entries(conn, region)[1]
    except sqlite3.Error as exc:
        log.warning("The craft list could not be read: %s", exc)
        return []


# -- Lua -----------------------------------------------------------------------
def _lua_string(text: str) -> str:
    return json.dumps(str(text), ensure_ascii=False)  # a JSON string is a valid Lua string


def _lua_scalar(v) -> str:
    if v is None:
        return "nil"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        # repr() writes nan / inf / -inf, which Lua reads as (nil) names
        if isinstance(v, float) and not math.isfinite(v):
            raise ExportError(f"A price for the addon is not a finite number ({v!r}):"
                              " nothing was written, the game keeps the last good file.")
        return repr(v)
    return _lua_string(v)


def _lua_list(values) -> str:
    return "{" + ",".join(_lua_scalar(v) for v in values) + "}"


def to_lua(data: dict) -> str:
    lines = [
        "-- Written by the Auction Forever desktop app for Price Broker Forever.",
        "-- Do not edit: the app replaces this file after every download.",
        "PriceBrokerForever_AppData = {",
        f"  formatVersion = {data['formatVersion']},",
        f"  generatedAt = {data['generatedAt']},",
        # report 45 C1 (listsync.py): what this file was made from
        *([f"  exportRev = {{ lists = {int(r['lists'])}, settings = {int(r['settings'])},"
           f" stats = {int(r['stats'])} }},"] if (r := data.get("exportRev")) else []),
        *(["  snapshotTimes = true,"] if data.get("snapshotTimes") else []),
        f"  region = {_lua_string(data['region'])},",
        f"  homeMarket = {_lua_string(data['homeMarket'])},",
        "  realms = {",
    ]
    for realm, server_type in sorted(data["realms"].items()):
        lines.append(f"    [{_lua_string(realm)}] = {_lua_string(server_type)},")
    lines.append("  },")
    lines.append("  suffixes = {")
    for bonus, name in sorted(data["suffixes"].items()):
        lines.append(f"    [{int(bonus)}] = {_lua_string(name)},")
    lines.append("  },")
    lines.append("  fields = " + _lua_list(data["fields"]) + ",")
    lines.append(f"  timingHours = {int(data.get('timingHours') or 8)},")
    lines.append(f"  waitMaxH = {int(data.get('waitMaxH') or 72)},")
    lines.append(f"  waitRecheckH = {int(data.get('waitRecheckH') or 6)},")
    lines.append(f"  objective = {_lua_string(data.get('objective') or 'chance')},")
    w = data.get("wall") or wall_settings()
    b = {True: "true", False: "false"}
    lines.append(f"  wall = {{ on = {b[w['on']]}, levels = {int(w['levels'])},"
                 f" guard = {float(w['guard']):g}, capP75 = {b[w['capP75']]},"
                 f" batch = {b[w['batch']]}, duration = {b[w['duration']]},"
                 f" cover = {float(w['cover']):g} }},")
    g = data.get("gear") or gear_settings()
    lines.append(f"  gear = {{ on = {'true' if g['on'] else 'false'},"
                 f" vendorAdvice = {'true' if g['vendorAdvice'] else 'false'},"
                 f" minMargin = {int(g['minMargin'])}, dump = {float(g['dump']):g},"
                 f" stepAfter = {int(g['stepAfter'])} }},")
    ft = data.get("flipTarget")
    if ft:
        lines.append(f"  flipTarget = {{ maxAgeH = {float(ft['maxAgeH']):g} }},")
    af = data.get("autoFlip")
    if af:
        lines.append(f"  autoFlip = {{ maxAgeH = {float(af['maxAgeH']):g},"
                     + (" locked = true," if af.get("locked") else "") + " },")
    lines.append("  markets = {")
    for key in sorted(data["markets"], key=markets.order):
        m = data["markets"][key]
        lines.append(f"    [{_lua_string(key)}] = {{ name = {_lua_string(m['name'])},"
                     f" dataAt = {m['dataAt']},"
                     + (f" marketSnapshotAt = {int(m['marketSnapshotAt'])},"
                        if m.get("marketSnapshotAt") else "")
                     + "".join(f" {k} = {_lua_scalar(m[k])}," for k in MARKET_PROV if k in m)
                     + " items = {")
        for item_id, entry in sorted(m["items"].items()):
            lines.append(f"      [{item_id}] = {_lua_list(entry)},")
        lines.append("    }, variants = {")
        for item_id, by_suffix in sorted(m["variants"].items()):
            inner = ", ".join(f"[{_lua_string(s)}] = {_lua_list(e)}"
                              for s, e in sorted(by_suffix.items()))
            lines.append(f"      [{item_id}] = {{ {inner} }},")
        lines.append("    } },")
    lines.append("  },")
    lines.append("  shopping = {")
    from . import autoflip_lock
    for r in data.get("shopping", []):
        if autoflip_lock.LOCKED and r.get("source") == "flip":
            continue   # report 45 §18: never an automatic flip while locked (second guard)
        lines.append(
            f"    {{ market = {_lua_string(r['market'])}, itemID = {int(r['itemID'])},"
            f" suffix = {_lua_string(r.get('suffix') or '')},"
            f" maxPrice = {int(r['maxPrice'])}, units = {_lua_scalar(r.get('units'))},"
            f" resell = {_lua_scalar(r.get('resell'))}, name = {_lua_string(r.get('name') or '')},"
            f" source = {_lua_string(r.get('source') or 'list')}"
            + (f", since = {int(r['since'])}" if r.get("since") else "")
            + (f", chars = {_lua_list(r['chars'])}" if r.get("chars") else "")
            + (f", added = {int(r['added'])}" if r.get("added") else "")
            + (f", intentId = {_lua_string(r['intentId'])}" if r.get("intentId") else "") + " },")
    lines.append("  },")
    lines.append("  craftVendor = {")
    for r in data.get("craftVendor", []):
        lines.append(
            f"    {{ market = {_lua_string(r['market'])}, itemID = {int(r['itemID'])},"
            f" units = {int(r['units'])}, price = {_lua_scalar(r.get('price'))},"
            f" name = {_lua_string(r.get('name') or '')} }},")
    lines.append("  },")
    lines.append("  sellQueue = {")
    for r in data.get("sellQueue", []):
        lines.append(
            f"    {{ market = {_lua_string(r['market'])}, itemID = {int(r['itemID'])},"
            f" suffix = {_lua_string(r.get('suffix') or '')},"
            f" units = {_lua_scalar(r.get('units'))}, price = {_lua_scalar(r.get('price'))},"
            f" added = {int(r.get('added') or 0)}, name = {_lua_string(r.get('name') or '')} }},")
    lines.append("  },")
    if data.get("budget"):
        lines.append(f"  budget = {int(data['budget'])},")
    lines.append("  craftList = {")
    for r in data.get("craftList", []):
        lines.append(
            f"    {{ market = {_lua_string(r['market'])}, recipeID = {int(r['recipeID'])},"
            f" crafts = {int(r['crafts'])}, itemID = {_lua_scalar(r.get('itemID'))},"
            f" name = {_lua_string(r.get('name') or '')},"
            f" profession = {_lua_string(r.get('profession') or '')} }},")
    lines.append("  },")
    if data.get("craftFloor"):
        from . import craftfloor
        lines.extend(craftfloor.to_lua(data["craftFloor"]))
    cut = data.get("cut")
    if cut:
        lines.append(f"  cut = {{ faction = {_lua_scalar(float(cut['faction']))},"
                     f" neutral = {_lua_scalar(float(cut['neutral']))} }},")
    prov = data.get("prov") or {}
    if prov:
        lines.append("  prov = { " + ", ".join(
            f"{k} = {_lua_scalar(v)}" for k, v in sorted(prov.items())) + " },")
    acks = data.get("journalAck") or {}
    if acks:
        lines.append("  journalAck = {")
        for install, sessions in sorted(acks.items()):
            inner = ", ".join(f"[{_lua_string(s)}] = {_lua_string(r)}"
                              for s, r in sorted(sessions.items()))
            lines.append(f"    [{_lua_string(install)}] = {{ {inner} }},")
        lines.append("  },")
    lines.extend(testcenter.plan_lua(data.get("tests") or {}))
    lines.extend(testcenter.receipt_lua(data.get("receipt") or {}))
    from . import verdicts as _verdicts
    lines.extend(_verdicts.verdicts_lua(data.get("verdicts") or {}))
    lines.extend(synchealth.sync_lua(data.get("sync") or {}))
    lines.extend(autospend.to_lua(data.get("autoSpend") or {}, data.get("buyAck") or {}))
    ledger = data.get("ledger") or {}
    if ledger:
        lines.append("  ledger = { " + ", ".join(f"{k} = {int(v)}" for k, v in sorted(
            ledger.items())) + " },")
    lines.append("}")
    return "\n".join(lines) + "\n"


def toc_text(interface: str, generated_at: int) -> str:
    return (f"## Interface: {interface}\n"
            "## Title: Price Broker Forever (app data)\n"
            "## Notes: Prices written by the Auction Forever desktop app for Price Broker"
            " Forever. The app replaces this folder; do not edit it.\n"
            "## Author: Auction Forever\n"
            f"## Version: {time.strftime('%Y.%m.%d.%H%M', time.gmtime(generated_at))}\n"
            "\nData.lua\n")


def _write_atomic(path: Path, text: str) -> None:
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _write_temp(path: Path, text: str) -> str:
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return tmp


def write(folder: Path, data: dict, guard=None) -> int:
    """Writes the .toc and Data.lua into `folder` (created if needed). Only
    these two files are written; nothing else in the folder is touched.
    Both are written aside first; guard() (listsync.commit_guard) is held
    while they replace the old ones (Data.lua last), so the check that no
    newer file was written and the replacement are one step between
    processes. Returns the number of different values in Data.lua (luacheck)."""
    from . import preview
    if preview.active():
        raise ExportError(f"{preview.DISABLED}: Data.lua is not written.")
    problem = check_folder(folder)
    if problem:
        raise ExportError(problem)
    text = to_lua(data)
    # Phase 0 PR 3: the game loads nothing from a file Lua refuses (it does
    # not parse, or it holds more than 262,143 different values): keep the
    # file already there instead.
    checked = luacheck.check(text)
    if not checked.ok:
        raise ExportError("The new prices were not written (the game could not load them),"
                          " so the game keeps the last good file: " + checked.problem)
    folder.mkdir(exist_ok=True)
    toc = folder / f"{DATA_ADDON}.toc"
    temps = [_write_temp(folder / "Data.lua", text)]
    try:
        temps.append(_write_temp(toc, toc_text(interface_of(folder.parent),
                                               data["generatedAt"])))
        with (guard() if guard is not None else contextlib.nullcontext()):
            os.replace(temps[1], toc)
            os.replace(temps[0], folder / "Data.lua")
    finally:
        for tmp in temps:
            Path(tmp).unlink(missing_ok=True)
    return checked.constants


def export(conn: sqlite3.Connection, region: str, folder: Path | None,
           preferred_home: str = "", now: float | None = None, budget: int = 0,
           settings_rev: int | None = None,
           journal_wait: float = JOURNAL_WAIT_SECONDS) -> ExportResult:
    """Writes Data.lua: the one export function of the app (statistics job,
    Send buttons, every change of a list or setting: listsync.py).

    settings_rev: the revision of the settings this process works with (None:
    the newest recorded). The stamp is read first, then the data, in one read
    transaction; the file is replaced only if no Data.lua made from newer
    inputs was written meanwhile (listsync.StaleExport otherwise: the newer
    file is kept, nothing is recorded as failed).

    journal_wait: the longest wait, in seconds, for the journal's own write on
    a busy database (JOURNAL_WAIT_AT_QUIT_SECONDS for the export at quit)."""
    from . import preview
    if preview.active():   # N-05: Data.lua is never written in preview
        raise ExportError(f"{preview.DISABLED}: Data.lua is not written.")
    problem = check_folder(folder)
    if problem:
        raise ExportError(problem)
    _prune_queue(conn, region)   # a write: before the read transaction
    _note_spend_settings(conn, region)
    began = not conn.in_transaction
    advice: list | None = None
    advice_error = ""
    if began:
        conn.execute("BEGIN")
    try:
        stamp = listsync.read_stamp(conn, settings_rev)
        data = collect(conn, region, preferred_home, now, budget, prune=False)
        if JOURNAL:   # the journal's rows from the same snapshot as the file
            try:
                advice = journal_rows(conn, region, now)
            except (sqlite3.Error, OSError) as exc:   # never stops the prices
                advice_error = str(exc) or type(exc).__name__
            except Exception as exc:   # a bug: logged with its traceback, still not fatal
                log.exception("Price Broker Forever: the recommendation journal could not"
                              " be read")
                advice_error = str(exc) or type(exc).__name__
    finally:
        if began and conn.in_transaction:
            conn.commit()
    if stamp is not None:
        data["exportRev"] = {"lists": stamp.lists, "settings": stamp.settings,
                             "stats": stamp.stats}
    if not data["markets"]:
        # Never replace good prices with an empty file.
        raise ExportError("There are no selling statistics yet (they are computed after a"
                          " download, or while the status bar says \"Preparing the database\")."
                          " The prices are sent by themselves once they are ready; the"
                          " previous prices, if any, are kept.")
    try:
        constants = write(folder, data, lambda: listsync.commit_guard(conn, stamp))
    except listsync.StaleExport as exc:
        log.info("Price Broker Forever: Data.lua not replaced: %s", exc)
        raise
    except (ExportError, OSError, sqlite3.Error) as exc:
        synchealth.record_publication(conn, data, str(exc) or type(exc).__name__)
        raise
    synchealth.record_publication(conn, data)   # 10G.2-D: state 6 is observed here
    items = sum(len(m["items"]) + sum(len(v) for v in m["variants"].values())
                for m in data["markets"].values())
    log.info("Price Broker Forever: %d items in %d markets written to %s (%d of %d Lua values)",
             items, len(data["markets"]), folder, constants, luacheck.MAX_CONSTANTS)
    result = ExportResult(folder, len(data["markets"]), items, data["generatedAt"], constants,
                          stamp)
    if JOURNAL:   # only now: the file was written (never for a file left out)
        _record_advice(conn, region, advice, advice_error, now, result, journal_wait)
    return result


def _record_advice(conn: sqlite3.Connection, region: str, advice: list | None, error: str,
                   now: float | None, result: ExportResult,
                   wait: float = JOURNAL_WAIT_SECONDS) -> None:
    """Writes the journal's rows of an export that succeeded, into `result`
    (journal_rows / journal_error). Never raises: Data.lua is written."""
    if advice is not None:
        try:
            result.journal_rows = record_journal(conn, region, advice, now, wait)
        except (sqlite3.Error, OSError) as exc:
            error = str(exc) or type(exc).__name__
        except Exception as exc:   # a bug: logged with its traceback, still not fatal
            log.exception("Price Broker Forever: the recommendation journal could not be"
                          " written")
            error = str(exc) or type(exc).__name__
    if error:
        result.journal_error = error
        log.warning("Price Broker Forever: Data.lua was written; the recommendation journal"
                    " could not be recorded (waited at most %g s): %s. The next export of the"
                    " same data time records it.", wait, error)
    else:
        log.info("Price Broker Forever: recommendation journal: %d new row(s) of %d",
                 result.journal_rows or 0, len(advice or ()))


def journal(conn: sqlite3.Connection, region: str, now: float | None = None) -> int:
    """T3: writes what the app advises now for the items you hold, list,
    posted in the last 30 days or may flip (rec_journal, addon.db), and drops
    rows older than JOURNAL_DAYS. Returns the rows added (a row already
    recorded for the same data time is kept, never repeated)."""
    return record_journal(conn, region, journal_rows(conn, region, now), now)


def journal_rows(conn: sqlite3.Connection, region: str, now: float | None = None) -> list:
    """The rows journal() writes, read only (export reads them in its read
    transaction, so they come from the same data as Data.lua)."""
    now = int(now or time.time())
    since = now - 30 * 86400
    rows = conn.execute(
        "SELECT k.scope, k.computed_at, k.item_id, k.suffix, k.rec_price, k.rec_prob_8h,"
        " k.price_8h_80, k.sell_floor, k.min_price_now, k.p50, k.sell_when, k.flip_ok"
        " FROM item_kpis k WHERE k.region = ?1 AND (k.flip_ok = 1 OR k.my_listed_units > 0"
        # IN (list) is built once; EXISTS per row asked again for every row (2 s)
        " OR (k.item_id, k.suffix) IN (SELECT i.item_id, i.suffix FROM my_inventory i"
        "  WHERE i.region = ?1)"
        " OR (k.item_id, k.suffix) IN (SELECT p.item_id, p.suffix FROM my_posts p"
        "  WHERE p.region = ?1 AND p.posted_at >= ?2))",
        (region, since)).fetchall()
    return [(region, r[0], int(r[1] or now), *r[2:]) for r in rows if markets.is_market(r[0])]


def record_journal(conn: sqlite3.Connection, region: str, rows: list,
                   now: float | None = None, wait: float = JOURNAL_WAIT_SECONDS) -> int:
    """Writes journal_rows' `rows` in their own short write transaction
    (addon.db's lock only, once split). On a read-only connection (the
    window's exports) a short-lived write connection to the same database is
    used, waiting at most `wait` seconds. Returns the rows added."""
    now = int(now or time.time())
    try:
        return _write_journal(conn, region, rows, now)
    except sqlite3.OperationalError as exc:
        if "readonly" not in str(exc).replace("-", "").lower():
            raise
    path = next((r[2] for r in conn.execute("PRAGMA database_list") if r[1] == "main"), None)
    if not path:
        raise sqlite3.OperationalError("the database file is unknown")
    from . import dbfiles
    w = dbfiles.connect(path, timeout=wait)
    try:
        return _write_journal(w, region, rows, now)
    finally:
        w.close()


def _write_journal(conn: sqlite3.Connection, region: str, rows: list, now: int) -> int:
    from .dbtx import addon_tx
    with addon_tx(conn):
        before = conn.total_changes
        conn.executemany(
            "INSERT OR IGNORE INTO rec_journal (region, market, at, item_id, suffix,"
            " rec_price, rec_prob_8h, price_8h, sell_floor, min_now, p50, sell_when, flip_ok)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
        added = conn.total_changes - before
        if JOURNAL_DAYS:
            conn.execute("DELETE FROM rec_journal WHERE region = ? AND at < ?",
                         (region, now - int(JOURNAL_DAYS * 86400)))
    return added


def flip_budget(base: Path | None) -> int:
    """The gold budget of the budget picker (Buy, Flips) (prefs.json), in copper; 0 = none."""
    if base is None:
        return 0
    from .settings import _read_json, prefs_path
    try:
        return max(0, int(_read_json(prefs_path(base)).get("flip_budget") or 0))
    except (TypeError, ValueError):
        return 0


def preferred_home(base: Path | None) -> str:
    """The "My auction house" chosen in the window (prefs.json), or ""."""
    from .settings import home_market
    return home_market(base)


def status_path(data_dir: Path) -> Path:
    return Path(data_dir) / "price-broker-export.json"


def save_status(data_dir: Path, result: ExportResult | None, error: str = "") -> None:
    """Remembers the last export for the Settings page."""
    info = {"at": int(time.time()), "error": error}
    if result is not None:
        info.update(folder=str(result.folder), markets=result.markets, items=result.items,
                    generated_at=result.generated_at, constants=result.constants,
                    journal_rows=result.journal_rows, journal_error=result.journal_error)
    else:  # a failed try keeps the last prices that did reach the addon
        old = load_status(data_dir)
        info.update({k: old[k] for k in ("folder", "markets", "items", "generated_at", "constants")
                     if k in old})
    try:
        _write_atomic(status_path(data_dir), json.dumps(info))
    except OSError:
        pass


def load_status(data_dir: Path) -> dict:
    try:
        return json.loads(status_path(data_dir).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def last_push(info: dict) -> int:
    """Unix time the addon last got prices (0 = never), even if a later try failed."""
    return int(info.get("generated_at") or 0)


def ago_text(seconds: float) -> str:
    """How long ago, in plain words: 'just now', '5 min ago', '2 h 05 min ago', '3 days ago'."""
    seconds = max(0, int(seconds))
    if seconds < 60:
        return "just now"
    if seconds < 3600:
        return f"{seconds // 60} min ago"
    if seconds < 86400:
        return f"{seconds // 3600} h {seconds % 3600 // 60:02d} min ago"
    days = seconds // 86400
    return f"{days} day{'s' if days > 1 else ''} ago"


def push_line(info: dict, now: float | None = None) -> str:
    """The Today page line: when prices last went to the addon and how long ago."""
    now = time.time() if now is None else now
    at = last_push(info)
    if not at:
        text = "Prices sent to the addon: never yet."
    else:
        when = time.strftime("%Y-%m-%d %H:%M", time.localtime(at))
        text = (f"Prices sent to the addon: {when} ({ago_text(now - at)}),"
                f" {info.get('items', 0):,} item(s).")
    if info.get("error"):
        text += " Last try failed: " + info["error"]
    return text


def status_text(info: dict) -> str:
    if not info:
        return "No prices sent to the addon yet."
    if info.get("error"):
        return "Last try failed: " + info["error"]
    result = ExportResult(Path(info.get("folder", "?")), info.get("markets", 0),
                          info.get("items", 0), info.get("generated_at", info.get("at", 0)),
                          journal_error=str(info.get("journal_error") or ""))
    return result.text()


def export_after_download(conn: sqlite3.Connection, cfg, base: Path | None,
                          data_dir: Path, settings_rev: int | None = None) -> ExportResult | None:
    """Called after the statistics of a download are computed. Never raises:
    a problem is logged and remembered for the Settings page. settings_rev:
    the revision of the settings the run started with (a change made in the
    window meanwhile makes this export older: it is left out, and the window
    sends the new statistics with the new settings)."""
    if not getattr(cfg, "broker_enabled", True):
        return None
    folder = data_folder(cfg.broker_data_path, cfg.wow_addons_path)
    if folder is None:
        return None  # not set up: nothing to do, not an error
    try:
        result = export(conn, cfg.region, folder, preferred_home(base), budget=flip_budget(base),
                        settings_rev=settings_rev)
    except listsync.StaleExport as exc:   # not a failure: a newer file is there
        log.info("Price Broker Forever: %s", exc)
        return None
    except (ExportError, OSError, sqlite3.Error) as exc:
        log.warning("Price Broker Forever: prices not written: %s", exc)
        save_status(data_dir, None, str(exc))
        return None
    save_status(data_dir, result)
    return result
