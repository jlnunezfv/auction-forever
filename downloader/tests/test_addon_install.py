import io
import json
import zipfile

import pytest

from auction_forever import addon_install as ai


def make_zip(prefix=""):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(f"{prefix}AuctionForeverScanner.toc", "## Interface: 16001\n## Version: 1.2.0\n")
        zf.writestr(f"{prefix}Core.lua", "-- core")
    return buf.getvalue()


def addons(tmp_path):
    path = tmp_path / "World of Warcraft" / "_forever_" / "Interface" / "AddOns"
    path.mkdir(parents=True)
    return path


def test_install_replaces_and_backs_up(tmp_path):
    folder = addons(tmp_path)
    old = folder / "AuctionForeverScanner"
    old.mkdir()
    (old / "AuctionForeverScanner.toc").write_text("## Version: 1.0\n")
    (old / "Gone.lua").write_text("")
    assert ai.toc_version(old) == "1.0"
    assert ai.install(make_zip(), folder, tmp_path / "backup") == "1.2.0"
    assert sorted(p.name for p in old.iterdir()) == ["AuctionForeverScanner.toc", "Core.lua"]
    assert [p.name.startswith("AuctionForeverScanner-") for p in (tmp_path / "backup").iterdir()] == [True]
    # a zip with the folder inside works too
    assert ai.install(make_zip("AuctionForeverScanner/"), folder, tmp_path / "backup") == "1.2.0"
    assert sorted(p.name for p in folder.iterdir()) == ["AuctionForeverScanner"]


def test_install_checks(tmp_path):
    assert "does not exist" in ai.check_addons_dir(str(tmp_path / "x"))
    assert "AddOns folder" in ai.check_addons_dir(str(tmp_path))
    assert ai.check_addons_dir("")
    with pytest.raises(ai.InstallError):
        ai.install(b"not a zip", addons(tmp_path), tmp_path / "b")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("readme.txt", "")
    with pytest.raises(ai.InstallError, match="no .toc"):
        ai.install(buf.getvalue(), tmp_path / "World of Warcraft/_forever_/Interface/AddOns",
                   tmp_path / "b")


class Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_latest_build_picks_newest(tmp_path):
    payload = {"artifacts": [
        {"id": 1, "created_at": "2026-11-29T10:00:00Z", "expired": False,
         "archive_download_url": "u1", "workflow_run": {"head_branch": "main", "head_sha": "abcdef12"}},
        {"id": 2, "created_at": "2026-11-30T10:00:00Z", "expired": False,
         "archive_download_url": "u2", "workflow_run": {"head_branch": "dev", "head_sha": "1234567"}},
        {"id": 3, "created_at": "2026-12-01T10:00:00Z", "expired": True,
         "archive_download_url": "u3", "workflow_run": {}},
    ]}
    seen = []

    def opener(url, token):
        seen.append((url, token))
        return Resp(json.dumps(payload).encode())

    build = ai.latest_build("tok", opener=opener)
    assert (build.id, build.branch, build.commit) == (2, "dev", "1234567")
    assert ai.latest_build("tok", "main", opener=opener).id == 1
    assert "name=AuctionForeverScanner" in seen[0][0] and seen[0][1] == "tok"
    with pytest.raises(ai.InstallError):
        ai.latest_build("")


def test_token_round_trip(tmp_path):
    assert ai.load_token(tmp_path) == ""
    ai.save_token(tmp_path, " github_pat_x ")
    assert ai.load_token(tmp_path) == "github_pat_x"
