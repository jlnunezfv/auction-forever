"""Component library gui/ui/ (UX N-03, plan 25 §3.3-§3.5). Offscreen, no data."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QRect, QSize, Qt  # noqa: E402
from PySide6.QtGui import QStandardItem, QStandardItemModel  # noqa: E402
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QLabel, QLineEdit,  # noqa: E402
                               QSpinBox, QTableView, QVBoxLayout, QWidget)

from auction_forever import autoflip_lock  # noqa: E402
from auction_forever.gui import theme  # noqa: E402
from auction_forever.gui.ui import (Action, ActionList, ConfirmDialog, DetailPanel,  # noqa: E402
                                    DraftGuard, EmptyState, Kpi, KpiStrip, LoadReceipt,
                                    LockedNotice, MoneyField, Notice, Risk, RiskList,
                                    StatusChip, SyncChip, Toast, parse_gold,
                                    show_toast)
from auction_forever.gui.ui import dialogs as dialogs_mod  # noqa: E402
from auction_forever.gui.ui import draft as draft_mod  # noqa: E402
from auction_forever.gui.ui import money as money_mod  # noqa: E402
from auction_forever.gui.ui import style as ui_style  # noqa: E402
from auction_forever.gui.ui import sync as S  # noqa: E402
from auction_forever.gui.ui.lists import RISK_ORDER  # noqa: E402

UI_DIR = Path(theme.__file__).parent / "ui"


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def pump(n=3):
    for _ in range(n):
        QApplication.processEvents()


@pytest.fixture
def host(app):
    w = QWidget()
    w.resize(900, 600)
    QVBoxLayout(w)
    w.show()
    w.activateWindow()
    pump()
    yield w
    w.close()
    w.deleteLater()
    pump()


# -- tokens only ---------------------------------------------------------------------
def test_components_take_every_colour_from_the_tokens():
    for path in UI_DIR.glob("*.py"):
        text = path.read_text("utf-8")
        names = set(re.findall(r'(?:objectName=|setObjectName\()"(\w+)"', text))
        hexes = re.findall(r"#([0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})\b", text)
        assert not [h for h in hexes if h not in names], (path, hexes)
        assert not re.search(r"font-size:\s*[\d.]+px", text), path
        assert not re.search(r"\b(?:rgb|rgba|hsl)\(", text), path
    # every {placeholder} used by a component template is a token
    names = set(ui_style.tokens())
    for path in UI_DIR.glob("*.py"):
        for tpl in re.findall(r'qss\(\s*((?:"[^"]*"\s*)+)', path.read_text("utf-8")):
            body = "".join(re.findall(r'"([^"]*)"', tpl))
            for ph in re.findall(r"(?<!\{)\{(\w+)\}(?!\})", body):
                assert ph in names or ph in ("fg", "bg", "bd", "border", "style"), (path, ph)


@pytest.mark.parametrize("theme_name", ["light", "dark"])
def test_tone_text_contrast(theme_name):
    from test_theme_tokens import contrast
    tokens = theme.LIGHT_TOKENS if theme_name == "light" else theme.DARK_TOKENS
    for name, (fg, bg, _border, glyph) in ui_style.TONES.items():
        assert glyph, name
        assert contrast(tokens[fg], tokens[bg]) >= 4.5, (theme_name, name)
        assert contrast(tokens[fg], tokens["bg_surface"]) >= 4.5, (theme_name, name)


def test_components_restyle_when_the_theme_changes(app):
    keep = dict(theme.colors())
    chip = StatusChip("ok", "Ready")
    try:
        theme._current.clear()
        theme._current.update(theme.LIGHT)
        chip.restyle()
        assert theme.LIGHT["positive"] in chip.styleSheet()
        theme._current.clear()
        theme._current.update(theme.DARK)
        chip.restyle()
        assert theme.DARK["positive"] in chip.styleSheet()
    finally:
        theme._current.clear()
        theme._current.update(keep)


# -- StatusChip ------------------------------------------------------------------------
def test_status_chip_always_has_a_mark(app):
    for kind, glyph in (("ok", "\u2713"), ("info", "i"), ("pending", "\u2026"),
                        ("warning", "!"), ("error", "\u2715"), ("unknown", "?"),
                        ("off", "\u2013")):
        chip = StatusChip(kind, "Thing")
        assert chip.text() == f"{glyph}  Thing"
        assert theme.colors()[ui_style.TONES[kind][0]] in chip.styleSheet()
    with pytest.raises(ValueError):
        StatusChip("green", "x")


# -- SyncModel: the six stages and the D-06 evidence rules ---------------------------
class Clock:
    def __init__(self, t=1_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


def model(timeout=1800):
    c = Clock()
    return S.SyncModel(pending_timeout_s=timeout, clock=c), c


def test_six_stages_in_order():
    m, c = model()
    seen = []
    m.mark_saved(2)
    seen.append(m.view())
    m.start_write()
    seen.append(m.view())
    m.written(1)
    seen.append(m.view())
    m.user_typed_reload()
    seen.append(m.view())
    assert m.receive_receipt(LoadReceipt(1, c.t + 5))
    seen.append(m.view())
    m.mark_saved()
    m.start_write()
    m.write_failed("Disk full.")
    seen.append(m.view())
    assert [v.stage for v in seen] == [S.SAVED, S.WRITING, S.PENDING, S.UNKNOWN, S.LOADED,
                                       S.ERROR]
    assert set(S.STAGES) == {v.stage for v in seen}
    assert [v.posts_postponed for v in seen] == [True, True, True, False, False, True]
    assert seen[0].short == "Saved in the app \u00b7 not written yet"
    assert seen[1].short == "Writing Data.lua\u2026"
    assert seen[2].short.endswith("\u00b7 type /reload")
    assert seen[2].next_action == "Type /reload in the game"
    assert seen[3].short.endswith("\u00b7 load not confirmed") and seen[3].tone == "unconfirmed"
    assert seen[3].tooltip == S.UNCONFIRMED_TOOLTIP
    assert seen[3].next_action == "Check in AF-Sell, then post"
    assert seen[4].short.startswith("Loaded \u2713 (receipt ") and seen[4].tone == "ok"
    assert seen[5].next_action == "Recover: write Data.lua again" and "Disk full." in seen[5].text
    # only the receipt state is green
    assert [v.tone == "ok" for v in seen] == [False, False, False, False, True, False]


def test_green_only_with_a_receipt_for_the_exported_revision():
    m, c = model()
    m.written(3)
    assert not m.receive_receipt(LoadReceipt(2, c.t + 1))   # an older revision
    assert not m.receive_receipt(LoadReceipt(4, c.t + 1))   # not exported (yet)
    assert m.stage == S.PENDING and not m.confirmed
    assert m.receive_receipt(LoadReceipt(3, c.t + 1))
    assert m.confirmed and m.view().tone == "ok"


def test_a_new_export_resets_the_confirmation_and_old_receipts_never_confirm_it():
    m, c = model()
    m.written(1)
    assert m.receive_receipt(LoadReceipt(1, c.t))
    c.t += 60
    m.mark_saved()
    assert not m.confirmed and m.view().tone != "ok"
    m.start_write()
    m.written(2)
    assert m.receipt is None and m.stage == S.PENDING and not m.confirmed
    # the late receipt of revision 1 arrives now: it must not confirm revision 2
    assert not m.receive_receipt(LoadReceipt(1, c.t + 30))
    assert m.stage == S.PENDING
    m.user_typed_reload()
    assert not m.receive_receipt(LoadReceipt(1, c.t + 31))
    assert m.stage == S.UNKNOWN and m.view().tone == "unconfirmed"
    assert m.receive_receipt(LoadReceipt(2, c.t + 32))
    assert m.confirmed


def test_a_receipt_from_before_the_write_does_not_confirm():
    m, c = model()
    m.written(5)
    assert not m.receive_receipt(LoadReceipt(5, c.t - 10))
    assert not m.confirmed


def test_revisions_only_go_forward():
    m, c = model()
    assert m.written(2)
    assert m.receive_receipt(LoadReceipt(2, c.t + 1))
    # a late, older export that finishes after a newer one is ignored, never raises
    assert m.written(2) is False
    assert m.written(1) is False
    assert m.revision == 2 and m.confirmed
    for bad in (True, 3.0, "3", None):
        with pytest.raises(TypeError):
            m.written(bad)
    assert m.written(S.MAX_REVISION + 1) is False
    assert m.revision == 2


def test_a_change_saved_during_the_write_keeps_the_model_out_of_green():
    """N-03 review P1-1: the write started before the edit, so Data.lua does not
    have it; a receipt for that written revision must not show "Loaded"."""
    m, c = model()
    m.mark_saved(2)
    m.start_write()
    c.t += 1
    m.mark_saved()                      # saved while Data.lua is being written
    assert m.stage == S.WRITING and m.changes == 3
    c.t += 1
    assert m.written(1)
    assert m.revision == 1 and m.changes == 1 and m.stage == S.SAVED
    v = m.view()
    assert v.stage == S.SAVED and v.posts_postponed and v.tone != "ok"
    assert "1 change)" in v.text
    # the receipt of revision 1 is real, but the app holds a newer, unwritten change
    assert not m.receive_receipt(LoadReceipt(1, c.t + 5))
    m.user_typed_reload()
    m.ack_load_seen(c.t + 5)
    c.t += 10_000
    m.tick()
    assert m.stage == S.SAVED and not m.confirmed and m.view().posts_postponed
    # the next write has it; its own receipt confirms
    m.start_write()
    assert m.written(2)
    assert m.changes == 0 and m.stage == S.PENDING
    assert m.receive_receipt(LoadReceipt(2, c.t + 1))
    assert m.confirmed and m.view().tone == "ok" and not m.view().posts_postponed


def test_a_write_failure_after_a_change_during_the_write_keeps_every_change():
    m, _c = model()
    m.mark_saved()
    m.start_write()
    m.mark_saved(2)
    m.write_failed("Disk full.")
    assert m.changes == 3 and m.view().stage == S.ERROR
    m.start_write()
    assert m.written(1) and m.changes == 0 and m.stage == S.PENDING


def test_view_never_green_or_unpostponed_with_unwritten_changes():
    m, c = model()
    m.written(1)
    assert m.receive_receipt(LoadReceipt(1, c.t + 1))
    m.changes = 1                       # forced: the stage still says LOADED
    assert not m.confirmed
    v = m.view()
    assert v.tone != "ok" and v.posts_postponed and v.stage == S.SAVED


@pytest.mark.parametrize("signal", ["timeout", "user_reload", "ack_load"])
def test_pending_becomes_unknown_but_never_loaded(signal):
    m, c = model(timeout=600)
    m.written(1)
    written = c.t
    if signal == "timeout":
        c.t += 599
        m.tick()
        assert m.stage == S.PENDING
        c.t += 1
        m.tick()
    elif signal == "user_reload":
        m.user_typed_reload()
    else:
        m.ack_load_seen(written - 1)       # before the write: not this file
        assert m.stage == S.PENDING
        m.ack_load_seen(written + 5)
    assert m.stage == S.UNKNOWN and m.unknown_reason == signal
    assert not m.confirmed and m.view().tone == "unconfirmed"
    # more of the same signals never make it green
    c.t += 10_000
    m.tick()
    m.user_typed_reload()
    m.ack_load_seen(c.t)
    assert m.stage == S.UNKNOWN and not m.confirmed


def test_the_timeout_is_configurable_and_view_applies_it():
    m, c = model(timeout=5)
    m.written(1)
    c.t += 5
    assert m.view().stage == S.UNKNOWN
    assert S.SyncModel().pending_timeout_s == 30 * 60
    with pytest.raises(ValueError):
        S.SyncModel(pending_timeout_s=0)


def test_unknown_and_user_reload_do_not_apply_outside_pending():
    m, _c = model()
    m.mark_saved()
    m.user_typed_reload()
    assert m.stage == S.SAVED
    m.start_write()
    m.write_failed("x")
    m.user_typed_reload()
    m.tick()
    assert m.stage == S.ERROR
    assert not m.receive_receipt(LoadReceipt(0, 0))


def test_state_survives_a_restart(tmp_path):
    m, c = model()
    m.mark_saved(3)
    m.start_write()
    m.written(7)
    m.user_typed_reload()
    path = tmp_path / "sync.json"
    path.write_text(json.dumps(m.to_dict()))
    again = S.SyncModel.from_dict(json.loads(path.read_text()), clock=c)
    assert again.to_dict() == m.to_dict()
    assert again.stage == S.UNKNOWN and again.revision == 7
    assert again.view().short == m.view().short
    # after the restart an old receipt still cannot confirm; the right one can
    assert not again.receive_receipt(LoadReceipt(6, c.t + 1))
    assert again.receive_receipt(LoadReceipt(7, c.t + 1))
    loaded = S.SyncModel.from_dict(json.loads(json.dumps(again.to_dict())), clock=c)
    assert loaded.confirmed
    # pending keeps its write time across the restart, so the time limit still counts
    p, pc = model(timeout=100)
    p.written(1)
    restored = S.SyncModel.from_dict(p.to_dict(), pending_timeout_s=100, clock=pc)
    pc.t += 100
    assert restored.view().stage == S.UNKNOWN


@pytest.mark.parametrize("bad", [
    {"version": 1, "stage": "loaded", "revision": 3, "written_at": 1.0, "receipt": None},
    {"version": 1, "stage": "loaded", "revision": 3, "written_at": 1.0,
     "receipt": {"revision": 2, "loaded_at": 2.0}},
    {"version": 1, "stage": "loaded", "revision": 0, "written_at": None,
     "receipt": {"revision": 0, "loaded_at": 2.0}},
    {"version": 1, "stage": "loaded", "revision": "x"},
    {"version": 99, "stage": "loaded", "revision": 3},
    {"version": 1, "stage": "bogus", "revision": 3, "written_at": 1.0},
    None, "nonsense",
    # N-03 review P2-3: the receipt is older than the write
    {"version": 1, "stage": "loaded", "revision": 3, "written_at": 1000,
     "receipt": {"revision": 3, "loaded_at": 10}},
    # damaged times: not finite, negative, absurdly far in the future
    {"version": 1, "stage": "loaded", "revision": 3, "written_at": float("nan"),
     "receipt": {"revision": 3, "loaded_at": 2000}},
    {"version": 1, "stage": "loaded", "revision": 3, "written_at": float("inf"),
     "receipt": {"revision": 3, "loaded_at": 2000}},
    {"version": 1, "stage": "loaded", "revision": 3, "written_at": 1000,
     "receipt": {"revision": 3, "loaded_at": float("inf")}},
    {"version": 1, "stage": "loaded", "revision": 3, "written_at": 1000,
     "receipt": {"revision": 3, "loaded_at": float("nan")}},
    {"version": 1, "stage": "loaded", "revision": 3, "written_at": -5,
     "receipt": {"revision": 3, "loaded_at": 2000}},
    {"version": 1, "stage": "loaded", "revision": 3, "written_at": 1e20,
     "receipt": {"revision": 3, "loaded_at": 1e21}},
    {"version": 1, "stage": "loaded", "revision": 3, "written_at": "x",
     "receipt": {"revision": 3, "loaded_at": 2000}},
    # P3-8: bool and float revisions are not revisions
    {"version": 1, "stage": "loaded", "revision": True, "written_at": 1000,
     "receipt": {"revision": True, "loaded_at": 2000}},
    {"version": 1, "stage": "loaded", "revision": 3, "written_at": 1000,
     "receipt": {"revision": 3.9, "loaded_at": 2000}},
    {"version": 1, "stage": "loaded", "revision": 3.0, "written_at": 1000,
     "receipt": {"revision": 3, "loaded_at": 2000}},
    {"version": 1, "stage": "loaded", "revision": 10**15, "written_at": 1000,
     "receipt": {"revision": 10**15, "loaded_at": 2000}},
    # P1-1: unwritten changes
    {"version": 1, "stage": "loaded", "revision": 3, "written_at": 1000, "changes": 2,
     "receipt": {"revision": 3, "loaded_at": 2000}},
], ids=lambda b: json.dumps(b) if isinstance(b, dict) else repr(b))
def test_a_damaged_saved_state_is_never_upgraded_to_loaded(bad):
    m = S.SyncModel.from_dict(bad, clock=lambda: 3000.0)
    assert not m.confirmed and m.view().tone != "ok"
    # a receipt arriving after the restart is still judged by the live rules
    m.receive_receipt(LoadReceipt(3, 0.5))
    assert not m.confirmed


def test_a_consistent_saved_state_is_restored_green():
    good = {"version": 1, "stage": "loaded", "revision": 3, "written_at": 1000,
            "receipt": {"revision": 3, "loaded_at": 2000}}
    assert S.SyncModel.from_dict(good, clock=lambda: 3000.0).confirmed


def test_a_bad_written_time_is_restored_as_saved_and_a_huge_revision_resets():
    m = S.SyncModel.from_dict({"version": 1, "stage": "pending", "revision": 5,
                               "written_at": float("nan")}, clock=lambda: 3000.0)
    assert m.stage == S.SAVED and m.written_at is None
    assert not m.receive_receipt(LoadReceipt(5, 0.5))
    huge = S.SyncModel.from_dict({"version": 1, "stage": "pending", "revision": 10**15,
                                  "written_at": 1000}, clock=lambda: 3000.0)
    assert huge.revision == 0 and huge.stage == S.SAVED
    assert huge.written(1)              # later exports are not refused forever


@pytest.mark.parametrize("ts", [float("nan"), float("inf"), -float("inf"), 1e20, -5.0,
                                0.0, "x", True])
def test_damaged_times_never_raise_when_shown(app, ts):
    """N-03 review P2-4: a damaged time renders as --:--; it never raises in view()
    or in the chip (Windows raises OSError for negative times in localtime)."""
    assert S._clock(ts) == "--:--"
    m, _c = model()
    m.written(1)
    m.written_at = ts
    m.saved_at = ts
    for stage in S.STAGES:
        m.stage = stage
        v = m.view()
        assert v.tone != "ok"
    SyncChip(m).refresh()


def test_load_receipt_rejects_bool_float_and_non_finite():
    for d in ({"revision": True, "loaded_at": 1.0}, {"revision": 3.9, "loaded_at": 1.0},
              {"revision": "3", "loaded_at": 1.0}, {"revision": 0, "loaded_at": 1.0},
              {"revision": 3, "loaded_at": float("nan")}, {"revision": 3, "loaded_at": True},
              {"revision": 3, "loaded_at": "1"}):
        with pytest.raises(ValueError):
            LoadReceipt.from_dict(d)
    assert LoadReceipt.from_dict({"revision": 3, "loaded_at": 7}) == LoadReceipt(3, 7.0)
    m, c = model()
    m.written(1)
    assert not m.receive_receipt(LoadReceipt(True, c.t + 1))   # type: ignore[arg-type]
    assert not m.receive_receipt(LoadReceipt(1, float("nan")))
    assert m.receive_receipt(LoadReceipt(1, c.t + 1))


def test_an_interrupted_write_is_restored_as_saved():
    m, c = model()
    m.mark_saved()
    m.start_write()
    again = S.SyncModel.from_dict(m.to_dict(), clock=c)
    assert again.stage == S.SAVED


def test_overlapping_writes_never_give_green_for_an_older_file():
    """N-03 review 2 P2-1: two writes in flight; the first one ending must not let a
    receipt for its revision turn green while change 2 is unwritten / write 2 runs."""
    m, c = model()
    m.mark_saved()
    assert m.start_write() == 1          # write 1 holds change 1
    m.mark_saved()                       # change 2
    assert m.start_write() == 2          # write 2 holds changes 1 + 2
    assert m.written(1)
    assert m.stage == S.WRITING and m.writing and m.changes == 1
    v = m.view()
    assert v.stage == S.WRITING and v.posts_postponed and v.tone != "ok"
    assert not m.receive_receipt(LoadReceipt(1, c.t + 1))
    assert not m.confirmed and m.view().tone != "ok"
    assert m.written(2)
    assert m.stage == S.PENDING and m.changes == 0 and not m.writing
    assert not m.receive_receipt(LoadReceipt(1, c.t + 2))   # the older file
    assert m.receive_receipt(LoadReceipt(2, c.t + 3))
    assert m.confirmed


def test_overlapping_writes_ending_out_of_order_and_failing():
    m, c = model()
    m.mark_saved()
    m.start_write(1)
    m.mark_saved()
    m.start_write(2)
    m.mark_saved()                       # change 3: in no file
    assert m.written(2)                  # the newer write ends first
    assert m.stage == S.WRITING and m.changes == 1
    assert not m.written(1)              # the older one ends late: ignored
    assert m.revision == 2 and m.changes == 1 and m.stage == S.SAVED
    assert not m.receive_receipt(LoadReceipt(2, c.t + 1))
    m.start_write(3)
    m.start_write(4)
    m.write_failed("Disk full.", 3)
    assert m.stage == S.ERROR and m.writing   # write 4 is still running
    assert not m.receive_receipt(LoadReceipt(2, c.t + 2))
    assert m.written(4)
    assert m.stage == S.PENDING and m.changes == 0
    assert m.receive_receipt(LoadReceipt(4, c.t + 3)) and m.confirmed


def test_a_receipt_never_confirms_while_any_write_is_in_flight():
    m, c = model()
    m.written(1)
    m.start_write()                      # no new change, but the file is being replaced
    assert not m.receive_receipt(LoadReceipt(1, c.t + 1))
    assert m.view().stage == S.WRITING and not m.confirmed


def test_a_restored_revision_near_the_limit_resets_instead_of_sticking():
    """N-03 review 2 P3-3: a restored revision 2**31-1 left the model in Writing for
    good; a revision above MAX_RESTORED_REVISION is damage (fresh model)."""
    for rev in (S.MAX_REVISION, S.MAX_RESTORED_REVISION + 1):
        m = S.SyncModel.from_dict({"version": 1, "stage": "pending", "revision": rev,
                                   "written_at": 1000}, clock=lambda: 3000.0)
        assert m.revision == 0 and m.stage == S.SAVED
        m.mark_saved()
        rev2 = m.start_write()
        assert m.written(rev2) and m.stage == S.PENDING
    ok = S.SyncModel.from_dict({"version": 1, "stage": "pending",
                                "revision": S.MAX_RESTORED_REVISION, "written_at": 1000},
                               clock=lambda: 3000.0)
    assert ok.revision == S.MAX_RESTORED_REVISION and ok.stage == S.PENDING


def test_no_checked_in_game_option():
    names = " ".join(dir(S.SyncModel)) + " ".join(dir(S.SyncChip))
    assert "checked" not in names.lower()
    src = (UI_DIR / "sync.py").read_text("utf-8")
    assert "Checked in game" not in src.replace('there is no "Checked in game"', "")


def test_sync_chip_renders_green_only_when_confirmed(app):
    m, c = model()
    chip = SyncChip(m)
    steps = [lambda: m.mark_saved(), m.start_write, lambda: m.written(1),
             m.user_typed_reload, lambda: m.receive_receipt(LoadReceipt(1, c.t + 1)),
             lambda: m.mark_saved(), m.start_write, lambda: m.written(2),
             lambda: m.receive_receipt(LoadReceipt(1, c.t + 2))]
    for step in steps:
        step()
        chip.refresh()
        green = chip.property("tone") == "ok"
        assert green == m.confirmed
        assert (theme.colors()["positive"] in chip.styleSheet()) == green
        if green:
            assert "Loaded" in chip.text() and "receipt" in chip.text()
        else:
            assert "Loaded" not in chip.text()
    # forcing the stage without a receipt still does not render green
    m.stage = S.LOADED
    m.receipt = None
    chip.refresh()
    assert chip.property("tone") == "unconfirmed" and "Loaded" not in chip.text()
    m.receipt = LoadReceipt(1, c.t)    # a receipt of another revision
    chip.refresh()
    assert chip.property("tone") == "unconfirmed"
    assert not hasattr(chip, "set_status")


def test_sync_chip_downgrades_instead_of_raising(app, monkeypatch, caplog):
    """N-03 review P3-7: a model that claims green without a receipt is shown as
    not confirmed and logged; the chip never raises in the app."""
    m, c = model()
    m.written(1)
    m.receive_receipt(LoadReceipt(1, c.t + 1))
    chip = SyncChip(m)
    assert chip.property("tone") == "ok"
    green = m.view()
    m.receipt = None                   # no longer confirmed, but a buggy view says green
    monkeypatch.setattr(m, "view", lambda: green)
    chip.refresh()
    assert chip.property("tone") == "unconfirmed" and "Loaded" not in chip.text()
    assert "green view without a receipt" in caplog.text


# -- MoneyField: every parseGold case of the prototype v2.3.1 --------------------------
# Inputs typed in herramientas/pruebas_v23.js / pruebas_v231.js / comparar_v231.js
# (P2a, P2b, R3, E2E) and the prototype's rules; expected copper or the error.
E = money_mod
PROTOTYPE_CASES = [
    ("", None, E.ERR_EMPTY),                       # P2b: empty
    ("-3", None, E.ERR_NEGATIVE),                  # P2b / comparar: negative
    ("5", 50000, ""),                              # P2a / P2b
    ("2.5", 25000, ""),                            # P2b
    ("0.000001", None, E.ERR_PRECISION),           # P2b: more precise than 1c
    ("20", 200000, ""),                            # P2b / v2.3
    ("0", 0, ""),                                  # P2b
    ("1,000", None, E.ERR_AMBIGUOUS),              # R3
    ("1.000", None, E.ERR_AMBIGUOUS),              # R3
    ("1,000.5", None, E.ERR_SEPARATORS),           # R3
    ("99999999999999", None, E.ERR_TOO_LARGE),     # R3
    ("2,5", 25000, ""),                            # R3
    ("500", 5000000, ""),                          # v2.3
    ("999", 9990000, ""),                          # v2.3
    ("0.0001", 1, ""),                             # 1 copper
    ("1.23450", 12345, ""),                        # trailing zeros are not precision
    ("9999999", 99999990000, ""),                  # the maximum
    ("10000000", None, E.ERR_TOO_LARGE),           # 8 digits
    ("abc", None, E.ERR_DIGITS),
    ("1e3", None, E.ERR_DIGITS),
    ("  7 ", 70000, ""),                           # surrounding spaces
    ("12,500", None, E.ERR_AMBIGUOUS),
    ("1.2.3", None, E.ERR_SEPARATORS),
    ("0,500", 5000, ""),                           # not ambiguous: leading zero
    ("1.0000", 10000, ""),                         # 4 decimals: not ambiguous
    ("0007", 70000, ""),
    ("\uff15", None, E.ERR_DIGITS),                # full-width digit
    (None, None, E.ERR_EMPTY),
]


@pytest.mark.parametrize("raw,copper,error", PROTOTYPE_CASES)
def test_parse_gold_prototype_cases(raw, copper, error):
    p = parse_gold(raw)
    assert p.ok == (copper is not None)
    assert p.copper == copper
    assert p.error == error


def test_parse_gold_never_rounds_and_caps_at_9999999g():
    assert parse_gold("2.00005").ok is False          # would round to 2g 0s 1c: refused
    assert parse_gold("9999999.0001").error == E.ERR_TOO_LARGE   # stricter than the prototype
    assert parse_gold("9999999.0000").copper == 99999990000


def test_parse_gold_strips_a_pasted_bom_like_the_prototype_trim():
    assert parse_gold("\ufeff2.5\u00a0").copper == 25000
    assert parse_gold("\ufeff").error == E.ERR_EMPTY


def test_gold_text_refuses_negative_amounts():
    assert E.gold_text(25000) == "2.5" and E.gold_text(0) == "0"
    with pytest.raises(ValueError):
        E.gold_text(-5)


def test_money_field_shows_before_and_after(app):
    seen = []
    f = MoneyField(before=200000)
    f.changed.connect(seen.append)
    assert f.edit.text() == "20" and f.value() == 200000
    assert "(no change)" in f.preview.text()
    f.edit.setText("2,5")
    assert f.value() == 25000 and seen[-1] == 25000
    assert f.preview.text() == "Before 20g 00s 00c \u2192 after 2g 50s 00c"
    assert f.error.isHidden()
    f.edit.setText("1,000")
    assert f.value() is None and seen[-1] is None and not f.is_valid()
    assert f.error.text() == E.ERR_AMBIGUOUS and not f.error.isHidden()
    assert f.preview.text().endswith("\u2192 after \u2014")
    f.set_value(12345)
    assert f.edit.text() == "1.2345" and f.value() == 12345


# -- KpiStrip ----------------------------------------------------------------------------
def test_kpi_strip(app):
    s = KpiStrip([Kpi("Cash flow 7 d", "+1,234g", "CASH FLOW", "Gold in minus gold out")])
    labels = [w.text() for w in s.findChildren(QLabel)]
    assert labels == ["Cash flow 7 d", "+1,234g", "CASH FLOW"]
    s.set_kpis([Kpi("A", "1", "REALISED"), Kpi("B", "2", "AT COST"), Kpi("C", "3", "ESTIMATE")])
    pump()
    assert len(s.cells) == 3
    with pytest.raises(ValueError):
        s.set_kpis([])
    with pytest.raises(ValueError):
        s.set_kpis([Kpi(str(i), "1", "REALISED") for i in range(4)])
    with pytest.raises(ValueError):
        s.set_kpis([Kpi("Net profit", "1", "PROFIT")])


# -- Notice / LockedNotice -------------------------------------------------------------
def test_notice_has_mark_text_and_one_action(app):
    hit = []
    n = Notice("error", "Data.lua could not be written.", "Retry now", lambda: hit.append(1))
    assert n.icon.text() == "\u2715" and n.button is not None
    n.button.click()
    assert hit == [1]
    with pytest.raises(ValueError):
        Notice("green", "x")


def test_locked_notice_is_the_single_lock_text_and_changes_nothing(app):
    before = autoflip_lock.LOCKED
    n = LockedNotice()
    assert autoflip_lock.LOCKED is before is True
    assert "Automatic flips: LOCKED" in n.text.text()
    assert autoflip_lock.LOCKED_TEXT in n.text.text()
    assert n.button is None and not n.findChildren(QCheckBox)
    # the LOCKED wording lives only in notice.py inside gui/ui/
    for path in UI_DIR.glob("*.py"):
        if path.name != "notice.py":
            assert "LOCKED" not in path.read_text("utf-8"), path


# -- ActionList / RiskList ---------------------------------------------------------------
def test_action_list_orders_numbers_and_postpones(app):
    got = []
    a = ActionList(on_activate=got.append)
    a.set_actions([
        Action("post", "Post 200 Mageweave Cloth", "expected 2g 36s each", "2g 36s",
               "Open Sell queue", priority=2, postponed=True,
               postponed_why="Wait: Data.lua is written next"),
        Action("recover", "Recover: write Data.lua again", button="Retry", priority=1),
        Action("buy", "Buy 20 Earthroot", "cheap now", "1g 10s", "Open flips", priority=3),
    ])
    assert a.order == ["recover", "buy"] and a.postponed == ["post"]
    nums = [w.text() for w in a.findChildren(QLabel, "ActionNum")]
    assert nums == ["1", "2", "\u2013"]
    assert [w.text() for w in a.findChildren(QLabel, "ActionPostponedHead")] == ["Postponed"]
    a.buttons["post"].click()     # postponed is still reachable
    a.buttons["recover"].click()
    assert got == ["post", "recover"]
    with pytest.raises(ValueError):
        a.set_actions([Action("x", "a"), Action("x", "b")])
    a.set_actions([])
    pump()
    assert [w.text() for w in a.findChildren(QLabel, "ActionEmpty")] == ["Nothing to do now."]


def test_risk_list_uses_the_plan_order(app):
    r = RiskList()
    given = [Risk("accepted_flip_unexported", "Flip accepted, not exported"),
             Risk("manual_price_72h", "Manual price 4 days old", "p1", "Open"),
             Risk("stuck_sales", "Earthroot not selling", "q1", "Open queue"),
             Risk("manual_price_14d", "Manual price 15 days old"),
             Risk("stale_data", "Data 3 h old"),
             Risk("sync_error", "Data.lua not written", "sync", "Retry")]
    r.set_risks(given)
    assert [x.kind for x in r.order] == list(RISK_ORDER)
    assert r.findChildren(QLabel, "RiskIconError")[0].text() == "\u2715"
    got = []
    r.activated.connect(got.append)
    r.buttons["q1"].click()
    assert got == ["q1"]
    with pytest.raises(ValueError):
        r.set_risks([Risk("lost_deposits", "historic")])


# -- DetailPanel ---------------------------------------------------------------------------
def _table(rows=60):
    model = QStandardItemModel(rows, 2)
    for r in range(rows):
        model.setItem(r, 0, QStandardItem(f"item {r}"))
        model.setItem(r, 1, QStandardItem(str(r)))
    view = QTableView()
    view.setModel(model)
    return view, model


def test_detail_panel_esc_gives_back_row_focus_and_scroll(host):
    view, model = _table()
    panel = DetailPanel()
    host.layout().addWidget(view)
    host.layout().addWidget(panel)
    pump()
    view.setFocus()
    view.setCurrentIndex(model.index(40, 1))
    view.verticalScrollBar().setValue(25)
    pump()
    body = QWidget()
    QVBoxLayout(body).addWidget(QLineEdit(objectName="note"))
    panel.open("Earthroot", body, return_to=view)
    pump()
    assert panel.isVisible() and QApplication.focusWidget() is panel.title
    # the table refreshes behind the panel: a row is inserted above
    model.insertRow(0, [QStandardItem("new"), QStandardItem("x")])
    view.verticalScrollBar().setValue(0)
    closed = []
    panel.closed.connect(lambda: closed.append(1))
    panel.title.setFocus()
    from PySide6.QtTest import QTest
    QTest.keyClick(panel.title, Qt.Key_Escape)
    pump()
    assert closed == [1] and not panel.isVisible()
    assert view.currentIndex().row() == 41 and view.currentIndex().column() == 1
    assert view.currentIndex().siblingAtColumn(0).data() == "item 40"
    assert view.verticalScrollBar().value() == 25
    assert QApplication.focusWidget() is view


def test_detail_panel_focus_survives_a_refresh(host):
    panel = DetailPanel()
    host.layout().addWidget(panel)
    first = QWidget()
    QVBoxLayout(first).addWidget(QLineEdit(objectName="reason"))
    panel.open("Exclude", first)
    pump()
    first.findChild(QLineEdit, "reason").setFocus()
    pump()
    second = QWidget()
    QVBoxLayout(second).addWidget(QLineEdit(objectName="reason"))
    panel.set_body(second, "Exclude (refreshed)")
    pump()
    assert QApplication.focusWidget() is second.findChild(QLineEdit, "reason")
    third = QWidget()
    QVBoxLayout(third).addWidget(QLabel("no fields"))
    panel.set_body(third)
    pump()
    assert QApplication.focusWidget() is panel.title


# -- DraftGuard ------------------------------------------------------------------------------
def _form():
    form = QWidget()
    lay = QVBoxLayout(form)
    lay.addWidget(QLineEdit(objectName="cap"))
    spin = QSpinBox(objectName="qty")
    spin.setRange(0, 1000)
    lay.addWidget(spin)
    combo = QComboBox(objectName="install")
    combo.addItems(["Retail", "Classic", "PTR"])
    lay.addWidget(combo)
    lay.addWidget(QCheckBox("Only profitable", objectName="profitable"))
    lay.addWidget(QLineEdit(objectName="untouched"))
    return form


def _refresh(form):
    """What an asynchronous refresh does: puts the stored values back."""
    form.findChild(QLineEdit, "cap").setText("0")
    form.findChild(QSpinBox, "qty").setValue(1)
    form.findChild(QComboBox, "install").setCurrentIndex(0)
    form.findChild(QCheckBox, "profitable").setChecked(False)
    form.findChild(QLineEdit, "untouched").setText("from the database")


def test_draft_guard_keeps_user_edits_across_refreshes(host):
    form = _form()
    host.layout().addWidget(form)
    guard = DraftGuard(form)
    with guard.refreshing():
        _refresh(form)
    cap = form.findChild(QLineEdit, "cap")
    assert cap.text() == "0" and not guard.drafts      # a refresh is not a draft
    # the advisor's reproduction: 5 typed, refreshes for 3 s, still 5
    cap.setFocus()
    pump()
    cap.setText("5")
    cap.setCursorPosition(1)
    form.findChild(QSpinBox, "qty").setValue(12)
    form.findChild(QComboBox, "install").setCurrentIndex(1)
    form.findChild(QCheckBox, "profitable").setChecked(True)
    for _ in range(3):
        with guard.refreshing():
            _refresh(form)
        pump()
    assert cap.text() == "5"
    assert form.findChild(QSpinBox, "qty").value() == 12
    assert form.findChild(QComboBox, "install").currentText() == "Classic"
    assert form.findChild(QCheckBox, "profitable").isChecked()
    assert form.findChild(QLineEdit, "untouched").text() == "from the database"
    assert QApplication.focusWidget() is cap and cap.cursorPosition() == 1
    # the focus in a spin box survives too
    qty = form.findChild(QSpinBox, "qty")
    qty.setFocus()
    pump()
    with guard.refreshing():
        _refresh(form)
    pump()
    assert QApplication.focusWidget() in (qty, qty.lineEdit()) and qty.value() == 12
    # after saving, the stored value wins again
    guard.clean()
    with guard.refreshing():
        _refresh(form)
    assert cap.text() == "0" and qty.value() == 1


def test_draft_guard_survives_rebuilt_fields_and_keeps_selection(host):
    holder = QWidget()
    QVBoxLayout(holder)
    host.layout().addWidget(holder)

    def build(value):
        for child in holder.findChildren(QWidget, options=Qt.FindDirectChildrenOnly):
            child.setParent(None)
            child.deleteLater()
        e = QLineEdit(objectName="reason")
        e.setText(value)
        holder.layout().addWidget(e)
        return e

    guard = DraftGuard(holder)
    with guard.refreshing():
        e = build("")
    e.setFocus()
    pump()
    e.setText("my own reason")
    e.setSelection(3, 3)
    with guard.refreshing():
        build("")
    pump()
    e2 = holder.findChild(QLineEdit, "reason")
    assert e2 is not e and e2.text() == "my own reason"
    assert QApplication.focusWidget() is e2 and e2.selectedText() == "own"


def test_draft_guard_two_money_fields_in_one_form_never_swap(host):
    """N-03 review P1-2: every MoneyField's input is called MoneyInput; a draft typed
    in one must stay in that one and must not fire the other's ``changed``."""
    form = QWidget(objectName="LimitForm")
    lay = QVBoxLayout(form)
    a, b = MoneyField(before=10000), MoneyField(before=20000)
    named = MoneyField(before=30000, name="reserve")
    for f in (a, b, named):
        lay.addWidget(f)
    host.layout().addWidget(form)
    assert a.edit.objectName() == b.edit.objectName() == "MoneyInput"
    assert named.edit.objectName() == "MoneyInput_reserve"
    guard = DraftGuard(form)
    keys = {draft_mod._key(f.edit) for f in (a, b, named)}
    assert len(keys) == 3
    fired = []
    b.changed.connect(fired.append)
    a.edit.setText("5")
    for _ in range(2):
        with guard.refreshing():
            a.set_value(10000)
            b.set_value(20000)
            named.set_value(30000)
    assert a.value() == 50000 and b.value() == 20000 and named.value() == 30000
    assert fired == []                  # B never received A's 5g (nor any change)
    assert list(guard.drafts.values()) == ["5"]
    b.edit.setText("7")
    with guard.refreshing():
        a.set_value(10000)
        b.set_value(20000)
    assert (a.value(), b.value()) == (50000, 70000)


