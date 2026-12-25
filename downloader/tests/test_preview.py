"""UX N-05: safe test mode --preview (docs/audit/desktop-ux-n05/WRITE_PATHS.md).

Every test builds a FICTITIOUS installation in tmp_path: the copy (the
preview folder) and, next to it, an "outside" folder standing for the real
game and the real app (World of Warcraft/_forever_ with AddOns, a
SavedVariables sentinel, a Price Broker Data.lua sentinel, a real-app data
folder). The `on` fixture turns preview on for the copy and checks, after
every test, that nothing in the outside tree changed (content, mtime,
mode, links) and that the SavedVariables sentinel is still there.

The W-xx ids are the write paths of the inventory (WRITE_PATHS.md)."""

from __future__ import annotations

import gzip
import hashlib
import json
import logging
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from auction_forever import preview  # noqa: E402
from auction_forever.wowhead import fetch_name as REAL_FETCH_NAME  # noqa: E402
from test_ingame import LUA, SCAN_AT, make_api  # noqa: E402

DOWNLOADER = Path(__file__).resolve().parent.parent
REPO = DOWNLOADER.parent
INVENTORY = REPO / "docs" / "audit" / "desktop-ux-n05" / "WRITE_PATHS.md"
SV_NAME = "AuctionForeverScanner.lua"


# -- the fictitious installation ------------------------------------------------
def tree_state(folder: Path) -> dict:
    """Everything that a write would change: files (content hash, size, mtime,
    mode), folders, links."""
    out = {}
    for dirpath, dirnames, filenames in os.walk(folder, followlinks=False):
        for name in sorted(dirnames + filenames):
            p = Path(dirpath) / name
            st = os.lstat(p)
            rel = p.relative_to(folder).as_posix()
            if os.path.islink(p):
                out[rel] = ("link", os.readlink(p))
            elif p.is_dir():
                out[rel] = ("dir", st.st_mode)
            else:
                out[rel] = ("file", hashlib.sha256(p.read_bytes()).hexdigest(), st.st_size,
                            st.st_mtime_ns, st.st_mode)
    return out


def write_config(copy: Path, **values) -> None:
    raw = {"client_id": "fake-id", "client_secret": "fake-secret", "region": "eu",
           "data_dir": "data"}
    raw.update(values)
    (copy / "config.json").write_text(json.dumps(raw), encoding="utf-8")


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """The pages look up unknown item names on Wowhead: not in these tests."""
    from auction_forever import wowhead
    monkeypatch.setattr(wowhead, "fetch_name", lambda *a, **k: None)


@pytest.fixture
def inst(tmp_path):
    copy = tmp_path / "copy"
    (copy / "data").mkdir(parents=True)
    write_config(copy)
    (copy / "prefs.json").write_text("{}", encoding="utf-8")
    (copy / preview.MARKER).write_text("", encoding="utf-8")   # made by the PO in the copy
    outside = tmp_path / "outside"
    forever = outside / "World of Warcraft" / "_forever_"
    addons = forever / "Interface" / "AddOns"
    (addons / "AuctionForeverScanner").mkdir(parents=True)
    (addons / "AuctionForeverScanner" / "AuctionForeverScanner.toc").write_text("## v1\n")
    broker = addons / "PriceBrokerForever_Data"
    broker.mkdir()
    (broker / "Data.lua").write_text("-- real prices, sentinel\n")
    saved = forever / "WTF" / "Account" / "ACC1" / "SavedVariables"
    saved.mkdir(parents=True)
    (saved / SV_NAME).write_bytes(LUA.encode("utf-8"))
    real_app = outside / "real-app"
    (real_app / "data").mkdir(parents=True)
    (real_app / "data" / "history.db").write_bytes(b"real database, sentinel")
    (real_app / "config.json").write_text("{}")
    target = outside / "empty-target"
    target.mkdir()
    return SimpleNamespace(tmp=tmp_path, copy=copy, outside=outside, addons=addons,
                           broker=broker, saved=saved, sv=saved / SV_NAME, real_app=real_app,
                           target=target)


@pytest.fixture
def on(inst, monkeypatch):
    """Preview on for the copy; afterwards: nothing outside changed."""
    monkeypatch.chdir(inst.tmp)
    before = tree_state(inst.outside)
    preview.activate(inst.copy)
    try:
        yield inst
    finally:
        preview._deactivate_for_tests()
        if "auction_forever.gui.preview_ui" in sys.modules:
            sys.modules["auction_forever.gui.preview_ui"]._unguard_dialogs_for_tests()
    assert tree_state(inst.outside) == before
    assert inst.sv.read_bytes() == LUA.encode("utf-8")


# -- off by default -----------------------------------------------------------------
def test_nothing_changes_without_preview(inst):
    from auction_forever import config
    from auction_forever.gui.app import restart_command

    assert not preview.active() and preview.root() is None
    preview.check_write(inst.outside / "x")          # no-op
    assert preview.is_inside(inst.outside / "x")
    assert config.app_dir() == DOWNLOADER
    assert preview.restart_args(["--x"]) == ["--x"]
    assert restart_command(["--x"]) == ["-m", "auction_forever", "--x"]
    write_config(inst.copy, wow_addons_path=str(inst.addons))
    cfg, _created = config.load_config(inst.copy / "config.json")
    assert cfg.wow_addons_path == str(inst.addons)   # not emptied
    assert preview.ENV not in os.environ


# -- the preview folder itself ---------------------------------------------------------
def test_root_refusals(inst, monkeypatch):
    assert "does not exist" in preview.root_problem(inst.tmp / "missing")
    assert "does not exist" in preview.root_problem(inst.copy / "config.json")
    link = inst.tmp / "link-to-copy"
    link.symlink_to(inst.copy, target_is_directory=True)
    assert "link" in preview.root_problem(link)
    assert "whole drive" in preview.root_problem(os.path.abspath(os.sep))
    # the home folder is refused whichever variable names it: HOME (POSIX),
    # USERPROFILE or HOMEDRIVE + HOMEPATH (Windows; expanduser ignores HOME there)
    nobody = str(inst.tmp / "nobody")
    for name in ("HOME", "USERPROFILE", "HOMEDRIVE", "HOMEPATH"):
        monkeypatch.delenv(name, raising=False)
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv("HOME", nobody)
        monkeypatch.setenv("USERPROFILE", nobody)
        monkeypatch.setenv(name, str(inst.copy / "data"))
        assert "home folder" in preview.root_problem(inst.copy), name
        assert "home folder" in preview.root_problem(inst.copy / "data"), name
    monkeypatch.setenv("HOME", nobody)
    monkeypatch.setenv("USERPROFILE", nobody)
    monkeypatch.setenv("HOMEDRIVE", str(inst.copy))
    monkeypatch.setenv("HOMEPATH", os.sep + "data")
    assert "home folder" in preview.root_problem(inst.copy)
    monkeypatch.delenv("HOMEDRIVE")
    monkeypatch.delenv("HOMEPATH")
    wow_inside = inst.tmp / "copy-with-wow"
    (wow_inside / "Games" / "World of Warcraft").mkdir(parents=True)
    assert "World of Warcraft" in preview.root_problem(wow_inside)
    in_wow = inst.addons / "copy"
    in_wow.mkdir()
    assert "World of Warcraft" in preview.root_problem(in_wow)
    with pytest.raises(preview.PreviewError):
        preview.activate(link)
    assert not preview.active()
    assert preview.root_problem(inst.copy) == ""


def test_the_copy_needs_the_marker_file(inst):
    """Review P2-4: the PO creates AF-PREVIEW-COPY.txt by hand in the copy;
    without it (e.g. the real app folder passed by mistake) preview refuses
    and says how to make it."""
    (inst.copy / preview.MARKER).unlink()
    problem = preview.root_problem(inst.copy)
    assert preview.MARKER in problem and "New > Text document" in problem
    assert "Never create this file in your real app folder" in problem
    with pytest.raises(preview.PreviewError, match=preview.MARKER):
        preview.activate(inst.copy)
    assert not preview.active()
    (inst.copy / preview.MARKER).mkdir()                  # a folder is not the marker
    assert preview.MARKER in preview.root_problem(inst.copy)
    (inst.copy / preview.MARKER).rmdir()
    (inst.copy / preview.MARKER).symlink_to(inst.real_app / "config.json")   # nor a link
    assert preview.MARKER in preview.root_problem(inst.copy)
    (inst.copy / preview.MARKER).unlink()
    (inst.copy / preview.MARKER).write_text("")
    assert preview.root_problem(inst.copy) == ""


def test_a_folder_holding_another_installation_is_refused(inst):
    holder = inst.tmp / "holder"                          # a parent of a real install
    (holder / "Games" / "AuctionForever" / "data").mkdir(parents=True)
    (holder / "Games" / "AuctionForever" / "data" / "history.db").write_text("")
    (holder / preview.MARKER).write_text("")             # made by mistake
    assert "another installation" in preview.root_problem(holder)
    for files in (["config.json"], ["AuctionForever.exe"], ["data", "history.db"]):
        nested = inst.copy / "old" / "install"
        nested.joinpath(*files).parent.mkdir(parents=True, exist_ok=True)
        nested.joinpath(*files).write_text("")
        assert "another installation" in preview.root_problem(inst.copy), files
        shutil.rmtree(inst.copy / "old")
    tmp = inst.copy / preview.TMP_NAME / "scratch" / "data"   # preview's own temp files
    tmp.mkdir(parents=True)
    (tmp / "history.db").write_text("")
    (inst.copy / "data" / "work" / "x").mkdir(parents=True)
    (inst.copy / "data" / "work" / "x" / "history.db").write_text("")
    assert preview.root_problem(inst.copy) == ""


def test_the_installation_started_from_is_never_the_preview_folder(inst, monkeypatch, capsys):
    """Review P2-4: the folder of the .exe that is started and its configured
    data folder (read before preview is on) cannot be the preview folder,
    contain it or be inside it; the .exe of the copy itself is fine."""
    real = inst.real_app
    other_data = inst.outside / "moved-data"
    other_data.mkdir()
    (real / "config.json").write_text(json.dumps({"data_dir": str(other_data)}))
    for root in (real / "data", inst.outside, other_data, other_data / "sub"):
        assert "Preview needs a separate COPY" in preview.installation_problem(root, real), root
    (real / "config.json").write_text("{ not json")      # unreadable: data/ is assumed
    assert preview.installation_problem(real / "data", real)
    # the .exe started from the preview folder itself: that folder's own
    # settings are checked by settings_problems, the marker by root_problem
    assert preview.installation_problem(inst.copy, inst.copy) == ""
    assert preview.installation_problem(real, real) == ""
    assert preview.installation_problem(inst.copy, real) == ""
    # through the start: the real (moved) data folder, a marker made there by mistake
    (real / "config.json").write_text(json.dumps({"data_dir": str(other_data)}))
    (other_data / preview.MARKER).write_text("")
    from auction_forever import app
    monkeypatch.setattr(app, "app_dir", lambda: real)
    monkeypatch.chdir(inst.tmp)
    before = tree_state(inst.outside)
    try:
        code = app.main(["--preview", str(other_data)])
    finally:
        if preview.active():
            preview._deactivate_for_tests()
    err = capsys.readouterr().err
    assert code == 4 and "separate COPY" in err
    assert tree_state(inst.outside) == before


