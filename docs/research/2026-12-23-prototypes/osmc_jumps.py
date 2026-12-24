"""Check C of ../2026-12-23-new-sources-tests.md: position jumps of ocean platforms (osmc/<box>.csv)."""
import csv,collections,datetime as dt,math,json,re,glob
def km(a,b,c,d):
    a,b,c,d=map(math.radians,(a,b,c,d)); h=math.sin((c-a)/2)**2+math.cos(a)*math.cos(c)*math.sin((d-b)/2)**2; return 12742*math.asin(min(1,h**.5))
MASK=re.compile(r'^(SHIP|MASKSTID|MASK.*|PLAT|UNKNOWN|BUOY|RIGG?|NAN|0+|TEST)?$',re.I)
R={}; J=[]
for n in 'black med baltic arab red barents okh andaman natl useast'.split():
    P=collections.defaultdict(set); typ={}; rows=list(csv.reader(open(f'osmc/{n}.csv',encoding='utf-8',errors='replace')))[2:]; masked=0
    for r in rows:
        if len(r)<5: continue
        if MASK.match(r[0].strip()): masked+=1; continue
        P[r[0]].add((r[2],float(r[3]),float(r[4]))); typ[r[0]]=r[1]
    pairs=0; js=[]; days=collections.defaultdict(set)
    for p,s in P.items():
        s=sorted(s)
        for x in s: days[p].add(x[0][:10])
        for a,b in zip(s,s[1:]):
            h=(dt.datetime.fromisoformat(b[0][:19])-dt.datetime.fromisoformat(a[0][:19])).total_seconds()/3600
            if h>6: continue
            pairs+=1; d=km(a[1],a[2],b[1],b[2])
            if d>=20 and (h==0 or d/h/1.852>60): js.append((n,p,typ[p],a,b,round(d),round(h,2)))
    mob=[p for p in P if 'MOORED' not in typ[p] and 'SHORE' not in typ[p] and 'TIDE' not in typ[p] and 'TSUNAMI' not in typ[p]]
    alld=set().union(*[days[p] for p in mob]) if mob else set()
    R[n]=dict(rows=len(rows),masked=masked,platforms=len(P),mobile=len(mob),pairs=pairs,jumps=len(js),jump_platforms=len({j[1] for j in js}),days_with_mobile=len(alld),mobile_platform_days=sum(len(days[p]) for p in mob),types=dict(collections.Counter(typ[p] for p in mob)))
    J+=js; print(n,R[n])
json.dump(J,open('osmc/jumps.json','w'))
for j in J[:60]: print(j)
