"""Versioned changes of the database (schema_version in meta).

A new database is made with the current SCHEMA (history.py) and starts at
the latest version: no step runs. An existing one runs, in order, every
step newer than its version, each in its own write transaction together
with the new version number, so a step is done completely or not at all
and never twice. Stopped half way, the next start goes on from the last
step done.

Versions up to BASELINE are the older, column-by-column checks of
HistoryDB._migrate (they run first). A change of the database from now on
is a new step here:

    @step(15, "what it does")
    def _v15(conn):
        conn.execute("ALTER TABLE ... ADD COLUMN ...")

and a test in tests/test_migrations.py that opens a database of the version
before and checks the result. Computed tables live in stats.db (dbfiles.py);
their plain names reach them.
"""

from __future__ import annotations

import logging
import sqlite3
import time
from dataclasses import dataclass
from typing import Callable

log = logging.getLogger(__name__)

BASELINE = 13  # the last version of the column-by-column checks (HistoryDB._migrate)


@dataclass(frozen=True)
class Step:
    version: int
    text: str
    run: Callable[[sqlite3.Connection], None]


STEPS: list[Step] = []


def step(version: int, text: str):
    def register(fn):
        if any(s.version == version for s in STEPS) or version <= BASELINE:
            raise ValueError(f"migration version {version} is taken or too low")
        STEPS.append(Step(version, text, fn))
        STEPS.sort(key=lambda s: s.version)
        return fn
    return register


def latest() -> int:
    return max([BASELINE] + [s.version for s in STEPS])


def gaps() -> list[int]:
    """Versions missing between BASELINE and latest(). A database is stamped
    with the number of the last step run, and apply() skips every step at or
    below that number, so a build holding step 30 without step 29 would stamp
    v30 and never run 29 later (10G.2 consolidated review: C holds 29, D 30).
    HistoryDB refuses to open the file at all (before building any table) and
    apply() refuses to run while any version is missing."""
    have = {s.version for s in STEPS}
    return [v for v in range(BASELINE + 1, latest() + 1) if v not in have]


def require_complete(what: str = "open the database") -> None:
    """Raise RuntimeError when a step is missing from this build. Called
    before anything opens, splits, compacts or creates a database file: at
    the start of the app (console and window), in compact.upgrade,
    backup.split_database and HistoryDB (10G.2 review of PR 138)."""
    missing = gaps()
    if missing:
        raise RuntimeError(f"database steps {missing} are missing from this build: refusing to"
                           f" {what}, a later step would hide them for ever. Install a complete"
                           " build; the database was not touched.")


def version(conn: sqlite3.Connection) -> int | None:
    row = conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
    return int(row[0]) if row else None


def apply(conn: sqlite3.Connection, progress=None) -> list[int]:
    """Run the steps newer than the database's version. Returns those run."""
    from .history import write_tx

    progress = progress or (lambda *_a: None)
    require_complete("update the database")
    current = version(conn) or 0
    done = []
    for s in STEPS:
        if s.version <= current:
            continue
        progress(f"updating the database: {s.text}")
        started = time.monotonic()
        with write_tx(conn):
            s.run(conn)
            conn.execute("INSERT OR REPLACE INTO meta VALUES ('schema_version', ?)",
                         (str(s.version),))
        log.info("Database updated to version %d (%s) in %.1f s", s.version, s.text,
                 time.monotonic() - started)
        done.append(s.version)
    return done


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}


# -- the steps ---------------------------------------------------------------------------
@step(14, "when each realm house's daily sums last changed (statistics cache)")
def _v14(conn: sqlite3.Connection) -> None:
    if "changed_at" not in _columns(conn, "kpi_rollup_state"):
        conn.execute("ALTER TABLE kpi_rollup_state ADD COLUMN changed_at INTEGER NOT NULL"
                     " DEFAULT 0")


POST_MARKET_COLUMNS = (("lowest", "INTEGER"), ("others", "INTEGER"), ("ah_state", "TEXT"),
                       ("app_price", "INTEGER"), ("sell_within", "INTEGER"),
                       ("price_mode", "TEXT"), ("commodity", "INTEGER"))


