"""Settings (inside the app): every setting of config.json.

Two views: Simple (the ten settings most players need, settings_simple.py) and
Advanced (every setting, in tabs, with a search box, a dot on the values
changed from the recommended one and a reset per tab). First-time setup
(setup_wizard.py) opens by itself while the Battle.net API keys are missing.

Where each setting is stored: settings.py."""

from __future__ import annotations

import dataclasses
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (QAbstractButton, QButtonGroup, QCheckBox, QComboBox,
                               QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout,
                               QLabel, QLayout, QLineEdit, QMessageBox, QPushButton, QScrollArea,
                               QSpinBox, QStackedWidget, QTabWidget, QVBoxLayout, QWidget)

from .. import (addon_install, broker_export, datamove, ingame, listexport, listsync,
               tuning)
from ..config import FACTIONS, HELP, NESTED_HELP, REGIONS, RULESET_TYPES, WOWHEAD_MIN_SECONDS
from .page import Page
from .settings_analysis import DOT, AnalysisTab, matches
from .settings_simple import SimpleView
from .settings_pricing import PricingTab
from .theme import THEMES
from .ui.draft import FIELD_TYPES, DraftGuard
from .ui.notice import Notice
from .widgets import label, pro_toggle, reset_all_column_orders

SHORTCUTS = (
    ("Ctrl+F", "Search an item"),
    ("Ctrl+1 ... Ctrl+8", "Go to the destinations of the sidebar (Today ... Help)"),
    ("Alt+Left", "Back (from an item sheet)"),
    ("F5", "Read the data again"),
    ("Ctrl+D", "Download now"),
    ("Ctrl+E", "Export the table of the page (Excel / CSV)"),
    ("Ctrl+L", "Switch light / dark theme"),
    ("F1", "This list"),
    ("Ctrl+Q", "Quit"),
)


