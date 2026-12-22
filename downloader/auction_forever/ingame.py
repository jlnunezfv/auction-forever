"""In-game scans: reads the file of the Auction Forever Scanner addon and
matches its auctions with the API downloads.

The addon saves what it saw in the game's auction house to
_forever_/WTF/Account/<ACCOUNT>/SavedVariables/AuctionForeverScanner.lua when
you log out or type /reload. The window checks that file every 5 minutes
(check()). When it changed, it is copied to data/addon-files (so a later game
session cannot overwrite what was read) and its new scans are stored in the
database (tables addon_scans and addon_auctions). The file itself stays in
SavedVariables: it is the addon's own data (its scan list, settings and the
mailbox results it already recorded, whose keys must stay stable).

Matching. The addon has no auction ID, so each in-game auction is compared
with the API auctions of the same faction that were listed at the time of the
scan, by item + modifier, stack size and buyout per unit:
- matched: exactly one API auction fits (or exactly one with the same time
  left). The API auction ID and the seller are kept (table addon_sellers), so
  the seller shows up in the window for that auction.
- ambiguous: several identical API auctions fit (the same stack posted more
  than once), so it is not known which one it is.
- not_found: no API auction fits (posted after the last API download, or
  already gone).
- no_api: there is no API download of that faction close enough in time yet.
  Tried again at every check.
"""

from __future__ import annotations

import hashlib
import logging
import sqlite3
import time
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from . import dbfiles
from .dbtx import addon_tx
from .scan_reader import (READABLE_FORMAT_VERSIONS, VARIABLE_NAME, MailResult, Scan,
                          _mail_from_table, _scan_from_table, is_partial,
                          parse_saved_variables, salvage_saved_variables)
from .suffixes import BONUS_SUFFIXES

log = logging.getLogger(__name__)

FILE_NAME = "AuctionForeverScanner.lua"
MAX_API_GAP = 3 * 3600      # an API download at most 3 hours from the scan
REMATCH_SECONDS = 12 * 3600  # scans this recent are matched again at every check
HOUSE_FACTION = {"alliance": "alliance", "horde": "horde", "blackwater": "neutral",
                 "neutral": "neutral"}
TIME_LEFT_RANK = {"SHORT": 0, "MEDIUM": 1, "LONG": 2, "VERY_LONG": 3}
TIME_LEFT_TEXT = {0: "Short", 1: "Medium", 2: "Long", 3: "Very long"}
MATCH_TEXT = {"matched": "Matched", "ambiguous": "Ambiguous", "not_found": "Not in the API",
              "no_api": "Waiting for API"}


@dataclass
class CheckResult:
    files: list[Path] = field(default_factory=list)   # addon files found
    copied: list[Path] = field(default_factory=list)  # files that changed and were copied
    same: list[Path] = field(default_factory=list)    # files identical to the last one read
    deleted: list[Path] = field(default_factory=list)  # removed from SavedVariables after
    new_scans: int = 0
    new_mails: int = 0      # mailbox results (sold / expired / cancelled) stored
    rematched: int = 0
    new_won_mails: int = 0  # 10G.4-B: won mails stored as purchase evidence
    won_recovery: dict = field(default_factory=dict)   # wonmails.recover, once per database
    problem: str = ""
    warnings: list[str] = field(default_factory=list)   # PR 5: data lost before import

    def text(self) -> str:
        if self.problem:
            return "In-game scans: " + self.problem
        if not self.files:
            return ("In-game scans: no new addon file (the game saves it when you log out or"
                    " type /reload).")
        if not self.copied:
            return "In-game scans: the addon file is the same as the last one read."
        text = f"In-game scans: new addon file copied, {self.new_scans} new scan(s) imported"
        if self.new_mails:
            text += f", {self.new_mails} new mailbox result(s)"
        if self.new_won_mails:
            text += f", {self.new_won_mails} new won auction mail(s) kept as purchase evidence"
        if self.deleted:
            text += " and the file removed from SavedVariables"
        if self.warnings:
            text += ". Warning: " + "; ".join(self.warnings)
        return text + "."


# -- files -----------------------------------------------------------------------
def saved_variables_files(addons_path: str, saved_path: str = "",
                          file_name: str = FILE_NAME) -> list[Path]:
    """Every AuctionForeverScanner.lua to read: the one in `saved_path` (the
    SavedVariables folder chosen in Settings, or the file itself) when set,
    else one per game account of the WoW: Forever installation whose AddOns
    folder is `addons_path`."""
    if saved_path:
        p = Path(saved_path)
        if p.is_file():
            if p.name.lower() == file_name.lower():
                return [p]
            p = p.parent  # the file of the other addon: look next to it
        if (p / file_name).is_file():
            return [p / file_name]
        # the WTF or Account folder: every account below it
        found = sorted(x for x in p.glob(f"**/SavedVariables/{file_name}") if x.is_file())
        return found
    if not addons_path:
        return []
    forever = Path(addons_path).parent.parent  # .../_forever_/Interface/AddOns
    accounts = forever / "WTF" / "Account"
    if not accounts.is_dir():
        return []
    return sorted(p for p in accounts.glob(f"*/SavedVariables/{file_name}") if p.is_file())


def copy_name(source: Path) -> str:
    """Name of the copy in data/addon-files: <ACCOUNT>-AuctionForeverScanner.lua."""
    account = source.parent.parent.name if source.parent.name.lower() == "savedvariables" \
        else source.parent.name
    return f"{account or 'file'}-{FILE_NAME}"


