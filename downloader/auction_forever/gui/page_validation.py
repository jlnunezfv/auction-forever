"""Data & health > Validation Center (10G.2-A skeleton, docs/audit/27 §9,
§17.9): in-game test results, the evidence imported from the addon's traces,
the Decision Journal coverage, the readiness gate (on demand) and the
versions. Read-only: it changes nothing anywhere."""

from __future__ import annotations

from PySide6.QtWidgets import QPushButton, QTextBrowser

from .. import validationcenter
from .page import Page


class ValidationPage(Page):
    key = "validation"
    title = "Validation Center"
    subtitle = ("What is known about the in-game tests, the evidence the app has imported, the"
                " Decision Journal and the readiness gate. Read-only: nothing here changes a"
                " price, a setting or a result. The Test Center (guided tests in game),"
                " verdicts, reviews and acceptance come in the next steps of 10G.2.")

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
        self.head_right.addWidget(refresh)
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
