"""The decision journal, app side (decisionjournal.py, Phase 0 PR 6)."""

import json
import sys
from pathlib import Path

import pytest

from auction_forever import broker_export as be
from auction_forever import dbfiles, decisionjournal as dj, luacheck, migrations, ownresults
from auction_forever.history import HistoryDB

T0 = 1767225600
INSTALL = "ab12cd34ef01"
SESSION = "6955b500-3-0a"
ADDON = Path(__file__).resolve().parents[2] / "addon"


def esc(v):
    if v is None:
        return ""
    text = str(v) if not isinstance(v, float) or v != int(v) else str(int(v))
    if isinstance(v, float) and v != int(v):
        text = f"{v:.4f}"
    return (text.replace("%", "%25").replace("|", "%7C").replace("\n", "%0A")
            .replace("\r", "%0D"))


def rec(seq, session=SESSION, install=INSTALL, t=T0, item=2589, qty=5, price=1000, ps=None,
        ex="posted", char="Tester-Firemaw", opp=1, **kw):
    f = {"v": 1, "d": f"{install}:{session}:{seq}", "o": f"{install}:{session}:o{opp}",
         "oat": t - 30 if t else None, "orv": 0, "c": char, "t": t, "m": "pve_horde", "i": item, "s": None,
         "rk": "POST", "rp": price, "rd": 24, "a": "POST", "ap": price, "aq": qty, "ad": 24,
         "ps": ps if ps is not None else seq, "ex": ex, "rc": "APP_PRICE", "av": "2.8.0",
         "ah": "0badf00d", "ta": T0 - 600, "tl": T0 - 900, "mv": "6/2.0.400/1234abcd/"}
    f.update(kw)
    return "|".join(esc(f.get(name)) for name in dj.FIELDS)


def saved(records=(), overflow=(), posts=(), install=INSTALL):
    def lua(s):
        return json.dumps(s)
    ring = ", ".join(lua(r) for r in records)
    over = ", ".join(lua(o) for o in overflow)
    log = " ".join(posts)
    return (f'PriceBrokerForeverDB = {{ ["postLog"] = {{ {log} }}, ["dj"] = {{ ["v"] = 1,'
            f' ["install"] = "{install}", ["ring"] = {{ {ring} }},'
            f' ["overflow"] = {{ {over} }} }} }}').encode()


def post(seq, at=T0 + 2, price=1000, qty=5, item=2589, char="Tester", realm="Firemaw"):
    return (f'{{ ["seq"] = {seq}, ["at"] = {at}, ["itemID"] = {item}, ["quantity"] = {qty},'
            f' ["unitPrice"] = {price}, ["duration"] = 3, ["deposit"] = 50,'
            f' ["character"] = "{char}", ["realm"] = "{realm}", ["status"] = "posted",'
            f' ["market"] = "pve_horde" }},')


def run(db, data, now=T0 + 60):
    raw = ownresults.read_broker(data)
    ownresults.import_broker(db.conn, raw, "eu", now=now)
    return dj.import_journal(db.conn, raw, "eu", now=now)


@pytest.fixture
def db(tmp_path):
    d = HistoryDB(tmp_path / "history.db")
    yield d
    d.close()


def decisions(db):
    return db.conn.execute("SELECT decision_id, action, rec_price, action_price, exec_result,"
                           " post_link FROM dj_decision ORDER BY seq").fetchall()


def gaps(db, resolved=False):
    sql = "SELECT session, seq_from, seq_to, cause, n FROM dj_gap"
    if not resolved:
        sql += " WHERE resolved_at IS NULL"
    return db.conn.execute(sql + " ORDER BY session, seq_from, cause").fetchall()


# -- the record ---------------------------------------------------------------------------
def test_parse_reads_every_field_and_keeps_unknown_empty():
    r = dj.parse(rec(3, s="of the Bear|x%", p=0.62, ph=8, b=None))
    assert (r["install"], r["session"], r["seq"]) == (INSTALL, SESSION, 3)
    assert r["s"] == "of the Bear|x%"                      # escaping round trip
    assert r["p"] == pytest.approx(0.62) and r["ph"] == 8
    assert r["b"] is None and r["ub"] is None and r["dd"] is None   # unknown: None, never 0


