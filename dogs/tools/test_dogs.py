"""python -I -m unittest dogs/tools/test_dogs.py  (run after mouths.py)"""
import json
import hashlib
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

D = Path(__file__).resolve().parents[1]
IDS = ["swag_sniffer", "dog_02"]
V8 = {"AI", "E", "O", "MBP", "FV", "L", "TH", "REST"}


def sprites(i):
    lay = json.loads((D / "work/sheets" / f"{i}.layout.json").read_text())
    sh = Image.open(D / "work/sheets" / f"{i}.png").convert("RGBA")
    return lay, {v: sh.crop((x, y, x + w, y + h)) for v, (x, y, w, h) in lay["sprites"].items()}, sh


class Dogs(unittest.TestCase):
    def test_sheets_and_8_visemes(self):
        for i in IDS:
            lay, spr, sh = sprites(i)
            self.assertEqual(set(spr), V8)
            bw = lay["body_box_px"][2]
            for v, (x, y, w, h) in lay["sprites"].items():
                self.assertGreaterEqual(x, bw + 60, "clear gap between body and sprites")
                self.assertEqual(np.array(spr[v])[..., 3].min(), 0, "needs a transparent pixel")

    def test_sprite_hashes_differ_between_dogs(self):
        h = {i: {hashlib.sha256(s.tobytes()).hexdigest() for s in sprites(i)[1].values()} for i in IDS}
        self.assertFalse(h[IDS[0]] & h[IDS[1]])

    def test_face_json_rects_inside_unit_square(self):
        for i in IDS:
            c = json.loads((D / "config" / f"{i}.face.json").read_text())
            for r in [c["mouth_norm"], *c["eye_norm"].values()]:
                self.assertTrue(all(0 <= v <= 1 for v in r) and r[0] + r[2] <= 1 and r[1] + r[3] <= 1, (i, r))
            self.assertTrue(0 <= c["jaw_gain"] <= 2)

    def test_rest_is_neutral_crop(self):
        for i in IDS:
            lay, spr, sh = sprites(i)
            c = json.loads((D / "config" / f"{i}.face.json").read_text())
            bw, bh = lay["body_box_px"][2:]
            x, y, w, h = [round(a * b) for a, b in zip(c["mouth_norm"], (bw, bh, bw, bh))]
            neutral = np.array(sh.crop((x, y, x + w, y + h)))[..., :3].astype(int)
            rest = np.array(spr["REST"])
            inner = (rest[..., 3] > 0)[2:-2, 2:-2]
            diff = np.abs(rest[..., :3].astype(int) - neutral)[2:-2, 2:-2].max(-1)
            self.assertLessEqual(diff[inner].max(), 1, i)
            self.assertTrue((np.array(spr["MBP"]) == rest).all())


if __name__ == "__main__":
    unittest.main()
