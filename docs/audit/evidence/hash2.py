import zlib
b=1797120000
def r(i,s=""): return zlib.crc32(f"{i}:{s}:{b}".encode())/2**32<0.5
seq=[r(i) for i in range(1,40001)]
print("first 40:", "".join("o" if x else "n" for x in seq[:40]))
same=sum(seq[i]==seq[i+1] for i in range(len(seq)-1))/(len(seq)-1)
print("P(same arm as next id):",same)
for d in range(10):
    xs=[seq[i-1] for i in range(1,40001) if i%10==d]
    print("last digit",d,round(sum(xs)/len(xs),3))
# by blocks of 100 ids: variance of share vs binomial
import statistics
sh=[sum(seq[k:k+100])/100 for k in range(0,40000,100)]
print("sd of share per 100-id block:",statistics.pstdev(sh),"binomial expects",(0.25/100)**.5)
# suffix variants of same item
sfx=["of the Bear","of the Eagle","of the Gorilla","of the Monkey","of the Tiger","of the Owl","of the Whale","of Fire Protection"]
same_item=[]
for i in range(1000,1400):
    arms=[r(i,s) for s in sfx]
    same_item.append(sum(arms)/len(arms))
print("mean share old across suffixes of same item:",statistics.mean(same_item),"sd",statistics.pstdev(same_item),"binom sd",(0.25/8)**.5)
