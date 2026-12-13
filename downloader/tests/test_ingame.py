from datetime import timedelta

import pytest

from auction_forever import ingame
from auction_forever.history import HistoryDB
from auction_forever.market import Context, MarketData
from test_history import HOUSE, T0, a

SCAN_AT = int((T0 + timedelta(minutes=10)).timestamp())

LUA = r'''
AuctionForeverScannerDB = {
	["formatVersion"] = 1,
	["scans"] = {
		{
			["auctionCount"] = 5,
			["auctions"] = {
				"2589;item:2589::::::;1;400;20;500;0;2;1;5;Jos\195\169-Forever;0",
				"4306;item:4306::::::;20;300;20;400;0;3;1;5;Ann;0",
				"4306;item:4306::::::;20;300;20;400;0;3;1;5;Bob;0",
				"6268;item:6268::::::12722;1;8000;100;9000;0;3;2;22;Cid;0",
				"2589;item:2589::::::;5;2000;20;3000;0;3;1;5;Dan;0",
			},
			["character"] = "Tester",
			["finishedAt"] = SCAN_END,
			["house"] = "Alliance",
			["id"] = "SCAN_AT-Alliance",
			["region"] = "eu",
			["realm"] = "Forever",
			["startedAt"] = SCAN_AT,
			["status"] = "complete",
		},
		{
			["auctionCount"] = 0,
			["house"] = "Horde",
			["id"] = "1767220000-Horde",
			["region"] = "eu",
			["startedAt"] = 1767220000,
			["status"] = "aborted",
		},
	},
}
'''.replace("SCAN_END", str(SCAN_AT + 60)).replace("SCAN_AT", str(SCAN_AT))


def bonus(auction_id, item, bonus_id, buyout):
    d = a(auction_id, item, 1, "VERY_LONG", buyout=buyout)
    d["item"]["bonus_lists"] = [bonus_id]
    return d


def make_api(tmp_path):
    db = HistoryDB(tmp_path / "data" / "history.db")
    listed = [a(1, 2589, 1, "LONG", buyout=500),
              a(2, 2589, 1, "LONG", buyout=900),
              a(10, 4306, 20, "VERY_LONG", unit_price=20),
              a(11, 4306, 20, "VERY_LONG", unit_price=20),
              bonus(12, 6268, 12722, 9000),
              bonus(13, 6268, 12723, 9000)]
    db.record("eu", HOUSE, listed, T0, "lm1")
    db.record("eu", HOUSE, listed, T0 + timedelta(hours=1), "lm2")
    db.save_items([(2589, "Linen Cloth", "COMMON"), (4306, "Silk Cloth", "COMMON"),
                   (6268, "Training Sword", "UNCOMMON")], T0)
    db.close()
    return tmp_path / "data" / "history.db"


def make_game(tmp_path):
    addons = tmp_path / "WoW" / "_forever_" / "Interface" / "AddOns"
    addons.mkdir(parents=True)
    saved = tmp_path / "WoW" / "_forever_" / "WTF" / "Account" / "ACC1" / "SavedVariables"
    saved.mkdir(parents=True)
    path = saved / ingame.FILE_NAME
    path.write_bytes(LUA.encode("utf-8"))
    return addons, path


def test_item_string_suffix():
    assert ingame.suffix_of_item_string("item:6268::::::12722") == "of the Bear"
    assert ingame.suffix_of_item_string("item:2589::::::") == ""
    assert ingame.suffix_of_item_string("item:6268:0:0:0:0:0:0:0:20:0:0:0:1:12722") \
        == "of the Bear"
    assert ingame.suffix_of_item_string("") == ""


