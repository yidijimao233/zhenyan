"""Manual slot selection must not bypass the existing final position check."""
import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "autoplace"))
import audit
import phone
from fast import Fast
from quick import Quick


class ManualSlotTest(unittest.TestCase):
    def test_cancel_before_any_capture_or_gesture(self):
        bridge = Mock()
        bridge.ask.return_value = False
        with TemporaryDirectory() as folder:
            result = json.loads(phone.run(bridge, "unused", folder, 0, phone.CHINA))
        self.assertFalse(result["ok"])
        self.assertEqual(result["text"], phone.UNTOUCHED)
        bridge.ask.assert_called_once()
        self.assertEqual(bridge.ask.call_args.args[1], "就摆这里")
        self.assertEqual(len(bridge.mock_calls), 1)

    def test_same_count_but_wrong_position(self):
        target = [{"type": "gold_mine", "tx": 10, "ty": 10}]
        for mode in (Quick, Fast):
            for actual_x in (10, 11):
                with self.subTest(mode=mode.__name__, actual_x=actual_x):
                    # A single 3x3 footprint, either on target or one tile to the right.
                    ground = np.zeros((44, 44))
                    ground[actual_x:actual_x+3, 10:13] = 1
                    state = mode.__new__(mode)
                    state.base = state.seen = state.G = state.Gb = None
                    state.rings = lambda: []
                    state.p = SimpleNamespace(check=lambda: None, hit=lambda: False)
                    result = {}
                    with (patch.object(phone, "chinese", return_value="金矿"),
                          patch.object(audit, "ground", return_value=ground),
                          patch.object(audit, "hidden", return_value=False),
                          patch.object(audit, "COVER", False),
                          patch.object(audit, "walls_wrong", return_value=([], []))):
                        _, warnings = phone._check_rings(state, Mock(), target, [], [], [], [], result)
                    if actual_x == 10:
                        self.assertEqual(warnings, [])
                    else:
                        self.assertIn("建筑不在图上的位置", "".join(warnings))
                        self.assertEqual(result["最后再对"][0], [["gold_mine", "10", "10"]])