@pytest.mark.parametrize("bad", [
    "1|x",                                                   # too few fields
    rec(1).replace("|POST|", "|SELL|", 2).replace("|SELL|", "|POST|", 1),   # unknown action
    rec(1, ap="12a"),                                        # not a number
    rec(1, ap="nan"),
    rec(1, a=None),                                          # required field empty
    rec(1, c="Tester"),                                      # no realm
    rec(1, rc="APP_PRICE,MADE_UP"),                          # outside the closed list
    rec(1, p=1.5),
    "x" + rec(1),
    rec(1).replace(f"{INSTALL}:{SESSION}:1", "no-id"),
])
def test_malformed_records_are_refused(bad):
    with pytest.raises(dj.Malformed):
        dj.parse(bad)


def test_a_newer_layout_is_read_for_the_known_fields():
    r = dj.parse("2" + rec(1)[1:] + "|extra|more")
    assert r["newer"] and r["seq"] == 1


# -- import ---------------------------------------------------------------------------------
def test_import_is_idempotent_and_order_free(db, tmp_path):
    data = saved([rec(1), rec(2, price=1100, a="OVERRIDE", rp=1000)], posts=[post(1), post(2, price=1100)])
    first = run(db, data)
    assert (first.new, first.duplicates, first.linked) == (2, 0, 2)
    rows = db.conn.execute("SELECT * FROM dj_decision ORDER BY seq").fetchall()
    again = run(db, data, now=T0 + 999)
    assert (again.new, again.duplicates, again.linked) == (0, 2, 0)
    assert db.conn.execute("SELECT * FROM dj_decision ORDER BY seq").fetchall() == rows
    # the recommendation is kept apart from what was done
    assert decisions(db)[1][1:4] == ("OVERRIDE", 1000, 1100)
    # another database, the records in reverse order: the same rows but imported_at
    other = HistoryDB(tmp_path / "o" / "history.db")
    run(other, saved([rec(2, price=1100, a="OVERRIDE", rp=1000), rec(1)],
                     posts=[post(2, price=1100), post(1)]))
    strip = [r[:9] + r[10:] for r in rows]
    got = other.conn.execute("SELECT * FROM dj_decision ORDER BY seq").fetchall()
    assert [r[:9] + r[10:] for r in got] == strip
    other.close()


def test_a_different_record_under_a_stored_id_never_replaces_it(db):
    run(db, saved([rec(1)]))
    rep = run(db, saved([rec(1, price=1234)]))
    assert rep.conflicts == 1 and rep.new == 0
    assert db.conn.execute("SELECT action_price FROM dj_decision").fetchall() == [(1000,)]
    (detail,) = db.conn.execute("SELECT detail FROM dj_gap WHERE cause='conflict'").fetchone()
    assert json.loads(detail)["other"] == rec(1, price=1234)


def test_malformed_lines_are_kept_as_gaps_and_the_rest_imported(db):
    rep = run(db, saved([rec(1), rec(2, ap="x"), 42, rec(3)], overflow=["junk"]))
    assert rep.new == 2 and rep.malformed == 3
    causes = [g[3] for g in gaps(db)]
    assert causes.count("malformed") == 3
    # seq 2 did not read but its id did: a known cause, not an unknown gap
    assert "unknown" not in causes


def test_overflow_covers_a_gap_and_a_missing_number_is_unknown(db):
    rep = run(db, saved([rec(1), rec(4), rec(6)], overflow=[f"{SESSION}|2|3|2|full"]))
    assert rep.overflow_lines == 1
    assert gaps(db) == [(SESSION, 2, 3, "full", 2), (SESSION, 5, 5, "unknown", 1)]
    assert any("full" in w for w in rep.warnings) and any("no known cause" in w for w in rep.warnings)


def test_an_unknown_gap_filled_later_is_resolved_never_deleted(db):
    run(db, saved([rec(1), rec(3)]))
    assert gaps(db) == [(SESSION, 2, 2, "unknown", 1)]
    run(db, saved([rec(1), rec(2), rec(3)]))
    assert gaps(db) == []
    assert gaps(db, resolved=True) == [(SESSION, 2, 2, "unknown", 1)]


