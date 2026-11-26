"""python -I dogs/tools/test_say_loop.py  -- checks for say_loop (tracking, REST == source, AI differs). ~40 s."""
import sys
import unittest
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import say_loop as sl  # noqa: E402

JOBS = [("dog_02", "C:/dogs-work/loops/corgi/navy_jacket.mp4", "C:/dogs-work/talk/dog_02_1.mp4"),
        ("swag_sniffer", "C:/dogs-work/loops/basset/trucker_cap.mp4", "C:/dogs-work/talk/swag_sniffer_1.mp4")]
MAX_STEP_PX = 3.0  # landmark jump allowed between consecutive loop frames (head barely moves)


class SayLoop(unittest.TestCase):
    def test_loops(self):
        for ident, loop, clip in JOBS:
            with self.subTest(ident):
                cfg, face = sl.load_cfg(ident, loop)  # config exists for the loop
                frames = sl.read_frames(loop)
                W = sl.track(frames, cfg)
                for name, pt in cfg["landmarks"].items():
                    q = np.array([W[i] @ np.array([*pt, 1]) for i in range(len(W))])
                    step = np.linalg.norm(np.diff(np.vstack([q, q[:1]]), axis=0), axis=1).max()  # incl. loop seam
                    self.assertLess(step, MAX_STEP_PX, f"{name} jumps {step:.1f}px")
                    self.assertLess(np.linalg.norm(q - np.array(pt), axis=1).max(), 40, f"{name} drifts")
                pg, Mb, _ = sl.build_patches(frames, cfg, face)
                gen, gaps, g = pg
                x0, y0, x1, y1 = cfg["roi"]
                ref = frames[cfg["ref_frame"]][y0:y1, x0:x1].astype(np.float32)
                diff = (np.abs(gen(gaps["AI"]) - ref).mean(2) * Mb).sum() / Mb.sum()
                self.assertGreater(diff, 5, "AI patch should differ from REST")
                # silence/REST: no patch at all -> untouched source pixels
                tl = [{"start_ms": 0, "end_ms": 5000, "viseme": "REST"}]
                self.assertIsNone(sl.frame_patch(pg, Mb, 1.0, tl))
                if Path(clip).exists():  # rendered clip's lead-in frames (before speech) == source loop frames (H.264 tolerance)
                    out = sl.read_frames(clip)
                    for k in (0, 3, 6):
                        self.assertLess(np.abs(out[k].astype(np.float32) - frames[k % len(frames)]).mean(), 4.0)


if __name__ == "__main__":
    unittest.main()