def test_sqlite_target_reads_uris_as_sqlite_does():
    """Review 2 P2-1: the path ends at the first "?" or "#"; %HH is decoded in the
    path and the query; memory only when every mode= is memory."""
    t = preview._sqlite_target
    assert t("file:/out/x.db#?mode=memory") == "/out/x.db"
    assert t("file:/out/x.db?mode=rwc#frag") == "/out/x.db"
    assert t("file:/out/x%23y.db?mode=ro") == "/out/x#y.db"
    assert t("file:/out/x%3Fy.db") == "/out/x?y.db"
    assert t("file:/out/x.db?mode=%6Demory") is None          # SQLite decodes it: memory
    assert t("file:/out/x.db?%6Dode=memory") is None
    assert t("file:/out/x.db?mode=memory&mode=rwc") == "/out/x.db"
    assert t("file:/out/x.db?mode=rwc&mode=memory") == "/out/x.db"   # fail safe
    assert t("file::memory:?cache=shared") is None
    assert t(":memory:") is None


def test_a_root_with_hash_question_mark_or_percent_is_refused(inst):
    """Review 2 P2-1: hand-built URIs (f"file:{path}?mode=ro") would open another
    file for such a root."""
    for name in ("AF copy #2", "AF copy 100%", "AF copy ?"):
        if os.name == "nt" and "?" in name:
            continue                       # not a valid Windows file name
        odd = inst.tmp / name
        shutil.copytree(inst.copy, odd)
        problem = preview.root_problem(odd)
        assert "has" in problem and "in its path" in problem, name
        with pytest.raises(preview.PreviewError):
            preview.activate(odd)
        assert not preview.active()


def test_preview_tmp_that_is_a_link_is_refused(inst, monkeypatch, tmp_path):
    """Review 2 P3-3: SQLite's own temp files go to SQLITE_TMPDIR unseen by the hook."""
    monkeypatch.chdir(inst.tmp)
    (inst.copy / preview.TMP_NAME).symlink_to(inst.outside, target_is_directory=True)
    before = os.environ.get("SQLITE_TMPDIR")
    try:
        with pytest.raises(preview.PreviewError, match="link"):
            preview.activate(inst.copy, clean_tmp=True)
        assert not preview.active() and os.environ.get("SQLITE_TMPDIR") == before
        (inst.copy / preview.TMP_NAME).unlink()
        (inst.copy / preview.TMP_NAME).write_text("not a folder")
        with pytest.raises(preview.PreviewError):
            preview.activate(inst.copy)
        assert not preview.active()
    finally:
        if preview.active():
            preview._deactivate_for_tests()


def test_a_frozen_exe_outside_the_copy_does_not_take_the_variable(inst, monkeypatch):
    """Economic review P3-1: the real AuctionForever.exe started by a program that
    inherited the variable (Explorer opened from preview) must not run on the copy."""
    monkeypatch.chdir(inst.tmp)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(inst.real_app / "AuctionForever.exe"))
    monkeypatch.setenv(preview.ENV, str(inst.copy))
    try:
        with pytest.raises(SystemExit, match="refusing to run.*not in"):
            preview.activate_from_env()
        assert not preview.active()
    finally:
        if preview.active():
            preview._deactivate_for_tests()
    # the copy's own exe (a JobProcess child, a restart) still activates
    monkeypatch.setattr(sys, "executable", str(inst.copy / "AuctionForever.exe"))
    try:
        preview.activate_from_env()
        assert preview.active()
    finally:
        preview._deactivate_for_tests()
    # not frozen (python -m auction_forever): unchanged
    monkeypatch.setattr(sys, "frozen", False)
    monkeypatch.setattr(sys, "executable", str(inst.real_app / "python.exe"))
    try:
        preview.activate_from_env()
        assert preview.active()
    finally:
        preview._deactivate_for_tests()


def test_preview_tmp_is_emptied_at_the_start_only(inst, monkeypatch):
    """Review P3-10: <copy>/preview-tmp is emptied when the app starts in
    preview, not when a child process (which shares it) activates."""
    old = inst.copy / preview.TMP_NAME / "old.txt"
    old.parent.mkdir()
    old.write_text("left over")
    monkeypatch.chdir(inst.tmp)
    try:
        preview.activate(inst.copy)                 # as a child process does
        assert old.exists()
    finally:
        preview._deactivate_for_tests()
    try:
        preview.activate(inst.copy, clean_tmp=True)   # as app.start_preview does
        assert not old.exists() and old.parent.is_dir()
    finally:
        preview._deactivate_for_tests()


def test_devnull_is_allowed(on):
    """Review P3-10: writing to os.devnull writes nothing: allowed."""
    with open(os.devnull, "w") as fh:
        fh.write("x")
    out = subprocess.run([sys.executable, "-c", "print('x')"], stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, env=_child_env(), timeout=120)
    assert out.returncode == 0
    if os.name == "nt":
        open("NUL", "w").close()


def test_preview_cannot_be_turned_off_outside_the_tests(on):
    """Review P3-11: _deactivate_for_tests works only under pytest."""
    code = ("import auction_forever\n"
            "from auction_forever import preview\n"
            "try:\n    preview._deactivate_for_tests()\n"
            "except PermissionError as e:\n    print('REFUSED', e)\n"
            "print('ACTIVE', preview.active())\n")
    env = _child_env()
    env.pop("PYTEST_CURRENT_TEST", None)
    out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True,
                         text=True, timeout=120)
    assert out.returncode == 0, out.stderr
    assert "REFUSED" in out.stdout and "ACTIVE True" in out.stdout


def test_argument_and_inherited_folder_must_agree(inst, monkeypatch):
    monkeypatch.setenv(preview.ENV, str(inst.copy))
    assert preview.requested(None) == str(inst.copy)
    assert preview.requested(str(inst.copy)) == str(inst.copy)
    with pytest.raises(preview.PreviewError):
        preview.requested(str(inst.outside))


def test_a_second_root_is_refused(on):
    with pytest.raises(preview.PreviewError):
        preview.activate(on.outside)
    assert preview.activate(on.copy) == on.copy     # the same root again: fine
    assert preview.root() == on.copy


def test_preview_works_from_the_copy(on):
    assert Path.cwd() == on.copy
    assert Path(tempfile.gettempdir()) == on.copy / preview.TMP_NAME
    assert os.environ[preview.ENV] == str(on.copy)
    with tempfile.NamedTemporaryFile() as fh:
        assert preview.is_inside(fh.name)
    from auction_forever import config
    assert config.app_dir() == on.copy


# -- what is inside ---------------------------------------------------------------------
def test_inside_and_outside_paths(on):
    copy, outside = on.copy, on.outside
    (copy / "to-outside").symlink_to(outside, target_is_directory=True)
    (copy / "file-link").symlink_to(on.sv)
    (copy / "dangling").symlink_to(outside / "not-yet")
    (copy / "sub").mkdir()
    (copy / "inner-link").symlink_to(copy / "sub", target_is_directory=True)
    (copy / "sub-out").symlink_to(on.saved, target_is_directory=True)
    inside = [copy, copy / "x", "x", "data/new.db", copy / "inner-link" / "x",
              f"{copy}/sub/../x", copy / preview.TMP_NAME / "t", "sub/../x",
              os.path.join(str(copy), "sub", "..", "x"), "./sub/./../x"]
    outside_paths = [outside / "x", on.sv, "../outside/x", f"{copy}/../outside/x",
                     copy / "to-outside" / "x", copy / "file-link", copy / "dangling",
                     # ".." after a link is refused on every system: POSIX follows
                     # the link first (.../SavedVariables/../x is outside), Windows
                     # drops "sub-out\\.." first (copy\\x); fail safe, same everywhere
                     f"{copy}/sub-out/../x", f"{copy}/inner-link/../x",
                     copy / "sub-out" / ".." / "x", "sub-out/../x", "inner-link/../sub/x",
                     "", os.path.abspath(os.sep)]
    for p in inside:
        assert preview.is_inside(p), p
    for p in outside_paths:
        assert not preview.is_inside(p), p
        with pytest.raises(preview.PreviewWriteBlocked):
            preview.check_write(p, "test")
    with pytest.raises(PermissionError):           # the audit hook too
        open(f"{copy}/sub-out/../x", "w")
    assert not (copy / "x").exists() and not (on.saved.parent / "x").exists()


