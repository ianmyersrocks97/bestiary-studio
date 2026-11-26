"""python -I dogs/tools/say_loop.py <identity> <loop_mp4> "text" [--out path] [--debug]
Make a costumed dog TALK inside its short desk-scene loop: Kokoro speech + visemes (say_preview) driving real-pixel jaw-drop
mouth patches (mouths.jaw_drop) built from the loop's OWN reference frame, tracked onto every frame with ECC.
Per-loop hand-picked geometry lives in dogs/config/<identity>.loops.json keyed by loop file name (all px = 1920x1080 ref frame
unless said otherwise; the mouth is worked in a ROTATED crop where the mouth axis is horizontal so the jaw drops perpendicular to it).
--debug writes grids of the rotated crop / tracked landmarks to C:/dogs-work/talk/_w."""
import hashlib
import json
import pickle
import subprocess
import sys
import wave
import io
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mouths  # noqa: E402
import say_preview as sp  # noqa: E402

DOGS = mouths.DOGS
OUT = Path("C:/dogs-work/talk")
WORK = OUT / "_w"
FPS = 30
sp.LEAD, sp.TAIL = .3, .5  # say_preview.pad_audio reads these globals; this process only
VIS = ["AI", "E", "O", "MBP", "FV", "L", "TH", "REST"]
STRENGTH = {v: (0 if v in ("REST", "MBP") else 1) for v in VIS}  # REST/MBP = original pixels


# ---------------------------------------------------------------- config / io
def load_cfg(identity, loop):
    c = json.loads((DOGS / "config" / f"{identity}.loops.json").read_text(encoding="utf-8"))
    return c[Path(loop).name], json.loads((DOGS / "config" / f"{identity}.face.json").read_text(encoding="utf-8"))


def read_frames(path):
    cap, out = cv2.VideoCapture(str(path)), []
    while True:
        ok, f = cap.read()
        if not ok:
            return out
        out.append(f)


def ellipse_mask(shape, el):
    m = np.zeros(shape[:2], np.uint8)
    for cx, cy, rx, ry, ang in el:
        cv2.ellipse(m, (int(cx), int(cy)), (int(rx), int(ry)), ang, 0, 360, 255, -1)
    return m


# ---------------------------------------------------------------- tracking
def track(frames, cfg):
    """ECC affine (frame(W x) ~ ref(x), so W: ref px -> frame px) on the rigid upper-face mask; lightly smoothed (circular)."""
    ref = frames[cfg["ref_frame"]]
    mask = ellipse_mask(ref.shape, cfg["track_ellipses"])
    ys, xs = np.nonzero(mask)
    cx0, cy0 = max(0, xs.min() - 60), max(0, ys.min() - 60)  # ECC on a head crop only (full 1080p is minutes)
    cx1, cy1 = min(ref.shape[1], xs.max() + 60), min(ref.shape[0], ys.max() + 60)
    o = np.array([cx0, cy0], np.float64)
    g = lambda f: cv2.GaussianBlur(cv2.cvtColor(f[cy0:cy1, cx0:cx1], cv2.COLOR_BGR2GRAY), (0, 0), 1.5)
    mask = mask[cy0:cy1, cx0:cx1]
    gr = g(ref)
    Ws, W = [], np.eye(2, 3, dtype=np.float32)
    for f in frames:
        try:
            _, W = cv2.findTransformECC(gr, g(f), W.copy(), cv2.MOTION_AFFINE,
                                        (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 100, 1e-5), mask, 5)
        except cv2.error:
            pass  # keep previous W
        Wf = W.astype(np.float64).copy()
        Wf[:, 2] = W[:, 2] + o - W[:, :2] @ o  # crop coords -> full-frame coords
        Ws.append(Wf)
    A = np.array(Ws, np.float64)
    ker = np.array([.25, .5, .25])
    sm = sum(k * np.roll(A, s, 0) for k, s in zip(ker, (-1, 0, 1)))
    sm[0], sm[-1] = A[0] * .5 + sm[0] * .5, A[-1] * .5 + sm[-1] * .5  # circular roll is fine for a seamless loop; soften ends anyway
    return sm.astype(np.float32)


