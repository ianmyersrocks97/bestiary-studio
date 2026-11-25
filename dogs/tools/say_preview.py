"""python -I dogs/tools/say_preview.py <identity> "text" -> dogs/work/previews/<identity>_<n>.mp4 (30fps 720x1280, audio).
Voice: existing MOM Kokoro (worker/mom_voice.py). Fallback if Kokoro fails: pyttsx3/SAPI + RMS-envelope jaw (printed loudly)."""
import io
import json
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

DOGS = Path(__file__).resolve().parents[1]
ROOT = DOGS.parent
sys.path.insert(0, str(ROOT / "worker"))
FFMPEG = "ffmpeg"
W, H, FPS, LEAD, TAIL, XF = 720, 1280, 30, .35, .6, .05  # XF: crossfade seconds between real-pixel mouth shapes


def load(identity):
    cfg = json.loads((DOGS / "config" / f"{identity}.face.json").read_text(encoding="utf-8"))
    lay = json.loads((DOGS / "work/sheets" / f"{identity}.layout.json").read_text())
    sheet = np.array(Image.open(DOGS / "work/sheets" / f"{identity}.png").convert("RGBA"))
    bw, bh = lay["body_box_px"][2:]
    sprites = {v: sheet[y:y + h, x:x + w].astype(np.float32) for v, (x, y, w, h) in lay["sprites"].items()}
    return cfg, sheet[:bh, :bw].copy(), sprites


def synth(text):
    import mom_voice
    from mom_voice import MomVoice
    mom_voice._INITIAL_TIMEOUT = 900.0  # cold Kokoro import on D: can exceed the stock 180 s
    from phoneme_timing import validate_timeline
    with tempfile.TemporaryDirectory(prefix="DogSay-") as d:  # ponytail: temp dir per run; host log vanishes with it
        voice = MomVoice(Path(d))
        try:
            sp = voice.synthesize(text)
            with wave.open(io.BytesIO(sp.audio)) as w:
                dur = w.getnframes() * 1000 / w.getframerate()
            return sp.audio, validate_timeline(sp.phoneme_timing, dur), "kokoro_pred_dur"
        finally:
            voice.close()


def synth_fallback(text):
    import pyttsx3
    out = Path(tempfile.mkdtemp(prefix="DogSapi-")) / "s.wav"
    e = pyttsx3.init()
    e.save_to_file(text, str(out))
    e.runAndWait()
    audio = out.read_bytes()
    with wave.open(io.BytesIO(audio)) as w:
        n, r, sw = w.getnframes(), w.getframerate(), w.getsampwidth()
        pcm = np.frombuffer(w.readframes(n), np.int16 if sw == 2 else np.uint8).astype(np.float32)
    hop = int(r * .05)
    env = [np.abs(pcm[i:i + hop]).mean() for i in range(0, len(pcm), hop)]
    top = max(env) or 1
    tl = [{"start_ms": i * 50, "end_ms": (i + 1) * 50,
           "viseme": "REST" if v / top < .08 else "E" if v / top < .25 else "O" if v / top < .5 else "AI"}
          for i, v in enumerate(env)]
    return audio, tl, "sapi_envelope_fallback"


def pad_audio(audio):
    with wave.open(io.BytesIO(audio)) as w:
        p, frames = w.getparams(), w.readframes(w.getnframes())
    unit = p.sampwidth * p.nchannels
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setparams(p)
        w.writeframes(b"\0" * (int(p.framerate * LEAD) * unit) + frames + b"\0" * (int(p.framerate * TAIL) * unit))
    return buf.getvalue()


def viseme_at(tl, t):
    """-> (current, previous, blend weight) at time t seconds (timeline already shifted by LEAD)."""
    for i, e in enumerate(tl):
        if e["start_ms"] / 1000 <= t < e["end_ms"] / 1000:
            prev = tl[i - 1]["viseme"] if i else "REST"
            x = min(1, (t - e["start_ms"] / 1000) / XF)
            return e["viseme"], prev, x * x * (3 - 2 * x)
    return "REST", "REST", 1.0


def over(base, spr):
    a = spr[..., 3:4] / 255
    return base * (1 - a) + spr[..., :3] * a


def blink_amount(t):
    k = 1.2
    while k < t:
        if t - k < .2:
            return float(np.sin((t - k) / .2 * np.pi))
        k += 4 + (int(k * 7) % 3)  # deterministic 4-6 s spacing
    return 0.0


