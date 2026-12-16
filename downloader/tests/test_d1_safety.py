"""D1 safety change (PR 10F, audit report 25 §13.4 / final review): the sale
check stays a diagnostic. Its raw ratio, clamped candidate, applied factor,
count and status are recorded apart; the factor the statistics apply is
always checks.D1_APPLIED (1), at any count, and no setting reaches it. D4 and
everything else are unchanged."""

import json
import sqlite3

import pytest

from auction_forever import checks, checks_guide, demandfactors as df, migrations, tuning


def _rows(n: int, sold: int, counted: int) -> list:
    """n checked auctions: `counted` guessed sold, `sold` really sold (the
    first min(sold, counted) both), the rest expired either way."""
    out = []
    for i in range(n):
        truth = "sold" if i < sold else "expired"
        guess = "sold" if i < counted else "expired"
        out.append((i, truth, guess, None))
    return out


@pytest.fixture
def conn(monkeypatch):
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE kpi_checks (region TEXT NOT NULL, scope TEXT NOT NULL,"
              " kind TEXT NOT NULL, part TEXT NOT NULL, cases REAL, value REAL, value2 REAL,"
              " detail TEXT, computed_at INTEGER NOT NULL,"
              " PRIMARY KEY (region, scope, kind, part))")
    return c


def _check(conn, monkeypatch, rows):
    monkeypatch.setattr(checks, "_post_rows", lambda *a: rows)
    applied = checks.sale_check(conn, "eu", "pve_horde", (114,), 10 ** 9)
    total = next(r for r in checks.rows(conn, "eu", "pve_horde", "sale_check")
                 if r["part"] == "total")
    return applied, total


@pytest.mark.parametrize("n, status", [(0, "no_observations"), (29, "below_minimum"),
                                       (30, "diagnostic_only"), (31, "diagnostic_only")])
