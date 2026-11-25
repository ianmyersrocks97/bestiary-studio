"""v3: build per-identity SOURCE SHEET from REAL open-mouth pixels (no painted shapes), with real jaw travel.
Usage: python -I dogs/tools/mouths.py dog_02 swag_sniffer [--debug]
Per viseme: take a real frame of the same dog, align it to the (closed-mouth) body frame on the RIGID upper face
(3-landmark init from eyes+nose, then cv2.findTransformECC masked to eyes/brow/nose bridge, jaw excluded), then JAW DROP:
the real mouth band (upper lip -> lower lip in that frame) is stretched/compressed to the viseme's target gap while the
lower lip/chin/jowls follow rigidly and fade into the chest. Optional real cavity pixels (other frame) fill the widest gap.
Colour-match to the body in a ring around the lower-face mask, keep the lower face through a soft mask. Sprite = RGBA crop.
Config: dogs/config/<id>.face.json (version 3). Landmarks are hand-read pixel coords in ORIGINAL photos (le, re, nose);
the nose is snapped to the black nose-leather centroid. `lip` = per-frame mouth band in eye-separation units relative to the nose."""
import json
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps

DOGS = Path(__file__).resolve().parents[1]
SRC = DOGS / "source-private" / "originals"
ORDER = ["AI", "E", "O", "MBP", "FV", "L", "TH", "REST"]
PAD, GAP = 8, 120


def load(label):
    return np.array(ImageOps.exif_transpose(Image.open(SRC / f"{label}.jpg")).convert("RGB")).astype(np.float32)