# -- the audit hook: every way of writing a file ---------------------------------------
def _cases(o: Path, sv: Path, copy: Path):
    """(name, function) writing, deleting, renaming or creating outside."""
    inner = copy / "inner.txt"
    return [
        ("open w", lambda: open(o / "a", "w")),
        ("open a", lambda: open(sv, "a")),
        ("open x", lambda: open(o / "b", "x")),
        ("open r+", lambda: open(sv, "r+b")),
        ("open relative ..", lambda: open("../outside/c", "w")),
        ("os.open O_CREAT", lambda: os.open(o / "d", os.O_CREAT | os.O_WRONLY)),
        ("os.open O_RDWR", lambda: os.open(sv, os.O_RDWR)),
        ("Path.write_text", lambda: (o / "e").write_text("x")),
        ("Path.write_bytes", lambda: (o / "f").write_bytes(b"x")),
        ("Path.touch", lambda: (o / "g").touch()),
        ("Path.open w", lambda: (o / "h").open("w")),
        ("os.mkdir", lambda: os.mkdir(o / "dir")),
        ("os.makedirs", lambda: os.makedirs(o / "deep" / "er")),
        ("Path.mkdir", lambda: (o / "dir2").mkdir()),
        ("os.remove", lambda: os.remove(sv)),
        ("Path.unlink", lambda: sv.unlink()),
        ("os.rmdir", lambda: os.rmdir(o / "empty-target")),
        ("os.rename away", lambda: os.rename(sv, copy / "stolen.lua")),
        ("os.rename into", lambda: os.rename(inner, o / "moved.txt")),
        ("os.replace", lambda: os.replace(inner, sv)),
        ("Path.rename", lambda: sv.rename(copy / "stolen2.lua")),
        ("os.link", lambda: os.link(inner, o / "hard")),
        ("os.symlink", lambda: os.symlink(inner, o / "soft")),
        ("os.truncate", lambda: os.truncate(sv, 0)),
        ("os.chmod", lambda: os.chmod(sv, 0o600)),
        ("os.utime", lambda: os.utime(sv, (0, 0))),
        ("shutil.copy", lambda: shutil.copy(inner, o / "copied")),
        ("shutil.copy2", lambda: shutil.copy2(inner, o / "copied2")),
        ("shutil.copyfile", lambda: shutil.copyfile(inner, sv)),
        ("shutil.copytree", lambda: shutil.copytree(copy / "data", o / "tree")),
        ("shutil.move", lambda: shutil.move(str(sv), str(copy / "moved.lua"))),
        ("shutil.rmtree", lambda: shutil.rmtree(o / "real-app")),
        ("shutil.make_archive", lambda: shutil.make_archive(str(o / "arch"), "zip", copy)),
        ("zipfile w", lambda: zipfile.ZipFile(o / "z.zip", "w")),
        ("gzip wt", lambda: gzip.open(o / "s.json.gz", "wt")),
        ("tempfile.mkstemp", lambda: tempfile.mkstemp(dir=o)),
        ("tempfile.mkdtemp", lambda: tempfile.mkdtemp(dir=o)),
        ("NamedTemporaryFile", lambda: tempfile.NamedTemporaryFile(dir=o)),
        ("TemporaryDirectory", lambda: tempfile.TemporaryDirectory(dir=o)),
        ("sqlite3 connect", lambda: sqlite3.connect(o / "x.db")),
        ("sqlite3 connect uri rwc", lambda: sqlite3.connect(f"file:{o}/y.db?mode=rwc",
                                                            uri=True)),
        ("sqlite3 ATTACH", lambda: sqlite3.connect(copy / "in.db").execute(
            "ATTACH DATABASE ? AS x", (str(o / "att.db"),))),
        ("sqlite3 VACUUM INTO", lambda: sqlite3.connect(copy / "in2.db").execute(
            "VACUUM INTO ?", (str(o / "vac.db"),))),
        ("sqlite3 backup()", lambda: sqlite3.connect(":memory:").backup(
            sqlite3.connect(o / "bk.db"))),
        # review P2-3: read-only opens outside are refused too (WAL -shm/-wal)
        ("sqlite3 connect read-only", lambda: sqlite3.connect(
            f"file:{o / 'real-app' / 'data' / 'history.db'}?mode=ro", uri=True)),
        ("sqlite3 connect immutable", lambda: sqlite3.connect(
            f"file:{o / 'real-app' / 'data' / 'history.db'}?mode=ro&immutable=1", uri=True)),
        ("sqlite3 ATTACH read-only", lambda: sqlite3.connect(
            f"file:{copy / 'in4.db'}", uri=True).execute(
            "ATTACH DATABASE ? AS r", (f"file:{o / 'ro.db'}?mode=ro",))),
        # review 2 P2-1: SQLite ends the path at "#" too; the fragment hid the file
        ("sqlite3 connect uri fragment", lambda: sqlite3.connect(
            f"file:{o}/fragdb.db#?mode=memory", uri=True).execute("CREATE TABLE t(a)")),
        ("sqlite3 ATTACH literal fragment", lambda: sqlite3.connect(
            f"file:{copy / 'in7.db'}", uri=True).execute(
            f"ATTACH DATABASE 'file:{o}/a1.db#?mode=memory' AS z")),
        ("sqlite3 ATTACH ? fragment", lambda: sqlite3.connect(
            f"file:{copy / 'in8.db'}", uri=True).execute(
            "ATTACH DATABASE ? AS z", (f"file:{o}/a2.db#?mode=memory",))),
        ("sqlite3 connect percent-encoded #", lambda: sqlite3.connect(
            f"file:{o}/p%23q.db?mode=rwc", uri=True)),
        ("sqlite3 connect memory then rwc", lambda: sqlite3.connect(
            f"file:{o}/mm.db?mode=memory&mode=rwc", uri=True)),
        # review P3-7 / P3-9: a raw cursor skips the statement check; the
        # authorizer alone refuses (these fail without set_authorizer)
        ("raw cursor ATTACH ?", lambda: sqlite3.Cursor(sqlite3.connect(copy / "in5.db")).execute(
            "ATTACH DATABASE ? AS z", (str(o / "att2.db"),))),
        ("raw cursor VACUUM INTO ?", lambda: sqlite3.Cursor(sqlite3.connect(
            copy / "in6.db")).execute("VACUUM INTO ?", (str(o / "vac2.db"),))),
        # review P2-2: Windows shutil.copy* (CopyFile2) and junctions
        ("_winapi.CopyFile2", lambda: preview._hook("_winapi.CopyFile2",
                                                    (str(inner), str(o / "cf2"), 0))),
        ("_winapi.CreateJunction", lambda: preview._hook("_winapi.CreateJunction",
                                                         (str(copy), str(o / "junction")))),
        ("subprocess without the variable", lambda: subprocess.run(
            [sys.executable, "-c", "pass"], env={"PATH": os.environ.get("PATH", "")})),
        ("os.system", lambda: os.system("true")),
        ("variable removed", lambda: os.environ.pop(preview.ENV)),
        ("variable changed", lambda: os.environ.__setitem__(preview.ENV, str(o))),
        ("os.startfile/open outside", lambda: preview._hook("os.startfile", (str(sv), "open"))),
    ]


CASE_NAMES = [name for name, _fn in _cases(Path("o"), Path("s"), Path("c"))]


@pytest.mark.parametrize("name", CASE_NAMES)
def test_the_audit_hook_refuses_every_write_outside(on, name):
    (on.copy / "inner.txt").write_text("inside")
    fn = dict(_cases(on.outside, on.sv, on.copy))[name]
    with pytest.raises((OSError, sqlite3.DatabaseError)) as info:
        result = fn()
        if hasattr(result, "close"):
            result.close()
    assert preview.DISABLED in str(info.value) or "not authorized" in str(info.value) \
        or "authorization denied" in str(info.value), name


def test_hard_links_and_open_folders_cannot_reach_outside(on):
    link = on.copy / "hard-sv.lua"
    os.link(on.sv, link)               # only a name inside; the content is outside
    for fn in (lambda: open(link, "a"), lambda: open(link, "r+b"),
               lambda: os.open(link, os.O_WRONLY), lambda: sqlite3.connect(link)):
        with pytest.raises(PermissionError, match="hard link"):
            fn()
    if os.name == "nt" or not Path("/proc/self/fd").exists():
        return
    fd = os.open(on.saved, os.O_RDONLY)
    try:
        for fn in (lambda: os.unlink(SV_NAME, dir_fd=fd),
                   lambda: os.mkdir("new", dir_fd=fd),
                   lambda: os.rename(SV_NAME, "x.lua", src_dir_fd=fd, dst_dir_fd=fd)):
            with pytest.raises(PermissionError):
                fn()
    finally:
        os.close(fd)
    inside = os.open(on.copy, os.O_RDONLY)
    try:
        os.mkdir("made-at-fd", dir_fd=inside)
        os.rmdir("made-at-fd", dir_fd=inside)
    finally:
        os.close(inside)


@pytest.mark.parametrize("part", ["addon.db", "stats.db"])
def test_a_hard_linked_database_part_is_never_attached(inst, monkeypatch, part):
    """RC1 persistence review 1, F2: history.db copied into the preview
    folder, but addon.db (or stats.db) hard-linked to the real file outside.
    Before the fix the ATTACH was allowed: the preview migrated and wrote the
    real file. Now it is refused, and the file outside is unchanged."""
    from auction_forever.history import HistoryDB

    real = inst.outside / "real-split"
    real.mkdir()
    HistoryDB(real / "history.db").close()                      # three files
    for name in ("history.db", "stats.db", "addon.db"):
        if name == part:
            os.link(real / name, inst.copy / "data" / name)     # the same file outside
        else:
            shutil.copy2(real / name, inst.copy / "data" / name)
    before = tree_state(inst.outside)
    monkeypatch.chdir(inst.tmp)
    preview.activate(inst.copy)
    try:
        with pytest.raises(PermissionError, match="hard link"):
            HistoryDB(inst.copy / "data" / "history.db")
        conn = sqlite3.connect(inst.copy / "data" / "history.db")
        try:
            with pytest.raises(PermissionError, match="hard link"):
                conn.execute("ATTACH DATABASE ? AS p", (str(inst.copy / "data" / part),))
        finally:
            conn.close()
    finally:
        preview._deactivate_for_tests()
    assert tree_state(inst.outside) == before


def test_writes_inside_the_copy_work(on):
    c = on.copy
    open(c / "a", "w").write("x")
    (c / "b").write_text("x")
    os.makedirs(c / "d" / "e")
    shutil.copy2(c / "a", c / "d" / "a")
    os.replace(c / "b", c / "c")
    shutil.rmtree(c / "d")
    with zipfile.ZipFile("rel.zip", "w") as z:
        z.writestr("x", "y")
    conn = sqlite3.connect(c / "data" / "x.db")
    conn.execute("CREATE TABLE t(x)")
    conn.execute("ATTACH DATABASE ? AS p", (str(c / "data" / "p.db"),))
    conn.execute("VACUUM main INTO ?", (str(c / "data" / "v.db"),))
    conn.close()
    fd, name = tempfile.mkstemp()
    os.close(fd)
    assert preview.is_inside(name)
    assert (c / "data" / "v.db").exists() and (c / "rel.zip").exists()
    # reading outside is allowed (the game is never changed by a read)
    assert on.sv.read_bytes() == LUA.encode("utf-8")


# -- processes started in preview --------------------------------------------------------
def _child_env(**extra):
    env = dict(os.environ)
    env["PYTHONPATH"] = str(DOWNLOADER) + os.pathsep + env.get("PYTHONPATH", "")
    env.update(extra)
    return env


