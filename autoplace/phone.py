import json, os, sys, time, traceback
from collections import Counter
HERE = os.path.dirname(os.path.abspath(__file__))
for q in (os.path.join(HERE, ".."), HERE):
    if q not in sys.path: sys.path.insert(0, q)


class Tee:
    def __init__(self, path, old): self.f, self.old, self.t = open(path, "w", encoding="utf-8"), old, time.time()
    def write(self, s):
        if s.strip(): self.f.write(f"{time.time() - self.t:6.1f} {s.rstrip()}\n"); self.f.flush()
        return self.old.write(s)
    def flush(self): self.old.flush()


def run(bridge, layout, folder, slot, game, mode=""):
    os.makedirs(folder, exist_ok=True); os.environ["COC_RUN"] = folder; t0 = time.time(); out = {"ok": False, "text": "", "slot": int(slot)}; old = sys.stdout; sys.stdout = Tee(os.path.join(folder, "log.txt"), old)
    try:
        import screen; bridge = screen.fit(bridge)
        _run(bridge, layout, out, game, mode or ("fast" if os.environ.get("COC_FAST") == "1" or os.path.exists(os.path.join(folder, "fast")) else "steady"))
    except Exception as e:
        import pad
        kind = {pad.Stopped: "停下了", pad.Unsafe: "停下了"}.get(type(e), "没摆成"); done = out.get("补过") or []
        more = [getattr(bridge, "stuck", ""), _stuck(bridge, out.get("手"), "别保存" not in str(e)), f"开始修之前：{out['修之前']}" if out.get("修之前") else "", out.get("猜的", ""), f"照白圈补过 {len(done)} 处，没核实（" + "、".join("城墙" if q[0] == "wall" else chinese(q[0]) for q in done) + "）" if done else "", "中途离开过编辑画面" if getattr(h := out.pop("手", None), "away", False) or getattr(h, "gone", False) else ""]; out["text"] = f"{kind}：{e}" + "".join("。" + q for q in more if q)
        out["detail"] = traceback.format_exc(); print(out["detail"], flush=True)
    finally: sys.stdout = old; out.pop("手", None)
    out["用时"] = round(time.time() - t0, 1); s = json.dumps(out, ensure_ascii=False); open(os.path.join(folder, "report.json"), "w", encoding="utf-8").write(s); return s


def _stuck(bridge, p, warn=False):
    only, menu = getattr(p, "only", False), getattr(p, "opened", False); sure = out = False
    try:
        import place; from droid import Droid, H2, W2; from PIL import Image
        for _ in range(3):
            b = bytes(bridge.shot(False))
            if len(b) == W2 * H2 * 4:
                im = Image.frombuffer("RGBA", (W2, H2), b, "raw", "RGBA", 0, 1).convert("RGB"); st = Droid.state_of(im); sure = True; menu = st == "open"; out = st == "other"; only = place.only_on(im) if menu else only if st == "closed" else False; break
            if b[:1] == bytes([97]): break
    except Exception as e: print("  没看成停在哪：", e, flush=True)
    seen = sure and only is not None
    begun = warn and getattr(p, "begun", 0); back = "在右边的菜单里点红色的“取消”退出去，原来的阵型还在"
    note = "" if not begun else "你中途离开过，原来的阵型还在不在我说不准：别保存，先退出去，再进这一格看一眼" if getattr(p, "away", False) or getattr(p, "gone", False) else f"地图已经动过了：要是还在编辑画面，别保存，{back}；要是已经出来了，进这一格看看原来的阵型还在不在" if out or not sure else f"地图上是没核对完的新阵型，别保存，{back}" if begun == 2 else f"地图可能已经清空了，别保存，{back}"
    return "，".join(q for q in (note, "现在不在编辑画面，扳手键刚按过，这一格可能已经被保存了，去看一眼" if out and getattr(p, "knows_idle", False) and getattr(p, "owed", False) and not getattr(p, "gone", False) and not getattr(p, "away", False) else "",
                                "" if only is False else "画面停在“只显示城墙”，建筑没丢，在菜单里再点一下它就恢复" if seen else "要是看不见建筑，那是“只显示城墙”还开着，在菜单里再点一下就恢复",
                                "" if not menu else "菜单还开着，原来扳手的位置现在是“稍后完成”，点了会保存" if sure else "要是菜单开着，原来扳手的位置就是“稍后完成”，点了会保存") if q)


