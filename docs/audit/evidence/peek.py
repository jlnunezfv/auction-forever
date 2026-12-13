import random, math
random.seed(3)
def sim(looks, per_look, R=20000, need_hold=False):
    hit=0
    for _ in range(R):
        a=b=na=nb=0; crossed=False; signs=[]
        for k in range(looks):
            for _ in range(per_look):
                a+=random.random()<0.6; na+=1
                b+=random.random()<0.6; nb+=1
            pa,pb=a/na,b/nb
            m=math.sqrt(pa*(1-pa)/na+pb*(1-pb)/nb) or 1
            z=(pb-pa)/m
            if abs(z)>=2: crossed=True
            signs.append(z)
        if need_hold:
            # "same sign the whole test" and final |z|>=2
            if abs(signs[-1])>=2 and (all(s>0 for s in signs) or all(s<0 for s in signs)): hit+=1
        elif crossed: hit+=1
    return hit/R
print("single final look n=70/arm:", sim(1,70))
print("14 daily looks, 5 posts/arm/day, any |z|>=2:", sim(14,5))
print("14 daily looks, final|z|>=2 and same sign all along:", sim(14,5,need_hold=True))
def power(looks, per_look, pa_, pb_, R=8000, hold=True):
    hit=0
    for _ in range(R):
        a=b=na=nb=0; zs=[]
        for k in range(looks):
            for _ in range(per_look):
                a+=random.random()<pa_; na+=1
                b+=random.random()<pb_; nb+=1
            pa,pb=a/na,b/nb
            m=math.sqrt(pa*(1-pa)/na+pb*(1-pb)/nb) or 1
            zs.append((pb-pa)/m)
        ok = zs[-1]>=2 and (all(z>0 for z in zs) if hold else True)
        hit+=ok
    return hit/R
for per in (2,5,10,25):
    print(f"n/arm={14*per}: power 60vs70 final-only {power(14,per,.6,.7,hold=False):.2f}, hold-rule {power(14,per,.6,.7):.2f}")
