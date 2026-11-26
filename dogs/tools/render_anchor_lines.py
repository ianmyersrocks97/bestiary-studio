"""python -I dogs/tools/render_anchor_lines.py [--dog swag_sniffer|cortisol_corgi|both] [--limit N] [--manifest]
Pre-renders the Bestiary anchor intro/outro clips (see dogs/reports/anchor-contract.md) into C:/dogs-work/anchors and writes
dogs/manifests/anchors.json. Resumable: a clip is skipped when its file exists and its line hash matches state_<dog>.json.
Swag Sniffer: Kokoro (anchor_voice) + say_loop lip sync. Cortisol Corgi: Ian's dog noises (corgi-barks.py Bank) + envelope jaw + burned captions.
--limit N = first N callers only (small batch). Tracking/patches are built once per loop, then reused for every clip."""
import hashlib, importlib.util, io, json, os, random, re, subprocess, sys, textwrap, time, wave
from pathlib import Path

FF = r"C:/Users/ianmy/AppData/Local/Microsoft/WinGet/Packages/Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe/ffmpeg-9.0-full_build/bin"
os.environ["PATH"] += os.pathsep + FF
import numpy as np, soundfile as sf, cv2  # noqa: E401
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import say_loop as sl, say_preview as sp, anchor_voice as av  # noqa: E401,E402

ROOT = HERE.parents[1]
MEDIA = Path("C:/dogs-work/anchors")
LUFS = -16.0
VERSION = "v1"
ANCHORS = {
    "swag_sniffer": dict(identity="swag_sniffer", display="Swag Sniffer", tech="swag_sniffer", loop="C:/dogs-work/loops/basset/trucker_cap.mp4",
                         pip="pip/swag_sniffer_trucker_cap_480p.mp4", voice="am_onyx", speed=0.9),
    "cortisol_corgi": dict(identity="dog_02", display="Cortisol Corgi", tech="dog_02", loop="C:/dogs-work/loops/corgi/navy_jacket.mp4",
                           pip="pip/cortisol_corgi_navy_jacket_480p.mp4", voice="bark_caption", ver="v3"),
}


# ---------------------------------------------------------------- roster / lines
def speak_name(name):
    """display name -> spoken/captioned name: drops a ' / concept note' tail, validates plain text <= 40."""
    n = name.split(" / ")[0].strip()
    if not n or len(name) > 40 or not re.fullmatch(r"[A-Za-z0-9 .,'&\-]+", n):
        return None
    return n


def roster():
    out, skipped = {}, []
    for f in ("character-calls", "featured-calls"):
        for c in json.loads((ROOT / "packages" / f"{f}.json").read_text(encoding="utf-8"))["characters"]:
            cid = c["canonical_id"]
            if cid in out or cid in skipped:
                continue
            n = speak_name(c["name"])
            if n:
                out[cid] = n
            else:
                skipped.append(cid)
    return out, skipped


def jobs(dog, cfg_lines, callers, limit=None):
    """-> [(kind, key, index, rel_path, text)]. Two intros per caller, deterministic by (dog, caller)."""
    L = cfg_lines["anchors"][dog]
    out = []
    for cid, name in list(callers.items())[:limit]:
        for i, t in enumerate(random.Random(f"{dog}:{cid}").sample(range(len(L["intros"])), 2), 1):
            out.append(("intro", cid, i, f"intro/{dog}/{cid}_{i}.mp4", L["intros"][t].replace("{caller_display_name}", name)))
    for i, t in enumerate(L["generic_intros"], 1):
        out.append(("intro", "_generic", i, f"intro/{dog}/_generic_{i}.mp4", t))
    for i, t in enumerate(L["outros"], 1):
        out.append(("outro", None, i, f"outro/{dog}/{i}.mp4", t))
    return out


# ---------------------------------------------------------------- audio
def _mod(name, path):
    s = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


_cb = _bank = None


