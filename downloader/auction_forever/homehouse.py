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
from dataclasses import dataclass, field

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
# With "Download only my house" on, the other houses of a faction whose house is known are
# not downloaded (is_skipped). Their stored data is NOT deleted (see below).
# Tables that hold your own records (kept whatever their house) or the house list.
KEEP_TABLES = ("houses", "addon_scans", "addon_sellers")   # in-game data: not rebuildable
KEEP_PREFIXES = ("my_",)


def is_skipped(house_id: int, faction: str | None, home: dict[str, int]) -> bool:
    """True for a house that is not yours while your house of its faction is
    known (not downloaded when Settings keep only your house; never deleted
    because of it)."""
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


# -- deleting the other houses: a manual action with a preview (UX-PO-05) -----------------
# "Download only my house" (Settings) only filters the downloads. Nothing is ever deleted
# automatically: not at the start of the app, not by the statistics, not because a house
# was detected. Deleting what is stored of the other houses of a faction is a separate,
# manual action (Maintenance > Other auction houses): preview_other_houses() lists exactly
# what would go, delete_other_houses() deletes that and nothing else, only when it is
# confirmed, only for the factions whose house is chosen by hand in Settings (an automatic
# detection can be wrong, so it never decides a deletion) and only after a checked backup.

# Sub-folder of the backup folder for the backup made before the deletion: the automatic
# hourly backups rotate their own folder only, so they never push this copy out.
DELETE_BACKUP_FOLDER = "before-deleting-other-houses"


@dataclass
class DeletionPreview:
    """What deleting the other houses would delete (preview_other_houses)."""
    region: str
    home: dict[str, int]                       # faction -> your house (chosen in Settings)
    automatic: dict[str, int]                  # faction -> detected house only: not deleted
    house_ids: list[int]                       # the houses whose data would be deleted
    rows: dict[str, int] = field(default_factory=dict)   # table -> rows
    first_at: int | None = None                # oldest / newest download of those houses
    last_at: int | None = None
    raw_files: list[str] = field(default_factory=list)   # raw .json.gz downloads: KEPT
    raw_bytes: int = 0
    cache_files: list[str] = field(default_factory=list)  # statistics cache (rebuilt)
    db_bytes: int | None = None                # space of the rows, when SQLite can tell
    backup_folder: str = ""

    @property
    def total_rows(self) -> int:
        return sum(self.rows.values())

    @property
    def empty(self) -> bool:
        return not self.house_ids

    def same_scope(self, other: DeletionPreview) -> bool:
        """True when `other` would delete exactly what this preview listed."""
        return (self.region, self.home, self.house_ids, self.rows, self.raw_files,
                self.cache_files) == (other.region, other.home, other.house_ids, other.rows,
                                      other.raw_files, other.cache_files)

    def text(self) -> str:
        """The preview shown before the confirmation."""
        from datetime import datetime, timezone

        def day(ts):
            return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

        names = markets.FACTION_NAMES
        lines = []
        if self.automatic:
            lines.append("Not included (house only detected automatically; choose it in"
                         " Settings > Your auction houses to include it): " + ", ".join(
                             f"{names[f]} {h}" for f, h in sorted(self.automatic.items())) + ".")
        if self.empty:
            lines.append("Nothing to delete: no other auction house of a faction whose house"
                         " is chosen in Settings has stored data.")
            return "\n".join(lines)
        lines.append("Kept (your houses, chosen in Settings): " + ", ".join(
            f"{names[f]} {h}" for f, h in sorted(self.home.items())) + ".")
        lines.append(f"Region {self.region}. Affected auction houses (market Other): "
                     + ", ".join(str(h) for h in self.house_ids) + ".")
        lines.append("Also kept: your own records (my_* tables), the in-game scans (addon_scans and"
                     " their auctions), the list"
                     " of houses and every other house.")
        period = (f"{day(self.first_at)} to {day(self.last_at)}" if self.first_at is not None
                  else "no downloads (only derived rows)")
        lines.append(f"Period: {period}.")
        lines.append(f"Deleted from the database: {self.total_rows:,} rows: " + ", ".join(
            f"{t} {n:,}" for t, n in sorted(self.rows.items()) if n) + ".")
        lines.append(f"Raw downloads (.json.gz) of these houses: {len(self.raw_files):,} file(s),"
                     f" {self.raw_bytes / 1e6:,.1f} MB: KEPT where they are (never deleted by"
                     " this action; they stay available for back-tests and audits).")
        lines.append(f"Statistics cache files deleted: {len(self.cache_files):,} (rebuilt when"
                     " needed).")
        space = (f"about {(self.db_bytes or 0) / 1e6:,.1f} MB in the database"
                 if self.db_bytes is not None else "database space: not measurable here")
        lines.append(f"Space freed: {space} (given back at the next start of the app).")
        lines.append(f"Copy first: a checked backup of the databases (history, stats, addon)"
                     f" in {self.backup_folder}. Nothing is deleted if it fails.")
        lines.append("Recovery: the removed rows can be restored from that backup (the"
                     " history, stats and addon databases together). These backups are never"
                     " deleted by the app; remove old ones by hand when you no longer need"
                     " them. The raw .json.gz files are not touched by this action.")
        lines.append("Note: Settings > Downloads > \"Archive raw downloads after\""
                     " (keep_snapshots_days) moves every raw download older than that many"
                     " days, of every house, to the archive folder after each download (never"
                     " deleted); 0 keeps them all in the data folder.")
        return "\n".join(lines)


