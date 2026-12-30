import time
import numpy as np
from PIL import Image

A, TOP = 19.0, 133.0
LOW = TOP + 66 * A
NEED = TOP - 45, LOW + 24
GOOD = 0.62
PARK = 20
FAR = 2.2



def picture(b):
    w, h = b.w, b.h; raw = bytes((b.__dict__.get('raw') or b.b).shot(True)); return Image.frombuffer('RGBA', (w, h), raw, 'raw', 'RGBA', 0, 1).convert('RGB') if len(raw) == w * h * 4 else None


class Split:
    on = False
    DIM = .2
    pulled = 0
    checked_at = slid = None
    still = mine = False
    cx = 0.0; count = 0; sure = True; dirty = False; world = None; eaten = 0.0

    def map_at(s, x, y): return (x - 1400) * s.m + s.cx, (y - s.off) * s.m
    def rows(s, band): return s.off + band[0] / s.m, s.off + band[1] / s.m
    def outside(s, x, y, by=1.0):
        p, q = (x - 1400) / A, (y - TOP) / (.75 * A); u, v = (p + q) / 2, (q - p) / 2; return min(u, v) < -by or max(u, v) > 44 + by
    def back(s, X, Y): return (X - s.cx) / s.m + 1400, Y / s.m + s.off
    def free(s, X, Y, pad=14):
        return all(not (x0 - pad < X < x1 + pad and y0 - pad < Y < y1 + pad) for x0, y0, x1, y1 in s.screens())
    def blank(s, left, move=0.0, across=0.0):
        lo, hi = s.hand; best = None; edge = .1 * s.h; Q = s.menu_box()
        for X in np.linspace(.04, .46, 22) * s.w:
            X = X if left else s.w - X
            for Y in np.linspace(lo + 12, hi - 12, 24):
                if not lo + 6 <= Y + move <= hi - 6 or Y < edge or Q[0] < X and Y < Q[3] or not s.free(X, Y) or not s.free(X + across, Y + move) or across and not .02 * s.w < X + across < .98 * s.w: continue
                x, y = s.back(X, Y); x1, y1 = s.back(X + across, Y + move); far = 0
                for by in (1, 2, 3, 5):
                    if s.outside(x, y, by) and s.outside(x1, y1, by): far = by
                if far and (best is None or far > best[0]): best = far, X, Y
        if best is None: raise s.lost('地图外面没有能按的空地')
        return best[1:]
    @staticmethod
    def lost(why):
        import view
        return view.Lost(why)

    def split(s, o, a):
        im = s.take(); seen, Split.checked_at, s.slid = s.checked_at, None, None
        if seen is not None:
            d = s.went(o, a, seen, im, 130); s.slid = None if d is None else bool(max(map(abs, d)) > 3)
            if s.slid: raise s.lost('验完边以后地图自己动过')
        X, Y = s.map_at(*o); s.m = a * s.m / A; s.cx = X; s.off = TOP - Y / s.m; s.on = s.sure = True; s.dirty = False; s.world = {}
        s.keep(im, 2); s.ref = s.edges(s.world[2]); s.known = [s.rows(s.band)]
        for _ in range(6):
            if s.within(): break
            s.check(s.pull_in()); s.keep(s.eye, 2); s.ref = s.edges(s.world[2])
        s.ceil, s.floor = -1e9, 1e9; s.floor = s.pull(-1); s.ceil = s.pull(1)
        if (TOP - s.ceil) * s.m < s.hand[0] - 2: raise s.lost('往下拖到头，最上角还够不着')
        s.stuck_low(); s.check(s.settle_shelf())
        print(f'  分段摆：一格半宽 {s.m * A:.1f} 像素，一屏看得见 {(s.band[1] - s.band[0]) / s.m / (LOW - TOP) * 100:.0f}% 的地图', flush=True); s.ref = s.edges(s.world[2]); s.base = s.world[2].copy(); s.moves = s.pulled = 0
        return s.world[2].copy(), (1400.0, TOP), A
    def pull(s, way):
        big = .45 * (s.hand[1] - s.hand[0]); still = 0
        for _ in range(14):
            was = s.off; s.check(s.shift_by(way * big, 0.0, True)); went = (was - s.off) * s.m * way; still = still + 1 if went < 5 else 0
            if still == 2: return s.off
            if not still and went < big - 5: s.eaten = min(70.0, max(s.eaten, 0.0))
        raise s.lost('地图一直拖得动，找不到头')
    def stuck_low(s):
        import audit
        audit.COVER.clear()
        if s.floor >= NEED[1] - s.tip_box()[1] / s.m: return
        if (LOW - s.floor) * s.m > s.tray_top() - 14: raise s.lost('往上拖到头，最下角还在建筑栏后面')
        s.hand = s.hand[0], s.tray_top() - 14; x0, y0, x1, y1 = s.tip_box(); d = s.floor - s.off; (a, b), (c, e) = s.back(x0, y0), s.back(x1, y1); b += d; e += d
        top = int(b) // 2; murk = np.asarray(s.murk)[:, max(0, int(a) // 2):int(c) // 2].any(1)
        while top and murk[top - 1]: top -= 1
        audit.COVER[:] = [(a - 6, min(b - 9, 2 * top), c + 8, e + 8)]
    def low_off(s): return min(NEED[1] - s.tip_box()[1] / s.m, s.floor - 3)
    def top_off(s): return max(NEED[0] - s.band[0] / s.m, s.ceil + 3)
    def tray_top(s): return s.low(0, 1536)[1]
    def buttons(s):
        x0, y0, x1, y1 = s.panel(); L = s.floor; return s.back(x0 - 14, 0)[0], L + (y0 - 14) / s.m, s.back(x1 + 14, 0)[0], 9999
    def join(s):
        import audit
        s.on = False; s.sure = True; s.world = None; s.ceil, s.floor = -1e9, 1e9; audit.COVER.clear(); s.plain()
    def ends(s):
        return max(NEED[0] - s.band[0] / s.m - 8, s.ceil), min(NEED[1] - s.tip_box()[1] / s.m + 8, s.floor)

    def take(s):
        raw = bytes(s.b.shot(True))
        if len(raw) != s.w * s.h * 4: raise s.lost('系统没给截图')
        s.eye = Image.frombuffer('RGBA', (s.w, s.h), raw, 'raw', 'RGBA', 0, 1).convert('RGB'); return s.eye
    def stir(s):
        im = s.eye; y0, y1 = int(max(s.band[0], .13 * s.h if s.far else 0)), int(s.band[1]); a = np.asarray(im.convert('L').crop((0, y0, s.w, y1)), dtype=np.float32); h, w = a.shape[0] // 20 * 20, a.shape[1] // 20 * 20; return a[:h, :w].reshape(h // 20, 20, w // 20, 20).mean((1, 3))
    def keep(s, im, d, right=1e9, rows=None):
        if d not in s.world:
            s.world[d] = Image.new('RGB', (2800 // d, 1840 // d), (90, 90, 90))
            if d == 2: s.murk = Image.new('L', s.world[d].size, 255)
        a, b = s.rows(s.band); a, b = (max(a, rows[0]), min(b, rows[1])) if rows else (a, b); y0, y1 = max(0, int(np.ceil(a / d)) * d), min(1840, int(b / d) * d); x0, x1 = max(0.0, s.back(0, 0)[0]), min(2800.0, s.back(min(s.w, right), 0)[0]); x0, x1 = int(np.ceil(x0 / d)) * d, int(x1 / d) * d
        if y1 <= y0 or x1 <= x0: return
        W = s.world[d]; new = s.piece(im, s.map_at, (x0, y0, x1, y1), d); murk = Image.new('L', new.size, 0)
        for q in s.screens():
            (a, b), (c, e) = s.back(*q[:2]), s.back(*q[2:]); a, b, c, e = max(x0, int(a) - 6) // d, max(y0, int(b) - 6) // d, min(x1, int(c) + 8) // d, min(y1, int(e) + 8) // d
            if c <= a or e <= b: continue
            old = W.crop((a, b, c, e)); seen = Image.fromarray((np.abs(np.asarray(old, dtype=np.int16) - 90).max(2) > 0).astype(np.uint8) * 255); new.paste(old, (a - x0 // d, b - y0 // d), seen)
            if d == 2: murk.paste(s.murk.crop((a, b, c, e)), (a - x0 // d, b - y0 // d))
        W.paste(new, (x0 // d, y0 // d))
        if d == 2: s.murk.paste(murk, (x0 // d, y0 // d))
    @staticmethod
    def edges(im):
        from cam import edge, gray
        return edge(gray(im))
    def spots(s, off, most=6, everywhere=False):
        w, h = 92, 70; keep = s.off; s.off = off; a, b = s.rows(s.band); L = []
        try:
            for x0 in range(4, 1400 - w - 4, 46):
                for y0 in range(max(2, int(a / 2) + 6), min(918, int(b / 2) - 6) - h, 35):
                    box = [(2 * x0, 2 * y0), (2 * (x0 + w), 2 * y0), (2 * x0, 2 * (y0 + h)), (2 * (x0 + w), 2 * (y0 + h)), (2 * x0 + w, 2 * y0 + h)]
                    if not any(k[0] + 8 <= 2 * y0 and 2 * (y0 + h) <= k[1] - 8 for k in s.known): continue
                    if s.murk.crop((x0, y0, x0 + w, y0 + h)).getbbox(): continue
                    P = [s.map_at(*q) for q in box]
                    if min(q[0] for q in P) < 6 or max(q[0] for q in P) > s.w - 6 or not all(s.free(*q, 20) for q in P): continue
                    if not everywhere and not all(s.outside(*q, 1.2) for q in box): continue
                    L.append((float(s.ref[y0:y0+h, x0:x0+w].std()), (x0, y0, x0 + w, y0 + h)))
        finally: s.off = keep
        out = []
        for v, q in sorted(L, reverse=True):
            if v > 3 and all(abs(q[0] - r[0]) + abs(q[1] - r[1]) > 110 for r in out): out.append(q)
            if len(out) == most: break
        return out
    def measure(s, im, R=45, everywhere=False, least=2):
        from cam import shift
        spots = s.spots(s.off, everywhere=everywhere)
        if len(spots) < 2: return None
        cur = Image.new('RGB', (1400, 920), (90, 90, 90)); a, b = s.rows((s.band[0], s.band[1])); y0, y1 = max(0, int(np.ceil(a / 2)) * 2), min(1840, int(b / 2) * 2); x0, x1 = max(0, int(np.ceil(s.back(0, 0)[0] / 2)) * 2), min(2800, int(s.back(s.w, 0)[0] / 2) * 2)
        cur.paste(s.piece(im, s.map_at, (x0, y0, x1, y1), 2), (x0 // 2, y0 // 2)); got = [k for k in shift(s.ref, s.edges(cur), R, spots) if k[2] >= GOOD]
        for k in sorted(got, key=lambda k: -k[2]):
            same = [q for q in got if abs(q[0] - k[0]) <= 3 and abs(q[1] - k[1]) <= 3]
            if len(same) >= least and len(same) > len(got) / 2: return tuple(sum(q[i] for q in same) / len(same) for i in (0, 1))
        return None
    def went(s, o, a, was, now, R):
        names = 'm', 'cx', 'off', 'world', 'murk', 'ref', 'known'; keep = {k: s.__dict__[k] for k in names if k in s.__dict__}; X, Y = s.map_at(*o); k = a / A
        try:
            s.m *= k; s.cx = X; s.off = TOP - Y / s.m; s.world = {}; s.keep(was, 2); s.ref = s.edges(s.world[2]); s.known = [s.rows(s.band)]; R = int(np.ceil(R / k)); d = s.measure(now, R)
            if d is not None and abs(d[0] * k) > 3: d = s.measure(now, R, least=3)
        finally:
            for q in names: s.__dict__.pop(q, None)
            s.__dict__.update(keep)
        return None if d is None else (d[0] * k, d[1] * k)
    def settle(s, im, R=45, everywhere=False):
        d = s.measure(im, R, everywhere)
        if d is None: return None
        s.cx += d[0] * s.m; s.off -= d[1]; return d
    def find_again(s, im):
        was = s.off, s.cx; T, L = s.ends(); s.still = False
        for off, k in (*((q, 0) for q in (was[0], (T + L) / 2, T, L, T - 230, L + 230)), (was[0], 1), (was[0], -1)):
            s.off, s.cx = off, was[1] + k * 390 * s.m
            if s.settle(im, 130) is None: continue
            side = abs(s.cx - was[1]) / s.m
            if s.measure(im, 20, least=3 if side > 3 else 2) is not None: s.still = bool(side + abs(s.off - was[0]) <= 3); s.sure = s.still and s.within(); s.mine = s.mine and not s.sure; return s.sure
        s.off, s.cx = was; return None
    def within(s):
        r = 43 * A * s.m; c = s.w / 2; d = PARK * s.m; return bool(s.cx - r >= min(s.side_at(270, 0)[0], c - r - d) and s.cx + r <= max(s.key_at(2590, 0)[0], c + r + d))
    def pull_in(s):
        if s.dirty:
            r = s.settle_shelf()
            if r < 0: return r
        for part in (1, .7, .5, .35, .25):
            for left in (False, True):
                try: s.blank(left, 0.0, (s.w / 2 - s.cx) * part)
                except Exception: continue
                s.pulled += 1; print(f'  地图横着跑远了，拖回来（第 {s.pulled} 次）：差 {(s.cx - s.w / 2) / s.m / A / 2:.0f} 格', flush=True); return s.shift_by(0.0, 0.0, False, (s.w / 2 - s.cx) * part)
        raise s.lost('地图横着跑远了，没有空地能把它拖回来')

    def ensure(s):
        miss = slide = pull = 0
        while not s.sure:
            if miss == 4 or slide == 12 or pull == 8:
                if s.mine: raise s.lost('翻建筑栏以后认不出地图在哪了')
                from quick import Restart; raise Restart('地图缩放过或挪得太远')
            r = s.find_again(s.take())
            if s.b.touched(): s.check(-1)
            if r is None: miss += 1
            elif not r and s.still: pull += 1; s.check(s.pull_in())
            elif not r: slide += 1
    def stay(s):
        if not s.sure: return False
        for R in (45, 130):
            d = s.measure(s.eye, R)
            if d is not None: return bool(abs(d[0]) + abs(d[1]) <= 3)
        return None
    def stay_or_back(s):
        if s.mine and not s.sure: s.ensure()
        return s.stay()
    def look_again(s):
        s.take(); return s.stay()
    def near_save(s, x, y):
        X, Y = s.point(x, y, (x, y)); x0, y0, x1, y1 = s.save_box(); return X > x0 and y0 < Y < y1

    def send(s, path, ms):
        from droid import strokes, text
        n = 14; (X0, Y0), (X1, Y1) = path
        ops = [f'd 0 {X0:.1f} {Y0:.1f}', 'w 40'] + [f'm 0 {X0 + (X1 - X0) * i / n:.1f} {Y0 + (Y1 - Y0) * i / n:.1f};w {ms // n}' for i in range(1, n + 1)] + ['w 260', 'u 0']
        return s.b.play(text(strokes(';'.join(ops))[0]))
    def recentre(s):
        s.ensure(); off = min(max(760 - s.mid() / s.m, s.ceil + 3), s.floor - 3); s.check(s.go(off, ok=(off - PARK, off + PARK)))
    def middle(s, o, a, d):
        keep = s.m, s.cx, s.off; X, Y = s.map_at(*o); move = d * s.m; s.m = a * s.m / A; s.cx = X; s.off = TOP - Y / s.m
        try:
            for left in (False, True):
                try: x, y = s.blank(left, move); break
                except Exception:
                    if left: raise
        finally: s.m, s.cx, s.off = keep
        return s.send(((x, y), (x, y + move)), 260)
    def shift_by(s, move, push, first, across=0.0):
        was, wasx = s.off, s.cx; s.take(); shelf = s.shelf(); one = s.first()
        for left in (False, True):
            try: X, Y = s.blank(left, move, across); break
            except Exception:
                if left: raise
        r = s.send(((X, Y), (X + across, Y + move)), 260)
        if r < 0: return r
        s.moves = getattr(s, 'moves', 0) + 1; time.sleep(.1); s.off -= (move - push) / s.m; s.cx += across; last = None
        for _ in range(5):
            im = s.take(); d = s.settle(im, 60 if last is None else 25, first)
            if d is None and last is None:
                guess, gx = s.off, s.cx
                for part in (.25, .5, .75, 1):
                    s.off, s.cx = guess + (was - guess) * part, gx + (wasx - gx) * part; d = s.settle(im, 60, first)
                    if d is not None: break
                else: s.off, s.cx = guess, gx
            if d is not None and last is not None and abs(d[0]) + abs(d[1]) < 1.6: break
            last = d
        else:
            if s.b.touched(): return -1
            raise s.lost('挪了地图以后认不出挪到哪了')
        if (one ^ s.first()).sum() > 15 or np.abs(s.shelf() - shelf).max() > 14:
            s.drawn = getattr(s, 'drawn', 0) + 1; print(f'  拖地图以后栏里变了，收一下（第 {s.drawn} 次）', flush=True); r = s.settle_shelf()
            if r < 0: return r
            im = s.eye
        if first: s.keep(im, 2); s.ref = s.edges(s.world[2]); s.known.append(s.rows(s.band))
        return 1
    def shelf(s):
        x0, y0, x1, y1 = *s.low(0, 1550), *s.low(2800, 1602); a = np.asarray(s.eye.convert('L').resize((700, 13), Image.BILINEAR, (max(0, x0), y0, min(s.w, x1), y1)), dtype=np.float32); return a[:12].reshape(3, 4, 100, 7).mean((1, 3))
    def first(s):
        x0, y0, x1, y1 = *s.low(60, 1550), *s.low(240, 1598); return np.asarray(s.eye.resize((90, 24), Image.BILINEAR, (max(0, x0), y0, x1, y1)), dtype=np.int16).min(2) > 200
    def settle_shelf(s):
        X, Y = s.blank(True); r = s.b.play(f'0 60 {X:.1f} {Y:.1f} {X:.1f} {Y:.1f}')
        if r < 0: return r
        last = None
        for _ in range(8):
            time.sleep(.15); s.take(); now = s.shelf()
            if last is not None and np.abs(now - last).max() < 6: break
            last = now
        s.dirty = False; return 1
    def go(s, off, first=False, ok=None):
        ok = ok or (off - 40, off + 40); step = .8 * (s.hand[1] - s.hand[0])
        if s.dirty and not first:
            X, Y = s.blank(True); r = s.b.play(f'0 60 {X:.1f} {Y:.1f} {X:.1f} {Y:.1f}')
            if r < 0: return r
            s.dirty = False; time.sleep(.15)
        stuck = 0
        for _ in range(6):
            if ok[0] <= s.off <= ok[1]: return 1
            want = (s.off - off) * s.m; push = s.eaten if want > 0 else -s.eaten; move = max(-step, min(step, want + push)); was = s.off
            r = s.shift_by(move, push, first)
            if r < 0: return r
            went = (was - s.off) * s.m; short = (abs(move) - abs(went)) if went * move >= 0 else abs(move)
            stuck = stuck + 1 if abs(went) < 5 and abs(move) > 90 else 0
            if stuck == 2 and not ok[0] <= s.off <= ok[1]: raise s.lost(f'地图拖不动了：要 {off:.0f}，停在 {s.off:.0f}')
            if abs(went) >= 5 or abs(move) <= 90: s.eaten = min(70.0, max(0.0, short if abs(went) >= 5 else s.eaten + 30))
        raise s.lost(f'地图挪不到位：要 {off:.0f}，停在 {s.off:.0f}')
    def need(s, pts):
        R = [r for r in (s.fit(pts, False), s.fit(pts, True)) if r[0] <= r[1]]
        for off in (s.off, *s.ends()):
            for a, b in R:
                if a <= off <= b: return a, b
        return R[0] if R else s.fit(pts, True)
    def sees(s, x, y): a, b = s.rows(s.band); return a + 4 * A < y < b - 2 * A
    def presses(s, x, y):
        a, b = s.need([(x, y, True)]); return max(a, s.ceil) <= min(b, s.floor)
    def side(s, pts):
        for k, off in enumerate(s.ends()):
            for a, b in (s.fit(pts, False), s.fit(pts, True)):
                if a <= max(off - PARK, s.ceil) and min(off + PARK, s.floor) <= b: return k
        return None
    def turn(s, k):
        s.ensure(); off = s.ends()[k]
        if abs(s.off - off) > PARK: s.check(s.go(off, ok=(off - PARK, off + PARK)))
    def fit(s, pts, below):
        lo, hi = s.ceil - 6, s.floor + 6; a, b = s.hand; Q, K = s.menu_box(), s.save_box()
        for x, y, start in pts:
            X = (x - 1400) * s.m + s.cx; top, low = a, b
            if start:
                top = max(a, (.13 * s.h + 8) if s.far and X < .43 * s.w else .06 * s.h)
                x0, y0, x1, y1 = s.panel(); low = min(b, y0 - 8) if x0 - 10 < X < x1 + 10 else b
                if X > Q[0] - 20: top, low = (max(top, K[3] + 20), low) if below else (top, min(low, K[1] - 20))
            lo, hi = max(lo, y - low / s.m), min(hi, y - top / s.m)
        return lo, hi
    def reach(s, lo, hi):
        s.ensure()
        if lo > hi: raise s.lost('这一笔太长，一屏放不下')
        if lo <= s.off <= hi: return 1
        for off in sorted(s.ends(), key=lambda q: abs(q - s.off)):
            if lo <= off <= hi:
                a, b = max(lo, off - PARK), min(hi, off + PARK); return s.go(min(max(off, a + 4), b - 4) if b - a > 8 else (a + b) / 2, ok=(a, b))
        s.between = getattr(s, 'between', 0) + 1; T, L = s.ends(); mid = (T + L) / 2; pad = min(30, (hi - lo) / 3); return s.go(min(max(mid, lo + pad), hi - pad), ok=(lo, hi))
    def aim(s, *pts):
        if not s.on: return
        top, low = s.ceil + 3 + s.hand[0] / s.m, s.floor - 3 + s.hand[1] / s.m
        s.check(s.reach(*s.need([(x, q, False) for x, y in pts for q in (min(y, max(y - 70, top)), max(y, min(y + 70, low)))])))
    @staticmethod
    def check(r):
        import pad
        if r == -9: raise pad.Stopped('你点了停止')
        if r == -1: raise pad.Touched()
        if r < 0: raise pad.Unsafe(f'系统没有执行手势（{r}）')

    def spread(s, text, head, send):
        s.count = 0; before = getattr(s, 'moves', 0); s.ensure(); L = text.split(';'); keep = [q for q in L if q.startswith('@')]; L = [q for q in L if not q.startswith('@')]; i = 0
        while i < len(L):
            lo, hi, j = -1e9, 1e9, i
            while j < len(L):
                v = L[j].split()[head:]; g = s.grip(v) if head == 4 else None; a, b = s.need(s.on_map(v) + ([(*g, False)] if g else []))
                if max(lo, a) > min(hi, b) and j > i: break
                lo, hi, j = max(lo, a), min(hi, b), j + 1
            r = s.reach(lo, hi)
            if r >= 0 and head == 4 and getattr(s, 'moves', 0) > before: r = s.pick_up(L[i].split()[head:])
            if r < 0: return r
            r = send(';'.join([*keep, *(' '.join([*q.split()[:head], *s.path(q.split()[head:])]) for q in L[i:j])])); n = s.b.done() if head == 4 else 0
            if r < 0: s.count = i + n; return r
            s.count = i = j; s.dirty = False; before = getattr(s, 'moves', 0)
        return 1
    def grip(s, v):
        p = [float(q) for q in v]
        if len(p) < 4 or s.where(*p[:2]) != 'map': return None
        dx, dy = p[-2] - p[0], p[-1] - p[1]; n = max(abs(dx) / A, 1e-6); return p[0] - 2 * dx / n, p[1] - 2 * dy / n - 4
    def pick_up(s, v):
        g = s.grip(v)
        if g is None: return 1
        for X, Y in (s.blank(True), s.map_at(*g)):
            r = s.b.play(f'0 60 {X:.1f} {Y:.1f} {X:.1f} {Y:.1f}')
            if r < 0: return r
            time.sleep(.3)
        return 1
    def on_map(s, v):
        p = [(float(v[i]), float(v[i+1])) for i in range(0, len(v) - 1, 2)]; a = p[0]; out = []; tray = s.where(*a, None) == 'tray'
        for k, (x, y) in enumerate(p):
            if tray and k < len(p) - 1: continue
            if s.where(x, y, a) == 'map' and not s.outside(x, y, FAR): out.append((x, y, k == 0))
        return out
    def done(s): return s.count if s.on else s.b.done()
    def paced(s, text): s.held = None; return s.spread(text, 4, s.b.paced) if s.on else super().paced(text)
    def flow(s, text): s.held = None; return s.spread(text, 4, s.b.flow) if s.on else super().flow(text)
    def play(s, text):
        s.held = None; L = [q.split() for q in text.split(';')]
        if len(L) > 1 and float(L[1][0]) < float(L[0][1]):
            if s.on: s.join()
            return super().play(text)
        if not s.on: return super().play(text)
        tray = False
        for v in L:
            p = [float(q) for q in v[2:]]
            if p[1] >= 1536 and abs(p[-2] - p[0]) > 200: s.dirty = True; tray = True
        r = s.spread(text, 2, s.b.play) if all(s.on_map(v[2:]) for v in L) else super().play(text)
        if r >= 0 and any(s.where(float(v[2]), float(v[3]), None) == 'map' and abs(float(v[-1]) - float(v[3])) + abs(float(v[-2]) - float(v[2])) > 60 for v in L): s.sure = False
        if tray: s.mine = s.mine or s.sure; s.sure = False
        return r
    def resume(s): s.held = None; s.sure = s.sure and not s.on; s.mine = False; return s.b.resume()
    def calm(s, ms):
        r = s.b.calm(ms)
        if r: s.held = None; s.sure = s.sure and not s.on; s.mine = False
        return r
    def sweep(s, again=2):
        s.ensure(); T, L = s.ends(); dim = s.DIM * s.h / s.m; mid = (T + L) / 2; far = s.far and T + s.band[1] / s.m < L + dim; order = [T, *([mid] if far else []), L]; seen = {}; shots = {}
        if abs(s.off - T) >= abs(s.off - L): order.reverse()
        for off in order:
            if off == mid: s.check(s.go(mid, ok=(mid - PARK, mid + PARK)))
            elif (s.off > s.top_off()) if off == T else (s.off < s.low_off()): s.check(s.go(off, ok=(-1e9, s.top_off()) if off == T else (s.low_off(), 1e9)))
            for _ in range(6):
                im = s.take()
                if s.shut(im): break
                if s.b.touched(): s.check(-1)
                time.sleep(.4)
            else: raise s.lost('对账时画面被别的东西盖住了')
            d = s.settle(im, 25)
            if d is None or abs(d[0]) + abs(d[1]) > 6: raise s.lost('对账时地图的位置对不上')
            if not s.within():
                if not again: raise s.lost('对账时地图左右没看全')
                s.check(s.pull_in()); return s.sweep(again - 1)
            for k in (1, 2): s.keep(im, k)
            seen[off] = s.rows(s.band); shots[off] = im, s.off, s.cx
        seen = seen[T], seen[L]
        if s.far:
            here = s.off, s.cx; s.world.pop(1)
            for off in (L, T, *([mid] if far else [])): im, s.off, s.cx = shots[off]; s.keep(im, 1, rows=(seen[0][1] - 12, seen[1][0] + dim) if off == mid else None)
            im = shots[order[-1]][0]; s.off, s.cx = here
        if seen[0][0] > s.top_off() + s.band[0] / s.m + 1 or seen[1][0] < s.low_off() + s.band[0] / s.m - 1 or seen[0][1] < seen[1][0]: raise s.lost('对账时上下两屏没接上')
        return im
