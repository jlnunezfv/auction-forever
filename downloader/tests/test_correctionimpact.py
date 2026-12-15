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
    s1 = t["S1"]["reappear"]
    assert {k: s1[k] for k in ("rows", "new_labels", "items", "phantom_units_taken_back",
                               "evidence")} == \
        {"rows": 1, "new_labels": {"expired": 1}, "items": 1, "phantom_units_taken_back": 10,
         "evidence": {"estimated": 1}}
    assert rep["results"]["sensitivity_hourly_attribution"] is None    # S1u not computed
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
    ch = v["label_changes"]["S1 vs S0r"]
    assert {k: ch[k] for k in ("changed", "now_right", "now_wrong", "other")} == \
        {"changed": 1, "now_right": 1, "now_wrong": 0, "other": 0}
    assert ch["independent_validation"] is True
    assert v["evidence"]["clean_single_outcome"] == 1
    assert v["evidence"]["mailed_auctions"] == 1
    assert v["evidence"]["can_see_false_sales"] is True      # an expiry mail
    assert v["label_changes"]["S2 vs S0r"]["changed"] == 1     # units only
    assert "Not scored" in v["probabilities"]
    assert rep["results"]["economic_claim"].startswith("none")


def test_effective_change_thresholds():
    fields = ci._fields()
    a = [None] * len(fields)
    b = list(a)
    a[fields.index("rec")], b[fields.index("rec")] = 1000, 1005      # 0.5 %
    assert ci.effective_change(a, b)["above_threshold"] is False
    b[fields.index("rec")] = 1010                                     # 1 %
    assert ci.effective_change(a, b)["above_threshold"] is True
    b = list(a)
    a[fields.index("c8")], b[fields.index("c8")] = 0.50, 0.54
    assert ci.effective_change(a, b)["above_threshold"] is False
    b[fields.index("c8")] = 0.56
    assert ci.effective_change(a, b)["above_threshold"] is True
    b = list(a)
    b[fields.index("when")] = "later"
    assert ci.effective_change(a, b)["above_threshold"] is True


def test_two_equivalent_runs_give_the_same_bytes(backup, rep, tmp_path):
    again = run_all(backup, tmp_path / "work")
    assert again["results_sha256"] == rep["results_sha256"]
    assert again["header"]["scenario_sha256"] == rep["header"]["scenario_sha256"]
    # file bytes also hold the elapsed time: reported apart from the canonical hash
    assert set(again["header"]["scenario_file_sha256"]) == set(rep["header"]["scenario_sha256"])


def test_resuming_never_mixes_scenarios(backup, tmp_path, capsys):
    work = tmp_path / "work"
    args = [str(backup), "x", "--work", str(work)]
    assert ci.main(args + ["--scenario", "S1"]) == 0
    first = (work / "S1.json").read_bytes()
    assert ci.main(args + ["--scenario", "S1"]) == 0          # already done: kept as is
    assert (work / "S1.json").read_bytes() == first
    capsys.readouterr()
    assert ci.main(args + ["--scenario", "S2", "--days", "7"]) == 2
    assert "label_window_days" in capsys.readouterr().err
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
    assert ci.main([str(backup), "x", "--work", str(tmp_path / "w"),
                    "--out", str(tmp_path / "w" / "inputs.json")]) == 2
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
    assert acc["rows_beyond_rounding"] == 0 and acc["export_projection_entries_changed"] == 0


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


# -- review of PR 106 -----------------------------------------------------------------------
def _copy_backup(backup, tmp_path):
    other = tmp_path / "backups"
    shutil.copytree(backup, other)
    return other


def _sql(path, sql, args=()):
    import sqlite3
    con = sqlite3.connect(path)
    con.execute(sql, args)
    con.commit()
    con.close()


