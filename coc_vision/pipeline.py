from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Sequence

import numpy as np
from PIL import Image

from coc_vision.advice.coverage import compute_coverage, load_defense_ranges
from coc_vision.advice.directions import format_ranking, rank_directions
from coc_vision.advice.heatmap import render_heatmap
from coc_vision.checklist import (
    HIDDEN, apply_edits, faint_spots, leave_out, make_checklist, still_missing, missing_text, name_of, spot_text, surplus, with_user_walls, ignored,
)
from coc_vision.detect.evidence import (
    FLOOR, Frame, Pick, as_detections, choose, cut_off, middle_seen, tile_evidence,
)
from coc_vision.detect.zoom import Looks, map_middle, whole_ones
from coc_vision.geometry.gridfit import (
    AnchorTable,
    GridFit,
    MeasuredAnchor,
    place_in_map,
    fit_grid,
    anchor_table_for,
    shift_origin,
)
from coc_vision.geometry.boundary import Boundary, draw_boundary
from coc_vision.geometry.colorcard import balance
from coc_vision.geometry.gaps import fill_gaps
from coc_vision.geometry.leftover import MOST, likely_spots, share_at, unexplained
from coc_vision.geometry.overlay import replay_text, share_under
from coc_vision.geometry.wallnet import Runner, around_of, cells_shown, pc_runner, picture_of, sizes_of, walls_from
from coc_vision.geometry.projection import GridProjection
from coc_vision.geometry.snap import SnapResult, snap_detections
from coc_vision.geometry.symmetry import opposite_guesses
from coc_vision.geometry.walls import WallParams, WallResult, detect_walls
from coc_vision.render.redraw import (
    close_up, draw_detections, draw_isometric, draw_overlay, fit_isometric_projection, glow_spots, mark_spots, side_by_side,
)
from coc_vision.paths import data_dir
from coc_vision.schema import BUILDINGS, GRID_SIZE, Building, Detection, Layout, building_size, save_layout


MODEL_LIMITS = {
    13: "说明：13 本的数据集没有标注箭塔、特斯拉、资源建筑和城墙，模型认不出它们，覆盖图和方向评分都缺这部分。",
    19: "说明：模型认识 19 本的 43 种建筑，不认识陷阱、装饰和障碍物。上面提醒里列出的建筑没有攻击范围数据，覆盖图和方向评分没算它们。",
}
FEW_AT_TH19 = 60
FEW_WALLS_AT_TH19 = 200
SOME_WALLS_MISSING = 25
WALLS_AT_TH19 = 350
UNDER_TEXT = 0.5
COVERED = 0.05
GUESSED = 0.2
SEEN_WALL = 0.9
FEW_SPOTS = 2
WHOLE_VILLAGE = 0.97


@dataclass
class Recognition:

    detections: list[Detection]
    fit: GridFit
    projection: GridProjection
    snap: SnapResult
    layout: Layout
    notes: list[str] = field(default_factory=list)
    boundary: Boundary | None = None
    walls: WallResult | None = None
    table: AnchorTable | None = None
    kept_notes: list[str] = field(default_factory=list)
    looks: Looks | None = None
    frame: Frame | None = None
    wall_runner: Runner | None = None


