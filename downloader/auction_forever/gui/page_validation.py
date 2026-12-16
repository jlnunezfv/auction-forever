"""Data & health > Validation Center (10G.2-A skeleton, docs/audit/27 §9,
§17.9): in-game test results, the guided Test Center's runs (10G.2-B), the
evidence imported from the addon's traces, the Decision Journal coverage, the
readiness gate (on demand) and the versions. The only thing it writes is a
test session you prepare (which tests the game's Test Center offers); it
never changes a price, a setting or a result."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QLabel, QListWidget, QListWidgetItem,
                               QPushButton, QTextBrowser, QVBoxLayout)

from .. import testcatalog, testcenter, validationcenter
from .page import Page


class ValidationPage(Page):
    key = "validation"
    title = "Validation Center"
    subtitle = ("What is known about the in-game tests, the guided Test Center's runs, the"
                " evidence the app has imported, the Decision Journal and the readiness gate."
                " Nothing here changes a price, a setting or a result. Verdicts, reviews and"
                " acceptance come in the next step of 10G.2 (delivery C).")

    def __init__(self, shared, parent=None):
        super().__init__(shared, parent)
        self.body = QTextBrowser()
        self.body.setOpenExternalLinks(False)
        self.layout_.addWidget(self.body, 1)
        refresh = QPushButton("Refresh")
        refresh.clicked.connect(self.refresh)
        self.ready_button = QPushButton("Compute readiness")
        self.ready_button.setToolTip("Runs the readiness gate on the current data (about 15 s)."
                                     " Display only: the reproducible run is done on a backup.")
        self.ready_button.clicked.connect(self.compute_readiness)
        prepare = QPushButton("Prepare test session")
        prepare.setToolTip("Choose the tests the game's Test Center offers next (sent with the"
                           " next price file; type /reload in the game).")
        prepare.clicked.connect(self.prepare_session)
        self.head_right.addWidget(refresh)
        self.head_right.addWidget(prepare)
        self.head_right.addWidget(self.ready_button)
        self.result: dict = {}
        self.ready: dict | None = None

    def _addons_path(self) -> str:
        get = self.shared.actions.get("config") if hasattr(self.shared, "actions") else None
        cfg = get() if get else None
        return (getattr(cfg, "wow_addons_path", "") or "").strip() if cfg is not None else ""

    def _load(self, params):
        region, addons = params
        conn = self.data._connect()
        if conn is None:
            return {}
        return validationcenter.summary(conn, region, addons)

    def refresh(self) -> None:
        self.load_async((self.data.region, self._addons_path()), self._load, self.show_summary,
                        channel="validation")

    def show_summary(self, result) -> None:
        self.result = dict(result or {})
        if self.ready is not None:
            # shown with its own region and data stamp: render_html marks it
            # stale or for another region instead of presenting it as current
            self.result["readiness"] = self.ready
        self.body.setHtml(validationcenter.render_html(self.result) if self.result
                          else "<p>No database yet.</p>")

    def compute_readiness(self) -> None:
        self.ready_button.setEnabled(False)
        region = self.data.region

        def load(region):
            conn = self.data._connect()
            if conn is None:
                raise RuntimeError("no database yet")
            return validationcenter.readiness(conn, region)

        def done(rep):
            self.ready_button.setEnabled(True)
            self.ready = rep
            self.refresh()  # a fresh summary: its data stamp says if the result is current

        def failed(message):
            self.ready_button.setEnabled(True)
            self.ready = {"computed": False, "error": str(message), "region": region}
            if self.result:
                self.show_summary(self.result)

        self.load_async(region, load, done, "readiness", channel="readiness", on_error=failed)

    def prepare_session(self) -> None:
        """Choose the tests of the next session (testcenter.prepare): the app
        checks its planning prerequisites now and refuses conflicting tests."""
        try:
            cat = testcatalog.load()
        except testcatalog.CatalogError as exc:
            self.body.setHtml(f"<p>The test catalog is not valid: {exc}</p>")
            return
        conn = self.data._connect()
        current = (testcenter.current_plan(conn) or {}).get("test_ids", []) if conn else []
        dlg = QDialog(self)
        dlg.setWindowTitle("Prepare test session")
        lay = QVBoxLayout(dlg)
        lay.addWidget(QLabel(
            "Tick the tests to offer in the game. Tests that conflict cannot share a session."
            " Doing the steps never passes a test: the app checks the evidence and you accept."))
        lst = QListWidget()
        for t in cat["tests"]:
            if not testcatalog.in_game(t):
                continue
            extra = []
            if t["needsOtherPlayer"]:
                extra.append("needs another player")
            if t["goldAtRisk"]:
                extra.append(f"gold at risk {t['goldAtRisk'] / 10000:g}g")
            if not t["finishInSession"]:
                extra.append("more than one session")
            item = QListWidgetItem(f"{t['id']}  {t['title']}  ({t['type'].replace('_', ' ')},"
                                   f" about {t['effortMin']} min"
                                   + (", " + ", ".join(extra) if extra else "") + ")")
            item.setData(Qt.ItemDataRole.UserRole, t["id"])
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if t["id"] in current
                               else Qt.CheckState.Unchecked)
            if t["conflicts"]:
                item.setToolTip("Conflicts with " + ", ".join(t["conflicts"]))
            lst.addItem(item)
        lay.addWidget(lst, 1)
        note = QLabel("")
        note.setWordWrap(True)
        lay.addWidget(note)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        lay.addWidget(buttons)
        buttons.rejected.connect(dlg.reject)

        def accept():
            ids = [lst.item(i).data(Qt.ItemDataRole.UserRole) for i in range(lst.count())
                   if lst.item(i).checkState() == Qt.CheckState.Checked]
            read = self.data._connect()
            if read is None:
                note.setText("No database yet.")
                return
            row, problems = testcenter.prepare(read, self.data.region, ids)
            if problems:
                note.setText("Not prepared: " + "; ".join(problems))
                return
            self.shared.store.save_test_plan(row)
            dlg.accept()

        buttons.accepted.connect(accept)
        dlg.resize(720, 480)
        if dlg.exec():
            self.refresh()
