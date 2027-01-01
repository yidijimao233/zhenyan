import collections, json, os, queue, threading, time
import numpy as np
from PIL import Image
import cam, digits, flow, main
from droid import blocks
from quick import *

HOME = os.environ.get('COC_HOME') or RUN
STD = os.path.join(HOME, 'tray_std.json')
SHOWN = 9
UP = 60


class Off(Exception):
    pass


_AT = np.arange(0, tray.PITCH, .5); _GAP = _AT[:, None] + np.arange(11) * tray.PITCH; _IN = (_GAP > 4) & (_GAP < 1396); _GAP = np.where(_IN, _GAP, 10).astype(int)
def cells(im):
    a = np.asarray(im.crop((0, 772, 1400, 905)))[[6, 7, 8, 120, 122, 124]].astype(np.int16); col = ((a[..., 2] > 140) & (a[..., 2] > a[..., 0] + 15)).mean(0); c = np.r_[0, np.cumsum(col)]
    o = _AT[np.argmin(np.round(((c[_GAP + 3] - c[_GAP - 2]) * _IN).sum(1) / _IN.sum(1), 6))]; xs = [o + (k + .5) * tray.PITCH for k in range(-1, 11)]
    return [x for x in xs if tray.HALFW <= x <= 1399 - tray.HALFW and col[max(0, int(x - 60)):min(1400, int(x + 60))].mean() > .5]
def letters(num, im, x, t):
    x = int(round(x)); a = np.asarray(im.crop((x - 40, 774, x + 40, 801)), dtype=np.float32).min(2); d = np.diff(np.pad((a > t).astype(np.int8), ((0, 0), (1, 1))), axis=1)
    rows, left = np.nonzero(d == 1); right = np.nonzero(d == -1)[1]; runs = list(zip(rows.tolist(), left.tolist(), right.tolist())); top = list(range(len(runs)))
    def root(i):
        while top[i] != i: i = top[i]
        return i
    first = 0
    for i, (r, l, e) in enumerate(runs):
        while runs[first][0] < r - 1: first += 1
        for j in range(first, i):
            if runs[j][0] == r - 1 and l <= runs[j][2] and runs[j][1] <= e: top[root(j)] = root(i)
    parts = collections.defaultdict(list); out = []; text = ''; merged = 0
    for i, q in enumerate(runs): parts[root(i)].append(q)
    for g in parts.values():
        y, z = min(q[0] for q in g), min(q[1] for q in g); h, w = max(q[0] for q in g) - y + 1, max(q[2] for q in g) - z
        if h >= 8 and (h > 19 or w > 17): merged = max(merged, 1 if w > 60 else 2)
        if sum(q[2] - q[1] for q in g) >= 14 and 8 <= h <= 19 and 3 <= w <= 17: out.append((z, y, w, h))
    for z, y, w, h in sorted(out):
        q = np.abs(num.v - np.asarray(Image.fromarray(a[y:y+h, z:z+w]).resize((12, 16), Image.BILINEAR))).mean((1, 2)); i = int(q.argmin()); text += num.k[i] if q[i] < 45 else ''
    return text, merged
class _Letters:
    def __init__(s, num): s.num = num
    def one(s, im, x, t): return letters(s.num, im, x, t)
def count(num, im, x):
    return digits.Reader.read(_Letters(num), im, x)
def frozen(a, b):
    return bool(np.abs(a - b).max() <= .5)
def drift(ref, im, spots, R=8):
    out = []
    for x0, y0, x1, y1 in spots:
        b = cam.edge(np.asarray(im.crop((x0 - R - 1, y0 - R - 1, x1 + R + 1, y1 + R + 1)).convert('L'), dtype=np.float32))[1:-1, 1:-1]; a = ref[y0:y1, x0:x1]; a = a - a.mean(); h, w = a.shape
        c = np.fft.irfft2(np.fft.rfft2(b) * np.conj(np.fft.rfft2(a, b.shape)), b.shape)[:2*R+1, :2*R+1]; S, S2 = (np.pad(q.astype(np.float64), ((1, 0), (1, 0))).cumsum(0).cumsum(1) for q in (b, b * b)); box = lambda I: I[h:, w:] - I[:-h, w:] - I[h:, :-w] + I[:-h, :-w]
        n = c / np.sqrt(np.maximum(box(S2) - box(S) ** 2 / (h * w), 1e-3) * (a ** 2).sum()); j, i = np.unravel_index(n.argmax(), n.shape); s = n[j, i]; sub = lambda m, q: .5 * (m - q) / (m - 2 * s + q + 1e-9)
        out.append((2 * (i - R + (sub(n[j, i-1], n[j, i+1]) if 0 < i < 2*R else 0)), 2 * (j - R + (sub(n[j-1, i], n[j+1, i]) if 0 < j < 2*R else 0)), float(s)))
    return out
def _ready(b): return b.shape, np.fft.rfft2(b), *(np.pad(q.astype(np.float64), ((1, 0), (1, 0))).cumsum(0).cumsum(1) for q in (b, b.astype(np.float64) ** 2))
def _match(B, t, floor=1.0):
    shape, F, S, S2 = B; a = t - t.mean(); h, w = a.shape; c = np.fft.irfft2(F * np.conj(np.fft.rfft2(a, shape)), shape)[:shape[0]-h+1, :shape[1]-w+1]; box = lambda I: I[h:, w:] - I[:-h, w:] - I[h:, :-w] + I[:-h, :-w]
    return c / np.sqrt(np.maximum(box(S2) - box(S) ** 2 / (h * w), floor) * (a ** 2).sum())