class SettingsPage(Page):
    key = "settings"
    title = "Settings"
    subtitle = ("Simple shows the settings most players need; Advanced shows every setting,"
                " with a search. Saved in config.json next to the app.")

    def __init__(self, shared, parent=None):
        super().__init__(shared, parent)
        save = QPushButton("Save settings", objectName="Primary")
        save.clicked.connect(self.save)
        revert = QPushButton("Undo changes")
        revert.clicked.connect(self.undo)
        # Values put into the form by the Reconfigure window of Checks, kept
        # over a refresh of the page (new data) until saved or undone.
        self.pending: dict = {}
        raw = QPushButton("Open config.json")
        raw.clicked.connect(lambda: shared.action("edit_config"))
        reload = QPushButton("Reload config.json")
        reload.setToolTip("Read config.json again after editing it by hand")
        reload.clicked.connect(lambda: (shared.action("reload"), self.reload_form()))
        self.simple_button = QPushButton("Simple", checkable=True)
        self.advanced_button = QPushButton("Advanced", checkable=True)
        self.view_group = QButtonGroup(self)
        self.view_group.setExclusive(True)
        for i, b in enumerate((self.simple_button, self.advanced_button)):
            self.view_group.addButton(b, i)
            b.setToolTip("Simple: the settings most players need. Advanced: every setting.")
        self.view_group.idClicked.connect(self.set_view)
        setup = QPushButton("First-time setup...")
        setup.setToolTip("WoW folder, addons, Battle.net API keys and your first scan, step by"
                         " step")
        setup.clicked.connect(self.open_setup)
        for b in (self.simple_button, self.advanced_button, setup, revert, raw, reload, save):
            self.head_right.addWidget(b)
        self.message = label(wrap=True)
        self.add(self.message)
        self.message.hide()
        # UX-015: config.json changed under a value typed and not saved yet
        # (shown only then).
        self.outside = Notice("warning", "", "Reload", on_action=self._outside_reload)
        self.outside_keep = QPushButton("Keep mine")
        self.outside_keep.setToolTip("Keep the values you typed (not saved yet)")
        self.outside_keep.clicked.connect(self._outside_keep)
        self.outside.layout().addWidget(self.outside_keep)
        self.outside.button.setToolTip("Show the saved values instead of the ones you typed")
        self.add(self.outside)
        self.outside.hide()

        # Tabs: the app's own settings, then one tab per group of analysis
        # settings (tuning.GROUPS).
        self.tabs = QTabWidget()
        pages = {}
        for key, title in (("general", "General"), ("files", "Files and addons"),
                           ("window", "Window")):
            page = QWidget()
            QVBoxLayout(page)
            pages[key] = page
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QScrollArea.NoFrame)
            scroll.setWidget(page)
            self.tabs.addTab(scroll, title)
        left = pages["general"].layout()
        files_tab = pages["files"].layout()
        right = pages["window"].layout()
        self.analysis_tabs: list[AnalysisTab | PricingTab] = []
        for key, title, text in tuning.GROUPS:
            tab = PricingTab(key, text, self) if key == "sell" else AnalysisTab(key, text)
            self.analysis_tabs.append(tab)
            self.tabs.addTab(tab, title)
            tab.changed.connect(self._tab_changed)
        self.tab_titles = [self.tabs.tabText(i) for i in range(self.tabs.count())]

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
        self.recipes_button = QPushButton("Download recipes from Battle.net")
        self.recipes_button.setToolTip("Reads every recipe of every profession from the"
                                       " Battle.net API for the Crafting page (in the"
                                       " background; recipes seen in the game are kept)")
        self.recipes_button.clicked.connect(self._download_recipes)
        self.recipes_status = label(muted=True, wrap=True)
        form.addRow("Recipes", self.recipes_button)
        form.addRow(self.recipes_status)
        left.addWidget(api)

        dl = QGroupBox("Downloads")
        form = QFormLayout(dl)
        self.fields["interval_minutes"] = QSpinBox(minimum=1, maximum=1440, suffix=" min")
        self.fields["parallel_downloads"] = QSpinBox(minimum=0, maximum=100)
        self.fields["parallel_downloads"].setSpecialValueText("all at once")
        self.fields["keep_snapshots_days"] = QSpinBox(maximum=3650, suffix=" days")
        self.fields["keep_snapshots_days"].setSpecialValueText("never (keep in data folder)")
        self.fields["keep_snapshots_days"].setToolTip(
            "Raw downloads (.json.gz) of every auction house (yours included) older than this"
            " many days are moved after each download to the Archive folder (Settings >"
            " Files > Archive folder; empty = archive/market-data inside the data folder):"
            " each file on its own is copied, checked (sha256) and recorded in manifest.jsonl"
            " there before it leaves the data folder. Nothing is deleted: only day folders"
            " left empty are removed, and the database (price history) is not changed. If"
            " the archive cannot take a file (drive missing, no space, no permission) it stays"
            " in the data folder and is tried again at most once a day (Maintenance shows the"
            " last run). At most 500 files or about a minute per download, the rest after the"
            " next ones. Maintenance > Restore from archive puts files back (they then stay 7"
            " days); it does not rebuild deleted database records. 0 = never archive"
            " automatically (keep them in the data folder).")
        self.fields["history_enabled"] = QCheckBox("Keep the price and sales history")
        self.fields["keep_auction_days"] = QSpinBox(maximum=3650, suffix=" days")
        self.fields["keep_auction_days"].setSpecialValueText("keep all")
        self.fields["keep_ingame_days"] = QSpinBox(maximum=3650, suffix=" days")
        self.fields["keep_ingame_days"].setSpecialValueText("keep all")
        self.fields["keep_ingame_days"].setToolTip(
            "After this many days only your own auctions of each in-game scan are kept"
            " (the others were matched with the API already).")
        self.fields["keep_scan_days"] = QSpinBox(maximum=3650, suffix=" days")
        self.fields["keep_scan_days"].setSpecialValueText("keep all")
        self.fields["keep_scan_days"].setToolTip(
            "After this many days only the first scan of each house and day is kept, with its"
            " prices per item; the market sums and the statistics stay. Never fewer days than"
            " the single auctions are kept + 2.")
        self.fields["keep_hourly_days"] = QSpinBox(maximum=3650, suffix=" days")
        self.fields["keep_hourly_days"].setSpecialValueText("keep all")
        self.fields["keep_hourly_days"].setToolTip(
            "After this many days the market prices per hour become one row per day (the"
            " average of its hours). The charts of older days show one point per day.")
        form.addRow("Download every", self.fields["interval_minutes"])
        form.addRow("Houses at the same time", self.fields["parallel_downloads"])
        form.addRow("Archive raw downloads after", self.fields["keep_snapshots_days"])
        form.addRow("", self.fields["history_enabled"])
        form.addRow("Delete single ended auctions after", self.fields["keep_auction_days"])
        form.addRow("Keep whole in-game scans for", self.fields["keep_ingame_days"])
        form.addRow("Keep every scan for", self.fields["keep_scan_days"])
        form.addRow("Keep market prices per hour for", self.fields["keep_hourly_days"])
        left.addWidget(dl)

        files = QGroupBox("Files")
        form = QFormLayout(files)
        self.fields["data_dir"] = QLineEdit(readOnly=True)
        self.fields["data_dir"].setToolTip("Change it with Move data..., which copies the"
                                           " data there first")
        self.fields["addon_export_path"] = QLineEdit()
        browse = QPushButton("Browse...")
        browse.clicked.connect(self._browse_addon)
        row = QHBoxLayout()
        row.addWidget(self.fields["addon_export_path"])
        row.addWidget(browse)
        form.addRow("Data folder", self.fields["data_dir"])
        self.data_usage = label("", muted=True, wrap=True)
        form.addRow("", self.data_usage)
        self.move_button = QPushButton("Move data...")
        self.move_button.setToolTip("Copy all the data (database, raw downloads...) to another"
                                    " folder, check the copy and use it from then on")
        self.move_button.clicked.connect(self._move_data)
        self.old_data = label("", muted=True, wrap=True)
        self.delete_old_button = QPushButton("Delete old copy...")
        self.delete_old_button.clicked.connect(self._delete_old_data)
        moves = QHBoxLayout()
        moves.addWidget(self.move_button)
        moves.addWidget(self.delete_old_button)
        moves.addStretch(1)
        form.addRow("", moves)
        form.addRow("", self.old_data)
        self.fields["backup_dir"] = QLineEdit()
        self.fields["backup_dir"].setPlaceholderText("empty = the backups folder inside the"
                                                     " data folder")
        browse_backup = QPushButton("Browse...")
        browse_backup.clicked.connect(self._browse_backup)
        self.backup_button = QPushButton("Back up now")
        self.backup_button.setToolTip("A compact, checked copy of the database, made in the"
                                      " background (how often and how many: Background work"
                                      " tab)")
        self.backup_button.clicked.connect(lambda: self.shared.action("backup_now"))
        backup_row = QHBoxLayout()
        backup_row.addWidget(self.fields["backup_dir"])
        backup_row.addWidget(browse_backup)
        backup_row.addWidget(self.backup_button)
        form.addRow("Backup folder", backup_row)
        self.fields["archive_dir"] = QLineEdit()
        self.fields["archive_dir"].setPlaceholderText("empty = archive/market-data inside the"
                                                      " data folder")
        self.fields["archive_dir"].setToolTip(
            "Where Maintenance > Archive historical market data moves the raw downloads of"
            " the other auction houses, and where 'Archive raw downloads after' and Delete"
            " selected... (Database management) move old or deleted raw downloads (with a"
            " manifest and a README on how to put them back). Another drive is fine. The app"
            " never deletes archived files.")
        browse_archive = QPushButton("Browse...")
        browse_archive.clicked.connect(self._browse_archive)
        archive_row = QHBoxLayout()
        archive_row.addWidget(self.fields["archive_dir"])
        archive_row.addWidget(browse_archive)
        form.addRow("Archive folder", archive_row)
        self.backup_status = label("", muted=True, wrap=True)
        form.addRow("", self.backup_status)
        export_button = QPushButton("Export settings...")
        export_button.setToolTip("config.json and prefs.json in one file (without the API client"
                                 " secret), to keep or to use on another computer.")
        export_button.clicked.connect(self._export_settings)
        import_button = QPushButton("Import settings...")
        import_button.setToolTip("Puts back the settings of an exported file or of a backup"
                                 " (settings-<time>.json). The current files are kept as .bak;"
                                 " the API client secret is kept.")
        import_button.clicked.connect(self._import_settings)
        settings_row = QHBoxLayout()
        settings_row.addWidget(export_button)
        settings_row.addWidget(import_button)
        settings_row.addStretch(1)
        form.addRow("Settings", settings_row)
        form.addRow("Extra .lua file for the addon", row)
        files_tab.addWidget(files)
        shared.tasks_changed.connect(self._show_moving)
        files_tab.addWidget(self._addon_group())
        files_tab.addWidget(self._broker_group())
        files_tab.addStretch(1)

        what = QGroupBox("What to download")
        form = QFormLayout(what)
        self.checks: dict[tuple[str, str], QCheckBox] = {}
        for group, keys in (("rulesets", RULESET_TYPES), ("factions", FACTIONS)):
            for key in keys:
                box = QCheckBox(NESTED_HELP[group][key])
                self.checks[(group, key)] = box
                form.addRow(box)
        left.addWidget(what)

        mine = QGroupBox("Your auction houses")
        form = QFormLayout(mine)
        form.addRow(label("The API lists several auction houses per faction (other servers);"
                          " only one is the one you see in the game. Only that one is"
                          " analysed as your market (PvE Horde, ...); the others are shown"
                          " as Other. Automatic = the house your in-game scans match.",
                          wrap=True))
        self.fields["only_my_house"] = QCheckBox(
            "Download only my house (the others are no longer downloaded; their stored"
            " history is kept: deleting it is a separate action in Maintenance)")
        form.addRow(self.fields["only_my_house"])
        self.home_houses: dict[str, QComboBox] = {}
        for faction in FACTIONS:
            box = QComboBox()
            self.home_houses[faction] = box
            form.addRow(NESTED_HELP["factions"][faction].replace(" auction houses", ""), box)
        left.addWidget(mine)

        wh = QGroupBox("Wowhead")
        form = QFormLayout(wh)
        self.fields["wowhead_seconds"] = QDoubleSpinBox(minimum=WOWHEAD_MIN_SECONDS,
                                                        maximum=3600, decimals=1, suffix=" s")
        form.addRow("Seconds between requests", self.fields["wowhead_seconds"])
        left.addWidget(wh)
        left.addStretch(1)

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
        self.home_market = QComboBox()
        self.home_market.setToolTip("The auction house the app opens on (yours). Every auction"
                                    " house is analysed anyway; \"Auction house shown now\""
                                    " switches between them.")
        self.home_market.activated.connect(self._home_market_picked)
        form.addRow("My auction house", self.home_market)
        window = getattr(shared, "window", None)
        if window is not None and getattr(window, "market", None) is not None:
            # The switch that used to sit in the top bar (2.0: the top bar is
            # only the search, the house name shown as text).
            form.addRow("Auction house shown now", window.market)
        if window is not None and getattr(window, "SHELL", None) == "classic" \
                and hasattr(window, "_switch_button"):
            # UX N-10 (plan 25 §5): the way to the new layout, a restart. The
            # new window has its own (top bar, Settings › Preferences panel).
            form.addRow("Interface", window._switch_button("new"))
        form.addRow("Tables", pro_toggle(self.prefs))
        self.reset_order = QPushButton("Reset column order of every table")
        self.reset_order.setToolTip(
            "Drag a column header to move a column; the app remembers the new order of every"
            " table. This puts every table back to its default column order (widths and"
            " hidden columns stay as they are; right-click a header for those).")
        self.reset_order.clicked.connect(self._reset_column_orders)
        form.addRow("", self.reset_order)
        keys = label("<br>".join(f"<b>{k}</b>: {t}" for k, t in SHORTCUTS), wrap=True)
        self.shortcuts_label = keys    # the new window shows its own keys here (N-11)
        form.addRow("Shortcuts", keys)
        right.addWidget(look)
        right.addStretch(1)

        for key, widget in self.fields.items():
            if key in HELP:
                widget.setToolTip(HELP[key])

        # Advanced: a search over every setting, then the tabs.
        advanced = QWidget()
        lay = QVBoxLayout(advanced)
        lay.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        self.search = QLineEdit(placeholderText="Search the settings (name or description)")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.filter)
        self.search_result = label(muted=True)
        row.addWidget(self.search, 1)
        row.addWidget(self.search_result)
        lay.addLayout(row)
        lay.addWidget(self.tabs, 1)
        self.simple = SimpleView(self)
        self.views = QStackedWidget()
        self.views.addWidget(self.simple)
        self.views.addWidget(advanced)
        self.add(self.views, 1)
        self.set_view(1 if self.prefs["settings_view"] == "advanced" else 0)
        # UX-015: a refresh (new data, the backup timer, F5) keeps the values
        # changed and not saved yet. Theme, item names and my auction house are
        # saved at once: they are not part of it, and neither is the Simple
        # view, which shows the Advanced fields (filled again after a refresh).
        self.draft_guard = DraftGuard(self, fields=self._form_fields)

    # -- WoW: Forever addon ----------------------------------------------------
    def _reset_column_orders(self) -> None:
        reset_all_column_orders(self.prefs)
        self.reset_order.setText("Column order reset")
        QTimer.singleShot(2500, lambda: self.reset_order.setText(
            "Reset column order of every table"))

    def _addon_group(self) -> QGroupBox:
        box = QGroupBox("WoW: Forever addon (Auction Forever Scanner)")
        form = QFormLayout(box)
        path = QLineEdit(placeholderText=r"...\World of Warcraft\_forever_\Interface\AddOns")
        self.fields["wow_addons_path"] = path
        browse = QPushButton("Browse...")
        browse.clicked.connect(self._browse_addons_dir)
        find = QPushButton("Find")
        find.setToolTip("Look for WoW: Forever in the usual folders")
        find.clicked.connect(self._find_addons_dir)
        row = QHBoxLayout()
        row.addWidget(path)
        row.addWidget(browse)
        row.addWidget(find)
        form.addRow("AddOns folder", row)
        saved = QLineEdit(placeholderText=r"empty = ...\_forever_\WTF\Account\<ACCOUNT>"
                          r"\SavedVariables (found from the AddOns folder)")
        saved.setToolTip("Folder where WoW saves the addon's scans"
                         " (AuctionForeverScanner.lua). Leave it empty to look in every account"
                         " of the WoW: Forever installation of the AddOns folder.")
        self.fields["wow_savedvariables_path"] = saved
        browse = QPushButton("Browse...")
        browse.clicked.connect(self._browse_saved_dir)
        find = QPushButton("Find")
        find.setToolTip("Look for the addon's file in the accounts of the AddOns folder's"
                        " installation")
        find.clicked.connect(self._find_saved_dir)
        row = QHBoxLayout()
        row.addWidget(saved)
        row.addWidget(browse)
        row.addWidget(find)
        form.addRow("SavedVariables folder", row)
        self.saved_status = label(muted=True, wrap=True)
        form.addRow(self.saved_status)
        saved.editingFinished.connect(self._saved_dir_chosen)
        self.token = QLineEdit(echoMode=QLineEdit.Password)
        self.token.setPlaceholderText("stored (type a new one to change it)" if
                                      self._stored_token() else "github_pat_...")
        self.token.setToolTip("Fine-grained GitHub token for the auction-forever repository with"
                              " Actions: Read-only (the same one the exe updater uses). Kept"
                              " encrypted for your Windows user in updater-token.dat.")
        show = QCheckBox("show")
        show.toggled.connect(lambda on: self.token.setEchoMode(
            QLineEdit.Normal if on else QLineEdit.Password))
        row = QHBoxLayout()
        row.addWidget(self.token)
        row.addWidget(show)
        form.addRow("GitHub token", row)
        self.addon_status = label(muted=True, wrap=True)
        form.addRow(self.addon_status)
        check = QPushButton("Check for a new version")
        check.clicked.connect(self.check_addon)
        self.install_button = QPushButton("Install / update addon", objectName="Primary")
        self.install_button.setToolTip("Downloads the newest addon built on GitHub and copies it"
                                       " into the AddOns folder")
        self.install_button.clicked.connect(self.install_addon)
        row = QHBoxLayout()
        row.addWidget(check)
        row.addWidget(self.install_button)
        row.addStretch(1)
        form.addRow(row)
        free = QCheckBox("Let the addon free what the app already imported")
        free.setToolTip("After reading the addon's file, the app writes the small addon"
                        " AuctionForeverScanner_Imported listing the scans and mail results it"
                        " stored. At the next /reload or login the scanner drops their"
                        " auctions and details from its saved file, so the file stays small"
                        " and the import is faster. Nothing the app has not stored is freed.")
        self.fields["scanner_free_imported"] = free
        form.addRow("", free)
        ingame = label("The scans the addon saves in the game (when you log out or type"
                       " /reload) are read every 5 minutes from the SavedVariables folder"
                       " (or, when it is empty, from every account of this installation)."
                       " See them in <a href='#ingame'>In-game scans</a>.", muted=True,
                       wrap=True)
        ingame.setOpenExternalLinks(False)
        ingame.linkActivated.connect(lambda _l: self.shared.go("ingame"))
        form.addRow(ingame)
        path.editingFinished.connect(self._show_installed)
        path.editingFinished.connect(lambda: self._show_broker())
        return box

    # -- Price Broker Forever ---------------------------------------------------
    def _broker_group(self) -> QGroupBox:
        box = QGroupBox("Price Broker Forever addon (selling tab in the auction house)")
        form = QFormLayout(box)
        enabled = QCheckBox("Send the prices to the addon after every download")
        self.fields["broker_enabled"] = enabled
        form.addRow("", enabled)
        bridge = QCheckBox("Also install the TSM bridge (TradeSkillMaster posts at the app's"
                           " prices)")
        bridge.setToolTip("Installing Price Broker Forever also installs the small addon"
                          " OribosExchange. TradeSkillMaster then has two price sources:"
                          " OERealm = the app's recommended price, OERegion = the app's floor."
                          " Use them in a TSM Auctioning operation, for example Normal price"
                          " first(OERealm, DBMarket) and Minimum price OERegion. To remove the"
                          " bridge, untick this and delete the AddOns folder OribosExchange.")
        self.fields["broker_tsm_bridge"] = bridge
        form.addRow("", bridge)
        path = QLineEdit(placeholderText=r"empty = <AddOns folder>\PriceBrokerForever_Data")
        self.fields["broker_data_path"] = path
        browse = QPushButton("Browse...")
        browse.clicked.connect(self._browse_broker_dir)
        row = QHBoxLayout()
        row.addWidget(path)
        row.addWidget(browse)
        form.addRow("Price data folder", row)
        tsm = QLineEdit(placeholderText=r"empty = <AddOns folder>\TradeSkillMaster")
        tsm.setToolTip("TradeSkillMaster's addon folder. The Crafting page reads its"
                       " disenchanting and vendor tables from it (never changes it).")
        self.fields["tsm_path"] = tsm
        browse_tsm = QPushButton("Browse...")
        browse_tsm.clicked.connect(self._browse_tsm_dir)
        row = QHBoxLayout()
        row.addWidget(tsm)
        row.addWidget(browse_tsm)
        form.addRow("TradeSkillMaster folder", row)
        self.broker_status = label(muted=True, wrap=True)
        form.addRow(self.broker_status)
        send = QPushButton("Send prices now")
        send.setToolTip("Writes the latest recommended prices for the addon now")
        send.clicked.connect(self.send_broker_prices)
        self.broker_install = QPushButton("Install / update Price Broker Forever")
        self.broker_install.setToolTip("Downloads the newest Price Broker Forever built on GitHub"
                                       " and copies it into the AddOns folder (uses the GitHub"
                                       " token above)")
        self.broker_install.clicked.connect(self.install_broker)
        self.broker_check = QPushButton("Check for a new version")
        self.broker_check.setToolTip("Shows the installed version of Price Broker Forever and"
                                     " the newest version on GitHub and whether to update,"
                                     " without installing")
        self.broker_check.clicked.connect(self.check_broker)
        row = QHBoxLayout()
        row.addWidget(send)
        row.addWidget(self.broker_check)
        row.addWidget(self.broker_install)
        row.addStretch(1)
        form.addRow(row)
        form.addRow(label(
            "The addon adds a <b>Price Broker</b> tab to the auction house: your bags, the"
            " current auctions and these prices, filled in for you. WoW reads the prices only"
            " when you log in or type /reload. They are written as a small separate addon,"
            " PriceBrokerForever_Data, so the addon's own settings and post log (kept by WoW)"
            " are never touched.", muted=True, wrap=True))
        path.editingFinished.connect(self._show_broker)
        return box

    def _broker_folder(self) -> Path | None:
        return broker_export.data_folder(self.fields["broker_data_path"].text().strip(),
                                          self.fields["wow_addons_path"].text().strip())

    def _browse_broker_dir(self) -> None:
        start = self.fields["broker_data_path"].text() or self.fields["wow_addons_path"].text()
        path = QFileDialog.getExistingDirectory(
            self, "Folder for the prices (PriceBrokerForever_Data)", start)
        if path:
            if Path(path).name.lower() != broker_export.DATA_ADDON.lower():
                path = str(Path(path) / broker_export.DATA_ADDON)
            self.fields["broker_data_path"].setText(path)
            self._show_broker()

    def _browse_tsm_dir(self) -> None:
        start = self.fields["tsm_path"].text() or self.fields["wow_addons_path"].text()
        path = QFileDialog.getExistingDirectory(self, "TradeSkillMaster's addon folder", start)
        if path:
            self.fields["tsm_path"].setText(path)

    def _show_broker(self) -> None:
        folder = self._broker_folder()
        problem = broker_export.check_folder(folder)
        addons = self.fields["wow_addons_path"].text().strip()
        version = (addon_install.toc_version(Path(addons) / broker_export.ADDON,
                                             broker_export.ADDON) if addons else None)
        installed = ("Price Broker Forever is not installed yet." if version is None else
                     f"Price Broker Forever installed: version {version or '(no number)'}.")
        last = broker_export.status_text(broker_export.load_status(self.data.db_path.parent))
        self.broker_status.setText(" ".join(t for t in (problem, installed, last) if t))
        if hasattr(self, "simple"):
            self.simple.show_addons()

    def _download_recipes(self) -> None:
        get = self.shared.actions.get("config")
        cfg = get() if get else None
        if cfg is None or not cfg.client_id or not cfg.client_secret:
            self.recipes_status.setText("Save the Battle.net API client ID and secret first.")
            return
        self.recipes_button.setEnabled(False)
        self.recipes_status.setText("Downloading the recipes from Battle.net (see the status bar)...")
        report = self.shared.thread_task("Recipes from Battle.net", "starting")
        db_path = self.data.db_path

        def work():
            from .. import crafting_api
            from ..api import BattleNetClient
            from ..history import HistoryDB

            client = BattleNetClient(cfg.client_id, cfg.client_secret, cfg.region, cfg.locale)
            db = HistoryDB(db_path)
            try:
                return crafting_api.fetch(client, db.conn, cfg.region,
                                          progress=lambda text, done=None, total=None:
                                          report(text, done, total))
            finally:
                db.close()
                report.end()

        def done(result) -> None:
            self.recipes_button.setEnabled(True)
            self.shared.add_log(result.text())
            self.recipes_status.setText(result.text())
            self.shared.mark_dirty("crafting")
            self.shared.mark_dirty("shuffle")

        def failed(message) -> None:
            self.recipes_button.setEnabled(True)
            self.recipes_status.setText(f"Recipes from Battle.net failed: {message}")

        self.shared.background(work, done, "Recipes from Battle.net", failed)

    def send_broker_prices(self, on_done=None) -> None:
        """Write the prices and the buy and craft lists for Price Broker Forever;
        on_done(ok, text, kind) when it ends (or cannot start). The one export
        of the window: the Send buttons and every change of a list or setting
        (listsync.py) come here, always with the budget of the budget picker.
        kind (listsync): written, stale (a newer Data.lua is there), stale_settings,
        busy (try again later), setup (folder) or failed."""
        tell = on_done or (lambda *_a: None)
        job = self._export_job()
        if isinstance(job, tuple):
            tell(*job)
            return
        self.broker_status.setText("Writing the prices...")

        def done(result):
            self._show_broker()
            ok, text, _kind = result
            if not ok:
                self.broker_status.setText("Not sent: " + text)
            tell(*result)

        def broke(message):
            self.broker_status.setText(message)
            tell(False, message, listsync.FAILED)

        self.shared.run_task("Sending prices to Price Broker Forever", job, done, broke,
                             text="writing the prices")

    def export_now(self) -> tuple:
        """send_broker_prices on this thread, for the last export before the
        app quits: (ok, text, kind). It runs on the window's thread, so the
        recommendation journal waits at most JOURNAL_WAIT_AT_QUIT_SECONDS for a
        busy database; a journal not recorded is logged and left for the next
        export of the same data time."""
        job = self._export_job(broker_export.JOURNAL_WAIT_AT_QUIT_SECONDS)
        if isinstance(job, tuple):
            return job
        result = job(None)
        self._show_broker()
        return result

    def _export_job(self, journal_wait: float = broker_export.JOURNAL_WAIT_SECONDS):
        """work(report) -> (ok, text, kind) for the current settings, or
        (False, problem, kind) when it cannot start (listexport.export_job,
        UX N-06: the export itself lives outside the GUI). journal_wait: the
        recommendation journal's longest wait on a busy database (shorter for
        the export at quit, export_now)."""
        job = listexport.export_job(self._broker_folder(), self.data.db_path, self.prefs,
                                    busy=self.shared.busy,
                                    config=self.shared.actions.get("config"),
                                    sync=getattr(self.shared, "sync", None),
                                    journal_wait=journal_wait)
        if isinstance(job, listexport.Refusal):
            self.broker_status.setText(job.shown)
            return job.result
        return job

    def check_broker(self) -> None:
        """Like the scanner's button: installed version, newest version, update?"""
        self._check_version(broker_export.ADDON, self.broker_status)

    def install_broker(self) -> None:
        path = self.fields["wow_addons_path"].text().strip()
        problem = addon_install.check_addons_dir(path)
        if problem:
            self.broker_status.setText(problem)
            return
        self._addons_dir_chosen()
        token = self._token()
        backup = self.data.db_path.parent / "addon-backup"
        addon = broker_export.ADDON
        with_bridge = self.fields["broker_tsm_bridge"].isChecked()
        self.broker_install.setEnabled(False)
        self.broker_status.setText("Downloading the newest Price Broker Forever from GitHub...")

        def work(report):
            report("asking GitHub for the newest build", 0, 3)
            build = addon_install.latest_build(token, addon_install.BRANCH, artifact=addon)
            if build is None:
                raise addon_install.InstallError("GitHub has no build of Price Broker Forever"
                                                 " yet.")
            report("downloading it", 1, 3)
            data = addon_install.download(build, token)
            report("copying it into the AddOns folder", 2, 3)
            version = addon_install.install(data, Path(path), backup, addon)
            bridge = ""
            if with_bridge and addon_install.has_addon(data, addon_install.TSM_BRIDGE):
                bridge = addon_install.install(data, Path(path), backup,
                                               addon_install.TSM_BRIDGE)
            return build, version, bridge

        def done(result):
            self.broker_install.setEnabled(True)
            ok, value = result
            if not ok:
                self.broker_status.setText(value)
                return
            build, version, bridge = value
            self._show_broker()
            self.shared.action("addon_versions")  # the sidebar button
            extra = (f" and its TSM bridge {bridge} (TSM price sources OERealm and OERegion)"
                     if bridge else "")
            self.broker_status.setText(
                f"Installed Price Broker Forever {version}{extra}, built"
                f" {build.created_at[:10]} ({build.branch}, {build.commit}). In the game type"
                " /reload, or restart WoW. " + self.broker_status.text())

        def failed(message):
            self.broker_install.setEnabled(True)
            self.broker_status.setText(message)

        self.shared.run_task("Installing Price Broker Forever",
                             lambda report: self._call(work, report), done, failed)

    def _base(self):
        get = self.shared.actions.get("base")
        return get() if get else None

    def _stored_token(self) -> str:
        base = self._base()
        return addon_install.load_token(base) if base else ""

    def _token(self) -> str:
        """The token typed (saved for next time) or the stored one."""
        typed = self.token.text().strip()
        base = self._base()
        if typed and base:
            try:
                addon_install.save_token(base, typed)
                self.shared.action("addon_check")  # the sidebar addon buttons, with it
                self.token.clear()
                self.token.setPlaceholderText("stored (type a new one to change it)")
            except OSError as exc:
                self._show_message(f"The token could not be stored: {exc}", "Bad")
        return typed or self._stored_token()

    def _browse_addons_dir(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "AddOns folder of WoW: Forever",
                                                self.fields["wow_addons_path"].text())
        if path:
            self.fields["wow_addons_path"].setText(path)
            self._addons_dir_chosen()

    def _find_addons_dir(self) -> None:
        found = addon_install.find_addons_dirs()
        if found:
            self.fields["wow_addons_path"].setText(found[0])
            self._addons_dir_chosen()
        else:
            self.addon_status.setText("WoW: Forever was not found in the usual folders: use"
                                      " Browse... and pick _forever_\\Interface\\AddOns.")

    def _browse_saved_dir(self) -> None:
        start = self.fields["wow_savedvariables_path"].text() or self._derived_wtf()
        path = QFileDialog.getExistingDirectory(self, "SavedVariables folder of WoW: Forever",
                                                start)
        if path:
            self.fields["wow_savedvariables_path"].setText(path)
            self._saved_dir_chosen()

    def _derived_wtf(self) -> str:
        addons = self.fields["wow_addons_path"].text().strip()
        if not addons:
            return ""
        wtf = Path(addons).parent.parent / "WTF" / "Account"
        return str(wtf) if wtf.is_dir() else ""

    def _find_saved_dir(self) -> None:
        found = ingame.saved_variables_files(self.fields["wow_addons_path"].text().strip())
        if found:
            self.fields["wow_savedvariables_path"].setText(str(found[0].parent))
            self._saved_dir_chosen()
        else:
            self.saved_status.setText("No AuctionForeverScanner.lua found under the AddOns"
                                      " folder's WTF\\Account: scan in the game and log out or"
                                      " type /reload first, or use Browse...")

    def _saved_dir_chosen(self) -> None:
        """Keep the folder in config.json at once when the other settings allow it."""
        self._show_saved()
        get = self.shared.actions.get("config")
        save = self.shared.actions.get("save_config")
        if get is None or save is None:
            return
        cfg = get()
        path = self.fields["wow_savedvariables_path"].text().strip()
        if cfg.wow_savedvariables_path != path and not cfg.validate():
            save(dataclasses.replace(cfg, wow_savedvariables_path=path))

    def _show_saved(self) -> None:
        saved = self.fields["wow_savedvariables_path"].text().strip()
        addons = self.fields["wow_addons_path"].text().strip()
        if saved and not Path(saved).exists():
            self.saved_status.setText(f"The folder {saved} does not exist.")
            return
        files = ingame.saved_variables_files(addons, saved)
        if files:
            names = ", ".join(str(f) for f in files[:3])
            self.saved_status.setText(f"Addon file found: {names}" +
                                      (f" (+{len(files) - 3} more)" if len(files) > 3 else ""))
        elif saved or addons:
            self.saved_status.setText("No AuctionForeverScanner.lua there yet. WoW writes it"
                                      " when you log out or type /reload after a scan.")
        else:
            self.saved_status.setText("")

    def _addons_dir_chosen(self) -> None:
        """Keep the folder in config.json at once when the other settings allow it."""
        get = self.shared.actions.get("config")
        save = self.shared.actions.get("save_config")
        self._show_installed()
        self._show_saved()
        self._show_broker()
        if get is None or save is None:
            return
        cfg = get()
        path = self.fields["wow_addons_path"].text().strip()
        if cfg.wow_addons_path != path and not cfg.validate():
            save(dataclasses.replace(cfg, wow_addons_path=path))

    def _show_installed(self) -> None:
        path = self.fields["wow_addons_path"].text().strip()
        problem = addon_install.check_addons_dir(path)
        if problem:
            self.addon_status.setText(problem)
            return
        version = addon_install.toc_version(Path(path) / addon_install.ADDON)
        self.addon_status.setText(
            "The addon is not installed in this folder yet." if version is None else
            f"Installed: version {version or '(no number)'}.")

    def check_addon(self) -> None:
        self._check_version(addon_install.ADDON, self.addon_status)

    def _check_version(self, addon: str, status) -> None:
        """Shows only: version in the game, newest version on GitHub, update or
        not; and the same for the app itself."""
        from .. import __version__
        token = self._token()
        path = self.fields["wow_addons_path"].text().strip()
        installed = (addon_install.toc_version(Path(path) / addon, addon)
                     if path and not addon_install.check_addons_dir(path) else None)
        status.setText("Asking GitHub...")

        def work(_report):
            ok, value = self._call(addon_install.latest_version, token, addon)
            if not ok:
                return value
            lines = [addon_install.version_check_text(addon, installed, value)]
            ok, app = self._call(addon_install.latest_app_version, token)
            if ok:
                lines.append(addon_install.version_check_text(
                    addon_install.APP_ARTIFACT, __version__, app))
            return "\n".join(lines)

        self.shared.run_task(
            f"Checking {addon_install.ADDONS.get(addon, addon)}", work,
            lambda text: status.setText(text), text="asking GitHub")

    @staticmethod
    def _call(fn, *args):
        try:
            return True, fn(*args)
        except addon_install.InstallError as exc:
            return False, str(exc)

    def install_addon(self) -> None:
        path = self.fields["wow_addons_path"].text().strip()
        problem = addon_install.check_addons_dir(path)
        if problem:
            self.addon_status.setText(problem)
            return
        self._addons_dir_chosen()
        token = self._token()
        backup = self.data.db_path.parent / "addon-backup"
        self.install_button.setEnabled(False)
        self.addon_status.setText("Downloading the newest addon from GitHub...")

        def work(report):
            report("asking GitHub for the newest build", 0, 3)
            build = addon_install.latest_build(token, addon_install.BRANCH)
            if build is None:
                raise addon_install.InstallError("GitHub has no build of the addon yet.")
            report("downloading it", 1, 3)
            data = addon_install.download(build, token)
            report("copying it into the AddOns folder", 2, 3)
            return build, addon_install.install(data, Path(path), backup)

        def done(result):
            self.install_button.setEnabled(True)
            ok, value = result
            if not ok:
                self.addon_status.setText(value)
                return
            build, version = value
            self.shared.action("addon_versions")  # the sidebar button
            self.addon_status.setText(
                f"Installed version {version}, built {build.created_at[:10]} ({build.branch},"
                f" {build.commit}). In the game type"
                " /reload, or restart WoW. The previous version is in data\\addon-backup.")

        def failed(message):
            self.install_button.setEnabled(True)
            self.addon_status.setText(message)

        self.shared.run_task("Installing the addon", lambda report: self._call(work, report),
                             done, failed)

    # -- data folder -----------------------------------------------------------
    def _show_usage(self) -> None:
        get = self.shared.actions.get("data_usage")
        if get is None:
            return

        def show(info) -> None:
            folder, usage, old, old_size = info
            self.fields["data_dir"].setText(str(folder))
            self.data_usage.setText(
                f"Used now: <b>{datamove.size_text(usage['total'])}</b> (database"
                f" {datamove.size_text(usage['database'])}, raw downloads"
                f" {datamove.size_text(usage['raw'])}, other"
                f" {datamove.size_text(usage['other'])}). Free on that drive:"
                f" {datamove.size_text(usage['free'])}.")
            self.old_data.setVisible(old is not None)
            self.delete_old_button.setVisible(old is not None)
            if old is not None:
                self.old_data.setText(f"The old copy is still in {old} ({datamove.size_text(old_size)}),"
                                      " not used any more. Delete it once you have checked that"
                                      " everything is in the new folder.")
            self._show_moving()

        self.data_usage.setText("Measuring the data folder...")
        self.shared.background(get, show, "Measuring the data folder")

    def _show_moving(self) -> None:
        busy = any(t.title.startswith(("Moving the data", "Deleting the old data"))
                   for t in self.shared.tasks.values())
        self.move_button.setEnabled(not busy)
        self.delete_old_button.setEnabled(not busy)

    def _move_data(self) -> None:
        current = Path(self.fields["data_dir"].text() or ".")
        start = str(current.parent) if current.parent != current else ""
        target = QFileDialog.getExistingDirectory(
            self, "Move the data to (choose or create an empty folder)", start)
        if target:
            self.shared.action("move_data", Path(target))

    def _delete_old_data(self) -> None:
        self.shared.action("delete_old_data")

    def _browse_backup(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Backup folder",
                                                self.fields["backup_dir"].text())
        if path:
            self.fields["backup_dir"].setText(path)

    def _browse_archive(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Archive folder",
                                                self.fields["archive_dir"].text())
        if path:
            self.fields["archive_dir"].setText(path)

    def _export_settings(self) -> None:
        path, _f = QFileDialog.getSaveFileName(self, "Export settings",
                                               "auction-forever-settings.json",
                                               "Settings (*.json)")
        if path:
            act = self.shared.actions.get("export_settings")
            problem = act(path) if act else "not available"
            if problem:
                QMessageBox.warning(self, "Export settings", problem)

    def _import_settings(self) -> None:
        path, _f = QFileDialog.getOpenFileName(self, "Import settings", "", "Settings (*.json)")
        if not path:
            return
        if QMessageBox.question(self, "Import settings",
                                "Replace the current settings with the ones in this file?"
                                " The current ones are kept as config.json.bak and"
                                " prefs.json.bak.") != QMessageBox.Yes:
            return
        act = self.shared.actions.get("import_settings")
        problem = act(path) if act else "not available"
        if problem:
            QMessageBox.warning(self, "Import settings", problem)
        else:
            self.reload_form()

    def _show_backup(self) -> None:
        get = self.shared.actions.get("backup_status")
        if get is not None:
            self.backup_status.setText(get())

    def _browse_addon(self) -> None:
        path, _f = QFileDialog.getSaveFileName(self, "Extra .lua file for the addon",
                                               self.fields["addon_export_path"].text(),
                                               "Lua file (*.lua)")
        if path:
            self.fields["addon_export_path"].setText(path)

    # -- unsaved changes over a refresh (UX-015) -----------------------------
    # Not kept over a refresh (as before N-04): the exports (Data.lua, the
    # lists) read the folders from these fields (_broker_folder), so an unsaved
    # folder kept for longer could receive a file. A refresh shows the saved one.
    UNGUARDED = ("data_dir", "broker_data_path", "wow_addons_path")

    def _form_fields(self) -> list[QWidget]:
        """The fields saved by Save settings that a refresh keeps when changed
        and not saved (UX-015)."""
        out: list[QWidget] = [w for k, w in self.fields.items() if k not in self.UNGUARDED]
        out += list(self.checks.values()) + list(self.home_houses.values())
        for tab in self.analysis_tabs:
            editors = ([row.editor for row in tab.rows.values()] if hasattr(tab, "rows")
                       else list(tab.editors.values()))
            for w in editors:
                out += [w] if isinstance(w, FIELD_TYPES) else w.findChildren(QSpinBox)
        return out

    def draft_keys(self, key: str) -> set[str]:
        """The draft_guard keys of the fields that edit the analysis setting `key`."""
        editor = self._analysis_tab(key).editors[key]
        return {DraftGuard.key_of(w) for w in self._form_fields()
                if w is editor or editor.isAncestorOf(w)}

    def reload_form(self) -> None:
        """The form from config.json, dropping the values not saved (Undo
        changes, Reload config.json, Import settings, First-time setup)."""
        self.draft_guard.clean()
        self.refresh()

    def _field_name(self, w: QWidget) -> str:
        for tab in self.analysis_tabs:
            editors = ({k: r.editor for k, r in tab.rows.items()} if hasattr(tab, "rows")
                       else tab.editors)
            for key, editor in editors.items():
                if editor is w or editor.isAncestorOf(w):
                    return tuning.BY_KEY[key].label
        for form in self.findChildren(QFormLayout):
            for i in range(form.rowCount()):
                field = form.itemAt(i, QFormLayout.FieldRole)
                name = form.itemAt(i, QFormLayout.LabelRole)
                if field is None or name is None or not isinstance(name.widget(), QLabel):
                    continue
                inner = field.widget() or field.layout()
                if inner is w or (isinstance(inner, QWidget) and inner.isAncestorOf(w)) or \
                        (isinstance(inner, QLayout) and _in_layout(inner, w)):
                    return name.widget().text()
        if isinstance(w, QAbstractButton) and w.text():
            return w.text()
        return "a setting"

    def _show_outside(self) -> None:
        keys = list(self.draft_guard.conflicts)
        if not keys:
            self.outside.hide()
            return
        names = []
        for key in keys:
            w = self.draft_guard.field(key)
            name = self._field_name(w) if w is not None else "a setting"
            if name not in names:
                names.append(name)
        self.outside.text.setText(
            "Changed outside while you were editing: " + ", ".join(names) + ". The values you"
            " typed are kept (not saved yet).")
        self.outside.show()

    def _outside_reload(self) -> None:
        self.draft_guard.take_theirs()
        self._after_fill()
        self._show_outside()

    def _outside_keep(self) -> None:
        self.draft_guard.keep_mine()
        self._show_outside()

    def show_form_views(self) -> None:
        """Show again what derives from the fields (after values were put back)."""
        self._after_fill()
        self._show_outside()

    def _after_fill(self) -> None:
        """What shows the values of the fields (after the unsaved ones are back)."""
        self._show_installed()
        self._show_broker()
        self._show_saved()
        self.simple.fill()

    def refresh(self) -> None:
        get = self.shared.actions.get("config")
        cfg = get() if get else None
        if cfg is None:
            return
        with self.draft_guard.refreshing(after=self._after_fill):
            self._fill(cfg)
        self._show_outside()
        self.simple.show_characters()
        problems = self.shared.actions.get("problems", lambda: [])()
        self._show_message(" ".join(problems), "Bad" if problems else None)

    def _fill(self, cfg) -> None:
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
        f["keep_ingame_days"].setValue(int(cfg.keep_ingame_days))
        f["keep_scan_days"].setValue(int(cfg.keep_scan_days))
        f["keep_hourly_days"].setValue(int(cfg.keep_hourly_days))
        f["data_dir"].setText(cfg.data_dir)
        f["backup_dir"].setText(cfg.backup_dir)
        f["archive_dir"].setText(cfg.archive_dir)
        self._show_backup()
        self._show_usage()
        f["addon_export_path"].setText(cfg.addon_export_path)
        f["wowhead_seconds"].setValue(float(cfg.wowhead_seconds))
        f["wow_addons_path"].setText(cfg.wow_addons_path)
        f["wow_savedvariables_path"].setText(cfg.wow_savedvariables_path)
        f["broker_enabled"].setChecked(bool(cfg.broker_enabled))
        f["broker_tsm_bridge"].setChecked(bool(getattr(cfg, "broker_tsm_bridge", True)))
        f["scanner_free_imported"].setChecked(bool(getattr(cfg, "scanner_free_imported", True)))
        f["only_my_house"].setChecked(bool(getattr(cfg, "only_my_house", True)))
        f["broker_data_path"].setText(cfg.broker_data_path)
        for (group, key), box in self.checks.items():
            box.setChecked(bool(getattr(cfg, group).get(key)))
        self.theme.setCurrentIndex(max(0, self.theme.findData(self.prefs["theme"])))
        self.names.setCurrentIndex(max(0, self.names.findData(self.prefs["names"])))
        self._fill_home_market()
        self._fill_home_houses(cfg)
        for tab in self.analysis_tabs:
            tab.set_values(cfg.analysis)
        for key, value in self.pending.items():
            self._analysis_tab(key).set_value(key, value)

    def _fill_home_market(self) -> None:
        self.home_market.clear()
        self.home_market.addItem("Automatic (that of your latest in-game scan)", "")
        for m in self.data.markets():
            self.home_market.addItem(f"{m['name']} auction house", m["market"])
        self.home_market.setCurrentIndex(max(0, self.home_market.findData(
            self.prefs["home_market"])))

    def _fill_home_houses(self, cfg) -> None:
        """Automatic (with the house found) or one house of the faction."""
        houses = self.data.houses()
        found = self.data.home_houses()
        chosen = getattr(cfg, "home_houses", None) or {}
        for faction, box in self.home_houses.items():
            box.clear()
            auto = found.get(faction)
            box.addItem(f"Automatic (house {auto}, from your in-game scans)" if auto
                        else "Automatic (no in-game scan yet: every house)", 0)
            for h in houses:
                if h["faction"] == faction:
                    box.addItem(f"House {h['house_id']}", int(h["house_id"]))
            try:
                wanted = int(chosen.get(faction) or 0)
            except (TypeError, ValueError):
                wanted = 0
            index = box.findData(wanted)
            if index < 0 and wanted:
                box.addItem(f"House {wanted} (not downloaded)", wanted)
                index = box.count() - 1
            box.setCurrentIndex(max(0, index))
        if hasattr(self, "simple"):
            self.simple.show_houses(found, chosen)

    def _home_market_picked(self, _index=None) -> None:
        market = self.home_market.currentData() or ""
        changed = market != (self.prefs["home_market"] or "")
        self.prefs["home_market"] = market
        self.shared.set_context(market or self.data.home_market())
        if changed and hasattr(self.shared, "settings_changed"):
            self.shared.settings_changed()   # Data.lua's homeMarket (report 45 C1)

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
            keep_ingame_days=f["keep_ingame_days"].value(),
            keep_scan_days=f["keep_scan_days"].value(),
            keep_hourly_days=f["keep_hourly_days"].value(),
            data_dir=cfg.data_dir,  # changed only by Move data...
            backup_dir=f["backup_dir"].text().strip(),
            archive_dir=f["archive_dir"].text().strip(),
            addon_export_path=f["addon_export_path"].text().strip(),
            wow_addons_path=f["wow_addons_path"].text().strip(),
            wow_savedvariables_path=f["wow_savedvariables_path"].text().strip(),
            broker_enabled=f["broker_enabled"].isChecked(),
            broker_tsm_bridge=f["broker_tsm_bridge"].isChecked(),
            scanner_free_imported=f["scanner_free_imported"].isChecked(),
            broker_data_path=f["broker_data_path"].text().strip(),
            wowhead_seconds=int(wowhead_seconds) if wowhead_seconds.is_integer()
            else wowhead_seconds,
            rulesets={k: self.checks[("rulesets", k)].isChecked() for k in RULESET_TYPES},
            factions={k: self.checks[("factions", k)].isChecked() for k in FACTIONS},
            only_my_house=f["only_my_house"].isChecked(),
            home_houses={k: int(self.home_houses[k].currentData() or 0) for k in FACTIONS},
            analysis=self.analysis_values())

    def analysis_values(self) -> dict:
        """The analysis settings of the form, only those that differ from
        the default (config.json stays short)."""
        out = {}
        defaults = tuning.defaults()
        for tab in self.analysis_tabs:
            for key, value in tab.values().items():
                if value != defaults[key]:
                    out[key] = value
        return out

    def save(self) -> bool:
        """Save the form; True when it was saved."""
        get = self.shared.actions.get("config")
        save = self.shared.actions.get("save_config")
        if get is None or save is None:
            return False
        old_cfg = get()
        cfg = self.values(old_cfg)
        problems = cfg.validate()
        if problems:
            self._show_message("Not saved: " + " ".join(problems), "Bad")
            return False
        # report 45 B2a (Q7): more automatic buying needs a before / after confirmation
        from .. import autospend
        raised = autospend.capacity_raised(old_cfg.analysis, cfg.analysis)
        if raised and QMessageBox.question(
                self, "Automatic spending limit",
                f"Before: {raised[0]}\nAfter: {raised[1]}\n\nAutomatic flips will be able to"
                " spend more (they stay locked until the product owner lifts the lock). The"
                " change is written to the audit log. Save?") != QMessageBox.Yes:
            self._show_message("Not saved: the higher automatic spending limit was not"
                               " confirmed.", "Bad")
            return False
        error = save(cfg)
        if error:
            self._show_message(f"Not saved: {error}", "Bad")
            return False
        else:
            self.pending.clear()
            self.draft_guard.clean()
            self._show_outside()
            self._show_message("Saved. Downloads use the new settings from now on; the analysis"
                               " settings apply from the next statistics computation.", "Good")
            self.shared.mark_dirty(*[k for k in ("home", "opportunities", "myauctions",
                                                 "portfolio", "methodology", "item", "checks")])
            return True

    # -- Simple / Advanced ------------------------------------------------------
    def set_view(self, index: int) -> None:
        """0 = Simple, 1 = Advanced (remembered in prefs.json)."""
        self.views.setCurrentIndex(index)
        (self.simple_button if index == 0 else self.advanced_button).setChecked(True)
        view = "advanced" if index else "simple"
        if self.prefs["settings_view"] != view:
            self.prefs["settings_view"] = view
        if index == 0:
            self.simple.fill()

    def show_advanced(self, query: str = "") -> None:
        """Open the Advanced view, searching for query."""
        self.set_view(1)
        self.search.setText(query)
        self.search.setFocus()

    # -- one analysis setting (the Reconfigure window of Checks) ----------------
    def _analysis_tab(self, key: str):
        group = tuning.BY_KEY[key].group
        return next(t for t in self.analysis_tabs if t.group == group)

    def form_value(self, key: str):
        """The value of an analysis setting in the form (saved or not)."""
        return self._analysis_tab(key).values()[key]

    def put_values(self, values: dict) -> None:
        """Write analysis settings into the form (not saved yet)."""
        for key, value in values.items():
            self._analysis_tab(key).set_value(key, value)
            self.pending[key] = value

    def undo(self) -> None:
        """Undo changes: the form back to config.json."""
        self.pending.clear()
        self.reload_form()

    def show_setting(self, key: str) -> None:
        """Advanced view on the tab of one analysis setting, searched by its
        name so it stands out, with its editor focused."""
        p = tuning.BY_KEY[key]
        self.show_advanced(p.label)
        tab = self._analysis_tab(key)
        self.tabs.setCurrentWidget(tab)
        editor = tab.editors[key]
        scroll = editor.parentWidget()
        while scroll is not None and not isinstance(scroll, QScrollArea):
            scroll = scroll.parentWidget()
        if scroll is not None:
            scroll.ensureWidgetVisible(editor, 0, 60)
        editor.setFocus()

    def _tab_changed(self) -> None:
        """A dot on the title of every tab with a changed setting; the Simple
        view follows the Advanced editors."""
        if not hasattr(self, "tab_titles"):
            return
        first = len(self.tab_titles) - len(self.analysis_tabs)
        for n, tab in enumerate(self.analysis_tabs):
            title = self.tab_titles[first + n]
            self.tabs.setTabText(first + n, f"{title} {DOT}" if tab.changed_keys() else title)
        if hasattr(self, "simple"):
            self.simple.fill()

    def filter(self, query: str) -> int:
        """Show only the settings that have every word of the search in their
        name or description (the tabs without one are hidden). Returns how many
        settings are shown."""
        query = query.strip()
        first = len(self.tab_titles) - len(self.analysis_tabs)
        total = 0
        for i in range(self.tabs.count()):
            if i < first:
                n = _filter_form_tab(self.tabs.widget(i), query)
            else:
                n = self.analysis_tabs[i - first].filter(query)
            self.tabs.setTabVisible(i, n > 0 or not query)
            total += n
        if query and not self.tabs.isTabVisible(self.tabs.currentIndex()):
            for i in range(self.tabs.count()):
                if self.tabs.isTabVisible(i):
                    self.tabs.setCurrentIndex(i)
                    break
        self.search_result.setText("" if not query else
                                   "Nothing matches" if not total else
                                   f"{total} setting{'s' if total != 1 else ''} match")
        return total

    # -- first-time setup --------------------------------------------------------
    def needs_setup(self) -> bool:
        get = self.shared.actions.get("config")
        cfg = get() if get else None
        return (cfg is not None and not self.prefs["setup_done"]
                and not (cfg.client_id and cfg.client_secret))

    def first_run_check(self) -> None:
        """Open First-time setup by itself on the first start (no API keys yet)."""
        from .. import preview
        if preview.active():   # N-05: the wizard finds and changes the game folders
            return
        if self.needs_setup():
            self.open_setup()

    def open_setup(self):
        from .. import preview
        if preview.active():
            self._show_message(preview.disabled_text("First-time setup"), "Notice")
            return None
        from .setup_wizard import SetupWizard
        wizard = SetupWizard(self, self.window())
        wizard.open()
        return wizard

    def _show_message(self, text: str, kind: str | None) -> None:
        self.message.setObjectName(kind or "")
        self.message.setStyleSheet("")  # re-read the style of the new name
        self.message.style().unpolish(self.message)
        self.message.style().polish(self.message)
        self.message.setText(text)
        self.message.setVisible(bool(text))