def test_check_copies_imports_and_matches(tmp_path):
    db_path = make_api(tmp_path)
    addons, source = make_game(tmp_path)
    data_dir = tmp_path / "data"
    assert ingame.saved_variables_files(str(addons)) == [source]

    result = ingame.check(str(addons), data_dir, db_path, "eu", now=SCAN_AT + 600)
    assert result.new_scans == 1 and not result.problem
    copies = list((data_dir / "addon-files").glob("ACC1-AuctionForeverScanner-*.lua"))
    assert len(copies) == 1 and copies[0].read_bytes() == LUA.encode("utf-8")
    assert "1 new scan" in result.text() and "removed" not in result.text()
    assert source.exists() and result.deleted == []
    # Not changed since: not even read again.
    unchanged = ingame.check(str(addons), data_dir, db_path, "eu", now=SCAN_AT + 700)
    assert unchanged.same == [source] and not unchanged.copied

    data = MarketData(db_path, "eu")
    scans = data.ingame_scans()
    assert [s["status"] for s in scans] == ["complete", "aborted"]
    scan = scans[0]
    assert (scan["matched"], scan["ambiguous"], scan["unmatched"]) == (2, 2, 1)
    assert scan["api_house_id"] == HOUSE.id and scan["auction_count"] == 5

    rows = data.ingame_auctions(scan["scan_id"])
    by = {(r["item_id"], r["quantity"], r["seller"]): r for r in rows}
    linen = by[(2589, 1, "José-Forever")]
    assert linen["match"] == "matched" and linen["auction_id"] == 1
    assert linen["name"] == "Linen Cloth"
    bear = by[(6268, 1, "Cid")]
    assert bear["suffix"] == "of the Bear" and bear["auction_id"] == 12
    assert by[(4306, 20, "Ann")]["match"] == "ambiguous"
    assert by[(4306, 20, "Ann")]["candidates"] == 2
    assert by[(2589, 5, "Dan")]["match"] == "not_found"
    assert [r["seller"] for r in data.ingame_auctions(scan["scan_id"], "matched")] \
        == ["José-Forever", "Cid"]
    assert len(data.ingame_auctions(scan["scan_id"], name="silk")) == 2

    # The seller reaches the order book and the auction details.
    book = {r["auction_id"]: r["seller"] for r in data.book_now(2589, Context("pve_alliance"))}
    assert book[1] == "José-Forever" and book[2] is None
    detail = data.auction_detail("eu", HOUSE.id, 12)
    assert detail["ingame"][0]["seller"] == "Cid"

    status = ingame.status(db_path)
    assert status["last_copy_at"] == SCAN_AT + 600 and status["scans"] == 2

    # The game writes the same content again: not copied, not processed, kept.
    source.write_bytes(LUA.encode("utf-8"))
    again = ingame.check(str(addons), data_dir, db_path, "eu", now=SCAN_AT + 900)
    assert not again.copied and again.same == [source] and again.new_scans == 0
    assert "same as the last one" in again.text() and source.exists()
    # Different content (the old scan again plus a new one): only the new one is added.
    start = LUA.index("\t\t{")
    block = LUA[start:LUA.index("\n\t\t},", start) + 5].replace(str(SCAN_AT), str(SCAN_AT + 300))
    newer = LUA[:start] + block + "\n" + LUA[start:]
    source.write_bytes(newer.encode("utf-8"))
    third = ingame.check(str(addons), data_dir, db_path, "eu", now=SCAN_AT + 1200)
    assert len(third.copied) == 1 and third.new_scans == 1 and source.exists()
    assert len(data.ingame_scans()) == 3
    assert len(data.ingame_auctions(scan["scan_id"])) == 5
    rows, total = data.ingame_auctions(scan["scan_id"], limit=2)
    assert len(rows) == 2 and total == 5
    # Nothing new in the API: the recent scans are not matched again.
    assert ingame.check(str(addons), data_dir, db_path, "eu", now=SCAN_AT + 1500).rematched == 0


def test_same_seller_stacks_are_matched(tmp_path):
    db_path = make_api(tmp_path)
    addons, source = make_game(tmp_path)
    source.write_bytes(LUA.replace(";Bob;", ";Ann;").encode("utf-8"))
    ingame.check(str(addons), tmp_path / "data", db_path, "eu", now=SCAN_AT + 60)
    data = MarketData(db_path, "eu")
    scan = data.ingame_scans()[0]
    assert (scan["matched"], scan["ambiguous"]) == (4, 0)
    silk = data.ingame_auctions(scan["scan_id"], name="silk")
    assert sorted(r["auction_id"] for r in silk) == [10, 11]


def test_no_api_download_close_enough(tmp_path):
    db_path = make_api(tmp_path)
    addons, source = make_game(tmp_path)
    late = SCAN_AT + 10 * 3600
    source.write_bytes(LUA.replace(str(SCAN_AT), str(late)).encode("utf-8"))
    ingame.check(str(addons), tmp_path / "data", db_path, "eu", now=late)
    scan = MarketData(db_path, "eu").ingame_scans()[0]
    assert scan["matched"] == 0 and scan["unmatched"] == 5
    assert "within 3 hours" in scan["note"]


def test_check_without_folder(tmp_path):
    result = ingame.check("", tmp_path, tmp_path / "history.db", "eu")
    assert "SavedVariables folder" in result.text()
    result = ingame.check(str(tmp_path), tmp_path, tmp_path / "history.db", "eu")
    assert result.files == [] and "no new addon file" in result.text()


