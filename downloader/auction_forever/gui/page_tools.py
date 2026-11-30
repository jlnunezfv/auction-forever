"""Tools (database and Wowhead names) and Settings (inside the app)."""

from __future__ import annotations

import dataclasses

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout,
                               QGroupBox, QHBoxLayout, QLineEdit, QMessageBox, QPushButton,
                               QScrollArea, QSpinBox, QVBoxLayout, QWidget)

from .. import wowhead
from ..config import FACTIONS, HELP, NESTED_HELP, REGIONS, RULESET_TYPES, WOWHEAD_MIN_SECONDS
from .page import Page
from .theme import THEMES
from .widgets import label

SHORTCUTS = (
    ("Ctrl+F", "Search an item"),
    ("Ctrl+1 ... Ctrl+8", "Go to a page of the sidebar"),
    ("Alt+Left", "Back (from an item sheet)"),
    ("F5", "Read the data again"),
    ("Ctrl+D", "Download now"),
    ("Ctrl+E", "Export the table of the page (Excel / CSV)"),
    ("Ctrl+L", "Switch light / dark theme"),
    ("F1", "This list"),
    ("Ctrl+Q", "Quit"),
)


def _group(title: str, text: str, *buttons) -> QGroupBox:
    box = QGroupBox(title)
    layout = QVBoxLayout(box)
    layout.addWidget(label(text, muted=True, wrap=True))
    row = QHBoxLayout()
    for b in buttons:
        row.addWidget(b)
    row.addStretch(1)
    layout.addLayout(row)
    return box