def recognize(
    image: Image.Image,
    detections: Sequence[Detection] | None = None,
    weights: str | Path | None = None,
    conf: float = 0.25,
    table: AnchorTable | None = None,
    boundary: Boundary | None = None,
    with_walls: bool = True,
    wall_params: WallParams | None = None,
    looks: Looks | None = None,
    wall_runner: Runner | None = None,
) -> Recognition:
    if wall_runner is None and wall_params is None:
        wall_runner = pc_runner()
    notes: list[str] = []
    if detections is None and looks is None:
        from coc_vision.detect.predict import DEFAULT_WEIGHTS, look, model_names

        weights = weights or DEFAULT_WEIGHTS
        if table is None:
            table = anchor_table_for(model_names(weights))
        looks = look(image, weights, table)
    if looks is not None:
        detections = [d for d in looks.detections if d.conf >= conf]
    detections = list(detections)
    if table is None:
        table = anchor_table_for({d.cls for d in detections})

    full = max_counts_th19() if table.town_hall == 19 else {}
    limits = dict(full)
    if full:
        supers = sum(d.cls == "super_wizard_tower" for d in detections)
        limits["wizard_tower"] += 2 * max(0, limits["super_wizard_tower"] - supers)
        detections, extra = drop_extra(detections, limits)
        if extra and looks is None:
            names = "、".join(f"{name_of(c)}×{n}" for c, n in Counter(d.cls for d in extra).items())
            notes.append(f"去掉了超过 19 本座数上限的 {len(extra)} 个框（{names}），同类里把握最低的那几个。")

    frame = looks.frame if looks is not None else (0, 0, *image.size)
    whole = whole_ones(detections, frame) if looks is not None else detections
    whole = whole if len(whole) >= 10 else detections
    fit = fit_grid(whole, table)
    if not fit.reliable:
        notes.append(
            f"网格拟合不可靠（残差 {fit.rms:.2f} 格，用了 {fit.used} 个框）。"
            "可能原因：检测框太少或错得多、截图不是完整的俯视视角、建筑外观和量锚点时差别大。"
        )
    located = None if looks is None or looks.projection is None else map_middle(looks.projection, fit.projection)
    certain = located is not None and looks.placements == 1
    if boundary is not None and not fit.reliable:
        projection = boundary.projection()
        origin_note = "检测框拟合不可信，网格直接用用户对齐的边界换算"
        notes.append("这次的网格完全来自你对齐的边界，建筑位置的精度取决于边界对得准不准。")
    else:
        aligned = None
        if boundary is not None:
            aligned = tuple(float(v) for v in fit.projection.pixel_to_tile(boundary.cx, boundary.cy))
        wish = located if certain or aligned is None else aligned
        projection, choices = place_in_map(fit.projection, whole, table, map_center=wish)
        certain = choices == 1 or (certain and _off_middle(map_middle(looks.projection, projection)) < 1)
        if boundary is None:
            origin_note = "没有用地图边界：阵型挪到建筑和城墙都在地图里的位置，还有余地就居中"
            if not certain:
                notes.append("没有对齐地图边界，整个阵型在地图里的位置是估的，可能差几格（建筑之间的相对位置不受影响）。"
                             "想要准确，请先对齐边界再识别。")
        else:
            origin_note = "网格来自检测框拟合；位置按用户对齐的边界，照它放会有建筑或城墙出地图时，按它们修正"
            overruled = _off_middle(tuple(float(v) for v in projection.pixel_to_tile(boundary.cx, boundary.cy))) > 1
            if overruled and certain:
                notes.append("对齐的边界和图上的建筑、城墙对不上（照它放会有一部分出地图），位置已按它们修正。")
            elif overruled:
                notes.append("对齐的边界和建筑对不上（照它放会有建筑出地图）。现在只保证建筑都在地图里，"
                             "整个阵型可能还差几格，建议回去重新对齐边界。")
            elif not certain:
                notes.append("阵型没有铺满地图，光看图定不了它在地图里的位置，是按你确认的边界放的。"
                             "边界没核对过的话，可能整体差几格。")

    checklist = {}
    if looks is not None and full and fit.reliable:
        enough = len(detections) >= FEW_AT_TH19
        evidence = tile_evidence(looks.raw, looks.names, projection, table, frame)
        picks = choose(evidence, looks.names, limits, FLOOR if enough else conf)
        if enough and _share_in_picture(frame, projection) >= WHOLE_VILLAGE:
            guesses = fill_gaps(image, projection, evidence, looks.names, picks, full)
            if guesses and wall_runner is not None and table.town_hall == 19:
                guesses = _off_the_walls(image, projection, frame, picks, guesses, wall_runner)
            picks += guesses
        left = []
        if enough:
            text = replay_text(image, frame)
            boxes = {p: (d.x1, d.y1, d.x2, d.y2) for p, d in zip(picks, as_detections(picks, projection, table))}
            picks, left = leave_out(picks, lambda p: share_under(boxes[p], text) >= UNDER_TEXT)
        detections = as_detections(picks, projection, table)
        checklist = make_checklist(picks, evidence, looks.names, full if enough else {},
                                   cut_off(picks, projection, table, frame), left)
    snap = snap_detections(detections, projection, anchor=MeasuredAnchor(table))

    layout = snap.layout
    layout.meta.update(checklist)
    if table.town_hall == 19 and len(layout.buildings) < FEW_AT_TH19:
        notes.insert(0, f"只认出 {len(layout.buildings)} 座建筑，满级 19 本有 101 座。这张图可能不是 19 本，"
                        "或者没有缩到能看到整个村庄，下面的结果不要当真。")
    layout.meta.update(
        {
            "source": "coc_vision.pipeline",
            "projection": projection.matrix.tolist(),
            "grid_fit_rms": round(fit.rms, 4),
            "half_w": round(fit.half_w, 3),
            "half_h": round(fit.half_h, 3),
            "origin_note": origin_note,
            "model_town_hall": table.town_hall,
        }
    )
    if boundary is not None:
        layout.meta["boundary"] = boundary.to_dict()
    outside = sum(
        r.status == "dropped" and r.estimate is not None and not _in_map(r.estimate, r.size) for r in snap.records
    )
    if outside:
        notes.append(f"有 {outside} 个框在地图外面，没有放进阵型，多半是把场景里的装饰认成了建筑。")
    moved, dropped = snap.count("moved"), snap.count("dropped") - outside
    if moved or dropped:
        notes.append(f"有 {moved} 个建筑和别的撞在一起，挪到了旁边的空位；{dropped} 个没地方放，放弃了。")
    kept = list(notes)
    notes += _checklist_notes(layout)
    wall_result = None
    if with_walls:
        wall_result = _add_walls(image, layout, projection, detections, table, notes, frame, wall_params, wall_runner)
        _fill_by_symmetry(image, layout, projection, table, notes, frame)
        _add_glow(image, layout, projection, table, notes, frame)
    return Recognition(
        list(detections), fit, projection, snap, layout, notes, boundary, wall_result, table, kept, looks, frame, wall_runner
    )


