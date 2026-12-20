"""Archive of historical market data (archive.py, PO decision 20-12, action B): the raw
downloads of the other houses are moved to an archive with a manifest, never lost."""

import errno
import hashlib
import json
from datetime import datetime, timedelta, timezone

import pytest
from test_homehouse import T0, _fixture, _stored

from auction_forever import archive

CHOICE = {"alliance": 0, "horde": 114, "neutral": 0}
NOW = T0 + timedelta(hours=1)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _setup(tmp_path):
    db_path, raw = _fixture(tmp_path)
    # different content per file, to check the sha256 of each
    for h in (110, 113, 114, 120):
        (raw / f"0542_house_{h}.json.gz").write_bytes(f"house {h} ".encode() * 10)
    root = tmp_path / "archive" / "market-data"
    return db_path, raw, root


def _preview(db_path, root, days=0, now=NOW, choice=CHOICE):
    return archive.preview_archive(db_path, "eu", choice, root, days, now)


def _run(db_path, root, **kw):
    preview = _preview(db_path, root)
    return preview, archive.archive_market_data(db_path, preview, CHOICE, confirmed=True, **kw)


def test_archive_folder_setting():
    assert archive.archive_folder(archive.Path("/d")) == archive.Path("/d/archive/market-data")
    # an absolute folder of this system ("/x/y" on Linux, "<drive>:\\x\\y" on Windows,
    # where "/x/y" has no drive and is not absolute)
    absolute = archive.Path(archive.Path.cwd().anchor) / "x" / "y"
    assert archive.archive_folder(archive.Path("/d"), str(absolute)) == absolute


def test_preview_lists_exactly_the_other_houses_files(tmp_path):
    db_path, raw, root = _setup(tmp_path)
    (raw / "0542_house_113.json.gz.tmp").write_bytes(b"half")    # a download being saved
    (raw / "notes.txt").write_text("x")
    old = raw.parent / "2026-11-01"
    old.mkdir()
    (old / "2310_house_120.json.gz").write_bytes(b"old 120")
    (old / "2310_house_114.json.gz").write_bytes(b"old 114")     # yours: never listed
    preview = _preview(db_path, root)
    assert preview.house_ids == [113, 120]
    assert preview.home == {"horde": 114}
    assert [f.rel for f in preview.files] == [
        "snapshots/eu/2026-11-01/2310_house_120.json.gz",
        "snapshots/eu/2026-12-04/0542_house_113.json.gz",
        "snapshots/eu/2026-12-04/0542_house_120.json.gz"]
    assert preview.total_bytes == 7 + 100 + 100
    assert preview.per_house() == {113: (1, 100), 120: (2, 107)}
    f = preview.files[1]
    assert (f.region, f.house_id, f.faction, f.market, f.day, f.time) == \
        ("eu", 113, "horde", "other_horde", "2026-12-04", "05:42")
    assert preview.free > 0 and preview.needed >= archive.RESERVE_BYTES
    text = preview.text()
    for words in ("3 file(s)", "House 113 (Other Horde): 1 file(s)", "House 120",
                  "2026-11-01 23:10 to 2026-12-04 05:42 UTC", str(root), "Free space there",
                  "database is not changed", "Horde 114"):
        assert words in text, words
    # only older than 10 days
    older = _preview(db_path, root, days=10)
    assert [f.rel for f in older.files] == ["snapshots/eu/2026-11-01/2310_house_120.json.gz"]
    assert "older than 10 day(s)" in older.text()


def test_automatic_detection_alone_selects_nothing(tmp_path):
    db_path, _raw, root = _setup(tmp_path)
    preview = _preview(db_path, root, choice={"horde": 0})
    assert preview.empty and preview.automatic == {"horde": 114}
    assert "Nothing to archive" in preview.text()
    result = archive.archive_market_data(db_path, preview, {"horde": 0}, confirmed=True)
    assert result.refused and not root.exists()


