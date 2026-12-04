"""Your own auction house of each faction.

The Battle.net API of WoW: Forever lists several auction houses per faction
(for example five Horde houses, 113, 114, 115, 120 and 124 in EU), and every
ruleset (Normal, PvP, RP, ...) lists all of them, so the API cannot tell
which house is the one a player sees in the game. They are separate auction
houses: an auction of house 120 is never shown at the auctioneer of a player
whose house is 114.

The in-game scans of the scanner addon tell: each scan is matched with the
API houses of its faction and the house with the most matches is stored as
the scan's `api_house_id` (ingame.py). The house most of the latest scans
matched is "your" house of that faction. It can also be set by hand in
Settings (config `home_houses`, 0 = automatic).

Once a faction's house is known, only that house keeps its server type
(pve, pvp, ...); the other houses of the faction become "other", so the
market "PvE Horde" is your own auction house and nothing else. A faction
without any in-game scan and without a setting keeps every house in the
market, as before (there is no way to know which one is yours).
"""

from __future__ import annotations

import json
import logging
from collections import Counter

from . import markets

log = logging.getLogger(__name__)

# How many of the newest matched in-game scans of a faction vote for its house.
AUTO_SCANS = 10
# Server type of the houses of a faction that are not yours.
OTHER_TYPE = "other"
# Addon house label -> faction (as ingame.HOUSE_FACTION).
LABEL_FACTION = {"alliance": "alliance", "horde": "horde", "blackwater": "neutral",
                 "neutral": "neutral"}


def home_key(region: str) -> str:
    return f"home_houses_{region}"


def natural_key(region: str) -> str:
    return f"house_types_{region}"


def _meta(conn, key: str) -> dict:
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    if not row or not row[0]:
        return {}
    try:
        value = json.loads(row[0])
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def stored_home(conn, region: str) -> dict[str, int]:
    """faction -> house id applied last time (meta home_houses_<region>)."""
    return {f: int(h) for f, h in _meta(conn, home_key(region)).items()
            if f in markets.FACTIONS and str(h).isdigit()}


def natural_types(conn, region: str) -> dict[int, str]:
    """house id -> server type from the API rulesets, as last downloaded."""
    return {int(h): t for h, t in _meta(conn, natural_key(region)).items()
            if str(h).isdigit() and t in markets.SERVER_TYPES}


def detect(conn, region: str, scans: int = AUTO_SCANS) -> dict[str, int]:
    """faction -> the house most of the newest matched in-game scans of the
    faction were matched with (ties: the newest scan's house)."""
    try:
        rows = conn.execute(
            "SELECT house_label, api_house_id FROM addon_scans WHERE region = ?"
            " AND api_house_id IS NOT NULL AND matched > 0 ORDER BY started_at DESC",
            (region,)).fetchall()
    except Exception:  # no addon tables yet
        return {}
    votes: dict[str, list[int]] = {}
    for label, house_id in rows:
        faction = LABEL_FACTION.get((label or "").lower())
        if faction is None:
            continue
        seen = votes.setdefault(faction, [])
        if len(seen) < scans:
            seen.append(int(house_id))
    out = {}
    for faction, houses in votes.items():
        counts = Counter(houses)
        best = max(counts.values())
        out[faction] = next(h for h in houses if counts[h] == best)  # newest first
    return out


def resolve(conn, region: str, overrides: dict | None = None) -> dict[str, int]:
    """faction -> your house: the one set in Settings (when it is a house of
    that faction), else the one found from the in-game scans."""
    houses = {int(h): f for h, f in conn.execute(
        "SELECT house_id, faction FROM houses WHERE region = ?", (region,))}
    out = {f: h for f, h in detect(conn, region).items() if houses.get(h) == f}
    for faction, value in (overrides or {}).items():
        try:
            house_id = int(value or 0)
        except (TypeError, ValueError):
            continue
        if house_id > 0 and houses.get(house_id) == faction:
            out[faction] = house_id
    return out