def bark_audio(text, kind):
    """Ian's real dog noises (corgi-barks.py Bank: grain-reversed, high/low mix), packed fast and nervous into a window sized
    to the caption (corgi-voice.py fit() idea: audio length follows caption length). Whine closes a question. -> float32 @24k"""
    global _cb, _bank
    if _cb is None:
        _cb = _mod("corgi_barks", r"D:\MOM Rig\scripts\corgi-barks.py")
        _bank = _cb.Bank(os.path.join(_cb.SND, "clean"))
    cb, SR = _cb, _cb.SR
    words = len(text.split())
    dur = max(words / 3.8, 3.4 if kind == "intro" else 1.9)
    rng = np.random.default_rng(int(hashlib.md5(text.encode()).hexdigest()[:8], 16))
    tr = np.zeros(int(dur * SR), np.float32)
    end = dur - .08
    if text.rstrip().endswith("?"):  # whine at the end of questions
        w = cb.trim(cb.pitch(_bank.take("whine"), 1.1), .6, fade=.15)
        cb.place(tr, w, end - len(w) / SR, .75)
        end -= len(w) / SR + .05
    t, k = .05, int(rng.integers(0, 8))
    while t < end:
        kind_ = ("bark", "bark", "bark", "growl", "bark", "bark", "whine", "bark")[k % 8]
        k += 1
        x = cb.pitch(_bank.take(kind_), 1.15)  # quicker, higher: nervous
        if kind_ == "growl":
            x = cb.trim(x, rng.uniform(.25, .45), fade=.08)
        if kind_ == "whine":
            x = cb.trim(x, rng.uniform(.3, .5), fade=.1)
        x = x[:max(1, int((end - t) * SR))]
        cb.place(tr, x, t, .9 if kind_ == "bark" else .7)
        t += len(x) / SR + rng.uniform(.02, .07)
    return np.clip(tr, -1, 1), SR


def loudnorm(src, dst):
    """measure integrated LUFS, apply linear gain to LUFS, then a -1 dBFS limiter."""
    r = subprocess.run(["ffmpeg", "-nostats", "-i", str(src), "-af", "ebur128", "-f", "null", "-"], capture_output=True, text=True).stderr
    i = float(re.findall(r"I:\s+(-?[\d.]+) LUFS", r)[-1])
    g = max(-12, min(30, LUFS - i))
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-af", f"volume={g:.2f}dB,alimiter=limit=0.89:level=0",
                    "-c:a", "pcm_s16le", "-ar", "24000", str(dst)], check=True)


# ---------------------------------------------------------------- video
class Dog:
    def __init__(self, key):
        self.key, self.c = key, ANCHORS[key]
        self.cfg, self.face = sl.load_cfg(self.c["identity"], self.c["loop"])
        self.frames = sl.read_frames(self.c["loop"])
        print(f"[{key}] tracking {len(self.frames)} frames", flush=True)
        self.Ws = sl.track(self.frames, self.cfg)
        self.patches, self.Mb, _ = sl.build_patches(self.frames, self.cfg, self.face)

    def clip(self, text, out, kind):
        sl.WORK.mkdir(parents=True, exist_ok=True)
        tmp = MEDIA / "_tmp"
        tmp.mkdir(parents=True, exist_ok=True)
        raw, nrm = tmp / f"{self.key}_raw.wav", tmp / f"{self.key}_norm.wav"
        if self.c["voice"] == "bark_caption":
            x, SR = bark_audio(text, kind)
            sf.write(raw, x, SR, subtype="PCM_16")
            loudnorm(raw, nrm)
            sp.LEAD, sp.TAIL, sp.XF = .1, .4, .02
            audio, tl, _ = sl.audio_timeline(nrm)
        else:
            wav, tl, _ = av.synth(text, self.c["voice"], self.c["speed"])
            raw.write_bytes(wav)
            loudnorm(raw, nrm)
            audio = nrm.read_bytes()
            sp.LEAD, sp.TAIL, sp.XF = .3, .5, .05
        audio = sp.pad_audio(audio)
        tl = [{**e, "start_ms": e["start_ms"] + sp.LEAD * 1000, "end_ms": e["end_ms"] + sp.LEAD * 1000} for e in tl]
        with wave.open(io.BytesIO(audio)) as w:
            total = w.getnframes() / w.getframerate()
        wavp = tmp / f"{self.key}_pad.wav"
        wavp.write_bytes(audio)
        x0, y0, x1, y1 = sl.crop_box(self.cfg)
        h, w_ = y1 - y0, x1 - x0
        vf = "scale=1280:720"
        if self.c["voice"] == "bark_caption":  # captions burned in, bottom, white on dark box
            tf = tmp / f"{self.key}_sub.txt"
            tf.write_bytes("\n".join(textwrap.wrap(text, 46)).encode("utf-8"))  # bytes: no CRLF on Windows
            esc = lambda p: str(p).replace("\\", "/").replace(":", "\\:")
            vf += (f",drawtext=fontfile='{esc('C:/Windows/Fonts/arialbd.ttf')}':textfile='{esc(tf)}':fontsize=34:fontcolor=white:"
                   f"box=1:boxcolor=black@0.7:boxborderw=10:line_spacing=2:x=(w-text_w)/2:y=h-text_h-26:enable='between(t,{sp.LEAD},{total - sp.TAIL})'")
        out.parent.mkdir(parents=True, exist_ok=True)
        part = out.with_name(out.stem + ".part.mp4")
        pr = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", "1920x1080", "-r", "30", "-i", "-",
                               "-i", str(wavp), "-vf", vf, "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", "-preset", "medium", "-r", "30",
                               "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-shortest", "-movflags", "+faststart", str(part)], stdin=subprocess.PIPE)
        n = len(self.frames)
        for k in range(int(total * 30)):
            f = self.frames[k % n]
            fp = sl.frame_patch(self.patches, self.Mb, k / 30, tl)
            if fp is not None:
                P, A = fp
                Wm = self.Ws[k % n].astype(np.float64)
                o = np.array([x0, y0], np.float64)
                M = np.hstack([Wm[:, :2], (Wm[:, :2] @ o + Wm[:, 2] - o)[:, None]])
                Pw = cv2.warpAffine(P, M, (w_, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)
                Aw = cv2.warpAffine(A, M, (w_, h), flags=cv2.INTER_LINEAR, borderValue=0)[..., None]
                f = f.copy()
                f[y0:y1, x0:x1] = np.clip(f[y0:y1, x0:x1].astype(np.float32) * (1 - Aw) + Pw * Aw, 0, 255).astype(np.uint8)
            pr.stdin.write(f.tobytes())
        pr.stdin.close()
        if pr.wait():
            raise RuntimeError("ffmpeg failed")
        os.replace(part, out)


def probe(p):
    return round(float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                                      capture_output=True, text=True, check=True).stdout), 2)


