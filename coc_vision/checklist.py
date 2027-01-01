from __future__ import annotations

from collections import Counter
from typing import Callable, Sequence

import numpy as np

from coc_vision.detect.evidence import Pick, occupied_by
from coc_vision.geometry.gridfit import RISING, SUNK_HEIGHT, AnchorTable
from coc_vision.geometry.projection import GridProjection
from coc_vision.schema import BUILDINGS, GRID_SIZE, Building, Layout, building_size

ASK = 0.5
LEAVE = 0.4
HINTS = 6
HINT_FLOOR = 0.005
HIDDEN = "hidden_tesla"


def leave_out(picks: Sequence[Pick], covered: Callable[[Pick], bool] = lambda p: False) -> tuple[list[Pick], list[Pick]]:
    left = [p for p in picks if (p.how == "seen" and p.conf < LEAVE) or ((p.how != "seen" or p.conf < ASK) and covered(p))]
    return [p for p in picks if p not in left], left


def make_checklist(picks: Sequence[Pick], evidence: np.ndarray, names: Sequence[str], limits: dict[str, int],
                   cut: Sequence[Pick] = (), left: Sequence[Pick] = ()) -> dict:
    count = Counter(p.type for p in picks)
    missing = still_missing(count, limits)
    doubtful = [
        {"type": p.type, "tx": p.tx, "ty": p.ty, "conf": round(p.conf, 3), "how": "cut" if p in cut else p.how}
        for p in sorted(picks, key=lambda p: p.conf) if p.conf < ASK or p.how != "seen" or p in cut
    ]
    return {"doubtful": doubtful, "missing": missing, "hints": faint_spots([*picks, *left], evidence, names, missing),
            "left_out": [{"type": p.type, "size": building_size(p.type), "tx": p.tx, "ty": p.ty, "conf": round(p.conf, 3)}
                         for p in left if p.type in missing], "full": dict(limits)}


def faint_spots(picks: Sequence, evidence: np.ndarray, names: Sequence[str], missing: dict[str, int],
                removed: Sequence[dict] = ()) -> list[dict]:
    if removed:
        evidence = evidence.copy()
        for r in removed:
            if r["type"] in names:
                evidence[list(names).index(r["type"]), max(0, r["ty"] - 1) : r["ty"] + 2, max(0, r["tx"] - 1) : r["tx"] + 2] = 0
    hints = []
    for size in sorted({building_size(c) for c in missing if c != HIDDEN}, reverse=True):
        rows = [i for i, c in enumerate(names) if building_size(c) == size]
        faint, taken = evidence[rows].max(0), occupied_by(picks)
        for i in np.argsort(-faint, axis=None):
            ty, tx = divmod(int(i), GRID_SIZE)
            if faint[ty, tx] < HINT_FLOOR or sum(h["size"] == size for h in hints) >= HINTS:
                break
            if not taken[ty : ty + size, tx : tx + size].any():
                taken[ty : ty + size, tx : tx + size] = True
                hints.append({"size": size, "tx": tx, "ty": ty, "score": round(float(faint[ty, tx]), 4)})
    return hints


def still_missing(count: Counter, full: dict[str, int]) -> dict[str, int]:
    return {c: n - count[c] for c, n in full.items() if n > count[c]}


def surplus(count: Counter, full: dict[str, int]) -> dict[str, int]:
    extra = {c: count[c] - n for c, n in full.items() if count[c] > n}
    if "wizard_tower" in extra:
        extra["wizard_tower"] -= 2 * max(0, full.get("super_wizard_tower", 0) - count["super_wizard_tower"])
    return {c: n for c, n in extra.items() if n > 0}


def name_of(cls: str) -> str:
    return BUILDINGS[cls]["name_zh"]


def missing_text(missing: dict[str, int]) -> str:
    return "、".join(f"{name_of(c)}×{n}" for c, n in sorted(missing.items(), key=lambda t: -t[1]) if c != HIDDEN)


def spot_text(spot: dict) -> str:
    names = [name_of(c) for c in spot["types"]]
    return "或".join(names) if len(names) <= 2 else f"占 {spot['size']}×{spot['size']} 格的建筑"


def _middle(cls: str, projection: GridProjection, table: AnchorTable, sunk: bool = False) -> tuple[float, float]:
    e, k = table.offsets(cls)
    top = k - SUNK_HEIGHT if sunk and cls == RISING else table.top.get(cls, k - 2 * building_size(cls))
    middle = (k + top) / 2
    return e * float(projection.matrix[0, 0]), middle * float(projection.matrix[1, 0])


def middle_of(b: Building, projection: GridProjection, table: AnchorTable) -> tuple[float, float]:
    x, y = projection.tile_to_pixel(b.tx + b.size / 2, b.ty + b.size / 2)
    dx, dy = _middle(b.type, projection, table)
    return float(x) + dx, float(y) + dy


def tile_at(x: float, y: float, cls: str, projection: GridProjection, table: AnchorTable,
            hints: Sequence[dict] = (), sunk: bool = False) -> tuple[int, int]:
    n = building_size(cls)
    dx, dy = _middle(cls, projection, table, sunk)
    u, v = projection.pixel_to_tile(x - dx, y - dy)
    u, v = float(u) - n / 2, float(v) - n / 2
    close = [h for h in hints if h["size"] == n and max(abs(h["tx"] - u), abs(h["ty"] - v)) <= 1.5]
    if close:
        best = min(close, key=lambda h: (h["tx"] - u) ** 2 + (h["ty"] - v) ** 2)
        return best["tx"], best["ty"]
    return tuple(min(max(round(t), 0), GRID_SIZE - n) for t in (u, v))