def _money_rows(form, values):
    """Rebuild ``form`` with one unnamed MoneyField per value (rows of a list)."""
    for child in form.findChildren(QWidget, options=Qt.FindDirectChildrenOnly):
        child.setParent(None)
        child.deleteLater()
    fields = [MoneyField(before=v) for v in values]
    for f in fields:
        form.layout().addWidget(f)
    return fields


def test_draft_guard_drops_a_draft_when_a_row_above_is_removed(host):
    """N-03 review 2 P2-2: rows matched by position; removing the row above the edited
    one must not move the draft to the next row."""
    form = QWidget(objectName="RowList")
    QVBoxLayout(form)
    host.layout().addWidget(form)
    guard = DraftGuard(form)
    with guard.refreshing():
        rows = _money_rows(form, [10000, 20000, 30000])
    rows[1].edit.setText("5")            # 5g typed in row B
    with guard.refreshing():
        rows = _money_rows(form, [20000, 30000])   # row A is gone
    assert [f.value() for f in rows] == [20000, 30000]   # C did not get B's 5g
    assert guard.drafts == {}


def test_draft_guard_drops_a_draft_when_a_row_is_added_on_top(host):
    form = QWidget(objectName="RowList")
    QVBoxLayout(form)
    host.layout().addWidget(form)
    guard = DraftGuard(form)
    with guard.refreshing():
        rows = _money_rows(form, [10000, 20000])
    rows[0].edit.setText("7")
    with guard.refreshing():
        rows = _money_rows(form, [99000, 10000, 20000])   # a new row on top
    assert [f.value() for f in rows] == [99000, 10000, 20000]
    assert guard.drafts == {}
    # with the same rows the draft is kept, as before
    rows[0].edit.setText("7")
    with guard.refreshing():
        rows = _money_rows(form, [99000, 10000, 20000])
    assert [f.value() for f in rows] == [70000, 10000, 20000]