def sstep(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def body_box(arr):
    ys, xs = np.nonzero(arr[..., 3] > 0)
    return (max(0, xs.min() - PAD), max(0, ys.min() - PAD), min(arr.shape[1], xs.max() + 1 + PAD), min(arr.shape[0], ys.max() + 1 + PAD))


def sep_of(lm):
    return float(np.linalg.norm(np.array(lm["re"], np.float32) - np.array(lm["le"], np.float32)))


def pts(lm):
    return np.float32([lm["le"], lm["re"], lm["nose"]])


def refine_nose(img, guess, sep):
    """snap a hand-read nose point to the centroid of the black nose leather (darkest blob around it)."""
    gx, gy = (int(v) for v in guess)
    r = int(.4 * sep)
    y0, x0 = max(0, gy - r), max(0, gx - r)
    g = cv2.cvtColor(np.clip(img[y0:gy + r, x0:gx + r], 0, 255).astype(np.uint8), cv2.COLOR_RGB2GRAY)
    m = (g < np.percentile(g, 14)).astype(np.uint8)
    n, _, st, cen = cv2.connectedComponentsWithStats(m)
    if n < 2:
        return list(guess)
    k = 1 + int(np.argmax(st[1:, cv2.CC_STAT_AREA]))
    return [float(cen[k][0] + x0), float(cen[k][1] + y0)]


def rigid_mask(shape, lm):
    """upper-face mask in body coords: eyes, brow, forehead, nose bridge down to the nose top. No jaw/mouth."""
    le, re, nose = (np.array(lm[k], np.float32) for k in ("le", "re", "nose"))
    sep = np.linalg.norm(re - le)
    m = np.zeros(shape[:2], np.uint8)
    c = (le + re) / 2
    cv2.ellipse(m, tuple(int(v) for v in (c + [0, -.15 * sep])), (int(.85 * sep), int(.6 * sep)), 0, 0, 360, 255, -1)
    cv2.ellipse(m, tuple(int(v) for v in (nose + [0, -.55 * sep])), (int(.35 * sep), int(.5 * sep)), 0, 0, 360, 255, -1)
    return m


def align(body, img, lm_body, lm_img, similarity=False):
    """warp img into body coords. returns (warped, ECC correction px at the landmarks, M = source px -> body px)."""
    h, w = body.shape[:2]
    h += 800  # tall canvas: the jaw drop may need source rows below the body frame's bottom edge
    img = np.dstack([img, np.ones(img.shape[:2], np.float32) * 255])  # 4th channel = validity (0 where the frame has no pixels)
    # 3 points fix an affine exactly; use it as init. similarity=True (no shear) when the landmark triangle is
    # near-degenerate (hound: nose almost level with an eye) so the affine would amplify landmark error.
    A0 = cv2.estimateAffinePartial2D(pts(lm_img), pts(lm_body), method=cv2.LMEDS)[0] if similarity else cv2.getAffineTransform(pts(lm_img), pts(lm_body))
    warped = cv2.warpAffine(img, A0, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT)
    g = lambda a: cv2.GaussianBlur(cv2.cvtColor(np.clip(a[..., :3], 0, 255).astype(np.uint8), cv2.COLOR_RGB2GRAY), (0, 0), 2.0)
    mask = rigid_mask((h, w), lm_body)
    body = np.pad(body, ((0, 800), (0, 0), (0, 0)))
    W = np.eye(2, 3, dtype=np.float32)
    try:  # ECC finds W with warped(W x) ~ body(x); the inverse-map warp applies it
        _, W = cv2.findTransformECC(g(body), g(warped), W, cv2.MOTION_EUCLIDEAN if similarity else cv2.MOTION_AFFINE,
                                    (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 300, 1e-7), mask, 7)
    except cv2.error:
        print("  ECC did not converge; using landmark affine")
        W = np.eye(2, 3, dtype=np.float32)
    out = cv2.warpAffine(warped, W, (w, h), flags=cv2.INTER_CUBIC | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_CONSTANT)
    shift = max(np.linalg.norm(W @ np.append(p, 1) - p) for p in pts(lm_body))
    M = np.linalg.inv(np.vstack([W, [0, 0, 1]])) @ np.vstack([A0, [0, 0, 1]])
    return out, float(shift), M


def lip_in_body(lip, M, lm_src):
    """mouth band of a source frame in body px: dict of y's at the mouth centre x."""
    n, sep = np.array(lm_src["nose"], np.float64), sep_of(lm_src)
    pt = lambda key: M @ np.array([n[0] + lip["xm"] * sep, n[1] + lip[key] * sep, 1.0])
    pu, pl, pc = pt("yu"), pt("yl"), pt("yc")
    return float(pu[0]), float(pu[1]), float(pl[1]), float(pc[1])


def jaw_drop(img, xm, yu, yl, yc, G, sep_b, hw):
    """vertical remap in body coords: band [yu,yl] -> height G; everything below follows (fading into the chest).
    The drop is weighted by a bell around the mouth centre (half-width hw px) so the muzzle sides/jowls follow smoothly."""
    g = yl - yu
    D0 = G - g
    h, w = img.shape[:2]
    ys = np.arange(h, dtype=np.float64)
    mapy = np.empty((h, w), np.float32)
    for x in range(w):
        wx = float(np.exp(-((x - xm) / hw) ** 2))
        D = D0 * wx
        Gx = g + D
        L = max(1.2 * hw, 1.3 * abs(D))
        F = np.where(ys < yu, ys, np.where(ys < yl, yu + (ys - yu) * Gx / g, ys + D * (1 - np.clip((ys - yc) / L, 0, 1))))
        F = np.convolve(np.pad(F, 6, mode="edge"), np.ones(13) / 13, "valid")
        F = np.maximum.accumulate(F + ys * 1e-6)
        mapy[:, x] = np.interp(ys, F, ys)
    mapx = np.tile(np.arange(w, dtype=np.float32), (h, 1))
    return cv2.remap(img, mapx, mapy, cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT)


def paste_cavity(img, body_lm, cav, xm, yu, G, sep_b):
    """real cavity/teeth pixels (another frame of the same dog) into the dropped-jaw gap, soft elliptical edge."""
    c = load(cav["frame"])[cav["box"][1]:cav["box"][3], cav["box"][0]:cav["box"][2]]
    hw = cav["half_width_sep"] * sep_b
    w, h = int(2 * hw), int(G * cav["fill"])
    if w < 8 or h < 8:
        return img
    c = cv2.resize(c, (w, h), interpolation=cv2.INTER_AREA)
    Y, X = np.mgrid[0:h, 0:w].astype(np.float32)
    a = 1 - sstep(.55, 1.0, np.sqrt(((X - w / 2) / (w / 2)) ** 2 + ((Y - h / 2) / (h / 2)) ** 2))
    x0, y0 = int(xm - w / 2), int(yu + G * (1 - cav["fill"]) / 2 + cav.get("dy", 0) * sep_b)
    out = img.copy()
    reg = out[y0:y0 + h, x0:x0 + w]
    reg[:] = reg * (1 - a[..., None]) + c * a[..., None]
    return out


def lower_mask(shape, lm, mk):
    """soft lower-face mask in body coords from a nose-relative ellipse; the nose itself is excluded."""
    nose = np.array(lm["nose"], np.float32)
    sep = sep_of(lm)
    h, w = shape[:2]
    Y, X = np.mgrid[0:h, 0:w].astype(np.float32)
    cx, cy = nose + np.array(mk["center"], np.float32) * sep
    rx, ry = mk["rx"] * sep, mk["ry"] * sep
    d = np.sqrt(((X - cx) / rx) ** 2 + ((Y - cy) / ry) ** 2)
    m = 1 - sstep(1 - mk["feather"], 1.0, d)
    nd = np.sqrt(((X - nose[0]) / (mk["nose_rx"] * sep)) ** 2 + ((Y - nose[1]) / (mk["nose_ry"] * sep)) ** 2)
    return m * sstep(.85, 1.15, nd)


def match_colour(src, body, mask):
    """per-channel mean/std of src -> body, measured in a ring just outside the mask."""
    hard = (mask > .3).astype(np.uint8)
    k = np.ones((3, 3), np.uint8)
    ring = (cv2.dilate(hard, k, iterations=45) - cv2.dilate(hard, k, iterations=12)) > 0
    out = src.copy()
    for c in range(3):
        mb, sb, ms, ss = body[..., c][ring].mean(), body[..., c][ring].std(), src[..., c][ring].mean(), src[..., c][ring].std()
        out[..., c] = (src[..., c] - ms) * np.clip(sb / max(ss, 1e-3), .75, 1.33) + mb
    return out


def build(identity, debug=False):
    cfg = json.loads((DOGS / "config" / f"{identity}.face.json").read_text(encoding="utf-8"))
    assert cfg.get("version") == 3, "config is not v3"
    body_lab, lms = cfg["body_frame"], cfg["landmarks"]
    orig = {l: load(l) for l in set(cfg["frames"].values()) | {body_lab}}
    for l, lm in lms.items() if cfg.get("refine_nose", True) else []:  # snap nose points to the leather centroid
        lm["nose"] = refine_nose(orig[l], lm["nose"], sep_of(lm))
    bimg = orig[body_lab]
    sep_b = sep_of(lms[body_lab])
    mask = lower_mask(bimg.shape, lms[body_lab], cfg["mask"])
    nose = np.array(lms[body_lab]["nose"], np.float32)
    rect = cfg["rect_sep"]  # [x0,y0,x1,y1] relative to the nose in eye-separation units
    rx0, ry0 = (int(v) for v in (nose + np.array(rect[:2]) * sep_b).round())
    rx1, ry1 = (int(v) for v in (nose + np.array(rect[2:]) * sep_b).round())
    cut = np.array(Image.open(DOGS / cfg["cutout"]).convert("RGBA"))
    py, px = cut.shape[0] // 2 - 40, cut.shape[1] // 2 - 40  # cutout offset inside the original photo (cutout RGB = original pixels)
    res = cv2.matchTemplate(bimg.astype(np.uint8), cut[py:py + 80, px:px + 80, :3], cv2.TM_SQDIFF)
    loc = cv2.minMaxLoc(res)[2]
    ox, oy = int(loc[0] - px), int(loc[1] - py)
    cfg["cutout_offset"] = [ox, oy]
    sprites, info, cache = {}, {}, {}
    for v in ORDER:
        lab, op = cfg["frames"][v], cfg["open"][v]
        if op <= 0:
            col, gap, vmask = bimg, 0.0, mask
        else:
            if lab not in cache:
                cache[lab] = align(bimg, orig[lab], lms[body_lab], lms[lab], cfg.get("similarity", False))
            warped, shift, M = cache[lab]
            xm, yu, yl, yc = lip_in_body(cfg["lip"][lab], M, lms[lab])
            gap = op * cfg["gap_max_sep"] * sep_b
            dropped = jaw_drop(warped, xm, yu, yl, yc, gap, sep_b, cfg["drop_width_sep"] * sep_b)[:bimg.shape[0]]
            valid = cv2.GaussianBlur(cv2.erode((dropped[..., 3] > 250).astype(np.uint8), np.ones((3, 3), np.uint8), iterations=6).astype(np.float32), (0, 0), 5)
            dropped = dropped[..., :3]
            if cfg.get("cavity") and op >= cfg["cavity"]["min_open"]:
                dropped = paste_cavity(dropped, lms[body_lab], cfg["cavity"], xm, yu, gap, sep_b)
            col = match_colour(dropped, bimg, mask)
            vmask = mask * valid
        info[v] = {"frame": lab, "open": op, "gap_px": round(gap, 1), "gap_sep": round(gap / sep_b, 3)}
        a = (vmask * 255)[ry0:ry1, rx0:rx1]
        Yr, Xr = np.mgrid[0:a.shape[0], 0:a.shape[1]].astype(np.float32)
        ramp = .2 * sep_b  # fade to the body at the rect edge: no hard seam where the mask is clipped by the sprite rect
        rt = cfg.get("ramp_top_sep", .2) * sep_b  # top edge sits just under the nose: short ramp so the body's own lip line is fully covered
        a = a * sstep(0, rt, Yr) * sstep(0, ramp, a.shape[0] - 1 - Yr) * sstep(0, ramp, Xr) * sstep(0, ramp, a.shape[1] - 1 - Xr)
        a = np.maximum(a, 2)  # alpha floor inside: every sprite shares one trim bbox (Bestiary trims transparent margins per derivative)
        spr = np.dstack([np.clip(col[ry0:ry1, rx0:rx1], 0, 255), a]).astype(np.uint8)
        spr[[0, -1], :, 3] = 0
        spr[:, [0, -1], 3] = 0
        sprites[v] = spr
        if debug:
            full = bimg * (1 - vmask[..., None]) + col * vmask[..., None]
            Image.fromarray(np.clip(full, 0, 255).astype(np.uint8)).save(DOGS / "work/scratch" / f"comp_{identity}_{v}.png")
    # --- cutout space ---
    l, t, r, b = map(int, body_box(cut))
    bw, bh = r - l, b - t
    mx, my = rx0 - ox - l, ry0 - oy - t  # sprite rect inside the body derivative
    mw, mh = rx1 - rx0, ry1 - ry0
    assert 0 <= mx and 0 <= my and mx + mw <= bw and my + mh <= bh, ("sprite rect outside body", mx, my, mw, mh, bw, bh)
    sheet = Image.new("RGBA", (bw + GAP + mw + PAD, max(bh, len(ORDER) * (mh + 30) + PAD)), (0, 0, 0, 0))
    sheet.paste(Image.fromarray(cut[t:b, l:r]), (0, 0))
    layout = {}
    for i, v in enumerate(ORDER):
        pos = (bw + GAP, PAD + i * (mh + 30))
        sheet.paste(Image.fromarray(sprites[v]), pos)
        layout[v] = [pos[0], pos[1], mw, mh]
    out = DOGS / "work" / "sheets"
    out.mkdir(parents=True, exist_ok=True)
    sheet.save(out / f"{identity}.png")
    (out / f"{identity}.layout.json").write_text(json.dumps({"sheet_size": sheet.size, "body_box_px": [0, 0, bw, bh], "sprites": layout}, indent=1))
    n = lambda x, y, w, h: [round(x / bw, 6), round(y / bh, 6), round(w / bw, 6), round(h / bh, 6)]
    cfg["body_box_cutout_px"] = [l, t, r, b]
    cfg["mouth_norm"] = n(mx, my, mw, mh)
    ew, eh = .62 * sep_b, .46 * sep_b
    cfg["eye_norm"] = {k: n(lms[body_lab][key][0] - ew / 2 - ox - l, lms[body_lab][key][1] - eh / 2 - oy - t, ew, eh)
                       for k, key in (("left", "le"), ("right", "re"))}
    cfg["jaw_gain"] = 0.0  # real-pixel sprites: no shader stretch (see report)
    cfg["viseme_info"] = info
    (DOGS / "config" / f"{identity}.face.json").write_text(json.dumps(cfg, indent=1), encoding="utf-8")
    return sheet.size, info


if __name__ == "__main__":
    dbg = "--debug" in sys.argv
    for ident in [a for a in sys.argv[1:] if not a.startswith("--")] or ["dog_02", "swag_sniffer"]:
        print(ident, build(ident, dbg))
