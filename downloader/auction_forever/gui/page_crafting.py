"""Crafting: which recipes pay at the current prices, and the craft list that
becomes the Broker Buy list (crafting.py)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QLineEdit, QMenu, QMessageBox,
                               QPushButton, QSpinBox, QSplitter, QTabWidget, QToolButton, QVBoxLayout,
                               QWidget)

from .. import crafting, dbfiles, fmt, markets, matrisk, preview, tsm_data
from .core import saved_text
from .page import Page
from .theme import colors
from .widgets import Col, DataTable, label

ALL = "All professions"
KNOWN_ANY, KNOWN_NONE = "\x00any", "\x00none"   # Known by filter choices (not character names)
# unknown recipes by how they are learnt (crafting.learn)
KNOWN_TRAINER, KNOWN_AH, KNOWN_AH_NOW, KNOWN_BOP = ("\x00trainer", "\x00ah", "\x00ahnow",
                                                    "\x00bop")


def risk_text(risk: dict, what: str) -> str:
    """Section 20 in words, for the summary of the selected recipe."""
    if not matrisk.ENABLED or risk.get("profit_conf") is None:
        return ""
    conf = f"{matrisk.CONFIDENCE:.0%}"
    out = [f"<b>Price risk:</b> with {conf} chance the {what} is at least"
           f" {fmt.format_money(risk['profit_conf'])}; chance of any {what}:"
           f" {risk['chance']:.0%}."]
    if risk.get("vs_usual") is not None:
        rel = risk["vs_usual"]
        out.append(f"The reagents cost {abs(rel):.0%} {'more' if rel > 0 else 'less'} than"
                   " usual now" + (f" ({risk['buy_timing'].lower()})."
                                   if risk.get("buy_timing") else "."))
    if risk["profit_conf"] <= 0 < (risk.get("profit_sd") or 0):
        out.append(f"The {what} depends on today's prices holding: risky.")
    return " ".join(out)


class CraftingPage(Page):
    key = "crafting"
    title = "Crafting"
    subtitle = ("Which recipes pay right now. What one craft is worth at the auction house"
                " (after the units listed below your price sell), at a vendor and disenchanted,"
                " against its reagents bought from the order book, unit by unit, so buying many"
                " costs more. Filter by profession, by character and by known or unknown"
                " recipes; select one or more recipes (Ctrl / Shift + click), choose how many"
                " crafts and add them to the craft list: its reagents go to the Broker Buy tab"
                " of the characters you choose. Recipes are recorded by Price Broker Forever"
                " when you open a profession window in the game."
                " Price risk: reagent prices swing a lot from day to day (on your auction"
                " house about 17 % a day, and they tend to come back to their usual level),"
                " so today's profit is only one draw. \"Profit at 80 %\" is the profit you"
                " still make with 80 % chance while the reagents are bought and the item"
                " sold, and \"Chance of profit\" the chance of any profit, from the daily"
                " prices of each reagent and item (its usual price and how much it swings)."
                " Green rows pay even at 80 %; orange rows pay at today's prices but not"
                " safely. \"Mats vs usual\" and \"Buy mats\" tell you whether the reagents"
                " are cheap or expensive now compared with their usual price: when they are"
                " expensive, waiting usually brings them back (half of the gap in about two"
                " days). The selected recipe shows every reagent's usual price, swing and"
                " advice. Formulas & methodology, section 20 explains it all; Settings,"
                " Crafting holds every number.")

    def __init__(self, shared, parent=None):
        super().__init__(shared, parent)
        self.prices = None
        self.all_rows: list[dict] = []
        # ECO-F2/F3: the (region, market) the recipes and the craft list shown
        # were read for, and the one of the load in flight (None when none).
        # Add to craft list, Set, Remove and Clear write only to the context
        # shown, and only while it is still the active region and market
        # (same guard as Buy, Flips: page_lists.OpportunitiesPage).
        self._shown_context: tuple[str, str] | None = None
        self._loading_context: tuple[str, str] | None = None
        shared.context_changed.connect(self._context_check)
        bar = QHBoxLayout()
        self.profession = QComboBox()
        self.profession.addItem(ALL)
        self.profession.currentTextChanged.connect(lambda _t: self._filter())
        bar.addWidget(label("Profession:"))
        bar.addWidget(self.profession)
        self.character = QComboBox()
        self.character.setToolTip("Known or unknown recipes: all, the ones any of your"
                                  " characters knows, the ones none knows, or the ones one"
                                  " character knows (as Price Broker Forever saw them in the"
                                  " profession window)")
        self._fill_characters([])
        self.character.currentIndexChanged.connect(lambda _i: self._filter())
        bar.addWidget(label("Known:"))
        bar.addWidget(self.character)
        self.profitable = QComboBox()
        for text, rule in (("All recipes", ""), ("Profit in gold", "gold"),
                           ("Margin %", "pct"), ("Profit at 80 % chance", "conf")):
            self.profitable.addItem(text, rule)
        self.profitable.setToolTip("Only profitable: profit per craft or margin at least the"
                                   " minimum of Settings, Crafting (after the auction house"
                                   " cut and the deposit). \"Profit at 80 % chance\": the"
                                   " profit still holds with the chance of Settings, Crafting"
                                   " while the material prices move (Formulas & methodology,"
                                   " section 20)")
        rule = self.prefs["craft_profit_rule"]
        self.profitable.setCurrentIndex(max(0, self.profitable.findData(rule or "")))
        self.profitable.currentIndexChanged.connect(lambda _i: self._rule_changed())
        bar.addWidget(label("Only profitable:"))
        bar.addWidget(self.profitable)
        self.search = QLineEdit(placeholderText="Search recipe or item")
        self.search.textChanged.connect(lambda _t: self._filter())
        bar.addWidget(self.search, 1)
        self.send_button = QPushButton("Send to addon")
        self.send_button.setToolTip("Send the craft list to Price Broker Forever: what to buy"
                                    " (Broker Buy tab), what to buy from vendors and what to"
                                    " craft. Type /reload in the game to load it.")
        self.send_button.clicked.connect(self._send)
        bar.addWidget(self.send_button)
        refresh = QPushButton("Refresh")
        refresh.setToolTip("Read the prices and recipes again")
        refresh.clicked.connect(self.refresh)
        bar.addWidget(refresh)
        self.layout_.addLayout(bar)
        bar2 = QHBoxLayout()
        self.cost_min = self._money_filter("min", "Material cost per craft at least this")
        self.cost_max = self._money_filter("max", "Material cost per craft at most this")
        self.profit_min = self._money_filter("min", "Profit per craft at least this (after the"
                                             " auction house cut and the deposit)")
        bar2.addWidget(label("Material cost from"))
        bar2.addWidget(self.cost_min)
        bar2.addWidget(label("to"))
        bar2.addWidget(self.cost_max)
        bar2.addSpacing(12)
        bar2.addWidget(label("Profit at least"))
        bar2.addWidget(self.profit_min)
        self.filter_note = label(muted=True)
        bar2.addWidget(self.filter_note)
        bar2.addStretch(1)
        self.layout_.addLayout(bar2)
        self.info = label(muted=True, wrap=True)
        self.add(self.info)

        self.table = DataTable("crafting", [
            Col("recipe_id", "Recipe ID", "id", hidden=True),
            Col("item_id", "Item ID", "id", hidden=True),
            Col("known", "Known", "dot", "Green: one of your characters knows the recipe;"
                " red: none does. Point at the dot to see who.", 54),
            Col("name", "Recipe", width=220),
            Col("profession", "Profession", width=110),
            Col("category", "Category", hidden=True),
            Col("made", "Makes", "rate", "Items one craft makes (average)"),
            Col("ah", "AH value", "money", "What one craft sells for at the auction house"
                " after the cut and the expected deposit loss (price that sells within the"
                " hours set in Settings, Crafting)",
                120),
            Col("ah_fees", "AH costs", "money", "Auction house cut plus the deposit you lose"
                " when it does not sell (expected), per craft", 110, hidden=True),
            Col("vendor", "Vendor value", "money", "What a vendor pays for one craft", 110),
            Col("disenchant", "Disenchant value", "money", "Average materials one craft gives"
                " when disenchanted, at their auction house value after the cut", 120),
            Col("cost", "Material cost", "money", "Reagents of one craft: the cheapest of the"
                " order book now, or a vendor when cheaper; reagents you hold count at what"
                " they would sell for", 120),
            Col("profit", "Profit", "money", "Best use minus material cost (today's prices)", 120),
            Col("margin", "Margin", "signed", "Profit / material cost"),
            Col("profit_conf", "Profit at 80 %", "money", "Profit you still make with the chance"
                " of Settings, Crafting (80 %) while reagent and item prices move as they did"
                " in the last days: expected profit - z x its spread (Formulas & methodology,"
                " section 20). Below 0: the profit depends on today's prices", 120),
            Col("chance", "Chance of profit", "pct", "Chance the craft still pays when the"
                " reagents are bought and the item sold (section 20)", 90),
            Col("vs_usual", "Mats vs usual", "signed", "Reagents bought from the auction house"
                " now compared with their usual price (median of the daily prices): above 0 ="
                " more expensive than usual"),
            Col("buy_timing", "Buy mats", tip="Cheap now: buy; Expensive now: wait (prices"
                " usually come back to their usual level, half the gap in about two days);"
                " Usual price", width=140),
            Col("expected_cost", "Expected cost", "money", "Material cost expected when you buy"
                " the reagents (their gap to the usual price shrinks meanwhile)", 120,
                hidden=True),
            Col("cost_risk", "Cost swing", "pct", "Spread of the material cost as a share of"
                " it (one standard deviation)", hidden=True),
            Col("batch_crafts", "Best batch", "num", "Number of crafts with the most profit"
                " when each extra craft sells for less (more units than the market takes"
                " in a few days) and its reagents cost more (the order book walked further)",
                90),
            Col("batch_profit", "Batch profit", "money", "Profit of the best batch", 120),
            Col("batch_days", "Batch sells in (days)", "rate", "Days until the best batch"
                " sells at the usual pace, after the units listed now at or below its price",
                hidden=True),
            Col("lowest_now", "Lowest listed", "money", "Cheapest auction of the item now"
                " (order book of the latest download)", 110),
            Col("competing", "Listed at or below", "num", "Units of the item listed now at or"
                " below the price used: they sell before yours"),
            Col("sell_days", "Sells in (days)", "rate", "Days until what one craft makes sells"
                " at the usual pace, after the units listed now at or below the price"),
            Col("best_use", "Best use", width=100),
            Col("learn_from", "Learn from", tip="How to learn it: a trainer (seen there by"
                " Price Broker Forever, or likely when no item teaches it), a recipe item sold"
                " on the auction house (listed now or not) or a soulbound recipe item (drop,"
                " quest, reputation: cannot be bought)", width=200),
            Col("learn_cost", "Learn cost", "money", "Trainer price, or the cheapest auction"
                " of the recipe item now", 110),
            Col("learn_listed", "Recipes listed", "num", "Recipe items for sale now",
                hidden=True),
            Col("payback", "Pays back after", "num", "Crafts needed to earn back the learn"
                " cost (learn cost / profit per craft)"),
            Col("velocity", "Sales / hour", "rate", "Units of the item sold per hour in this"
                " market"),
            Col("grade", "Confidence", tip="Of the item's sell price: A reliable, B"
                " approximate, C little data"),
            Col("listed", "Listed now", "num", hidden=True),
            Col("item_level", "Item level", "num", hidden=True),
            Col("known_by", "Known by", width=140, hidden=True),
            Col("price_how", "AH price used", hidden=True),
        ], self.prefs, row_menu=self._menu)
        self.table.set_style(self._style)
        self.table.set_multi(True)
        self.table.current_changed.connect(lambda _r: self._show_detail())
        self.table.activated.connect(lambda r: r.get("item_id") and shared.open_item(r["item_id"]))

        # -- the selected recipe -------------------------------------------------------
        detail = QWidget()
        dl = QVBoxLayout(detail)
        dl.setContentsMargins(0, 6, 0, 0)
        row = QHBoxLayout()
        self.detail_title = label("Pick a recipe above.")
        row.addWidget(self.detail_title, 1)
        row.addWidget(label("Crafts:"))
        self.crafts = QSpinBox(minimum=1, maximum=100000, value=1)
        self.crafts.setToolTip("How many times to craft it: the reagents are priced by walking"
                               " the order book for that many")
        self.crafts.valueChanged.connect(lambda _v: self._show_detail())
        row.addWidget(self.crafts)
        self.how_many = QComboBox()
        self.how_many.addItem("this many each", "fixed")
        self.how_many.addItem("best batch each", "batch")
        self.how_many.setToolTip("How many crafts each selected recipe gets on the craft list:"
                                 " the number typed, or its Best batch (the number with the"
                                 " most profit; the number typed when it has none)")
        row.addWidget(self.how_many)
        self.add_button = QPushButton("Add to craft list")
        self.add_button.setToolTip("Put the selected recipe(s) on the craft list (replaces the"
                                   " number already there). Select several with Ctrl or Shift"
                                   " + click.")
        self.add_button.clicked.connect(self._add_to_list)
        row.addWidget(self.add_button)
        dl.addLayout(row)
        self.summary = label(wrap=True)
        dl.addWidget(self.summary)
        self.mats = DataTable("crafting_reagents", self._mat_cols(per_craft=True), self.prefs)
        self.mats.activated.connect(lambda r: shared.open_item(r["item_id"]))
        dl.addWidget(self.mats, 1)

        # -- the craft list --------------------------------------------------------------
        plan = QWidget()
        pl = QVBoxLayout(plan)
        pl.setContentsMargins(0, 6, 0, 0)
        row = QHBoxLayout()
        self.plan_buttons: dict[str, QPushButton] = {}
        for key, text, fn, tip in (
                ("remove", "Remove", self._remove, "Take the selected recipe off the craft"
                 " list"),
                ("clear", "Clear", self._clear, "Empty the craft list of this market (asks"
                 " first)"),
                ("send", "Send to addon", self._send, "Send the craft list to Price Broker"
                 " Forever (also sent after every download); /reload in the game")):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            row.addWidget(b)
            self.plan_buttons[key] = b
        row.addSpacing(12)
        row.addWidget(label("Crafts:"))
        self.plan_crafts = QSpinBox(minimum=1, maximum=100000, value=1)
        self.plan_crafts.setToolTip("New number of crafts for the selected recipe of the list")
        row.addWidget(self.plan_crafts)
        b = QPushButton("Set")
        b.setToolTip("Change the number of crafts of the selected recipe of the craft list")
        b.clicked.connect(self._set_plan_crafts)
        row.addWidget(b)
        self.plan_buttons["set"] = b
        row.addSpacing(12)
        row.addWidget(label("Buy list for:"))
        self.buyers_button = QToolButton()
        self.buyers_button.setPopupMode(QToolButton.InstantPopup)
        self.buyers_button.setToolTip("The characters whose Broker Buy tab (Price Broker"
                                      " Forever) gets the reagents of the craft list. None"
                                      " ticked = every character.")
        self.buyers_menu = QMenu(self.buyers_button)
        self.buyers_button.setMenu(self.buyers_menu)
        row.addWidget(self.buyers_button)
        row.addStretch(1)
        self.plan_info = label(muted=True)
        row.addWidget(self.plan_info)
        pl.addLayout(row)
        split = QSplitter(Qt.Horizontal)
        self.plan = DataTable("craft_list", [
            Col("recipe_id", "Recipe ID", "id", hidden=True),
            Col("name", "Recipe", width=200),
            Col("crafts", "Crafts", "num"),
            Col("cost", "Material cost", "money", width=120),
            Col("best", "Value", "money", "Best use of what they make", 120),
            Col("profit", "Profit", "money", width=120),
            Col("margin", "Margin", "signed", "Profit / material cost"),
        ], self.prefs)
        self.plan.set_empty("The craft list is empty: pick a recipe, choose how many crafts and"
                            " click Add to craft list.")
        self.plan.current_changed.connect(self._plan_selected)
        self.plan_mats = DataTable("craft_list_reagents", self._mat_cols(per_craft=False),
                                   self.prefs)
        self.plan_mats.activated.connect(lambda r: shared.open_item(r["item_id"]))
        split.addWidget(self.plan)
        split.addWidget(self.plan_mats)
        split.setSizes([400, 700])
        pl.addWidget(split, 1)

        self.tabs = QTabWidget()
        self.tabs.addTab(detail, "Selected recipe")
        self.tabs.addTab(plan, "Craft list")
        main = QSplitter(Qt.Vertical)
        main.addWidget(self.table)
        main.addWidget(self.tabs)
        main.setSizes([520, 330])
        self.add(main, 1)

    @staticmethod
    def _mat_cols(per_craft: bool) -> list[Col]:
        cols = [Col("item_id", "Item ID", "id", hidden=True), Col("name", "Reagent", width=200)]
        if per_craft:
            cols += [Col("per_craft", "Per craft", "num"), Col("need", "Needed", "num")]
        else:
            cols += [Col("total", "Needed", "num"), Col("held", "You hold", "num",
                                                       "In your characters' bags, bank and"
                                                       " mail"),
                     Col("to_buy", "To buy", "num")]
        cols += [
            Col("source", "Buy from", width=110),
            Col("unit_price", "Unit price", "money", "Average price of the units needed",
                110),
            Col("cost", "Cost", "money", width=110),
            Col("ah_last", "Last unit", "money", "Price of the last unit needed in the order"
                " book", 110),
            Col("vendor_price", "Vendor price", "money", width=110),
            Col("ah_units", "Listed (up to need)", "num", hidden=per_craft),
            Col("short", "Missing in the book", "num", "Units the order book cannot give now"),
            Col("usual_price", "Usual price", "money", "Median of the reagent's daily lowest"
                " prices (Settings, Crafting: days of prices read)", 110),
            Col("vs_usual", "Now vs usual", "signed", "Cheapest unit now / usual price - 1"),
            Col("volatility", "Swing", "pct", "How much its price moves around the usual"
                " price (robust standard deviation of the log price)"),
            Col("history_days", "Days of prices", "num", hidden=True),
            Col("advice", "Advice", width=150),
        ]
        if not per_craft:
            cols.append(Col("max_price", "Broker Buy limit", "money", "Most to pay per unit in"
                            " the Broker Buy tab (at most the usual price plus the share of"
                            " Settings, Crafting: wait for spikes to pass)", 120))
            cols.append(Col("limit_note", "Limit", tip="\"Capped at usual\": the order book"
                            " is above the usual price plus the cap of Settings, Crafting;"
                            " Broker Buy waits for cheaper units", width=130))
        return cols

    # -- loading ------------------------------------------------------------------------------
    def refresh(self) -> None:
        get = self.shared.actions.get("config")
        cfg = get() if get else None
        context = self._active_context()
        self._loading_context = context
        if context != self._shown_context:
            self._update_actions()   # off until the rows of this context show
        self.load_async((self.shared.ctx.market, self.data.region,
                         cfg.wow_addons_path if cfg else "", cfg.tsm_path if cfg else ""),
                        self._load, lambda result: self._show(result, context),
                        "recipes and prices", on_error=self._load_failed)

    def _load_failed(self, _message: str) -> None:
        # the rows shown stay those of the last load that showed
        self._loading_context = None
        self._update_actions()

    def _load(self, params):
        market, region, addons, tsm_path = params
        conn = dbfiles.connect_ro(self.data.db_path)
        try:
            prices = crafting.load(conn, region, market)
            rows = crafting.analyze(prices)
            status = crafting.status(conn)
            status["tsm"] = tsm_data.status_text(conn)
            plan = crafting.queue(conn, region, market)
            plan_mats = crafting.list_materials(conn, region, market, prices)
            chars = crafting.my_characters(conn, region)
            buyers = crafting.buyers(conn, region)
        finally:
            conn.close()
        status["tsm_folder"] = str(tsm_data.folder(addons, tsm_path) or "")
        return prices, rows, status, plan, plan_mats, chars, buyers

    def _show(self, result, context: tuple[str, str] | None = None) -> None:
        self.prices, self.all_rows, status, plan, plan_mats, chars, buyers = result
        self._shown_context = context
        self._loading_context = None
        self._fill_buyers(chars, buyers)
        current = self.profession.currentText()
        self.profession.blockSignals(True)
        self.profession.clear()
        names = sorted({r["profession"] for r in self.all_rows})
        self.profession.addItems([ALL] + names)
        self.profession.setCurrentText(current if current in names else ALL)
        self.profession.blockSignals(False)
        self._fill_characters(crafting.characters(self.all_rows))
        if not status["recipes"]:
            self.info.setText(
                "No recipe yet. Install Price Broker Forever 1.2.0 or newer (Settings), then in"
                " the game open the window of each profession of your characters: the addon"
                " records every recipe of it. Log out or type /reload so WoW saves the file"
                # delta review 24-12, P2-2: in preview the app never reads it
                + (f". {preview.GAME_FILES_OFF} " if preview.active() else
                   "; the app reads it within 5 minutes. ") + status["tsm"])
        else:
            self.info.setText(
                f"{status['recipes']:,} recipes of {status['professions']} professions;"
                f" {status['known']:,} learned by {status['characters']} character(s)."
                f" Vendor prices: {status['vendor_game']:,} seen in the game,"
                f" {status['vendor_tsm']:,} from TradeSkillMaster."
                f" Trainer recipes seen: {status['trainer']:,} (talk to profession trainers"
                f" with the addon to record them). {status['tsm']}"
                f"  ·  {self.shared.context_text()}")
        self._filter()
        self._show_plan(plan, plan_mats)
        self._update_actions()

    def _filter(self) -> None:
        prof = self.profession.currentText()
        text = self.search.text().strip().lower()
        rows = [r for r in self.all_rows if r.get("item_id")]
        if prof and prof != ALL:
            rows = [r for r in rows if r["profession"] == prof]
        who = self.character.currentData()
        if who == KNOWN_ANY:
            rows = [r for r in rows if r["known"]]
        elif who == KNOWN_NONE:
            rows = [r for r in rows if not r["known"]]
        elif who == KNOWN_TRAINER:
            rows = [r for r in rows if not r["known"] and r.get("learn_kind") == "trainer"]
        elif who == KNOWN_AH:
            rows = [r for r in rows if not r["known"] and r.get("learn_kind") == "ah"]
        elif who == KNOWN_AH_NOW:
            rows = [r for r in rows if not r["known"] and r.get("learn_listed")]
        elif who == KNOWN_BOP:
            rows = [r for r in rows if not r["known"] and r.get("learn_kind") == "bop"]
        elif who:
            rows = [r for r in rows if who in r["known_chars"]]
        rule = self.profitable.currentData() or ""
        rows = [r for r in rows if crafting.passes(r, rule)]
        bad = []
        lo, hi, pmin = (self._money_value(w, bad) for w in (self.cost_min, self.cost_max,
                                                            self.profit_min))
        if lo is not None:
            rows = [r for r in rows if r["cost"] is not None and r["cost"] >= lo]
        if hi is not None:
            rows = [r for r in rows if r["cost"] is not None and r["cost"] <= hi]
        if pmin is not None:
            rows = [r for r in rows if r["profit"] is not None and r["profit"] >= pmin]
        self.filter_note.setText("Type amounts like 12g 50s." if bad else "")
        if text:
            rows = [r for r in rows if text in (r["name"] or "").lower()
                    or text in (r["item_name"] or "").lower()]
        self.table.set_rows(rows, keep="recipe_id", context=self.table_context(self.loaded_params()))
        if not self.all_rows:
            self.table.set_empty("No recipe recorded yet (see above).")
        else:
            self.table.set_empty("No recipe matches the filters.")
        self._show_detail()

    def _fill_characters(self, chars: list[str]) -> None:
        """Choices of the Known by filter: anyone, any of mine, nobody, each character."""
        current = self.character.currentData()
        self.character.blockSignals(True)
        self.character.clear()
        self.character.addItem("Known and unknown", "")
        self.character.addItem("Known (any of my characters)", KNOWN_ANY)
        self.character.addItem("Unknown (none of my characters)", KNOWN_NONE)
        self.character.addItem("Unknown, learnt at a trainer", KNOWN_TRAINER)
        self.character.addItem("Unknown, recipe sold on the AH", KNOWN_AH)
        self.character.addItem("Unknown, recipe on the AH now", KNOWN_AH_NOW)
        self.character.addItem("Unknown, soulbound recipe", KNOWN_BOP)
        for c in chars:
            name, _, realm = c.partition("-")
            self.character.addItem(f"{name} ({realm})" if realm else name, c)
        i = self.character.findData(current) if current else 0
        self.character.setCurrentIndex(max(i, 0))
        self.character.blockSignals(False)

    def _money_filter(self, kind: str, tip: str) -> QLineEdit:
        box = QLineEdit(placeholderText="any")
        box.setToolTip(tip + ". Type gold like 12g 50s; empty = no limit.")
        box.setMaximumWidth(110)
        box.editingFinished.connect(self._filter)
        return box

    @staticmethod
    def _money_value(box: QLineEdit, bad: list) -> int | None:
        text = box.text().strip()
        if not text:
            return None
        value = fmt.parse_money(text)
        if value is None:
            bad.append(box)
        return value

    def _rule_changed(self) -> None:
        self.prefs["craft_profit_rule"] = self.profitable.currentData() or ""
        self._filter()

    def _style(self, row):
        c = colors()
        if row.get("profit") is None:
            return None, c.get("muted")
        if row["profit"] > 0:
            # section 20: orange = pays at today's prices but not with the chance set
            if row.get("profit_conf") is not None and row["profit_conf"] <= 0:
                return None, c.get("orange")
            return None, c.get("green")
        return None, None

    # -- the selected recipe ------------------------------------------------------------
    def _show_detail(self) -> None:
        row = self.table.current()
        if not row or self.prices is None:
            self.detail_title.setText("Pick a recipe above.")
            self.summary.setText("")
            self.mats.set_rows([])
            self.add_button.setEnabled(False)
            return
        n = self.crafts.value()
        mats = crafting.materials(self.prices, row["recipe_id"], n)
        value = crafting.value(self.prices, row)
        cost = sum(m["cost"] for m in mats)
        self.add_button.setEnabled(self._rows_usable())
        self.detail_title.setText(f"<b>{row['name']}</b>  ({row['profession']})"
                                  + (f"  ·  known by {row['known_by']}" if row["known_by"]
                                     else "  ·  none of your characters knows it"))
        parts = [f"{n} craft(s) make {value['made'] * n:g} x {row['item_name']}."]
        for key, text in (("ah", "Auction house"), ("vendor", "Vendor"),
                          ("disenchant", "Disenchant")):
            if value[key] is not None:
                parts.append(f"{text}: {fmt.format_money(value[key] * n)}.")
        if value["bop"]:
            parts.append("Bind on pickup: cannot be sold at the auction house.")
        parts.append(f"Material cost: {fmt.format_money(cost)}.")
        if value["best"] is not None and not any(m["source"] == "no price" for m in mats):
            profit = value["best"] * n - cost
            parts.append(f"<b>Profit ({value['best_use']}): {fmt.format_money(profit)}</b>"
                         + (f" ({profit / cost:+.0%})." if cost else "."))
        short = sum(m["short"] for m in mats if m["source"] != "vendor")
        if short:
            parts.append(f"The order book is short of {short:,} reagent unit(s): priced at"
                         " their usual price.")
        if value.get("velocity") is not None:
            parts.append(f"The item sells {value['velocity']:,.1f} per hour in this market.")
        if value.get("competing"):
            parts.append(f"{value['competing']:,} unit(s) are listed now at or below the price"
                         " used" + (f" (cheapest {fmt.format_money(value['lowest_now'])})"
                                    if value.get("lowest_now") else "") + ".")
        days = crafting.sell_days(value.get("competing"), value["made"] * n,
                                  value.get("velocity"))
        if days is not None:
            parts.append(f"{n} craft(s) sell in about {days:,.1f} day(s) at the usual pace.")
        if value["best"] is not None and not any(m["source"] == "no price" for m in mats):
            risk = crafting.recipe_risk(self.prices, mats, value["best"] * n,
                                        crafting.value_sigma(self.prices, row.get("item_id"),
                                                             value.get("best_use") or "",
                                                             value),
                                        matrisk.VALUE_CORR)
            parts.append(risk_text(risk, "profit"))
        self.summary.setText(" ".join(parts))
        self.mats.set_rows(mats)

    def _menu(self, row):
        items = [("Add to craft list", lambda r: self._add_to_list())]
        if row.get("item_id"):
            items.append(("Open item sheet", lambda r: self.shared.open_item(r["item_id"])))
            items.append(("Order book", lambda r: self.shared.open_item(r["item_id"], None,
                                                                        "book")))
        if row.get("learn_item"):
            items.append(("Recipe item: order book", lambda r: self.shared.open_item(
                r["learn_item"], None, "book")))
        return items

    # -- the context the rows belong to -----------------------------------------------
    def _active_context(self) -> tuple[str, str]:
        return self.data.region, self.shared.ctx.market

    def _rows_usable(self) -> bool:
        """True when the recipes and the craft list shown were read for the
        active region and market and no load of another region or market is
        in flight."""
        shown = self._shown_context
        return (shown is not None and shown == self._active_context()
                and self._loading_context in (None, shown))

    def _update_actions(self) -> None:
        """The buttons that write the craft list are on only while the rows
        shown are of the active region and market."""
        usable = self._rows_usable()
        self.add_button.setEnabled(usable and self.table.current() is not None
                                   and self.prices is not None)
        for key in ("remove", "clear", "set"):
            self.plan_buttons[key].setEnabled(usable)

    def _context_check(self) -> None:
        self._update_actions()

    def _refused(self) -> bool:
        """True when an action must not write from the rows shown, because
        they are not of the active region and market. Then nothing is written
        and the buttons go off. A region change made with no reload (Settings
        reloaded or imported) starts the reload of the new region here: no
        other load would come."""
        if self._rows_usable():
            return False
        self._update_actions()
        shown, active = self._shown_context, self._active_context()
        if (self._loading_context is None and shown is not None
                and shown[0] != active[0]):
            self.refresh()
            text = ("The region changed: the recipes and the craft list are loading again"
                    " for the new region. Try again when they show.")
        else:
            text = ("Showing the recipes and the craft list of another auction house or"
                    " region: wait for them to load, then try again.")
        self.plan_info.setText(text)
        self.shared.status.emit(text)
        return True

    @staticmethod
    def _among(rows: list[dict], shown: list[dict]) -> bool:
        """True when every row is one of the rows shown (the same objects)."""
        return all(any(r is s for s in shown) for r in rows)

    def _add_to_list(self) -> None:
        if self._refused():
            return   # never written for another market or region
        rows = self.table.selected()
        if not rows:
            return
        if not self._among(rows, self.table.rows()):
            self.plan_info.setText("Pick recipes of the list shown, then add them again.")
            return
        region, market = self._shown_context
        batch = self.how_many.currentData() == "batch"
        added = []
        with self.shared.sync.batch():
            for row in rows:
                n = (row.get("batch_crafts") if batch else None) or self.crafts.value()
                self.shared.store.set_craft(region, market, row["recipe_id"], int(n))
                added.append(f"{n} x {row['name']}")
        shown = ", ".join(added[:5]) + (f" and {len(added) - 5} more" if len(added) > 5 else "")
        self.plan_info.setText(f"Added: {shown}. {saved_text(self.shared.store)}")
        self.tabs.setCurrentIndex(1)
        self.refresh()

    # -- the craft list ---------------------------------------------------------------------
    def _show_plan(self, plan: list[dict], mats: list[dict]) -> None:
        rows = []
        for q in plan:
            r = next((x for x in self.all_rows if x["recipe_id"] == q["recipe_id"]), None)
            name = r["name"] if r else f"Recipe {q['recipe_id']}"
            out = {"recipe_id": q["recipe_id"], "name": name, "crafts": q["crafts"],
                   "cost": None, "best": None, "profit": None, "margin": None}
            if r and self.prices is not None:
                m = crafting.materials(self.prices, q["recipe_id"], q["crafts"])
                v = crafting.value(self.prices, r)
                out["cost"] = sum(x["cost"] for x in m)
                if v["best"] is not None:
                    out["best"] = v["best"] * q["crafts"]
                    out["profit"] = out["best"] - out["cost"]
                    out["margin"] = out["profit"] / out["cost"] if out["cost"] else None
            rows.append(out)
        self.plan.set_rows(rows, keep="recipe_id", context=self.table_context(self.loaded_params()))
        self.plan_mats.set_rows(mats)
        buy = sum(m["cost"] or 0 for m in mats)
        self.plan_info.setText(f"{len(rows)} recipe(s), reagents to buy: {fmt.format_money(buy)}"
                               f"  ·  {self.shared.context_text()}")

    def _plan_selected(self, row) -> None:
        if row:
            self.plan_crafts.setValue(int(row["crafts"]))

    def _plan_row(self) -> dict | None:
        """The craft-list row selected, when the craft list shown may be
        written (else None, after saying why)."""
        if self._refused():
            return None   # never written for another market or region
        row = self.plan.current()
        if row is None:
            return None
        if not self._among([row], self.plan.rows()):
            self.plan_info.setText("Pick a recipe of the craft list shown, then try again.")
            return None
        return row

    def _set_plan_crafts(self) -> None:
        row = self._plan_row()
        if row:
            region, market = self._shown_context
            self.shared.store.set_craft(region, market, row["recipe_id"],
                                        self.plan_crafts.value())
            self.refresh()

    # -- who gets the buy list --------------------------------------------------------------
    def _fill_buyers(self, chars: list[str], buyers: list[str]) -> None:
        self.buyers_menu.clear()
        everyone = QAction("Every character", self.buyers_menu, checkable=True)
        everyone.setChecked(not buyers)
        everyone.triggered.connect(lambda _on: self._save_buyers([]))
        self.buyers_menu.addAction(everyone)
        self.buyers_menu.addSeparator()
        for c in sorted(set(chars) | set(buyers), key=str.lower):
            name, _, realm = c.partition("-")
            a = QAction(f"{name} ({realm})" if realm else name, self.buyers_menu,
                        checkable=True)
            a.setChecked(c in buyers)
            a.setData(c)
            a.toggled.connect(lambda _on: self._save_buyers(None))
            self.buyers_menu.addAction(a)
        if not chars:
            none = self.buyers_menu.addAction("No character seen yet: log in with Price Broker"
                                              " Forever")
            none.setEnabled(False)
        self._buyers_text(buyers)

    def _buyers_text(self, buyers: list[str]) -> None:
        if not buyers:
            self.buyers_button.setText("Every character")
        elif len(buyers) <= 2:
            self.buyers_button.setText(", ".join(b.split("-")[0] for b in buyers))
        else:
            self.buyers_button.setText(f"{len(buyers)} characters")

    def _save_buyers(self, chars) -> None:
        actions = [a for a in self.buyers_menu.actions() if a.data()]
        if chars is None:
            chars = [a.data() for a in actions if a.isChecked()]
        else:
            for a in actions:
                a.blockSignals(True)
                a.setChecked(False)
                a.blockSignals(False)
        for a in self.buyers_menu.actions():
            if a.text() == "Every character":
                a.setChecked(not chars)
        self.shared.store.set_craft_buyers(self.data.region, chars)
        self._buyers_text(chars)
        self.plan_info.setText("Buy list for "
                               + (", ".join(c.split("-")[0] for c in chars) if chars
                                  else "every character") + ". "
                               + saved_text(self.shared.store))

    def _remove(self) -> None:
        row = self._plan_row()
        if row:
            region, market = self._shown_context
            self.shared.store.set_craft(region, market, row["recipe_id"], 0)
            self.refresh()

    def _clear(self) -> None:
        """Empties the craft list of the region and market shown, after a
        confirmation that names them and how many recipes go (ECO-F3, as the
        sell queue's Clear, report 45 F7)."""
        if self._refused():
            return   # never cleared for another market or region
        region, market = context = self._shown_context
        count = len(self.plan.rows())
        if not count:
            self.plan_info.setText(f"The craft list of {markets.name(market)}"
                                   f" ({region.upper()}) is already empty.")
            return
        answer = QMessageBox.question(
            self, "Clear the craft list",
            f"Remove all {count} recipe(s) from the craft list of {markets.name(market)}"
            f" ({region.upper()})? Their reagents are no longer sent to the Broker Buy tab"
            " of Price Broker Forever.",
            QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel)
        if answer != QMessageBox.Yes:
            self.plan_info.setText("Craft list not changed.")
            return
        if self._refused() or self._shown_context != context:
            return   # the context changed while the question was open
        self.shared.store.clear_crafts(region, market)
        self.plan_info.setText(f"Craft list of {markets.name(market)} ({region.upper()})"
                               f" cleared. {saved_text(self.shared.store)}")
        self.refresh()

    def _send(self) -> None:
        window = self.shared.window
        settings = window.pages.get("settings") if window is not None else None
        if settings is None:
            return
        self.send_button.setEnabled(False)
        self.plan_info.setText("Sending the craft list to Price Broker Forever...")

        def done(ok: bool, text: str, *_kind) -> None:
            self.send_button.setEnabled(True)
            self.plan_info.setText(
                ("Sent: type /reload in the game. Broker Buy shows what to buy, the chat names"
                 " what to buy from vendors and, at the profession window, what to craft."
                 if ok else f"Not sent: {text}"))

        settings.send_broker_prices(done)

    def main_table(self):
        return self.table