# -- matching helpers ----------------------------------------------------------------
def suffix_of_item_string(item_string: str) -> str:
    """The modifier ("of the Bear") of an itemString, or "".

    item:itemID:enchant:gem1:gem2:gem3:gem4:suffixID:uniqueID:level:spec:
    upgrade:difficulty:numBonusIDs:bonusID1..."""
    parts = (item_string or "").split(":")
    if parts and parts[0] != "item":
        parts = parts[parts.index("item"):] if "item" in parts else []
    ids = []
    if len(parts) > 7 and parts[7].lstrip("-").isdigit():
        ids.append(abs(int(parts[7])))
    if len(parts) > 13 and parts[13].isdigit():
        count = int(parts[13])
        ids += [int(p) for p in parts[14:14 + count] if p.isdigit()]
    for bonus in ids:
        if bonus in BONUS_SUFFIXES:
            return BONUS_SUFFIXES[bonus]
    return ""


def unit_of(buyout: int, quantity: int) -> int | None:
    if not buyout or not quantity:
        return None
    return buyout // quantity


def _pick(addon_rows: list, api_rows: list) -> dict[int, tuple[str, int | None, int]]:
    """Matches one group of identical auctions (same item, modifier, size and
    price). Returns row_no -> (match, auction_id, candidates)."""
    out = {}
    if not api_rows:
        return {r["row_no"]: ("not_found", None, 0) for r in addon_rows}
    if len(addon_rows) == 1 and len(api_rows) == 1:
        return {addon_rows[0]["row_no"]: ("matched", api_rows[0][0], 1)}
    # Several: split by time left and take the pairs that are alone in their bucket.
    by_rank_addon, by_rank_api = defaultdict(list), defaultdict(list)
    for r in addon_rows:
        by_rank_addon[r["time_left"]].append(r)
    for row in api_rows:
        by_rank_api[TIME_LEFT_RANK.get(row[1] or "")].append(row)
    for rank, rows in by_rank_addon.items():
        api = by_rank_api.get(rank, [])
        if rank is not None and len(rows) == 1 and len(api) == 1:
            out[rows[0]["row_no"]] = ("matched", api[0][0], 1)
    # Identical stacks of one seller: as many in the game as in the API, so
    # every one of those API auctions is that seller's. Which is which does
    # not matter (they are the same), so they are paired in order.
    sellers = {r.get("seller") or "" for r in addon_rows}
    if len(addon_rows) == len(api_rows) and len(sellers) == 1 and "" not in sellers:
        rows = sorted(addon_rows, key=lambda r: (r["time_left"] is None, r["time_left"] or 0))
        api = sorted(api_rows, key=lambda a: TIME_LEFT_RANK.get(a[1] or "", 9))
        return {r["row_no"]: ("matched", a[0], len(api_rows)) for r, a in zip(rows, api)}
    for r in addon_rows:
        out.setdefault(r["row_no"], ("ambiguous", None, len(api_rows)))
    return out


def _api_window(conn, region: str, house_id: int, ts: int):
    """(previous scan time, next scan time, nearest) of the house around `ts`,
    or None when the nearest is more than MAX_API_GAP away."""
    prev = conn.execute("SELECT MAX(taken_at) FROM snapshots WHERE region=? AND house_id=?"
                        " AND taken_at <= ?", (region, house_id, ts)).fetchone()[0]
    nxt = conn.execute("SELECT MIN(taken_at) FROM snapshots WHERE region=? AND house_id=?"
                       " AND taken_at >= ?", (region, house_id, ts)).fetchone()[0]
    if prev is not None and ts - prev > MAX_API_GAP:
        prev = None
    if nxt is not None and nxt - ts > MAX_API_GAP:
        nxt = None
    if prev is None and nxt is None:
        return None
    nearest = min((t for t in (prev, nxt) if t is not None), key=lambda t: abs(t - ts))
    final = prev is not None and nxt is not None  # a later API download cannot change it
    return (prev if prev is not None else nxt), (nxt if nxt is not None else prev), nearest, \
        final


def _api_auctions(conn, region: str, house_id: int, low: int, high: int):
    """API auctions that may have been listed between two API scans:
    seen by the scan at or after `low` and first seen at or before `high`."""
    # Read on the index of the end times: still listed, or ended after `low`
    # (an auction seen at `low` or later ends after it).
    cols = ("SELECT auction_id, item_id, COALESCE(suffix, ''), start_quantity, quantity,"
            " unit_price, time_left, first_seen, last_seen FROM auctions INDEXED BY"
            " ix_auctions_ended WHERE region=? AND house_id=? AND first_seen <= ?"
            " AND first_seen > ? AND last_seen >= ? AND ended_at ")
    args = (region, house_id, high, low - 72 * 3600, low)
    return conn.execute(cols + "IS NULL UNION ALL " + cols + "> ?",
                        args + args + (low,)).fetchall()