def run_from(code, bridge, *rest):
    import importlib; names = [f[:-3] for f in os.listdir(code) if f.endswith(".py")]; drop = lambda: [sys.modules.pop(n, None) for n in names]
    drop(); sys.path.insert(0, code)
    try: return importlib.import_module("phone").run(bridge, *rest)
    finally: sys.path[:] = [q for q in sys.path if os.path.abspath(q) not in (os.path.abspath(code), os.path.abspath(os.path.join(code, "..")))]; drop()


def chinese(name):
    path = os.path.join(HERE, "..", "data", "buildings.json"); L = json.load(open(path, encoding="utf-8")); L = L if isinstance(L, list) else L["buildings"]
    return next((b["name_zh"] for b in L if b["id"] == name), name)


UNTOUCHED = "你点了停止，还没动你的阵型"
def _enter(n, p, bridge, out, game):
    import nav, pad
    if game == CHINA and not getattr(bridge, "other", False): bridge.say("打开阵型编辑器"); where = n.to_list()
    else: where = n.wait(("edit", "menu"), 300, lambda: getattr(bridge, "hint", "请自己点开要用的阵型位，进编辑画面"), after=0, end="等太久没进到编辑画面。准备好以后，回应用再点一次“摆上去”")
    if where in ("edit", "menu"):
        if not bridge.ask("会清空这个位置，别选正在用的", "就摆这里"): out.pop("猜的", None); raise pad.Stopped(UNTOUCHED)
        return
    if out["slot"] <= 0:
        words = "点一下要摆到哪一格，再点右边。选中的那格会被清空"
        while True:
            if not bridge.ask(words, "就用它"): out.pop("猜的", None); raise pad.Stopped(UNTOUCHED)
            words = n.here()
            if not words: break
        bridge.say("进你选中的那格"); n.enter(0); return
    while True:
        bridge.say(f"进第 {out['slot']} 个阵型位")
        try: n.pick(out["slot"]); break
        except nav.Taken as e:
            words = str(e); out["slot"] = 0
            while not out["slot"]:
                if not bridge.ask(words, "就用它"): out.pop("猜的", None); raise pad.Stopped(UNTOUCHED)
                k, words = n.which(); out["slot"] = k or 0
    n.enter(out["slot"])


CHINA = "com.tencent.tmgp.supercell.clashofclans"
def _run(bridge, layout, out, game, mode):
    bridge.say("准备中"); import droid, main, nav, pad, view, place; view.begin()
    L = json.load(open(layout, encoding="utf-8")); out["猜的"] = guessed(L); B = L["buildings"]; W = [tuple(c[:2]) for c in L["walls"]]; p = out["手"] = droid.Droid(bridge); out["laps"] = laps = [["准备", 0]]; out["trouble"] = []; t = time.time()
    n = nav.Nav(p, bridge.say); quick = mode == "fast"; out["模式"] = "快速" if quick else "稳定"
    while True:
        try: _enter(n, p, bridge, out, game); break
        except pad.Touched: p.settle_down(edit=False)
        except pad.Unsafe:
            if not p.hit(): raise
            p.settle_down(edit=False)
    bridge.strict(True); laps.append(["进编辑画面", round(time.time() - t, 1)])
    s, bad, left, odd, own, ring = quick and _fast(bridge, p, L, B, W, out) or _steady(bridge, p, B, W, out)
    out.update({"城墙没放好": [list(map(int, c)) for c in bad], "建筑没放上": [list(map(str, q)) for q in left], "建筑没放准": [list(map(str, q)) for q in odd], "摆阵用时": s.spent, "连核对用时": s.total})
    parts = _faults(s, p, L, W, bad, left, odd, ring); kinds = getattr(s, "kinds", {}); short = getattr(s, "wall_short", 0); away = [q for q in left if q[3] == "没放上"]; none = [q for q in left if q[3] != "没放上"]
    spare = {}; owe = Counter(q[0] for q in away) + Counter({n: d for n, d in kinds.items() if d > 0})
    for n, q in getattr(s, "rest", {}).items():
        k = "城墙" if n.startswith("wall") else chinese(n); q -= owe.get(n, 0)
        if q > 0: spare[k] = spare.get(k, 0) + q
    if s.unknown and not none: spare["图标没见过的"] = s.unknown
    if not any("离开" in q for q in parts) and _lost(p): parts.append("现在不在编辑画面，你离开过或者游戏掉线了，不知道地图成了什么样")
    if len(parts) == bool(s.new_look):
        try: s.t.save()
        except OSError as e: print("  新图标没存成，下次再认", e, flush=True)
    if spare.get("城墙") and short > 0: spare["城墙"] -= short; spare = {k: v for k, v in spare.items() if v > 0}
    where = _stuck(bridge, p) if parts else ""
    out["栏里还剩"] = spare; more = "、".join(f"{k} {q}" for k, q in spare.items())
    rest = "这套阵型里没有、留在建筑栏里的" if L.get("meta", {}).get("source") == "import" else "图上没认出来、要你自己放的"
    out["ok"] = not parts; out["text"] = (where + "。" if where else "") + ("摆好了，还没保存。" + own if not parts else "摆完了，但" + "，".join(parts) + "。") + (f"{rest}：{more}。" if more else "") + "补上陷阱，再自己点保存"


