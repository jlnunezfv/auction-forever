"""PR 7B: the correction impact engine (correctionimpact.py).

One house with an hourly market, statistics computed and published like the
app does, and one auction that vanished, came back with fewer units and
then ran out: a phantom sale (A2-01) that also sold more units than it
listed. Your mail says that auction expired. The tests check that S0
reproduces the stored statistics, that each correction is applied in its own
copy and attributed, the label score on your mail, resuming without mixing
scenarios, determinism, and that the backup is never written."""

import json
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from auction_forever import correctionimpact as ci
from auction_forever import kpis, kpisnapshot, tuning
from auction_forever.downloader import House
from auction_forever.history import HistoryDB

T0 = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
HOURS = 40
NOW = int((T0 + timedelta(hours=HOURS - 1)).timestamp()) + 600
HORDE = House(113, "Horde Auction House", "horde", 2)
ORE, CLOTH = 3858, 2589
PHANTOM = 777


def com(aid, qty, price, time_left="VERY_LONG", item=ORE):
    return {"id": aid, "item": {"id": item}, "quantity": qty, "unit_price": price,
            "time_left": time_left}


def listing(h):
    out = [com(10_000 + h, 10 + h % 2, 100), com(1, 5, 150), com(900_000 + h, 3, 500),
           com(20_000 + h, 4, 40, item=CLOTH), com(2, 20, 60, item=CLOTH)]
    if h in (5, 6):
        out.append(com(PHANTOM, 10, 120, "VERY_LONG"))
    if 8 <= h <= 11:     # seen again after its "sale", with fewer units, then runs out
        out.append(com(PHANTOM, 6, 120, "SHORT"))
    return out


def build(path: Path) -> None:
    db = HistoryDB(path / "history.db")
    for h in range(HOURS):
        db.record("eu", HORDE, listing(h), T0 + timedelta(hours=h))
    db.unify_factions()
    db.conn.execute(
        "INSERT INTO my_auction_results (region, house_id, character, mail_key, received_at,"
        " outcome, item_id, quantity, auction_id, imported_at) VALUES"
        " ('eu', 113, 'Tester', 'm1', ?, 'expired', ?, 6, ?, 0)",
        (int((T0 + timedelta(hours=12)).timestamp()), ORE, PHANTOM))
    db.conn.commit()
    # the app's statistics run, published with its settings
    tuning.apply(None)
    run = kpisnapshot.begin_run(NOW - 30)
    with ci.frozen_clock(NOW):
        kpis.compute_kpis(db.conn, "eu", now=NOW)
    kpisnapshot.record_publication(db.conn, run, now=NOW + 5)
    db.conn.commit()
    db.close()


@pytest.fixture(scope="module")
def backup(tmp_path_factory):
    root = tmp_path_factory.mktemp("impact")
    (root / "live").mkdir()
    build(root / "live")
    folder = root / "backups"
    folder.mkdir()
    for part in ("history", "stats", "addon"):
        assert not (root / "live" / f"{part}.db-wal").exists()
        shutil.copy(root / "live" / f"{part}.db", folder / f"{part}-x.db")
    return folder


def _bytes(folder):
    return {p.name: p.read_bytes() for p in sorted(folder.iterdir())}


