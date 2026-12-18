"""The note that tells the scanner addon what the app imported (scanner_note.py)."""

from auction_forever import addonjob, ingame, scanner_note
from auction_forever.history import HistoryDB
from auction_forever.scan_reader import parse_saved_variables
from test_ingame import LUA, MAILS, SCAN_AT, make_api, make_game


def _game_with_mails(tmp_path):
    addons, source = make_game(tmp_path)
    source.write_bytes(LUA.replace('\t["scans"] = {', MAILS + '\t["scans"] = {', 1)
                       .encode("utf-8"))
    (addons / scanner_note.SCANNER).mkdir()
    (addons / scanner_note.SCANNER / "AuctionForeverScanner.toc").write_text(
        "## Interface: 16002\n## Title: x\n")
    return addons, source


def _note(addons):
    text = (addons / scanner_note.NOTE_ADDON / "Imported.lua").read_text(encoding="utf-8")
    return text, parse_saved_variables(text)[scanner_note.NOTE_ADDON]


def test_lists_what_the_database_holds(tmp_path):
    db_path = make_api(tmp_path)
    addons, _source = _game_with_mails(tmp_path)
    now = SCAN_AT + 600
    ingame.check(str(addons), tmp_path / "data", db_path, "eu", now=now)
    db = HistoryDB(db_path)
    try:
        line = scanner_note.write(db.conn, "eu", str(addons), now=now)
        assert "free 1 imported scan(s) and 3 mail result(s)" in line
        text, note = _note(addons)
        # The aborted scan had no rows. 10G.4-B: the "won" mail is stored as
        # purchase evidence (my_won_mails) and acknowledged like the others.
        assert note["scans"] == [f"{SCAN_AT}-Alliance"]
        assert sorted(note["mails"]["Tester"]) == ["Tester-Forever-1", "Tester-Forever-2",
                                                  "Tester-Forever-3"]
        assert note["prune"] is True and note["formatVersion"] == 1
        assert note["writtenAt"] == now
        toc = (addons / scanner_note.NOTE_ADDON / f"{scanner_note.NOTE_ADDON}.toc").read_text()
        assert "## Interface: 16002" in toc and "Imported.lua" in toc
        # Nothing changed: not written again (only the time would differ).
        assert scanner_note.write(db.conn, "eu", str(addons), now=now + 300) == ""
        assert _note(addons)[1]["writtenAt"] == now
        # Switched off in Settings: the addon is told to keep everything.
        line = scanner_note.write(db.conn, "eu", str(addons), prune=False, now=now + 600)
        assert "keep everything" in line and _note(addons)[1]["prune"] is False
        # Another region holds nothing of these.
        assert scanner_note.collect(db.conn, "us", now=now)["scans"] == []
    finally:
        db.close()


def test_not_written_without_the_scanner(tmp_path):
    db_path = make_api(tmp_path)
    addons, _source = make_game(tmp_path)
    db = HistoryDB(db_path)
    try:
        assert scanner_note.write(db.conn, "eu", str(addons)) == ""
        assert scanner_note.write(db.conn, "eu", "") == ""
    finally:
        db.close()
    assert not (addons / scanner_note.NOTE_ADDON).exists()


def test_addons_folder_from_the_savedvariables_setting(tmp_path):
    saved = tmp_path / "WoW" / "_forever_" / "WTF" / "Account" / "A" / "SavedVariables"
    expected = tmp_path / "WoW" / "_forever_" / "Interface" / "AddOns"
    assert scanner_note.addons_dir("", str(saved)) == expected
    assert scanner_note.addons_dir("", str(saved / "AuctionForeverScanner.lua")) == expected
    assert scanner_note.addons_dir("X:/AddOns", str(saved)).as_posix() == "X:/AddOns"
    assert scanner_note.addons_dir("", str(tmp_path)) is None


def test_lua_strings_are_safe():
    assert scanner_note.lua_string('a"b\\c\nd\x01é') == '"a\\"b\\\\c\\010d\\001é"'


def test_addon_job_writes_the_note(tmp_path):
    db_path = make_api(tmp_path)
    addons, _source = _game_with_mails(tmp_path)
    result = addonjob.run(lambda *_a, **_k: None, lambda: False, str(addons), "",
                          str(tmp_path / "data"), str(db_path), "eu")
    assert "told the addon" in result.note_line
    assert _note(addons)[1]["mails"]["Tester"]