def match_scan(conn, scan_id: str, region: str) -> tuple[int, int, int]:
    """Matches the stored auctions of one in-game scan with the API.
    Returns (matched, ambiguous, unmatched)."""
    row = conn.execute("SELECT house_label, started_at FROM addon_scans WHERE scan_id=?",
                       (scan_id,)).fetchone()
    if row is None:
        return 0, 0, 0
    label, ts = row
    rows = [dict(zip(("row_no", "item_id", "suffix", "quantity", "unit_price", "time_left",
                      "seller", "match", "auction_id", "candidates"), r))
            for r in conn.execute("SELECT row_no, item_id, suffix, quantity, unit_price,"
                                  " time_left, seller, match, auction_id, candidates"
                                  " FROM addon_auctions WHERE scan_id=?", (scan_id,))]
    if not rows:
        return 0, 0, 0
    faction = HOUSE_FACTION.get((label or "").lower())
    houses = [h for (h,) in conn.execute(
        "SELECT house_id FROM houses WHERE region=? AND faction=?", (region, faction))]
    best = None  # (matched, -ambiguous, house_id, taken_at, results)
    for house_id in houses:
        window = _api_window(conn, region, house_id, ts)
        if window is None:
            continue
        low, high, nearest, final = window
        groups = defaultdict(list)
        for auction_id, item_id, suffix, start_qty, qty, unit, left, first, last in \
                _api_auctions(conn, region, house_id, low, high):
            # the stack size when the API saw it closest to the scan
            size = start_qty if first >= ts else qty
            groups[(item_id, suffix, size, unit)].append((auction_id, left))
            if size != start_qty:
                groups[(item_id, suffix, start_qty, unit)].append((auction_id, left))
        addon_groups = defaultdict(list)
        for r in rows:
            addon_groups[(r["item_id"], r["suffix"], r["quantity"], r["unit_price"])].append(r)
        results = {}
        used = set()
        for key, members in addon_groups.items():
            api_rows = [a for a in groups.get(key, []) if a[0] not in used]
            picked = _pick(members, api_rows)
            for _, auction_id, _ in picked.values():
                if auction_id is not None:
                    used.add(auction_id)
            results.update(picked)
        matched = sum(1 for m, _, _ in results.values() if m == "matched")
        ambiguous = sum(1 for m, _, _ in results.values() if m == "ambiguous")
        candidate = (matched, ambiguous, house_id, nearest, results, final)
        if best is None or candidate[:2] > best[:2]:
            best = candidate
    checked = conn.execute("SELECT MAX(taken_at) FROM snapshots WHERE region=?",
                           (region,)).fetchone()[0] or 0
    with addon_tx(conn):  # addon.db's write lock only: downloads go on meanwhile
        if best is None:
            conn.execute("UPDATE addon_auctions SET match='no_api', auction_id=NULL,"
                         " candidates=0 WHERE scan_id=?", (scan_id,))
            note = ("No API download of this faction within 3 hours of the scan yet."
                    if houses else f"No API house of this faction ({label}) in the database.")
            conn.execute("UPDATE addon_scans SET api_house_id=NULL, api_taken_at=NULL,"
                         " matched=0, ambiguous=0, unmatched=?, note=?, api_final=0,"
                         " api_checked_at=? WHERE scan_id=?", (len(rows), note, checked, scan_id))
            return 0, 0, len(rows)
        matched, ambiguous, house_id, taken_at, results, final = best
        # Only the rows whose match changed: a scan is matched again after
        # every API download near it, and nearly all of its rows stay as
        # they were (writing them all again took most of the matching time).
        stored = {r["row_no"]: (r["match"], r["auction_id"], r["candidates"]) for r in rows}
        conn.executemany("UPDATE addon_auctions SET match=?, auction_id=?, candidates=?"
                         " WHERE scan_id=? AND row_no=?",
                         [(m, aid, c, scan_id, no) for no, (m, aid, c) in results.items()
                          if stored.get(no) != (m, aid, c)])
        sellers = conn.execute(
            "SELECT auction_id, seller FROM addon_auctions WHERE scan_id=? AND match='matched'"
            " AND seller IS NOT NULL AND seller != ''", (scan_id,)).fetchall()
        conn.executemany("INSERT INTO addon_sellers VALUES (?, ?, ?, ?, ?)"
                         " ON CONFLICT (region, house_id, auction_id) DO UPDATE SET"
                         " seller=excluded.seller, seen_at=excluded.seen_at"
                         " WHERE excluded.seen_at >= addon_sellers.seen_at",
                         [(region, house_id, aid, seller, ts) for aid, seller in sellers])
        unmatched = len(rows) - matched - ambiguous
        conn.execute("UPDATE addon_scans SET api_house_id=?, api_taken_at=?, matched=?,"
                     " ambiguous=?, unmatched=?, note=NULL, api_final=?, api_checked_at=?"
                     " WHERE scan_id=?", (house_id, taken_at, matched, ambiguous, unmatched,
                                         int(final), checked, scan_id))
    return matched, ambiguous, unmatched


# -- import ------------------------------------------------------------------------
# review P0-14: a scan is used as full coverage of the auction house only when
# every row of it was imported (import_state 'complete'). 'partial': some rows
# could not be read (a bad row, a cut file); a later copy of the file fills
# the missing ones. 'summary': the file held no rows of it (the scanner keeps
# only its last full scans).
IMPORT_COMPLETE = "import_state = 'complete'"


