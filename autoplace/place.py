import time, sys
import numpy as np
sys.path.insert(0, __import__('os').path.join(__import__('os').path.dirname(__import__('os').path.abspath(__file__)), '..'))
import view
from pad import W2, H2, Unsafe, measure_menu, menu_reading, wrench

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


def editor_vote(im, model):
    """Check the second button only. No navigation or gesture coordinates come from YOLO."""
    from PIL import Image

    roi = im.crop((1144, 0, 1400, 256)).resize((160, 160), Image.Resampling.BILINEAR)
    rgb = np.asarray(roi, dtype="<f4")[:, :, :3].transpose(2, 0, 1) / 255
    try:
        result = np.frombuffer(bytes(model.run(rgb.tobytes())), dtype="<f4").reshape(6, -1)
        if result.shape[1] == 0 or not np.isfinite(result).all():
            raise ValueError("invalid output")
    except Exception as exc:
        raise Unsafe("E12 菜单模型运行失败，请重新打开阵型识别") from exc
    x, y, w, h, active, empty = result
    here = ((abs(x - 93) <= 14) & (abs(y - 70) <= 13)
            & (abs(w - 120) <= 19) & (abs(h - 32) <= 9))
    a, b = (float(scores[here].max(initial=0)) for scores in (active, empty))
    if min(a, b) >= .40:
        return "conflict", "YOLO 同时读到两种状态"
    if max(a, b) < .65 or abs(a - b) < .35:
        return None, "YOLO 不确定，已加验画面"
    return ("full", "YOLO 确认可移除") if a > b else ("empty", "YOLO 确认已清空")


def blank_reason(im):
    """Exclude the top status strip, which can be visible above a black game."""
    def blank(box):
        return max(pair[1] for pair in im.crop(box).resize((24, 24)).getextrema()[:3]) < 12
    if not blank((1190, 28, 1395, 579)):
        return ""
    if blank((200, 140, 1100, 735)):
        return "E0 安卓返回黑屏"
    return "E0 右侧截图全黑"


def ready(p, phase, *, opened=False, cleared=False):
    """Only fresh, matching frames may authorize the next operation."""
    last = None
    repeats = 0
    # After the user's confirmation the overlay may still be disappearing.
    # An already open menu must not turn into a tap on a supposed wrench.
    confirmed = vars(p).pop("confirmed_menu", None)
    opened = opened or confirmed is True
    model = vars(p).get("menu_model")
    p.editor_phase = phase
    p.menu_note = ""
    reason = "E7 画面仍在变化"
    for i in range(24 if confirmed is not None else 12):
        p.check()
        im = p.half()
        dark = blank_reason(im)
        if dark:
            reason = dark
            p.menu_note = ""
            last, repeats = None, 0
            if i == 2:
                p.tell("截图全黑，等待新画面")
            time.sleep(.22)
            continue
        button, only = menu_reading(im)
        if button in ("full", "empty"):
            state = (button, only)
            if cleared and button != "empty":
                state = None
                reason = "E8 尚未确认清空"
        elif not opened and not cleared and wrench(im):
            state = ("closed", False)
        else:
            state = None
            reason = button
        repeats = repeats + 1 if state is not None and state == last else 1
        last = state
        if state is not None and repeats >= 2:
            if model is not None and state[0] != "closed":
                vote, p.menu_note = editor_vote(im, model)
                if vote is not None and vote != button:
                    reason = "E11 菜单模型与按钮颜色冲突"
                    repeats = 0
                    time.sleep(.10)
                    continue
                if vote is None and repeats < 3:
                    time.sleep(.10)
                    continue
            p.check()
            p.opened = state[0] != "closed"
            p.editor_phase = ""
            return im
        if i == 7 and confirmed is not None:
            p.tell("等待编辑菜单稳定，暂未移除")
        time.sleep(.10)
    suffix = "请检查右侧菜单，未完成勿保存"
    if reason.startswith("E0"):
        suffix = "请在阵眼勾选「MuMu 兼容截图」后重试"
    raise Unsafe(f"{phase} · {reason}。{suffix}")


def open_menu(p):
    p.opened = True
    try:
        p.tap(2688, 920, why='开菜单', allow=('closed',))
    except Unsafe:
        if p.state() != 'open':
            raise
    return ready(p, "展开菜单后", opened=True)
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
    return menu_reading(im)[1]
def asks(im):
    r, g, b = im.getpixel((620, 480)); r2, g2, b2 = im.getpixel((845, 540)); return min(r, g, b) > 215 and g2 > 200 and b2 < 170
def is_empty(im):
    return menu_reading(im)[0] == "empty"


def confirm_target(im):
    """Find a green interior near the original dialog button, away from its text."""
    if menu_reading(im)[0] in ("full", "empty"):
        return None
    # Text can cover either of the original sample points. Require both the
    # bright dialog body and a separate green button with a plausible height.
    body = np.asarray(im.crop((594, 457, 647, 499)))[:, :, :3]
    if (body.min(axis=2) > 205).mean() < .28:
        return None
    pixels = np.asarray(im.crop((752, 507, 957, 622)), dtype=np.int16)
    r, g, b = pixels[:, :, :3].transpose(2, 0, 1)
    green = (g > 153) & (g - b > 63) & (g > r + 8)
    rows = np.flatnonzero(green.sum(1) >= 28)
    if len(rows) < 16 or rows[-1] - rows[0] > 105 or np.count_nonzero(green[21:72, 72:115]) < 220:
        return None
    center = 507 + int((rows[0] + rows[-1]) // 2)
    return (1690, 2 * center) if 526 <= center <= 595 else None


def clear_once(p, im):
    p.editor_phase = "清空前"
    state, only, target = measure_menu(im)
    if target is None or only:
        raise Unsafe("清空前未确认完整菜单，已停手")
    if state == "empty":
        p.editor_phase = ""
        return
    p.tell("正在点移除全部")
    p.check()
    p.tap(*target, '移除全部', allow=('open',))
    p.editor_phase = "等待移除确认框"
    p.tell("等待移除全部的确定按钮")
    seen = None
    dark = ""
    for _ in range(12):
        p.check()
        prompt = p.half()
        dark = blank_reason(prompt)
        if is_empty(prompt):
            break
        target = confirm_target(prompt) if p.state_of(prompt) == "other" else None
        if target and seen and abs(target[1] - seen[1]) <= 10:
            p.check()
            p.raw(f'd 0 {target[0]} {target[1]};w 60;u 0', '确定收集全部')
            break
        seen = target
        time.sleep(.1)
    else:
        if dark:
            raise Unsafe(dark + "，未点确定。请检查游戏中的弹窗")
        raise Unsafe("E9 没看清移除确认框，未重复点击。请检查当前画面")
    p.tell("核对场地是否已清空")
    ready(p, "移除后", cleared=True)


def clear(p):
    im = ready(p, "清空前")
    clear_once(p, im if p.opened else open_menu(p))
    menu(p, False)
