"""python -I dogs/tools/test_anchor_lines.py -- checks dogs/manifests/anchors.json against the contract (anchor-contract.md):
schema, files exist, durations within bounds (and match the file), every roster caller has >= 1 intro per dog, no template repeats."""
import json
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import render_anchor_lines as r  # noqa: E402

M = json.loads((r.ROOT / "dogs/manifests/anchors.json").read_text(encoding="utf-8"))
MEDIA = Path(M["media_root"])
INTRO, OUTRO = (3.5, 8.0), (1.8, 4.0)  # intro 4-8 s / outro 2-4 s targets, small rounding slack on the low side


def ffprobe(p, entries):
    return subprocess.run(["ffprobe", "-v", "error", "-show_entries", entries, "-of", "csv=p=0", str(p)], capture_output=True, text=True).stdout.split()


class Anchors(unittest.TestCase):
    def test_schema(self):
        self.assertEqual(M["schema"], "bestiary.anchors.v1")
        self.assertEqual(set(M["anchors"]), {"swag_sniffer", "cortisol_corgi"})
        for k, a in M["anchors"].items():
            for f in ("display_name", "technical_id", "voice", "pip_loop", "intros", "outros"):
                self.assertIn(f, a, k)
            self.assertIn("_generic", a["intros"], k)
            self.assertTrue(a["outros"], k)

    def test_files_and_durations(self):
        for k, a in M["anchors"].items():
            pip = MEDIA / a["pip_loop"]
            self.assertTrue(pip.is_file(), pip)
            self.assertEqual(ffprobe(pip, "stream=width,height")[0], "854,480")
            self.assertFalse(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=codec_name", "-of", "csv=p=0", str(pip)],
                                            capture_output=True, text=True).stdout.strip(), "pip must be silent")
            clips = [(c, INTRO) for v in a["intros"].values() for c in v] + [(c, OUTRO) for c in a["outros"]]
            for c, (lo, hi) in clips:
                self.assertFalse(Path(c["file"]).is_absolute())
                p = MEDIA / c["file"]
                self.assertTrue(p.is_file(), p)
                self.assertTrue(lo <= c["duration_s"] <= hi, f"{k} {c['file']} {c['duration_s']}s")
                self.assertTrue(c["caption"].strip())
            for c, _ in clips[:2] + clips[-2:]:  # spot-check real media format
                rows = ffprobe(MEDIA / c["file"], "stream=codec_name,width,height,r_frame_rate")
                self.assertEqual(rows[0], "h264,1280,720,30/1")
                self.assertTrue(rows[1].startswith("aac"))
                self.assertAlmostEqual(float(ffprobe(MEDIA / c["file"], "format=duration")[0]), c["duration_s"], delta=.05)

    def test_roster_coverage(self):
        callers, _ = r.roster()
        for k, a in M["anchors"].items():
            for cid in callers:
                self.assertGreaterEqual(len(a["intros"].get(cid, [])), 1, f"{k} {cid}")

    def test_no_repeats(self):
        lines = json.loads((r.ROOT / "dogs/config/anchor_lines.json").read_text(encoding="utf-8"))["anchors"]
        for k, L in lines.items():
            pool = L["intros"] + L["generic_intros"] + L["outros"]
            self.assertEqual(len(pool), len(set(pool)), k)
            for cid, v in M["anchors"][k]["intros"].items():
                caps = [c["caption"] for c in v]
                self.assertEqual(len(caps), len(set(caps)), f"{k} {cid}")


if __name__ == "__main__":
    unittest.main()