def _lost(p):
    import pad
    try: return p.state() == "other" and p.state() == "other"
    except (pad.Stopped, pad.Unsafe): return False


def _faults(s, p, L, W, bad, left, odd, ring):
    import audit
    short = getattr(s, "wall_short", 0); lack = max(0, len(W) - s.wall_have); kinds = getattr(s, "kinds", {}); away = [q for q in left if q[3] == "没放上"]; none = [q for q in left if q[3] != "没放上"]
    names = lambda q: "、".join(f"{'城墙' if k == 'wall' else chinese(k)} {v}" for k, v in Counter(q).items()); dim = [q for q in odd if tuple(q[:3]) in s.dim]; off = [q for q in odd if q not in dim]; under = [q for q in dim if any(audit.covered(s.G, (int(q[1]) + i, int(q[2]) + j)) for i in (0, 1) for j in (0, 1))]; low = [*under, *getattr(s, "vague", ())]; dim = [q for q in dim if q not in under]
    treed = {(b['type'], b['tx'], b['ty']) for b in getattr(s, 'treed', ())}
    return [q for q in [f"号里的城墙不够，少了 {len(bad)} 块" if 0 < len(bad) <= lack else f"{len(bad)} 块城墙没放好" if bad else f"号里的城墙不够，少了 {lack} 块" if lack else "", "建筑栏反复读不清，种类没核对成" if getattr(s, "unread", False) else "", (f"有 {short} 块城墙的地方被树、石头占着，放不下" if short <= getattr(s, 'walled', 0) else f"栏里多剩 {short} 块墙，看不出缺在哪") if short > 0 and not bad else "", f"城墙多放了 {-short} 块" if short < 0 else "", f"有 {len(s.wall_more)} 块城墙多出来，收不掉" if getattr(s, "wall_more", None) and s.mend else f"多出 {len(s.wall_more)} 块城墙" if getattr(s, "wall_more", None) else "",
             f"被树、石头占着放不下的：{names(q[0] for q in away if tuple(q[:3]) in treed)}" if any(tuple(q[:3]) in treed for q in away) else "", f"没放上的：{names(q[0] for q in away if tuple(q[:3]) not in treed)}" if any(tuple(q[:3]) not in treed for q in away) else "", (f"栏里找不到的：{names(q[0] for q in none)}" if s.unknown else f"号里没有的：{names(q[0] for q in none)}") if none else "", f"没放准的：{names(q[0] for q in off)}" if off else "", f"被别的建筑挡着、看不清放准没有的：{names(q[0] for q in dim)}，看一眼" if dim else "", f"被树挡着、没法核对的：{names(q[0] for q in getattr(s, 'veiled', ()))}，看一眼" if getattr(s, 'veiled', ()) else "", f"最下角被提示字盖着、没法核对的：{names(q[0] for q in low)}，看一眼" if low else "", "".join(f"{chinese(n)}{'少放' if d > 0 else '多放'}了 {abs(d)} 座" for n, d in kinds.items() if d - sum(q[0] == n for q in odd)),
             f"有一下没抓起来，那一屏的 {len(s.unsure)} 座里可能有两座互相放反了，看一眼" if s.unsure else "", f"栏里有 {s.unknown} 座的图标没见过，可能就是它们升级后换了样子" if none and s.unknown else "", f"{names(s.new_look)} 换了样子（等级和我见过的不一样），我是照它们在栏里的先后认的，看一眼" if s.new_look else "", *ring, *s.doubts(), guessed(L), "中途离开过编辑画面，回来以后清空重摆、重新核对过" if getattr(p, "away", False) and not any("离开" in q for q in ring) else ""] if q]