# The backups made before removing other houses are never rotated away.
NEVER_ROTATE = 10**6


def chosen_home(conn, region: str, overrides: dict | None) -> dict[str, int]:
    """faction -> the house chosen by hand in Settings (only valid houses of that
    faction). The automatic detection is left out on purpose."""
    houses = {int(h): f for h, f in conn.execute(
        "SELECT house_id, faction FROM houses WHERE region = ?", (region,))}
    out = {}
    for faction, value in (overrides or {}).items():
        try:
            house_id = int(value or 0)
        except (TypeError, ValueError):
            continue
        if house_id > 0 and houses.get(house_id) == faction:
            out[faction] = house_id
    return out


def _count(conn, region: str, house_ids: list[int]) -> tuple[dict[str, int], int | None]:
    """Rows per table that delete_houses would delete, and their space when the
    SQLite build has the dbstat table (None otherwise)."""
    marks = ",".join("?" * len(house_ids))
    args = (region, *house_ids)
    rows: dict[str, int] = {}
    space: int | None = 0
    ids = f"SELECT id FROM snapshots WHERE region = ? AND house_id IN ({marks})"
    where = {t: (f"main.{t}", f"snapshot_id IN ({ids})") for t in ("item_snapshots",
                                                                   "variant_snapshots")}
    for schema, table in _house_tables(conn):
        where[table if schema == "main" else f"{schema}.{table}"] = (
            f"{schema}.{table}", f"region = ? AND house_id IN ({marks})")
    for name, (table, cond) in where.items():
        n = conn.execute(f"SELECT COUNT(*) FROM {table} WHERE {cond}", args).fetchone()[0]
        rows[name] = int(n)
        if not n or space is None:
            continue
        schema, bare = table.split(".", 1)
        try:
            total = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            size = conn.execute(f"SELECT SUM(pgsize) FROM {schema}.dbstat WHERE name = ?",
                                (bare,)).fetchone()[0]
        except Exception:  # no dbstat in this SQLite build
            space = None
            continue
        if total and size:
            space += int(size * n / total)
    return rows, space