@step(15, "what the auction house showed at each of your posts (selling results)")
def _v15(conn: sqlite3.Connection) -> None:
    have = _columns(conn, "my_posts")
    for name, kind in POST_MARKET_COLUMNS:
        if name not in have:
            conn.execute(f"ALTER TABLE my_posts ADD COLUMN {name} {kind}")


@step(16, "the earliest end of every auction listed (sale detection, 2026-12 review D2)")
def _v16(conn: sqlite3.Connection) -> None:
    if "expires_lo" not in _columns(conn, "auctions"):
        conn.execute("ALTER TABLE auctions ADD COLUMN expires_lo INTEGER")


@step(17, "the game's id of your posted auctions (selling results, 2026-12 review T4)")
def _v17(conn: sqlite3.Connection) -> None:
    if "auction_id" not in _columns(conn, "my_posts"):
        conn.execute("ALTER TABLE my_posts ADD COLUMN auction_id INTEGER")


REBUILD_ROLLUPS_KEY = "rollups_rebuild"  # meta: add the ended auctions up again (kpis)


@step(18, "the listing time of each auction and the chance an unknown one sold"
          " (quant review, exact expiry clock)")
def _v18(conn: sqlite3.Connection) -> None:
    from bisect import bisect_left

    from . import saleclock
    have = _columns(conn, "auctions")
    for name, kind in (("listed_h", "INTEGER"), ("posted_after", "INTEGER"),
                       ("p_sold", "REAL")):
        if name not in have:
            conn.execute(f"ALTER TABLE auctions ADD COLUMN {name} {kind}")
    pictures: dict = {}
    for region, house, taken in conn.execute(
            "SELECT region, house_id, taken_at FROM snapshots ORDER BY 1, 2, 3"):
        pictures.setdefault((region, house), []).append(taken)
    rows = []
    for region, house, auction, first, last, ended in conn.execute(
            "SELECT region, house_id, auction_id, first_seen, last_seen, ended_at FROM auctions"
            " WHERE outcome = 'unknown' AND ended_at IS NOT NULL").fetchall():
        times = pictures.get((region, house)) or []
        i = bisect_left(times, first)
        before = times[i - 1] if i > 0 else None
        hours = saleclock.listed_hours_from_life(first, ended)
        if before is not None and first - before > saleclock.MAX_POST_GAP_H * 3600:
            before = None
        p = saleclock.p_sold(before, first, hours, last, ended)
        rows.append((hours, before, p, region, house, auction))
    conn.executemany("UPDATE auctions SET listed_h=?, posted_after=?, p_sold=?"
                     " WHERE region=? AND house_id=? AND auction_id=?", rows)
    conn.execute("INSERT OR REPLACE INTO meta VALUES (?, '1')", (REBUILD_ROLLUPS_KEY,))


@step(19, "repair your sales read from the mailbox (commodity prices, mails counted twice)"
          " and look for their API auctions again (sale check)")
def _v19(conn: sqlite3.Connection) -> None:
    """Scanner addons before 1.7.0 recorded a mail again once its gold or items
    were taken, and the app read the price of a commodity sale from the
    invoice's buyout field, which holds the unit count on WoW Forever. The
    invoice's bid is in the mail key: prices are read again from it, the
    second reads go to my_mail_skipped, and the sales get their API auction
    with the wider window of ingame._mail_auction."""
    from . import ingame

    rows = conn.execute(
        "SELECT rowid, region, character, mail_key, outcome, quantity, gross, cut, net,"
        " imported_at FROM my_auction_results").fetchall()
    fixes = []
    for rowid, _region, _char, key, outcome, qty, gross, cut, net, _imp in rows:
        fields = ingame.mail_key_fields(key)
        if outcome != "sold" or not fields or not fields["bid"] or fields["bid"] == gross:
            continue
        bid = fields["bid"]
        fixes.append((bid, int(round(bid / qty)) if qty else None,
                      bid - cut if cut is not None else net, rowid))
    conn.executemany("UPDATE my_auction_results SET gross=?, unit_price=?, net=?,"
                     " auction_id=NULL WHERE rowid=?", fixes)
    # second reads: each paired with one first read of the same mail close in time
    groups: dict = {}
    for rowid, region, char, key, _o, _q, _g, _c, _n, imported in rows:
        fields = ingame.mail_key_fields(key)
        ident = ingame.mail_identity(fields)
        if ident is not None:
            groups.setdefault((region, (char or "").lower(), ident), []).append(
                (int(key.partition(":")[0]), ingame.mail_taken(fields), rowid, region, char,
                 key, imported))
    gone = []
    for items in groups.values():
        firsts = [i for i in items if not i[1]]
        used: set = set()
        for second in sorted((i for i in items if i[1]), key=lambda i: i[0]):
            pick = min((f for f in firsts if f[2] not in used
                        and abs(f[0] - second[0]) <= ingame.SAME_MAIL_SECONDS),
                       key=lambda f: abs(f[0] - second[0]), default=None)
            if pick is not None:
                used.add(pick[2])
                gone.append(second)
    conn.executemany("INSERT OR IGNORE INTO my_mail_skipped (region, character, mail_key,"
                     " imported_at) VALUES (?,?,?,?)", [(g[3], g[4], g[5], g[6]) for g in gone])
    conn.executemany("DELETE FROM my_auction_results WHERE rowid=?", [(g[2],) for g in gone])
    for (region,) in conn.execute("SELECT DISTINCT region FROM my_auction_results").fetchall():
        try:
            ingame.match_mails(conn, region, 0, in_tx=True)
        except sqlite3.OperationalError as exc:  # no auctions index yet (old layout)
            log.warning("Sales not matched with the API: %s", exc)