def _check_rings(s, bridge, B, W, bad, left, odd, out, first=0):
    lost = {(t, x, y) for t, x, y, *_ in left} | {(q[0], q[1], q[2]) for q in odd if len(q) >= 3} if left or odd else set()
    return _rings(s, bridge, [b for b in B if (b["type"], b["tx"], b["ty"]) not in lost], [c for c in W if tuple(c) not in {tuple(q) for q in bad}], out, first)


def _steady(bridge, p, B, W, out):
    import main, place, view; from build import Shifted; from quick import Again, Quick, Restart
    error = None; tries = slips = 0
    for _ in range(8):
        s = Quick(resume=None, p=p); s.slow_eye = True; s.tired = slips > 0
        try:
            bad, left, odd = main.quick_try(s, B, W, tries > 0 or slips > 0 and view.learned()); error = None; break
        except Restart as e: error = e; print(f"!! 用户动过地图，从头摆：{e}", flush=True); bridge.say("地图被动过，从头摆")
        except Again as e:
            error = e; slips += 1; print(f"!! 没抓住，重来：{e}", flush=True); bridge.say("有一下没抓住，清空重来")
            if slips >= 3: break
        except (Shifted, view.Lost, place.Miss) as e:
            error = e; tries += 1; print(f"!! 第 {tries} 遍停下：{type(e).__name__} {e}", flush=True); bridge.say("位置没对准，重来一遍")
            if tries >= 2: break
    out["laps"] += [list(q) for q in s.laps]; out["trouble"] += s.trouble
    if error: raise RuntimeError(f"试了 {tries + slips} 遍都没摆成（{error}）。阵型位可能已经清空，别保存。在右边的菜单里点红色的“取消”退出去，原来的阵型还在" + ("。家乡的地图上要是有树、石头占着能摆建筑的地方，先挪开再试" if getattr(s, "home", False) else ""))
    return s, bad, left, odd, *_check_rings(s, bridge, B, W, bad, left, odd, out)