def test_the_threshold_never_applies_the_factor(conn, monkeypatch, n, status):
    applied, total = _check(conn, monkeypatch, _rows(n, sold=n * 2 // 3, counted=n // 2))
    d = total["detail"]
    assert applied == checks.D1_APPLIED == 1.0
    assert d["applied"] == 1.0 and d["status"] == status and d["n"] == n == total["cases"]
    assert d["minimum"] == checks.SALE_CHECK_MIN == 30 and d["why"] == checks.D1_STATUSES[status]
    assert d["application_policy"] == checks.D1_POLICY == "neutral"
    if n >= 30:
        assert "diagnostic, not applied" in checks_guide.sale_check({"sale_check": [total]}).text
    if n == 0:
        assert d["raw"] is None and d["candidate"] is None
    elif n < 30:
        assert d["raw"] is not None and d["candidate"] is None and total["value2"] is None
    else:
        assert d["candidate"] == pytest.approx(d["raw"]) == total["value2"]
        assert d["true_sold"] / d["counted_sold"] == pytest.approx(d["raw"])


def test_zero_counted_sales_has_no_ratio(conn, monkeypatch):
    applied, total = _check(conn, monkeypatch, _rows(31, sold=10, counted=0))
    d = total["detail"]
    assert applied == 1.0 and d["status"] == "no_counted_sales"
    assert d["raw"] is None and d["candidate"] is None and d["true_sold"] == 10


@pytest.mark.parametrize("sold, counted, raw, candidate", [
    (12, 20, 0.6, 0.6), (30, 20, 1.5, 1.5),       # below and above 1
    (40, 10, 4.0, 2.0), (2, 20, 0.1, 0.5)])       # clamped to FACTOR_LIMITS
def test_calculated_below_and_above_one_never_applied(conn, monkeypatch, sold, counted, raw,
                                                      candidate):
    applied, total = _check(conn, monkeypatch, _rows(40, sold=sold, counted=counted))
    d = total["detail"]
    assert d["raw"] == pytest.approx(raw) and d["candidate"] == pytest.approx(candidate)
    assert applied == d["applied"] == 1.0


def test_diagnostic_failure_and_no_evidence_apply_nothing(conn, monkeypatch):
    def broken(*a):
        raise sqlite3.OperationalError("no such table: my_posts")
    monkeypatch.setattr(checks, "_post_rows", broken)
    assert checks.sale_check(conn, "eu", "pve_horde", (114,), 10 ** 9) == 1.0
    total, = checks.rows(conn, "eu", "pve_horde", "sale_check")
    assert total["detail"]["status"] == "unavailable" and total["cases"] == 0
    assert "could not read" in checks_guide.sale_check({"sale_check": [total]}).text
    # no market house
    d = checks.sale_check_diagnostic(conn, "eu", "pve_horde", (), 10 ** 9)
    assert d["status"] == "unavailable" and d["applied"] == 1.0
    # no kpi_checks table at all: still nothing applied, nothing raised
    bare = sqlite3.connect(":memory:")
    assert checks.sale_check(bare, "eu", "pve_horde", (114,), 10 ** 9) == 1.0


def test_no_setting_switches_it_on():
    assert "sale_check_correct" not in tuning.BY_KEY
    assert not hasattr(checks, "SALE_CHECK_CORRECT")
    assert not any("D1_APPLIED" in t[1] for p in tuning.PARAMS for t in p.targets)


def test_previously_saved_settings_are_ignored(conn, monkeypatch):
    saved = dict(tuning.defaults(), sale_check_correct=True, sale_check_min=5)
    assert "sale_check_correct" not in tuning.clean(saved)
    real = tuning.current()
    try:
        tuning.apply(saved)
        assert checks.SALE_CHECK_MIN == 5
        applied, total = _check(conn, monkeypatch, _rows(10, sold=8, counted=4))
        assert total["detail"]["status"] == "diagnostic_only"
        assert total["detail"]["candidate"] == 2.0 and applied == 1.0
    finally:
        tuning.apply(real)


def test_migration_and_restart_keep_the_diagnostic(tmp_path, monkeypatch):
    """No schema change: the diagnostic lives in the detail of the existing
    total row; the database version is unchanged and a restart reads it back."""
    from auction_forever.history import SCHEMA_VERSION, HistoryDB
    assert SCHEMA_VERSION == migrations.latest()
    db = HistoryDB(tmp_path / "history.db")
    cols = [r[1] for r in db.conn.execute("PRAGMA stats.table_info(kpi_checks)")]
    assert cols == ["region", "scope", "kind", "part", "cases", "value", "value2", "detail",
                    "computed_at"]
    monkeypatch.setattr(checks, "_post_rows", lambda *a: _rows(31, sold=20, counted=15))
    assert checks.sale_check(db.conn, "eu", "pve_horde", (114,), 10 ** 9) == 1.0
    before = checks.rows(db.conn, "eu", "pve_horde", "sale_check")
    db.close()
    db = HistoryDB(tmp_path / "history.db")
    assert checks.rows(db.conn, "eu", "pve_horde", "sale_check") == before
    db.close()


def test_stored_rows_of_the_old_format_are_read_as_not_applied():
    """A total row written before the change (detail without status, value2 =
    the factor the old code applied) is shown as a diagnostic."""
    old = [{"part": "total", "cases": 189, "value": 0.6, "value2": 1.3333,
            "detail": {"true_sold": 60, "counted_sold": 45}},
           {"part": "relist -> sold", "cases": 20, "value": 0.1, "value2": None, "detail": {}}]
    v = checks_guide.sale_check({"sale_check": old})
    assert "applied then unknown, not applied now" in v.text and "1.33" in v.headline


def test_hidden_flow_is_unchanged():
    assert checks.HIDDEN_FLOW is False and tuning.BY_KEY["hidden_flow"].default is False
    assert tuning.BY_KEY["hidden_sold_share"].default == 0.5


def test_historical_factor_still_reproducible_offline(conn, monkeypatch):
    monkeypatch.setattr(checks, "_post_rows", lambda *a: _rows(189, sold=60, counted=45))
    with df.factor_mode("historical", "off") as eff:
        f = checks.sale_check(conn, "eu", "pve_horde", (114,), 10 ** 9)
        assert eff["sale_check"] == "legacy_sale_check"
    assert f == pytest.approx(60 / 45)
    assert checks.sale_check(conn, "eu", "pve_horde", (114,), 10 ** 9) == 1.0


# -- recompute and export: the statistics never carry the factor ---------------------------
def test_recompute_and_export_ignore_a_candidate_factor(tmp_path, monkeypatch):
    """The frozen PR 10B story with 31 checked auctions whose candidate is 2:
    statistics, export and every table but the sale check rows are those of
    the previous main (golden digests); offline, the legacy rule would have
    changed them."""
    import flag_off_scenario
    from auction_forever import history
    from test_flag_off_equivalence import GOLDEN, _legacy_sale_check_detail
    monkeypatch.setattr(history, "REAPPEAR_FIX", False)
    monkeypatch.setattr(checks, "_post_rows", lambda *a: _rows(31, sold=31, counted=10))
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))["digests"]
    ours = flag_off_scenario.run(tmp_path / "a" / "history.db")
    assert ours["statistics"] == golden["statistics"] and ours["export"] == golden["export"]
    assert {k for k in ours if ours[k] != golden[k]} == {"stats.kpi_checks"}
    db = history.HistoryDB(tmp_path / "a" / "history.db")
    details = _legacy_sale_check_detail(db.conn)
    assert all(d["candidate"] == 2.0 and d["applied"] == 1.0 for d in details.values())
    db.close()
    # the same story under the legacy rule: the factor 2 reaches the statistics
    monkeypatch.setattr(checks, "sale_check", df.legacy_sale_check)
    legacy = flag_off_scenario.run(tmp_path / "b" / "history.db")
    assert legacy["statistics"] != golden["statistics"]


