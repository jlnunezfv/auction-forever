"""Dashboard window (Tkinter, included with Python).

Top: the status of the downloader and buttons.
Middle: one row per scan (a house's data refresh) with its totals.
Bottom: the auctions of the selected scan: all listed, new, or disappeared,
filterable by auction id and item id, sortable by clicking a column header.
"""

from __future__ import annotations

import queue
import sqlite3
import textwrap
import threading
import time
import tkinter as tk
import webbrowser
from datetime import datetime
from pathlib import Path
from tkinter import messagebox, ttk
from typing import Callable

from . import progress as P
from . import wowhead
from .dashboard_data import (BOOK_HORIZONS, ITEM_KPI_COLUMNS, DashboardData, FactionScan,
                             Snapshot, sells_within,
                             format_money, parse_ids,
                             raw_auction, raw_file_path)
from .ratelimit import BLIZZARD_PER_HOUR, BLIZZARD_PER_SECOND
from .suffixes import full_name

ROW_LIMIT = 2000
# Values of the Result filter; "listed" = still on the auction house.
RESULT_FILTERS = ("all", "sold", "reposted", "cancelled", "expired", "unknown", "listed")
LATEST_DOWNLOADS = 3  # default X of the "Last X downloads" switch


def _time(ts: int | None) -> str:
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M") if ts else ""


def _item_name(name: str | None) -> str:
    if name is None:
        return "(name not loaded yet)"
    return name or "(unknown to Blizzard)"


def _num(value) -> str:
    return "" if value is None else f"{value:,}"


def _duration(seconds: float | None) -> str:
    """12.3 -> '12.3s', 83 -> '1m 23s', 3700 -> '1h 01m'."""
    if seconds is None:
        return ""
    if seconds < 60:
        return f"{seconds:.1f}s"
    seconds = int(round(seconds))
    if seconds < 3600:
        return f"{seconds // 60}m {seconds % 60:02d}s"
    return f"{seconds // 3600}h {seconds % 3600 // 60:02d}m"


def _mb(n: int) -> str:
    return f"{n / 1_000_000:,.1f} MB" if n else ""


def _pct(value: float | None, signed: bool = False) -> str:
    if value is None:
        return ""
    return f"{value * 100:+.0f}%" if signed else f"{value * 100:.0f}%"


