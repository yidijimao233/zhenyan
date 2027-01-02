import time
import numpy as np
import os, pad, view, place as P

K = 1.973

def blobs(m):
    m = m.copy(); out = []; ys, xs = np.nonzero(m)
    for y0, x0 in zip(ys, xs):
        if not m[y0, x0]: continue
        st = [(y0, x0)]; m[y0, x0] = 0; c = []
        while st:
            y, x = st.pop(); c.append((y, x))
            for u in range(max(0, y-1), min(m.shape[0], y+2)):
                for v in range(max(0, x-1), min(m.shape[1], x+2)):
                    if m[u, v]: m[u, v] = 0; st.append((u, v))
        if 18 <= len(c) <= 110: a = np.array(c); out.append((a[:, 1].mean(), a[:, 0].mean(), len(c)))
    return out
def seen(im, before):
    m = (P.arrow_mask(im) * (1 - P.arrow_mask(before)) > 0).astype(np.uint8); m[752:] = 0; b = blobs(m); best = None
    for i in range(len(b)):
        for j in range(len(b)):
            dx = b[j][0] - b[i][0]
            if not 32 < dx < 56 or abs(b[j][1] - b[i][1]) > 3: continue
            a = dx / K; h = 0.75 * dx
            up = [q for q in b if abs(q[1] - (b[i][1] - h)) < 5 and min(abs(q[0] - b[i][0]), abs(q[0] - b[j][0])) < 5]
            s = (len(up), b[i][1])
            if best is None or s > best[0]: best = (s, b[i][0] + b[j][0], b[i][1] + b[j][1] - 0.75 * K * a, a)
    if best is None: return None
    _, x, y, a = best; return x, y, a

def pair(im, before, a):
    m = P.arrow_mask(im) * (1 - P.arrow_mask(before)); m[752:] = 0; H, W = m.shape; S = np.pad(np.pad(m, ((3, 3), (4, 4))), ((1, 0), (1, 0))).cumsum(0).cumsum(1); B = (S[7:, 9:] - S[:-7, 9:] - S[7:, :-9] + S[:-7, :-9]) / 63; best = None
    for d in range(int(K * a * .95), int(np.ceil(K * a * 1.05)) + 1):
        R = np.minimum(B[:, :-d], B[:, d:]); t = float(R.max())
        if best is None or t > best[0]: best = t, d, R
    t, d, R = best; ys, xs = np.nonzero(R > t - .06); k = np.hypot(xs - xs[0], ys - ys[0]) < 12; x, y = xs[k].mean(), ys[k].mean(); far = R.copy(); far[max(0, int(y) - 12):int(y) + 13, max(0, int(x) - 12):int(x) + 13] = 0
    if t < .4 or far.max() > .6 * t: return None
    return 2 * x + d, 2 * y - .75 * K * a, a

def lean(p, G, stops):
    c = 1.5 + P.off(3); U, V = [], []
    for x, y, bx, by in stops:
        u, v = map(float, G.pixel_to_tile(x, y)); m, n = map(float, G.pixel_to_tile(bx, by)); U.append(round(m - 1.5) - u + c); V.append(round(n - 1.5) - v + c)
    def common(R):
        k, lo = max((sum(abs(q - a - .5) <= .5 + 1e-6 for q in R), a) for a in (q - 1 for q in R)) if R else (0, 0.0); near = [q for q in R if abs(q - lo - .5) <= .5 + 1e-6]; return k, (max(near) + min(near)) / 2 if near else 0.0
    (i, a), (j, b) = common(U), common(V); d = (a - b) / 2
    if min(i, j) < max(3, len(stops) - 1):
        if abs(p.b.t) > 4: raise view.Lost(f'量手指：{len(stops)} 次里只有 {min(i, j)} 次说得到一起')
        d = 0.0
    if abs(d) < .5: d = 0.0
    d *= float(G.tile_to_pixel(1, 0)[0]) - float(G.tile_to_pixel(0, 1)[0]); p.b.lean = (p.b.lean or 0) + d * p.b.m
    if d: print(f'  建筑比手指靠右 {p.b.lean:.0f}（真实像素），以后都补上', flush=True)
    return d
