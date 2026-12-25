"""A FICTITIOUS Auction Forever database, for UI captures (tools/ui_matrix.py).

EVERY NUMBER, NAME AND AUCTION HERE IS INVENTED. Nothing comes from a real
account, a real auction house or the Battle.net API, and nothing of a real
installation is read or written: the database goes to the folder given.

Deterministic: a fixed random seed, and every time is relative to `end` (the
newest scan). By default `end` is a fixed clock (FIXED_END); ui_matrix.py
passes the current hour instead, so that the app (which compares the data
with the wall clock) shows the data as fresh. Same `end` = same database.
A few list entries are stamped by the app's own store with the wall clock.

    python tools/ui_fake_data.py <out_dir> [hours]
"""
from __future__ import annotations

import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE.parent) not in sys.path:   # run as a script from anywhere
    sys.path.insert(0, str(HERE.parent))

from auction_forever import dbfiles  # noqa: E402
from auction_forever.downloader import House  # noqa: E402
from auction_forever.history import HistoryDB  # noqa: E402
from auction_forever.market import WatchlistStore  # noqa: E402

SEED = 20261220
FIXED_END = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)
REGION = "eu"
MARKET = "pve_horde"
CHARACTER = "Fictitious-Character"
HORDE = House(114, "Horde Auction House", "horde", 2)
ALLIANCE = House(110, "Alliance Auction House", "alliance", 2)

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
GEAR = [  # single items with a buyout: (item_id, name, quality, base price, sales per hour)
    (15248, "Gleaming Claymore", "UNCOMMON", 145000, 0.15),
    (9888, "Black Lion's Rod", "RARE", 380000, 0.06),
    (15233, "Savage Axe", "UNCOMMON", 52000, 0.2),
]

NAMES = {i[0]: i[1] for i in ITEMS + GEAR}


def _simulate(rng: random.Random, db: HistoryDB, house: House, hours: int, end: datetime,
              scale: float) -> None:
    """Invented hourly scans of one auction house: posts, sales, expiries."""
    next_id = [house.id * 10_000_000]

    def new_id() -> int:
        next_id[0] += 1
        return next_id[0]

    books: dict[int, list] = {item[0]: [] for item in ITEMS}
    gear_books: dict[int, list] = {g[0]: [] for g in GEAR}
    start = end - timedelta(hours=hours - 1)
    for h in range(hours):
        listed = []
        for item_id, _n, _q, base, rate, kind in ITEMS:
            price_now = 40 if kind == "crash" and h >= hours - 40 else base  # an invented crash
            book = books[item_id]
            for _ in range(rng.randint(2, 5) if kind != "thin" else rng.randint(0, 1)):
                price = max(1, int(price_now * rng.uniform(0.92, 1.35) * scale))
                qty = rng.choice((5, 10, 20, 20, 40, 100)) if kind != "thin" else rng.choice((1, 2, 3))
                book.append([new_id(), qty, price, h + rng.choice((12, 24, 48))])
            # a cheap dump in the last hours nobody bought yet (flip material)
            if kind == "c" and h >= hours - 4 and rng.random() < 0.35:
                book.append([new_id(), max(5, int(rate * rng.uniform(1.5, 4))),
                             max(1, int(price_now * rng.uniform(0.40, 0.6) * scale)), h + 24, 1])
            want = rate * rng.uniform(0.6, 1.4) * (0.25 if kind == "crash" and h >= hours - 40 else 1)
            book.sort(key=lambda x: x[2])
            sold = 0.0
            keep = []
            for a in book:
                if sold < want and a[2] <= price_now * 1.15 * scale and len(a) < 5:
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
            if rng.random() < 0.5:
                book.append([new_id(), 1, int(base * rng.uniform(0.85, 1.5) * scale), h + 48])
            book.sort(key=lambda x: x[2])
            if book and rng.random() < rate * 4:
                book.pop(0)
            book[:] = [a for a in book if a[3] > h]
            for a in book:
                listed.append({"id": a[0], "item": {"id": item_id}, "quantity": 1,
                               "buyout": a[2], "time_left": "VERY_LONG"})
        db.record(REGION, house, listed, start + timedelta(hours=h), f"fake{house.id}-{h}")


