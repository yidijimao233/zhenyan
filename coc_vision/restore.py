from __future__ import annotations

import numpy as np
from PIL import Image, ImageFilter

from coc_vision import pipeline
from coc_vision.detect import zoom
from coc_vision.geometry import colorcard, gridfit
from coc_vision.geometry.boundary import Boundary, N
from coc_vision.schema import building_size


def _transform(points, matrix):
    xy = np.column_stack((points, np.ones(len(points)))) @ matrix.T
    return xy[:, :2] / xy[:, 2:]


def _homography(points, target):
    xy1 = np.column_stack((points, np.ones(len(points))))
    zeros = np.zeros_like(xy1)
    system = np.vstack((np.column_stack((xy1, zeros, -target[:, :1] * points)),
                        np.column_stack((zeros, xy1, -target[:, 1:] * points))))
    params, _, rank, _ = np.linalg.lstsq(system, target.T.ravel(), rcond=None)
    if rank == 8 and np.isfinite(params).all():
        return np.append(params, 1.).reshape(3, 3)


def geometry(image, looks, table):
    ds = zoom.whole_ones([d for d in looks.detections if d.conf >= .55], looks.frame)
    if len(ds) < 24:
        return None
    w, h = image.size
    a = gridfit.estimate_half_w(ds, table)
    if not a or a < 3:
        return None
    before = .30
    if looks.projection is not None:
        anchor = gridfit.MeasuredAnchor(table)
        sites = np.array([anchor.estimate(d, building_size(d.cls), looks.projection) for d in ds])
        before = np.sqrt(np.mean((sites - sites.round()) ** 2))
        if before < .085:
            return None
    b = a * table.ratio
    x, y, e, k, n = np.array([[(d.x1 + d.x2) / 2, *table.reference(d), building_size(d.cls)] for d in ds]).T
    if np.ptp(x) < w * .35 or np.ptp(y) < h * .35:
        return None
    points = np.column_stack(((x - w / 2) / a, (y - h / 2) / b))
    x, y = points.T
    phase = np.array([(k + n + e) / 2, (k + n - e) / 2])
    wave = np.exp(-2j * np.pi * phase).astype("complex64")
    freq = np.arange(.38, .621, .005)
    strength = 0
    for p in np.arange(-.0025, .00251, .0005):
        for q in np.arange(-.0025, .00251, .0005):
            z = 2j * np.pi * freq[:, None] / (1 + x * p + y * q)
            u, v = np.exp(z * x).astype("complex64"), np.exp(z * y).astype("complex64")
            peaks = (np.stack((u, u.conj())) * wave[:, None, :]) @ v.T
            i, j = np.unravel_index(abs(peaks).reshape(2, -1).argmax(1), peaks.shape[1:])
            pair = peaks[np.arange(2), i, j]
            score = abs(pair).min() / len(ds)
            if score > strength:
                strength = score
                m = np.array([freq[i] * [1, -1], freq[j], -np.angle(pair) / (2 * np.pi)]).T
                matrix = np.vstack((m, [p, q, 1]))
    if strength < .48:
        return None
    for cutoff in (.38, .29, .23, .20):
        site = _transform(points, matrix) - phase.T
        delta = np.linalg.norm(site - site.round(), axis=1)
        good = delta < cutoff
        if good.sum() < max(18, len(ds) * .75):
            return None
        target = (site.round() + phase.T)[good]
        matrix = _homography(points[good], target)
        if matrix is None:
            return None
    if np.sqrt(np.mean(delta ** 2) / 2) > before - .02:
        return None
    scale = np.array([[1 / a, 0, -w / (2 * a)], [0, 1 / b, -h / (2 * b)], [0, 0, 1]])
    projection = np.array([[1, -1, 0], [1, 1, 0], [0, 0, 1]])
    warp = np.linalg.inv(scale) @ projection @ matrix @ scale
    corners = np.array([[0, 0], [w, 0], [w, h], [0, h]], float)
    moved = _transform(corners, warp)
    if not np.isfinite(moved).all() or np.max(abs(moved - corners) / [w, h]) > .18:
        return None
    left, top = np.floor(moved.min(axis=0))
    width, height = np.ceil(moved.max(axis=0)) - (left, top)
    warp[:2] -= np.outer([left, top], warp[2])
    return warp, int(width), int(height)


def _deblur(image):
    size, pad = 256, 12
    stride = size - 2 * pad
    fy, fx = np.fft.fftfreq(size), np.fft.rfftfreq(size)
    response = np.exp(-2 * (np.pi * .9) ** 2 * (fy[:, None] ** 2 + fx ** 2))
    kernel = 1.015 * response / (response ** 2 + .015)
    rgb = np.array(image)
    h, w = rgb.shape[:2]
    for channel in range(3):
        pixels = np.pad(rgb[:, :, channel], ((pad, pad + (-h) % stride), (pad, pad + (-w) % stride)), mode="reflect")
        for y in range(0, h, stride):
            for x in range(0, w, stride):
                tile = pixels[y:y+size, x:x+size]
                block = rgb[y:y+stride, x:x+stride, channel]
                sharp = np.fft.irfft2(np.fft.rfft2(tile) * kernel)
                delta = sharp[pad:pad+len(block), pad:pad+block.shape[1]] - block
                block[:] = np.clip(block + delta.clip(-45, 45) + .5, 0, 255)
    return Image.fromarray(rgb)


