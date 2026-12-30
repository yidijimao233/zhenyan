import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageDraw

from coc_vision import mobile, screenshot
from coc_vision.detect import zoom
from coc_vision.geometry.gridfit import anchor_table_for

META = Path(__file__).resolve().parents[1] / "mobile_assets/detector.json"
NAMES = json.loads(META.read_text("utf8"))["names"]


class ScreenshotTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "in.png"
        self.image = Image.fromarray(np.random.default_rng(1).integers(15, 240, (360, 800, 3), dtype=np.uint8))
        self.table = anchor_table_for(NAMES)

    def test_asymmetric_bars_with_icons_keep_every_pixel(self):
        canvas = Image.new("RGB", (913, 421), (19, 20, 24))
        canvas.paste(self.image, (75, 39))
        draw = ImageDraw.Draw(canvas)
        draw.rectangle((14, 9, 135, 17), fill="white")
        draw.rectangle((900, 160, 907, 241), fill="white")
        canvas.save(self.path)
        result, notes = screenshot.read_image(self.path)
        self.assertEqual(result.tobytes(), self.image.tobytes())
        self.assertEqual(result.size, self.image.size)
        self.assertTrue(notes)

    def test_notches_do_not_remove_buildings_on_same_column(self):
        for box in [(-15, 120, 36, 215), (775, 75, 820, 170), (10, 35, 32, 57)]:
            image = self.image.copy()
            ImageDraw.Draw(image).ellipse(box, fill="black")
            self.assertTrue(screenshot._cutout(image))
            self.assertEqual(screenshot.viewport(image), (0, 0, *image.size))

    def test_exif_and_normalized_preview(self):
        exif = Image.Exif()
        exif[274] = 6
        self.image.transpose(Image.Transpose.ROTATE_90).save(self.path, exif=exif)
        original = self.path.read_bytes()
        scan = screenshot.ScreenScan(self.path, NAMES, self.table, 128)
        self.assertTrue(scan.changed)
        destination = self.path.with_name("preview.png")
        scan.save_preview(destination)
        with Image.open(destination) as preview:
            self.assertEqual(self.image.tobytes(), preview.tobytes())
            self.assertEqual(self.image.size, preview.size)
        self.assertEqual(original, self.path.read_bytes())

    def test_transparent_bar_ignores_hidden_color(self):
        canvas = Image.new("RGBA", (880, 360), (22, 77, 115, 0))
        canvas.paste(self.image, (80, 0))
        canvas.save(self.path)
        visible, _ = screenshot.read_image(self.path)
        self.assertEqual(self.image.tobytes(), visible.tobytes())

    def test_downscale_keeps_aspect(self):
        self.image.save(self.path)
        with patch.object(screenshot, "WORK_PIXELS", 72000):
            result, _ = screenshot.read_image(self.path)
        self.assertEqual(result.size, (400, 180))

    def test_only_failed_wide_search_gets_full_width_retry(self):
        empty = np.zeros((1, 4 + len(NAMES), 1), dtype=np.float32)
        for wide, expected in [(True, [80, 80, 0]), (False, [80, 80])]:
            looker = zoom.Looker(self.image, NAMES, self.table, 128, wide_retry=wide)
            offsets = []
            while looker.next() is not None:
                offsets.append(looker.info.crop_x)
                looker.take(empty)
            self.assertEqual(offsets, expected)

    def test_unproven_rotation_keeps_portrait(self):
        self.image.transpose(Image.Transpose.ROTATE_90).save(self.path)
        empty = np.zeros((1, 4 + len(NAMES), 1), dtype=np.float32)
        result, looks, notes = screenshot.inspect_file(self.path, lambda _: empty, NAMES, self.table, 128)
        self.assertEqual(result.size, (360, 800))
        self.assertFalse(looks.placements)
        self.assertTrue(any("方向无法" in n for n in notes))

    def test_phone_photos_are_accepted(self):
        path = self.path.with_suffix(".jpg")
        self.image.save(path, "MPO", save_all=True, append_images=[self.image.resize((80, 36))])
        with Image.open(path) as saved:
            self.assertEqual(saved.format, "MPO")
        self.assertEqual(screenshot.read_image(path)[0].size, self.image.size)
        self.image.resize((8160, 6120)).save(path, "JPEG")
        photo = screenshot.read_image(path)[0]
        self.assertLessEqual(photo.width * photo.height, screenshot.WORK_PIXELS * 1.01)

    def scan(self, size, seen):
        tried = []

        class Fake:
            def __init__(self, image, names, table, size, **_):
                self.image, self.names, self.table, self.size = image, names, table, size
                self.grid, self.count = seen[len(tried)]
                self.projection, self.frame = None, (0, 0, *image.size)
                tried.append(self)

            def next(self):
                return None

            def result(self):
                return SimpleNamespace(projection=object() if self.grid else None,
                                       detections=[SimpleNamespace(conf=1.0)] * self.count)

        self.image.resize(size).save(self.path)
        with patch.object(screenshot, "Looker", Fake):
            scan = screenshot.ScreenScan(self.path, NAMES, self.table, 128, recover=True)
            self.assertIsNone(scan.next())
        return tried.index(scan.looker), len(tried), scan

    def test_every_direction_is_tried_before_choosing(self):
        wide, tall = (800, 360), (360, 800)
        for name, size, seen, want in (
                ("先试到倒着的", tall, [(False, 12), (False, 27), (True, 88)], (2, 3)),
                ("先试到正着的", tall, [(False, 12), (True, 88), (False, 27)], (1, 3)),
                ("斜拍，都没网格，比得分", tall, [(False, 12), (False, 27), (False, 60)], (2, 3)),
                ("清晰的正图只看一个方向", wide, [(True, 88)], (0, 1)),
                ("斜拍的正图不能转", wide, [(False, 60), (False, 27)], (0, 2)),
                ("倒着的横图", wide, [(False, 27), (True, 88)], (1, 2)),
                ("哪个方向都认不出", tall, [(False, 2), (False, 4), (False, 3)], (0, 3))):
            with self.subTest(name):
                picked, tried, scan = self.scan(size, seen)
                self.assertEqual((picked, tried), want)
                self.assertEqual(any("已按建筑方向转正" in n for n in scan.notes), picked > 0)
                self.assertEqual(any("方向无法" in n for n in scan.notes), name == "哪个方向都认不出")

    def test_bad_share_cannot_reuse_last_layout(self):
        self.addCleanup(mobile._pending.clear)
        self.image.save(self.path)
        self.assertTrue(mobile.prepare(str(self.path), json.dumps(NAMES), 128))
        self.assertFalse(json.loads(mobile.propose(str(self.path)))["ok"])
        self.path.write_bytes(b"invalid image")
        with self.assertRaises(ValueError):
            mobile.prepare(str(self.path), json.dumps(NAMES), 128)
        self.assertFalse(mobile._pending)
        with self.assertRaises(ValueError):
            mobile.step(b"")