# ---------------------------------------------------------------- patches (reference space)
def rot(cfg):
    m = cfg["mouth"]
    return cv2.getRotationMatrix2D(tuple(m["pivot"]), m["angle"], 1.0)  # crop coords


def crop_box(cfg):
    return cfg["roi"]  # x0,y0,x1,y1 in ref frame


def build_patches(frames, cfg, face, debug=False):
    ref = frames[cfg["ref_frame"]]
    x0, y0, x1, y1 = crop_box(cfg)
    crop = ref[y0:y1, x0:x1].astype(np.float32)
    h, w = crop.shape[:2]
    R = rot(cfg)
    Rf = cv2.warpAffine(crop, R, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)
    m = cfg["mouth"]
    sep = cfg["sep"]
    # soft mask in rotated space (ellipses, feathered), nose-like exclusions subtracted
    Y, X = np.mgrid[0:h, 0:w].astype(np.float32)
    mk = cfg["mask"]
    cx, cy, rx, ry = mk["ellipse"]
    d = np.sqrt(((X - cx) / rx) ** 2 + ((Y - cy) / ry) ** 2)
    M = 1 - mouths.sstep(1 - mk["feather"], 1.0, d)
    for ex, ey, erx, ery in mk.get("exclude", []):
        e = np.sqrt(((X - ex) / erx) ** 2 + ((Y - ey) / ery) ** 2)
        M = M * mouths.sstep(.85, 1.2, e)
    cav = None
    if cfg.get("cavity"):
        cv_ = cfg["cavity"]
        photo = mouths.load(cv_["frame"])
        b = cv_["box"]
        cav = photo[b[1]:b[3], b[0]:b[2], ::-1]  # photo is RGB, frames are BGR
    gaps = {v: m["g"] + face["open"][v] * face["gap_max_sep"] * sep * cfg.get("gap_scale", 1.0) if STRENGTH[v] else m["g"] for v in VIS}
    cmin = cfg.get("cavity_min_open", 0) * face["gap_max_sep"] * sep * cfg.get("gap_scale", 1.0)
    cache = {}

    def gen(gap):
        """patch for a continuous jaw gap (the crossfade interpolates the GEOMETRY, so no ghost chin from pixel blending)."""
        k = round(gap * 2) / 2
        if k not in cache:
            dr = mouths.jaw_drop(Rf, m["xm"], m["yu"], m["yl"], m["yc"], k, sep, m["hw"])[..., :3]
            if cav is not None:
                dr = paste_cavity(dr, cfg, cav, k, float(mouths.sstep(cmin, cmin + 10, k - m["g"])))
            cache[k] = cv2.warpAffine(dr, R, (w, h), flags=cv2.INTER_CUBIC | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REFLECT)
        return cache[k]

    Mb = cv2.warpAffine(M, R, (w, h), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderValue=0)
    info = {v: round(g_, 1) for v, g_ in gaps.items() if STRENGTH[v]}
    if debug:
        cv2.imwrite(str(WORK / "dbg_rot.jpg"), grid(np.clip(Rf, 0, 255).astype(np.uint8), 0, 0, 2))
        cv2.imwrite(str(WORK / "dbg_mask.jpg"), (Mb * 255).astype(np.uint8))
        for v in ("AI", "E", "O"):
            comp = crop * (1 - Mb[..., None]) + gen(gaps[v]) * Mb[..., None]
            cv2.imwrite(str(WORK / f"dbg_patch_{v}.jpg"), np.clip(comp, 0, 255).astype(np.uint8))
    return (gen, gaps, m["g"]), Mb.astype(np.float32), info


