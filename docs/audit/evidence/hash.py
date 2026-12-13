import zlib, time, math
began=1797120000  # arbitrary start ~2026-12-13
ids=range(1,40001)
def ab(i,at):
    week=time.strftime("%G-W%V", time.gmtime(at)); return zlib.crc32(f"{i}:{week}".encode())/2**32<0.20
def rold(i,s,b): return zlib.crc32(f"{i}:{s}:{b}".encode())/2**32<0.5
for b in (began, began+3600*7, 1797000000):
  for wk in (b, b+7*86400):
    n11=n10=n01=n00=0
    for i in ids:
        a=ab(i,wk); r=rold(i,"",b)
        if a and r:n11+=1
        elif a:n10+=1
        elif r:n01+=1
        else:n00+=1
    N=n11+n10+n01+n00
    pa=(n11+n10)/N; pr=(n11+n01)/N
    phi=(n11*n00-n10*n01)/math.sqrt((n11+n10)*(n01+n00)*(n11+n01)*(n10+n00))
    print(b,wk,"B share",round(pa,4),"old share",round(pr,4),"P(B|old)",round(n11/(n11+n01),4),"P(B|new)",round(n10/(n10+n00),4),"phi",round(phi,4))
# balance by item id ranges (contiguous ids)
b=began
for lo in range(1,40001,5000):
    s=sum(rold(i,"",b) for i in range(lo,lo+5000))/5000
    print(lo,round(s,3))