def preview_other_houses(db_path, region: str, overrides: dict | None,
                         backup_folder) -> DeletionPreview:
    """What delete_other_houses would delete: the stored data of the houses of a
    faction that are not your house chosen in Settings. Reads only."""
    from pathlib import Path

    from .history import HistoryDB, raw_file

    db_path = Path(db_path)
    db = HistoryDB(db_path)
    try:
        conn = db.conn
        home = chosen_home(conn, region, overrides)
        automatic = {f: h for f, h in resolve(conn, region).items() if f not in home}
        others = other_houses(conn, region, home)
        preview = DeletionPreview(region, home, automatic, others,
                                  backup_folder=str(Path(backup_folder) / DELETE_BACKUP_FOLDER))
        if not others:
            return preview
        preview.rows, preview.db_bytes = _count(conn, region, others)
        marks = ",".join("?" * len(others))
        scans = conn.execute(f"SELECT house_id, taken_at FROM snapshots WHERE region = ?"
                             f" AND house_id IN ({marks}) ORDER BY taken_at",
                             (region, *others)).fetchall()
    finally:
        db.close()
    if scans:
        preview.first_at, preview.last_at = int(scans[0][1]), int(scans[-1][1])
    data_dir = db_path.parent
    files = set()
    for house_id, taken_at in scans:
        path = raw_file(data_dir, region, int(house_id), int(taken_at))
        if path.is_file():
            files.add(path)
    folder = data_dir / "snapshots" / region
    if folder.is_dir():  # also raw files whose download is no longer in the database
        for h in others:
            files.update(p for p in folder.rglob(f"*_house_{h}.json.gz") if p.is_file())
    preview.raw_files = sorted(str(p) for p in files)
    preview.raw_bytes = sum(Path(p).stat().st_size for p in preview.raw_files)
    cache = data_dir / "work" / "house-cache"
    preview.cache_files = sorted(str(cache / f"{region}-{h}.pickle") for h in others
                                 if (cache / f"{region}-{h}.pickle").is_file())
    return preview


def delete_other_houses(db_path, preview: DeletionPreview, overrides: dict | None,
                        backup_folder, confirmed: bool = False, progress=None) -> str:
    """Deletes what `preview` listed, and only when `confirmed` is True and the
    stored data still matches the preview (else nothing is deleted). A checked
    backup is made first. Returns what happened. Run it alone (maintenance lock)."""
    from pathlib import Path

    from . import backup
    from .history import HistoryDB

    progress = progress or (lambda *_a: None)
    if not confirmed:
        return "Nothing was deleted: the deletion was not confirmed."
    if preview.empty:
        return "Nothing was deleted: the preview listed nothing to delete."
    now = preview_other_houses(db_path, preview.region, overrides, backup_folder)
    if not preview.same_scope(now):
        return ("Nothing was deleted: the stored data or your houses changed since the"
                " preview. Open the preview again.")
    db_path = Path(db_path)
    folder = Path(preview.backup_folder)
    names = ", ".join(str(h) for h in preview.house_ids)
    progress(f"backup before deleting the data of the other houses ({names})", None, None)
    # review P1-1: this folder is never rotated (each copy holds rows the next
    # removal no longer has), and only a checked copy counts (review P2)
    result = backup.make_backup(db_path, folder, progress, check=True, keep=NEVER_ROTATE)
    if not result.path or result.check != "ok":
        why = result.skipped or f"the backup check found a problem ({result.check})"
        return f"Nothing was deleted: no good backup could be made ({why})."
    db = HistoryDB(db_path)
    try:
        rows = delete_houses(db, preview.region, preview.house_ids, progress)
    finally:
        db.close()
    # The raw .json.gz downloads are kept (PO decision 20-12: archive, never lose
    # them; a later version archives them with a manifest). Only the statistics
    # cache, which is rebuilt from the database, is removed.
    for path in preview.cache_files:
        if path.endswith(".json.gz"):   # never, whatever the preview says
            continue
        try:
            Path(path).unlink()
        except FileNotFoundError:
            pass
        except OSError as exc:
            log.warning("Could not delete %s: %s", path, exc)
    text = (f"Deleted {rows:,} database rows of the auction houses {names} (backup first:"
            f" {result.path}). Their {len(preview.raw_files):,} raw download(s) (.json.gz) were"
            " kept where they are. The database space is given back at the next start of the"
            " app.")
    log.info(text)
    return text