def test_savedvariables_folder_setting(tmp_path):
    db_path = make_api(tmp_path)
    _addons, source = make_game(tmp_path)
    saved = source.parent
    # The folder itself, the file, or a folder above the accounts.
    assert ingame.saved_variables_files("", str(saved)) == [source]
    assert ingame.saved_variables_files("", str(source)) == [source]
    assert ingame.saved_variables_files("", str(tmp_path / "WoW")) == [source]
    assert ingame.saved_variables_files("", str(tmp_path / "nothing")) == []
    # Used instead of the AddOns folder (here not set at all).
    result = ingame.check("", tmp_path / "data", db_path, "eu", now=SCAN_AT + 60,
                          saved_path=str(saved))
    assert result.new_scans == 1
    assert list((tmp_path / "data" / "addon-files").glob("ACC1-AuctionForeverScanner-*.lua"))


MAILS = r'''
	["mailResults"] = {
		{
			["mailKey"] = "Tester-Forever-1",
			["outcome"] = "sold",
			["receivedAt"] = 1767225000,
			["region"] = "eu",
			["realm"] = "Forever",
			["character"] = "Tester",
			["playerFaction"] = "Alliance",
			["house"] = "Alliance",
			["sender"] = "Alliance Auction House",
			["subject"] = "Auction successful: Linen Cloth (5)",
			["itemName"] = "Linen Cloth",
			["quantity"] = 5,
			["money"] = 2400,
			["buyout"] = 2500,
			["deposit"] = 25,
			["cut"] = 125,
			["otherPlayer"] = "Buyer",
		},
		{
			["mailKey"] = "Tester-Forever-2",
			["outcome"] = "expired",
			["receivedAt"] = 1767226000,
			["region"] = "eu",
			["character"] = "Tester",
			["house"] = "Alliance",
			["itemName"] = "Silk Cloth",
			["itemID"] = 4306,
			["quantity"] = 20,
			["money"] = 0,
		},
		{
			["mailKey"] = "Tester-Forever-3",
			["outcome"] = "won",
			["receivedAt"] = 1767226000,
			["character"] = "Tester",
			["house"] = "Alliance",
			["itemName"] = "Silk Cloth",
			["money"] = 0,
		},
	},
'''


def test_mailbox_results_are_imported_once(tmp_path):
    db_path = make_api(tmp_path)
    addons, source = make_game(tmp_path)
    text = LUA.replace('\t["formatVersion"] = 1,', '\t["formatVersion"] = 1,' + MAILS)
    source.write_bytes(text.encode("utf-8"))
    result = ingame.check(str(addons), tmp_path / "data", db_path, "eu", now=SCAN_AT + 60)
    assert result.new_mails == 2 and "2 new mailbox result" in result.text()
    from auction_forever import dbfiles
    conn = dbfiles.connect(db_path)
    rows = conn.execute("SELECT outcome, item_id, quantity, unit_price, gross, cut, deposit,"
                        " net, house_id FROM my_auction_results ORDER BY mail_key").fetchall()
    assert rows[0] == ("sold", 2589, 5, 500, 2500, 125, 25, 2375, HOUSE.id)
    assert rows[1][:3] == ("expired", 4306, 20)
    # The same records again (a new file): nothing added twice.
    source.write_bytes((text + "\n").encode("utf-8"))
    again = ingame.check(str(addons), tmp_path / "data", db_path, "eu", now=SCAN_AT + 120)
    assert again.new_mails == 0
    assert conn.execute("SELECT COUNT(*) FROM my_auction_results").fetchone()[0] == 2
    conn.close()


def _plain_tokens(text):
    """The tokens without the runs of strings (the reader before them)."""
    from auction_forever import scan_reader as sr
    tokens, pos = [], 0
    while pos < len(text):
        match = sr._TOKEN_RE.match(text, pos)
        assert match, text[pos:pos + 20]
        pos = match.end()
        if match.lastgroup not in ("ws", "comment", "eq"):
            tokens.append((match.lastgroup, match.group(match.lastgroup)))
    return tokens


def test_runs_of_strings_read_like_single_values():
    from auction_forever import scan_reader as sr
    text = '''
X = {
	["rows"] = {
		"1;item:1::::::;1;4;2;5;0;2;1;5;Ann;0", -- [1]
		"2;item:2::::::;1;4;2;5;0;2;1;5;Jos\\195\\169;0", -- [2]
		"3;item:3::::::;1;4;2;5;0;2;1;5;Zo\xc3\xab;0", -- [3]
		"with -- two dashes", "and a } brace",
		"", -- [6]
		"quote \\" inside", -- [7]
		"before a long comment", --[[ "not a row",
		still the comment ]] "after it",
		"last one without a comma"
	},
	["mixed"] = { "a", 1, "b", { "c", "d", }, ["k"] = "v", "e"; "f", },
	["empty"] = {},
	["one"] = { "x", },
}
Y = "top"
'''
    parsed = sr.parse_saved_variables(text)
    assert parsed == sr._Parser(_plain_tokens(text)).assignments()
    rows = parsed["X"]["rows"]
    assert len(rows) == 10 and rows[2].endswith("Zoë;0") and rows[1].endswith("José;0")
    assert rows[3:9] == ["with -- two dashes", "and a } brace", "", 'quote " inside',
                         "before a long comment", "after it"]
    assert parsed["X"]["mixed"] == {1: "a", 2: 1, 3: "b", 4: ["c", "d"], 5: "e", 6: "f",
                                    "k": "v"}
    assert parsed["X"]["one"] == ["x"] and parsed["Y"] == "top"
    # the rows of the scans come as runs, not one token each
    kinds = [kind for kind, _ in sr._tokenize(LUA)]
    assert kinds.count("strings") == 1 and "string" in kinds
    assert sr.parse_saved_variables(LUA) == sr._Parser(_plain_tokens(LUA)).assignments()


