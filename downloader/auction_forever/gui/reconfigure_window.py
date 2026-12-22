"""The Reconfigure window of a check (Checks of the method page).

Opened by the button of a check that is orange (worth a look) or red (a
problem). It explains in plain words what was observed and why it matters,
then by the kind of the check's rule (reconfigure.py, report 39 §10):

* informational and read-only rules: "What would settle this?": why the
  evidence is not enough, which track and which evidence would decide, and
  where that evidence stands. No settings change, no Settings button;
* the operational rule (in-game timing): its settings changes, each with
  the value in use, the value proposed, what it does, a button that opens it
  in Settings and one that puts the value into the Settings form. Nothing
  changes until the settings are saved (here or in Settings).

It is not modal and stays open while you move around the app.
"""

from __future__ import annotations

import html

from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import (QDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea,
                               QVBoxLayout, QWidget)

from .. import reconfigure, tuning
from .widgets import label

TONE_ICON = {"green": "●", "orange": "▲", "red": "■", None: "○"}
TONE_STYLE = {"green": "Good", "orange": "Notice", "red": "Bad", None: "Plain"}


def _bullets(items: list[str]) -> str:
    return "<ul style='margin-left:-20px'>" + "".join(
        f"<li>{html.escape(x)}</li>" for x in items) + "</ul>"


class ChangeRow(QFrame):
    """One proposed change: setting, now -> proposed, why, buttons, status."""

    def __init__(self, change: reconfigure.Change, window: "ReconfigureWindow"):
        super().__init__(objectName="Card")
        self.change = change
        p = change.param
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(4)
        name = label(f"<b>{html.escape(p.label)}</b>", wrap=True)
        name.setTextFormat(Qt.RichText)
        lay.addWidget(name)
        lay.addWidget(label(f"Settings > Advanced > {tuning.GROUP_NAMES[p.group]}", muted=True,
                            wrap=True))
        self.values = label("", wrap=True)
        self.values.setTextFormat(Qt.RichText)
        lay.addWidget(self.values)
        lay.addWidget(label(change.why, wrap=True))
        lay.addWidget(label(f"What the setting is: {p.help}", muted=True, wrap=True))
        row = QHBoxLayout()
        self.show_button = QPushButton("Show in Settings")
        self.show_button.setToolTip("Open Settings at this setting (this window stays open)")
        self.show_button.clicked.connect(lambda: window.show_setting(change.key))
        self.put_button = QPushButton("Put in Settings")
        self.put_button.setToolTip("Write the proposed value into the Settings form; press Save"
                                   " settings to use it")
        self.put_button.clicked.connect(lambda: window.put([change]))
        self.status = label("", muted=True)
        row.addWidget(self.show_button)
        row.addWidget(self.put_button)
        row.addWidget(self.status, 1)
        lay.addLayout(row)

    def update_state(self, form: dict | None) -> str:
        """Show now / proposed and where it stands: done, in the form, to do."""
        c = self.change
        self.values.setText(f"In use now: <b>{html.escape(c.show_now())}</b>"
                            f" &nbsp;→&nbsp; proposed: <b>{html.escape(c.show_to())}</b>")
        if c.done():
            state, text = "done", "✓ In use"
        elif form is not None and c.key in form and reconfigure.same(c.param, form[c.key], c.to):
            state, text = "form", "In the Settings form: press Save settings to use it"
        else:
            state, text = "todo", ""
        self.status.setText(text)
        self.put_button.setEnabled(state == "todo")
        return state