@step(21, "record how sure the auction id of each of your posts is")
def _v21(conn: sqlite3.Connection) -> None:
    """PR 4 (finding A5-04, review P1-11): Price Broker Forever before 2.6.0
    gave the id of a created auction to the NEWEST post waiting for one, so
    two different posts made within a minute could swap ids. Only columns are
    added (id_match, seq, collided; my_post_collisions comes with the schema):
    nothing is deleted, and no stored value changes. The old ids are marked
    'lifo' (near another post: not sure) or 'legacy' (ownresults.classify_ids);
    the app pairs the unsure ones with their mail by time, units and price."""
    from .ownresults import classify_ids

    columns = _columns(conn, "my_posts")
    for name in ("id_match TEXT", "seq INTEGER", "collided INTEGER"):
        if name.split()[0] not in columns:
            conn.execute(f"ALTER TABLE my_posts ADD COLUMN {name}")
    classify_ids(conn)


MY_POSTS_V22 = """
CREATE TABLE {schema}.my_posts_v22 (
    region      TEXT NOT NULL,
    character   TEXT NOT NULL,
    posted_at   INTEGER NOT NULL,
    item_id     INTEGER NOT NULL,
    suffix      TEXT NOT NULL DEFAULT '',
    name        TEXT,
    quantity    INTEGER NOT NULL,
    unit_price  INTEGER NOT NULL,
    duration_h  INTEGER,
    deposit     INTEGER,
    suggested   INTEGER,
    market      TEXT,
    realm       TEXT,
    imported_at INTEGER NOT NULL,
    lowest      INTEGER,
    others      INTEGER,
    ah_state    TEXT,
    app_price   INTEGER,
    sell_within INTEGER,
    price_mode  TEXT,
    commodity   INTEGER,
    auction_id  INTEGER,
    id_match    TEXT,
    seq         INTEGER,
    collided    INTEGER,
    ident       TEXT NOT NULL DEFAULT 'n.0',
    PRIMARY KEY (region, character, posted_at, item_id, quantity, unit_price, ident)
) WITHOUT ROWID"""


@step(22, "give each of your posts its own identity and keep the posts that shared"
          " a second with another one")