def test_overflow_lines_that_grew_and_folded_lines(db):
    run(db, saved([rec(1)], overflow=[f"{SESSION}|2|2|1|full"]))
    run(db, saved([rec(1)], overflow=[f"{SESSION}|2|5|4|full", "*|0|0|7|folded"]))
    assert gaps(db) == [("*", 0, 0, "folded", 7), (SESSION, 2, 5, "full", 4)]


def test_sessions_and_installs_are_apart(db):
    # same seq in two sessions, two installs, same character name on two realms
    run(db, saved([rec(1), rec(1, session="6955b500-4-11"),
                   rec(1, install="ffff0000aaaa", char="Tester-Nethergarde")]))
    assert db.conn.execute("SELECT COUNT(*) FROM dj_decision").fetchone()[0] == 3
    assert gaps(db) == []


# -- links to posts -------------------------------------------------------------------------
def test_a_decision_links_to_its_one_post(db):
    run(db, saved([rec(1, ps=7)], posts=[post(7)]))
    row = db.conn.execute("SELECT post_link, post_ident, post_posted_at FROM dj_decision").fetchone()
    assert row == ("unique", "s7.0", T0 + 2)
    assert db.conn.execute("SELECT decision_id FROM my_posts").fetchone()[0] == \
        f"{INSTALL}:{SESSION}:1"


def test_no_link_without_the_post_and_a_link_once_it_arrives(db):
    run(db, saved([rec(1, ps=7)]))
    assert decisions(db)[0][5] == "none"
    run(db, saved([rec(1, ps=7)], posts=[post(7)]))
    assert decisions(db)[0][5] == "unique"


def test_never_a_link_when_several_posts_fit(db):
    # a restored saved file numbered its posts again: two posts with seq 7 fit
    run(db, saved([rec(1, ps=7)], posts=[post(7), post(7, at=T0 + 3)]))
    assert decisions(db)[0][5] == "ambiguous"
    assert db.conn.execute("SELECT COUNT(*) FROM my_posts WHERE decision_id IS NOT NULL"
                           ).fetchone()[0] == 0


def test_another_realm_or_too_late_is_not_the_post(db):
    run(db, saved([rec(1, ps=7)], posts=[post(7, realm="Nethergarde"),
                                         post(7, at=T0 + 4000, price=1000)]))
    assert decisions(db)[0][5] == "none"


def test_decisions_that_did_not_post_are_not_linked(db):
    run(db, saved([rec(1, ex="cancelled", ps=None)], posts=[post(1)]))
    assert decisions(db)[0][4:] == ("cancelled", "not_posted")


def test_the_opportunity_is_stored_and_closed_by_the_post(db):
    run(db, saved([rec(1, orv=3), rec(2, opp=2, op=f"{INSTALL}:{SESSION}:o1", ex="cancelled")]))
    rows = db.conn.execute("SELECT opportunity_id, parent_id, revisions, close_kind"
                           " FROM dj_opportunity ORDER BY opportunity_id").fetchall()
    assert rows == [(f"{INSTALL}:{SESSION}:o1", None, 3, "posted"),
                    (f"{INSTALL}:{SESSION}:o2", f"{INSTALL}:{SESSION}:o1", 0, None)]


# -- acknowledgement ------------------------------------------------------------------------
def test_ack_lists_exactly_the_stored_decisions(db):
    run(db, saved([rec(1), rec(2), rec(4), rec(1, session="s2")]))
    assert dj.ack_ranges(db.conn, "eu", now=T0 + 60) == {
        INSTALL: {SESSION: "1-2,4", "s2": "1"}}
    assert dj.ack_ranges(db.conn, "us", now=T0 + 60) == {}


def test_a_failed_import_stores_nothing_and_acks_nothing(db, monkeypatch):
    def boom(conn, region):
        raise RuntimeError("stopped half way")
    monkeypatch.setattr(dj, "link_posts", boom)
    with pytest.raises(RuntimeError):
        run(db, saved([rec(1), rec(2)]))
    assert db.conn.execute("SELECT COUNT(*) FROM dj_decision").fetchone()[0] == 0
    assert dj.ack_ranges(db.conn, "eu", now=T0 + 60) == {}
    # synchronous is back to NORMAL for the rest of the app
    assert db.conn.execute(f"PRAGMA {dbfiles.schema_of(db.conn, 'dj_decision')}.synchronous"
                           ).fetchone()[0] == 1


