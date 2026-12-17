"""Data & health > Validation Center (10G.2-A skeleton, docs/audit/27 §9,
§17.9): in-game test results, the guided Test Center's runs (10G.2-B), the
evidence imported from the addon's traces, the Decision Journal coverage, the
readiness gate (on demand) and the versions. The only thing it writes is a
test session you prepare (which tests the game's Test Center offers); it
never changes a price, a setting or a result."""

from __future__ import annotations

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout,
                               QLabel, QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit,
                               QPushButton, QTextBrowser, QVBoxLayout)

from .. import __version__, evidencepkg, testcatalog, testcenter, validationcenter, verdicts
from .page import Page


class ValidationPage(Page):
    key = "validation"
    title = "Validation Center"
    subtitle = ("What is known about the in-game tests, the guided Test Center's runs, the"
                " evidence the app has imported, the Decision Journal and the readiness gate."
                " Nothing here changes a price or a setting. Verdicts are computed from the"
                " evidence; reviews and acceptance are recorded only by you, per evidence"
                " package.")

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
        # 10G.2-C (docs/audit/32): evidence packages, review and acceptance
        package = QPushButton("Build evidence package")
        package.setToolTip("Freezes the evidence of a run in an immutable folder (raw records,"
                           " definition, assertion results). Needed before review and"
                           " acceptance.")
        package.clicked.connect(self.build_package)
        review = QPushButton("Record independent review")
        review.setToolTip("Records a review made by the independent reviewer, with its source,"
                          " for one evidence package. The app never records one by itself.")
        review.clicked.connect(lambda: self.record_decision("review"))
        accept = QPushButton("Record acceptance")
        accept.setToolTip("Your decision as Product Owner on one evidence package.")
        accept.clicked.connect(lambda: self.record_decision("acceptance"))
        for b in (package, review, accept):
            self.head_right.addWidget(b)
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

    # -- 10G.2-C: verdict interface (mockups docs/audit/ux/c) ---------------
    def _runs(self) -> list[dict]:
        return [r for r in (self.result.get("verdicts") or {}).get("runs") or []
                if r.get("available")]

    def _pick(self, title: str, intro: str, items: list[tuple[str, str]]):
        """A small dialog: choose one entry; returns its key or None."""
        dlg = QDialog(self)
        dlg.setWindowTitle(title)
        lay = QVBoxLayout(dlg)
        label = QLabel(intro)
        label.setWordWrap(True)
        lay.addWidget(label)
        box = QComboBox()
        for key, text in items:
            box.addItem(text, key)
        lay.addWidget(box)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        lay.addWidget(buttons)
        return box.currentData() if dlg.exec() and items else None

    def build_package(self) -> None:
        runs = self._runs()
        if not runs:
            self.body.setHtml("<p>No Test Center run to package yet. Press Refresh after the"
                              " game's file was imported.</p>")
            return
        run_id = self._pick("Build evidence package",
                            "The package freezes this run's evidence as it is now. A later"
                            " change of the evidence needs a new package (and a new review).",
                            [(r["run_id"], f"{r['test_id']}  {r['run_id']}  — {r['label']}")
                             for r in runs])
        if not run_id:
            return
        region = self.data.region
        root = self.shared.store.db_path.parent / "evidence"

        def load(params):
            conn = self.data._connect()
            if conn is None:
                raise RuntimeError("no database yet")
            return evidencepkg.build(conn, region, params, root, __version__)

        def done(out):
            if out.get("row"):
                self.shared.store.save_evidence_package(out["row"])
            self.refresh()

        def failed(message):
            self.body.setHtml(f"<p>The evidence package was not built: {message}</p>")

        self.load_async(run_id, load, done, "evidence package", channel="evidence-package",
                        on_error=failed)

    def record_decision(self, kind: str) -> None:
        """The Product Owner records an independent review (with its source) or
        an acceptance, for the current package of one run. Validated by
        verdicts.review_args / acceptance_args before it is written."""
        runs = [r for r in self._runs() if r["package"]["current"]
                and r["package"]["matches_evidence"]]
        if not runs:
            self.body.setHtml("<p>No run has a current evidence package: build one"
                              " first.</p>")
            return
        dlg = QDialog(self)
        review = kind == "review"
        dlg.setWindowTitle("Record independent review" if review else "Record acceptance")
        lay = QVBoxLayout(dlg)
        intro = QLabel(
            "Record the review made by the independent reviewer, as written in its source."
            " Claude never records a review of its own work." if review else
            "Your own decision as Product Owner, bound to this evidence package (the app never"
            " infers it). A technical fail stays a fail: 'accepted with known failure' is an"
            " exception, not Passed, and needs a reason, its scope and the limitation."
            " Not applicable is not Passed either.")
        intro.setWordWrap(True)
        lay.addWidget(intro)
        form = QFormLayout()
        run_box = QComboBox()
        for r in runs:
            run_box.addItem(f"{r['test_id']}  {r['run_id']}  package"
                            f" {r['package']['current'][:12]}  — {r['label']}",
                            r["package"]["current"])
        form.addRow("Run / package", run_box)
        # C2: the exact package identity, copyable, and its folder
        ident = QLineEdit()
        ident.setReadOnly(True)
        root = self.shared.store.db_path.parent / "evidence"
        by_sha = {r["package"]["current"]: r for r in runs}

        def show_identity():
            ident.setText(run_box.currentData() or "")

        run_box.currentIndexChanged.connect(lambda _i: show_identity())
        show_identity()
        form.addRow("Package identity", ident)
        tools = QHBoxLayout()
        copy = QPushButton("Copy package identity")
        copy.clicked.connect(lambda: QGuiApplication.clipboard().setText(ident.text()))
        folder = QPushButton("Open evidence folder")

        def open_folder():
            r = by_sha.get(run_box.currentData())
            pkgs = verdicts.packages(self.data._connect(), r["run_id"]) if r else []
            rel = next((p["folder"] for p in pkgs if p["package_sha"] == ident.text()), None)
            if rel:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(root / rel)))

        folder.clicked.connect(open_folder)
        tools.addWidget(copy)
        tools.addWidget(folder)
        form.addRow("", tools)
        choice = QComboBox()
        for v in (verdicts.REVIEW_FINDINGS if review else verdicts.ACCEPTANCE):
            choice.addItem(v.replace("_", " "), v)
        form.addRow("Finding" if review else "Decision", choice)
        reviewer = QLineEdit()
        reviewer.setPlaceholderText("who reviewed (for example ChatGPT)")
        source = QLineEdit()
        source.setPlaceholderText("where the review is written (link, file or message)")
        if review:
            form.addRow("Reviewer", reviewer)
            form.addRow("Source", source)
        text = QPlainTextEdit()
        text.setPlaceholderText("note" if review else "reason (required for N/A and for a"
                                " known failure)")
        text.setFixedHeight(80)
        form.addRow("Note" if review else "Reason", text)
        # C3: a known failure states what it covers and the limitation accepted
        scope = QLineEdit()
        scope.setPlaceholderText("what this decision covers (required for a known failure)")
        limitation = QLineEdit()
        limitation.setPlaceholderText("the limitation you accept (required for a known"
                                      " failure)")
        if not review:
            form.addRow("Scope", scope)
            form.addRow("Limitation", limitation)
        lay.addLayout(form)
        note = QLabel("")
        note.setWordWrap(True)
        lay.addWidget(note)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.rejected.connect(dlg.reject)
        lay.addWidget(buttons)

        def ok():
            conn = self.data._connect()
            if conn is None:
                note.setText("No database yet.")
                return
            try:
                if review:
                    args = verdicts.review_args(conn, run_box.currentData(), reviewer.text(),
                                                source.text(), choice.currentData(),
                                                text.toPlainText())
                else:
                    args = verdicts.acceptance_args(conn, run_box.currentData(),
                                                    choice.currentData(), text.toPlainText(),
                                                    scope=scope.text(),
                                                    limitation=limitation.text())
            except ValueError as exc:
                note.setText(f"Not recorded: {exc}")
                return
            (self.shared.store.save_review if review else self.shared.store.save_acceptance)(args)
            dlg.accept()

        buttons.accepted.connect(ok)
        dlg.resize(640, 360)
        if dlg.exec():
            self.refresh()
