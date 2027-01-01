"""Exercise editor transitions without a device or user screenshots."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "autoplace"))
import pad
import place


def frame(empty=False, offset=0):
    image = Image.new("RGB", (1400, 920), (72, 73, 68))
    for center in (46, 112, 181, 249, 318, 388, 471, 541):
        color = (188, 232, 104)
        if center == 112 and empty:
            color = (191, 191, 191)
        elif center == 541:
            color = (245, 89, 92)
        y = center + offset
        image.paste(color, (1180, y - 22, 1390, y + 22))
    return image


class EditorMenuTests(unittest.TestCase):
    @staticmethod
    def confirm_image():
        im = Image.new("RGB", (1400, 920), (60, 48, 50))
        im.paste((245, 247, 241), (501, 380, 952, 511))
        im.paste((179, 231, 76), (767, 529, 928, 597))
        im.paste((245, 244, 255), (829, 533, 866, 553))
        return im

    def test_dialog_text_can_cover_original_sample_points(self):
        prompt = self.confirm_image()
        prompt.putpixel((620, 480), (26, 26, 26))
        self.assertFalse(place.asks(prompt))
        x, y = place.confirm_target(prompt)
        self.assertEqual(x, 1690)
        self.assertTrue(1058 < y < 1194)

    def test_isolated_pixels_are_not_confirmation(self):
        im = Image.new("RGB", (1400, 920), (41, 41, 41))
        im.putpixel((620,480), (255,255,255))
        im.putpixel((845,540), (170,240,76))
        self.assertTrue(place.asks(im))
        self.assertIsNone(place.confirm_target(im))

    @patch("time.sleep")
    def test_confirm_only_once_then_wait_for_gray(self, _):
        p = Mock()
        p.state_of.side_effect = pad.Base.state_of
        prompt = self.confirm_image()
        p.half.side_effect = [frame(), prompt, frame(), prompt, prompt, frame(), frame(True), frame(True)]
        place.clear_once(p, frame(offset=14))
        p.tap.assert_called_once()
        self.assertEqual(p.tap.call_args.args[2], "移除全部")
        self.assertTrue(245 <= p.tap.call_args.args[1] <= 260)
        p.raw.assert_called_once()
        self.assertEqual(p.raw.call_args.args[1], "确定收集全部")
        self.assertEqual(p.half.call_count, 8)

    @patch("time.sleep")
    def test_post_confirm_not_empty_stops_without_repeating(self, _):
        p = Mock()
        p.state_of.side_effect = pad.Base.state_of
        prompt = self.confirm_image()
        p.half.side_effect = [prompt, prompt] + [frame()] * 12
        with self.assertRaisesRegex(pad.Unsafe, "E8"):
            place.clear_once(p, frame())
        p.tap.assert_called_once()
        p.raw.assert_called_once()

    @patch("time.sleep")
    def test_missing_confirmation_transition_can_be_already_clear(self, _):
        p = Mock()
        p.half.return_value = frame(True)
        place.clear_once(p, frame())
        p.tap.assert_called_once()
        p.raw.assert_not_called()
        self.assertEqual(p.half.call_count, 3)

    @patch("time.sleep")
    def test_dark_menu_or_screen_never_taps(self, _):
        for partial in (True, False):
            p = Mock()
            im = frame()
            im.paste((0,0,0), (1180 if partial else 0, 0, 1400, 920))
            p.half.return_value = im
            with self.assertRaisesRegex(pad.Unsafe, "右侧截图全黑" if partial else "安卓返回黑屏"):
                place.ready(p, "清空前")
            p.raw.assert_not_called()
            p.tap.assert_not_called()

    @staticmethod
    def detector(active, empty, center=70):
        model = Mock()
        model.run.return_value = np.array([93, center, 120, 32, active, empty], dtype="<f4").tobytes()
        return model

    @patch("time.sleep")
    def test_after_confirm_recovers_from_long_transition(self, _):
        p = Mock()
        p.confirmed_menu = True
        p.menu_model = self.detector(.92, .01)
        p.half.side_effect = [Image.new("RGB", (1400, 920))] * 14 + [frame(), frame()]
        with patch.object(place, "wrench", return_value=True) as wrench:
            self.assertFalse(place.is_empty(place.ready(p, "清空前")))
            wrench.assert_not_called()
        self.assertEqual(p.half.call_count, 16)
        self.assertTrue(p.opened)
        self.assertIn("YOLO", p.menu_note)
        p.tap.assert_not_called()

    @patch("time.sleep")
    def test_conflict_vetoes_both_paths(self, _):
        for phase in ("清空前", "快速清空前", "移除后"):
            p = Mock()
            p.half.return_value = frame(phase == "移除后")
            p.menu_model = self.detector(.02, .94) if phase != "移除后" else self.detector(.96, .01)
            with self.assertRaisesRegex(pad.Unsafe, "E11"):
                place.ready(p, phase, cleared=phase == "移除后")
            p.tap.assert_not_called()
            p.raw.assert_not_called()

    @patch("time.sleep")
    def test_low_confidence_or_wrong_row_requires_third_frame(self, _):
        for model in (self.detector(.52, .03), self.detector(.98, .01, 105)):
            p = Mock()
            p.menu_model = model
            p.half.return_value = frame()
            place.ready(p, "清空前")
            self.assertEqual(p.half.call_count, 3)
            p.tap.assert_not_called()

    @patch("time.sleep")
    def test_model_cannot_replace_layout_or_cancel_guard(self, _):
        p = Mock()
        p.menu_model = self.detector(.99, .01)
        im = frame()
        im.paste((0, 0, 0), (1180, 500, 1400, 600))
        p.half.return_value = im
        with self.assertRaisesRegex(pad.Unsafe, "E1"):
            place.ready(p, "清空前", opened=True)
        p.menu_model.run.assert_not_called()
        p.tap.assert_not_called()

    @patch("time.sleep")
    def test_bad_model_output_stops(self, _):
        p = Mock()
        p.menu_model = self.detector(float("nan"), 0)
        p.half.return_value = frame()
        with self.assertRaisesRegex(pad.Unsafe, "E12"):
            place.ready(p, "清空前")
        p.tap.assert_not_called()

    def test_two_layout_states_and_offsets(self):
        for offset in (-14, 0, 14):
            for empty in (False, True):
                im = frame(empty, offset)
                self.assertEqual(pad.Base.state_of(im), "open")
                self.assertEqual(place.is_empty(im), empty)
                self.assertFalse(place.only_on(im))

    @patch("time.sleep")
    def test_covered_remove_row_stops(self, _):
        im = frame()
        im.paste((0, 0, 0), (1180, 78, 1390, 150))
        p = Mock()
        p.half.return_value = im
        with self.assertRaisesRegex(pad.Unsafe, "E2"):
            place.ready(p, "test")
        p.tap.assert_not_called()
        p.raw.assert_not_called()

    @patch("time.sleep")
    def test_two_fresh_frames_required(self, _):
        p = Mock()
        p.half.side_effect = [frame(), frame(True), frame(), frame(True), frame(True)]
        im = place.ready(p, "test")
        self.assertEqual(p.half.call_count, 5)
        place.clear_once(p, im)
        p.tap.assert_not_called()
        p.raw.assert_not_called()

    @patch("time.sleep")
    def test_unknown_confirmation_never_reclicks(self, _):
        p = Mock()
        p.half.return_value = Image.new("RGB", (1400, 920), (31, 38, 35))
        with self.assertRaisesRegex(pad.Unsafe, "E9"):
            place.clear_once(p, frame())
        p.tap.assert_called_once()
        p.raw.assert_not_called()

    @patch("time.sleep")
    def test_black_confirmation_never_reclicks(self, _):
        p = Mock()
        p.half.return_value = Image.new("RGB", (1400, 920))
        with self.assertRaisesRegex(pad.Unsafe, "E0"):
            place.clear_once(p, frame())
        p.tap.assert_called_once()
        p.raw.assert_not_called()
