import os, time, sys
import numpy as np
from PIL import Image
sys.path.insert(0, __import__('os').path.join(__import__('os').path.dirname(__import__('os').path.abspath(__file__)), '..'))
from cam import edge, gray, shift
from coc_vision.geometry.tilelock import fixed_view, lock_to_tiles, to_fixed_view
HERE=os.path.dirname(os.path.abspath(__file__))
SCENES=os.path.join(os.environ.get('COC_RUN') or os.path.join(HERE,'run'),'scenes')
def load_refs():
    import glob, json; out=[]; WEE.clear(); VAGUE.clear()
    for f in sorted(glob.glob(os.path.join(HERE,'refs','*.png')))+sorted(glob.glob(os.path.join(SCENES,'*.png')),reverse=True):
        try:
            z=json.load(open(f[:-4]+'.json'))
            if z.get('min'): WEE.append((os.path.basename(f)[:-4],z['min'],tuple(z['mid']),Image.open(f[:-4]+'.jpg').convert('L')))
            if os.path.dirname(f)==SCENES and not z.get('sure'): VAGUE.add(os.path.basename(f)[:-4])
            out.append((os.path.basename(f)[:-4],z['a'],tuple(z['o']),Image.open(f).convert('L').resize((1400,920),Image.BILINEAR)))
        except (OSError,ValueError,KeyError,TypeError) as e:
            if os.path.dirname(f)!=SCENES: raise
            print('  记住的场景读不了，跳过',os.path.basename(f),type(e).__name__,flush=True)
    return out
WEE=[]
VAGUE=set()
REFS=load_refs()
fresh=None
NEW,MOST='这一回新认的',12
def begin():
    global fresh; fresh=None; REFS[:]=[r for r in REFS if r[0]!=NEW]; [now.pop(k,None) for k in ('wee','proof','sure')]
def found():
    global fresh; keep={'wee':now.get('wee'),'proof':now.get('proof'),'sure':ends()}; begin(); now.update(keep); im=now['im'].convert('L').resize((1400,920),Image.BILINEAR); fresh=im,now['a'],tuple(map(float,now['o'])); REFS.append((NEW,now['a'],fresh[2],im))
def agree(im,G,old=False):
    e=edge(gray(im)); ox,oy,a=to_fixed_view(G); M=20
    for n,A,O,r in REFS:
        if (n in VAGUE)!=old or n==NEW and not now.get('sure') or not .75<a/A<1.3: continue
        f=a/A; R=edge(np.asarray(r.resize((round(1400*f),round(920*f)),Image.BILINEAR),dtype=np.float32)); dx,dy=(ox-O[0]*f)/2,(oy-O[1]*f)/2
        def there(q):
            x0,y0,x1,y1=(round(k*f) for k in q); X,Y=round(x0+dx)-M,round(y0+dy)-M; W=e[max(0,Y):min(752,Y+y1-y0+2*M),max(0,X):min(1400,X+x1-x0+2*M)]; t=R[y0:y1,x0:x1]
            if min(t.shape)<20 or W.shape[0]<t.shape[0] or W.shape[1]<t.shape[1]: return False
            s,i,j=_ncc(W,t); return s>=.6 and abs(max(0,X)+i-x0-dx)<=4 and abs(max(0,Y)+j-y0-dy)<=4
        ok=[there(q) for q in CORNERS]
        if any(ok[p] and ok[q] for p,q in ((2,3),(0,2),(1,3),(0,1))): return True
    return False
def ends():
    return all({0,41}<=set((now.get('proof') or {}).get(k,())) for k in 'uv')
def proven(im,G,far=False):
    return ends() or not far and agree(im,G)