def import_scans(conn, scans: list[Scan], region: str, source: str) -> list[str]:
    """Stores the scans not stored yet, and the missing rows of scans stored
    without all of them (a partial or summary-only import): a later, complete
    copy of the file repairs them (INSERT OR IGNORE by the row's place in the
    file; nothing stored is replaced or deleted). A scan whose import is
    complete is never touched again. Returns the ids of the scans that got
    new rows (to match them with the API)."""
    now = int(time.time())
    stored = {sid: (n or 0, state, expected) for sid, n, state, expected in conn.execute(
        "SELECT scan_id, rows_stored, import_state, rows_expected FROM addon_scans")}
    new_rows = []
    with addon_tx(conn):
        for scan in scans:
            if scan.region and scan.region.lower() != region:
                continue
            rows = scan.auctions
            have = stored.get(scan.id)
            if have is not None and (have[1] == "complete" or rows is None):
                continue
            header = (scan.realm, scan.house, scan.character, scan.started_at,
                      scan.finished_at, scan.status, scan.auction_count)
            if have is None:
                conn.execute(
                    "INSERT INTO addon_scans (scan_id, region, realm, house_label, character,"
                    " started_at, finished_at, status, auction_count, rows_stored, source_file,"
                    " imported_at, unmatched, import_state) VALUES"
                    " (?,?,?,?,?,?,?,?,?,0,?,?,0,'summary')",
                    (scan.id, region, *header, source, now))
            elif not scan.rows_cut:   # the header of an uncut copy is whole
                conn.execute("UPDATE addon_scans SET realm=?, house_label=?, character=?,"
                             " started_at=?, finished_at=?, status=?, auction_count=?"
                             " WHERE scan_id=?", (*header, scan.id))
            if rows is None:
                continue
            if not scan.rows_placed:
                # review P0-14: rows whose place in the scan is not certain are never
                # stored as its rows (a later complete copy would then clash or
                # double them): the scan is kept as evidence only ('unplaced', not
                # used anywhere) and the file itself is kept as the -last.bad copy
                if have is None or have[1] in ("summary", "unplaced"):
                    conn.execute("UPDATE addon_scans SET import_state='unplaced',"
                                 " rows_expected=?, rows_rejected=?, source_file=?,"
                                 " imported_at=? WHERE scan_id=?",
                                 (scan.rows_in_file, len(rows) + scan.bad_rows, source, now,
                                  scan.id))
                    stored[scan.id] = (have[0] if have else 0, "unplaced", scan.rows_in_file)
                continue
            nos = scan.row_nos if scan.row_nos is not None else list(range(len(rows)))
            if rows:
                conn.executemany(
                    "INSERT OR IGNORE INTO addon_auctions (scan_id, row_no, item_id,"
                    " item_string, suffix, quantity, min_bid, bid, buyout, unit_price,"
                    " time_left, seller) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    [(scan.id, no, a.item_id, a.item_string,
                      suffix_of_item_string(a.item_string), a.count, a.min_bid,
                      a.bid_amount or None, a.buyout or None, unit_of(a.buyout, a.count),
                      a.time_left, a.owner or None) for no, a in zip(nos, rows)])
            count = conn.execute("SELECT COUNT(*) FROM addon_auctions WHERE scan_id=?",
                                 (scan.id,)).fetchone()[0]
            expected = scan.rows_in_file if scan.rows_in_file is not None else \
                (have[2] if have is not None else None)
            state = "complete" if expected is not None and count == expected else "partial"
            conn.execute("UPDATE addon_scans SET rows_stored=?, rows_expected=?,"
                         " rows_rejected=?, import_state=?, source_file=?, imported_at=?,"
                         " unmatched=unmatched + ? WHERE scan_id=?",
                         (count, expected, scan.bad_rows + scan.rows_lost, state, source, now,
                          count - (have[0] if have is not None else 0), scan.id))
            stored[scan.id] = (count, state, expected)
            if count > (have[0] if have is not None else 0):
                new_rows.append(scan.id)
    return new_rows


def load_file(data: bytes, stored: frozenset | set = frozenset(), salvage: bool = False,
              lost: dict | None = None) -> tuple[list[Scan], list[MailResult]]:
    """The scans and the mailbox results of an addon file (parsed once).
    The scans whose id is in `stored` come without their auctions: the file
    holds every scan the addon still keeps, and import_scans skips the ones
    stored with their rows anyway.

    PR 5 (A5-16): one scan or mail that cannot be read is skipped (counted
    in `lost`), not fatal. salvage=True reads a cut file (scan_reader.
    salvage_saved_variables): the scan or mail the file ends inside of is
    left out, and lost["cut"] is set."""
    text = data.decode("latin-1")
    lost = {} if lost is None else lost
    if salvage:
        variables, lost["cut"] = salvage_saved_variables(text)
    else:
        variables = parse_saved_variables(text)
    db = variables.get(VARIABLE_NAME)
    if not isinstance(db, dict):
        return [], []
    if db.get("formatVersion") not in READABLE_FORMAT_VERSIONS:
        raise ValueError(f"unsupported formatVersion {db.get('formatVersion')!r}")
    scans, mails = [], []
    for t in db.get("scans") or []:
        # a scan the file was cut inside of is read as far as it goes (review
        # P0-14: imported as 'partial', repaired by a later copy) when it still
        # tells which scan it is
        if not isinstance(t, dict) or (is_partial(t) and not (t.get("id")
                                                             and t.get("startedAt"))):
            lost["scans"] = lost.get("scans", 0) + 1
            continue
        try:
            scans.append(_scan_from_table(t, str(t.get("id", "")) not in stored))
        except (ValueError, TypeError) as exc:
            log.warning("Skipped an unreadable scan: %s", exc)
            lost["scans"] = lost.get("scans", 0) + 1
    for r in db.get("mailResults") or []:
        if not isinstance(r, dict) or is_partial(r):
            lost["mails"] = lost.get("mails", 0) + 1
            continue
        try:
            mails.append(_mail_from_table(r))
        except (ValueError, TypeError) as exc:
            log.warning("Skipped an unreadable mailbox result: %s", exc)
            lost["mails"] = lost.get("mails", 0) + 1
    return scans, mails