def with_user_walls(walls: Sequence[tuple[int, int]], layout: Layout) -> list[tuple[int, int]]:
    out, taken = set(walls), layout.occupancy() >= 0
    for w in layout.meta.get("walls_by_user", []):
        cell = w["tx"], w["ty"]
        if w["on"] and not taken[cell[1], cell[0]]:
            out.add(cell)
        else:
            out.discard(cell)
    return sorted(out)


def ignored(spot: dict, meta: dict) -> bool:
    return any(max(abs(spot["tx"] - x), abs(spot["ty"] - y)) <= 1 for x, y in meta.get("ignored", []))


def apply_edits(
    layout: Layout, edits: Sequence[dict], projection: GridProjection | None = None, table: AnchorTable | None = None,
    middle_of_box: Callable[[Building], tuple[float, float, bool] | None] | None = None,
) -> Layout:
    buildings = list(layout.buildings)
    meta = dict(layout.meta)
    seen_at = {(s["tx"], s["ty"]): (s["x"], s["y"], s.get("sunk", False)) for s in meta.get("seen_at", [])}
    walls_by_user = {(w["tx"], w["ty"]): w["on"] for w in meta.get("walls_by_user", [])}
    removed = list(meta.get("removed", []))

    def covering(tx: int, ty: int) -> int:
        for i, b in enumerate(buildings):
            if b.tx <= tx < b.tx + b.size and b.ty <= ty < b.ty + b.size:
                return i
        raise ValueError(f"格子 ({tx}, {ty}) 上没有建筑")

    def put(cls: str, tx: int, ty: int) -> None:
        if cls not in BUILDINGS:
            raise ValueError(f"不认识的建筑 {cls}")
        n = building_size(cls)
        if not (0 <= tx <= GRID_SIZE - n and 0 <= ty <= GRID_SIZE - n):
            raise ValueError(f"{name_of(cls)}放在 ({tx}, {ty}) 会超出地图")
        for b in buildings:
            if tx < b.tx + b.size and b.tx < tx + n and ty < b.ty + b.size and b.ty < ty + n:
                raise ValueError(f"{name_of(cls)}放在 ({tx}, {ty}) 会压到{name_of(b.type)} ({b.tx}, {b.ty})")
        buildings.append(Building(cls, tx, ty, confidence=1.0))

    for edit in edits:
        op, tx, ty = edit["op"], int(edit["tx"]), int(edit["ty"])
        if op == "add":
            put(edit["type"], tx, ty)
        elif op == "remove":
            old = buildings.pop(covering(tx, ty))
            seen_at.pop((old.tx, old.ty), None)
            if (old.confidence or 0) < 1:
                removed.append({"type": old.type, "tx": old.tx, "ty": old.ty})
        elif op == "change":
            old = buildings.pop(covering(tx, ty))
            if edit["type"] not in BUILDINGS:
                raise ValueError(f"不认识的建筑 {edit['type']}")
            if projection is not None and table is not None:
                spot = (seen_at.pop((old.tx, old.ty), None) or (middle_of_box and middle_of_box(old))
                        or (*middle_of(old, projection, table), False))
                new = tile_at(*spot[:2], edit["type"], projection, table, sunk=spot[2])
                seen_at[new] = spot
            else:
                shift = (old.size - building_size(edit["type"])) // 2
                new = old.tx + shift, old.ty + shift
            put(edit["type"], *new)
        elif op == "confirm":
            i = covering(tx, ty)
            buildings[i] = Building(buildings[i].type, buildings[i].tx, buildings[i].ty, buildings[i].level, 1.0)
        elif op == "ignore":
            meta["ignored"] = [*meta.get("ignored", []), [tx, ty]]
        elif op == "wall":
            on = bool(edit["on"])
            if not (0 <= tx < GRID_SIZE and 0 <= ty < GRID_SIZE):
                raise ValueError(f"格子 ({tx}, {ty}) 超出地图")
            if on and (under := [b for b in buildings if b.tx <= tx < b.tx + b.size and b.ty <= ty < b.ty + b.size]):
                raise ValueError(f"格子 ({tx}, {ty}) 上是{name_of(under[0].type)}，不能放城墙")
            walls_by_user[(tx, ty)] = on
        else:
            raise ValueError(f"不认识的操作 {op}")

    if "full" in meta:
        meta["missing"] = still_missing(Counter(b.type for b in buildings), meta["full"])
    meta["seen_at"] = [{"tx": tx, "ty": ty, "x": round(x, 1), "y": round(y, 1), "sunk": sunk}
                       for (tx, ty), (x, y, sunk) in seen_at.items()]
    meta["walls_by_user"] = [{"tx": tx, "ty": ty, "on": on} for (tx, ty), on in walls_by_user.items()]
    meta["removed"] = removed
    unsure = {(b.type, b.tx, b.ty) for b in buildings if (b.confidence or 0) < 1}
    meta["doubtful"] = [d for d in meta.get("doubtful", []) if (d["type"], d["tx"], d["ty"]) in unsure]
    taken = occupied_by([Pick(b.type, b.tx, b.ty, 1.0) for b in buildings])
    if "full" in meta:
        meta["left_out"] = [h for h in meta.get("left_out", []) if h["type"] in meta["missing"]]
    for key in ("hints", "glow", "left_out"):
        meta[key] = [h for h in meta.get(key, []) if not ignored(h, meta)
                     and not taken[h["ty"] : h["ty"] + h["size"], h["tx"] : h["tx"] + h["size"]].any()]
    return Layout(buildings, [], layout.town_hall_level, meta)
