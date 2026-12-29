"""Checks A1 to A3 of ../2026-12-23-new-sources-tests.md, from hours.json and the station lists."""
import json,collections,datetime as dt,numpy as np,h3,math,csv,sys
rng=np.random.default_rng(20261223)
H=json.load(open('hours.json')); pos={}
for f in('../probe/eida/3.txt','../probe/eida/1.txt','../probe/eida/11.txt','../probe/allsoh.txt'):
    for l in open(f,encoding='utf-8'):
        p=l.split('|')
        if len(p)>5 and not l.startswith('#'): pos[f'{p[0]}.{p[1]}']=(float(p[4]),float(p[5]))
D=collections.defaultdict(lambda:[0,0,0.0]); rate={}
for k,ch,u,n,l,s,r in H:
    if ch!='LCQ' or not 0<=u<720: continue
    rate[k]=r; o=D[k,u//24]; o[0]+=n;o[1]+=l;o[2]+=s
days=[(dt.date(2026,11,22)+dt.timedelta(i)).isoformat() for i in range(30)]
def km(a,b,c,d):
    a,b,c,d=map(np.radians,(a,b,c,d)); h=np.sin((c-a)/2)**2+np.cos(a)*np.cos(c)*np.sin((d-b)/2)**2; return 12742*np.arcsin(np.sqrt(h))
ref={}; stas=sorted({k for k,_ in D})
for i,d in enumerate(days):
    m=json.load(open(f'../ref/{d}.map.json')); c=m['cells']; ll=np.array([h3.cell_to_latlng(x[0]) for x in c]); a=np.array([x[1] for x in c]); b=np.array([x[2] for x in c])
    for s in stas:
        w=km(pos[s][0],pos[s][1],ll[:,0],ll[:,1])<=100; ref[s,i]=(int(a[w].sum()),int(b[w].sum()))
rows=[]
for (s,i),(n,l,t) in sorted(D.items()):
    exp=86400*rate[s]
    if n<exp/2: continue
    A,B=ref[s,i]; sh=100*B/A if A else None
    cls='none' if A<20 else 'jam' if sh>=10 else 'clean' if sh<=1 else 'mid'
    rows.append(dict(s=s,i=i,lost=l/n,mins=1440*l/n,mean=t/n,A=A,sh=sh,cls=cls))
def auc(j,c):
    x=np.r_[j,c]; _,iv,ct=np.unique(x,return_inverse=True,return_counts=True); r=(np.cumsum(ct)-(ct-1)/2)[iv]; return (r[:len(j)].sum()-len(j)*(len(j)+1)/2)/(len(j)*len(c))
print('station-days',len(rows),collections.Counter(r['cls'] for r in rows))
J=[r['lost'] for r in rows if r['cls']=='jam']; C=[r['lost'] for r in rows if r['cls']=='clean']
print('A1 AUC',round(auc(J,C),3),'mean lost jam/clean',np.mean(J),np.mean(C),'lost-lock days',np.mean(np.array(J)*1440>=30),np.mean(np.array(C)*1440>=30))
by=collections.defaultdict(dict)
for r in rows: by[r['s']][r['i']]=r
def stat(sh):
    o=[]
    for s in W:
        L={i:by[s][i]['lost'] for i in by[s]}
        j=[L[(i+sh)%30] for i in by[s] if by[s][i]['cls']=='jam' and (i+sh)%30 in L]; c=[L[(i+sh)%30] for i in by[s] if by[s][i]['cls']=='clean' and (i+sh)%30 in L]
        if j and c: o.append(np.mean(j)-np.mean(c))
    return np.mean(o)
W=[s for s in by if sum(r['cls']=='jam' for r in by[s].values())>=5 and sum(r['cls']=='clean' for r in by[s].values())>=5]
if W:
    o=stat(0); sims=[stat(k) for k in range(1,30)]; print('A2 stations',len(W),W,'diff',o,'p (29 distinct shifts)',(1+sum(x>=o for x in sims))/30)
Q=[s for s in by if len(by[s])>=10 and all(r['cls']=='clean' for r in by[s].values())]
q=[r['mins']>=30 for s in Q for r in by[s].values()]; print('A3 quiet stations',len(Q),'days',len(q),'lost-lock share',np.mean(q))
print('\nstation lat lon days | n jam mid clean none | median severe% | days>=30min lost | mean lost% | mean LCQ')
for s in sorted(by,key=lambda s:-np.mean([r['lost'] for r in by[s].values()])):
    R=list(by[s].values()); c=collections.Counter(r['cls'] for r in R); sh=[r['sh'] for r in R if r['sh'] is not None and r['A']>=20]
    print(s,*[round(x,2) for x in pos[s]],len(R),'|',c['jam'],c['mid'],c['clean'],c['none'],'|',round(np.median(sh),1) if sh else '-','|',sum(r['mins']>=30 for r in R),'|',round(100*np.mean([r['lost'] for r in R]),1),'|',round(np.mean([r['mean'] for r in R]),1))
json.dump(rows,open('rows.json','w'))
