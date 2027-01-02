import collections, hashlib, json, os, subprocess, sys, time
from build import *
from quick import Quick, plan
import learn

def need_of(B): return collections.Counter(b['type'] for b in B)
def sizes(done):
    c = collections.Counter()
    for q in done: c['墙' if q[0] == 'wall' else q[0]] += (abs(q[3] - q[1]) + abs(q[4] - q[2]) + 1) if q[0] == 'wall' else 1
    return c
def one_try(s, B, W, resume):
    if resume:
        if open(RUN + '/job.txt').read() != s.job: raise Shifted('上次摆的不是这套阵型，从头摆')
        have = json.load(open(RUN + '/have.json')); now = s.inventory(); put = sizes(s.done)
        left = lambda d, k: sum(v for n, v in d.items() if n.startswith('wall')) if k == '墙' else d.get(k, 0)
        off = {k: (left(have, k) - put[k], left(now, k)) for k in {*(n for n in have if not n.startswith('wall')), '墙'} if left(have, k) - put[k] != left(now, k)}
        if sum(abs(a - b) for a, b in off.values()) > 8: raise Shifted(f'记录和建筑栏对不上 {off}，从头摆')
        s.walls_names(have)
    else:
        open(RUN + '/job.txt', 'w').write(s.job); have = s.inventory(); json.dump(have, open(RUN + '/have.json', 'w')); s.walls_names(have); need = need_of(B)
        w = sum(v for k, v in have.items() if k.startswith('wall')); s.say('库存', sum(have.values()) - w, '座，城墙', w)
        print('  号里不够的', {k: v - have.get(k, 0) for k, v in need.items() if v > have.get(k, 0)}, '| 阵型里没有、会剩下的', {k: v - need[k] for k, v in have.items() if v > need[k] and not k.startswith('wall')}, '| 墙' + (f'不够，差 {len(W) - w} 块' if len(W) > w else '够'), flush=True)
    bad = s.walls(W); s.say('城墙放完，没放上的', bad); s.p.shot().save(RUN + '/walls_full.png')
    left = s.buildings(B, s.done); s.say('建筑放完，没放上的', left)
    rest = s.patch(W); s.say('最后还剩的墙', rest); return bad, left
def settle_up(s, B, W, tidy=False):
    for _ in range(12):
        try:
            s.p.tell('总对账')
            if tidy: s.tidy(); tidy = False
            return s.settle(B, W)
        except pad.Touched: s.recover()
        except (pad.Unsafe, P.Miss, view.Lost, Shifted):
            if not s.p.hit(): raise
            s.recover()
    raise pad.Stopped('一直有人碰屏幕')
def quick_try(s, B, W, again):
    view.now['rows'] = min([x + y for x, y in W] + [b['tx'] + b['ty'] for b in B], default=0), max([x + y + 2 for x, y in W] + [b['tx'] + b['ty'] + 2 * building_size(b['type']) for b in B], default=88)
    road = plan(W); s.p.checked = 0; s.t0 = s.mark_t = time.time(); s.laps = []; tell = s.p.tell
    for _ in range(12):
        try:
            if not s.p.far and not getattr(s.p, 'scouted', False): tell('看场景大小'); s.scout(); s.lap('看场景')
            s.p.begun = getattr(s.p, 'begun', 0) or not s.mend
            tell('清空地图'); s.wipe(); s.lap('清空'); tell('认摆放区域')
            if again: s.p.slower(); s.careful()
            else: s.area()
            s.p.disturbed = 0; break
        except pad.Touched:
            s.p.emptied = False
            if s.p.settle_down(): s.p.scouted = False
        except (pad.Unsafe, P.Miss, view.Lost, Shifted):
            if not s.p.hit(): raise
            s.p.emptied = False
            if s.p.settle_down(): s.p.scouted = False
    else: raise pad.Stopped('一直有人碰屏幕')
    s.p.begun = 2; s.place_all(B, W, road); s.think(); s.spent = round(time.time() - s.t0, 1); print(f'== 摆完 {s.spent} 秒，下面是核对', flush=True)
    bad, left, odd = settle_up(s, B, W); s.lap('总对账'); s.total = round(time.time() - s.t0, 1); print(f'== 连位置核对一共 {s.total} 秒', flush=True)
    return bad, left, odd