# -- review P1-84: historical and offline application provenance ----------------------------
def _total(conn):
    return next(r for r in checks.rows(conn, "eu", "pve_horde", "sale_check")
                if r["part"] == "total")


def test_offline_scenarios_record_what_they_really_apply(conn, monkeypatch):
    monkeypatch.setattr(checks, "_post_rows", lambda *a: _rows(189, sold=60, counted=45))
    with df.factor_mode("historical", "off") as eff:
        f = checks.sale_check(conn, "eu", "pve_horde", (114,), 10 ** 9)
    d = _total(conn)["detail"]
    assert f == pytest.approx(60 / 45) == pytest.approx(d["applied"])
    assert d["application_policy"] == "offline_legacy" and d["candidate"] == pytest.approx(f)
    assert eff["d1_applied"].startswith("offline_legacy")
    assert eff["production_D1_APPLIED"] == 1.0
    assert "offline scenario" in checks_guide.sale_check(
        {"sale_check": checks.rows(conn, "eu", "pve_horde", "sale_check")}).text
    # below the minimum the legacy rule applies nothing, and says so
    monkeypatch.setattr(checks, "_post_rows", lambda *a: _rows(10, sold=8, counted=4))
    with df.factor_mode("historical", "off"):
        assert checks.sale_check(conn, "eu", "pve_horde", (114,), 10 ** 9) is None
    assert _total(conn)["detail"]["applied"] == 1.0
    with df.factor_mode("off", "off") as eff:
        assert checks.sale_check(conn, "eu", "pve_horde", (114,), 10 ** 9) is None
    assert _total(conn)["detail"] == {"factor_mode": "off", "applied": 1.0,
                                      "application_policy": "offline_off"}
    assert eff["d1_applied"].startswith("offline_off")
    # back in production: neutral, the same evidence
    monkeypatch.setattr(checks, "_post_rows", lambda *a: _rows(189, sold=60, counted=45))
    assert checks.sale_check(conn, "eu", "pve_horde", (114,), 10 ** 9) == 1.0
    d = _total(conn)["detail"]
    assert d["application_policy"] == "neutral" and d["applied"] == 1.0
    assert d["candidate"] == pytest.approx(60 / 45)


def test_weighted_offline_mode_records_its_factor(conn, monkeypatch):
    monkeypatch.setattr(df, "sample", lambda *a: [])
    monkeypatch.setattr(df, "engine_variants",
                        lambda rows: {"count_weighted": 3.0, "used": 40, "true_sold": 30,
                                      "expected_sold": 10.0, "counted_sold": 12,
                                      "excluded": 0})
    with df.factor_mode("weighted", "off"):
        f = checks.sale_check(conn, "eu", "pve_horde", (114,), 10 ** 9)
    d = _total(conn)["detail"]
    assert f == 2.0 == d["applied"] and d["application_policy"] == "offline_weighted"


def test_historical_manifests_are_not_rewritten():
    """The stored 10F/10E run identities stay as recorded: the pinned S0r hash
    and the 10E results hash are unchanged constants."""
    assert df.S0R_CONTENT_SHA256.startswith("5645cfd5")
    assert df.LABEL_BASELINE["results_sha256"].startswith("0b0f2b71")


# -- review P1-85: unavailable evidence is not an empty sample -------------------------------
def _db(tmp_path):
    from auction_forever.history import HistoryDB
    return HistoryDB(tmp_path / "history.db")


def _schema_of(conn, table):
    for schema in [r[1] for r in conn.execute("PRAGMA database_list")]:
        if conn.execute(f"SELECT 1 FROM {schema}.sqlite_master WHERE type='table'"
                        " AND name=?", (table,)).fetchone():
            return schema
    raise AssertionError(table)


def test_empty_evidence_is_no_observations(tmp_path):
    db = _db(tmp_path)
    assert checks.sale_check(db.conn, "eu", "pve_horde", (114,), 10 ** 9) == 1.0
    assert _total(db.conn)["detail"]["status"] == "no_observations"
    db.close()


@pytest.mark.parametrize("table", checks.EVIDENCE_TABLES)
def test_a_failing_evidence_query_is_unavailable(tmp_path, table):
    db = _db(tmp_path)
    # a current-looking diagnostic from an earlier run
    db.conn.execute("INSERT INTO kpi_checks VALUES ('eu', 'pve_horde', 'sale_check', 'total',"
                    " 40, 0.7, 1.5, '{}', 1)")
    db.conn.execute(f"DROP TABLE {_schema_of(db.conn, table)}.{table}")
    assert checks.sale_check(db.conn, "eu", "pve_horde", (114,), 10 ** 9) == 1.0
    rows = checks.rows(db.conn, "eu", "pve_horde", "sale_check")
    assert len(rows) == 1 and rows[0]["cases"] == 0 and rows[0]["value2"] is None
    d = rows[0]["detail"]
    assert d["status"] == "unavailable" and d["applied"] == 1.0
    assert "could not read" in checks_guide.sale_check({"sale_check": rows}).text
    db.close()