@pytest.mark.parametrize("part, sql", [
    ("history", "UPDATE auctions SET unit_price = unit_price + 1 WHERE auction_id = 1"),
    ("stats", "UPDATE kpi_daily SET ended = ended + 1 WHERE (region, house_id, item_id, suffix,"
              " day, bucket) = (SELECT region, house_id, item_id, suffix, day, bucket"
              " FROM kpi_daily LIMIT 1)"),
    ("stats", "UPDATE item_kpis SET p75 = p75 + 1 WHERE scope = 'pve_horde' AND item_id = 3858"),
], ids=["auction", "rollup", "item_kpis"])
def test_p0_30_a_changed_input_is_refused_after_s0(backup, tmp_path, capsys, part, sql):
    """Any row of the backup changed after S0 (an auction, a rollup, a stored
    statistic) changes its full fingerprint: the next scenario and the report
    are refused, although the stamp and the source identity are unchanged."""
    other = _copy_backup(backup, tmp_path)
    work = tmp_path / "work"
    args = [str(other), "x", "--work", str(work)]
    assert ci.main(args + ["--scenario", "S0"]) == 0
    capsys.readouterr()
    _sql(other / f"{part}-x.db", sql)
    assert ci.main(args + ["--scenario", "S1"]) == 2
    assert "source_files" in capsys.readouterr().err
    assert ci.main(args + ["--out", str(tmp_path / "r.json")]) == 2


def test_p0_30_a_changed_scenario_is_refused(backup, tmp_path, capsys):
    """A scenario file whose results were changed (its inputs untouched) is
    never reused or compared."""
    work = tmp_path / "work"
    args = [str(backup), "x", "--work", str(work)]
    assert ci.main(args + ["--scenario", "S0"]) == 0
    data = json.loads((work / "S0.json").read_text(encoding="utf-8"))
    key = next(k for k, v in data["kpis"].items() if isinstance(v.get("p50"), int))
    data["kpis"][key]["p50"] += 1
    (work / "S0.json").write_text(json.dumps(data), encoding="utf-8")
    capsys.readouterr()
    assert ci.main(args + ["--scenario", "S0"]) == 2
    assert "changed after it was computed" in capsys.readouterr().err
    # a file that differs in its elapsed time only keeps its content hash
    data["kpis"][key]["p50"] -= 1
    data["seconds"] = 12345.0
    (work / "S0.json").write_text(json.dumps(data), encoding="utf-8")
    assert ci.main(args + ["--scenario", "S0"]) == 0


def test_p0_30_inputs_are_complete(rep):
    inputs = rep["header"]["inputs"]
    assert set(inputs["source_files"]) == {"history", "stats", "addon"}
    assert all(len(f["sha256"]) == 64 and f["bytes"] > 0
               for f in inputs["source_files"].values())
    assert inputs["environment"]["sqlite"] and inputs["environment"]["python"]
    assert len(inputs["settings_effective_sha256"]) == 64
    assert rep["header"]["settings_effective"]["window_days"] == inputs["engine_window_days"]
    assert inputs["label_window_days"] == inputs["engine_window_days"] == 14


def test_p0_31_data_after_the_stored_run_is_refused(backup, tmp_path, capsys):
    other = _copy_backup(backup, tmp_path)
    _sql(other / "history-x.db", "INSERT INTO snapshots (region, house_id, taken_at, auctions)"
         " VALUES ('eu', 113, ?, 0)", (NOW + 3600,))
    assert ci.main([str(other), "x", "--work", str(tmp_path / "w"), "--scenario", "S0"]) == 2
    err = capsys.readouterr().err
    assert "after the stored statistics" in err and "snapshots 1" in err


def test_p0_31_mixed_vintages_are_refused(backup, tmp_path, capsys):
    other = _copy_backup(backup, tmp_path)
    _sql(other / "stats-x.db", "UPDATE item_kpis SET computed_at = computed_at - 3600"
         " WHERE scope <> 'pve_horde'")
    assert ci.main([str(other), "x", "--work", str(tmp_path / "w"), "--scenario", "S0"]) == 2
    assert "mix vintages" in capsys.readouterr().err


