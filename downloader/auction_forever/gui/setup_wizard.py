"""First-time setup: four steps to a working app.

1. WoW folder: the AddOns folder of WoW: Forever.
2. Install the addons: Auction Forever Scanner and Price Broker Forever.
3. Battle.net API keys: client ID and secret (the downloads need them).
4. Scan once: one auction house scan in the game finds your auction house.

The wizard fills the fields of the Settings page and uses its own buttons and
checks (page_settings.py), so every value set here is the same setting as in
Settings and is saved the same way. It opens by itself while the API keys are
missing (SettingsPage.first_run_check) and from Settings > First-time setup.
"""

from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFormLayout, QHBoxLayout, QLineEdit,
                               QPushButton, QVBoxLayout, QWizard, QWizardPage)

from .. import addon_install
from ..config import NESTED_HELP, REGIONS
from .widgets import label

STEPS = ("Your WoW folder", "Install the addons", "Battle.net API keys", "Scan once")


def _intro(page: QWizardPage, text: str) -> QVBoxLayout:
    lay = QVBoxLayout(page)
    lay.addWidget(label(text, wrap=True))
    return lay


class FolderStep(QWizardPage):
    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.setTitle(f"1 of 4. {STEPS[0]}")
        lay = _intro(self, "Where is WoW: Forever installed? Choose its <b>AddOns</b> folder,"
                     " usually <i>World of Warcraft\\_forever_\\Interface\\AddOns</i>. Find"
                     " looks in the usual places.")
        self.path = QLineEdit(settings.fields["wow_addons_path"].text())
        self.path.setPlaceholderText(r"...\World of Warcraft\_forever_\Interface\AddOns")
        self.path.textChanged.connect(self._check)
        find = QPushButton("Find")
        find.clicked.connect(self._find)
        browse = QPushButton("Browse...")
        browse.clicked.connect(self._browse)
        row = QHBoxLayout()
        row.addWidget(self.path, 1)
        row.addWidget(find)
        row.addWidget(browse)
        lay.addLayout(row)
        self.status = label(muted=True, wrap=True)
        lay.addWidget(self.status)
        lay.addStretch(1)
        self._check()

    def _find(self) -> None:
        found = addon_install.find_addons_dirs()
        if found:
            self.path.setText(found[0])
        else:
            self.status.setText("WoW: Forever was not found in the usual folders: use"
                                " Browse... and pick _forever_\\Interface\\AddOns.")

    def _browse(self) -> None:
        from PySide6.QtWidgets import QFileDialog
        path = QFileDialog.getExistingDirectory(self, "AddOns folder of WoW: Forever",
                                                self.path.text())
        if path:
            self.path.setText(path)

    def problem(self) -> str:
        path = self.path.text().strip()
        if not path:
            return "Choose the folder first."
        return addon_install.check_addons_dir(path) or ""

    def _check(self) -> None:
        problem = self.problem()
        self.status.setText(problem or "This folder is fine.")
        self.completeChanged.emit()

    def isComplete(self) -> bool:
        return not self.problem()

    def validatePage(self) -> bool:
        self.settings.fields["wow_addons_path"].setText(self.path.text().strip())
        self.settings._addons_dir_chosen()
        return True


class AddonsStep(QWizardPage):
    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.setTitle(f"2 of 4. {STEPS[1]}")
        lay = _intro(self, "Two small addons work with the app: <b>Auction Forever"
                     " Scanner</b> scans the auction house in the game, and <b>Price Broker"
                     " Forever</b> fills in the app's prices when you sell. They are downloaded"
                     " from the project's GitHub, which needs a GitHub token (read-only, the"
                     " same one the updater uses).")
        form = QFormLayout()
        self.token = QLineEdit(echoMode=QLineEdit.Password)
        stored = settings._stored_token()
        self.token.setPlaceholderText("stored (type a new one to change it)" if stored
                                      else "github_pat_...")
        form.addRow("GitHub token", self.token)
        self.bridge = QCheckBox("Also install the TSM bridge (TradeSkillMaster posts at the"
                                " app's prices)")
        self.bridge.setChecked(settings.fields["broker_tsm_bridge"].isChecked())
        form.addRow("", self.bridge)
        lay.addLayout(form)
        self.install = QPushButton("Install both addons", objectName="Primary")
        self.install.clicked.connect(self._install)
        row = QHBoxLayout()
        row.addWidget(self.install)
        row.addStretch(1)
        lay.addLayout(row)
        self.status = label(muted=True, wrap=True)
        lay.addWidget(self.status)
        lay.addWidget(label("Already installed? Press Next. You can install or update them"
                            " later in Settings.", muted=True, wrap=True))
        lay.addStretch(1)
        self.timer = QTimer(self, interval=500)
        self.timer.timeout.connect(self._show)

    def initializePage(self) -> None:
        self._show()
        self.timer.start()

    def cleanupPage(self) -> None:
        self.timer.stop()

    def _install(self) -> None:
        s = self.settings
        typed = self.token.text().strip()
        if typed:
            s.token.setText(typed)
            self.token.clear()
            self.token.setPlaceholderText("stored (type a new one to change it)")
        s.fields["broker_tsm_bridge"].setChecked(self.bridge.isChecked())
        s.fields["broker_enabled"].setChecked(True)
        s.install_addon()
        s.install_broker()

    def _show(self) -> None:
        s = self.settings
        self.status.setText("<br>".join(t for t in (
            f"<b>Scanner:</b> {s.addon_status.text()}" if s.addon_status.text() else "",
            f"<b>Price Broker:</b> {s.broker_status.text()}" if s.broker_status.text() else "")
            if t))

    def validatePage(self) -> bool:
        self.timer.stop()
        return True


