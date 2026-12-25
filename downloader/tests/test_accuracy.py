"""App accuracy, G2 (report 41): the card registry (accuracy.py) and the page
(status strip + five tabs + Learn). The cards of the old page show the same
readings and tables as on main d6a8669 (golden file); no card is green without
data; stale cards say so; no control changes a setting, price, model or
policy."""
import json
import os
import sqlite3
from pathlib import Path

import pytest
from test_checks_page import RESULT

from auction_forever import accuracy, kpisnapshot, readiness10g, reconfigure
from auction_forever import checks_guide as guide

# The golden tables were recorded with the light theme's orange of that time
# (#b45309). UX N-02 darkened it for contrast (UX-030): only that colour is
# translated, every number and text is compared as recorded. The new value is
# hard-coded (not read from theme.LIGHT) so this test does not follow a later,
# accidental change of the token; test_theme_tokens.py pins it as well.
LIGHT_ORANGE_N02 = "#a14a00"
GOLDEN = json.loads((Path(__file__).parent / "data" / "accuracy_golden_d6a8669.json")
                    .read_text(encoding="utf-8").replace("#b45309", LIGHT_ORANGE_N02))
NOW = 1_800_000_000
READY = {"computed": True, "computed_at": NOW - 3600, "region": "eu",
         "track_status": {"C": {"status": "not_evaluable", "confirmatory_eligible": 0,
                                "why": "no record version provides the forecast source"},
                          "D": {"status": "not_evaluable", "why": "gear chances not recorded"},
                          "E": {"status": "not_evaluable", "why": "champion not built"}},
         "project_status": "not_evaluable", "gate": {"project_ready": False},
         "global_reasons": ["0 journal decisions"], "manifest_level": "design",
         "report_sha256": "ab" * 32, "note": "live database (display only)"}
RUN = {"published_at": NOW - 7200, "computed_at": NOW - 7300, "app_version": "2.0.535",
       "settings_hash": "h1"}
FULL = {**RESULT, "run": RUN, "global_run": RUN,
        "settings_hash": "h1", "gold": {"rows": 120, "characters": 3, "last_at": NOW - 600},
        "readiness": READY}


# -- the registry -------------------------------------------------------------------------
def test_every_card_declares_source_class_freshness_and_missing_text():
    tabs = {t for t, _n, _q in accuracy.TABS}
    assert [n for _t, n, _q in accuracy.TABS] == ["Market data", "Forecasts", "Strategy",
                                                  "Economic performance", "Model Lab"]
    assert len({c.key for c in accuracy.CARDS}) == len(accuracy.CARDS)
    for c in accuracy.CARDS:
        assert c.tab in tabs and c.title and c.source, c.key
        assert c.evidence in accuracy.CLASSES, c.key
        assert isinstance(c.freshness, int) and (c.freshness > 0 or
                                                 c.freshness == accuracy.STATIC), c.key
        if c.key != "review":      # a static registry: it always has its content
            assert c.missing.startswith("["), c.key
        if c.arrives:
            assert c.arrives in c.missing or "instrumentation" in c.missing, c.key
        if c.block:
            assert c.block in guide.BLOCKS and c.block == c.key, c.key
    # every check of the old page is a card, in its approved tab
    old = [k for _t, _x, ks in guide.GROUPS for k in ks]
    assert sorted(old) == sorted(c.key for c in accuracy.CARDS if c.block)
    tab_of = {c.key: c.tab for c in accuracy.CARDS}
    assert tab_of["sale_check"] == tab_of["hidden_flow"] == tab_of["intrahour"] == "market"
    assert tab_of["holdout"] == tab_of["tiers"] == tab_of["promised"] == "forecasts"
    assert {tab_of[k] for k in ("backtest", "ab", "abr", "by_mode", "review")} == {"strategy"}
    assert tab_of["readiness"] == tab_of["champion"] == tab_of["challengers"] == "lab"


