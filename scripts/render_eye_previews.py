#!/usr/bin/env python3
"""Offline eye-emotion preview exporter mirroring StudioFaceRig / SourceFaceRig.

Reads animation-kit/<Cid>/rig.json + body.png and exports eye-only static rendered
previews <kit>/emotions/<emotion>.png for 11 emotions. Reads source without changing it.

Shader math mirrored from UnityProject/Assets/StudioFaceRig.cs EyeEmotionPose and
Resources/SourceFaceRig.shader (horizontalWeight / remapVertical / closeEye), with
_Blink=0, _Level=0, _Proximity=0 (nearFace/openJaw are identity). Works in numpy
float32 normalized pixel centers, top-left coordinates, sampling
x=u*W-0.5, y=v*H-0.5 with Unity clamp-to-edge bilinear. Never draws new anatomy.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

EMOTIONS = [
    ("anger", (0.74, 0.74, 0.25, -0.25)),
    ("sadness", (0.72, 0.72, -0.28, 0.28)),
    ("boredom", (0.45, 0.45, 0.0, 0.0)),
    ("confusion", (1.05, 0.58, -0.12, 0.0)),
    ("fear", (1.18, 1.18, -0.08, 0.08)),
    ("surprise", (1.3, 1.3, 0.0, 0.0)),
    ("laugh", (0.22, 0.22, -0.08, 0.08)),
    ("disgust", (0.55, 0.78, 0.12, -0.12)),
    ("smug", (0.62, 0.72, 0.0, 0.0)),
    ("idle", (1.0, 1.0, 0.0, 0.0)),
    ("listen", (1.0, 1.0, 0.0, 0.0)),
]

UNIFORMS = {"_Blink": 0.0, "_Level": 0.0, "_Proximity": 0.0, "_Deformation": 0.0}
NOTE = "offline preview of Unity source-pixel deformation; not new authored eye art"
EPS = 1e-4


def smoothstep(x, e0, e1):
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def horizontal_weight(x, eye):
    ex, ey, ew, eh = eye
    center = ex + ew * 0.5
    dist = np.abs(x - center) / max(ew * 0.85, EPS)
    return 1.0 - smoothstep(dist, 0.35, 1.0)


def remap_vertical(y, region, scale):
    ey, eh = float(region[1]), float(region[3])
    center = ey + eh * 0.5
    support_lo = max(0.0, ey - eh * 2.0)
    support_hi = min(1.0, ey + eh * 3.0)
    lo = np.maximum(support_lo + EPS, center - eh * scale * 0.5)
    hi = np.minimum(support_hi - EPS, center + eh * scale * 0.5)
    out = y.copy()
    mid = (y > support_lo) & (y < support_hi)
    a = mid & (y < lo)
    if np.any(a):
        t = (y[a] - support_lo) / np.maximum(lo[a] - support_lo, EPS)
        out[a] = support_lo + (ey - support_lo) * t
    b = mid & (y >= lo) & (y <= hi)
    if np.any(b):
        t = (y[b] - lo[b]) / np.maximum(hi[b] - lo[b], EPS)
        out[b] = ey + eh * t
    c = mid & (y > hi)
    if np.any(c):
        t = (y[c] - hi[c]) / np.maximum(support_hi - hi[c], EPS)
        out[c] = (ey + eh) + (support_hi - (ey + eh)) * t
    return out


def close_eye(p, eye, openness, tilt):
    ex, ey, ew, eh = float(eye[0]), float(eye[1]), float(eye[2]), float(eye[3])
    if ew <= 0 or eh <= 0:
        return p
    weight = horizontal_weight(p[0], eye)
    scale = np.maximum(0.08, (1.0 + (openness - 1.0) * weight))
    p = (p[0], remap_vertical(p[1], eye, scale))
    inside_y = 1.0 - smoothstep(np.abs(p[1] - ey - eh * 0.5), eh * 0.65, eh * 1.8)
    p = (p[0], p[1] + tilt * (p[0] - ex - ew * 0.5) / max(ew, EPS) * eh * weight * inside_y)
    return p


def bilinear_sample(img, x, y):
    """Sample float32 HxWxC image [0,1] at pixel centers x=u*W-0.5, y=v*H-0.5."""
    H, W = img.shape[:2]
    x = np.clip(x, 0, W - 1)
    y = np.clip(y, 0, H - 1)
    x0 = np.floor(x).astype(np.int32)
    y0 = np.floor(y).astype(np.int32)
    x0 = np.clip(x0, 0, W - 1)
    y0 = np.clip(y0, 0, H - 1)
    x1 = np.clip(x0 + 1, 0, W - 1)
    y1 = np.clip(y0 + 1, 0, H - 1)
    wx = (x - x0).astype(np.float32)[..., None]
    wy = (y - y0).astype(np.float32)[..., None]
    Ia = img[y0, x0]
    Ib = img[y1, x0]
    Ic = img[y0, x1]
    Id = img[y1, x1]
    top = Ia * (1.0 - wx) + Ic * wx
    bottom = Ib * (1.0 - wx) + Id * wx
    return top * (1.0 - wy) + bottom * wy


def render_emotion(body, rig, pose):
    H, W = body.shape[:2]
    u = (np.arange(W, dtype=np.float32) + 0.5) / W
    v = (np.arange(H, dtype=np.float32) + 0.5) / H
    U, V = np.meshgrid(u, v)  # (H, W), top-left origin
    open_l, open_r, tilt_l, tilt_r = pose
    left_eye = rig["left_eye"]
    right_eye = rig["right_eye"]
    # Mirror shader: closeEye(closeEye(openJaw(p), Left), Right) -> Left first, then Right.
    p = close_eye((U, V), left_eye, open_l, tilt_l)
    p = close_eye(p, right_eye, open_r, tilt_r)
    x = p[0] * W - 0.5
    y = p[1] * H - 0.5
    out = bilinear_sample(body, x, y)
    assert np.all(np.isfinite(out)), "non-finite remapping"
    return np.clip(out, 0.0, 1.0)


def make_contact_sheet(kit, cid, emotion_paths, out_path):
    cell = 240
    pad = 10
    cols, rows = 4, 3
    sheet = Image.new("RGB", (cols * cell, rows * cell), (255, 255, 255))
    draw = ImageDraw.Draw(sheet)
    tile = 20
    for yy in range(0, rows * cell, tile):
        for xx in range(0, cols * cell, tile):
            if ((xx // tile) + (yy // tile)) % 2 == 0:
                draw.rectangle([xx, yy, xx + tile, yy + tile], fill=(220, 220, 220))
    font = ImageFont.load_default()
    for idx, (emotion, path) in enumerate(emotion_paths):
        r, c = divmod(idx, cols)
        bx, by = c * cell, r * cell
        with Image.open(path) as im:
            im = im.convert("RGBA")
            maxw = maxh = cell - 2 * pad
            scale = min(maxw / im.width, maxh / im.height)
            nw, nh = max(1, int(im.width * scale)), max(1, int(im.height * scale))
            im = im.resize((nw, nh), Image.LANCZOS)
            cell_img = sheet.crop((bx, by, bx + cell, by + cell)).convert("RGBA")
            cell_img.alpha_composite(im, ((cell - nw) // 2, (cell - nh) // 2))
            sheet.paste(cell_img.convert("RGB"), (bx, by))
        label = emotion
        tb = draw.textbbox((0, 0), label, font=font)
        tw, th = tb[2] - tb[0], tb[3] - tb[1]
        lx = bx + (cell - tw) // 2
        ly = by + cell - pad - th
        draw.rectangle([lx - 4, ly - 2, lx + tw + 4, ly + th + 2], fill=(40, 40, 40))
        draw.text((lx, ly), label, font=font, fill=(255, 255, 255))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, "JPEG", quality=90)


def process_kit(kit_dir, cid):
    rig_path = kit_dir / "rig.json"
    body_path = kit_dir / "body.png"
    if not rig_path.exists() or not body_path.exists():
        print(f"[skip] {cid}: missing rig.json or body.png in {kit_dir}")
        return 0, []
    rig = json.loads(rig_path.read_text(encoding="utf-8"))
    rig_block = rig.get("rig", {})
    if rig_block.get("eye_frames"):
        print(f"[skip] {cid}: authored eye_frames present; not faking previews")
        return 0, []
    with Image.open(body_path) as im:
        im = im.convert("RGBA")
        body = np.asarray(im, dtype=np.float32) / 255.0
    body_sha = hashlib.sha256(body_path.read_bytes()).hexdigest()
    emotions_dir = kit_dir / "emotions"
    emotions_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for emotion, pose in EMOTIONS:
        out_path = emotions_dir / f"{emotion}.png"
        if emotion in ("idle", "listen"):
            # Exact original body bytes to avoid resampling drift (identity pose).
            shutil.copyfile(body_path, out_path)
        else:
            out = render_emotion(body, rig_block, pose)
            img = Image.fromarray((np.clip(np.round(out * 255), 0, 255).astype(np.uint8)), "RGBA")
            img.save(out_path, "PNG")
        written.append((emotion, out_path))
    manifest = {
        "kit": cid,
        "emotions": [
            {
                "emotion": e,
                "pose": list(p),
                "rendered": e not in ("idle", "listen"),
                "note": "exact body copy (identity pose)" if e in ("idle", "listen") else None,
            }
            for e, p in EMOTIONS
        ],
        "source_body_sha256": body_sha,
        "uniforms": UNIFORMS,
        "note": NOTE,
    }
    (emotions_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    # Optional inspection contact sheet.
    sheet_dir = kit_dir / "inspection"
    sheet_dir.mkdir(parents=True, exist_ok=True)
    make_contact_sheet(kit_dir, cid, written, sheet_dir / f"eyes-{cid}.jpg")
    print(f"[ok] {cid}: {len(written)} emotions -> {emotions_dir}")
    return len(written), written


def main():
    ap = argparse.ArgumentParser(description="Render eye-emotion preview statics.")
    ap.add_argument("--work", default="production/voice-intake-20261117")
    ap.add_argument("--id", action="append", default=[], help="Canonical id to process (repeatable)")
    args = ap.parse_args()
    script = Path(__file__).resolve()
    repo_root = script.parents[1]
    work = Path(args.work)
    if not work.is_absolute():
        work = repo_root / work
    kit_dir = work / "animation-kit"
    if not kit_dir.exists():
        print(f"[error] animation-kit dir not found: {kit_dir}")
        return 1
    ids = args.id or sorted(d.name for d in kit_dir.iterdir() if d.is_dir())
    total = 0
    for cid in ids:
        process_kit(kit_dir / cid, cid)
        total += 1
    print(f"[done] processed {total} kit(s) under {work}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