def _off_middle(tile: tuple[float, float]) -> float:
    return max(abs(v - GRID_SIZE / 2) for v in tile)


def _share_in_picture(frame: Frame, projection: GridProjection) -> float:
    ty, tx = np.mgrid[0:GRID_SIZE, 0:GRID_SIZE]
    x, y = projection.tile_to_pixel(tx + 0.5, ty + 0.5)
    return float(((x >= frame[0]) & (x < frame[2]) & (y >= frame[1]) & (y < frame[3])).mean())


def _checklist_notes(layout: Layout) -> list[str]:
    notes = []
    if unsure := layout.meta.get("doubtful"):
        names = "、".join(f"{name_of(d['type'])}({d['tx']}, {d['ty']})" for d in unsure)
        shown = "把握不大或没拍全" if any(d["how"] == "cut" for d in unsure) else "把握不大"
        notes.append(f"有 {len(unsure)} 座{shown}，请核对：{names}。")
    if left := layout.meta.get("left_out"):
        names = "、".join(f"({s['tx']}, {s['ty']}) 像是{name_of(s['type'])}" for s in left)
        notes.append(f"有 {len(left)} 处看不清，多半被英雄或文字挡住了，没有硬猜，空着请你补：{names}。")
    missing = layout.meta.get("missing", {})
    if text := missing_text(missing):
        hall = "大本营一定有，多半是没见过的外观，请手动补上。" if "town_hall" in missing else ""
        notes.append(f"和满级 19 本比还缺：{text}。可能没认出来，也可能被挡住、没拍到，或者本来就没有。{hall}")
    if extra := surplus(Counter(b.type for b in layout.buildings), layout.meta.get("full", {})):
        names = "、".join(f"{name_of(c)}多 {n} 座" for c, n in extra.items())
        notes.append(f"比满级 19 本还多：{names}。多半有认错的，请核对。")
    if missing.get("hidden_tesla"):
        notes.append("特斯拉电磁塔没有看全。回放和侦察里它是藏着的，截图上看不见。")
    return notes