def _own_data(rng: random.Random, db_path: Path, end: datetime) -> None:
    """The (fictitious) player's own data: bags, sale mails, purchases, lists."""
    now = int(end.timestamp())
    day = 86400
    bags = [(2449, "Earthroot", 202), (3818, "Fadeleaf", 60), (4306, "Silk Cloth", 240),
            (14047, "Runecloth", 380), (10940, "Strange Dust", 85),
            (3928, "Superior Healing Potion", 40), (15248, "Gleaming Claymore", 1),
            (12359, "Thorium Bar", 25), (11083, "Soul Dust", 12)]
    sales = [(2450, 40, 6100), (4306, 100, 13100), (14047, 60, 29800), (3928, 20, 19000),
             (2772, 80, 47500), (10940, 40, 6900), (765, 200, 8600), (3818, 20, 11600),
             (9888, 1, 340000), (2449, 200, 8800), (13446, 10, 29000), (12359, 10, 32000)]
    conn = dbfiles.connect(db_path)   # history.db with addon.db and stats.db attached
    try:
        with conn:
            for item, name, n in bags:
                conn.execute(
                    "INSERT INTO my_inventory (region, character, market, item_id, suffix, name,"
                    " location, count, updated_at) VALUES (?, ?, ?, ?, '', ?, 'bags', ?, ?)",
                    (REGION, CHARACTER, MARKET, item, name, n, now - 1800))
            k = 0
            for d in range(10):
                for item, qty, net in rng.sample(sales, 5):
                    k += 1
                    sold = rng.random() < 0.8
                    gross = round(net / 0.95) if sold else None   # the house keeps 5 %
                    conn.execute(
                        "INSERT INTO my_auction_results (region, character, mail_key, received_at,"
                        " outcome, item_id, item_name, quantity, unit_price, gross, cut, net,"
                        " deposit, imported_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (REGION, CHARACTER, f"fake{k}", now - d * day - rng.randint(0, 80000),
                         "sold" if sold else "expired", item, NAMES[item], qty,
                         gross // qty if gross else None, gross, gross - net if gross else None,
                         net if sold else 0, rng.randint(20, 400), now))
    finally:
        conn.close()
    store = WatchlistStore(db_path)
    store.add_buy(REGION, MARKET, 2449, "", 4302, 37, bought_at=now - 2 * day)
    store.add_buy(REGION, MARKET, 3818, "", 60, 520, bought_at=now - 3 * day)
    store.add_buy(REGION, MARKET, 4306, "", 300, 118, bought_at=now - 4 * day)
    store.add_buy(REGION, MARKET, 15248, "", 1, 98000, bought_at=now - 6 * day)
    store.add_buy(REGION, MARKET, 2772, "", 400, 30, paper=True, target_price=60,
                  bought_at=now - 2 * day)
    for item, price in ((3357, 450), (14344, 18000), (8836, 900)):
        store.set_alert(item, "", price, None)
    store.add_shopping(REGION, MARKET, 3821, "", 700, 100, 980)
    store.add_to_sell_queue(REGION, MARKET, 4306, "", None)
    store.add_to_sell_queue(REGION, MARKET, 2449, "", None)


def build(out: Path, hours: int = 120, end: datetime | None = None) -> Path:
    """Write the fictitious history.db (and its companion databases) into
    `out`, an empty or new folder. Returns the path of history.db."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    if any(out.glob("*.db*")):
        raise FileExistsError(f"{out} already holds a database: use an empty folder")
    end = (end or FIXED_END).astimezone(timezone.utc).replace(second=0, microsecond=0)
    rng = random.Random(SEED)
    path = out / "history.db"
    db = HistoryDB(path)
    try:
        _simulate(rng, db, HORDE, hours, end, 1.0)
        _simulate(rng, db, ALLIANCE, hours, end, 1.08)
        db.save_items([(i, n, q) for i, n, q, *_ in ITEMS] + [(i, n, q) for i, n, q, *_ in GEAR],
                      end)
        db.refresh_latest_totals()
        db.unify_factions()
        db.compute_kpis()
    finally:
        db.close()
    _own_data(rng, path, end)
    return path


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    print(build(Path(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 120))