def main():
    target = os.path.abspath(sys.argv[1]); L = json.load(open(target, encoding='utf-8')); B = L['buildings']; W = [tuple(c[:2]) for c in L['walls']]
    if os.path.exists(RUN + '/report.json'): os.remove(RUN + '/report.json')
    strange = sorted(set(need_of(B)) - set(tray.Tray().names))
    if strange: print('图标库里没有这些建筑，会跳过：', strange, flush=True)
    job = hashlib.md5(json.dumps([B, W], sort_keys=True).encode()).hexdigest(); out = {'结果': '没摆完', '停在哪': ''}; p = pad.Pad(); s = None; t0 = time.time()
    for tries in range(3):
        resume = '--resume' in sys.argv and tries == 0
        try:
            if not resume: open(RUN + '/done.json', 'w').write('[]')
            if resume or '--slow' in sys.argv or tries == 2:
                s = Builder(resume=resume, p=p); s.t0 = t0; s.job = job; bad, left = one_try(s, B, W, resume); odd = []
                im, G = s.only_walls(); im.save(RUN + '/only_walls.png'); json.dump([float(v) for v in G.tile_to_pixel(0, 0)], open(RUN + '/only_o.json', 'w'))
            else:
                s = Quick(resume=None, p=p); bad, left, odd = quick_try(s, B, W, tries > 0); out['分段用时'] = s.laps
            out['连核对用时'] = getattr(s, 'total', None); out['摆阵用时'] = getattr(s, 'spent', None) or round(time.time() - t0); out['位置可疑'] = [list(map(str, q)) for q in odd]
            P.deselect(s.p); s.p.shot().save(RUN + '/all_full.png'); inv = s.inventory() if odd == [] and not isinstance(s, Quick) else {k: v for k, v in s.rest.items() if not (s.trouble and k.startswith('wall'))}; s.say('栏里剩下（不算陷阱装饰）', inv)
            cap = learn.limits(); need = need_of(B); lack = {k: inv.get(k, 0) - max(0, cap.get(k, 1) - v) for k, v in need.items() if inv.get(k, 0) > max(0, cap.get(k, 1) - v)}
            w = sum(v for k, v in inv.items() if k.startswith('wall')); w -= max(0, sum(v for k, v in json.load(open(RUN + '/have.json')).items() if k.startswith('wall')) - len(W))
            if w > 0: lack['城墙'] = w
            if lack: print('!! 数量对不上，地图上还缺', lack, flush=True)
            out.update({'结果': '摆完了' if not left and not bad and not lack else '有没放上的', '地图上还缺': lack, '剩下': inv, '没放上': [list(map(str, x)) for x in left] + [str(c) for c in bad]}); break
        except (Shifted, view.Lost, P.Miss) as e:
            print(f'!! 第 {tries+1} 遍停下：{type(e).__name__} {e}', flush=True); out['停在哪'] = f'{type(e).__name__} {e}'
        except (pad.Unsafe, OSError) as e:
            print(f'!! 停手：{type(e).__name__} {e}', flush=True); out['停在哪'] = f'{type(e).__name__} {e}'; break
    if s: out.update({'麻烦': s.trouble, '统计': s.stats}); print('统计', s.stats); print('麻烦', s.trouble)
    out['用时'] = round(time.time() - t0)
    if out['停在哪'] == '' or out['结果'] == '摆完了':
        t1 = time.time(); r = subprocess.run([os.path.join(HERE, '..', '.venv', 'Scripts', 'python.exe'), os.path.join(HERE, 'verify.py'), target, RUN + '/all_full.png'], capture_output=True, cwd=os.path.join(HERE, '..'), env=dict(os.environ, PYTHONIOENCODING='utf-8'))
        q = [q for q in r.stdout.decode('utf-8', 'replace').splitlines() if '城墙' not in q][-5:]; out['重新识别'] = q or ['核对没跑成：' + r.stderr.decode('utf-8', 'replace')[-300:]]; print(f'重新识别成品（{time.time()-t1:.0f} 秒）：', *out['重新识别'], sep='\n  ', flush=True)
        lost = q[-3] if len(q) >= 3 else ''; both = [d for d in out.get('位置可疑', []) if f"('{d[0]}', {d[1]}, {d[2]})" in lost]
        out['要看一眼的'] = both + ([q[-1].strip()] if q and '[]' not in q[-1] else [])
        if out['要看一眼的']: out['结果'] = '摆完了，但有几座要看一眼'
    json.dump(out, open(RUN + '/report.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1); print(out['结果'], out.get('要看一眼的') or '', '| 摆阵', out.get('摆阵用时'), '秒 | 连位置核对', getattr(s, 'total', out['用时']), '秒', flush=True); print('补陷阱之前先运行 python autoplace/pad.py stop，免得平板隔一会儿自己碰一下屏幕')
if __name__ == '__main__': main()
