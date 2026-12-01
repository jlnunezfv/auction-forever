from auction_forever import ownresults
from auction_forever.history import HistoryDB

SAVED = b'''
PriceBrokerForeverDB = {
  ["version"] = 1,
  ["postLog"] = {
    { ["at"] = 1767225600, ["itemID"] = 2589, ["quantity"] = 20, ["unitPrice"] = 1000,
      ["duration"] = 2, ["deposit"] = 600, ["market"] = "pve_horde", ["realm"] = "Testrealm",
      ["character"] = "Tester", ["status"] = "posted" },
    { ["at"] = 1767225700, ["itemID"] = 2589, ["quantity"] = 5, ["unitPrice"] = 1000,
      ["status"] = "failed", ["character"] = "Tester" },
  },
  ["buyLog"] = {
    { ["at"] = 1767220000, ["itemID"] = 2589, ["quantity"] = 22, ["unitPrice"] = 845,
      ["resell"] = 1200, ["market"] = "pve_horde", ["character"] = "Tester" },
  },
  ["inventory"] = {
    ["Tester-Testrealm"] = { ["updatedAt"] = 1767225000, ["realm"] = "Testrealm",
      ["market"] = "pve_horde", ["items"] = {
        { ["itemID"] = 2589, ["count"] = 20, ["location"] = "bags", ["name"] = "Linen Cloth" },
        { ["itemID"] = 2592, ["count"] = 3, ["location"] = "bank" },
      } },
  },
}
'''


def test_import_posts_buys_and_inventory(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    data = ownresults.read_broker(SAVED)
    new, inv = ownresults.import_broker(db.conn, data, "eu", now=1767230000)
    assert (new, inv) == (1, 2)
    post = db.conn.execute("SELECT quantity, unit_price, duration_h, deposit, market FROM"
                           " my_posts").fetchall()
    assert post == [(20, 1000, 8, 600, "pve_horde")]
    buys = db.conn.execute("SELECT item_id, quantity, unit_price, source, paper, target_price"
                           " FROM my_buys").fetchall()
    assert buys == [(2589, 22, 845, "buy tab", 0, 1200)]
    held = db.conn.execute("SELECT location, item_id, count FROM my_inventory ORDER BY 1").fetchall()
    assert held == [("bags", 2589, 20), ("bank", 2592, 3)]
    # importing the same file again adds nothing
    assert ownresults.import_broker(db.conn, data, "eu")[0] == 0
    assert db.conn.execute("SELECT COUNT(*) FROM my_buys").fetchone()[0] == 1
