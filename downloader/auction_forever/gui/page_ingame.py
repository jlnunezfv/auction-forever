"""In-game scans: what the Auction Forever Scanner addon saw in the game's
auction house, and which of those auctions were matched with the API."""

from __future__ import annotations

import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QLineEdit, QPushButton, QSplitter,
                               QVBoxLayout, QWidget)

from .. import fmt, markets, preview
from ..ingame import MATCH_TEXT, TIME_LEFT_TEXT
from ..suffixes import full_name
from .page import Page
from .theme import colors
from .widgets import Card, Col, DataTable, card_row, label

MARK = {"matched": "✓", "ambiguous": "≈", "not_found": "–", "no_api": "…"}
MATCH_TIPS = {
    "matched": "Exactly one API auction has the same item, modifier, stack size and price:"
               " it is that auction (its seller is now known).",
    "ambiguous": "Several identical API auctions fit (the same stack posted more than once),"
                 " so it is not known which one it is.",
    "not_found": "No API auction fits: posted after the API download, or already gone.",
    "no_api": "No API download of this faction close enough in time yet. Tried again at"
              " every check.",
}
LIMIT = 5000  # rows shown at once (a scan can have hundreds of thousands): filter to narrow
API_RESULT = {"sold": "sold", "expired": "expired", "unknown": "gone (sold or expired)"}


def scan_rows(scans: list[dict]) -> list[dict]:
    for s in scans:
        s["duration"] = (s["finished_at"] - s["started_at"]) if s["finished_at"] else None
        market = markets.long_name(markets.key(s.get("server_type"), s.get("faction")))
        s["api"] = (f"{market}, {fmt.time_text(s['api_taken_at'])}"
                    if s["api_house_id"] else (s["note"] or ""))
        s["status_text"] = s["status"] + ("" if s["rows_stored"] or s["status"] != "complete"
                                          else " (summary only)")
    return scans


def auction_rows(rows: list[dict]) -> list[dict]:
    for r in rows:
        name = fmt.item_name(r["name"]) if r["name"] else f"Item {r['item_id']}"
        r["full_name"] = full_name(name, r["suffix"])
        r["mark"] = MARK.get(r["match"], "")
        r["match_text"] = MATCH_TEXT.get(r["match"], r["match"])
        r["time_left_text"] = TIME_LEFT_TEXT.get(r["time_left"], "")
        r["seller"] = r["seller"] or ""
        if r["match"] != "matched":
            r["api_now"] = ""
        elif r["ended_at"]:
            r["api_now"] = API_RESULT.get(r["outcome"], r["outcome"] or "gone")
        else:
            r["api_now"] = "still listed"
    return rows


