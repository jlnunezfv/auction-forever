"""The decision journal's full decision coverage, app side (Phase 0 PR 8).

Record version 2 (Price Broker Forever 2.10.0): every action with its
evidence class, the opportunity's units, the open opportunities of the saved
file, migration 24 and the coverage report. docs/audit/18.
"""

import json
import random
import sys
from pathlib import Path

import pytest

from auction_forever import dbfiles, decisionjournal as dj, luacheck, migrations, ownresults
from auction_forever.history import HistoryDB

from test_decision_journal import INSTALL, SESSION, T0, esc, exe, post, rec, run, saved

ADDON = Path(__file__).resolve().parents[2] / "addon"
KEY = "Tester-Firemaw|pve_horde|2589|"


def rec2(seq, action="POST", ev=None, em=None, opp=1, **kw):
    """A version 2 record: `action` with its evidence class unless given."""
    f = {"v": 2, "a": action, "ev": ev or dj.EVIDENCE.get(action, "explicit"),
         "em": em or {"POST": "post", "OVERRIDE": "post", "VENDOR": "merchant",
                      "DISENCHANT": "spell", "WAIT": "timeout", "NONE": "timeout",
                      "UNRESOLVED": "left_bags"}.get(action),
         "oq0": 20, "oq": 20, "qa": 0, "bl": 0, "ols": T0 - 10}
    if action in ("WAIT", "NONE", "UNRESOLVED"):
        f.update(ex=None, ps=None, ap=None, ad=None, rp=1000, aq=20 if action != "UNRESOLVED" else None)
    if action in ("VENDOR", "DISENCHANT"):
        f.update(ps=None, ad=None, ap=25 if action == "VENDOR" else None)
    f.update(kw)
    return rec(seq, opp=opp, **f)


def saved2(records=(), overflow=(), posts=(), opened=None):
    """saved() with dj.open entries {key: text}."""
    text = saved(records, overflow, posts).decode()
    if opened:
        inner = ", ".join(f"[{json.dumps(k)}] = {json.dumps(v)}" for k, v in opened.items())
        text = _reopen(text) + f', ["open"] = {{ {inner} }} }} }}'
    return text.encode()


def _reopen(text):
    """The saved file without its last two closing braces (dj and the file)."""
    text = text.rstrip()
    assert text.endswith("}")
    text = text[:-1].rstrip()
    assert text.endswith("}")
    return text[:-1].rstrip()


def open_text(n, at=T0, rev=0, parent="", rp=1000, rk="POST", seen=None, q0=20, q=20, ob="",
              qa=0, bl=0):
    return "|".join(str(x) for x in (f"{INSTALL}:{SESSION}:o{n}", at, rev, parent, rp, rk, at,
                                     seen or at, q0, q, ob, qa, bl))


@pytest.fixture
def db(tmp_path):
    d = HistoryDB(tmp_path / "history.db")
    yield d
    d.close()


def opps(db):
    return db.conn.execute("SELECT opportunity_id, state, close_kind, close_evidence, units_open,"
                           " units, units_added, units_gone, prev_id FROM dj_opportunity"
                           " ORDER BY opportunity_id").fetchall()


# -- reading ---------------------------------------------------------------------------------
def test_every_action_reads_with_its_evidence_class():
    for n, action in enumerate(dj.ACTIONS, 1):
        r = dj.parse(rec2(n, action))
        assert (r["a"], r["ev"], r["v"]) == (action, dj.EVIDENCE[action], 2)
    r = dj.parse(rec(1))                                  # PR 6 record: an explicit post
    assert (r["v"], r["ev"], r["em"], r.get("oq")) == (1, "explicit", "post", None)


