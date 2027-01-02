import os, time, json, zlib
import numpy as np
from PIL import Image
HERE = os.path.dirname(os.path.abspath(__file__))
PITCH = 143.9
FIRST = 71.95
TOP, BOT = 800, 872
HALFW = 46
Y = 1690
ORDER = ['wall','wall','wall','town_hall','clan_castle','wizard_tower','air_defense','air_defense','air_defense','mortar','mortar','hidden_tesla','x_bow',
 'inferno_tower','air_sweeper','bomb_tower','spell_tower','monolith','multi_gear_tower','multi_archer_tower','ricochet_cannon','revenge_tower','firespitter','crafted_defense',
 'super_wizard_tower','spiky_tower','firecracker_tower','hero_banner','builder_hut','builder_hut','bob_hut','elixir_collector','elixir_storage','elixir_storage','gold_mine','gold_storage',
 'dark_elixir_drill','dark_elixir_storage','helper_hut','army_camp','barracks','laboratory','spell_factory','dark_barracks','dark_spell_factory','workshop','pet_house','blacksmith',
 'hero_hall','guardian_shrine','squad_barracks']

def cells(im):
    a = np.asarray(im.convert('RGB').crop((0, 772, 1400, 905)), dtype=np.float32)
    blue = ((a[..., 2] > 140) & (a[..., 2] > a[..., 0] + 15)).astype(np.float32); col = blue[[6, 7, 8, 120, 122, 124]].mean(0)
    c = np.concatenate([[0], np.cumsum(col)]); best = None
    for o in np.arange(0, PITCH, 0.5):
        g = [o + k * PITCH for k in range(11) if 4 < o + k * PITCH < 1396]
        s = np.mean([(c[int(x) + 3] - c[int(x) - 2]) / 5 for x in g])
        if best is None or s < best[0]: best = (s, o)
    o = best[1]; out = []
    for k in range(-1, 11):
        x = o + (k + 0.5) * PITCH
        if x - HALFW < 0 or x + HALFW > 1399: continue
        l, r = int(x - 60), int(x + 60)
        if col[max(0, l):min(1400, r)].mean() > 0.5: out.append(x)
    return out
def icon(im, x):
    c = int(round(x)); w = HALFW + 7; box = np.zeros((BOT - TOP, 2 * w, 3), dtype=np.float32); a = np.asarray(im.convert('RGB').crop((0, TOP, 1400, BOT)), dtype=np.float32)
    l, r = max(0, c - w), min(1400, c + w); box[:, l - (c - w):r - (c - w)] = a[:, l:r]; return box
def differ(a, b):
    m = b[:, 7:-7]; w = m.shape[1]
    return min(float(np.abs(a[:, 7+d:7+d+w] - m).mean()) for d in range(-7, 8))
def scroll(p, dx):
    x0 = 2450 if dx < 0 else 350; dx = max(-2050, min(2050, dx))
    p.drag([(x0, Y), (x0 + dx, Y)], step=8, hold=20, settle=180, stride=60, why='翻建筑栏'); time.sleep(0.25)
def fling(p, times=3, allow=('closed', 'open')):
    one = 'd 0 300 1690;w 8;' + ';'.join(f'm 0 {300 + i*380} 1690;w 8' for i in range(1, 7)) + ';u 0'
    p.touch(';w 110;'.join([one] * times), '把栏甩回开头', allow)
def home(p):
    last = None
    for _ in range(8):
        fling(p); time.sleep(0.45); im = p.tray(); strip = lambda q: np.asarray(q.crop((0, 775, 1400, 900)), dtype=np.float32); s = strip(im)
        c = cells(im)
        if c and abs(c[0] - FIRST) < 0.8 and np.abs(strip(p.tray()) - s).mean() < 1.5: return im
        if last is not None and np.abs(s - last).mean() < 1.5: return p.half()
        last = s
    return p.half()

def single():
    D = os.path.join(HERE, '..', 'data')
    with open(os.path.join(D, 'buildings.json'), encoding='utf-8') as q: L = json.load(q)
    with open(os.path.join(D, 'th19_max_counts.json'), encoding='utf-8') as q: most = json.load(q)['上限']
    return {b['id'] for b in (L if isinstance(L, list) else L['buildings']) if most.get(b['name_zh']) == 1}

