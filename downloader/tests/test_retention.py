"""Archive instead of delete (PO decision 20-12, "Archivar en vez de borrar"): raw downloads
older than keep_snapshots_days and the raw files of deleted downloads are moved to the
verified archive with a manifest; a file the archive cannot take stays in place."""

import gzip
import json
from datetime import datetime, timedelta, timezone

import pytest
from test_homehouse import _fixture

from auction_forever import archive, storage
from auction_forever.config import Config
from auction_forever.history import HistoryDB

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)   # 2026-12-04 is 6 days old


def _setup(tmp_path):
    db_path, raw = _fixture(tmp_path)          # snapshots/eu/2026-12-04, houses 110..120
    for h in (110, 113, 114, 120):
        (raw / f"0542_house_{h}.json.gz").write_bytes(f"house {h} ".encode() * 10)
    recent = tmp_path / "snapshots" / "eu" / "2026-12-08"
    recent.mkdir(parents=True)
    (recent / "0100_house_114.json.gz").write_bytes(b"recent")
    return db_path, raw, recent, tmp_path / "archive" / "market-data"


def _houses(db_path):
    db = HistoryDB(db_path)
    try:
        return archive.house_markets(db.conn)
    finally:
        db.close()


def _prune(tmp_path, db_path, root, days=3, now=NOW, **kw):
    db = HistoryDB(db_path) if db_path else None
    try:
        return storage.prune_snapshots(tmp_path, days, now, root, db.conn if db else None,
                                       **kw)
    finally:
        if db:
            db.close()


def _originals(raw):
    return sorted(p.name for p in raw.iterdir()) if raw.exists() else []


def test_prune_archives_every_house_instead_of_deleting(tmp_path):
    db_path, raw, recent, root = _setup(tmp_path)
    data = {p.name: p.read_bytes() for p in raw.iterdir()}
    result = _prune(tmp_path, db_path, root)
    assert result.archived == 4 and not result.kept and not result.problem
    # originals gone, the empty day folder removed (os.rmdir), the recent one untouched
    assert not raw.exists() and result.removed_dirs == 1
    assert (recent / "0100_house_114.json.gz").read_bytes() == b"recent"
    for name, content in data.items():
        assert (root / "snapshots" / "eu" / "2026-12-04" / name).read_bytes() == content
    records = {r["house_id"]: r for r in archive.read_manifest(root)}
    assert set(records) == {110, 113, 114, 120}      # every house, not only the others
    assert records[114]["restore_to"] == "snapshots/eu/2026-12-04/0542_house_114.json.gz"
    assert records[114]["faction"] == "horde" and records[114]["market"].endswith("_horde")
    assert records[110]["market"].endswith("_alliance")
    assert "Archive raw downloads after" in records[110]["reason"]
    assert (root / archive.README).exists()
    assert archive.verify(root).clean
    status = archive.read_status(tmp_path)["retention"]
    assert status["archived"] == 4 and status["keep_days"] == 3
    assert "Automatic archiving" in archive.status_text(tmp_path)


def test_a_day_folder_with_other_files_is_not_removed(tmp_path):
    db_path, raw, _recent, root = _setup(tmp_path)
    (raw / "notes.txt").write_text("mine")
    (raw / "0600_house_114.json.gz.tmp").write_bytes(b"being written")
    (raw / ".0600_house_113.json.gz.part").write_bytes(b"part")
    result = _prune(tmp_path, db_path, root)
    assert result.archived == 4 and result.removed_dirs == 0
    assert _originals(raw) == [".0600_house_113.json.gz.part", "0600_house_114.json.gz.tmp",
                               "notes.txt"]
    assert not list((root / "snapshots").rglob("*.tmp"))


def test_today_and_recent_folders_are_never_touched(tmp_path):
    today = tmp_path / "snapshots" / "eu" / NOW.strftime("%Y-%m-%d")
    today.mkdir(parents=True)
    (today / "0100_house_114.json.gz").write_bytes(b"a")
    (today / "1100_house_114.json.gz.tmp").write_bytes(b"b")
    for days in (1, 3, 30):
        items, dirs = archive.retention_candidates(tmp_path, days, NOW)
        assert not items and today not in dirs
    root = tmp_path / "archive" / "market-data"
    _prune(tmp_path, None, root, days=1)
    assert sorted(p.name for p in today.iterdir()) == ["0100_house_114.json.gz",
                                                       "1100_house_114.json.gz.tmp"]
    assert not (root / "snapshots").exists()


def test_keep_zero_keeps_everything(tmp_path):
    db_path, raw, recent, root = _setup(tmp_path)
    assert _prune(tmp_path, db_path, root, days=0) is None
    assert len(_originals(raw)) == 4 and len(_originals(recent)) == 1
    assert not root.exists() and not (tmp_path / archive.STATUS).exists()


