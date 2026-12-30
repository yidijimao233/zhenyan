from __future__ import annotations

from dataclasses import dataclass, replace
from functools import partial
from typing import Callable, Sequence

import numpy as np
from PIL import Image

from coc_vision.detect.evidence import Frame, RawBoxes, cut_by_edge, join, raw_boxes
from coc_vision.detect.onnx_io import LetterboxInfo, decode, letterbox
from coc_vision.geometry.colorcard import balance
from coc_vision.geometry.gridfit import AnchorTable, fit_grid, place_in_map
from coc_vision.geometry.placement import keep_walls_inside
from coc_vision.geometry.projection import GridProjection
from coc_vision.schema import GRID_SIZE, Detection

VIEWS = (11.0, 10.0)
SURE = 0.25
BLANK = 12
MIN_FOUND = 10


@dataclass
class Looks:

    detections: list[Detection]
    raw: RawBoxes
    names: list[str]
    projection: GridProjection | None
    boxes: list[Frame]
    frame: Frame
    placements: int = 0


def shifted(detections: Sequence[Detection], dx: float, dy: float) -> list[Detection]:
    return [replace(d, x1=d.x1 + dx, y1=d.y1 + dy, x2=d.x2 + dx, y2=d.y2 + dy) for d in detections]


def whole_ones(detections: Sequence[Detection], frame: Frame) -> list[Detection]:
    if not detections:
        return []
    boxes = np.array([[d.x1, d.y1, d.x2, d.y2] for d in detections])
    margin = max(2.0, 0.05 * float(np.median(boxes[:, 3] - boxes[:, 1])))
    cut = cut_by_edge(boxes, frame, margin).any(1)
    return [d for d, c in zip(detections, cut) if not c]


