"""Seamless desk-scene loops from raw costume footage.
usage: make_loops.py analyze|render|all [slug ...]   (media -> C:/dogs-work/loops)
"""
import json, subprocess, sys, os
FF = "C:/Users/ianmy/AppData/Local/Microsoft/WinGet/Packages/Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe/ffmpeg-9.0-full_build/bin/ffmpeg.exe"
RAW = "C:/dogs-work/clips/raw/PXL_20260820_%s.mp4"
OUT = "C:/dogs-work/loops"
MAN = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "manifests")
FPS, PRE, F = 30, 15, 14            # fps, pre-roll frames, crossfade frames
W, H = 1920, 1080
AW, AH = 256, 144                   # analysis size
# slug -> (identity, outfit text, source id, ROI x0,y0,x1,y1 normalised, keyed?)
CFG = {
 "navy_jacket":   ("corgi", "navy jacket over light-blue shirt", "185054441", (.2, .3, .8, .9), True),
 "grey_tweed":    ("corgi", "grey tweed blazer over black shirt", "190637556", (.2, .3, .8, .9), True),
 "brown_robe":    ("corgi", "brown robe over striped shirt", "191910187", (.2, .3, .8, .9), True),
 "pink_robe":     ("corgi", "pink robe over navy pinstripe shirt", "173427071", (.2, .3, .8, .9), True),
 "pink_robe_b":   ("corgi", "pink robe over navy pinstripe shirt", "183506636", (.2, .3, .8, .9), True),
 "trucker_cap":   ("basset", "maroon sweater + orange/black trucker cap", "203213817", (.25, .0, .75, .75), False),
 "white_cap":     ("basset", "dark tweed + white cap", "205437203", (.2, .1, .75, .8), False),
 "lakers_cap":    ("basset", "maroon Lakers cap", "205632378", (.25, .0, .75, .75), False),
}

# calm sub-windows chosen by eye where the manifest anchor holds a gesture / head-lift (white_cap runs just past the anchor end)
SEGOVR = {"grey_tweed": (54.3, 58.3)}

def decode(src, t0, dur, size=None, gray=False):
    """yield frames (fps-resampled) from raw file"""
    import numpy as np
    w, h = size or (W, H)
    vf = "fps=%d" % FPS + (",scale=%d:%d" % (w, h) if size else "")
    pf = "gray" if gray else "rgb24"
    p = subprocess.Popen([FF, "-v", "error", "-ss", "%.3f" % t0, "-t", "%.3f" % dur, "-i", src, "-vf", vf, "-f", "rawvideo", "-pix_fmt", pf, "-"],
                         stdout=subprocess.PIPE)
    n = w * h * (1 if gray else 3)
    while True:
        b = p.stdout.read(n)
        if len(b) < n: break
        yield np.frombuffer(b, np.uint8).reshape((h, w) if gray else (h, w, 3))
    p.stdout.close(); p.kill(); p.wait()

def segs(vid):
    m = json.load(open(os.path.join(MAN, "clips.json")))
    v = [x for x in m["videos"] if vid in x["filename"]][0]
    return [s for s in v["segments"] if "usable_anchor" in s["tags"]]

def analyze_seg(vid, seg, roi):
    import numpy as np, cv2
    t0 = max(0.0, seg["start_s"] - PRE / FPS); dur = seg["end_s"] - t0 + 0.05
    G = np.stack(list(decode(RAW % vid, t0, dur, (AW, AH), True))).astype(np.float32)
    n = len(G)
    x0, y0, x1, y1 = [int(round(v)) for v in (roi[0]*AW, roi[1]*AH, roi[2]*AW, roi[3]*AH)]
    R = G[:, y0:y1, x0:x1]
    fl = []                                     # flow t -> t+2, pooled to 8x6
    for t in range(n - 2):
        f = cv2.calcOpticalFlowFarneback(R[t].astype(np.uint8), R[t+2].astype(np.uint8), None, .5, 3, 15, 3, 5, 1.2, 0) / 2
        fl.append(cv2.resize(f, (8, 6), interpolation=cv2.INTER_AREA))
    fl = np.stack(fl); mag = np.linalg.norm(fl, axis=-1).mean((1, 2))
    cs = np.concatenate([[0], np.cumsum(mag)])
    S = [-14, -12, -10, -8, -6, -4, -2, -1, 0] if os.environ.get("PREDENSE") else [-14, -8, -4, -2, -1, 0, 1, 2]
    cands = []
    for i in range(14, n - 3 - 90 + 1):
        js = np.arange(i + 90, min(n - 3, i + 180) + 1)
        if len(js) == 0: continue
        D = np.zeros(len(js))
        for k in S:
            D += np.abs(R[i + k][None] - R[js + k]).mean((1, 2))
        D /= len(S)
        fd = np.array([np.linalg.norm(fl[i] - fl[j], axis=-1).mean() for j in js])
        mm = np.array([(cs[j] - cs[i]) / (j - i) for j in js])
        p95 = np.array([np.percentile(mag[i:j], 95) for j in js])
        sc = D + 20 * fd + float(os.environ.get("MOTW", 1)) * (10 * mm + 5 * p95)
        for a, j in enumerate(js):
            cands.append((float(sc[a]), i, int(j), float(D[a]), float(fd[a]), float(mm[a])))
    cands.sort()
    return t0, n, cands[:5]

