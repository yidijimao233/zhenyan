import numpy as np

A = np.geomspace(5, 46, 420)
LOW, HIGH = 5.0, 30.0
SURE = 45
HUGE = 16.0
N, TILE = 512, (410, 320)
_window = np.outer(np.hanning(TILE[1]), np.hanning(TILE[0]))
NEAR, WIDE = 160, 124


def box(g, rx, ry):
    S = np.pad(g, ((1, 0), (1, 0))).cumsum(0).cumsum(1); H, W = g.shape; i, j = np.arange(H), np.arange(W); y0, y1 = np.maximum(i - ry, 0), np.minimum(i + ry + 1, H); x0, x1 = np.maximum(j - rx, 0), np.minimum(j + rx + 1, W)
    return (S[y1][:, x1] - S[y0][:, x1] - S[y1][:, x0] + S[y0][:, x0]) / ((y1 - y0)[:, None] * (x1 - x0)[None])
def flat(im):
    g = np.asarray(im.convert('L'), dtype=np.float64); d = g - box(g, 6, 6); return np.clip(d / (box(np.abs(d), 12, 12) + 3), -2.5, 2.5)
def _at(P, x, y):
    j, i = np.floor(x).astype(int), np.floor(y).astype(int); u, v = y - i, x - j; return P[i, j]*(1-u)*(1-v) + P[i, j+1]*(1-u)*v + P[i+1, j]*u*(1-v) + P[i+1, j+1]*u*v
def curve(im, menu=False):
    d = flat(im)[35:715, 60:1055 if menu else 1310]; H, W = d.shape; fx, fy = N / A, N / (.75 * A); mid = NEAR; zero = 0 * fx; C, L = [], []
    for y in np.linspace(0, H - TILE[1], 4).astype(int):
        for x in np.linspace(0, W - TILE[0], max(2, round((W - TILE[0]) / 140) + 1)).astype(int):
            P = np.fft.rfft(d[y:y+TILE[1], x:x+TILE[0]] * _window, N, 1)[:, :WIDE]; P = np.abs(np.fft.fft(P, N, 0)) ** 2; P = box(np.vstack([P[-NEAR:], P[:NEAR]]), 1, 1); P = P / np.exp(box(np.log(P + 1e-3), 17, 17))
            C.append(np.minimum(_at(P, fx, zero + mid), _at(P, zero, fy + mid))); L.append(np.minimum(_at(P, fx, mid + fy), _at(P, fx, mid - fy)))
    best = lambda Q: np.sort(Q, 0)[-4:].mean(0); return np.maximum(best(C), best(L))
def pick(S, lo=LOW, hi=HIGH):
    ok = (A >= lo) & (A <= hi); Z = np.where(ok, S, 0); j = int(Z.argmax())
    for k in (4, 3, 2):
        near = (np.abs(np.log(A / (k * A[j]))) < .025) & ok
        if near.any() and Z[near].max() > Z[j] / 3: j = int(np.where(near, Z, 0).argmax()); break
    return float(A[j]), float(Z[j])
def look(im, menu=False, about=None):
    return pick(curve(im, menu), *((LOW, HIGH) if about is None else (about * .88, about * 1.12)))


