"""python -I dogs/tools/contact.py -> dogs/work/previews/contact.jpg: per dog, face crops at REST, E, O, AI taken from the
real MP4 frames (first preview of each dog), so what you see is what the video shows."""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

DOGS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).parent))
from say_preview import H, W, XF, load  # noqa: E402

SHAPES = ["REST", "E", "O", "AI"]


def frame(mp4, t, tmp):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{t:.3f}", "-i", str(mp4), "-frames:v", "1", str(tmp)], check=True)
    return Image.open(tmp).convert("RGB")


def main(ids=("swag_sniffer", "dog_02"), n=1):
    rows = []
    for ident in ids:
        cfg, body, _ = load(ident)
        bh, bw = body.shape[:2]
        mp4 = DOGS / "work/previews" / f"{ident}_{n}.mp4"
        tl = json.loads(mp4.with_suffix(".json").read_text())["timeline"]
        s = min(640 / bw, 1060 / bh)
        dw, dh = round(bw * s), round(bh * s)
        x0, y0 = (W - dw) // 2, H - 90 - dh
        eye_top = cfg["eye_norm"]["left"][1] * bh
        mouth_bot = (cfg["mouth_norm"][1] + cfg["mouth_norm"][3]) * bh
        cy = y0 + (eye_top + mouth_bot) / 2 * s
        half = ((mouth_bot - eye_top) / 2 + 40) * s
        cx = x0 + (cfg["mouth_norm"][0] + cfg["mouth_norm"][2] / 2) * bw * s
        box = tuple(int(v) for v in (cx - half, cy - half, cx + half, cy + half))
        cells = []
        for v in SHAPES:
            if v == "REST":
                t = 0.1
            else:  # middle of the longest event of that viseme, so the crossfade has settled
                ev = max((e for e in tl if e["viseme"] == v), key=lambda e: e["end_ms"] - e["start_ms"])
                t = max(ev["start_ms"] / 1000 + XF, ev["end_ms"] / 1000 - .005)  # shape fully settled (crossfade done), just before the event ends
            im = frame(mp4, t, DOGS / "work/scratch/_f.png").crop(box).resize((360, 360))
            ImageDraw.Draw(im).text((8, 6), f"{ident} {v}", fill=(255, 255, 0))
            cells.append(im)
        rows.append(np.hstack([np.array(c) for c in cells]))
    out = DOGS / "work/previews/contact.jpg"
    Image.fromarray(np.vstack(rows)).save(out, quality=92)
    print(out)


if __name__ == "__main__":
    main()