def _enhance(image, detections):
    y, cb, cr = image.convert("YCbCr").split()
    step = max(1, max(image.size) // 600)
    g = np.asarray(y)
    def sample(dy, dx):
        return g[1+dy:image.height-1+dy:step, 1+dx:image.width-1+dx:step].astype(np.float32)

    lap = (sample(-1, 0) + sample(1, 0) + sample(0, -1) + sample(0, 1) - 4 * sample(0, 0)).std()
    grad = sum(f * (sample(i, 1) - sample(i, -1)) for i, f in [(-1, 1), (0, 2), (1, 1)]).std()
    if lap < 27 and .02 * grad < lap < .31 * grad:
        return _deblur(image), "去模糊"
    amount = int(np.clip(120 - max(lap * 2.5, grad), 10, 105))
    fine = Image.blend(y, y.filter(ImageFilter.GaussianBlur(.7)), .25)
    sharp = fine.filter(ImageFilter.UnsharpMask(1.45, amount, 4))
    blur = ImageFilter.GaussianBlur(.65)
    rgb = Image.merge("YCbCr", (sharp, cb.filter(blur), cr.filter(blur))).convert("RGB")
    gain = colorcard.estimate_gain(image, detections, colorcard.load_colors())
    gamma = np.clip(1 + .25 * (np.median(gain) - 1), .92, 1.08)
    lut = np.rint(255 * np.linspace(0, 1, 256) ** gamma).astype(int).tolist()
    return rgb.point(lut * 3), "降噪锐化"


def restore(looker):
    image = looker.image
    looks = looker.result()
    transform = geometry(image, looks, looker.table)
    w, h = image.size
    if transform:
        warp, w, h = transform
    factor = min(3., max(1., 2560 / max(w, h)), (4_000_000 / (w * h)) ** .5)
    size = round(w * factor), round(h * factor)
    if image.width * image.height > 4_000_000:
        scale = (4_000_000 / (image.width * image.height)) ** .5
        thumb = image.resize(tuple(round(v * scale) for v in image.size), Image.Resampling.LANCZOS)
        if transform:
            warp = warp @ np.diag([image.width / thumb.width, image.height / thumb.height, 1])
        image, detections = thumb, []
    else:
        detections = looks.detections
    result, method = _enhance(image, detections)
    if transform:
        inverse = np.linalg.inv(np.diag([factor, factor, 1]) @ warp)
        coeffs = (inverse / inverse[2, 2]).ravel()[:8].tolist()
        result = result.transform(size, Image.Transform.PERSPECTIVE, coeffs, Image.Resampling.BICUBIC,
                                  fillcolor=(24, 24, 24))
        method = "透视校正、" + method
    elif result.size != size:
        result = result.resize(size, Image.Resampling.BICUBIC)
    return zoom.Looker(result, looker.names, looker.table, looker.size, wide_retry=True), method


def evaluate(looker, runner):
    looks = looker.result()
    if len(looks.detections) < zoom.MIN_FOUND:
        return None, {"grid": False, "boxes": len(looks.detections)}
    boundary = None
    if looks.projection is not None and looks.placements == 1:
        x, y = looks.projection.tile_to_pixel(N / 2, N / 2)
        if 0 <= x < looker.image.width and 0 <= y < looker.image.height:
            boundary = Boundary(float(x), float(y), N * float(looks.projection.matrix[0, 0]), 0.)
    rec = pipeline.recognize(looker.image, table=looker.table, looks=looks, boundary=boundary, wall_runner=runner)
    layout = rec.layout
    unsure = {(q["tx"], q["ty"]) for q in layout.meta.get("doubtful", [])}
    solid = [b for b in layout.buildings if (b.tx, b.ty) not in unsure and (b.confidence or 0) >= .5]
    strong = sum(int(rec.walls.scores[y, x] >= .8) for x, y in layout.walls)
    score = len(solid) + sum(b.confidence for b in solid) / 4 + (strong + len(layout.walls)) / 16 - rec.fit.rms * 25
    return rec, dict(grid=bool(rec.fit.reliable and looks.projection is not None and not layout.validate()),
                     unique=boundary is not None, buildings=len(layout.buildings), walls=len(layout.walls),
                     solid=len(solid), strong=strong, rms=round(rec.fit.rms, 4), score=round(score, 3))


def prefer_repair(old, new):
    if not new["grid"]:
        return False
    if not old["grid"]:
        return True
    if old["unique"] and not new["unique"]:
        return False
    return (new["solid"] >= old["solid"] and new["buildings"] >= old["buildings"]
            and new["walls"] >= old["walls"] - 2 and new["score"] > old["score"] + .45)


def describe(row):
    if "buildings" not in row:
        return f"仅 {row['boxes']} 个候选框，无法定位"
    state = "网格不稳" if not row["grid"] else "已定位" if row["unique"] else "需对齐"
    return f"{row['buildings']} 座建筑 · {row['walls']} 格墙 · {state}"