def test_archive_moves_files_with_a_manifest_and_leaves_the_database(tmp_path):
    db_path, raw, root = _setup(tmp_path)
    before = _stored(tmp_path, db_path)
    content = {h: (raw / f"0542_house_{h}.json.gz").read_bytes() for h in (113, 120)}
    preview, result = _run(db_path, root)
    assert (result.archived, result.duplicates, result.kept, result.refused) == (2, 0, [], "")
    assert "Archived 2 raw download(s)" in result.text() and "database was not changed" \
        in result.text()
    # originals gone, yours and the alliance house untouched
    assert sorted(p.name for p in raw.iterdir()) == ["0542_house_110.json.gz",
                                                     "0542_house_114.json.gz"]
    for h in (113, 120):
        copy = root / "snapshots" / "eu" / "2026-12-04" / f"0542_house_{h}.json.gz"
        assert copy.read_bytes() == content[h]
    assert not list(root.rglob("*.part"))
    records = archive.read_manifest(root)
    assert len(records) == 2
    r = records[0]
    assert r["file"] == r["restore_to"] == "snapshots/eu/2026-12-04/0542_house_113.json.gz"
    assert r["sha256"] == _sha(content[113]) and r["bytes"] == len(content[113])
    assert (r["region"], r["market"], r["natural_market"], r["faction"], r["house_id"],
            r["date"], r["time"]) == ("eu", "other_horde", "pve_horde", "horde", 113,
                                      "2026-12-04", "05:42")
    assert r["source"] == str(raw / "0542_house_113.json.gz")
    assert datetime.fromisoformat(r["archived_at"]).tzinfo is not None
    assert r["archive_root"] == str(root) and r["v"] == archive.MANIFEST_VERSION
    readme = (root / "README.txt").read_text()
    assert "How to recover" in readme and "snapshots/<region>/<YYYY-MM-DD>/" in readme
    # the database is not changed by this action
    rows_after, _files = _stored(tmp_path, db_path)
    assert rows_after == before[0]
    # done: the next preview is empty
    assert _preview(db_path, root).empty


def test_not_confirmed_or_changed_scope_moves_nothing(tmp_path):
    db_path, raw, root = _setup(tmp_path)
    preview = _preview(db_path, root)
    assert archive.archive_market_data(db_path, preview, CHOICE).refused
    assert not root.exists()
    (raw / "0600_house_113.json.gz").write_bytes(b"new")
    result = archive.archive_market_data(db_path, preview, CHOICE, confirmed=True)
    assert "changed since the preview" in result.refused
    assert not root.exists() and len(list(raw.iterdir())) == 5
    other = archive.archive_market_data(db_path, _preview(db_path, root), {"horde": 120},
                                        confirmed=True)
    assert "changed since the preview" in other.refused


def test_the_archive_folder_cannot_be_inside_the_raw_downloads(tmp_path):
    db_path, raw, _root = _setup(tmp_path)
    root = tmp_path / "snapshots" / "archive"
    result = archive.archive_market_data(db_path, _preview(db_path, root), CHOICE,
                                         confirmed=True)
    assert "cannot be inside" in result.refused
    assert len(list(raw.iterdir())) == 4


def test_same_content_already_archived_is_not_copied_again(tmp_path):
    db_path, raw, root = _setup(tmp_path)
    data = (raw / "0542_house_113.json.gz").read_bytes()
    target = root / "snapshots" / "eu" / "2026-12-04" / "0542_house_113.json.gz"
    target.parent.mkdir(parents=True)
    target.write_bytes(data)
    stamp = target.stat().st_mtime_ns
    _preview_, result = _run(db_path, root)
    assert (result.archived, result.duplicates) == (1, 1)
    assert target.stat().st_mtime_ns == stamp and target.read_bytes() == data
    assert not (raw / "0542_house_113.json.gz").exists()
    records = [r for r in archive.read_manifest(root) if r["house_id"] == 113]
    assert len(records) == 1 and "not copied again" in records[0]["note"]
    assert not list(target.parent.glob("0542_house_113~*"))


def test_different_content_with_the_same_name_keeps_both(tmp_path):
    db_path, raw, root = _setup(tmp_path)
    data = (raw / "0542_house_113.json.gz").read_bytes()
    target = root / "snapshots" / "eu" / "2026-12-04" / "0542_house_113.json.gz"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"an older, different file")
    _preview_, result = _run(db_path, root)
    assert result.archived == 2
    assert target.read_bytes() == b"an older, different file"          # never replaced
    second = target.with_name(f"0542_house_113~{_sha(data)[:12]}.json.gz")
    assert second.read_bytes() == data
    record = next(r for r in archive.read_manifest(root) if r["house_id"] == 113)
    assert record["file"].endswith(second.name)
    assert record["restore_to"] == "snapshots/eu/2026-12-04/0542_house_113.json.gz"


