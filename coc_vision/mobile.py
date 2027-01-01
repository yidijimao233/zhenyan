from __future__ import annotations

import json
import traceback
from pathlib import Path

import numpy as np
from PIL import Image

from coc_vision.screenshot import ScreenScan, read_image

_pending: dict = {}


def prepare(image_path: str, names_json: str, size: int = 1280, auto_hd: bool = False) -> bytes:
    from coc_vision.geometry.gridfit import anchor_table_for

    _pending.clear()
    names = json.loads(names_json)
    scan = ScreenScan(image_path, names, anchor_table_for(names), size, recover=auto_hd)
    _pending.update(scan=scan, path=image_path)
    return _next_input(scan)


def _next_input(scan: ScreenScan) -> bytes:
    if candidate := _pending.get("candidate"):
        array = candidate.next()
        return b"" if array is None else array.astype("<f4", copy=False).tobytes()
    array = scan.next()
    if array is None:
        _pending.update(image=scan.looker.image, looker=scan.looker)
        return b""
    return array.astype("<f4", copy=False).tobytes()


def step(output) -> bytes:
    if "scan" not in _pending or ("looker" in _pending and "candidate" not in _pending):
        raise ValueError("没有待处理的截图，请重新选图。")
    scan = _pending["scan"]
    looker = _pending.get("candidate", scan.looker)
    looker.take(np.frombuffer(bytes(output), dtype="<f4").reshape(1, 4 + len(looker.names), -1))
    return _next_input(scan)


def needs_repair() -> bool:
    scan = _pending["scan"]
    return scan.recover and not (scan.looker.projection is not None and scan.looker.placements == 1)


def begin_repair() -> bytes:
    from coc_vision.restore import restore

    scan = _pending["scan"]
    if not scan.recover or "looker" not in _pending or "candidate" in _pending or "comparison" in _pending:
        raise ValueError("请先完成原图检测。")
    candidate, method = restore(scan.looker)
    _pending.update(candidate=candidate, method=method)
    return _next_input(scan)


def skip_repair():
    _pending.pop("candidate", None)
    _pending.pop("selected", None)
    _pending["comparison"] = "高清修复未完成，已恢复原图识别。"


def _choose(scan, wall_model):
    from coc_vision.restore import describe, evaluate, prefer_repair

    candidate = _pending.pop("candidate")
    runner = _runner_of(wall_model)
    old_rec, old = evaluate(scan.looker, runner)
    new_rec, new = evaluate(candidate, runner)
    improved = prefer_repair(old, new)
    chosen, row = (new_rec, new) if improved else (old_rec, old)
    heading = f"已选修复图 · {_pending['method']}" if improved else "已选原图 · 修复后未见明显改善"
    if not row["grid"]:
        heading = "两图网格均不稳，保留原图，请手动对齐"
    comparison = f"{heading}\n原图　{describe(old)}\n修复　{describe(new)}"
    if improved:
        scan.looker, scan.changed = candidate, True
        _pending.update(looker=candidate, image=candidate.image)
    _pending.update(comparison=comparison, reliable=row["grid"])
    if row["grid"] and row["unique"]:
        _pending["selected"] = chosen


def propose(image_path: str, preview_path: str | None = None, wall_model=None) -> str:
    from coc_vision.geometry.boundary import N, R, Boundary, find_boundary

    try:
        scan = _pending.get("scan") if _pending.get("path") == image_path else None
        if scan and "looker" not in _pending:
            raise ValueError("截图尚未完成定位。")
        if scan and "candidate" in _pending:
            try:
                _choose(scan, wall_model)
            except Exception:
                skip_repair()
        if scan and scan.recover:
            scan.check_edges()
            scan.recover = False
        looker = scan.looker if scan else None
        image = looker.image if looker else read_image(image_path)[0]
        width, height = image.size
        found = looker.projection if looker else None
        try:
            if found is not None:
                x, y = (float(v) for v in found.tile_to_pixel(N / 2, N / 2))
                boundary = Boundary(cx=x, cy=y, hw=N * float(found.matrix[0, 0]), score=0.0)
            else:
                boundary = find_boundary(image)
            auto = True
        except Exception:
            boundary, auto = None, False
        if boundary is None or not (0 <= boundary.cx <= width and 0 <= boundary.cy <= height):
            hw = min(0.36 * width, 0.45 * height / R)
            boundary, auto = Boundary(cx=width / 2, cy=height / 2, hw=hw, score=0.0), False
        sure = auto and found is not None and looker.placements == 1 and _pending.get("reliable", True)
        result = {"ok": True, "auto": auto, "sure": sure, "width": width, "height": height}
        if scan:
            result["screen_notes"] = scan.notes
            result["comparison"] = _pending.get("comparison", "")
            result["selected"] = "selected" in _pending
            if preview_path and scan.changed:
                scan.save_preview(preview_path)
                result["normalized"] = True
        result.update(boundary.to_dict())
        return json.dumps(result, ensure_ascii=False)
    except Exception as error:
        return json.dumps({"ok": False, "error": f"读图时出错：{error}"}, ensure_ascii=False)