def test_a_child_process_inherits_preview_and_is_refused(on):
    code = ("import sys, auction_forever, os\n"
            "from auction_forever import preview\n"
            "assert preview.active() and preview.root() is not None\n"
            "open(sys.argv[1] + '/inside.txt', 'w').write('ok')\n"
            "try:\n    open(sys.argv[2], 'w')\nexcept PermissionError as e:\n"
            "    print('BLOCKED', e)\n")
    out = subprocess.run([sys.executable, "-c", code, str(on.copy), str(on.outside / "x")],
                         env=_child_env(), capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr
    assert "BLOCKED" in out.stdout and (on.copy / "inside.txt").read_text() == "ok"


def test_a_child_with_an_unusable_variable_does_not_run(inst):
    for value in (str(inst.tmp / "missing"), str(inst.addons)):
        out = subprocess.run([sys.executable, "-c", "import auction_forever; print('RAN')"],
                             env=_child_env(**{preview.ENV: value}), capture_output=True,
                             text=True, timeout=120, cwd=str(inst.tmp))
        assert out.returncode != 0 and "RAN" not in out.stdout
        assert "refusing to run" in out.stderr


def child_job(progress, cancelled, outside: str, inside: str):
    """Runs in a JobProcess child (W-23)."""
    from auction_forever import preview as p
    result = {"active": p.active(), "root": str(p.root())}
    open(inside, "w").write("child")
    try:
        open(outside, "w")
        result["outside"] = "WRITTEN"
    except PermissionError as exc:
        result["outside"] = str(exc)
    return result


def test_background_job_processes_are_in_preview(on):
    from auction_forever.background import JobProcess
    job = JobProcess("preview-test", "test_preview:child_job")
    try:
        result = job.run({"outside": str(on.outside / "job.txt"),
                          "inside": str(on.copy / "job.txt")})
    finally:
        job.stop()
    assert result["active"] and result["root"] == str(on.copy)
    assert preview.DISABLED in result["outside"]
    assert (on.copy / "job.txt").read_text() == "child"


def child_environment(progress, cancelled):
    """Runs in a JobProcess child: what it inherited (review P2-1)."""
    import tempfile as t
    from auction_forever import preview as p
    return {"env": os.environ.get(p.ENV), "active": p.active(), "root": str(p.root()),
            "tmp": t.gettempdir(), "TMP": os.environ.get("TMP")}


def test_children_inherit_preview_on_every_platform(on):
    """Review P2-1: on Windows too (CreateProcess / multiprocessing spawn),
    the JobProcess child and a plain python child see the variable, are in
    preview and keep temp files in the copy. Not skipped on any platform."""
    from auction_forever.background import JobProcess
    job = JobProcess("preview-env", "test_preview:child_environment")
    try:
        result = job.run({})
    finally:
        job.stop()
    tmp = str(on.copy / preview.TMP_NAME)
    assert result["env"] == str(on.copy) and result["active"] is True
    assert result["root"] == str(on.copy)
    assert os.path.normcase(result["tmp"]) == os.path.normcase(tmp)
    assert os.path.normcase(result["TMP"]) == os.path.normcase(tmp)
    code = ("import os, auction_forever\nfrom auction_forever import preview\n"
            "print(os.environ.get(preview.ENV)); print(preview.active())\n")
    out = subprocess.run([sys.executable, "-c", code], env=_child_env(), capture_output=True,
                         text=True, timeout=120)
    assert out.returncode == 0, out.stderr
    assert out.stdout.split() == [str(on.copy), "True"]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows CopyFile2 and junctions")
def test_windows_copy2_and_junctions_outside_are_refused(on):
    """Review P2-2: on Windows shutil.copy2/copyfile use _winapi.CopyFile2
    (no "open" event); _winapi.CreateJunction makes a junction."""
    import _winapi  # type: ignore[import-not-found]
    inner = on.copy / "inner.txt"
    inner.write_text("inside")
    for fn in (lambda: shutil.copy2(inner, on.outside / "c2"),
               lambda: shutil.copyfile(inner, on.outside / "cf"),
               lambda: shutil.copy(inner, on.outside / "c1"),
               lambda: _winapi.CreateJunction(str(on.copy), str(on.outside / "j"))):
        with pytest.raises(PermissionError, match=preview.DISABLED):
            fn()
    shutil.copy2(inner, on.copy / "copied-inside.txt")
    assert (on.copy / "copied-inside.txt").read_text() == "inside"


def test_restart_keeps_preview(on, monkeypatch):
    from auction_forever.gui import app as gui_app
    assert preview.restart_args([]) == ["--preview", str(on.copy)]
    assert preview.restart_args(["--preview", "elsewhere", "--x"]) == \
        ["--x", "--preview", str(on.copy)]
    assert preview.restart_args(["--preview=elsewhere"]) == ["--preview", str(on.copy)]
    assert gui_app.restart_command(["--config", "c.json"]) == \
        ["-m", "auction_forever", "--config", "c.json", "--preview", str(on.copy)]
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert gui_app.restart_command([]) == ["--preview", str(on.copy)]


# -- the start: settings that lead outside --------------------------------------------
def _start(inst, capsys, *extra):
    from auction_forever import app
    code = app.main(["--preview", str(inst.copy), *extra])
    return code, capsys.readouterr().err


START_CASES = {
    "data_dir absolute": ({"data_dir": "{real}/data"}, None, "data_dir"),
    "data_dir relative ..": ({"data_dir": "../outside/real-app/data"}, None, "data_dir"),
    "backup_dir absolute": ({"backup_dir": "{outside}/backups"}, None, "backup_dir"),
    "backup_dir relative ..": ({"backup_dir": "..\\..\\x" if os.name == "nt" else "../../x"},
                               None, "backup_dir"),
    "archive_dir": ({"archive_dir": "{outside}/archive"}, None, "archive_dir"),
    "wow_addons_path": ({"wow_addons_path": "{addons}"}, None, "wow_addons_path"),
    "wow_savedvariables_path": ({"wow_savedvariables_path": "{saved}"}, None,
                                "wow_savedvariables_path"),
    "broker_data_path": ({"broker_data_path": "{broker}"}, None, "broker_data_path"),
    "addon_export_path": ({"addon_export_path": "{broker}/Data.lua"}, None,
                          "addon_export_path"),
    "tsm_path": ({"tsm_path": "{addons}/TradeSkillMaster"}, None, "tsm_path"),
    "a future path setting": ({"new_cache_folder": "{outside}"}, None, "new_cache_folder"),
    "prefs old_data_dir": ({}, {"old_data_dir": "{real}/data"}, "old_data_dir"),
    "prefs relative old_data_dir": ({}, {"old_data_dir": "../outside/real-app"},
                                    "old_data_dir"),
}


@pytest.mark.parametrize("case", sorted(START_CASES))
def test_preview_refuses_to_start_when_a_setting_leads_outside(inst, monkeypatch, capsys, case):
    cfg_values, prefs_values, key = START_CASES[case]
    names = {"real": inst.real_app, "outside": inst.outside, "addons": inst.addons,
             "saved": inst.saved, "broker": inst.broker}
    fill = lambda v: v.format(**{k: str(p) for k, p in names.items()})
    write_config(inst.copy, **{k: fill(v) for k, v in cfg_values.items()})
    if prefs_values is not None:
        (inst.copy / "prefs.json").write_text(json.dumps(
            {k: fill(v) for k, v in prefs_values.items()}))
    before = tree_state(inst.outside)
    monkeypatch.chdir(inst.tmp)
    try:
        code, err = _start(inst, capsys)
    finally:
        preview._deactivate_for_tests()
    assert code == 4
    assert key in err and "did not start in preview" in err
    assert not (inst.copy / "auction_forever.log").exists()   # nothing set up
    assert tree_state(inst.outside) == before


def test_preview_refuses_a_data_folder_that_is_a_link_to_outside(inst, monkeypatch, capsys):
    shutil.rmtree(inst.copy / "data")
    (inst.copy / "data").symlink_to(inst.real_app / "data", target_is_directory=True)
    monkeypatch.chdir(inst.tmp)
    try:
        code, err = _start(inst, capsys)
    finally:
        preview._deactivate_for_tests()
    assert code == 4 and "data_dir" in err


@pytest.mark.parametrize("problem", ["config outside", "bad config", "bad prefs", "--once",
                                     "--no-tray", "folder missing"])
def test_preview_refuses_to_start_on_doubt(inst, monkeypatch, capsys, problem):
    extra: list[str] = []
    if problem == "config outside":
        extra = ["--config", str(inst.real_app / "config.json")]
    elif problem == "bad config":
        (inst.copy / "config.json").write_text("{ not json")
    elif problem == "bad prefs":
        (inst.copy / "prefs.json").write_text("[1, 2")
    elif problem in ("--once", "--no-tray"):
        extra = [problem]
    elif problem == "folder missing":
        shutil.rmtree(inst.copy)
    monkeypatch.chdir(inst.tmp)
    try:
        code, err = _start(inst, capsys, *extra)
    finally:
        preview._deactivate_for_tests()
    assert code == 4 and "did not start in preview" in err.replace("\n", " ") \
        or code == 4 and "Preview runs only" in err


def test_preview_starts_with_safe_settings_and_empties_the_game_folders(inst, monkeypatch,
                                                                        capsys):
    from auction_forever import app, config
    fake_addons = inst.copy / "fake-wow" / "AddOns"
    fake_addons.mkdir(parents=True)
    write_config(inst.copy, wow_addons_path=str(fake_addons), backup_dir="backups")
    seen = {}

    def run_window(base, cfg_file):
        seen["base"], seen["cfg_file"] = base, cfg_file
        seen["cfg"] = config.load_config(cfg_file)[0]
        return 0

    monkeypatch.setattr(app, "run_window", run_window)
    monkeypatch.chdir(inst.tmp)
    handlers = list(logging.getLogger().handlers)
    try:
        code = app.main(["--preview", str(inst.copy)])
        assert code == 0 and seen["base"] == inst.copy
        assert seen["cfg_file"] == inst.copy / "config.json"
        assert seen["cfg"].wow_addons_path == "" and seen["cfg"].broker_data_path == ""
        assert seen["cfg"].backup_dir == "backups"
        assert (inst.copy / "auction_forever.log").exists()
    finally:
        for h in logging.getLogger().handlers:
            if h not in handlers:
                h.close()
        logging.getLogger().handlers = handlers
        preview._deactivate_for_tests()


# -- the features that are off (W-ids of WRITE_PATHS.md) --------------------------------
def _cfg(inst, **kw):
    from auction_forever.config import Config
    return Config(client_id="fake", client_secret="fake", **kw)


def test_w11_data_lua_export_is_never_written(on):
    from auction_forever import broker_export
    db_path = make_api(on.copy)
    conn = sqlite3.connect(db_path)
    try:
        with pytest.raises(broker_export.ExportError, match=preview.DISABLED):
            broker_export.export(conn, "eu", on.broker)
        with pytest.raises(broker_export.ExportError, match=preview.DISABLED):
            broker_export.write(on.broker, {"generatedAt": 0})
        cfg = _cfg(on, broker_data_path=str(on.broker))   # as if it was not emptied
        assert broker_export.export_after_download(conn, cfg, on.copy, on.copy / "data") is None
    finally:
        conn.close()
    status = broker_export.load_status(on.copy / "data")
    assert preview.DISABLED in status["error"]


def test_w09_ingame_import_and_source_deletion_are_off(on):
    from auction_forever import addonjob, ingame
    db_path = make_api(on.copy)
    result = addonjob.run(lambda *a: None, lambda: False, str(on.addons), str(on.saved),
                          str(on.copy / "data"), str(db_path), "eu")
    assert result.check is None
    # even if ingame.check is called with delete_source, the source stays. The
    # source is INSIDE the copy here, where the audit hook would allow the
    # delete: only the guard in ingame.check keeps it (review P3-9).
    inner_saved = on.copy / "wtf" / "SavedVariables"
    inner_saved.mkdir(parents=True)
    (inner_saved / SV_NAME).write_bytes(on.sv.read_bytes())
    res = ingame.check("", on.copy / "data", db_path, "eu", now=SCAN_AT + 600,
                       saved_path=str(inner_saved), delete_source=True)
    assert res.new_scans == 1 and res.deleted == [] and (inner_saved / SV_NAME).exists()
    assert list((on.copy / "data" / "addon-files").glob("*.lua"))
    res = ingame.check(str(on.addons), on.copy / "data", db_path, "eu", now=SCAN_AT + 900,
                       saved_path=str(on.saved), delete_source=True)
    assert res.deleted == [] and on.sv.exists()


def test_w10_scanner_note_is_off(on):
    from auction_forever import scanner_note
    db_path = make_api(on.copy)
    conn = sqlite3.connect(db_path)
    try:
        assert scanner_note.write(conn, "eu", str(on.addons), str(on.saved)) == ""
    finally:
        conn.close()
    assert not (on.addons / scanner_note.NOTE_ADDON).exists()


def test_w06_backups_are_off_and_vacuum_into_outside_is_refused(on):
    from auction_forever import backup
    db_path = make_api(on.copy)
    assert backup.run(lambda *a: None, lambda: False, str(db_path), str(on.outside / "bk"),
                      force=True) is None
    with pytest.raises(OSError):
        backup.make_backup(db_path, on.outside / "bk")
    conn = sqlite3.connect(db_path)
    try:
        with pytest.raises(preview.PreviewWriteBlocked):
            backup._copy(conn, "main", on.outside / "v.db", 0, 1, lambda *a: None,
                         lambda: False)
    finally:
        conn.close()


def test_w04_database_parts_outside_are_refused(on):
    from auction_forever import dbfiles
    db_path = make_api(on.copy)
    conn = sqlite3.connect(db_path)
    try:
        with pytest.raises(preview.PreviewWriteBlocked):
            dbfiles.attach(conn, on.outside / "history.db")
    finally:
        conn.close()


def test_w15_w16_move_data_and_delete_old_copy_are_off(on):
    from auction_forever import datamove
    with pytest.raises(preview.PreviewWriteBlocked):
        datamove.move_data(on.copy / "data", on.outside / "moved")
    with pytest.raises(preview.PreviewWriteBlocked):
        datamove.delete_folder(on.real_app / "data", on.copy / "data")


def test_w13_addon_install_update_and_version_check_are_off(on):
    from auction_forever import addon_install, addonupdate
    with pytest.raises(addon_install.InstallError, match=preview.DISABLED):
        addon_install.install(b"PK", on.addons, on.outside / "bk")
    state = addonupdate.AddonState(addonupdate.ADDONS[0])
    checked = addonupdate.check(state, str(on.addons), "token",
                                opener=lambda *a, **k: pytest.fail("network used"))
    assert checked.error == preview.DISABLED
    new, line = addonupdate.install(state, str(on.addons), "token", on.outside / "bk",
                                    opener=lambda *a, **k: pytest.fail("network used"))
    assert new.error == preview.DISABLED and preview.DISABLED in line


def test_w05_downloads_never_start(on):
    from auction_forever.scheduler import Scheduler
    made = []
    sched = Scheduler(lambda: made.append(1), 15)
    sched.start()
    sched.run_now()
    assert sched.run_once() is None
    time.sleep(0.2)
    assert not sched._thread.is_alive() and made == []


def test_w12_w19_exports_to_files_outside_are_refused(on):
    from auction_forever import export, settings, storage
    with pytest.raises(OSError):
        export.save_table(on.outside / "t.xlsx", ["a"], [[1]])
    with pytest.raises(OSError):
        export.save_table(on.outside / "t.csv", ["a"], [[1]])
    export.save_table(on.copy / "t.csv", ["a"], [[1]])
    with pytest.raises(OSError):
        settings.save_bundle(on.copy, on.outside / "settings.json")
    with pytest.raises(OSError):
        storage._write_atomic(on.broker / "Data.lua", "-- prices")


def test_w14_github_token_is_kept_in_the_copy(on):
    from auction_forever import addon_install
    addon_install.save_token(on.copy, "fake-token")
    assert addon_install.load_token(on.copy) == "fake-token"
    with pytest.raises(OSError):
        addon_install.save_token(on.real_app, "fake-token")


def test_w07_archive_outside_is_refused(on):
    from auction_forever import archive
    with pytest.raises(OSError):
        archive._write_readme(on.outside / "archive")
    with pytest.raises(OSError):
        archive._ensure_archive_id(on.outside)


def test_w01_w02_settings_files_are_written_in_the_copy(on):
    from auction_forever import config, settings
    from auction_forever.prefs import Prefs
    cfg, _ = config.load_config(on.copy / "config.json")
    config.save_config(cfg, on.copy / "config.json")
    prefs = Prefs(settings.prefs_path(on.copy))
    prefs["theme"] = "dark"
    assert json.loads((on.copy / "prefs.json").read_text())["theme"] == "dark"
    problems = preview.config_problems(_cfg(on, archive_dir=str(on.outside)), on.copy)
    assert problems and "archive_dir" in problems[0]
    assert preview.config_problems(cfg, on.copy) == []


# -- the window ---------------------------------------------------------------------------
@pytest.fixture
def qapp():
    pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(on, qapp):
    from auction_forever.config import Config
    from auction_forever.gui import preview_ui
    from auction_forever.gui.core import Shared
    from auction_forever.gui.main_window import MainWindow
    from auction_forever.prefs import Prefs
    db_path = make_api(on.copy)
    shared = Shared(db_path, Prefs(on.copy / "prefs.json"))
    cfg = Config(client_id="", client_secret="")    # would open First-time setup
    called = []
    shared.actions.update({"config": lambda: cfg, "save_config": lambda c: "",
                           "interval": lambda: 15, "progress": lambda: None})
    for name in preview_ui.DISABLED_ACTIONS:
        shared.actions[name] = lambda *a, n=name: called.append(n)
    statuses: list[str] = []
    preview_ui.wrap_actions(shared.actions, statuses.append)
    preview_ui.guard_dialogs()
    w = MainWindow(shared)
    preview_ui.apply(w)
    qapp.processEvents()
    w.called, w.statuses = called, statuses
    yield w
    w.close()
    w.deleteLater()      # no timer of it saves prefs.json during a later test
    qapp.processEvents()


def test_the_window_shows_the_band_and_disables_the_features(window, qapp):
    from PySide6.QtWidgets import QAbstractButton, QLabel, QWizard
    from auction_forever.gui import preview_ui
    band = window.findChild(QLabel, "PreviewBand")
    assert band is not None and preview.BAND_TEXT in band.text()
    assert "[PREVIEW]" in window.windowTitle()
    texts = {b.text() for b in window.findChildren(QAbstractButton)}
    missing = [t for t in preview_ui.DISABLED_BUTTONS if t not in texts]
    assert not missing, f"buttons renamed or gone: {missing}"
    for b in window.findChildren(QAbstractButton):
        if b.text() in preview_ui.DISABLED_BUTTONS:
            assert not b.isEnabled() and b.isVisible() is not None
            assert b.toolTip() == preview.DISABLED
            b.setEnabled(True)            # a page enabling it again
            assert not b.isEnabled()
    for name in preview_ui.DISABLED_TILES:
        assert not getattr(window, name).isEnabled()
    settings = window.pages["settings"]
    for key in preview_ui.PATH_FIELDS:
        assert settings.fields[key].isReadOnly(), key
    assert settings.simple.addons.isReadOnly()
    qapp.processEvents()
    assert not [w for w in qapp.topLevelWidgets() if isinstance(w, QWizard)
                and w.parentWidget() is window]
    assert settings.open_setup() is None
    assert window.shared.quit_check(window) is True


def test_disabled_actions_only_say_so(window):
    from auction_forever.gui import preview_ui
    for name in preview_ui.DISABLED_ACTIONS:
        text = window.shared.actions[name]("x")
        assert preview.DISABLED in text
    assert window.called == []
    assert len(window.statuses) == len(preview_ui.DISABLED_ACTIONS)


def test_list_changes_are_not_sent_and_not_retried(window):
    from auction_forever import listsync
    from auction_forever.gui.core import _send_lists
    got = []
    _send_lists(window.shared, lambda ok, text, kind: got.append((ok, text, kind)))
    assert got and got[0][0] is False and got[0][2] == listsync.SETUP
    assert preview.DISABLED in got[0][1]


def test_dialogs_propose_the_copy_and_refuse_outside(window, monkeypatch, on):
    from PySide6.QtWidgets import QFileDialog, QMessageBox
    from auction_forever.gui import preview_ui
    warned = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: warned.append(a))
    asked = []

    def fake_save(*args, **kwargs):
        asked.append(args[2] if len(args) > 2 else kwargs.get("dir"))
        return str(on.outside / "x.xlsx"), ""

    def fake_dir(*args, **kwargs):
        asked.append(args[2] if len(args) > 2 else kwargs.get("dir"))
        return str(on.addons)

    monkeypatch.setitem(preview_ui._ORIG, "getSaveFileName", fake_save)
    monkeypatch.setitem(preview_ui._ORIG, "getExistingDirectory", fake_dir)
    # Ctrl+E (table export), proposed in the home folder normally
    table = window.pages["market"].table
    table.export_dialog()
    assert asked[-1] == str(on.copy / f"{table.key}.xlsx") and warned
    assert QFileDialog.getExistingDirectory(None, "x", str(on.addons)) == ""
    assert asked[-1] == str(on.copy / "AddOns")
    assert QFileDialog.getSaveFileName(None, "x", "rel.json")[0] == ""
    assert asked[-1] == str(on.copy / "rel.json")
    # a dialog that answers inside the copy is fine
    monkeypatch.setitem(preview_ui._ORIG, "getSaveFileName",
                        lambda *a, **k: (str(on.copy / "ok.csv"), ""))
    table.export_dialog()
    assert (on.copy / "ok.csv").exists()