@pytest.mark.parametrize("bad", [
    rec2(1, "WAIT", ev="explicit"),                       # a timeout is never your action
    rec2(1, "NONE", ev="explicit"),
    rec2(1, "VENDOR", ev="inferred"),                     # a sale is never inferred
    rec2(1, "UNRESOLVED", ev="inferred"),
    rec2(1, "POST", ev="observed"),
    rec2(1, "POST", em="guess"),
    rec2(1, "WAIT", bl=-1),
    rec2(1, "POST", ob="not-an-opportunity"),
    rec2(1, "SOLD"),
    rec(1, a="VENDOR"),                                   # version 1 knew posts only
])
def test_records_that_claim_more_than_the_evidence_do_not_read(bad):
    with pytest.raises(dj.Malformed):
        dj.parse(bad)


def test_execution_records_of_vendor_sales_and_disenchants():
    e = dj.parse_exec(exe(4, 1, "confirmed", method="ledger_exact").replace("E1|", "E2|"))
    assert (e["r"], e["id"]) == ("confirmed", None)
    assert dj.parse_exec(exe(4, 1, "confirmed", method="spellcast").replace("E1|", "E2|"))["r"]
    assert dj.parse_exec(exe(4, 1, "reversed", method="buyback").replace("E1|", "E2|"))["r"]
    for bad in (exe(4, 1, "confirmed", method="single").replace("E1|", "E2|"),   # a post: its auction
                exe(4, 1, "reversed", method="buyback")):                       # E1 had no reversal
        with pytest.raises(dj.Malformed):
            dj.parse_exec(bad)


def test_overflow_lines_name_their_action():
    assert dj.parse_overflow("s1|3|4|2|full:WAIT") == ("s1", 3, 4, 2, "full:WAIT")
    assert dj.overflow_action("full:WAIT") == "WAIT" and dj.overflow_action("full") is None
    assert dj.parse_overflow("s1|3|4|2|full:SOLD") is None
    assert dj.parse_overflow("s1|3|4|2|lost:WAIT") is None


def test_open_entries_of_both_layouts_read():
    o = dj.parse_open(KEY, open_text(3, rk="WAIT", qa=2, bl=1))
    assert (o["id"], o["rk"], o["qa"], o["bl"], o["item_id"], o["suffix"]) == (
        f"{INSTALL}:{SESSION}:o3", "WAIT", 2, 1, 2589, "")
    old = dj.parse_open(KEY, f"{INSTALL}:{SESSION}:o4|{T0}|2||1000")     # PR 6
    assert (old["rev"], old["rp"], old.get("q")) == (2, 1000, None)
    for key, text in ((KEY, "garbage"), ("nochar|m|1|", open_text(1)), (KEY, open_text(1, rk="SELL"))):
        with pytest.raises(dj.Malformed):
            dj.parse_open(key, text)


# -- importing -------------------------------------------------------------------------------
def test_each_action_ends_its_opportunity_with_its_kind(db):
    records = [rec2(1, "POST", opp=1, ps=1), rec2(2, "VENDOR", opp=2, aq=4, ex="sent"),
               rec2(3, "DISENCHANT", opp=3, aq=1, ex="sent"), rec2(4, "WAIT", opp=4),
               rec2(5, "NONE", opp=5, rk="NONE"), rec2(6, "UNRESOLVED", opp=6, bl=20, oq=0),
               rec(7, opp=7, ex="cancelled")]
    rep = run(db, saved2(records, posts=[post(1, decision=1)]))
    assert (rep.new, rep.malformed) == (7, 0)
    kinds = {o[0][-2:]: o[1:4] for o in opps(db)}
    assert kinds == {"o1": ("closed", "sent", "explicit"), "o2": ("closed", "vendor", "explicit"),
                     "o3": ("closed", "de", "explicit"), "o4": ("closed", "wait", "inferred"),
                     "o5": ("closed", "none", "inferred"), "o6": ("closed", "unresolved", "unknown"),
                     "o7": ("open", None, None)}          # a post not sent leaves it open
    rows = [r for (r,) in db.conn.execute("SELECT exec_status || '/' || link_method FROM"
                                          " dj_decision ORDER BY seq")]
    assert rows[0] == "awaiting/explicit" and rows[1] == "awaiting/not_a_post"
    assert rows[3] == "not_applicable/not_a_post" and rows[6] == "not_sent/not_sent"