def server_type(house_id: int, faction: str | None, natural: str,
                home: dict[str, int]) -> str:
    """The server type a house gets: its own (from the API rulesets) when it
    is your house of its faction or the faction's house is unknown, else
    'other'."""
    mine = home.get(faction or "neutral")
    if mine is None or mine == house_id:
        return natural
    return OTHER_TYPE


def apply(conn, region: str, home: dict[str, int]) -> bool:
    """Stores `home` and sets the server type of every house of the region
    from it. Returns True when a house changed market (then the stored
    combinations are rebuilt: meta markets_changed)."""
    natural = natural_types(conn, region)
    changed = False
    for house_id, faction, current in conn.execute(
            "SELECT house_id, faction, server_type FROM houses WHERE region = ?",
            (region,)).fetchall():
        own = natural.get(int(house_id))
        if own is None:  # saved before the natural type was kept
            own = current if current and current != OTHER_TYPE else markets.DEFAULT_TYPE
        want = server_type(int(house_id), faction, own, home)
        if want != current:
            conn.execute("UPDATE houses SET server_type = ? WHERE region = ? AND house_id = ?",
                         (want, region, house_id))
            changed = True
            log.info("House %s (%s): market %s -> %s", house_id, faction, current, want)
    text = json.dumps({f: home[f] for f in sorted(home)})
    if _meta(conn, home_key(region)) != {f: home[f] for f in home}:
        conn.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (home_key(region), text))
    if changed:
        conn.execute("INSERT OR REPLACE INTO meta VALUES ('markets_changed', '1')")
    return changed


def update(db, region: str, overrides: dict | None = None) -> bool:
    """Finds your houses and applies them (HistoryDB `db`). True when a
    house changed market."""
    conn = db.conn
    home = resolve(conn, region, overrides)
    if home == stored_home(conn, region) and not _needs_apply(conn, region, home):
        return False
    with db._tx():
        changed = apply(conn, region, home)
    if home:
        log.info("Your auction houses: %s", ", ".join(
            f"{markets.FACTION_NAMES[f]} {h}" for f, h in sorted(home.items())))
    return changed


def _needs_apply(conn, region: str, home: dict[str, int]) -> bool:
    """True when a house's stored server type differs from what `home` gives."""
    natural = natural_types(conn, region)
    for house_id, faction, current in conn.execute(
            "SELECT house_id, faction, server_type FROM houses WHERE region = ?", (region,)):
        own = natural.get(int(house_id))
        if own is None:
            own = current if current and current != OTHER_TYPE else markets.DEFAULT_TYPE
        if server_type(int(house_id), faction, own, home) != current:
            return True
    return False


# -- keeping only your house ---------------------------------------------------------
# Tables that hold your own records (kept whatever their house) or the house list.
KEEP_TABLES = ("houses", "addon_scans")
KEEP_PREFIXES = ("my_",)


def is_skipped(house_id: int, faction: str | None, home: dict[str, int]) -> bool:
    """True for a house that is not yours while your house of its faction is
    known (not downloaded when Settings keep only your house)."""
    mine = home.get(faction or "neutral")
    return mine is not None and mine != house_id


def other_houses(conn, region: str, home: dict[str, int]) -> list[int]:
    """Houses of a faction whose house is known, not yours, that still have
    stored data."""
    out = []
    for house_id, faction in conn.execute(
            "SELECT house_id, faction FROM houses WHERE region = ?", (region,)).fetchall():
        if not is_skipped(int(house_id), faction, home):
            continue
        if conn.execute("SELECT 1 FROM snapshots WHERE region = ? AND house_id = ? LIMIT 1",
                        (region, house_id)).fetchone() or conn.execute(
                "SELECT 1 FROM auctions WHERE region = ? AND house_id = ? LIMIT 1",
                (region, house_id)).fetchone():
            out.append(int(house_id))
    return sorted(out)


def _house_tables(conn) -> list[tuple[str, str]]:
    """(schema, table) of every table with a region and a house_id column."""
    out = []
    for schema in [r[1] for r in conn.execute("PRAGMA database_list")]:
        if schema == "temp":
            continue
        for (table,) in conn.execute(
                f"SELECT name FROM {schema}.sqlite_master WHERE type = 'table'").fetchall():
            if table in KEEP_TABLES or table.startswith(KEEP_PREFIXES) \
                    or table.startswith("sqlite_"):
                continue
            columns = {r[1] for r in conn.execute(f"PRAGMA {schema}.table_info({table})")}
            if {"region", "house_id"} <= columns:
                out.append((schema, table))
    return out


