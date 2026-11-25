"""Cut a dog out of an uploaded photo into a padded transparent PNG (rembg, local CPU).

Usage: python -I dogs/tools/cutout.py 7465 7553 ...   -> dogs/work/cutouts/<label>.png + preview sheet
"""
import sys
from pathlib import Path
import numpy as np
from PIL import Image, ImageOps
from rembg import new_session, remove
from scipy import ndimage

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "work/cutouts"
MODEL = "isnet-general-use"  # Apache-2.0 weights; ponytail: swap to birefnet if fur edges disappoint


def cut(label, session):
    im = ImageOps.exif_transpose(Image.open(ROOT / f"source-private/originals/{label}.jpg")).convert("RGB")
    rgba = remove(im, session=session, post_process_mask=True)
    a = np.array(rgba)
    lab, n = ndimage.label(a[..., 3] > 32)
    if n > 1:  # keep the dog, drop stray blobs (other dog, furniture)
        keep = 1 + int(np.argmax(ndimage.sum(np.ones_like(lab), lab, range(1, n + 1))))
        a[..., 3] = np.where(lab == keep, a[..., 3], 0)
    a[..., 3] = np.maximum(a[..., 3], ndimage.binary_fill_holes(a[..., 3] > 128) * 255)  # eye highlights must not punch holes
    ys, xs = np.nonzero(a[..., 3] > 8)
    hit_bottom = ys.max() >= a.shape[0] - 3
    a = a[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    if hit_bottom:  # photo cuts the dog off: fade out instead of a hard straight edge
        n = max(8, a.shape[0] // 8)
        a[-n:, :, 3] = (a[-n:, :, 3] * np.linspace(1, 0, n)[:, None]).astype(np.uint8)
    pad = max(8, int(0.04 * max(a.shape[:2])))  # Bestiary rejects edge contact
    out = Image.fromarray(np.pad(a, ((pad, pad), (pad, pad), (0, 0))))
    OUT.mkdir(parents=True, exist_ok=True)
    out.save(OUT / f"{label}.png")
    return out


def main(labels):
    session = new_session(MODEL)
    cuts = [cut(l, session) for l in labels]
    h = 420
    tiles = [c.resize((int(c.width * h / c.height), h)) for c in cuts]
    sheet = Image.new("RGBA", (sum(t.width for t in tiles) + 10 * len(tiles), h), (90, 90, 90, 255))
    x = 0
    for t in tiles:
        sheet.alpha_composite(t, (x, 0)); x += t.width + 10
    sheet.convert("RGB").save(OUT / "preview.jpg", quality=85)
    print("cut:", labels)


if __name__ == "__main__":
    main(sys.argv[1:])