def test_classes_follow_report_39():
    ev = {c.key: c.evidence for c in accuracy.CARDS}
    assert ev["sale_check"] == ev["hidden_flow"] == "Diagnostic"
    assert ev["intrahour"] == "Operational"
    assert ev["backtest"] == ev["holdout"] == ev["tiers"] == "Exploratory"
    assert ev["ab"] == ev["abr"] == "Pilot"
    assert ev["promised"] == ev["by_mode"] == "Monitoring"
    assert ev["gold"] == "Measured"
    assert "Confirmatory" in accuracy.CLASSES
    assert not any(c.evidence == "Confirmatory" for c in accuracy.CARDS)   # none exists yet


def test_no_card_is_green_or_ok_without_data():
    for r in ({}, {"readiness": {"computed": False}}):
        for c in accuracy.CARDS:
            if c.key in ("review", "tracks"):
                continue
            st = accuracy.state(c, r, now=NOW)
            assert st.tone != "green" and st.mark != accuracy.OK and not st.has_data, c.key
            if st.mark == accuracy.ATTENTION:     # a warning about the missing data itself
                assert c.key == "intrahour" and "No in-game scans" in st.text
            else:
                assert st.tone is None and st.text == st.line == c.missing, c.key
    st = accuracy.state(accuracy.BY_KEY["hidden_flow"], {}, now=NOW)
    assert st.mark == accuracy.OFF


def test_diagnostic_exploratory_and_pilot_readings_are_never_called_fine():
    green = guide.Verdict(headline="x", text="fine", tone="green")
    for c in accuracy.CARDS:
        if c.block and c.evidence in accuracy.NEVER_FINE:
            st = accuracy.state(c, RESULT, green, now=NOW)
            if st.has_data:
                assert st.tone is None and st.mark != accuracy.OK, c.key
    # an operational reading is [OK] but shown neutral, never green (report 39 §6.4 rev 2)
    st = accuracy.state(accuracy.BY_KEY["intrahour"], RESULT, now=NOW)
    assert guide.verdicts(RESULT)["intrahour"].tone == "green"
    assert st.tone is None and st.mark == accuracy.OK
    assert st.line.startswith("[OK] Measured: ")


def test_stale_cards_say_so_with_their_age():
    card = accuracy.BY_KEY["backtest"]
    fresh = accuracy.state(card, {**RESULT, "vintage": {"backtest": NOW - 3600}}, now=NOW)
    assert not fresh.stale and "computed" in fresh.vintage
    old = accuracy.state(card, {**RESULT, "vintage": {"backtest": NOW - 5 * 86400}}, now=NOW)
    assert old.stale and old.mark == accuracy.STALE and old.tone == "orange"
    assert old.line.startswith("[!] Stale: 5 days old (limit 2 days). ")
    red = guide.Verdict(headline="x", text="bad", tone="red")
    assert accuracy.state(card, {**RESULT, "vintage": {"backtest": NOW - 5 * 86400}}, red,
                          now=NOW).tone == "red"          # stale never softens a red reading
    gold = accuracy.state(accuracy.BY_KEY["gold"], {**FULL, "gold": {
        "rows": 3, "characters": 1, "last_at": NOW - 3 * 86400}}, now=NOW)
    assert gold.stale


def test_readiness_states_and_the_strip():
    strip = dict(accuracy.strip({}, now=NOW))
    assert strip["Statistics"] == "[?] No statistics run yet for this market"
    assert strip["Global"] == "[?] No statistics run yet"
    assert strip["Recorded forecasts"] == "[?] Not computed yet: open Model Lab"
    assert strip["Readiness"] == "[?] Not computed yet"
    assert strip["Confirmatory evaluations"] == "none" and not readiness10g.APPROVED_MANIFESTS
    strip = dict(accuracy.strip(FULL, "Horde", now=NOW))
    assert strip["Statistics"].startswith("Horde: last statistics run ")
    assert strip["Global"].startswith("newest run of any market ")
    assert strip["Readiness"].startswith("NOT READY")
    assert strip["Recorded forecasts"].startswith("0 confirmatory-eligible")
    rec = accuracy.state(accuracy.BY_KEY["recorded"], FULL, now=NOW)
    assert rec.mark == accuracy.UNKNOWN and rec.text.startswith("Not measurable yet")
    gate = accuracy.state(accuracy.BY_KEY["readiness"], FULL, now=NOW)
    assert gate.text.startswith("NOT READY") and gate.tone is None
    failed = accuracy.state(accuracy.BY_KEY["readiness"],
                            {"readiness": {"computed": False, "error": "boom"}}, now=NOW)
    assert failed.mark == accuracy.FAILED and "boom" in failed.text
    strip = dict(accuracy.strip({"readiness": {"computed": False, "error": "boom"}}, now=NOW))
    assert strip["Readiness"] == strip["Recorded forecasts"] == "[X] Failed: boom"