def test_rows_are_read_like_before():
    from auction_forever import scan_reader as sr
    a1 = sr.parse_row("2589;item:2589::::::;5;2000;20;3000.0;1.5e+03;3;;5;Dan;")
    assert (a1.min_bid, a1.buyout, a1.bid_amount, a1.quality, a1.sale_status) \
        == (2000, 3000, 1500, None, 0)
    assert a1.time_left == 3 and a1.level == 5 and a1.owner == "Dan"


def test_stored_scans_are_not_parsed_again(tmp_path):
    scans, _mails = ingame.load_file(LUA.encode("utf-8"))
    first = scans[0]
    assert len(first.auctions) == 5
    again, _mails = ingame.load_file(LUA.encode("utf-8"), {first.id})
    assert again[0].id == first.id and again[0].auctions is None
    assert again[0].auction_count == first.auction_count
    assert again[1:] == scans[1:]


def test_matching_again_only_writes_what_changed(tmp_path):
    db_path = make_api(tmp_path)
    addons, _source = make_game(tmp_path)
    ingame.check(str(addons), tmp_path / "data", db_path, "eu", now=SCAN_AT + 600)
    db = HistoryDB(db_path)
    try:
        (scan_id,) = db.conn.execute("SELECT scan_id FROM addon_scans WHERE rows_stored > 0"
                                     ).fetchone()
        rows = "SELECT row_no, match, auction_id, candidates FROM addon_auctions ORDER BY 1"
        before = db.conn.execute(rows).fetchall()
        changes = db.conn.total_changes
        assert ingame.match_scan(db.conn, scan_id, "eu") == (2, 2, 1)
        db.conn.commit()
        assert db.conn.execute(rows).fetchall() == before
        # the scan's own line and the sellers, none of its 5 unchanged rows
        assert db.conn.total_changes - changes <= 3
        db.conn.execute("UPDATE addon_auctions SET match='no_api', auction_id=NULL"
                        " WHERE row_no = 0")
        db.conn.commit()
        ingame.match_scan(db.conn, scan_id, "eu")
        db.conn.commit()
        assert db.conn.execute(rows).fetchall() == before
    finally:
        db.close()


def test_unreadable_file_never_pushes_good_copies_out(tmp_path):
    # Phase 0 audit A5-15: before, an unreadable file was copied at every check
    # (every 5 min) and after KEEP_COPIES checks no good copy was left.
    db_path = make_api(tmp_path)
    addons, source = make_game(tmp_path)
    data_dir = tmp_path / "data"
    first = ingame.check(str(addons), data_dir, db_path, "eu", now=SCAN_AT + 600)
    assert first.new_scans == 1 and len(first.copied) == 1
    good = first.copied[0]
    for i in range(ingame.KEEP_COPIES + 3):
        source.write_bytes(b"PriceBrokerForeverDB = { broken " + str(i).encode())
        bad = ingame.check(str(addons), data_dir, db_path, "eu", now=SCAN_AT + 900 + i * 300)
        assert bad.problem and not bad.copied
    folder = data_dir / "addon-files"
    assert good.exists() and good.read_bytes() == LUA.encode("utf-8")
    assert len(list(folder.glob("ACC1-AuctionForeverScanner-*.lua"))) == 1
    bads = list(folder.glob("*" + ingame.BAD_SUFFIX))
    assert len(bads) == 1 and bads[0].read_bytes().endswith(str(ingame.KEEP_COPIES + 2).encode())