def test_invalid_archive_folder_keeps_the_originals(tmp_path):
    db_path, raw, _recent, _root = _setup(tmp_path)
    for bad in (tmp_path, tmp_path / "snapshots" / "x"):     # the data folder, inside it
        result = _prune(tmp_path, db_path, bad)
        assert result.moved == 0 and result.problem and result.left_in_place == 4
        assert len(_originals(raw)) == 4
    status = archive.read_status(tmp_path)["retention"]
    assert status["problem"] and "nothing was deleted" in status["text"]


def test_no_space_keeps_the_originals(tmp_path, monkeypatch):
    db_path, raw, _recent, root = _setup(tmp_path)
    monkeypatch.setattr(archive, "free_bytes", lambda _folder: 1000)
    result = _prune(tmp_path, db_path, root)
    assert result.moved == 0 and "not enough free space" in result.stopped
    assert len(_originals(raw)) == 4
    assert not list((root / "snapshots").rglob("*.json.gz")) if root.exists() else True
    assert "not enough free space" in archive.status_text(tmp_path)


def test_copy_error_keeps_the_original(tmp_path, monkeypatch):
    db_path, raw, _recent, root = _setup(tmp_path)
    data = (raw / "0542_house_113.json.gz").read_bytes()
    real = archive._copy_verified

    def broken(source, target, sha):
        if "113" in source.name:
            raise OSError(5, "Input/output error")
        return real(source, target, sha)

    monkeypatch.setattr(archive, "_copy_verified", broken)
    result = _prune(tmp_path, db_path, root)
    assert result.archived == 3 and len(result.kept) == 1
    assert "copy failed" in result.kept[0].message
    assert _originals(raw) == ["0542_house_113.json.gz"]
    assert (raw / "0542_house_113.json.gz").read_bytes() == data
    assert result.removed_dirs == 0
    # the next run, without the problem, leaves it for a day (failures never hold the
    # front of the queue), then moves it and removes the folder
    monkeypatch.undo()
    soon = _prune(tmp_path, db_path, root, now=NOW + timedelta(hours=1))
    assert soon.archived == 0 and soon.waiting_retry == 1 and raw.exists()
    again = _prune(tmp_path, db_path, root, now=NOW + timedelta(hours=25))
    assert again.archived == 1 and not raw.exists()
    assert archive.read_status(tmp_path)["retention"]["failed_at"] == {}


def test_an_unexpected_error_never_deletes_or_fails_the_download(tmp_path, monkeypatch):
    db_path, raw, _recent, root = _setup(tmp_path)

    def boom(*_a, **_k):
        raise RuntimeError("bug")

    monkeypatch.setattr(archive, "archive_file", boom)
    assert _prune(tmp_path, db_path, root) is None
    assert len(_originals(raw)) == 4


def test_per_run_file_cap_continues_next_run(tmp_path):
    db_path, raw, _recent, root = _setup(tmp_path)
    first = _prune(tmp_path, db_path, root, max_files=3)
    assert first.archived == 3 and first.remaining == 1 and first.removed_dirs == 0
    assert "after the next download" in first.text()
    # oldest first: by time, then house
    assert _originals(raw) == ["0542_house_120.json.gz"]
    second = _prune(tmp_path, db_path, root, max_files=3)
    assert second.archived == 1 and second.remaining == 0 and not raw.exists()
    assert len(archive.read_manifest(root)) == 4


def test_per_run_time_cap_moves_at_least_one_file(tmp_path):
    db_path, raw, _recent, root = _setup(tmp_path)
    ticks = iter(range(0, 10_000, 100))
    runs = 0
    while raw.exists():
        result = _prune(tmp_path, db_path, root, max_seconds=50,
                        clock=lambda: next(ticks))
        assert result.archived == 1
        runs += 1
    assert runs == 4


def test_the_archive_in_use_by_another_run_moves_nothing(tmp_path):
    db_path, raw, _recent, root = _setup(tmp_path)
    with archive.archive_lock(root):
        result = _prune(tmp_path, db_path, root)
        assert result.moved == 0 and "in use" in result.problem
        assert len(_originals(raw)) == 4
        # the manual actions wait, then give up without moving anything
        preview = archive.preview_archive(db_path, "eu", {"horde": 114}, root)
        refused = archive.archive_market_data(db_path, preview, {"horde": 114},
                                              confirmed=True, lock_wait=0)
        assert "in use" in refused.refused and len(_originals(raw)) == 4
    assert _prune(tmp_path, db_path, root).archived == 4   # released: the next run moves them