def test_extra_sources_are_read_only_and_tolerate_missing_tables():
    conn = sqlite3.connect(":memory:")
    assert accuracy.vintages(conn, "eu", "m") == {}
    assert accuracy.last_run(conn, "eu", "m") == {} == accuracy.global_run(conn)
    assert accuracy.gold(conn, "eu") == {}
    conn.executescript(
        "CREATE TABLE kpi_checks (region, scope, kind, part, cases, value, value2, detail,"
        " computed_at);"
        "INSERT INTO kpi_checks VALUES ('eu','m','backtest','x',1,1,1,NULL,100),"
        " ('eu','m','backtest','y',1,1,1,NULL,200), ('eu','m','grade_tier','A',1,1,1,NULL,50);"
        "CREATE TABLE kpi_snapshot_runs (run_id, started_at, computed_at, published_at,"
        " app_version, settings_hash, settings, scopes, status);"
        "INSERT INTO kpi_snapshot_runs VALUES ('a',1,2,3,'2.0.1','h','{}','[]','published'),"
        " ('b',4,5,6,'2.0.2','k','{}','[]','published');"
        "CREATE TABLE gold_ledger (region, character, at);"
        "INSERT INTO gold_ledger VALUES ('eu','a',10),('eu','b',30),('us','c',99);")
    before = conn.total_changes
    assert accuracy.vintages(conn, "eu", "m") == {"backtest": 200, "grade_tier": 50,
                                                 "tiers": 50}
    assert accuracy.global_run(conn)["app_version"] == "2.0.2"
    assert accuracy.last_run(conn, "eu", "m") == {}     # no per-market records yet
    assert accuracy.gold(conn, "eu") == {"rows": 2, "characters": 2, "last_at": 30}
    assert conn.total_changes == before
    conn.executescript(
        "CREATE TABLE kpi_market_runs (region, scope, run_id, computed_at, published_at);"
        "INSERT INTO kpi_market_runs VALUES ('eu','m','a',2,3);")
    before = conn.total_changes
    assert accuracy.last_run(conn, "eu", "m")["app_version"] == "2.0.1"   # this market's
    assert accuracy.last_run(conn, "eu", "other") == {}   # never another market's run
    assert conn.total_changes == before


# -- the page ---------------------------------------------------------------------------
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture()
def page():
    pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)
    from PySide6.QtWidgets import QApplication

    from auction_forever.gui.page_checks import ChecksPage
    QApplication.instance() or QApplication([])

    class Shared:
        def go(self, key):
            self.went = key

    shared = Shared()
    shared.data = shared.prefs = None
    p = ChecksPage(shared)
    yield p
    p.close()


def _old(label_text: str) -> str:
    """The old page's text without its icon (● ▲ ■ ○ then one or two spaces)."""
    return label_text[1:].lstrip()


@pytest.mark.parametrize("name", ["full", "empty"])
def test_numbers_equal_the_old_page(page, name):
    page.show_checks(RESULT if name == "full" else {})
    gold = GOLDEN[name]
    for key, g in gold.items():
        if key == "_decisions":
            assert page.decisions.text() == g
            continue
        b = page.blocks[key]
        assert b.data.text() == g["data"], key            # the same table, cell by cell
        assert g["tile_sub"] == _old(g["verdict"]), key   # the golden file is consistent
        warned = g["verdict"][0] in "▲■"
        if g["data"] or warned:
            assert b.verdict.text().endswith(": " + g["tile_sub"]), key   # the same reading
            head = _old(g["tile_value"])
            assert b.value.text() == ("" if head == "–" else head), key   # the same number
        else:
            assert b.verdict.text() == accuracy.BY_KEY[key].missing, key
            assert b.value.text() == "", key