def _fast(bridge, p, L, B, W, out):
    import holes, main, pad, place, view; from build import Shifted; from fast import Fast; from coc_vision.schema import building_size
    s = Fast(resume=None, p=p); s.slow_eye = True; at = lambda q: "{:.0f} {:.0f}".format(*map(float, s.G.tile_to_pixel(*q))); foot = lambda t, x, y: [(x + i, y + j) for i in range(building_size(t)) for j in range(building_size(t))]
    def pick(text, no, yes, spots=()):
        hand = gone = False; bridge.mark(";".join(f"{at(a)} {at(b)}" for g in spots for a, b in holes.outline(g)))
        try:
            while not gone:
                a = bridge.choose(("你动过以后我没再看。" if hand else "") + text, no, yes)
                if a != 3 and not p.hit(): break
                hand = True; gone = p.settle_down(again=False); bridge.mark("")
                if spots and not gone:
                    try: G = view.grid(p.half(), 420); bridge.mark(";".join("{:.0f} {:.0f} {:.0f} {:.0f}".format(*map(float, (*G.tile_to_pixel(*a), *G.tile_to_pixel(*b)))) for g in spots for a, b in holes.outline(g)))
                    except view.Lost: text = text.replace("（红线圈的）", "")
        except pad.Stopped: a = 0; gone = gone or getattr(p, "gone", False)
        bridge.mark(""); return 0 if gone else a, hand, gone
    try: bad, left, odd = main.quick_try(s, B, W, False)
    except (Shifted, view.Lost, place.Miss) as e:
        out["laps"] += [list(q) for q in s.laps]; out["trouble"] += [*s.trouble, f"快速没走通：{type(e).__name__} {e}"]; print(f"!! 快速没走通：{type(e).__name__} {e}", flush=True)
        if pick("快速走到一半对不上，停住了，没保存。换“稳定”清空重摆吗？", "不用了", "换稳定重摆")[0] != 2: raise pad.Stopped(f"快速走到一半对不上（{e}），地图上是没摆完的，别保存")
        out["模式"] += "，换成稳定"; return None
    out["laps"] += [list(q) for q in s.laps]; out["trouble"] += s.trouble; seen = len(s.trouble); own = ""
    ring = ["地图上多出来的那处多半就是它落歪了" if odd else "有多出来的建筑"] if s.over else []
    if getattr(p, "disturbed", 0): ring.append("你中途动过屏幕，两座一样大的要是换了位置我看不出来，看一眼")
    away = [q for q in left if q[3] == "没放上"]; wrong = len(bad) > max(0, len(W) - s.wall_have) or odd or away or s.kinds or s.over or s.wall_more or s.wall_short or getattr(s, "unread", False)
    out["对的那一遍"] = {"缺墙": [list(map(int, c)) for c in bad], "多墙": [list(map(int, c)) for c in s.wall_more], "不在位": [list(map(str, q)) for q in odd], "多占": [list(map(int, c)) for c in s.over], "种类": dict(s.kinds)}
    lack = {tuple(c) for c in bad} | {tuple(q[:3]) for q in left}; H = holes.holes({*(c for c in W if c not in lack), *(c for b in B if b["type"] != holes.HIDDEN and (b["type"], b["tx"], b["ty"]) not in lack for c in foot(b["type"], b["tx"], b["ty"]))})
    if wrong:
        if H: ring.append(f"里面还有 {len(H)} 处白圈")
        spots = [*H] + [[tuple(c)] for c in [*bad, *s.wall_more]] + [foot(*q[:3]) for q in [*odd, *away]] + [[(x + i, y + j) for i in (0, 1) for j in (0, 1)] for x, y in s.over]
        a, hand, gone = pick("摆完了，但" + "，".join(_faults(s, p, L, W, bad, left, odd, ring)) + ("（红线圈的）" if spots else "") + "。要我接着修吗？", "先这样", "帮我修好", spots)
    elif H:
        a, hand, gone = pick(("号里有的都照图摆上了" if lack else "都照图摆上了") + f"。里面有 {len(H)} 处白圈（红线圈的），是阵型本来就有的漏洞吗？", "本来就有", "不是，接着调", H)
        if a == 1: own = f"里面 {len(H)} 处白圈是阵型本来就有的。"
        elif a == 0: ring.append(f"还有 {len(H)} 处白圈没处理")
    else: a, hand, gone = 1, False, False
    if a == 2:
        s.mend = True; s.fast = s.ledger = False
        try:
            if hand: s.clean = False; s.mine = {(x + i, y + j) for x, y in s.over for i in (-1, 0, 1) for j in (-1, 0, 1)}
            if wrong: out["修之前"] = "，".join(_faults(s, p, L, W, bad, left, odd, ring)); bad, left, odd = main.settle_up(s, B, W, hand); out.pop("修之前"); s.lap("修好")
            q = _check_rings(s, bridge, B, W, bad, left, odd, out, 0 if wrong or hand else 2)
        except (Shifted, view.Lost, place.Miss) as e: out["trouble"] += [*s.trouble[seen:], f"修不动：{type(e).__name__} {e}"]; out["模式"] += "，换成稳定"; bridge.say("对不上了，清空重摆"); return None
        out["laps"] += [list(q) for q in s.laps[len(s.laps) - bool(wrong):]]; out["trouble"] += s.trouble[seen:]
        if getattr(s, "yours", False): q[1].append("多出来的有你自己放的，我没动")
        return s, bad, left, odd, *q
    if gone: ring.append("你离开过编辑画面，不知道现在是什么样")
    elif hand: ring.append("你动过以后我没再看")
    elif p.hit(): ring.append("最后一下你碰了屏幕，没再看一遍")
    return s, bad, left, odd, own, ring


def guessed(L):
    have = {(b["type"], b["tx"], b["ty"]) for b in L["buildings"]}; q = [d["type"] for d in L.get("meta", {}).get("doubtful") or [] if d.get("how") in ("mirrored", "inferred") and (d["type"], d["tx"], d["ty"]) in have]
    return f"有 {len(q)} 座原图里看不清，是按对称猜的（" + "、".join(f"{chinese(k)} {v}" for k, v in Counter(q).items()) + "），看一眼对不对" if q else ""


