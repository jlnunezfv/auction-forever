import sys, math, random
sys.path.insert(0, "/home/user/auction-forever/downloader")
from auction_forever import flipping as fl
random.seed(1)
def run(kind, n=24*30, reps=200):
    hls=[]; zs=[]
    for _ in range(reps):
        y=0.0; ys=[]
        for t in range(n):
            if kind=="rw": y += random.gauss(0,0.03)
            ys.append(math.exp(y + random.gauss(0,0.05)))
        f = fl.fair_value(list(enumerate(ys)), 1.0)
        hls.append(f.half_life_h)
    hls=sorted(hls)
    return hls[len(hls)//2], sum(1 for h in hls if h<=fl.MAX_HALF_LIFE_H)/len(hls)
print("pure noise around const: median HL, share passing", run("const"))
print("random walk + noise:     median HL, share passing", run("rw"))