def test_a_dialog_without_the_guard_is_still_refused_by_the_hook(window, monkeypatch, on):
    """Defence in depth: QFileDialog replaced by something that answers outside."""
    from PySide6.QtWidgets import QFileDialog, QMessageBox
    warned = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: warned.append(a[2]))
    monkeypatch.setattr(QFileDialog, "getSaveFileName",
                        staticmethod(lambda *a, **k: (str(on.outside / "t.csv"), "")))
    window.pages["market"].table.export_dialog()          # Ctrl+E
    assert warned and preview.DISABLED in warned[-1]
    with pytest.raises(PermissionError):                   # Formulas & methodology
        window.pages["methodology"]._save()
    assert not (on.outside / "t.csv").exists()


# -- the whole app in preview (run_gui), background processes included -------------------
def test_the_app_in_preview_end_to_end(on, qapp, monkeypatch):
    """Starts the real window (run_gui) on the copy, waits for the background
    statistics process (a JobProcess child in preview), exercises every
    disabled path, a setting changed after the start, a config.json edited
    to lead outside, the dialogs, then quits. The fixture checks nothing
    outside changed."""
    from PySide6.QtCore import QProcess
    from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox
    from auction_forever import app as app_module
    from auction_forever.gui import app as gui_app
    from auction_forever.gui.main_window import MainWindow
    make_api(on.copy)
    write_config(on.copy)
    for box in ("warning", "information", "question", "critical"):
        monkeypatch.setattr(QMessageBox, box, lambda *a, **k: QMessageBox.No)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: ("", ""))
    started = []
    monkeypatch.setattr(QProcess, "startDetached", lambda *a: started.append(a) or True)
    opened = []
    handlers = list(logging.getLogger("auction_forever").handlers)
    seen: dict = {}
    made: list = []

    class Recorded(MainWindow):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            made.append(self)

    monkeypatch.setattr(gui_app, "MainWindow", Recorded)

    def drive(_self=None):
        win = made[-1]
        shared = win.shared
        act = shared.actions
        from auction_forever import background
        end = time.time() + 90
        while time.time() < end and not seen.get("stats"):
            QApplication.processEvents()
            for job in list(background._JOBS):
                proc = getattr(job, "_process", None)
                environ = Path(f"/proc/{getattr(proc, 'pid', 0)}/environ")
                if job.name == "statistics" and proc is not None and environ.exists():
                    try:
                        seen["child_env"] = environ.read_bytes()
                    except OSError:
                        pass
            seen["stats"] = any("Finished: Statistics" in line for line in shared.log_lines)
            time.sleep(0.05)
        for name in ("download", "ingame_check", "backup_now", "clear_db",
                     "delete_other_houses", "unify", "delete_old_data"):
            assert preview.DISABLED in act[name]()
        assert preview.DISABLED in act["import_settings"](str(on.real_app / "config.json"))
        assert preview.DISABLED in act["move_data"](on.target)
        assert preview.DISABLED in act["delete_downloads"]([1])
        assert preview.DISABLED in act["archive_market_data"](0)
        assert preview.DISABLED in act["restore_archive"]()
        cfg = act["config"]()
        import dataclasses
        seen["data_dir"] = act["save_config"](dataclasses.replace(cfg, data_dir=str(on.target)))
        seen["backup"] = act["save_config"](dataclasses.replace(cfg, backup_dir=str(on.target)))
        seen["addons"] = act["save_config"](dataclasses.replace(cfg, wow_addons_path=str(
            on.addons)))
        seen["cfg_text"] = (on.copy / "config.json").read_text()
        seen["export"] = act["export_settings"](str(on.outside / "settings.json"))
        # config.json edited by hand while the app runs: not used
        write_config(on.copy, archive_dir=str(on.outside / "arch"))
        act["reload"]()
        seen["archive_dir"] = act["config"]().archive_dir
        seen["quit_ok"] = shared.quit_check(win)
        seen["profiling"] = act["profiling"](True)
        act["profiling"](False)
        act["data_folder"]()
        act["open_log"]()
        act["quit"]()
        seen["window"] = win
        seen["log"] = list(shared.log_lines)
        return 0

    monkeypatch.setattr(QApplication, "exec", drive)
    try:
        code = gui_app.run_gui(on.copy, on.copy / "config.json", app_module.load_valid_config,
                               lambda p: opened.append(Path(p)))
    finally:
        logging.getLogger("auction_forever").handlers = handlers
        qapp.setQuitOnLastWindowClosed(True)
        if "window" in seen:
            seen["window"].close()
            seen["window"].deleteLater()
            qapp.processEvents()
    assert code == 0
    assert seen["stats"], "the statistics process did not run"
    if sys.platform.startswith("linux"):   # the child inherited the preview folder
        assert f"{preview.ENV}={on.copy}".encode() in seen["child_env"].split(b"\0")
    assert preview.DISABLED in seen["data_dir"] and "data_dir" in seen["data_dir"]
    assert preview.DISABLED in seen["backup"] and "backup_dir" in seen["backup"]
    assert seen["addons"] == ""          # saved with the game folders emptied
    assert '"wow_addons_path": ""' in seen["cfg_text"]
    assert seen["export"] and preview.DISABLED in seen["export"]
    assert seen["archive_dir"] == ""     # the edited outside folder was not applied
    assert seen["quit_ok"] is True
    assert preview.is_inside(seen["profiling"])
    assert all(preview.is_inside(p) for p in opened)
    assert started == []                 # nothing restarted