def test_draft_guard_rows_named_by_a_stable_id_follow_their_row(host):
    form = QWidget(objectName="RowList")
    QVBoxLayout(form)
    host.layout().addWidget(form)

    def build(items):
        for child in form.findChildren(QWidget, options=Qt.FindDirectChildrenOnly):
            child.setParent(None)
            child.deleteLater()
        out = {}
        for item_id, value in items:
            out[item_id] = MoneyField(before=value, name=str(item_id))
            form.layout().addWidget(out[item_id])
        return out

    guard = DraftGuard(form)
    with guard.refreshing():
        rows = build([(1, 10000), (2, 20000), (3, 30000)])
    rows[2].edit.setText("5")
    with guard.refreshing():
        rows = build([(9, 90000), (2, 20000), (3, 30000)])   # 1 removed, 9 added on top
    assert rows[2].value() == 50000 and rows[3].value() == 30000 and rows[9].value() == 90000
    with guard.refreshing():
        rows = build([(3, 30000), (2, 20000)])
    assert rows[2].value() == 50000 and rows[3].value() == 30000


def test_draft_guard_fields_added_outside_a_refresh_are_watched(host):
    """N-03 review P3-9: a field added after the guard and edited before the next
    refresh keeps its draft from that refresh on (watch() at the start of it)."""
    form = QWidget()
    QVBoxLayout(form)
    host.layout().addWidget(form)
    guard = DraftGuard(form)
    late = QLineEdit(objectName="late")
    form.layout().addWidget(late)
    with guard.refreshing():
        late.setText("db")
    late.setText("mine")
    with guard.refreshing():
        late.setText("db")
    assert late.text() == "mine"