def test_vendor_and_disenchant_execution_from_evidence_only(db):
    records = [rec2(1, "VENDOR", opp=1, aq=4, ex="sent"), rec2(2, "VENDOR", opp=2, aq=4, ex="sent"),
               rec2(3, "DISENCHANT", opp=3, aq=1, ex="sent")]
    ev = [exe(4, 1, "confirmed", method="ledger_exact"), exe(5, 2, "confirmed", method="ledger_exact"),
          exe(6, 2, "reversed", method="buyback"), exe(7, 3, "failed", method="spellcast")]
    run(db, saved2(records + [e.replace("E1|", "E2|") for e in ev]))
    status = [s for (s,) in db.conn.execute("SELECT exec_status FROM dj_decision ORDER BY seq")]
    assert status == ["confirmed", "reversed", "failed"]


def test_open_opportunities_come_with_the_file_and_never_reopen_a_closed_one(db, tmp_path):
    first = saved2(opened={KEY: open_text(1, seen=T0 + 100, q=18, bl=2)})
    run(db, first)
    assert opps(db) == [(f"{INSTALL}:{SESSION}:o1", "open", None, None, 20, 18, 0, 2, None)]
    closed = saved2([rec2(1, "WAIT", opp=1, oq=18, bl=2, t=T0 + 30000)])
    run(db, closed)
    run(db, first)                                        # the older file again
    assert opps(db)[0][1:4] == ("closed", "wait", "inferred")
    newer = saved2(opened={KEY.replace("2589", "2592"): open_text(2, seen=T0 + 500, q=4)})
    older = saved2(opened={KEY.replace("2589", "2592"): open_text(2, seen=T0 + 100, q=9)})
    run(db, newer)
    run(db, older)                                        # an older snapshot never wins
    assert db.conn.execute("SELECT units, last_seen FROM dj_opportunity WHERE opportunity_id"
                           " LIKE '%o2'").fetchone() == (4, T0 + 500)


def test_a_bad_open_entry_is_a_gap_and_the_rest_imports(db):
    rep = run(db, saved2([rec2(1)], opened={KEY: "garbage", KEY.replace("2589", "2592"): open_text(2)}))
    assert (rep.new, rep.malformed, rep.open_opportunities) == (1, 1, 1)
    assert [g[3] for g in db.conn.execute("SELECT * FROM dj_gap").fetchall()] != []


def test_import_is_idempotent_with_open_entries(db):
    data = saved2([rec2(1), rec2(2, "WAIT", opp=2)], opened={KEY: open_text(3)})
    run(db, data)
    before = [db.conn.execute(f"SELECT * FROM {t} ORDER BY 1, 2").fetchall()
              for t in ("dj_decision", "dj_opportunity")]
    rep = run(db, data)
    after = [db.conn.execute(f"SELECT * FROM {t} ORDER BY 1, 2").fetchall()
             for t in ("dj_decision", "dj_opportunity")]
    assert rep.new == 0 and rep.duplicates == 2
    assert [b[:] for b in before[0]] == after[0]
    assert len(before[1]) == len(after[1])


