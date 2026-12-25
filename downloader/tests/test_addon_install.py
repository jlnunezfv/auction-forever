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


def _toc_zip(addon, version):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(f"{addon}.toc", f"## Interface: 16001\n## Version: {version}\n")
        zf.writestr("Core.lua", "-- code")
    return buf.getvalue()


def test_latest_version_reads_the_build_toc():
    payload = {"artifacts": [{"id": 7, "created_at": "2026-12-04T00:00:00Z",
                              "expired": False, "archive_download_url": "dl",
                              "workflow_run": {"head_branch": "main", "head_sha": "abc"}}]}

    def opener(url, token):
        body = (_toc_zip("PriceBrokerForever", "1.5.0") if url == "dl"
                else json.dumps(payload).encode())
        return io.BytesIO(body)

    assert ai.latest_version("tok", "PriceBrokerForever", opener=opener) == "1.5.0"
    assert ai.latest_version("tok", opener=lambda u, t: io.BytesIO(b'{"artifacts": []}')) is None


def test_latest_version_only_takes_main():
    payload = {"artifacts": [
        {"id": 1, "created_at": "2026-12-03T00:00:00Z", "expired": False,
         "archive_download_url": "main", "workflow_run": {"head_branch": "main", "id": 5}},
        {"id": 2, "created_at": "2026-12-04T00:00:00Z", "expired": False,
         "archive_download_url": "branch", "workflow_run": {"head_branch": "claude/x", "id": 6}}]}

    def opener(url, token):
        if url == "main":
            return io.BytesIO(_toc_zip("PriceBrokerForever", "1.5.0"))
        if url.endswith("/actions/runs/5"):
            return io.BytesIO(b'{"run_number": 321}')
        assert "artifacts?" in url, url
        return io.BytesIO(json.dumps(payload).encode())

    assert ai.latest_version("tok", "PriceBrokerForever", opener=opener) == "1.5.0"
    assert ai.latest_app_version("tok", opener=opener) == "2.0.321"
    assert ai.version_check_text(ai.APP_ARTIFACT, "1.0.300", "1.0.321") == (
        "Auction Forever app: this exe 1.0.300 | newest 1.0.321 |"
        " UPDATE NEEDED (run Update-AuctionForever.bat)")
    assert ai.version_check_text(ai.APP_ARTIFACT, "1.0.dev", "1.0.321").endswith("UPDATE NEEDED (run Update-AuctionForever.bat)")


def test_version_check_text():
    t = ai.version_check_text
    assert t("AuctionForeverScanner", "1.2.0", "1.10.0") == (
        "Auction Forever Scanner: in game 1.2.0 | newest 1.10.0 | UPDATE NEEDED")
    assert t("PriceBrokerForever", "1.4.0", "1.4.0").endswith("| up to date")
    assert t("PriceBrokerForever", None, "1.4.0").endswith("in game not installed | newest 1.4.0 | install it")
    assert t("PriceBrokerForever", "1.4.0", None).endswith("| cannot tell")


def test_price_broker_build_with_tsm_bridge(tmp_path):
    """The PriceBrokerForever build holds two folders: the addon and its TSM
    bridge (OribosExchange); each installs into its own AddOns folder."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("PriceBrokerForever/PriceBrokerForever.toc", "## Version: 1.17.0\n")
        zf.writestr("PriceBrokerForever/Core.lua", "-- core")
        zf.writestr("OribosExchange/OribosExchange.toc", "## Version: 1.0.0\n")
        zf.writestr("OribosExchange/Bridge.lua", "-- bridge")
    data = buf.getvalue()
    folder = addons(tmp_path)
    assert ai.has_addon(data, ai.TSM_BRIDGE)
    assert not ai.has_addon(make_zip(), ai.TSM_BRIDGE)
    assert ai.install(data, folder, tmp_path / "backup", "PriceBrokerForever") == "1.17.0"
    assert ai.install(data, folder, tmp_path / "backup", ai.TSM_BRIDGE) == "1.0.0"
    assert sorted(p.name for p in (folder / "PriceBrokerForever").iterdir()) == [
        "Core.lua", "PriceBrokerForever.toc"]
    assert sorted(p.name for p in (folder / "OribosExchange").iterdir()) == [
        "Bridge.lua", "OribosExchange.toc"]
    assert ai.zip_version(data, "PriceBrokerForever") == "1.17.0"


def test_b2a_release_2_14_0_is_offered_over_an_installed_2_13_0(tmp_path):
    """Report 45 B2a, PO R-04: the repository's Price Broker Forever is 2.14.0
    and the version check tells an installation of 2.13.0 to update."""
    from pathlib import Path
    PB = "PriceBrokerForever"
    repo_toc = (Path(__file__).resolve().parents[2] / "addon" / PB / f"{PB}.toc")
    text = repo_toc.read_text(encoding="utf-8-sig")
    assert "## Version: 2.14.0" in text
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(f"{PB}/{PB}.toc", text)
    latest = ai.zip_version(buf.getvalue(), PB)
    installed_dir = tmp_path / PB
    installed_dir.mkdir()
    (installed_dir / f"{PB}.toc").write_text(text.replace("2.14.0", "2.13.0"), encoding="utf-8")
    installed = ai.toc_version(installed_dir, PB)
    assert (installed, latest) == ("2.13.0", "2.14.0")
    assert ai.version_check_text(PB, installed, latest).endswith("UPDATE NEEDED")
    assert ai.version_check_text(PB, latest, latest).endswith("up to date")
