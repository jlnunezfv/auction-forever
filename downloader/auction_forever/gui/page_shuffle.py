"""Crafting Shuffle: recipes whose item is worth more disenchanted than it
costs to craft (shuffle.py)."""

from __future__ import annotations

from PySide6.QtWidgets import (QCheckBox, QComboBox, QHBoxLayout, QLineEdit, QPushButton,
                               QSpinBox, QSplitter, QVBoxLayout, QWidget)
from PySide6.QtCore import Qt

from .. import crafting, dbfiles, fmt, shuffle, tsm_data
from .page import Page
from .page_crafting import risk_text
from .theme import colors
from .widgets import Col, DataTable, label

ALL = "All professions"


class ShufflePage(Page):
    key = "shuffle"
    title = "Crafting Shuffle"
    subtitle = ("Craft, disenchant, sell the materials: the recipes whose item is worth more"
                " disenchanted than its reagents cost. Shuffle margin = disenchant value - craft"
                " cost. The craft cost is the same as on the Crafting page (reagents bought"
                " from the order book unit by unit, or from a vendor when cheaper). The"
                " disenchant value is the average materials the item gives, from the"
                " disenchanting table of your own TradeSkillMaster install, at the app's price"
                " that sells within the Crafting hours, after the auction house cut. Green"
                " rows pay; orange ones pay but their materials need many days to sell."
                " Choose how many crafts to price: buying many walks the order book further."
                " Price risk: reagent prices swing a lot from day to day and tend to come back"
                " to their usual level, while disenchanting materials are steadier, so a margin"
                " seen at today's prices is often gone tomorrow (on your auction house a third"
                " of the shuffles that paid on one day paid on fewer than half of the days)."
                " \"Margin at 80 %\" is the margin you still make with 80 % chance while you buy"
                " the reagents and sell the materials, and \"Chance of profit\" the chance of"
                " any margin, from each item's usual price and swing in the daily prices."
                " Green rows pay even at 80 %; orange ones pay only at today's prices, or their"
                " materials sell slowly. \"Mats vs usual\" and \"Buy mats\" say whether the"
                " reagents are cheap or expensive now. \"Only profitable\" also needs the margin"
                " at 80 % (Settings). Formulas & methodology, sections 19 and 20 explain it"
                " all; Settings, Crafting holds the thresholds.")

    def __init__(self, shared, parent=None):
        super().__init__(shared, parent)
        self.prices = None
        self.all_rows: list[dict] = []
        bar = QHBoxLayout()
        self.profession = QComboBox()
        self.profession.addItem(ALL)
        self.profession.currentTextChanged.connect(lambda _t: self._filter())
        bar.addWidget(label("Profession:"))
        bar.addWidget(self.profession)
        self.known = QComboBox()
        for text, data in (("Known and unknown", ""), ("Known (any of my characters)", "known"),
                           ("Unknown", "unknown")):
            self.known.addItem(text, data)
        self.known.currentIndexChanged.connect(lambda _i: self._filter())
        bar.addWidget(label("Known:"))
        bar.addWidget(self.known)
        self.only_de = QCheckBox("Only disenchantable")
        self.only_de.setChecked(True)
        self.only_de.setToolTip("Hide recipes whose item cannot be disenchanted (not armor or"
                                " a weapon, not uncommon to epic)")
        self.only_de.toggled.connect(lambda _on: self._filter())
        bar.addWidget(self.only_de)
        self.only_profit = QCheckBox("Only profitable")
        self.only_profit.setChecked(bool(self.prefs["shuffle_only_profit"]))
        self.only_profit.setToolTip("Only a shuffle margin above 0 and at least the minimums"
                                    " of Settings, Crafting (gold per craft and %)")
        self.only_profit.toggled.connect(self._profit_toggled)
        bar.addWidget(self.only_profit)
        bar.addWidget(label("Crafts:"))
        self.crafts = QSpinBox(minimum=1, maximum=10000, value=1)
        self.crafts.setToolTip("How many crafts to price: the reagents are bought from the"
                               " order book for that many (more crafts cost more per craft),"
                               " and the materials' days to sell grow with them")
        self.crafts.editingFinished.connect(self.refresh)
        bar.addWidget(self.crafts)
        self.search = QLineEdit(placeholderText="Search recipe or item")
        self.search.textChanged.connect(lambda _t: self._filter())
        bar.addWidget(self.search, 1)
        refresh = QPushButton("Refresh")
        refresh.setToolTip("Read the prices and recipes again")
        refresh.clicked.connect(self.refresh)
        bar.addWidget(refresh)
        self.layout_.addLayout(bar)
        self.info = label(muted=True, wrap=True)
        self.add(self.info)

        self.table = DataTable("shuffle", [
            Col("recipe_id", "Recipe ID", "id", hidden=True),
            Col("item_id", "Item ID", "id", hidden=True),
            Col("known", "Known", "dot", "Green: one of your characters knows the recipe;"
                " red: none does. Point at the dot to see who.", 54),
            Col("name", "Recipe", width=220),
            Col("profession", "Profession", width=110),
            Col("item_level", "Item level", "num"),
            Col("made", "Makes", "rate", "Items one craft makes (average)", hidden=True),
            Col("cost", "Craft cost", "money", "Reagents of the crafts: the cheapest of the"
                " order book now, or a vendor when cheaper; reagents you hold count at what"
                " they would sell for", 120),
            Col("disenchant", "Disenchant value", "money", "Average materials the crafted"
                " items give when disenchanted, at their auction house value (after the cut,"
                " Settings, Crafting)", 120),
            Col("shuffle", "Shuffle margin", "money", "Disenchant value - craft cost", 120),
            Col("margin", "Margin %", "signed", "Shuffle margin / craft cost"),
            Col("margin_conf", "Margin at 80 %", "money", "Margin you still make with the chance"
                " of Settings, Crafting (80 %) while reagent and material prices move as they"
                " did in the last days (Formulas & methodology, section 20). Below 0: the"
                " margin depends on today's prices", 120),
            Col("chance", "Chance of profit", "pct", "Chance the shuffle still pays when the"
                " reagents are bought and the materials sold (section 20)", 90),
            Col("vs_usual", "Mats vs usual", "signed", "Reagents bought from the auction house"
                " now compared with their usual price: above 0 = more expensive than usual"),
            Col("buy_timing", "Buy mats", tip="Cheap now: buy; Expensive now: wait (prices"
                " usually come back, half the gap in about two days); Usual price", width=140),
            Col("expected_cost", "Expected cost", "money", "Craft cost expected when you buy the"
                " reagents (their gap to the usual price shrinks meanwhile)", 120, hidden=True),
            Col("materials", "Disenchants into", tip="Average materials of what the crafts"
                " make, per craft", width=260),
            Col("mat_days", "Materials sell in (days)", "rate", "Days the slowest material"
                " needs to sell the units of the crafts shown at its usual pace"),
            Col("ah", "Sell item instead", "money", "What the crafted items sell for at the"
                " auction house (after the cut and the expected deposit loss): when it is"
                " more, selling beats disenchanting", 120),
            Col("known_by", "Known by", width=140, hidden=True),
            Col("category", "Category", hidden=True),
        ], self.prefs, row_menu=self._menu)
        self.table.set_style(self._style)
        self.table.current_changed.connect(lambda _r: self._show_detail())
        self.table.activated.connect(lambda r: shared.open_item(r["item_id"]))

        detail = QWidget()
        dl = QVBoxLayout(detail)
        dl.setContentsMargins(0, 6, 0, 0)
        self.summary = label("Pick a recipe above.", wrap=True)
        dl.addWidget(self.summary)
        split = QSplitter(Qt.Horizontal)
        self.reagents = DataTable("shuffle_reagents", [
            Col("item_id", "Item ID", "id", hidden=True),
            Col("name", "Reagent", width=180),
            Col("need", "Needed", "num"),
            Col("source", "Buy from", width=110),
            Col("unit_price", "Unit price", "money", width=110),
            Col("cost", "Cost", "money", width=110),
            Col("short", "Missing in the book", "num", "Units the order book cannot give now",
                hidden=True),
            Col("usual_price", "Usual price", "money", "Median of the daily lowest prices", 110),
            Col("vs_usual", "Now vs usual", "signed", "Cheapest unit now / usual price - 1"),
            Col("volatility", "Swing", "pct", "How much its price moves around the usual price"),
            Col("advice", "Advice", width=150),
        ], self.prefs)
        self.reagents.activated.connect(lambda r: shared.open_item(r["item_id"]))
        self.de_mats = DataTable("shuffle_materials", [
            Col("item_id", "Item ID", "id", hidden=True),
            Col("name", "Disenchanting material", width=180),
            Col("per_item", "Per item (avg)", "rate", "Average units one item gives"
                " (TradeSkillMaster's table for its class, quality and item level)"),
            Col("units", "Units (avg)", "rate", "Average units of all the crafts shown"),
            Col("unit_value", "Unit value", "money", "Price that sells within the Crafting"
                " hours, after the cut when set in Settings", 110),
            Col("value", "Value", "money", width=110),
            Col("velocity", "Sales / hour", "rate"),
            Col("sell_days", "Sells in (days)", "rate", "Units / sales a day"),
            Col("usual_price", "Usual price", "money", "Median of the daily lowest prices", 110),
            Col("vs_usual", "Now vs usual", "signed", "Cheapest unit now / usual price - 1"),
            Col("volatility", "Swing", "pct", "How much its price moves around the usual price"),
        ], self.prefs)
        self.de_mats.activated.connect(lambda r: shared.open_item(r["item_id"]))
        split.addWidget(self.reagents)
        split.addWidget(self.de_mats)
        dl.addWidget(split, 1)

        main = QSplitter(Qt.Vertical)
        main.addWidget(self.table)
        main.addWidget(detail)
        main.setSizes([560, 280])
        self.add(main, 1)

    # -- loading ------------------------------------------------------------------------------
    def refresh(self) -> None:
        get = self.shared.actions.get("config")
        cfg = get() if get else None
        self.load_async((self.shared.ctx.market, self.data.region, self.crafts.value(),
                         cfg.wow_addons_path if cfg else "", cfg.tsm_path if cfg else ""),
                        self._load, self._show, "recipes and prices")

    def _load(self, params):
        market, region, crafts, addons, tsm_path = params
        conn = dbfiles.connect_ro(self.data.db_path)
        try:
            prices = crafting.load(conn, region, market)
            rows = shuffle.analyze(prices, crafts)
            status = crafting.status(conn)
            status["tsm"] = tsm_data.status_text(conn)
        finally:
            conn.close()
        status["tsm_folder"] = str(tsm_data.folder(addons, tsm_path) or "")
        return prices, rows, status

    def _show(self, result) -> None:
        self.prices, self.all_rows, status = result
        current = self.profession.currentText()
        self.profession.blockSignals(True)
        self.profession.clear()
        names = sorted({r["profession"] for r in self.all_rows if r["profession"]})
        self.profession.addItems([ALL] + names)
        self.profession.setCurrentText(current if current in names else ALL)
        self.profession.blockSignals(False)
        de = sum(1 for r in self.all_rows if r["disenchantable"])
        paying = sum(1 for r in self.all_rows if (r["shuffle"] or 0) > 0)
        if not status["recipes"]:
            text = ("No recipe yet: open the profession windows in the game with Price Broker"
                    " Forever installed (see the Crafting page).")
        elif not status["rules"]:
            text = ("No disenchanting table: the app reads it from your TradeSkillMaster"
                    " install (Settings, Price Broker Forever addon, TradeSkillMaster folder)."
                    " Without it no item has a disenchant value.")
        else:
            text = (f"{len(self.all_rows):,} recipes make an item; {de:,} of the items can be"
                    f" disenchanted; {paying:,} have a positive shuffle margin now.")
        self.info.setText(f"{text} {status['tsm']}  ·  {self.shared.context_text()}")
        self._filter()

    def _filter(self) -> None:
        rows = list(self.all_rows)
        prof = self.profession.currentText()
        if prof and prof != ALL:
            rows = [r for r in rows if r["profession"] == prof]
        known = self.known.currentData()
        if known == "known":
            rows = [r for r in rows if r["known"]]
        elif known == "unknown":
            rows = [r for r in rows if not r["known"]]
        if self.only_de.isChecked():
            rows = [r for r in rows if r["disenchantable"]]
        if self.only_profit.isChecked():
            rows = [r for r in rows if shuffle.passes(r)]
        text = self.search.text().strip().lower()
        if text:
            rows = [r for r in rows if text in (r["name"] or "").lower()
                    or text in (r["item_name"] or "").lower()]
        self.table.set_rows(rows, keep="recipe_id", context=self.table_context(self.loaded_params()))
        self.table.set_empty("No recipe yet (see above)." if not self.all_rows
                             else "No recipe matches the filters.")
        self._show_detail()

    def _profit_toggled(self, on: bool) -> None:
        self.prefs["shuffle_only_profit"] = bool(on)
        self._filter()

    def _style(self, row):
        c = colors()
        s = row.get("shuffle")
        if s is None:
            return None, c.get("muted")
        if s > 0:
            risky = row.get("margin_conf") is not None and row["margin_conf"] <= 0
            return None, c.get("orange") if row.get("slow") or risky else c.get("green")
        return None, None

    # -- the selected recipe ------------------------------------------------------------
    def _show_detail(self) -> None:
        row = self.table.current()
        if not row or self.prices is None:
            self.summary.setText("Pick a recipe above.")
            self.reagents.set_rows([])
            self.de_mats.set_rows([])
            return
        n = row["crafts"]
        recipe = {"recipe_id": row["recipe_id"], "item_id": row["item_id"],
                  "out_min": row["made"], "out_max": row["made"]}
        self.reagents.set_rows(crafting.materials(self.prices, row["recipe_id"], n))
        self.de_mats.set_rows(shuffle.de_materials(self.prices, recipe, n))
        parts = [f"<b>{row['name']}</b> ({row['profession']}): {n} craft(s) make"
                 f" {row['made'] * n:g} x {row['item_name']}."]
        if not row["disenchantable"]:
            parts.append("This item cannot be disenchanted.")
        if row["cost"] is not None:
            parts.append(f"Craft cost: {fmt.format_money(row['cost'])}.")
        if row["disenchant"] is not None:
            parts.append(f"Disenchant value: {fmt.format_money(row['disenchant'])}"
                         + ("" if row["de_complete"] else " (a material has no price)") + ".")
        if row["shuffle"] is not None:
            parts.append(f"<b>Shuffle margin: {fmt.format_money(row['shuffle'])}</b>"
                         + (f" ({row['margin']:+.0%})." if row["margin"] is not None else "."))
        if row["ah"] is not None and row["disenchant"] is not None:
            parts.append("Selling the item at the auction house gives more"
                         f" ({fmt.format_money(row['ah'])})." if row["ah"] > row["disenchant"]
                         else "Disenchanting beats selling the item.")
        if row.get("slow"):
            parts.append(f"The materials need about {row['mat_days']:,.1f} days to sell.")
        if row.get("margin_conf") is not None:
            parts.append(risk_text({"profit_conf": row["margin_conf"], "chance": row["chance"],
                                    "vs_usual": row["vs_usual"],
                                    "buy_timing": row["buy_timing"],
                                    "profit_sd": row["margin_sd"]}, "margin"))
        if row["known_by"]:
            parts.append(f"Known by {row['known_by']}.")
        parts.append("Disenchanting needs an enchanter with enough skill.")
        self.summary.setText(" ".join(parts))

    def _menu(self, row):
        items = [("Open item sheet", lambda r: self.shared.open_item(r["item_id"])),
                 ("Order book", lambda r: self.shared.open_item(r["item_id"], None, "book")),
                 ("Open on the Crafting page", lambda r: self._to_crafting(r))]
        return items

    def _to_crafting(self, row) -> None:
        window = self.shared.window
        if window is None:
            return
        window.go("crafting")
        page = window.pages.get("crafting")
        if page is not None:
            page.search.setText(row["name"])