def _local_hours(utc_hours: str | None) -> str:
    """UTC hours of the day ("18,19,20") -> local start times ("19h, 20h, 21h")."""
    if not utc_hours:
        return ""
    offset = datetime.now().astimezone().utcoffset()
    shift = int(offset.total_seconds() // 3600) if offset else 0
    hours = sorted((int(h) + shift) % 24 for h in utc_hours.split(",") if h.strip())
    return ", ".join(f"{h:02d}h" for h in hours)


def _trend(value: float | None) -> str:
    if value is None:
        return ""
    arrow = " ▲" if value > 0.15 else " ▼" if value < -0.15 else ""
    return _pct(value, signed=True) + arrow


def kpi_cells(k: dict) -> tuple:
    """Selling statistics (kpis.py) formatted like KPI_TREE_COLUMNS."""
    velocity = k.get("velocity_per_hour")
    days = k.get("days_of_supply")
    to_sell = k.get("median_hours_to_sell")
    below = k.get("units_below_max")
    ended = k.get("ended_auctions")
    return (
        format_money(k.get("max_price")), format_money(k.get("floor_price")),
        _pct(k.get("sell_prob_8h")), _pct(k.get("sell_prob_24h")), k.get("grade") or "",
        f"{velocity:,.1f}" if velocity else ("0" if velocity == 0 else ""),
        f"{days:,.2f}" if days is not None else ("no sales" if velocity == 0 else ""),
        _num(below) if below is not None else "",
        format_money(k.get("min_price_now")),
        _pct(k.get("price_vs_normal"), signed=True),
        format_money(k.get("p25")), format_money(k.get("p50")), format_money(k.get("p75")),
        format_money(k.get("p90")), _pct(k.get("cancel_share")),
        _trend(k.get("trend_3d_vs_14d")), _local_hours(k.get("best_hours_utc")),
        _duration(to_sell * 3600) if to_sell is not None else "",
        _num(ended) if ended is not None else "",
    )


KPI_TREE_COLUMNS = [
    ("max_price", "Max price", 120, "e"),
    ("floor_price", "Min price", 120, "e"),
    ("sell_prob_8h", "Sells in 8 h", 85, "e"),
    ("sell_prob_24h", "Sells in 24 h", 90, "e"),
    ("grade", "Confidence", 75, "center"),
    ("velocity_per_hour", "Sales / hour", 85, "e"),
    ("days_of_supply", "Days of stock", 95, "e"),
    ("units_below_max", "Units below max", 105, "e"),
    ("min_price_now", "Lowest now", 110, "e"),
    ("price_vs_normal", "Now vs usual", 90, "e"),
    ("p25", "Sale P25", 110, "e"),
    ("p50", "Sale P50", 110, "e"),
    ("p75", "Sale P75", 110, "e"),
    ("p90", "Sale P90", 110, "e"),
    ("cancel_share", "Cancelled", 75, "e"),
    ("trend_3d_vs_14d", "Trend 3d/14d", 95, "e"),
    ("best_hours_utc", "Best hours", 120, "center"),
    ("median_hours_to_sell", "Time to sell", 90, "e"),
    ("ended_auctions", "Sample", 70, "e"),
]


def _clock(ts: float | None) -> str:
    return datetime.fromtimestamp(ts).strftime("%H:%M:%S") if ts else ""


class SortableTree(ttk.Frame):
    """A Treeview with scrollbars whose headers can be clicked to sort."""

    def __init__(self, parent, columns: list[tuple[str, str, int, str]],
                 on_sort: Callable[[str, bool], None], height: int = 10):
        super().__init__(parent)
        self.keys = [c[0] for c in columns]
        self.titles = {c[0]: c[1] for c in columns}
        self.on_sort = on_sort
        self.sort_key: str | None = None
        self.descending = False
        self.tree = ttk.Treeview(self, columns=self.keys, show="headings", height=height,
                                 selectmode="browse")
        for key, title, width, anchor in columns:
            self.tree.heading(key, text=title, command=lambda k=key: self._clicked(k))
            self.tree.column(key, width=width, anchor=anchor, stretch=True)
        ys = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        xs = ttk.Scrollbar(self, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        ys.grid(row=0, column=1, sticky="ns")
        xs.grid(row=1, column=0, sticky="ew")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)

    def _clicked(self, key: str) -> None:
        if self.sort_key == key:
            self.descending = not self.descending
        else:
            self.sort_key, self.descending = key, False
        for k in self.keys:
            arrow = (" ▼" if self.descending else " ▲") if k == self.sort_key else ""
            self.tree.heading(k, text=self.titles[k] + arrow)
        self.on_sort(key, self.descending)

    def set_rows(self, rows: list[tuple]) -> None:
        """rows: (iid, values) or (iid, values, tags)."""
        selected = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        for row in rows:
            iid, values = row[0], row[1]
            tags = row[2] if len(row) > 2 else ()
            self.tree.insert("", "end", iid=iid, values=values, tags=tags)
        if selected and self.tree.exists(selected[0]):
            self.tree.selection_set(selected[0])


class ItemsWindow:
    """Separate window: one row per item with its totals."""

    def __init__(self, dashboard: "Dashboard"):
        self.dashboard = dashboard
        self.data = dashboard.data
        self.win = tk.Toplevel(dashboard.root)
        self.win.title("Auction Forever - Items")
        self.win.geometry("1400x700")
        self._sort = ("total_value", True)

        bar = ttk.Frame(self.win)
        bar.pack(fill="x", padx=8, pady=6)
        self.scope_var = tk.StringVar(value="selected")
        ttk.Radiobutton(bar, text="Selected scan", value="selected", variable=self.scope_var,
                        command=self.refresh).pack(side="left")
        ttk.Radiobutton(bar, text="All houses (latest scan of each)", value="all",
                        variable=self.scope_var, command=self.refresh).pack(side="left", padx=8)
        ttk.Radiobutton(bar, text="One faction:", value="faction",
                        variable=self.scope_var, command=self.refresh).pack(side="left")
        self.faction_var = tk.StringVar(value="alliance")
        faction_box = ttk.Combobox(bar, textvariable=self.faction_var, width=9,
                                   values=("alliance", "horde", "neutral"), state="readonly")
        faction_box.pack(side="left", padx=(2, 8))
        faction_box.bind("<<ComboboxSelected>>",
                         lambda _e: (self.scope_var.set("faction"), self.refresh()))
        ttk.Label(bar, text="  Item ID:").pack(side="left")
        self.id_filter = ttk.Entry(bar, width=12)
        self.id_filter.pack(side="left", padx=(2, 8))
        ttk.Label(bar, text="Item name:").pack(side="left")
        self.name_filter = ttk.Entry(bar, width=18)
        self.name_filter.pack(side="left", padx=(2, 8))
        for entry in (self.id_filter, self.name_filter):
            entry.bind("<Return>", lambda _e: self.refresh())
        ttk.Button(bar, text="Filter", command=self.refresh).pack(side="left")
        ttk.Button(bar, text="Clear", command=self._clear).pack(side="left", padx=4)
        self.split_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(bar, text="Split by modifier (of the Bear...)", variable=self.split_var,
                        command=self.refresh).pack(side="left", padx=8)

        self.scope_label = tk.StringVar()
        ttk.Label(self.win, textvariable=self.scope_label).pack(anchor="w", padx=8)
        ttk.Label(self.win, foreground="#555555", wraplength=1350, justify="left", text=(
            "Selling statistics of the last 14 days, recalculated after every saved download"
            " (cancellations left out). Max price: the most to ask so it sells within 8 h."
            " Min price: below it you sell cheaper than 3 of 4 buyers paid. Confidence: A ="
            " reliable, B = approximate, C = little data. Units below max: listed now below"
            " the max price. Now vs usual: lowest price now against its usual lowest price."
            " Best hours (with 7+ days of data) in your local time. With 'Split by modifier'"
            " each modifier has its own statistics.")).pack(anchor="w", padx=8)
        self.tree = SortableTree(self.win, [
            ("item_id", "Item ID", 80, "e"),
            ("item_name", "Item + modifier", 230, "w"),
            ("base_name", "Item", 170, "w"),
            ("wowhead_name", "Wowhead name", 170, "w"),
            ("suffix", "Modifier", 110, "w"),
            ("auctions", "Auctions", 90, "e"),
            ("quantity", "Total quantity", 110, "e"),
            ("total_value", "Total money", 170, "e"),
            ("min_price", "Lowest unit price", 150, "e"),
        ] + KPI_TREE_COLUMNS, self._sorted, height=20)
        self.tree.pack(fill="both", expand=True, padx=8, pady=6)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.refresh()

    def alive(self) -> bool:
        return bool(self.win.winfo_exists())

    def close(self) -> None:
        self.win.destroy()
        self.dashboard.items_window = None

    def _sorted(self, key: str, descending: bool) -> None:
        self._sort = (key, descending)
        self.refresh()

    def _clear(self) -> None:
        self.id_filter.delete(0, "end")
        self.name_filter.delete(0, "end")
        self.refresh()

    def refresh(self) -> None:
        snap = self.dashboard.selected
        if self.scope_var.get() == "selected":
            if snap is None:
                self.scope_label.set("Select a scan in the main window.")
                self.tree.set_rows([])
                return
            scope = f"{snap.house}, scan of {_time(snap.taken_at)}"
        elif self.scope_var.get() == "faction":
            snap = None
            faction = self.faction_var.get()
            scope = f"All {faction} houses together, latest scan of each"
        else:
            snap = None
            faction = None
            scope = "All houses, latest scan of each"
        if snap is not None:
            faction = None
        key, desc = self._sort
        rows, total = self.data.items(snap, item_ids=parse_ids(self.id_filter.get()),
                                      name=self.name_filter.get(), sort=key, descending=desc,
                                      by_suffix=self.split_var.get(), faction=faction)
        self.tree.set_rows([
            (f"{r[0]}|{r[6]}", (r[0], full_name(_item_name(r[1]), r[6]), _item_name(r[1]),
                                r[-1] or "", r[6] or "", _num(r[2]),
                                _num(r[3]), format_money(r[4]), format_money(r[5]),
                                *kpi_cells(dict(zip(ITEM_KPI_COLUMNS, r[7:-1])))))
            for r in rows])
        money = sum(r[4] or 0 for r in rows)
        shown = f"{len(rows):,} of {total:,}" if total > len(rows) else f"{total:,}"
        self.scope_label.set(f"{scope}   ·   {shown} items   ·   "
                             f"{sum(r[3] or 0 for r in rows):,} units   ·   "
                             f"{format_money(money)} (shown items)")


class DownloadStatusWindow:
    """Live state of the running (or last) download, refreshed twice a second."""

    REFRESH_MS = 500

    def __init__(self, dashboard: "Dashboard"):
        self.dashboard = dashboard
        self.win = tk.Toplevel(dashboard.root)
        self.win.title("Auction Forever - Download status")
        self.win.geometry("1100x520")
        self.summary_var = tk.StringVar()
        self.detail_var = tk.StringVar()
        ttk.Label(self.win, textvariable=self.summary_var,
                  font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=8, pady=(8, 0))
        ttk.Label(self.win, textvariable=self.detail_var, wraplength=1050,
                  justify="left").pack(anchor="w", padx=8, pady=(2, 6))
        self._sort = ("order", False)
        self.tree = SortableTree(self.win, [
            ("order", "#", 40, "e"),
            ("house_id", "House ID", 70, "e"),
            ("house", "Auction house", 170, "w"),
            ("faction", "Faction", 80, "w"),
            ("stage", "Stage", 190, "w"),
            ("started", "Started", 75, "w"),
            ("elapsed", "Elapsed", 75, "e"),
            ("download", "Download time", 95, "e"),
            ("bytes", "Downloaded", 95, "e"),
            ("auctions", "Auctions", 90, "e"),
            ("error", "Error", 260, "w"),
        ], self._sorted, height=16)
        self.tree.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        tree = self.tree.tree
        tree.tag_configure("active", background="#fff2cc")
        tree.tag_configure("done", foreground="#006100")
        tree.tag_configure("failed", background="#ffc7ce", foreground="#9c0006")
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self._job = None
        self.refresh()

    def alive(self) -> bool:
        return bool(self.win.winfo_exists())

    def close(self) -> None:
        if self._job:
            self.win.after_cancel(self._job)
        self.win.destroy()
        self.dashboard.status_window = None

    def _sorted(self, key: str, descending: bool) -> None:
        self._sort = (key, descending)
        self.refresh(reschedule=False)

    def refresh(self, reschedule: bool = True) -> None:
        get = self.dashboard.actions.get("progress")
        state = get() if get else None
        now = time.time()
        if state is None:
            self.summary_var.set("No download has started yet.")
            self.detail_var.set("")
            self.tree.set_rows([])
        else:
            self._show(*state, now)
        if reschedule:
            self._job = self.win.after(self.REFRESH_MS, self.refresh)

    def _show(self, run: P.RunProgress, requests: int, now: float) -> None:
        houses = run.houses
        done = sum(1 for h in houses if h.stage in P.FINAL)
        active = [h for h in houses if h.stage in (P.DOWNLOADING, P.COMMODITIES, P.SAVING)]
        failed = [h for h in houses if h.stage == P.FAILED]
        total_bytes = sum(h.bytes for h in houses)
        elapsed = ((run.finished or now) - run.started) if run.started else None
        if run.finished:
            head = f"Last download finished at {_clock(run.finished)}"
        else:
            head = f"Downloading  ·  {run.phase}"
        self.summary_var.set(f"{head}  ·  {done} of {len(houses)} houses done"
                             f"  ·  elapsed {_duration(elapsed)}")
        speed = ""
        if elapsed and total_bytes:
            speed = f" ({total_bytes / 1_000_000 / elapsed:,.1f} MB/s)"
        parts = [
            f"Started {_clock(run.started)}",
            f"parallel downloads: {run.parallel}",
            f"downloading now: {len(active)}",
            f"downloaded {_mb(total_bytes) or '0 MB'}{speed}",
            f"auctions: {sum(h.auctions or 0 for h in houses):,}",
            f"API requests in this download: {requests:,}",
        ]
        if failed:
            parts.append(f"failed houses: {len(failed)}")
        text = "  ·  ".join(parts)
        if run.message:
            text += f"\nResult: {run.message}"
        self.detail_var.set(text)

        rows = []
        for i, h in enumerate(houses, 1):
            values = {
                "order": i, "house_id": h.house_id, "house": h.name, "faction": h.faction,
                "stage": h.stage, "started": h.started, "elapsed": h.elapsed(now),
                "download": h.download_seconds(), "bytes": h.bytes,
                "auctions": h.auctions, "error": h.error,
            }
            if h.stage == P.FAILED:
                tag = "failed"
            elif h.stage in P.FINAL:
                tag = "done"
            elif h.started is not None:
                tag = "active"
            else:
                tag = ""
            rows.append((values, tag))
        key, desc = self._sort
        rows.sort(key=lambda r: (r[0][key] is not None,
                                 r[0][key] if r[0][key] is not None else 0), reverse=desc)
        self.tree.set_rows([
            (str(v["house_id"]), (v["order"], v["house_id"], v["house"], v["faction"],
                                  v["stage"], _clock(v["started"]), _duration(v["elapsed"]),
                                  _duration(v["download"]), _mb(v["bytes"]),
                                  _num(v["auctions"]), v["error"]), (tag,) if tag else ())
            for v, tag in rows])


TIME_LEFT_TEXT = {
    "SHORT": "SHORT (less than 30 minutes)",
    "MEDIUM": "MEDIUM (30 minutes to 2 hours)",
    "LONG": "LONG (2 to 12 hours)",
    "VERY_LONG": "VERY_LONG (12 to 48 hours)",
}

OUTCOME_TEXT = {
    "sold": "sold (it vanished well before it could have expired)",
    "reposted": "reposted (cancelled and posted again: not a sale)",
    "cancelled": "cancelled (it vanished while a cheaper listing stayed: not a sale)",
    "expired": "expired (it vanished when its time ran out)",
    "unknown": "unknown (it vanished close to its expiry: sold or expired)",
}


class BookWindow:
    """The order book of one item in one scan, the current auction in orange."""

    def __init__(self, dashboard: "Dashboard", region: str, house_id: int, item_id: int,
                 ts: int, auction_id: int, house: str):
        self.win = tk.Toplevel(dashboard.root)
        data = dashboard.data
        rows = data.book(region, house_id, item_id, ts)
        velocity = data.item_velocity(region, house_id, item_id)
        name = _item_name(rows[0][1]) if rows else f"item {item_id}"
        self.win.title(f"Auction Forever - Book of {name}, {house}, {_time(ts)}")
        self.win.geometry("1250x600")
        units = sum(r[3] for r in rows)
        if velocity:
            expected = "   ·   ".join(f"{label}: {velocity * hours:,.0f} units"
                                      for hours, label, _c in BOOK_HORIZONS)
            sales = (f"Expected sales ({velocity:,.1f} units per hour, from the selling"
                     f" statistics of this house): {expected}. Rows are shaded green by when"
                     " they are expected to be bought (darker = sooner).")
        else:
            sales = "No selling statistics for this item in this house yet."
        ttk.Label(self.win, text=(
            f"{name} (item {item_id}) in {house}, scan of {_time(ts)}: {len(rows):,} auctions,"
            f" {units:,} units, cheapest first. The auction you opened is in orange."
            " Cheaper units: units listed at a lower price (sold before this one)."
            " Units up to here: cheaper units plus this row.\n" + sales), wraplength=1200,
            justify="left").pack(anchor="w", padx=8, pady=(8, 0))
        self.tree = SortableTree(self.win, [
            ("auction_id", "Auction ID", 100, "e"),
            ("item_name", "Item + modifier", 210, "w"),
            ("wowhead_name", "Wowhead name", 150, "w"),
            ("suffix", "Modifier", 100, "w"),
            ("quantity", "Quantity", 70, "e"),
            ("unit_price", "Unit price", 130, "e"),
            ("total_value", "Total", 140, "e"),
            ("cheaper", "Cheaper units", 100, "e"),
            ("cumulative", "Units up to here", 110, "e"),
            ("sells", "Sells within", 100, "w"),
            ("time_left", "Time left", 90, "w"),
            ("first_seen", "First seen", 130, "w"),
            ("result", "Result", 80, "w"),
        ], self._sorted, height=20)
        self.tree.pack(fill="both", expand=True, padx=8, pady=6)
        for _hours, label, colour in BOOK_HORIZONS:
            self.tree.tree.tag_configure(label, background=colour)
        # Configured last, so it wins over the green bands.
        self.tree.tree.tag_configure("current", background="#ffb347", foreground="#000000")
        self.auction_id = auction_id
        self.rows = []
        cheaper = cumulative = 0
        price = None
        for r in rows:  # already cheapest first
            if r[4] != price:  # same price = not cheaper
                cheaper, price = cumulative, r[4]
            cumulative += r[3]
            self.rows.append({"auction_id": r[0], "item_name": full_name(_item_name(r[1]), r[2]),
                              "wowhead_name": r[10] or "", "suffix": r[2],
                              "quantity": r[3], "unit_price": r[4], "total_value": r[5],
                              "cheaper": cheaper, "cumulative": cumulative,
                              "sells": sells_within(cheaper, cumulative, velocity),
                              "time_left": r[6] or "", "first_seen": r[7], "result": r[9] or ""})
        self._show(self.rows)
        if self.tree.tree.exists(str(auction_id)):
            self.tree.tree.see(str(auction_id))
        self.win.lift()

    def _sorted(self, key: str, descending: bool) -> None:
        text = ("item_name", "wowhead_name", "suffix", "time_left", "result", "sells")
        self._show(sorted(self.rows, key=lambda r: (r[key] is None, r[key] or 0)
                          if key not in text else r[key], reverse=descending))

    def _tags(self, r: dict) -> tuple:
        if r["auction_id"] == self.auction_id:
            return ("current",)
        band = r["sells"].removeprefix("part in ")
        return (band,) if band in {label for _h, label, _c in BOOK_HORIZONS} else ()

    def _show(self, rows: list[dict]) -> None:
        self.tree.set_rows([
            (str(r["auction_id"]), (r["auction_id"], r["item_name"], r["wowhead_name"],
                                    r["suffix"], _num(r["quantity"]),
                                    format_money(r["unit_price"]),
                                    format_money(r["total_value"]), _num(r["cheaper"]),
                                    _num(r["cumulative"]), r["sells"], r["time_left"],
                                    _time(r["first_seen"]), r["result"]),
             self._tags(r))
            for r in rows])


class AuctionWindow:
    """Everything known about one auction: our database and the raw API data."""

    def __init__(self, dashboard: "Dashboard", snapshot: Snapshot, auction_id: int):
        self.dashboard = dashboard
        self.snapshot = snapshot
        self.auction_id = auction_id
        self.win = tk.Toplevel(dashboard.root)
        self.win.title(f"Auction Forever - Auction {auction_id}")
        self.win.geometry("840x680")
        self.tree = ttk.Treeview(self.win, columns=("value",), show="tree headings")
        self.tree.heading("#0", text="Field")
        self.tree.heading("value", text="Value")
        self.tree.column("#0", width=330, stretch=False)
        self.tree.column("value", width=470, stretch=True)
        ys = ttk.Scrollbar(self.win, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=ys.set)
        bar = ttk.Frame(self.win)
        bar.pack(side="bottom", fill="x", padx=8, pady=6)
        ttk.Button(bar, text="Copy all", command=self._copy).pack(side="left")
        self.book_button = ttk.Button(bar, text="Book (every auction of this item)",
                                      command=self.open_book, state="disabled")
        self.book_button.pack(side="left", padx=8)
        ttk.Button(bar, text="Open on Wowhead", command=self.open_wowhead).pack(side="left")
        ttk.Button(bar, text="Close", command=self.win.destroy).pack(side="right")
        ys.pack(side="right", fill="y", pady=8)
        self.auction: dict | None = None
        self.tree.pack(fill="both", expand=True, padx=(8, 0), pady=8)
        self.raw_node = None
        self.fill()

    def _lookup_wowhead(self, item_id: int, row: str) -> None:
        """Ask Wowhead for this one item's name in the background and keep it."""
        db_path = self.dashboard.data.db_path
        result: list[str] = []

        def work():
            try:
                name = wowhead.fetch_name(item_id)
                wowhead.save_name(db_path, item_id, name or wowhead.NOT_FOUND)
                text = name or "not found on Wowhead"
            except (OSError, sqlite3.Error) as exc:
                text = f"could not ask Wowhead ({exc}); it will try again next time"
            result.append(text)

        def poll():  # Tk is only touched from the main thread
            if not self.win.winfo_exists():
                return
            if not result:
                self.win.after(200, poll)
            elif self.tree.exists(row):
                self.tree.item(row, values=(result[0],))

        threading.Thread(target=work, daemon=True).start()
        self.win.after(200, poll)

    def open_wowhead(self) -> None:
        if self.auction is not None:
            webbrowser.open(wowhead.item_url(self.auction["item_id"]))

    def open_book(self) -> "BookWindow | None":
        a = self.auction
        if a is None:
            return None
        # The scan the auction was last listed in, up to this scan (an auction
        # that disappeared in this scan is shown in the book it was part of).
        ts = min(self.snapshot.taken_at, a["last_seen"])
        return BookWindow(self.dashboard, a["region"], a["house_id"], a["item_id"], ts,
                          a["auction_id"], self.snapshot.house)

    def _section(self, title: str):
        return self.tree.insert("", "end", text=title, open=True)

    def _add(self, parent, field: str, value) -> str:
        return self.tree.insert(parent, "end", text=field,
                                values=("" if value is None else str(value),))

    def fill(self) -> None:
        snap = self.snapshot
        info = self.dashboard.data.auction_detail(snap.region, snap.house_id, self.auction_id,
                                                  snap.id)
        if info is None:
            self._add("", "Auction", "not found in the database")
            return
        a = info["auction"]
        item = info["item"] or {}
        house = info["house"] or {}
        self.auction = a
        self.book_button.configure(state="normal")

        sec = self._section("Auction (from the API, as last seen)")
        self._add(sec, "Auction ID", a["auction_id"])
        self._add(sec, "Item ID", a["item_id"])
        self._add(sec, "Item (with suffix)", full_name(_item_name(item.get("name")),
                                                      a.get("suffix")))
        self._add(sec, "Suffix", a.get("suffix") or "none")
        self._add(sec, "Bonus IDs", a.get("bonus_lists") or "none")
        self._add(sec, "Modifiers and other item fields", a.get("modifiers") or "none")
        self._add(sec, "Quantity left", _num(a["quantity"]))
        self._add(sec, "Unit price", format_money(a["unit_price"]))
        if a["unit_price"] is not None:
            self._add(sec, "Total (unit price x quantity left)",
                      format_money(a["unit_price"] * a["quantity"]))
        self._add(sec, "Time left", TIME_LEFT_TEXT.get(a["time_left"], a["time_left"]))

        sec = self._section("Item")
        self._add(sec, "Name", _item_name(item.get("name")))
        if info.get("wowhead_name") is not None:
            self._add(sec, "Name on Wowhead", info["wowhead_name"] or "not found on Wowhead")
        else:
            row = self._add(sec, "Name on Wowhead", "looking it up on Wowhead...")
            self._lookup_wowhead(a["item_id"], row)
        self._add(sec, "Quality", item.get("quality") or "")
        self._add(sec, "Name looked up", _time(item.get("fetched_at")))

        sec = self._section("Auction house")
        self._add(sec, "Region", a["region"].upper())
        self._add(sec, "House ID", a["house_id"])
        self._add(sec, "Name", house.get("name") or "")
        self._add(sec, "Faction", house.get("faction") or "")

        sec = self._section("Tracked by Auction Forever")
        self._add(sec, "First seen", _time(a["first_seen"]))
        self._add(sec, "Last seen", _time(a["last_seen"]))
        scans = info["scans"]
        self._add(sec, "Scans it was listed in", _num(len(scans)))
        self._add(sec, "Time listed (first to last seen)",
                  _duration(a["last_seen"] - a["first_seen"]))
        self._add(sec, "Starting quantity", _num(a["start_quantity"]))
        self._add(sec, "Quantity sold (partial sales)", _num(a["sold_quantity"]))
        if a["ended_at"]:
            self._add(sec, "Status", "gone from the auction house")
            self._add(sec, "Disappeared in the scan of", _time(a["ended_at"]))
            result = a.get("result") or a["outcome"]
            self._add(sec, "Result (estimated)", OUTCOME_TEXT.get(result, result))
        else:
            self._add(sec, "Status", "still listed (in the latest scan)")
            self._add(sec, "Result", "not ended yet")

        market = info["market"]
        if market:
            sec = self._section(f"Item market in the scan of {_time(market['taken_at'])}")
            self._add(sec, "Auctions of this item", _num(market["auctions"]))
            self._add(sec, "Units of this item", _num(market["quantity"]))
            self._add(sec, "Lowest unit price", format_money(market["min_price"]))
            self._add(sec, "Median unit price", format_money(market["median_price"]))
            self._add(sec, "Total money", format_money(market["total_value"]))
            price, low, median = a["unit_price"], market["min_price"], market["median_price"]
            if price and low:
                self._add(sec, "This price vs lowest", f"{price / low * 100:,.0f}%")
            if price and median:
                self._add(sec, "This price vs median", f"{price / median * 100:,.0f}%")
            variant = market.get("variant")
            if variant:
                sec = self._section(f"Same item {a['suffix']} in that scan")
                self._add(sec, "Auctions", _num(variant["auctions"]))
                self._add(sec, "Units", _num(variant["quantity"]))
                self._add(sec, "Lowest unit price", format_money(variant["min_price"]))
                self._add(sec, "Median unit price", format_money(variant["median_price"]))
                if price and variant["min_price"]:
                    self._add(sec, "This price vs lowest",
                              f"{price / variant['min_price'] * 100:,.0f}%")

        sales = info["sales"]
        if sales:
            sec = self._section(f"Item sales estimated in the hour it disappeared"
                                f" ({_time(sales['hour'])})")
            self._add(sec, "Units sold", _num(sales["sold"]))
            self._add(sec, "Money of units sold", format_money(sales["sold_value"]))
            self._add(sec, "Units sold or expired (unknown)", _num(sales["unknown"]))
            self._add(sec, "Units expired", _num(sales["expired"]))

        stats = info.get("stats")
        if stats:
            sec = self._section("Selling statistics of this item in this house (last 14 days)")
            for (_key, title, _w, _a), value in zip(KPI_TREE_COLUMNS, kpi_cells(stats)):
                self._add(sec, title, value)
            if stats.get("max_price") and a["unit_price"]:
                self._add(sec, "This price vs max price",
                          f"{a['unit_price'] / stats['max_price'] * 100:,.0f}%")

        if len(scans) > 1:
            sec = self._section("Scans it was listed in")
            self.tree.item(sec, open=False)
            for ts in scans:
                self._add(sec, _time(ts), "")

        # The raw API data is in the scan files; reading one takes a moment.
        self.raw_node = self._section("Raw API data (all fields Blizzard sent)")
        self._add(self.raw_node, "", "reading the raw scan file...")

        # Last: how the result was decided, step by step.
        sec = self._section("Why this result (reasoning)")
        for i, line in enumerate(info.get("reasoning") or (), 1):
            # Long steps are wrapped over several rows (a row shows one line only).
            for j, part in enumerate(textwrap.wrap(line, 75) or [""]):
                self.tree.insert(sec, "end", text=f"Step {i}" if j == 0 else "",
                                 values=(part,))
        candidates = []
        taken = snap.taken_at if a["first_seen"] <= snap.taken_at <= a["last_seen"] else None
        for ts in (taken, a["last_seen"]):
            if ts and ts not in candidates:
                candidates.append(ts)
        data_dir = self.dashboard.data.db_path.parent
        paths = [(ts, raw_file_path(data_dir, a["region"], a["house_id"], ts))
                 for ts in candidates]
        threading.Thread(target=self._load_raw, args=(paths,), name="raw-auction",
                         daemon=True).start()

    def _load_raw(self, paths) -> None:
        reason = ""
        for ts, path in paths:
            raw, kind = raw_auction(path, self.auction_id)
            if raw is not None:
                self.dashboard.post(lambda: self._show_raw(raw, kind, ts, path))
                return
            reason = kind
        self.dashboard.post(lambda: self._show_raw(None, reason, None, None))

    def _show_raw(self, raw, kind, ts, path) -> None:
        if not self.win.winfo_exists():
            return
        node = self.raw_node
        self.tree.delete(*self.tree.get_children(node))
        if raw is None:
            self._add(node, "Not available", kind)
            return
        self._add(node, "Scan", f"{_time(ts)} ({kind} endpoint)")
        self._add(node, "File", str(path))

        def walk(parent, key, value):
            if isinstance(value, dict):
                child = self.tree.insert(parent, "end", text=str(key), open=True)
                for k, v in value.items():
                    walk(child, k, v)
            elif isinstance(value, list):
                child = self.tree.insert(parent, "end", text=f"{key} ({len(value)})", open=True)
                for i, v in enumerate(value):
                    walk(child, f"[{i}]", v)
            else:
                shown = value
                if key in ("buyout", "bid", "unit_price") and isinstance(value, int):
                    shown = f"{value}  ({format_money(value)})"
                self._add(parent, str(key), shown)

        for k, v in raw.items():
            walk(node, k, v)

    def _copy(self) -> None:
        lines = []

        def walk(node, depth):
            for child in self.tree.get_children(node):
                value = self.tree.item(child, "values")
                text = self.tree.item(child, "text")
                lines.append("  " * depth + text + (f": {value[0]}" if value and value[0] else ""))
                walk(child, depth + 1)

        walk("", 0)
        self.win.clipboard_clear()
        self.win.clipboard_append("\n".join(lines))


class Dashboard:
    def __init__(self, root: tk.Tk, db_path: Path, actions: dict[str, Callable[[], None]]):
        self.root = root
        self.data = DashboardData(db_path)
        self.actions = actions
        self._queue: queue.Queue = queue.Queue()
        self.items_window: ItemsWindow | None = None
        self.status_window: DownloadStatusWindow | None = None
        self.downloads_window: AllDownloadsWindow | None = None

        root.title("Auction Forever")
        root.geometry("1250x760")
        root.minsize(800, 500)
        self._build()
        self._poll()
        self.root.after(60_000, self._tick)

    # -- thread-safe entry point --------------------------------------------
    def post(self, fn: Callable[[], None]) -> None:
        """Run `fn` on the UI thread (safe to call from any thread)."""
        self._queue.put(fn)

    def _poll(self) -> None:
        try:
            while True:
                self._queue.get_nowait()()
        except queue.Empty:
            pass
        self.root.after(200, self._poll)

    # -- layout -------------------------------------------------------------
    def _build(self) -> None:
        pad = {"padx": 8, "pady": 4}
        top = ttk.Frame(self.root)
        top.pack(fill="x", **pad)
        self.api_var = tk.StringVar(value="API requests: none yet")
        ttk.Label(top, textvariable=self.api_var).pack(anchor="w")
        self.names_var = tk.StringVar()
        ttk.Label(top, textvariable=self.names_var).pack(anchor="w")
        self.houses_var = tk.StringVar()
        self.houses_label = ttk.Label(top, textvariable=self.houses_var, wraplength=1200)
        self.houses_label.pack(anchor="w")
        self.status_var = tk.StringVar(value="Starting...")
        self.last_var = tk.StringVar(value="Last data refresh: none yet")
        ttk.Label(top, textvariable=self.last_var, font=("Segoe UI", 11, "bold")).pack(anchor="w")
        self.faction_totals_var = tk.StringVar()
        ttk.Label(top, textvariable=self.faction_totals_var, wraplength=1200).pack(anchor="w")
        ttk.Label(top, textvariable=self.status_var, wraplength=1000).pack(anchor="w")
        buttons = ttk.Frame(top)
        buttons.pack(anchor="w", pady=(4, 0))
        for label, key in (("Download now", "download"), ("Refresh view", "refresh"),
                           ("Open data folder", "data_folder"), ("Edit settings", "settings"),
                           ("Reload settings", "reload"), ("Items...", "items"),
                           ("All downloads...", "downloads"),
                           ("Download status...", "status"),
                           ("Unify by faction...", "unify"),
                           ("Clear database...", "clear_db")):
            cmd = {"refresh": self.refresh, "clear_db": self._confirm_clear,
                   "items": self.open_items, "status": self.open_status,
                   "downloads": self.open_downloads}.get(
                key, self.actions.get(key))
            if cmd:
                ttk.Button(buttons, text=label, command=cmd).pack(side="left", padx=(0, 6))
        ttk.Label(buttons, text="   Item names:").pack(side="left")
        self.names_var = tk.StringVar(value=self.data.name_source)
        for text, value in (("Blizzard", "blizzard"), ("Wowhead", "wowhead")):
            ttk.Radiobutton(buttons, text=text, value=value, variable=self.names_var,
                            command=self._names_changed).pack(side="left", padx=(4, 0))
        self.crawler: wowhead.NameCrawler | None = None
        self.wowhead_seconds: float = wowhead.INTERVAL  # set from config.json by the app
        self.crawl_button = ttk.Button(buttons, text="Get all Wowhead names: Start",
                                       command=self.toggle_wowhead_names)
        self.crawl_button.pack(side="left", padx=(12, 0))
        self.crawl_var = tk.StringVar()
        ttk.Label(top, textvariable=self.crawl_var, foreground="#555").pack(anchor="w")

        panes = ttk.PanedWindow(self.root, orient="vertical")
        panes.pack(fill="both", expand=True, **pad)
        scans = ttk.LabelFrame(panes, text="Downloads")
        self.scans = ScansPanel(scans, self, show="latest",
                                on_select=lambda _scan: self.load_auctions(), height=8)
        self.scans.pack(fill="both", expand=True)
        panes.add(scans, weight=1)
        detail = ttk.LabelFrame(panes, text="Auctions of the selected scan")
        self.auctions = AuctionsPanel(detail, self, lambda: self.selected)
        self.auctions.pack(fill="both", expand=True)
        panes.add(detail, weight=2)

    @property
    def selected(self):
        return self.scans.selected

    @selected.setter
    def selected(self, value) -> None:
        self.scans.selected = value

    def open_downloads(self) -> None:
        if self.downloads_window and self.downloads_window.alive():
            self.downloads_window.win.deiconify()
            self.downloads_window.win.lift()
            self.downloads_window.refresh()
        else:
            self.downloads_window = AllDownloadsWindow(self)

    def open_items(self) -> None:
        if self.items_window and self.items_window.alive():
            self.items_window.win.deiconify()
            self.items_window.win.lift()
            self.items_window.refresh()
        else:
            self.items_window = ItemsWindow(self)

    def open_status(self) -> None:
        if self.status_window and self.status_window.alive():
            self.status_window.win.deiconify()
            self.status_window.win.lift()
        else:
            self.status_window = DownloadStatusWindow(self)

    def open_auction(self, auction_id: int, house_id: int | None = None, scan=None
                     ) -> "AuctionWindow | None":
        """Detail window of one auction of `scan` (default: the selected scan)."""
        snapshot = scan if scan is not None else self.selected
        if isinstance(snapshot, FactionScan):
            snapshot = self.data.house_snapshot(snapshot, house_id) if house_id else None
        if snapshot is None:
            return None
        return AuctionWindow(self, snapshot, auction_id)

    def confirm_unify(self, scans: int, duplicate_ids: list[int], run) -> None:
        """Asks before combining all stored downloads by faction."""
        if not scans:
            self.set_status("Unify by faction: there are no downloads stored yet.")
            messagebox.showinfo("Unify by faction", "There are no downloads stored yet.",
                                parent=self.root)
            return
        text = (f"Combine the {scans:,} stored download(s) by faction?\n\n"
                "For every hour, the latest scan of each house is taken and all houses of"
                " the same faction are added up (all Alliance houses together, all Horde,"
                " all neutral). New downloads are combined automatically.\n\n"
                "It also checks every stored auction again for cancellations (results"
                " 'reposted' and 'cancelled', with their reasoning) and recalculates the"
                " selling statistics of every item. With a big database this can take a few"
                " minutes.")
        if duplicate_ids:
            text += (f"\n\nIt will also delete {len(duplicate_ids):,} duplicate scan(s): newer"
                     " copies identical to the previous scan of the same house (the older"
                     " scan is kept).")
        if not messagebox.askyesno("Unify by faction", text, icon="question", default="no",
                                   parent=self.root):
            self.set_status("Unify by faction cancelled.")
            return
        if duplicate_ids:
            self.selected = None
        self.set_status("Unify by faction: combining the stored downloads...")
        run(duplicate_ids)

    def _confirm_clear(self) -> None:
        """Ask twice before deleting the history."""
        if not messagebox.askyesno(
                "Clear database",
                "Delete ALL price, auction and sales history from the database?\n\n"
                "Item names and API request counts are kept.",
                icon="warning", default="no", parent=self.root):
            return
        if not messagebox.askyesno(
                "Clear database: are you sure?",
                "This cannot be undone. The history will be lost for good.\n\n"
                "Really delete it?",
                icon="warning", default="no", parent=self.root):
            return
        self.set_status("Clearing the database (waits for a running download to finish)...")
        self.selected = None
        self.actions["clear_db"]()

    # -- data ---------------------------------------------------------------
    def set_status(self, text: str) -> None:
        self.status_var.set(text)

    def refresh_api_usage(self) -> None:
        usage = self.data.api_usage()
        last = "–" if usage.last_run is None else f"{usage.last_run:,}"
        self.api_var.set(
            f"API requests  ·  last download: {last}  ·  last hour: {usage.last_hour:,}"
            f" of {BLIZZARD_PER_HOUR:,} allowed  ·  last 24 h: {usage.last_day:,}"
            f"  (Blizzard limit: {BLIZZARD_PER_SECOND}/second, {BLIZZARD_PER_HOUR:,}/hour)")

    def refresh_name_status(self) -> None:
        seen, named, unknown, missing = self.data.name_status()
        if not seen:
            self.names_var.set("")
            return
        text = f"Item names  ·  {named:,} of {seen:,} loaded"
        text += (f"  ·  {missing:,} still to load (retried at every download)" if missing
                 else "  ·  all loaded")
        if unknown:
            text += f"  ·  {unknown:,} unknown to Blizzard (retried weekly)"
        self.names_var.set(text)

    def refresh_house_status(self) -> None:
        known, change = self.data.house_status()
        if not known:
            self.houses_var.set("")
            return
        text = (f"Auction houses  ·  {known} listed by the API at the last download"
                " (the list is read again at every download)")
        recent = change and change.get("at", 0) > time.time() - 7 * 86400
        if recent:
            parts = []
            if change.get("new"):
                parts.append("NEW: " + "; ".join(change["new"]))
            if change.get("missing"):
                parts.append("no longer listed: " + "; ".join(change["missing"]))
            text += f"  ·  change on {_time(change['at'])}: " + "  ·  ".join(parts)
        self.houses_var.set(text)
        self.houses_label.configure(foreground="#9c5700" if recent else "")

    def _tick(self) -> None:
        self.refresh_api_usage()  # the hour and 24 h windows move on their own
        self.root.after(60_000, self._tick)

    def refresh(self) -> None:
        self.refresh_api_usage()
        self.refresh_name_status()
        self.refresh_house_status()
        data_time, auctions, value = self.data.latest_totals()
        if data_time:
            self.last_var.set(
                f"Last data refresh: {_time(data_time)}   ·   {auctions:,} auctions"
                f" (latest scan of each house)   ·   {format_money(value or 0)}")
        parts = []
        for faction, _t, houses, f_auctions, items, f_value in self.data.faction_totals():
            parts.append(f"{faction.capitalize()}: {houses} house(s), {f_auctions:,} auctions,"
                         f" {items:,} items, {format_money(f_value or 0)}")
        self.faction_totals_var.set(("By faction (all houses of a faction together)   ·   "
                                     + "   |   ".join(parts)) if parts else "")
        self.scans.reload()
        if self.downloads_window and self.downloads_window.alive():
            self.downloads_window.scans.reload()
        self.load_auctions()

    def toggle_wowhead_names(self) -> None:
        """Start or stop asking Wowhead for every item's name, one every 15 s."""
        if self.crawler is None:
            self.crawler = wowhead.NameCrawler(self.data.db_path,
                                               interval=lambda: self.wowhead_seconds)
        if self.crawler.running:
            self.crawler.stop()
        else:
            self.crawler.start()
            self._watch_crawler()
        self._show_crawler()

    def _show_crawler(self) -> None:
        running = self.crawler is not None and self.crawler.running
        self.crawl_button.configure(
            text=f"Get all Wowhead names: {'Stop' if running else 'Start'}")
        if self.crawler is not None:
            self.crawl_var.set(self.crawler.status)

    def _watch_crawler(self) -> None:
        self._show_crawler()
        if self.crawler is not None and self.crawler.running:
            self.root.after(1000, self._watch_crawler)
        else:
            self.load_auctions()  # show the names found

    def _names_changed(self) -> None:
        """Show Blizzard's or Wowhead's item names (Wowhead's where known)."""
        self.data.name_source = self.names_var.get()
        self.load_auctions()

    def load_auctions(self) -> None:
        if self.items_window and self.items_window.alive():
            self.items_window.refresh()
        self.auctions.load()


class ScansPanel(ttk.Frame):
    """The list of downloads (scans), by faction or by house."""

    def __init__(self, parent, dashboard: "Dashboard", show: str = "latest",
                 on_select: Callable | None = None, on_open: Callable | None = None,
                 height: int = 8):
        super().__init__(parent)
        self.dashboard = dashboard
        self.data = dashboard.data
        self.on_select = on_select
        self.on_open = on_open
        self.selected = None
        self._sort: tuple[str, bool] = ("taken_at", True)
        # Only the downloads shown are kept in memory; the rest stay in the
        # database and are read again when the switch asks for them.
        self._scans: list = []
        bar = ttk.Frame(self)
        bar.pack(fill="x", padx=4, pady=(4, 0))
        self.view_var = tk.StringVar(value="faction")
        ttk.Radiobutton(bar, text="By faction (all houses of a faction together, per hour)",
                        value="faction", variable=self.view_var,
                        command=self._view_changed).pack(side="left")
        ttk.Radiobutton(bar, text="By house", value="house", variable=self.view_var,
                        command=self._view_changed).pack(side="left", padx=(8, 16))
        ttk.Label(bar, text="Faction:").pack(side="left")
        self.faction_var = tk.StringVar(value="all")
        box = ttk.Combobox(bar, textvariable=self.faction_var, width=9,
                           values=("all", "alliance", "horde", "neutral"), state="readonly")
        box.pack(side="left", padx=(4, 0))
        box.bind("<<ComboboxSelected>>", lambda _e: self.show())
        show_bar = ttk.Frame(self)
        show_bar.pack(fill="x", padx=4, pady=(4, 0))
        ttk.Label(show_bar, text="Show:").pack(side="left")
        self.show_var = tk.StringVar(value=show)
        self.last_var = tk.IntVar(value=LATEST_DOWNLOADS)
        ttk.Radiobutton(show_bar, text="Latest download", value="latest",
                        variable=self.show_var, command=self.reload).pack(side="left", padx=4)
        ttk.Radiobutton(show_bar, text="Last", value="last", variable=self.show_var,
                        command=self.reload).pack(side="left", padx=(8, 2))
        spin = ttk.Spinbox(show_bar, from_=2, to=9999, width=5, textvariable=self.last_var,
                           command=self._last_changed)
        spin.pack(side="left")
        spin.bind("<Return>", lambda _e: self._last_changed())
        spin.bind("<FocusOut>", lambda _e: self._last_changed())
        ttk.Label(show_bar, text="downloads").pack(side="left", padx=(2, 8))
        ttk.Radiobutton(show_bar, text="All", value="all", variable=self.show_var,
                        command=self.reload).pack(side="left", padx=4)
        self.count_var = tk.StringVar()
        ttk.Label(bar, textvariable=self.count_var).pack(side="right")
        self.snap_tree = SortableTree(self, [
            ("taken_at", "Data time", 130, "w"),
            ("house_id", "House ID", 70, "e"),
            ("house", "Auction house", 180, "w"),
            ("faction", "Faction", 80, "w"),
            ("auctions", "Auctions", 80, "e"),
            ("items", "Items", 70, "e"),
            ("total_value", "Total value", 170, "e"),
            ("new_auctions", "New", 70, "e"),
            ("ended_auctions", "Disappeared", 90, "e"),
            ("download_seconds", "Download time", 95, "e"),
        ], self._sorted, height=height)
        self.faction_tree = SortableTree(self, [
            ("taken_at", "Data time", 130, "w"),
            ("faction", "Faction", 90, "w"),
            ("houses", "Houses", 60, "e"),
            ("auctions", "Auctions", 90, "e"),
            ("items", "Items", 70, "e"),
            ("total_value", "Total value", 180, "e"),
            ("new_auctions", "New", 80, "e"),
            ("ended_auctions", "Disappeared", 90, "e"),
            ("download_seconds", "Download time", 95, "e"),
        ], self._sorted, height=height)
        for tree in (self.snap_tree, self.faction_tree):
            tree.tree.bind("<<TreeviewSelect>>", self._selected)
            tree.tree.bind("<Double-1>", self._double_click)
        self.faction_tree.pack(fill="both", expand=True, padx=4, pady=4)

    def tree(self) -> SortableTree:
        return self.faction_tree if self.view_var.get() == "faction" else self.snap_tree

    def hours(self) -> int | None:
        """How many downloads (data hours) to read; None means all."""
        mode = self.show_var.get()
        if mode == "all":
            return None
        if mode == "latest":
            return 1
        try:
            return max(1, int(self.last_var.get()))
        except (tk.TclError, ValueError):
            return LATEST_DOWNLOADS

    def _last_changed(self) -> None:
        self.show_var.set("last")
        self.reload()

    def reload(self) -> None:
        """Read from the database only the downloads the switch shows, for the
        current view, and drop the rest from memory."""
        hours = self.hours()
        if self.view_var.get() == "faction":
            self._scans = self.data.faction_scans(hours=hours)
        else:
            self._scans = self.data.snapshots(hours=hours)
        if self.selected is not None:  # keep the selection if it is still shown
            self.selected = next((s for s in self._scans if type(s) is type(self.selected)
                                  and s.id == self.selected.id), None)
        self.show()
        tree = self.tree().tree
        if self.selected is None:
            if tree.get_children():
                tree.selection_set(tree.get_children()[0])
            self._selected()
        elif str(self.selected.id) in tree.get_children():
            tree.selection_set(str(self.selected.id))

    def _view_changed(self) -> None:
        by_faction = self.view_var.get() == "faction"
        (self.snap_tree if by_faction else self.faction_tree).pack_forget()
        self.tree().pack(fill="both", expand=True, padx=4, pady=4)
        self.selected = None
        self.reload()

    def _shown(self) -> list:
        faction = self.faction_var.get()
        return [s for s in self._scans if faction == "all" or s.faction == faction]

    def show(self) -> None:
        key, desc = self._sort

        def sort_value(snap):
            value = getattr(snap, key, None)
            return (value is not None, value if value is not None else 0)

        rows = sorted(self._shown(), key=sort_value, reverse=desc)
        if self.view_var.get() == "faction":
            self.faction_tree.set_rows([
                (s.id, (_time(s.taken_at), s.faction.capitalize(), s.houses, _num(s.auctions),
                        _num(s.items), format_money(s.total_value), _num(s.new_auctions),
                        _num(s.ended_auctions), _duration(s.download_seconds)))
                for s in rows])
        else:
            self.snap_tree.set_rows([
                (str(s.id), (_time(s.taken_at), s.house_id, s.house, s.faction,
                             _num(s.auctions), _num(s.items), format_money(s.total_value),
                             _num(s.new_auctions), _num(s.ended_auctions),
                             _duration(s.download_seconds)))
                for s in rows])
        what = {"latest": "latest download", "all": "all downloads"}.get(
            self.show_var.get(), f"last {self.hours()} downloads")
        self.count_var.set(f"{len(rows):,} row(s), {what}")

    def _sorted(self, key: str, descending: bool) -> None:
        self._sort = (key, descending)
        self.show()

    def _scan_of(self, iid: str):
        return next((s for s in self._scans if str(s.id) == iid), None)

    def _selected(self, _event=None) -> None:
        sel = self.tree().tree.selection()
        scan = self._scan_of(sel[0]) if sel else None
        if scan is self.selected and _event is not None:
            return
        self.selected = scan
        if self.on_select:
            self.on_select(scan)

    def _double_click(self, event) -> None:
        tree = self.tree().tree
        if tree.identify_region(event.x, event.y) == "heading":
            return
        iid = tree.identify_row(event.y)
        scan = self._scan_of(iid) if iid else None
        if scan is not None and self.on_open:
            self.on_open(scan)


class AuctionsPanel(ttk.Frame):
    """The auctions of one scan: all listed, new or disappeared, with filters."""

    def __init__(self, parent, dashboard: "Dashboard", get_scan: Callable):
        super().__init__(parent)
        self.dashboard = dashboard
        self.data = dashboard.data
        self.get_scan = get_scan
        self._sort: tuple[str, bool] = ("auction_id", False)
        bar = ttk.Frame(self)
        bar.pack(fill="x", padx=4, pady=4)
        self.mode_var = tk.StringVar(value="listed")
        for text, value in (("All listed", "listed"), ("New", "new"),
                            ("Disappeared", "ended")):
            ttk.Radiobutton(bar, text=text, value=value, variable=self.mode_var,
                            command=self.load).pack(side="left", padx=(0, 8))
        ttk.Label(bar, text="   Auction ID:").pack(side="left")
        self.auction_filter = ttk.Entry(bar, width=12)
        self.auction_filter.pack(side="left", padx=(2, 8))
        ttk.Label(bar, text="Item ID:").pack(side="left")
        self.item_filter = ttk.Entry(bar, width=12)
        self.item_filter.pack(side="left", padx=(2, 8))
        ttk.Label(bar, text="Item name:").pack(side="left")
        self.name_filter = ttk.Entry(bar, width=18)
        self.name_filter.pack(side="left", padx=(2, 8))
        for entry in (self.auction_filter, self.item_filter, self.name_filter):
            entry.bind("<Return>", lambda _e: self.load())
        ttk.Label(bar, text="Result:").pack(side="left")
        self.result_var = tk.StringVar(value="all")
        box = ttk.Combobox(bar, textvariable=self.result_var, width=10, state="readonly",
                           values=RESULT_FILTERS)
        box.pack(side="left", padx=(2, 8))
        box.bind("<<ComboboxSelected>>", lambda _e: self.load())
        ttk.Button(bar, text="Filter", command=self.load).pack(side="left")
        ttk.Button(bar, text="Clear", command=self._clear).pack(side="left", padx=4)
        self.count_var = tk.StringVar()
        ttk.Label(bar, textvariable=self.count_var).pack(side="right")
        self.compare_var = tk.StringVar()
        ttk.Label(self, textvariable=self.compare_var).pack(anchor="w", padx=4)
        self.tree = SortableTree(self, [
            ("auction_id", "Auction ID", 100, "e"),
            ("item_id", "Item ID", 70, "e"),
            ("item_name", "Item + modifier", 210, "w"),
            ("base_name", "Item", 160, "w"),
            ("wowhead_name", "Wowhead name", 160, "w"),
            ("suffix", "Modifier", 100, "w"),
            ("quantity", "Quantity", 70, "e"),
            ("unit_price", "Unit price", 150, "e"),
            ("total_value", "Total", 160, "e"),
            ("time_left", "Time left", 90, "w"),
            ("first_seen", "First seen", 130, "w"),
            ("last_seen", "Last seen", 130, "w"),
            ("outcome", "Result", 80, "w"),
            ("house_id", "House ID", 70, "e"),
        ], self._sorted, height=14)
        self.tree.pack(fill="both", expand=True, padx=4, pady=(0, 4))
        self.tree.tree.tag_configure("new", background="#c6efce", foreground="#006100")
        self.tree.tree.tag_configure("cancel", foreground="#9c5700")
        self.tree.tree.bind("<Double-1>", self._double_click)
        ttk.Label(self, text="Double-click an auction to see everything known about it."
                  "  Result: sold, reposted (cancelled and posted again), cancelled (vanished"
                  " while a cheaper listing stayed), expired or unknown.",
                  foreground="#666").pack(anchor="w", padx=4, pady=(0, 4))

    def _sorted(self, key: str, descending: bool) -> None:
        self._sort = (key, descending)
        self.load()

    def _clear(self) -> None:
        for entry in (self.auction_filter, self.item_filter, self.name_filter):
            entry.delete(0, "end")
        self.result_var.set("all")
        self.load()

    def _double_click(self, event) -> None:
        tree = self.tree.tree
        if tree.identify_region(event.x, event.y) == "heading":
            return  # a double click on a header sorts, it does not open
        iid = tree.identify_row(event.y)
        scan = self.get_scan()
        if iid and scan is not None:
            house_id, auction_id = (int(x) for x in iid.split("|"))
            self.dashboard.open_auction(auction_id, house_id, scan)

    def load(self) -> None:
        scan = self.get_scan()
        data = self.data
        if scan is None:
            self.tree.set_rows([])
            self.count_var.set("Select a scan above")
            self.compare_var.set("")
            return
        previous = data.previous_scan_time(scan)
        if isinstance(scan, FactionScan):
            members = data.faction_members(scan)
            self.compare_var.set(
                f"{scan.faction.capitalize()}: {len(members)} house(s) combined, each at"
                f" its latest scan of that hour. New (green) and Disappeared compare each house"
                f" with its previous hour" + (f" (up to {_time(previous)})." if previous
                                              else " (none yet: everything counts as new)."))
        elif previous:
            self.compare_var.set(
                f"New (green) and Disappeared compare this scan ({_time(scan.taken_at)})"
                f" with the previous scan of {scan.house} ({_time(previous)}).")
        else:
            self.compare_var.set("First scan of this house: there is no earlier scan to compare"
                                 " with, so every auction counts as new.")
        key, desc = self._sort
        rows, total = data.auctions(
            scan, self.mode_var.get(),
            auction_ids=parse_ids(self.auction_filter.get()),
            item_ids=parse_ids(self.item_filter.get()),
            name=self.name_filter.get(),
            sort=key, descending=desc, limit=ROW_LIMIT,
            result="" if self.result_var.get() == "all" else self.result_var.get())
        if isinstance(scan, FactionScan):
            prev = {h: (p if p is not None else -1)
                    for _sid, h, _ts, p in data.faction_members(scan)}

            def is_new(r):
                return r[7] > prev.get(r[11], r[7])
        else:
            ts = scan.taken_at

            def is_new(r):
                return r[7] == ts

        def tags(r):
            if is_new(r):
                return ("new",)
            return ("cancel",) if r[9] in ("reposted", "cancelled") else ()

        self.tree.set_rows([
            (f"{r[11]}|{r[0]}", (r[0], r[1], full_name(_item_name(r[2]), r[10]),
                                 _item_name(r[2]), r[12] or "", r[10] or "", _num(r[3]),
                                 format_money(r[4]), format_money(r[5]), r[6] or "",
                                 _time(r[7]), _time(r[8]), r[9] or "", r[11]), tags(r))
            for r in rows])
        shown = f"{len(rows):,} of {total:,}" if total > len(rows) else f"{total:,}"
        self.count_var.set(f"Showing {shown} auctions")


class AllDownloadsWindow:
    """Every stored download, without auctions; double-click one to see them."""

    def __init__(self, dashboard: "Dashboard"):
        self.dashboard = dashboard
        self.win = tk.Toplevel(dashboard.root)
        self.win.title("Auction Forever - All downloads")
        self.win.geometry("1150x650")
        ttk.Label(self.win, text="Every stored download. Double-click one to open its auctions"
                  " in a new window.", foreground="#555").pack(anchor="w", padx=8, pady=(8, 0))
        self.scans = ScansPanel(self.win, dashboard, show="all",
                                on_open=self.open_scan, height=24)
        self.scans.pack(fill="both", expand=True, padx=4, pady=4)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.refresh()

    def alive(self) -> bool:
        return bool(self.win.winfo_exists())

    def close(self) -> None:
        self.win.destroy()
        self.dashboard.downloads_window = None

    def refresh(self) -> None:
        self.scans.reload()

    def open_scan(self, scan) -> "ScanAuctionsWindow":
        return ScanAuctionsWindow(self.dashboard, scan)


class ScanAuctionsWindow:
    """The auctions of one download, in its own window."""

    def __init__(self, dashboard: "Dashboard", scan):
        self.scan = scan
        self.win = tk.Toplevel(dashboard.root)
        where = (f"all {scan.faction} houses" if isinstance(scan, FactionScan)
                 else f"{scan.house} ({scan.house_id})")
        self.win.title(f"Auction Forever - Auctions of {where}, {_time(scan.taken_at)}")
        self.win.geometry("1250x650")
        self.panel = AuctionsPanel(self.win, dashboard, lambda: self.scan)
        self.panel.pack(fill="both", expand=True, padx=4, pady=4)
        self.panel.load()
