"""Prove the registered dogs appear and SPEAK in the REAL Bestiary Studio Program window, and record it.
python -I dogs/tools/program_check.py --identity swag_sniffer|dog_02|all   (needs dogs/manifests/characters.json + dogs/work/data)

Path: Program STANDALONE (`build/BestiaryStudio.exe --program --session <dir>`) attached to a worker this script starts with
`--rehearsal --data-dir <out>/data`, a throw-away COPY of dogs/work/data plus one catalog scene (source mode refuses to start
without a scene). Never touches %LOCALAPPDATA%/BestiaryStudio or the owner's Director/worker. Exact text via PUT /v1/quotes (no LLM),
voiced by MOM Kokoro through Start Show (PUT /v1/performance enabled). Outputs in --out: <identity>.mp4 (video only; audio plays on the PC speakers),
<identity>_speech.png, <identity>_frames/, report.json. Windows only (gdigrab + ctypes window placement).
Note: gdigrab `title=` fails on this Unity window, so Program is pinned topmost at the screen origin and a desktop region is grabbed."""
import argparse, ctypes, glob, json, secrets, shutil, subprocess, sys, time, urllib.error, urllib.request
from ctypes import wintypes
from pathlib import Path

DOGS = Path(__file__).resolve().parents[1]
ROOT = DOGS.parent
EXE = ROOT / "build" / "BestiaryStudio.exe"
SCENE = "scene_36348729fdc2"  # Big Ben
TEXT = {"swag_sniffer": "Hello, this is Swag Sniffer. Please bring me treats right now.",
        "dog_02": "Hi, I am the corgi. Where are my treats? Hurry up, please!"}
STAGE = (221, 90, 738, 1010)  # stage panel inside the 960x1080 client area (measured on the first capture)
U = ctypes.windll.user32
U.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
U.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]


def wait_for(fn, what, timeout=120, step=.25):
    end = time.time() + timeout
    while time.time() < end:
        v = fn()
        if v:
            return v
        time.sleep(step)
    raise TimeoutError(what)


class Api:
    def __init__(self, base, token):
        self.base, self.h = base, {"Authorization": "Bearer " + token, "Content-Type": "application/json"}

    def call(self, path, body=None, method=None, raw=False):
        m = method or ("GET" if body is None else "POST")
        req = urllib.request.Request(self.base + path, data=None if body is None else json.dumps(body).encode(), headers=self.h, method=m)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                data = r.read()
                return data if raw else json.loads(data)
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"{m} {path} -> {e.code} {e.read().decode()[:300]}") from None


def program_hwnd(pid):
    found = []

    def cb(h, _):
        p = wintypes.DWORD()
        U.GetWindowThreadProcessId(h, ctypes.byref(p))
        c = ctypes.create_unicode_buffer(64)
        U.GetClassNameW(h, c, 64)
        if p.value == pid and c.value == "UnityWndClass":
            found.append(h)
        return True
    U.EnumWindows(ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(cb), 0)
    return found[0] if found else None


def place(hwnd):
    """Restore, pin topmost, client area (960x1080) at screen 0,0 (-8/-31 hides the invisible frame + caption of the 976x1119 window)."""
    U.ShowWindow(hwnd, 9)
    U.SetWindowPos(hwnd, wintypes.HWND(-1), -8, -31, 0, 0, 0x0001)
    U.SetForegroundWindow(hwnd)


