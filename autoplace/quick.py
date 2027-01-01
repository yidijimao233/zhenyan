import collections, json, os, threading, time
import numpy as np
from build import *
import audit, corner, fill, holes, nav

SHADE = set()
_seen_by_audit = audit.hidden
audit.hidden = lambda G, c: tuple(c) in SHADE or _seen_by_audit(G, c)

def drop(G, x, n, tx, ty):
    return "放", [(x, 1690.0), (x, 1440.0), tuple(map(float, G.tile_to_pixel(tx + n/2 + P.off(n), ty + n/2 + P.off(n))))]
def leg(G, a, d, n):
    q = lambda k: tuple(map(float, G.tile_to_pixel(a[0] + .5 + k*d[0], a[1] + .5 + k*d[1]))); return "拖", [q(2.0), q(n + 1.0)]

def plan(W, least=3):
    R = [list(r) for r in runs(W)]; long = [r for r in R if len(r) > least]; short = [r for r in R if len(r) <= least]; chains = []; left = {id(r): r for r in long + [r for r in short if len(r) >= least]}
    step = lambda a, b: (b[0]-a[0], b[1]-a[1]); side = lambda e, c: abs(e[0]-c[0]) + abs(e[1]-c[1]) == 1
    def follow(e):
        best = None
        for r in left.values():
            for q in (r, r[::-1]):
                d = step(q[0], q[1]) if len(q) > 1 else None
                if side(e, q[0]) and (d is None or step(e, q[0]) == d) and (best is None or len(q) > len(best[1])): best = (r, q)
        return best
    while True:
        heads = [r for r in left.values() if len(r) > least]
        if not heads: break
        r = min(heads, key=lambda r: (rim(r) > 1, -len(r))); del left[id(r)]; q = max((r, r[::-1]), key=lambda q: len(follow(q[-1])[1]) if follow(q[-1]) else 0); chain = (q[0], [(step(q[0], q[1]), len(q) - 1)]); e = q[-1]
        while (f := follow(e)):
            del left[id(f[0])]; chain[1].append((step(e, f[1][0]), len(f[1]))); e = f[1][-1]
        chains.append(chain)
    done = {c for a, L in chains for c in cells_of((a, L))}; return chains, sorted((c for c in map(tuple, W) if c not in done), key=lambda c: c[0] + c[1])
def cells_of(chain):
    a, L = chain; out = [tuple(a)]
    for d, n in L: out += [(out[-1][0] + d[0]*k, out[-1][1] + d[1]*k) for k in range(1, n+1)]
    return out

class Restart(Shifted):
    pass
class Again(Shifted):
    pass
