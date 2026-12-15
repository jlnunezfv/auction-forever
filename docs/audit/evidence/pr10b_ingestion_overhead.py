"""PR 10B review §10: ingestion overhead and write-lock time of prevention.

Records the same synthetic pictures (N auctions, 1 % missed by each
picture and listed again in the next one, the A2-01 case) with
history.REAPPEAR_FIX off and on, in fresh databases, and reports the time
record() holds the write lock per picture (median and max).

    python docs/audit/evidence/pr10b_ingestion_overhead.py [auctions] [pictures]
"""

import json
import random
import statistics
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "downloader"))

from auction_forever import history  # noqa: E402
from auction_forever.downloader import House  # noqa: E402
from auction_forever.history import HistoryDB  # noqa: E402

T0 = datetime(2026, 11, 29, 10, 5, tzinfo=timezone.utc)


def pictures(n: int, count: int, seed: int = 7) -> list[list[dict]]:
    rnd = random.Random(seed)
    live = {i: (rnd.choice((2589, 2592, 4306, 2840, 2771)), rnd.randint(1, 200),
                rnd.randint(50, 5000)) for i in range(1, n + 1)}
    out = []
    for _ in range(count):
        pic = [{"id": i, "item": {"id": it}, "quantity": q, "time_left": "VERY_LONG",
                "unit_price": p} for i, (it, q, p) in live.items() if rnd.random() > 0.01]
        out.append(pic)
    return out


def run(on: bool, pics) -> list[float]:
    history.REAPPEAR_FIX = on
    house = House(114, "H", "horde", 2)
    with tempfile.TemporaryDirectory() as tmp:
        db = HistoryDB(Path(tmp) / "history.db")
        times = []
        for h, pic in enumerate(pics):
            t = time.perf_counter()
            assert db.record("eu", house, pic, T0 + timedelta(hours=h), f"lm{h}")
            times.append(time.perf_counter() - t)
        reopened = db.conn.execute("SELECT COUNT(*) FROM auction_reopenings").fetchone()[0]
        db.close()
    return times[1:], reopened  # the first picture has nothing to compare with


def main() -> None:
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 60000
    count = int(sys.argv[2]) if len(sys.argv) > 2 else 8
    pics = pictures(n, count)
    out = {"auctions": n, "pictures": count}
    for name, on in (("flag_off", False), ("flag_on", True)):
        times, reopened = run(on, pics)
        out[name] = {"median_s": round(statistics.median(times), 3),
                     "max_s": round(max(times), 3), "records": reopened}
    out["overhead_median"] = round(out["flag_on"]["median_s"] / out["flag_off"]["median_s"] - 1,
                                   3)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
