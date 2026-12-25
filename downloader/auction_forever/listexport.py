"""The window's export of Data.lua for Price Broker Forever, without UI (UX N-06).

Before N-06 this lived in the Settings page (gui/page_settings.py,
SettingsPage._export_job). It moved here unchanged so that no page depends
on another page to export (plan 25 §1.3); the Settings page keeps
send_broker_prices / export_now / _export_job as thin wrappers, and every
caller (the Send buttons, the list synchronisation of listsync.py through
gui/core._send_lists, Quit through Shared.quit_check) keeps working as it was.

export_job() builds the job on the caller's thread (the window's): it checks
the folder, then whether the database is still being prepared, then reads
the region, your auction house, the budget and the settings revision
(listsync.py), in that order. The job, work(report), runs where the caller
wants (a task thread, or the window's thread before quitting) and returns
(ok, text, kind); kind is one of listsync's WRITTEN, STALE, STALE_SETTINGS,
FAILED. A job that cannot start is a Refusal: (False, text, SETUP or BUSY)
plus the line the Settings page shows.

The statistics process exports with broker_export.export_after_download;
both end in broker_export.export, the one function that writes Data.lua.
No Qt here.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from . import broker_export, dbfiles, listsync

# The task the window shows while it prepares the database (gui/app.py):
# no export starts while it runs.
PREPARING_TASK = "Preparing the database"
BUSY_TEXT = ("the app is still preparing the database; the addon gets the data by"
             " itself when it finishes.")
BUSY_SHOWN = ("The app is still preparing the database (see the status bar): the selling"
              " statistics are being computed. The prices are sent to the addon by"
              " themselves when it finishes.")

Job = Callable[[Any], tuple]


@dataclass(frozen=True)
class Refusal:
    """An export that cannot start: result is (False, text, kind), shown the
    line for the Settings page."""
    result: tuple
    shown: str


def budget_of(prefs) -> int:
    """The budget of the budget picker (prefs "flip_budget"), in copper; 0
    when unset or unreadable. Every export of the window keeps it (report 45 F3)."""
    try:
        return int(prefs["flip_budget"] or 0)
    except (KeyError, TypeError, ValueError):
        return 0


def export_job(folder: Path | None, db_path: Path, prefs,
               busy: Callable[[str], bool] = lambda _title: False,
               config: Callable[[], Any] | None = None, sync=None,
               journal_wait: float = broker_export.JOURNAL_WAIT_SECONDS) -> Job | Refusal:
    """The job for the current settings, or a Refusal when it cannot start.

    folder: the PriceBrokerForever_Data folder (broker_export.data_folder of
    the settings); busy(title): whether the window runs that task; config():
    the settings (their region; "eu" without them); prefs: "home_market" and
    "flip_budget"; sync: the window's ListSync, whose settings_rev is read
    here, on the caller's thread, before the export reads anything (None
    without one); journal_wait: the longest wait, in seconds, for the
    recommendation journal's own write on a busy database
    (broker_export.JOURNAL_WAIT_AT_QUIT_SECONDS for the export at quit)."""
    problem = broker_export.check_folder(folder)
    if problem:
        return Refusal((False, problem, listsync.SETUP), problem)
    if busy(PREPARING_TASK):
        return Refusal((False, BUSY_TEXT, listsync.BUSY), BUSY_SHOWN)
    region = config().region if config else "eu"
    home = prefs["home_market"]
    budget = budget_of(prefs)
    # read here, on the window's thread, before the export reads anything
    settings_rev = sync.settings_rev if sync is not None else None
    return work_for(Path(db_path), region, folder, home, budget, settings_rev,
                    journal_wait=journal_wait)


def work_for(db_path: Path, region: str, folder: Path | None, home: str, budget: int,
             settings_rev: int | None,
             journal_wait: float = broker_export.JOURNAL_WAIT_SECONDS) -> Job:
    """work(report) -> (ok, text, kind): one export with these inputs, on a
    read-only connection; the outcome is remembered for the Settings page
    (broker_export.save_status) unless a newer file was there."""

    def work(_report) -> tuple:
        try:
            conn = dbfiles.connect_ro(db_path, timeout=30)
            try:
                result = broker_export.export(conn, region, folder, home, budget=budget,
                                              settings_rev=settings_rev,
                                              journal_wait=journal_wait)
            finally:
                conn.close()
        except listsync.StaleExport as exc:   # not a failure: a newer file is there
            if exc.settings:
                return False, str(exc), listsync.STALE_SETTINGS
            return False, str(exc), listsync.STALE
        except (broker_export.ExportError, OSError, sqlite3.Error) as exc:
            broker_export.save_status(db_path.parent, None, str(exc))
            return False, str(exc), listsync.FAILED
        broker_export.save_status(db_path.parent, result)
        return True, result.text(), listsync.WRITTEN
    return work