class ToolsPage(Page):
    key = "tools"
    title = "Tools"

    def __init__(self, shared, parent=None):
        super().__init__(shared, parent)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)

        self.crawl_button = QPushButton("Get all Wowhead names: Start")
        self.crawl_button.clicked.connect(self.toggle_crawler)
        self.crawl_status = label(muted=True, wrap=True)
        box = _group("Wowhead item names",
                     "Asks Wowhead for the name of every item, one at a time (the pause between"
                     " two requests is set in Settings), items without a Blizzard name first."
                     " It pauses on errors and stops if Wowhead refuses.", self.crawl_button)
        box.layout().addWidget(self.crawl_status)
        layout.addWidget(box)

        unify = QPushButton("Unify by faction...")
        unify.clicked.connect(lambda: shared.action("unify"))
        layout.addWidget(_group(
            "Unify by faction",
            "Combines every stored download by faction (all houses of a faction per hour),"
            " checks every auction again for cancellations and recalculates the selling"
            " statistics. New downloads are combined automatically.", unify))

        folder = QPushButton("Open data folder")
        folder.clicked.connect(lambda: shared.action("data_folder"))
        log = QPushButton("Open log")
        log.clicked.connect(lambda: shared.action("open_log"))
        layout.addWidget(_group("Files", "The data folder has history.db, the raw downloads"
                                " and the files for the addon.", folder, log))

        clear = QPushButton("Clear database...", objectName="Danger")
        clear.clicked.connect(self._confirm_clear)
        layout.addWidget(_group(
            "Clear database", "Deletes ALL price, auction and sales history. Item names, the"
            " watchlist and API request counts are kept. Cannot be undone.", clear))
        layout.addStretch(1)
        self.add(body, 1)
        self.timer = QTimer(self, interval=1000)
        self.timer.timeout.connect(self._show_crawler)

    # -- Wowhead names ------------------------------------------------------
    def toggle_crawler(self) -> None:
        shared = self.shared
        if shared.crawler is None:
            shared.crawler = wowhead.NameCrawler(shared.data.db_path,
                                                 interval=lambda: shared.wowhead_seconds)
        if shared.crawler.running:
            shared.crawler.stop()
            shared.data_changed.emit()  # show the names found
        else:
            shared.crawler.start()
            self.timer.start()
        self._show_crawler()

    def _show_crawler(self) -> None:
        crawler = self.shared.crawler
        running = crawler is not None and crawler.running
        self.crawl_button.setText(f"Get all Wowhead names: {'Stop' if running else 'Start'}")
        self.crawl_status.setText(crawler.status if crawler else "")
        if not running and self.timer.isActive():
            self.timer.stop()
            self.shared.data_changed.emit()

    # -- clear database -----------------------------------------------------
    def _confirm_clear(self) -> None:
        if QMessageBox.warning(
                self, "Clear database",
                "Delete ALL price, auction and sales history from the database?\n\n"
                "Item names, the watchlist and API request counts are kept.",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        if QMessageBox.warning(
                self, "Clear database: are you sure?",
                "This cannot be undone. The history will be lost for good.\n\nReally delete it?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        self.shared.action("clear_db")

    def refresh(self) -> None:
        self._show_crawler()


class SettingsPage(Page):
    key = "settings"
    title = "Settings"
    subtitle = ("Saved in config.json next to the app. Hover a setting to see what it does."
                " Downloads use the new settings at once.")

    def __init__(self, shared, parent=None):
        super().__init__(shared, parent)
        save = QPushButton("Save settings", objectName="Primary")
        save.clicked.connect(self.save)
        revert = QPushButton("Undo changes")
        revert.clicked.connect(self.refresh)
        raw = QPushButton("Open config.json")
        raw.clicked.connect(lambda: shared.action("edit_config"))
        reload = QPushButton("Reload config.json")
        reload.setToolTip("Read config.json again after editing it by hand")
        reload.clicked.connect(lambda: (shared.action("reload"), self.refresh()))
        for b in (revert, raw, reload, save):
            self.head_right.addWidget(b)
        self.message = label(wrap=True)
        self.add(self.message)
        self.message.hide()

        body = QWidget()
        cols = QHBoxLayout(body)
        cols.setContentsMargins(0, 0, 0, 0)
        left = QVBoxLayout()
        right = QVBoxLayout()
        cols.addLayout(left, 3)
        cols.addLayout(right, 2)

        self.fields: dict[str, QWidget] = {}
        api = QGroupBox("Battle.net API")
        form = QFormLayout(api)
        self.fields["client_id"] = QLineEdit()
        secret = QLineEdit(echoMode=QLineEdit.Password)
        show = QCheckBox("show")
        show.toggled.connect(lambda on: secret.setEchoMode(
            QLineEdit.Normal if on else QLineEdit.Password))
        row = QHBoxLayout()
        row.addWidget(secret)
        row.addWidget(show)
        self.fields["client_secret"] = secret
        region = QComboBox()
        region.addItems(list(REGIONS))
        self.fields["region"] = region
        self.fields["locale"] = QLineEdit()
        form.addRow("Client ID", self.fields["client_id"])
        form.addRow("Client secret", row)
        form.addRow("Region", region)
        form.addRow("Language of item names", self.fields["locale"])
        form.addRow(label('Create a client at <a href="https://develop.battle.net/access/clients">'
                          "develop.battle.net</a> (free) and paste its ID and secret.",
                          muted=True, wrap=True))
        left.addWidget(api)

        dl = QGroupBox("Downloads")
        form = QFormLayout(dl)
        self.fields["interval_minutes"] = QSpinBox(minimum=1, maximum=1440, suffix=" min")
        self.fields["parallel_downloads"] = QSpinBox(minimum=0, maximum=100)
        self.fields["parallel_downloads"].setSpecialValueText("all at once")
        self.fields["keep_snapshots_days"] = QSpinBox(maximum=3650, suffix=" days")
        self.fields["keep_snapshots_days"].setSpecialValueText("keep all")
        self.fields["history_enabled"] = QCheckBox("Keep the price and sales history")
        self.fields["keep_auction_days"] = QSpinBox(maximum=3650, suffix=" days")
        self.fields["keep_auction_days"].setSpecialValueText("keep all")
        form.addRow("Download every", self.fields["interval_minutes"])
        form.addRow("Houses at the same time", self.fields["parallel_downloads"])
        form.addRow("Delete raw downloads after", self.fields["keep_snapshots_days"])
        form.addRow("", self.fields["history_enabled"])
        form.addRow("Delete single ended auctions after", self.fields["keep_auction_days"])
        left.addWidget(dl)

        files = QGroupBox("Files")
        form = QFormLayout(files)
        self.fields["data_dir"] = QLineEdit()
        self.fields["addon_export_path"] = QLineEdit()
        browse = QPushButton("Browse...")
        browse.clicked.connect(self._browse_addon)
        row = QHBoxLayout()
        row.addWidget(self.fields["addon_export_path"])
        row.addWidget(browse)
        form.addRow("Data folder", self.fields["data_dir"])
        form.addRow("Extra .lua file for the addon", row)
        left.addWidget(files)
        left.addStretch(1)

        what = QGroupBox("What to download")
        form = QFormLayout(what)
        self.checks: dict[tuple[str, str], QCheckBox] = {}
        for group, keys in (("rulesets", RULESET_TYPES), ("factions", FACTIONS)):
            for key in keys:
                box = QCheckBox(NESTED_HELP[group][key])
                self.checks[(group, key)] = box
                form.addRow(box)
        right.addWidget(what)

        wh = QGroupBox("Wowhead")
        form = QFormLayout(wh)
        self.fields["wowhead_seconds"] = QDoubleSpinBox(minimum=WOWHEAD_MIN_SECONDS,
                                                        maximum=3600, decimals=1, suffix=" s")
        form.addRow("Seconds between requests", self.fields["wowhead_seconds"])
        right.addWidget(wh)

        look = QGroupBox("Window")
        form = QFormLayout(look)
        self.theme = QComboBox()
        for t in THEMES:
            self.theme.addItem({"system": "Same as Windows"}.get(t, t.capitalize()), t)
        self.theme.setCurrentIndex(max(0, self.theme.findData(self.prefs["theme"])))
        self.theme.currentIndexChanged.connect(
            lambda: shared.action("theme", self.theme.currentData()))
        form.addRow("Theme", self.theme)
        self.names = QComboBox()
        self.names.addItem("Blizzard", "blizzard")
        self.names.addItem("Wowhead (Blizzard where unknown)", "wowhead")
        self.names.setCurrentIndex(max(0, self.names.findData(self.prefs["names"])))
        self.names.currentIndexChanged.connect(
            lambda: shared.set_names(self.names.currentData()))
        form.addRow("Item names", self.names)
        keys = label("<br>".join(f"<b>{k}</b>: {t}" for k, t in SHORTCUTS), wrap=True)
        form.addRow("Shortcuts", keys)
        right.addWidget(look)
        right.addStretch(1)

        for key, widget in self.fields.items():
            if key in HELP:
                widget.setToolTip(HELP[key])
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setWidget(body)
        self.add(scroll, 1)

    def _browse_addon(self) -> None:
        path, _f = QFileDialog.getSaveFileName(self, "Extra .lua file for the addon",
                                               self.fields["addon_export_path"].text(),
                                               "Lua file (*.lua)")
        if path:
            self.fields["addon_export_path"].setText(path)

    def refresh(self) -> None:
        get = self.shared.actions.get("config")
        cfg = get() if get else None
        if cfg is None:
            return
        f = self.fields
        f["client_id"].setText(cfg.client_id)
        f["client_secret"].setText(cfg.client_secret)
        f["region"].setCurrentText(cfg.region)
        f["locale"].setText(cfg.locale)
        f["interval_minutes"].setValue(int(cfg.interval_minutes))
        parallel = cfg.parallel_downloads
        f["parallel_downloads"].setValue(0 if str(parallel).lower() == "all" else int(parallel))
        f["keep_snapshots_days"].setValue(int(cfg.keep_snapshots_days))
        f["history_enabled"].setChecked(bool(cfg.history_enabled))
        f["keep_auction_days"].setValue(int(cfg.keep_auction_days))
        f["data_dir"].setText(cfg.data_dir)
        f["addon_export_path"].setText(cfg.addon_export_path)
        f["wowhead_seconds"].setValue(float(cfg.wowhead_seconds))
        for (group, key), box in self.checks.items():
            box.setChecked(bool(getattr(cfg, group).get(key)))
        self.theme.setCurrentIndex(max(0, self.theme.findData(self.prefs["theme"])))
        self.names.setCurrentIndex(max(0, self.names.findData(self.prefs["names"])))
        problems = self.shared.actions.get("problems", lambda: [])()
        self._show_message(" ".join(problems), "Bad" if problems else None)

    def values(self, cfg):
        """A copy of cfg with the values of the form."""
        f = self.fields
        wowhead_seconds = f["wowhead_seconds"].value()
        return dataclasses.replace(
            cfg, client_id=f["client_id"].text().strip(),
            client_secret=f["client_secret"].text().strip(),
            region=f["region"].currentText(), locale=f["locale"].text().strip() or "en_US",
            interval_minutes=f["interval_minutes"].value(),
            parallel_downloads=f["parallel_downloads"].value(),
            keep_snapshots_days=f["keep_snapshots_days"].value(),
            history_enabled=f["history_enabled"].isChecked(),
            keep_auction_days=f["keep_auction_days"].value(),
            data_dir=f["data_dir"].text().strip() or "data",
            addon_export_path=f["addon_export_path"].text().strip(),
            wowhead_seconds=int(wowhead_seconds) if wowhead_seconds.is_integer()
            else wowhead_seconds,
            rulesets={k: self.checks[("rulesets", k)].isChecked() for k in RULESET_TYPES},
            factions={k: self.checks[("factions", k)].isChecked() for k in FACTIONS})

    def save(self) -> None:
        get = self.shared.actions.get("config")
        save = self.shared.actions.get("save_config")
        if get is None or save is None:
            return
        cfg = self.values(get())
        problems = cfg.validate()
        if problems:
            self._show_message("Not saved: " + " ".join(problems), "Bad")
            return
        error = save(cfg)
        if error:
            self._show_message(f"Not saved: {error}", "Bad")
        else:
            self._show_message("Saved. Downloads use the new settings from now on.", "Good")

    def _show_message(self, text: str, kind: str | None) -> None:
        self.message.setObjectName(kind or "")
        self.message.setStyleSheet("")  # re-read the style of the new name
        self.message.style().unpolish(self.message)
        self.message.style().polish(self.message)
        self.message.setText(text)
        self.message.setVisible(bool(text))