def _texts(item) -> list[str]:
    """The texts and tooltips of a form row's widgets (for the search)."""
    if isinstance(item, QLayout):
        out: list[str] = []
        for i in range(item.count()):
            sub = item.itemAt(i)
            target = sub.widget() or sub.layout()
            if target is not None:
                out.extend(_texts(target))
        return out
    out = []
    for w in (item, *item.findChildren(QWidget)):
        if isinstance(w, (QLabel, QAbstractButton)):
            out.append(w.text())
        if isinstance(w, QLineEdit):
            out.append(w.placeholderText())
        out.append(w.toolTip())
    return out


def _filter_form_tab(tab: QWidget, query: str) -> int:
    """Filter the rows of every group box of a General / Files / Window tab;
    a match on the box title shows the whole box. Returns the rows shown."""
    shown = 0
    for box in tab.findChildren(QGroupBox):
        form = box.layout()
        if not isinstance(form, QFormLayout):
            continue
        whole = not query or matches(query, box.title())
        here = 0
        for r in range(form.rowCount()):
            texts = []
            for role in (QFormLayout.LabelRole, QFormLayout.FieldRole, QFormLayout.SpanningRole):
                item = form.itemAt(r, role)
                if item is None:
                    continue
                target = item.widget() or item.layout()
                if target is not None:
                    texts.extend(_texts(target))
            ok = whole or matches(query, *texts)
            form.setRowVisible(r, ok)
            here += ok
        box.setVisible(here > 0)
        shown += here
    return shown


def _in_layout(layout: QLayout, w: QWidget) -> bool:
    """w is in layout or in one of its widgets."""
    for i in range(layout.count()):
        item = layout.itemAt(i)
        inner = item.widget()
        if inner is not None and (inner is w or inner.isAncestorOf(w)):
            return True
        if item.layout() is not None and _in_layout(item.layout(), w):
            return True
    return False
