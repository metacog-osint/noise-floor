"""Checks B1 to B4 of ../2026-12-23-new-sources-tests.md, from idx/ and the aircraft and Sentinel-6A tables."""
import sys,json,os,numpy as np,datetime as dt
import functools
print=functools.partial(print,flush=True)
ROOT=os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)),'..','..','..')); M=os.path.join(ROOT,'data'); sys.path.insert(0,os.path.join(ROOT,'tools'))
import cosmic2_rfi as C2,cygnss_rfi as C,cygnss_checks as K,s6_rfi as S6
C.AIRCRAFT_DIR=os.path.join(M,'pnt','daily'); S6.GRID_DIR=os.path.join(M,'s6rfi','grid')
R=2350.0
def grid(day):
    d8=day.replace('-',''); t=[];s=[];x=[];la=[];lo=[]
    for i,u in enumerate('ABC'):
        z=np.load(f'idx/{u}.{d8}.npz'); t.append(z['t'].astype(np.int64)); s.append(np.full(len(z['t']),i+1)); x.append(z['idx']);la.append(z['lat']);lo.append(z['lon'])
    b=C2.bins(np.concatenate(t),np.concatenate(s),np.zeros(sum(map(len,t)),int),-np.concatenate(x).astype(float),np.concatenate(la),np.concatenate(lo),thr=2.0)
    ids,ll,cen=C2.cells(2,max_lat=85.0); n,ss=C2.backproject(b['pos'],b['f'],cen,R); c=C2.corr_score(n,ss,b['f'])
    print(day,'bins',len(b['f']),'flagged',round(float(b['f'].mean()),4),'cells',int((n>=C2.MIN_VIS).sum()))
    return {i:dict(h3=i,lat=float(l[0]),lon=float(l[1]),score=float(v),n=int(k)) for i,l,v,k in zip(ids,ll,c,n) if k>=C2.MIN_VIS}
G={d:grid(d) for d in ['2026-12-08','2026-12-12','2026-12-10','2026-12-14','2026-12-16','2026-12-18','2026-12-20']}
rd=lambda d,*a,**k:G.get(d)
def rank(x):
    _,iv,ct=np.unique(x,return_inverse=True,return_counts=True); return (np.cumsum(ct)-(ct-1)/2)[iv]
def rho(a,b): return float(np.corrcoef(rank(np.array(a)),rank(np.array(b)))[0,1])
def rep(days,T=None):
    P=C2.pairs_for(days,2,R,False,rd); pr=[dict(day=p[5],h3=p[6],lat=p[3],lon=p[4],med_db=p[0],share=p[1]) for p in P]
    g=K.region_heldout(pr); cl=[p['med_db'] for p in pr if p['share']<C.CLEAN_SHARE]; ct=[r['score'] for d in days for r in G[d].values() if any(C.in_box(r['lat'],r['lon'],b) for b in C.BOXES['control'].values())]
    ag=[(r['score'],s[h]['score']) for d in days for s in [S6.read_grid(d) or {}] for h,r in G[d].items() if h in s]
    print(days,dict(pairs=len(pr),jam=g.get('jam'),clean=g.get('clean'),auc=g.get('pooled_auc'),min_region=g.get('min_judged_auc_without'),clean_p95=round(float(np.percentile(cl,95)),4),ctrl=len(ct),ctrl_at_T=None if T is None else round(float(np.mean(np.array(ct)>=T)),4),s6_rho=round(rho(*zip(*ag)),3) if ag else None,s6_n=len(ag)))
    for r in g.get('regions',[])[:12]: print('   ',r['jam'],r['days'],r['lat'],r['lon'],r['boxes'],'own',r['own_auc'],'without',r['auc_without'],r['judged'])
    return float(np.percentile(cl,95))
T=rep(['2026-12-08','2026-12-12']); test=['2026-12-10','2026-12-14','2026-12-16','2026-12-18','2026-12-20']; rep(test,T); print('T',T)
for n,la,lo in(('Angarsk',52.7,102.3),('Ulan-Ude',51.8,106.5),('S of Atyrau',45,51.5),('Yangon sea',15.3,96.6),('Minsk',53.7,29.1),('Tbilisi',42.5,44.3),('NW of Kirov',60.2,45.3),('Addis',9,38.7),('Khartoum',15.6,32.5),('Tripoli',32.5,13.5),('Bamako',14,-6),('Sanaa',15.4,44.2),('Kabul',34.5,69.2),('Pyongyang',39,125.8),('Barents',72,38),('Okhotsk',54,150)):
    import h3; h=h3.latlng_to_cell(la,lo,2); v=[G[d][h]['score'] for d in test if h in G[d]]; s=[x[h]['score'] for d in test for x in [S6.read_grid(d) or {}] if h in x]
    print(n,'days>=T',sum(x>=T for x in v),'of',len(v),'median',round(float(np.median(v)),3) if v else None,'| S6 days>=0.2409',sum(x>=.2409 for x in s),'of',len(s))