def _top(n): j, i = np.unravel_index(n.argmax(), n.shape); return float(n[j, i]), i, j
def rough(half, spots):
    def small(d): cur = view.edge(np.asarray(Image.fromarray(half).resize((1400 // d, 920 // d), Image.BILINEAR))).copy(); cur[760 // d:] = 0; return cur
    four = _ready(small(4)); two = small(2)
    for _, A, O, REF in view.REFS:
        best = None
        for d, fs in ((4, np.arange(.88, 1.121, .02)), (2, None)):
            if d == 2:
                if best is None: break
                fs = best[1] + np.arange(-.02, .021, .01); near = best[2:]; best = None
            for f in fs:
                r = view.edge(np.asarray(REF.resize((round(1400 * f / d), round(920 * f / d)), Image.BILINEAR), dtype=np.float32)); hits = []
                for spot in spots:
                    q = [round(k * f / d) for k in spot]; t = r[q[1]:q[3], q[0]:q[2]]; x = y = 0
                    if d == 4: B = four
                    else: x, y = (max(0, int(q[i] + near[i] / 4) - 14) for i in (0, 1)); B = _ready(two[y:y + t.shape[0] + 28, x:x + t.shape[1] + 28])
                    s, i, j = _top(_match(B, t)); hits.append((s, 2 * d * (x + i - q[0]), 2 * d * (y + j - q[1])))
                err = abs(hits[0][1] - hits[1][1]) + abs(hits[0][2] - hits[1][2]); s = min(h[0] for h in hits)
                if err < 14 * d and (best is None or s > best[0]): best = s, f, (hits[0][1] + hits[1][1]) / 2, (hits[0][2] + hits[1][2]) / 2
        yield A, O, REF, best
def calibrate(im, spots):
    half = view.gray(im); why = None
    for A, O, REF, best in rough(half, spots):
        if best is None or best[0] < .45: why = f'认不出镜头 {best}'; continue
        s, f, dx, dy = best; a = A * f; guess = O[0] * f + dx, O[1] * f + dy; c = guess[1] + 33 * a; out = None
        for k in (a, a - .3, a + .3, a - .6, a + .6):
            try: r = view.lock_to_tiles(im, view.fixed_view(guess[0] / 2, (c - 33 * k) / 2, k / 2), 'checker')
            except Exception: continue
            if out is None or r.residual < out.residual: out = r
            if out.residual < .03: break
        if out is None: why = '地砖看不清'; continue
        ox, oy, a2 = (2 * q for q in view.to_fixed_view(out.projection)); print(f'  锁地砖：残差 {out.residual:.3f}', flush=True)
        if out.residual > .06 or abs(ox - guess[0]) > 14 or abs(oy + 33 * a2 - c) > 12: why = f'地砖对不上 {out.residual:.3f}'; continue
        view.now.update(ref=view.edge(half), o=(ox, oy), a=a2); return view.fixed_view(ox, oy, a2)
    raise view.Lost(f'没见过的场景 {why}')
def align(im, spots):
    half = view.gray(im); now = view.edge(half); why = None
    for A, O, REF, best in rough(half, spots):
        if best is None or best[0] < .45: why = f'认不出镜头 {best}'; continue
        s, f, dx, dy = best; r = view.edge(np.asarray(REF.resize((round(1400 * f), round(920 * f)), Image.BILINEAR), dtype=np.float32)); M, v, low = [], [], 1.0
        for x0, y0, x1, y1 in spots:
            q = [round(k * f) for k in (x0, y0, x1, y1)]; t = r[q[1]:q[3], q[0]:q[2]]; X, Y = q[0] + round(dx / 2) - 9, q[1] + round(dy / 2) - 9
            if X < 0 or Y < 0: break
            n = _match(_ready(now[Y:Y + t.shape[0] + 18, X:X + t.shape[1] + 18]), t, 1e-3); z, i, j = _top(n); low = min(low, z); sub = lambda m, p: .5 * (m - p) / (m - 2 * z + p + 1e-9)
            ex = i + (sub(n[j, i-1], n[j, i+1]) if 0 < i < n.shape[1] - 1 else 0); ey = j + (sub(n[j-1, i], n[j+1, i]) if 0 < j < n.shape[0] - 1 else 0); cx, cy = (x0 + x1) / 2, (y0 + y1) / 2; M += [[cx, 1, 0], [cy, 0, 1]]; v += [X + ex + cx * f - q[0], Y + ey + cy * f - q[1]]
        if len(M) < 4: why = '场景露得不全'; continue
        z = np.linalg.lstsq(np.array(M), np.array(v), rcond=None)[0]; off = float(np.abs(np.array(M) @ z - v).max())
        if low < .45 or off > 1 or abs(z[0] - f) > .02: why = f'两处场景说法不一 {low:.2f} {off:.2f}'; continue
        o, a = (float(O[0] * z[0] + 2 * z[1]), float(O[1] * z[0] + 2 * z[2])), float(A * z[0]); view.now.update(ref=now, o=o, a=a); return view.fixed_view(*o, a)
    raise view.Lost(f'没见过的场景 {why}')


class Fast(Quick):
    SETTLE = .12
    SHORT = 7
    FILL = 60
    MENU = .26
    mend = False
    fast = False; std = kin = None; fill = (); big = None; seen_at = still_at = 0.0; ledger = False; why = ''; lean = 0.0; leaned = 0; bad = 0

    def later(s, delay, work, full=False):
        box = queue.Queue(1); s.clock = 0.0, 0.0
        def run():
            try:
                if delay > 0: time.sleep(delay)
                a = time.time(); im = s.p.eye(full); b = time.time(); r = work(im); s.clock = b - a, time.time() - b; box.put((r, None))
            except BaseException as e: box.put((None, e))
        if getattr(s.p.b, 'solo', False): run()
        else: threading.Thread(target=run, daemon=True).start()
        return box
    @staticmethod
    def take(box):
        r, e = box.get()
        if e: raise e
        return r

    def load(s):
        try: q = json.load(open(STD, encoding='utf-8')); s.std = [list(c) for c in q['cells']] if q['lib'] == [s.t.mark, len(s.t.names)] else None; s.bad = q.get('bad', 0); s.kin = q.get('kin') if s.std else None
        except (OSError, ValueError, KeyError, TypeError): s.std = s.kin = None
        return s.std
    def keep(s, bad):
        s.bad = bad; tmp = STD + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f: json.dump({'lib': [s.t.mark, len(s.t.names)], 'cells': s.std, 'bad': bad, 'kin': s.kin}, f)
        os.replace(tmp, STD)
    def stale(s, im=None):
        try:
            if im is None or s.outdated(im) or s.bad: os.remove(STD)
            else: s.keep(s.bad + 1)
        except OSError: pass
    def outdated(s, im):
        now = {k: c for k, n, c in s.slots}
        for x, k, n, d in s.t.read(im):
            if n in ('?', '其他') or not 60 < x < 1330: continue
            if k not in s.first or now.get(k) == s.first[k][1] and count(s.num, im, x) not in (None, now[k]): return True
        return False
    def record(s):
        s.unread = False; s.inventory()
        if s.strangers or s.unread: raise P.Miss('栏里有没见过的图标，或者数目读不清，标准图先不记')
        s.std = [[int(k), n, int(c)] for k, (n, c) in sorted(s.slots.items(), key=lambda q: s.t.rank[q[0]])]
        s.kin = {str(k): [int(i) for i in np.flatnonzero(s.t.compare(s.t.icons[k]) < 46)] for k, n, c in s.std}; s.keep(0); tray.home(s.p); print('  记了一份建筑栏标准图', len(s.std), '格', flush=True)
    def spot(s, j): return 2 * (tray.FIRST + tray.PITCH * j)
    @staticmethod
    def tilt(xs):
        d = (xs[0] - tray.FIRST + tray.PITCH / 2) % tray.PITCH - tray.PITCH / 2 if xs else 0.0; return d if abs(d) > .8 else 0.0
    def tray_is(s, im, want, busy=None):
        xs = cells(im); s.why = ''; s.lean = s.tilt(xs)
        if not xs: s.why = '看不见栏'; return None
        if s.lean: s.why = f'歪了 {s.lean:.0f}'; return None
        spot = lambda x: round((x - tray.FIRST) / tray.PITCH); out = []; n = min(len(want), SHOWN)
        r = s.glimpse(im, xs, want, busy) or {spot(q[0]): q for q in s.t.read(im)}
        for j, (k0, n0, c0) in enumerate(want[:n]):
            if j == busy: out.append(None); continue
            if j not in r: s.why = f'第 {j+1} 格看不见'; return None
            x, k, m, d = r[j]; q = count(s.num, im, x) or 1; out.append(q)
            if (k != k0 or m == '?') and not (n0.startswith('wall') and m.startswith('wall')): s.why = f'第 {j+1} 格该是 {n0}，看着是 {m}'; return None
            if q != c0: s.why = f'第 {j+1} 格 {n0} 该剩 {c0}，看着是 {q}'; return None
        if n < SHOWN and n in r and r[n][2] != '其他': s.why = f'第 {n+1} 格该是陷阱，看着是 {r[n][2]}'; return None
        return out
    def glimpse(s, im, xs=None, want=(), busy=None):
        xs = cells(im) if xs is None else xs; a = np.asarray(im.crop((0, tray.TOP, 1400, tray.BOT)), dtype=np.float32); w = tray.HALFW + 7; out = {}
        for x in xs[:SHOWN]:
            c, j = int(round(x)), round((x - tray.FIRST) / tray.PITCH)
            if j == busy: continue
            if c - w < 0 or c + w > 1400: return None
            row = s.kin.get(str(want[j][0])) if s.kin and j < len(want) else None; D = s.differ(a[:, c-w:c+w], row); b = int(D.argmin()); k = s.t.order[row[b] if row else b]; ok = D[b] < tray.MOVING.get(s.t.names[k], 18); out[j] = (x, k, s.t.names[k] if ok else '?', float(D[b]))
            if j < len(want) and (k != want[j][0] or not ok): return None
        return out
    def differ(s, a, row=None):
        if row is None: return s.t.compare(a)
        w = a.shape[1] - 14; v = np.stack([a[1::3, 7+d:7+d+w][:, 1::3].reshape(-1) for d in range(-7, 8)]); return np.stack([np.abs(v - s.t.lib[i]).mean(1).min() for i in row])
    def straighten(s):
        print(f'  栏歪了 {s.lean:.0f}，甩回开头', flush=True); s.leaned += 1; tray.fling(s.p, 1); s.seen_at = time.time() + .3
    def surplus(s, im):
        r = s.t.read(im); now = {k: c for k, n, c in s.slots}; R = s.t.rank; out = {}; j = 0
        if not r or abs(r[0][0] - tray.FIRST) > .8: return None
        for x, k, n, d in r[:SHOWN]:
            if n == '其他': return out if j == len(s.slots) else None
            q = count(s.num, im, x); due = s.slots[j] if j < len(s.slots) else None
            if n == '?' or q is None: return None
            if due and k == due[0]:
                j += 1
                if q == due[2]: continue
                more = q - due[2]
            elif k not in now and (due is None or R[k] < R[due[0]]): more = q
            else: return None
            if not 0 < more <= s.first.get(k, ('', 0))[1] - now.get(k, 0): return None
            out[k] = more
        return out if len(r) >= SHOWN or j == len(s.slots) else None

    def wipe(s):
        for f in ('glance.png', 'glance2.png', 'glance3.png', 'halt.png'):
            try: os.remove(f'{RUN}/{f}')
            except OSError: pass
        for again in (True, False):
            try: return s.wipe_quick(2.5 if again else 6)
            except P.Miss as e:
                if not again: raise
                print('  清空没走顺，再来一次：', e, flush=True); s.trouble.append(f'清空再来了一次：{e}')
                if P.asks(s.p.half()): s.p.raw(f'd 0 1690 1145;w {UP};u 0', '确定收集全部'); time.sleep(.5)
    def wipe_quick(s, limit):
        p = s.p; s.fast = s.empty = False; view.now.pop('proof', None); st = p.state_of(p.recent(.8))
        for _ in range(3):
            if st != 'other': break
            time.sleep(.2); st = p.state()
        if s.load() is None or st == 'other': return s.wipe_slow()
        if st == 'closed':
            try: im = s.open_menu(p.recent(.8))
            except Off: return s.wipe_slow()
        else: im = p.recent(.8)
        if P.only_on(im): return s.wipe_slow()
        if not P.is_empty(im):
            p.raw(f'd 0 2540 226;w {UP};u 0', '移除全部'); time.sleep(.12); s.until(P.asks, limit, '确认框'); p.raw(f'd 0 1690 1145;w {UP};u 0', '确定收集全部'); time.sleep(.1)
        s.shrink(859, 760); s.early = None
        def look(im):
            for how in (align, calibrate):
                try: return how(im, view.SPOTS_MENU), dict(view.now)
                except view.Lost as e: print('  菜单开着没对上：', str(e)[:100], flush=True)
        s.eyebox = s.later(.05, look); time.sleep(.12); s.see_empty(); p.raw(f'd 0 2202 570;w {UP};u 0', '收菜单'); im = s.until(lambda q: p.state_of(q) == 'closed', limit, '菜单收起')
        want = [(k, n, c) for k, n, c in s.std]; p.opened = p.only = False
        for look in range(4):
            if s.tray_is(im, want) is not None: s.fast = True; p.see_idle(im); s.bare_map = im; return
            if look < 2: time.sleep(.12); im = p.half()
            elif look == 2: im = tray.home(p)
        print('  清空后和标准图对不上，按老办法来', flush=True); s.trouble.append('清空后和标准图对不上'); s.take(s.eyebox); s.stale(); s.wipe_slow()
    def see_empty(s):
        if not view.now.get('deep') or s.p.home: return
        n = 0
        for _ in range(4):
            n = n + 1 if P.is_empty(s.p.half()) else 0
            if n > 1: s.empty = True; return
    def shrink(s, a, b):
        ops = [f'd 0 350 {a}', f'd 1 2050 {a}', 'w 50']
        for i in range(1, 11): r, y = 850 - 79 * i, a + (b - a) * i / 10; ops += [f'm 0 {1200 - r} {y:.1f} 1 {1200 + r} {y:.1f}', 'w 16']
        s.p.touch(';'.join([*ops, 'w 100', 'u 1', 'u 0']), '缩到最小', ('open', 'other'))
    def wipe_slow(s):
        super().wipe(); s.eyebox = None
        try:
            if not s.std or s.tray_is(s.p.recent(1.0), [tuple(q) for q in s.std]) is None: s.record()
            s.fast = True
        except (P.Miss, OSError) as e: print('  标准图没记成', e, flush=True)
    def area(s):
        if not s.fast or s.eyebox is None: return super().area()
        s.early = s.take(s.eyebox); G = s.early and s.carry(*s.early, s.bare_map); s.p.check()
        if not G: print('  对场景的那张图和现在的画面对不上，重认', flush=True); s.early = None; s.eyetime = 0; s.eye = threading.Thread(target=lambda: None); s.eye.start(); return super().area()
        ox, oy, a = view.to_fixed_view(G); view.now.update(o=(ox, oy), a=a, ref=view.edge(view.gray(s.bare_map)), im=s.bare_map)
        d = 760 - 33 * a - oy; print(f'  缩完停在：一格半宽 {a:.2f}，横着 {ox:.0f}，离正中 {-d:.0f}', flush=True)
        if abs(d) > 25 or not view.seen_all(): G = view.center(s.p, G); s.p.check()
        s.fits(); s.G = s.G0 = s.Gb = G; s.save_cam(); s.lap('认区域：对上了认过的场景')
    def save_cam(s):
        im = s.base = view.now['im']; z = {'o': view.now['o'], 'a': view.now['a'], 'ok': True}
        def go():
            try:
                for f in ('base.png', 'ref.png'): im.save(f'{RUN}/{f}')
                json.dump(z, open(RUN + '/cam.json', 'w'))
            except OSError as e: print('  记录图没存成', e, flush=True)
        if getattr(s.p.b, 'solo', False): go()
        else: threading.Thread(target=go, daemon=True).start()
    def carry(s, G, was, im):
        q = drift(was['ref'], im, view.SPOTS_MENU); M = np.array([r for x0, y0, x1, y1 in view.SPOTS_MENU for r in ((1, 0, x0 + x1), (0, 1, y0 + y1))], dtype=float); v = np.array([k for d in q for k in d[:2]]); z = np.linalg.lstsq(M, v, rcond=None)[0]
        if min(d[2] for d in q) < .6 or np.abs(M @ z - v).max() > 1 or abs(z[2]) > .01: return None
        ox, oy = was['o']; return view.fixed_view(ox + z[0] + z[2] * ox, oy + z[1] + z[2] * oy, was['a'] * (1 + z[2]))

    def steps_of(s, chains, x):
        out = []
        for a, L in chains:
            out.append(drop(s.G, x, 1, *a)); out += [leg(s.G, e, d, k) for e, d, k in s.walk(a, L)]
        return out
    def quick_walls(s, W, road):
        if not s.fast: return super().quick_walls(W, road)
        try: return s.fast_walls(W, road)
        except pad.Touched: s.start_over()
    def start_over(s):
        s.fast = s.ledger = False; s.p.settle_down(); raise Restart('屏幕被碰了')
    def fast_walls(s, W, road):
        chains, small = s.reachable(road); s.slots = [list(q) for q in s.std]; walls = [q for q in s.slots if q[1].startswith('wall')]; s.wall_have = sum(q[2] for q in walls); s.W = [q[1] for q in sorted(walls, key=lambda q: -q[2])]
        json.dump({q[1]: q[2] for q in walls}, open(RUN + '/have.json', 'w')); big = max(walls, key=lambda q: q[2]); used = 0; batches = [[]]; s.first = {k: (n, c) for k, n, c in s.std}
        for a, L in chains:
            n = 1 + sum(k for _, k in L)
            if big[2] - used < n + 5: small += cells_of((a, L)); continue
            batches[-1].append((a, L)); used += n
            if len(batches) == 1 and sum(1 + len(q[1]) for q in batches[0]) > 12: batches.append([])
        for c in sorted(batches[1] if len(batches) > 1 else (), key=lambda c: len(cells_of(c))):
            if len(small) >= sum(q[2] for q in walls if q is not big) + s.FILL or len(cells_of(c)) > s.SHORT: break
            batches[1].remove(c); small = sorted([*small, *cells_of(c)], key=sum)
        s.sent_chains = [c for b in batches for c in b]; batches = [b for b in batches if b]; ops = []; s.big = big
        def singles():
            nonlocal small
            for q in sorted((q for q in walls if q is not big), key=lambda q: -s.slots.index(q)):
                part, small = small[:q[2]], small[q[2]:]; x = s.spot(s.slots.index(q)); ops.extend(drop(s.G, x, 1, *c) for c in part); q[2] -= len(part)
            if ops: flow.send(s.p, ops, '单放城墙'); s.shift()
        for i, b in enumerate(batches):
            flow.send(s.p, s.steps_of(b, s.spot(s.slots.index(big))), f'城墙第 {i+1} 批'); big[2] -= sum(len(cells_of(c)) for c in b); x = s.spot(s.slots.index(big)) / 2
            see = lambda im: (count(s.num, im, x), s.off_camera(im), blocks(im), s.tilt(cells(im))); box = s.later(.08, see)
            if i and i == len(batches) - 1: singles()
            got, far, old, s.lean = s.take(box); look = lean = 0; t = time.time()
            while look < 3 and time.time() - t < 10 and not (got == big[2] and far is False):
                if far is False and s.lean and lean < 3: lean += 1; look = 0; s.straighten()
                time.sleep(max(.15, s.still_at - time.time(), s.seen_at - time.time())); x = s.spot(s.slots.index(big)) / 2; im = s.p.eye(); got, far, now, s.lean = see(im); look += frozen(old, now) is False; old = now
            if far is not False or got is None or abs(got - big[2]) > (40 if i else 2): s.keep_shots(im, name='halt')
            if far is not False: raise Again('有一笔没抓住箭头，把地图拖走了，后面的都偏了' if far else '连着几张都看不清地图')
            if got is None or abs(got - big[2]) > (40 if i else 2): raise Again(f'城墙第 {i+1} 批：该剩 {big[2]} 块，实际 {got} 块')
            if got != big[2]: s.trouble.append(f'城墙第 {i+1} 批差 {got - big[2]} 块'); big[2] = got
        if not ops: singles()
        s.fill = small; s.walls_out = False; s.lap(f'城墙 {len(s.sent_chains)} 笔，留 {len(small)} 块填空'); return []
    def off_camera(s, im):
        at = s.G.tile_to_pixel(0, 0); d = tuple(float(at[i]) - view.now['o'][i] for i in (0, 1))
        for spots in (cam.PATCH, view.CORNERS):
            r = view.verdict(drift(view.now['ref'], im, spots), d)
            if r is not None: return not r
        r = view.stayed(im, s.G); return None if r is None else not r
    def shift(s):
        n = len(s.slots); left = s.slots.index(s.big) if s.big in s.slots else 0; s.slots = [q for q in s.slots if q[2] > 0]
        if len(s.slots) < n: s.seen_at = time.time() + s.SETTLE
        if s.big in s.slots and s.slots.index(s.big) < left: s.still_at = time.time() + .2

    def quick_buildings(s, B):
        if not s.fast: return super().quick_buildings(B)
        try: return s.fast_buildings(B)
        except pad.Touched: s.start_over()
        finally: s.tell_looks()
    def fast_buildings(s, B):
        todo = collections.defaultdict(list); need = {}; s.back = collections.Counter(); s.rest = {}; done = []
        for b in sorted(B, key=lambda b: b['tx'] + b['ty']): todo[b['type']].append(b)
        for k, n, c in s.slots:
            if not n.startswith('wall'): need[k], todo[n] = todo[n][:c], todo[n][c:]
        extra = [b for v in todo.values() for b in v]; left = lambda: [b for v in need.values() for b in v] + extra
        last = []; s.risky = []; s.looks = []; walled = False
        def pair(batch):
            q = [b['type'] for _, b in batch[:2]]; return q if len(set(q)) == 2 and building_size(q[0]) == building_size(q[1]) else []
        def fill(n):
            part = s.fill[:min(n, s.big[2])]
            if not part: return
            nonlocal walled
            time.sleep(max(0.0, s.still_at - time.time())); flow.send(s.p, [drop(s.G, s.spot(s.slots.index(s.big)), 1, *c) for c in part], '填空的墙'); s.fill = s.fill[len(part):]; s.big[2] -= len(part); walled = True
        try:
            for turn in range(90):
                view9 = s.slots[:SHOWN]; batch = [(j, b) for j in reversed(range(len(view9))) for b in need.get(view9[j][0], ())]
                stuck = not batch and any(need.values())
                if not batch and not stuck and s.fill and s.big[2] > 0: fill(len(s.fill)); s.shift(); continue
                if turn and not (s.fill and s.big[2] > 6): s.p.tap(*P.BLANK, '点空地')
                s.seen_at = max(s.seen_at, time.time() + .1 * bool(turn))
                was = old = None; found = same = False; look = lean = 0; t = time.time()
                while look < 6 and time.time() - t < 12:
                    busy = view9.index(s.big) if old is None and s.big in view9 and s.fill and s.big[2] > 6 else None; want = [tuple(q) for q in s.slots]
                    box = s.later(max(0.0 if old is None else .12, s.seen_at - time.time()), lambda im: (im, s.off_camera(im), s.tray_is(im, want, busy), blocks(im)))
                    while busy is not None and box.empty() and s.fill and s.big[2] > 6: fill(4)
                    im, far, got, now = s.take(box); same = old is not None and frozen(old, now); old = now; s.looks.append((turn + 1, time.time() - t, *s.clock, '同一帧' if same else '地图动了' if far else '看不清地图' if far is None else s.why))
                    if same: continue
                    if far is False and s.lean and got is None and lean < 3: lean += 1; s.straighten(); continue
                    look += 1
                    if far and look > 1: raise Again('摆建筑的时候地图被拖动了，前面的都偏了')
                    if far is not False: continue
                    if got is not None: break
                    more = s.surplus(im) if busy is None else None
                    if more and more == was: s.put_back(more, last); last = []; found = True; break
                    if more is None and busy is None and look >= 2 and not lean: lean = 1; s.straighten()
                    was = more
                else:
                    if same: raise Again('游戏卡住了，等了 12 秒没缓过来')
                    s.keep_shots(im, name='halt'); s.stale(im); raise Again(f'建筑栏第 {turn+1} 屏和算的不一样：{s.why}')
                if found: continue
                last = []
                if stuck: raise Off('要放的在后面，前面剩的种类太多，得翻栏')
                if not batch: s.ledger = True; s.bare_end = im; break
                if walled: s.risky += pair(batch)
                walled = False; flow.send(s.p, [drop(s.G, s.spot(j), building_size(b['type']), b['tx'], b['ty']) for j, b in batch], '连放建筑')
                for j, b in batch: view9[j][2] -= 1; need[view9[j][0]].remove(b); done.append(b); last.append(b)
                s.shift()
        except Off as e: print('  !! 快车道：', e, flush=True); s.trouble.append(f'快车道：{e}'); return s.hand_over(left(), done)
        s.placed = collections.defaultdict(list)
        for b in done: s.placed[b['type']].append(b)
        if s.bad: s.keep(0)
        s.todo = extra; s.at_start = True; s.ready(); s.lap(f'建筑 {len(done)} 座')
    def tell_looks(s):
        print('  每屏看图', ' '.join(f'{n}:{t:.2f}({a:.2f}+{b:.2f}){w}' for n, t, a, b, w in s.looks), flush=True)
    def put_back(s, more, last):
        for k, q in more.items():
            n = s.first[k][0]; slot = next((c for c in s.slots if c[0] == k), None)
            if slot: slot[2] += q
            else: s.slots = sorted([*s.slots, [k, n, q]], key=lambda c: s.t.rank[c[0]])
        names = collections.Counter()
        for k, q in more.items(): names[s.first[k][0]] += q
        names = dict(names); s.trouble.append(f'栏里多剩了 {names}'); print('  栏里多剩了', names, '，记下来接着放', flush=True)
        if any(not n.startswith('wall') for n in names) and len({b['type'] for b in last}) > 1: s.unsure = [*s.unsure, *(b['type'] for b in last)]
        if any(n.startswith('wall') for n in names): s.unsure = [*s.unsure, *s.risky]; s.risky = []
    def ready(s):
        s.rest = {}
        for k, n, c in s.slots: s.rest[n] = s.rest.get(n, 0) + c
        s.tally = {k: (n, c) for k, n, c in s.slots}
    def hand_over(s, B, done):
        s.fast = s.ledger = False; walls = list(s.fill); s.fill = ()
        tray.home(s.p); stock = s.wall_stock(False)
        while walls and stock:
            n = max(stock, key=lambda n: stock[n][1]); part, walls = walls[:stock[n][1]], walls[stock[n][1]:]
            s.p.many([drop(s.G, stock[n][0], 1, *c) for c in part], '单放城墙'); stock = s.wall_stock(False)
        keep = s.first; s.walls_out = False; s.strip = None; super().quick_buildings(B)
        s.first = {**keep, **{k: v for k, v in s.first.items() if k not in keep}}
        for b in done: s.placed[b['type']].append(b)

    risky = ()
    def settle(s, B, W):
        r = s.settle_once(B, W)
        if getattr(s, 'wall_short', 0) > 0 and s.risky: s.unsure = [*s.unsure, *s.risky]; s.risky = []
        return r
    def settle_once(s, B, W):
        if s.ledger:
            s.ledger = False
            try: r = s.glance(B, W)
            except (Off, P.Miss) as e: print('  快速对账没成：', e, flush=True); r = None; s.tidy()
            if r is not None: return r
        s.fast = False; return super().settle(B, W)
    def glance(s, B, W):
        t = [time.time()]; s.G0 = s.G; s.bare = set(); lack = max(0, len(W) - s.wall_have); s.spare_walls = max(0, s.wall_have - len(W)); full = B; B = [b for b in full if not any(b is m for m in s.todo)]
        im = s.snap(); t.append(time.time()); im2 = s.p.eye(True); t.append(time.time()); s.small2 = im2.reduce(2); box = queue.Queue(1); solo = getattr(s.p.b, 'solo', False)
        def work(): box.put((s.weigh(im, B, W), s.weigh(im2, B, W)))
        if solo: work()
        else: threading.Thread(target=work, daemon=True).start()
        s.unsnap(im); t.append(time.time()); one, two = box.get(); t.append(time.time()); print('  对账各步：切过去截到第一张 {:.2f}，第二张 {:.2f}，恢复显示 {:.2f}，等算完 {:.2f}'.format(*np.diff(t)), flush=True)
        s.keep_shots(im, *[im2] * any(isinstance(q, BaseException) or any(q) for q in (one, two))); r = s.agree(one, two, B, W); s.seen = im
        gone, miss, more, over = r; s.slots = dict(s.tally); need = collections.Counter(b['type'] for b in B); s.kinds = {}
        for n in {*need, *(m for m, _ in s.first.values() if not m.startswith('wall'))}:
            K = [k for k, (m, _) in s.first.items() if m == n]; d = sum(s.slots.get(k, (n, 0))[1] for k in K) - sum(s.first[k][1] for k in K) + need[n]
            if d: s.kinds[n] = d
        left = sum(q for n, q in s.rest.items() if n.startswith('wall')) - s.spare_walls; s.wall_short, s.wall_more = left, more; s.over = over
        s.clean = not (gone or s.kinds or more or over or left or len(miss) > lack)
        print(f'  快速对账：建筑不在位 {gone} 缺墙 {miss} 多墙 {more} 多占 {over} 栏里墙多剩 {left} 种类对不上 {s.kinds}', flush=True)
        if not s.clean:
            s.trouble.append(f'快速对账：建筑不在位 {len(gone)} 缺墙 {len(miss)} 多墙 {len(more)} 多占 {len(over)} 栏里墙多剩 {left} 种类对不上 {s.kinds}')
            if len(gone) > 6 or len(miss) + len(more) > 50: raise Off('差得离谱，多半是图没截对')
            return miss, s.absent(), [*gone, *s.unseen(B)]
        gone = s.unseen(B); s.clean = not gone; s.clean and view.remember()
        if gone: s.trouble.append(f'快速对账：特斯拉没对上 {len(gone)}')
        s.weighed = (im, gone, miss, more, over); s.weighed_for = (len(B), len(W)); return miss, s.absent(), gone
    def agree(s, one, two, B, W):
        if isinstance(one, BaseException): raise one
        if isinstance(two, BaseException): return one
        sure = [[c for c in a if c in b] for a, b in zip(one, two)]; odd = [[c for c in [*a, *b] if (c in a) != (c in b)] for a, b in zip(one, two)]
        if not any(odd): return tuple(sure)
        print('  两张对账图说法不一', odd, '，再截一张', flush=True); s.bare_end = s.p.half(); im = s.snap(); s.small2 = s.p.half(); r = s.weigh(im, B, W); s.keep_shots(im, name='glance3'); s.unsnap(im)
        if isinstance(r, BaseException): r = odd
        return tuple([*a, *[c for c in o if c in q]] for a, o, q in zip(sure, odd, r))
    def keep_shots(s, *ims, name='glance'):
        def go():
            for n, im in enumerate(ims, 1):
                path = f'{RUN}/{name}{n if n > 1 else ""}.png'
                try: im.save(path + '.part', 'PNG', compress_level=1); os.replace(path + '.part', path)
                except OSError as e: print('  对账的图没存成：', e, flush=True)
        if getattr(s.p.b, 'solo', False): go()
        else: threading.Thread(target=go, daemon=True).start()
    def unseen(s, B):
        T = [b for b in B if b['type'] == holes.HIDDEN]; s.dim = set(); bad = []; tap = lambda b: s.p.tap(*s.px(b['tx'] + 1, b['ty'] + 1), why='看特斯拉在不在位')
        if not T: return bad
        P.deselect(s.p); was = s.p.half(); seen = []
        for b in T: tap(b); seen.append((b, s.later(.35, lambda im, b=b: s.circled(im, was, b)))); time.sleep(.42)
        for b in [b for b, r in [(b, s.take(box)) for b, box in seen] if r != '在位']:
            P.deselect(s.p); was = s.p.half(); tap(b); time.sleep(.4); r = s.circled(s.p.half(), was, b); me = b['type'], b['tx'], b['ty']
            if r != '在位': bad.append(me)
            if r == '看不清': s.dim.add(me)
        P.deselect(s.p); return bad
    def absent(s): return [(b['type'], b['tx'], b['ty'], '号里没有了') for b in s.todo]
    def weigh(s, im, B, W):
        try: return s.compare(im, B, W)
        except Exception as e: return e
    def wrench(s, *seen):
        p = s.p; p.check(); got = [p.state_of(im) for im in seen]
        for _ in range(6):
            if got[-1:] == ['open'] or got[-2:] == ['closed', 'closed']: break
            got.append(p.state())
        if got[-2:] != ['closed', 'closed']: raise Off('没看准菜单收没收，不按扳手键')
        if not p.may_press(): raise Off('上一下扳手键没见反应，不在这里再按')
        p.owed = True; p.raw(f'd 0 2688 920;w {UP};u 0', '开菜单')
    def open_menu(s, *seen):
        s.wrench(*seen); s.p.opened = True; time.sleep(s.MENU - .03); t = time.time()
        while time.time() - t < 6:
            q = s.p.half()
            if s.p.state_of(q) == 'open': return q
        raise Off('菜单没打开')
    def snap(s):
        p = s.p; s.open_menu(s.bare_end)
        p.raw(f'd 0 2540 498;w {UP};u 0', '只显示城墙'); p.only = True; time.sleep(.14); p.raw(f'd 0 2202 570;w {UP};u 0', '收菜单'); time.sleep(s.MENU + .06); s.seen = im = p.eye(True)
        s.small = im.reduce(2); p.last = (time.time(), s.small)
        if p.state_of(s.small) != 'closed': raise Off('截全图时菜单没收好')
        p.opened = False
        return im
    def unsnap(s, im):
        p = s.p; s.open_menu(s.small, s.small2); p.raw(f'd 0 2540 498;w {UP};u 0', '恢复显示'); time.sleep(.14); p.raw(f'd 0 2202 570;w {UP};u 0', '收菜单'); time.sleep(s.MENU)
        for _ in range(3):
            now = p.half()
            if p.state_of(now) == 'closed': break
        box = (300, 160, 1100, 700); d = np.abs(np.asarray(now.convert('L').crop(box), dtype=np.float32) - np.asarray(s.small.convert('L').crop(box), dtype=np.float32)).mean()
        if p.state_of(now) != 'closed' or d < 4: print(f'  没恢复好（{d:.1f}），按老办法收拾', flush=True); s.tidy()
        else: p.only = p.opened = False
    def differs(s, B, W):
        w = getattr(s, 'weighed', None)
        if w and w[0] is s.seen and not s.added and len(B) == s.weighed_for[0] and len(W) == s.weighed_for[1]: return w[1:]
        return super().differs(B, W)
