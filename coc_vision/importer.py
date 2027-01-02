from __future__ import annotations

import base64
import binascii
import json
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from PIL import Image, ImageDraw, ImageFont

from coc_vision.paths import data_dir
from coc_vision.render.redraw import DEFAULT_ASPECT, draw_isometric, find_chinese_font, fit_isometric_projection
from coc_vision.schema import BUILDINGS, GRID_SIZE, Building, Layout, building_size, save_layout

TOWN_HALLS = (19,)
DEEPEST = 30
MAX_BYTES = 300_000
SIZE = (1400, 1099)
TRAPS = {
    "bomb": ("隐形炸弹", 1, "炸"),
    "spring_trap": ("弹簧", 1, "弹"),
    "giant_bomb": ("巨型炸弹", 2, "巨"),
    "air_bomb": ("红雷", 1, "红"),
    "seeking_air_mine": ("黑雷", 1, "黑"),
    "skeleton_trap": ("骷髅陷阱", 1, "骨"),
    "tornado_trap": ("飓风陷阱", 1, "风"),
    "giga_bomb": ("终极炸弹", 2, "终"),
}


class Bad(ValueError):
    pass


@lru_cache
def limits(town_hall: int) -> tuple[dict[str, int], int]:
    with open(data_dir() / f"th{town_hall}_max_counts.json", encoding="utf-8") as f:
        most = json.load(f)["上限"]
    return {k: most.get(row["name_zh"], 0) for k, row in BUILDINGS.items()}, {19: 350}[town_hall]


def parse(raw: bytes) -> tuple[Layout, list[dict[str, Any]]]:
    if len(raw) > MAX_BYTES:
        raise Bad("文件太大，不像阵型文件")
    if _depth(raw) > DEEPEST:
        raise Bad("这不是阵型文件，或者文件不完整")
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise Bad("这不是阵型文件，或者文件不完整") from None
    if not isinstance(data, dict) or not isinstance(data.get("buildings"), list) or not isinstance(data.get("walls"), list):
        raise Bad("这不是阵型文件：里面没有建筑和城墙的位置")
    if not _same(data.get("version"), 1) or not _same(data.get("grid_size"), GRID_SIZE):
        raise Bad("这个文件的格式版本不支持")
    level = data.get("town_hall_level")
    if not _whole(level) or not 1 <= level <= 99:
        raise Bad("文件里没写是几本的阵型")
    if level not in TOWN_HALLS:
        raise Bad(f"这是 {level} 本的阵型，现在只支持 {'、'.join(map(str, TOWN_HALLS))} 本")

    buildings = []
    for i, item in enumerate(data["buildings"], 1):
        kind, x, y = _piece(item, "建筑", i)
        if kind not in BUILDINGS:
            raise Bad(f"有不认识的建筑：{kind[:30]}")
        buildings.append(Building(kind, x, y))
    walls = []
    for i, item in enumerate(data["walls"], 1):
        if not isinstance(item, list) or len(item) != 2 or not all(map(_whole, item)):
            raise Bad(f"第 {i} 块城墙的位置写错了")
        walls.append((item[0], item[1]))
    if not buildings and not walls:
        raise Bad("这个文件是空的，没有建筑也没有城墙")

    most, most_walls = limits(level)
    have = Counter(b.type for b in buildings)
    if "super_wizard_tower" in most:
        most = {**most, "wizard_tower": most["wizard_tower"] + 2 * max(0, most["super_wizard_tower"] - have["super_wizard_tower"])}
    for kind, n in have.items():
        if n > most[kind]:
            name = BUILDINGS[kind]["name_zh"]
            raise Bad(f"{level} 本没有{name}" if not most[kind] else f"{name}有 {n} 座，{level} 本最多 {most[kind]} 座")
    if len(walls) > most_walls:
        raise Bad(f"城墙有 {len(walls)} 块，{level} 本最多 {most_walls} 块")
    traps = _traps([] if data.get("traps") is None else data["traps"])
    _room(buildings, walls, traps)
    return Layout(buildings, walls, level), traps


def _depth(raw: bytes) -> int:
    now = most = 0
    for mark in re.findall(rb'"(?:[^"\\]|\\.)*"?|[\[\]{}]', raw):
        now += (mark in b"[{") - (mark in b"]}")
        most = max(most, now)
    return most