class ReconfigureWindow(QDialog):
    """Why a check is orange / red and what to change in Settings."""

    def __init__(self, page, key: str, plan: reconfigure.Plan):
        parent = page.window() if page.window() is not page else None
        super().__init__(parent)
        self.page = page
        self.shared = page.shared
        self.key = key
        self.setModal(False)
        self.setWindowModality(Qt.NonModal)
        self.resize(640, 720)
        outer = QVBoxLayout(self)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        outer.addWidget(self.scroll, 1)
        self.message = label("", wrap=True)
        self.message.hide()
        outer.addWidget(self.message)
        foot = QHBoxLayout()
        self.put_all = QPushButton("Put all in Settings")
        self.put_all.setToolTip("Write every proposed value into the Settings form")
        self.put_all.clicked.connect(lambda: self.put(self.plan.changes))
        self.save_button = QPushButton("Save settings", objectName="Primary")
        self.save_button.setToolTip("Save the Settings form (the same as Save settings there)")
        self.save_button.clicked.connect(self.save)
        close = QPushButton("Close")
        close.clicked.connect(self.close)
        foot.addWidget(self.put_all)
        foot.addWidget(self.save_button)
        foot.addStretch(1)
        foot.addWidget(close)
        outer.addLayout(foot)
        self.rows: list[ChangeRow] = []
        self.set_plan(plan)

    # -- content ---------------------------------------------------------------
    def set_plan(self, plan: reconfigure.Plan) -> None:
        self.plan = plan
        head = reconfigure.window_title(plan)
        self.setWindowTitle(head)
        body = QWidget()
        lay = QVBoxLayout(body)
        lay.setSpacing(8)
        lay.addWidget(QLabel(html.escape(head), objectName="GroupHead"))
        tone = label(f"{TONE_ICON[plan.tone]}  {plan.headline}", wrap=True,
                     name=TONE_STYLE.get(plan.tone, "Plain"))
        lay.addWidget(tone)
        what = "What was observed" if plan.settle else {
            "red": "Why this is a problem", "orange": "Why this is worth a look"}.get(
            plan.tone, "What the check says")
        lay.addWidget(QLabel(f"<b>{what}</b>"))
        lay.addWidget(label(plan.problem, wrap=True))
        if plan.matters:
            lay.addWidget(QLabel("<b>Why it matters</b>"))
            lay.addWidget(label(plan.matters, wrap=True))
        self.rows = []
        if plan.settle:
            st = plan.settle
            for title, text in (
                    ("Why that is not enough", st.insufficient),
                    ("What would settle it", f"{'; '.join(st.track_names)}. Evidence needed"
                                             f" before any change: {st.evidence}."),
                    ("Where that evidence stands", st.state)):
                lay.addWidget(QLabel(f"<b>{title}</b>"))
                lay.addWidget(label(text, wrap=True))
            if st.used_to_propose:
                lay.addWidget(label("Before 17-12-2026 this window proposed: "
                                    + "; ".join(st.used_to_propose) + ". It no longer does.",
                                    muted=True, wrap=True))
        elif plan.changes:
            lay.addWidget(QLabel(f"<b>Proposed changes in Settings ({len(plan.changes)},"
                                 " operational)</b>"))
            lay.addWidget(label(reconfigure.OPERATIONAL_NOTE, muted=True, wrap=True))
            lay.addWidget(label(
                "Keep this window open: \"Show in Settings\" opens the setting, \"Put in"
                " Settings\" writes the proposed value into the form. Nothing changes until"
                " you press Save settings (here or in Settings); the analysis uses the new"
                " values from the next statistics run, and the checks need some days of new"
                " results to show the effect.", muted=True, wrap=True))
            for change in plan.changes:
                row = ChangeRow(change, self)
                self.rows.append(row)
                lay.addWidget(row)
        else:
            lay.addWidget(QLabel("<b>Proposed changes in Settings</b>"))
            lay.addWidget(label("None: no setting needs to change for this.", wrap=True))
            if plan.kind == "operational":
                lay.addWidget(label(reconfigure.OPERATIONAL_NOTE, muted=True, wrap=True))
        if plan.steps:
            lay.addWidget(QLabel("<b>Also</b>"))
            steps = label(_bullets(plan.steps), wrap=True)
            steps.setTextFormat(Qt.RichText)
            lay.addWidget(steps)
        if plan.already:
            lay.addWidget(QLabel("<b>Already set as it should be</b>"))
            already = label(_bullets(plan.already), muted=True, wrap=True)
            already.setTextFormat(Qt.RichText)
            lay.addWidget(already)
        if plan.caution:
            lay.addWidget(QLabel("<b>Careful</b>"))
            lay.addWidget(label(plan.caution, wrap=True))
        lay.addWidget(label("How this window is made: Formulas & methodology, section 15"
                            " (Reconfigure).", muted=True, wrap=True))
        lay.addStretch(1)
        self.scroll.setWidget(body)
        self.update_state()

    def update_state(self) -> None:
        form = self._form_values()
        states = [row.update_state(form) for row in self.rows]
        self.put_all.setVisible(bool(self.rows))
        self.put_all.setEnabled("todo" in states)
        self.save_button.setVisible(bool(self.rows))
        self.save_button.setEnabled("form" in states)

    def changeEvent(self, event):  # noqa: N802 (Qt name)
        # back from Settings: show what was put or saved there meanwhile
        if event.type() == QEvent.ActivationChange and self.isActiveWindow():
            self.update_state()
        super().changeEvent(event)

    # -- Settings ----------------------------------------------------------------
    def _settings(self):
        window = getattr(self.shared, "window", None)
        pages = getattr(window, "pages", None) or {}
        return pages.get("settings")

    def _open_settings(self):
        """Settings shown (filled from config.json when needed)."""
        settings = self._settings()
        if settings is not None:
            self.shared.go("settings")
        return settings

    def _form_values(self) -> dict | None:
        settings = self._settings()
        if settings is None:
            return None
        window = getattr(self.shared, "window", None)
        pending = dict(getattr(settings, "pending", {}) or {})
        if window is not None and "settings" in getattr(window, "dirty", ()):
            return pending   # the form may not hold config.json yet
        try:
            return {row.change.key: settings.form_value(row.change.key) for row in self.rows}
        except (AttributeError, KeyError, StopIteration):
            return pending

    def show_setting(self, key: str) -> None:
        settings = self._open_settings()
        if settings is not None:
            settings.show_setting(key)
        self.raise_()

    def put(self, changes: list) -> None:
        settings = self._open_settings()
        if settings is None or not changes:
            return
        settings.put_values({c.key: c.to for c in changes})
        settings.show_setting(changes[0].key)
        self._say(f"{len(changes)} value{'s' if len(changes) != 1 else ''} put in the Settings"
                  " form. Press Save settings to use them.", "Notice")
        self.update_state()
        self.raise_()

    def save(self) -> None:
        settings = self._settings()
        if settings is None:
            return
        window = getattr(self.shared, "window", None)
        own = {row.change.key for row in self.rows}
        values = {k: v for k, v in (self._form_values() or {}).items() if k in own}
        guard = settings.draft_guard
        # Only the settings of this window are saved. The other values changed in
        # Settings and not saved (kept over refreshes, UX-015) are set aside with
        # their "Changed outside" notices, the form is filled from config.json plus
        # this window's values and saved, and the other values are shown again,
        # still not saved. The same when Settings is out of date (a download came
        # while it was not shown): a form not filled from config.json is never saved.
        mine = {key for k in own for key in settings.draft_keys(k)}
        others = {k: v for k, v in guard.drafts.items() if k not in mine}
        conflicts = {k: v for k, v in guard.conflicts.items() if k in others}
        missing = object()
        before = {k: guard.stored(k, missing) for k in others}
        if window is not None and "settings" in getattr(window, "dirty", ()):
            window.dirty.discard("settings")
            settings.reload_form()
            settings.put_values(values)
        elif guard.drafts:
            settings.reload_form()
            settings.put_values(values)
        try:
            saved = settings.save()
        finally:
            if others:
                guard.put_back(others)
                for k in others:
                    if k not in guard.drafts:
                        continue
                    if k in conflicts:
                        guard.conflicts[k] = conflicts[k]
                    elif before[k] is not missing and guard.stored(k, missing) != before[k]:
                        # stored again under the draft by the reload (out of date form)
                        guard.conflicts[k] = guard.stored(k)
                settings.show_form_views()
        if saved:
            self._say("Saved. The analysis uses the new values from the next statistics run;"
                      " give the checks a few days of new results.", "Good")
        else:
            self._say("Not saved: see the message on the Settings page.", "Bad")
            self.shared.go("settings")
        self.update_state()

    def _say(self, text: str, kind: str) -> None:
        self.message.setObjectName(kind)
        self.message.style().unpolish(self.message)
        self.message.style().polish(self.message)
        self.message.setText(text)
        self.message.show()