def run_all(backup, work, *extra):
    for name, _f, _r in ci.RUNS:
        assert ci.main([str(backup), "x", "--work", str(work), "--scenario", name, *extra]) == 0
    out = work.parent / f"{work.name}-report.json"
    assert ci.main([str(backup), "x", "--work", str(work), "--out", str(out), *extra]) == 0
    return json.loads(out.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def rep(backup, tmp_path_factory):
    before = _bytes(backup)
    r = run_all(backup, tmp_path_factory.mktemp("w") / "work")
    assert _bytes(backup) == before          # the backup is only copied
    return r


def test_s0_reproduces_the_stored_statistics(rep):
    acc = rep["results"]["acceptance_s0_equals_stored"]
    assert acc["identical"], acc
    assert acc["rows"] > 0
    assert rep["header"]["stored_run"]["basis"] == "kpi_snapshot_runs"
    assert rep["header"]["stored_run"]["now"] == NOW


def test_the_rollup_rebuild_alone_changes_nothing(rep):
    assert rep["results"]["rollup_rebuild"]["rows_changed"] == 0


def test_each_correction_is_applied_in_its_own_copy(rep):
    t = rep["results"]["touched"]
    assert t["S1"] == {"reappear": {"rows": 1, "new_labels": {"expired": 1}, "items": 1}}
    assert t["S2"] == {"cap_units": {"rows": 1, "units_removed": 4, "items": 1}}
    # both: re-opened first, then nothing sold more than it listed
    assert t["S3"]["reappear"]["rows"] == 1 and t["S3"]["cap_units"]["rows"] == 0


def test_differences_are_measured_and_attributed(rep):
    c = rep["results"]["corrections"]
    s1 = c["S1 vs S0r"]
    assert s1["rows_changed"] > 0
    assert s1["classes"]["unchanged"] + s1["rows_changed"] == s1["rows"]
    assert sum(s1["classes"].values()) == s1["rows"]
    assert all(t["key"].split("|")[1] == str(ORE) for t in s1["top"])
    assert s1["groups"]["labels"]["items"] > 0
    assert set(s1["groups"]["labels"]["rel_change"]) == {"n", "median", "p90", "p95", "max"}
    att = rep["results"]["attribution"]
    assert att["S1"]["direct"] == att["S1"]["rows_changed"]     # only Ore was touched
    assert att["S1"]["market_wide"] == 0
    assert sum(att["S3"].values()) == c["S3 vs S0r"]["rows_changed"]
    assert att["S3"]["interaction"] == 0 and att["S3"]["cap_units"] == 0


def test_the_label_is_scored_on_your_mail(rep):
    v = rep["results"]["validation"]
    assert v["labels"]["S0"]["fp"] == 1                  # the phantom "sale"
    assert v["labels"]["S1"]["tn"] == 1                  # re-opened: expired, as the mail says
    assert v["labels"]["S1"]["sufficient"] is False      # one auction: declared insufficient
    assert v["label_changes"]["S1 vs S0r"] == {"changed": 1, "now_right": 1, "now_wrong": 0,
                                               "other": 0}
    assert v["label_changes"]["S2 vs S0r"]["changed"] == 1     # units only
    assert "Not scored" in v["probabilities"]
    assert rep["results"]["economic_claim"].startswith("none")


def test_effective_change_thresholds():
    fields = ci._fields()
    a = [None] * len(fields)
    b = list(a)
    a[fields.index("rec")], b[fields.index("rec")] = 1000, 1005      # 0.5 %
    assert ci.effective_change(a, b)["relevant"] is False
    b[fields.index("rec")] = 1010                                     # 1 %
    assert ci.effective_change(a, b)["relevant"] is True
    b = list(a)
    a[fields.index("c8")], b[fields.index("c8")] = 0.50, 0.54
    assert ci.effective_change(a, b)["relevant"] is False
    b[fields.index("c8")] = 0.56
    assert ci.effective_change(a, b)["relevant"] is True
    b = list(a)
    b[fields.index("when")] = "later"
    assert ci.effective_change(a, b)["relevant"] is True


def test_two_equivalent_runs_give_the_same_bytes(backup, rep, tmp_path):
    again = run_all(backup, tmp_path / "work")
    assert again["results_sha256"] == rep["results_sha256"]
    assert again["header"]["scenario_sha256"] == rep["header"]["scenario_sha256"]


def test_resuming_never_mixes_scenarios(backup, tmp_path, capsys):
    work = tmp_path / "work"
    args = [str(backup), "x", "--work", str(work)]
    assert ci.main(args + ["--scenario", "S1"]) == 0
    first = (work / "S1.json").read_bytes()
    assert ci.main(args + ["--scenario", "S1"]) == 0          # already done: kept as is
    assert (work / "S1.json").read_bytes() == first
    capsys.readouterr()
    assert ci.main(args + ["--scenario", "S2", "--days", "7"]) == 2
    assert "days" in capsys.readouterr().err
    assert ci.main(args) == 2                                  # report: scenarios missing
    assert "not computed yet" in capsys.readouterr().err
    data = json.loads(first)
    data["inputs"]["settings_hash"] = "other"
    (work / "S1.json").write_text(json.dumps(data), encoding="utf-8")
    assert ci.main(args + ["--scenario", "S1"]) == 2
    assert "other inputs" in capsys.readouterr().err
    other = tmp_path / "busy"
    other.mkdir()
    (other / "x.txt").write_text("x")
    assert ci.main([str(backup), "x", "--work", str(other), "--scenario", "S0"]) == 2


def test_guards(backup, tmp_path):
    assert ci.main([str(backup), "x", "--work", str(backup / "w"), "--scenario", "S0"]) == 2
    assert ci.main([str(backup), "x", "--work", str(tmp_path / "w"),
                    "--out", str(backup / "r.json")]) == 2
    assert ci.main([str(backup), "x", "--work", str(tmp_path / "w"),
                    "--out", str(tmp_path / "Data.lua")]) == 2
    assert ci.main([str(backup), "nope", "--work", str(tmp_path / "w")]) == 2


def test_a_stored_difference_is_reported_not_hidden(backup, tmp_path):
    """Negative control: a stored figure the recompute cannot give is shown
    as a difference of S0 (never forced to match)."""
    import sqlite3
    other = tmp_path / "backups"
    shutil.copytree(backup, other)
    con = sqlite3.connect(other / "stats-x.db")
    con.execute("UPDATE item_kpis SET p50 = p50 + 1 WHERE scope = 'pve_horde' AND item_id = ?",
                (ORE,))
    con.commit()
    con.close()
    r = run_all(other, tmp_path / "work")
    acc = r["results"]["acceptance_s0_equals_stored"]
    assert acc["identical"] is False
    assert acc["first_keys"] == [f"pve_horde|{ORE}|"]
    assert "p50" in acc["columns"]


def test_rounding_is_counted_apart_never_as_equal(backup, tmp_path):
    import sqlite3
    other = tmp_path / "backups"
    shutil.copytree(backup, other)
    con = sqlite3.connect(other / "stats-x.db")
    con.execute("UPDATE item_kpis SET velocity_per_hour = velocity_per_hour * (1 + 1e-13)"
                " WHERE scope = 'pve_horde' AND item_id = ?", (ORE,))
    con.commit()
    con.close()
    acc = run_all(other, tmp_path / "work")["results"]["acceptance_s0_equals_stored"]
    assert acc["identical"] is False
    assert acc["rows_changed"] == 1 and acc["rows_rounding_only"] == 1
    assert acc["rows_beyond_rounding"] == 0 and acc["export_entries_changed"] == 0


def test_the_stored_runs_own_code_gives_the_baseline(backup, tmp_path):
    """S0c: S0 computed by another code tree (here the same one) in its own
    process; the acceptance then rests on it, and S0 against it is the drift."""
    code = Path(ci.__file__).resolve().parents[1]
    extra = ["--stored-code", str(code)]
    work = tmp_path / "work"
    assert ci.main([str(backup), "x", "--work", str(work), "--scenario", "S0c", *extra]) == 0
    rep = run_all(backup, work, *extra)
    res = rep["results"]
    assert res["acceptance_basis"].startswith("S0c")
    assert res["acceptance_s0_equals_stored"]["identical"]
    assert res["code_drift"]["S0 vs S0c"]["rows_changed"] == 0
    assert rep["header"]["inputs"]["stored_code"]["files_sha256"]
    # without --stored-code the same work folder is another comparison
    assert ci.main([str(backup), "x", "--work", str(work), "--scenario", "S0"]) == 2
