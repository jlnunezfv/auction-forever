"""The addon import job: the in-game scanner file and the Price Broker file.

It runs in its own process (background.JobProcess) every few minutes, and
after each saved download (to match the in-game scans with the new API
data). It does not wait for the downloads or the statistics: reading and
parsing the files (the heavy part) needs no database lock, and its writes
are short transactions that take their turn with the other writers.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from pathlib import Path

from .background import Cancelled

log = logging.getLogger(__name__)


@dataclass
class AddonResult:
    check: object = None   # ingame.CheckResult
    broker_line: str = ""  # a line for the Log when the Price Broker file was read
    own_results: int = 0   # new results of your own auctions waiting for a recalibration
    tsm_line: str = ""     # a line for the Log when TradeSkillMaster's tables were read
    note_line: str = ""    # a line for the Log when the scanner's import note was written


def run(progress, cancelled, addons_path: str, saved_path: str, data_dir: str,
        db_path: str, region: str, analysis: dict | None = None,
        tsm_path: str = "", free_imported: bool = True) -> AddonResult:
    from . import ingame, ownresults, preview, tuning

    if preview.active():   # N-05: no in-game import in preview (the window never asks)
        log.info("In-game import: %s", preview.DISABLED)
        return AddonResult()
    tuning.apply(analysis)
    result = AddonResult()

    def step(text: str) -> None:
        progress(text)
        if cancelled():
            raise Cancelled("addon import stopped")

    step("looking for a new addon file")
    result.check = ingame.check(addons_path, Path(data_dir), Path(db_path), region,
                                saved_path=saved_path, log_step=step)
    step("telling the scanner addon what was imported")
    try:
        from . import scanner_note
        from .history import HistoryDB
        hdb = HistoryDB(Path(db_path))
        try:
            result.note_line = scanner_note.write(hdb.conn, region, addons_path, saved_path,
                                                  prune=free_imported)
        finally:
            hdb.close()
    except Exception as exc:  # never stop the in-game check for it
        log.warning("The scanner's import note could not be written: %s", exc)
    step("reading the Price Broker Forever file")
    try:
        result.broker_line = ownresults.check(addons_path, saved_path, Path(db_path), region)
    except Exception as exc:  # never stop the in-game check for it
        log.warning("Price Broker file could not be read: %s", exc)
        result.broker_line = f"Price Broker file could not be read: {exc}"
    step("reconciling your posts with your mails")
    try:
        from . import outcomes
        from .history import HistoryDB, write_tx
        hdb = HistoryDB(Path(db_path))
        try:
            started = time.monotonic()
            # reads only: the write lock is taken just to append the versions (doc 19 §10)
            pl = outcomes.plan(hdb.conn, region)
            planned = time.monotonic()
            with write_tx(hdb.conn):
                # posts, mails, journal fields and stored versions all as planned
                if outcomes.guard(hdb.conn, region) != pl.guard:
                    pl = outcomes.plan(hdb.conn, region)    # changed meanwhile: inside the lock
                counts = outcomes.write(hdb.conn, pl)
            done = time.monotonic()
            log.info("Outcomes (PR 9): %s; %.2f s reading, %.2f s holding the write lock",
                     counts, planned - started, done - planned)
        finally:
            hdb.close()
    except Exception as exc:  # never stop the in-game check for it
        log.warning("Posts and mails could not be reconciled: %s", exc)
    step("reading the TradeSkillMaster tables")
    try:
        from . import tsm_data
        from .history import HistoryDB
        hdb = HistoryDB(Path(db_path))
        try:
            result.tsm_line = tsm_data.refresh(hdb.conn, addons_path, tsm_path)
        finally:
            hdb.close()
    except Exception as exc:  # never stop the in-game check for it
        log.warning("TradeSkillMaster tables could not be read: %s", exc)
    from . import dbfiles
    from .history import own_results_new
    try:
        conn = dbfiles.connect_ro(db_path)
        try:
            result.own_results = own_results_new(conn)
        finally:
            conn.close()
    except Exception:  # no database yet
        pass
    return result