def _taken(layout: Layout) -> np.ndarray:
    out = layout.occupancy() >= 0
    for s in layout.meta.get("left_out", []):
        out[s["ty"] : s["ty"] + s["size"], s["tx"] : s["tx"] + s["size"]] = True
    return out


def _add_walls(
    image: Image.Image, layout: Layout, projection: GridProjection, detections: Sequence[Detection],
    table: AnchorTable, notes: list[str], frame: Frame, params: WallParams | None = None, runner: Runner | None = None,
) -> WallResult:
    if runner is not None and table.town_hall == 19:
        result = _walls_by_net(image, layout, projection, frame, runner)
        layout.walls = with_user_walls(result.walls, layout)
        layout.meta["walls_note"] = "城墙是小模型逐格判断的"
        _wall_notes(layout, projection, frame, notes, "")
        return result
    normal, gain = (balance(image, detections) if table.town_hall == 19 else (image, None))
    if normal is not image:
        notes.append(f"图片颜色不太正常（红绿蓝约为平时的 {gain[0]:.2f}、{gain[1]:.2f}、{gain[2]:.2f} 倍），"
                     "判断城墙前已按建筑的正常颜色调回来。")
    th19 = table.town_hall == 19
    params = params or WallParams()
    params = replace(params, context=params.context and th19, limit=WALLS_AT_TH19 if th19 else None)
    if frame != (0, 0, *image.size):
        m = projection.matrix.copy()
        m[0, 2] -= frame[0]
        m[1, 2] -= frame[1]
        result = detect_walls(normal.crop(frame), GridProjection(m), _taken(layout), params)
    else:
        result = detect_walls(normal, projection, _taken(layout), params)
    layout.walls = with_user_walls(result.walls, layout)
    layout.meta["walls_note"] = "城墙是逐格判断的，不是检测模型认的"
    _wall_notes(layout, projection, frame, notes, "（认识满级的深灰色石头墙和金色墙）", th19)
    return result


def _wall_belief(image: Image.Image, layout: Layout, projection: GridProjection, frame: Frame, runner: Runner) -> np.ndarray:
    around = around_of(sizes_of(layout), cells_shown(projection, frame))
    return np.asarray(runner(picture_of(image, projection), around), float).reshape(GRID_SIZE, GRID_SIZE)


def _as_share(belief: np.ndarray) -> np.ndarray:
    return 1 / (1 + np.exp(-np.clip(belief, -30, 30)))


def _walls_by_net(image: Image.Image, layout: Layout, projection: GridProjection, frame: Frame, runner: Runner) -> WallResult:
    belief = _wall_belief(image, layout, projection, frame, runner)
    walls = walls_from(belief, sizes_of(layout), cells_shown(projection, frame), WALLS_AT_TH19)
    return WallResult(walls, _as_share(belief), np.zeros((1, 1), bool))


def _off_the_walls(image: Image.Image, projection: GridProjection, frame: Frame, picks: Sequence[Pick],
                   guesses: Sequence[Pick], runner: Runner) -> list[Pick]:
    seen = Layout([Building(p.type, p.tx, p.ty) for p in picks], [])
    share = _as_share(_wall_belief(image, seen, projection, frame, runner))
    wrong = {p.type for p in guesses for n in [building_size(p.type)]
             if share[p.ty : p.ty + n, p.tx : p.tx + n].max() >= SEEN_WALL}
    return [p for p in guesses if p.type not in wrong]