def test_draft_guard_unnamed_fields_keep_their_own_identity(host):
    form = QWidget()
    QVBoxLayout(form)
    host.layout().addWidget(form)
    first = QLineEdit()
    form.layout().addWidget(first)
    key = draft_mod._key(first)
    assert draft_mod._key(first) == key
    first.setParent(None)
    first.deleteLater()
    pump()
    second = QLineEdit()
    form.layout().addWidget(second)
    assert draft_mod._key(second) != key   # a new widget never inherits an old draft


def tab_order(top):
    out, w = [], top.nextInFocusChain()
    while w is not top and w not in out:
        if w.focusPolicy() & Qt.TabFocus and top.isAncestorOf(w):
            out.append(w)
        w = w.nextInFocusChain()
    return out


# -- ConfirmDialog ---------------------------------------------------------------------
MATRIX = [QSize(853, 432), QSize(911, 464), QSize(1024, 528), QSize(1093, 566),
          QSize(1280, 672), QSize(1366, 720), QSize(1536, 816), QSize(1920, 1032)]


@pytest.mark.parametrize("available", MATRIX, ids=lambda s: f"{s.width()}x{s.height()}")
def test_confirm_dialog_fits_and_buttons_stay_visible(app, available):
    long = "\n".join(f"Line {i}: Mageweave Cloth will be removed from the list." for i in range(80))
    d = ConfirmDialog("Clear the buy list?", "Clear 12 items",
                      "12 items leave the buy list. Data.lua is written next.", details=long)
    size = d.fit_to(QRect(0, 0, available.width(), available.height()))
    d.show()
    pump()
    assert d.width() <= available.width() - 16 and d.height() <= available.height() - 40
    assert size == d.size()
    for b in (d.cancel_button, d.confirm_button):
        top_left = b.mapTo(d, b.rect().topLeft())
        bottom_right = b.mapTo(d, b.rect().bottomRight())
        assert d.rect().contains(top_left) and d.rect().contains(bottom_right), b.text()
        assert b.isVisible() and b.visibleRegion().boundingRect().size() == b.size()
    bar = d.scroll.verticalScrollBar()
    assert bar.maximum() > 0           # the content scrolls instead
    assert d.scroll.horizontalScrollBarPolicy() == Qt.ScrollBarAlwaysOff
    assert d.body.width() <= d.scroll.viewport().width()
    d.close()