def paste_cavity(img, cfg, cav, gap, vis=1.0):
    """real cavity pixels (open-mouth photo of the same dog), colour-gained to the video's own dark, into the dropped-jaw gap."""
    c = cfg["cavity"]
    m = cfg["mouth"]
    hw, fill = c["half_width"], c["fill"]
    wd, ht = int(2 * hw), int(gap * fill)
    if wd < 8 or ht < 8:
        return img
    p = cv2.resize(cav, (wd, ht), interpolation=cv2.INTER_AREA)
    tgt = np.array(c["rgb"], np.float32)[::-1]
    p = np.clip(p * (tgt / np.maximum(p.mean((0, 1)), 1)), 0, 255)
    Y, X = np.mgrid[0:ht, 0:wd].astype(np.float32)
    a = vis * (1 - mouths.sstep(.55, 1.0, np.sqrt(((X - wd / 2) / (wd / 2)) ** 2 + ((Y - ht / 2) / (ht / 2)) ** 2)))
    xo, yo = int(m["xm"] + c.get("dx", 0) - wd / 2), int(m["yu"] + gap * (1 - fill) / 2 + c.get("dy", 0))
    out = img.copy()
    reg = out[yo:yo + ht, xo:xo + wd]
    reg[:] = reg * (1 - a[..., None]) + p * a[..., None]
    return out


