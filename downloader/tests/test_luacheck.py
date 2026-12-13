"""Phase 0 PR 3: the app checks Data.lua before it replaces the file the game loads."""

import pytest

from auction_forever import broker_export as be
from auction_forever import luacheck

from test_broker_export import addons, make_db


def strings(n):
    return "T = {" + ",".join(f'"s{i}"' for i in range(n)) + "}\n"


def lua_loads(text):
    lupa = pytest.importorskip("lupa")
    lua = lupa.lua51.LuaRuntime()
    return lua.eval("function(code) local f, err = loadstring(code); return err end")(text)


def test_counts_like_lua():
    text = """-- comment with "quotes" and {
    T = { a = 1, b = -1, c = 1.0, d = "a", e = 'x', [5] = true, f = false, g = nil,
          h = [[long "string" {]], i = 0x10, j = 16, k = {1, 2, -2}, --[[ block } ]] }
    """
    result = luacheck.check(text)
    assert result.ok
    # T a b c d e f g h i j k | 1 -1 16 2 -2 5 | "x" "long..." | true false nil
    assert result.constants == 12 + 6 + 2 + 3


@pytest.mark.parametrize("text, problem", [
    ('T = { a = "open }\n', "unclosed string"),
    ("T = { a = { 1 }\n", "never closed"),
    ("T = { a = 1 }}\n", "a global name expected near '}'"),
    ("T = { a = ( 1 } )\n", "a value expected near '('"),
    ("T = { a = 1 @ }\n", "Lua cannot read"),
    # P1-08 (review of PR 99): brackets match and every token is valid, but Lua refuses it
    ("T = { a = 1 b = 2 }\n", "',' or '}' expected near 'b'"),
    ("T = { a = }\n", "a value expected near '}'"),
    ("T = { [1] 2 }\n", "'=' expected near 2"),
    ("T = 1 2\n", "a global name expected near 2"),
    ("T { 1 }\n", "'=' expected near '{'"),
    # non-finite numbers as Python's repr() writes them: names, not numbers, in Lua
    ("T = { a = nan }\n", "a value expected near 'nan'"),
    ("T = { a = inf, b = -inf }\n", "a value expected near 'inf'"),
    # outside the data subset, even where Lua would accept it
    ("T = { a = 1 + 2 }\n", "',' or '}' expected near '+'"),
    ("T = { f = function() end }\n", "a value expected near 'function'"),
    ("local T = {}\n", "a global name expected near 'local'"),
    ("T = { a = - b }\n", "a number after '-' expected"),
])
def test_parse_problems(text, problem):
    result = luacheck.check(text)
    assert not result.ok and problem in result.problem


@pytest.mark.parametrize("text", [
    "T = { a = 1 b = 2 }", "T = { a = 1 }}", "T = { [1] 2 }", "T = { a = { 1 }"])
def test_refused_texts_are_refused_by_lua_too(text):
    assert lua_loads(text) is not None


def test_nan_loads_in_lua_as_a_silent_nil():
    """Why nan / inf are refused although Lua loads them: they are global
    names there, so the price would silently be nil."""
    assert lua_loads("T = { a = nan, b = inf }") is None
    assert not luacheck.check("T = { a = nan, b = inf }").ok


@pytest.mark.parametrize("text", [
    "T = {}", "T = {1, 2, 3,}", "T = {a = 1; b = 2;}", "T = { [\"x\"] = { [1] = -0.5e3 } }",
    "A = 1; B = 'x'\nC = [[long]]", "-- only a comment\n", ""])
def test_accepted_texts_load_in_lua(text):
    assert luacheck.check(text).ok and lua_loads(text) is None


def test_non_finite_numbers_never_reach_the_file():
    for bad in (float("nan"), float("inf"), float("-inf")):
        with pytest.raises(be.ExportError, match="not a finite number"):
            be._lua_scalar(bad)
    assert be._lua_scalar(1.5) == "1.5" and be._lua_scalar(-2) == "-2"


def test_too_deep():
    assert "nested" in luacheck.check("T = " + "{" * 151 + "}" * 151).problem


