"""Checks of the method: the app's report card.

What the app said (prices, chances, sales it believed it saw) against what
really happened, for the auction house you look at. Layout, top to bottom:
an "at a glance" row with one tile per check (click: go to it), the five
ideas needed to read the page, the checks grouped by the question they
answer (each with its data, a short explanation, what it means now and an
(i) button with the long explanation, and a Reconfigure button when it is
orange or red: reconfigure_window.py), the decision guide (rows that apply
now are marked) and a glossary. Texts and readings: checks_guide.py.
"""

from __future__ import annotations

import html

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFrame, QGridLayout, QHBoxLayout,
                               QLabel, QPushButton, QScrollArea, QTextBrowser, QToolButton,
                               QVBoxLayout, QWidget)

from .. import checks_guide as guide
from .. import fmt, reconfigure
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


class Tile(QFrame):
    """One check at a glance: name, number, what it means. Click: go to it."""

    def __init__(self, title: str, on_click):
        super().__init__(objectName="Card")
        self.setProperty("link", True)
        self.setCursor(Qt.PointingHandCursor)
        self.on_click = on_click
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(2)
        self.title = QLabel(title, objectName="CardTitle")
        self.value = QLabel("–", objectName="CardValue")
        self.value.setStyleSheet("font-size: 12pt;")
        self.sub = QLabel("", objectName="CardSub")
        self.sub.setWordWrap(True)
        for w in (self.title, self.value, self.sub):
            layout.addWidget(w)

    def set(self, verdict: guide.Verdict) -> None:
        from .theme import colors
        color = colors().get(verdict.tone) if verdict.tone else colors()["muted"]
        self.value.setText(f"{TONE_ICON[verdict.tone]} {verdict.headline}")
        self.value.setStyleSheet(f"font-size: 12pt; color: {color};")
        self.sub.setText(verdict.text)
        self.setToolTip(verdict.text)

    def mousePressEvent(self, event):  # noqa: N802 (Qt name)
        self.on_click()
        super().mousePressEvent(event)


class Block(QFrame):
    """One check: title + (i), the question, a short explanation, what it
    means now, the data and what the columns are."""

    def __init__(self, key: str, page):
        super().__init__(objectName="Card")
        title, question, short, columns, detail = guide.BLOCKS[key]
        self.key = key
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 12)
        layout.setSpacing(6)
        head = QHBoxLayout()
        head.addWidget(QLabel(title, objectName="BlockTitle"))
        head.addWidget(info_button(title, detail, page))
        head.addStretch(1)
        self.reconfigure = QPushButton(reconfigure.button_label(key))
        self.reconfigure.setToolTip(
            "What was observed, why it matters and what would settle it (opens a window that"
            " stays open)" if key not in reconfigure.OPERATIONAL else
            "What was observed and the operational settings that address it (opens a window"
            " that stays open while you go to Settings)")
        self.reconfigure.clicked.connect(lambda: page.open_reconfigure(key))
        self.reconfigure.hide()
        head.addWidget(self.reconfigure)
        layout.addLayout(head)
        q = label(question, wrap=True)
        q.setStyleSheet("font-style: italic;")
        layout.addWidget(q)
        layout.addWidget(label(short, muted=True, wrap=True))
        self.verdict = label("", wrap=True, name="Plain")
        layout.addWidget(self.verdict)
        self.data = label("", wrap=True)
        self.data.setTextFormat(Qt.RichText)
        layout.addWidget(self.data)
        self.columns = label(columns, muted=True, wrap=True)
        self.columns.setStyleSheet("font-size: 9pt;")
        layout.addWidget(self.columns)

    def set(self, verdict: guide.Verdict, data_html: str) -> None:
        self.verdict.setObjectName(TONE_STYLE[verdict.tone])
        self.verdict.setText(f"{TONE_ICON[verdict.tone]}  {verdict.text}")
        self.verdict.style().unpolish(self.verdict)
        self.verdict.style().polish(self.verdict)
        self.reconfigure.setVisible(reconfigure.available(self.key, verdict))
        self.data.setText(data_html)
        self.data.setVisible(bool(data_html))
        self.columns.setVisible(bool(data_html))


class ChecksPage(Page):
    key = "checks"
    title = "Checks of the method"
    subtitle = ("How often the app was right. The app's report card: what it said (prices, chances, sales it believed it"
                " saw) against what really happened, for the auction house you look at."
                " Updated with every statistics run (the backtest at most once a day)."
                " Press (i) for the full explanation of each part.")

    def __init__(self, shared, parent=None):
        super().__init__(shared, parent)
        formulas = QPushButton("Formulas && methodology")
        formulas.setToolTip("Sections 15 and 16 have the formulas of every check")
        formulas.clicked.connect(lambda: shared.go("methodology"))
        self.head_right.addWidget(formulas)
        self.result: dict = {}
        self.verdicts: dict[str, guide.Verdict] = {}
        self.dialog: InfoDialog | None = None
        self.reconfigure_windows: dict = {}

        body = QWidget()
        self.body = QVBoxLayout(body)
        self.body.setContentsMargins(0, 0, 8, 0)
        self.body.setSpacing(10)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.NoFrame)
        self.scroll.setWidget(body)

        # at a glance
        self.blocks: dict[str, Block] = {}
        self.tiles: dict[str, Tile] = {}
        self._group_head("At a glance", "One tile per check: ● fine, ▲ worth a look,"
                         " ■ a problem, ○ no data yet. Click a tile to go to its check.")
        grid = QGridLayout()
        grid.setSpacing(10)
        keys = [k for _t, _q, ks in guide.GROUPS for k in ks]
        for i, key in enumerate(keys):
            tile = Tile(guide.BLOCKS[key][0], lambda k=key: self.go_to(k))
            self.tiles[key] = tile
            grid.addWidget(tile, i // 3, i % 3)
        for col in range(3):
            grid.setColumnStretch(col, 1)
        self.body.addLayout(grid)

        # the ideas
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
        self.body.addWidget(ideas)

        # the checks
        for title, text, ks in guide.GROUPS:
            self._group_head(title, text)
            for key in ks:
                block = Block(key, self)
                self.blocks[key] = block
                self.body.addWidget(block)

        # decision guide, routine, glossary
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
        self.body.addWidget(dbox)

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
        self.body.addWidget(gbox)
        self.body.addStretch(1)
        self.add(self.scroll, 1)
        self._show_decisions(set())

    def _group_head(self, title: str, text: str) -> None:
        self.body.addWidget(QLabel(title, objectName="GroupHead"))
        if text:
            self.body.addWidget(label(text, muted=True, wrap=True))

    # -- actions ---------------------------------------------------------------
    def show_info(self, title: str, body: str) -> None:
        self.dialog = InfoDialog(title, body, self)
        self.dialog.show()

    def open_reconfigure(self, key: str):
        """The Reconfigure window of a check (one per check, not modal)."""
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
        if block is not None:
            self.scroll.ensureWidgetVisible(block, 0, 40)
            self.scroll.verticalScrollBar().setValue(block.y())

    def refresh(self) -> None:
        self.load_async(self.shared.ctx.market, self.shared.data.checks, self.show_checks,
                        channel="checks")

    # -- showing ---------------------------------------------------------------
    def show_checks(self, result: dict) -> None:
        self.result = result = result or {}
        self.verdicts = verdicts = guide.verdicts(result)
        for key, v in verdicts.items():
            self.tiles[key].set(v)
            self.blocks[key].set(v, self._data_html(key, result))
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
        return getattr(self, f"_data_{key}")(r)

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