def _v22(conn: sqlite3.Connection) -> None:
    """PR 5 (Measurement Integrity): my_posts was keyed by character, second,
    item, units and unit price, so two posts sharing those kept one row (PR 4
    saved the others whole in my_post_collisions). The table is copied into
    one keyed by those and an ident (ownresults._ident); every row is copied
    unchanged (the copy is counted before the old table is dropped), then
    every collision that is a post of its own is added as a post from its
    saved fields and marked reconciled. A collision that could be any of
    several posts (identity uncertain) stays evidence only. No row of
    my_post_collisions is deleted. reconcile_collisions tells what it did."""
    from .dbfiles import schema_of

    schema = schema_of(conn, "my_posts")
    columns = _columns(conn, "my_posts")
    if "ident" not in columns:
        for name in ("id_match TEXT", "seq INTEGER", "collided INTEGER"):
            if name.split()[0] not in columns:
                conn.execute(f"ALTER TABLE {schema}.my_posts ADD COLUMN {name}")
        names = ", ".join(c for c in V22_COLUMNS)
        before = conn.execute("SELECT COUNT(*) FROM my_posts").fetchone()[0]
        conn.execute(f"DROP TABLE IF EXISTS {schema}.my_posts_v22")
        conn.execute(MY_POSTS_V22.format(schema=schema))
        conn.execute(f"INSERT INTO {schema}.my_posts_v22 ({names}, ident) SELECT {names},"
                     " CASE WHEN seq IS NOT NULL THEN 's' || seq || '.0' ELSE 'n.0' END"
                     f" FROM {schema}.my_posts")
        after = conn.execute(f"SELECT COUNT(*) FROM {schema}.my_posts_v22").fetchone()[0]
        if after != before:
            raise RuntimeError(f"my_posts copy has {after} rows, not {before}: nothing changed")
        conn.execute(f"DROP TABLE {schema}.my_posts")
        conn.execute(f"ALTER TABLE {schema}.my_posts_v22 RENAME TO my_posts")
    if "buy_for" not in _columns(conn, "my_buys"):     # PR 5 (A4-17): what a purchase was for
        conn.execute(f"ALTER TABLE {schema_of(conn, 'my_buys')}.my_buys ADD COLUMN buy_for TEXT")
    if "reconciled" not in _columns(conn, "my_post_collisions"):
        conn.execute(f"ALTER TABLE {schema_of(conn, 'my_post_collisions')}.my_post_collisions"
                     " ADD COLUMN reconciled INTEGER")
    # review P0-14: the import of an in-game scan apart from the game's status.
    # Before PR 5 a scan was imported whole or not at all (any bad row rejected
    # the file): a scan with rows is complete, one without is summary only.
    scans = _columns(conn, "addon_scans")
    if scans:
        schema = schema_of(conn, "addon_scans")
        for name in ("import_state TEXT", "rows_expected INTEGER", "rows_rejected INTEGER"):
            if name.split()[0] not in scans:
                conn.execute(f"ALTER TABLE {schema}.addon_scans ADD COLUMN {name}")
        conn.execute(f"UPDATE {schema}.addon_scans SET import_state = CASE WHEN rows_stored > 0"
                     " THEN 'complete' ELSE 'summary' END, rows_expected = CASE WHEN"
                     " rows_stored > 0 THEN rows_stored END, rows_rejected = 0"
                     " WHERE import_state IS NULL")
    from .ownresults import reconcile_collisions
    report = reconcile_collisions(conn)
    # kept for the record (Database management / audit): what the step did
    import json
    conn.execute("INSERT OR REPLACE INTO meta VALUES ('posts_v22_report', ?)",
                 (json.dumps(report),))
    log.info("Posts: %s", report)


@step(23, "add the decision journal (what you were advised and what you did at each post)")
def _v23(conn: sqlite3.Connection) -> None:
    """PR 6 (Decision Journal MVP, docs/audit/06 and 15): additive only. The
    tables dj_install, dj_opportunity, dj_decision, dj_execution,
    dj_conflict, dj_outcome and dj_gap (addon.db) and kpi_market_runs
    (stats.db) come with the schema (created if missing); my_posts gains two
    nullable columns, decision_id and journal. No existing row is changed or
    deleted (the row count of my_posts is checked)."""
    from .dbfiles import schema_of

    columns = _columns(conn, "my_posts")
    before = conn.execute("SELECT COUNT(*) FROM my_posts").fetchone()[0]
    for name in ("decision_id TEXT", "journal INTEGER"):
        if name.split()[0] not in columns:
            conn.execute(f"ALTER TABLE {schema_of(conn, 'my_posts')}.my_posts ADD COLUMN {name}")
    after = conn.execute("SELECT COUNT(*) FROM my_posts").fetchone()[0]
    if after != before:
        raise RuntimeError(f"my_posts has {after} rows, not {before}: nothing changed")


DJ24_DECISION = ("evidence TEXT", "method TEXT", "opp_units_open INTEGER", "opp_units INTEGER",
                 "opp_units_added INTEGER", "opp_units_gone INTEGER", "prev_opportunity_id TEXT",
                 "opp_last_seen INTEGER", "opp_units_returned INTEGER", "continuity TEXT",
                 "exec_compatible INTEGER")