def grid(img, x0, y0, s, step=20):
    img = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)
    for x in range(0, img.shape[1], step * s):
        cv2.line(img, (x, 0), (x, img.shape[0]), (255, 255, 255), 1)
        cv2.putText(img, str(x // s + x0), (x + 2, 12), 0, .4, (0, 0, 255), 1)
    for y in range(0, img.shape[0], step * s):
        cv2.line(img, (0, y), (img.shape[1], y), (255, 255, 255), 1)
        cv2.putText(img, str(y // s + y0), (2, y + 12), 0, .4, (0, 0, 255), 1)
    return img


# ---------------------------------------------------------------- render
def get_speech(text):
    f = WORK / "cache" / (hashlib.md5(text.encode()).hexdigest() + ".pkl")
    if f.exists():
        return pickle.loads(f.read_bytes())
    r = sp.synth(text)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(pickle.dumps(r))
    return r


def frame_patch(pg, Mb, t, tl):
    """-> (patch, alpha) in reference ROI space, or None while the jaw is at rest. The gap is interpolated between visemes."""
    gen, gaps, g = pg
    cur, prev, wgt = sp.viseme_at(tl, t)
    gap = (1 - wgt) * gaps[prev] + wgt * gaps[cur]
    vis = float(mouths.sstep(0, 8, gap - g))  # fade to the untouched frame as the jaw closes
    if vis <= 1e-3:
        return None
    return gen(gap), Mb * vis


def audio_timeline(wav_path):
    """no Kokoro: 20 ms RMS envelope of any audio file -> (wav bytes, [{start_ms,end_ms,viseme}]). silence REST, louder E < O < AI."""
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(wav_path), "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    x = np.frombuffer(raw, np.float32)
    hop = 320
    env = np.array([np.sqrt(np.mean(x[i:i + hop] ** 2)) for i in range(0, len(x) - hop + 1, hop)])
    env = env / max(np.percentile(env, 97), 1e-6)
    tl = [{"start_ms": i * 20, "end_ms": (i + 1) * 20,
           "viseme": "REST" if v < .1 else "E" if v < .3 else "O" if v < .6 else "AI"} for i, v in enumerate(env)]
    tmp = WORK / "audio_in.wav"  # file, not a pipe: pipe WAV headers have unknown length
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav_path), "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", str(tmp)], check=True)
    wav = tmp.read_bytes()
    return wav, tl, "audio_envelope"


def render(identity, loop, text, out, debug=False, audio_path=None, subtitle=None):
    cfg, face = load_cfg(identity, loop)
    frames = read_frames(loop)
    n = len(frames)
    Ws = track(frames, cfg)
    patches, Mb, info = build_patches(frames, cfg, face, debug)
    if audio_path:
        sp.LEAD, sp.TAIL, sp.XF = .1, .4, .02  # snappy jaw for barks
        audio, tl, source = audio_timeline(audio_path)
    else:
        audio, tl, source = get_speech(text)
    audio = sp.pad_audio(audio)
    tl = [{**e, "start_ms": e["start_ms"] + sp.LEAD * 1000, "end_ms": e["end_ms"] + sp.LEAD * 1000} for e in tl]
    with wave.open(io.BytesIO(audio)) as w:
        total = w.getnframes() / w.getframerate()
    wav = out.with_suffix(".wav")
    wav.write_bytes(audio)
    x0, y0, x1, y1 = crop_box(cfg)
    h, w = y1 - y0, x1 - x0
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", "1920x1080", "-r", str(FPS), "-i", "-",
           "-i", str(wav), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "17", "-preset", "medium", "-c:a", "aac", "-b:a", "160k",
           "-shortest", str(out)]
    if subtitle:  # white on dark box, bottom of frame, timed across the audio
        import textwrap
        tf = WORK / "subtitle.txt"
        tf.write_text(chr(10).join(textwrap.wrap(subtitle, 36)), encoding="utf-8")
        a0, a1 = sp.LEAD, total - sp.TAIL
        esc = lambda p: p.replace(":", "\\:")  # ffmpeg filter-arg escaping of the drive colon
        vf = (f"drawtext=fontfile='{esc('C:/Windows/Fonts/arialbd.ttf')}':textfile='{esc(tf.as_posix())}':fontsize=52:fontcolor=white:"
              f"box=1:boxcolor=black@0.7:boxborderw=18:line_spacing=-6:x=(w-text_w)/2:y=h-text_h-70:enable='between(t,{a0},{a1})'")
        cmd[cmd.index("-c:v"):cmd.index("-c:v")] = ["-vf", vf]
    pr = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for k in range(int(total * FPS)):
        t = k / FPS
        f = frames[k % n]
        fp = frame_patch(patches, Mb, t, tl)
        if fp is not None:
            P, A = fp
            Wm = Ws[k % n].astype(np.float64)
            o = np.array([x0, y0], np.float64)
            M = np.hstack([Wm[:, :2], (Wm[:, :2] @ o + Wm[:, 2] - o)[:, None]])  # crop(ref) px -> crop(frame) px
            Pw = cv2.warpAffine(P, M, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)
            Aw = cv2.warpAffine(A, M, (w, h), flags=cv2.INTER_LINEAR, borderValue=0)[..., None]
            f = f.copy()
            reg = f[y0:y1, x0:x1].astype(np.float32)
            f[y0:y1, x0:x1] = np.clip(reg * (1 - Aw) + Pw * Aw, 0, 255).astype(np.uint8)
        pr.stdin.write(f.tobytes())
    pr.stdin.close()
    pr.wait()
    wav.unlink()
    p720 = out.with_name(out.stem + "_720p.mp4")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(out), "-vf", "scale=1280:720", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-crf", "20", "-c:a", "copy", str(p720)], check=True)
    out.with_suffix(".json").write_text(json.dumps({"identity": identity, "loop": str(loop), "text": text, "timing": source, "gaps_px": info,
                                                    "timeline": tl, "duration_s": round(total, 2)}, indent=1))
    return source, info


if __name__ == "__main__":
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    ident, loop, text = a[0], a[1], (a[2] if len(a) > 2 else "")
    arg = lambda k: sys.argv[sys.argv.index(k) + 1] if k in sys.argv else None
    a = [x for x in a if x not in (arg("--out"), arg("--audio"), arg("--subtitle"))] if len(a) > 3 else a
    if arg("--out"):
        out = Path(arg("--out"))
    else:
        OUT.mkdir(parents=True, exist_ok=True)
        i = 1
        while (OUT / f"{ident}_{i}.mp4").exists():
            i += 1
        out = OUT / f"{ident}_{i}.mp4"
    out.parent.mkdir(parents=True, exist_ok=True)
    print(render(ident, loop, text, out, "--debug" in sys.argv, arg("--audio"), arg("--subtitle")), out)
