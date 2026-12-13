import sys, sqlite3
sys.path.insert(0, "/home/user/auction-forever/downloader")
from auction_forever import checks
# 20 'sold' guesses all truly sold, 10 'unknown' guesses (8 truly sold), 22 expired->expired
rows = [(i, "sold", "sold", "") for i in range(20)] + \
       [(100+i, "sold" if i < 8 else "expired", "unknown", None) for i in range(10)] + \
       [(200+i, "expired", "expired", None) for i in range(22)]
checks._post_rows = lambda *a, **k: rows
conn = sqlite3.connect(":memory:")
print("factor", checks.sale_check(conn, "eu", "pve_horde", (1,), 0))
print("app effective sold if unknown p~0.6:", 20 + 10*0.6, "-> unbiased factor", 28/(20+6))