def _wall_notes(layout: Layout, projection: GridProjection, frame: Frame, notes: list[str], knows: str, th19: bool = True) -> None:
    found = len(layout.walls)
    whole = th19 and len(layout.buildings) >= FEW_AT_TH19 and _share_in_picture(frame, projection) >= WHOLE_VILLAGE
    if th19 and len(layout.buildings) >= FEW_AT_TH19 and found < FEW_WALLS_AT_TH19:
        notes.append(f"只判出 {found} 格城墙{knows}，多半是没见过的等级或皮肤，城墙部分不要当真。")
    elif whole and found < WALLS_AT_TH19 - SOME_WALLS_MISSING:
        notes.append(f"判出 {found} 格城墙，比满级少 {WALLS_AT_TH19 - found} 格。多半是有一片没认出来{knows}，请对着图看一下。")
    else:
        notes.append(f"判出 {found} 格城墙{knows}。被建筑、英雄挡住的靠周围推测，会有少量误判漏判。")


def _fill_by_symmetry(image: Image.Image, layout: Layout, projection: GridProjection, table: AnchorTable,
                      notes: list[str], frame: Frame) -> None:
    missing = {c: n for c, n in layout.meta.get("missing", {}).items() if c != HIDDEN}
    if not missing or _share_in_picture(frame, projection) < WHOLE_VILLAGE:
        return
    guesses = opposite_guesses(layout.buildings, layout.walls, missing)
    if not guesses:
        return
    left = unexplained(image, projection, layout.buildings, layout.walls, table, frame)
    faint = {(s["type"], s["tx"], s["ty"]): s["conf"] for s in layout.meta.get("left_out", [])}
    seen_as = {t: c for c, x, y in faint for t in Building(c, x, y).tiles()}
    added, hinted = [], {t for t, *_ in faint}
    for cls, tx, ty, same in guesses:
        if any(seen_as.get(t, cls) != cls for t in Building(cls, tx, ty).tiles()):
            continue
        busy = share_at(left, cls, tx, ty, table)
        elsewhere = max((c for (t, *_), c in faint.items() if t == cls), default=0.0)
        if (cls, tx, ty) in faint or (same and busy >= COVERED and elsewhere < 0.1):
            added.append(Building(cls, tx, ty, confidence=GUESSED))
        elif cls not in hinted and busy > -COVERED:
            spot = {"type": cls, "size": building_size(cls), "tx": tx, "ty": ty, "conf": COVERED}
            layout.meta["left_out"] = [*layout.meta.get("left_out", []), spot]
    if not added:
        return
    layout.buildings += added
    meta, cells = layout.meta, {t for b in added for t in b.tiles()}
    meta["missing"] = still_missing(Counter(b.type for b in layout.buildings), meta["full"])
    meta["doubtful"] = [*meta["doubtful"],
                        *({"type": b.type, "tx": b.tx, "ty": b.ty, "conf": GUESSED, "how": "mirrored"} for b in added)]
    for key in ("left_out", "hints"):
        meta[key] = [s for s in meta.get(key, []) if s.get("type", "") in ("", *meta["missing"])
                     and not cells & {(s["tx"] + i, s["ty"] + j) for i in range(s["size"]) for j in range(s["size"])}]
    names = "、".join(f"{name_of(b.type)}({b.tx}, {b.ty})" for b in added)
    notes.append(f"有 {len(added)} 座被挡住看不清，是按对称猜的，请核对：{names}。")