def test_each_tab_shows_its_cards(page):
    page.show_checks(FULL)
    names = [page.tabs.tabText(i) for i in range(page.tabs.count())]
    assert names == ["Market data", "Forecasts", "Strategy", "Economic performance",
                     "Model Lab", "Learn"]
    for i in range(page.tabs.count()):
        page.tabs.setCurrentIndex(i)
        assert page.tabs.currentIndex() == i and page.tabs.currentWidget() is not None
    for key, block in page.blocks.items():
        assert block.verdict.text().strip(), key
    assert "2.0.535" in page.blocks["champion"].data.text()
    assert "NOT READY" in page.blocks["readiness"].verdict.text()
    assert "Window" in page.blocks["review"].data.text()
    assert "none" in page.strip["Confirmatory evaluations"].text()
    page.go_to("promised")
    assert page.tabs.tabText(page.tabs.currentIndex()) == "Forecasts"


def test_no_control_changes_a_setting_price_model_or_policy(page):
    from PySide6.QtWidgets import QAbstractButton, QTabBar

    from auction_forever import tuning
    page.show_checks(FULL)
    allowed = {"Formulas && methodology", "Validation Center", "Compute readiness",
               "What would settle this?", "Reconfigure (operational)", "i", "More \u25b8"}
    texts = {b.text() for b in page.findChildren(QAbstractButton)
             if not isinstance(b.parent(), QTabBar)}       # Qt's own tab scroll arrows
    assert texts <= allowed, texts - allowed
    # the only buttons that open something with settings are the G1 windows: read-only for
    # every rule but the operational in-game timing (tests/test_reconfigure.py)
    for key, block in page.blocks.items():
        if block.reconfigure.text() == "Reconfigure (operational)":
            assert key in reconfigure.OPERATIONAL
    before = (kpisnapshot.settings_hash(), dict(tuning.current()))
    page.shared.go = lambda key: None
    for b in page.findChildren(QAbstractButton):
        if b.text() in ("Formulas && methodology", "Validation Center"):
            b.click()
    assert (kpisnapshot.settings_hash(), dict(tuning.current())) == before


def test_missing_data_on_the_page_is_never_green(page):
    page.show_checks({})
    for key, block in page.blocks.items():
        if key in ("review", "tracks"):     # registries: their content is the definitions
            continue
        assert block.verdict.objectName() != "Good", key
        if block.verdict.objectName() != "Plain":         # only a warning about the gap
            assert key == "intrahour", key
        assert not block.data.text(), key


def test_the_loader_on_a_real_database_adds_only_read_only_extras(tmp_path):
    from test_market import make_db
    md = make_db(tmp_path)
    market = md.markets()[0]["market"]
    old = md.checks(market)
    new = md.accuracy(market)
    for key, value in old.items():          # the same figures as the old page's loader
        assert new[key] == value, key
    assert set(new) - set(old) == {"vintage", "run", "global_run", "gold",
                                         "settings_hash"}
    assert new["settings_hash"] == kpisnapshot.settings_hash()
    assert isinstance(new["vintage"], dict) and isinstance(new["gold"], dict)


def test_a_readiness_result_of_another_region_is_not_shown(page):
    class Data:
        region = "us"
    page.shared.data = Data()
    page.readiness = READY                    # computed for region "eu"
    page.show_checks(RESULT)
    assert "readiness" not in page.result
    assert page.blocks["readiness"].verdict.text().startswith("[?] Not computed yet")
    Data.region = "eu"
    page.show_checks(RESULT)
    assert page.blocks["readiness"].verdict.text().startswith("[!] Attention: NOT READY")


