import sys, tempfile
from pathlib import Path
from datetime import datetime, timezone
from types import SimpleNamespace
sys.path.insert(0, "/home/user/auction-forever/downloader")
from auction_forever.history import HistoryDB
d = Path(tempfile.mkdtemp())
db = HistoryDB(d / "history.db")
house = SimpleNamespace(id=1, name="H", faction="Horde", rulesets=None)
def a(i, item, qty, price, tl="VERY_LONG"):
    return {"id": i, "item": {"id": item}, "quantity": qty, "buyout": price*qty, "time_left": tl}
t = lambda h: datetime(2026, 12, 1, h, tzinfo=timezone.utc)
db.record("eu", house, [a(1, 10, 1, 100), a(2, 10, 1, 120), a(3, 11, 5, 50)], t(1))
db.record("eu", house, [a(1, 10, 1, 100), a(3, 11, 5, 50)], t(2))      # auction 2 missing (partial API?)
db.record("eu", house, [a(1, 10, 1, 100), a(2, 10, 1, 120), a(3, 11, 5, 50)], t(3))  # reappears
db.record("eu", house, [a(1, 10, 1, 100), a(2, 10, 1, 120), a(3, 11, 5, 50), a(4, 12, 1, 9)], t(4))
for r in db.conn.execute("SELECT auction_id, outcome, ended_at, last_seen, sold_quantity, cancel_signal FROM auctions ORDER BY 1"):
    print(r)
for r in db.conn.execute("SELECT taken_at, new_auctions, ended_auctions FROM snapshots ORDER BY 1"):
    print("snap", r)
for r in db.conn.execute("SELECT * FROM sales_hourly"):
    print("sales", r)