def file_warnings(conn, scans: list[Scan], mails: list[MailResult], region: str,
                  stored: set | frozenset, lost: dict) -> list[str]:
    """PR 5 (A2-27, A5-12): what this file lost before the app could read it.
      * a scan whose rows the addon dropped (it keeps the last few full
        scans) before they were imported;
      * rows or whole scans / mails that could not be read, or a cut file;
      * the mailbox results at the addon's cap (5000) whose oldest is newer
        than the newest one stored for those characters: those between
        were dropped unread.
    Nothing is changed; the lines go to the log and the check's text."""
    out = []
    dropped = [s for s in scans if s.rows_dropped and s.is_complete and s.id not in stored
               and s.auction_count]
    if dropped:
        out.append(f"{len(dropped)} scan(s) lost their rows in game before being imported"
                   " (more full scans than the scanner keeps between two /reload)")
    bad = sum(s.bad_rows for s in scans if s.auctions is not None)
    if bad:
        out.append(f"{bad} unreadable auction row(s) skipped")
    partial = [s for s in scans if s.damaged and s.auctions is not None]
    if partial:
        out.append(f"{len(partial)} scan(s) imported only in part: not used as a full picture"
                   " of the auction house until a later copy of the file fills them")
    if lost.get("cut"):
        out.append("the file was cut (the game stopped while writing it): what it still"
                   " held was read")
    if lost.get("scans") or lost.get("mails"):
        out.append(f"{lost.get('scans', 0)} scan(s) and {lost.get('mails', 0)} mailbox"
                   " result(s) could not be read")
    if len(mails) >= MAIL_CAP:
        chars = sorted({m.character for m in mails})
        oldest = min(m.received_at for m in mails)
        try:
            newest = conn.execute(
                "SELECT MAX(received_at) FROM my_auction_results WHERE region = ? AND character"
                f" IN ({','.join('?' * len(chars))})", (region, *chars)).fetchone()[0]
        except sqlite3.OperationalError:
            newest = None
        if newest is not None and oldest > newest:
            out.append("the scanner's mailbox log is full and starts after the newest result"
                       " already imported: results in between were dropped before import")
    return out


MAIL_OUTCOMES = ("sold", "expired", "cancelled")
MAIL_CAP = 5000   # Mail.lua KEEP_RESULTS: the scanner keeps this many mailbox results


def _mail_house(conn, region: str, mail: MailResult) -> int | None:
    """API house of the character's in-game scans of that house (faction)."""
    for sql, args in (
            ("SELECT api_house_id FROM addon_scans WHERE region=? AND character=?"
             " AND LOWER(house_label)=LOWER(?) AND api_house_id IS NOT NULL"
             " ORDER BY started_at DESC LIMIT 1", (region, mail.character, mail.house)),
            ("SELECT api_house_id FROM addon_scans WHERE region=?"
             " AND LOWER(house_label)=LOWER(?) AND api_house_id IS NOT NULL"
             " ORDER BY started_at DESC LIMIT 1", (region, mail.house))):
        row = conn.execute(sql, args).fetchone()
        if row:
            return row[0]
    return None


def _ids_named(conn, name: str) -> set:
    """Item ids whose base name is `name` (API items, the game's items, Wowhead)."""
    ids: set = set()
    for sql in ("SELECT item_id FROM items WHERE name = ? COLLATE NOCASE",
                "SELECT item_id FROM game_items WHERE name = ? COLLATE NOCASE",
                "SELECT item_id FROM wowhead_names WHERE name = ? COLLATE NOCASE"):
        try:
            ids.update(i for (i,) in conn.execute(sql, (name,)))
        except sqlite3.OperationalError:   # table not there (old or test database)
            pass
    return ids


def _item_by_name(conn, name: str) -> int | None:
    if not name:
        return None
    ids = _ids_named(conn, name)
    return ids.pop() if len(ids) == 1 else None


def mail_item(conn, item_id: int | None, name: str | None) -> tuple[int | None, str]:
    """(item id, random suffix) of a mailbox result. The game often sends the
    mails of items with a random suffix ("Field Plate Girdle of the Gorilla")
    without the item's link, so the id is missing and the name is not any
    item's base name. Read, in order: your own Price Broker post with that
    full name (id and suffix as posted), the base name of the known id, then
    the name cut at each " of " from the right until a base name is found."""
    name = (name or "").strip()
    if not name:
        return item_id, ""
    try:
        row = conn.execute(
            "SELECT item_id, suffix FROM my_posts WHERE name = ? COLLATE NOCASE"
            + (" AND item_id = ?" if item_id else "")
            + " ORDER BY posted_at DESC LIMIT 1",
            (name, item_id) if item_id else (name,)).fetchone()
    except sqlite3.OperationalError:
        row = None
    if row:
        return row[0], row[1] or ""
    if item_id:
        for i in _cuts(name):
            if item_id in _ids_named(conn, name[:i]):
                return item_id, name[i + 1:]
        return item_id, ""
    found = _item_by_name(conn, name)
    if found is not None:
        return found, ""
    for i in _cuts(name):
        ids = _ids_named(conn, name[:i])
        if len(ids) == 1:
            return ids.pop(), name[i + 1:]
    return None, ""


def _cuts(name: str) -> list[int]:
    """Positions of " of " in a name, from the right (the suffix is last)."""
    out, i = [], name.rfind(" of ")
    while i > 0:
        out.append(i)
        i = name.rfind(" of ", 0, i)
    return out


# A sale mail and its API auction: the API shows the auction gone in the first
# hourly picture after the sale, and the mail time is estimated from the days
# left, so the auction may end this long before or after the mail.
MAIL_MATCH_BEFORE = 3 * 3600
MAIL_MATCH_AFTER = 3 * 3600
MAIL_REMATCH_DAYS = 3      # sales without an API auction looked for again at every check
SAME_MAIL_SECONDS = 600    # two reads of one mail give times this close (the addon's own)


