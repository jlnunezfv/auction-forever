"""The recommendation journal (rec_journal, T3) of the window's exports
(docs/audit/rec-journal/REC_JOURNAL.md).

Every export of the window (Send, the list synchronisation, the last export
when the app quits) reads the database on a read-only connection; before this
fix the journal's write failed there ("attempt to write a readonly database")
and no window export ever recorded a row. Fictitious data only.
"""

from __future__ import annotations

import sqlite3
from types import SimpleNamespace as NS

import pytest

from auction_forever import broker_export as be, dbfiles, listsync
from auction_forever.history import HistoryDB

from test_integrity_app import settings_stub, shared_stub

REGION, HOME = "eu", "pve_horde"
NOW = 1_797_700_000
AT = NOW - 3600   # the data time of the statistics
LAYOUTS = {"split": True, "stats_only": "stats", "unsplit": False}


def build(tmp_path, layout: str = "split"):
    db = HistoryDB(tmp_path / "history.db", split_new=LAYOUTS[layout])
    c = db.conn
    rows = [  # item, rec_price, rec_prob_8h, my_listed_units, flip_ok
        (2589, 990, 0.8, 3, 0),     # listed: journalled
        (2592, 450, 0.5, 0, 1),     # may flip: journalled
        (2770, 120, 0.9, 0, 0),     # not followed: not journalled
    ]
    for item, rec, prob, listed, flip in rows:
        c.execute("INSERT INTO item_kpis (region, scope, item_id, suffix, computed_at,"
                  " window_hours, price_2h_80, price_8h_80, price_24h_80, floor_price, p50,"
                  " max_price, grade, velocity_per_hour, stack_size, min_price_now, rec_price,"
                  " rec_prob_8h, my_listed_units, flip_ok) VALUES"
                  " (?, ?, ?, '', ?, 336, 1200, 1000, 900, 800, 1000, 1500, 'A', 2.5, 20, 950,"
                  " ?, ?, ?, ?)", (REGION, HOME, item, AT, rec, prob, listed, flip))
    c.commit()
    addons = tmp_path / "_forever_" / "Interface" / "AddOns"
    addons.mkdir(parents=True)
    env = NS(db=db, conn=c, path=db.path, folder=addons / be.DATA_ADDON, root=tmp_path)
    return env


@pytest.fixture(params=list(LAYOUTS))
def env(request, tmp_path):
    e = build(tmp_path, request.param)
    e.layout = request.param
    yield e
    e.db.close()


def journal(env) -> list:
    conn = dbfiles.connect_ro(env.path)
    try:
        return conn.execute("SELECT market, at, item_id, rec_price, rec_prob_8h, flip_ok"
                            " FROM rec_journal ORDER BY item_id").fetchall()
    finally:
        conn.close()


def window_export(env, **kw):
    """What every export of the window does in its thread (Settings
    _export_job; listexport.work_for after UX N-06): a read-only connection."""
    conn = dbfiles.connect_ro(env.path, timeout=30)
    try:
        return be.export(conn, REGION, env.folder, HOME, now=NOW, **kw)
    finally:
        conn.close()


EXPECTED = [(HOME, AT, 2589, 990, 0.8, 0), (HOME, AT, 2592, 450, 0.5, 1)]


def test_window_export_records_the_journal(env, caplog):
    if env.layout == "split":
        assert dbfiles.attached(env.conn, "addon")   # rec_journal is in addon.db
    result = window_export(env)
    assert (env.folder / "Data.lua").exists()
    assert journal(env) == EXPECTED
    assert (result.journal_rows, result.journal_error) == (2, "")
    assert "readonly" not in caplog.text
    assert "recommendation journal" not in result.text()


def test_the_same_data_time_is_recorded_once(env):
    assert window_export(env).journal_rows == 2
    assert window_export(env).journal_rows == 0           # Send again
    assert be.export(env.conn, REGION, env.folder, HOME, now=NOW).journal_rows == 0  # statistics
    assert journal(env) == EXPECTED
    # an item that enters the set later, with the same statistics, is added alone
    env.conn.execute("UPDATE item_kpis SET my_listed_units = 1 WHERE item_id = 2770")
    env.conn.commit()
    assert window_export(env).journal_rows == 1
    assert len(journal(env)) == 3


def test_data_lua_is_byte_identical(env, monkeypatch):
    window_export(env)
    with_journal = (env.folder / "Data.lua").read_bytes()
    be.export(env.conn, REGION, env.folder, HOME, now=NOW)        # read-write connection
    assert (env.folder / "Data.lua").read_bytes() == with_journal
    monkeypatch.setattr(be, "JOURNAL", False)
    result = window_export(env)
    assert (env.folder / "Data.lua").read_bytes() == with_journal
    assert result.journal_rows is None and result.journal_error == ""