# -- Windows junctions ------------------------------------------------------------------
@pytest.mark.skipif(sys.platform != "win32", reason="Windows junctions (mklink /J)")
def test_windows_junctions_are_followed(on):
    junction = on.copy / "junction"
    subprocess.run(["cmd", "/c", "mklink", "/J", str(junction), str(on.saved)], check=True,
                   capture_output=True, env=dict(os.environ))
    assert not preview.is_inside(junction / SV_NAME)
    with pytest.raises(PermissionError):
        open(junction / SV_NAME, "a")
    with pytest.raises(PermissionError):
        os.remove(junction / SV_NAME)
    inner = on.copy / "inner-junction"
    (on.copy / "sub").mkdir()
    subprocess.run(["cmd", "/c", "mklink", "/J", str(inner), str(on.copy / "sub")], check=True,
                   capture_output=True, env=dict(os.environ))
    assert preview.is_inside(inner / "x")


@pytest.mark.skipif(sys.platform != "win32", reason="Windows junctions (mklink /J)")
def test_windows_junction_as_preview_folder_is_refused(inst):
    junction = inst.tmp / "copy-junction"
    subprocess.run(["cmd", "/c", "mklink", "/J", str(junction), str(inst.copy)], check=True,
                   capture_output=True)
    assert preview.root_problem(junction)


# -- the inventory is complete ------------------------------------------------------------
WRITE_RE = re.compile(
    # open(...) with a write mode, the path possibly holding one level of
    # parentheses (open(Path(data_dir) / NAME, "a"), review P3-8)
    r"""(open\((?:[^()]|\([^()]*\))*?['"](?:w|a|x|r\+|wb|ab|xb|wt|at|w\+|a\+)[b t+]*['"]"""
    r"""|\.open\(\s*['"](?:w|a|x)"""
    # log files, SQLite temp folder, programs opened by the system (review P3-8)
    r"""|(?:Rotating)?FileHandler\(|temp_store_directory|openUrl\(|webbrowser\.open\("""
    r"""|write_text\(|write_bytes\(|shutil\.(?:copy2?|copyfile|copytree|move|rmtree|copystat"""
    r"""|make_archive)\(|os\.(?:replace|rename|remove|unlink|makedirs|mkdir|rmdir|link|symlink"""
    r"""|truncate|utime|chmod|startfile|system|open)\(|\.unlink\(|\.mkdir\(|\.rmdir\(|\.touch\("""
    r"""|(?<![\w"'])\w*\.rename\(|\btmp\w*\)?\.replace\(|tempfile\.(?:mkstemp|mkdtemp"""
    r"""|NamedTemporaryFile|TemporaryDirectory)\(|zipfile\.ZipFile\([^)]*['"]w"""
    r"""|gzip\.open\([^)]*['"]w|sqlite3\.connect\(|ATTACH DATABASE|ATTACH '|VACUUM [^"\n]*INTO"""
    r"""|subprocess\.(?:run|Popen|call|check_output)\(|QProcess\.|getSaveFileName\("""
    r"""|getExistingDirectory\()""")


def write_sites() -> dict[str, int]:
    """'module.py function' -> number of write primitives in it (preview.py
    itself left out). Line numbers are not used: unrelated edits do not
    change the inventory."""
    import ast
    sites: dict[str, int] = {}
    pkg = DOWNLOADER / "auction_forever"
    for f in sorted(pkg.rglob("*.py")):
        rel = f.relative_to(pkg).as_posix()
        if rel == "preview.py":
            continue
        src = f.read_text(encoding="utf-8")
        tree = ast.parse(src)
        doc_lines = set()
        funcs = []
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                funcs.append((node.lineno, node.end_lineno or node.lineno, node.name))
            if isinstance(node, ast.Expr) and isinstance(getattr(node, "value", None),
                                                         ast.Constant) \
                    and isinstance(node.value.value, str):
                doc_lines.update(range(node.lineno, (node.end_lineno or node.lineno) + 1))
        for n, line in enumerate(src.splitlines(), 1):
            if n in doc_lines or line.lstrip().startswith("#"):
                continue
            hits = len(WRITE_RE.findall(line.split("  #")[0]))
            if hits:
                inner = [name for a, b, name in funcs if a <= n <= b]
                key = f"{rel} {inner[-1] if inner else '<module>'}"
                sites[key] = sites.get(key, 0) + hits
    return sites


def inventory_rows() -> dict[str, tuple[int, str]]:
    """The appendix of WRITE_PATHS.md: | module.py | function | n | W-xx |."""
    rows = {}
    for line in INVENTORY.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^\| `([\w/]+\.py)` \| `([\w<>]+)` \| (\d+) \| (W-\d\d(?:, W-\d\d)*) \|",
                     line)
        if m:
            rows[f"{m.group(1)} {m.group(2)}"] = (int(m.group(3)), m.group(4))
    return rows


def test_every_write_path_of_the_code_is_in_the_inventory():
    """A new write path (or one moved to another function) must be added to
    WRITE_PATHS.md with how preview handles it (plan §7.4: the list is kept)."""
    found = write_sites()
    listed = inventory_rows()
    assert listed, "WRITE_PATHS.md has no appendix rows"
    missing = {k: v for k, v in found.items() if listed.get(k, (None,))[0] != v}
    gone = sorted(k for k in listed if k not in found)
    assert not missing and not gone, (missing, gone)


def test_every_inventory_family_is_tested_here():
    families = set(re.findall(r"^### (W-\d\d)\b", INVENTORY.read_text(encoding="utf-8"),
                              re.MULTILINE))
    tested = set(re.findall(r"W-\d\d", Path(__file__).read_text(encoding="utf-8")))
    text = INVENTORY.read_text(encoding="utf-8")
    for family in sorted(families):
        section = text.split(f"### {family}", 1)[1].split("\n### ", 1)[0]
        tests = re.findall(r"`(test_\w+)`", section)
        assert tests, f"{family}: no test named in WRITE_PATHS.md"
        for name in tests:
            assert name in globals(), f"{family}: {name} does not exist"
    assert families and families <= tested | families


# -- UX N-12, PO decision of 23-12: the sync stage in preview -----------------------
@pytest.fixture
def shell(on, qapp, monkeypatch):
    """The new window (UX N-10 shell) in preview, as app.start_preview makes it."""
    from auction_forever.config import Config
    from auction_forever.gui import preview_ui
    from auction_forever.gui.core import Shared
    from auction_forever.gui.shell import ShellWindow
    from auction_forever.prefs import Prefs
    monkeypatch.delenv("AF_DEMO_SYNC_SCENARIOS", raising=False)
    db_path = make_api(on.copy)
    shared = Shared(db_path, Prefs(on.copy / "prefs.json"))
    cfg = Config(client_id="id", client_secret="secret")
    shared.actions.update({"config": lambda: cfg, "save_config": lambda c: "",
                           "interval": lambda: 15, "progress": lambda: None})
    preview_ui.wrap_actions(shared.actions, lambda _t: None)
    preview_ui.guard_dialogs()
    w = ShellWindow(shared)
    preview_ui.apply(w)
    qapp.processEvents()
    w.go("data/status")
    qapp.processEvents()
    yield w
    w.close()
    shared.heartbeat.stop()
    w.deleteLater()
    qapp.processEvents()