def _mail_auction(conn, region: str, house_id: int | None, item_id: int | None,
                  qty: int | None, unit: int | None, at: int, taken=frozenset()) -> int | None:
    """The API auction a sale mail belongs to: same item, stack and price,
    ended around the mail (whatever the app guessed for it: the sale check
    compares that guess with the mail). Only when exactly one fits among the
    auctions not already given to another mail (`taken`)."""
    if house_id is None or item_id is None or not qty or not unit:
        return None
    rows = [r[0] for r in conn.execute(
        "SELECT auction_id FROM auctions INDEXED BY ix_auctions_item"
        " WHERE region=? AND house_id=? AND item_id=?"
        " AND start_quantity=? AND unit_price BETWEEN ? AND ? AND ended_at IS NOT NULL"
        " AND ended_at BETWEEN ? AND ?",
        (region, house_id, item_id, qty, unit - 1, unit + 1, at - MAIL_MATCH_BEFORE,
         at + MAIL_MATCH_AFTER)) if r[0] not in taken]
    return rows[0] if len(rows) == 1 else None


def mail_key_fields(key: str) -> dict | None:
    """The fields of a mail key of the scanner addon:
    "<receivedAt>:<outcome>|<subject>|<money>|<quantity>|<bid>|<buyout>|<other>"
    (+ "+" for each identical mail before it). None when it has another form."""
    head, sep, rest = (key or "").partition(":")
    if not sep or not head.isdigit():
        return None
    parts = rest.rstrip("+").split("|")
    if len(parts) < 7:
        return None

    def num(text):
        return int(text) if text.lstrip("-").isdigit() else None

    return {"outcome": parts[0], "subject": "|".join(parts[1:-5]), "money": num(parts[-5]),
            "quantity": num(parts[-4]), "bid": num(parts[-3]), "buyout": num(parts[-2]),
            "other": parts[-1]}


def mail_identity(fields: dict | None) -> tuple | None:
    """What stays the same when the gold or the items of a mail are taken."""
    if not fields:
        return None
    return (fields["outcome"], fields["subject"], fields["bid"], fields["buyout"],
            fields["other"])


def mail_taken(fields: dict | None) -> bool:
    """True for the read of a mail after its gold (sale) or its items (expired,
    cancelled) were taken: scanner addons before 1.7.0 recorded it again as a
    new mail."""
    if not fields:
        return False
    if fields["outcome"] == "sold":
        return not fields["money"]
    return fields["quantity"] is None


class _MailIndex:
    """The mails of each character already known, to tell a second read of a
    mail whose gold or items were taken from a new mail."""

    def __init__(self, conn, region: str):
        self.by_id: dict = defaultdict(list)
        for table in ("my_auction_results", "my_mail_skipped", "my_won_mails"):
            try:
                rows = conn.execute(f"SELECT character, mail_key FROM {table} WHERE region=?",
                                    (region,)).fetchall()
            except sqlite3.OperationalError:
                continue
            for character, key in rows:
                self.add(character, key)

    def add(self, character: str, key: str) -> None:
        fields = mail_key_fields(key)
        ident = mail_identity(fields)
        if ident is not None:
            at = int(key.partition(":")[0])
            self.by_id[((character or "").lower(), ident)].append((at, mail_taken(fields)))

    def is_second_read(self, character: str, key: str) -> bool:
        """A taken mail with more untaken reads close to it than taken ones."""
        fields = mail_key_fields(key)
        if not mail_taken(fields):
            return False
        at = int(key.partition(":")[0])
        near = [t for a, t in self.by_id.get(((character or "").lower(),
                                              mail_identity(fields)), [])
                if abs(a - at) <= SAME_MAIL_SECONDS]
        return near.count(False) > near.count(True)


