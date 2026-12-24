"""The window in preview (--preview, preview.py, UX plan N-05).

* A red band above the whole window: "PREVIEW · nothing is written to the game".
* The buttons of the features that are off stay visible, disabled, with
  "Disabled in preview" (and stay disabled when a page enables them again).
* The folder fields of Settings are read-only.
* The actions of the app (shared.actions: buttons, menus, the tray,
  shortcuts) that are off say "Disabled in preview" instead of running.
* The file dialogs propose the preview folder, and a place outside it is
  refused with a message (the audit hook would refuse the write anyway).

None of this is used when preview is off.
"""

from __future__ import annotations

import os
from typing import Callable

from PySide6.QtCore import QEvent, QObject
from PySide6.QtWidgets import (QAbstractButton, QFileDialog, QFormLayout, QHBoxLayout, QLabel,
                               QLineEdit, QMainWindow, QMessageBox, QVBoxLayout, QWidget)

from .. import preview
from .theme import LIGHT

# The band is the same strong red in both themes (white text, contrast > 6:1);
# the colour comes from the theme tokens (N-02), never a literal here.
BAND_STYLE = ("QLabel#PreviewBand { background: " + LIGHT["red"] + "; color: white;"
              " font-weight: 600; padding: 6px 12px; }")

# shared.actions that write outside the data of the copy, or move / delete
# data, or change folders: off in preview (name -> what the message says)
DISABLED_ACTIONS = {
    "download": "Download now",
    "ingame_check": "Import in-game",
    "backup_now": "Back up now",
    "move_data": "Move data",
    "delete_old_data": "Delete old copy",
    "import_settings": "Import settings",
    "clear_db": "Clear database",
    "delete_downloads": "Delete downloads",
    "delete_other_houses": "Remove other auction houses",
    "archive_market_data": "Archive historical market data",
    "restore_archive": "Restore from archive",
    "unify": "Unify auction houses",
}
# Buttons disabled in preview, by their text (a test checks each is found,
# so a renamed button is noticed)
DISABLED_BUTTONS = (
    # Settings
    "Move data...", "Delete old copy...", "Back up now", "Browse...", "Find",
    "Install / update addon", "Install / update Price Broker Forever",
    "Check for a new version", "Send prices now", "Import settings...",
    "First-time setup...", "Install / update both addons",
    # Maintenance
    "Unify auction houses...", "Remove other auction houses from the database...",
    "Archive historical market data...", "Restore from archive...", "Clear database...",
    "Delete selected...", "Finish interrupted deletion...",
    # Downloads, in-game scans, exports to the addon
    "Download now", "Check now", "Send to Price Broker now", "Send to addon",
    # delta review 24-12: the test plan is only sent with a price file (never in
    # preview, P2-2); Wowhead is a network request (preview uses none, P2-4)
    "Prepare test session", "Get all Wowhead names: Start",
)
# Sidebar tiles (MainWindow attributes): download, import, addon versions
DISABLED_TILES = ("sync_download", "sync_addon")
# Settings fields holding a folder or file (read-only in preview)
PATH_FIELDS = ("data_dir", "backup_dir", "archive_dir", "addon_export_path",
               "wow_addons_path", "wow_savedvariables_path", "broker_data_path", "tsm_path")

# Settings whose saved value preview keeps but does not act on (PO 24-12):
# the field keeps the saved value and says what preview does instead.
SAVED_NOT_USED = {
    "interval_minutes": "Downloads are off in preview: no automatic download runs.",
    "parallel_downloads": "Downloads are off in preview.",
    "keep_snapshots_days": "Downloads are off in preview: no download is removed for its age.",
    "broker_enabled": "Nothing is sent to the addon in preview (game sync is disabled).",
    "broker_tsm_bridge": "Nothing is sent to the addon in preview (game sync is disabled).",
    "scanner_free_imported": "Import in-game is off in preview: the game's files are not read.",
}


# The visible cue next to a field of SAVED_NOT_USED (delta review 24-12, P3-6)
SAVED_ONLY_SUFFIX = "(saved \u00b7 not used in preview)"


def mark_saved_only(field: QWidget, what: str) -> QLabel | None:
    """Puts a small muted "(saved · not used in preview)" after `field` in
    its form row, so saved and effective values differ at a glance (not
    only in the tooltip). Returns the label, None when the field is not in
    a form (it keeps its tooltip then)."""
    parent = field.parentWidget()
    form = parent.layout() if parent is not None else None
    if not isinstance(form, QFormLayout):
        return None
    row, role = form.getWidgetPosition(field)
    if row < 0:
        return None
    form.removeWidget(field)
    holder = QWidget(parent)
    line = QHBoxLayout(holder)
    line.setContentsMargins(0, 0, 0, 0)
    line.addWidget(field)
    suffix = QLabel(SAVED_ONLY_SUFFIX, objectName="Muted")
    suffix.setProperty("previewSavedOnly", True)
    suffix.setToolTip(what)
    line.addWidget(suffix)
    line.addStretch(1)
    form.setWidget(row, role, holder)
    field.show()
    return suffix


def saved_not_used_tip(key: str, tip: str = "") -> str:
    """'Saved setting, kept for after preview. <what preview does>' + the field's own tip."""
    what = SAVED_NOT_USED[key]
    return f"Saved setting, kept as it is. {what}" + (f"\n\n{tip}" if tip else "")


def band_text() -> str:
    return (f"{preview.BAND_TEXT}  ·  copy: {preview.root()}  ·  imports, exports to the"
            " addon, downloads, backups, addon installs and folder changes are off")