def stab_transforms(frames, ref, roi):
    """cumulative affine ref->frame t from background features (dog ROI masked)"""
    import numpy as np, cv2
    sc = 4
    g = [cv2.cvtColor(cv2.resize(f, (W // sc, H // sc), interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2GRAY) for f in frames]
    mask = np.full(g[0].shape, 255, np.uint8)
    h, w = mask.shape
    mask[int(roi[1]*h):int(roi[3]*h), int(roi[0]*w):int(roi[2]*w)] = 0
    n = len(g); M = [np.eye(3) for _ in range(n)]
    def step(a, b):
        p = cv2.goodFeaturesToTrack(g[a], 300, .01, 8, mask=mask)
        if p is None: return np.eye(3)
        q, st, _ = cv2.calcOpticalFlowPyrLK(g[a], g[b], p, None)
        ok = st.ravel() == 1
        if ok.sum() < 8: return np.eye(3)
        A, _ = cv2.estimateAffinePartial2D(p[ok], q[ok], method=cv2.RANSAC, ransacReprojThreshold=1.5)
        return np.vstack([A, [0, 0, 1]]) if A is not None else np.eye(3)
    for t in range(ref + 1, n): M[t] = step(t - 1, t) @ M[t - 1]
    for t in range(ref - 1, -1, -1): M[t] = np.linalg.inv(step(t, t + 1)) @ M[t + 1]
    mx = max(np.hypot(m[0, 2], m[1, 2]) for m in M) * sc
    return M, sc, mx

def render(slug, vid, seg, i, j, t0, roi, keyed, idn, outfit):
    import numpy as np, cv2
    L = j - i
    frames = []
    for k, f in enumerate(decode(RAW % vid, t0, (j + 3) / FPS + .1)):
        if i - F <= k < j: frames.append(f.copy())
        if k >= j: break
    M, sc, mx = stab_transforms(frames, F, roi)
    stab = mx > 1.0
    if stab:
        for t, f in enumerate(frames):
            A = np.linalg.inv(M[t])[:2].copy(); A[:, 2] *= sc
            frames[t] = cv2.warpAffine(f, A, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    at = lambda k: frames[F + k].astype(np.float32)   # source frame i+k (k may be negative)
    out = []
    for k in range(L):
        w = max(0.0, (k - (L - F) + 1) / F); w = w * w * (3 - 2 * w)
        out.append(np.clip(at(k) * (1 - w) + at(k - L) * w + .5, 0, 255).astype(np.uint8) if w > 0 else frames[F + k])
    d = os.path.join(OUT, idn); os.makedirs(d, exist_ok=True)
    mp4 = os.path.join(d, slug + ".mp4"); px = os.path.join(d, slug + "_720p.mp4")
    x264 = ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-g", "30", "-x264-params", "open-gop=0:scenecut=0", "-movflags", "+faststart"]
    enc(out, mp4, 1920, 1080, x264 + ["-preset", "slow", "-crf", "15"])
    enc(out, px, 1280, 720, x264 + ["-preset", "medium", "-crf", "20"], scale=True)
    files = {"mp4": mp4, "proxy_720p": px}
    gs = [cv2.cvtColor(cv2.resize(o, (480, 270), interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2GRAY).astype(np.float32) for o in out]
    cons = [np.abs(gs[t + 1] - gs[t]).mean() for t in range(L - 1)]
    seam = float(np.abs(gs[0] - gs[-1]).mean()); med = float(np.median(cons))
    res = dict(identity=idn, outfit=outfit, slug=slug, source="PXL_20260820_%s.mp4" % vid, src_start_s=round(t0 + i / FPS, 3),
               src_end_s=round(t0 + j / FPS, 3), duration_s=round(L / FPS, 3), fps=FPS, seam_diff=round(seam, 3),
               median_consec_diff=round(med, 3), seam_score=round(seam / max(med, 1e-6), 2), stabilized=bool(stab),
               max_shake_px=round(float(mx), 2), crossfade_frames=F, files=files)
    if keyed:
        res["files"]["alpha_webm"], res["key"] = key_export(out, os.path.join(d, slug + "_alpha.webm"), None if vid in ("173427071", "183506636") else 800)
    np.save(os.path.join(OUT, "_t", slug + "_pair.npy"), np.stack([out[-1], out[0]]))
    cv2.imwrite(os.path.join(OUT, "_t", slug + "_mid.jpg"), cv2.cvtColor(cv2.resize(out[L // 2], (640, 360)), cv2.COLOR_RGB2BGR))
    return res

def enc(frames, path, w, h, args, scale=False):
    p = subprocess.Popen([FF, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "1920x1080", "-r", "30", "-i", "-"] +
                         (["-vf", "scale=%d:%d:flags=lanczos" % (w, h)] if scale else []) + args + ["-an", path], stdin=subprocess.PIPE)
    for f in frames: p.stdin.write(f.tobytes())
    p.stdin.close(); p.wait()

def key_export(out, path, force_y=None):
    import numpy as np, cv2
    med = np.median(np.stack([out[k] for k in range(0, len(out), 15)]), 0).astype(np.float32)
    s = (med[..., 1] - np.maximum(med[..., 0], med[..., 2])) / np.maximum(med[..., 1], 60)   # greenness ratio: robust to screen shading
    ss = float(np.percentile(s[int(.12 * H):int(.45 * H)], 90))   # screen greenness (camera A is pale)
    band = (s[int(.12 * H):int(.45 * H)] > .5 * ss).mean(0)
    on = np.r_[0, (band > .5).astype(int), 0]; d = np.diff(on)           # widest contiguous green run = the screen
    st, en = np.where(d == 1)[0], np.where(d == -1)[0]; k = int(np.argmax(en - st)); x0, x1 = int(st[k]) + 6, int(en[k]) - 6
    matte = np.zeros((H, W), np.float32); matte[:, x0:x1] = 1
    matte = cv2.GaussianBlur(matte, (0, 0), 1.5)
    keep = np.zeros((H, W), np.float32)
    if force_y: keep[force_y:] = 1                       # camera B: desk slab below this row is always opaque
    T0, T1 = .18 * ss, .55 * ss
    p = subprocess.Popen([FF, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", "1920x1080", "-r", "30", "-i", "-",
                          "-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p", "-b:v", "0", "-crf", "24", "-auto-alt-ref", "0", "-row-mt", "1", "-an", path], stdin=subprocess.PIPE)
    for n, o in enumerate(out):
        f = o.astype(np.float32)
        r, g, b = f[..., 0], f[..., 1], f[..., 2]
        a = np.maximum(np.clip((T1 - (g - np.maximum(r, b)) / np.maximum(g, 60)) / (T1 - T0), 0, 1), keep); a = a * a * (3 - 2 * a)
        a = cv2.GaussianBlur(a, (0, 0), .8)
        g2 = np.minimum(g, np.maximum(r, b) + 2)         # despill
        fr = np.dstack([r, g2, b, a * matte * 255]).clip(0, 255).astype(np.uint8)
        p.stdin.write(fr.tobytes())
        if n == len(out) // 2:
            cv2.imwrite(os.path.join(OUT, "_t", os.path.basename(path)[:-5] + "_key.png"), cv2.cvtColor(fr, cv2.COLOR_RGBA2BGRA))
    p.stdin.close(); p.wait()
    return path, {"matte_x": [x0, x1], "despill": "g=min(g,max(r,b)+2)", "alpha_ramp": [round(T0, 3), round(T1, 3)], "screen_ratio": round(ss, 3)}

def main():
    mode = sys.argv[1]; want = sys.argv[2:] or list(CFG)
    os.makedirs(os.path.join(OUT, "_t"), exist_ok=True)
    pj = os.path.join(OUT, "_t", "picks.json"); picks = json.load(open(pj)) if os.path.exists(pj) else {}
    for slug in want:
        idn, outfit, vid, roi, keyed = CFG[slug]
        if mode in ("analyze", "all"):
            best = None
            for seg in ([{"start_s": SEGOVR[slug][0], "end_s": SEGOVR[slug][1], "tags": []}] if slug in SEGOVR else segs(vid)):
                t0, n, c = analyze_seg(vid, seg, roi)
                print(slug, seg["start_s"], seg["end_s"], [tuple(round(x, 2) for x in z) for z in c[:2]], flush=True)
                if c and (best is None or c[0][0] < best[0]): best = (c[0][0], seg, t0, c[0][1], c[0][2])
            picks[slug] = dict(seg=best[1], t0=best[2], i=best[3], j=best[4], score=best[0])
            json.dump(picks, open(pj, "w"), indent=1)
        if mode in ("render", "all"):
            p = picks[slug]
            r = render(slug, vid, p["seg"], p["i"], p["j"], p["t0"], roi, keyed, idn, outfit)
            r["notes"] = "pick score %.2f" % p["score"]
            json.dump(r, open(os.path.join(OUT, "_t", slug + ".json"), "w"), indent=1)
            print(json.dumps(r), flush=True)

if __name__ == "__main__":
    main()