def _rings(s, bridge, B, W, out, first=0):
    import pad, place, view, holes
    s.guessed, s.added = set(), []; out["补过"] = s.added; stuck = 0; left = {}; words = ""; log = out["白圈"] = []; hand = False; fail = 0; say = ""; known = bool(getattr(s, "over", ())) or bool(getattr(s, "wall_more", ())); bad = ["白圈没查成"]
    names = lambda d: "、".join(f"{'城墙' if k == 'wall' else chinese(k)} {v}" for k, v in d.items())
    for _ in range(40):
        bridge.mark("")
        try:
            bridge.say("查有没有白圈"); H = s.rings(); last = s.differs(B, W); left = s.recount(B) if hand else {}; s.p.check(); fail = 0; log.append([len(h) for h in H])
            if not H: bad = ["你说白圈不是阵型本来就有的，可我没看清在哪，看一眼"] if first == 2 else []; break
            at = lambda q: "{:.0f} {:.0f}".format(*map(float, s.G.tile_to_pixel(*q))); bridge.mark(";".join(f"{at(a)} {at(b)}" for h in H for a, b in holes.outline(h)))
            a = first or bridge.choose(words or f"里面有 {len(H)} 处白圈（红线圈的），像是没摆对。是阵型本来就有的漏洞吗？也可以直接上手挪", "先这样" if words else "本来就有", "不是，接着调"); first = 0; bridge.mark("")
            if a == 3 or s.p.hit(): raise pad.Touched()
            if a == 1 and not words: say = f"里面 {len(H)} 处白圈是阵型本来就有的。"; bad = []; break
            if a != 2: bad = [f"还有 {len(H)} 处白圈没处理"]; break
            bridge.say("接着调"); stuck += 1; n, spare = s.adjust(H); stuck = 0 if n else stuck
            if stuck >= 3: bad = [f"还有 {len(H)} 处白圈没处理"]; break
            words = "" if n else f"剩下 {len(H)} 处拿不准该放什么，没敢动。" + (f"栏里还有 {names(spare)}。" if spare else "") + "请你上手放，停手 3 秒我再看"
        except pad.Touched:
            bridge.mark(""); words = ""; hand = True
            if s.p.settle_down(again=False): bad = ["你离开过编辑画面，不知道现在是什么样"]; break
        except (pad.Unsafe, view.Lost, place.Miss) as e:
            if s.p.hit():
                hand = True; bridge.mark(""); words = ""
                if s.p.settle_down(again=False) or "不在编辑画面" in str(e): bad = ["你离开过编辑画面，不知道现在是什么样"]; break
                continue
            if stuck >= 3: bad = [f"还有 {len(H)} 处白圈没补成"]; break
            fail += 1; print(f"  白圈第 {fail} 次没查成：{type(e).__name__} {e}", flush=True); time.sleep(0.5)
            if fail >= 3: bad = ["白圈没查成" + ("，地图被缩放过" if isinstance(e, view.Lost) else "")]; break
    bridge.mark("")
    if not bad and s.p.hit(): bad = ["最后一下你碰了屏幕，没再看一遍"]
    if log and fail < 3 and not any("离开" in q for q in bad):
        gone, miss, more, over = last; out["最后再对"] = [[list(map(str, k)) for k in gone], [list(map(int, c)) for c in miss], [list(map(int, c)) for c in more], [list(map(int, c)) for c in over]]
        far = len(gone) > 8 or len(miss) + len(more) > 50
        n = ["画面像是缩放过，最后没法再对一遍"] if far else [f"{len(gone)} 座建筑不在图上的位置（{'、'.join(chinese(k[0]) for k in gone[:4])}）" if gone else "", f"{len(miss)} 块城墙不在位" if miss else "", f"多出 {len(more)} 块城墙" if more and not hand else "", "有多出来的建筑" if over and not hand else ""]; n = [q for q in n if q]
        if n: bad.append(("你动过以后，" if hand else "") + "，".join(n))
        elif hand and (more or over) and known: bad.append("图上多出来的东西，有的在你动手之前就在，我没收掉")
        elif hand and (more or over): say += "你自己放的那些我没核对。"
    if hand and left: bad.append("你动过以后，栏里多出了" + "、".join(f"{chinese(k)} {v}" for k, v in left.items()) + "，有的位置像是换成了别的种类")
    if getattr(s.p, "disturbed", 0) and not any("离开" in q or "碰了屏幕" in q or "动过" in q for q in bad): bad.append("你中途动过屏幕，两座一样大的要是换了位置我看不出来，看一眼")
    if s.added: bad.append("有 " + str(len(s.added)) + " 处是照白圈推出来补的（" + "、".join("城墙" if t == "wall" else chinese(t) for t, x, y in s.added) + "），看一眼对不对")
    return say, bad