def remember():
    global fresh
    if fresh is None:
        n=now.get('who')
        if n in VAGUE and ends():
            import json; at=os.path.join(SCENES,n+'.json')
            try: z=json.load(open(at)); z['sure']=True; open(at+'.part','w').write(json.dumps(z)); os.replace(at+'.part',at); VAGUE.discard(n)
            except (OSError,ValueError) as e: print('  记号没存下来',e,flush=True)
        return
    import glob, json; im,a,o=fresh; wee=now.get('wee'); n=f'{time.time_ns()//10**6}'; at=os.path.join(SCENES,n)
    try:
        os.makedirs(SCENES,exist_ok=True); open(at+'.json','w').write(json.dumps({'a':a,'o':list(o),'sure':bool(now.get('sure')),**({'min':wee[0],'mid':wee[1]} if wee else {})})); wee and wee[2].save(at+'.jpg',quality=92); im.save(at+'.part','PNG'); os.replace(at+'.part',at+'.png')
        for f in sorted(glob.glob(os.path.join(SCENES,'*.png')))[:-MOST]: [os.remove(q) for q in (f,f[:-4]+'.json',f[:-4]+'.jpg') if os.path.exists(q)]
    except OSError as e: print('  场景没存下来',e,flush=True); return
    now.get('sure') or VAGUE.add(n); begin(); REFS.append((n,a,o,im)); wee and WEE.append((n,*wee)); print('  记住了这个场景',n,flush=True)
def learned():
    return bool(now.get('who')) and os.path.exists(os.path.join(SCENES,now['who']+'.png'))
def forget():
    if now.get('who')==NEW: wee=now.get('wee'); begin(); now['wee']=wee; print('  这一回认的位置偏了，作废',flush=True); return True
    if not learned(): return False
    n=now['who']
    for e in ('.png','.json','.jpg'): os.path.exists(os.path.join(SCENES,n+e)) and os.remove(os.path.join(SCENES,n+e))
    REFS[:]=[r for r in REFS if r[0]!=n]; WEE[:]=[r for r in WEE if r[0]!=n]; print('  记住的场景认错了，作废',n,flush=True); return True
SPOTS=[(100,140,330,400),(960,120,1240,330)]
CORNERS=[(110,95,330,190),(980,60,1230,180),(110,560,330,740),(1000,560,1230,740)]
SPOTS_MENU=[(100,140,330,400),(130,520,430,740)]
class Lost(Exception): pass
now={}

def _ready(b):
    return b.shape,np.fft.rfft2(b),*(np.pad(q.astype(np.float64),((1,0),(1,0))).cumsum(0).cumsum(1) for q in (b,b.astype(np.float64)**2))
def _find(B,t):
    shape,F,S,S2=B; a=t-t.mean(); h,w=a.shape; c=np.fft.irfft2(F*np.conj(np.fft.rfft2(a,shape)),shape)[:shape[0]-h+1,:shape[1]-w+1]
    box=lambda I:I[h:,w:]-I[:-h,w:]-I[h:,:-w]+I[:-h,:-w]
    v=box(S2)-box(S)**2/(h*w); n=c/np.sqrt(np.maximum(v,1)*(a**2).sum()); j,i=np.unravel_index(n.argmax(),n.shape); return float(n[j,i]),i,j