DJ24_OPPORTUNITY = ("prev_id TEXT", "state TEXT", "close_decision_id TEXT", "close_evidence TEXT",
                    "last_seen INTEGER", "rec_kind TEXT", "units_open INTEGER", "units INTEGER",
                    "units_added INTEGER", "units_gone INTEGER", "snapshot_at INTEGER",
                    "units_returned INTEGER", "snapshot_conflict INTEGER")


@step(24, "record every opportunity you look at to its end (posted, sold to a vendor,"
          " disenchanted, held or unresolved)")
def _v24(conn: sqlite3.Connection) -> None:
    """PR 8 (Decision Journal full coverage, docs/audit/18): additive only.
    dj_decision and dj_opportunity gain nullable columns (the evidence class,
    the method and the opportunity's units; the lifecycle state). Decisions
    of version 1 are explicit posts: evidence 'explicit', method 'post'.
    Opportunities stored before are 'closed' when a post closed them, else
    'open'. Every decision's raw record and every other column are kept (row
    counts checked)."""
    from .dbfiles import schema_of

    counts = {}
    for table, columns in (("dj_decision", DJ24_DECISION), ("dj_opportunity", DJ24_OPPORTUNITY)):
        have = _columns(conn, table)
        if not have:
            continue        # no journal tables (they come with the schema)
        counts[table] = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        for name in columns:
            if name.split()[0] not in have:
                conn.execute(f"ALTER TABLE {schema_of(conn, table)}.{table} ADD COLUMN {name}")
    if "dj_decision" in counts:
        conn.execute("UPDATE dj_decision SET evidence = 'explicit', method = 'post' WHERE"
                     " journal_version = 1 AND evidence IS NULL")
    if "dj_opportunity" in counts:
        conn.execute("UPDATE dj_opportunity SET state = CASE WHEN closed_at IS NULL THEN 'open'"
                     " ELSE 'closed' END WHERE state IS NULL")
    for table, before in counts.items():
        after = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        if after != before:
            raise RuntimeError(f"{table} has {after} rows, not {before}: nothing changed")


DJ25_OUTCOME = ("expired_qty INTEGER", "cancelled_qty INTEGER", "pending_qty INTEGER",
                "unresolved_qty INTEGER", "deposit_returned INTEGER", "links TEXT",
                "policy_version TEXT", "inputs_hash TEXT", "validation TEXT", "state TEXT",
                "cutoff INTEGER", "exec_status_at TEXT")


@step(25, "reconcile your posts with your mails once, and keep every outcome's versions")
def _v25(conn: sqlite3.Connection) -> None:
    """PR 9 (outcomes and accounting, docs/audit/19): additive only.
    mail_reconciliation, post_outcome and outcome_runs (addon.db) come with
    the schema; dj_outcome (empty until now) gains nullable columns. No
    existing row is changed or deleted (row counts checked)."""
    from .dbfiles import schema_of

    have = _columns(conn, "dj_outcome")
    if not have:
        return
    before = conn.execute("SELECT COUNT(*) FROM dj_outcome").fetchone()[0]
    for name in DJ25_OUTCOME:
        if name.split()[0] not in have:
            conn.execute(f"ALTER TABLE {schema_of(conn, 'dj_outcome')}.dj_outcome"
                         f" ADD COLUMN {name}")
    after = conn.execute("SELECT COUNT(*) FROM dj_outcome").fetchone()[0]
    if after != before:
        raise RuntimeError(f"dj_outcome has {after} rows, not {before}: nothing changed")


@step(26, "keep a record of auctions listed again after they had ended (off by default)")
def _v26(conn: sqlite3.Connection) -> None:
    """PR 10B (A2-01, docs/audit/21): additive only. auction_reopenings
    comes with the schema (history.db) and stays empty while
    history.REAPPEAR_FIX is off; no existing row is changed. One meta key
    says whether the retention boundary is known from now on (review
    P0-55b): a database with no auction yet records every prune, an older
    one may have been pruned before without a record (unknown)."""
    from .history import PRUNE_TRACKED_KEY
    conn.execute("SELECT COUNT(*) FROM auction_reopenings").fetchone()
    empty = conn.execute("SELECT 1 FROM auctions LIMIT 1").fetchone() is None
    conn.execute("INSERT OR IGNORE INTO meta VALUES (?, ?)",
                 (PRUNE_TRACKED_KEY, "1" if empty else "0"))


