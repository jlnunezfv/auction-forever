"""Dashboard window (Tkinter, included with Python).

Top: the status of the downloader and buttons.
Middle: one row per scan (a house's data refresh) with its totals.
Bottom: the auctions of the selected scan: all listed, new, or disappeared,
filterable by auction id and item id, sortable by clicking a column header.
"""

from __future__ import annotations

import queue
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import messagebox, ttk
from typing import Callable

from .dashboard_data import DashboardData, Snapshot, format_money, parse_ids
from .ratelimit import BLIZZARD_PER_HOUR, BLIZZARD_PER_SECOND

ROW_LIMIT = 2000


def _time(ts: int | None) -> str:
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M") if ts else ""


def _num(value) -> str:
    return "" if value is None else f"{value:,}"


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

    def set_rows(self, rows: list[tuple[str, tuple]]) -> None:
        selected = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        for iid, values in rows:
            self.tree.insert("", "end", iid=iid, values=values)
        if selected and self.tree.exists(selected[0]):
            self.tree.selection_set(selected[0])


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
        self.status_var = tk.StringVar(value="Starting...")
        self.last_var = tk.StringVar(value="Last data refresh: none yet")
        ttk.Label(top, textvariable=self.last_var, font=("Segoe UI", 11, "bold")).pack(anchor="w")
        ttk.Label(top, textvariable=self.status_var, wraplength=1000).pack(anchor="w")
        buttons = ttk.Frame(top)
        buttons.pack(anchor="w", pady=(4, 0))
        for label, key in (("Download now", "download"), ("Refresh view", "refresh"),
                           ("Open data folder", "data_folder"), ("Edit settings", "settings"),
                           ("Reload settings", "reload"), ("Clear database...", "clear_db")):
            cmd = {"refresh": self.refresh, "clear_db": self._confirm_clear}.get(
                key, self.actions.get(key))
            if cmd:
                ttk.Button(buttons, text=label, command=cmd).pack(side="left", padx=(0, 6))

        panes = ttk.PanedWindow(self.root, orient="vertical")
        panes.pack(fill="both", expand=True, **pad)

        scans = ttk.LabelFrame(panes, text="Scans (one row per auction house data refresh)")
        self.snap_tree = SortableTree(scans, [
            ("taken_at", "Data time", 130, "w"),
            ("house", "Auction house", 190, "w"),
            ("faction", "Faction", 80, "w"),
            ("auctions", "Auctions", 80, "e"),
            ("items", "Items", 70, "e"),
            ("total_value", "Total value", 170, "e"),
            ("new_auctions", "New", 70, "e"),
            ("ended_auctions", "Disappeared", 90, "e"),
        ], self._sort_snapshots, height=8)
        self.snap_tree.pack(fill="both", expand=True, padx=4, pady=4)
        self.snap_tree.tree.bind("<<TreeviewSelect>>", self._snapshot_selected)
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
        ], self._sort_auctions, height=14)
        self.auction_tree.pack(fill="both", expand=True, padx=4, pady=(0, 4))
        panes.add(detail, weight=2)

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

    def _tick(self) -> None:
        self.refresh_api_usage()  # the hour and 24 h windows move on their own
        self.root.after(60_000, self._tick)

    def refresh(self) -> None:
        self.refresh_api_usage()
        self._snapshots = self.data.snapshots()
        if self._snapshots:
            latest = max(s.taken_at for s in self._snapshots)
            current = [s for s in self._snapshots if s.taken_at == latest]
            self.last_var.set(
                f"Last data refresh: {_time(latest)}   ·   "
                f"{sum(s.auctions for s in current):,} auctions   ·   "
                f"{format_money(sum(s.total_value or 0 for s in current))}")
        self._show_snapshots()
        if self.selected is None and self._snapshots:
            first = self.snap_tree.tree.get_children()
            if first:
                self.snap_tree.tree.selection_set(first[0])
        else:
            self.load_auctions()

    def _show_snapshots(self) -> None:
        key, desc = self._snap_sort

        def sort_value(snap):
            value = getattr(snap, key)
            return (value is not None, value if value is not None else 0)

        rows = sorted(self._snapshots, key=sort_value, reverse=desc)
        self.snap_tree.set_rows([
            (str(s.id), (_time(s.taken_at), s.house, s.faction, _num(s.auctions),
                         _num(s.items), format_money(s.total_value), _num(s.new_auctions),
                         _num(s.ended_auctions)))
            for s in rows])

    def _sort_snapshots(self, key: str, descending: bool) -> None:
        self._snap_sort = (key, descending)
        self._show_snapshots()

    def _snapshot_selected(self, _event=None) -> None:
        sel = self.snap_tree.tree.selection()
        if not sel:
            return
        self.selected = next((s for s in self._snapshots if str(s.id) == sel[0]), None)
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
        if self.selected is None:
            self.auction_tree.set_rows([])
            self.count_var.set("Select a scan above")
            return
        key, desc = self._auction_sort
        rows, total = self.data.auctions(
            self.selected, self.mode_var.get(),
            auction_ids=parse_ids(self.auction_filter.get()),
            item_ids=parse_ids(self.item_filter.get()),
            name=self.name_filter.get(),
            sort=key, descending=desc, limit=ROW_LIMIT)
        self.auction_tree.set_rows([
            (str(r[0]), (r[0], r[1], r[2] or "(name not loaded yet)", _num(r[3]),
                         format_money(r[4]), format_money(r[5]), r[6] or "", _time(r[7]),
                         _time(r[8]), r[9] or ""))
            for r in rows])
        shown = f"{len(rows):,} of {total:,}" if total > len(rows) else f"{total:,}"
        self.count_var.set(f"Showing {shown} auctions")
