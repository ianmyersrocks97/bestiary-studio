"""Propose + cut tagged-able segments from raw dog phone videos.

usage: python clip_videos.py [analyze|cut|sheet|all] [video-ts ...]
 analyze: decode 3 fps gray, motion/cut features -> C:/dogs-work/clips/analysis/<ts>.npz
          + proposed segments -> C:/dogs-work/clips/segments_<ts>.json
 cut:     export 720p H.264+AAC proxies to C:/dogs-work/clips/cut/<identity>/<ts>_<nn>.mp4
 sheet:   per-video contact sheet (3 thumbs/segment) -> C:/dogs-work/clips/sheets/<ts>.jpg
Originals are never touched. Orientation fix per video via META[ts]["vf"] (ffmpeg filter).
"""
import glob, json, os, subprocess, sys
import numpy as np
from PIL import Image, ImageDraw

FF = "C:/Users/ianmy/AppData/Local/Microsoft/WinGet/Packages/Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe/ffmpeg-9.0-full_build/bin/ffmpeg.exe"
ROOT = "C:/dogs-work/clips"
RAW, CUT, ANA, SHEETS = (f"{ROOT}/{d}" for d in ("raw", "cut", "analysis", "sheets"))
FPS, W, H = 3, 320, 180

# identity per video (verified by eye from scout sheets); vf = orientation fix if needed
META = {
    "173248591": {"id": "plate"},
    "173427071": {"id": "corgi"}, "183506636": {"id": "corgi"}, "185054441": {"id": "corgi"},
    "190637556": {"id": "corgi"}, "191910187": {"id": "corgi"},
    "203213817": {"id": "basset"}, "204641455": {"id": "basset"},
    "205437203": {"id": "basset"}, "205632378": {"id": "basset"},
}
try:  # per-video overrides discovered after viewing (rotation etc.)
    for k, v in json.load(open(os.path.join(os.path.dirname(__file__), "..", "manifests", "clip_meta_override.json"))).items():
        META[k].update(v)
except FileNotFoundError:
    pass


_TF = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "manifests", "clip_tags.json")
TAGS = json.load(open(_TF)) if os.path.exists(_TF) else {}


def load_segs():
    out = {}
    for f in sorted(glob.glob(f"{ROOT}/segments_*.json")):
        out.update(json.load(open(f)))
    return out


def ts_of(p):
    return os.path.basename(p)[13:-4]


def raw_path(ts):
    return f"{RAW}/PXL_20260820_{ts}.mp4"


def decode(ts):
    cmd = [FF, "-v", "error", "-i", raw_path(ts), "-vf", f"fps={FPS},scale={W}:{H},format=gray",
           "-f", "rawvideo", "-"]
    buf = subprocess.run(cmd, capture_output=True, check=True).stdout
    return np.frombuffer(buf, np.uint8).reshape(-1, H, W)


def features(fr):
    f = fr.astype(np.int16)
    d = np.abs(f[1:] - f[:-1])
    d = np.concatenate([d[:1] * 0, d])
    mag = d.mean((1, 2))
    area = (d > 25).mean((1, 2))
    desk = d[:, int(H * .55):, :].mean((1, 2))
    head = d[:, int(H * .12):int(H * .55), int(W * .2):int(W * .8)].mean((1, 2))
    top = d[:, :int(H * .22), :].mean((1, 2))  # man's head/torso reaches here; dog/hands do not
    return mag, area, desk, head, top


def propose(ts, mag, area, desk, head, top):
    n = len(mag)
    relaxed = META[ts]["id"] == "basset"
    cuts = np.where(mag > (45 if META[ts]["id"] == "basset" else 22))[0]  # hard cut / camera jerk
    plan = [("idle", 8, 6, 8), ("gesture", 6, 6, 5), ("reaction", 6, 6, 5)]
    taken = np.zeros(n, bool)
    segs = []
    for kind, dur, k, gap in plan:
        L = dur * FPS
        cand = []
        for s in range(1, n - L, FPS):  # 1 s step
            e = s + L
            if any(s < c <= e - 1 for c in cuts):
                continue
            a, m, dk, hd = area[s:e].mean(), mag[s:e].mean(), desk[s:e].mean(), head[s:e].mean()
            if relaxed:  # basset: handheld camera moves everything, so only cut-free + modest area
                if a > 0.7:
                    continue
            elif a > 0.25 or top[s:e].max() > 6:  # big change / activity at top = person walking/dressing
                continue
            if kind == "idle":
                score = -m if (relaxed or a < 0.01) else None
            elif kind == "gesture":
                score = dk - 0.5 * hd if dk > 1.2 * hd and dk > 1.5 else None
            else:
                score = hd - 0.5 * dk if hd > 1.2 * dk and hd > 1.5 else None
            if score is not None:
                cand.append((score, s, e))
        cand.sort(reverse=True)
        got = 0
        for score, s, e in cand:
            lo, hi = max(0, s - gap * FPS), min(n, e + gap * FPS)
            if taken[lo:hi].any():
                continue
            taken[s:e] = True
            segs.append({"kind": kind, "start_s": round(s / FPS, 2), "end_s": round(e / FPS, 2),
                         "area": round(float(area[s:e].mean()), 4), "mag": round(float(mag[s:e].mean()), 2)})
            got += 1
            if got == k:
                break
    segs.sort(key=lambda x: x["start_s"])
    for i, sg in enumerate(segs, 1):
        sg["nn"] = f"{i:02d}"
    return segs