def test_coverage_counts_actions_units_overflow_and_unseen_numbers(db):
    records = [rec2(1, "POST", opp=1, ps=1), rec2(2, "WAIT", opp=2),
               rec2(3, "UNRESOLVED", opp=5, oq=0, bl=20),
               rec2(4, "VENDOR", opp=6, aq=4, ex="sent", oq0=10, qa=0, bl=0, oq=4),
               rec2(5, "VENDOR", opp=7, aq=9, ex="sent", oq0=4, oq=4)]       # more sold than held
    over = [f"{SESSION}|6|7|2|full:WAIT", f"{SESSION}|8|8|1|full"]
    run(db, saved2(records, over, posts=[post(1, decision=1)]))
    cov = dj.coverage(db.conn, "eu", 0, 2**40)
    assert cov["decisions_by_action"] == {"POST": {"explicit": 1}, "WAIT": {"inferred": 1},
                                          "UNRESOLVED": {"unknown": 1}, "VENDOR": {"explicit": 2}}
    assert cov["units_not_adding_up"] == 1                 # 10 + 0 - 0 != 4
    assert cov["action_units_above_held"] == 1
    assert cov["opportunity_numbers_not_seen"] == 2        # o3, o4
    assert cov["overflow_by_action"] == {"WAIT": 2, "unnamed": 1}
    assert cov["overflow_records"] == 3
    assert cov["opportunities"]["unresolved"] == 1 and cov["opportunities_open"] == 0


# -- migration 24 ----------------------------------------------------------------------------
def test_migration_24_is_additive(tmp_path):
    path = tmp_path / "history.db"
    db = HistoryDB(path)
    run(db, saved([rec(1, ps=1), rec(2, ex="cancelled", opp=2)], posts=[post(1, decision=1)]))
    c = db.conn
    for table, columns in (("dj_decision", migrations.DJ24_DECISION),
                           ("dj_opportunity", migrations.DJ24_OPPORTUNITY)):
        schema = dbfiles.schema_of(c, table)
        for name in columns:
            c.execute(f"ALTER TABLE {schema}.{table} DROP COLUMN {name.split()[0]}")
    c.execute("UPDATE meta SET value='23' WHERE key='schema_version'")
    c.commit()
    before = {t: c.execute(f"SELECT * FROM {t} ORDER BY 1, 2").fetchall()
              for t in ("dj_decision", "dj_opportunity", "my_posts", "dj_execution")}
    db.close()
    db = HistoryDB(path)                                  # runs step 24 (and later ones)
    c = db.conn
    assert migrations.version(c) == migrations.latest()
    for t, rows in before.items():
        after = c.execute(f"SELECT * FROM {t} ORDER BY 1, 2").fetchall()
        width = len(rows[0]) if rows else 0
        assert [r[:width] for r in after] == rows, t      # every old column unchanged
    assert c.execute("SELECT DISTINCT evidence, method FROM dj_decision").fetchall() == [
        ("explicit", "post")]
    assert c.execute("SELECT state FROM dj_opportunity ORDER BY opportunity_id").fetchall() == [
        ("closed",), ("open",)]
    assert migrations.apply(c) == []
    # version 2 records import into the migrated database
    rep = run(db, saved2([rec2(3, "WAIT", opp=3)]))
    assert (rep.new, rep.malformed) == (1, 0)
    db.close()


# -- constant budget -------------------------------------------------------------------------
FULL_OPEN = ("|".join([f"{INSTALL}:{SESSION}:o{{n}}", str(T0), "3", f"{INSTALL}:{SESSION}:o7",
                       "1234567", "POST", str(T0), "{seen}", "15", "20", f"{INSTALL}:{SESSION}:o6",
                       "0", "0", "5", "5", f"{INSTALL}:{SESSION}:812", "", "", "24", "", "smart",
                       "0badf00d", "APP_PRICE,WALL,USER_MODE", "rules:new", str(T0 - 600),
                       str(T0 - 3600), str(T0 - 3000), str(T0 - 2900), str(T0 - 900),
                       "6/2.0.400/1234abcd/89abcdef/run-123", "153.25"]))


def test_a_full_open_entry_reads():
    o = dj.parse_open(KEY, FULL_OPEN.format(n=1, seen=T0))
    assert (o["qr"], o["pd"], o["rc"], o["dd"], o["mv"]) == (5, f"{INSTALL}:{SESSION}:812",
                                                             "APP_PRICE,WALL,USER_MODE", 153.25,
                                                             "6/2.0.400/1234abcd/89abcdef/run-123")