@pytest.mark.parametrize("available", [MATRIX[0], MATRIX[-1]],
                         ids=lambda s: f"{s.width()}x{s.height()}")
def test_confirm_dialog_wraps_long_unbroken_paths_and_names(app, available):
    """N-03 review P2-5: a word wider than the dialog (a SavedVariables path, a long
    item name) wraps too; nothing is cut off horizontally."""
    path = ("C:\\Program Files (x86)\\World of Warcraft\\_retail_\\WTF\\Account\\"
            "ABCDEFGHIJ123456\\SavedVariables\\AuctionForeverSell_Data_backup_copy.lua.bak")
    path = path + "\\" + "x" * 30
    assert len(path) >= 160
    name = "Q" * 170
    d = ConfirmDialog("Replace " + name + "?", "Replace the file", "Writes " + path,
                      details=path + "\n" + name)
    d.fit_to(QRect(0, 0, available.width(), available.height()))
    d.show()
    pump()
    viewport = d.scroll.viewport().width()
    assert d.body.width() <= viewport
    for label in (d.heading, d.consequence, d.details):
        assert label.geometry().right() <= d.body.width(), label.objectName()
        assert label.minimumSizeHint().width() <= viewport
    # the text the player reads and copies has no break marks in it
    assert d.details.plain_text == path + "\n" + name
    assert d.details.text().replace(dialogs_mod.ZWSP, "") == path + "\n" + name
    d.details.setSelection(0, len(d.details.text()))
    d.details.copy_selection()
    assert QApplication.clipboard().text() == path + "\n" + name
    for b in (d.cancel_button, d.confirm_button):
        assert b.isVisible() and b.visibleRegion().boundingRect().size() == b.size()
    d.close()


