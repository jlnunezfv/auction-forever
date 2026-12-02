"""Downloads: the download running now (or the last one), house by house,
and the use of the Blizzard API."""

from __future__ import annotations

import time
from datetime import datetime

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QPushButton

from .. import fmt, perflog
from .. import progress as P
from ..ratelimit import BLIZZARD_PER_HOUR, BLIZZARD_PER_SECOND
from .page import Page
from .theme import colors
from .widgets import Card, Col, DataTable, card_row, label


def clock(ts: float | None) -> str:
    return datetime.fromtimestamp(ts).strftime("%H:%M:%S") if ts else ""


class DownloadsPage(Page):
    key = "downloads"
    title = "Download status"
    subtitle = ("The download running now, or the last one, house by house. To see the"
                " stored downloads and their auctions, open Auction browser.")

    def __init__(self, shared, parent=None):
        super().__init__(shared, parent)
        now = QPushButton("Download now", objectName="Primary")
        now.setToolTip("Ctrl+D")
        now.clicked.connect(lambda: shared.action("download"))
        self.head_right.addWidget(now)
        self.cards = {
            "state": Card("Download"),
            "houses": Card("Houses done"),
            "data": Card("Downloaded"),
            "api": Card("API requests, last hour", f"Blizzard allows {BLIZZARD_PER_SECOND} per"
                        f" second and {BLIZZARD_PER_HOUR:,} per hour"),
        }
        self.add(card_row(list(self.cards.values())))
        self.detail = label(muted=True, wrap=True)
        self.add(self.detail)
        self.table = DataTable("progress", [
            Col("order", "#", "num", width=40), Col("house_id", "House ID", "id"),
            Col("house", "Auction house", width=180), Col("faction", "Faction"),
            Col("stage", "Stage", width=170), Col("started", "Started"),
            Col("elapsed", "Elapsed", "dur"), Col("download", "Download time", "dur"),
            Col("bytes", "Data", "mb"), Col("auctions", "Auctions", "num"),
            Col("error", "Error", width=260),
        ], self.prefs)
        self.table.set_style(self._style)
        self.add(self.table, 1)
        self.houses = label(muted=True, wrap=True)
        self.add(self.houses)
        self.names = label(muted=True, wrap=True)
        self.add(self.names)
        self.perf = label(muted=True, wrap=True)
        self.perf.setToolTip("How long each background job took and how long it waited for"
                             " the database (data/work/job-runs.jsonl). Settings > Background"
                             " work: how many runs are kept.")
        self.add(self.perf)
        self.timer = QTimer(self, interval=1000)
        self.timer.timeout.connect(self.refresh_progress)

    def showEvent(self, event):
        self.timer.start()
        super().showEvent(event)

    def hideEvent(self, event):
        self.timer.stop()
        super().hideEvent(event)

    @staticmethod
    def _style(row):
        c = colors()
        tag = row.get("tag")
        if tag == "failed":
            return c["red_bg"], c["red"]
        if tag == "active":
            return c["orange_bg"], c["orange"]
        if tag == "done":
            return None, c["green"]
        return None, None

    def refresh(self) -> None:
        self.refresh_progress()
        usage = self.data.api_usage()
        last = "–" if usage.last_run is None else f"{usage.last_run:,}"
        self.cards["api"].set(f"{usage.last_hour:,}",
                              f"last download: {last}  ·  last 24 h: {usage.last_day:,}")
        known, change = self.data.house_status()
        text = ""
        if known:
            text = (f"Auction houses: {known} listed by the API at the last download (the list"
                    " is read again at every download).")
            if change and change.get("at", 0) > time.time() - 7 * 86400:
                parts = []
                if change.get("new"):
                    parts.append("NEW: " + "; ".join(change["new"]))
                if change.get("missing"):
                    parts.append("no longer listed: " + "; ".join(change["missing"]))
                text += f"  Change on {fmt.time_text(change['at'])}: " + "  ·  ".join(parts)
        self.houses.setText(text)
        seen, named, unknown, missing = self.data.name_status()
        text = ""
        if seen:
            text = f"Item names: {named:,} of {seen:,} loaded"
            text += (f", {missing:,} still to load (retried at every download)" if missing
                     else ", all loaded")
            if unknown:
                text += f", {unknown:,} unknown to Blizzard (retried weekly)"
            text += "."
        self.names.setText(text)
        self.perf.setText(perflog.summary_text(self.data.db_path.parent))

    def refresh_progress(self) -> None:
        get = self.shared.actions.get("progress")
        state = get() if get else None
        if state is None:
            self.cards["state"].set("Not started", "no download yet since the app started")
            self.cards["houses"].set("–")
            self.cards["data"].set("–")
            self.detail.setText("")
            self.table.set_rows([])
            return
        run, requests = state
        now = time.time()
        houses = run.houses
        done = sum(1 for h in houses if h.stage in P.FINAL)
        active = [h for h in houses if h.stage in (P.DOWNLOADING, P.COMMODITIES, P.SAVING)]
        failed = [h for h in houses if h.stage == P.FAILED]
        total_bytes = sum(h.bytes for h in houses)
        elapsed = ((run.finished or now) - run.started) if run.started else None
        if run.finished:
            self.cards["state"].set("Finished", f"at {clock(run.finished)}, took"
                                    f" {fmt.duration(elapsed)}", "red" if failed else "green")
        elif run.started:
            self.cards["state"].set("Running", f"{run.phase}  ·  {fmt.duration(elapsed)}",
                                    "orange")
        else:
            self.cards["state"].set("Waiting", run.phase)
        self.cards["houses"].set(f"{done} of {len(houses)}",
                                 f"{len(active)} now, {len(failed)} failed" if failed
                                 else f"{len(active)} downloading now")
        speed = f"{total_bytes / 1_000_000 / elapsed:,.1f} MB/s" if elapsed and total_bytes \
            else ""
        self.cards["data"].set(fmt.mb(total_bytes) or "0 MB",
                               f"{speed}  ·  {sum(h.auctions or 0 for h in houses):,} auctions")
        text = (f"Started {clock(run.started)}  ·  parallel downloads: {run.parallel}  ·  API"
                f" requests in this download: {requests:,}")
        if run.message:
            text += f"\nResult: {run.message}"
        self.detail.setText(text)
        rows = []
        for i, h in enumerate(houses, 1):
            if h.stage == P.FAILED:
                tag = "failed"
            elif h.stage in P.FINAL:
                tag = "done"
            elif h.started is not None:
                tag = "active"
            else:
                tag = ""
            rows.append({"order": i, "house_id": h.house_id, "house": h.name,
                         "faction": h.faction, "stage": h.stage, "started": clock(h.started),
                         "elapsed": h.elapsed(now), "download": h.download_seconds(),
                         "bytes": h.bytes, "auctions": h.auctions, "error": h.error,
                         "tag": tag})
        self.table.set_rows(rows, keep="house_id")

    def main_table(self):
        return self.table