def test_p0_31_the_same_settings_rule_correction_rebuild_and_recompute(
        backup, tmp_path, monkeypatch):
    """A non-default configuration that changes the correction's labels
    (expiry_clock), the rebuild's units (exact_clock) and the window is in
    effect in the correction, the rebuild and the recompute; after the run
    the values in use are back."""
    from auction_forever import history, saleclock
    seen = {}
    real_correct, real_rebuild, real_recompute = ci.correct, ci.rebuild_rollups, ci.recompute

    def spy(step, fn):
        def wrapped(*a, **k):
            seen[step] = (history.EXPIRY_CLOCK, saleclock.EXACT_CLOCK, kpis.WINDOW_DAYS)
            return fn(*a, **k)
        return wrapped

    monkeypatch.setattr(ci, "correct", spy("correct", real_correct))
    monkeypatch.setattr(ci, "rebuild_rollups", spy("rebuild", real_rebuild))
    monkeypatch.setattr(ci, "recompute", spy("recompute", real_recompute))
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({"expiry_clock": False, "exact_clock": False,
                                    "window_days": 10}), encoding="utf-8")
    before = (history.EXPIRY_CLOCK, saleclock.EXACT_CLOCK, kpis.WINDOW_DAYS)
    work = tmp_path / "work"
    assert ci.main([str(backup), "x", "--work", str(work), "--scenario", "S1",
                    "--settings", str(settings)]) == 0
    assert seen == {s: (False, False, 10) for s in ("correct", "rebuild", "recompute")}
    assert (history.EXPIRY_CLOCK, saleclock.EXACT_CLOCK, kpis.WINDOW_DAYS) == before
    inputs = json.loads((work / "inputs.json").read_text(encoding="utf-8"))
    assert inputs["settings_basis"] == "given"
    assert inputs["engine_window_days"] == inputs["label_window_days"] == 10
    s1 = json.loads((work / "S1.json").read_text(encoding="utf-8"))
    assert s1["settings_effective"]["expiry_clock"] is False


def test_p0_32_overlapping_or_foreign_folders_are_refused(backup, tmp_path, capsys):
    assert ci.main([str(backup), "x", "--work", str(backup), "--scenario", "S0"]) == 2
    assert ci.main([str(backup), "x", "--work", str(backup.parent), "--scenario", "S0"]) == 2
    assert "overlap" in capsys.readouterr().err
    foreign = tmp_path / "mine"
    foreign.mkdir()
    (foreign / "notes.txt").write_text("keep me")
    assert ci.main([str(backup), "x", "--work", str(foreign), "--scenario", "S0"]) == 2
    assert "not made by this tool" in capsys.readouterr().err
    assert (foreign / "notes.txt").read_text() == "keep me"


def test_p0_32b_a_live_or_stale_lock_is_refused_and_recovery_is_explicit(
        backup, tmp_path, capsys):
    """Review P0-32b: a lock already in the work folder is refused whether
    its process runs or not (never taken over, no race); after it is
    deleted by hand the run goes on, and only the tool's own leftovers are
    cleaned."""
    import os
    import socket
    import subprocess
    import sys
    work = tmp_path / "work"
    args = [str(backup), "x", "--work", str(work)]
    assert ci.main(args + ["--scenario", "S0"]) == 0
    host = socket.gethostname()
    lock = work / ci.LOCK
    lock.write_text(json.dumps({"pid": os.getpid(), "host": host}))
    capsys.readouterr()
    assert ci.main(args + ["--scenario", "S1"]) == 2              # a live run holds it
    assert "still running" in capsys.readouterr().err
    gone = subprocess.run([sys.executable, "-c", "import os; print(os.getpid())"],
                          capture_output=True, text=True, check=True).stdout.strip()
    lock.write_text(json.dumps({"pid": int(gone), "host": host}))
    assert ci.main(args + ["--scenario", "S1"]) == 2              # stale: still refused
    err = capsys.readouterr().err
    assert "not running" in err and "delete" in err
    assert lock.exists() and not (work / "S1.json").exists()
    lock.write_text("not json")                                    # unreadable: refused
    assert ci.main(args + ["--scenario", "S1"]) == 2
    # leftovers of an interrupted run: the tool's (marked) and someone else's
    left_copy = ci.new_copy_dir(work, "S1")
    (left_copy / "history.db").write_bytes(b"x")
    (work / "copy-S1-foreign").mkdir()                             # looks like ours, no marker
    (work / "copy-S1-foreign" / "keep.txt").write_text("keep")
    (work / "S1.json.part").write_text("{")
    (work / "notes.json.part").write_text("keep")                   # not a scenario name
    lock.unlink()                                                  # explicit recovery
    assert ci.main(args + ["--scenario", "S1"]) == 0
    left = sorted(p.name for p in work.iterdir())
    assert left == sorted([ci.MARKER, "inputs.json", "S0.json", "S1.json",
                           "copy-S1-foreign", "notes.json.part"])
    assert (work / "copy-S1-foreign" / "keep.txt").read_text() == "keep"