def eye_patches(body, cfg):
    bh, bw = body.shape[:2]
    out = []
    for r in cfg["eye_norm"].values():
        x, y, w, h = round(r[0] * bw), round(r[1] * bh), round(r[2] * bw), round(r[3] * bh)
        # lid texture = the fur block directly above the eye (so the lid has real fur grain, not a flat fill)
        fur = body[max(0, y - h):max(h, y), x:x + w, :3].astype(np.float32)
        out.append((x, y, w, h, fur))
    return out


def frame_body(body, sprites, mouth_px, eyes, t, tl):
    img = body[..., :3].astype(np.float32).copy()
    mx, my, mw, mh = mouth_px
    patch = img[my:my + mh, mx:mx + mw]
    cur, prev, wgt = viseme_at(tl, t)
    img[my:my + mh, mx:mx + mw] = over(patch, sprites[prev]) * (1 - wgt) + over(patch, sprites[cur]) * wgt
    c = blink_amount(t)
    if c > 0:
        for x, y, w, h, fur in eyes:
            m = np.zeros((h, w), np.float32)
            cv2.ellipse(m, (w // 2, h // 2), (int(w * .46), int(h * .4)), 0, 0, 360, 1, -1)
            ys = np.arange(h, dtype=np.float32)[:, None]
            lid = np.clip((c * h * .8 + h * .1 - ys) / 3 + .5, 0, 1)  # lid edge descends with c
            m = cv2.GaussianBlur(m, (0, 0), 2.5) * lid
            reg = img[y:y + h, x:x + w]
            reg += (fur[-h:] - reg) * m[..., None]
            if c > .6:  # lash line at the closed lid
                ly = min(int(h * .1 + c * h * .8), h - 1)
                cv2.line(reg, (int(w * .12), ly), (int(w * .88), ly), (35, 22, 18), 2)
    return img


def render(identity, text, out):
    cfg, body, sprites = load(identity)
    bh, bw = body.shape[:2]
    mouth_px = [round(cfg["mouth_norm"][0] * bw), round(cfg["mouth_norm"][1] * bh), sprites["AI"].shape[1], sprites["AI"].shape[0]]
    eyes = eye_patches(body, cfg)
    try:
        audio, tl, source = synth(text)
    except Exception as e:  # report exact error, fall back
        print("KOKORO FAILED:", repr(e), file=sys.stderr)
        audio, tl, source = synth_fallback(text)
    audio = pad_audio(audio)
    tl = [{**e, "start_ms": e["start_ms"] + LEAD * 1000, "end_ms": e["end_ms"] + LEAD * 1000} for e in tl]
    with wave.open(io.BytesIO(audio)) as w:
        total = w.getnframes() / w.getframerate()
    wav_path = out.with_suffix(".wav")
    wav_path.write_bytes(audio)
    s0 = min(640 / bw, 1060 / bh)
    bg = np.zeros((H, W, 3), np.float32)
    bg[:] = np.linspace(40, 16, H)[:, None, None] * np.array([1, 1.03, 1.1])
    cmd = [FFMPEG, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
           "-i", str(wav_path), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", "-c:a", "aac", "-shortest", str(out)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    alpha_full = body[..., 3].astype(np.float32) / 255
    for n in range(int(total * FPS)):
        t = n / FPS
        rgb = frame_body(body, sprites, mouth_px, eyes, t, tl)
        s = s0 * (1 + .006 * np.sin(t * 2 * np.pi / 3.4))  # breathing, anchored at feet
        dw, dh = round(bw * s), round(bh * s)
        rgbs = cv2.resize(rgb * alpha_full[..., None], (dw, dh), interpolation=cv2.INTER_AREA)
        als = cv2.resize(alpha_full, (dw, dh), interpolation=cv2.INTER_AREA)[..., None]
        x0, y0 = (W - dw) // 2, H - 90 - dh
        fr = bg.copy()
        fr[y0:y0 + dh, x0:x0 + dw] = fr[y0:y0 + dh, x0:x0 + dw] * (1 - als) + rgbs
        proc.stdin.write(np.clip(fr, 0, 255).astype(np.uint8).tobytes())
    proc.stdin.close()
    proc.wait()
    wav_path.unlink()
    out.with_suffix(".json").write_text(json.dumps({"identity": identity, "text": text, "timing_source": source,
                                                    "timeline": tl, "duration_s": round(total, 2)}, indent=1))
    return source


if __name__ == "__main__":
    ident, text = sys.argv[1], sys.argv[2]
    d = DOGS / "work" / "previews"
    d.mkdir(parents=True, exist_ok=True)
    n = 1
    while (d / f"{ident}_{n}.mp4").exists():
        n += 1
    out = d / f"{ident}_{n}.mp4"
    print(render(ident, text, out), out)