def prepare_data(out):
    src, data = DOGS / "work" / "data", out / "data"
    if data.exists():
        shutil.rmtree(data)
    shutil.copytree(src, data, ignore=lambda d, names: [n for n in names if Path(d) == src and n in ("runtime.json", "token.txt", "worker.log")])
    assets, art = ROOT / "assets" / "bestiary", data / "assets"
    cat = json.loads((assets / "catalog.json").read_text(encoding="utf-8"))
    shutil.copy(assets / "catalog.json", art / "catalog.json")
    ids = set(next(s for s in cat["scenes"] if s["scene_id"] == SCENE)["sections"].values())
    for a in cat["assets"]:
        if a["asset_id"] in ids:
            (art / a["source_path"]).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(assets / a["source_path"], art / a["source_path"])
    shutil.copytree(assets / "locations" / SCENE, art / "locations" / SCENE)
    # the scene's foreground derivatives, merged into the copy's derivative manifest
    dman = json.loads((art / "derivatives" / "manifest.json").read_text())
    have = {d["derivative_id"] for d in dman}
    big = json.loads((assets / "derivatives" / "manifest.json").read_text(encoding="utf-8"))
    for sid in ids:
        if (assets / "derivatives" / sid).is_dir():
            shutil.copytree(assets / "derivatives" / sid, art / "derivatives" / sid, dirs_exist_ok=True)
            dman += [d for d in big if d["source_asset_id"] == sid and d["derivative_id"] not in have]
    (art / "derivatives" / "manifest.json").write_text(json.dumps(dman, indent=1))
    rt = data / "art" / "runtime.json"
    j = json.loads(rt.read_text())
    j["config"].update(asset_dir=art.as_posix(), source_mode=False)
    rt.write_text(json.dumps(j))
    return data


def motion(ff, mp4, outdir, t0, t1):
    """Mean abs pixel change of the stage between consecutive 10 fps frames: speech window vs the first second (idle)."""
    import numpy as np
    from PIL import Image
    shutil.rmtree(outdir, ignore_errors=True)
    outdir.mkdir()
    subprocess.run([ff, "-y", "-loglevel", "error", "-i", str(mp4), "-vf", "fps=10", str(outdir / "f_%03d.png")], check=True)
    arr = [np.asarray(Image.open(f).convert("L").crop(STAGE), dtype=np.float32) for f in sorted(outdir.glob("f_*.png"))]
    d = [float(np.abs(a - b).mean()) for a, b in zip(arr, arr[1:])]
    sp = d[int(t0 * 10):int(t1 * 10)]
    return {"frames": len(arr), "mean_diff_first_0.9s": round(sum(d[:9]) / 9, 3), "mean_diff_speech": round(sum(sp) / max(len(sp), 1), 3), "max_diff": round(max(d), 3)}


