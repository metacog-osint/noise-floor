"""Small miniSEED 2 reader (INT16/INT32/FLOAT32/Steim1/Steim2)."""
import struct, datetime as dt
def _steim(b, n, ver, be):
    e='>' if be else '<'; diffs=[]; x0=xn=None
    for f in range(len(b)//64):
        w=struct.unpack(e+'16I', b[f*64:f*64+64]); c=w[0]
        for i in range(1,16):
            k=(c>>(30-2*i))&3; v=w[i]
            if f==0 and i in(1,2):
                s=v-(1<<32) if v>>31 else v
                if i==1:x0=s
                else:xn=s
                continue
            if k==0: continue
            def sp(bits,cnt,v=v):
                for j in range(cnt-1,-1,-1):
                    t=(v>>(bits*j))&((1<<bits)-1); diffs.append(t-(1<<bits) if t>>(bits-1) else t)
            if k==1: sp(8,4)
            elif ver==1: sp(16,2) if k==2 else sp(32,1)
            else:
                d=v>>30
                if k==2: sp(*{1:(30,1),2:(15,2),3:(10,3)}[d])
                else: sp(*{0:(6,5),1:(5,6),2:(4,7)}[d])
    out=[x0]
    for d in diffs[1:n]: out.append(out[-1]+d)
    return out[:n], xn
def records(b):
    p=0
    while p+48<=len(b):
        h=b[p:p+48]; sta,loc,cha,net=(h[a:z].decode().strip() for a,z in((8,13),(13,15),(15,18),(18,20)))
        be=1900<=struct.unpack('>H',h[20:22])[0]<=2100; e='>' if be else '<'
        y,d,H,M,Sx,_,f=struct.unpack(e+'HHBBBBH',h[20:30]); n,fac,mul=struct.unpack(e+'Hhh',h[30:36]); nb,corr,do,bo=struct.unpack(e+'BiHH',h[39:48])
        q=bo; enc=None; ln=512; tq=None
        while q:
            t,nx=struct.unpack(e+'HH',b[p+q:p+q+4])
            if t==1000: enc,order,l2=b[p+q+4],b[p+q+5],b[p+q+6]; ln=1<<l2
            if t==1001: tq=b[p+q+4]
            q=nx
        r=(fac if fac>0 else -1/fac if fac else 0)*(mul if mul>0 else -1/mul if mul else 1)
        t0=dt.datetime(y,1,1)+dt.timedelta(days=d-1,hours=H,minutes=M,seconds=Sx,microseconds=f*100)
        if not(h[36]&2): t0+=dt.timedelta(microseconds=corr*100)
        D=b[p+do:p+ln]; o='>' if order else '<'
        if enc in(10,11): v,xn=_steim(D,n,enc-9,order); assert not n or v[-1]==xn,(sta,cha,t0)
        elif enc==3: v=list(struct.unpack(o+f'{n}i',D[:4*n]))
        elif enc==1: v=list(struct.unpack(o+f'{n}h',D[:2*n]))
        elif enc==4: v=list(struct.unpack(o+f'{n}f',D[:4*n]))
        else: v=[]
        if n: yield dict(net=net,sta=sta,loc=loc,cha=cha,t=t0,rate=r,v=v,tq=tq,enc=enc)
        p+=ln