class InGamePage(Page):
    key = "ingame"
    title = "In-game scans"
    subtitle = ("Scans made in the game by the Auction Forever Scanner addon. Every 5 minutes"
                " the window looks for the file the addon saves; when it is new it is copied,"
                " read and removed from SavedVariables, and each in-game auction is matched"
                " with the API auctions: ✓ matched, ≈ ambiguous"
                " (identical stacks), – not in the API. Matched auctions give the seller.")

    def __init__(self, shared, parent=None):
        super().__init__(shared, parent)
        self.check_button = QPushButton("Check now", objectName="Primary")
        self.check_button.setToolTip("Look for a new addon file now")
        self.check_button.clicked.connect(lambda: shared.action("ingame_check", True))
        folder = QPushButton("Copied files")
        folder.setToolTip("Open the folder with the copies of the addon file")
        folder.clicked.connect(lambda: shared.action("ingame_folder"))
        self.head_right.addWidget(folder)
        self.head_right.addWidget(self.check_button)

        self.notice = label(wrap=True, name="Notice")
        self.notice.setOpenExternalLinks(False)
        self.notice.linkActivated.connect(lambda _l: shared.go("settings"))
        self.add(self.notice)
        self.source = label(muted=True, wrap=True)
        self.add(self.source)
        self.cards = {
            "copy": Card("Last file copied", "When the addon file was last copied and read"),
            "scans": Card("In-game scans", "Scans stored from the addon file"),
            "latest": Card("Latest scan", "The newest in-game scan"),
            "match": Card("Matched with the API", "Auctions of the selected scan that are"
                          " exactly one API auction"),
        }
        self.add(card_row(list(self.cards.values())))

        split = QSplitter(Qt.Vertical)
        self.scans = DataTable("ingame_scans", [
            Col("started_at", "Scan started", "time", width=130),
            Col("duration", "Took", "dur", "From the start to the end of the scan"),
            Col("house_label", "House (in game)", width=110),
            Col("realm", "Realm", width=110),
            Col("character", "Character", width=110),
            Col("status_text", "Status", width=110),
            Col("auction_count", "Auctions", "num", "Auctions the addon counted"),
            Col("rows_stored", "Stored", "num", "Auctions kept in the file (the addon keeps"
                " them for its 10 newest complete scans)"),
            Col("matched", "✓ Matched", "num", MATCH_TIPS["matched"]),
            Col("ambiguous", "≈ Ambiguous", "num", MATCH_TIPS["ambiguous"]),
            Col("unmatched", "– Not matched", "num", "Not in the API or no API download yet"),
            Col("match_pct", "Matched %", "pct"),
            Col("api", "API download used", width=260),
            Col("imported_at", "Imported", "time", hidden=True, width=130),
            Col("scan_id", "Scan ID", hidden=True, width=160),
        ], self.prefs)
        self.scans.current_changed.connect(lambda _r: self._fill_auctions())
        self.scans.set_style(self._scan_style)
        split.addWidget(self.scans)

        lower = QWidget()
        box = QVBoxLayout(lower)
        box.setContentsMargins(0, 6, 0, 0)
        bar = QHBoxLayout()
        self.scan_title = label()
        self.scan_title.setStyleSheet("font-weight: 600;")
        bar.addWidget(self.scan_title)
        bar.addStretch(1)
        self.match = QComboBox()
        self.match.addItem("Every auction", "")
        for key in ("matched", "ambiguous", "not_found", "no_api"):
            self.match.addItem(f"{MARK[key]}  {MATCH_TEXT[key]}", key)
            self.match.setItemData(self.match.count() - 1, MATCH_TIPS[key], Qt.ToolTipRole)
        self.match.currentIndexChanged.connect(self._fill_auctions)
        bar.addWidget(self.match)
        self.filter = QLineEdit(placeholderText="Filter: item, modifier or seller")
        self.filter.setClearButtonEnabled(True)
        self.filter.returnPressed.connect(self._fill_auctions)
        self.filter.textChanged.connect(lambda t: t or self._fill_auctions())
        self.filter.setMinimumWidth(240)
        bar.addWidget(self.filter)
        self.count = label(muted=True)
        bar.addWidget(self.count)
        box.addLayout(bar)
        self.auctions = DataTable("ingame_auctions", [
            Col("mark", "", tip="✓ matched  ≈ ambiguous  – not in the API  … waiting for API",
                width=34),
            Col("match_text", "Match", width=120),
            Col("item_id", "Item ID", "id", hidden=True),
            Col("full_name", "Item + modifier", width=240),
            Col("quantity", "Units", "num"),
            Col("unit_price", "Buyout / unit", "money", width=125),
            Col("buyout", "Buyout (stack)", "money", width=125),
            Col("bid", "Current bid", "money", "Highest bid in the game (empty = no bids)",
                width=115),
            Col("min_bid", "Min bid", "money", hidden=True, width=115),
            Col("time_left_text", "Time left", width=85),
            Col("seller", "Seller", width=140),
            Col("auction_id", "API auction ID", "id", "The API auction it matched"),
            Col("candidates", "API candidates", "num", "API auctions that fit (more than 1 ="
                " ambiguous)"),
            Col("api_now", "In the API now", width=150, tip="What happened to the matched"
                " auction since, according to the API downloads"),
        ], self.prefs, row_menu=self._menu)
        self.auctions.set_style(self._auction_style)
        self.auctions.activated.connect(lambda r: shared.open_item(r["item_id"], r["suffix"]))
        box.addWidget(self.auctions, 1)
        legend = label("Double-click an auction to open its item sheet. Right-click for more."
                       " Green = matched with the API, orange = ambiguous.", muted=True)
        box.addWidget(legend)
        split.addWidget(lower)
        split.setStretchFactor(0, 2)
        split.setStretchFactor(1, 3)
        self.add(split, 1)

    # -- look ---------------------------------------------------------------
    def _scan_style(self, row):
        c = colors()
        if row.get("status") != "complete":
            return None, c["muted"]
        return None, None

    def _auction_style(self, row):
        c = colors()
        if row["match"] == "matched":
            return c["green_bg"], None
        if row["match"] == "ambiguous":
            return c["orange_bg"], None
        return None, c["muted"]

    def _menu(self, row):
        items = [("Open item sheet", lambda r: self.shared.open_item(r["item_id"], r["suffix"])),
                 ("Order book (with sellers)", lambda r: self.shared.open_item(
                     r["item_id"], r["suffix"], "book"))]
        if row and row.get("match") == "matched":
            items.append(("API auction details", self._show_auction))
        items.append(("Follow (watchlist)", lambda r: (
            self.shared.store.add(r["item_id"], r["suffix"]), self.shared.data_changed.emit())))
        return items

    def _show_auction(self, row) -> None:
        from .page_auctions import AuctionDialog

        scan = self.scans.current() or {}
        page = self.shared.window.pages["auctions"]
        AuctionDialog(page, self.data.region, row["house_id"], row["auction_id"],
                      scan.get("api_taken_at") or int(time.time()), self).exec()

    # -- data ---------------------------------------------------------------
    def refresh(self) -> None:
        state = self.shared.actions.get("ingame_state", lambda: {})()
        cfg = self.shared.actions.get("config", lambda: None)()
        folder = (getattr(cfg, "wow_addons_path", "") or getattr(cfg, "wow_savedvariables_path", "")
                  if cfg is not None else "")
        status = self.data.ingame_status()
        if preview.active():   # delta review 24-12, P2-1: the folders are read-only
            self.notice.setText(f"{preview.GAME_FILES_OFF} The scans already in the copy"
                                " are shown.")
            self.notice.show()
        elif not folder:
            self.notice.setText("Choose the AddOns folder of WoW: Forever, or the"
                                " SavedVariables folder, in <a href='#'>Settings</a> so the"
                                " window can find the addon's scans.")
            self.notice.show()
        elif state.get("problem"):
            self.notice.setText(state["problem"])
            self.notice.show()
        elif not state.get("files", True):
            self.notice.setText("No addon file yet. Install the addon (Settings), open the"
                                " auction house in the game and scan, then log out or type"
                                " /reload: the game saves the file only then.")
            self.notice.show()
        else:
            self.notice.hide()
        self._folder = folder
        self.show_check_state(state)

        copied = status["last_copy_at"]
        if copied:
            ago = fmt.duration(int(max(0, time.time() - copied)))
            self.cards["copy"].set(fmt.time_text(copied)[-5:], f"{ago} ago,"
                                   f" {fmt.time_text(copied)[:10]}")
        else:
            self.cards["copy"].set("never", "no addon file copied yet")
        scans = scan_rows(self.data.ingame_scans())
        complete = sum(1 for s in scans if s["status"] == "complete")
        self.cards["scans"].set(fmt.num(len(scans)), f"{complete:,} complete")
        latest = next((s for s in scans if s["status"] == "complete"), None)
        if latest:
            self.cards["latest"].set(fmt.time_text(latest["started_at"])[-5:],
                                     f"{fmt.time_text(latest['started_at'])[:10]}  ·  "
                                     f"{latest['house_label']}  ·  "
                                     f"{fmt.num(latest['auction_count'])} auctions")
        else:
            self.cards["latest"].set("–", "no complete scan yet")
        self.scans.set_rows(scans, keep="scan_id",
                           context=self.table_context(channel=None, every_market=True))
        if self.scans.current() is None:
            self.scans.select_first()
        self._fill_auctions()

    def show_check_state(self, state: dict | None = None) -> None:
        """The check button and the line with the file and the check times."""
        if state is None:
            state = self.shared.actions.get("ingame_state", lambda: {})()
        folder = getattr(self, "_folder", "")
        status = self.data.ingame_status()
        busy = state.get("busy")
        self.check_button.setEnabled(bool(folder) and not busy)
        self.check_button.setText("Checking..." if busy else "Check now")
        self.check_button.setToolTip(state.get("step") or "Look for a new addon file now")
        parts = []
        if status["source"]:
            parts.append(f"File: {status['source']}")
        if status["last_check_at"]:
            parts.append(f"last check {fmt.time_text(status['last_check_at'])[-5:]}")
        nxt = state.get("next")
        if folder and nxt:
            parts.append(f"next check ~{fmt.time_text(max(nxt, time.time()))[-5:]}")
        if busy and state.get("step"):
            parts.append(f"checking now: {state['step']}")
        elif state.get("pending"):
            parts.append("a download is running: checked when it ends")
        self.source.setText("  ·  ".join(parts))
        self.source.setVisible(bool(parts))

    def _fill_auctions(self) -> None:
        scan = self.scans.current()
        if scan is None:
            self.auctions.set_rows([])
            self.scan_title.setText("Select a scan")
            self.count.setText("")
            self.cards["match"].set("–", "")
            return
        self.scan_title.setText(f"Auctions of the scan of {fmt.time_text(scan['started_at'])}"
                                f"  ·  {scan['house_label']}, {scan['realm']}")
        stored = scan["rows_stored"] or 0
        if stored:
            pct = scan["matched"] / stored
            tone = "green" if pct >= 0.7 else "orange" if pct >= 0.3 else "red"
            self.cards["match"].set(f"{pct:.0%}", f"✓ {scan['matched']:,}  ≈ "
                                    f"{scan['ambiguous']:,}  – {scan['unmatched']:,}  of"
                                    f" {stored:,}", tone)
        else:
            self.cards["match"].set("–", "this scan has no auctions stored")
        self.load_async((scan["scan_id"], self.match.currentData() or "", self.filter.text()),
                        self._load_auctions, lambda r: self._show_auctions(scan, *r),
                        "auctions", channel="auctions")

    def _load_auctions(self, params):
        """In a thread: the auctions of a scan."""
        rows, total = self.data.ingame_auctions(*params, limit=LIMIT)
        return auction_rows(rows), total

    def _show_auctions(self, scan, rows, total) -> None:
        stored = scan["rows_stored"] or 0
        self.auctions.set_rows(rows, context=self.table_context(
            self.loaded_params("auctions"), channel="auctions", every_market=True))
        if stored:
            shown = f"first {len(rows):,} of {total:,}" if total > len(rows) else f"{total:,}"
            self.count.setText(f"{shown} auctions" + (f" (of {stored:,})" if total != stored
                                                       else ""))
        elif scan["status"] == "complete":
            self.count.setText("The addon keeps the auctions of its 10 newest complete scans"
                               " only; this one has the summary.")
        else:
            self.count.setText(scan["note"] or f"Scan {scan['status']}.")

    def main_table(self):
        return self.auctions
