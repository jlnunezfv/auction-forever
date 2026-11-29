"""Dashboard window (Tkinter, included with Python).

Top: the status of the downloader and buttons.
Middle: one row per scan (a house's data refresh) with its totals.
Bottom: the auctions of the selected scan: all listed, new, or disappeared,
filterable by auction id and item id, sortable by clicking a column header.
"""

from __future__ import annotations

import queue
import textwrap
import threading
import time
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import messagebox, ttk
from typing import Callable

from . import progress as P
from .dashboard_data import (ITEM_KPI_COLUMNS, DashboardData, FactionScan, Snapshot,
                             format_money, parse_ids,
                             raw_auction, raw_file_path)
from .ratelimit import BLIZZARD_PER_HOUR, BLIZZARD_PER_SECOND
from .suffixes import full_name

ROW_LIMIT = 2000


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


def _local_hour(utc_hour: int | None) -> str:
    """UTC hour of the day -> local '20:00-21:00'."""
    if utc_hour is None:
        return ""
    offset = datetime.now().astimezone().utcoffset()
    hours = int(offset.total_seconds() // 3600) if offset else 0
    h = (utc_hour + hours) % 24
    return f"{h:02d}:00-{(h + 1) % 24:02d}:00"


def _trend(value: float | None) -> str:
    if value is None:
        return ""
    arrow = " ▲" if value > 0.15 else " ▼" if value < -0.15 else ""
    return _pct(value, signed=True) + arrow


def kpi_cells(k: dict) -> tuple:
    """Selling statistics (kpis.py) formatted for the Items window."""
    velocity = k.get("velocity")
    days = k.get("days_of_supply")
    to_sell = k.get("hours_to_sell")
    return (
        format_money(k.get("max_price")), format_money(k.get("floor_price")),
        _pct(k.get("p_sold_8h")), _pct(k.get("p_sold_24h")), k.get("grade") or "",
        f"{velocity:,.1f}" if velocity else ("0" if velocity == 0 else ""),
        f"{days:,.1f}" if days is not None else ("no sales" if velocity == 0 else ""),
        _num(k.get("units_cheaper")) if k.get("units_cheaper") is not None else "",
        _pct(k.get("price_vs_usual")),
        format_money(k.get("p25")), format_money(k.get("p50")), format_money(k.get("p75")),
        format_money(k.get("p90")), _pct(k.get("cancel_pct")), _trend(k.get("trend_pct")),
        _local_hour(k.get("best_hour")),
        _duration(to_sell * 3600) if to_sell is not None else "",
        _num(k.get("ended_auctions")) if k.get("ended_auctions") is not None else "",
    )


KPI_TREE_COLUMNS = [
    ("max_price", "Max price", 120, "e"),
    ("floor_price", "Min price", 120, "e"),
    ("p_sold_8h", "Sells in 8 h", 85, "e"),
    ("p_sold_24h", "Sells in 24 h", 90, "e"),
    ("grade", "Confidence", 75, "center"),
    ("velocity", "Sales / hour", 85, "e"),
    ("days_of_supply", "Days of stock", 95, "e"),
    ("units_cheaper", "Units cheaper", 95, "e"),
    ("price_vs_usual", "Now vs usual", 90, "e"),
    ("p25", "Sale P25", 110, "e"),
    ("p50", "Sale P50", 110, "e"),
    ("p75", "Sale P75", 110, "e"),
    ("p90", "Sale P90", 110, "e"),
    ("cancel_pct", "Cancelled", 75, "e"),
    ("trend_pct", "Trend 3d/14d", 95, "e"),
    ("best_hour", "Best hour", 95, "center"),
    ("hours_to_sell", "Time to sell", 90, "e"),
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
        ttk.Checkbutton(bar, text="Split by suffix (of the Bear...)", variable=self.split_var,
                        command=self.refresh).pack(side="left", padx=8)

        self.scope_label = tk.StringVar()
        ttk.Label(self.win, textvariable=self.scope_label).pack(anchor="w", padx=8)
        ttk.Label(self.win, foreground="#555555", wraplength=1350, justify="left", text=(
            "Selling statistics of the last 14 days, recalculated after every saved download"
            " (cancellations left out). Max price: the most to ask so it sells within 8 h."
            " Min price: below it you sell cheaper than 3 of 4 buyers paid. Confidence: A ="
            " reliable, B = approximate, C = little data. Units cheaper: listed now below the"
            " max price. Now vs usual: lowest price now against the usual sale price (P50)."
            " Best hour in your local time.")).pack(anchor="w", padx=8)
        self.tree = SortableTree(self.win, [
            ("item_id", "Item ID", 80, "e"),
            ("item_name", "Item", 230, "w"),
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
            (f"{r[0]}|{r[6]}", (r[0], full_name(_item_name(r[1]), r[6]), _num(r[2]),
                                _num(r[3]), format_money(r[4]), format_money(r[5]),
                                *kpi_cells(dict(zip(ITEM_KPI_COLUMNS, r[7:])))))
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
    "expired": "expired (it vanished when its time ran out)",
    "unknown": "unknown (it vanished close to its expiry: sold or expired)",
}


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
        ttk.Button(bar, text="Close", command=self.win.destroy).pack(side="right")
        ys.pack(side="right", fill="y", pady=8)
        self.tree.pack(fill="both", expand=True, padx=(8, 0), pady=8)
        self.raw_node = None
        self.fill()

    def _section(self, title: str):
        return self.tree.insert("", "end", text=title, open=True)

    def _add(self, parent, field: str, value) -> None:
        self.tree.insert(parent, "end", text=field, values=("" if value is None else str(value),))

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
            self._add(sec, "Result (estimated)", OUTCOME_TEXT.get(a["outcome"], a["outcome"]))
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
        self._snapshots: list[Snapshot] = []
        self._snap_sort: tuple[str, bool] = ("taken_at", True)
        self._auction_sort: tuple[str, bool] = ("auction_id", False)
        self.selected: Snapshot | None = None
        self.items_window: ItemsWindow | None = None
        self.status_window: DownloadStatusWindow | None = None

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
                           ("Download status...", "status"),
                           ("Unify by faction...", "unify"),
                           ("Clear database...", "clear_db")):
            cmd = {"refresh": self.refresh, "clear_db": self._confirm_clear,
                   "items": self.open_items, "status": self.open_status}.get(
                key, self.actions.get(key))
            if cmd:
                ttk.Button(buttons, text=label, command=cmd).pack(side="left", padx=(0, 6))

        panes = ttk.PanedWindow(self.root, orient="vertical")
        panes.pack(fill="both", expand=True, **pad)

        scans = ttk.LabelFrame(panes, text="Scans")
        scan_bar = ttk.Frame(scans)
        scan_bar.pack(fill="x", padx=4, pady=(4, 0))
        self.view_var = tk.StringVar(value="faction")
        ttk.Radiobutton(scan_bar, text="By faction (all houses of a faction together, per hour)",
                        value="faction", variable=self.view_var,
                        command=self._view_changed).pack(side="left")
        ttk.Radiobutton(scan_bar, text="By house", value="house", variable=self.view_var,
                        command=self._view_changed).pack(side="left", padx=(8, 16))
        ttk.Label(scan_bar, text="Faction:").pack(side="left")
        self.scan_faction_var = tk.StringVar(value="all")
        scan_faction = ttk.Combobox(scan_bar, textvariable=self.scan_faction_var, width=9,
                                    values=("all", "alliance", "horde", "neutral"),
                                    state="readonly")
        scan_faction.pack(side="left", padx=(4, 0))
        scan_faction.bind("<<ComboboxSelected>>", lambda _e: self._show_snapshots())
        self.snap_tree = SortableTree(scans, [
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
        ], self._sort_snapshots, height=8)
        self.snap_tree.tree.bind("<<TreeviewSelect>>", self._snapshot_selected)
        self.faction_tree = SortableTree(scans, [
            ("taken_at", "Data time", 130, "w"),
            ("faction", "Faction", 90, "w"),
            ("houses", "Houses", 60, "e"),
            ("auctions", "Auctions", 90, "e"),
            ("items", "Items", 70, "e"),
            ("total_value", "Total value", 180, "e"),
            ("new_auctions", "New", 80, "e"),
            ("ended_auctions", "Disappeared", 90, "e"),
            ("download_seconds", "Download time", 95, "e"),
        ], self._sort_snapshots, height=8)
        self.faction_tree.tree.bind("<<TreeviewSelect>>", self._snapshot_selected)
        self.faction_tree.pack(fill="both", expand=True, padx=4, pady=4)
        self._faction_scans: list[FactionScan] = []
        panes.add(scans, weight=1)

        detail = ttk.LabelFrame(panes, text="Auctions of the selected scan")
        bar = ttk.Frame(detail)
        bar.pack(fill="x", padx=4, pady=4)
        self.mode_var = tk.StringVar(value="listed")
        for text, value in (("All listed", "listed"), ("New", "new"),
                            ("Disappeared", "ended")):
            ttk.Radiobutton(bar, text=text, value=value, variable=self.mode_var,
                            command=self.load_auctions).pack(side="left", padx=(0, 8))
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
            entry.bind("<Return>", lambda _e: self.load_auctions())
        ttk.Button(bar, text="Filter", command=self.load_auctions).pack(side="left")
        ttk.Button(bar, text="Clear", command=self._clear_filters).pack(side="left", padx=4)
        self.count_var = tk.StringVar()
        ttk.Label(bar, textvariable=self.count_var).pack(side="right")
        self.compare_var = tk.StringVar()
        ttk.Label(detail, textvariable=self.compare_var).pack(anchor="w", padx=4)

        self.auction_tree = SortableTree(detail, [
            ("auction_id", "Auction ID", 100, "e"),
            ("item_id", "Item ID", 70, "e"),
            ("item_name", "Item", 190, "w"),
            ("quantity", "Quantity", 70, "e"),
            ("unit_price", "Unit price", 150, "e"),
            ("total_value", "Total", 160, "e"),
            ("time_left", "Time left", 90, "w"),
            ("first_seen", "First seen", 130, "w"),
            ("last_seen", "Last seen", 130, "w"),
            ("outcome", "Result", 80, "w"),
            ("house_id", "House ID", 70, "e"),
        ], self._sort_auctions, height=14)
        self.auction_tree.pack(fill="both", expand=True, padx=4, pady=(0, 4))
        self.auction_tree.tree.tag_configure("new", background="#c6efce", foreground="#006100")
        self.auction_tree.tree.bind("<Double-1>", self._auction_double_click)
        ttk.Label(detail, text="Double-click an auction to see everything known about it.",
                  foreground="#666").pack(anchor="w", padx=4, pady=(0, 4))
        panes.add(detail, weight=2)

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

    def _auction_double_click(self, event) -> None:
        tree = self.auction_tree.tree
        if tree.identify_region(event.x, event.y) == "heading":
            return  # a double click on a header sorts, it does not open
        iid = tree.identify_row(event.y)
        if iid and self.selected is not None:
            house_id, auction_id = (int(x) for x in iid.split("|"))
            self.open_auction(auction_id, house_id)

    def open_auction(self, auction_id: int, house_id: int | None = None
                     ) -> AuctionWindow | None:
        snapshot = self.selected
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
                " all neutral). New downloads are combined automatically.")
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
        self._snapshots = self.data.snapshots()
        self._faction_scans = self.data.faction_scans()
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
        if isinstance(self.selected, FactionScan):  # reload: its houses may have changed
            self.selected = next((f for f in self._faction_scans
                                  if f.id == self.selected.id), None)
        self._show_snapshots()
        tree = self._scan_tree().tree
        if self.selected is None and tree.get_children():
            tree.selection_set(tree.get_children()[0])
        else:
            self.load_auctions()

    def _scan_tree(self) -> SortableTree:
        return self.faction_tree if self.view_var.get() == "faction" else self.snap_tree

    def _view_changed(self) -> None:
        by_faction = self.view_var.get() == "faction"
        (self.snap_tree if by_faction else self.faction_tree).pack_forget()
        self._scan_tree().pack(fill="both", expand=True, padx=4, pady=4)
        self.selected = None
        self._show_snapshots()
        tree = self._scan_tree().tree
        if tree.get_children():
            tree.selection_set(tree.get_children()[0])
        else:
            self.load_auctions()

    def _show_snapshots(self) -> None:
        key, desc = self._snap_sort

        def sort_value(snap):
            value = getattr(snap, key, None)
            return (value is not None, value if value is not None else 0)

        faction = self.scan_faction_var.get()
        if self.view_var.get() == "faction":
            shown = [s for s in self._faction_scans if faction == "all" or s.faction == faction]
            rows = sorted(shown, key=sort_value, reverse=desc)
            self.faction_tree.set_rows([
                (s.id, (_time(s.taken_at), s.faction.capitalize(), s.houses, _num(s.auctions),
                        _num(s.items), format_money(s.total_value), _num(s.new_auctions),
                        _num(s.ended_auctions), _duration(s.download_seconds)))
                for s in rows])
            return
        shown = [s for s in self._snapshots if faction == "all" or s.faction == faction]
        rows = sorted(shown, key=sort_value, reverse=desc)
        self.snap_tree.set_rows([
            (str(s.id), (_time(s.taken_at), s.house_id, s.house, s.faction, _num(s.auctions),
                         _num(s.items), format_money(s.total_value), _num(s.new_auctions),
                         _num(s.ended_auctions), _duration(s.download_seconds)))
            for s in rows])

    def _sort_snapshots(self, key: str, descending: bool) -> None:
        self._snap_sort = (key, descending)
        self._show_snapshots()

    def _snapshot_selected(self, _event=None) -> None:
        sel = self._scan_tree().tree.selection()
        if not sel:
            return
        scans = self._faction_scans if self.view_var.get() == "faction" else self._snapshots
        self.selected = next((s for s in scans if str(s.id) == sel[0]), None)
        self.load_auctions()

    def _sort_auctions(self, key: str, descending: bool) -> None:
        self._auction_sort = (key, descending)
        self.load_auctions()

    def _clear_filters(self) -> None:
        self.auction_filter.delete(0, "end")
        self.item_filter.delete(0, "end")
        self.name_filter.delete(0, "end")
        self.load_auctions()

    def load_auctions(self) -> None:
        if self.items_window and self.items_window.alive():
            self.items_window.refresh()
        if self.selected is None:
            self.auction_tree.set_rows([])
            self.count_var.set("Select a scan above")
            self.compare_var.set("")
            return
        previous = self.data.previous_scan_time(self.selected)
        if isinstance(self.selected, FactionScan):
            members = self.data.faction_members(self.selected)
            self.compare_var.set(
                f"{self.selected.faction.capitalize()}: {len(members)} house(s) combined, each at"
                f" its latest scan of that hour. New (green) and Disappeared compare each house"
                f" with its previous hour" + (f" (up to {_time(previous)})." if previous
                                              else " (none yet: everything counts as new)."))
        elif previous:
            self.compare_var.set(
                f"New (green) and Disappeared compare this scan ({_time(self.selected.taken_at)})"
                f" with the previous scan of {self.selected.house} ({_time(previous)}).")
        else:
            self.compare_var.set("First scan of this house: there is no earlier scan to compare"
                                 " with, so every auction counts as new.")
        key, desc = self._auction_sort
        rows, total = self.data.auctions(
            self.selected, self.mode_var.get(),
            auction_ids=parse_ids(self.auction_filter.get()),
            item_ids=parse_ids(self.item_filter.get()),
            name=self.name_filter.get(),
            sort=key, descending=desc, limit=ROW_LIMIT)
        if isinstance(self.selected, FactionScan):
            prev = {h: (p if p is not None else -1)
                    for _sid, h, _ts, p in self.data.faction_members(self.selected)}

            def is_new(r):
                return r[7] > prev.get(r[11], r[7])
        else:
            ts = self.selected.taken_at

            def is_new(r):
                return r[7] == ts
        self.auction_tree.set_rows([
            (f"{r[11]}|{r[0]}", (r[0], r[1], full_name(_item_name(r[2]), r[10]), _num(r[3]),
                                 format_money(r[4]), format_money(r[5]), r[6] or "",
                                 _time(r[7]), _time(r[8]), r[9] or "", r[11]),
             ("new",) if is_new(r) else ())
            for r in rows])
        shown = f"{len(rows):,} of {total:,}" if total > len(rows) else f"{total:,}"
        self.count_var.set(f"Showing {shown} auctions")
