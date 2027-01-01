"""python -m unittest discover -s autoplace"""
import unittest
from unittest.mock import Mock, patch

from quick import Again, Quick, tray


@patch('quick.time.sleep')
class BatchInventoryTest(unittest.TestCase):
    def setUp(self):
        self.s = Mock(at_start=True, tired=False, unsure=()); self.s.p.hit.return_value = False; self.s.one_face.side_effect = lambda row: row
        self.who = [(72, {'type': 'mortar'}), (216, {'type': 'cannon'})]; x = [tray.FIRST + i * tray.PITCH for i in range(9)]
        self.good = [(x[0], 1, 'mortar', 1)] + [(x[i], i + 2, 'tower', 1) for i in range(1, 9)]; self.lost = [(x[0], -1, '?', 1)] + self.good[1:]; self.over = [(x[0], 1, 'mortar', 2)] + self.good[1:]
    def verify(self, row, *more, expect=None):
        self.s.still.side_effect = more or None; return Quick.verify_batch(self.s, row, expect or {1: 1, 2: 0}, self.who)
    def test_right(self, sleep): self.assertIs(self.verify(self.good), self.good); self.s.still.assert_not_called()
    def test_last_type_only(self, sleep): row = [*self.good[:-1], (self.good[-1][0], 2, 'cannon', 1)]; self.assertIs(self.verify(row), row); self.s.still.assert_not_called()
    def test_missing_slot_recovers(self, sleep): self.assertIs(self.verify(self.lost, [], self.good), self.good)
    def test_missing_slot_stays(self, sleep):
        with self.assertRaisesRegex(Again, '1 格一直没认出来'): self.verify(self.lost, self.lost, self.lost)
        self.assertEqual(self.s.still.call_count, 2)
    def test_wrong_count_at_once(self, sleep):
        with self.assertRaisesRegex(Again, 'mortar'): self.verify(self.over, self.good)
        self.s.still.assert_not_called()
    def test_wrong_count_later(self, sleep):
        with self.assertRaisesRegex(Again, 'mortar'): self.verify(self.lost, self.over, self.good)
    def test_other_slot_unread(self, sleep):
        blank = [*self.good[:4], (self.good[4][0], -1, '?', 1), *self.good[5:]]; hole = [*self.good[:4], *self.good[5:]]
        for bad in (blank, hole):
            with self.assertRaises(Again): self.verify(self.lost, bad, bad)
    def test_touched(self, sleep): self.s.p.hit.return_value = True; self.assertIs(self.verify(self.over), self.over); self.s.still.assert_not_called()
    def test_last_attempt_marks_batch_uncertain(self, sleep): self.s.tired = True; self.verify(self.over); self.assertEqual(self.s.unsure, ['mortar', 'cannon'])


if __name__ == '__main__': unittest.main()
