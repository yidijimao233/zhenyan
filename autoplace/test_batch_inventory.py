"""Run from the repository root with python -m unittest discover -s autoplace."""
import unittest
from unittest.mock import Mock, patch

from quick import Again, Quick


@patch('quick.time.sleep')
class BatchInventoryTest(unittest.TestCase):
    def setUp(self):
        self.s = Mock(at_start=True, tired=False, unsure=())
        self.s.p.hit.return_value = False
        self.s.one_face.side_effect = lambda row: row
        self.who = [(72, {'type': 'mortar'}), (216, {'type': 'cannon'})]
        self.row = [(72, 1, 'mortar', 2), (216, 2, 'cannon', 1)]

    def verify(self, row):
        return Quick.verify_batch(self.s, row, {1: 1, 2: 0}, self.who)

    def test_last_type_only_keeps_fast_path(self, sleep):
        row = [(72, 1, 'mortar', 1), self.row[1]]
        self.assertIs(self.verify(row), row)
        sleep.assert_not_called()

    def test_count_recovers(self, sleep):
        fixed = [(72, 1, 'mortar', 1)]
        self.s.still.return_value = fixed
        self.assertIs(self.verify(self.row[:1]), fixed)
        self.s.still.assert_called_once()

    def test_missing_slot_recovers(self, sleep):
        row = [(i * 144, i, 'tower', 1) for i in range(3, 12)]
        fixed = [(72, 1, 'mortar', 1)] + row[1:]
        self.s.still.side_effect = [[], fixed]
        self.assertIs(self.verify(row), fixed)

    def test_missing_slot_not_reported_as_zero(self, sleep):
        row = [(i * 144, i, 'tower', 1) for i in range(3, 12)]
        self.s.still.return_value = []
        with self.assertRaisesRegex(Again, '1 个库存格未识别'):
            self.verify(row)
        self.assertEqual(self.s.still.call_count, 2)

    def test_persistent_count_mismatch(self, sleep):
        self.s.still.return_value = self.row
        with self.assertRaisesRegex(Again, 'mortar'):
            self.verify(self.row)

    def test_touch_aborts_retry(self, sleep):
        self.s.p.hit.return_value = True
        self.verify(self.row)
        self.s.still.assert_not_called()

    def test_last_attempt_marks_batch_uncertain(self, sleep):
        self.s.tired = True
        self.s.still.return_value = self.row
        self.verify(self.row)
        self.assertEqual(self.s.unsure, ['mortar', 'cannon'])

    def test_empty_stack_can_disappear(self, sleep):
        fixed = [(72, 3, 'tower', 1)]
        self.s.still.return_value = fixed
        result = Quick.verify_batch(self.s, self.row[:1], {1: 0}, self.who)
        self.assertIs(result, fixed)