def _whole(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _same(v: Any, want: int) -> bool:
    return _whole(v) and v == want


def _piece(item: Any, what: str, i: int) -> tuple[str, int, int]:
    if not isinstance(item, dict) or not isinstance(item.get("type"), str) or not _whole(item.get("tx")) or not _whole(item.get("ty")):
        raise Bad(f"第 {i} 个{what}的种类或位置写错了")
    return item["type"], item["tx"], item["ty"]


def _traps(items: Any) -> list[dict[str, Any]]:
    if not isinstance(items, list):
        raise Bad("陷阱那一栏写错了")
    out = []
    for i, item in enumerate(items, 1):
        kind, x, y = _piece(item, "陷阱", i)
        if kind not in TRAPS:
            raise Bad(f"有不认识的陷阱：{kind[:30]}")
        out.append({"type": kind, "tx": x, "ty": y})
    return out


def _room(buildings: list[Building], walls: list[tuple[int, int]], traps: list[dict[str, Any]]) -> None:
    pieces = [(BUILDINGS[b.type]["name_zh"], b.tx, b.ty, building_size(b.type)) for b in buildings]
    pieces += [("城墙", x, y, 1) for x, y in walls]
    pieces += [(TRAPS[t["type"]][0], t["tx"], t["ty"], TRAPS[t["type"]][1]) for t in traps]
    owner: dict[tuple[int, int], str] = {}
    for name, x, y, n in pieces:
        if not (0 <= x <= GRID_SIZE - n and 0 <= y <= GRID_SIZE - n):
            raise Bad(f"有东西超出了地图：{name}（{x}, {y}）"[:60])
        for tile in ((x + i, y + j) for i in range(n) for j in range(n)):
            if tile in owner:
                raise Bad(f"有东西叠在一起了：{owner[tile]}和{name}（{x}, {y}）")
            owner[tile] = name


def read_link(link: str) -> tuple[bytes, str]:
    if len(link) > MAX_BYTES * 2:
        raise Bad("链接太长，不像阵型")
    try:
        parts = urlsplit(link)
        query = parse_qs(parts.query, max_num_fields=20)
    except ValueError:
        raise Bad("链接写错了") from None
    if parts.scheme.lower() != "zhenyan" or parts.netloc.lower() != "import":
        raise Bad("这个链接不是用来导入阵型的")
    if query.get("v") != ["1"]:
        raise Bad("这个链接的版本不支持，可能要更新应用")
    data = query.get("data", [""])[0]
    if not data:
        raise Bad("链接里没有阵型")
    try:
        raw = base64.b64decode(data + "=" * (-len(data) % 4), altchars=b"-_", validate=True)
    except (binascii.Error, ValueError):
        raise Bad("链接里的阵型不完整，可能被截断了。可以改成下载文件再导入") from None
    return raw, " ".join(query.get("title", [""])[0].split())[:40]


def draw(layout: Layout, traps: list[dict[str, Any]]) -> Image.Image:
    image = draw_isometric(layout, *SIZE)
    if not traps:
        return image
    at = fit_isometric_projection(*SIZE, DEFAULT_ASPECT).tile_to_pixel
    pen, path = ImageDraw.Draw(image), find_chinese_font()
    for t in traps:
        _, n, word = TRAPS[t["type"]]
        x, y = t["tx"], t["ty"]
        pen.polygon([tuple(map(float, at(*c))) for c in ((x, y), (x + n, y), (x + n, y + n), (x, y + n))], fill=(98, 52, 140), outline=(255, 255, 255))
        if path:
            cx, cy = at(x + n / 2, y + n / 2)
            pen.text((float(cx), float(cy)), word, font=ImageFont.truetype(str(path), 11 * n), fill=(255, 255, 255), anchor="mm")
    return image


def _bring(raw: bytes, title: str, out_dir: str) -> dict[str, Any]:
    layout, traps = parse(raw)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    layout.meta = {"source": "import"}
    draw(layout, traps).save(out / "预览.png")
    save_layout(layout, out / "layout.json")
    most, most_walls = limits(layout.town_hall_level)
    notes = []
    if traps:
        kinds = Counter(TRAPS[t["type"]][0] for t in traps)
        notes.append(f"有 {len(traps)} 个陷阱要你自己放，应用不摆：" + "、".join(f"{k} {n}" for k, n in kinds.items()) + "。位置在预览图上，紫色的就是")
    have = Counter(b.type for b in layout.buildings)
    unmerged = min(most.get("super_wizard_tower", 0) - have["super_wizard_tower"], (max(0, have["wizard_tower"] - most.get("wizard_tower", 0)) + 1) // 2)
    short = sum(most.values()) + unmerged - len(layout.buildings)
    if short or len(layout.walls) < most_walls:
        notes.append(f"这套没用满：满配是 {sum(most.values())} 座建筑、{most_walls} 块城墙，没用上的会留在建筑栏里")
    return {
        "ok": True,
        "imported": True,
        "summary": (f"“{title}”：" if title else "") + f"{layout.town_hall_level} 本，{len(layout.buildings)} 座建筑、{len(layout.walls)} 块城墙。先看看预览图对不对",
        "notes": notes,
        "images": [{"title": "预览", "path": str(out / "预览.png")}],
        "layout": str(out / "layout.json"),
        "count": len(layout.buildings),
    }


def open_file(path: str, title: str, out_dir: str) -> str:
    def read() -> tuple[bytes, str]:
        with open(path, "rb") as f:
            return f.read(MAX_BYTES + 1), title
    return _answer(read, out_dir)


def open_link(link: str, out_dir: str) -> str:
    return _answer(lambda: read_link(link), out_dir)


def _answer(read, out_dir: str) -> str:
    try:
        result = _bring(*read(), out_dir)
    except Bad as e:
        result = {"ok": False, "error": f"没导入：{e}"}
    return json.dumps(result, ensure_ascii=False)