def _ncc(b,t): return _find(_ready(b),t)
def _rough(half,REF,spots=SPOTS,span=.12):
    best=None
    def scan(d,fs):
        nonlocal best
        g=half if d==1 else np.asarray(Image.fromarray(half).resize((1400//d,920//d),Image.BILINEAR)); cur=edge(g).copy(); cur[760//d:]=0; best=None
        for f in fs:
            r=edge(np.asarray(REF.resize((round(1400*f/d),round(920*f/d)),Image.BILINEAR),dtype=np.float32)); hits=[]
            for x0,y0,x1,y1 in spots:
                q=[round(k*f/d) for k in (x0,y0,x1,y1)]; s,i,j=_ncc(cur,r[q[1]:q[3],q[0]:q[2]]); hits.append((s,2*d*(i-q[0]),2*d*(j-q[1])))
            err=abs(hits[0][1]-hits[1][1])+abs(hits[0][2]-hits[1][2]); s=min(h[0] for h in hits)
            if err<14*d and (best is None or s>best[0]): best=(s,f,(hits[0][1]+hits[1][1])/2,(hits[0][2]+hits[1][2])/2)
    scan(4,np.arange(1-span,1+span+.001,0.02))
    if best: scan(2,best[1]+np.arange(-0.02,0.021,0.01))
    return best
def _calibrate(im,REF,REF_A,REF_O,spots=SPOTS,span=.12):
    best=_rough(gray(im),REF,spots,span)
    if best is None or best[0]<0.45: raise Lost(f'认不出镜头 {best}')
    s,f,dx,dy=best; a=REF_A*f; guess=(REF_O[0]*f+dx,REF_O[1]*f+dy); c=guess[1]+33*a; out=None; small=im.resize((1400,920),Image.BILINEAR) if im.width!=1400 else im
    for k in (a,a-0.3,a+0.3,a-0.6,a+0.6):
        try: r=lock_to_tiles(small,fixed_view(guess[0]/2,(c-33*k)/2,k/2),'checker')
        except Exception: continue
        if out is None or r.residual<out.residual: out=r
        if out.residual<0.03: break
    if out is None: raise Lost('地砖看不清')
    print(f'  锁地砖：残差 {out.residual:.3f}',flush=True)
    ox,oy,a2=(2*q for q in to_fixed_view(out.projection))
    if out.residual>0.06 or abs(ox-guess[0])>14 or abs(oy+33*a2-c)>12: raise Lost(f'地砖对不上 {out.residual:.3f} {guess,a} {ox,oy,a2}')
    now.update(ref=edge(gray(im)),o=(ox,oy),a=a2); return fixed_view(ox,oy,a2)
def calibrate(im,spots=SPOTS):
    err=None
    for span in (.12,.2):
        for n,a,o,r in REFS:
            try: G=_calibrate(im,r,a,o,spots,span); now['who']=n; return G
            except Lost as e: err=e
    raise Lost(f'没见过的场景 {err}')
def grid(im,R=130,corners=True):
    g=edge(gray(im)); s=shift(now['ref'],g,R)
    lo,hi=sorted(k[2] for k in s)
    if (lo<0.6 and hi<0.7) or abs(s[0][0]-s[1][0])>3 or abs(s[0][1]-s[1][1])>3:
        c=[k for k in s+(shift(now['ref'],g,R,CORNERS) if corners else []) if k[2]>=0.6]; b=max(c,key=lambda k:k[2],default=(0,0,0)); c=[k for k in c if abs(k[0]-b[0])<=3 and abs(k[1]-b[1])<=3]
        if b[2]<0.75 or len(c)<2: raise Lost(f'镜头变了或被挡住：{s}')
        s=c
    return fixed_view(now['o'][0]+sum(k[0] for k in s)/len(s),now['o'][1]+sum(k[1] for k in s)/len(s),now['a'])
def verdict(s,d):
    near=lambda a,b: abs(a[0]-b[0])+abs(a[1]-b[1])<=3
    clear=[k for k in s if k[2]>=.6]; best=max(s,key=lambda k:k[2])
    if best[2]>=.75 and all(near(k,d) for k in clear): return True
    if best[2]>=.7 or len(clear)>1:
        same=[k for k in s if near(k,best)]
        if len(same)>1 and all(near(k,best) for k in clear): return bool(near(best,d))
    return None
def stayed(im,G):
    g=edge(gray(im)); at=G.tile_to_pixel(0,0); d=float(at[0])-now['o'][0],float(at[1])-now['o'][1]; r=verdict(shift(now['ref'],g),d)
    return verdict(shift(now['ref'],g,spots=CORNERS),d) if r is None else r
def steady(p):
    r=None
    for _ in range(3):
        h=p.half()
        if p.far:
            d=p.b.went(now['o'],now['a'],now['eye'],p.b.eye,130) if now.get('eye') is not None else None
            if d is not None: return bool(max(map(abs,d))<=3)
            continue
        g=edge(gray(h)); r=verdict(shift(now['ref'],g),(0,0))
        if r is None: r=verdict(shift(now['ref'],g,spots=CORNERS),(0,0))
        if r is not None: break
    return r
def size(im,least=False):
    d=4; g=edge(np.asarray(Image.fromarray(gray(im)).resize((1400//d,920//d),Image.BILINEAR))).copy(); g[760//d:]=0; B=_ready(g)
    def like(r,spots,pairs):
        best=0.0,1.0
        for f in np.arange(.88,1.121,.02):
            t=edge(np.asarray(r.resize((round(1400*f/d),round(920*f/d)),Image.BILINEAR),dtype=np.float32)); H=[]
            for q in spots: q=[round(k*f/d) for k in q]; s,i,j=_find(B,t[q[1]:q[3],q[0]:q[2]]); H.append((s,d*(i-q[0]),d*(j-q[1])))
            for m,n in pairs:
                if max(abs(H[m][1]-H[n][1]),abs(H[m][2]-H[n][2]))<4*d: best=max(best,(min(H[m][0],H[n][0]),f))
        return best
    for n,a,o,r in REFS:
        s,f=like(r,CORNERS[::2],[(0,1)])
        if s>=.6: return next((w[1] for w in WEE if w[0]==n),a*f),n
    for n,a,(x,y),r in WEE if least else ():
        x,y,A=x/2,y/2,25*a; s,f=like(r,[(max(0,x-A-170),y-150,x-A-10,y-20),(max(0,x-A-170),y+20,x-A-10,y+150),(x+A+10,y-150,min(1399,x+A+170),y-20),(x+A+10,y+20,min(1399,x+A+170),y+150)],[(0,1),(2,3),(0,3),(1,2)])
        if s>=.6: return a*f,n
    return None,''
TITLE=None
def home(im):
    global TITLE; ink=lambda a: ((a.min(2)>205)&(a.max(2)-a.min(2)<30)).astype(np.float32)
    if TITLE is None: TITLE=(np.asarray(Image.open(os.path.join(HERE,'nav','home_edit.png')).convert('L'))>127).astype(np.float32)
    return _ncc(ink(np.asarray(im.crop((36,14,345,56)),dtype=np.int16)),TITLE)[0]>.85
def roomy(a):
    lo,hi=now.get('rows',(0,88)); return 66*a<=1315 or 0.75*a*(hi-lo+2.6)<=LOW-TOP+8
GOAL=18.8
def enlarge(p):
    import scale; now.pop('wee',None); im=p.half(); a,s=scale.look(im)
    if s<scale.SURE: print(f'  看不清地面花纹（强 {s:.0f}）',flush=True); return None
    if a>=scale.HUGE: return a
    q=scale.whole(im,a)
    if q is None: raise Lost(f'拿不准一格有多大（量到 {a:.2f}）')
    a,x,y,ok=q
    if a>=scale.HUGE: return a
    now['wee']=float(a),(float(x),float(y)),im.convert('L').resize((1400,920),Image.BILINEAR)
    print(f'  特别大的场景：一格半宽 {a:.2f}，地图正中 ({x:.0f},{y:.0f})',flush=True)
    if not ok: raise Lost('特别大的场景，没认准地图在哪')
    p.tell('场景大，先放大'); e={True:1.0,False:1.0}
    for t in range(6):
        R=GOAL/a; dx,dy=1400-x,760-y
        if abs(R-1)<=.045 and max(abs(dx),abs(dy))<=60: print(f'  放大好了：一格半宽 {a:.2f}，离正中 {-dx:.0f},{-dy:.0f}',flush=True); return a
        if t==5: break
        if abs(R-1)>.045:
            fx,fy=((R*x-1400)/(R-1),(R*y-760)/(R-1)) if R>1.3 else (1400,760); fx,fy=min(1900,max(900,fx)),min(1300,max(300,fy)); r=min(2260-fx,fx-300); Q=R/e[R>1]; p.pinch(round(fx),round(fy),r/max(Q,1),r*min(Q,1),steps=35,why='放大')
        else:
            mx,my=max(-500,min(500,dx)),max(-450,min(450,dy)); x0=2230 if mx<=0 else 2230-mx; y0=1330 if my<=0 else 900; p.drag([(x0,y0),(x0+mx,y0+my)],step=16,settle=300,why='地图挪到正中')
        time.sleep(0.7); im=p.half(); want=a*R if abs(R-1)>.045 else a; b,s=scale.look(im,about=want)
        if s<scale.SURE:
            b,s=scale.look(im); q=scale.whole(im,b) if s>=scale.SURE else None
            if q is None: raise Lost(f'放大以后看不清地面花纹（强 {s:.0f}）')
            b=q[0]; print(f'  想放到 {want:.1f}，实际 {b:.1f}',flush=True)
        if abs(R-1)>.045: e[R>1]=min(1.6,max(.6,e[R>1]*b/want))
        a=b; x,y,ok,_=scale.where(im,a)
        if not ok: raise Lost('放大以后没认准地图在哪')
    raise Lost(f'放大了几次都不合适（一格半宽 {a:.2f}，离正中 {x-1400:.0f},{y-760:.0f}）')
def zoom_out(p):
    p.pinch(1400,1000,800,180); time.sleep(0.8); return calibrate(p.shot())
def adopt(im,ox,oy,a):
    now.update(ref=edge(gray(im)),im=im,o=(ox,oy),a=a); return fixed_view(ox,oy,a)
def whole(im,o,a):
    G=adopt(im,o[0],o[1],a)
    try: r=lock_to_tiles(im,fixed_view(o[0]/2,o[1]/2,a/2),'checker'); ox,oy,a2=(2*q for q in to_fixed_view(r.projection))
    except Exception as e: print('  拼好的图没锁上地砖',str(e)[:80],flush=True); return G
    print(f'  拼好的图锁地砖：残差 {r.residual:.3f}，差 {ox-o[0]:.1f},{oy-o[1]:.1f}',flush=True)
    if r.residual>0.06: return G
    if abs(ox-o[0])>6 or abs(oy-o[1])>6 or abs(a2-a)>.15: raise Lost(f'上下两屏拼歪了 {ox-o[0]:.1f},{oy-o[1]:.1f}')
    return adopt(im,ox,oy,a2)
TOP,LOW=40,1512
def seen_all():
    lo,hi=now.get('rows',(0,88)); y,t=now['o'][1],0.75*now['a']; return 66*now['a']<=1315 or y+t*(lo-1)>=TOP-4 and y+t*(hi+1.3)<=LOW+4
NEAR=160
def near(p,G):
    lost=0.0
    for _ in range(4):
        x,y=now['o']; a=now['a']; d=760-44*0.75*a-y
        if not p.far and 66*a<=1315 or abs(d)<=NEAR: return G
        print(f'  认出来的地图离正中 {d:.0f}，不信，拖回正中重认',flush=True); from place import deselect; p.middle((x,y),a,d+lost); time.sleep(0.5); deselect(p); G=calibrate(p.half()); lost+=760-44*0.75*now['a']-now['o'][1]
    raise Lost('地图拖不回正中')
def pull(p,G):
    lost=0.0
    for _ in range(4):
        if not p.far: break
        x,y=now['o']; a=now['a']; mid=y+44*0.75*a; low=p.lowest()-(42+20+3+2*1.12-44)*0.75*a
        to=low-30 if mid>low-8 else min(760,low-30) if mid<760-1.5*a else None
        if to is None: break
        from place import deselect; d=to-mid; print(f'  地图停得偏，竖着挪 {d:.0f}',flush=True); was=p.b.eye; p.middle((x,y),a,d+lost); time.sleep(0.5); deselect(p); h=p.half(); k=p.b.went((x,y),a,was,p.b.eye,420)
        if k is None: raise Lost('挪了地图以后认不出挪到哪了')
        G=adopt(h,x+k[0],y+k[1],a); lost+=to-(now['o'][1]+44*0.75*a)
    return G
def center(p,G):
    if p.far: h=p.half(); G=grid(h,corners=False); now['o']=tuple(map(float,G.tile_to_pixel(0,0))); now['ref']=edge(gray(h)); now['im']=h; G=pull(p,G); now['eye']=p.b.eye; return G
    y,a=now['o'][1],now['a']; d=760-44*0.75*a-y; lo,hi=now.get('rows',(0,88)); big=66*a>1315
    if big: d=(TOP+LOW)/2-0.75*a*(lo+hi)/2-y
    if not (100<y<1415-66*a) and not (big and seen_all()):
        y=900 if not big else 1470 if d<0 else 150
        p.drag([(2230,y),(2230,y+d)],step=16,settle=300,why='地图挪到正中'); time.sleep(0.35)
        from place import deselect; deselect(p)
        h=p.half(); R=420 if big else 130
        for _ in range(4):
            G=grid(h,R); k=p.half(); G2=grid(k,R); a,b=G.tile_to_pixel(0,0),G2.tile_to_pixel(0,0); h,G=k,G2
            if abs(float(a[0]-b[0]))+abs(float(a[1]-b[1]))<1: break
    else: h=p.half(); G=grid(h)
    now['o']=tuple(map(float,G.tile_to_pixel(0,0))); now['ref']=edge(gray(h)); now['im']=h; return G
def nudge(du,dv):
    now.pop('proof',None); G=fixed_view(*now['o'],now['a']); x,y=G.tile_to_pixel(du,dv); now['o']=(float(x),float(y)); return fixed_view(*now['o'],now['a'])
