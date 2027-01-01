import datetime, io, os, socket, struct, subprocess, time
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
RUN = os.environ.get("COC_RUN") or os.path.join(HERE, "run")
GAMES = ("com.tencent.tmgp.supercell.clashofclans", "com.supercell.clashofclans")
W, H = 2800, 1840
W2, H2 = W // 2, H // 2


class Unsafe(Exception):
    pass
class Stopped(Exception):
    pass
class Touched(Exception):
    done = 0


def near(im, q, c, tol=24):
    return max(abs(a - b) for a, b in zip(im.getpixel(q), c)) < tol


def menu_reading(im):
    return measure_menu(im)[:2]


def measure_menu(im):
    """Find the Remove and Cancel rows, then check the buttons between them."""
    import numpy as np

    # Five strips inside the right end of the buttons, clear of icons and captions.
    pixels = im.crop((1304, 0, 1370, 600)).resize((5, 600), Image.Resampling.BOX)
    r, g, b = np.asarray(pixels, dtype=np.int16)[:, :, :3].transpose(2, 0, 1)

    def across(mask):
        return mask.sum(axis=1) >= 4

    def center(mask, lo, hi):
        edges = np.flatnonzero(np.diff(np.r_[False, mask[lo:hi], False]))
        matches = [(a + z) // 2 + lo for a, z in edges.reshape(-1, 2) if 30 <= z - a <= 59]
        return int(matches[0]) if len(matches) == 1 else None

    green = across((g > 155) & (g - r > 10) & (g - b > 64))
    gray = across((np.abs(r - g) < 18) & (np.abs(g - b) < 18) & (g > 108))
    remove = center(green | gray, 66, 157)
    red = across((r > 180) & (r - np.maximum(g, b) > 74))
    bottom = center(red, 485, 599)
    if bottom is None:
        return "E1 编辑菜单下沿不完整", False, None
    if remove is None or abs(remove - 113) > 18 or not 403 <= bottom - remove <= 455:
        return "E2 移除行未对齐", False, None

    def at(y):
        return round(remove + (y - 112) * (bottom - remove) / 429)

    def lit(mask, y, n=12):
        mid = at(y)
        return mask[mid-n:mid+n+1].sum() >= 1.5 * n

    if abs(at(249) - 249) > 18 or not lit(green, 471):
        return "E3 底部按钮未对齐", False, None
    line = across((np.abs(r - g) < 20) & (np.abs(g - b) < 20) & (g > 37) & (g < 108))
    if not lit(line, 431, 8) or sum(lit(green, y) for y in (46, 181, 318, 388)) < 3:
        return "E4 菜单不完整", False, None
    if not lit(green, 112) and not lit(gray, 112):
        return "E5 移除状态不清", False, None
    # In the war editor the pressed row can stay green. Compare it with the
    # adjoining controls so a dim capture of the entire menu is not a press.
    def level(y):
        mid = at(y)
        return np.median(g[mid-10:mid+10])

    dark = across((g >= 103) & (g < 190) & (g - r > 24) & (g - b > 59))
    pressed = lit(dark, 249) and level(249) + 30 < min(level(181), level(318))
    only = bool(pressed) or not lit(green, 249)
    if only and not (pressed or lit(gray, 249) or lit(red, 249) or lit(across((b > 155) & (b - r > 48)), 249)):
        return "E6 城墙开关不清", False, None
    return ("empty" if lit(gray, 112) else "full"), only, (2640, 2 * remove)


def editor_menu(im):
    return menu_reading(im)[0] in ("full", "empty")


def wrench(im):
    from nav import find

    score, x, y = find(im, "key", (1288, 393, 1400, 529))
    if score < .87 or abs(x - 1344) > 13 or abs(y - 460) > 15:
        return False
    return im.crop((x - 31, y - 40, x + 31, y + 40)).convert("L").getextrema()[1] > 218


class Base:
    FRESH = 1.0

    def __init__(self):
        self.last = (0.0, None)

    def half(self): raise NotImplementedError
    def shot(self): raise NotImplementedError
    def tray(self): return self.half()
    def closed(self): return self.state() == "closed"
    def recent(self, age=1.0): return self.last[1] if self.last[1] is not None and time.time() - self.last[0] < age else self.half()
    def state(self): return self.state_of(self.half())

    @staticmethod
    def state_of(im):
        dark = lambda q: max(im.getpixel(q)) < 120
        if near(im, (1318, 440), (247, 249, 234)) and near(im, (1345, 425), (251, 253, 240)) and dark((1345, 506)) and dark((1308, 460)): return "closed"
        if editor_menu(im): return "open"
        if wrench(im): return "closed"
        return "other"

    def front(self): pass
    def raw(self, ops, why=""): raise NotImplementedError

    def guard(self, why, allow=("closed",), at=()):
        risky = any(self.save_key(x, y) for x, y in at)
        if risky:
            self.front(); got = [self.state()]
            for _ in range(5):
                if got[-1] == "open" or got[-2:] == ["closed", "closed"]: break
                got.append(self.state())
            if got[-2:] != ["closed", "closed"] or "closed" not in allow: raise Unsafe(f"没看准菜单收没收，不按：{why}")
            if not self.may_press(): raise Unsafe(f"上一下扳手键没见反应，怕两下攒在一起，不再按：{why}")
            self.owed = True; return
        self.front(); fresh = time.time() - self.last[0] < self.FRESH and self.last[1] is not None
        st = self.state_of(self.last[1]) if fresh else "closed" if "closed" in allow and self.closed() else self.state()
        for wait in (0.15, 0.4, 0.4, 0.4):
            if st in allow: break
            time.sleep(wait); st = self.state()
        if st not in allow: raise Unsafe(f"画面是 {st}，不按：{why}")
        if st == "open":
            for x, y in at:
                if self.save_key(x, y): raise Unsafe(f"不许碰“稍后完成”和“取消”：{why}")

    def touch(self, ops, why="", allow=("closed",)):
        at = [tuple(map(float, op.split()[2:4])) for op in ops.split(";") if op.startswith("d ")]
        if at: self.guard(why, allow, at)
        return self.raw(ops, why)

    def many(self, items, why=""): raise NotImplementedError
    def save_key(self, x, y): return x > 2290 and 860 < y < 1170
    def slower(self): pass
    far = False
    def split(self, o, a): return None
    def stayed(self, im, G):
        import view
        return view.stayed(im, G)
    def buttons(self): return None
    def astray(self): return False
    halved = False
    def presses(self, x, y): return True
    def sees(self, x, y): return True
    def lowest(self): return 1500
    def reaches(self, x, y): return 40 < y < 1500
    def side(self, pts): return 0
    def turn(self, k): pass
    def aim(self, *pts): pass
    def hit(self): return False
    def check(self): pass
    def settle_down(self, edit=True): return False
    def see_idle(self, im): pass
    owed = True
    def alive(self): return True
    def may_press(self):
        if not self.owed: return True
        if not self.alive(): return False
        time.sleep(0.6); return self.state() == "closed" and self.state() == "closed" and self.owed
    def tell(self, text): pass

    def tap(self, x, y, why="", allow=("closed",)):
        return self.touch(f"d 0 {x:.1f} {y:.1f};w 60;u 0", why, allow)

    def drag(self, pts, step=14, hold=120, settle=180, stride=60, why=""):
        ops = [f"d 0 {pts[0][0]:.1f} {pts[0][1]:.1f}", f"w {hold}"]
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            n = max(1, int(max(abs(x1 - x0), abs(y1 - y0)) / stride) + 1)
            for i in range(1, n + 1):
                ops += [f"m 0 {x0+(x1-x0)*i/n:.1f} {y0+(y1-y0)*i/n:.1f}", f"w {step}"]
        ops += [f"w {settle}", "u 0"]
        return self.touch(";".join(ops), why)

    def pinch(self, cx, cy, r0, r1, steps=25, why="双指缩放", allow=("closed",)):
        ops = [f"d 0 {cx-r0} {cy}", f"d 1 {cx+r0} {cy}", "w 50"]
        for i in range(1, steps + 1):
            r = r0 + (r1 - r0) * i / steps
            ops += [f"m 0 {cx-r:.1f} {cy} 1 {cx+r:.1f} {cy}", "w 16"]
        ops += ["w 100", "u 1", "u 0"]
        return self.touch(";".join(ops), why, allow)

    def close(self, stop=False): pass


ADB = os.environ.get("COC_ADB", "adb")
LOG = os.path.join(HERE, "actions.log")
PORT = 27190
JAR = "/data/local/tmp/cocpad.jar"
_serial = ""


def serial():
    global _serial
    if not _serial:
        _serial = os.environ.get("COC_SERIAL", "")
        if not _serial:
            L = [l.split()[0] for l in subprocess.run([ADB, "devices"], capture_output=True, stdin=subprocess.DEVNULL, timeout=30).stdout.decode().splitlines()[1:] if l.endswith("device")]; L = [d for d in L if not d.startswith("emulator-")]
            if len(L) != 1: raise OSError(f"要正好连着一台平板，现在是 {L}")
            _serial = L[0]
    return _serial


def adb(*a, **k):
    return subprocess.run([ADB, "-s", serial(), *a], capture_output=True, stdin=subprocess.DEVNULL, timeout=30, **k)


def sh(cmd):
    return adb("shell", cmd).stdout.decode("utf-8", "replace")


class Pace:
    press, step, wiggles, wig, gap = 2, 8, 1, 8, 8
    leg_wait, leg_press, leg_step, leg_wiggles, leg_wig, leg_gap = 24, 12, 8, 3, 8, 16


class Pad(Base):
    def __init__(self):
        super().__init__(); self.checked = 0.0
        try:
            self._connect()
        except OSError:
            self.start(); self._connect()

    @staticmethod
    def start():
        env = dict(os.environ, MSYS_NO_PATHCONV="1")
        adb("push", os.path.join(HERE, "pad", "pad.jar"), JAR, env=env)
        adb("forward", f"tcp:{PORT}", "localabstract:cocpad")
        subprocess.Popen([ADB, "-s", serial(), "shell", f"CLASSPATH={JAR} app_process / Pad"], env=env, stdin=subprocess.DEVNULL,
                         stdout=open(os.path.join(HERE, "pad.log"), "ab"), stderr=subprocess.STDOUT)
        time.sleep(2.0)

    def _connect(self):
        self.s = socket.create_connection(("127.0.0.1", PORT), timeout=20)
        self.f = self.s.makefile("rb")
        self.s.sendall(b"s 140 92 50\n")
        if len(self.f.read(4)) < 4:
            raise OSError("平板上的小程序没开")
        self.f.close(); self.s.close(); self.s = socket.create_connection(("127.0.0.1", PORT), timeout=20); self.f = self.s.makefile("rb")

    def close(self, stop=False):
        try:
            if stop:
                self.s.sendall(b"quit\n"); self.s.settimeout(5); self.f.read(1)
            self.f.close(); self.s.close()
        except OSError:
            pass
        if stop:
            adb("forward", "--remove", f"tcp:{PORT}"); sh(f"rm -f {JAR}")
            left = [l.split()[1] for l in sh("ps -A -o USER,PID,ARGS").splitlines() if l.startswith("shell") and l.rstrip().endswith("app_process / Pad") and "sh -c" not in l]
            for q in left: sh(f"kill {q}")

    def _int(self):
        b = self.f.read(4)
        if len(b) < 4: raise OSError("平板断开了")
        return struct.unpack(">i", b)[0]

    def shot(self, w=W, h=H, q=92):
        self.s.sendall(f"s {w} {h} {q}\n".encode())
        im = Image.open(io.BytesIO(self.f.read(self._int()))).convert("RGB")
        if (w, h) == (W2, H2): self.last = (time.time(), im)
        return im

    def half(self):
        return self.shot(W2, H2, 90)

    def part(self, x, y, w, h, k=2, q=88):
        self.s.sendall(f"c {x} {y} {w} {h} {w//k} {h//k} {q}\n".encode())
        return Image.open(io.BytesIO(self.f.read(self._int()))).convert("RGB")

    def tray(self):
        im = Image.new("RGB", (W2, H2)); im.paste(self.part(0, 1540, 2800, 270), (0, 770)); return im

    def closed(self):
        im = Image.new("RGB", (W2, H2)); im.paste(self.part(2560, 800, 240, 240), (1280, 400)); return self.state_of(im) == "closed"

    def front(self):
        if time.time() - self.checked > 20:
            if not any(g in sh("dumpsys window | grep mCurrentFocus") for g in GAMES): raise Unsafe("前台不是部落冲突，停手")
            self.checked = time.time()

    def raw(self, ops, why=""):
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(f"{datetime.datetime.now():%m-%d %H:%M:%S.%f} {why} {ops[:120]}\n")
        self.s.sendall(("t " + ops + "\n").encode())
        return self._int() == 1

    def many(self, items, why=""):
        t = Pace; ops = []
        for kind, pts in items:
            x, y = pts[-1]; d = f"d 0 {pts[0][0]:.1f} {pts[0][1]:.1f}"
            if kind == "放":
                ops.append(";".join([d, f"w {t.press}"] + [f"m 0 {a:.1f} {b:.1f};w {t.step}" for a, b in pts[1:]] + [f"m 0 {x + (0 if i % 2 else 2):.1f} {y:.1f};w {t.wig}" for i in range(t.wiggles)] + ["u 0", f"w {t.gap}"]))
            else:
                a, b = (pts[0][0] + x) / 2, (pts[0][1] + y) / 2
                ops.append(";".join([f"w {t.leg_wait}", d, f"w {t.leg_press}", f"m 0 {a:.1f} {b:.1f}", f"w {t.leg_step}", f"m 0 {x:.1f} {y:.1f}", f"w {t.leg_step}"] + [f"m 0 {x + (0 if i % 2 else 2):.1f} {y:.1f};w {t.leg_wig}" for i in range(t.leg_wiggles)] + ["u 0", f"w {t.leg_gap}"]))
        for i in range(0, len(ops), 30): self.touch(";".join(ops[i:i+30]), f"{why} {len(ops[i:i+30])} 个")

    def slower(self):
        Pace.press, Pace.wiggles, Pace.wig, Pace.gap = 16, 4, 12, 24; Pace.leg_wait, Pace.leg_press, Pace.leg_wiggles, Pace.leg_wig, Pace.leg_gap = 80, 20, 5, 12, 40


if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["stop"]:
        try: Pad().close(stop=True)
        except Exception as e: print(e)
        sh("svc power stayon false"); left = "app_process / Pad" in sh("ps -A -o ARGS"); print("!! 平板上的小程序还在，没关掉" if left else "收工了，小程序已退出，平板恢复自动熄屏")