# -- PR 5 (A2-27, A5-12, A5-16): data lost before import is told, and kept ------------------
def test_a_cut_file_still_gives_its_complete_scans(tmp_path):
    db_path = make_api(tmp_path)
    addons, source = make_game(tmp_path)
    cut = LUA[:LUA.index('["house"] = "Horde"') + 5]      # the game stopped while writing
    source.write_bytes(cut.encode("utf-8"))
    data_dir = tmp_path / "data"
    res = ingame.check(str(addons), data_dir, db_path, "eu", now=SCAN_AT + 600)
    assert res.new_scans == 1 and not res.problem
    assert any("the file was cut" in w for w in res.warnings)
    assert any("1 scan(s) and 0 mailbox result(s) could not be read" in w for w in res.warnings)
    assert "Warning:" in res.text()
    folder = data_dir / "addon-files"
    # kept only as the one bad copy: never as a good copy
    assert not list(folder.glob("ACC1-AuctionForeverScanner-2*.lua"))
    assert len(list(folder.glob("*" + ingame.BAD_SUFFIX))) == 1
    data = MarketData(db_path, "eu")
    assert [s["status"] for s in data.ingame_scans()] == ["complete"]


def test_one_bad_row_no_longer_rejects_the_file(tmp_path):
    db_path = make_api(tmp_path)
    addons, source = make_game(tmp_path)
    source.write_bytes(LUA.replace('"4306;item:4306::::::;20;300;20;400;0;3;1;5;Bob;0"',
                                   '"4306;item:4306;broken"').encode("utf-8"))
    res = ingame.check(str(addons), tmp_path / "data", db_path, "eu", now=SCAN_AT + 600)
    assert res.new_scans == 1 and "1 unreadable auction row(s) skipped" in res.warnings
    rows = MarketData(db_path, "eu").ingame_auctions(f"{SCAN_AT}-Alliance")
    assert len(rows) == 4


def test_a_scan_whose_rows_the_addon_dropped_is_told(tmp_path):
    db_path = make_api(tmp_path)
    addons, source = make_game(tmp_path)
    text = LUA.replace('["auctions"] = {', '["rowsDropped"] = true, ["auctionsX"] = {', 1)
    source.write_bytes(text.encode("utf-8"))
    res = ingame.check(str(addons), tmp_path / "data", db_path, "eu", now=SCAN_AT + 600)
    assert any("lost their rows in game before being imported" in w for w in res.warnings)


def test_a_full_post_log_that_starts_after_the_last_import_is_told(tmp_path):
    from auction_forever import ownresults

    db = HistoryDB(tmp_path / "history.db")

    def log(start, n):
        rows = "".join(f'{{ ["at"] = {start + i}, ["itemID"] = 2589, ["quantity"] = 1,'
                       f' ["unitPrice"] = {100 + i}, ["character"] = "Me" }},' for i in range(n))
        return ownresults.read_broker(f'PriceBrokerForeverDB = {{ ["postLog"] = {{ {rows} }} }}'
                                      .encode())
    first = log(1000, 10)
    assert ownresults.log_gaps(db.conn, first, "eu") == []
    ownresults.import_broker(db.conn, first, "eu", now=2000)
    # not full: a later start is just no posts in between
    assert ownresults.log_gaps(db.conn, log(9000, 20), "eu") == []
    full = log(90000, ownresults.LOG_CAP)
    lines = ownresults.log_gaps(db.conn, full, "eu")
    assert len(lines) == 1 and "post log is full (500)" in lines[0]
    # full but overlapping what is stored: nothing lost
    assert ownresults.log_gaps(db.conn, log(1005, ownresults.LOG_CAP), "eu") == []
    db.close()


# -- review P0-14: a partly imported scan stays repairable ---------------------------------
SCAN_ID = f"{SCAN_AT}-Alliance"
BAD_ROW = LUA.replace('"4306;item:4306::::::;20;300;20;400;0;3;1;5;Bob;0"', '"4306;item:4306;broken"')


def _scan_state(db_path):
    from auction_forever import dbfiles
    conn = dbfiles.connect(db_path)
    try:
        head = conn.execute("SELECT import_state, rows_stored, rows_expected, rows_rejected,"
                            " status, matched + ambiguous + unmatched FROM addon_scans"
                            " WHERE scan_id = ?", (SCAN_ID,)).fetchone()
        rows = conn.execute("SELECT row_no, item_id, quantity, seller, match FROM"
                            " addon_auctions WHERE scan_id = ? ORDER BY row_no",
                            (SCAN_ID,)).fetchall()
        n_scans = conn.execute("SELECT COUNT(*) FROM addon_scans").fetchone()[0]
    finally:
        conn.close()
    return head, rows, n_scans


def _check(addons, tmp_path, db_path, source, text, at):
    source.write_bytes(text.encode("utf-8"))
    return ingame.check(str(addons), tmp_path / "data", db_path, "eu", now=at)