def _add_glow(image: Image.Image, layout: Layout, projection: GridProjection, table: AnchorTable, notes: list[str],
              frame: Frame) -> None:
    missing = {c: n for c, n in layout.meta.get("missing", {}).items() if c != HIDDEN}
    if not missing:
        layout.meta["glow"] = []
        return
    whole = _share_in_picture(frame, projection) >= WHOLE_VILLAGE
    walls_unknown = whole and len(layout.walls) < WALLS_AT_TH19 - SOME_WALLS_MISSING
    left = layout.meta.get("left_out", [])
    rest = Counter(missing) - Counter(s["type"] for s in left)
    spots = likely_spots(image, projection, [*layout.buildings, *(Building(s["type"], s["tx"], s["ty"]) for s in left)],
                         layout.walls, dict(rest), table, frame, max(0, (MOST if whole else FEW_SPOTS) - len(left)),
                         layout.meta.get("hints", ()), walls_unknown)
    spots = [s for s in spots if not ignored(s, layout.meta)]
    layout.meta["glow"] = [{"size": s["size"], "tx": s["tx"], "ty": s["ty"], "types": [s["type"]], "score": s["conf"]}
                           for s in left] + spots
    if spots:
        places = "、".join(f"({s['tx']}, {s['ty']}) {spot_text(s)}" for s in spots)
        notes.append(f"还有 {len(spots)} 处画面上有东西却没认出来，图上也打了金光，多半漏了一座：{places}。也可能只是英雄或兵。")


def revise(image: Image.Image, rec: Recognition, edits: Sequence[dict]) -> Recognition:
    looks = rec.looks
    frame = rec.frame or (0, 0, *image.size)
    seen = looks and (lambda b: middle_seen(b, looks.raw, looks.names, rec.projection, rec.table, frame))
    layout = apply_edits(rec.layout, edits, rec.projection, rec.table, seen)
    picks = [Pick(b.type, b.tx, b.ty, b.confidence or 0.0) for b in layout.buildings]
    if looks and "hints" in layout.meta:
        evidence = tile_evidence(looks.raw, looks.names, rec.projection, rec.table, frame)
        left = [Pick(s["type"], s["tx"], s["ty"], s["conf"]) for s in layout.meta.get("left_out", [])]
        layout.meta["hints"] = faint_spots([*picks, *left], evidence, looks.names, layout.meta.get("missing", {}),
                                           layout.meta["removed"])
    detections = as_detections(picks, rec.projection, rec.table)
    snap = snap_detections(detections, rec.projection, anchor=MeasuredAnchor(rec.table))
    notes = [*rec.kept_notes, *_checklist_notes(layout)]
    walls = None
    if rec.walls is not None:
        walls = _add_walls(image, layout, rec.projection, detections, rec.table, notes, frame, runner=rec.wall_runner)
        _add_glow(image, layout, rec.projection, rec.table, notes, frame)
    return replace(rec, detections=detections, snap=snap, layout=layout, notes=notes, walls=walls)


def max_counts_th19() -> dict[str, int]:
    path = data_dir() / "th19_max_counts.json"
    if not path.is_file():
        return {}
    by_name = json.loads(path.read_text(encoding="utf-8"))["上限"]
    return {b["id"]: by_name[b["name_zh"]] for b in BUILDINGS.values() if b["name_zh"] in by_name}


def drop_extra(detections: Sequence[Detection], limits: dict[str, int]) -> tuple[list[Detection], list[Detection]]:
    seen: Counter = Counter()
    extra = set()
    for i in sorted(range(len(detections)), key=lambda i: -detections[i].conf):
        cls = detections[i].cls
        seen[cls] += 1
        if cls in limits and seen[cls] > limits[cls]:
            extra.add(i)
    return ([d for i, d in enumerate(detections) if i not in extra], [detections[i] for i in sorted(extra)])


def align_to_boundary(projection: GridProjection, boundary: Boundary) -> GridProjection:
    u, v = projection.pixel_to_tile(boundary.cx, boundary.cy)
    su = int(round(GRID_SIZE / 2 - float(u)))
    sv = int(round(GRID_SIZE / 2 - float(v)))
    return shift_origin(projection, su, sv)


def _in_map(estimate: tuple[float, float], size: int | None, tolerance: float = 1.0) -> bool:
    n = size or 0
    return all(-tolerance <= t and t + n <= GRID_SIZE + tolerance for t in estimate)