def _shown_texts(w) -> list[str]:
    from PySide6.QtWidgets import QAbstractButton, QLabel
    return [x.text() for x in w.findChildren(QLabel) + w.findChildren(QAbstractButton)
            if x.isVisibleTo(w)]


def test_n12_preview_shows_game_sync_disabled_not_a_failure(shell, qapp):
    """Preview never writes Data.lua: the top bar and Data › Status say so, in a
    neutral tone, with no Retry and no "Data.lua not written"."""
    from auction_forever.gui.ui import sync as S
    page = shell.pages["status"]
    tracker = shell.sync_tracker
    assert tracker.preview
    shell.shared.sync.request()           # a list change: Data.lua is not written
    for _ in range(20):
        qapp.processEvents()
        time.sleep(0.01)
    tracker.poll(full=True)
    shell._sync_changed()
    for chip in (shell.signal_sync, page.chip):
        assert S.PREVIEW_SHORT in chip.text()
        assert chip.property("tone") == "off" and chip.property("stage") == S.PREVIEW
        assert "game sync is disabled" in chip.toolTip()
    assert S.PREVIEW_SHORT == "Preview \u00b7 Game sync disabled"
    assert not page.retry_button.isVisibleTo(shell)
    assert not page.reload_button.isVisibleTo(shell)
    assert page.next_action.text() == ""
    texts = _shown_texts(shell)
    assert not [t for t in texts if "not written" in t.lower() and "never" not in t.lower()]
    assert not [t for t in texts if "Retry" in t or "Recover" in t]
    assert page.cards["app"].values["Data.lua"].text() == "never written in preview"
    assert page.cards["app"].values["Loaded in game"].property("tone") == "muted"
    # no simulation without the developer tools or the demo variable
    assert not page.sim_button.isVisibleTo(shell)
    assert tracker.simulate("Error (write failed)") is False and not tracker.simulation


@pytest.mark.parametrize("how", ["env", "dev_tools"])
def test_n12_simulated_scenarios_in_preview_write_nothing(shell, on, qapp, monkeypatch, how):
    """The simulated sync scenarios (PO 23-12): every stage can be seen, labelled
    "Simulated", and showing them writes no file and no database."""
    from auction_forever.gui import page_status
    from auction_forever.gui.ui import sync as S
    page = shell.pages["status"]
    tracker = shell.sync_tracker
    if how == "env":
        monkeypatch.setenv(page_status.DEMO_ENV, "1")
    else:
        shell.set_dev_tools(True)
    page.show_sync()
    assert page.sim_button.isVisibleTo(shell)
    requests: list = []
    monkeypatch.setattr(shell.shared.sync, "request", lambda *a: requests.append(a))
    qapp.processEvents()
    before = tree_state(on.copy)
    prefs_before = dict(shell.shared.prefs.values)
    actions = {a.text(): a for a in page.sim_menu.actions() if a.text()}
    expected = {"Saved, not written": S.SAVED, "Writing": S.WRITING,
                "Error (write failed)": S.ERROR, "Pending /reload": S.PENDING,
                "Loaded: unknown (no receipt)": S.UNKNOWN,
                "Loaded (valid receipt)": S.LOADED}
    assert set(expected) == set(page_status.SIM_SCENARIOS)
    for name, stage in expected.items():
        actions[f"Simulated: {name}"].trigger()
        qapp.processEvents()
        assert tracker.simulation == name
        for chip in (shell.signal_sync, page.chip):
            assert chip.model is tracker.model and chip.property("stage") == stage
            assert "Simulated \u00b7 " in chip.text() and "Simulated scenario" in chip.toolTip()
        assert page.sim_note.isVisibleTo(shell) and name in page.sim_note.text()
        assert page.sync_text.text().startswith("Simulated: ")
        if stage == S.ERROR:
            assert page.retry_button.isVisibleTo(shell) and not page.retry_button.isEnabled()
            page.retry()
            assert shell.signal_sync.property("tone") == "error"
        if stage == S.PENDING:
            page.reload_button.click()
            qapp.processEvents()
            assert page.chip.property("stage") == S.UNKNOWN
            assert page.chip.property("tone") == "unconfirmed"
        if stage == S.UNKNOWN:
            assert page.chip.property("tone") == "unconfirmed" and not tracker.model.confirmed
        if stage == S.LOADED:
            assert tracker.model.confirmed and page.chip.property("tone") == "ok"
            assert "Loaded \u2713 (receipt" in page.chip.text()
    assert requests == []
    assert tree_state(on.copy) == before          # no file and no database written
    assert dict(shell.shared.prefs.values) == prefs_before
    assert shell.sync_tracker.observer.model is not tracker.model
    # stopping (or losing the developer tools / the variable) shows preview again
    if how == "env":
        actions["Stop simulation"].trigger()
    else:
        shell.set_dev_tools(False)
    qapp.processEvents()
    assert not tracker.simulation
    assert S.PREVIEW_SHORT in shell.signal_sync.text() and S.PREVIEW_SHORT in page.chip.text()
    assert not page.sim_note.isVisibleTo(shell)

# -- PO decision of 24-12: saved settings against what preview does ----------------
def test_effective_texts_tell_saved_from_what_preview_does(inst):
    """Off preview a saved value is shown as it is; in preview it says it is
    saved and off. A list line "NOT sent to the addon" is neutral in preview;
    a list that could not be saved is still said as it is."""
    from auction_forever import syncstate
    assert preview.effective("every 15 min") == "every 15 min"
    assert preview.neutral_status("Saved in the app; NOT sent to the addon: x") == \
        "Saved in the app; NOT sent to the addon: x"
    off = syncstate.download_tile(time.time() - 600, 15)
    assert off.sub.startswith("next ~")
    preview.activate(inst.copy)
    try:
        assert preview.effective("every 15 min") == "every 15 min (saved) \u00b7 off in preview"
        line = preview.neutral_status("Saved in the app; NOT sent to the addon: Data.lua is not"
                                      f" written ({preview.DISABLED}).")
        assert line.startswith(preview.NOTHING_SENT) and "NOT" not in line
        failed = "Your list could NOT be saved (the database is busy)."
        assert preview.neutral_status(failed) == failed
        for last in (None, time.time() - 600):
            tile = syncstate.download_tile(last, 15)
            assert tile.sub == preview.OFF and tile.color == syncstate.MUTED
            assert "next" not in tile.sub and "Ctrl+D" not in tile.tooltip
            assert "every 15 min (saved) \u00b7 off in preview" in tile.tooltip
            addon = syncstate.addon_tile(last, last, False, 5,
                                         state={"next": time.time() + 60})
            assert addon.sub == preview.OFF and addon.configured
            assert "Settings" not in addon.tooltip and "every 5 min (saved)" in addon.tooltip
    finally:
        preview._deactivate_for_tests()


def test_today_recommends_no_disabled_action_in_preview(window, qapp):
    """Today never says "Download now (Ctrl+D)" or "the first download starts by
    itself" in preview, and its sent-prices line says nothing is sent."""
    from auction_forever.gui import core
    from auction_forever.gui.page_home import EMPTY_PREVIEW
    home = window.pages["home"]
    for data_time in (None, time.time() - 30 * 3600):          # no data, stale data
        home._fill_notice(([], None), data_time)
        text = home.notice.text()
        assert preview.DOWNLOADS_OFF in text, text
        assert "Ctrl+D" not in text and "by itself" not in text and "Download now" not in text
    from auction_forever.gui.page_home import push_text
    line = push_text({})
    assert "never yet" in line and preview.NOTHING_SENT in line
    assert home.table.empty.text() == EMPTY_PREVIEW and "Log in" not in EMPTY_PREVIEW
    assert "sending it" not in core.saved_text(window.shared.store)
    assert preview.NOTHING_SENT in core.saved_text(window.shared.store)


def test_new_today_recommends_no_download_in_preview(shell, qapp, monkeypatch):
    """N-20 review P1-2: the new window's Today, like the classic one, never
    recommends "Download now" / "Update market data" in preview; the stale
    data is still said, with preview.DOWNLOADS_OFF."""
    from PySide6.QtWidgets import QAbstractButton, QLabel
    page = shell.pages["today"]
    for data_time in (None, time.time() - 30 * 3600):          # no data, stale data
        def load(_params, t=data_time):
            return {"totals": (t, 0, 0), "ingame": None, "deals": [], "offered": 0,
                    "held_back": 0, "summary": {}, "held": [], "queue": []}
        monkeypatch.setattr(page, "_load", load)
        shell.go("today/today")
        page.refresh()
        deadline = time.time() + 5
        while time.time() < deadline and page._loaded is None:
            qapp.processEvents()
            time.sleep(0.02)
        qapp.processEvents()
        assert page._loaded is not None
        texts = [x.text() for x in page.findChildren(QLabel) + page.findChildren(QAbstractButton)
                 if x.isVisibleTo(page)] + [page.strip.next.full]
        joined = " | ".join(texts)
        for banned in ("Download now", "Update market data", "Download fresh market data",
                       "Ctrl+D"):
            assert banned not in joined, (data_time, banned, joined)
        assert not any(a.key == "download" for a in page.acts)
        if data_time is not None:
            [risk] = [r for r in page.risk_list if r.kind == "stale_data"]
            assert preview.DOWNLOADS_OFF in risk.text and "30h" in risk.text
            assert not risk.action
            assert preview.DOWNLOADS_OFF in joined
        page._loaded = None


def test_the_status_bar_says_nothing_is_sent_not_a_failure(window, qapp):
    """A list change in preview: the status bar is neutral ("Preview · nothing is
    sent to the addon"), never "NOT sent to the addon"."""
    window.shared.sync.request()
    deadline = time.time() + 6
    while time.time() < deadline and not window.status_text.text():
        qapp.processEvents()
        time.sleep(0.02)
    text = window.status_text.text()
    assert text.startswith(preview.NOTHING_SENT), text
    assert "NOT sent" not in text and preview.DISABLED not in text


def test_settings_say_which_saved_values_preview_does_not_use(window):
    from auction_forever.gui import preview_ui
    fields = window.pages["settings"].fields
    for key in preview_ui.SAVED_NOT_USED:
        assert key in fields, f"setting renamed or gone: {key}"
        tip = fields[key].toolTip()
        assert tip.startswith("Saved setting, kept as it is."), (key, tip)
        assert preview_ui.SAVED_NOT_USED[key] in tip
        assert fields[key].isEnabled()          # the saved value can still be read


