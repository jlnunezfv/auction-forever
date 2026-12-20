"""The statistics job: everything computed from the saved downloads.

It runs in its own process (background.JobProcess), independent of the
downloads and of the addon import. A download only saves its scans and
marks their hours as pending (history.mark_stats_pending, in the same
transaction as the scans); this job then:

1. combines the pending hours by market (unify_factions) and refreshes the
   latest totals: quick, incremental, each step one short transaction;
2. brings the rollups up to date (kpis.prepare_kpis): incremental, one short
   transaction per house;
3. computes the selling statistics, flips and calibration in a sandbox
   (sandbox.py): from one consistent picture of the database, without
   holding the write lock and without touching what the window reads;
4. publishes them in one short transaction, which also clears the pending
   hours it computed (hours a download marked meanwhile stay pending, and
   the job runs again);
5. sends the new prices to Price Broker Forever.

Stopped half way (cancel, quit, crash), nothing half computed is visible
and the pending hours are still there for the next run.
"""

from __future__ import annotations

import logging
import sqlite3
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from .background import Cancelled

log = logging.getLogger(__name__)

# -- settings (tuning.py, group "work") ----------------------------------------
RECALIBRATE_ON_OWN_RESULTS = True  # new results of your own auctions start a run


@dataclass
class StatsResult:
    ran: bool = False
    regions: list[str] = field(default_factory=list)
    hours: int = 0              # pending hours combined
    rows: int = 0               # statistics rows published
    seconds: float = 0.0
    more_pending: bool = False  # a download saved more meanwhile: run again
    own_results: int = 0        # new results of your own auctions calibrated with
    broker: str = ""            # what the Price Broker export said

    def text(self) -> str:
        if not self.ran:
            return "Statistics: nothing new to compute."
        text = (f"Statistics updated in {self.seconds:.0f} s: {self.rows:,} market rows"
                f" from {self.hours:,} new hour(s) of scans")
        if self.own_results:
            text += f", recalibrated with {self.own_results:,} new result(s) of your auctions"
        if self.more_pending:
            text += "; newer downloads are waiting, computing again"
        return text + "."