def render_outputs(image: Image.Image, rec: Recognition, out_dir: str | Path) -> dict[str, Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    files: dict[str, Path] = {}

    def save(name: str, img: Image.Image) -> None:
        path = out / name
        img.convert("RGB").save(path, quality=90)
        files[name] = path

    if rec.boundary is not None:
        save("0_地图边界.jpg", draw_boundary(image, rec.boundary))
    near, projection = close_up(image, rec.projection)
    by_tile = [(rec.projection.pixel_to_tile(x, y) for x, y in ((d.x1, d.y1), (d.x2, d.y2))) for d in rec.detections]
    boxes = [
        replace(d, **dict(zip(("x1", "y1", "x2", "y2"), (float(v) for tile in tiles for v in projection.tile_to_pixel(*tile)))))
        for d, tiles in zip(rec.detections, by_tile)
    ]
    save("1_检测框.jpg", draw_detections(near, boxes))
    unsure = [(d["tx"], d["ty"], building_size(d["type"])) for d in rec.layout.meta.get("doubtful", [])]
    glow = [(s["tx"], s["ty"], s["size"], spot_text(s)) for s in rec.layout.meta.get("glow", [])]
    overlay = draw_overlay(near, rec.layout, projection, show_map_border=rec.boundary is not None)
    save("2_占地叠加.jpg", glow_spots(mark_spots(overlay, projection, unsure), projection, glow))
    redraw = draw_isometric(rec.layout, width=1400)
    redraw = glow_spots(redraw, fit_isometric_projection(*redraw.size), glow)
    save("3_重绘.png", redraw)
    save("4_对比.jpg", side_by_side(glow_spots(near, projection, glow), redraw, titles=("原截图", "识别后重绘")))

    ranges = load_defense_ranges()
    coverage = compute_coverage(rec.layout, ranges)
    vmax = max(int(coverage.ground.max()), int(coverage.air.max()), 1)
    save("5_对地覆盖.png", render_heatmap(coverage.ground, rec.layout, "对地防御覆盖图", "Ground coverage", vmax=vmax))
    save("6_对空覆盖.png", render_heatmap(coverage.air, rec.layout, "对空防御覆盖图", "Air coverage", vmax=vmax))

    save_layout(rec.layout, out / "layout.json")
    files["layout.json"] = out / "layout.json"

    lines = [
        f"检测到 {len(rec.detections)} 个框，放进阵型 {len(rec.layout.buildings)} 个建筑",
        f"一格的半宽 {rec.fit.half_w:.2f} 像素、半高 {rec.fit.half_h:.2f} 像素，网格拟合残差 {rec.fit.rms:.3f} 格",
    ]
    lines += [f"提醒：{n}" for n in rec.notes + coverage.warnings]
    lines += ["", "吸附记录："] + rec.snap.report_lines()
    lines += ["", "== 对地进攻方向（危险分越低越薄弱）==", format_ranking(rank_directions(rec.layout, coverage, "ground"))]
    lines += ["", "== 对空进攻方向 ==", format_ranking(rank_directions(rec.layout, coverage, "air"))]
    lines += ["", MODEL_LIMITS.get(rec.layout.meta.get("model_town_hall"), "")]
    report = out / "report.txt"
    with open(report, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    files["report.txt"] = report
    return files


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="识别一张阵型截图，输出阵型数据和说明图")
    parser.add_argument("image", help="截图路径")
    parser.add_argument("out_dir", help="输出目录")
    parser.add_argument("--weights", default=None, help="检测模型权重，默认用 19 本的（见 detect/predict.py）")
    parser.add_argument("--conf", type=float, default=0.25, help="检测的置信度门槛")
    args = parser.parse_args(argv)

    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass

    image = Image.open(args.image).convert("RGB")
    rec = recognize(image, weights=args.weights, conf=args.conf)
    files = render_outputs(image, rec, args.out_dir)
    print(f"检测到 {len(rec.detections)} 个框，阵型里 {len(rec.layout.buildings)} 个建筑，拟合残差 {rec.fit.rms:.3f} 格")
    for note in rec.notes:
        print("提醒：", note)
    print("输出目录：", Path(args.out_dir).resolve())
    for name in files:
        print("  ", name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
