"""Build per-identity SOURCE SHEET: body cutout + 8 viseme mouth sprites (jaw-hinge warp of the dog's own muzzle).
Usage: python -I dogs/tools/mouths.py swag_sniffer dog_02
Sheet: dogs/work/sheets/<id>.png ; layout json: dogs/work/sheets/<id>.layout.json ; face json gets *_norm fields."""
import json
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

DOGS = Path(__file__).resolve().parents[1]
OPEN = {"REST": 0, "MBP": 0, "FV": .15, "TH": .25, "E": .35, "L": .4, "O": .6, "AI": .85}
LENS_W = {"FV": 1.0, "TH": .9, "E": 1.0, "L": .8, "O": .55, "AI": .85}
TONGUE = {"TH": .35, "E": .32, "L": .5, "O": .38, "AI": .42}
TEETH = {"FV", "TH"}
ORDER = ["AI", "E", "O", "MBP", "FV", "L", "TH", "REST"]
PAD, GAP = 8, 120


def sstep(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def body_box(arr):
    ys, xs = np.nonzero(arr[..., 3] > 0)
    return (max(0, xs.min() - PAD), max(0, ys.min() - PAD), min(arr.shape[1], xs.max() + 1 + PAD), min(arr.shape[0], ys.max() + 1 + PAD))


def make_sprite(crop, cfg, viseme):
    """crop: float32 HxWx4 (0..255) of the neutral mouth rect -> same-size RGBA uint8."""
    h, w = crop.shape[:2]
    op = cfg["max_open_px"] * OPEN[viseme]
    Y, X = np.mgrid[0:h, 0:w].astype(np.float32)
    lc = (cfg["lens"][0] + cfg["lens"][1]) / 2
    lhw = (cfg["lens"][1] - cfg["lens"][0]) / 2 * LENS_W.get(viseme, 1)
    hy = cfg["hinge_y"] + cfg["slope"] * (X - w / 2) + cfg.get("curve", 0) * np.clip((X - lc) / lhw, -1.2, 1.2) ** 2
    Yr = Y - hy
    L = np.clip(1 - np.abs((X - lc) / lhw) ** 2.2, 0, 1)
    sg = cfg["side_gain"]
    taper = sstep(0, w * .15, X) * sstep(0, w * .15, w - 1 - X)
    Dx = op * (sg + (1 - sg) * L) * taper * (1 + cfg["rot"] * (X - w / 2) / w)
    below = h - cfg["hinge_y"]
    D = Dx * (1 - sstep(below * .35, below - 1, Yr))
    s = np.where(Yr >= 0, Yr - D, Yr)
    gap = (s < 0) & (Yr >= 0)
    sy = np.clip(hy + np.where(Yr >= 0, np.maximum(s, 0), s), 0, h - 1).astype(np.float32)
    out = cv2.remap(crop, X, sy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    if op > 0.5:
        Dl = op * L ** .8
        cav = gap * sstep(0, 1.5, Dl - Yr)
        t = np.clip(Yr / np.maximum(Dl, 1), 0, 1)
        top, bot = np.array([22, 5, 9], np.float32), np.array([118, 24, 34], np.float32)
        col = top + (bot - top) * (t[..., None] ** .8)
        if viseme in TONGUE:
            e = (((X - lc) / (.62 * lhw)) ** 2 + ((1 - t) / TONGUE[viseme]) ** 2) ** .5
            tm = cav * (1 - sstep(.85, 1.0, e))
            tc = np.array([196, 92, 108], np.float32) * (.72 + .28 * L[..., None])
            col = col * (1 - tm[..., None]) + tc * tm[..., None]
        if viseme in TEETH:
            u = (X - lc) / lhw
            th = cfg["teeth_px"] * (1 + 0)
            canine = sum(np.exp(-((u - c) * lhw / 5) ** 2) for c in (-.5, .5)) * 4
            tm = ((Yr >= 0) & (Yr < th + canine) & (np.abs(u) < .8)).astype(np.float32) * cav
            col = col * (1 - tm[..., None]) + np.array([236, 230, 212], np.float32) * tm[..., None]
        edge = cav * np.exp(-(np.abs(s) / 1.5) ** 2) * 0.5  # dark outline where jaw top meets cavity
        col = col * (1 - edge[..., None])
        out[..., :3] = out[..., :3] * (1 - cav[..., None]) + col * cav[..., None]
        out[..., 3] = np.maximum(out[..., 3], cav * 255)
    # feathered edges; alpha floor 2 inside so all sprites share the same trim bbox
    f = sstep(0, 10, X) * sstep(0, 10, w - 1 - X) * sstep(0, 4, Y) * sstep(0, 14, h - 1 - Y)
    a = np.maximum(out[..., 3] * f, 2)
    a[[0, -1], :] = 0
    a[:, [0, -1]] = 0
    out[..., 3] = a
    return np.clip(out, 0, 255).astype(np.uint8)


def build(identity):
    cfg = json.loads((DOGS / "config" / f"{identity}.face.json").read_text(encoding="utf-8"))
    body = np.array(Image.open(DOGS / cfg["cutout"]).convert("RGBA"))
    l, t, r, b = map(int, body_box(body))
    mx, my, mw, mh = cfg["mouth_px"]
    crop = body[my:my + mh, mx:mx + mw].astype(np.float32)
    sprites = {v: make_sprite(crop.copy(), cfg, v) for v in ORDER}
    bw, bh = r - l, b - t
    sheet = Image.new("RGBA", (bw + GAP + mw + PAD, max(bh, len(ORDER) * (mh + 30) + PAD)), (0, 0, 0, 0))
    sheet.paste(Image.fromarray(body[t:b, l:r]), (0, 0))
    layout = {}
    for i, v in enumerate(ORDER):
        pos = (bw + GAP, PAD + i * (mh + 30))
        sheet.paste(Image.fromarray(sprites[v]), pos)
        layout[v] = [pos[0], pos[1], mw, mh]
    out = DOGS / "work" / "sheets"
    out.mkdir(parents=True, exist_ok=True)
    sheet.save(out / f"{identity}.png")
    (out / f"{identity}.layout.json").write_text(json.dumps({"sheet_size": sheet.size, "body_box_px": [0, 0, bw, bh], "sprites": layout}, indent=1))
    # normalized rects are relative to the body derivative (= body region of the sheet)
    cfg["body_box_cutout_px"] = [l, t, r, b]
    n = lambda rc: [round((rc[0] - l) / bw, 6), round((rc[1] - t) / bh, 6), round(rc[2] / bw, 6), round(rc[3] / bh, 6)]
    cfg["mouth_norm"] = n(cfg["mouth_px"])
    cfg["eye_norm"] = {k: n(v) for k, v in cfg["eye_px"].items()}
    cfg["pivot_norm"] = [round((mx + mw / 2 - l) / bw, 6), round((my + cfg["hinge_y"] - t) / bh, 6)]
    cfg["max_open_norm"] = round(cfg["max_open_px"] / bh, 6)
    (DOGS / "config" / f"{identity}.face.json").write_text(json.dumps(cfg, indent=1), encoding="utf-8")
    return sheet.size


if __name__ == "__main__":
    for ident in sys.argv[1:] or ["swag_sniffer", "dog_02"]:
        print(ident, build(ident))