def analyze(tss):
    os.makedirs(ANA, exist_ok=True)
    for ts in tss:
        fr = decode(ts)
        mag, area, desk, head, top = features(fr)
        np.savez_compressed(f"{ANA}/{ts}.npz", mag=mag, area=area, desk=desk, head=head, top=top)
        if META[ts]["id"] == "plate":
            segs = [{"kind": "idle", "start_s": 0.0, "end_s": round(len(fr) / FPS, 2), "nn": "01", "area": 0, "mag": 0}]
        else:
            segs = propose(ts, mag, area, desk, head, top)
        allsegs = {}
        allsegs[ts] = {"identity": META[ts]["id"], "frames_at_3fps": len(fr), "segments": segs}
        print(ts, len(fr), "segments:", len(segs), flush=True)
        json.dump(allsegs, open(f"{ROOT}/segments_{ts}.json", "w"), indent=1)


def seg_path(ts, sg):
    return f"{CUT}/{META[ts]['id']}/{ts}_{sg['nn']}.mp4"


def cut(tss):
    allsegs = load_segs()
    for ts in tss:
        for sg in allsegs[ts]["segments"]:
            out = seg_path(ts, sg)
            if os.path.exists(out):
                continue
            # segments tagged upside_down (camera rotated 180) get fixed in the proxy
            tg = TAGS.get(f"{ts}_{sg['nn']}", {}).get("tags", [])
            vf = ",".join(filter(None, [META[ts].get("vf"), "hflip,vflip" if "upside_down" in tg else "", "scale=1280:720"]))
            os.makedirs(os.path.dirname(out), exist_ok=True)
            subprocess.run([FF, "-v", "error", "-y", "-ss", str(sg["start_s"]), "-i", raw_path(ts),
                            "-t", str(round(sg["end_s"] - sg["start_s"], 2)), "-vf", vf, "-r", "30",
                            "-c:v", "libx264", "-crf", "24", "-preset", "veryfast", "-pix_fmt", "yuv420p",
                            "-c:a", "aac", "-b:a", "96k", out], check=True)
        print("cut", ts, flush=True)


def thumb(ts, t):
    vf = ",".join(filter(None, [META[ts].get("vf"), f"scale={W}:{H}"]))
    r = subprocess.run([FF, "-v", "error", "-ss", str(t), "-i", raw_path(ts), "-frames:v", "1", "-vf", vf,
                        "-f", "image2pipe", "-vcodec", "bmp", "-"], capture_output=True)
    import io
    return Image.open(io.BytesIO(r.stdout)).convert("RGB")


def sheet(tss):
    os.makedirs(SHEETS, exist_ok=True)
    allsegs = load_segs()
    for ts in tss:
        segs = allsegs[ts]["segments"]
        cols = 2  # segments per row, 3 thumbs each
        rows = (len(segs) + cols - 1) // cols
        im = Image.new("RGB", (cols * 3 * W + (cols - 1) * 8, rows * (H + 14)), "black")
        d = ImageDraw.Draw(im)
        for i, sg in enumerate(segs):
            r, c = divmod(i, cols)
            x0, y0 = c * (3 * W + 8), r * (H + 14)
            d.text((x0 + 2, y0 + 1), f"{ts}_{sg['nn']} {sg['kind']} {sg['start_s']}-{sg['end_s']}s", fill="yellow")
            for j, f in enumerate((0.1, 0.5, 0.9)):
                t = sg["start_s"] + f * (sg["end_s"] - sg["start_s"])
                im.paste(thumb(ts, t), (x0 + j * W, y0 + 14))
        im.save(f"{SHEETS}/{ts}.jpg", quality=80)
        print("sheet", ts, im.size, flush=True)


if __name__ == "__main__":
    step = sys.argv[1] if len(sys.argv) > 1 else "all"
    tss = sys.argv[2:] or sorted(META)
    for s, fn in (("analyze", analyze), ("cut", cut), ("sheet", sheet)):
        if step in (s, "all"):
            fn(tss)
