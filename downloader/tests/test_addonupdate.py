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



class _Text:
    def __init__(self, text=""):
        self.value = text

    def text(self):
        return self.value

    def setText(self, text):  # noqa: N802 (Qt name)
        self.value = text

    def isChecked(self):  # noqa: N802 (Qt name)
        return False

    def setEnabled(self, _on):  # noqa: N802 (Qt name)
        pass


def _settings_install(tmp_path, monkeypatch, method, status):
    """Runs Settings > Files and addons' install button `method` with a fake
    GitHub and returns the text of its status line."""
    from types import SimpleNamespace

    from auction_forever.gui import page_settings as ps
    folder = addons(tmp_path)
    build = ai.Build(id=3, created_at="2026-12-12T10:00:00Z", branch="main",
                     commit="abcdef1", download_url="dl")
    monkeypatch.setattr(ps.addon_install, "latest_build", lambda *a, **k: build)
    monkeypatch.setattr(ps.addon_install, "download", lambda *a, **k: b"zip")
    monkeypatch.setattr(ps.addon_install, "install", lambda *a, **k: "2.14.0")
    monkeypatch.setattr(ps.addon_install, "has_addon", lambda *a, **k: False)
    page = SimpleNamespace(
        fields={"wow_addons_path": _Text(str(folder)), "broker_tsm_bridge": _Text()},
        data=SimpleNamespace(db_path=tmp_path / "data" / "auction.db"),
        broker_install=_Text(), install_button=_Text(), broker_status=_Text(),
        addon_status=_Text(), _addons_dir_chosen=lambda: None, _token=lambda: "tok",
        _show_broker=lambda: None, _call=ps.SettingsPage._call,
        shared=SimpleNamespace(action=lambda *_: None,
                               run_task=lambda _t, job, done, _f: done(job(lambda *_: None))))
    getattr(ps.SettingsPage, method)(page)
    return getattr(page, status).text()


def test_settings_install_texts_say_to_restart_wow(tmp_path, monkeypatch):
    """Delta review 2: the install buttons of Settings > Files and addons say
    the same as the sidebar button (addonupdate.install): exit and restart
    WoW, never that /reload is enough."""
    for method, status in (("install_broker", "broker_status"), ("install_addon", "addon_status")):
        line = _settings_install(tmp_path / method, monkeypatch, method, status)
        assert line.startswith("Installed ") and "2.14.0" in line, line
        assert "Exit and restart WoW" in line, line
        assert "a /reload does not load the files an update adds" in line, line
        assert "/reload, or restart" not in line and "type /reload" not in line, line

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
