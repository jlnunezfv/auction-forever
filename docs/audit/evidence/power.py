import math, zlib, time, random
from statistics import NormalDist
N=NormalDist()
za=N.inv_cdf(0.975); zb=N.inv_cdf(0.80)
p1,p2=0.60,0.70
pbar=(p1+p2)/2
n=((za*math.sqrt(2*pbar*(1-pbar))+zb*math.sqrt(p1*(1-p1)+p2*(1-p2)))**2)/(p1-p2)**2
print("two-prop n/arm (pooled-var formula):", n)
n_unp=(za+zb)**2*(p1*(1-p1)+p2*(1-p2))/(p1-p2)**2
print("n/arm unpooled:", n_unp)
# arcsine
h=2*math.asin(math.sqrt(p2))-2*math.asin(math.sqrt(p1))
print("Cohen h n/arm:", ((za+zb)/h)**2)
# design effect: m posts per item cluster, ICC rho
for m in (2,3,5):
  for rho in (0.05,0.1,0.2):
    de=1+(m-1)*rho
    print(f"m={m} icc={rho} DE={de:.2f} n/arm={n*de:.0f}")
# what can 30 per arm detect?  MDE in sell rate at p=0.6, n=30
for nn in (30,60,100,150):
  se=math.sqrt(2*0.65*0.35/nn)
  print(nn,"MDE sell-rate diff (80%pow,a=.05):",(za+zb)*se)
# net gold per post: assumptions gear; materials
# gear: price ~ lognormal median 0.3g? use doc: 119 posts, 40% sold, 31.9 g gross, 10.1 g deposits lost.
gross_per_sale=31.9/(0.40*119)
dep_per_unsold=10.1/(0.60*119)
print("gear avg gross/sale g",gross_per_sale,"dep lost/unsold g",dep_per_unsold)
# simulate net per post: sold w.p. p: value ~ lognormal mean gross_per_sale, cv 1.5; unsold -> -dep (cv 0.5)
random.seed(1)
def sim_sd(p,mean_sale,cv_sale,dep,cv_dep,K=200000):
  s2=math.log(1+cv_sale**2); mu=math.log(mean_sale)-s2/2
  d2=math.log(1+cv_dep**2); mud=math.log(dep)-d2/2
  xs=[]
  for _ in range(K):
    if random.random()<p: xs.append(random.lognormvariate(mu,math.sqrt(s2)))
    else: xs.append(-random.lognormvariate(mud,math.sqrt(d2)))
  m=sum(xs)/K; v=sum((x-m)**2 for x in xs)/(K-1); return m,math.sqrt(v)
for cv in (1.0,1.5,2.0):
  m,sd=sim_sd(0.40,gross_per_sale,cv,dep_per_unsold,0.5)
  print(f"gear cv={cv}: mean net/post {m:.3f} g sd {sd:.3f} g")
  for nn in (30,60,100,200):
    mde=(za+zb)*sd*math.sqrt(2/nn)
    print(f"   n/arm={nn}: MDE net/post {mde:.3f} g ({mde/m*100:.0f}% of mean)")
  # n for detecting 20% relative improvement
  d=0.2*m
  print("   n/arm for +20% rel:", math.ceil(2*((za+zb)*sd/d)**2))
# materials: wall rule effect +3.5% gold/unit; net per post sd dominated by post size
# assume post value lognormal median 1g, sdlog 1.2 (posts vary 10x), sell 0.88
for sdlog in (0.8,1.2,1.6):
  mean=math.exp(sdlog**2/2)
  m,sd=sim_sd(0.88,mean,math.sqrt(math.exp(sdlog**2)-1),0.03,0.5)
  d=0.035*m
  print(f"materials sdlog={sdlog}: mean {m:.2f} sd {sd:.2f}; n/arm for +3.5%: {math.ceil(2*((za+zb)*sd/d)**2)}; MDE at n=100: {(za+zb)*sd*math.sqrt(2/100)/m*100:.0f}% of mean")