class Quick(Builder):
    guessed = frozenset(); added = bare = unsure = (); clean = tired = False
    slow_eye = False
    mine = None; yours = False
    mend = True
    def lap(s, what):
        t = time.time(); s.laps.append((what, round(t - s.mark_t, 1))); s.mark_t = t; s.say(what, f'{s.laps[-1][1]} 秒')
    def until(s, ok, limit=6, what=''):
        t = time.time()
        while time.time() - t < limit:
            im = s.p.half()
            if ok(im): return im
        if what == '菜单打开': raise pad.Unsafe('菜单没打开，请看一眼屏幕')
        raise P.Miss(f'等不到：{what}')
    def ask(s, text, no, yes):
        choose = getattr(getattr(s.p, 'b', None), 'choose', None)
        if not choose: print('  没处问，往下走：', text, flush=True); return True
        r = choose(text, no, yes)
        if r == 3 or r and s.p.hit(): raise pad.Touched()
        return r == 2
    def scout(s):
        p = s.p; view.now['tiny'] = p.home = False; im = p.recent(0.8); st = p.state_of(im); kept = '地图可能已经清空了，别保存，在右边的菜单里点红色的“取消”退出去，原来的阵型还在' if getattr(p, 'begun', False) else '还没动你的阵型'
        for _ in range(12):
            if st != 'other': break
            time.sleep(0.4); im = p.half(); st = p.state_of(im)
        if st == 'other': raise pad.Unsafe('不在编辑画面，或者右边的按钮被挡住了')
        p.home = view.home(im)
        a, who = view.size(im); known = True
        if a is None:
            import scale
            if st == 'open': P.menu(p, False)
            p.pinch(1400, 1060, 640, 150, why='缩到最小', allow=('open', 'closed')); time.sleep(0.8); im = p.half(); a, who = view.size(im, True); p.home = p.home or view.home(im)
        if a is None: a, power = scale.look(im); known = scale.sure(im, a); who = f'没见过，花纹强 {power:.0f}'
        print(f'  清空前看场景：{who}，一格半宽 {a:.1f}' + ('' if known else '，看不清'), flush=True); tiny = known and a < 12
        p.check()
        if p.hit(): raise pad.Touched()
        if not known and not s.ask('没看清这个场景的格子有多大，清空以后可能摆不成。只要不保存，原来的阵型就还在。要清空试试吗？', '先不摆', '清空试试'): raise pad.Stopped('没看清这个场景的格子有多大，先不摆。' + kept)
        if tiny and not s.mend: raise pad.Stopped('这个场景特别大，要先放大才能摆，“快速”还不会。换成“稳定”再来。' + kept)
        if known and not s.mend and not view.roomy(a * .98): raise pad.Stopped('场景太小，一屏放不下整张地图，“快速”还不会分两屏摆。换成“稳定”，或者换个大一点的场景。' + kept)
        view.now['tiny'] = tiny; view.now['deep'] = not known or 66 * a > 1315; p.scouted = True
    home = False
    def bag(s, blur):
        return [{k: s.num.read(im, x) or blur for x, k, n, d in s.t.read(im) if n != '?'} for im in (s.p.half(), s.p.half())]
    def sweep(s):
        p = s.p
        for k in range(3 if s.home else 1):
            if not k or not P.asks(p.half()):
                p.begun = 1; had = s.bag(9999) if s.home else []
                try: p.tap(2540, 226, '移除全部', allow=('open',))
                except pad.Unsafe:
                    if not P.asks(p.half()): s.until(lambda im: p.state_of(im) == 'open', 10, '菜单露出来'); p.tap(2540, 226, '移除全部', allow=('open',))
            try: s.until(P.asks, 3 if s.home else 6, '确认框')
            except P.Miss:
                if not s.home: raise
                continue
            p.raw('d 0 1690 1145;w 40;u 0', '确定收集全部'); since = [None, 0]; sure = [time.time()]
            def gone(im):
                if P.asks(im) and time.time() - sure[0] > 1.5: p.raw('d 0 1690 1145;w 40;u 0', '确定收集全部'); sure[0] = time.time()
                if p.state_of(im) != 'open': since[:] = None, 0; return False
                since[:] = since[0] or time.time(), since[1] + 1 if P.is_empty(im) else 0; s.home = p.home = s.home or view.home(im); s.empty = since[1] > 1 and not s.home; return since[1] > 1 or s.home and time.time() - since[0] > 1
            s.until(gone, what='清空')
            if s.home and since[1] < 2:
                got = s.bag(0)
                if not had or not any(min(b.get(k, 0) for b in got) > max(b.get(k, 0) for b in had) for k in got[0]): print('  框点掉了，栏里没变多', flush=True); continue
            p.emptied = True; return
        if getattr(p, 'emptied', False): return
        if not s.ask('按了“移除全部”，没看见东西收回来。地图上现在是空的吗？', '不是空的', '是空的'): raise pad.Stopped('“移除全部”按了没反应，先停下。别保存，在右边的菜单里点红色的“取消”退出去，原来的阵型还在')
    def cleared(s, im):
        t = time.time(); n = 0; said = False
        while time.time() - t < 30:
            s.p.check()
            k = P.sweep_key(im); n = n + 1 if k == '灰' else 0
            if n > 1: s.empty = not s.home; return True
            if k == '绿' or s.home and not k: return False
            if time.time() - t > 2 and not said: s.p.tell('“移除全部”被挡住了，等它露出来'); said = True
            im = s.p.half()
        print('  “移除全部”一直看不清，当成没清空', flush=True); return False
    def wipe(s):
        p = s.p; st = p.state_of(p.recent(0.8)); s.empty = False; view.now.pop('proof', None)
        for _ in range(4):
            if st != 'other': break
            time.sleep(0.4); st = p.state()
        if st == 'other': raise pad.Unsafe('“收集全部”的确认框还开着，没点掉' if P.asks(p.last[1]) else '不在编辑画面')
        if p.halved:
            try:
                if st == 'open': P.menu(p, False)
                p.recentre()
            except (view.Lost, Shifted) as e: print('  没能先把地图拖回正中', str(e)[:80], flush=True)
            st = P.steady(p)
            if st == 'other': raise pad.Unsafe('不在编辑画面')
        p.opened = True
        if st == 'closed': im = P.open_menu(p)
        else: im = p.recent(0.8)
        if P.only_on(im):
            p.tap(2540, 498, '恢复显示', allow=('open',)); im = s.until(lambda im: p.state_of(im) == 'open' and not P.only_on(im), what='恢复显示')
        p.only = False
        s.home = p.home = getattr(p, 'home', False) or view.home(im); SHADE.clear()
        if not s.cleared(im): s.sweep()
        got = s.bag(0) if s.mend else [{}]; p.stock = {k: min(b.get(k, 0) for b in got) for k in got[0]}
        p.pinch(1400, 1060, 640, 150, why='缩到最小', allow=('open',)); tray.fling(p); time.sleep(0.1); im = p.half(); s.early = None
        def look():
            t = time.time(); s.eyetime = 0
            if view.now.get('tiny'): return
            try: s.early = view.calibrate(im, view.SPOTS_MENU), dict(view.now); s.eyetime = time.time() - t
            except view.Lost as e: print('  菜单开着没对上：', str(e)[:100], flush=True)
        s.eye = threading.Thread(target=look); s.eye.start()
        p.tap(2202, 570, '收菜单', allow=('open',)); s.until(lambda im: p.state_of(im) == 'closed', what='菜单收起'); p.opened = False
    def area(s):
        t = time.time(); s.eye.join(); print(f'  等对场景 {time.time()-t:.1f} 秒，对场景用了 {s.eyetime:.1f} 秒', flush=True); how = '对上了认过的场景'
        try:
            if s.early:
                d = view.shift(s.early[1]['ref'], view.edge(view.gray(s.p.recent(1.0))))[0]
                if d[2] < 0.6 or abs(d[0]) + abs(d[1]) > 3: print('  对场景的那张图和现在的画面对不上，重认', [round(float(k), 2) for k in d], flush=True); s.early = None
            if s.early: h = s.p.recent(1.0); view.now.update(s.early[1], ref=view.edge(view.gray(h)), im=h); s.G = view.center(s.p, view.near(s.p, s.early[0]))
            elif view.now.get('tiny'): raise view.Lost('特别大的场景，先放大')
            else: s.p.pinch(1400, 1000, 800, 180); time.sleep(0.5); s.G = view.near(s.p, view.calibrate(s.p.half())); s.G = view.center(s.p, s.G)
            if s.mend and (s.p.far or view.now.get('who') in view.VAGUE): raise view.Lost('手机上每次都要验边' if s.p.far else '记住的这个场景，当初没验过边，验一次')
        except view.Lost as e:
            print('  ', str(e)[:120], flush=True); s.G = edges.locate(s.p, s.t.find(s.p, 'clan_castle') or s.t.find(s.p, 'mortar')); how = '新场景，摸了边界、验了外圈'
        if s.p.far and s.p.b.lean is None: edges.feel.try_lean(s.p, s.G, s.t.find(s.p, 'clan_castle') or s.t.find(s.p, 'mortar'))
        s.p.check()
        s.fits(); s.save_cam(); s.G0 = s.Gb = s.G; s.lap('认区域：' + how)
    def careful(s):
        s.eye.join(); s.G = edges.locate(s.p, s.t.find(s.p, 'clan_castle') or s.t.find(s.p, 'mortar')); s.fits(); s.save_cam(); s.G0 = s.Gb = s.G; s.lap('重认区域、验外圈')
    def fits(s):
        s.where_from = view.now['im'], view.fixed_view(*view.now['o'], view.now['a'])
        if view.seen_all() and not s.p.far: return
        if not s.mend: raise pad.Stopped('场景太小，一屏放不下整张地图，“快速”还不会分两屏摆。地图已经清空了，别保存。在右边的菜单里点红色的“取消”退出去，原来的阵型还在。再摆的时候换成“稳定”')
        b = s.p.b
        if getattr(b, 'split', None):
            import split; eye = view.now.get('eye') if s.p.far else split.picture(b); still = view.steady(s.p); split.Split.checked_at = eye if still else None
            if still is False: raise view.Lost('认完位置以后地图自己动过')
        got = s.p.split(view.now['o'], view.now['a']); s.loose = getattr(s.p.b, 'slid', None) is None
        if not got: raise pad.Stopped('这个场景太小，缩到底也放不下整张地图，边上的点不到。给这个阵型位换个大一点的场景再摆')
        s.p.tell('场景小，分段摆'); s.G = view.whole(*got)
    def save_cam(s):
        s.base = view.now['im']; s.base.save(RUN + '/base.png'); s.base.save(RUN + '/ref.png'); json.dump({'o': view.now['o'], 'a': view.now['a'], 'ok': True}, open(RUN + '/cam.json', 'w'))
    def still(s, limit=1.5, was=None, expect=None):
        t = time.time(); last = None
        while True:
            im = s.p.tray(); a = np.asarray(im.crop((0, 775, 1400, 900)).resize((350, 31)), dtype=np.float32); late = time.time() - t > limit; r = None
            same = last is not None and np.abs(a - last).mean() < 1.0 and (was is None or np.abs(a - was).mean() > 2 or time.time() - t > 0.7); last = a
            if expect is not None and not late:
                r = [(x, k, n, s.num.read(im, x), d) for x, k, n, d in s.t.read(im)]; xs = [q[0] for q in r]
                fits = bool(r) and all(expect.get(k, q or 1) == (q or 1) for x, k, n, q, d in r if k in expect)
                full = abs(xs[0] - tray.FIRST) < 0.8 and all(abs(b - c - tray.PITCH) < 2 for c, b in zip(xs, xs[1:])) if xs else False
                if not (fits and (same or (s.slow_eye and full and all(k >= 0 and d < 12 for x, k, n, q, d in r)))): continue
            elif not (same or late): continue
            s.strip = a; s.view = im; s.offset = None; s.matched = expect is not None and not late; s.p.see_idle(im); r = r or [(x, k, n, s.num.read(im, x), d) for x, k, n, d in s.t.read(im)]; s.offset = r[0][0] if r else None; return [q[:4] for q in r if 45 < q[0] < 1355]
    def moved(s):
        why = ''
        for k in range(3):
            im = s.p.recent(0.6) if k == 0 else s.p.half()
            try: r = s.p.stayed(im, s.G)
            except pad.Touched: return True
            if r: return False
            why = '看不清' if r is None else '挪了'
            if r is None: time.sleep(0.2)
        print('  地图动了：', why, flush=True); im.save(RUN + '/moved.png', compress_level=1); return True
    def recover(s):
        for _ in range(30):
            try:
                if s.p.settle_down(): s.p.scouted = False; raise Restart('离开过编辑画面，从头摆')
                s.holding = None
                s.tidy()
                if s.p.astray(): raise Restart('地图缩放过或挪得太远，从头摆')
                P.deselect(s.p); s.sync(); s.G0 = s.G; tray.home(s.p); s.at_start = False; return
            except pad.Touched: continue
            except (pad.Unsafe, P.Miss):
                if not s.p.hit(): raise
            except view.Lost: raise Restart('地图缩放过或挪得太远，从头摆')
        raise pad.Stopped('一直有人碰屏幕')
    leg = 0; last_leg = True
    def place_all(s, B, W, road):
        s.p.emptied = False; B, W, road, last = s.around(B, W, road)
        if not s.p.halved: s.p.tell(f'摆城墙，{len(W)} 块'); s.quick_walls(W, road); s.p.tell(f'摆建筑，{len(B)} 座'); s.quick_buildings(B); s.try_last(last); return
        for k, (b, w, single) in enumerate(s.halves(B, W)):
            s.leg, s.last_leg = k, k == 1; name = '下半张' if k else '上半张'
            for _ in range(12):
                try:
                    if k: tray.home(s.p)
                    s.p.turn(k)
                    break
                except pad.Touched: s.recover()
            else: raise pad.Stopped('一直有人碰屏幕')
            s.watch()
            s.p.tell(f'{name}：摆城墙，{len(w) + len(single)} 块'); chains, small = plan(w); s.quick_walls(w + single, (chains, small + single)); s.p.tell(f'{name}：摆建筑，{len(b)} 座'); s.quick_buildings(b)
        s.try_last(last)
    treed = (); walled = 0
    veiled = ()
    def around(s, B, W, road):
        import scale; s.treed = []; s.walled = 0; SHADE.clear()
        s.bared = [(s.base, s.Gb)]; s.watch(); s.mend and s.watch()
        s.count_up()
        if not s.home: return B, W, road, []
        D = scale.strange(s.base, s.Gb); bad = {tuple(map(int, c)) for c in np.argwhere(D > scale.TAKEN)}; shade = {tuple(map(int, c)) for c in np.argwhere(D > scale.SHADE)}; foot = lambda b: fill.cells_at(building_size(b['type']), b['tx'], b['ty'])
        if len(shade) > 400: print(f'  {len(shade)} 格都不像空地，没看准，不管', flush=True); return B, W, road, []
        near = {(u - i, v - j) for u, v in bad for i in (0, 1, 2) for j in (0, 1, 2) if u >= i and v >= j and D[u - i, v - j] > scale.SHADE / 2}
        SHADE.update(shade | near); last = [b for b in B if bad & set(foot(b))]; walls = [c for c in W if tuple(c) in bad]; print(f'  地图上有 {len(bad)} 格像长着东西，另外挡住 {len(shade - bad)} 格；压到建筑 {len(last)} 座、墙 {len(walls)} 块', flush=True)
        if not s.mend or not last and not walls: return B, W, road, []
        s.walled = len(walls); W = [c for c in W if tuple(c) not in bad]; return [b for b in B if not any(b is q for q in last)], W, plan(W), last
    bared = (); stray = 0; mull = None; loose = False
    empty = False
    def watch(s):
        for _ in range(3):
            im = s.p.half()
            if s.p.state_of(im) == 'closed': s.bared.append((im, s.G)); return
    def count_up(s):
        had = getattr(s.p, 'stock', None) or {}; got = s.bag(9999) if had else [{}]; order = list(had); last = max((order.index(k) for k in got[0] if k in had), default=-1)
        s.stray = sum(max(b.get(k, 0) for b in got) < q for n, (k, q) in enumerate(had.items()) if n <= last)
    def think(s):
        box = []; t = threading.Thread(target=lambda: box.append(s.last_word())); s.mull = t, box; t.start()
    def doubts(s):
        if s.mull: s.mull[0].join()
        return s.mull[1][0] if s.mull and s.mull[1] else ['没看清开摆以前地图上干不干净，看一眼有没有多出来的东西']
    def last_word(s):
        import scale; G = s.Gb; out = []; side = lambda u, v: (lambda x, y: ('左' if x < -8 else '右' if x > 8 else '') + ('上' if y < -8 else '下' if y > 8 else ''))(u - v, u + v - 43)
        ref = view.edge(view.gray(s.base)); s.bared = s.bared[:1] + [q for q in s.bared[1:] if view.verdict(view.shift(ref, view.edge(view.gray(q[0]))), (0, 0)) is not False]
        if len(s.bared) < 2: raise view.Lost('开摆以前没看够两眼')
        x, y = (np.asarray(q) for q in G.tile_to_pixel(*np.meshgrid(np.arange(44) + .5, np.arange(44) + .5, indexing='ij'))); blind = np.array([[_seen_by_audit(G, (u, v)) for v in range(44)] for u in range(44)]) | ((y > 780) & (y < 1050) & ((x < 270) | (x > 2590)))
        L = scale.leftover(scale.plainest(s.bared), blind); hide = [(u, v) for u, v in np.argwhere(blind).tolist() if max(u, v) < 43 and blind[(slice(u, u + 2), slice(v, v + 2)) if u + v < 43 else (slice(max(0, u - 1), u + 2), slice(max(0, v - 1), v + 2))].all()]
        if L:
            print('  开摆以前不像空地的', L, flush=True); w = side(*L[0][len(L[0]) // 2])
            out.append(f"开摆以前地图上就有 {len(L)} 处不像空地（{'头一处' if len(L) > 1 else ''}在{'最' + w + '边' if w else '中间'}），可能是{'树、石头，也可能是' if s.home else ''}没收走的东西，没法核对，看一眼")
        if len(hide) and not s.empty: w = side(*hide[len(hide) // 2]); out.append(f"地图{'最' + w + '边' if w else ''}有一截一直看不见，不知道有没有没收走的东西，看一眼")
        if s.stray: out.append(f'认位置的时候有 {s.stray} 样东西没收回栏里，可能落在地图上了，看一眼')
        if s.loose: out.append('分两屏以前地图动没动过没看清，整套有没有偏一格说不准，看一眼')
        elif not view.proven(*s.where_from, s.p.far):
            old = not s.mend and not s.p.far and view.agree(*s.where_from, old=True)
            out.append('这个场景是以前的版本记住的，位置没验过，看一眼整套有没有偏一格。换“稳定”摆成一次，以后就不用看了' if old else '地图的位置没有凭据，整套有没有偏一格说不准，看一眼')
        return out
    def try_last(s, last):
        if last: s.p.tell(f'有 {len(last)} 座的地方像长着树，试一试'); s.t.gone = set(); s.book = {}
        for b in last:
            had = None
            for _ in range(12):
                try:
                    left = s.sure(b['type']); cell = s.t.cell if left else None
                    if had and left is not None and (left < had[0] or cell != had[1]): r = 'ok'; break
                    if left: had = had or (left, cell)
                    r = s.put(b['type'], building_size(b['type']), b['tx'], b['ty']); s.fail = 0; P.deselect(s.p); break
                except pad.Touched: pass
                except (pad.Unsafe, P.Miss, view.Lost):
                    if not s.p.hit(): raise
                s.recover(); s.t.gone = set(); s.book = {}
            else: raise pad.Stopped('一直有人碰屏幕')
            print(f"  {b['type']} ({b['tx']},{b['ty']}) 试放：{r}", flush=True)
            if r != 'ok': s.todo.append(b)
            if r == '红': s.treed.append(b)
    def halves(s, B, W):
        out = ([], [], []), ([], [], []); row = abs(s.px(1, 0)[1] - s.px(0, 0)[1])
        for b in B: n = building_size(b['type']); k = s.p.side([(*s.px(b['tx'] + n/2 + P.off(n), b['ty'] + n/2 + P.off(n)), False)]); out[1 if k is None else k][0].append(b)
        for c in map(tuple, W):
            x, y = s.px(c[0] + .5, c[1] + .5); k = s.p.side([(x, y, True), (x, y - row, False), (x, y + row, False)]); one = k is None
            if one: k = s.p.side([(*s.px(c[0] + .5 + P.off(1), c[1] + .5 + P.off(1)), False)])
            out[1 if k is None else k][2 if one else 1].append(c)
        print('  分两屏：', ' | '.join(f'建筑 {len(b)}，墙 {len(w)}，单放的墙 {len(o)}' for b, w, o in out), flush=True); return out
    def wall_stock(s, must=True):
        for _ in range(12):
            if s.p.hit(): s.recover()
            c = s.know_walls(s.still())
            if c and abs(c[0][0] - tray.FIRST) < 0.8 and not s.p.hit() and (c[0][2].startswith('wall') or (not must and c[0][2] != '?')): return {n: [2*x, q or 1] for x, k, n, q in c if n.startswith('wall')}
            try: tray.fling(s.p); time.sleep(0.4)
            except pad.Touched: pass
        if s.leg: return {}
        raise P.Miss('建筑栏翻不回开头，或者第一格的图标不认识（换号、升级后跑一次 learn.py --save）')
    PANEL = (990, 1235, 1810, 1520)
    def reachable(s, road):
        chains, small = road; out, small = [], list(small); x0, y0, x1, y1 = s.p.buttons() or s.PANEL
        for a, L in chains:
            keep = []
            for e, d, k in s.walk(a, L):
                x, y = leg(s.G, e, d, k)[1][0]
                if x0 < x < x1 and y0 < y < y1: break
                keep.append((d, k))
            rest = cells_of((a, L))[len(cells_of((a, keep))) if keep else 0:]; small += rest
            if keep: out.append((a, keep))
        return out, small
    def quick_walls(s, W, road):
        chains, small = s.reachable(road); stock = s.wall_stock(not s.leg)
        if not s.leg: s.wall_have = sum(v[1] for v in stock.values()); s.sent_chains = []; json.dump({n: v[1] for n, v in stock.items()}, open(RUN + '/have.json', 'w'))
        s.walls_out = False
        if not stock: s.lap('城墙用完了'); return small + [c for ch in chains for c in cells_of(ch)]
        s.W = sorted(stock, key=lambda n: -stock[n][1]); big = s.W[0]
        used = 0; batches = [[]]
        for a, L in chains:
            n = 1 + sum(k for _, k in L)
            if stock[big][1] - used < n + 5: small += cells_of((a, L)); continue
            batches[-1].append((a, L)); used += n
            if sum(1 + len(L) for a, L in batches[-1]) > (12 if len(batches) == 1 else 400): batches.append([])
        s.sent_chains = s.sent_chains + [c for b in batches for c in b]
        for i, b in enumerate(batches):
            if not b: continue
            steps = []
            for a, L in b:
                steps.append(([tuple(a)], drop(s.G, stock[big][0], 1, *a)))
                for e, d, k in s.walk(a, L): steps.append(([(e[0] + d[0]*m, e[1] + d[1]*m) for m in range(1, k+1)], leg(s.G, e, d, k)))
            want = stock[big][1] - sum(len(c) for c, _ in steps); done = None
            try: s.p.many([v for _, v in steps], f'城墙第 {i+1} 批'); done = len(steps); got = s.read_stock(big); far = s.moved(); s.p.check()
            except pad.Touched as e:
                done = e.done if done is None else done
                small += [c for cs, _ in steps[done:] for c in cs]; s.recover(); stock = s.wall_stock(False)
                if big not in stock: small += [c for q in batches[i+1:] for ch in q for c in cells_of(ch)]; break
                continue
            if far: raise Again('有一笔没抓住箭头，把地图拖走了，后面的都偏了')
            if i == 0 and got is not None and abs(got - want) > 2: raise (Again if s.leg else Shifted)(f'第一批外圈城墙：该剩 {want} 块，实际 {got} 块')
            stock[big][1] = got if got is not None and abs(got - want) < 40 else want
        s.walls_out = False; count = 0
        while small and stock:
            order = sorted(stock, key=lambda n: -stock[n][0]); quota = {}; rest = len(small)
            for n in sorted(order, key=lambda n: stock[n][1]): quota[n] = min(rest, stock[n][1]); rest -= quota[n]
            who = []; left = small
            for n in order: part, left = left[:quota[n]], left[quota[n]:]; who += [(n, c) for c in part]
            try: s.p.many([drop(s.G, stock[n][0], 1, *c) for n, c in who], '单放城墙')
            except pad.Touched as e: small = [c for _, c in who[e.done:]] + left; s.recover(); stock = s.wall_stock(False); continue
            count = len(who); s.walls_out = len(who) == sum(v[1] for v in stock.values()); small = left; break
        s.lap(f'城墙 {len(chains)} 笔加 {count} 块单放'); return small
    @staticmethod
    def walk(a, L):
        for d, k in L: yield a, d, k; a = (a[0] + d[0]*k, a[1] + d[1]*k)
    def read_stock(s, name):
        for x, k, n, q in s.still(0.8):
            if n == name: return q
        return None
    matched = False
    def one_face(s, c):
        seen = {q[1] for q in c}
        for i, (x, k, n, q) in enumerate(c):
            if k < 0 or k in s.first or n in ('?', '其他') or n.startswith('wall'): continue
            K = [j for j, (m, _) in s.first.items() if m == n]
            if len(K) == 1 and K[0] not in seen and (q or 1) <= s.first[K[0]][1] - len(s.placed[n]): c[i] = (x, K[0], n, q); print(f'  {n} 换了个编号 {K[0]}→{k}，还是那一格', flush=True)
        return c
    def left_over(s):
        out = s.inventory()
        for k, (n, q) in list(s.slots.items()):
            K = [j for j, (m, _) in s.first.items() if m == n]
            if k not in s.first and len(K) == 1 and K[0] not in s.slots and q <= s.first[K[0]][1]: s.slots[K[0]] = s.slots.pop(k)
        return out
    def blocked(s, c, todo):
        if not s.p.halved or not s.matched: return 0
        n = 0
        while n < len(c) and c[n][1] >= 0 and c[n][2] not in ('?', '其他') and not todo.get(c[n][2]): n += 1
        n -= 1
        kinds = sum(map(bool, todo.values())); rounds = lambda see: -(-kinds // see); return min(n, 7) if 0 < n < len(c) - 1 and rounds(len(c) - 1 - n) - rounds(len(c) - 1) >= 2 else 0
    blur = ()
    def verify_batch(s, c, expect, who):
        last = {who[-1][1]['type']}; gone = set()
        for look in range(3):
            off = {n for _, k, n, q in c if k in expect and expect[k] != (q or 1) and not n.startswith('wall')}; seen = {k for _, k, _, _ in c}
            if s.at_start and len(c) >= 9: gone |= {k for k, v in expect.items() if v > 0 and k not in seen}
            whole = bool(c) and all(k >= 0 and n != '?' for _, k, n, _ in c) and (not s.at_start or abs(c[0][0] - tray.FIRST) < .8) and all(abs(q[0] - p[0] - tray.PITCH) < 2 for p, q in zip(c, c[1:]))
            if s.p.hit() or not off - last and gone <= seen and (whole or not look):
                if not whole: s.blur = [*s.blur, (last, [b['type'] for _, b in who])]
                return c
            if off - last or look == 2: break
            time.sleep(.18); view = s.view; row = s.one_face(s.still())
            if row: c = row
            else: s.view = view
        if not s.tired: raise Again('有一下没抓起来，后面的可能抓错了，' + ('数目不对：' + '、'.join(sorted(off)) if off - last else f'栏里有 {max(1, len(gone - seen))} 格一直没认出来'))
        s.unsure = [*s.unsure, *(b['type'] for _, b in who)]; return c
    def quick_buildings(s, B):
        todo = collections.defaultdict(list)
        if s.leg: B = B + s.todo
        for b in sorted(B, key=lambda b: b['tx'] + b['ty']): todo[b['type']].append(b)
        if not s.leg: s.first = {}; s.odd = []; s.odd_mixed = False; s.back = collections.Counter(); s.placed = collections.defaultdict(list)
        spare = {}; redone = set(); s.at_start = True; placed = s.placed; quiet = 0; who = []; s.rest = {}; was = getattr(s, 'strip', None); expect = {k: 0 for k, n in enumerate(s.t.names) if n.startswith('wall')} if s.walls_out else None
        whole = False
        for lap in (0, 1):
            for _ in range(80):
                if s.p.hit(): s.recover(); spare = {}; was = expect = None; quiet = 0; s.at_start = True
                back = s.back.copy(); c = s.one_face(s.still(was=was, expect=expect)); strange = False
                if who and expect: c = s.verify_batch(c, expect, who)
                s.note_odd(c)
                who = []
                if s.moved() and not s.p.hit(): raise Again('摆建筑的时候地图被拖动了，前面的都偏了')
                jump = s.blocked(c, todo)
                if jump:
                    for i, (x, k, n, q) in enumerate(c):
                        if k < 0 or n in ('?', '其他') or n.startswith('wall') or not 60 < x < 1330: continue
                        s.first.setdefault(k, (n, q or 1))
                        if i < jump: spare.setdefault(k, q or 1)
                    print(f'  栏里左边 {jump} 格这一屏不放，翻过去', flush=True)
                    try: tray.scroll(s.p, -2 * jump * tray.PITCH); was = expect = None; s.at_start = False
                    except pad.Touched: pass
                    continue
                trap = min((x for x, _, n, _ in c if n == '其他'), default=1e9)
                for x, k, n, q in reversed(c):
                    if n == '其他' or n.startswith('wall') or not 60 < x < 1330: continue
                    if n == "?" or k < 0: strange = strange or x < trap; continue
                    if k in spare:
                        if (q or 1) > spare[k]: s.back[n] += (q or 1) - spare[k]; spare[k] = q or 1
                        continue
                    s.first.setdefault(k, (n, q or 1)); take = min(q or 1, len(todo[n])); use, todo[n] = todo[n][:take], todo[n][take:]; spare[k] = (q or 1) - take
                    who += [(x, b) for b in use]; placed[n] += use
                print('  栏', [f'{n}{q or 1}@{x:.0f}' for x, k, n, q in c], '放', len(who), flush=True)
                if who:
                    try: s.p.many([drop(s.G, 2*x, building_size(b['type']), b['tx'], b['ty']) for x, b in who], '连放建筑')
                    except pad.Touched as e:
                        undone = [b for _, b in who[e.done:]]; n = undone[0]['type'] if undone else None; had = sum(q or 1 for _, _, m, q in c if m == n) - sum(b['type'] == n for _, b in who[:e.done])
                        first = s.at_start; s.back = back; s.recover(); c = s.still(); now = sum(q or 1 for _, _, m, q in c if m == n)
                        if undone and first and now < had and (now or had == 1): undone = undone[1:]
                        for b in reversed(undone): placed[b['type']].remove(b); todo[b['type']].insert(0, b)
                        spare = {}; was = expect = None; quiet = 0; s.at_start = True; continue
                    was = s.strip; expect = dict(spare); continue
                was = expect = None; s.rest = {}
                for _, k, n, q in c:
                    if n not in ('?', '其他'): s.rest[n] = s.rest.get(n, 0) + (q or 1)
                whole = any(n == '其他' for _, _, n, _ in c)
                if not any(todo.values()) or whole: break
                if s.p.hit(): continue
                try: tray.scroll(s.p, -1150); quiet += 1; s.at_start = False
                except pad.Touched: continue
                if quiet > 12: break
            if lap or not s.last_leg: break
            s.know_odd(whole and not getattr(s.p, 'disturbed', 0))
            if sum(len(todo[n]) for n in {*s.new_look}) <= 2: break
            try: tray.home(s.p)
            except pad.Touched: pass
            spare = {}; was = expect = None; quiet = 0; who = []; whole = False; s.at_start = True
        if s.last_leg and any(todo.values()) and strange and not s.new_look: s.trouble.append('有建筑没放上，栏里又有不认识的图标：可能升级或换了皮肤，跑一次 python autoplace/learn.py --save')
        s.lap(f'建筑 {sum(map(len, placed.values()))} 座'); s.placed = placed; s.todo = [b for v in todo.values() for b in v]
    new_look = (); unknown = 0
    def know_walls(s, c):
        known = sum(q or 1 for _, _, n, q in c if n.startswith('wall')); first = not hasattr(s, 'wall_have')
        for i in reversed(range(len(c) - 1)):
            (x, k, n, q), right = c[i], c[i+1]
            if n != '?' or right[1] < 0: continue
            many = (q or 0) >= 20 and (c[i-1][2].startswith('wall') if i else abs(x - tray.FIRST) < 0.8)
            if not right[2].startswith('wall') and not many and not (first and s.t.have.get('wall') == known + (q or 1) and (c[i-1][2].startswith('wall') if i else abs(x - tray.FIRST) < 0.8)): continue
            n = f'wall_{len(s.t.names)}'; k = s.t.add(tray.icon(s.view, x), n, (c[i-1][1] if i and c[i-1][1] >= 0 else None, right[1])); c[i] = (x, k, n, q); s.new_wall = True; print(f'  没见过的墙的图标，{q or 1} 块', flush=True)
        return c
    new_wall = False; odd_mixed = False
    def note_odd(s, c):
        row = []
        for i, (x, k, n, q) in enumerate(c):
            if n == '其他': break
            if n != '?' or not 60 < x < 1330: continue
            a = tray.icon(s.view, x)
            for j, right in ((i - 1, True), (i + 1, False)):
                if 0 <= j < len(c) and c[j][1] >= 0 and c[j][2] not in ('?', '其他') and not c[j][2].startswith('wall') and tray.differ(a, s.t.icons[c[j][1]]) < 24:
                    c[i] = (x, s.t.beside(a, c[j][1], right), c[j][2], q); print(f'  {c[j][2]} 有 {q or 1} 座升了级，样子差不多', flush=True); break
            if c[i][2] != '?': continue
            gap = s.t.between(c, i, s.at_start); same = next((o for o in s.odd if tray.differ(o['icon'], a) < 12), None); edge = not any(q[1] >= 0 and q[2] not in ('?', '其他') for q in c[i+1:])
            R = s.t.rank; lo = max((R[p[1]] for p in c[:i] if p[1] >= 0 and p[2] != '?'), default=-1.0); hi = min((R[p[1]] for p in c[i+1:] if p[1] >= 0 and p[2] != '?'), default=1e9)
            if same: same['gap'], same['edge'], same['lo'], same['hi'] = same['gap'] or gap, same['edge'] and edge, max(same['lo'], lo), min(same['hi'], hi)
            else: same = {'icon': a, 'gap': gap, 'q': q or 1, 'edge': edge, 'lo': lo, 'hi': hi}; s.odd.append(same)
            row.append(next(j for j, o in enumerate(s.odd) if o is same))
            if row != sorted(row): s.odd_mixed = True
    def know_odd(s, sure):
        now = collections.Counter(); s.new_look = []; s.unknown = sum(o['q'] for o in s.odd)
        for n, q in s.first.values(): now[n] += q
        if not sure: return
        if not s.odd: s.t.have = {**now, 'wall': s.wall_have}; return
        old = {n: q for n, q in s.t.have.items() if n != 'wall'}; lost = {n: old.get(n, 0) - now[n] for n in {*old, *now} if old.get(n, 0) != now[n]}
        if min(lost.values(), default=0) < 0: return
        if sum(lost.values()) != s.unknown:
            inner = [o for o in s.odd if not o['edge']]
            if sum(lost.values()) != sum(o['q'] for o in inner): inner = next((s.odd[:k] for k in range(len(s.odd)) if all(o['edge'] for o in s.odd[k:]) and sum(o['q'] for o in s.odd[:k]) == sum(lost.values())), None)
            if inner is None: return
            s.odd, s.unknown = inner, sum(o['q'] for o in inner)
        got = [(o, o['gap'] and s.t.who(o['gap'], lost)) for o in s.odd]
        if not all(n for _, n in got) and s.odd_mixed is False:
            row = s.t.in_order(s.odd, lost); got = list(zip(s.odd, row)) if row else got
        for o, n in got:
            if not n or sum(p['q'] for p, m in got if m == n) != lost[n]: continue
            k = s.t.add(o['icon'], n, o['gap']) if o['gap'] else s.t.beside(o['icon'], max((j for j, m in enumerate(s.t.names) if m == n), key=s.t.rank.__getitem__), True); s.first[k] = (n, o['q']); s.new_look += [n] * o['q']; s.unknown -= o['q']; print(f'  没见过的图标：按栏里的位置，是 {n}，{o["q"]} 座', flush=True)
    def stock_walls(s):
        s.wcells = [(x, n, q or 1) for x, k, n, q in s.still() if n.startswith('wall')]; s.rest = {n: q for n, q in getattr(s, 'rest', {}).items() if not n.startswith('wall')}
        for _, n, q in s.wcells: s.rest[n] = s.rest.get(n, 0) + q
        return sum(q for _, _, q in s.wcells) - s.spare_walls
    def fix_walls(s, W, wrong):
        s.spare_walls = max(0, s.wall_have - len(W)); lack = max(0, len(W) - s.wall_have); tried = set(); ghost = set(); last = set(); WS = set(W); s.wall_more = []; s.bare = set(); before = []
        if s.at_start: left = sum(q for n, q in s.rest.items() if n.startswith('wall')) - s.spare_walls
        else: tray.home(s.p); left = s.stock_walls()
        for t in range(4):
            miss, more = wrong; ghost |= last & set(more); more = [c for c in more if c not in ghost]
            if more and len(miss) - lack - left < len(more): ghost |= set(more); more = []
            s.wall_short = left; s.wall_more = more
            if len(miss) <= lack and left == 0 and not more: return miss
            if before.count((miss, more, left)) >= 1 and not (left > 0 and not miss): return miss
            before.append((miss, more, left))
            s.say(f'城墙：缺 {miss} 多 {more} 栏里多剩 {left}'); s.trouble.append(f'城墙修过一次：缺 {len(miss)} 多 {len(more)} 剩 {left}')
            if miss or more or left < 0:
                if len(miss) - lack > left + len(more): more = audit.walls_wrong(s.seen, s.G0, W, s.inside, loose=True)[1]
                if left < 0 and not more: more = s.beyond(WS)[:-left]
                last = set(more)
                for c in more:
                    if not s.p.presses(*s.px(c[0] + .5, c[1] + .35)): continue
                    if not s.pull(*s.px(c[0] + .5, c[1] + .35)): ghost.add(c); s.bare.add(c)
                tray.home(s.p); left = s.stock_walls()
                if 0 < left < len(miss):
                    f = audit.detail(s.seen, s.G0, miss)
                    for c in sorted(miss, key=lambda c: f[c])[:8]:
                        if left <= 0: break
                        s.place_walls([c], left); left = s.stock_walls()
                else: s.place_walls(miss, left)
                wrong = audit.walls_wrong(s.walls_only(), s.G0, W, s.inside)
            else:
                f = audit.detail(s.seen, s.G0, W); cand = sorted((c for c in W if c not in tried and (audit.hidden(s.G0, c) or any((c[0]+a, c[1]+b) in WS for a, b in ((1, 0), (0, 1), (1, 1))))), key=lambda c: (not audit.hidden(s.G0, c), f[c]))[:8]
                if not cand: break
                tray.home(s.p); left = s.stock_walls()
                for c in cand:
                    if left <= 0: break
                    tried.add(c); s.place_walls([c], left); left = s.stock_walls()
                continue
            tray.home(s.p); left = s.stock_walls()
        s.wall_short = left; s.wall_more = [c for c in wrong[1] if c not in ghost]; return wrong[0]
    def place_walls(s, cells, left):
        todo = list(cells)[:max(0, left)]; ops = []
        for x, n, q in sorted(s.wcells, reverse=True): part, todo = todo[:q], todo[q:]; ops += [drop(s.G, 2*x, 1, *c) for c in part]
        if ops: s.p.many(ops, '补墙'); time.sleep(0.1); P.deselect(s.p)
    def beyond(s, W):
        out = []
        for a, L in s.sent_chains:
            for e, d, k in s.walk(a, L):
                c = (e[0] + d[0]*(k+1), e[1] + d[1]*(k+1))
                if c not in W and c not in s.inside and 0 <= c[0] < 44 and 0 <= c[1] < 44 and c not in out: out.append(c)
        f = audit.detail(s.seen, s.G0, out); return sorted((c for c in out if f[c] > 20), key=lambda c: -f[c])
    def pull(s, x, y):
        if not s.p.presses(x, y): return False
        P.deselect(s.p); s.p.tap(x, y, why='选中放偏的'); time.sleep(0.4); q = nav.find(s.p.half(), 'remove', (300, 600, 1100, 760))
        if q[0] < 0.8: P.deselect(s.p); return False
        s.p.tap(2 * q[1], 2 * q[2], '移除'); time.sleep(0.3); return True
    def fix_buildings(s, odd):
        bad = []; s.t.gone = set(); s.book = {}; got = []
        for k in odd:
            on = [c for c in fill.cells_at(building_size(k[0]), k[1], k[2]) if c in s.stands]
            if on and s.lift_off(on): got.append(k)
        for k in odd:
            r = s.put(k[0], building_size(k[0]), k[1], k[2]); s.trouble.append(f'{k[0]} ({k[1]},{k[2]}) 看着放偏了，{"收回重放" if k in got else "没能收回"}：{r}')
            if r != 'ok': bad.append(k); continue
            s.back[k[0]] = max(0, s.back[k[0]] - 1); s.used(k[0])
        P.deselect(s.p); return bad
    def lift_off(s, on):
        u, v = min(on, key=lambda c: abs(c[0] - sum(q[0] for q in on) / len(on)) + abs(c[1] - sum(q[1] for q in on) / len(on)))
        if not s.pull(*s.px(u + .5, v + .5)): return False
        gone, grow = set(), {(u, v)}
        while grow: gone |= grow; grow = {(a + i, b + j) for a, b in grow for i in (-1, 0, 1) for j in (-1, 0, 1)} & s.stands - gone - s.rightly
        s.stands -= gone; return True
    def used(s, n):
        if s.rest.get(n): s.rest[n] -= 1; s.rest = {k: v for k, v in s.rest.items() if v > 0}
    def show(s, only):
        for _ in range(4):
            for look in range(4):
                im = s.p.half()
                if s.p.state_of(im) == 'open': break
                time.sleep(0.4)
            else: raise pad.Unsafe('菜单没开着')
            s.p.only = P.only_on(im)
            if s.p.only == only: return
            s.p.only = None; s.p.tap(2540, 498, '只显示城墙' if only else '恢复显示', allow=('open',)); time.sleep(0.35)
        raise P.Miss('“只显示城墙”切换不过来')
    def walls_only(s):
        p = s.p; P.menu(p, True); s.show(True); P.menu(p, False); im = s.seen = p.shot(); print('  · 截到', flush=True); P.menu(p, True); s.show(False); P.menu(p, False); return im
    def tidy(s):
        for k in range(3):
            try:
                if P.steady(s.p) == 'closed': P.menu(s.p, True)
                s.show(False); P.menu(s.p, False); return
            except pad.Unsafe:
                if k == 2 or s.p.hit(): raise
                time.sleep(0.6)
    def compare(s, im, B, W):
        foot = {(b['type'], b['tx'], b['ty']): fill.cells_at(building_size(b['type']), b['tx'], b['ty']) for b in B if b['type'] != holes.HIDDEN}; inside = {c for v in foot.values() for c in v}; WS = {tuple(c) for c in W}
        g = audit.ground(im, s.base, s.G, s.Gb, inside, WS); hid = lambda c: audit.hidden(s.G, c); gone = [k for k, v in foot.items() if sum(-.5 < g[c] < .5 and not hid(c) and not (k[0] == 'dark_spell_factory' and c[0] - k[1] + c[1] - k[2] < 2) for c in v) >= (1 if k[0] == 'dark_spell_factory' else 2)]; gone += s.slid(g, foot, gone, inside | WS | {c for b in B if b['type'] == holes.HIDDEN for c in fill.cells_at(2, b['tx'], b['ty'])}); vague = s.behind(g, foot, WS, {c for b in B if b['type'] == holes.HIDDEN for c in fill.cells_at(2, b['tx'], b['ty'])}); s.inside = inside - {c for k in gone for c in foot[k]}; miss, more = audit.walls_wrong(im, s.G, WS, s.inside)
        if s.home and more:
            was = audit.detail(s.base.resize((2800, 1840)), s.Gb, more); now = audit.detail(im, s.G, more); more = [c for c in more if now[c] - was[c] >= 6]
        s.veiled = [k for k, v in foot.items() if k not in gone and 2 * sum(c in SHADE for c in v) >= len(v)]
        s.stands = {(x, y) for x in range(44) for y in range(44) if g[x, y] > .5 and not hid((x, y)) and (x, y) not in WS and (x, y) not in set(more)}; s.rightly = {c for k, v in foot.items() if k not in gone for c in v}
        s.vague = [k for k in vague if k not in gone]; full = {(x, y) for x in range(44) for y in range(44) if not -.5 < g[x, y] <= .5 or hid((x, y))}; s.taken = full | (WS - set(miss)) | set(more); over = {c for c in full - inside - WS if not hid(c)}
        return gone, miss, more, sorted(c for c in over if all((c[0]+i, c[1]+j) in over for i in (0, 1) for j in (0, 1)))
    def slid(s, g, foot, gone, taken):
        L = []; mean = lambda C: sum(min(1.0, max(0.0, float(g[c]))) for c in C) / len(C)
        for k, v in foot.items():
            if k in gone or k[0] == 'dark_spell_factory': continue
            v = set(v)
            for d in ((i, j) for i in (-1, 0, 1) for j in (-1, 0, 1) if i or j):
                to = {(x + d[0], y + d[1]) for x, y in v}
                if (to - v) & taken or not all(0 <= x < 44 and 0 <= y < 44 for x, y in to): continue
                new, old = ([c for c in C if not audit.hidden(s.G, c)] for C in (to - v, v - to))
                if new and old and min(g[c] for c in old) < .5 and mean(new) > mean(old): L.append(k); break
        return L
    vague = ()
    def behind(s, g, foot, WS, T):
        if not audit.COVER: return []
        return corner.unsure(g, foot, WS, {(x, y) for x in range(44) for y in range(44) if audit.covered(s.G, (x, y))}, T)
    def unseen(s, B):
        bad = []; T = [b for b in B if b['type'] == holes.HIDDEN]; s.dim = set(); sure = []; at = lambda b: s.px(b['tx'] + 1, b['ty'] + 1); T.sort(key=lambda b: not s.p.presses(*at(b)))
        for b in T:
            r = '看不清'
            if s.p.presses(*at(b)):
                for _ in range(2):
                    s.p.aim(at(b)); P.deselect(s.p); was = s.p.half(); s.p.tap(*at(b), why='看特斯拉在不在位'); time.sleep(0.4); r = s.circled(s.p.half(), was, b)
                    if r == '在位': sure.append((view.gray(was), (b['tx'], b['ty']))); break
            elif len(sure) > 1:
                s.p.aim(at(b)); P.deselect(s.p); im = view.gray(s.p.half())
                if audit.same_look(im, s.px, sure, [(o['tx'], o['ty']) for o in B if building_size(o['type']) == 2 and o['type'] != holes.HIDDEN and s.p.sees(*at(o))], (b['tx'], b['ty'])): r = '在位'
            if r != '在位': bad.append((b['type'], b['tx'], b['ty']))
            if r == '看不清': s.dim.add((b['type'], b['tx'], b['ty']))
        if T: P.deselect(s.p)
        return bad
    dim = frozenset()
    def circled(s, im, was, b):
        R = P.Ruler(s.G, 2); f = R.find(im, (b['tx'], b['ty']), before=was); here = (f[1], f[2]) == (b['tx'], b['ty'])
        if here and (f[0] >= 0.45 or f[0] >= 0.3 and not R.tie): return '在位'
        return '不在位' if not here and f[0] >= 0.45 else '看不清'
    def settle(s, B, W):
        was = None; s.unread = False; full = B; lack = max(0, len(W) - s.wall_have); s.spare_walls = max(0, s.wall_have - len(W)); s.bare = set(); s.t.gone = set(); s.book = {}
        for t in range(4):
            s.sync(); s.G0 = s.G; P.deselect(s.p); print('  · 镜头对好', flush=True); s.rest = s.left_over(); print('  · 栏数完', flush=True); s.at_start = False; more_of = lambda n: sum(q for k, (m, q) in s.slots.items() if m == n)
            for b in [b for b in s.todo if s.mend and more_of(b['type']) and not any(b is q for q in s.treed)]:
                if s.put(b['type'], building_size(b['type']), b['tx'], b['ty']) == 'ok': s.todo = [m for m in s.todo if m is not b]
                P.deselect(s.p); s.rest = s.left_over()
            B = [b for b in full if not any(b is m for m in s.todo)]; im = s.walls_only(); print('  · 截好图', flush=True); gone, miss, more, over = s.compare(im, B, W); more = [c for c in more if c not in s.bare]; need = collections.Counter(b['type'] for b in B); s.kinds = {}
            for n in {*need, *(m for m, _ in s.first.values() if not m.startswith('wall') and m not in ('?', '其他'))}:
                K = [k for k, (m, _) in s.first.items() if m == n]; d = sum(s.slots.get(k, (n, 0))[1] for k in K) - sum(s.first[k][1] for k in K) + need[n]
                if d: s.kinds[n] = d; print(f'  {n} 数目不对：编号、原来、现在 {[(k, s.first[k][1], s.slots.get(k, (n, 0))[1]) for k in K]}，栏里 {[(k, q) for k, (m, q) in s.slots.items() if m == n]}', flush=True)
            short = {k[0] for k in gone} | {n for n, d in s.kinds.items() if d > 0}
            s.unsure = [*s.unsure, *(n for last, what in s.blur if short & set(what) - last for n in what)]; s.blur = ()
            left = sum(q for n, q in s.rest.items() if n.startswith('wall')) - s.spare_walls; s.wall_short, s.wall_more = left, more; s.clean = not (s.unread or gone or s.kinds or more or over or left or len(miss) > lack)
            if s.clean: gone = s.unseen(B); s.clean = not gone
            print(f'  总对账 {t+1}：建筑不在位 {gone} 缺墙 {miss} 多墙 {more} 多占 {over} 栏里墙多剩 {left} 种类对不上 {s.kinds}', flush=True); s.over = over
            same = was == (gone, miss, more, over, left, s.kinds); was = (gone, miss, more, over, left, dict(s.kinds))
            if s.clean or t == 3 or same or not s.mend or gone and all(k[0] == holes.HIDDEN for k in gone): break
            if len(gone) > 6: raise Shifted(f'{len(gone)} 座建筑不在该在的位置，不一座座修了')
            if len(miss) + len(more) > 50: raise Shifted(f'城墙缺 {len(miss)} 块、多 {len(more)} 块，不一块块修了')
            s.p.tell('有几处不对，正在改'); s.trouble.append(f"总对账 {t+1}：建筑不在位 {len(gone)} 缺墙 {len(miss)} 多墙 {len(more)} 多占 {len(over)} 栏里墙多剩 {left} 种类对不上 {s.kinds}")
            if s.mine is not None: s.yours = any(c not in s.mine for c in over); over = [c for c in over if c in s.mine]
            while over:
                g, grow = set(), {over[0]}
                while grow: g |= grow; grow = {c for c in over if c not in g and any(max(abs(c[0]-a), abs(c[1]-b)) <= 1 for a, b in g)}
                on = [c for c in {(a + i, b + j) for a, b in g for i in (0, 1) for j in (0, 1)} if c in s.stands and c not in s.rightly]
                if on: s.lift_off(on)
                over = [c for c in over if c not in g]
            odd = list(gone)
            for n, d in s.kinds.items():
                if d > sum(k[0] == n for k in gone): odd += [(n, b['tx'], b['ty']) for b in B if b['type'] == n and (n, b['tx'], b['ty']) not in gone]
            if odd: s.t.gone = set(); s.book = {}; s.fix_buildings(odd)
            if (odd or s.over) and (miss or more): _, miss, more, _ = s.compare(s.walls_only(), B, W); more = [c for c in more if c not in s.bare]
            if miss or more or left: s.fix_walls(W, (miss, more))
        if s.clean: view.remember()
        return miss, [(b['type'], b['tx'], b['ty'], '没放上' if s.rest.get(b['type']) else '号里没有了') for b in s.todo], gone
    def locate_now(s):
        h = s.p.half()
        for R in (130, 420):
            try: G = view.grid(h, R)
            except view.Lost: continue
            x, y = map(float, G.tile_to_pixel(0, 0)); o = view.now['o']
            if max(abs(x - o[0]), abs(y - o[1])) < 40: return G
            break
        s.sync(); return s.G
    def rings(s):
        fresh, s.clean = s.clean, False
        if fresh and not s.p.hit(): im = s.seen
        else: s.tidy(); P.deselect(s.p); s.G = s.G0 = s.locate_now(); im = s.walls_only()
        im.save(RUN + '/rings.png', compress_level=1); H, _ = holes.see(im, s.base, s.G, s.Gb); s.p.check(); print('  白圈', H, flush=True); return H
    def differs(s, B, W):
        gone, miss, more, over = s.compare(s.seen, B + [{'type': t, 'tx': x, 'ty': y} for t, x, y in s.added if t != 'wall'], list(W) + [(x, y) for t, x, y in s.added if t == 'wall']); return gone, miss, [c for c in more if c not in s.bare], over
    def recount(s, B):
        s.rest = s.left_over(); need = collections.Counter(b['type'] for b in B) + collections.Counter(t for t, x, y in s.added if t != 'wall'); out = {}
        for n in need:
            K = [k for k, (m, _) in s.first.items() if m == n]; d = sum(s.slots.get(k, (n, 0))[1] for k in K) - sum(s.first[k][1] for k in K) + need[n]
            if d > 0: out[n] = d
        return out
    def adjust(s, H):
        left = {}; done = 0
        for n, q in s.inventory().items(): k = 'wall' if n.startswith('wall') else n; left[k] = left.get(k, 0) + q
        names = [n for n in s.t.names if n.startswith('wall')]; print('  栏里剩', left, flush=True); s.t.gone = set(); s.book = {}
        for h in sorted(H, key=len, reverse=True):
            one = fill.sure(h, left, s.taken)
            if not one or one in s.guessed: continue
            t, x, y = one; size = 1 if t == 'wall' else building_size(t); r = '没有了'; s.added += [one] if one not in s.added else []
            for n in (names if t == 'wall' else [t]):
                s.t.gone.discard(n); r = s.put(n, size, x, y)
                if r != '没有了': break
            if r == 'ok' and t == 'wall':
                P.deselect(s.p); tray.home(s.p); r = 'ok' if sum(q or 1 for _, _, n, q in s.still() if n.startswith('wall')) < left['wall'] else '放不进去'
            if r != 'ok': s.added.remove(one)
            s.p.check(); s.guessed.add(one); print(f'  补 {t} ({x},{y})：{r}', flush=True)
            if r == 'ok': left[t] -= 1; done += 1; s.taken |= fill.cells_at(size, x, y); s.used(n)
        P.deselect(s.p); return done, {k: v for k, v in left.items() if v > 0 and k != holes.HIDDEN}