SMALL = 4
HIDE = (0, 0, 1400, 35), (0, 390, 135, 525), (1295, 395, 1400, 525), (540, 710, 865, 755), (0, 755, 1400, 920)
def where(im, a):
    d = flat(im); h, w = d.shape
    for x0, y0, x1, y1 in HIDE: d[y0:y1, x0:x1] = 0
    k = SMALL; d = d[:h//k*k, :w//k*k].astype(np.complex64); h, w = d.shape; r = max(2, round(1.5 * a / k)); soft = lambda q: box(box(q, r, r), r, r); wave = lambda n, f: np.exp(2j * np.pi * f * np.arange(n)).astype(np.complex64)
    across = lambda f: (d * wave(w, f)[None]).reshape(h, w//k, k).mean(2); down = lambda q, f: (q * wave(h, f)[:, None]).reshape(h//k, k, w//k).mean(1); size = lambda q: np.hypot(soft(q.real.astype(np.float64)), soft(q.imag.astype(np.float64)))
    even, odd = across(0), across(1/a); E = [size(down(odd, 0)), size(down(even, 1/(.75*a))), size(down(odd, 1/(.75*a))), size(down(odd, -1/(.75*a)))]
    M = max(np.minimum(E[0], E[1]), np.minimum(E[2], E[3]), key=lambda q: np.percentile(q, 97)); top = np.percentile(M, 97); M = np.minimum(M, top) / (top + 1e-9); u = a / 2 / k; H, W = M.shape
    y, x = np.mgrid[-H//2:H - H//2, -W//2:W - W//2]; far = np.abs(x) / u + np.abs(y) / (.75 * u)
    inn, out = (far <= 44).astype(float), ((far > 46) & (far <= 56)).astype(float); K = inn / inn.sum() - out / max(out.sum(), 1)
    R = np.fft.irfft2(np.fft.rfft2(M) * np.conj(np.fft.rfft2(np.fft.ifftshift(K))), M.shape); j, i = np.unravel_index(R.argmax(), R.shape); far = np.abs(np.arange(W)[None] - i) / u + np.abs(np.arange(H)[:, None] - j) / (.75 * u)
    seen = np.ones(M.shape, bool)
    for x0, y0, x1, y1 in HIDE: seen[y0//k:-(-y1//k), x0//k:-(-x1//k)] = False
    mean = lambda q: float(M[q & seen].mean()) if (q & seen).any() else 0.0; edge, beyond = mean((far > 34) & (far < 41)), mean((far > 48) & (far < 55)); return 2 * k * (i + .5), 2 * k * (j + .5), edge > .5 and beyond < .6 * edge, float(R[j, i])
def fits(im, a, times):
    return sorted(((w[3], k * a, *w[:3]) for k in times if LOW <= k * a <= HIGH for w in [where(im, k * a)]), key=lambda q: -q[0])
def whole(im, a):
    C = fits(im, a, (1, 2, 3)); return None if len(C) > 1 and C[1][0] > .75 * C[0][0] else C[0][1:]
def sure(im, a):
    C = fits(im, a, (1/3, 1/2, 1, 2, 3)); return bool(C) and C[0][1] == a and (len(C) == 1 or C[0][0] >= 1.3 * C[1][0])


TAKEN, SHADE = 40, 20
_k = 4
def _refs(u, v):
    i, j = np.arange(max(0, u - 4), min(44, u + 5)), np.arange(max(0, v - 4), min(44, v + 5)); I, J = np.meshgrid(i, j, indexing='ij'); m = (I + J + u + v) % 2 == 0; out = [I[m] * 44 + J[m]]
    for a, b, at in ((u, v, lambda k: u * 44 + k), (v, u, lambda k: k * 44 + v)):
        if a in (0, 1, 42, 43): k = np.arange(max(0, b - 8), min(44, b + 9)); out.append(at(k[(k + b) % 2 == 0]))
    return out
_all = [_refs(u, v) for u in range(44) for v in range(44)]; _near = np.array([np.resize(q[0], 41) for q in _all]); _edge = [(k, np.resize(r, 9)) for k, q in enumerate(_all) for r in q[1:]]; _who = np.array([k for k, _ in _edge]); _edge = np.array([r for _, r in _edge])
def _tiles(im, G):
    a = np.asarray(im.convert('RGB').resize((1400, 920)) if im.size != (1400, 920) else im.convert('RGB'), dtype=np.float32); u = (np.arange(44 * _k) + .5) / _k; U, V = np.meshgrid(u, u, indexing='ij'); x, y = G.tile_to_pixel(U, V)
    return a[np.clip(np.round(y / 2), 0, 919).astype(int), np.clip(np.round(x / 2), 0, 1399).astype(int)].reshape(44, _k, 44, _k, 3).transpose(0, 2, 1, 3, 4).reshape(1936, -1)
def _far(F, E):
    D = np.abs(F - np.median(E[_near], 1)).mean(1); np.minimum.at(D, _who, np.abs(F[_who] - np.median(E[_edge], 1)).mean(1)); return D.reshape(44, 44)
def strange(im, G):
    E = _tiles(im, G); return _far(E, E)
def plainest(shots):
    T = [_tiles(*q) for q in shots]; return np.minimum.reduce([np.maximum.reduce([_far(F, E) for E in T[:2]]) for F in (T[1:] if len(T) > 2 else T)])
def leftover(D, blind):
    left = {(int(a), int(b)) for a, b in np.argwhere((D > 22) & ~blind)}; out = []
    while left:
        g = [left.pop()]
        for a, b in g: n = {(a + i, b + j) for i in (-1, 0, 1) for j in (-1, 0, 1)} & left; left -= n; g += n
        if len(g) > 1 and max(D[c] for c in g) > 25: out.append(sorted(g))
    return sorted(out)