def _as_json(work) -> str:
    try:
        return json.dumps(work(), ensure_ascii=False)
    except ValueError as error:
        return json.dumps({"ok": False, "error": str(error), "detail": traceback.format_exc()}, ensure_ascii=False)
    except Exception as error:
        return json.dumps(
            {"ok": False, "error": f"处理时出错：{error}", "detail": traceback.format_exc()}, ensure_ascii=False
        )


def finish(out_dir: str, boundary: str | None = None, wall_model=None, selected: bool = False) -> str:

    def work() -> dict:
        from coc_vision.geometry.boundary import Boundary

        if "looker" not in _pending:
            raise ValueError("还没有调用 prepare")
        ready = _pending.pop("selected", None)
        if selected:
            if ready is None:
                raise ValueError("上次选图已过期，请重新导入。")
            result = _render(_pending["image"], ready, out_dir)
            _pending["rec"] = ready
        else:
            aligned = Boundary.from_dict(json.loads(boundary)) if boundary else None
            result = _recognize_and_render(_pending["image"], _pending["looker"].result(), out_dir, aligned, wall_model)
        result["notes"] = [*_pending["scan"].notes, *result.get("notes", [])]
        return result

    return _as_json(work)


def locate(cls: str, x: float, y: float) -> str:

    def work() -> dict:
        from coc_vision.checklist import tile_at
        from coc_vision.detect.evidence import sunk_at
        from coc_vision.geometry.gridfit import RISING

        rec = _pending["rec"]
        meta, at = rec.layout.meta, (float(x), float(y))
        sunk = cls == RISING and rec.looks is not None and sunk_at(*at, rec.looks.raw, rec.looks.names, rec.table)
        tx, ty = tile_at(*at, cls, rec.projection, rec.table, [*meta.get("glow", ()), *meta.get("hints", ())], sunk)
        return {"ok": True, "tx": tx, "ty": ty}

    return _as_json(work)


def review(edits_json: str = "[]") -> str:

    def work() -> dict:
        from coc_vision.checklist import apply_edits, middle_of, name_of
        from coc_vision.schema import GRID_SIZE, Building, building_size

        if "rec" not in _pending:
            raise ValueError("还没有识别结果")
        rec, edits = _pending["rec"], json.loads(edits_json)
        layout = apply_edits(rec.layout, edits) if edits else rec.layout
        _check_counts(rec.layout, layout)
        meta = layout.meta
        names, missing = list(rec.looks.names), meta.get("missing", {})
        doubts = {(d["type"], d["tx"], d["ty"]): d["how"] for d in meta.get("doubtful", [])}
        items = []
        width, height = _pending["image"].size

        old, walls = {(b.type, b.tx, b.ty) for b in rec.layout.buildings}, {tuple(w[:2]) for w in rec.layout.walls}

        def mark(b, state, options=()):
            x, y = middle_of(b, rec.projection, rec.table)
            corners = [rec.projection.tile_to_pixel(b.tx + u * b.size, b.ty + v * b.size)
                       for u, v in ((0, 0), (1, 0), (1, 1), (0, 1))]
            x, y = min(max(x, 0), width), min(max(y, 0), height)
            items.append({"type": b.type, "tx": b.tx, "ty": b.ty, "x": x, "y": y, "state": state, "options": list(options),
                          "walls": 0 if (b.type, b.tx, b.ty) in old else sum(
                              (b.tx + i, b.ty + j) in walls for i in range(b.size) for j in range(b.size)),
                          "polygon": [round(float(p), 2) for corner in corners for p in corner]})

        for b in layout.buildings:
            how = doubts.get((b.type, b.tx, b.ty))
            mark(b, "guess" if how in ("mirrored", "inferred") else "check" if how else "done" if b.confidence == 1.0 else "seen")
        marked = set()
        for spot in [*meta.get("glow", []), *meta.get("left_out", [])]:
            cell = spot["tx"], spot["ty"]
            options = [c for c in (spot.get("types") or [spot.get("type")]) if c in names and missing.get(c)]
            if options and cell not in marked:
                mark(Building(options[0], *cell), "gap", options)
                marked.add(cell)
        catalog = [{"id": c, "name": name_of(c), "size": building_size(c), "lack": missing.get(c, 0)} for c in names]
        return {"ok": True, "items": items, "catalog": catalog, "width": width, "height": height, "grid": GRID_SIZE}

    return _as_json(work)


def _check_counts(before, after) -> None:
    from collections import Counter

    from coc_vision.checklist import name_of, surplus

    full = before.meta.get("full", {})
    was, now = (surplus(Counter(b.type for b in layout.buildings), full) for layout in (before, after))
    for cls, extra in now.items():
        if extra > was.get(cls, 0):
            raise ValueError(f"{name_of(cls)}已经到满级的座数了，看看是不是有一座重复了。")