def test_a_partial_scan_is_repaired_by_a_later_complete_copy(tmp_path):
    db_path = make_api(tmp_path)
    addons, source = make_game(tmp_path)
    # 1. the incomplete copy: one bad row
    res = _check(addons, tmp_path, db_path, source, BAD_ROW, SCAN_AT + 600)
    assert res.new_scans == 1
    assert any("imported only in part" in w for w in res.warnings)
    head, rows, _ = _scan_state(db_path)
    assert head[:5] == ("partial", 4, 5, 1, "complete")   # game status apart from import
    assert [r[0] for r in rows] == [0, 1, 3, 4]               # the bad row leaves its gap
    assert head[5] == 4                                       # every stored row was matched
    # a partial scan is no full picture: left out of the whole-scan users
    from auction_forever import analysis, dbfiles
    conn = dbfiles.connect(db_path)
    assert analysis.latest_addon_scan(conn, "eu", [HOUSE.id]) is None
    conn.close()
    # 2. the complete copy fills the missing row, nothing stored is replaced
    res = _check(addons, tmp_path, db_path, source, LUA, SCAN_AT + 900)
    assert res.new_scans == 1 and not any("in part" in w for w in res.warnings)
    head2, rows2, n = _scan_state(db_path)
    assert head2[:4] == ("complete", 5, 5, 0) and n == 2
    assert [r[0] for r in rows2] == [0, 1, 2, 3, 4]
    assert [r for r in rows2 if r[0] != 2] == rows            # old rows unchanged
    assert rows2[2][1:4] == (4306, 20, "Bob")
    assert head2[5] == 5                                      # matched again, all rows
    conn = dbfiles.connect(db_path)
    assert analysis.latest_addon_scan(conn, "eu", [HOUSE.id]) == SCAN_ID
    conn.close()
    # 3. both again, in both orders: nothing changes (idempotent), never downgraded
    for at, text in ((SCAN_AT + 1200, BAD_ROW), (SCAN_AT + 1500, LUA + "\n"),
                     (SCAN_AT + 1800, BAD_ROW + "\n")):
        res = _check(addons, tmp_path, db_path, source, text, at)
        assert res.new_scans == 0
        assert _scan_state(db_path)[:2] == (head2, rows2)


def test_the_same_partial_copy_twice_adds_nothing(tmp_path):
    db_path = make_api(tmp_path)
    addons, source = make_game(tmp_path)
    _check(addons, tmp_path, db_path, source, BAD_ROW, SCAN_AT + 600)
    first = _scan_state(db_path)
    res = _check(addons, tmp_path, db_path, source, BAD_ROW + "\n", SCAN_AT + 900)
    assert res.new_scans == 0 and _scan_state(db_path) == first


def test_a_scan_cut_inside_its_rows_is_partial_then_repaired(tmp_path):
    db_path = make_api(tmp_path)
    addons, source = make_game(tmp_path)
    # the game stopped after the third row of the scan (the rows written after the
    # scan's id: without its id a cut scan cannot be told apart and is lost)
    start, end = LUA.index('\t\t\t["auctions"] = {'), LUA.index('\t\t\t["character"]')
    whole = LUA[:start] + LUA[end:LUA.index('\n\t\t},')] + LUA[start:end] + \
        LUA[LUA.index('\n\t\t},'):]
    cut = whole[:whole.index('"6268;item:6268')]
    res = _check(addons, tmp_path, db_path, source, cut, SCAN_AT + 600)
    assert res.new_scans == 1 and any("the file was cut" in w for w in res.warnings)
    head, rows, _ = _scan_state(db_path)
    assert head[0] == "partial" and head[2] == 5 and len(rows) == 3   # count: auctionCount
    folder = tmp_path / "data" / "addon-files"
    assert not list(folder.glob("ACC1-AuctionForeverScanner-2*.lua"))
    res = _check(addons, tmp_path, db_path, source, LUA, SCAN_AT + 900)
    head, rows, _ = _scan_state(db_path)
    assert head[:3] == ("complete", 5, 5) and len(rows) == 5
    assert head[4] == "complete"
    assert len(list(folder.glob("ACC1-AuctionForeverScanner-2*.lua"))) == 1


def test_a_damaged_source_is_never_deleted(tmp_path):
    db_path = make_api(tmp_path)
    addons, source = make_game(tmp_path)
    source.write_bytes(BAD_ROW.encode("utf-8"))
    res = ingame.check(str(addons), tmp_path / "data", db_path, "eu", now=SCAN_AT + 600,
                       delete_source=True)
    assert res.new_scans == 1 and source.exists() and res.deleted == []
    source.write_bytes(LUA.encode("utf-8"))
    res = ingame.check(str(addons), tmp_path / "data", db_path, "eu", now=SCAN_AT + 900,
                       delete_source=True)
    assert res.deleted == [source] and not source.exists()