@step(27, "keep the addon's test traces as evidence and the earlier in-game test results")
def _v27(conn: sqlite3.Connection) -> None:
    """10G.2-A (docs/audit/27 §17.2, §17.7): additive only. ev_trace,
    ev_trace_import, ev_trace_conflict and test_result_hist (addon.db) come
    with the schema; the earlier in-game results are stored once as
    historical evidence (testhistory.py). No existing row is changed."""
    from . import testhistory
    testhistory.seed(conn)


@step(28, "keep the evidence of the guided Test Center and the test sessions you prepare")
def _v28(conn: sqlite3.Connection) -> None:
    """10G.2-B (docs/audit/30): additive only. tc_event, tc_run, tc_run_rev, tc_def,
    tc_conflict, tc_rejected, tc_file_state and tc_plan (addon.db) come with
    the schema and start empty. No existing row is changed."""
    conn.execute("SELECT COUNT(*) FROM tc_event").fetchone()


@step(29, "keep the evidence packages of test runs and the reviews and acceptances of them")
def _v29(conn: sqlite3.Connection) -> None:
    """10G.2-C (docs/audit/32): additive only. tc_package, tc_review and
    tc_acceptance (addon.db) come with the schema and start empty. No
    existing row is changed."""
    conn.execute("SELECT COUNT(*) FROM tc_package").fetchone()


@step(30, "keep the history of the evidence imports and of the receipts sent to the game")
def _v30(conn: sqlite3.Connection) -> None:
    """10G.2-D (docs/audit/33): additive only. sync_import_log and
    sync_publish_log (addon.db) come with the schema and start empty. No
    existing row is changed."""
    conn.execute("SELECT COUNT(*) FROM sync_publish_log").fetchone()


@step(31, "keep the mails of the auctions you won as evidence of your purchases")
def _v31(conn: sqlite3.Connection) -> None:
    """10G.4-B (docs/audit/42): additive only. my_won_mails (addon.db) comes
    with the schema and starts empty; the next in-game import reads the won
    mails still in the Scanner's file and the kept copies once
    (wonmails.recover). No existing row is changed: no purchase, budget,
    limit or price."""
    conn.execute("SELECT COUNT(*) FROM my_won_mails").fetchone()


@step(32, "let an item of the sell queue you already posted be queued again")
def _v32(conn: sqlite3.Connection) -> None:
    """Report 45, PR A1 (E2): additive only. my_sell_queue (addon.db) gains
    the nullable column armed_at: when an entry already posted was added
    again (NULL = added_at, so every existing entry counts its posts as
    before). No row is changed or deleted; the stored prices are kept
    (PO decision 9: kept, not sent)."""
    from .dbfiles import schema_of

    if "armed_at" not in _columns(conn, "my_sell_queue"):
        before = conn.execute("SELECT COUNT(*) FROM my_sell_queue").fetchone()[0]
        conn.execute(f"ALTER TABLE {schema_of(conn, 'my_sell_queue')}.my_sell_queue"
                     " ADD COLUMN armed_at INTEGER")
        after = conn.execute("SELECT COUNT(*) FROM my_sell_queue").fetchone()[0]
        if after != before:
            raise RuntimeError(f"my_sell_queue has {after} rows, not {before}: nothing changed")


@step(33, "remember which auction scan the statistics of each market were computed from")
def _v33(conn: sqlite3.Connection) -> None:
    """Report 45 F9 (PR A0): additive only. item_kpis (stats.db) gains the
    nullable column snapshot_at, the newest scan the statistics run read for
    the market. Rows computed before stay NULL (unknown): their scan is not
    guessed from the database (a later scan would make old figures look
    fresh); the next statistics run fills it. No row is changed or deleted
    (row count checked)."""
    from .dbfiles import schema_of

    have = _columns(conn, "item_kpis")
    if not have or "snapshot_at" in have:
        return
    before = conn.execute("SELECT COUNT(*) FROM item_kpis").fetchone()[0]
    conn.execute(f"ALTER TABLE {schema_of(conn, 'item_kpis')}.item_kpis"
                 " ADD COLUMN snapshot_at INTEGER")
    after = conn.execute("SELECT COUNT(*) FROM item_kpis").fetchone()[0]
    if after != before:
        raise RuntimeError(f"item_kpis has {after} rows, not {before}: nothing changed")