def run(progress, cancelled, db_path: str, cfg=None, base_dir: str | None = None,
        force: bool = False, analysis: dict | None = None,
        settings_rev: int | None = None) -> StatsResult:
    """The job (see the module text). progress(text, done, total) reports
    each step; cancelled() true stops it at the next step (Cancelled).
    settings_rev: the revision of the settings `cfg` holds (listsync.py),
    read before they were loaded and given with them; None: unknown, the
    oldest, so this run's export never replaces a Data.lua written with
    known settings. A Data.lua written meanwhile with newer settings is
    never replaced by this run's export."""
    from . import broker_export, kpis, listsync, sandbox, tuning
    from .history import OWN_RESULTS_KEY, HistoryDB, consume_stats_pending, own_results_new

    tuning.apply(analysis if analysis is not None else
                 (getattr(cfg, "analysis", None) if cfg is not None else None))
    # PR 5 (review P1-16): the settings this run computes with, read right after
    # they are applied. The run is its own process (background.JobProcess,
    # spawn): a change made in Settings meanwhile is applied in the window's
    # process only, so these globals do not change until the run ends.
    from . import kpisnapshot
    snapshot_run = kpisnapshot.begin_run()
    db_file = Path(db_path)
    started = time.monotonic()
    result = StatsResult()

    def check() -> None:
        if cancelled():
            raise Cancelled("statistics stopped")

    if not db_file.exists():
        return result
    db = HistoryDB(db_file)
    try:
        pending = db.stats_pending()
        # Your own auction house of each faction (in-game scans / Settings):
        # the other houses of the faction leave your market (homehouse.py).
        from . import homehouse
        try:
            for (house_region,) in db.conn.execute(
                    "SELECT DISTINCT region FROM houses").fetchall():
                homehouse.update(db, house_region,
                                 getattr(cfg, "home_houses", None)
                                 if house_region == getattr(cfg, "region", None) else None)
        except sqlite3.OperationalError as exc:
            log.warning("Your auction house could not be checked: %s", exc)
        markets_changed = bool(db.get_meta("markets_changed"))
        own = own_results_new(db.conn)
        if pending is None and not markets_changed and not force and not db.needs_kpis() \
                and not (own and RECALIBRATE_ON_OWN_RESULTS):
            return result
        result.own_results = own
        pending = pending or {"gen": 0, "hours": {}}
        result.ran = True
        regions = sorted(pending["hours"]) or [r[0] for r in db.conn.execute(
            "SELECT DISTINCT region FROM snapshots")]
        result.regions = regions
        result.hours = sum(len(h) for h in pending["hours"].values())

        # 1. Combine by market and the latest totals (quick, in place).
        progress("combining the new scans by auction house")
        if markets_changed:
            db.unify_factions()  # a house changed server type: everything again
        else:
            for region, hours in sorted(pending["hours"].items()):
                db.unify_factions(region, hours)
        for region in regions:
            db.refresh_latest_totals(region)
        check()

        # 2. Rollups (incremental, in place, one house at a time).
        region = regions[0] if len(regions) == 1 else None

        def step(done, total, text=None, prefix=""):
            progress(prefix + (text or "working"), done, total)
            check()

        kpis.prepare_kpis(db.conn, region, progress=lambda d, t, x=None: step(
            d, t, x, "preparing: "))

        # 3. The statistics, computed aside.
        progress("computing the selling statistics (aside)")
        data_dir = db_file.parent
        with sandbox.open_sandbox(db_file, data_dir / "work") as box:
            result.rows = kpis.compute_kpis(
                box, region, prepare=False, cancelled=cancelled,
                cache_dir=data_dir / "work" / "house-cache",
                progress=lambda d, t, x=None: step(d, t, x))
            check()
            progress("publishing the new statistics")
            left = {}

            def finish(conn) -> None:
                left["pending"] = consume_stats_pending(conn, pending)
                # calibrated with them; results imported meanwhile stay waiting
                conn.execute("DELETE FROM meta WHERE key=? AND value=?", (OWN_RESULTS_KEY,
                                                                          str(own)))
                conn.execute("INSERT OR REPLACE INTO meta VALUES ('kpis_v2_computed_at', ?)",
                             (str(int(datetime.now().timestamp())),))
                try:   # PR 5: the day's point-in-time picture of this run's markets
                    kpisnapshot.write(conn, run=snapshot_run)
                except sqlite3.OperationalError as exc:   # never blocks the statistics
                    log.warning("Daily snapshot not taken: %s", exc)
                try:   # PR 6 review P1-22: the run behind each market's figures
                    kpisnapshot.record_publication(conn, snapshot_run)
                except sqlite3.OperationalError as exc:   # never blocks the statistics
                    log.warning("Statistics run not recorded per market: %s", exc)

            sandbox.publish(box, db_file, before_commit=finish)
        # report 45 C1: the statistics revision (a counter, not the clock), raised
        # right after the publication, in addon.db's own short transaction (the
        # publication holds history.db and stats.db only). An export that reads
        # the new revision therefore reads the new statistics too.
        try:
            from .dbtx import addon_tx
            with addon_tx(db.conn):
                listsync.bump_stats(db.conn)
        except sqlite3.Error as exc:
            log.warning("The statistics revision was not raised: %s", exc)
        result.more_pending = left.get("pending") is not None

        # 5. Price Broker Forever reads the new prices.
        if cfg is not None:
            progress("sending prices to Price Broker Forever")
            try:
                broker_export.export_after_download(
                    db.conn, cfg, Path(base_dir) if base_dir else None, data_dir,
                    settings_rev=settings_rev)
            except Exception as exc:  # the statistics are saved anyway
                log.warning("Could not send the prices to Price Broker Forever: %s", exc)
                result.broker = str(exc)
    finally:
        db.close()
    result.seconds = time.monotonic() - started
    log.info(result.text())
    return result