def test_an_import_stopped_before_the_mails_is_read_again(tmp_path, monkeypatch):
    import pytest

    from auction_forever import dbfiles
    db_path = make_api(tmp_path)
    addons, source = make_game(tmp_path)
    text = LUA.replace('\t["formatVersion"] = 1,', '\t["formatVersion"] = 1,' + MAILS)
    source.write_bytes(text.encode("utf-8"))
    real = ingame.import_mails

    def stop(*_a, **_k):
        raise KeyboardInterrupt("the app was closed")

    monkeypatch.setattr(ingame, "import_mails", stop)
    with pytest.raises(KeyboardInterrupt):
        ingame.check(str(addons), tmp_path / "data", db_path, "eu", now=SCAN_AT + 600)
    conn = dbfiles.connect(db_path)
    assert conn.execute("SELECT COUNT(*) FROM addon_scans").fetchone()[0] == 2
    assert conn.execute("SELECT COUNT(*) FROM my_auction_results").fetchone()[0] == 0
    # the file does not count as read: no hash, no time
    assert conn.execute("SELECT COUNT(*) FROM meta WHERE key LIKE 'addon_file_%'"
                        ).fetchone()[0] == 0
    conn.close()
    monkeypatch.setattr(ingame, "import_mails", real)
    res = ingame.check(str(addons), tmp_path / "data", db_path, "eu", now=SCAN_AT + 700)
    assert res.new_mails == 2 and res.new_scans == 0 and not res.same
    head, rows, n = _scan_state(db_path)
    assert head[0] == "complete" and len(rows) == 5 and n == 2
    # and now it does: the same file is not read again
    res = ingame.check(str(addons), tmp_path / "data", db_path, "eu", now=SCAN_AT + 800)
    assert res.same == [source] and res.new_mails == 0


def test_a_partial_scan_waits_in_the_intrahour_pass():
    from auction_forever import intrahour
    H = 3600
    now = 100 * H
    pending = [("a", "eu", 114, now - 3 * H, 0, 1, True),
               ("p", "eu", 114, now - 2 * H, 0, 1, False),   # partial: waits, holds b
               ("b", "eu", 114, now - H, 0, 1, True)]
    ready, waiting = intrahour.ready_scans(pending, now)
    assert [r[0] for r in ready] == ["a"] and waiting == 2
    # never filled within WAIT_FINAL_H: left out, the others go on
    late = now + int(intrahour.WAIT_FINAL_H * H)
    ready, waiting = intrahour.ready_scans(pending, late)
    assert [r[0] for r in ready] == ["a", "b"] and waiting == 0


# -- review P0-14 (final): the packed format 2 (auctionChunks of 500 rows) ---------------
PACKED_AT = SCAN_AT + 3600
PACKED_ID = f"{PACKED_AT}-Alliance"


def _packed_row(n):
    return f"{2589 + n % 3};item:{2589 + n % 3}::::::;{1 + n % 20};100;1;{200 + n};0;2;1;5;S{n};0"


def _packed_lua(chunks, count=1500):
    """A real format 2 file: one scan of `count` rows in chunks of 500. `chunks`
    gives each chunk's Lua text (None = left out, i.e. written as [i] = ...)."""
    parts = []
    for i, chunk in enumerate(chunks, 1):
        if chunk is not None:
            parts.append(f"[{i}] = {chunk},")
    body = "\n\t\t\t\t".join(parts)
    return (
        "AuctionForeverScannerDB = {\n\t[\"formatVersion\"] = 2,\n\t[\"scans\"] = {\n\t\t{\n"
        f"\t\t\t[\"auctionChunks\"] = {{\n\t\t\t\t{body}\n\t\t\t}},\n"
        f"\t\t\t[\"auctionCount\"] = {count},\n"
        "\t\t\t[\"character\"] = \"Tester\",\n"
        f"\t\t\t[\"finishedAt\"] = {PACKED_AT + 60},\n"
        "\t\t\t[\"house\"] = \"Alliance\",\n"
        f"\t\t\t[\"id\"] = \"{PACKED_ID}\",\n"
        "\t\t\t[\"region\"] = \"eu\",\n\t\t\t[\"realm\"] = \"Forever\",\n"
        f"\t\t\t[\"startedAt\"] = {PACKED_AT},\n"
        "\t\t\t[\"status\"] = \"complete\",\n\t\t},\n\t},\n}\n")


def _chunk(first, n=500):
    # the game writes the newlines of a packed string as "\n" escapes
    return '"' + "\\n".join(_packed_row(k) for k in range(first, first + n)) + '"'


GOOD = [_chunk(0), _chunk(500), _chunk(1000)]


def _packed_state(db_path):
    from auction_forever import dbfiles
    conn = dbfiles.connect(db_path)
    try:
        head = conn.execute("SELECT import_state, rows_stored, rows_expected, rows_rejected"
                            " FROM addon_scans WHERE scan_id = ?", (PACKED_ID,)).fetchone()
        rows = conn.execute("SELECT row_no, item_id, quantity, buyout, seller FROM"
                            " addon_auctions WHERE scan_id = ? ORDER BY row_no",
                            (PACKED_ID,)).fetchall()
    finally:
        conn.close()
    return head, rows


