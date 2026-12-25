"""Build a FICTITIOUS Auction Forever database for UX screenshots.

Every number here is invented (clearly fictitious data). Run with the repo's
downloader dir on sys.path:  python make_fake_db.py <out_dir> [hours]
"""
from __future__ import annotations

import random
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, "/home/user/auction-forever/downloader")
from auction_forever.downloader import House  # noqa: E402
from auction_forever.history import HistoryDB  # noqa: E402
from auction_forever.market import WatchlistStore  # noqa: E402

R = random.Random(20261220)
HORDE = House(114, "Horde Auction House", "horde", 2)
ALLI = House(110, "Alliance Auction House", "alliance", 2)

# (item_id, name, quality, base unit price in copper, sales per hour, kind)
ITEMS = [
    (2449, "Earthroot", "COMMON", 140, 18, "crash"),
    (765, "Silverleaf", "COMMON", 45, 25, "c"),
    (785, "Mageroyal", "COMMON", 120, 14, "c"),
    (2447, "Peacebloom", "COMMON", 35, 30, "c"),
    (2450, "Briarthorn", "COMMON", 160, 12, "c"),
    (3820, "Stranglekelp", "COMMON", 210, 9, "c"),
    (2453, "Bruiseweed", "COMMON", 260, 8, "c"),
    (3355, "Wild Steelbloom", "COMMON", 420, 7, "c"),
    (3357, "Liferoot", "COMMON", 520, 6, "c"),
    (3818, "Fadeleaf", "COMMON", 610, 5, "c"),
    (3821, "Goldthorn", "COMMON", 880, 5, "c"),
    (8836, "Arthas' Tears", "COMMON", 1150, 3, "c"),
    (2770, "Copper Ore", "COMMON", 95, 22, "c"),
    (2771, "Tin Ore", "COMMON", 230, 15, "c"),
    (2772, "Iron Ore", "COMMON", 620, 9, "c"),
    (3858, "Mithril Ore", "COMMON", 1400, 6, "c"),
    (10620, "Thorium Ore", "COMMON", 2600, 4, "c"),
    (2589, "Linen Cloth", "COMMON", 30, 40, "c"),
    (2592, "Wool Cloth", "COMMON", 65, 30, "c"),
    (4306, "Silk Cloth", "COMMON", 140, 24, "c"),
    (4338, "Mageweave Cloth", "COMMON", 290, 16, "c"),
    (14047, "Runecloth", "COMMON", 520, 14, "c"),
    (10940, "Strange Dust", "COMMON", 180, 12, "c"),
    (11083, "Soul Dust", "COMMON", 420, 8, "c"),
    (11137, "Vision Dust", "COMMON", 760, 6, "c"),
    (16204, "Illusion Dust", "COMMON", 2100, 5, "c"),
    (10938, "Lesser Magic Essence", "UNCOMMON", 260, 6, "c"),
    (11174, "Lesser Nether Essence", "UNCOMMON", 2400, 2, "c"),
    (14344, "Large Brilliant Shard", "RARE", 21000, 1.2, "c"),
    (929, "Healing Potion", "COMMON", 220, 6, "c"),
    (3928, "Superior Healing Potion", "COMMON", 980, 4, "c"),
    (13446, "Major Healing Potion", "COMMON", 3100, 3, "c"),
    (6037, "Truesilver Bar", "UNCOMMON", 4200, 2, "c"),
    (12359, "Thorium Bar", "COMMON", 3400, 3, "c"),
    (4234, "Heavy Leather", "COMMON", 310, 10, "c"),
    (8170, "Rugged Leather", "COMMON", 760, 9, "c"),
    (12208, "Tender Wolf Meat", "COMMON", 240, 5, "c"),
    (7078, "Essence of Fire", "UNCOMMON", 9800, 0.6, "thin"),
    (7076, "Essence of Earth", "UNCOMMON", 7600, 0.5, "thin"),
    (12809, "Guardian Stone", "UNCOMMON", 5200, 0.4, "thin"),
]
GEAR = [  # single items with buyout
    (15248, "Gleaming Claymore", "UNCOMMON", 145000, 0.15),
    (9888, "Black Lion's Rod", "RARE", 380000, 0.06),
    (15233, "Savage Axe", "UNCOMMON", 52000, 0.2),
]