MOVING = {'squad_barracks': 22}


class Tray:
    def __init__(self):
        z = np.load(os.path.join(HERE, 'icons.npz')); self.names = [str(n) for n in z['names']]; icons = z['icons']; self.seal = zlib.crc32(icons.tobytes()); self.mark = self.seal ^ 1; self.own = os.path.join(os.environ.get('COC_RUN') or os.path.join(HERE, 'run'), 'icons_own.npz')
        self.have = json.loads(str(z['have'])) if 'have' in z.files else {}
        try:
            with np.load(self.own) as q:
                if int(q['mark']) == self.seal: self.names, icons, self.have = [str(n) for n in q['names']], q['icons'], json.loads(str(q['have']))
        except Exception: pass
        self.kept = len(self.names), dict(self.have)
        self.lone = {n: self.names.index(n) for n in single() if n in self.names}; self.icons = list(icons); self.gone = set(); self.rank = [float(i) for i in range(len(self.names))]; self.sort()
    def same(self, k):
        return self.lone.get(self.names[k], k)
    def sort(self):
        self.rows = sorted(range(len(self.names)), key=self.rank.__getitem__); self.order = [self.same(k) for k in self.rows]
        self.lib = np.stack([self.icons[k][1::3, 7:-7][:, 1::3].reshape(-1) for k in self.rows]).astype(np.float32)
    def between(self, r, i, start):
        ok = lambda q: q[2] != '?' and q[1] >= 0
        if i >= len(r) - 1 or not ok(r[i+1]): return None
        if i == 0: return (None, r[1][1]) if start and abs(r[0][0] - FIRST) < 0.8 else None
        return (r[i-1][1], r[i+1][1]) if ok(r[i-1]) else None
    def who(self, gap, lost):
        lo, hi = (-1.0 if k is None else self.rank[k] for k in gap); got = {n for k, n in enumerate(self.names) if lo <= self.rank[k] <= hi and lost.get(n)}
        return got.pop() if len(got) == 1 else None
    def in_order(self, odd, lost):
        out = []; i = 0
        for n in dict.fromkeys(self.names[k] for k in self.order):
            if not lost.get(n): continue
            R = [self.rank[k] for k, m in enumerate(self.names) if m == n]; left = lost[n]
            while left > 0 and i < len(odd):
                if max(R) < odd[i]['lo'] or min(R) > odd[i]['hi']: return None
                left -= odd[i]['q']; out.append(n); i += 1
            if left: return None
        return out if i == len(odd) else None
    def add(self, a, n, gap):
        lo, hi = (-1.0 if k is None else self.rank[k] for k in gap); same = [self.rank[k] for k, m in enumerate(self.names) if m == n and lo <= self.rank[k] < hi]
        at = max(same or [q for q in self.rank if q < hi] or [hi - 1]); return self.put(a, n, (at + min(q for q in self.rank if q > at)) / 2)
    def beside(self, a, k, right):
        r = self.rank[k]; o = [q for q in self.rank if (q > r if right else q < r)]; return self.put(a, self.names[k], (r + ((min if right else max)(o) if o else r + (1 if right else -1))) / 2)
    def put(self, a, n, rank):
        self.names.append(n); self.icons.append(np.asarray(a, dtype=np.float32)); self.rank.append(rank); k = len(self.names) - 1; j = self.same(k)
        if j != k: self.icons[j], self.icons[k] = self.icons[k], self.icons[j]
        self.sort(); return j
    def save(self):
        if self.kept == (len(self.names), self.have): return
        tmp = self.own + '.tmp.npz'; np.savez_compressed(tmp, mark=self.seal, have=json.dumps(self.have), names=np.array([self.names[k] for k in self.rows]), icons=np.stack([self.icons[k] for k in self.rows]).astype(np.float32)); os.replace(tmp, self.own)
    def compare(self, a):
        w = a.shape[1] - 14; v = np.stack([a[1::3, 7+d:7+d+w][:, 1::3].reshape(-1) for d in range(-7, 8)])
        return np.stack([np.abs(self.lib - q).mean(1) for q in v]).min(0)
    def read(self, im):
        xs = cells(im); D = np.array([self.compare(icon(im, x)) for x in xs]); n, m = D.shape if len(xs) else (0, 0)
        SKIP = 22.0; best = np.zeros((n + 1, m + 1)); best[1:, 0] = SKIP * np.arange(1, n + 1); back = np.zeros((n + 1, m + 1), int); back[1:, 0] = 2
        for a in range(1, n + 1):
            for b in range(1, m + 1):
                best[a, b], back[a, b] = min((best[a-1, b-1] + D[a-1, b-1], 1), (best[a, b-1], 0), (best[a-1, b] + SKIP, 2))
        a, b, out = n, m, []
        while a > 0:
            if back[a, b] == 1: k = self.order[b-1]; out.append((xs[a-1], k, self.names[k] if D[a-1, b-1] < MOVING.get(self.names[k], 18) else '?', round(float(D[a-1, b-1]), 1))); a -= 1; b -= 1
            elif back[a, b] == 2: out.append((xs[a-1], -1, '?', round(float(D[a-1].min()), 1))); a -= 1
            else: b -= 1
        return self.moved(out[::-1], D)
    def moved(self, r, D):
        order = self.order
        for i, q in enumerate(r):
            if q[1] >= 0: continue
            b = int(D[i].argmin()); k = order[b]; n = self.names[k]
            if n not in self.lone or D[i, b] >= MOVING.get(n, 18) or any(o[1] == k for o in r): continue
            mine = sorted((j for j, m in enumerate(self.names) if m == n), key=self.rank.__getitem__); R = [v for j, v in enumerate(self.rank) if j not in mine]
            left, right = ([self.rank[o[1]] for o in part if o[1] >= 0] for part in (r[:i], r[i+1:]))
            C = [self.rank[j] for j, m in enumerate(self.names) if m == 'clan_castle']
            if n == 'guardian_shrine' and i and r[i-1][1] < 0 and C and (left[-1] if left else -1) < min(C) and max(C) < (right[0] if right else 1e9): lo = max(C); hi = min((v for v in R if v > lo), default=lo + 1)
            elif left and not (right and r[i-1][1] < 0 <= r[i+1][1]): lo = left[-1]; hi = min((v for v in R if v > lo), default=lo + 1)
            elif right: hi = right[0]; lo = max((v for v in R if v < hi), default=hi - 1)
            r[i] = (q[0], k, n, q[3])
            if not left and not right: continue
            for t, j in enumerate(mine, 1): self.rank[j] = lo + (hi - lo) * t / (len(mine) + 1)
            self.sort(); print(f'  {n} 在建筑栏里换了位置', flush=True)
        return r
    def find(self, p, name, tries=14):
        if name in self.gone: return None
        R = self.rank; want = [R[i] for i, n in enumerate(self.names) if n == name]
        if not want: self.gone.add(name); return None
        seen_left = seen_right = False; last = None
        for _ in range(tries):
            r = self.read(p.recent(0.3)); hit = [c for c in r if c[2] == name and 60 < c[0] < 1330]
            if hit: self.cell = hit[0][1]; return hit[0][0] * 2
            edge = [c for c in r if c[2] == name]
            if edge: scroll(p, 400 if edge[0][0] < 60 else -400); continue
            known = [c for c in r if c[2] != '?']
            if not known: scroll(p, 1500); continue
            key = tuple(c[1] for c in r); stuck = key == last; last = key
            if min(want) > R[known[-1][1]]:
                if stuck and seen_right: self.gone.add(name); return None
                seen_right = stuck; scroll(p, -max(400, min(1900, (min(want) - R[known[-1][1]]) * 200)))
            elif max(want) < R[known[0][1]]:
                if stuck: self.gone.add(name); return None
                seen_left = stuck; scroll(p, max(400, min(1900, (R[known[0][1]] - max(want)) * 200)))
            else: self.gone.add(name); return None
        return None

def scan(p):
    im = home(p); seq = [icon(im, x) for x in cells(im) if x < 1300]
    for _ in range(16):
        scroll(p, -1150); im = p.half(); cur = [icon(im, x) for x in cells(im) if 100 < x < 1300]
        at = [(differ(seq[-1], c), k) for k, c in enumerate(cur)]; d, k = min(at)
        if d > 16: raise RuntimeError(f'翻栏接不上，差 {d:.0f}')
        if k == len(cur) - 1: break
        seq += cur[k+1:]
        if len(seq) >= len(ORDER) + 8: break
    return seq
