"""python -I -m unittest dogs/tools/test_dogs.py  (run after mouths.py; v3 real-pixel sheets with jaw travel)"""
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


def cfg(i):
    return json.loads((D / "config" / f"{i}.face.json").read_text())


def body_crop(i, lay, sh):
    c = cfg(i)
    bw, bh = lay["body_box_px"][2:]
    x, y, w, h = [round(a * b) for a, b in zip(c["mouth_norm"], (bw, bh, bw, bh))]
    return np.array(sh.crop((x, y, x + w, y + h))).astype(float)


class Dogs(unittest.TestCase):
    def test_v3_config(self):
        for i in IDS:
            c = cfg(i)
            self.assertEqual(c["version"], 3)
            self.assertEqual(set(c["frames"]), V8)
            self.assertEqual(set(c["viseme_info"]), V8)

    def test_jaw_travel(self):
        """AI opens widest, REST/MBP closed, E/L/O in between; AI gap is a big fraction of eye separation."""
        for i in IDS:
            info = cfg(i)["viseme_info"]
            g = {v: info[v]["gap_sep"] for v in V8}
            self.assertEqual((g["REST"], g["MBP"]), (0, 0))
            self.assertEqual(max(g, key=g.get), "AI")
            for v in ("E", "L", "O"):
                self.assertTrue(0.2 * g["AI"] < g[v] < g["AI"], (i, v, g))
            self.assertGreaterEqual(g["AI"], 0.4, i)  # v2 AI was ~0.25 (corgi) / ~0.10 (hound); target >= 2.5x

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
        for i in IDS:  # real frames really differ: at least 5 distinct sprites per dog
            self.assertGreaterEqual(len(h[i]), 5, i)

    def test_face_json_rects_inside_unit_square(self):
        for i in IDS:
            c = cfg(i)
            for r in [c["mouth_norm"], *c["eye_norm"].values()]:
                self.assertTrue(all(0 <= v <= 1 for v in r) and r[0] + r[2] <= 1 and r[1] + r[3] <= 1, (i, r))
            self.assertTrue(0 <= c["jaw_gain"] <= 2)

    def test_rest_is_body_crop(self):
        for i in IDS:
            lay, spr, sh = sprites(i)
            bc = body_crop(i, lay, sh)
            neutral = bc[..., :3]
            rest = np.array(spr["REST"])
            inner = ((rest[..., 3] > 0) & (bc[..., 3] > 250))[2:-2, 2:-2]  # only where the body cutout is opaque
            diff = np.abs(rest[..., :3].astype(float) - neutral)[2:-2, 2:-2].max(-1)
            self.assertLessEqual(diff[inner].max(), 3, i)  # REST frame IS the body frame
            self.assertTrue((np.array(spr["MBP"]) == rest).all())

    def test_upper_face_locked(self):
        """sprite composited over the body must leave the top rows (nose/muzzle level) ~ the body pixels."""
        for i in IDS:
            lay, spr, sh = sprites(i)
            neutral = body_crop(i, lay, sh)[..., :3]
            top = max(4, neutral.shape[0] // 16)  # the feather ramp has barely started here
            for v, s in spr.items():
                a = np.array(s).astype(float)
                comp = neutral * (1 - a[..., 3:4] / 255) + a[..., :3] * a[..., 3:4] / 255
                d = np.abs(comp - neutral)[:top].mean()
                self.assertLess(d, 6, (i, v, d))
            # and the shapes really change the mouth (lower part differs from REST)
            lows = [np.abs(np.array(spr[v]).astype(float)[..., :3] - np.array(spr["REST"]).astype(float)[..., :3])[-neutral.shape[0] // 2:].mean() for v in ("E", "O", "AI")]
            self.assertTrue(all(x > 8 for x in lows), (i, lows))


if __name__ == "__main__":
    unittest.main()