def import_mails(conn, mails: list[MailResult], region: str, now: float) -> int:
    """Stores the sold / expired / cancelled mails not stored yet (12.5).
    A second read of a stored mail, after its gold or items were taken, goes
    to my_mail_skipped instead (scanner addons before 1.7.0 recorded it as a
    new mail). Returns how many were new."""
    have = {(c, k) for table in ("my_auction_results", "my_mail_skipped")
            for c, k in conn.execute(f"SELECT character, mail_key FROM {table} WHERE region=?",
                                     (region,))}
    index = _MailIndex(conn, region)
    taken_ids = {a for (a,) in conn.execute(
        "SELECT auction_id FROM my_auction_results WHERE region=? AND auction_id IS NOT NULL",
        (region,))}
    rows, skipped = [], []
    # untaken reads first: a taken read is then compared with all of them
    for m in sorted(mails, key=lambda m: mail_taken(mail_key_fields(m.mail_key))):
        if m.outcome not in MAIL_OUTCOMES or not m.mail_key or not m.character:
            continue
        if m.region and m.region.lower() != region:
            continue
        if (m.character, m.mail_key) in have:
            continue
        have.add((m.character, m.mail_key))
        if index.is_second_read(m.character, m.mail_key):
            skipped.append((region, m.character, m.mail_key, int(now)))
            index.add(m.character, m.mail_key)
            continue
        index.add(m.character, m.mail_key)
        house_id = _mail_house(conn, region, m)
        item_id, suffix = mail_item(conn, m.item_id, m.item_name)
        gross = m.gross
        unit = int(round(gross / m.quantity)) if gross and m.quantity else None
        auction_id = _mail_auction(conn, region, house_id, item_id, m.quantity, unit,
                                   m.received_at, taken_ids) if m.outcome == "sold" else None
        if auction_id is not None:
            taken_ids.add(auction_id)
        rows.append((region, house_id, m.house, m.realm, m.character, m.mail_key,
                     m.received_at, m.outcome, item_id, m.item_name, m.quantity, unit, gross,
                     m.cut, m.deposit, m.net, m.other_player, auction_id, int(now), suffix))
    if rows or skipped:
        with addon_tx(conn):
            conn.executemany(
                "INSERT OR IGNORE INTO my_auction_results (region, house_id, house_label,"
                " realm, character, mail_key, received_at, outcome, item_id, item_name,"
                " quantity, unit_price, gross, cut, deposit, net, buyer, auction_id,"
                " imported_at, suffix) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
            conn.executemany(
                "INSERT OR IGNORE INTO my_mail_skipped (region, character, mail_key,"
                " imported_at) VALUES (?,?,?,?)", skipped)
    return len(rows)


def match_mails(conn, region: str, since: int, in_tx: bool = False) -> int:
    """Looks again for the API auction of the sales received since `since`
    that have none yet (the API download showing the auction gone often
    comes after the mail was imported). Returns how many were found.
    in_tx: the caller's transaction is open (no transaction of its own)."""
    todo = conn.execute(
        "SELECT rowid, house_id, item_id, quantity, unit_price, received_at"
        " FROM my_auction_results WHERE region=? AND outcome='sold' AND auction_id IS NULL"
        " AND received_at >= ? ORDER BY received_at", (region, since)).fetchall()
    if not todo:
        return 0
    taken = {a for (a,) in conn.execute(
        "SELECT auction_id FROM my_auction_results WHERE region=? AND auction_id IS NOT NULL",
        (region,))}
    found = []
    for rowid, house_id, item_id, qty, unit, at in todo:
        auction_id = _mail_auction(conn, region, house_id, item_id, qty, unit, at, taken)
        if auction_id is not None:
            taken.add(auction_id)
            found.append((auction_id, rowid))
    if found and in_tx:
        conn.executemany("UPDATE my_auction_results SET auction_id=? WHERE rowid=?", found)
    elif found:
        with addon_tx(conn):
            conn.executemany("UPDATE my_auction_results SET auction_id=? WHERE rowid=?", found)
    return len(found)


KEEP_COPIES = 10  # copies of the addon file kept per account in data/addon-files
# A file that cannot be read is kept as one ".bad" copy per account (the
# newest), outside the rotation: it never pushes good copies out (Phase 0
# audit A5-15; before, an unreadable file was copied again at every check
# and after ten checks no good copy was left).
BAD_SUFFIX = ".bad"


def file_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _keep_newest(folder: Path, account_prefix: str) -> None:
    copies = sorted(folder.glob(f"{account_prefix}-*.lua"))
    for old in copies[:-KEEP_COPIES]:
        try:
            old.unlink()
        except OSError:
            pass


def check(addons_path: str, data_dir: Path, db_path: Path, region: str,
          now: float | None = None, saved_path: str = "", delete_source: bool = False,
          log_step=None) -> CheckResult:
    """Reads the addon files that are new (a different content than the last
    one read), copies them to data/addon-files, imports their new scans and
    mailbox results and matches the recent scans with the API again. The file
    is left in place unless delete_source. A file whose modification time did
    not change since it was read is not read again."""
    from .history import HistoryDB

    now = time.time() if now is None else now
    step = log_step or (lambda _t: None)
    result = CheckResult()
    if not addons_path and not saved_path:
        result.problem = "choose the AddOns or the SavedVariables folder in Settings first."
        return result
    result.files = saved_variables_files(addons_path, saved_path)
    db = HistoryDB(db_path)
    conn = db.conn
    try:
        db.set_meta("addon_last_check_at", str(int(now)))
        conn.commit()
        imported = []
        new_mails: list[MailResult] = []
        won_found: list[tuple] = []
        done: list[tuple] = []
        for source in result.files:
            try:
                mtime = str(source.stat().st_mtime_ns)
                if mtime == db.get_meta(f"addon_file_mtime:{source}"):
                    result.same.append(source)
                    continue
                data = source.read_bytes()
            except OSError as exc:  # the game may be writing it: next check
                log.info("Could not read %s: %s", source, exc)
                continue
            digest = file_hash(data)
            if digest in (db.get_meta(f"addon_file_hash:{source}"),
                          db.get_meta("addon_last_hash")):
                db.set_meta(f"addon_file_mtime:{source}", mtime)
                result.same.append(source)
                continue
            target_dir = Path(data_dir) / "addon-files"
            target_dir.mkdir(parents=True, exist_ok=True)
            stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(now))
            name = copy_name(source)
            step(f"reading {len(data) / 1e6:,.1f} MB")
            # only a scan imported in full is skipped: a partial one is filled
            # from this copy when it holds the rows (review P0-14)
            have = {sid for (sid,) in conn.execute(
                f"SELECT scan_id FROM addon_scans WHERE {IMPORT_COMPLETE}")}
            lost: dict = {}
            try:
                scans, mails = load_file(data, have, lost=lost)
            except (ValueError, OSError) as exc:
                log.warning("Could not read %s: %s", source, exc)
                bad = target_dir / name.replace(".lua", f"-last{BAD_SUFFIX}")
                try:
                    bad.write_bytes(data)  # one copy to look at; good copies untouched
                except OSError as err:
                    log.warning("Could not keep a copy of %s: %s", source, err)
                # PR 5 (A5-16): a cut file still holds complete scans and mails
                try:
                    scans, mails = load_file(data, have, salvage=True, lost=lost)
                except (ValueError, OSError):
                    scans, mails = [], []
                if not (scans or mails):
                    result.problem = f"could not read {source.name}: {exc}"
                    continue  # kept in SavedVariables: maybe the game was still writing it
            for line in file_warnings(conn, scans, mails, region, have, lost):
                log.warning("%s: %s", source.name, line)
                result.warnings.append(line)
            # review P0-14: a file that lost anything (cut, unreadable scans,
            # mails or rows) is never written as a good copy, so it cannot push a
            # good one out (_keep_newest); it is kept as the one -last.bad copy
            damaged = bool(lost) or any(s.damaged for s in scans)
            if damaged:
                bad = target_dir / name.replace(".lua", f"-last{BAD_SUFFIX}")
                try:
                    bad.write_bytes(data)  # one copy to look at; good copies untouched
                    result.copied.append(bad)
                except OSError as err:
                    log.warning("Could not keep a copy of %s: %s", source, err)
            else:
                target = target_dir / name.replace(".lua", f"-{stamp}.lua")
                target.write_bytes(data)
                _keep_newest(target_dir, name[:-len(".lua")])
                result.copied.append(target)
            step("storing the new scans")
            ids = import_scans(conn, scans, region, str(source))
            imported += ids
            result.new_scans += len(ids)
            new_mails += mails  # stored after the matching: it tells the house
            # 10G.4-B: won mails keep the file they were first read from
            won_found += [(m, digest, str(source)) for m in mails if m.outcome == "won"]
            # review P0-14: the file counts as read (hash, time) only once its mails
            # are stored too, below: an import stopped before that reads it again
            done.append((source, digest, mtime, damaged))
            conn.commit()
        # Match again only what a newer API download can change.
        latest = conn.execute("SELECT MAX(taken_at) FROM snapshots WHERE region=?",
                              (region,)).fetchone()[0] or 0
        recent = [sid for (sid,) in conn.execute(
            "SELECT scan_id FROM addon_scans WHERE rows_stored > 0 AND region=?"
            " AND api_final = 0 AND COALESCE(api_checked_at, 0) < ? AND started_at >= ?",
            (region, latest, int(now) - REMATCH_SECONDS))]
        todo = list(dict.fromkeys(imported + recent))
        for n, sid in enumerate(todo, 1):
            step(f"matching scan {n} of {len(todo)} with the API")
            match_scan(conn, sid, region)
            result.rematched += 1
        conn.commit()
        if new_mails:
            step("storing the mailbox results")
            result.new_mails = import_mails(conn, new_mails, region, now)
            if result.new_mails:
                from .history import mark_own_results, write_tx
                with write_tx(conn):
                    mark_own_results(conn, result.new_mails)
        # 10G.4-B (docs/audit/42): won mails are purchase evidence, never a purchase
        from . import wonmails
        if won_found:
            step("storing the mails of the auctions you won")
            result.new_won_mails = wonmails.import_won(conn, won_found, region, now)
        else:
            wonmails.relink(conn, region, now)   # a purchase imported since may fit now
        kept = sorted(p for p in (Path(data_dir) / "addon-files").glob("*") if p.is_file())
        try:   # once per database; a failure never blocks the import (tried next check)
            result.won_recovery = wonmails.recover(conn, list(result.files) + kept, region,
                                                   now, log_step=step)
        except Exception as exc:   # noqa: BLE001
            log.warning("Recovering the older won auction mails failed: %s", exc)
            result.won_recovery = {"error": str(exc)}
        step("matching your sales with the API")
        match_mails(conn, region, int(now) - MAIL_REMATCH_DAYS * 86400)
        for source, digest, mtime, damaged in done:
            db.set_meta(f"addon_file_hash:{source}", digest)
            db.set_meta(f"addon_file_mtime:{source}", mtime)
            db.set_meta("addon_last_hash", digest)
            db.set_meta("addon_last_copy_at", str(int(now)))
            db.set_meta("addon_last_source", str(source))
        conn.commit()
        from . import preview
        for source, _digest, _mtime, damaged in done:
            if delete_source and not damaged and not preview.active():   # P0-14; N-05
                try:
                    source.unlink()
                    result.deleted.append(source)
                except OSError as exc:
                    log.warning("Could not delete %s: %s", source, exc)
    finally:
        db.close()
    return result


# -- reading (for the window) -----------------------------------------------------------
def _ro(db_path: Path):
    return dbfiles.connect_ro(db_path, timeout=30)


def status(db_path: Path) -> dict:
    """Last copy / check times and the source file."""
    out = {"last_copy_at": None, "last_check_at": None, "source": "", "scans": 0}
    if not Path(db_path).exists():
        return out
    conn = _ro(db_path)
    try:
        meta = dict(conn.execute("SELECT key, value FROM meta WHERE key IN"
                                 " ('addon_last_copy_at', 'addon_last_check_at',"
                                 " 'addon_last_source')"))
        out["last_copy_at"] = int(meta["addon_last_copy_at"]) if "addon_last_copy_at" in meta \
            else None
        out["last_check_at"] = int(meta["addon_last_check_at"]) \
            if "addon_last_check_at" in meta else None
        out["source"] = meta.get("addon_last_source", "")
        out["scans"] = conn.execute("SELECT COUNT(*) FROM addon_scans").fetchone()[0]
    except sqlite3.OperationalError:
        pass
    finally:
        conn.close()
    return out
