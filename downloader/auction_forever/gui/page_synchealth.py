"""Data & health > Sync & health (10G.2-D, docs/audit/33): how the evidence
and the prices travel between the game and the app, the seven states of
UX-21 with the time each was observed, the import and publication history,
the Scanner and the Decision Journal as the app holds them, the versions and
what to do about each problem. Read only: it never changes a price, a
setting, a receipt or a result."""

from __future__ import annotations

from PySide6.QtWidgets import QPushButton, QTextBrowser

from .. import synchealth
from .page import Page


class SyncHealthPage(Page):
    key = "synchealth"
    title = "Sync & health"
    subtitle = ("Where your saved files, evidence, receipts and scans are between the game and"
                " the app, and what to do when something is waiting or failed. Nothing is real"
                " time: the game saves at a reload or logout, the app imports within minutes"
                " and answers with its next price file.")

    def __init__(self, shared, parent=None):
        super().__init__(shared, parent)
        self.body = QTextBrowser()
        self.body.setOpenExternalLinks(False)
        self.layout_.addWidget(self.body, 1)
        refresh = QPushButton("Refresh")
        refresh.clicked.connect(self.refresh)
        self.head_right.addWidget(refresh)

    def _paths(self) -> tuple[str, str]:
        get = self.shared.actions.get("config") if hasattr(self.shared, "actions") else None
        cfg = get() if get else None
        return ((getattr(cfg, "wow_addons_path", "") or "").strip(),
                (getattr(cfg, "wow_savedvariables_path", "") or "").strip()) if cfg is not None \
            else ("", "")

    def _load(self, params):
        region, addons, saved = params
        conn = self.data._connect()
        if conn is None:
            return {}
        from .. import addonupdate, ownresults
        files = ownresults.broker_files(addons, saved) if addons else None
        installed = addonupdate.installed_version(addons, "PriceBrokerForever") if addons \
            else None
        from pathlib import Path

        from .. import broker_export
        data_file = Path(addons) / broker_export.DATA_ADDON / "Data.lua" if addons else None
        result = synchealth.report(conn, files, installed, region=region, data_file=data_file)
        from .. import opsacceptance
        result["ops"] = opsacceptance.week_card(conn, region, files, data_file)
        return result

    def refresh(self) -> None:
        addons, saved = self._paths()
        self.load_async((self.data.region, addons, saved), self._load, self.show_report,
                        channel="synchealth")

    def show_report(self, result) -> None:
        from .. import opsacceptance
        self.body.setHtml(synchealth.render_html(result) + opsacceptance.render_html(
            result.get("ops") or {}) if result else "<p>No database yet.</p>")
