import sys
sys.path.insert(0, "/home/user/auction-forever/downloader")
from auction_forever import goldledger as g
H=3600
rows=[{"source":"login","at":0},{"source":"ah_buy","at":600},{"source":"logout","at":1800},  # /reload at 30 min
      {"source":"ah_sale","at":1900},{"source":"ah_buy","at":2*H},{"source":"ah_sale","at":3*H},{"source":"logout","at":3*H+60}]
print("hours counted:", g.sessions(rows,0,10*H), "real logged-in hours: ~3.0")