def edit(edits_json: str, out_dir: str, wall_model=None) -> str:

    def work() -> dict:
        from dataclasses import replace
        from coc_vision.pipeline import revise

        if "rec" not in _pending:
            raise ValueError("还没有识别结果")
        old = _pending["rec"]
        if wall_model is not None:
            old = replace(old, wall_runner=_runner_of(wall_model))
        rec = revise(_pending["image"], old, json.loads(edits_json))
        result = _render(_pending["image"], rec, out_dir)
        result["notes"] = [*_pending["scan"].notes, *result["notes"]]
        _pending["rec"] = rec
        return result

    return _as_json(work)


def _runner_of(wall_model):
    if wall_model is None:
        return None
    return lambda picture, around: np.frombuffer(
        bytes(wall_model.run(picture.astype("<f4").tobytes(), around.astype("<f4").tobytes())), "<f4").reshape(44, 44)


def _recognize_and_render(image: Image.Image, looks, out_dir: str, boundary=None, wall_model=None) -> dict:
    from coc_vision.pipeline import recognize

    table = _pending["looker"].table
    found = len(looks.detections)
    if found < 3:
        if boundary is not None:
            return _boundary_only(image, boundary, out_dir, found, table.town_hall)
        raise ValueError(f"只找到 {found} 个建筑，没法确定网格。"
                         f"请用缩到最小、能看到整个村庄的截图。目前的模型只认识 {table.town_hall} 本的建筑。")
    _pending["rec"] = recognize(image, looks=looks, table=table, boundary=boundary, wall_runner=_runner_of(wall_model))
    return _render(image, _pending["rec"], out_dir)


def _render(image: Image.Image, rec, out_dir: str) -> dict:
    from coc_vision.pipeline import render_outputs

    files = render_outputs(image, rec, out_dir)
    meta = rec.layout.meta
    glow = len(meta.get("glow", []))
    titles = {
        "0_地图边界.jpg": "第 0 步：对齐的地图边界（每 4 格一条线）",
        "1_检测框.jpg": "第 1 步：检测到的建筑",
        "2_占地叠加.jpg": f"第 2 步：换算到格子后的占地（橙框的请核对{'，金光处可能漏了一座' if glow else ''}）",
        "3_重绘.png": "第 3 步：重绘的阵型",
        "5_对地覆盖.png": "对地防御覆盖",
        "6_对空覆盖.png": "对空防御覆盖",
    }
    images = [{"title": title, "path": str(files[name])} for name, title in titles.items() if name in files]
    with open(files["report.txt"], encoding="utf-8") as f:
        report = f.read()
    summary = f"放进阵型 {len(rec.layout.buildings)} 座建筑、{len(rec.layout.walls)} 格城墙"
    if unsure := len(meta.get("doubtful", [])):
        summary += f"，其中 {unsure} 座请核对"
    if glow:
        summary += f"；{glow} 处可能漏了一座，图上打了金光"
    summary += f"；网格拟合残差 {rec.fit.rms:.2f} 格（{'可信' if rec.fit.reliable else '不可靠'}）"
    return {
        "ok": True,
        "summary": summary,
        "notes": rec.notes,
        "report": report,
        "images": images,
        "layout": str(files["layout.json"]),
        **{key: meta.get(key, empty) for key, empty in (("doubtful", []), ("missing", {}), ("glow", []), ("hints", []))},
    }


def _boundary_only(image: Image.Image, boundary, out_dir: str, found: int, town_hall: int | None) -> dict:
    from coc_vision.geometry.boundary import draw_boundary

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    path = out / "0_地图边界.jpg"
    draw_boundary(image, boundary).save(path, quality=90)
    return {
        "ok": True,
        "summary": f"只找到 {found} 个建筑，排不出阵型，下面只画出了对齐的地图边界。",
        "notes": [f"目前的检测模型只学过 {town_hall} 本的截图。"],
        "report": "",
        "images": [{"title": "对齐的地图边界（每 4 格一条线）", "path": str(path)}],
    }


def run_on_pc(image_path: str, model_path: str, meta_path: str, out_dir: str, boundary: str | None = None) -> dict:
    from coc_vision.detect.onnx_io import load_model_meta, make_onnxruntime_runner

    meta = load_model_meta(meta_path)
    run = make_onnxruntime_runner(model_path)

    def model(raw: bytes) -> bytes:
        return run(np.frombuffer(raw, dtype="<f4").reshape(1, 3, meta["size"], meta["size"])).astype("<f4").tobytes()

    raw = prepare(image_path, json.dumps(meta["names"]), meta["size"], auto_hd=True)
    while raw:
        raw = step(model(raw))
    selected = False
    if needs_repair():
        raw = begin_repair()
        while raw:
            raw = step(model(raw))
        selected = json.loads(propose(image_path)).get("selected", False) and boundary is None
    return json.loads(finish(out_dir, boundary=boundary, selected=selected))


if __name__ == "__main__":
    import sys

    root = Path(__file__).resolve().parent.parent
    result = run_on_pc(
        sys.argv[1],
        str(root / "mobile_assets" / "detector.onnx"),
        str(root / "mobile_assets" / "detector.json"),
        sys.argv[2],
    )
    sys.stdout.reconfigure(errors="replace")
    print({k: v for k, v in result.items() if k not in ("report", "detail")})
