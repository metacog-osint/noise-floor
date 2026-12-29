"""LCQ day table: net.sta, day, n samples, lost (<100), expected, longest run minutes, min value."""
import sys,glob,json,collections,datetime as dt; import mseed
import numpy as np
A=collections.defaultdict(lambda:[0,0,100,None]); H=collections.defaultdict(lambda:[0,0]); G=collections.defaultdict(list)
import concurrent.futures as cf
def one(f):
    A={};H={};G={}
    seen=set()
    for r in mseed.records(open(f,'rb').read()):
        k=f"{r['net']}.{r['sta']}"; key=(k,r['loc'],r['cha'],r['t'])
        if key in seen: continue
        seen.add(key)
        # one location code only: the first seen
        G.setdefault((k,r['cha']),r['loc'])
        if G[k,r['cha']]!=r['loc']: continue
        v=np.array(r['v'],float); s=(r['t']-dt.datetime(2026,11,22)).total_seconds()+np.arange(len(v))/r['rate']
        h=(s//3600).astype(int)
        for u in np.unique(h):
            m=h==u; x=v[m]; o=A.setdefault((k,r['cha'],int(u)),[0,0,0.0,r['rate']]); o[0]+=len(x); o[1]+=int((x<100).sum()); o[2]+=float(x.sum())
    return A
if __name__=='__main__':
    out={}
    with cf.ProcessPoolExecutor(6) as ex:
        for A in ex.map(one,sorted(glob.glob('pull/*.ms'))):
            for k,v in A.items():
                o=out.setdefault(k,[0,0,0.0,v[3]]); o[0]+=v[0];o[1]+=v[1];o[2]+=v[2]
    json.dump([[*k,*v] for k,v in out.items()],open('hours.json','w')); print(len(out),len({k[0] for k in out}))