def spots(G, u, v):
    return [tuple(map(float, G.tile_to_pixel(u + i + 1.5 + P.off(3) + a, v + j + 1.5 + P.off(3) + b))) for i, j, a, b in ((0, 0, -.4, 0), (4, -4, -.2, -.4), (-4, 4, 0, .4), (4, 4, .2, -.2), (-4, -4, .4, .2))]
def try_lean(p, G, cellx):
    if not p.far or p.b.lean is not None: return
    before = p.half(); p.touch(f'd 0 {cellx} 1690;w 70', '量手指'); cur = (cellx, 1400); P.move(p, (cellx, 1690), cur, settle=0, wiggle=0); got = []; R = P.Ruler(G, 3)
    try:
        for q in spots(G, 20, 20):
            P.move(p, cur, q); cur = q; u, v = map(float, G.pixel_to_tile(*q)); s = R.find(p.half(), (round(u - 1.5 - P.off(3)), round(v - 1.5 - P.off(3))), R=9, before=before, bare=True)
            if s[0] >= .24: got.append((*q, *map(float, G.tile_to_pixel(s[1] + 1.5, s[2] + 1.5))))
        if len(got) >= 3: lean(p, G, got)
        elif abs(p.b.t) > 4: raise view.Lost(f'量手指：只看清 {len(got)} 次')
        else: p.b.lean = 0.0
    finally:
        P.move(p, cur, P.OUTSIDE, wiggle=2); p.raw('u 0', '地图外松手'); time.sleep(0.3); P.deselect(p)

def fit(pts):
    mid = float(np.median([q[2] for q in pts])) if pts else 0; pts = [q for q in pts if abs(q[2] - mid) < .03 * mid]
    if len(pts) < 5: raise view.Lost(f'摸边界：只看清 {len(pts)} 次')
    a = float(np.median([q[2] for q in pts])); X = np.array([q[0] for q in pts]); Y = np.array([q[1] for q in pts]); ox, oy = X[0], Y[0]
    def off(a, x0=X[0], y0=Y[0]):
        m, t = (X - x0) / a, (Y - y0) / (0.75 * a); u, v = (m + t) / 2, (t - m) / 2; return np.abs(u - np.round(u)) + np.abs(v - np.round(v))
    a = min(np.arange(0.97, 1.0301, 0.0005) * a, key=lambda q: float(np.median(off(q)) + off(q).mean()))
    m, t = (X - ox) / a, (Y - oy) / (0.75 * a); u, v = np.round((m + t) / 2), np.round((t - m) / 2); n = len(X)
    A = np.concatenate([np.stack([np.ones(n), np.zeros(n), u - v], 1), np.stack([np.zeros(n), np.ones(n), 0.75 * (u + v)], 1)]); ox, oy, a = np.linalg.lstsq(A, np.concatenate([X, Y]), rcond=None)[0]
    err = float(off(a, ox, oy).max())
    if a < 5 or err > 0.35: raise view.Lost(f'摸边界：格子对不齐 {err:.2f}，半宽 {a:.1f}')
    return ox, oy, a, err, pts