def test_the_import_commits_with_full_synchronous(db, monkeypatch):
    seen = []
    original = dj.link_posts

    def spy(conn, region):
        schema = dbfiles.schema_of(conn, "dj_decision")
        seen.append(conn.execute(f"PRAGMA {schema}.synchronous").fetchone()[0])
        return original(conn, region)
    monkeypatch.setattr(dj, "link_posts", spy)
    run(db, saved([rec(1)]))
    assert seen == [2]          # FULL


def test_a_restored_database_acks_less_and_reimports(tmp_path):
    data = saved([rec(1), rec(2)])
    newer = HistoryDB(tmp_path / "a" / "history.db")
    run(newer, data)
    assert dj.ack_ranges(newer.conn, "eu", now=T0 + 60) == {INSTALL: {SESSION: "1-2"}}
    newer.close()
    restored = HistoryDB(tmp_path / "b" / "history.db")       # a backup from before
    assert dj.ack_ranges(restored.conn, "eu", now=T0 + 60) == {}
    run(restored, data)                                        # the records kept in game
    assert dj.ack_ranges(restored.conn, "eu", now=T0 + 60) == {INSTALL: {SESSION: "1-2"}}
    restored.close()


def test_ack_and_provenance_go_to_the_price_file(db):
    run(db, saved([rec(1), rec(3)]))
    db.conn.execute("INSERT INTO item_kpis (region, scope, item_id, suffix, computed_at,"
                    " window_hours, price_8h_80, grade) VALUES ('eu','pve_horde',2589,'',?,336,1000,'A')",
                    (T0 - 100,))
    db.conn.execute("INSERT OR REPLACE INTO meta VALUES ('kpis_v2_computed_at', ?)", (str(T0 - 50),))
    db.conn.commit()
    data = be.collect(db.conn, "eu", now=T0)
    assert data["journalAck"] == {INSTALL: {SESSION: "1,3"}}
    # the settings of the run are unknown (published before PR 6): left out, never today's
    assert data["prov"] == {"appVersion": data["prov"]["appVersion"], "computedAt": T0 - 100,
                            "publishedAt": T0 - 50}
    db.conn.execute("INSERT OR REPLACE INTO meta VALUES ('kpis_v2_run', ?)",
                    (json.dumps({"run_id": "1-abc", "settings_hash": "abc"}),))
    data = be.collect(db.conn, "eu", now=T0)
    assert data["prov"]["settingsHash"] == "abc"
    text = be.to_lua(data)
    assert f'["{INSTALL}"] = {{ ["{SESSION}"] = "1,3" }},' in text
    assert luacheck.check(text).ok


# -- migration 23 ---------------------------------------------------------------------------
def test_migration_23_is_additive(tmp_path):
    path = tmp_path / "history.db"
    db = HistoryDB(path)
    ownresults.import_broker(db.conn, ownresults.read_broker(saved(posts=[post(1), post(2)])), "eu",
                             now=T0)
    c = db.conn
    schema = dbfiles.schema_of(c, "my_posts")
    for table in ("dj_opportunity", "dj_decision", "dj_outcome", "dj_gap"):
        c.execute(f"DROP TABLE {dbfiles.schema_of(c, table)}.{table}")
    c.execute(f"ALTER TABLE {schema}.my_posts DROP COLUMN decision_id")
    c.execute("UPDATE meta SET value='22' WHERE key='schema_version'")
    c.commit()
    before = c.execute("SELECT * FROM my_posts ORDER BY posted_at, ident").fetchall()
    db.close()
    db = HistoryDB(path)                                      # runs step 23
    c = db.conn
    assert migrations.version(c) == 23
    after = c.execute("SELECT * FROM my_posts ORDER BY posted_at, ident").fetchall()
    assert [r[:-1] for r in after] == before and all(r[-1] is None for r in after)
    for table in ("dj_opportunity", "dj_decision", "dj_outcome", "dj_gap"):
        assert dbfiles.schema_of(c, table) == dbfiles.schema_of(c, "my_posts")
    assert migrations.apply(c) == []
    db.close()