@pytest.mark.parametrize("text", ["1\u00a0234\u00a0567" * 25, "word\u00a0" * 60,
                                  "\u202f".join(["999"] * 80)],
                         ids=["nbsp-number", "nbsp-words", "nnbsp"])
def test_confirm_dialog_wraps_text_joined_by_no_break_spaces(app, text):
    """N-03 review 2 P3-4: Qt does not break at a no-break space; such text wraps too."""
    d = ConfirmDialog("Replace?", "Replace the file", text, details=text)
    d.fit_to(QRect(0, 0, 853, 432))
    d.show()
    pump()
    viewport = d.scroll.viewport().width()
    assert d.body.width() <= viewport
    for label in (d.consequence, d.details):
        assert label.minimumSizeHint().width() <= viewport, label.objectName()
    assert d.details.plain_text == text
    d.close()


def test_breakable_leaves_ordinary_words_alone():
    text = "12 items leave the buy list. Data.lua is written next."
    assert dialogs_mod.breakable(text) == text


def test_confirm_dialog_short_content_is_not_padded(app):
    d = ConfirmDialog("Remove?", "Remove Earthroot", "It leaves the list. Undo in the toast.")
    size = d.fit_to(QSize(1920, 1032))
    assert size.height() < 400
    d.show()
    pump()
    assert d.scroll.verticalScrollBar().maximum() == 0
    d.close()


