import time, numpy as np, tray, view, feel, place as P

def hover(p, G, spots, cellx, n, name, bare=False):
    R = P.Ruler(G, n); px = lambda u, v: tuple(map(float, G.tile_to_pixel(u, v))); out = []
    before = p.half(); p.touch(f'd 0 {cellx} 1690;w 70', name); cur = (cellx, 1400); P.move(p, (cellx, 1690), cur, settle=0, wiggle=0)
    try:
        for tx, ty in spots:
            fu, fv = tx + n/2 + P.off(n), ty + n/2 + P.off(n); got = '没认出'
            was = None
            for k in range(8):
                if was is None: q = px(fu, fv); P.move(p, cur, q, settle=25, wiggle=6); cur = q
                im = p.half(); s = R.find(im, (tx, ty), before=before, bare=bare)
                if s[0] < 0.24 or s[0] - s[3] < 0.08: time.sleep(0.1); continue
                if (s[1], s[2]) == (tx, ty):
                    g, r = R.color(im, tx, ty); now = '绿' if g > r else '红'
                    if now == was: got = now; break
                    was = now; time.sleep(0.2); continue
                was = None
                fu += tx - s[1]; fv += ty - s[2]
            out.append(got)
    finally:
        P.move(p, cur, P.OUTSIDE, wiggle=2); p.raw('u 0', '地图外松手'); time.sleep(0.3); P.deselect(p)
    return out

def clear(p):
    if p.far or not (getattr(p, 'home', False) or view.home(p.half())): return P.clear(p)
    P.menu(p, True)
    for _ in range(3):
        p.tap(2540, 226, '移除全部', allow=('open',)); t = time.time(); box = False
        while time.time() - t < 3 and not box: box = P.asks(p.half())
        for _ in range(4):
            if not box: break
            p.raw('d 0 1690 1145;w 60;u 0', '确定收集全部'); time.sleep(1.5)
            if not P.asks(p.half()): P.menu(p, False); return
    P.menu(p, False)

def check(p, G, cellx, n=3, busy=()):
    m = 44 - n; free = lambda tx, ty: not any((tx+i, ty+j) in busy for i in range(n) for j in range(n)); along = sorted(range(m + 1), key=lambda t: abs(t - 20)); spots, want, keys = [], [], []
    for key, at, out in (('u-', lambda t: (0, t), lambda t: (-1, t)), ('u+', lambda t: (m, t), lambda t: (m+1, t)), ('v-', lambda t: (t, 0), lambda t: (t, -1)), ('v+', lambda t: (t, m), lambda t: (t, m+1))):
        t = next((t for t in along if free(*at(t))), None)
        if t is None: continue
        spots += [at(t), out(t)]; want += ['绿', '红']; keys += [key, key]
    if not spots: return None
    c = hover(p, G, spots, cellx, n, '验外圈', bare=not busy)
    print('  外圈', ' '.join(f'{s}{"对" if a == b else "错(" + a + ")"}' for s, a, b in zip(spots, c, want)), flush=True)
    if c == want:
        if not busy: view.now['proof'] = {'u': {q[0] for q, g in zip(spots[:4], c[:4]) if g == '绿'}, 'v': {q[1] for q, g in zip(spots[4:], c[4:]) if g == '绿'}}
        return (0, 0)
    if busy:
        if '没认出' in c: return None
        d = {'u': 0, 'v': 0}
        for k, a, b in zip(keys, c, want):
            if a != b: d[k[0]] += (1 if (k[1] == '-') == (b == '绿') else -1)
        return (int(np.sign(d['u'])), int(np.sign(d['v']))) if any(d.values()) else None
    if p is not None and view.steady(p) is False: return None
    seen = {'u': {q[0] for q, k in zip(spots[:4], c[:4]) if k == '绿'}, 'v': {q[1] for q, k in zip(spots[4:], c[4:]) if k == '绿'}}
    for t in (10, 31, 5, 36, 15, 26, None):
        if any(s and max(s) - min(s) > m for s in seen.values()): return None
        d = tuple((m + 1 in s) - (-1 in s) for s in seen.values())
        if any(d): return d
        if all({0, m} <= s for s in seen.values()): view.now['proof'] = seen; return (0, 0)
        if t is None: return None
        ask = [(k, x, (x, t) if k == 'u' else (t, x)) for k, s in seen.items() for near, off in ((0, m + 1), (m, -1)) if near not in s for x in (near, off)]
        got = hover(p, G, [q[2] for q in ask], cellx, n, '验外圈，换一处', bare=True); print('  外圈有东西占着？换一处再试', ' '.join(f'{q[2]}{g}' for q, g in zip(ask, got)), flush=True)
        for (k, x, _), g in zip(ask, got): g == '绿' and seen[k].add(x)

def locate(p, cellx, n=3, tries=5):
    why = ''; blind = 0; moved = False
    if cellx is None: raise P.Miss('建筑栏里没看清部落城堡、迫击炮，没法试地图的边')
    for t in range(4):
        try:
            if t:
                clear(p); tray.home(p)
            p.pinch(1400, 1000, 800, 180); time.sleep(0.9)
            felt = False; view.now['about'] = None if p.far else view.enlarge(p)
            try:
                if t and not (moved and t == 1): raise view.Lost('参考图认的没验过，这次直接摸')
                G = view.near(p, view.calibrate(p.shot())); new = False
            except view.Lost as e: print('  ', e, '→ 摸边界', flush=True); G = view.adopt(p.half(), *feel.feel(p, cellx)); new = felt = True; view.now.pop('proof', None)
            G = view.center(p, G); feel.try_lean(p, G, cellx)
        except view.Lost as e: print('  没认出区域，换个办法重来：', e, flush=True); why = f'（{e}）'; continue
        for _ in range(tries):
            d = check(p, G, cellx, n); still = view.steady(p); moved = still is False or still is None and not felt and d not in ((0, 0), None)
            if moved: print('  验边的时候地图自己动过，这一遍不算，重认', flush=True); break
            if still is None: view.now.pop('proof', None)
            if d == (0, 0):
                if new: view.found()
                return G
            if d is None:
                blind += 1
                if blind > 1: raise P.Miss('地图有一条边验不出来，可能被树、石头占满了')
                break
            if not felt and view.forget(): new = True
            print('  有效区域偏了，挪', d, flush=True); G = view.nudge(*d)
        print('  外圈验不过，回去重新认区域', flush=True)
    raise P.Miss('外圈一直验不过，停手' + why)