# -- constant budget ------------------------------------------------------------------------
def test_a_full_journal_costs_about_one_constant_per_record():
    """2,000 waiting records + 500 kept + 500 overflow lines: one constant each
    (plus a handful of keys), measured with the app's own Lua counter."""
    import random
    rnd = random.Random(1)
    records = [rec(n, price=rnd.randint(1, 10**7), t=T0 + n, ps=n, p=rnd.random(), ph=8,
                   b=rnd.randint(1, 10**7), ub=rnd.randint(0, 999), dd=rnd.random() * 100)
               for n in range(1, 2501)]
    over = [f"s{n}|{n}|{n}|1|full" for n in range(500)]
    empty = luacheck.check(saved([], []).decode()).constants
    full = luacheck.check(saved(records, over).decode()).constants
    assert full - empty <= 2500 + 500 + 10
    assert len(saved(records, over)) < 1_500_000


# -- end to end with the addon (lupa) -------------------------------------------------------
def test_records_written_by_the_addon_import_link_and_are_acknowledged(tmp_path):
    pytest.importorskip("lupa")
    sys.path.insert(0, str(ADDON / "tests"))
    from test_price_broker import BrokerTestCase  # noqa: E402

    class Game(BrokerTestCase):
        def runTest(self):
            pass

    game = Game()
    game.setUp()
    game.bag(0, 1, 2589, 20, name="Linen Cloth")
    game.lua.execute("Mock.commodity[2589] = true")
    game.open_ah()
    ui = game.ns.UI
    ui.tab.Click(ui.tab)
    rows = ui.bagList.data
    item = next(rows[i].item for i in range(1, len(rows) + 1)
                if rows[i].item and rows[i].item.name == "Linen Cloth")
    for qty in ("5", "3"):
        ui.SelectItem(ui, item)
        ui.d.qty.SetText(ui.d.qty, qty)
        ui.d.postButton.Click(ui.d.postButton)
    dump = game.lua.eval("""function(v)
        local function ser(x)
            if type(x) == "table" then
                local out = {}
                for k, w in pairs(x) do
                    local key = type(k) == "number" and ("[" .. k .. "]")
                        or ("[" .. string.format("%q", k) .. "]")
                    out[#out + 1] = key .. " = " .. ser(w)
                end
                return "{" .. table.concat(out, ", ") .. "}"
            elseif type(x) == "string" then
                return string.format("%q", x)
            end
            return tostring(x)
        end
        return ser(v)
    end""")
    text = "PriceBrokerForeverDB = " + dump(game.lua.globals().PriceBrokerForeverDB)
    db = HistoryDB(tmp_path / "history.db")
    raw = ownresults.read_broker(text.encode())
    ownresults.import_broker(db.conn, raw, "eu", now=T0 + 60)
    rep = dj.import_journal(db.conn, raw, "eu", now=T0 + 60)
    assert (rep.new, rep.malformed, rep.unknown_gaps, rep.linked) == (2, 0, 0, 2)
    assert db.conn.execute("SELECT COUNT(*) FROM my_posts WHERE decision_id IS NOT NULL"
                           ).fetchone()[0] == 2
    acks = dj.ack_ranges(db.conn, "eu", now=T0 + 60)
    session = game.ns.Journal.session
    assert list(acks.values()) == [{session: "1-2"}]
    # the ack as the app writes it is read by the addon
    lua_ack = be.to_lua({**be.collect(db.conn, "eu", now=T0), "markets": {}})
    start = lua_ack.index("  journalAck = {")
    block = lua_ack[start:lua_ack.index("\n  },", start) + 5]
    game.lua.execute("PriceBrokerForever_AppData." + block.strip().rstrip(","))
    first = game.lua.globals().PriceBrokerForeverDB.dj.ring[1]
    assert game.ns.Journal.IsAcked(game.lua.globals().PriceBrokerForever_AppData,
                                   game.ns.Journal.IdOf(first)[0])
    db.close()
