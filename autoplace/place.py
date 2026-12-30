import time, sys
import numpy as np
sys.path.insert(0, __import__('os').path.join(__import__('os').path.dirname(__import__('os').path.abspath(__file__)), '..'))
import view
from pad import Base, W2, H2, Unsafe

HERE = __import__('os').path.dirname(__import__('os').path.abspath(__file__))
class Miss(Exception): pass
def off(n):
    return 1.6 if n % 2 == 0 else 1.12
OUTSIDE = (2330, 1330)
BLANK = (480, 1400)
def deselect(p):
    p.tap(*BLANK, why='点地图外，取消选中'); time.sleep(0.4)


def arrow_mask(im):
    a = np.asarray(im, dtype=np.int16); r, g, b = a[..., 0], a[..., 1], a[..., 2]
    return ((g > 185) & (b < 150) & (g > r + 25)).astype(np.float32)
def masks(im):
    a = np.asarray(im, dtype=np.int16); r, g, b = a[..., 0], a[..., 1], a[..., 2]
    return (g > r + 28) & (g > b + 28) & (g < 185), (r > g + 60) & (r > b + 45)

class Ruler:
    def __init__(self, G, n): self.G, self.n, self.tie = G, n, False
    def find(self, im, near, R=5, before=None, limit=True, bare=False):
        m = arrow_mask(im)
        if before is not None: m = m * (1 - arrow_mask(before))
        S = np.cumsum(np.cumsum(np.pad(m, ((1, 0), (1, 0))), 0), 1); n = self.n; k = n / 2 + 0.54; best = []
        lo, hi = (-3, 47 - n) if limit else (-99, 99)
        for tx in range(max(lo, int(near[0]) - R), min(hi, int(near[0]) + R) + 1):
            for ty in range(max(lo, int(near[1]) - R), min(hi, int(near[1]) + R) + 1):
                v = []
                for du, dv in ((k, 0), (0, k), (-k, 0), (0, -k)):
                    x, y = self.G.tile_to_pixel(tx + n / 2 + du, ty + n / 2 + dv); x = int(round(float(x) / 2)); y = int(round(float(y) / 2))
                    v.append((S[y+4, x+5] - S[y-3, x+5] - S[y+4, x-4] + S[y-3, x-4]) / 63 if 8 < x < W2 - 8 and 8 < y < 752 else 0)
                if bare and max(v[:2]) < max(v[2:]) / 2 and float(self.G.tile_to_pixel(tx + n / 2 + k, ty + n / 2)[1]) < 1500: continue
                best.append((float(sum(min(1.0, q / 0.65) for q in v)) / 4, tx, ty))
        best.sort(key=lambda b: (-b[0], abs(b[1] - near[0]) + abs(b[2] - near[1])))
        mine = next((b for b in best if (b[1], b[2]) == (near[0], near[1])), None)
        if mine and mine[0] >= 0.24 and best[0][0] - mine[0] < 0.1:
            self.tie = mine[0] - max(b[0] for b in best if b is not mine) < 0.08
            return mine + (0.0,)
        self.tie = False
        return best[0] + (best[1][0],)
    def color(self, im, tx, ty):
        g, r = masks(im); n = self.n; e = np.linspace(0.15, n - 0.15, 40); d = n - 0.1
        x, y = self.G.tile_to_pixel(tx + np.concatenate([e, 0*e + d]), ty + np.concatenate([0*e + d, e])); x = (x / 2).round().astype(int); y = (y / 2).round().astype(int)
        ok = (x >= 0) & (x < W2) & (y >= 0) & (y < 760); return float(g[y[ok], x[ok]].mean()), float(r[y[ok], x[ok]].mean())

def move(p, a, b, step=8, stride=80, settle=60, wiggle=8):
    n = max(1, int(max(abs(b[0]-a[0]), abs(b[1]-a[1])) / stride) + 1)
    ops = [f'm 0 {a[0]+(b[0]-a[0])*i/n:.1f} {a[1]+(b[1]-a[1])*i/n:.1f};w {step}' for i in range(1, n+1)]
    ops += [f'm 0 {b[0]+(2 if i % 2 else 0):.1f} {b[1]:.1f};w 16' for i in range(wiggle)] + [f'm 0 {b[0]:.1f} {b[1]:.1f}', f'w {settle}']
    p.raw(';'.join(ops), '挪')

def steady(p):
    for i in range(4):
        st = p.state()
        if st != 'other': break
        time.sleep(0.4)
    return st
def open_menu(p):
    for _ in range(3):
        p.opened = True
        try: p.tap(2688, 920, why='开菜单', allow=('closed',))
        except Unsafe:
            if p.state() != 'open': raise
            return p.last[1]
        t = time.time()
        while time.time() - t < 6:
            im = p.half()
            if p.state_of(im) == 'open': return im
    raise Unsafe('菜单没打开，请看一眼屏幕')
def menu(p, want):
    st = steady(p)
    if st == 'other': raise Unsafe('不在编辑画面')
    p.opened = st == 'open'
    if (st == 'open') == want: return
    if want: open_menu(p); time.sleep(0.4); return
    for _ in range(2):
        p.opened = True; p.tap(2202, 570, why='收菜单', allow=('open',)); t = time.time()
        while time.time() - t < 6:
            time.sleep(0.25)
            if p.state() == 'closed': p.opened = False; time.sleep(0.4); return
    raise Miss('菜单收不起来，停手')
def only_on(im):
    return im.getpixel((1300, 235))[0] < 180
def asks(im):
    if Base.state_of(im) != 'other': return False
    a = np.asarray(im.crop((500, 470, 900, 546)).convert('RGB'), dtype=np.int16); w, no, ok = a[:20], a[64:, 10:90], a[64:, 300:390]
    return bool(w.min() > 190 and np.ptp(w, axis=2).max() < 25 and (no[..., 0] - no[..., 2]).min() > 70 and no[..., 0].min() > 210 and (no[..., 0] > no[..., 1]).all() and (ok[..., 1] - ok[..., 2]).min() > 60 and ok[..., 1].min() > 210 and (ok[..., 1] > ok[..., 0]).all())
def sweep_key(im):
    a = np.asarray(im.crop((1350, 79, 1399, 147)).convert('RGB'), dtype=np.int16); key = a[14:51, :27]; rim = np.concatenate([q.reshape(-1, 3) for q in (a[:3, :27], a[-2:, :27], a[14:51, -6:])])
    if np.abs(rim - (72, 73, 68)).max() > 16: return None
    if np.ptp(key, axis=2).max() <= 20 and key.min() > 110 and key.max() < 246: return '灰'
    return '绿' if (key[..., 1] - key[..., 2]).min() > 50 and (key[..., 1] >= key[..., 0]).all() else None
def is_empty(im): return sweep_key(im) == '灰'
def clear(p):
    menu(p, True)
    for _ in range(4):
        im = p.half()
        if p.state_of(im) == 'open' and is_empty(im): break
        if not asks(im): p.tap(2540, 226, '移除全部', allow=('open',)); time.sleep(0.8); im = p.half()
        if asks(im): p.raw('d 0 1690 1145;w 60;u 0', '确定收集全部'); time.sleep(1.5)
    else: raise Miss('没清空')
    menu(p, False)
