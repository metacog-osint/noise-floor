"""Swarm GPS receiver files (day/, orb/, nav/ in the working folder) to one signal-strength index per epoch (idx/)."""
import sys,zipfile,datetime as dt,numpy as np,os,time
ROOT=os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)),'..','..','..')); sys.path.insert(0,os.path.join(ROOT,'tools'))
def members(p):
    z=zipfile.ZipFile(p); n=[i.filename for i in z.infolist() if not i.filename.upper().endswith('.HDR')][0]; return z.read(n).decode('latin1').splitlines()
def orbit(p):
    T=[]; X=[]; t=None
    for l in members(p):
        if l[:1]=='*':
            v=l[1:].split(); t=(dt.datetime(int(v[0]),int(v[1]),int(v[2]),int(v[3]),int(v[4]))-dt.datetime(1970,1,1)).total_seconds()+float(v[5])
        elif l[:1]=='P' and t is not None: X.append([float(x) for x in l[4:46].split()[:3]]); T.append(t)
    return np.array(T),np.array(X)*1000
def rinex(p,step=5):
    t=None; T=[];S=[];V=[];hdr=True; types=[]; keep=False
    for l in members(p):
        if hdr:
            if 'SYS / # / OBS TYPES' in l and l[0]=='G': types=l[6:60].split()
            if 'END OF HEADER' in l: hdr=False; k=types.index('S1C')
            continue
        if l[0]=='>':
            v=l[1:].split(); s=round(float(v[5])); t=(dt.datetime(int(v[0]),int(v[1]),int(v[2]),int(v[3]),int(v[4]))-dt.datetime(1970,1,1)).total_seconds()+float(v[5]); keep=round(t)%step==0
        elif keep and l[0]=='G':
            x=l[3+16*k:3+16*k+14].strip()
            if x:
                x=float(x)
                if x>0: T.append(t);S.append(l[:3]);V.append(x)
    return np.array(T),np.array(S),np.array(V)
def run(a):
    sat,day=a; import sentinel_gnss as G, station_cn0 as SC, rx_rfi as R, gzip, glob
    d=dt.date(int(day[:4]),int(day[4:6]),int(day[6:]))
    nav=glob.glob(f'nav/*{d.year}{d.timetuple().tm_yday:03d}*')[0]; eph=SC.parse_nav(gzip.open(nav,'rt',encoding='latin-1').read())
    t,s,v=rinex(f'day/{sat}.{day}.zip'); ot,ox=orbit(f'orb/{sat}.{day}.zip')
    P=np.stack([np.interp(t,ot,ox[:,i]) for i in range(3)],1); P[(t<ot[0])|(t>ot[-1])]=np.nan
    gps=t-315964800.0   # RINEX and SP3 times are GPS time; seconds since the GPS epoch
    g=G.gnss_positions(eph,s,gps); up=P/np.linalg.norm(P,axis=1,keepdims=True); los=g-P; r=np.linalg.norm(los,axis=1,keepdims=True); el=np.degrees(np.arcsin(np.clip((los/r*up).sum(1),-1,1)))
    ep=R.epoch_index(t,np.full(len(t),sat),s,el,v,drop_db=2.0)
    ix=np.searchsorted(t,ep['t']); p=P[ix]; lat=np.degrees(np.arctan2(p[:,2],np.hypot(p[:,0],p[:,1]))); lon=np.degrees(np.arctan2(p[:,1],p[:,0]))
    ok=np.isfinite(lat)
    np.savez(f'idx/{sat}.{day}.npz',t=ep['t'][ok],idx=ep['idx'][ok],n=ep['n'][ok],lat=lat[ok],lon=lon[ok])
    return sat,day,len(t),len(ep['t']),'el range',round(float(np.nanmin(el)),1),round(float(np.nanmax(el)),1),'nan el',round(float(np.isnan(el).mean()),3),'median idx',round(float(np.median(ep['idx'])),2),'share<=-2',round(float(np.mean(ep['idx']<=-2)),4),'alt km',round(float(np.nanmedian(np.linalg.norm(P,axis=1)))/1000-6371)
if __name__=='__main__':
    os.makedirs('idx',exist_ok=True); import concurrent.futures as cf
    J=[(s,d) for d in ('20261208','20261210','20261212','20261214','20261216','20261218','20261220') for s in 'ABC']
    with cf.ProcessPoolExecutor(7) as x:
        for r in x.map(run,J): print(*r,flush=True)
