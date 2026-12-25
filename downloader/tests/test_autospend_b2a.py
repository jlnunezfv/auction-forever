"""Report 45 B2a (product owner decisions Q1-Q7 of 20-12-2026), app side:
purchase ids, buy intents, the automatic spending limit sent to Price Broker
Forever and the audit of its controls (autospend.py, migration 35).

Automatic flips stay locked (autoflip_lock.py): these tests check what the
app stores and sends, which decides nothing in the game while the lock is on.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from auction_forever import (autoflip_lock, autospend, broker_export as be, buylist, dbfiles,
                             market as market_mod, migrations, ownresults, tuning)
from auction_forever.history import HistoryDB
from auction_forever.market import WatchlistStore

REGION, HOME = "eu", "pve_horde"
ITEM = 2589
G = 10000
H = 3600
NOW = 1_767_225_600
ADDON_TESTS = Path(__file__).resolve().parents[2] / "addon" / "tests"


@pytest.fixture
def env(tmp_path, monkeypatch):
    db = HistoryDB(tmp_path / "history.db")
    folder = tmp_path / "_forever_" / "Interface" / "AddOns" / be.DATA_ADDON
    folder.parent.mkdir(parents=True)
    kpi = {"region": REGION, "scope": HOME, "item_id": ITEM, "suffix": "",
           "computed_at": NOW - 7200, "window_hours": 168, "grade": "A", "price_24h_80": 50}
    db.conn.execute(f"INSERT INTO item_kpis ({','.join(kpi)}) VALUES"
                    f" ({','.join('?' * len(kpi))})", tuple(kpi.values()))
    db.conn.commit()
    clock = [NOW - 7200]
    monkeypatch.setattr(market_mod.time, "time", lambda: clock[0])
    monkeypatch.setattr(autospend, "CAP", 20 * G)
    monkeypatch.setattr(autospend, "WINDOW_DAYS", 1)
    yield db, folder, clock
    db.close()


def buy_row(uid=None, at=NOW - H, qty=10, unit=G, auto=True, item=ITEM, **extra):
    row = {"at": at, "itemID": item, "quantity": qty, "unitPrice": unit, "source": "flip",
           "market": HOME, "character": "Tester"}
    if uid:
        row.update({"id": uid, "resolvedAt": at + 5, "auto": auto, "total": qty * unit,
                    "intentId": "auto:x"})
        if not auto:
            row["source"] = "list"
    row.update(extra)
    return row


def import_buys(db, rows, **more):
    ownresults.import_broker(db.conn, {"buyLog": rows, **more}, REGION, now=NOW)
    db.conn.commit()


def buys(db):
    return db.conn.execute("SELECT buy_uid, bought_at, sent_at, auto, intent_id, quantity"
                           " FROM my_buys ORDER BY bought_at, buy_uid").fetchall()


def export(path, folder) -> str:
    conn = dbfiles.connect_ro(path, timeout=30)
    try:
        be.export(conn, REGION, folder, HOME, now=NOW)
    finally:
        conn.close()
    return (folder / "Data.lua").read_text()


def _rebuild(conn, table: str, keep: list[str], create: str) -> None:
    """The table as an older version made it (DROP COLUMN is not reliable on
    every SQLite: columns followed by comments in the CREATE text)."""
    conn.execute(f"ALTER TABLE addon.{table} RENAME TO {table}_new")
    conn.execute(create)
    cols = ", ".join(keep)
    conn.execute(f"INSERT INTO addon.{table} ({cols}) SELECT {cols} FROM addon.{table}_new")
    conn.execute(f"DROP TABLE addon.{table}_new")


BUYS_V34 = ["id", "region", "market", "character", "bought_at", "item_id", "suffix", "quantity",
            "unit_price", "source", "paper", "target_price", "note", "closed_at", "paper_result",
            "buy_for"]
BUYS_V34_SQL = (
    "CREATE TABLE addon.my_buys (id INTEGER PRIMARY KEY, region TEXT NOT NULL, market TEXT,"
    " character TEXT, bought_at INTEGER NOT NULL, item_id INTEGER NOT NULL,"
    " suffix TEXT NOT NULL DEFAULT '', quantity INTEGER NOT NULL, unit_price INTEGER NOT NULL,"
    " source TEXT NOT NULL, paper INTEGER NOT NULL DEFAULT 0, target_price INTEGER, note TEXT,"
    " closed_at INTEGER, paper_result INTEGER, buy_for TEXT{extra})")
SHOP_V34 = ["region", "market", "item_id", "suffix", "max_price", "units", "resell", "note",
            "added_at"]
SHOP_V34_SQL = (
    "CREATE TABLE addon.my_shopping (region TEXT NOT NULL, market TEXT NOT NULL,"
    " item_id INTEGER NOT NULL, suffix TEXT NOT NULL DEFAULT '', max_price INTEGER NOT NULL,"
    " units INTEGER, resell INTEGER, note TEXT, added_at INTEGER NOT NULL,"
    " PRIMARY KEY (region, market, item_id, suffix)) WITHOUT ROWID")


# -- migration 35 -----------------------------------------------------------------------
def test_migration_35_adds_the_columns_and_changes_no_row(tmp_path):
    path = tmp_path / "history.db"
    db = HistoryDB(path)
    import_buys(db, [buy_row()])                                  # a purchase of 2.13
    WatchlistStore(path).add_shopping(REGION, HOME, ITEM, "", 40, 100, 80)
    db.close()
    conn = dbfiles.connect(path)
    conn.execute("DROP INDEX addon.ix_my_buys_uid")
    _rebuild(conn, "my_buys", BUYS_V34, BUYS_V34_SQL.format(extra=""))
    conn.execute("CREATE UNIQUE INDEX addon.ix_my_buys_key ON my_buys (region, character,"
                 " bought_at, item_id, quantity, unit_price, source)")
    _rebuild(conn, "my_shopping", SHOP_V34, SHOP_V34_SQL)
    conn.execute("UPDATE meta SET value='34' WHERE key='schema_version'")
    conn.commit()
    conn.close()
    assert migrations.apply(dbfiles.connect(path)) == [35]
    db = HistoryDB(path)
    assert migrations.version(db.conn) == migrations.latest() >= 35
    assert buys(db) == [(None, NOW - H, None, None, None, 10)]
    assert db.conn.execute("SELECT intent_id FROM my_shopping").fetchall() == [(None,)]
    idx = db.conn.execute("SELECT sql FROM addon.sqlite_master WHERE name='ix_my_buys_uid'")
    assert "buy_uid IS NOT NULL" in idx.fetchone()[0]
    names = {r[0] for r in db.conn.execute("SELECT name FROM addon.sqlite_master"
                                           " WHERE type='index' AND tbl_name='my_buys'")}
    assert {"ix_my_buys_key", "ix_my_buys_uid"} <= names     # the old key stays (R-07)
    db.close()
    # migrated by an early build of B2a: no total column, the old key replaced by one
    # for rows without an id, and two purchases with ids sharing it
    conn = dbfiles.connect(path)
    conn.execute("DROP INDEX addon.ix_my_buys_uid")
    _rebuild(conn, "my_buys", BUYS_V34 + ["buy_uid", "intent_id", "auto", "sent_at"],
             BUYS_V34_SQL.format(extra=", buy_uid TEXT, intent_id TEXT, auto INTEGER,"
                                       " sent_at INTEGER"))
    conn.execute("CREATE UNIQUE INDEX addon.ix_my_buys_key_noid ON my_buys (region, character,"
                 " bought_at, item_id, quantity, unit_price, source) WHERE buy_uid IS NULL")
    for uid in ("e:1", "e:2"):
        conn.execute("INSERT INTO my_buys (region, market, character, bought_at, item_id, suffix,"
                     " quantity, unit_price, source, paper, buy_uid, auto) VALUES"
                     " (?, ?, 'Tester', ?, ?, '', 3, ?, 'buy tab', 0, ?, 1)",
                     (REGION, HOME, NOW, ITEM, G, uid))
    conn.commit()
    conn.close()
    db = HistoryDB(path)
    assert "total" in {r[1] for r in db.conn.execute("PRAGMA table_info(my_buys)")}
    names = {r[0] for r in db.conn.execute("SELECT name FROM addon.sqlite_master"
                                           " WHERE type='index' AND tbl_name='my_buys'")}
    assert "ix_my_buys_key" in names and "ix_my_buys_key_noid" not in names
    assert db.conn.execute("SELECT buy_uid, bought_at FROM my_buys WHERE buy_uid LIKE 'e:%'"
                           " ORDER BY buy_uid").fetchall() == [("e:1", NOW), ("e:2", NOW + 1)]
    db.close()


# -- buy intents (Q1) --------------------------------------------------------------------
def intent_of(db):
    return db.conn.execute("SELECT intent_id, added_at FROM my_shopping WHERE item_id=?",
                           (ITEM,)).fetchone()


def test_a_torn_migration_35_is_repaired_at_the_next_start(tmp_path):
    """RC1 persistence review 1, F1: a commit over several files is atomic
    per file only. history.db kept schema_version 35 while addon.db lost the
    ALTERs of migration 35 (power loss in the commit window). Step 35 never
    runs again; before the fix every later purchase import failed ("no such
    column: auto") and the buy list sent to the addon was empty. The next
    start adds the missing columns; no row is changed."""
    path = tmp_path / "history.db"
    db = HistoryDB(path)
    import_buys(db, [buy_row()])                                  # a purchase of 2.13
    WatchlistStore(path).add_shopping(REGION, HOME, ITEM, "", 40, 100, 80)
    db.close()
    conn = dbfiles.connect(path)
    conn.execute("DROP INDEX addon.ix_my_buys_uid")
    _rebuild(conn, "my_buys", BUYS_V34, BUYS_V34_SQL.format(extra=""))
    conn.execute("CREATE UNIQUE INDEX addon.ix_my_buys_key ON my_buys (region, character,"
                 " bought_at, item_id, quantity, unit_price, source)")
    _rebuild(conn, "my_shopping", SHOP_V34, SHOP_V34_SQL)
    conn.commit()
    assert migrations.version(conn) == 35                         # history.db says done
    conn.close()
    db = HistoryDB(path)                                          # the next start
    assert migrations.version(db.conn) == migrations.latest()
    have = {r[1] for r in db.conn.execute("PRAGMA table_info(my_buys)")}
    assert {"buy_uid", "intent_id", "auto", "sent_at", "total"} <= have
    assert "intent_id" in {r[1] for r in db.conn.execute("PRAGMA table_info(my_shopping)")}
    assert buys(db) == [(None, NOW - H, None, None, None, 10)]   # the old row, unchanged
    import_buys(db, [buy_row("ab12:1", at=NOW - 2 * H, auto=False)])
    assert ("ab12:1", NOW - 2 * H) in [(r[0], r[1]) for r in buys(db)]
    entries, _held = buylist.plan(db.conn, REGION, HOME, now=NOW)
    assert [e["itemID"] for e in entries] == [ITEM]               # the buy list is sent
    db.close()
    db = HistoryDB(path)                                          # and again: nothing more
    assert len(buys(db)) == 2
    db.close()


def test_an_entry_keeps_its_intent_when_edited_and_gets_a_new_one_when_added_again(env):
    db, folder, clock = env
    store = WatchlistStore(db.path)
    store.add_shopping(REGION, HOME, ITEM, "", 40, 100, 80)
    first = intent_of(db)[0]
    assert first and first.startswith("L")
    clock[0] += H
    store.add_shopping(REGION, HOME, ITEM, "", 45, 200, 80)       # edit price and units
    assert intent_of(db)[0] == first
    assert f'intentId = "{first}"' in export(db.path, folder)
    store.remove_shopping(REGION, HOME, ITEM, "")
    store.add_shopping(REGION, HOME, ITEM, "", 45, 200, 80)       # removed and added again
    assert intent_of(db)[0] not in (None, first)


def test_an_entry_of_before_b2a_gets_no_invented_intent(env):
    db, folder, _clock = env
    store = WatchlistStore(db.path)
    store.add_shopping(REGION, HOME, ITEM, "", 40, 100, 80)
    db.conn.execute("UPDATE my_shopping SET intent_id = NULL")
    db.conn.commit()
    store.add_shopping(REGION, HOME, ITEM, "", 45, 100, 80)       # an edit keeps NULL
    assert intent_of(db)[0] is None
    assert "intentId" not in export(db.path, folder)


def test_the_buy_list_shows_what_was_bought_and_before(env):
    db, _folder, clock = env
    store = WatchlistStore(db.path)
    clock[0] = NOW - 10 * H
    store.add_shopping(REGION, HOME, ITEM, "", 40, 100, 80)
    first = intent_of(db)[0]
    import_buys(db, [buy_row("i:1", at=NOW - 9 * H, qty=60, auto=False, intentId=first)])
    rows = _shopping_rows(db)
    assert (rows[0]["bought"], rows[0]["bought_before"]) == (60, None)
    store.remove_shopping(REGION, HOME, ITEM, "")
    clock[0] = NOW - H
    store.add_shopping(REGION, HOME, ITEM, "", 40, 100, 80)      # added again: a new intent
    rows = _shopping_rows(db)
    assert (rows[0]["bought"], rows[0]["bought_before"]) == (None, 60)


def test_a_named_entry_also_counts_unnamed_list_purchases_after_it(env):
    """RC1 compat review 1, P2-1: an entry added in the RC1 app (named
    intent) bought with Price Broker 2.13 (no intent id) or with 2.14 and a
    Data.lua of before the entry was named (intentId "list") showed Bought =
    nothing. They count now, once each; a purchase of another named intent
    and one made before the entry was added do not."""
    db, _folder, clock = env
    store = WatchlistStore(db.path)
    clock[0] = NOW - 10 * H
    store.add_shopping(REGION, HOME, ITEM, "", 40, 100, 80)
    named = intent_of(db)[0]
    import_buys(db, [
        buy_row(at=NOW - 11 * H, qty=2, source="list"),                  # before: not counted
        buy_row(at=NOW - 9 * H, qty=4, source="list"),                   # PB 2.13, no id
        buy_row("i:1", at=NOW - 8 * H, qty=3, auto=False, intentId="list"),  # 2.14, old Data.lua
        buy_row("i:2", at=NOW - 7 * H, qty=5, auto=False, intentId=named),   # the entry's own
        buy_row("i:3", at=NOW - 6 * H, qty=7, auto=False, intentId="L1-other"),  # another intent
    ])
    rows = _shopping_rows(db)
    assert (rows[0]["bought"], rows[0]["bought_before"]) == (4 + 3 + 5, 2)


def _shopping_rows(db):
    return market_mod.MarketData(db.path, REGION).shopping()


# -- purchases by id --------------------------------------------------------------------
def test_each_purchase_is_stored_once_by_its_id(env):
    db, _folder, _clock = env
    a, b = buy_row("inst1:1", at=NOW - 2 * H), buy_row("inst1:2", at=NOW - H, qty=5)
    import_buys(db, [a, b])
    import_buys(db, [b, a, a])                                    # repeated, out of order
    assert buys(db) == [("inst1:1", NOW - 2 * H, NOW - 2 * H, 1, "auto:x", 10),
                        ("inst1:2", NOW - H, NOW - H, 1, "auto:x", 5)]
    assert autospend.ack_ranges(db.conn, REGION) == {"inst1": "1-2"}
    assert autospend.conflicts(db.conn, REGION) == []


def test_the_same_id_with_other_content_is_a_conflict_and_pauses(env):
    db, _folder, _clock = env
    import_buys(db, [buy_row("inst1:1"), buy_row("inst1:2")])
    import_buys(db, [buy_row("inst1:2", qty=7)])                  # a restored or foreign file
    assert [r[0] for r in buys(db)] == ["inst1:1", "inst1:2"]     # the first content is kept
    assert autospend.conflicts(db.conn, REGION) == ["inst1:2"]
    assert autospend.ack_ranges(db.conn, REGION) == {"inst1": "1"}   # never acknowledged
    assert "imported twice" in autospend.for_game(db.conn, REGION, NOW)["blocked"]
    actions = [r["action"] for r in autospend.audit_rows(db.conn, REGION)]
    assert actions == ["conflict"]


def test_ack_ranges_per_installation():
    from auction_forever import autospend as a
    assert a.split_uid("ab12:57") == ("ab12", 57)
    assert a.split_uid("legacy:1:2:3:4") is None and a.split_uid("x") is None


def test_ranges_join_consecutive_ids(env):
    db, _folder, _clock = env
    import_buys(db, [buy_row(f"i:{n}", at=NOW - H + n) for n in (1, 2, 3, 5, 7, 8)])
    assert autospend.ack_ranges(db.conn, REGION) == {"i": "1-3,5,7-8"}


# -- the spending limit sent to the game (Q4) -------------------------------------------
def test_automatic_purchases_of_the_longest_window_are_sent_each_once(env):
    db, _folder, _clock = env
    import_buys(db, [
        buy_row("i:1", at=NOW - 2 * H),                            # automatic, today
        buy_row("i:2", at=NOW - 3 * 24 * H, qty=3),                # automatic, 3 days ago
        buy_row("i:3", at=NOW - 8 * 24 * H),                       # older than 7 days
        buy_row("i:4", at=NOW - H, auto=False),                    # your own entry
        buy_row(at=NOW - 30 * 60, qty=2),                          # 2.13 automatic, no id
        buy_row(at=NOW - 20 * 60, qty=2, source="list"),           # 2.13, yours
    ])
    out = autospend.for_game(db.conn, REGION, NOW)
    assert out["cap"] == 20 * G and out["windowH"] == 24 and out["install"] == ""
    assert [(b["id"], b["total"]) for b in out["buys"]] == [
        ("i:2", 3 * G), ("i:1", 10 * G),
        (autospend.legacy_id(NOW - 30 * 60, ITEM, 2, G), 2 * G)]
    assert autospend.spent(db.conn, REGION, NOW) == 12 * G        # the 24 h window


def test_manual_and_crafting_purchases_never_use_the_limit(env):
    db, _folder, _clock = env
    import_buys(db, [buy_row("i:1", auto=False), buy_row("i:2", auto=False, source="craft")])
    assert autospend.spent(db.conn, REGION, NOW) == 0


def test_the_window_is_24_h_or_7_days(monkeypatch):
    for days, h in ((1, 24), (2, 24), (3.9, 24), (4, 168), (7, 168), (None, 24)):
        monkeypatch.setattr(autospend, "WINDOW_DAYS", days)
        assert autospend.window_h() == h


def test_two_installations_in_one_window_pause_automatic_purchases(env):
    db, _folder, _clock = env
    import_buys(db, [buy_row("a:1", at=NOW - 2 * H), buy_row("b:1", at=NOW - H)])
    assert "2 installations" in autospend.for_game(db.conn, REGION, NOW)["blocked"]
    # a day later only one is in the window
    assert "blocked" not in autospend.for_game(db.conn, REGION, NOW + 23 * H)


def test_the_limit_and_settings_defaults():
    params = {p.key: p for p in tuning.PARAMS}
    assert params["flip_auto_spend_cap"].default == 0
    assert params["flip_auto_spend_window"].default == 1
    assert autoflip_lock.LOCKED is True                           # still locked


def test_data_lua_carries_the_limit_and_the_acks(env):
    db, folder, _clock = env
    import_buys(db, [buy_row("i:1", at=NOW - 2 * H)])
    text = export(db.path, folder)
    assert ('autoSpend = { cap = 200000, windowH = 24, install = "", buys = {'
            ' { id = "i:1", at = %d, total = 100000 } } },' % (NOW - 2 * H)) in text
    assert 'buyAck = { ["i"] = "1" },' in text


# -- the controls and their audit (Q5, Q7) ----------------------------------------------
def test_choosing_an_installation_needs_a_confirmation_and_is_audited(env):
    db, _folder, _clock = env
    with pytest.raises(autospend.NeedsConfirmation) as ask:
        autospend.set_installation(db.conn, REGION, "inst1")
    assert (ask.value.before, ask.value.after) == ("none", "inst1")
    assert autospend.installation(db.conn, REGION) == ""
    autospend.set_installation(db.conn, REGION, "inst1", confirmed=True, now=NOW)
    assert autospend.installation(db.conn, REGION) == "inst1"
    autospend.set_installation(db.conn, REGION, "", now=NOW + 1)  # none: no confirmation
    assert autospend.installation(db.conn, REGION) == ""
    rows = autospend.audit_rows(db.conn, REGION)
    assert [(r["action"], r["before"], r["after"]) for r in rows] == [
        ("install", "inst1", "none"), ("install", "none", "inst1")]


def test_the_store_writes_the_installation_and_asks_for_an_export(env):
    db, _folder, _clock = env
    asked = []
    store = WatchlistStore(db.path, on_lists_saved=lambda: asked.append(1))
    with pytest.raises(autospend.NeedsConfirmation):
        store.set_auto_install(REGION, "", "inst1")
    assert store.set_auto_install(REGION, "", "inst1", confirmed=True)
    assert asked == [1]
    assert autospend.installation(db.conn, REGION) == "inst1"


def test_a_gold_incident_is_imported_and_ends_only_when_confirmed(env):
    db, folder, _clock = env
    import_buys(db, [], autoIncident={"at": NOW - H, "char": "Alt", "amount": 10 * G})
    inc = autospend.incident(db.conn, REGION, NOW)
    assert inc == {"at": NOW - H, "amount": 10 * G, "char": "Alt", "last": NOW - H,
                   "parts": [{"at": NOW - H, "amount": 10 * G}],
                   "acknowledged": False, "over": False}
    assert autospend.incident(db.conn, REGION, NOW + 24 * H)["over"]
    import_buys(db, [], autoIncident={"at": NOW - H, "last": NOW + 20 * H, "char": "Alt",
                                      "amount": 15 * G})
    assert not autospend.incident(db.conn, REGION, NOW + 24 * H)["over"]   # a later gap
    assert "without a record" in autospend.summary(db.conn, REGION, NOW)
    with pytest.raises(autospend.NeedsConfirmation):
        autospend.acknowledge_incident(db.conn, REGION)
    autospend.acknowledge_incident(db.conn, REGION, confirmed=True, now=NOW)
    db.conn.commit()
    assert autospend.incident(db.conn, REGION)["acknowledged"]
    assert f"incidentAck = {NOW + 20 * H}" in export(db.path, folder)   # up to its last gap
    assert autospend.audit_rows(db.conn, REGION)[0]["action"] == "incident"


def test_a_change_of_the_limit_is_audited_when_settings_are_saved(env, monkeypatch):
    db, _folder, _clock = env
    store = WatchlistStore(db.path)
    assert store.note_auto_spend(REGION)
    (first,) = autospend.audit_rows(db.conn, REGION)              # from the defaults (0, 24 h)
    assert (first["before"], first["after"]) == ("0|24", "200000|24")
    monkeypatch.setattr(autospend, "CAP", 50 * G)
    store.note_auto_spend(REGION)
    store.note_auto_spend(REGION)                                 # unchanged: nothing more
    row = autospend.audit_rows(db.conn, REGION)[0]
    assert len(autospend.audit_rows(db.conn, REGION)) == 2
    assert (row["action"], row["before"], row["after"]) == ("limit", "200000|24", "500000|24")
    assert autospend.needs_confirmation(20 * G, 50 * G, 1, 1)
    assert not autospend.needs_confirmation(50 * G, 20 * G, 1, 7)


def test_settings_ask_before_a_higher_limit():
    assert autospend.capacity_raised({}, {"flip_auto_spend_cap": 50 * G}) == (
        autospend_text(0, "24 h"), autospend_text(50 * G, "24 h"))
    assert autospend.capacity_raised({"flip_auto_spend_cap": 50 * G}, {}) is None   # lower
    assert autospend.capacity_raised({}, {"flip_auto_spend_window": 7}) is None    # longer window
    week = {"flip_auto_spend_cap": 50 * G, "flip_auto_spend_window": 7}
    assert autospend.capacity_raised(week, {"flip_auto_spend_cap": 50 * G})  # shorter: asks
    assert autospend.capacity_raised({"flip_auto_spend_window": 7}, {}) is None   # cap 0


def autospend_text(cap, span):
    from auction_forever import fmt
    return f"{fmt.format_money(cap)} in {span}"


def test_the_same_id_at_another_time_or_twice_in_one_file_is_a_conflict(env):
    db, _folder, _clock = env
    import_buys(db, [buy_row("i:1", at=NOW - 2 * H)])
    import_buys(db, [buy_row("i:1", at=NOW - H)])                  # a reused id (restored file)
    import_buys(db, [buy_row("i:2", at=NOW - H), buy_row("i:2", at=NOW - H, qty=3)])
    assert autospend.conflicts(db.conn, REGION) == ["i:1", "i:2"]
    assert autospend.ack_ranges(db.conn, REGION) == {}
    # checked by you: automatic purchases may resume, the ids stay unacknowledged
    with pytest.raises(autospend.NeedsConfirmation):
        autospend.conflicts_checked_change(db.conn, REGION)
    for sql, args in autospend.conflicts_checked_change(db.conn, REGION, confirmed=True, now=NOW):
        db.conn.execute(sql, args)
    assert autospend.conflicts(db.conn, REGION) == []
    assert "blocked" not in autospend.for_game(db.conn, REGION, NOW)
    assert autospend.ack_ranges(db.conn, REGION) == {}
    import_buys(db, [buy_row("i:1", at=NOW - H)])                  # the same file again: still checked
    assert autospend.conflicts(db.conn, REGION) == []
    import_buys(db, [buy_row("i:3", at=NOW - H, qty=4), buy_row("i:3", at=NOW - 60, qty=4)])
    assert autospend.conflicts(db.conn, REGION) == ["i:3"]          # a new one pauses again
    import_buys(db, [buy_row("i:1", at=NOW - 30)])                 # a third content of a checked id
    assert autospend.conflicts(db.conn, REGION) == ["i:1", "i:3"]


def test_the_total_recorded_by_the_addon_is_sent(env):
    db, _folder, _clock = env
    import_buys(db, [buy_row("i:1", qty=3, unit=33333, total=100001)])
    (b,) = autospend.for_game(db.conn, REGION, NOW)["buys"]
    assert b["total"] == 100001


def test_the_install_audit_reads_before_from_the_database(env):
    db, _folder, _clock = env
    autospend.set_installation(db.conn, REGION, "a", confirmed=True, now=NOW)
    for sql, args in autospend.install_change(REGION, "", "b", confirmed=True, now=NOW + 1):
        db.conn.execute(sql, args)                                 # a stale "before" in the window
    row = autospend.audit_rows(db.conn, REGION)[0]
    assert (row["before"], row["after"]) == ("a", "b")


def test_history_is_never_deleted():
    src = (Path(autospend.__file__)).read_text()
    assert "DELETE FROM buy_audit" not in src and "DELETE FROM my_buys" not in src


def test_prepared_for_addon_shows_the_limit(env):
    db, _folder, _clock = env
    import_buys(db, [buy_row("i:1", at=NOW - H)])
    spend = buylist.prepared(db.conn, REGION, HOME, NOW)["spend"]
    assert "Automatic spending" in spend["summary"] and "of" in spend["summary"]
    assert spend["installs"] == ["i"] and spend["install"] == ""


# -- end to end: the app's Data.lua in the addon ------------------------------------------
def _addon_session(data_lua: str):
    pytest.importorskip("lupa")
    sys.path.insert(0, str(ADDON_TESTS))
    try:
        import test_price_broker as tpb
    finally:
        sys.path.remove(str(ADDON_TESTS))

    class Session(tpb.BrokerTestCase):
        app_data = data_lua
        lift_auto_flip_lock = False

        def allow_auto_spend(self, cap=0, window_h=24):   # the app's limit, not the harness's
            pass

        def runTest(self):  # pragma: no cover - never run as a test
            pass
    s = Session()
    s.setUp()
    return s


def test_the_addon_reads_the_apps_limit_and_counts_each_purchase_once(env):
    db, folder, _clock = env
    s = _addon_session(export(db.path, folder))
    install = s.ns.Intent.Install()
    autospend.set_installation(db.conn, REGION, install, confirmed=True)
    import_buys(db, [buy_row(f"{install}:1", at=NOW - H)])        # 10g bought here
    db.conn.commit()
    s.app_data = export(db.path, folder)
    s.setUp()
    left, spent, cap = s.ns.Intent.AutoLeft()
    assert (left, spent, cap) == (10 * G, 10 * G, 20 * G)
    flip = s.lua.eval('{ source = "flip", market = "pve_horde", itemID = 2589, suffix = "" }')
    assert s.ns.Intent.AutoSpendBlocked(flip, 10 * G) is None      # exactly what is left
    why, code = s.ns.Intent.AutoSpendBlocked(flip, 10 * G + 1)
    assert code == "autoSpend"
    assert s.ns.Intent.IsAcked(f"{install}:1")


# -- third independent review (B2A_revision_3_final.md) ------------------------------------
def test_a_shortened_window_is_held_by_the_app_until_the_longer_one_has_passed(env, monkeypatch):
    db, _folder, _clock = env
    monkeypatch.setattr(autospend, "WINDOW_DAYS", 7)
    autospend.note_settings(db.conn, REGION, now=NOW - 10 * 24 * H)
    monkeypatch.setattr(autospend, "WINDOW_DAYS", 1)
    autospend.note_settings(db.conn, REGION, now=NOW)            # 7 d -> 24 h now
    game = autospend.for_game(db.conn, REGION, NOW + H)
    assert (game["windowH"], game["holdH"], game["holdUntil"]) == (24, 168, NOW + 168 * H)
    lua = "\n".join(autospend.to_lua(game, {}))
    assert f"holdH = 168, holdUntil = {NOW + 168 * H}" in lua
    assert "holdH" not in autospend.for_game(db.conn, REGION, NOW + 168 * H)   # passed
    monkeypatch.setattr(autospend, "WINDOW_DAYS", 7)               # longer again: no hold needed
    assert "holdH" not in autospend.for_game(db.conn, REGION, NOW + H)


def test_an_open_gold_incident_is_sent_back_to_the_game(env):
    db, _folder, _clock = env
    import_buys(db, [], autoIncident={"at": NOW - H, "last": NOW - 600, "char": "Alt",
                                      "amount": 10 * G})
    game = autospend.for_game(db.conn, REGION, NOW)
    assert game["incident"] == {"at": NOW - H, "last": NOW - 600, "amount": 10 * G, "char": "Alt",
                                "parts": [{"at": NOW - H, "amount": 10 * G}]}
    assert (f'incident = {{ at = {NOW - H}, last = {NOW - 600}, amount = {10 * G}, char = "Alt",'
            f' parts = {{ {{ at = {NOW - H}, amount = {10 * G} }} }} }}') \
        in "\n".join(autospend.to_lua(game, {}))
    assert "until" in autospend.summary(db.conn, REGION, NOW)       # the unlock is shown
    autospend.acknowledge_incident(db.conn, REGION, confirmed=True, now=NOW)
    assert "incident" not in autospend.for_game(db.conn, REGION, NOW)
    import_buys(db, [], autoIncident={"at": NOW - 30 * H, "char": "Alt", "amount": G})
    assert "incident" not in autospend.for_game(db.conn, REGION, NOW)   # its window has passed


def test_a_purchase_stored_without_its_id_by_an_older_app_is_adopted_not_doubled(env):
    db, _folder, _clock = env
    row = buy_row(uid="abc:1", qty=10)
    legacy = {k: v for k, v in row.items()
              if k not in ("id", "resolvedAt", "auto", "total", "intentId")}
    import_buys(db, [legacy])                    # what the app before B2a stored
    import_buys(db, [row])                       # B2a imports the same purchase with its id
    assert buys(db) == [("abc:1", NOW - H, NOW - H, 1, "auto:x", 10)]
    assert autospend.spent(db.conn, REGION, NOW) == 10 * G
    import_buys(db, [row])                       # and only once
    assert len(buys(db)) == 1


def test_an_answer_that_freed_the_limit_in_the_game_is_audited_once(env):
    db, _folder, _clock = env
    entry = {"at": NOW - H, "action": "failed_auto", "id": "abc:1", "item": ITEM, "qty": 10,
             "total": 10 * G, "before": 10 * G, "after": 0}
    import_buys(db, [], buyAudit=[entry])
    import_buys(db, [], buyAudit=[entry])
    (row,) = autospend.audit_rows(db.conn, REGION)
    assert (row["action"], row["before"], row["after"]) == ("game:failed_auto", "100000", "0")


def test_r07_going_back_to_the_app_before_b2a_and_forward_again(env):
    """PO R-07 (CI side; the run with the real code of beec461 is the evidence
    script docs/audit/evidence/45_b2a/r07_downgrade.py): purchases after the
    migration, two identical in the same second, the file imported again by the
    older app (its own key and statement) and by B2a again."""
    db, _folder, _clock = env
    rows = [buy_row("A:1", at=NOW - 2 * H), buy_row("A:2", at=NOW - H), buy_row("A:3", at=NOW - H),
            buy_row(at=NOW - 3 * H, qty=1)]
    import_buys(db, rows)
    assert [r[:2] for r in buys(db)] == [(None, NOW - 3 * H), ("A:1", NOW - 2 * H),
                                         ("A:2", NOW - H), ("A:3", NOW - H + 1)]
    # the older app at start: its schema statement (the same name) finds the key
    db.conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS addon.ix_my_buys_key ON my_buys (region,"
                    " character, bought_at, item_id, quantity, unit_price, source)")
    # ... and its import (no id; bought_at = the time of Confirm), twice
    for _ in range(2):
        db.conn.executemany(
            "INSERT OR IGNORE INTO my_buys (region, market, character, bought_at, item_id, suffix,"
            " quantity, unit_price, source, paper) VALUES (?, ?, 'Tester', ?, ?, '', ?, ?,"
            " 'buy tab', 0)", [(REGION, HOME, r["at"], ITEM, r["quantity"], r["unitPrice"])
                               for r in rows])
    assert len(buys(db)) == 4
    import_buys(db, rows)                                          # B2a again
    assert len(buys(db)) == 4
    assert autospend.spent(db.conn, REGION, NOW) == 31 * G       # 3 x 10g + the 2.13 flip row
    assert db.conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


# -- fourth independent review of 846198c ---------------------------------------------------
def test_p1_2_a_second_incident_after_a_restore_adds_to_the_stored_one(env):
    db, _folder, _clock = env
    import_buys(db, [], autoIncident={"at": NOW - 2 * H, "char": "Alt", "amount": 10 * G})
    # the SavedVariables file was restored without it, then a new gap of 5g
    import_buys(db, [], autoIncident={"at": NOW - H, "char": "Main", "amount": 5 * G})
    inc = autospend.incident(db.conn, REGION, NOW)
    assert (inc["at"], inc["amount"], inc["last"]) == (NOW - 2 * H, 15 * G, NOW - H)
    # imported again (every import): never counted twice
    import_buys(db, [], autoIncident={"at": NOW - H, "char": "Main", "amount": 5 * G})
    assert autospend.incident(db.conn, REGION, NOW)["amount"] == 15 * G
    assert autospend.for_game(db.conn, REGION, NOW)["incident"]["amount"] == 15 * G
    # a later gap adds to the addon's own incident (same start): 3g more, 18g in all
    import_buys(db, [], autoIncident={"at": NOW - H, "last": NOW - 600, "char": "Main",
                                      "amount": 8 * G})
    game = autospend.for_game(db.conn, REGION, NOW)["incident"]
    assert game["amount"] == 18 * G
    assert game["parts"] == [{"at": NOW - 2 * H, "amount": 10 * G}, {"at": NOW - H, "amount": 8 * G}]


def test_p2_d_a_confirmed_incident_imported_again_never_reserves_again(env):
    db, _folder, _clock = env
    import_buys(db, [], autoIncident={"at": NOW - 3 * H, "char": "Alt", "amount": 10 * G})
    autospend.acknowledge_incident(db.conn, REGION, confirmed=True, now=NOW)
    import_buys(db, [], autoIncident={"at": NOW - H, "char": "Alt", "amount": 2 * G})
    import_buys(db, [], autoIncident={"at": NOW - 3 * H, "char": "Alt", "amount": 10 * G})  # restored
    assert autospend.incident(db.conn, REGION, NOW)["amount"] == 2 * G


def test_p2_e_damaged_incident_parts_never_stop_an_import(env):
    db, _folder, _clock = env
    import_buys(db, [], autoIncident={"at": NOW - H, "char": "Alt", "amount": 10 * G})
    db.conn.execute("UPDATE auto_spend_state SET value='{\"1\": 5}' WHERE key='incident_parts'")
    import_buys(db, [], autoIncident={"at": NOW - H, "char": "Alt", "amount": 10 * G})
    assert autospend.incident(db.conn, REGION, NOW)["amount"] == 10 * G


def test_p1_2_a_later_smaller_import_never_lowers_the_amount(env):
    db, _folder, _clock = env
    import_buys(db, [], autoIncident={"at": NOW - H, "char": "Alt", "amount": 10 * G})
    import_buys(db, [], autoIncident={"at": NOW - H, "char": "Alt", "amount": 4 * G})
    assert autospend.incident(db.conn, REGION, NOW)["amount"] == 10 * G


def test_p1_2_an_incident_after_the_stored_one_ended_starts_again(env):
    db, _folder, _clock = env
    import_buys(db, [], autoIncident={"at": NOW - H, "char": "Alt", "amount": 10 * G})
    autospend.acknowledge_incident(db.conn, REGION, confirmed=True, now=NOW)
    import_buys(db, [], autoIncident={"at": NOW + H, "char": "Alt", "amount": 3 * G})
    inc = autospend.incident(db.conn, REGION, NOW + H)
    assert (inc["at"], inc["amount"], inc["acknowledged"]) == (NOW + H, 3 * G, False)


def test_p2_4_the_held_window_keeps_the_incident_and_its_unlock_date(env, monkeypatch):
    db, _folder, _clock = env
    monkeypatch.setattr(autospend, "WINDOW_DAYS", 7)
    autospend.note_settings(db.conn, REGION, now=NOW - 10 * 24 * H)
    monkeypatch.setattr(autospend, "WINDOW_DAYS", 1)
    autospend.note_settings(db.conn, REGION, now=NOW - 2 * H)    # 7 d -> 24 h
    import_buys(db, [], autoIncident={"at": NOW - H, "char": "Alt", "amount": 10 * G})
    assert autospend.effective_window_h(db.conn, REGION, NOW) == 168
    assert not autospend.incident(db.conn, REGION, NOW + 30 * H)["over"]   # 24 h passed, 7 d not
    assert "incident" in autospend.for_game(db.conn, REGION, NOW + 30 * H)
    assert autospend.incident(db.conn, REGION, NOW + 168 * H)["over"]


def test_p2_7_an_export_records_a_window_changed_outside_the_gui(env, monkeypatch):
    db, folder, _clock = env
    monkeypatch.setattr(autospend, "WINDOW_DAYS", 7)
    autospend.note_settings(db.conn, REGION, now=NOW - 10 * 24 * H)
    db.conn.commit()
    monkeypatch.setattr(autospend, "WINDOW_DAYS", 1)            # config edited by hand
    be.export(db.conn, REGION, folder, HOME, now=NOW)
    assert autospend.window_hold(db.conn, REGION) is not None
    assert "holdH = 168" in (folder / "Data.lua").read_text()


def early_build(db):
    from auction_forever.dbfiles import schema_of
    w = schema_of(db.conn, "my_buys")
    db.conn.execute(f"DROP INDEX IF EXISTS {w}.ix_my_buys_key")
    db.conn.execute(f"CREATE UNIQUE INDEX {w}.ix_my_buys_key_noid ON my_buys (region, character,"
                    " bought_at, item_id, quantity, unit_price, source) WHERE buy_uid IS NULL")


def test_p2_2_an_early_build_database_with_the_id_row_first_still_opens(env):
    db, _folder, _clock = env
    import_buys(db, [buy_row("A:1", at=NOW - H)])
    early_build(db)
    db.conn.execute("INSERT INTO my_buys (region, market, character, bought_at, item_id, suffix,"
                    " quantity, unit_price, source, paper) SELECT region, market, character,"
                    " bought_at, item_id, suffix, quantity, unit_price, source, 0 FROM my_buys")
    db.conn.commit()
    autospend.ensure_schema(db.conn)
    rows = db.conn.execute("SELECT buy_uid, bought_at FROM my_buys ORDER BY rowid").fetchall()
    assert rows == [("A:1", NOW - H + 1), (None, NOW - H)]       # the id row moved, the old one kept


def test_p2_3_a_row_of_another_source_is_never_adopted(env):
    db, _folder, _clock = env
    db.conn.execute("INSERT INTO my_buys (region, market, character, bought_at, item_id, suffix,"
                    " quantity, unit_price, source, paper) VALUES (?,?,?,?,?,?,?,?,?,0)",
                    (REGION, HOME, "Tester", NOW - H, ITEM, "", 10, G, "typed"))
    db.conn.commit()
    import_buys(db, [buy_row("A:1", at=NOW - H)])
    assert db.conn.execute("SELECT COUNT(*) FROM my_buys").fetchone()[0] == 2


def test_r6_p2_1_a_later_gap_of_one_part_never_brings_confirmed_parts_back(env):
    db, _folder, _clock = env
    import_buys(db, [], autoIncident={"at": NOW - 3 * H, "char": "Alt", "amount": 10 * G})
    import_buys(db, [], autoIncident={"at": NOW - 2 * H, "char": "Main", "amount": 4 * G})
    autospend.acknowledge_incident(db.conn, REGION, confirmed=True, now=NOW)
    import_buys(db, [], autoIncident={"at": NOW - 2 * H, "last": NOW - H, "char": "Main",
                                      "amount": 6 * G})
    inc = autospend.incident(db.conn, REGION, NOW)
    assert (inc["amount"], inc["acknowledged"]) == (6 * G, False)