def test_limit_is_lua_51s_own():
    """At the limit Lua loads the file; one value more and Lua refuses it, and
    so does the check (the global name T is the 262,143rd value)."""
    at_limit = strings(luacheck.MAX_CONSTANTS - 1)
    assert luacheck.check(at_limit).constants == luacheck.MAX_CONSTANTS
    assert luacheck.check(at_limit).ok
    assert lua_loads(at_limit) is None
    over = strings(luacheck.MAX_CONSTANTS)
    assert "262,144 different values" in luacheck.check(over).problem
    assert "constant table overflow" in lua_loads(over)


def test_negative_numbers_fold_like_lua():
    n = luacheck.MAX_CONSTANTS - 1
    text = "T = {" + ",".join(str(-i - 1) for i in range(n)) + "}"
    assert luacheck.check(text).ok and lua_loads(text) is None
    text = "T = {" + ",".join(str(-i - 1) for i in range(n + 1)) + "}"
    assert not luacheck.check(text).ok and "constant table overflow" in lua_loads(text)


def test_export_over_the_limit_keeps_the_last_good_file(tmp_path):
    db = make_db(tmp_path)
    folder = addons(tmp_path) / be.DATA_ADDON
    result = be.export(db.conn, "eu", folder, now=1767225600)
    assert 0 < result.constants < 1000
    before = (folder / "Data.lua").read_text()
    toc = (folder / f"{be.DATA_ADDON}.toc").read_text()
    data = be.collect(db.conn, "eu", now=1767229200)
    items = data["markets"]["pve_horde"]["items"]
    template = next(iter(items.values()))
    for i in range(140_000):   # two new numbers per item: over 262,143
        items[100_000 + i] = [-(i + 1)] + list(template[1:])
    with pytest.raises(be.ExportError, match="keeps the last good file.*262,143"):
        be.write(folder, data)
    assert (folder / "Data.lua").read_text() == before
    assert (folder / f"{be.DATA_ADDON}.toc").read_text() == toc
    assert not list(folder.glob("*.tmp"))
    # a non-finite price in the data: refused before anything is written
    data = be.collect(db.conn, "eu", now=1767229200)
    entry = next(iter(data["markets"]["pve_horde"]["items"].values()))
    entry[1] = float("nan")
    with pytest.raises(be.ExportError, match="not a finite number"):
        be.write(folder, data)
    assert (folder / "Data.lua").read_text() == before
    assert (folder / f"{be.DATA_ADDON}.toc").read_text() == toc
    assert not list(folder.glob("*.tmp"))


def test_export_status_records_the_count(tmp_path):
    db = make_db(tmp_path)
    folder = addons(tmp_path) / be.DATA_ADDON
    result = be.export(db.conn, "eu", folder, now=1767225600)
    be.save_status(tmp_path, result)
    be.save_status(tmp_path, None, "later failure")
    assert be.load_status(tmp_path)["constants"] == result.constants


@pytest.mark.parametrize("where", ["wall", "cut", "item"])
def test_non_finite_numbers_are_caught_on_every_path(tmp_path, where):
    """PR 4 check of PR 100: a nan / inf anywhere in the data (also in the
    settings written with f-strings) never replaces the last good file."""
    db = make_db(tmp_path)
    folder = addons(tmp_path) / be.DATA_ADDON
    be.export(db.conn, "eu", folder, now=1767225600)
    before = (folder / "Data.lua").read_text()
    data = be.collect(db.conn, "eu", now=1767229200)
    assert data["cut"] == {"faction": 0.05, "neutral": 0.15}
    if where == "wall":
        data["wall"] = dict(be.wall_settings(), guard=float("inf"))
    elif where == "cut":
        data["cut"] = {"faction": float("nan"), "neutral": 0.15}
    else:
        next(iter(data["markets"]["pve_horde"]["items"].values()))[0] = float("-inf")
    with pytest.raises(be.ExportError):
        be.write(folder, data)
    assert (folder / "Data.lua").read_text() == before


def test_cut_reaches_the_addon(tmp_path):
    db = make_db(tmp_path)
    folder = addons(tmp_path) / be.DATA_ADDON
    be.export(db.conn, "eu", folder, now=1767225600)
    assert "cut = { faction = 0.05, neutral = 0.15 }," in (folder / "Data.lua").read_text()
    assert '"cs"' in (folder / "Data.lua").read_text()