class ApiStep(QWizardPage):
    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.setTitle(f"3 of 4. {STEPS[2]}")
        lay = _intro(self, "The app downloads the auction house every hour from the Battle.net"
                     " API. Create a free client at <a href='https://develop.battle.net/access/"
                     "clients'>develop.battle.net</a> (log in, Create Client, any name, no"
                     " redirect URL needed) and paste its ID and secret here.")
        form = QFormLayout()
        f = settings.fields
        self.client_id = QLineEdit(f["client_id"].text())
        self.secret = QLineEdit(f["client_secret"].text(), echoMode=QLineEdit.Password)
        self.region = QComboBox()
        self.region.addItems(list(REGIONS))
        self.region.setCurrentText(f["region"].currentText())
        for w in (self.client_id, self.secret):
            w.textChanged.connect(lambda _t: self.completeChanged.emit())
        form.addRow("Client ID", self.client_id)
        form.addRow("Client secret", self.secret)
        form.addRow("Region", self.region)
        lay.addLayout(form)
        self.status = label(wrap=True)
        lay.addWidget(self.status)
        lay.addStretch(1)

    def isComplete(self) -> bool:
        return bool(self.client_id.text().strip() and self.secret.text().strip())

    def validatePage(self) -> bool:
        s = self.settings
        f = s.fields
        f["client_id"].setText(self.client_id.text().strip())
        f["client_secret"].setText(self.secret.text().strip())
        f["region"].setCurrentText(self.region.currentText())
        get = s.shared.actions.get("config")
        if get is None:
            return True
        problems = s.values(get()).validate()
        if problems:
            self.status.setText("Not saved: " + " ".join(problems))
            return False
        s.save()
        return True


class ScanStep(QWizardPage):
    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.setTitle(f"4 of 4. {STEPS[3]}")
        _intro(self, "The API lists several auction houses per faction; one scan in the game"
               " tells the app which one is yours.<ol>"
               "<li>Log in to WoW: Forever with a character of your faction.</li>"
               "<li>Open the auction house: Auction Forever Scanner scans it (it says so in"
               " the chat).</li>"
               "<li>Type <b>/reload</b> when the scan has finished: WoW saves it to disk.</li>"
               "<li>Press <b>Look for my scan now</b> (the app also looks every 5 minutes).</li>"
               "</ol>")
        lay = self.layout()
        look = QPushButton("Look for my scan now", objectName="Primary")
        look.clicked.connect(self._look)
        row = QHBoxLayout()
        row.addWidget(look)
        row.addStretch(1)
        lay.addLayout(row)
        self.status = label(wrap=True)
        lay.addWidget(self.status)
        lay.addWidget(label("You can finish now and scan later: the app finds your house by"
                            " itself after your first scan.", muted=True, wrap=True))
        lay.addStretch(1)
        self.timer = QTimer(self, interval=3000)
        self.timer.timeout.connect(self._show)

    def initializePage(self) -> None:
        self._show()
        self.timer.start()

    def cleanupPage(self) -> None:
        self.timer.stop()

    def _look(self) -> None:
        self.settings.shared.action("ingame_check", True)
        self.status.setText("Looking for the addon's file (see the status bar)...")
        QTimer.singleShot(1500, self._show)

    def found_text(self) -> str:
        found = self.settings.data.home_houses()
        if not found:
            return "No scan imported yet."
        names = NESTED_HELP["factions"]
        return "Found your auction house: " + ", ".join(
            f"{names.get(fac, fac).replace(' auction houses', '')} house {house}"
            for fac, house in found.items()) + ". Setup is complete."

    def _show(self) -> None:
        self.status.setText(self.found_text())


class SetupWizard(QWizard):
    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        # the form shows config.json (the page may not be opened yet); values typed
        # and not saved are dropped, as before: the wizard saves the form
        settings.reload_form()
        self.setWindowTitle("Auction Forever: first-time setup")
        self.setWizardStyle(QWizard.ModernStyle)
        self.setOption(QWizard.NoBackButtonOnStartPage, True)
        self.setButtonText(QWizard.CancelButton, "Close")
        self.steps = [FolderStep(settings), AddonsStep(settings), ApiStep(settings),
                      ScanStep(settings)]
        for step in self.steps:
            self.addPage(step)
        self.resize(640, 480)
        self.finished.connect(self._done)

    def _done(self, _result) -> None:
        for step in self.steps:
            timer = getattr(step, "timer", None)
            if timer is not None:
                timer.stop()
        self.settings.prefs["setup_done"] = True
        self.settings.refresh()
        if hasattr(self.settings, "simple"):
            self.settings.set_view(0)