def make_pip(key):
    c = ANCHORS[key]
    out = MEDIA / c["pip"]
    if out.exists():
        return
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", c["loop"], "-an", "-vf", "scale=854:480", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-crf", "20", "-r", "30", "-movflags", "+faststart", str(out)], check=True)


def run(dog_keys, limit):
    lines = json.loads((ROOT / "dogs/config/anchor_lines.json").read_text(encoding="utf-8"))
    callers, skipped = roster()
    for key in dog_keys:
        make_pip(key)
        sfile = MEDIA / f"state_{key}.json"
        state = json.loads(sfile.read_text()) if sfile.exists() else {}
        todo, dog = [], None
        c = ANCHORS[key]
        for kind, cid, i, rel, text in jobs(key, lines, callers, limit):
            h = hashlib.sha1(json.dumps([key, kind, text, c["voice"], c.get("speed"), c.get("ver", VERSION)]).encode()).hexdigest()[:12]
            if (MEDIA / rel).exists() and state.get(rel, {}).get("hash") == h:
                continue
            todo.append((kind, rel, text, h))
        print(f"[{key}] {len(todo)} clips to render", flush=True)
        for kind, rel, text, h in todo:
            dog = dog or Dog(key)
            t = time.time()
            dog.clip(text, MEDIA / rel, kind)
            state[rel] = {"hash": h, "text": text, "duration_s": probe(MEDIA / rel)}
            sfile.write_text(json.dumps(state, indent=1), encoding="utf-8")
            print(f"[{key}] {rel} {state[rel]['duration_s']}s in {time.time() - t:.0f}s", flush=True)
    if skipped:
        print("skipped callers (bad name):", skipped)


def manifest():
    lines = json.loads((ROOT / "dogs/config/anchor_lines.json").read_text(encoding="utf-8"))
    callers, skipped = roster()
    man = {"schema": "bestiary.anchors.v1", "media_root": "C:/dogs-work/anchors", "anchors": {}}
    for key, c in ANCHORS.items():
        sfile = MEDIA / f"state_{key}.json"
        state = json.loads(sfile.read_text()) if sfile.exists() else {}
        a = {"display_name": c["display"], "technical_id": c["tech"],
             "voice": "bark_caption" if c["voice"] == "bark_caption" else "kokoro:" + c["voice"],
             "pip_loop": c["pip"], "intros": {}, "outros": []}
        for kind, cid, i, rel, text in jobs(key, lines, callers):
            if rel not in state or not (MEDIA / rel).exists():
                continue
            e = {"file": rel, "duration_s": probe(MEDIA / rel), "caption": text}
            (a["intros"].setdefault(cid, []) if kind == "intro" else a["outros"]).append(e)
        man["anchors"][key] = a
    (ROOT / "dogs/manifests/anchors.json").write_text(json.dumps(man, indent=1, ensure_ascii=False), encoding="utf-8")
    print("manifest written; skipped callers:", skipped)


if __name__ == "__main__":
    arg = lambda k: sys.argv[sys.argv.index(k) + 1] if k in sys.argv else None
    d = arg("--dog") or "both"
    keys = list(ANCHORS) if d == "both" else [d]
    if "--manifest" not in sys.argv:
        run(keys, int(arg("--limit")) if arg("--limit") else None)
    if "--dog" not in sys.argv or "--manifest" in sys.argv:  # per-dog worker runs skip the manifest; write it once at the end
        manifest()