def test_the_lock_waits_then_gives_up(tmp_path):
    root = tmp_path / "a"
    slept = []
    with archive.archive_lock(root):
        with pytest.raises(archive.ArchiveBusy):
            with archive.archive_lock(root, wait=0.5, sleep=slept.append):
                pass
    assert slept
    with archive.archive_lock(root, wait=0):
        pass


def test_without_the_database_the_market_is_unknown(tmp_path):
    _db, raw, _recent, root = _setup(tmp_path)
    result = _prune(tmp_path, None, root)
    assert result.archived == 4
    records = archive.read_manifest(root)
    assert {r["market"] for r in records} == {archive.UNKNOWN_MARKET}
    assert {r["natural_market"] for r in records} == {archive.UNKNOWN_MARKET}
    # an unreadable database is the same, it never fails the archive
    assert archive.house_markets(object()) == {}


def test_restore_round_trip_of_a_pruned_file(tmp_path):
    db_path, raw, _recent, root = _setup(tmp_path)
    data = {p.name: p.read_bytes() for p in raw.iterdir()}
    _prune(tmp_path, db_path, root)
    assert not raw.exists()
    restored = archive.restore(root, tmp_path, {"region": "eu", "house_id": 113})
    assert len(restored.restored) == 1 and not restored.refused
    assert (raw / "0542_house_113.json.gz").read_bytes() == data["0542_house_113.json.gz"]
    # restored files are left alone for RESTORED_GRACE_DAYS (a restore is never undone by
    # the next download), then moved back without copying them twice
    when = datetime.fromisoformat(
        archive.read_restored(tmp_path)["snapshots/eu/2026-12-04/0542_house_113.json.gz"])
    soon = _prune(tmp_path, db_path, root, now=when + timedelta(hours=1))
    assert soon.restored_kept == 1 and (raw / "0542_house_113.json.gz").exists()
    assert "restored from the archive" in soon.text()
    later = when + timedelta(days=archive.RESTORED_GRACE_DAYS, hours=1)
    again = _prune(tmp_path, db_path, root, now=later)
    assert again.duplicates == 1 and again.archived == 0 and not raw.exists()
    assert archive.verify(root).clean


def test_delete_downloads_archives_raw_files_and_removes_rows(tmp_path):
    from auction_forever.history import raw_file
    from auction_forever.scheduler import Scheduler

    db_path, raw, _recent, root = _setup(tmp_path)
    db = HistoryDB(db_path)
    rows = db.conn.execute("SELECT id, region, house_id, taken_at FROM snapshots"
                           " WHERE house_id = 114").fetchall()
    db.close()
    assert rows
    sid, region, house_id, taken_at = rows[0]
    path = raw_file(tmp_path, region, house_id, taken_at)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"deleted download")
    scans, files = Scheduler(lambda: None, 15).delete_downloads(
        db_path, [sid], tmp_path, archive_root=root)
    assert scans == 1 and files.archived == 1 and not files.kept
    assert not path.exists()
    db = HistoryDB(db_path)
    assert db.conn.execute("SELECT COUNT(*) FROM snapshots WHERE id = ?", (sid,)).fetchone()[0] == 0
    db.close()
    record = next(r for r in archive.read_manifest(root)
                  if r["restore_to"] == path.relative_to(tmp_path).as_posix())
    assert record["house_id"] == 114 and record["market"].endswith("_horde")
    assert "deleted" in record["reason"]
    assert (root / record["file"]).read_bytes() == b"deleted download"


def test_download_moves_old_raw_files_to_the_configured_archive(tmp_path):
    """The end of a real download: the old day folder goes to the archive, the new
    download stays."""
    from test_downloader import FakeClient

    from auction_forever.downloader import Downloader

    data = tmp_path / "data"
    old = data / "snapshots" / "eu" / "2020-01-01"
    old.mkdir(parents=True)
    with gzip.open(old / "0100_house_110.json.gz", "wt") as fh:
        fh.write(json.dumps({"auctions": []}))
    elsewhere = tmp_path / "elsewhere"
    cfg = Config(client_id="a", client_secret="b", data_dir=str(data),
                 archive_dir=str(elsewhere),
                 factions={"alliance": True, "horde": False, "neutral": True})
    downloader = Downloader(cfg, client=FakeClient())
    try:
        result = downloader.run_once()
    finally:
        downloader.close()
    assert result.houses_saved
    assert not old.exists()
    assert (elsewhere / "snapshots" / "eu" / "2020-01-01" / "0100_house_110.json.gz").exists()
    left = list((data / "snapshots" / "eu").rglob("*.json.gz"))
    assert len(left) == 2   # this download's files, in today's folder
    record = archive.read_manifest(elsewhere)[0]
    assert record["house_id"] == 110 and record["market"] != archive.UNKNOWN_MARKET
    assert archive.read_status(data)["retention"]["archived"] == 1