def run_identity(api, ff, ident, hwnd, out, secs, offset):
    ch = next(c for c in json.loads((DOGS / "manifests" / "characters.json").read_text())["characters"] if c["identity_id"] == ident)
    cid = ch["character_id"]
    st = api.call("/v1/state")
    if st["active_character_id"]:
        api.call("/v1/performance", {"enabled": False}, "PUT")
        api.call("/v1/command", {"command": "end", "session_id": st["session_id"], "character_id": st["active_character_id"]})
    api.call("/v1/quotes", {"character_id": cid, "quotes_text": TEXT[ident], "source": "dogs program_check"}, "PUT")
    q = api.call("/v1/command", {"command": "queue", "character_id": cid})["state"]
    api.call("/v1/command", {"command": "answer", "character_id": cid, "attempt_id": q["pending_attempt_id"]})
    prog = api.call("/v1/program")
    assert prog["character_id"] == cid and prog["call_state"] == "connected", prog
    api.call("/v1/performance", {"shuffle_cast": False}, "PUT")
    place(hwnd)
    time.sleep(3)  # Program attaches the new caller and draws the stage before speech starts
    api.call("/v1/performance", {"enabled": True}, "PUT")
    seg = wait_for(lambda: next(iter(api.call("/v1/program").get("audio_segments") or []), None), "audio segment", 180)
    place(hwnd)
    mp4 = out / f"{ident}.mp4"
    rec = subprocess.Popen([ff, "-y", "-loglevel", "error", "-f", "gdigrab", "-framerate", "30", "-offset_x", "0", "-offset_y", "0",
                            "-video_size", "960x1080", "-i", "desktop", "-t", str(secs), "-c:v", "libx264", "-preset", "veryfast",
                            "-crf", "20", "-pix_fmt", "yuv420p", str(mp4)])
    timing = seg.get("phoneme_timing") or []
    rec.wait()
    # /v1/audio/segment is one-shot (Program fetches it); fetching it here would steal it and silence Program, so the mp4 is video-only.
    # Program acknowledging the segment proves it fetched and played the audio.
    sid = seg["segment_id"]
    cur = lambda: next((s for s in api.call("/v1/program")["audio_segments"] if s["segment_id"] == sid), {"segment_id": sid, "acknowledged": True})
    try:  # a line longer than the recording is still playing: wait for Program to finish it before judging the ack
        seg = wait_for(lambda: (lambda s: s if s.get("acknowledged") else None)(cur()), "playback ack", 30)
    except Exception:
        seg = cur()
    dur = (seg.get("duration_ms") or 8000) / 1000
    still = out / f"{ident}_speech.png"
    subprocess.run([ff, "-y", "-loglevel", "error", "-ss", str(min(offset + dur / 2, secs - 1)), "-i", str(mp4), "-frames:v", "1", str(still)], check=True)
    return {"identity": ident, "character_id": cid, "text": TEXT[ident], "segment_id": seg["segment_id"], "duration_ms": seg.get("duration_ms"),
            "phoneme_timing_entries": len(timing), "visemes_in_timing": sorted({t.get("viseme") for t in timing}), "program_acknowledged_audio": seg.get("acknowledged"),
            "mp4": str(mp4), "still": str(still), "motion": motion(ff, mp4, out / f"{ident}_frames", offset, offset + dur)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--identity", default="all", choices=["swag_sniffer", "dog_02", "all"])
    ap.add_argument("--out", default="C:/dogs-work/program")
    ap.add_argument("--seconds", type=int, default=12)
    ap.add_argument("--audio-offset", type=float, default=.4, help="approx seconds from recording start to speech start (for the mid-speech still / motion window)")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    if "bestiarystudio.exe" in subprocess.run(["tasklist"], capture_output=True, text=True).stdout.lower():
        sys.exit("BestiaryStudio.exe already running - not touching it; close it first.")
    ff = glob.glob("C:/Users/ianmy/**/ffmpeg-*/bin/ffmpeg.exe", recursive=True)[0]
    data = prepare_data(out)
    sess = out / "session"
    shutil.rmtree(sess, ignore_errors=True)
    sess.mkdir()
    (sess / "token").write_text(secrets.token_hex(32))
    worker = subprocess.Popen([sys.executable, str(ROOT / "worker" / "server.py"), "--rehearsal", "--port", "0", "--token-file", str(sess / "token"),
                               "--runtime-info", str(sess / "runtime.json"), "--data-dir", str(data)], stdout=open(out / "worker.log", "w"), stderr=subprocess.STDOUT)
    prog = api = None
    try:
        wait_for(lambda: (sess / "runtime.json").exists(), "worker start", 60)
        api = Api(json.loads((sess / "runtime.json").read_text())["base_url"], (sess / "token").read_text())
        api.call("/v1/art/activate-scene", {"scene_id": SCENE})
        rt = api.call("/v1/art/source-mode", {"enabled": True})
        assert rt["source_mode"] and len(rt["characters"]) == 2 and not rt["issues"], rt["issues"]
        api.call("/v1/settings", {"voice_backend": "mom_kokoro", "voice_rehearsal_enabled": True}, "PUT")
        prog = subprocess.Popen([str(EXE), "--program", "--session", str(sess)], stdout=open(out / "program.log", "w"), stderr=subprocess.STDOUT)
        hwnd = wait_for(lambda: program_hwnd(prog.pid), "Program window", 60)
        time.sleep(4)
        results = []
        for ident in (["swag_sniffer", "dog_02"] if a.identity == "all" else [a.identity]):
            results.append(run_identity(api, ff, ident, hwnd, out, a.seconds, a.audio_offset))
            print(json.dumps(results[-1], indent=1))
        (out / "report.json").write_text(json.dumps(results, indent=1))
    finally:
        if prog:
            prog.terminate()
        if api:
            try:
                api.call("/v1/command", {"command": "shutdown"})
            except Exception:
                pass
        time.sleep(1)
        worker.terminate()


if __name__ == "__main__":
    main()
