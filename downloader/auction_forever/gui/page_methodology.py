"""Formulas & methodology: how every number is computed, with the settings in use."""

from __future__ import annotations

from PySide6.QtWidgets import QFileDialog, QPushButton, QTextBrowser

from .. import methodology
from .page import Page


class MethodologyPage(Page):
    key = "methodology"
    title = "Formulas & methodology"
    subtitle = ("How the prices, chances, flips and profits are computed. The values shown are"
                " the settings in use (Settings, analysis tabs).")

    def __init__(self, shared, parent=None):
        super().__init__(shared, parent)
        settings = QPushButton("Open settings")
        settings.clicked.connect(lambda: shared.go("settings"))
        save = QPushButton("Save as HTML...")
        save.clicked.connect(self._save)
        self.head_right.addWidget(settings)
        self.head_right.addWidget(save)
        self.text = QTextBrowser()
        self.text.setOpenExternalLinks(True)
        self.add(self.text, 1)

    def refresh(self) -> None:
        bar = self.text.verticalScrollBar()
        pos = bar.value()
        self.text.setHtml(methodology.html())
        bar.setValue(pos)

    def _save(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Save the methodology",
                                              "auction-forever-methodology.html",
                                              "Web page (*.html)")
        if path:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("<!doctype html><meta charset='utf-8'><title>Formulas &amp;"
                         " methodology</title>" + methodology.html())
