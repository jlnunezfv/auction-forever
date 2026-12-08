"""Settings in one place (settings.py): atomic writes, export / import, and
the copy kept with every backup."""

import json

import pytest

from auction_forever import backup, broker_export, settings
from auction_forever.config import Config, load_config, save_config
from auction_forever.history import HistoryDB
from auction_forever.prefs import Prefs


def _base(tmp_path):
    cfg = Config(client_id="id", client_secret="SECRET", region="us", interval_minutes=30)
    save_config(cfg, tmp_path / "config.json")
    prefs = Prefs(tmp_path / "prefs.json")
    prefs["home_market"] = "pve_horde"
    prefs["theme"] = "dark"
    return tmp_path


def test_files_are_written_whole(tmp_path):
    _base(tmp_path)
    assert not list(tmp_path.glob("*.tmp"))
    cfg, _created = load_config(tmp_path / "config.json")
    assert cfg.interval_minutes == 30
    assert settings.home_market(tmp_path) == "pve_horde"
    assert broker_export.preferred_home(tmp_path) == "pve_horde"
    assert settings.home_market(tmp_path / "nowhere") == ""


def test_export_leaves_out_the_secret_and_import_puts_everything_back(tmp_path):
    base = _base(tmp_path / "a")
    out = settings.save_bundle(base, tmp_path / "export.json")
    data = json.loads(out.read_text())
    assert data["config"]["region"] == "us" and "client_secret" not in data["config"]
    assert data["prefs"]["theme"] == "dark"
    # Another computer: its own secret, other settings.
    other = tmp_path / "b"
    save_config(Config(client_id="x", client_secret="MINE", region="eu"), other / "config.json")
    written = settings.restore_bundle(other, out)
    assert written == ["config.json", "prefs.json"]
    cfg, _ = load_config(other / "config.json")
    assert cfg.region == "us" and cfg.interval_minutes == 30 and cfg.client_id == "id"
    assert cfg.client_secret == "MINE"  # kept
    assert Prefs(other / "prefs.json")["theme"] == "dark"
    assert (other / "config.json.bak").exists()


def test_a_wrong_file_is_refused(tmp_path):
    base = _base(tmp_path)
    before = (base / "config.json").read_text()
    (tmp_path / "x.json").write_text('{"something": 1}')
    with pytest.raises(settings.BundleError):
        settings.restore_bundle(base, tmp_path / "x.json")
    (tmp_path / "y.json").write_text("not json")
    with pytest.raises(settings.BundleError):
        settings.restore_bundle(base, tmp_path / "y.json")
    newer = settings.bundle(base) | {"format": settings.BUNDLE_FORMAT + 1}
    (tmp_path / "z.json").write_text(json.dumps(newer))
    with pytest.raises(settings.BundleError):
        settings.restore_bundle(base, tmp_path / "z.json")
    assert (base / "config.json").read_text() == before


def test_window_preferences_follow_an_import(tmp_path):
    base = _base(tmp_path)
    prefs = Prefs(base / "prefs.json")
    out = settings.save_bundle(base, tmp_path / "export.json")
    prefs["theme"] = "light"
    settings.restore_bundle(base, out)
    prefs.reload()
    prefs["page"] = "items"  # a later change keeps the imported values
    assert Prefs(base / "prefs.json")["theme"] == "dark"


def test_each_backup_keeps_the_settings(tmp_path):
    base = _base(tmp_path)
    db = HistoryDB(base / "data" / "history.db")
    db.close()
    folder = tmp_path / "backups"
    for i in range(3):
        backup.make_backup(base / "data" / "history.db", folder, keep=2, check=False,
                           now=1_800_000_000 + i * 86400, settings_base=base)
    kept = sorted(folder.glob("settings-*.json"))
    assert len(kept) == 2
    assert "client_secret" not in json.loads(kept[-1].read_text())["config"]


def test_risk_presets():
    from auction_forever import riskpreset, tuning
    assert riskpreset.values(riskpreset.NORMAL) == {k: tuning.BY_KEY[k].default
                                                     for k in riskpreset.KEYS}
    assert riskpreset.detect({}) == riskpreset.NORMAL
    for preset in (riskpreset.CAREFUL, riskpreset.BOLD):
        vals = riskpreset.values(preset)
        assert riskpreset.detect(vals) == preset
        for k, v in vals.items():          # every value is inside its range
            assert tuning.BY_KEY[k].clean(v) == v
    careful, bold = riskpreset.values(riskpreset.CAREFUL), riskpreset.values(riskpreset.BOLD)
    assert careful["flip_z"] > bold["flip_z"] and careful["flip_kelly"] < bold["flip_kelly"]
    assert riskpreset.detect({"flip_z": 4.2}) == riskpreset.CUSTOM
