"""Review R-02 (PO 20-12): the age limit of automatic flips goes to Price
Broker (AppData.autoFlip.maxAgeH), which checks it again at Ask price and at
Confirm (addon/tests/test_buy_expiry_r02.py), because a Data.lua stays loaded
until the next /reload."""

from auction_forever import broker_export, buylist, tuning
from test_broker_export import make_db


def test_the_limit_is_exported_from_settings(tmp_path):
    p = tuning.BY_KEY["flip_auto_max_age"]
    assert p.default == 6.0
    db = make_db(tmp_path)
    try:
        data = broker_export.collect(db.conn, "eu", now=1767225600)
        assert data["autoFlip"] == {"maxAgeH": 6.0, "locked": True}
        tuning.apply({"flip_auto_max_age": 3})
        assert buylist.AUTO_MAX_AGE_H == 3
        data = broker_export.collect(db.conn, "eu", now=1767225600)
        assert "  autoFlip = { maxAgeH = 3, locked = true, }," in broker_export.to_lua(data).splitlines()
    finally:
        tuning.apply({})
        db.close()
    assert buylist.AUTO_MAX_AGE_H == 6.0