def look(layout, image, folder):
    from PIL import Image, ImageDraw
    from coc_vision.schema import building_size
    from holes import HIDDEN, holes, outline
    os.makedirs(folder, exist_ok=True); L = json.load(open(layout, encoding="utf-8")); cells = {tuple(c[:2]) for c in L["walls"]} | {(b["tx"] + i, b["ty"] + j) for b in L["buildings"] if b["type"] != HIDDEN for i in range(building_size(b["type"])) for j in range(building_size(b["type"]))}
    G = holes(cells); P = L["meta"]["projection"]; at = lambda u, v: (P[0][0] * u + P[0][1] * v + P[0][2], P[1][0] * u + P[1][1] * v + P[1][2])
    if not G: return json.dumps({"n": 0, "count": len(L["buildings"]), "text": "", "image": ""})
    im = Image.open(image).convert("RGB"); step = P[0][0]; w, h = int(step * 16), int(step * 11); show = G[:4]; strip = Image.new("RGB", (len(show) * (w + 12) - 12, h), (255, 255, 255)); d = ImageDraw.Draw(im); line = max(2, int(step / 6))
    for g in show:
        for u, v in outline(g): d.line([at(*u), at(*v)], fill=(255, 40, 40), width=line)
    for k, g in enumerate(show):
        x, y = at(sum(q[0] for q in g) / len(g) + .5, sum(q[1] for q in g) / len(g) + .5); strip.paste(im.crop((int(x - w / 2), int(y - h / 2), int(x - w / 2) + w, int(y - h / 2) + h)), (k * (w + 12), 0))
    path = os.path.join(folder, "holes.jpg"); strip.save(path, quality=90)
    return json.dumps({"n": len(G), "count": len(L["buildings"]), "text": f"阵型里面有 {len(G)} 处空当，红线圈的地方多半漏认了墙或建筑，摆完记得补" + ("（只列出最大的 4 处）" if len(G) > 4 else ""), "image": path}, ensure_ascii=False)


def bench(folder, shot):
    os.makedirs(folder, exist_ok=True); os.environ["COC_RUN"] = folder; t = time.time(); from PIL import Image; import view, tray, digits, audit, quick, pad; r = {"载入": round(time.time() - t, 2)}
    full = Image.open(shot).convert("RGB"); half = full.resize((1400, 920))
    def go(name, f, k=3):
        t = time.time()
        for _ in range(k):
            try: v = f()
            except Exception as e: v = e
        r[name] = round((time.time() - t) / k, 3); return v
    go("对场景", lambda: view.calibrate(half), 1); view.now.update(ref=view.edge(view.gray(half)), o=(1382.0, 166.0), a=18.4, im=half); G = view.fixed_view(1382.0, 166.0, 18.4); T = tray.Tray(); D = digits.Reader()
    go("看镜头", lambda: view.grid(half)); c = go("认一屏图标", lambda: T.read(half)); go("读一屏数字", lambda: [D.read(half, q[0]) for q in c]); go("城墙核对", lambda: audit.walls_wrong(full, G, [(1, 1)]), 1); go("判画面", lambda: pad.Base.state_of(half))
    import numpy as np; W = {(x, y) for x in range(4, 40, 4) for y in range(2, 42)}; F = np.random.rand(1936, 463); F4 = F.astype(np.float32); M = F.T @ F + 30 * np.eye(463); cells = [(x, y) for x in range(44) for y in range(44)]; own = {(x, y) for x in range(1, 40, 8) for y in range(3, 40)}
    go("乘 64 位", lambda: F.T @ F, 1); go("乘 32 位", lambda: F4.T @ F4, 1); go("解方程", lambda: np.linalg.solve(M, F[0]), 1); go("细节", lambda: audit.detail(full, G, cells), 1); go("挡没挡", lambda: [audit.hidden(G, c) for c in cells], 1); go("学城墙", lambda: audit.judge(full, G, W), 1); go("学占地", lambda: audit.ground(full, half, G, G, own, W), 1); go("存图", lambda: full.save(folder + "/bench.png", compress_level=1), 1); return json.dumps(r, ensure_ascii=False)
