import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image

from coc_vision import mobile
from coc_vision.checklist import apply_edits, ignored
from coc_vision.geometry.gridfit import AnchorTable
from coc_vision.geometry.projection import GridProjection
from coc_vision.schema import Building, Layout

BOTTLE = "elixir_storage"
OIL = "dark_elixir_storage"


class DraftTest(unittest.TestCase):
    def setUp(self):
        gaps = [dict(tx=x, ty=y, size=3, types=[BOTTLE]) for x, y in [(9, 6), (6, 9), (30, 23)]]
        meta = dict(full={BOTTLE: 4, OIL: 1}, missing={BOTTLE: 3, OIL: 1},
                    doubtful=[dict(type=BOTTLE, tx=36, ty=9, how="mirrored")], glow=gaps)
        self.layout = Layout([Building(BOTTLE, 36, 9, confidence=0.3)], [], 19, meta)
        rec = SimpleNamespace(looks=SimpleNamespace(names=[BOTTLE, OIL]), layout=self.layout,
                              projection=GridProjection.from_scale(800, 130, 14, 10),
                              table=AnchorTable(0.75, {}, {}, {}))
        ctx = patch.dict(mobile._pending, image=Image.new("RGB", (1600, 1000)), rec=rec)
        ctx.start()
        self.addCleanup(ctx.stop)

    def test_confirm_and_fill(self):
        draft = json.loads(mobile.review())
        self.assertTrue(draft["ok"], draft)
        self.assertEqual([s["state"] for s in draft["items"]], ["guess", "gap", "gap", "gap"])
        edits = [dict(op="confirm", tx=36, ty=9)] + [
            dict(op="add", type=BOTTLE, tx=p["tx"], ty=p["ty"]) for p in draft["items"][1:]]
        data = json.loads(mobile.review(json.dumps(edits)))
        self.assertEqual([s["state"] for s in data["items"]], ["done"] * 4)
        self.assertEqual(data["catalog"][0]["lack"], 0)
        self.assertEqual(json.loads(mobile.review()), draft)
        self.assertEqual(len(self.layout.buildings), 1)
        self.assertFalse(json.loads(mobile.review(json.dumps(edits + [dict(op="add", type=BOTTLE, tx=0, ty=0)])))["ok"])

    def test_replace_move_and_remove(self):
        edits = [dict(op="remove", tx=36, ty=9), dict(op="add", type=OIL, tx=35, ty=8)]
        changed = apply_edits(self.layout, edits)
        self.assertEqual([(b.type, b.tx, b.ty) for b in changed.buildings], [(OIL, 35, 8)])
        self.assertEqual(changed.meta["doubtful"], [])
        self.assertEqual(changed.meta["missing"], {BOTTLE: 4})
        self.assertFalse(apply_edits(self.layout, edits[:1]).buildings)
        ignored = apply_edits(self.layout, [dict(op="ignore", tx=9, ty=6)])
        self.assertEqual(len(ignored.meta["glow"]), 2)
        self.assertEqual(ignored.buildings, self.layout.buildings)

    def test_conflict_and_bounds(self):
        for x, y in [(36, 9), (34, 9), (-1, 0), (43, 43)]:
            result = json.loads(mobile.review(json.dumps([dict(op="add", tx=x, ty=y, type=OIL)])))
            self.assertFalse(result["ok"])
        self.assertEqual(self.layout.buildings[0].confidence, 0.3)

    def test_ignored_spot_stays_gone_even_one_tile_off(self):
        meta = apply_edits(self.layout, [dict(op="ignore", tx=9, ty=6)]).meta
        self.assertTrue(ignored(dict(tx=10, ty=7), meta))
        self.assertFalse(ignored(dict(tx=12, ty=6), meta))
        self.assertFalse(ignored(dict(tx=9, ty=6), self.layout.meta))

    def test_review_changes_nothing(self):
        before = json.dumps(self.layout.meta, sort_keys=True)
        mobile.review(json.dumps([dict(op="remove", tx=36, ty=9), dict(op="ignore", tx=9, ty=6)]))
        self.assertEqual(json.dumps(self.layout.meta, sort_keys=True), before)
        self.assertEqual(len(self.layout.buildings), 1)

    def test_no_result_yet(self):
        mobile._pending.pop("rec")
        self.assertEqual(json.loads(mobile.review())["error"], "还没有识别结果")

    def test_says_how_many_walls_a_new_building_covers(self):
        self.layout.walls[:] = [(20, 20), (21, 20), (40, 40)]
        placed = lambda x, y: next(i for i in json.loads(mobile.review(json.dumps([dict(op="add", type=OIL, tx=x, ty=y)])))["items"]
                                   if (i["tx"], i["ty"]) == (x, y))
        self.assertEqual(placed(19, 19)["walls"], 2)
        self.assertEqual(placed(25, 25)["walls"], 0)