# -- review R1 of PR 143 (PO 18-12-2026): the statistics run of the market in view -------
def _runs_db(path, global_too=True):
    """Two markets: 'a' has a run of its own (day 1); 'b' has none, while a newer
    run of another market exists (day 3, market 'c')."""
    conn = sqlite3.connect(path)
    conn.executescript(
        "CREATE TABLE kpi_snapshot_runs (run_id TEXT PRIMARY KEY, started_at, computed_at,"
        " published_at, app_version, settings_hash, settings, scopes, status);"
        "CREATE TABLE kpi_market_runs (region, scope, run_id, computed_at, published_at,"
        " PRIMARY KEY (region, scope, run_id));")
    day = 86400
    conn.execute("INSERT INTO kpi_snapshot_runs VALUES ('r1', ?, ?, ?, '2.0.530', 'h1', '{}',"
                 " '[]', 'published')", (NOW - 3 * day, NOW - 3 * day + 60, NOW - 3 * day + 90))
    conn.execute("INSERT INTO kpi_market_runs VALUES ('eu', 'a', 'r1', ?, ?)",
                 (NOW - 3 * day + 60, NOW - 3 * day + 90))
    if global_too:
        conn.execute("INSERT INTO kpi_snapshot_runs VALUES ('r3', ?, ?, ?, '2.0.535', 'h3',"
                     " '{}', '[]', 'published')", (NOW - day, NOW - day + 60, NOW - day + 90))
        conn.execute("INSERT INTO kpi_market_runs VALUES ('eu', 'c', 'r3', ?, ?)",
                     (NOW - day + 60, NOW - day + 90))
    conn.commit()
    return conn


def test_r1_strip_shows_the_run_of_the_market_in_view_or_none(tmp_path):
    conn = _runs_db(tmp_path / "a.db")
    a = {"run": accuracy.last_run(conn, "eu", "a"), "global_run": accuracy.global_run(conn)}
    b = {"run": accuracy.last_run(conn, "eu", "b"), "global_run": accuracy.global_run(conn)}
    assert a["run"]["run_id"] == "r1" and b["run"] == {}
    assert a["global_run"]["run_id"] == b["global_run"]["run_id"] == "r3"   # newer, global
    sa, sb = dict(accuracy.strip(a, "A", now=NOW)), dict(accuracy.strip(b, "B", now=NOW))
    assert sa["Statistics"].startswith("A: last statistics run ") and "(2 days ago)" in \
        sa["Statistics"]
    assert sb["Statistics"] == "[?] No statistics run yet for this market (B)"
    assert sa["Global"] == sb["Global"] and "(23 h ago)" in sb["Global"]
    assert sb["Global"].startswith("newest run of any market ")
    # no global run at all: both say so
    conn2 = _runs_db(tmp_path / "b.db", global_too=False)
    conn2.execute("DELETE FROM kpi_market_runs")
    conn2.execute("DELETE FROM kpi_snapshot_runs")
    none = {"run": accuracy.last_run(conn2, "eu", "a"), "global_run": accuracy.global_run(conn2)}
    s = dict(accuracy.strip(none, "A", now=NOW))
    assert s["Statistics"] == "[?] No statistics run yet for this market (A)"
    assert s["Global"] == "[?] No statistics run yet"
    st = accuracy.state(accuracy.BY_KEY["champion"], none, now=NOW)
    assert st.text == "[?] No snapshot yet" and st.tone is None
    # older data without per-market records: the same rule (never another market's run)
    conn2.execute("INSERT INTO kpi_snapshot_runs VALUES ('old', 1, 2, 3, '1.0', 'h', '{}',"
                  " '[]', 'published')")
    assert accuracy.last_run(conn2, "eu", "a") == {} and \
        accuracy.global_run(conn2)["run_id"] == "old"


def test_r1_switching_markets_on_the_page(page, tmp_path):
    from auction_forever import markets
    conn = _runs_db(tmp_path / "a.db")

    class Ctx:
        market = ""
    page.shared.ctx = Ctx()
    seen = {}
    for scope in ("a", "b", "a"):
        Ctx.market = scope
        result = {**RESULT, "run": accuracy.last_run(conn, "eu", scope),
                  "global_run": accuracy.global_run(conn)}
        page.show_checks(result)
        seen[scope] = page.strip["Statistics"].text()
        name = markets.name(scope) if markets.is_market(scope) else scope
        if scope == "a":
            assert f"{name}: last statistics run" in seen[scope]
        else:
            assert "No statistics run yet for this market" in seen[scope]
            assert "last statistics run" not in seen[scope]
        assert "newest run of any market" in page.strip["Global"].text()
        # the 24 cards keep their figures, and nothing without data is green
        for key, g in GOLDEN["full"].items():
            if key != "_decisions":
                assert page.blocks[key].data.text() == g["data"], key
        for key, block in page.blocks.items():
            if not block.data.text():
                assert block.verdict.objectName() != "Good", key
    assert seen["a"] != seen["b"]