def test_n12_status_shows_the_saved_interval_and_that_preview_does_not_download(shell, qapp):
    """PO 24-12: Data › Status in preview says the saved download interval and
    that no automatic download runs; it never asks for a download first."""
    from auction_forever import syncstatus
    page = shell.pages["status"]
    page.refresh()
    deadline = time.time() + 5
    while time.time() < deadline and "Automatic download" not in page.cards["blizzard"].values:
        qapp.processEvents()
        time.sleep(0.02)
    values = page.cards["blizzard"].values
    assert "Next automatic" not in values
    assert values["Automatic download"].text() == "every 15 min (saved) \u00b7 off in preview"
    assert values["Automatic download"].property("tone") == "muted"
    assert "download first" not in values["What it allows"].text()
    flow = syncstatus.blizzard_flow(None, "PvE Alliance", 15, None, 0, time.time())
    assert [r.value for r in flow.rows if r.label == "What it allows"] == \
        ["no market data in the copy (downloads are off in preview)"]


def test_n12_status_game_rows_are_off_and_empty_blizzard_rows_not_red(shell, qapp):
    """Delta review 24-12, P3-3: Game → app says "off in preview" in the muted
    tone, and an empty copy's Blizzard rows are muted, not red."""
    from auction_forever import syncstatus
    now = time.time()
    flow = syncstatus.game_flow({"last_copy_at": None, "last_check_at": None, "scans": 0},
                                None, now)
    for row in flow.rows:
        if row.label != "In-game scans stored":
            assert row.value.endswith(preview.OFF) and row.tone == syncstatus.MUTED, row
    rows = {r.label: r for r in syncstatus.blizzard_flow(None, "PvE", 15, None, 0, now).rows}
    for label in ("Last download", "Snapshot age", "What it allows"):
        assert rows[label].tone == syncstatus.MUTED, rows[label]
    page = shell.pages["status"]
    page.refresh()
    deadline = time.time() + 5
    while time.time() < deadline and "Addon files checked" not in page.cards["game"].values:
        qapp.processEvents()
        time.sleep(0.02)
    assert page.cards["game"].values["Addon files checked"].text().endswith(preview.OFF)


def test_n12_status_outside_preview_keeps_the_game_rows():
    from auction_forever import syncstatus
    assert not preview.active()
    flow = syncstatus.game_flow({}, None, time.time())
    rows = {r.label: r for r in flow.rows}
    assert rows["Addon files checked"].value == "not yet"
    assert rows["In-game scan read"].value == "no scan yet"
    blizzard = {r.label: r for r in syncstatus.blizzard_flow(None, "PvE", 15, None, 0,
                                                             time.time()).rows}
    assert blizzard["Last download"].value == "none yet"
    assert blizzard["Last download"].tone == syncstatus.BAD


def test_n12_status_outside_preview_keeps_the_next_automatic_row():
    from auction_forever import syncstatus
    assert not preview.active()
    flow = syncstatus.blizzard_flow(None, "PvE Alliance", 15, None, 0, time.time())
    rows = {r.label: r.value for r in flow.rows}
    assert rows["Next automatic"] == "every 15 min"
    assert rows["What it allows"] == "no market data yet: download first"


# -- delta review 24-12 --------------------------------------------------------------
def test_preview_opens_no_network_connection(on, monkeypatch):
    """P2-4: preview makes no network request. The audit hook refuses every
    connection and datagram to an internet address (loopback included) and
    every name lookup sent to a name server. Wowhead and Battle.net are not
    even tried."""
    import socket
    import urllib.request
    from auction_forever import api, wowhead
    with pytest.raises(preview.PreviewNetworkBlocked):
        socket.create_connection(("www.wowhead.com", 443), timeout=1)
    with pytest.raises(preview.PreviewNetworkBlocked):
        socket.getaddrinfo("eu.battle.net", 443)
    with pytest.raises(preview.PreviewNetworkBlocked):
        socket.gethostbyname("www.wowhead.com")
    for address in (("203.0.113.5", 443), ("2001:db8::1", 443, 0, 0)):
        family = socket.AF_INET6 if ":" in address[0] else socket.AF_INET
        try:
            s = socket.socket(family, socket.SOCK_STREAM)
        except OSError:
            continue        # no IPv6 here
        with s, pytest.raises(preview.PreviewNetworkBlocked):
            s.connect(address)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp, \
            pytest.raises(preview.PreviewNetworkBlocked):
        udp.sendto(b"x", ("198.51.100.7", 53))
    with pytest.raises(OSError) as err:          # urllib wraps it in URLError
        urllib.request.urlopen("https://www.wowhead.com/forever/item=2589&xml", timeout=1)
    assert preview.NO_NETWORK in str(err.value)
    # this computer too: a proxy on this computer would pass the request on
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    with server:
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        with pytest.raises(preview.PreviewNetworkBlocked):
            socket.create_connection(server.getsockname(), timeout=2)
    assert socket.getaddrinfo("localhost", 80)       # answered here, no name server
    if hasattr(socket, "AF_UNIX"):                     # multiprocessing's local sockets
        a, b = socket.socketpair(socket.AF_UNIX)
        a.close()
        b.close()
    # the app's own network code stops before any socket
    opened = []
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: opened.append(a) or [])
    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: opened.append(a))
    with pytest.raises(preview.PreviewNetworkBlocked):
        REAL_FETCH_NAME(2589)
    with pytest.raises(api.ApiError) as exc:
        api.BattleNetClient("id", "secret", "eu")._get_token()
    assert preview.NO_NETWORK in str(exc.value)
    assert wowhead.fetch_name is not REAL_FETCH_NAME       # (the autouse fixture)
    assert opened == []


def test_network_is_untouched_without_preview(inst):
    import socket
    assert not preview.active()
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    with server:
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        with socket.create_connection(server.getsockname(), timeout=2):
            pass


def test_item_and_auction_pages_do_not_ask_wowhead_in_preview(window, qapp, monkeypatch):
    """P2-4: the item page and the auction details never call Wowhead in
    preview; the auction says "Not fetched in preview"."""
    from auction_forever import wowhead
    from auction_forever.gui.page_auctions import AuctionDialog
    from test_history import HOUSE
    asked = []
    monkeypatch.setattr(wowhead, "fetch_name", lambda *a, **k: asked.append(a))
    window.pages["item"].show_item(2589)
    dialog = AuctionDialog(window.pages["auctions"], "eu", HOUSE.id, 1, int(time.time()), window)
    qapp.processEvents()
    tree = dialog.detail.tree
    rows = {}
    for i in range(tree.topLevelItemCount()):
        top = tree.topLevelItem(i)
        for j in range(top.childCount()):
            rows[top.child(j).text(0)] = top.child(j).text(1)
    dialog.deleteLater()
    assert rows.get("Name on Wowhead") == preview.NO_NETWORK, rows
    deadline = time.time() + 1
    while time.time() < deadline:
        qapp.processEvents()
    assert asked == []


def test_game_folder_texts_ask_for_nothing_preview_blocks(window, qapp):
    """P2-1: in preview no text asks to choose the AddOns folder (read-only)
    or promises a check every 5 minutes; the addon chips say "not checked in
    preview" and do not offer to open Settings."""
    from auction_forever import addonupdate, ownresults
    assert ownresults.status_text(None) == preview.GAME_FILES_OFF
    assert ownresults.status_text('{"files": false}') == preview.GAME_FILES_OFF
    done = ownresults.status_text(json.dumps({"files": True, "imported_at": time.time() - 60,
                                              "posts": 2, "buys": 1}))
    assert "in the copy" in done and preview.GAME_FILES_OFF in done
    for addon in (addonupdate.SCANNER, addonupdate.BROKER):
        tile = addonupdate.tile(addonupdate.AddonState(addon), "", False)
        assert tile.sub == "not checked in preview"
        assert "Click to open Settings" not in tile.tooltip
        assert "Choose the AddOns folder" not in tile.tooltip
        assert not tile.clickable and tile.configured
    ingame = window.pages["ingame"]
    ingame.refresh()
    assert ingame.notice.text().startswith(preview.GAME_FILES_OFF)
    assert "Settings" not in ingame.notice.text()


def test_texts_promise_no_send_or_read_in_preview(window, qapp):
    """P2-2 / P3-1: the Shopping note, the empty Craft note and the Validation
    button say what preview does; "preview" is said once."""
    from PySide6.QtWidgets import QAbstractButton, QLabel
    from auction_forever.gui import core, page_portfolio
    from auction_forever.gui.page_home import push_text
    assert page_portfolio.shop_text() == page_portfolio.SHOP_TEXT_PREVIEW
    assert "next export" not in page_portfolio.SHOP_TEXT_PREVIEW
    labels = [w.text() for w in window.pages["portfolio"].findChildren(QLabel)]
    assert page_portfolio.SHOP_TEXT_PREVIEW in labels
    assert page_portfolio.SHOP_TEXT not in labels
    prepare = [b for b in window.findChildren(QAbstractButton)
               if b.text() == "Prepare test session"]
    assert prepare and not prepare[0].isEnabled() and prepare[0].toolTip() == preview.DISABLED
    crawl = window.pages["tools"].crawl_button
    assert not crawl.isEnabled() and crawl.toolTip() == preview.DISABLED
    for text in (core.saved_text(window.shared.store), push_text({})):
        assert text.lower().count("preview") == 1, text
    window.shared.go("crafting")
    qapp.processEvents()
    crafting = window.pages["crafting"]
    crafting.refresh()
    deadline = time.time() + 5
    while time.time() < deadline and not crafting.info.text():
        qapp.processEvents()
        time.sleep(0.02)
    text = crafting.info.text()
    assert text.startswith("No recipe yet"), text
    assert preview.GAME_FILES_OFF in text and "within 5 minutes" not in text


def test_the_start_line_does_not_say_saved(window, qapp):
    """P3-2: the list sync's start line in preview says nothing is sent, not
    "saved in the app" (the user saved nothing)."""
    line = preview.neutral_status("Saved in the app; NOT sent to the addon: x")
    assert line == preview.NOTHING_SENT + " (game sync is disabled)."
    assert "saved" not in line.lower()


def test_saved_only_settings_show_a_visible_cue(window):
    """P3-6: every saved-but-not-used setting has a visible suffix next to it."""
    from PySide6.QtWidgets import QLabel
    from auction_forever.gui import preview_ui
    settings = window.pages["settings"]
    for key in preview_ui.SAVED_NOT_USED:
        field = settings.fields[key]
        holder = field.parentWidget()
        cues = [w for w in holder.findChildren(QLabel)
                if w.text() == preview_ui.SAVED_ONLY_SUFFIX]
        assert len(cues) == 1, key
        assert cues[0].property("previewSavedOnly")
        assert not cues[0].isHidden()
