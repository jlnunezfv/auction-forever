import sqlite3

import pytest

from auction_forever import datamove
from auction_forever.history import HistoryDB


def _data(folder):
    db = HistoryDB(folder / "history.db")
    db.conn.execute("INSERT INTO snapshots (region, house_id, taken_at, auctions) VALUES ('eu', 1, 100, 5)")
    db.conn.commit()
    raw = folder / "snapshots" / "eu" / "2026-12-01"
    raw.mkdir(parents=True)
    (raw / "0100_house_1.json.gz").write_bytes(b"x" * 5000)
    (folder / "latest").mkdir()
    (folder / "latest" / "AuctionForever.lua").write_text("AUCTION_FOREVER_DATA = {}")
    return db  # kept open: the copy is made while the app uses the database


def test_usage_and_move_copy_everything_and_check_it(tmp_path):
    old, new = tmp_path / "data", tmp_path / "D" / "AuctionForever"
    old.mkdir()
    db = _data(old)
    usage = datamove.folder_usage(old)
    assert usage["raw"] == 5000 and usage["database"] > 0 and usage["other"] > 0
    assert usage["total"] == usage["raw"] + usage["database"] + usage["other"]
    assert datamove.size_text(3 * 1024 ** 3) == "3.0 GB"

    steps = []
    result = datamove.move_data(old, new, lambda text, d=None, n=None: steps.append(text))
    assert result["files"] >= 3
    assert "checking the copied database" in steps
    assert (new / "snapshots" / "eu" / "2026-12-01" / "0100_house_1.json.gz").read_bytes() \
        == b"x" * 5000
    assert (new / "latest" / "AuctionForever.lua").exists()
    conn = sqlite3.connect(new / "history.db")
    assert conn.execute("SELECT house_id, taken_at FROM snapshots").fetchall() == [(1, 100)]
    conn.close()
    assert (old / "history.db").exists()  # the old folder is kept
    db.close()

    # The old copy can be deleted, but never the folder in use.
    with pytest.raises(RuntimeError):
        datamove.delete_folder(new, new)
    assert datamove.delete_folder(old, new) > 0
    assert not old.exists() and (new / "history.db").exists()


def test_bad_targets_are_refused(tmp_path):
    old = tmp_path / "data"
    old.mkdir()
    _data(old).close()
    assert "neither" in datamove.target_problem(old, old / "inside", 10)
    assert "neither" in datamove.target_problem(old, tmp_path, 10)
    full = tmp_path / "full"
    full.mkdir()
    (full / "something.txt").write_text("x")
    assert "not empty" in datamove.target_problem(old, full, 10)
    assert "free space" in datamove.target_problem(old, tmp_path / "new", 10 ** 18)
    assert datamove.target_problem(old, tmp_path / "new", 10) is None
    with pytest.raises(RuntimeError):
        datamove.move_data(old, full)
    assert (full / "something.txt").exists()  # a refused target is left as it was