def test_confirm_dialog_names_the_action_and_types_only_for_irreversible(app):
    with pytest.raises(ValueError):
        ConfirmDialog("x", "OK", "y")
    d = ConfirmDialog("Delete the database copy?", "Delete copy", "It cannot be undone.",
                      type_to_confirm="DELETE", danger=True)
    assert not d.confirm_button.isEnabled() and d.cancel_button.isDefault()
    d.typed.setText("delete")
    assert not d.confirm_button.isEnabled()
    d.typed.setText("DELETE")
    assert d.confirm_button.isEnabled()
    plain = ConfirmDialog("Clear?", "Clear 3 items", "They leave the list.")
    assert plain.typed is None and plain.confirm_button.isEnabled()
    # reading order = tab order
    order = tab_order(d)
    assert order.index(d.typed) < order.index(d.cancel_button) < order.index(d.confirm_button)


# -- Toast / EmptyState ------------------------------------------------------------------
def test_toast_is_non_modal_and_goes_away(host):
    from PySide6.QtTest import QTest
    hit = []
    focus_before = QApplication.focusWidget()
    t = show_toast(host, "Added 3 items to the buy list", "ok", "Undo", lambda: hit.append(1),
                   duration_ms=50)
    pump()
    gone = []
    t.destroyed.connect(lambda *_: gone.append(1))
    assert isinstance(t, Toast) and t.isVisible() and not t.isModal()
    assert QApplication.focusWidget() is focus_before
    assert t.geometry().right() <= host.width() and t.geometry().bottom() <= host.height()
    assert t.icon.text() == "\u2713"
    QTest.qWait(150)
    pump()
    assert gone == [1]   # hidden and deleted after its time
    t2 = show_toast(host, "Removed Earthroot", "info", "Undo", lambda: hit.append(2))
    assert t2.timer.interval() == 6000
    t2.button.click()
    assert hit == [2]


