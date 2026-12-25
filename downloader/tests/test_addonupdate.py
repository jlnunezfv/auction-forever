"""The addon version buttons of the sidebar (addonupdate.py)."""
import io
import json
import time
import zipfile

from auction_forever import addon_install as ai
from auction_forever import addonupdate as au

NOW = time.mktime((2026, 12, 12, 15, 0, 0, 0, 0, -1))


def addons(tmp_path):
    path = tmp_path / "World of Warcraft" / "_forever_" / "Interface" / "AddOns"
    path.mkdir(parents=True)
    return path


def put(folder, addon, version):
    (folder / addon).mkdir(exist_ok=True)
    (folder / addon / f"{addon}.toc").write_text(f"## Version: {version}\n")


def build_zip(addon, version, bridge=False):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(f"{addon}/{addon}.toc", f"## Version: {version}\n")
        zf.writestr(f"{addon}/Core.lua", "-- code")
        if bridge:
            zf.writestr("OribosExchange/OribosExchange.toc", "## Version: 0.1\n")
    return buf.getvalue()


def github(addon, version, bridge=False):
    payload = {"artifacts": [{"id": 3, "created_at": "2026-12-12T10:00:00Z", "expired": False,
                              "archive_download_url": "dl",
                              "workflow_run": {"head_branch": "main", "head_sha": "abcdef1"}}]}

    def opener(url, token):
        assert token == "tok"
        if url == "dl":
            return io.BytesIO(build_zip(addon, version, bridge))
        return io.BytesIO(json.dumps(payload).encode())
    return opener


def test_newer_compares_numbers():
    assert au.newer("1.9.0", "1.10.0")
    assert not au.newer("1.10.0", "1.9.0")
    assert not au.newer("2.4.0", "2.4.0")
    assert au.newer(None, "1.0.0")          # not installed, a build exists
    assert not au.newer("1.0", None)        # GitHub unknown: nothing to do


def test_up_to_date_is_only_a_label(tmp_path):
    folder = addons(tmp_path)
    put(folder, au.SCANNER, "1.7.0")
    state = au.check(au.AddonState(au.SCANNER), str(folder), "tok",
                     github(au.SCANNER, "1.7.0"), now=NOW)
    assert (state.installed, state.latest, state.error) == ("1.7.0", "1.7.0", "")
    tile = au.tile(state, str(folder), True, now=NOW)
    assert tile.time == "v1.7.0" and tile.color == "green"
    assert tile.sub.startswith("up to date") and not tile.clickable and tile.action == ""


def test_update_waiting_is_a_button_and_installs(tmp_path):
    folder = addons(tmp_path)
    put(folder, au.BROKER, "2.3.0")
    opener = github(au.BROKER, "2.4.0", bridge=True)
    state = au.check(au.AddonState(au.BROKER), str(folder), "tok", opener, now=NOW)
    tile = au.tile(state, str(folder), True, now=NOW)
    assert tile.clickable and tile.action == au.INSTALL and tile.color == "orange"
    assert tile.sub == "update to v2.4.0" and tile.time == "v2.3.0"
    new, line = au.install(state, str(folder), "tok", tmp_path / "backup", True,
                           opener=opener, now=NOW)
    assert new.installed == "2.4.0" and not new.error and "2.4.0" in line
    assert (folder / "OribosExchange" / "OribosExchange.toc").exists()   # the TSM bridge
    assert any(p.name.startswith(au.BROKER) for p in (tmp_path / "backup").iterdir())
    after = au.tile(new, str(folder), True, now=NOW)
    assert not after.clickable and after.color == "green"


def test_install_texts_say_to_restart_wow(tmp_path):
    """RC1 compat review 1, P3-2: the game reads an addon's .toc file list
    when it starts; Price Broker 2.14.0 adds Intent.lua, so a /reload alone
    may run it without that file. The tile and the line after an install
    say to exit and restart WoW, never that /reload is enough."""
    folder = addons(tmp_path)
    put(folder, au.BROKER, "2.13.0")
    opener = github(au.BROKER, "2.14.0")
    state = au.check(au.AddonState(au.BROKER), str(folder), "tok", opener, now=NOW)
    tile = au.tile(state, str(folder), True, now=NOW)
    assert "restart WoW" in tile.tooltip and "Then type /reload" not in tile.tooltip
    _new, line = au.install(state, str(folder), "tok", tmp_path / "backup",
                            opener=opener, now=NOW)
    assert "Exit and restart WoW" in line and "type /reload, or" not in line


def test_not_installed_offers_install(tmp_path):
    folder = addons(tmp_path)
    state = au.check(au.AddonState(au.SCANNER), str(folder), "tok",
                     github(au.SCANNER, "1.7.0"), now=NOW)
    tile = au.tile(state, str(folder), True, now=NOW)
    assert tile.time == "—" and tile.action == au.INSTALL and "not installed" in tile.sub


def test_setup_missing_opens_settings_and_errors_are_labels(tmp_path):
    folder = addons(tmp_path)
    state = au.AddonState(au.SCANNER)
    assert au.tile(state, "", True, now=NOW).action == au.SETTINGS
    assert au.tile(state, str(folder), False, now=NOW).action == au.SETTINGS

    def refused(url, token):
        raise ai.InstallError("GitHub refused the token (HTTP 401).")
    bad = au.check(state, str(folder), "tok", refused, now=NOW)
    tile = au.tile(bad, str(folder), True, now=NOW)
    assert tile.color == "red" and not tile.clickable and "401" in tile.tooltip
    busy = au.tile(au.AddonState(au.SCANNER, busy="installing"), str(folder), True, now=NOW)
    assert busy.busy and not busy.clickable
