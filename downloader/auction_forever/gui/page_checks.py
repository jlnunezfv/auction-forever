"""App accuracy (10G.2-G, G2, report 41): how right the app's numbers are.

A status strip (last statistics run, recorded forecasts, confirmatory
evaluations, readiness, link to the Validation Center), then five tabs: Market
data, Forecasts, Strategy, Economic performance and Model Lab, and Learn with
the old page's explanations (six ideas, evidence classes, decision guide,
routine, glossary). Every card comes from the registry in accuracy.py: its
source, evidence class, freshness and missing-data text. The cards of the old
"Checks of the method" page keep their readings (checks_guide.py), tables and
"What would settle this?" / "Reconfigure (operational)" window
(reconfigure_window.py). Nothing on the page changes a price, a setting, a
model or a policy; "Compute readiness" runs the readiness gate for display.
"""

from __future__ import annotations

import html

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFrame, QGridLayout, QHBoxLayout,
                               QLabel, QPushButton, QScrollArea, QTabWidget, QTextBrowser,
                               QToolButton, QVBoxLayout, QWidget)

from .. import accuracy, fmt, reconfigure
from .. import checks_guide as guide
from ..fmt import format_money
from .page import Page
from .widgets import label

TONE_STYLE = {"green": "Good", "orange": "Notice", "red": "Bad", None: "Plain"}
TONE_ICON = {"green": "●", "orange": "▲", "red": "■", None: "○"}


def info_html(title: str, body: str) -> str:
    return (f"<h2>{html.escape(title)}</h2>{body}"
            "<p style='color:gray'>More: Formulas &amp; methodology, sections 15 and 16.</p>")


