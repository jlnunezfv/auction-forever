import shutil
from datetime import timedelta

import pytest

from auction_forever import dataquality
from auction_forever.history import HistoryDB
from test_history import HOUSE, T0, a


def make_backup(tmp_path):
    db = HistoryDB(tmp_path / "data" / "history.db")
    first = [a(1, 2589, 1, "LONG", buyout=500), a(2, 2589, 1, "SHORT", buyout=600),
             a(3, 4306, 20, "VERY_LONG", unit_price=20)]
    db.record("eu", HOUSE, first, T0, "lm1")
    db.record("eu", HOUSE, first[2:], T0 + timedelta(hours=1), "lm2")
    db.close()
    out = tmp_path / "backups"
    out.mkdir()
    for part in ("history", "stats", "addon"):
        src = tmp_path / "data" / f"{part}.db"
        assert not (tmp_path / "data" / f"{part}.db-wal").exists()
        shutil.copy(src, out / f"{part}-x.db")
    return out


def test_report_on_a_backup(tmp_path):
    folder = make_backup(tmp_path)
    conn = dataquality.open_backup(folder, "x")
    report = dataquality.run(conn)
    conn.close()
    cov = report["Snapshot coverage"][0]
    assert cov["snapshots"] == 2 and cov["gaps_over_2h"] == 0
    mix = report["Outcome labels"]
    assert mix["ended_auctions"] == 2          # auctions 1 and 2 vanished
    assert "error" not in report["Mail reconciliation"]
    text = dataquality.to_markdown(report)
    assert "## Outcome labels" in text


def test_refuses_live_files(tmp_path):
    folder = make_backup(tmp_path)
    (folder / "history-x.db-wal").write_bytes(b"")
    with pytest.raises(RuntimeError):
        dataquality.open_backup(folder, "x")


def test_never_writes(tmp_path):
    folder = make_backup(tmp_path)
    before = {p.name: p.read_bytes() for p in folder.iterdir()}
    conn = dataquality.open_backup(folder, "x")
    dataquality.run(conn)
    conn.close()
    assert {p.name: p.read_bytes() for p in folder.iterdir()} == before