def feel(p, cellx):
    about = view.now.get('about')
    before = p.half(); p.touch(f'd 0 {cellx} 1690;w 70', '摸边界'); cur = [(cellx, 1400)]; side = 0.0; P.move(p, (cellx, 1690), cur[0], settle=0, wiggle=0)
    def go(x, y): P.move(p, cur[0], (x, y)); cur[0] = (x, y); return p.half()
    try:
        pts, seconds = [], []
        for x, y in ((1400, 760), (1100, 760), (1400, 980), (1700, 760), (1400, 540), (800, 760), (2000, 760), (1400, 330), (1400, 1180)):
            im = go(x, y); s = seen(im, before); q = about and pair(im, before, about)
            if s: pts.append((*s, x, y))
            if q: seconds.append((*q, x, y))
        try: ox, oy, a, err, pts = fit(pts)
        except view.Lost as e:
            if not about: raise
            print('  ', e, f'→ 照地面花纹量到的大小再认，看清 {len(seconds)} 次', flush=True); ox, oy, a, err, pts = fit(seconds)
        G = view.fixed_view(float(ox), float(oy - 3 * 0.75 * a), float(a)); R = P.Ruler(G, 3); lift = P.off(3)
        if p.far:
            was = p.b.lean; T = [(q[3], q[4], q[0], q[1]) for q in pts]; side = lean(p, G, T)
            if side:
                fine = [(x - side, y, seen(go(x - side, y), before)) for x, y in spots(G, 0, 0)]; fine = [(x, y, q[0], q[1]) for x, y, q in fine if q]
                if len(fine) >= 4: p.b.lean = was; side = lean(p, G, fine)
        log, out = [], set()
        def ok(tx, ty):
            fu, fv = tx + 1.5 + lift, ty + 1.5 + lift
            for _ in range(5):
                x, y = map(float, G.tile_to_pixel(fu, fv))
                if not (60 < x < 2740 and p.reaches(x, y)): out.add((tx, ty)); return False
                im = go(x - side, y); f = R.find(im, (tx, ty), before=before, limit=False, bare=True)
                if f[0] < 0.24: time.sleep(0.1); continue
                if (f[1], f[2]) == (tx, ty):
                    g, r = R.color(im, tx, ty)
                    for _ in range(6):
                        time.sleep(0.2); q = R.color(p.half(), tx, ty)
                        if (q[0] > q[1]) == (g > r): break
                        g, r = q
                    log.append((tx, ty, round(g, 2), round(r, 2))); return g > r
                fu += tx - f[1]; fv += ty - f[2]
            im.save(os.path.join(pad.RUN, '摸边界看不清.png')); raise view.Lost(f'摸边界：({tx},{ty}) 看不清 {f} {log} {(round(ox), round(oy), round(float(a), 2), round(err, 2))}')
        base = next((q for q in ((0, 0), *(() if p.far else ((5, -5), (-5, 5), (6, 6), (-6, -6)))) if ok(*q)), None)
        if base is None: raise view.Lost('摸边界：屏幕中间放不下')
        def edge(d, side=0):
            lo, hi = 0, 44; at = lambda k: (base[0] + d[0] * k + (side if d[0] == 0 else 0), base[1] + d[1] * k + (side if d[1] == 0 else 0))
            if side and not ok(*at(0)): return 0
            while hi - lo > 1:
                mid = (lo + hi) // 2
                if ok(*at(mid)): lo = mid
                else: hi = mid
            return lo
        r = {k: edge(d) for k, d in (('u+', (1, 0)), ('u-', (-1, 0)), ('v+', (0, 1)), ('v-', (0, -1)))}
        for k, m, (du, dv) in (('u', 'v', (1, 0)), ('v', 'u', (0, 1))):
            a_, b_ = r[k + '+'], r[k + '-']; far_, near_ = (base[0] + (a_ + 1) * du, base[1] + (a_ + 1) * dv) in out, (base[0] - (b_ + 1) * du, base[1] - (b_ + 1) * dv) in out
            if a_ + b_ < 41 and far_ != near_: r[k + ('+' if far_ else '-')] = 41 - (b_ if far_ else a_); print('  有一头够不着，照另一头推：', k + ('+' if far_ else '-'), flush=True)
        for k, d in (('u', (1, 0)), ('v', (0, 1))):
            for side in (7, -7, 13):
                if p.far or r[k + '+'] + r[k + '-'] >= 41: break
                q = [edge((s_ * d[0], s_ * d[1]), side) for s_ in (1, -1)]; print(f'  {k} 方向只有 {r[k + "+"] + r[k + "-"] + 1} 个位置，错开 {side} 格再数：', q, flush=True); r[k + '+'], r[k + '-'] = max(r[k + '+'], q[0]), max(r[k + '-'], q[1])
        print('  摸到的边', r, '半宽', round(float(a), 2), '格子误差', round(err, 2), flush=True)
        if r['u+'] + r['u-'] != 41 or r['v+'] + r['v-'] != 41: raise view.Lost(f'摸边界：两头加起来不是 42 个位置 {r}')
        x, y = G.tile_to_pixel(base[0] - r['u-'], base[1] - r['v-']); return float(x), float(y), float(a)
    finally:
        P.move(p, cur[0], P.OUTSIDE, wiggle=2); p.raw('u 0', '地图外松手'); time.sleep(0.3); P.deselect(p)