def _kept_intact(raw, root, data):
    assert (raw / "0542_house_113.json.gz").read_bytes() == data
    assert not list(root.rglob("*.part"))
    assert not (root / "snapshots" / "eu" / "2026-12-04" / "0542_house_113.json.gz").exists()
    assert not [r for r in archive.read_manifest(root) if r["house_id"] == 113]


def test_failed_integrity_check_keeps_the_original(tmp_path, monkeypatch):
    db_path, raw, root = _setup(tmp_path)
    data = (raw / "0542_house_113.json.gz").read_bytes()
    real = archive.sha256_of

    def corrupt(path):
        if path.name.endswith(".part") and "113" in path.name:
            return "0" * 64
        return real(path)

    monkeypatch.setattr(archive, "sha256_of", corrupt)
    _preview_, result = _run(db_path, root)
    assert result.archived == 1 and len(result.kept) == 1
    assert "does not match the original" in result.kept[0].message
    _kept_intact(raw, root, data)


@pytest.mark.parametrize("problem", ["enospc", "permission", "mid-copy", "interrupt"])
def test_copy_problems_keep_the_original(tmp_path, monkeypatch, problem):
    db_path, raw, root = _setup(tmp_path)
    data = (raw / "0542_house_113.json.gz").read_bytes()
    real_open = open

    class Broken:
        def __init__(self, fh):
            self.fh = fh

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.fh.close()
            return False

        def write(self, block):
            self.fh.write(block[: len(block) // 2])   # half a file is on disk
            self.fh.flush()
            if problem == "enospc":
                raise OSError(errno.ENOSPC, "No space left on device")
            if problem == "interrupt":
                raise KeyboardInterrupt
            raise OSError(errno.EIO, "Input/output error")

    def fake_open(path, mode="r", *a, **k):
        if str(path).endswith("0542_house_113.json.gz.part") and "w" in mode:
            if problem == "permission":
                raise PermissionError(errno.EACCES, "Permission denied", str(path))
            return Broken(real_open(path, mode, *a, **k))
        return real_open(path, mode, *a, **k)

    monkeypatch.setattr(archive, "open", fake_open, raising=False)
    preview = _preview(db_path, root)
    if problem == "interrupt":
        with pytest.raises(KeyboardInterrupt):
            archive.archive_market_data(db_path, preview, CHOICE, confirmed=True)
    else:
        result = archive.archive_market_data(db_path, preview, CHOICE, confirmed=True)
        assert result.archived == 1 and len(result.kept) == 1
        assert "copy failed" in result.kept[0].message
    _kept_intact(raw, root, data)
    # a later run, without the problem, archives it
    monkeypatch.undo()
    _p, again = _run(db_path, root)
    assert again.archived + again.duplicates >= 1 and not again.kept
    assert not (raw / "0542_house_113.json.gz").exists()
    assert len(archive.read_manifest(root)) == 2


def test_free_space_refusal(tmp_path, monkeypatch):
    db_path, raw, root = _setup(tmp_path)
    monkeypatch.setattr(archive, "free_bytes", lambda _folder: 1000)
    preview = _preview(db_path, root)
    assert not preview.enough_space and "NOT ENOUGH" in preview.text()
    result = archive.archive_market_data(db_path, preview, CHOICE, confirmed=True)
    assert "not enough free space" in result.refused
    assert len(list(raw.iterdir())) == 4 and not root.exists()


def test_running_out_of_space_midway_stops_and_keeps_the_rest(tmp_path, monkeypatch):
    db_path, raw, root = _setup(tmp_path)
    preview = _preview(db_path, root)
    calls = []

    def space(_folder):
        calls.append(1)
        return 10 ** 12 if len(calls) <= 2 else 0   # the re-check and the first file

    monkeypatch.setattr(archive, "free_bytes", space)
    result = archive.archive_market_data(db_path, preview, CHOICE, confirmed=True)
    assert result.archived == 1 and "not enough free space" in result.stopped
    assert (raw / "0542_house_120.json.gz").exists()
    assert len(archive.read_manifest(root)) == 1
    assert "run it again" in result.text()


def test_rerun_after_an_interruption_is_idempotent(tmp_path, monkeypatch):
    db_path, raw, root = _setup(tmp_path)
    # a power cut left half a copy behind, and a copy that was renamed but not recorded
    folder = root / "snapshots" / "eu" / "2026-12-04"
    folder.mkdir(parents=True)
    (folder / ".0542_house_120.json.gz.part").write_bytes(b"hal")
    (folder / "0542_house_113.json.gz").write_bytes((raw / "0542_house_113.json.gz").read_bytes())
    # and the original of 120 cannot be removed the first time
    real_unlink = archive.Path.unlink

    def no_unlink(self, *a, **k):
        if self.name == "0542_house_120.json.gz" and "snapshots/eu" in self.as_posix() \
                and root not in self.parents:
            raise PermissionError(errno.EACCES, "Permission denied")
        return real_unlink(self, *a, **k)

    monkeypatch.setattr(archive.Path, "unlink", no_unlink)
    _p, first = _run(db_path, root)
    assert first.duplicates == 1 and len(first.kept) == 1
    assert "could not be removed" in first.kept[0].message
    assert (raw / "0542_house_120.json.gz").exists()
    assert not list(root.rglob("*.part"))
    monkeypatch.undo()
    _p, second = _run(db_path, root)
    assert (second.archived, second.duplicates, second.kept) == (0, 1, [])
    assert not (raw / "0542_house_120.json.gz").exists()
    records = archive.read_manifest(root)
    assert sorted(r["house_id"] for r in records) == [113, 120]   # one record per file
    assert _preview(db_path, root).empty


def test_a_line_cut_by_a_power_cut_does_not_break_the_manifest(tmp_path):
    db_path, _raw, root = _setup(tmp_path)
    root.mkdir(parents=True)
    (root / "manifest.jsonl").write_text('{"file": "x", "sha2')
    _p, result = _run(db_path, root)
    assert result.archived == 2
    assert [r["house_id"] for r in archive.read_manifest(root)] == [113, 120]
    lines = (root / "manifest.jsonl").read_text().splitlines()
    assert len(lines) == 3 and json.loads(lines[1])["house_id"] == 113


def test_restore_round_trip(tmp_path):
    db_path, raw, root = _setup(tmp_path)
    content = {h: (raw / f"0542_house_{h}.json.gz").read_bytes() for h in (113, 120)}
    _run(db_path, root)
    result = archive.restore(root, tmp_path, {"house_id": 113})
    assert result.restored == [str(raw / "0542_house_113.json.gz")]
    assert _sha((raw / "0542_house_113.json.gz").read_bytes()) == _sha(content[113])
    assert not (raw / "0542_house_120.json.gz").exists()
    assert (root / "snapshots" / "eu" / "2026-12-04" / "0542_house_113.json.gz").exists()
    # again: already there; a different file in the way is never replaced
    (raw / "0542_house_120.json.gz").write_bytes(b"someone else's file")
    again = archive.restore(root, tmp_path)
    assert again.present == [str(raw / "0542_house_113.json.gz")]
    assert again.conflicts == [str(raw / "0542_house_120.json.gz")]
    assert (raw / "0542_house_120.json.gz").read_bytes() == b"someone else's file"
    (raw / "0542_house_120.json.gz").unlink()
    # a damaged archive file is not restored
    (root / "snapshots" / "eu" / "2026-12-04" / "0542_house_120.json.gz").write_bytes(b"bad")
    damaged = archive.restore(root, tmp_path, lambda r: r["house_id"] == 120)
    assert damaged.damaged and not (raw / "0542_house_120.json.gz").exists()
    assert "1 missing or damaged" in damaged.text()
    assert not list(tmp_path.rglob("*.part"))


def test_restore_filters_by_date_and_region(tmp_path):
    db_path, raw, root = _setup(tmp_path)
    _run(db_path, root)
    assert not archive.restore(root, tmp_path, {"region": "us"}).restored
    assert not archive.restore(root, tmp_path, {"from_date": "2026-12-05"}).restored
    done = archive.restore(root, tmp_path, {"from_date": "2026-12-04", "to_date": "2026-12-04",
                                            "house_ids": [113, 120]})
    assert len(done.restored) == 2


def test_restore_refuses_paths_outside_the_data_folder(tmp_path):
    root = tmp_path / "arch"
    root.mkdir()
    (root / "a.json.gz").write_bytes(b"a")
    (root / "manifest.jsonl").write_text(json.dumps(
        {"file": "a.json.gz", "restore_to": "../escape.json.gz", "sha256": _sha(b"a")}) + "\n")
    result = archive.restore(root, tmp_path / "data")
    assert result.damaged and not (tmp_path / "escape.json.gz").exists()


def test_cutoff_stays_the_one_of_the_preview(tmp_path):
    db_path, raw, root = _setup(tmp_path)
    preview = _preview(db_path, root, days=1, now=T0 + timedelta(hours=12))
    assert preview.empty   # 05:42 is not a day old yet at 17:42
    later = _preview(db_path, root, days=1, now=T0 + timedelta(days=2))
    assert len(later.files) == 2
    assert later.at == (T0 + timedelta(days=2)).astimezone(timezone.utc).isoformat(
        timespec="seconds")
    result = archive.archive_market_data(db_path, later, CHOICE, confirmed=True)
    assert result.archived == 2


# -- review of 20-12 (P0-1, P1-4, P1-5, P2) ---------------------------------------------------
def _left(raw):
    return sorted(p.name for p in raw.iterdir())


ALL = ["0542_house_110.json.gz", "0542_house_113.json.gz", "0542_house_114.json.gz",
       "0542_house_120.json.gz"]


def test_archive_folder_equal_to_the_data_folder_loses_nothing(tmp_path):
    """The reviewer's probe: archive folder = data folder. Before the fix the
    originals were taken for 'duplicates' of themselves and removed."""
    db_path, raw, _root = _setup(tmp_path)
    content = {p.name: p.read_bytes() for p in raw.iterdir()}
    preview = _preview(db_path, tmp_path)
    assert "data folder itself" in preview.problem and "REFUSED" in preview.text()
    result = archive.archive_market_data(db_path, preview, CHOICE, confirmed=True)
    assert "data folder itself" in result.refused and result.archived == result.duplicates == 0
    assert _left(raw) == ALL
    # the per-file defence alone (without the folder check) keeps them too
    for item in preview.files:
        outcome = archive.archive_file(item, tmp_path, {})
        assert outcome.status == "kept" and "same file" in outcome.message
    assert {p.name: p.read_bytes() for p in raw.iterdir()} == content
    assert not (tmp_path / "manifest.jsonl").exists()


def test_archive_snapshots_linked_to_the_data_snapshots_loses_nothing(tmp_path):
    """The reviewer's second probe: <archive>/snapshots is a link (Windows: junction)
    to <data>/snapshots."""
    db_path, raw, _root = _setup(tmp_path)
    root = tmp_path.parent / (tmp_path.name + "-archive")
    root.mkdir()
    (root / "snapshots").symlink_to(tmp_path / "snapshots", target_is_directory=True)
    preview = _preview(db_path, root)
    assert "link or junction" in preview.problem
    result = archive.archive_market_data(db_path, preview, CHOICE, confirmed=True)
    assert result.refused and _left(raw) == ALL
    for item in preview.files:
        assert archive.archive_file(item, root, {}).status == "kept"
    assert _left(raw) == ALL
    # the region folder linked instead of snapshots
    (root / "snapshots").unlink()
    (root / "snapshots").mkdir()
    (root / "snapshots" / "eu").symlink_to(tmp_path / "snapshots" / "eu",
                                           target_is_directory=True)
    assert "link or junction" in _preview(db_path, root).problem
    for item in preview.files:
        assert archive.archive_file(item, root, {}).status == "kept"
    assert _left(raw) == ALL


def test_archive_root_must_be_outside_the_data_folder_or_under_its_archive(tmp_path):
    data = tmp_path / "data"
    (data / "snapshots").mkdir(parents=True)
    problem = archive.archive_root_problem
    assert "contains the data folder" in problem(data, tmp_path)
    assert "cannot be inside" in problem(data, data / "other")
    assert "cannot be inside" in problem(data, data / "snapshots" / "x")
    assert problem(data, data / "archive" / "market-data") == ""
    assert problem(data, data / "archive") == ""
    assert problem(data, tmp_path / "elsewhere") == ""
    link = tmp_path / "link"
    link.symlink_to(data, target_is_directory=True)
    assert "data folder itself" in problem(data, link)


def test_a_linked_day_folder_or_file_is_not_listed(tmp_path):
    db_path, raw, root = _setup(tmp_path)
    outside = tmp_path / "outside" / "2026-12-05"
    outside.mkdir(parents=True)
    (outside / "0542_house_113.json.gz").write_bytes(b"elsewhere")
    (raw.parent / "2026-12-05").symlink_to(outside, target_is_directory=True)
    (raw / "0600_house_120.json.gz").symlink_to(outside / "0542_house_113.json.gz")
    names = [f.rel for f in _preview(db_path, root).files]
    assert names == ["snapshots/eu/2026-12-04/0542_house_113.json.gz",
                     "snapshots/eu/2026-12-04/0542_house_120.json.gz"]


def test_a_hard_link_of_the_original_in_the_archive_is_not_a_copy(tmp_path):
    db_path, raw, root = _setup(tmp_path)
    preview = _preview(db_path, root)
    item = preview.files[0]
    target = root / item.rel
    target.parent.mkdir(parents=True)
    import os
    os.link(item.path, target)
    outcome = archive.archive_file(item, root, {})
    assert outcome.status == "kept" and (raw / "0542_house_113.json.gz").exists()


def test_relative_archive_folder_is_resolved_against_the_app_folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    base = tmp_path / "app"
    got = archive.archive_folder(tmp_path / "data", "my-archive", base)
    assert got == base / "my-archive" and got.is_absolute()
    from auction_forever import config
    monkeypatch.setattr(config, "app_dir", lambda: tmp_path / "exe")
    assert archive.archive_folder(tmp_path / "data", "a") == tmp_path / "exe" / "a"
    assert archive.archive_folder(tmp_path / "data", str(tmp_path / "abs"), base) \
        == tmp_path / "abs"


def test_a_part_file_that_cannot_be_removed_does_not_fail_a_checked_copy(tmp_path, monkeypatch):
    db_path, raw, root = _setup(tmp_path)
    real = archive.Path.unlink

    def locked(self, *a, **k):
        if self.name.endswith(".part") and self.exists():
            raise PermissionError("held by an antivirus")
        return real(self, *a, **k)

    monkeypatch.setattr(archive.Path, "unlink", locked)
    _p, result = _run(db_path, root)
    assert (result.archived, result.kept) == (2, [])
    assert _left(raw) == ["0542_house_110.json.gz", "0542_house_114.json.gz"]
    monkeypatch.undo()
    leftovers = list(root.rglob("*.part"))
    assert leftovers and archive.verify(root).leftovers
    # a copy over a leftover .part that is a hard link of an archived file unlinks it
    # first: the archived file is never truncated
    day = root / "snapshots" / "eu" / "2026-12-04"
    kept = day / "0542_house_113.json.gz"
    for part in leftovers:
        part.unlink()
    import os
    os.link(kept, day / ".new.json.gz.part")
    archive._copy_verified(raw / "0542_house_110.json.gz", day / "new.json.gz",
                           archive.sha256_of(raw / "0542_house_110.json.gz"))
    assert (day / "new.json.gz").read_bytes() == (raw / "0542_house_110.json.gz").read_bytes()
    (day / "new.json.gz").unlink()
    assert archive.verify(root).ok == 2


def test_the_manifest_directory_is_fsynced_when_it_is_created(tmp_path, monkeypatch):
    db_path, _raw, root = _setup(tmp_path)
    synced = []
    real = archive._fsync_dir
    monkeypatch.setattr(archive, "_fsync_dir", lambda f: (synced.append(archive.Path(f)),
                                                         real(f)))
    _run(db_path, root)
    assert synced.count(root) >= 2   # README, the new manifest (and its backup copy)


def test_manifest_backup_recovers_a_damaged_line(tmp_path):
    db_path, raw, root = _setup(tmp_path)
    _run(db_path, root)
    assert (root / "manifest.jsonl.bak").read_bytes() == (root / "manifest.jsonl").read_bytes()
    lines = (root / "manifest.jsonl").read_text().splitlines()
    (root / "manifest.jsonl").write_text(lines[0][:20] + "\n" + lines[1] + "\n")
    assert sorted(r["house_id"] for r in archive.read_manifest(root)) == [113, 120]
    check = archive.verify(root)
    assert (check.damaged_lines, check.from_backup, check.ok) == (1, 1, 2)
    assert not check.clean and "recovered" in check.text()
    # a damaged manifest never replaces its good backup
    assert not archive.backup_manifest(root)
    assert len((root / "manifest.jsonl.bak").read_text().splitlines()) == 2
    result = archive.restore(root, tmp_path)
    assert len(result.restored) == 2 and _left(raw) == ALL


def test_verify_reports_missing_damaged_and_unrecorded_files(tmp_path):
    db_path, _raw, root = _setup(tmp_path)
    _run(db_path, root)
    day = root / "snapshots" / "eu" / "2026-12-04"
    clean = archive.verify(root)
    assert clean.clean and (clean.records, clean.ok) == (2, 2) and "in order" in clean.text()
    before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
    (day / "0542_house_113.json.gz").write_bytes(b"rotten")
    (day / "0542_house_120.json.gz").unlink()
    (day / "0700_house_200.json.gz").write_bytes(b"lost record")
    check = archive.verify(root)
    assert check.mismatched == [str(day / "0542_house_113.json.gz")]
    assert check.missing == [str(day / "0542_house_120.json.gz")]
    assert check.unrecorded == [str(day / "0700_house_200.json.gz")]
    assert "damaged" in check.text() and "Nothing was changed" in check.text()
    # read only: the manifest and its backup are as they were
    for p in (root / "manifest.jsonl", root / "manifest.jsonl.bak"):
        assert p.read_bytes() == before[p]


def test_restore_finds_archived_files_without_a_record(tmp_path):
    db_path, raw, root = _setup(tmp_path)
    content = (raw / "0542_house_113.json.gz").read_bytes()
    _run(db_path, root)
    (root / "manifest.jsonl").unlink()
    (root / "manifest.jsonl.bak").unlink()
    preview = archive.preview_restore(root, tmp_path, {"region": "eu", "house_ids": [113]})
    assert preview.to_restore == [str(raw / "0542_house_113.json.gz")]
    assert "no manifest record" in preview.text()
    result = archive.restore(root, tmp_path, {"region": "eu", "house_ids": [113]},
                             expected=preview.to_restore)
    assert result.restored == preview.to_restore
    assert (raw / "0542_house_113.json.gz").read_bytes() == content


def test_restore_refuses_a_changed_scope_and_absolute_paths(tmp_path):
    db_path, raw, root = _setup(tmp_path)
    _run(db_path, root)
    preview = archive.preview_restore(root, tmp_path)
    assert len(preview.to_restore) == 2 and "Files to copy back" in preview.text()
    (raw / "0542_house_113.json.gz").write_bytes(b"put back by hand")
    result = archive.restore(root, tmp_path, expected=preview.to_restore)
    assert "changed since the preview" in result.text()
    assert not (raw / "0542_house_120.json.gz").exists()
    # a manifest record with an absolute 'file' never reads outside the archive
    secret = tmp_path / "secret.json.gz"
    secret.write_bytes(b"s")
    other = tmp_path / "arch2"
    other.mkdir()
    (other / "manifest.jsonl").write_text(json.dumps(
        {"file": str(secret), "restore_to": "snapshots/eu/2026-12-04/x.json.gz",
         "sha256": _sha(b"s")}) + "\n")
    bad = archive.restore(other, tmp_path)
    assert bad.damaged and not bad.restored
    assert not (raw / "x.json.gz").exists()
    assert archive.verify(other).invalid == [str(secret)]


def test_restore_filter_from_the_maintenance_fields():
    flt, problem = archive.restore_filter("eu", " 113, 120 ", "2026-12-01", "")
    assert problem == "" and flt == {"region": "eu", "house_ids": [113, 120],
                                     "from_date": "2026-12-01"}
    assert archive.restore_filter("eu")[0] == {"region": "eu"}
    assert "numbers" in archive.restore_filter("eu", "abc")[1]
    assert "not a date" in archive.restore_filter("eu", "", "1/2/2026")[1]
    assert "after" in archive.restore_filter("eu", "", "2026-12-05", "2026-12-01")[1]