def test_p0_30b_the_whole_package_is_the_code_identity(backup, tmp_path, capsys, monkeypatch):
    """Review P0-30b: a change in a module the old closed list did not name
    (markets.py, gui/, migrations) is a change of code: resuming is refused."""
    src = Path(ci.__file__).resolve().parent
    pkg = tmp_path / "code" / "auction_forever"
    shutil.copytree(src, pkg, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    files = ci.package_files(pkg)
    assert "markets.py" in files and "history.py" in files
    assert any(f.startswith("gui/") for f in files)
    assert not any("__pycache__" in f or f.endswith(".pyc") for f in files)
    (pkg / "__pycache__").mkdir(exist_ok=True)
    (pkg / "__pycache__" / "x.cpython.pyc").write_bytes(b"cache")
    assert ci.package_hash(pkg) == ci.package_hash(src)            # caches never count
    monkeypatch.setattr(ci, "PACKAGE_ROOT", pkg)
    work = tmp_path / "work"
    args = [str(backup), "x", "--work", str(work)]
    assert ci.main(args + ["--scenario", "S0"]) == 0
    with open(pkg / "markets.py", "a", encoding="utf-8") as f:
        f.write("\n# changed after S0\n")
    capsys.readouterr()
    assert ci.main(args + ["--scenario", "S1"]) == 2
    assert "code_sha256" in capsys.readouterr().err
    # the stored-code tree is fingerprinted the same way
    ident = ci.code_identity(tmp_path / "code")
    assert ident["files_sha256"] == ci.package_hash(pkg) != ci.package_hash(src)
    with pytest.raises(ci.ImpactError):
        ci.code_identity(tmp_path / "nowhere")


def test_p1_33_export_classes_and_policy_not_measured(rep):
    c = rep["results"]["corrections"]["S1 vs S0r"]
    assert set(c["classes"]) == set(ci.CLASSES)
    assert c["layers"]["policy_decisions_changed"] is None
    assert c["layers"]["export_fields_changed"] == (
        c["classes"]["export_changed_below_threshold"]
        + c["classes"]["export_changed_above_threshold"])
    assert c["layers"]["export_fields_above_threshold"] == \
        c["classes"]["export_changed_above_threshold"]
    assert "projection" in rep["results"]["acceptance_s0_equals_stored"]["export_projection_note"]


def _l1_db(rows_mail, rows_auctions):
    import sqlite3
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE snapshots (region, house_id, taken_at)")
    con.executemany("INSERT INTO snapshots VALUES ('eu', ?, 0)", [(1,), (2,)])
    con.execute("CREATE TABLE auctions (region, house_id, auction_id, start_quantity, outcome,"
                " sold_quantity, cancel_signal)")
    con.executemany("INSERT INTO auctions VALUES ('eu', ?, ?, ?, ?, ?, NULL)", rows_auctions)
    con.execute("CREATE TABLE my_auction_results (region, house_id, auction_id, outcome,"
                " quantity, character, mail_key, received_at)")
    con.executemany("INSERT INTO my_auction_results VALUES ('eu', ?, ?, ?, ?, 'C', ?, 0)",
                    rows_mail)
    return con


def test_p1_34_mails_are_grouped_and_only_clean_evidence_is_scored():
    con = _l1_db(
        [(1, 10, "expired", 5, "a"),                                # clean
         (1, 11, "sold", 5, "b"), (1, 11, "expired", 5, "c"),       # conflicting
         (1, 12, "expired", 5, "d"), (1, 12, "expired", 5, "e"),    # duplicate
         (1, 13, "sold", 2, "f"),                                   # partial: 2 of 5
         (None, 14, "sold", 5, "g"),                                # id in two houses
         (1, 15, "sold", 5, "h"), (2, 15, "sold", 5, "i"),          # two houses named
         (1, 16, "sold", 5, "j")],                                  # no API auction
        [(1, 10, 5, "sold", 5), (1, 11, 5, "sold", 5), (1, 12, 5, "expired", 0),
         (1, 13, 5, "sold", 5), (1, 14, 5, "sold", 5), (2, 14, 5, "sold", 5),
         (1, 15, 5, "sold", 5)])
    got = ci.l1_labels(con, "eu", 10)
    assert list(got["clean"]) == ["1|10"]
    assert got["clean"]["1|10"]["truth"] == "expired"
    reasons = {k: v["reason"] for k, v in got["excluded"].items()}
    assert reasons == {"1|11": "conflicting", "1|12": "duplicate", "1|13": "partial",
                       "?|14": "ambiguous_house", "?|15": "conflicting_house",
                       "?|16": "no_api_auction"}
    ev = ci.l1_evidence({"l1": got})
    assert ev["mailed_auctions"] == 7 and ev["clean_single_outcome"] == 1
    assert ev["excluded"]["duplicate"] == 1
    assert ev["clean_truths"] == {"expired": 1} and ev["can_see_false_sales"] is True
    score = ci.l1_score({"l1": got})
    assert score["n"] == 1 and score["fp"] == 1


def test_p1_34_no_clean_evidence_means_no_independent_validation():
    base = {"l1": {"clean": {}, "excluded": {"1|12": {"reason": "duplicate", "label": "sold",
                                                      "units": 5}}}}
    other = {"l1": {"clean": {}, "excluded": {"1|12": {"reason": "duplicate",
                                                       "label": "expired", "units": 0}}}}
    ch = ci.l1_changes(base, other)
    assert ch["changed"] == 0 and ch["changed_with_excluded_evidence"] == 1
    assert ch["independent_validation"] is False


def test_section_9_cohorts_cover_every_row(rep):
    a = rep["results"]["analysis"]["S1 vs S0r"]
    corr = rep["results"]["corrections"]["S1 vs S0r"]
    co = a["cohorts"]
    for dim in ("level", "liquidity", "kind", "touch"):
        assert sum(v["n"] for v in co[dim].values()) == corr["rows"], dim
        assert sum(v["changed"] for v in co[dim].values()) == corr["rows_changed"], dim
    assert set(co["level"]) <= {"market", "region_all"}
    assert sum(v["n"] for v in co["market_touch_x_liquidity"].values()) == co["level"]["market"]["n"]
    assert co["touch"]["direct"]["changed"] > 0
    assert "decision_field_flips" in a["near_threshold"]
    assert a["global_path"]["rows_changed"] == corr["rows_changed"]
    assert a["concentration"]["rows_above_threshold"] == \
        corr["classes"]["export_changed_above_threshold"]


def test_liquidity_cohorts():
    s0r = {"kpis": {f"m|{i}|": {"auctions_with_sale": n, "sold_units": u}
                    for i, (n, u) in enumerate([(0, 0), (None, 0), (3, 3), (5, 10), (6, 20),
                                                 (9, 30), (12, 40)])}}
    got, bounds = ci.liquidity_cohorts(s0r)
    assert [got[f"m|{i}|"] for i in range(7)] == ["zero_sale", "zero_sale", "low_frequency",
                                                 "q1", "q2", "q3", "q4"]
    assert bounds["q1"] == [10.0, 10.0]


def test_the_hourly_attribution_sensitivity_is_reported_when_computed(backup, tmp_path):
    """PR 110 review §9 Q2: S1u leaves the units bought after a first end out
    of sales_hourly; the report compares it with S1 when it is computed."""
    work = tmp_path / "work"
    assert ci.main([str(backup), "x", "--work", str(work), "--scenario", "S1u"]) == 0
    r = run_all(backup, work)
    sens = r["results"]["sensitivity_hourly_attribution"]
    assert sens["touched"]["during_hour"] == "none"
    assert sens["touched"]["units_added"]["sold_after_first_end"] == 0
    assert set(sens["above_threshold"]) == {"S1", "S1u", "both", "only_S1", "only_S1u"}
    assert "rows_changed" in sens["S1u vs S1"]
