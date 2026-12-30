HIDDEN = "hidden_tesla"
def holes(cells):
    near = {(x + i, y + j) for x, y in cells for i in (-1, 0, 1) for j in (-1, 0, 1)}; return inner({(x, y) for x in range(44) for y in range(44)} - near)

def inner(free):
    free = set(free) | {(x, y) for x in range(-1, 45) for y in range(-1, 45) if not (0 <= x < 44 and 0 <= y < 44)}
    def flood(start):
        seen, todo = {start}, [start]
        while todo:
            x, y = todo.pop()
            for q in ((x+1, y), (x-1, y), (x, y+1), (x, y-1)):
                if q in free and q not in seen: seen.add(q); todo.append(q)
        return seen
    out, left = [], set(free)
    for q in list(free):
        if q in left and (q[0] in (-1, 44) or q[1] in (-1, 44)): left -= flood(q)
    while left: g = flood(next(iter(left))); left -= g; out.append(sorted(g))
    return sorted(out, key=lambda g: (-len(g), g))

def see(im, base, G, Gb):
    import numpy as np
    from audit import SCENE, hidden, plain, slab, untouched
    X, Y = np.meshgrid(np.arange(44), np.arange(44), indexing="ij"); dx, dy = np.meshgrid(np.linspace(-8, 8, 7), np.linspace(-6, 6, 5))
    def spots(M, f, g):
        M = np.asarray(M, dtype=np.float32); px, py = g.tile_to_pixel(X + .5, Y + .5)
        return M[np.clip((py[..., None] + dy.ravel()) * f, 0, M.shape[0] - 1).astype(int), np.clip((px[..., None] + dx.ravel()) * f, 0, M.shape[1] - 1).astype(int)]
    A, B = spots(im, 1, G), spots(base, .5, Gb); d = np.median(A, axis=2) - np.median(B, axis=2)
    same = (np.abs(d).max(2) < 9) & (np.abs(d[..., 1] - (d[..., 0] + d[..., 2]) / 2) < 4) & (np.median(np.abs(A - B).mean(3), axis=2) < 8)
    lit = d.min(2) > 12; cells = [(x, y) for x in range(44) for y in range(44)]; dark = {c for c in cells if hidden(G, c)}; full = {c for c in cells if c in dark or not (same[c] or lit[c])}
    rim = [c for c in cells if c not in full and any((c[0] + i, c[1] + j) in full - dark for i in (-1, 0, 1) for j in (-1, 0, 1))]
    rough = np.median(np.abs(A - B - d[:, :, None]).mean(3), axis=2)
    if len(rim) >= 40 and sum(bool(lit[c] and rough[c] < 3.5) for c in rim) < .3 * len(rim):
        full = {c for c in cells if c in dark or (slab(d[c]) if SCENE['石板发绿'] else not plain(d[c])) or rough[c] >= 7 or np.abs(d[c]).max() >= 45}
        if not SCENE['石板发绿']:
            wall = {c for c in cells if not same[c] and rough[c] >= 7 or np.abs(d[c]).max() >= 45}; stone = untouched(im, base, G, Gb, full - dark - wall)[1]
            if stone is not None:
                dim = d.mean(2); sure = [dim[c] for c in cells if c not in dark and rough[c] < 7 and stone[c] >= .5]; shade = np.median(sure) if len(sure) >= 40 else 0
                if shade < -14: full = dark | wall | {c for c in cells if dim[c] <= shade / 2}; return holes(full), full
                full = dark | wall | {c for c in cells if stone[c] >= .5}; u = set(cells) - wall - dark; low, up = u - full, u & full
                if low and up:
                    t = sum(float(np.median([stone[c] for c in g])) for g in (low, up)) / 2
                    for x, y in u:
                        q = {(x, y), (x + 1, y), (x, y + 1), (x + 1, y + 1)}
                        if q <= u and min(stone[c] for c in q) >= t and sum(stone[c] for c in q) >= 2: full |= q
        return holes(full), full
    still = untouched(im, base, G, Gb)[0]; H = [type(h)(c for c in h if still[tuple(c)]) for h in inner({c for c in cells if same[c] and c not in dark})]; return [h for h in H if h], full

def outline(hole):
    S = set(hole); return [((x + a[0], y + a[1]), (x + b[0], y + b[1])) for x, y in hole for (i, j), a, b in (((0, -1), (0, 0), (1, 0)), ((1, 0), (1, 0), (1, 1)), ((0, 1), (0, 1), (1, 1)), ((-1, 0), (0, 0), (0, 1))) if (x + i, y + j) not in S]