def delete_houses(db, region: str, house_ids: list[int], progress=None) -> int:
    """Deletes everything stored of these houses (scans with their per-item
    rows, auctions, sales, statistics rollups, sellers). Your own records and
    the house list stay. Returns the rows deleted."""
    progress = progress or (lambda *_a: None)
    if not house_ids:
        return 0
    conn = db.conn
    marks = ",".join("?" * len(house_ids))
    args = (region, *house_ids)
    deleted = 0
    with db._tx():
        progress("deleting the other houses' scans")
        ids = f"SELECT id FROM snapshots WHERE region = ? AND house_id IN ({marks})"
        for table in ("item_snapshots", "variant_snapshots"):
            deleted += conn.execute(f"DELETE FROM {table} WHERE snapshot_id IN ({ids})",
                                    args).rowcount
        for schema, table in _house_tables(conn):
            progress(f"deleting the other houses' rows of {table}")
            deleted += conn.execute(f"DELETE FROM {schema}.{table} WHERE region = ?"
                                    f" AND house_id IN ({marks})", args).rowcount
        conn.execute("INSERT OR REPLACE INTO meta VALUES ('markets_changed', '1')")
        from .compact import VACUUM_KEY
        conn.execute("INSERT OR REPLACE INTO meta VALUES (?, '1')", (VACUUM_KEY,))
    return deleted


def _delete_files(data_dir, region: str, house_ids: list[int]) -> int:
    """Raw downloads and statistics cache files of these houses."""
    from pathlib import Path
    data_dir = Path(data_dir)
    removed = 0
    patterns = [f"*_house_{h}.json.gz" for h in house_ids]
    folder = data_dir / "snapshots" / region
    if folder.is_dir():
        for pattern in patterns:
            for path in folder.rglob(pattern):
                try:
                    path.unlink()
                    removed += 1
                except OSError as exc:
                    log.warning("Could not delete %s: %s", path, exc)
    cache = data_dir / "work" / "house-cache"
    for h in house_ids:
        try:
            (cache / f"{region}-{h}.pickle").unlink(missing_ok=True)
        except OSError:
            pass
    return removed


def keep_only_yours(db_path, region: str, overrides: dict | None, backup_folder,
                    progress=None) -> str:
    """Startup step when Settings keep only your house: finds your houses,
    makes a checked backup, then deletes what is stored of the other houses
    of those factions. Returns what happened ("" = nothing to do)."""
    from pathlib import Path

    from . import backup
    from .history import HistoryDB

    progress = progress or (lambda *_a: None)
    db_path = Path(db_path)
    db = HistoryDB(db_path)
    try:
        update(db, region, overrides)
        home = stored_home(db.conn, region)
        others = other_houses(db.conn, region, home)
    finally:
        db.close()
    if not others:
        return ""
    names = ", ".join(str(h) for h in others)
    progress(f"backup before deleting the data of the other houses ({names})", None, None)
    result = backup.make_backup(db_path, Path(backup_folder), progress, check=True)
    if not result.path or result.check not in ("", "ok"):
        why = result.skipped or f"the backup check found a problem ({result.check})"
        return (f"The other auction houses ({names}) were not deleted: no good backup could be"
                f" made ({why}). Tried again at the next start.")
    db = HistoryDB(db_path)
    try:
        rows = delete_houses(db, region, others, progress)
    finally:
        db.close()
    files = _delete_files(db_path.parent, region, others)
    yours = ", ".join(f"{markets.FACTION_NAMES[f]} {h}" for f, h in sorted(home.items()))
    return (f"Only your auction house is kept ({yours}): {rows:,} rows and {files:,} raw"
            f" download(s) of the other houses ({names}) deleted, backup first:"
            f" {result.path}. They are no longer downloaded (Settings > Your auction houses).")
