import sys, math, random, statistics
sys.path.insert(0, "/home/user/auction-forever/downloader")
from auction_forever import flipping as fl
random.seed(3)
for step,n in ((24,30),(24,14),(1,720)):
    r=[]
    for _ in range(500):
        ys=[math.exp(random.gauss(0,0.1)) for _ in range(n)]
        f=fl.fair_value(list(enumerate(ys)),step)
        r.append(f.sigma/0.1)
    print(step,n,"median sigma_hat/sigma_true=",round(statistics.median(r),3))