def simulate(db: HistoryDB, house: House, hours: int, end: datetime, scale: float) -> None:
    aid = [house.id * 10_000_000]

    def nid():
        aid[0] += 1
        return aid[0]

    books: dict[int, list] = {}
    for item_id, _n, _q, base, rate, kind in ITEMS:
        books[item_id] = []
    gear_books: dict[int, list] = {g[0]: [] for g in GEAR}
    start = end - timedelta(hours=hours - 1)
    for h in range(hours):
        t = start + timedelta(hours=h)
        listed = []
        for item_id, _n, _q, base, rate, kind in ITEMS:
            b = base
            if kind == "crash" and h >= hours - 40:
                b = 40   # the herb crash: price falls from ~1s40 to ~40c
            book = books[item_id]
            # new posts
            for _ in range(R.randint(2, 5) if kind != "thin" else R.randint(0, 1)):
                price = max(1, int(b * R.uniform(0.92, 1.35) * scale))
                qty = R.choice((5, 10, 20, 20, 40, 100)) if kind != "thin" else R.choice((1, 2, 3))
                book.append([nid(), qty, price, h + R.choice((12, 24, 48))])
            # a cheap dump in the last hours that nobody bought yet (flip material)
            if kind == "c" and h >= hours - 4 and R.random() < 0.35:
                book.append([nid(), max(5, int(rate * R.uniform(1.5, 4))), max(1, int(b * R.uniform(0.40, 0.6) * scale)), h + 24, 1])
            # sales: cheapest first, about `rate` units an hour (fewer after the crash)
            want = rate * R.uniform(0.6, 1.4) * (0.25 if kind == "crash" and h >= hours - 40 else 1)
            book.sort(key=lambda x: x[2])
            sold = 0.0
            keep = []
            for a in book:
                if sold < want and a[2] <= b * 1.15 * scale and len(a) < 5:
                    sold += a[1]
                    continue
                if a[3] <= h:
                    continue   # expired
                keep.append(a)
            books[item_id] = keep
            for a in keep:
                left = a[3] - h
                tl = "SHORT" if left < 2 else "MEDIUM" if left < 12 else "LONG" if left < 24 else "VERY_LONG"
                listed.append({"id": a[0], "item": {"id": item_id}, "quantity": a[1],
                               "unit_price": a[2], "time_left": tl})
        for item_id, _n, _q, base, rate in GEAR:
            book = gear_books[item_id]
            if R.random() < 0.5:
                book.append([nid(), 1, int(base * R.uniform(0.85, 1.5) * scale), h + 48])
            book.sort(key=lambda x: x[2])
            if book and R.random() < rate * 4:
                book.pop(0)
            book[:] = [a for a in book if a[3] > h]
            for a in book:
                listed.append({"id": a[0], "item": {"id": item_id}, "quantity": 1,
                               "buyout": a[2], "time_left": "VERY_LONG"})
        db.record("eu", house, listed, t, f"lm{house.id}-{h}")


def main(out: Path, hours: int = 120, end_minutes_ago: int = 12) -> None:
    out.mkdir(parents=True, exist_ok=True)
    path = out / "history.db"
    for f in out.glob("*.db*"):
        f.unlink()
    db = HistoryDB(path)
    end = datetime.now(timezone.utc).replace(second=0, microsecond=0) - timedelta(minutes=end_minutes_ago)
    t0 = time.time()
    simulate(db, HORDE, hours, end, 1.0)
    simulate(db, ALLI, hours, end, 1.08)
    db.save_items([(i, n, q) for i, n, q, *_ in ITEMS] + [(i, n, q) for i, n, q, *_ in GEAR], end)
    db.refresh_latest_totals()
    db.unify_factions()
    print("recorded", round(time.time() - t0, 1), "s")
    db.compute_kpis()
    print("kpis", round(time.time() - t0, 1), "s")
    own(db, end)
    db.close()


def own(db: HistoryDB, end: datetime) -> None:
    """The player's own fictitious data: bags, sales mails, purchases, watchlist, lists."""
    c = db.conn
    now = int(end.timestamp())
    day = 86400
    inv = [(2449, "Earthroot", 4302 - 4100), (3818, "Fadeleaf", 60), (4306, "Silk Cloth", 240),
           (14047, "Runecloth", 380), (10940, "Strange Dust", 85), (3928, "Superior Healing Potion", 40),
           (15248, "Gleaming Claymore", 1), (12359, "Thorium Bar", 25), (11083, "Soul Dust", 12)]
    for item, name, n in inv:
        c.execute("INSERT INTO my_inventory (region, character, market, item_id, suffix, name, location,"
                  " count, updated_at) VALUES ('eu', 'Zuljin', 'pve_horde', ?, '', ?, 'bags', ?, ?)",
                  (item, name, n, now - 1800))
    sales = [(2450, 40, 6100), (4306, 100, 13100), (14047, 60, 29800), (3928, 20, 19000),
             (2772, 80, 47500), (10940, 40, 6900), (765, 200, 8600), (3818, 20, 11600),
             (9888, 1, 340000), (2449, 200, 8800), (13446, 10, 29000), (12359, 10, 32000)]
    k = 0
    for d in range(10):
        for item, qty, net in R.sample(sales, 5):
            k += 1
            outcome = "sold" if R.random() < 0.8 else "expired"
            c.execute("INSERT INTO my_auction_results (region, character, mail_key, received_at, outcome,"
                      " item_id, quantity, net, deposit, imported_at) VALUES ('eu', 'Zuljin', ?, ?, ?, ?, ?, ?, ?, ?)",
                      (f"k{k}", now - d * day - R.randint(0, 80000), outcome, item, qty,
                       net if outcome == "sold" else 0, R.randint(20, 400), now))
    c.commit()
    store = WatchlistStore(db.path if hasattr(db, "path") else Path(c.execute("PRAGMA database_list").fetchone()[2]))
    store.add_buy("eu", "pve_horde", 2449, "", 4302, 37, bought_at=now - 2 * day)
    store.add_buy("eu", "pve_horde", 3818, "", 60, 520, bought_at=now - 3 * day)
    store.add_buy("eu", "pve_horde", 4306, "", 300, 118, bought_at=now - 4 * day)
    store.add_buy("eu", "pve_horde", 15248, "", 1, 98000, bought_at=now - 6 * day)
    store.add_buy("eu", "pve_horde", 2772, "", 400, 30, paper=True, target_price=60, bought_at=now - 2 * day)
    for item, price in ((3357, 450), (14344, 18000), (8836, 900)):
        try:
            store.watch(item, "", price)  # signature may differ; best effort
        except Exception:
            pass
    try:
        store.add_shopping("eu", "pve_horde", 3821, "", 700, 100, 980)
    except Exception as exc:
        print("shopping", exc)
    try:
        store.add_to_sell_queue("eu", "pve_horde", 4306, "", None, 165)
        store.add_to_sell_queue("eu", "pve_horde", 2449, "", None, 145)
    except Exception as exc:
        print("queue", exc)


if __name__ == "__main__":
    main(Path(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 120)