def test_a_journal_failure_never_fails_the_export(env, monkeypatch, caplog):
    def locked(*_a, **_k):
        raise sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(be, "_write_journal", locked)
    result = window_export(env)
    assert (env.folder / "Data.lua").exists() and result.items == 3
    assert result.journal_rows is None and result.journal_error == "database is locked"
    assert "Data.lua was written; the recommendation journal could not be recorded" in caplog.text
    assert "the recommendation journal was not recorded: database is locked" in result.text()
    be.save_status(env.root, result)
    info = be.load_status(env.root)
    assert info["error"] == "" and info["journal_error"] == "database is locked"
    assert info["generated_at"] == result.generated_at        # the prices did reach the addon
    assert "journal was not recorded" in be.status_text(info)
    assert journal(env) == []
    # the next export of the same data time records it
    monkeypatch.undo()
    result = window_export(env)
    assert result.journal_rows == 2 and journal(env) == EXPECTED
    be.save_status(env.root, result)
    assert "journal was not recorded" not in be.status_text(be.load_status(env.root))


def test_a_journal_read_failure_never_fails_the_export(env, monkeypatch):
    def broken(*_a, **_k):
        raise sqlite3.OperationalError("no such table: my_posts")
    monkeypatch.setattr(be, "journal_rows", broken)
    result = window_export(env)
    assert (env.folder / "Data.lua").exists()
    assert result.journal_error == "no such table: my_posts" and journal(env) == []


def test_the_journal_waits_only_briefly_for_a_busy_database(tmp_path, monkeypatch):
    """Another process holds the journal's file while the window exports: the
    export is written, the journal is not (and the next export records it)."""
    env = build(tmp_path, "split")
    monkeypatch.setattr(be, "JOURNAL_WAIT_SECONDS", 0.2)
    blocker = sqlite3.connect(dbfiles.part_path(env.path, "addon"), isolation_level=None)
    real = be.synchealth.record_publication

    def publish_then_block(*a, **k):   # after the file and its guard, before the journal
        out = real(*a, **k)
        blocker.execute("BEGIN IMMEDIATE")
        return out
    monkeypatch.setattr(be.synchealth, "record_publication", publish_then_block)
    result = window_export(env)
    blocker.execute("ROLLBACK")
    monkeypatch.setattr(be.synchealth, "record_publication", real)
    assert (env.folder / "Data.lua").exists() and "locked" in result.journal_error
    assert journal(env) == []
    assert window_export(env).journal_rows == 2
    blocker.close()
    env.db.close()


def test_nothing_is_journalled_for_a_file_left_out(env, monkeypatch):
    # a newer Data.lua is there (settings older than the last written): StaleExport
    monkeypatch.setattr(be, "JOURNAL", False)
    window_export(env, settings_rev=5)
    monkeypatch.setattr(be, "JOURNAL", True)
    with pytest.raises(listsync.StaleExport):
        window_export(env, settings_rev=1)
    assert journal(env) == []
    # a folder that cannot be used, or no statistics: nothing is written
    with pytest.raises(be.ExportError):
        be.export(dbfiles.connect_ro(env.path), REGION, env.folder.parent / be.ADDON, HOME,
                  now=NOW)
    env.conn.execute("DELETE FROM item_kpis")
    env.conn.commit()
    with pytest.raises(be.ExportError):
        window_export(env)
    assert journal(env) == []


def test_journal_off_records_nothing(env, monkeypatch):
    monkeypatch.setattr(be, "JOURNAL", False)
    window_export(env)
    assert journal(env) == []


# -- every kind of export ---------------------------------------------------------
@pytest.fixture
def split_env(tmp_path):
    e = build(tmp_path, "split")
    yield e
    e.db.close()


def test_manual_send_records_the_journal(split_env):
    sends: list = []
    got: list = []
    settings_stub(split_env, sends).send_broker_prices(lambda *r: got.append(r))
    assert got and got[0][0] is True and got[0][2] == listsync.WRITTEN
    assert len(journal(split_env)) == 2
    info = be.load_status(split_env.root)
    assert info["journal_rows"] == 2 and info["journal_error"] == ""


def test_quit_export_records_the_journal(split_env):
    ok, _text, kind = settings_stub(split_env, []).export_now()
    assert ok and kind == listsync.WRITTEN
    assert len(journal(split_env)) == 2