class _KeepDisabled(QObject):
    """Disables a widget again whenever page code enables it."""

    def eventFilter(self, obj, event) -> bool:   # noqa: N802 - Qt's name
        if event.type() == QEvent.EnabledChange and obj.isEnabled():
            obj.setEnabled(False)
        return False


_keeper: _KeepDisabled | None = None


def disable(widget: QWidget) -> None:
    global _keeper
    if _keeper is None:
        _keeper = _KeepDisabled()
    widget.setEnabled(False)
    widget.setToolTip(preview.DISABLED)
    widget.setProperty("previewDisabled", True)
    widget.installEventFilter(_keeper)


def disabled_widgets(window: QWidget) -> list[QWidget]:
    return [w for w in window.findChildren(QWidget) if w.property("previewDisabled")]


def wrap_actions(actions: dict, say: Callable[[str], None]) -> None:
    """Replaces the actions that are off by one that only says so."""
    for name, label in DISABLED_ACTIONS.items():
        if name in actions:
            def off(*_args, label=label):
                text = preview.disabled_text(label)
                say(text)
                return text
            actions[name] = off


def apply(window: QMainWindow) -> QLabel:
    """The band, the disabled buttons and the read-only folder fields."""
    band = QLabel(band_text(), objectName="PreviewBand")
    band.setStyleSheet(BAND_STYLE)
    band.setWordWrap(True)
    band.setToolTip(f"Safe test mode: nothing is written outside {preview.root()}.")
    old = window.takeCentralWidget()
    holder = QWidget()
    layout = QVBoxLayout(holder)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(0)
    layout.addWidget(band)
    if old is not None:
        layout.addWidget(old, 1)
    window.setCentralWidget(holder)
    window.setWindowTitle(f"{window.windowTitle()}  [PREVIEW]")
    for button in window.findChildren(QAbstractButton):
        if button.text() in DISABLED_BUTTONS:
            disable(button)
    for name in DISABLED_TILES:
        tile = getattr(window, name, None)
        if tile is not None:
            disable(tile)
    for tile in getattr(window, "addon_buttons", {}).values():
        disable(tile)
    settings = getattr(window, "pages", {}).get("settings")
    fields = getattr(settings, "fields", {})
    for key in PATH_FIELDS:
        field = fields.get(key)
        if isinstance(field, QLineEdit):
            field.setReadOnly(True)
            field.setToolTip(f"{preview.DISABLED}: folders cannot be changed")
    for key in SAVED_NOT_USED:
        field = fields.get(key)
        if isinstance(field, QWidget):
            field.setToolTip(saved_not_used_tip(key, field.toolTip()))
            field.setProperty("previewSavedOnly", True)
            mark_saved_only(field, SAVED_NOT_USED[key])
    simple = getattr(settings, "simple", None)
    addons = getattr(simple, "addons", None)
    if isinstance(addons, QLineEdit):
        addons.setReadOnly(True)
        addons.setToolTip(f"{preview.DISABLED}: folders cannot be changed")
    return band


# -- file dialogs ---------------------------------------------------------------
_ORIG: dict[str, Callable] = {}


def _inside_default(start) -> str:
    """The folder a dialog opens in: the preview folder unless the proposed
    place is inside it."""
    root = str(preview.root())
    text = str(start or "")
    if not text:
        return root
    if not os.path.isabs(text):
        return os.path.join(root, text)
    if preview.is_inside(text):
        return text
    return os.path.join(root, os.path.basename(text.rstrip("\\/")) or "")


def _refuse(parent, path: str) -> None:
    QMessageBox.warning(parent, "Preview",
                        f"{preview.DISABLED}: {path} is outside the preview folder"
                        f" {preview.root()}. Choose a place inside it.")


def _split(args: tuple, kwargs: dict) -> tuple[list, dict]:
    args = list(args)
    if len(args) > 2:
        args[2] = _inside_default(args[2])
    else:
        kwargs = dict(kwargs)
        kwargs["dir"] = _inside_default(kwargs.get("dir", ""))
    return args, kwargs


def _save_file(*args, **kwargs):
    parent = args[0] if args else kwargs.get("parent")
    args2, kwargs2 = _split(args, kwargs)
    path, chosen = _ORIG["getSaveFileName"](*args2, **kwargs2)
    if path and not preview.is_inside(path):
        _refuse(parent, path)
        return "", chosen
    return path, chosen


def _existing_dir(*args, **kwargs):
    parent = args[0] if args else kwargs.get("parent")
    args2, kwargs2 = _split(args, kwargs)
    path = _ORIG["getExistingDirectory"](*args2, **kwargs2)
    if path and not preview.is_inside(path):
        _refuse(parent, path)
        return ""
    return path


def guard_dialogs() -> None:
    """The save and folder dialogs propose the preview folder and refuse a
    place outside it (once per process)."""
    if _ORIG:
        return
    _ORIG["getSaveFileName"] = QFileDialog.getSaveFileName
    _ORIG["getExistingDirectory"] = QFileDialog.getExistingDirectory
    QFileDialog.getSaveFileName = staticmethod(_save_file)          # type: ignore[method-assign]
    QFileDialog.getExistingDirectory = staticmethod(_existing_dir)  # type: ignore[method-assign]


def _unguard_dialogs_for_tests() -> None:
    for name, fn in _ORIG.items():
        setattr(QFileDialog, name, fn)
    _ORIG.clear()