class InfoDialog(QDialog):
    """The long explanation of one check or idea."""

    def __init__(self, title: str, body: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(680, 600)
        layout = QVBoxLayout(self)
        self.text = QTextBrowser()
        self.text.setOpenExternalLinks(True)
        self.text.setHtml(info_html(title, body))
        layout.addWidget(self.text, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


def info_button(title: str, body: str, parent_page) -> QToolButton:
    b = QToolButton(objectName="InfoButton")
    b.setText("i")
    b.setCursor(Qt.PointingHandCursor)
    b.setToolTip(f"More about {title}")
    b.clicked.connect(lambda: parent_page.show_info(title, body))
    return b


def html_table(head: list[str], rows: list[list[str]], tones: list | None = None) -> str:
    """A small table; tones colour a row's cells (theme colours)."""
    from .theme import colors
    c = colors()
    out = []
    for i, r in enumerate(rows):
        tone = (tones or [None] * len(rows))[i]
        style = f" style='color:{c[tone]}'" if tone in c else ""
        out.append("<tr>" + "".join(
            f"<td{' align=right' if j else ''}{style}>{cell}</td>" for j, cell in enumerate(r))
            + "</tr>")
    return ("<table cellspacing=6><tr>" + "".join(
        f"<th{' align=left' if j == 0 else ''}>{h}</th>" for j, h in enumerate(head))
        + "</tr>" + "".join(out) + "</table>")


def _pct(v) -> str:
    return fmt.pct(v) if v is not None else "–"


def _measured_lag(ih: dict) -> str:
    lag = ih.get("lag_measured", ih.get("lag_minutes"))
    if lag is None:
        return "not measured yet"
    if "lag_samples" in ih:
        return f"{lag} minutes (median of {_n(ih['lag_samples'])} scans)"
    return f"{lag} minutes"


def _n(v) -> str:
    return fmt.num(int(v or 0))


class Badge(QLabel):
    """An evidence class: neutral border and text, never a warning colour."""

    def __init__(self, evidence: str):
        super().__init__(evidence.upper())
        self.setToolTip(accuracy.CLASSES.get(evidence, ""))
        self.setStyleSheet("border: 1px solid palette(mid); border-radius: 3px;"
                           " padding: 0 4px; font-size: 8pt;")


class Block(QFrame):
    """One card (accuracy.Card): title, evidence class and (i); the question and
    a short explanation (cards of the old page); the status line (mark + word,
    never colour alone); when it was computed; a note; the data and what the
    columns are; its source."""

    def __init__(self, card: accuracy.Card, page):
        super().__init__(objectName="Card")
        self.card = card
        self.key = key = card.key
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 12)
        layout.setSpacing(6)
        head = QHBoxLayout()
        head.addWidget(QLabel(card.title, objectName="BlockTitle"))
        head.addWidget(Badge(card.evidence))
        block = guide.BLOCKS.get(card.block) if card.block else None
        if block:
            head.addWidget(info_button(block[0], block[4], page))
        head.addStretch(1)
        self.reconfigure = QPushButton(reconfigure.button_label(key))
        if key in reconfigure.BUILDERS:
            self.reconfigure.setToolTip(
                "What was observed, why it matters and what would settle it (opens a window"
                " that stays open)" if key not in reconfigure.OPERATIONAL else
                "What was observed and the operational settings that address it (opens a"
                " window that stays open while you go to Settings)")
            self.reconfigure.clicked.connect(lambda: page.open_reconfigure(key))
        self.reconfigure.hide()
        head.addWidget(self.reconfigure)
        layout.addLayout(head)
        if block:
            q = label(block[1], wrap=True)
            q.setStyleSheet("font-style: italic;")
            layout.addWidget(q)
            layout.addWidget(label(block[2], muted=True, wrap=True))
        self.value = QLabel("", objectName="CardValue")   # the main number (old tile)
        self.value.setStyleSheet("font-size: 12pt;")
        self.value.hide()
        layout.addWidget(self.value)
        self.verdict = label("", wrap=True, name="Plain")
        layout.addWidget(self.verdict)
        self.vintage = label("", muted=True, wrap=True)
        self.vintage.setStyleSheet("font-size: 9pt;")
        layout.addWidget(self.vintage)
        if card.note:
            layout.addWidget(label(card.note, muted=True, wrap=True))
        self.data = label("", wrap=True)
        self.data.setTextFormat(Qt.RichText)
        layout.addWidget(self.data)
        self.columns = label(block[3] if block else "", muted=True, wrap=True)
        self.columns.setStyleSheet("font-size: 9pt;")
        layout.addWidget(self.columns)
        source = label("Source: " + card.source, muted=True, wrap=True)
        source.setStyleSheet("font-size: 8pt;")
        layout.addWidget(source)
        self.data.hide()
        self.columns.hide()

    def set(self, st: accuracy.State, data_html: str, show_reconfigure: bool = False) -> None:
        headline = st.headline if st.headline not in ("", "–") else ""
        self.value.setText(headline)
        self.value.setVisible(bool(headline))
        self.verdict.setObjectName(TONE_STYLE[st.tone])
        self.verdict.setText(st.line)
        self.verdict.style().unpolish(self.verdict)
        self.verdict.style().polish(self.verdict)
        self.vintage.setText(st.vintage)
        self.vintage.setVisible(bool(st.vintage))
        self.reconfigure.setVisible(show_reconfigure)
        self.data.setText(data_html)
        self.data.setVisible(bool(data_html))
        self.columns.setVisible(bool(data_html) and bool(self.columns.text()))


class ChecksPage(Page):
    key = "checks"
    title = "App accuracy"
    subtitle = ("How right the app's numbers are and what its advice produced, for the"
                " auction house you look at. Every card says where its figure comes from, what"
                " kind of evidence it is and when it was computed. Nothing on this page changes"
                " a price, a setting or a model.")

    def __init__(self, shared, parent=None):
        super().__init__(shared, parent)
        formulas = QPushButton("Formulas && methodology")
        formulas.setToolTip("Sections 15, 16 and the App accuracy section have the formulas")
        formulas.clicked.connect(lambda: shared.go("methodology"))
        self.head_right.addWidget(formulas)
        self.result: dict = {}
        self.readiness: dict | None = None
        self.verdicts: dict[str, guide.Verdict] = {}
        self.dialog: InfoDialog | None = None
        self.reconfigure_windows: dict = {}
        self.blocks: dict[str, Block] = {}

        # the status strip (report 41 §3.2)
        strip = QFrame(objectName="Card")
        sl = QHBoxLayout(strip)
        sl.setContentsMargins(12, 6, 12, 6)
        self.strip: dict[str, QLabel] = {}
        for name, text in accuracy.strip({}):
            lab = label(f"<b>{html.escape(name)}:</b> {html.escape(text)}", wrap=True)
            lab.setTextFormat(Qt.RichText)
            self.strip[name] = lab
            sl.addWidget(lab, 1)
        vc = QPushButton("Validation Center")
        vc.setToolTip("In-game tests, evidence import, journal coverage and sync health")
        vc.clicked.connect(lambda: shared.go("validation"))
        sl.addWidget(vc)
        self.add(strip)

        self.tabs = QTabWidget()
        self.scrolls: dict[str, QScrollArea] = {}
        for tab, name, question in accuracy.TABS:
            body, lay = self._tab(tab, name)
            lay.addWidget(label(question, muted=True, wrap=True))
            if tab == "lab":
                row = QHBoxLayout()
                self.ready_button = QPushButton("Compute readiness")
                self.ready_button.setToolTip(
                    "Runs the readiness gate on the current data (about 15 s). Display only:"
                    " the reproducible run is done on a backup. Changes nothing.")
                self.ready_button.clicked.connect(self.compute_readiness)
                row.addWidget(self.ready_button)
                row.addStretch(1)
                lay.addLayout(row)
            for card in accuracy.cards(tab):
                block = Block(card, self)
                self.blocks[card.key] = block
                lay.addWidget(block)
            lay.addStretch(1)
        self._learn()
        self.add(self.tabs, 1)
        self._show_decisions(set())
        self.show_checks({})

    def _tab(self, key: str, name: str):
        body = QWidget()
        lay = QVBoxLayout(body)
        lay.setContentsMargins(0, 6, 8, 0)
        lay.setSpacing(10)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setWidget(body)
        self.scrolls[key] = scroll
        self.tabs.addTab(scroll, name)
        return body, lay

    def _learn(self) -> None:
        """Learn: the six ideas, the evidence classes, the decision guide, the
        routine and the glossary (the old page's explanations, unchanged)."""
        body, lay = self._tab("learn", "Learn")
        self.body = lay
        self._group_head("Before you read: six ideas",
                         "Everything on this page rests on these. Press (i) for an example.")
        ideas = QFrame(objectName="Card")
        il = QGridLayout(ideas)
        il.setContentsMargins(14, 10, 14, 10)
        il.setHorizontalSpacing(10)
        for row, (_key, title, short, detail) in enumerate(guide.IDEAS):
            il.addWidget(QLabel(f"<b>{html.escape(title)}</b>"), row, 0)
            il.addWidget(label(short, muted=True, wrap=True), row, 1)
            il.addWidget(info_button(title, detail, self), row, 2)
        il.setColumnStretch(1, 1)
        lay.addWidget(ideas)

        self._group_head("Evidence classes", "Every card carries one. Only a Confirmatory"
                         " evaluation could back a change, and only by a separate decision of"
                         " the Product Owner; none exists yet.")
        classes = label(html_table(["Class", "What it means"],
                                   [[f"<b>{html.escape(k)}</b>", html.escape(v)]
                                    for k, v in accuracy.CLASSES.items()]), wrap=True)
        classes.setTextFormat(Qt.RichText)
        classes.setText(classes.text().replace(" align=right", ""))
        lay.addWidget(classes)
        lay.addWidget(label("Status words: [OK] measured, [i] estimated or information, [...] collecting,"
                            " [!] attention or stale, [X] failed, [?] unknown or not"
                            " measurable, [-] off. No data is never green.", muted=True,
                            wrap=True))

        self._group_head("What to do: decision guide",
                         "What each reading means and what it does not. Signals that pile up"
                         " are never a reason to change a setting: each check's window says"
                         " which evidence would decide. ▶ marks the rows that apply now.")
        self.decisions = label("", wrap=True)
        self.decisions.setTextFormat(Qt.RichText)
        dbox = QFrame(objectName="Card")
        dl = QVBoxLayout(dbox)
        dl.setContentsMargins(14, 10, 14, 10)
        dl.addWidget(self.decisions)
        dl.addWidget(label("Weekly routine: " + guide.ROUTINE, muted=True, wrap=True))
        lay.addWidget(dbox)

        self._group_head("Glossary", "")
        gbox = QFrame(objectName="Card")
        gl = QVBoxLayout(gbox)
        gl.setContentsMargins(14, 10, 14, 10)
        gloss = label(html_table(["Term", "Meaning"],
                                 [[f"<b>{html.escape(t)}</b>", html.escape(m)]
                                  for t, m in guide.GLOSSARY]), wrap=True)
        gloss.setTextFormat(Qt.RichText)
        gloss.setText(gloss.text().replace(" align=right", ""))
        gl.addWidget(gloss)
        lay.addWidget(gbox)
        lay.addStretch(1)

    def _group_head(self, title: str, text: str) -> None:
        self.body.addWidget(QLabel(title, objectName="GroupHead"))
        if text:
            self.body.addWidget(label(text, muted=True, wrap=True))

    # -- actions ---------------------------------------------------------------
    def show_info(self, title: str, body: str) -> None:
        self.dialog = InfoDialog(title, body, self)
        self.dialog.show()

    def open_reconfigure(self, key: str):
        """The window of a check (one per check, not modal): "What would settle
        this?" or, for the in-game timing only, "Reconfigure (operational)"."""
        from .reconfigure_window import ReconfigureWindow
        plan = reconfigure.plan(key, self.result, verdict=self.verdicts.get(key))
        win = self.reconfigure_windows.get(key)
        if win is None:
            win = ReconfigureWindow(self, key, plan)
            self.reconfigure_windows[key] = win
        else:
            win.set_plan(plan)
        win.show()
        win.raise_()
        win.activateWindow()
        return win

    def go_to(self, key: str) -> None:
        block = self.blocks.get(key)
        if block is None:
            return
        scroll = self.scrolls[block.card.tab]
        self.tabs.setCurrentWidget(scroll)
        scroll.ensureWidgetVisible(block, 0, 40)
        scroll.verticalScrollBar().setValue(block.y())

    def refresh(self) -> None:
        data = self.shared.data
        load = data.accuracy if hasattr(data, "accuracy") else data.checks
        self.load_async(self.shared.ctx.market, load, self.show_checks, channel="checks")

    def compute_readiness(self) -> None:
        from .. import validationcenter
        self.ready_button.setEnabled(False)
        region = self.shared.data.region

        def load(region):
            conn = self.shared.data._connect()
            if conn is None:
                raise RuntimeError("no database yet")
            return validationcenter.readiness(conn, region)

        def done(rep):
            self.ready_button.setEnabled(True)
            self.readiness = rep
            self.show_checks(self.result)

        def failed(message):
            self.ready_button.setEnabled(True)
            self.readiness = {"computed": False, "error": str(message), "region": region}
            self.show_checks(self.result)

        self.load_async(region, load, done, "readiness", channel="readiness", on_error=failed)

    # -- showing ---------------------------------------------------------------
    def show_checks(self, result: dict) -> None:
        self.result = result = dict(result or {})
        region = getattr(getattr(self.shared, "data", None), "region", None)
        if self.readiness is not None and (region is None or
                                           self.readiness.get("region") == region):
            result["readiness"] = self.readiness   # never a result of another region
        self.verdicts = verdicts = guide.verdicts(result)
        for key, block in self.blocks.items():
            card = block.card
            v = verdicts.get(card.block) if card.block else None
            st = accuracy.state(card, result, v)
            block.set(st, self._data_html(key, result) if st.has_data else "",
                      bool(v) and reconfigure.available(key, v))
        market = getattr(getattr(self.shared, "ctx", None), "market", "") or ""
        from .. import markets
        name = markets.name(market) if market and markets.is_market(market) else market
        for label_, text in accuracy.strip(result, name):
            self.strip[label_].setText(f"<b>{html.escape(label_)}:</b> {html.escape(text)}")
        for key, win in self.reconfigure_windows.items():
            if win.isVisible():   # new data: the open windows follow
                win.set_plan(reconfigure.plan(key, result, verdict=verdicts.get(key)))
        self._show_decisions(set().union(*(v.rules for v in verdicts.values())))

    def _show_decisions(self, active: set) -> None:
        rows, tones = [], []
        for key, see, means, do in guide.DECISIONS:
            on = key in active
            rows.append(["▶" if on else "", html.escape(see), html.escape(means),
                         html.escape(do)])
            tones.append("orange" if on else None)
        text = html_table(["Now", "If you see this", "It means", "What to do"], rows, tones)
        self.decisions.setText(text.replace(" align=right", ""))

    def _data_html(self, key: str, r: dict) -> str:
        show = getattr(self, f"_data_{key}", None)
        return show(r) if show else ""

    @staticmethod
    def _data_sale_check(r: dict) -> str:
        rows = [x for x in r.get("sale_check") or [] if x["part"] != "total"]
        if not rows:
            return ""
        return html_table(["Guess -> truth", "Auctions", "Share"],
                          [[html.escape(x["part"]), _n(x["cases"]), _pct(x.get("value"))]
                           for x in rows])

    @staticmethod
    def _data_hidden_flow(r: dict) -> str:
        from .. import checks
        x = (r.get("hidden_flow") or [None])[0]
        if not x or not x.get("cases"):
            return ""
        d = x.get("detail") or {}
        rows = [["Hidden share of the units seen in game", _pct(x.get("value"))],
                ["In-game scans (last 30 days)", _n(x.get("cases"))],
                ["Units seen / hidden", f"{_n(d.get('seen_units'))} / {_n(d.get('hidden_units'))}"],
                ["Demand factor", f"{x['value2']:.2f}" if x.get("value2") is not None else "–"],
                ["Used", "yes" if checks.HIDDEN_FLOW else "no (shown only)"]]
        return html_table(["", "Value"], rows)

    @staticmethod
    def _data_backtest(r: dict) -> str:
        from .. import backtest
        bt = r.get("backtest") or []
        if not bt:
            return ""
        order = {name: i for i, (name, _, _) in enumerate(backtest.VARIANTS)}
        bt = sorted(bt, key=lambda x: order.get(x["part"], 99))
        best = max((x.get("value2") for x in bt if x.get("value2") is not None), default=None)
        rows, tones = [], []
        for x in bt:
            d = x.get("detail") or {}
            ratio = d.get("price_vs_current")
            rows.append([html.escape(x["part"]), _n(x.get("cases")), _pct(x.get("value")),
                         format_money(int(x["value2"])) if x.get("value2") is not None else "–",
                         f"{ratio:.2f} x" if ratio else "–", _n(d.get("waited"))])
            tones.append("green" if best is not None and x.get("value2") == best else None)
        hours = (bt[0].get("detail") or {}).get("hours")
        when = fmt.time_text(bt[0]["computed_at"]) if bt[0].get("computed_at") else ""
        return (f"Horizon {hours} h, computed {when}. The best gold per moment is green."
                + html_table(["Settings", "Posted", "Sold in time", "Gold per moment",
                              "Price vs current", "Waited"], rows, tones))

    @staticmethod
    def _data_holdout(r: dict) -> str:
        ho = r.get("holdout") or {}
        if not ho.get("scores"):
            return ""
        ch = ho.get("choice") or {}
        used = guide._in_use(r)
        rows, tones = [], []
        for x in sorted(ho["scores"], key=lambda x: (not x["part"].startswith("all"), x["part"])):
            rows.append([html.escape(x["part"]), _n(x.get("cases")),
                         f"{x['brier']:.3f}" if x.get("brier") is not None else "–",
                         _pct(x.get("ece"))])
            tones.append("green" if x["part"].endswith(" " + used) else None)
        return (f"Correction in use: <b>{html.escape(str(ch.get('calibration', '–')))}</b>"
                f" ({html.escape(str(ch.get('why', '')))}); hazard model"
                f" {'in use' if ch.get('survival') else 'not used'}. Rows of the method in use"
                " are green."
                + html_table(["Horizon and method", "Auctions", "Brier", "Error"], rows, tones))

    @staticmethod
    def _data_tiers(r: dict) -> str:
        rows = (r.get("holdout") or {}).get("tiers") or []
        if not rows:
            return ""
        tone = {"A": "green", "B": "orange", "C": "red"}
        return html_table(["Sales a day", "Auctions", "Error", "Grade"],
                          [[html.escape(x["tier"]), _n(x.get("cases")), _pct(x.get("ece")),
                            html.escape(str(x.get("grade") or "C"))] for x in rows],
                          [tone.get(str(x.get("grade") or "C")) for x in rows])

    @staticmethod
    def _data_ab(r: dict) -> str:
        rows = r.get("ab") or []
        if not rows:
            return ""
        out = html_table(["Arm", "Auctions", "Sold", "Gold per hour listed"],
                         [[html.escape(x["part"]), _n(x.get("cases")), _pct(x.get("value")),
                           format_money(int(x["value2"])) if x.get("value2") is not None
                           else "–"] for x in sorted(rows, key=lambda x: x["part"])])
        a = next((x for x in rows if x["part"] == "arm A"), None)
        b = next((x for x in rows if x["part"] == "arm B"), None)
        if a and b and a.get("value") is not None and b.get("value") is not None:
            m = guide.ab_margin(a["value"], int(a.get("cases") or 0), b["value"],
                                int(b.get("cases") or 0))
            out += (f"Gap in Sold: {abs(b['value'] - a['value']) * 100:.0f} points; margin of"
                    f" error about {m * 100:.0f} points ({guide.AB_Z:.0f} margins or more"
                    " is a pilot signal, not proof).")
        return out

    @staticmethod
    def _data_abr(r: dict) -> str:
        rows = [x for x in (r.get("abr") or []) if x.get("part") != "start"]
        if not rows:
            return ""
        from .. import rulesab

        def cells(x):
            d = x.get("detail") or {}
            arm, _, kind = str(x["part"]).partition(":")
            s = rulesab.summary(x)
            sold = _pct(x.get("value2"))
            if s["sold_lo"] is not None:
                sold += f" ({_pct(s['sold_lo'])} to {_pct(s['sold_hi'])})"
            return [html.escape(arm), html.escape(kind), _n(x.get("cases")),
                    "-" if s["variants"] is None else _n(s["variants"]), sold,
                    html.escape(guide.abr_interval(s)),
                    format_money(int(d.get("deposits") or 0))]
        # PR 4: a descriptive pilot: group sizes, results and 95 % intervals, no winner;
        # review P2-12: intervals approximate (not adjusted for clustering by item + suffix)
        return (html_table(["Arm", "Type", "Posts", "Variants", "Sold (approx. 95 %)",
                            "Net per post (approx. 95 %)", "Deposits lost"],
                           [cells(x) for x in sorted(rows, key=lambda x: x["part"])])
                + f"<p>{html.escape(guide.ABR_CLUSTER_NOTE)}</p>")

    @staticmethod
    def _data_intrahour(r: dict) -> str:
        ih = r.get("intrahour") or {}
        if not ih.get("scans"):
            return ""
        rows = [["New in-game scans used in this pass", _n(ih.get("scans"))]]
        if "scans_total" in ih:
            rows.append(["In-game scans used since you started", _n(ih["scans_total"])])
        if "waiting" in ih:
            rows.append(["Scans waiting for the next API picture", _n(ih["waiting"])])
        return html_table(["Last pass", "Value"], rows + [
            ["Auctions still listed", _n(ih.get("alive"))],
            ["Auctions gone", _n(ih.get("gone"))],
            ["New auctions seen before the API", _n(ih.get("posted"))],
            ["Sale chances changed", _n(ih.get("changed"))],
            ["Age of the API pictures (measured)", _measured_lag(ih)],
            ["Age of the API pictures (used)", f"{ih.get('lag_minutes', 0)} minutes"]])

    @staticmethod
    def _data_promised(r: dict) -> str:
        rows = [x for x in r.get("promised") or [] if x.get("cases")]
        if not rows:
            return ""
        return html_table(
            ["Horizon / week", "Auctions", "Promised", "Sold in time", "Median time to sell"],
            [[html.escape(str(x["part"])), _n(x["cases"]), _pct(x.get("promised")),
              _pct(x.get("sold")),
              f"{x['median_hours_to_sell']:.1f} h" if x.get("median_hours_to_sell") is not None
              else "–"] for x in rows],
            [guide.promise_tone(x.get("gap")) for x in rows])

    @staticmethod
    def _data_by_mode(r: dict) -> str:
        rows = [m for m in r.get("by_mode") or [] if m.get("posts")]
        if not rows:
            return ""
        return html_table(
            ["Mode", "Posts", "Sold", "Net", "Gold per hour listed", "Extra margin"],
            [[html.escape(str(m.get("mode_name") or "")), _n(m.get("posts")),
              _pct(m.get("sell_through")), format_money(m.get("net")),
              format_money(int(m["gold_per_hour"])) if m.get("gold_per_hour") is not None
              else "–", format_money(m.get("extra"))] for m in rows])

    # -- the cards that are not checks of the old page -----------------------
    @staticmethod
    def _data_selling(r: dict) -> str:
        return ChecksPage._data_by_mode(r)

    @staticmethod
    def _data_gold(r: dict) -> str:
        g = r.get("gold") or {}
        if not g.get("rows"):
            return ""
        last = fmt.time_text(g["last_at"]) if g.get("last_at") else "–"
        return html_table(["", "Value"], [["Ledger rows", _n(g.get("rows"))],
                                          ["Characters", _n(g.get("characters"))],
                                          ["Newest row", html.escape(last)]])

    @staticmethod
    def _data_champion(r: dict) -> str:
        from .. import checks
        run = r.get("global_run") or {}
        if not run:
            return ""
        rows = [["App version of the newest statistics run (any market)", html.escape(str(run.get(
                    "app_version") or "–"))],
                ["Settings hash of that run", html.escape(str(run.get("settings_hash") or "–"))],
                ["Settings hash in use now", html.escape(str(r.get("settings_hash") or "–"))],
                ["Demand factor applied (D1)", f"{checks.D1_APPLIED:g} (neutral)"],
                ["Hidden flow (D4)", "on" if checks.HIDDEN_FLOW else "off"]]
        return html_table(["", "Value"], rows) + (
            "<p>The champion is the policy in use. It changes only by a reviewed code change"
            " approved by the Product Owner: this page has no promote button.</p>")

    @staticmethod
    def _data_review(r: dict) -> str:
        from .. import readiness10g as r10
        rows = []
        for key, x in r10.RECONFIGURE_REVIEW.items():
            title = guide.BLOCKS[key][0] if key in guide.BLOCKS else key
            rows.append([html.escape(title), html.escape(reconfigure.rule_kind(key)),
                         html.escape(str(x.get("kind") or "")),
                         html.escape(str(x.get("track") or "–")),
                         html.escape(str(x.get("evidence_before_any_change") or ""))])
        return html_table(["Rule", "Window", "Kind", "Track", "Evidence before any change"],
                          rows).replace(" align=right", "")

    @staticmethod
    def _data_tracks(r: dict) -> str:
        from .. import readiness10g as r10
        status = (r.get("readiness") or {}).get("track_status") or {}
        rows = [[html.escape(k), html.escape(t.get("name", "")),
                 html.escape(t.get("evidence", "")),
                 html.escape(str((status.get(k) or {}).get("status") or "not computed"))]
                for k, t in r10.TRACKS.items()]
        return (html_table(["Track", "Measures", "Evidence it needs", "Status"], rows)
                .replace(" align=right", "")
                + f"<p>Preregistration design hash {r10.PREREG_DESIGN_SHA256}. Approved"
                  f" manifests: {len(r10.APPROVED_MANIFESTS) or 'none'}.</p>")

    @staticmethod
    def _data_readiness(r: dict) -> str:
        rd = r.get("readiness") or {}
        if not rd.get("computed"):
            return ""
        reasons = rd.get("global_reasons") or []
        out = html_table(["", "Value"], [
            ["Project status", html.escape(str(rd.get("project_status") or "–"))],
            ["Manifest level", html.escape(str(rd.get("manifest_level") or "–"))],
            ["Report hash", html.escape(str(rd.get("report_sha256") or "–")[:16])],
            ["Computed on", html.escape(str(rd.get("note") or ""))]])
        if reasons:
            out += "<ul>" + "".join(f"<li>{html.escape(str(x))}</li>" for x in reasons) \
                + "</ul>"
        return out

    @staticmethod
    def _data_recorded(r: dict) -> str:
        rd = r.get("readiness") or {}
        ts = rd.get("track_status") or {}
        if not rd.get("computed"):
            return ""
        rows = [[k, html.escape(str((ts.get(k) or {}).get("status") or "–")),
                 html.escape(str((ts.get(k) or {}).get("why") or ""))] for k in ("C", "D")]
        return html_table(["Track", "Status", "Why"], rows).replace(" align=right", "")
