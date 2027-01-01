import os, time
import numpy as np
from PIL import Image
import view
from pad import Base, Unsafe, near

HERE = os.path.dirname(os.path.abspath(__file__))
PITCH = 437.4
FIRST = 57
CARD = 394
LATE = "等太久没看到村庄主界面。进到主界面后，回应用再点一次“摆上去”"
gray = lambda im: np.asarray(im.convert("L"), dtype=np.float32)
MARKS = {n: Image.open(os.path.join(HERE, "nav", n + ".png")).convert("L")
         for n in ("hand", "remove", "enabled", "ranked", "restored", "idle", "key")}


def find(im, name, box, scales=(1.0,)):
    b = gray(im.crop(box)); best = (-1.0, 0, 0)
    for f in scales:
        t = MARKS[name]; t = t if f == 1 else t.resize((round(t.width * f), round(t.height * f)), Image.BILINEAR)
        s, col, row = view._ncc(b, np.asarray(t, dtype=np.float32)); best = max(best, (s, box[0] + int(col) + t.width // 2, box[1] + int(row) + t.height // 2))
    return best

def hand(im):
    q = find(im, "hand", (200, 820, 1000, 915)); return q if q[0] > 0.8 else max(q, find(im, "hand", (200, 640, 1000, 875)))

def page(im):
    st = Base.state_of(im)
    if st != "other": return "edit" if st == "closed" else "menu"
    if near(im, (300, 30), (227, 225, 214), 14) and near(im, (350, 858), (204, 234, 115)) and (near(im, (612, 858), (204, 234, 115)) or near(im, (612, 858), (208, 208, 208), 14)) and near(im, (1333, 57), (251, 251, 252)):
        a, b = im.getpixel((400, 168)), im.getpixel((820, 168))
        if sum(a) > sum(b) + 60: return "village"
        if sum(b) > sum(a) + 60: return "war"
        return "?"
    if near(im, (480, 570), (232, 232, 225), 12) and near(im, (620, 570), (204, 234, 116)) and find(im, "restored", (480, 395, 920, 460))[0] > 0.85: return "restored"
    s, x, y = hand(im)
    return "home" if s > 0.8 and np.percentile(gray(im.crop((x - 34, y - 27, x + 34, y + 27))), 96) > 215 else "?"

def chosen(im):
    a = np.asarray(im, dtype=np.int16)[330:620]; m = a.mean(0); flat = a.std(0).mean(1) < 14
    lit = flat & ((np.abs(m - 224).max(1) < 14) | (np.abs(m - np.array([207, 248, 120])).max(1) < 16)); xs = np.flatnonzero(lit)
    for x in xs:
        if x + 445 < 1400 and lit[x:x+6].sum() >= 4 and lit[x+438:x+450].sum() >= 4: return int(x)
    return None

def banned(im, x0, x1):
    box = (max(0, int(x0)), 340, min(1400, int(x1)), 420)
    if box[2] - box[0] < 250: return "看不全"
    for n, zh in (("enabled", "正在使用"), ("ranked", "排位战防守")):
        if find(im, n, box, (1.0, 1.06, 1.12))[0] > 0.7: return zh
    return ""

def moved(a, b, dx):
    A, B = gray(a)[400:610:3], gray(b)[400:610:3]; lo, hi = sorted((0, dx)); best = None
    for k in range(int(lo) - (60 if dx < 0 else 30), int(hi) + (60 if dx > 0 else 30)):
        d = float(np.abs(B[:, max(0, k):1400 + min(0, k)] - A[:, max(0, -k):1400 - max(0, k)]).mean())
        if best is None or d < best[0]: best = (d, k)
    return best[1]


def at_start(im):
    c = chosen(im); w = 32 if c is not None and c < 60 else 50; a = gray(im)[360:600, :w]; return float((a.max(1) - a.min(1)).max()) < 14


class Taken(Unsafe):
    pass


class Nav:
    def __init__(self, p, say=lambda t: None):
        self.p, self.say = p, say
    def look(self):
        self.im = self.p.half(); q = page(self.im)
        if q != getattr(self, 'was', None): self.was = q; self.note(f'到了 {q}')
        return q
    def note(self, what):
        t = time.time(); print(f'  导航 {t - getattr(self, "t", t):.1f}s {what}', flush=True); self.t = t
    def tap(self, x, y, why, ok):
        fresh = time.time() - self.p.last[0] < 0.5 and self.p.last[1] is self.im
        if (page(self.im) if fresh else self.look()) not in ok: raise Unsafe(f"画面变了，没按“{why}”")
        self.p.raw(f"d 0 {x} {y};w 60;u 0", why); self.note(f'按了 {why}')
    def wait(self, ok, limit, hint="", after=8, end=""):
        t = time.time(); told = False
        while time.time() - t < limit:
            q = self.look()
            if q in ok: return q
            if q == "restored": self.tap(1398, 1142, "知道已恢复", ("restored",)); time.sleep(0.5); continue
            if hint and not told and time.time() - t > after: self.say(hint() if callable(hint) else hint); told = True
        raise Unsafe(end or not callable(hint) and hint or "等不到该出现的画面")
    def settled(self):
        a = self.p.half()
        for _ in range(8):
            b = self.p.half()
            if np.abs(gray(a)[330:620] - gray(b)[330:620]).mean() < 1.0: break
            a = b
        self.im = b; self.note('列表停稳'); return b
    def slide(self, dx):
        if self.look() != "war": raise Unsafe("不在阵型列表，没拖")
        a = self.im; dx = max(-560, min(560, dx)); x = 700 - dx / 2
        self.p.raw(";".join([f"d 0 {2*x:.0f} 1150;w 30"] + [f"m 0 {2*(x + dx*i/8):.0f} 1150;w 25" for i in range(1, 9)] + ["w 260;u 0"]), "拖列表"); return moved(a, self.settled(), dx)

    def to_list(self):
        q = self.wait(("home", "village", "war", "edit", "menu"), 300, "有弹窗就关掉，停在村庄主界面，我接着来", end=LATE)
        if q in ("edit", "menu"): return q
        for wait in (3, 6, 40):
            if q != "home": break
            s, x, y = hand(self.im); self.tap(2 * x - 40, 2 * y, "阵型编辑器", ("home",)); t = time.time()
            while True:
                q = self.wait(("village", "war", "home"), 60, "有弹窗就关掉，停在村庄主界面，我接着来", 12, LATE)
                if q != "home" or time.time() - t > wait: break
        if q == "home": raise Unsafe("打不开阵型编辑器，请看一眼屏幕")
        if q == "village": self.tap(1820, 340, "战争基地", ("village",)); q = self.wait(("war",), 10)
        self.settled(); return q
    def rewind(self):
        total = 0; same = 0
        for _ in range(14):
            if at_start(self.im): return total
            d = self.slide(560); total += d; same = same + 1 if abs(d) < 6 else 0
            if same >= 2: return total
        raise Unsafe("阵型列表翻不回开头")
    def which(self):
        x = chosen(self.settled())
        if x is None: return None, "没看到选中的阵型，点一下要用的那格"
        bad = banned(self.im, x, x + 448)
        if bad: return None, f"这个位置{bad}，换一个" if bad != "看不全" else "把那一格拖到屏幕中间再点"
        n = (x + self.rewind() - FIRST + 22) / PITCH + 1
        return (round(n), "") if abs(n - round(n)) < 0.15 and n > 0.5 else (None, "没数清是第几格，再点一次")
    def here(self):
        x = chosen(self.settled())
        if page(self.im) != "war": return "先回到阵型列表，点一下要用的那格"
        if x is None: return "没看到选中的阵型，点一下要用的那格"
        bad = banned(self.im, x, x + 448)
        if bad: return f"这个位置{bad}，换一个" if bad != "看不全" else "把那一格拖到屏幕中间再点"
        self.x = x; return ""
    def pick(self, slot):
        if self.look() != "war": raise Unsafe("不在阵型列表")
        self.rewind(); off = 0.0; stuck = 0; want = FIRST + PITCH * (slot - 1)
        for _ in range(12):
            x = want + off
            if 40 <= x <= 1400 - CARD - 40: break
            d = self.slide(500 - x); off += d
            stuck = stuck + 1 if abs(d) < 6 else 0
            if stuck >= 2: raise Taken(f"没有第 {slot} 个阵型位")
        else: raise Taken(f"翻不到第 {slot} 个阵型位")
        bad = banned(self.im, x - 24, x + CARD + 24)
        if bad: raise Taken(f"第 {slot} 个位置{bad}，点一下要改用哪个")
        self.tap(round(2 * (x + CARD / 2)), 960, f"选第 {slot} 格", ("war",)); time.sleep(0.4); im = self.settled(); c = chosen(im)
        if c is None or abs(c + 22 - x) > 40: raise Unsafe(f"没选中第 {slot} 个位置")
        if banned(im, c, c + 448): raise Unsafe(f"第 {slot} 个位置不能摆，请重新选一个")
        self.x = c
    def enter(self, slot):
        for _ in range(5):
            if self.look() == "war" and chosen(self.im) is not None and abs(chosen(self.im) - self.x) <= 6 and not banned(self.im, self.x, self.x + 448): break
            time.sleep(0.3)
        else: raise Unsafe("选中的位置变了，没进编辑画面")
        self.p.raw("d 0 848 1716;w 60;u 0", "编辑阵型"); return self.wait(("edit", "menu"), 25, "没进到编辑画面")