def test_empty_state_says_what_why_and_what_to_do(app):
    hit = []
    e = EmptyState("No flips yet", "Statistics have not been computed.", "Compute now",
                   lambda: hit.append(1))
    assert e.what.text() == "No flips yet" and not e.why.isHidden()
    e.button.click()
    assert hit == [1]
    assert EmptyState("Nothing").button is None


# -- not used by the classic interface ---------------------------------------------------
# N-04 (UX-015) is the first PR that uses the library in the classic pages: only
# DraftGuard (refreshes keep what is typed) and, on Settings, the Notice that says
# a value changed outside. Any other use comes with its own PR: N-10 (PO
# decision of 23-12) the Notice of the D-04 band, shown by both windows (d04.py).
CLASSIC_USES = {"d04.py": "from .ui.notice import Notice",
                "page_settings.py": "from .ui.draft import FIELD_TYPES, DraftGuard\n"
                                    "from .ui.notice import Notice",
                "page_item.py": "from .ui.draft import DraftGuard"}


# The new interface's own modules (UX N-10 and later): not classic pages.
NEW_INTERFACE = {"shell.py", "page_status.py", "page_today.py"}


def test_no_classic_page_uses_the_library_yet():
    gui = UI_DIR.parent
    for path in gui.glob("*.py"):
        if path.name in NEW_INTERFACE:
            continue
        text = path.read_text("utf-8")
        allowed = CLASSIC_USES.get(path.name)
        if allowed is not None:
            assert allowed in text, path
            text = text.replace(allowed, "")
        assert not re.search(r"from \.ui\b|gui\.ui\b|from \. import ui", text), path