@step(34, "count the changes of the lists sent to Price Broker Forever")
def _v34(conn: sqlite3.Connection) -> None:
    """Report 45 C1: additive only. list_sync (addon.db) comes with the schema;
    this step adds its keys and the triggers that raise lists_rev with every
    change of the sell queue, buy list, exclusions, craft list, craft buyers
    and test session (listsync.ensure_schema, also run at every start). No
    list row is changed or deleted."""
    from . import listsync

    conn.execute("SELECT COUNT(*) FROM list_sync").fetchone()
    listsync.ensure_schema(conn)


@step(35, "store each purchase of the Buy tab once by its id and each buy list entry's intent")
def _v35(conn: sqlite3.Connection) -> None:
    """Report 45 B2a: additive only. my_buys (addon.db) gains buy_uid,
    intent_id, auto, sent_at and total (NULL for every purchase imported before: they
    keep their old key), with a unique index on (region, buy_uid) for the
    rows that have one; the old key (ix_my_buys_key) stays on every row, so
    an older app still opens the database (R-07), and two purchases with ids
    that would share it are stored one second apart. my_shopping gains intent_id (NULL for
    the entries already on the list: the addon keeps counting them as one
    intent per item; no id is invented). auto_spend_state and buy_audit come
    with the schema. No row is changed or deleted (row counts checked)."""
    from . import autospend
    from .dbfiles import schema_of

    for table, cols in (("my_buys", (("buy_uid", "TEXT"), ("intent_id", "TEXT"),
                                     ("auto", "INTEGER"), ("sent_at", "INTEGER"),
                                     ("total", "INTEGER"))),
                        ("my_shopping", (("intent_id", "TEXT"),))):
        have = _columns(conn, table)
        if not have:
            continue
        before = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        for name, kind in cols:
            if name not in have:
                conn.execute(f"ALTER TABLE {schema_of(conn, table)}.{table}"
                             f" ADD COLUMN {name} {kind}")
        after = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        if after != before:
            raise RuntimeError(f"{table} has {after} rows, not {before}: nothing changed")
    autospend.ensure_schema(conn)


V22_COLUMNS = ("region", "character", "posted_at", "item_id", "suffix", "name", "quantity",
               "unit_price", "duration_h", "deposit", "suggested", "market", "realm",
               "imported_at", "lowest", "others", "ah_state", "app_price", "sell_within",
               "price_mode", "commodity", "auction_id", "id_match", "seq", "collided")


@step(20, "find the item of your sales of items with a random suffix (\"of the Eagle\")"
          " that the game mailed without the item's link")
def _v20(conn: sqlite3.Connection) -> None:
    """The game sends many sale mails of items with a random suffix without
    the item's link: no item id, and the name ("Field Plate Girdle of the
    Gorilla") is no item's base name, so those sales were missing from your
    results. Each result now keeps its suffix, and the item is read again
    from the name (ingame.mail_item)."""
    from . import ingame
    from .dbtx import mark_own_results

    if "suffix" not in _columns(conn, "my_auction_results"):
        conn.execute("ALTER TABLE my_auction_results ADD COLUMN suffix TEXT NOT NULL DEFAULT ''")
    fixes = []
    for rowid, item_id, name in conn.execute(
            "SELECT rowid, item_id, item_name FROM my_auction_results"
            " WHERE item_id IS NULL OR item_name LIKE '% of %'").fetchall():
        new_id, suffix = ingame.mail_item(conn, item_id, name)
        if new_id != item_id or suffix:
            fixes.append((new_id, suffix, rowid))
    conn.executemany("UPDATE my_auction_results SET item_id=?, suffix=? WHERE rowid=?", fixes)
    if fixes:
        mark_own_results(conn, len(fixes))
    for (region,) in conn.execute("SELECT DISTINCT region FROM my_auction_results").fetchall():
        try:
            ingame.match_mails(conn, region, 0, in_tx=True)
        except sqlite3.OperationalError as exc:  # no auctions index yet (old layout)
            log.warning("Sales not matched with the API: %s", exc)