def content_box(image: Image.Image) -> Frame:
    step = max(1, max(image.size) // 640)
    gray = np.asarray(image.convert("L").reduce(step), dtype=float)

    def longest(busy: np.ndarray) -> tuple[int, int]:
        edges = np.flatnonzero(np.diff(np.r_[0, busy.astype(int), 0]))
        if not len(edges):
            return 0, len(busy)
        runs = edges.reshape(-1, 2)
        return tuple(int(v) for v in runs[np.argmax(runs[:, 1] - runs[:, 0])])

    top, bottom = longest(np.ptp(gray, axis=1) > BLANK)
    left, right = longest(np.ptp(gray[top:bottom], axis=0) > BLANK)
    if (bottom - top) * (right - left) < 0.1 * gray.size:
        return 0, 0, *image.size
    return left * step, top * step, min(right * step, image.width), min(bottom * step, image.height)


def locate_map(
    detections: Sequence[Detection], table: AnchorTable, frame: Frame, near: GridProjection | None = None,
    narrow: Callable | None = None,
) -> tuple[GridProjection | None, int]:
    sure = whole_ones([d for d in detections if d.conf >= SURE], frame)
    if len(sure) < MIN_FOUND:
        return None, 0
    try:
        fit = fit_grid(sure, table)
    except ValueError:
        return None, 0
    if not fit.reliable:
        return None, 0
    middle = None if near is None else map_middle(near, fit.projection)
    return place_in_map(fit.projection, sure, table, map_center=middle, narrow=narrow)


def map_middle(one: GridProjection, other: GridProjection) -> tuple[float, float]:
    return tuple(float(v) for v in other.pixel_to_tile(*one.tile_to_pixel(GRID_SIZE / 2, GRID_SIZE / 2)))


def map_box(frame: Frame, projection: GridProjection, half: float, model: int = 1280) -> Frame:
    half_w, half_h = float(projection.matrix[0, 0]), float(projection.matrix[1, 0])
    cx, cy = (float(v) for v in projection.tile_to_pixel(GRID_SIZE / 2, GRID_SIZE / 2))
    cy -= 2 * half_h
    width = model / half * half_w
    height = min(width, (2 * GRID_SIZE + 14) * half_h)
    return (
        max(frame[0], round(cx - width / 2)), max(frame[1], round(cy - height / 2)),
        min(frame[2], round(cx + width / 2)), min(frame[3], round(cy + height / 2)),
    )


class Looker:

    def __init__(self, image: Image.Image, names: Sequence[str], table: AnchorTable, size: int = 1280,
                 views: Sequence[float] | None = None, *, wide_retry: bool = False) -> None:
        self.image = image if image.mode == "RGB" else image.convert("RGB")
        self.names, self.table, self.size = list(names), table, size
        self.views = tuple(VIEWS if views is None and table.town_hall == 19 else views or ())
        self.projection: GridProjection | None = None
        self.placements = 0
        self.boxes: list[Frame] = []
        self.frame: Frame = content_box(self.image) if self.views else (0, 0, *self.image.size)
        w, h = self.frame[2] - self.frame[0], self.frame[3] - self.frame[1]
        self.wide_retry = wide_retry and w > h * 16 / 9
        self._rough: list[tuple[list[Detection], RawBoxes]] = []
        self._close: list[tuple[list[Detection], RawBoxes]] = []
        self.info: LetterboxInfo | None = None
        self.offset: tuple[int, int] = (0, 0)

    def next(self) -> np.ndarray | None:
        if self._rough_again():
            part = self.image.crop(self.frame)
            full = len(self._rough) == 2
            array, self.info = letterbox(part, self.size, max_aspect=None) if full else letterbox(part, self.size)
            if len(self._rough) == 1:
                array, self.info = letterbox(part, self.size, max_scale=self.info.scale / 2)
            self.offset = self.frame[:2]
        elif len(self._close) < len(self.boxes):
            box, half = self.boxes[len(self._close)], self.views[len(self._close)]
            array, self.info = letterbox(self.image.crop(box), self.size, max_aspect=None,
                                         max_scale=half / float(self.projection.matrix[0, 0]))
            self.offset = box[:2]
        else:
            return None
        return array

    def _rough_again(self) -> bool:
        return not self._rough or (
            len(self._rough) < 2 + int(self.wide_retry) and self.projection is None and bool(self.views)
        )

    def take(self, output: np.ndarray) -> None:
        found = shifted(decode(output, self.info, self.names, conf=SURE), *self.offset)
        look = found, raw_boxes(output, self.info, self.offset)
        if not self._rough_again():
            self._close.append(look)
            if len(self._close) == 1 and len(found) < 0.8 * len(self._rough[-1][0]):
                self._close, self.boxes = [], []
            if len(self._close) == len(self.boxes):
                self._settle()
            return
        self._rough.append(look)
        if self.views:
            self.projection, self.placements = locate_map(found, self.table, self.frame)
        if self.projection is not None:
            self.boxes = [map_box(self.frame, self.projection, h, self.size) for h in self.views]

    def _settle(self) -> None:
        found = self._seen()[0][0]
        projection, placements = place_in_map(self.projection, whole_ones(found, self.frame), self.table)
        if placements > 1:
            image, _ = balance(self.image, found)
            projection, placements = locate_map(found, self.table, self.frame, near=self.projection,
                                                narrow=partial(keep_walls_inside, image, self.frame))
        if projection is None:
            self.placements = max(self.placements, 2)
        else:
            self.projection, self.placements = projection, placements

    def _seen(self) -> list[tuple[list[Detection], RawBoxes]]:
        return self._close or [max(self._rough, key=lambda look: len(look[0]))]

    def result(self) -> Looks:
        if not self._rough:
            raise RuntimeError("还没看过图：先反复调用 next() 和 take()")
        seen = self._seen()
        return Looks(seen[0][0], join([raw for _, raw in seen]), self.names, self.projection, list(self.boxes),
                     self.frame, self.placements)


def look_closely(image: Image.Image, run: Callable[[np.ndarray], np.ndarray], names: Sequence[str],
                 table: AnchorTable, size: int = 1280) -> Looks:
    looker = Looker(image, names, table, size)
    while (array := looker.next()) is not None:
        looker.take(run(array))
    return looker.result()