def test_quit_export_waits_only_briefly_for_the_journal(split_env, monkeypatch, caplog):
    """Review 1 of #181: the export at quit runs on the window's thread, so a
    busy addon.db holds it at most JOURNAL_WAIT_AT_QUIT_SECONDS (not the
    JOURNAL_WAIT_SECONDS of the other exports); the miss is logged, Data.lua
    is written, and the next export of the same data time records it."""
    import time
    assert be.JOURNAL_WAIT_AT_QUIT_SECONDS < be.JOURNAL_WAIT_SECONDS
    monkeypatch.setattr(be, "JOURNAL_WAIT_AT_QUIT_SECONDS", 0.3)
    monkeypatch.setattr(be, "JOURNAL_WAIT_SECONDS", 30)   # would show as a long freeze
    blocker = sqlite3.connect(dbfiles.part_path(split_env.path, "addon"), isolation_level=None)
    real = be.synchealth.record_publication

    def publish_then_block(*a, **k):   # after the file and its guard, before the journal
        out = real(*a, **k)
        if not blocker.in_transaction:
            blocker.execute("BEGIN IMMEDIATE")
        return out
    monkeypatch.setattr(be.synchealth, "record_publication", publish_then_block)
    page = settings_stub(split_env, [])
    began = time.monotonic()
    ok, text, kind = page.export_now()
    took = time.monotonic() - began
    blocker.execute("ROLLBACK")
    monkeypatch.setattr(be.synchealth, "record_publication", real)
    assert ok and kind == listsync.WRITTEN and (split_env.folder / "Data.lua").exists()
    assert took < 5, took
    assert "journal was not recorded" in text and journal(split_env) == []
    assert "waited at most 0.3 s" in caplog.text
    assert "The next export of the same data time records it" in caplog.text
    assert be.load_status(split_env.root)["journal_error"]
    blocker.close()
    ok, _text, _kind = page.export_now()
    assert ok and len(journal(split_env)) == 2


def test_a_journal_bug_is_logged_with_its_traceback(env, monkeypatch, caplog):
    """Review 1 of #181: an error that is not of the database or the disk is
    a bug: logged with its traceback, the export still succeeds."""
    def bug(*_a, **_k):
        raise TypeError("unexpected argument")
    monkeypatch.setattr(be, "_write_journal", bug)
    result = window_export(env)
    assert (env.folder / "Data.lua").exists() and result.journal_error == "unexpected argument"
    assert any(r.exc_info and r.exc_info[0] is TypeError for r in caplog.records)
    monkeypatch.undo()
    monkeypatch.setattr(be, "journal_rows", bug)
    caplog.clear()
    result = window_export(env)
    assert (env.folder / "Data.lua").exists() and result.journal_error == "unexpected argument"
    assert any(r.exc_info and r.exc_info[0] is TypeError for r in caplog.records)
    assert journal(env) == []


def test_the_methodology_names_the_journal_waits():
    from auction_forever import methodology
    text = methodology.html()
    assert f"at most {be.JOURNAL_WAIT_SECONDS:g} seconds for a busy database" in text
    assert f"({be.JOURNAL_WAIT_AT_QUIT_SECONDS:g} second for the last export when" in text


def test_list_sync_export_records_the_journal(split_env):
    sends: list = []
    sh = shared_stub(split_env, sends)
    sh.sync.request()
    assert sends and (split_env.folder / "Data.lua").exists()
    assert len(journal(split_env)) == 2


def test_export_after_download_records_the_journal(split_env):
    from auction_forever.config import Config
    cfg = Config(region=REGION, wow_addons_path=str(split_env.folder.parent))
    result = be.export_after_download(split_env.conn, cfg, None, split_env.root)
    assert result is not None and result.journal_rows == 2
    assert be.load_status(split_env.root)["journal_rows"] == 2
    assert len(journal(split_env)) == 2


def test_preview_writes_no_journal(split_env, monkeypatch):
    """UX N-05 (integration branch): in preview no Data.lua is written, so no
    advice reached the addon and no journal row is recorded, not even in the
    copy's database. Skipped where there is no preview mode (main)."""
    preview = pytest.importorskip("auction_forever.preview")
    monkeypatch.setattr(preview, "active", lambda: True)
    with pytest.raises(be.ExportError):
        window_export(split_env)
    with pytest.raises(be.ExportError):
        be.export(split_env.conn, REGION, split_env.folder, HOME, now=NOW)
    assert journal(split_env) == [] and not (split_env.folder / "Data.lua").exists()