def _expected_rows():
    out = []
    for n in range(1500):
        item = 2589 + n % 3
        out.append((n, item, 1 + n % 20, 200 + n, f"S{n}"))
    return out


def _good_copies(tmp_path):
    return sorted((tmp_path / "data" / "addon-files").glob("ACC1-AuctionForeverScanner-2*.lua"))


@pytest.mark.parametrize("broken", ["missing", "not a string"])
def test_packed_scan_with_its_second_chunk_lost_keeps_places_and_is_repaired(tmp_path, broken):
    db_path = make_api(tmp_path)
    addons, source = make_game(tmp_path)
    full = _packed_lua(GOOD)
    second = None if broken == "missing" else "12345"
    bad = _packed_lua([GOOD[0], second, GOOD[2]])
    res = _check(addons, tmp_path, db_path, source, bad, PACKED_AT + 600)
    assert res.new_scans == 1 and any("imported only in part" in w for w in res.warnings)
    head, rows = _packed_state(db_path)
    # 1-3: places kept (rows 0-499 and 1000-1499), count from auctionCount, never complete
    assert head == ("partial", 1000, 1500, 500)
    want = _expected_rows()
    assert rows == want[:500] + want[1000:]
    assert not _good_copies(tmp_path)          # 6: a damaged file is never a good copy
    # 5: the complete file fills the gap, nothing doubled
    res = _check(addons, tmp_path, db_path, source, full, PACKED_AT + 900)
    assert res.new_scans == 1
    head, rows = _packed_state(db_path)
    assert head == ("complete", 1500, 1500, 0) and rows == want
    copies = _good_copies(tmp_path)
    assert len(copies) == 1
    # both again, in both orders: nothing changes
    for at, text in ((PACKED_AT + 1200, bad), (PACKED_AT + 1500, full + "\n"),
                     (PACKED_AT + 1800, bad + "\n")):
        res = _check(addons, tmp_path, db_path, source, text, at)
        assert res.new_scans == 0 and _packed_state(db_path) == (head, want)
    # 6: the damaged copies never pushed a good one out (only the two good files are)
    after = _good_copies(tmp_path)
    assert copies[0] in after and len(after) == 2
    assert len(list((tmp_path / "data" / "addon-files").glob("*" + ingame.BAD_SUFFIX))) == 1


def test_packed_rows_whose_places_are_uncertain_are_only_evidence(tmp_path):
    """4: a chunk of the wrong size (a row lost inside it): the places of its
    rows, and of nothing else, could be told; the scan is kept as evidence
    only, never stored as rows nor used, and the complete copy imports it."""
    db_path = make_api(tmp_path)
    addons, source = make_game(tmp_path)
    short = '"' + "\\n".join(_packed_row(k) for k in range(500, 1000) if k != 700) + '"'
    res = _check(addons, tmp_path, db_path, source, _packed_lua([GOOD[0], short, GOOD[2]]),
                 PACKED_AT + 600)
    assert res.new_scans == 0
    head, rows = _packed_state(db_path)
    assert head == ("unplaced", 0, 1500, 1499) and rows == []
    from auction_forever import analysis, dbfiles
    conn = dbfiles.connect(db_path)
    assert analysis.latest_addon_scan(conn, "eu", [HOUSE.id]) is None
    conn.close()
    res = _check(addons, tmp_path, db_path, source, _packed_lua(GOOD), PACKED_AT + 900)
    assert res.new_scans == 1
    assert _packed_state(db_path) == (("complete", 1500, 1500, 0), _expected_rows())


def test_packed_reader_places_and_counts():
    from auction_forever import scan_reader
    from auction_forever.scan_reader import parse_saved_variables

    def scan(text):
        db = parse_saved_variables(text)["AuctionForeverScannerDB"]
        return scan_reader._scan_from_table(db["scans"][0])

    whole = scan(_packed_lua(GOOD))
    assert whole.row_nos == list(range(1500)) and whole.rows_in_file == 1500
    assert whole.rows_placed and not whole.damaged
    # more rows than auctionCount: places cannot be trusted
    assert not scan(_packed_lua(GOOD, count=1400)).rows_placed
    # a chunk past the count
    assert not scan(_packed_lua(GOOD + [_chunk(1500)])).rows_placed
    # the last chunk lost: rows 1000-1499 missing, the others placed
    last = scan(_packed_lua(GOOD[:2] + [None]))
    assert last.rows_placed and last.rows_lost == 500 and last.row_nos == list(range(1000))
