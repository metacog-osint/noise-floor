"""What the Swarm map flags on the 21 held-out days: docs/validation/swarm.md section 5. Run from the repository root.

Written after the results were seen, so nothing here is a check. SWARM_DATA holds idx/, grid/ and ref/, as for
tools/swarm_checks.py. Part 1 prints what was flagged; part 2 the raw drop over single places.
"""
import sys,os; sys.path.insert(0,os.path.join(os.getcwd(),"tools"))
import numpy as np, collections, swarm_checks as W, swarm_rfi as S, cygnss_rfi as C, cygnss_checks as K, cosmic2_rfi as C2
C.AIRCRAFT_DIR=os.path.join(S.DATA,"ref","aircraft"); T=W.THRESHOLD; D=W.HELDOUT
G={d:S.read_grid(d) for d in D}
P=W.pairs(G,D); jam=[p for p in P if p["share"]>=10]; clean=[p for p in P if p["share"]<2]
lab=K.single_linkage([p["lat"] for p in jam],[p["lon"] for p in jam],1000.)
for k in range(lab.max()+1):
    m=[p for p,l in zip(jam,lab) if l==k]; v=[p["med_db"] for p in m]
    print("region",len(m),round(np.mean([p["lat"] for p in m]),1),round(np.mean([p["lon"] for p in m]),1),"flagged",round(np.mean(np.array(v)>=T),3),"median",round(np.median(v),3),"max",round(max(v),3))
cnt=collections.Counter(h for d in D for h,r in G[d].items() if r["score"]>=T); ll={h:(r["lat"],r["lon"]) for r in G[D[0]].values() for h in [r["h3"]]}
f=[(ll[h][0],ll[h][1],n) for h,n in cnt.items()]
print("cells ever flagged",len(f),"every day",sum(n==21 for *_,n in f),"18+",sum(n>=18 for *_,n in f),"per day",[sum(r["score"]>=T for r in G[d].values()) for d in D])
la=[x[0] for x in f]; lo=[x[1] for x in f]; print("extent lat",round(min(la)),round(max(la)),"lon",round(min(lo)),round(max(lo)))
l2=K.single_linkage(la,lo,500.); print("clusters of ever-flagged cells",collections.Counter(l2.tolist()))
# constant-map benchmark: each cell's mean score over the OTHER 20 days
S0={h:np.array([G[d][h]["score"] for d in D if h in G[d]]) for h in ll}
ix={d:i for i,d in enumerate(D)}
loo=lambda p:(S0[p["h3"]].sum()-p["med_db"])/(len(S0[p["h3"]])-1)
print("AUC same day",W.auc([p["med_db"] for p in jam],[p["med_db"] for p in clean]),"AUC mean of other days",W.auc([loo(p) for p in jam],[loo(p) for p in clean]))
# within-cell: jammed vs not-jammed days of the same cell
by=collections.defaultdict(lambda:([],[]))
for p in P:
    if p["share"]>=10: by[p["h3"]][0].append(p["med_db"])
    elif p["share"]<2: by[p["h3"]][1].append(p["med_db"])
dd=[(np.mean(a)-np.mean(b),len(a),len(b)) for a,b in by.values() if len(a)>=2 and len(b)>=2]
print("cells with both kinds of day",len(dd),"mean score difference",round(np.mean([x[0] for x in dd]),3) if dd else None,"positive",sum(x[0]>0 for x in dd))
out=[p for p in P if not (30<=p["lat"]<=72 and 5<=p["lon"]<=75)]
a=[p["med_db"] for p in out if p["share"]>=10]; b=[p["med_db"] for p in out if p["share"]<2]; print("outside 30-72N 5-75E: jam",len(a),"auc",W.auc(a,b),"flagged",round(np.mean(np.array(a)>=T),3))

# ---------------------------------------------------------------- part 2: the raw index over single places
D=W.HELDOUT; E=[S.read_idx(d) for d in D]
U=[C2.unit_ll(e["lat"],e["lon"]) for e in E]
PL={"Gulf (24N 56E)":(24,56),"Myanmar (16N 96E)":(16.3,96.2),"Kursk (51N 36E)":(51,36),"Atyrau":(45,51.5),"Kabul":(34.5,69.2),"Angarsk":(52.7,102.3),"Khartoum":(15.6,32.5),"Pakistan border":(30.3,74),"Tripoli":(32.5,13.5),"control Pacific 24N":(24,-150),"control Atlantic 16N":(16,-40),"control Canada 52N":(52,-100),"control Pacific 51N":(51,-160),"control Pacific 0":(0,-150)}
sp=[i for i,d in enumerate(D) if d in W.SPRING]
for n,(a,b) in PL.items():
    c=C2.unit_ll(a,b); r=[]
    for km in (600,1200,2350):
        m=[u@c>np.cos(km/6371.) for u in U]; v=np.concatenate([e["idx"][k] for e,k in zip(E,m)])
        r.append("%d km: down %.4f mean %+.2f"%(km,np.mean(v<=-2),v.mean()))
    m=[u@c>np.cos(1200/6371.) for u in U]; dv=[np.mean(e["idx"][k]<=-2) for e,k in zip(E,m)]
    print(f"{n:22s}"," | ".join(r),"| days with any down <1200km",sum(x>0 for x in dv),"| spring",round(np.mean([dv[i] for i in sp]),4),"other",round(np.mean([x for i,x in enumerate(dv) if i not in sp]),4))