def test_a_full_journal_with_open_opportunities_fits_the_lua_budget():
    """2,000 waiting + 500 kept records of version 2, 500 overflow lines, 400
    open opportunities and 400 closed links: about one constant per string
    (two per open / closed entry: key and value), with the app's Lua counter."""
    rnd = random.Random(8)
    actions = list(dj.ACTIONS)
    records = [rec2(n, actions[n % len(actions)], opp=n, rp=rnd.randint(1, 10**7), t=T0 + n,
                    oq0=rnd.randint(1, 1000), oq=rnd.randint(1, 1000), ols=T0 + n)
               for n in range(1, 2501)]
    over = [f"s{n}|{n}|{n}|1|full:{actions[n % len(actions)]}" for n in range(500)]
    # review P1-40 / P0-37: every open entry with its full recommendation and
    # the previous attempt's units, every closed link with its attempt
    opened = {f"Tester-Firemaw|pve_horde|{100000 + n}|": FULL_OPEN.format(n=3000 + n, seen=T0 + n)
              for n in range(400)}
    text = saved2(records, over, opened=opened).decode()
    closed = ", ".join(f'["Tester-Firemaw|pve_horde|{200000 + n}|"] = "{INSTALL}:{SESSION}:o{5000 + n}'
                       f'|{T0 + n}|17|5|{INSTALL}:{SESSION}:{9000 + n}|c"' for n in range(400))
    text = _reopen(text) + f', ["closed"] = {{ {closed} }} }} }}'
    empty = luacheck.check(saved([], []).decode()).constants
    full = luacheck.check(text).constants
    assert full - empty <= 2500 + 500 + 2 * 400 + 2 * 400 + 20
    assert len(text) < 2_000_000
    print(f"budget: {full - empty} constants, {len(text)} bytes")


# -- end to end with the addon (lupa) --------------------------------------------------------
def test_the_lifecycle_written_by_the_addon_imports(tmp_path):
    pytest.importorskip("lupa")
    sys.path.insert(0, str(ADDON / "tests"))
    from test_journal_coverage import CoverageCase  # noqa: E402

    class Game(CoverageCase):
        def runTest(self):
            pass

    game = Game()
    game.setUp()
    game.select("Linen Cloth")
    game.post("5")                                        # POST, the rest a child
    game.select("Wool Cloth")
    game.vendor(1, 3, 25, gold=100)                       # VENDOR, confirmed
    game.select("Old Sword")
    game.disenchant(2, 1)                                 # DISENCHANT, unknown: off until J-15
    game.select("Linen Cloth")                            # the child, then held
    game.close_ah()
    game.later(7 * 3600)
    game.reopen_ah()                                      # WAIT inferred
    game.select("Linen Cloth")                            # open again (a new one)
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
    assert (rep.malformed, rep.unknown_gaps, rep.conflicts) == (0, 0, 0)
    assert rep.open_opportunities == 1
    acts = db.conn.execute("SELECT action, evidence, exec_status FROM dj_decision ORDER BY seq"
                           ).fetchall()
    assert [a for a in acts] == [("POST", "explicit", "unknown"),    # 7 h: no creation event
                                 ("VENDOR", "explicit", "confirmed"),
                                 ("DISENCHANT", "explicit", "unknown"),   # attribution_off
                                 ("WAIT", "inferred", "not_applicable")]
    child, parent = db.conn.execute(
        "SELECT o.opportunity_id, o.parent_id FROM dj_opportunity o JOIN dj_decision d ON"
        " d.opportunity_id = o.opportunity_id WHERE d.action = 'WAIT'").fetchone()
    assert parent is not None and parent != child
    cov = dj.coverage(db.conn, "eu", 0, 2**40)
    assert cov["units_not_adding_up"] == 0 and cov["opportunities_open"] == 1
    assert cov["opportunity_numbers_not_seen"] == 0
    db.close()


def test_esc_matches_the_addon():
    assert esc("a|b%") == "a%7Cb%25"
