import sys, math, random
sys.path.insert(0, "/home/user/auction-forever/downloader")
from auction_forever import flipping as fl
random.seed(2)
def run(kind, step, n, sd_rw, sd_noise, reps=1000):
    hit=0; hlpass=0
    for _ in range(reps):
        y=0.0; ys=[]
        for t in range(n):
            if kind=="rw": y += random.gauss(0,sd_rw)
            ys.append(math.exp(y + random.gauss(0,sd_noise)))
        f = fl.fair_value(list(enumerate(ys[:-1])), step)
        if f is None: continue
        z = f.z(ys[-1])
        if z is not None and z <= -fl.Z_MIN: hit+=1
        if f.half_life_h is not None and f.half_life_h<=fl.MAX_HALF_LIFE_H: hlpass+=1
    return hit/reps, hlpass/reps
print("hourly const noise", run("const",1,720,0,0.05))
print("hourly RW sd.02/h", run("rw",1,720,0.02,0.05))
print("daily const", run("const",24,30,0,0.1))
print("daily RW sd .1/day", run("rw",24,30,0.1,0.05))
