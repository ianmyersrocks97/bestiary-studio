"""Build dogs/manifests/clip_tags.json + clips.json from segments_*.json + hand tags (from contact sheets).
Tag letters: I idle G gesture R reaction H human_body_in_frame O hands_only U upside_down F reflection
B motion_blur S green_screen A usable_anchor. Run before clip_videos.py cut (cut rotates U segments 180).
usage: build_clips_manifest.py [--tags-only]"""
import glob, hashlib, json, os, subprocess, sys

ROOT = "C:/dogs-work/clips"
M = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "manifests")
FFP = "C:/Users/ianmy/AppData/Local/Microsoft/WinGet/Packages/Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe/ffmpeg-9.0-full_build/bin/ffprobe.exe"
L = dict(I="idle", G="gesture", R="reaction", H="human_body_in_frame", O="hands_only", U="upside_down",
         F="reflection", B="motion_blur", S="green_screen", A="usable_anchor")

PINK = "pink robe over navy pinstripe shirt"
VID = {
    "173248591": dict(identity="plate", outfit="none (empty desk; pink robe + dark shirt lying on desk, mug)",
                      camera="handheld/tilting, glass-top wood desk, teal green screen, white door",
                      notes="No dog. Handheld plate that drifts/tilts, not locked-off; contains robe, shirt and mug props."),
    "173427071": dict(identity="corgi", outfit=PINK, camera="A: low locked camera, glass-top wood desk, teal green screen",
                      notes="Dog mostly lying/slumped on desk; owner (shirtless) in frame a lot. Basset appears beside corgi late."),
    "183506636": dict(identity="corgi", outfit=PINK, camera="A: low locked camera, glass-top wood desk, teal green screen",
                      notes="Same outfit/setup as 173427071. Dog leans/lies; little true seated idle. Desk empty at end."),
    "185054441": dict(identity="corgi", outfit="navy jacket over light-blue shirt", camera="B: slate-dark desk, vivid green screen, hedge left, mug right",
                      notes="Most upright seated corgi; most saturated green."),
    "190637556": dict(identity="corgi", outfit="grey tweed blazer over black shirt", camera="B: slate-dark desk, mint green screen, hedge left, mug right",
                      notes="Owner strips/dresses dog at start and end."),
    "191910187": dict(identity="corgi", outfit="brown robe over pink/white striped shirt", camera="B: slate-dark desk, mint green screen, hedge left, mug right",
                      notes="Strong gesture clips (paper, mug, waving hands)."),
    "203213817": dict(identity="basset", outfit="maroon knit sweater + orange/black trucker cap", camera="C: handheld, glass desk, plant wall, props; from ~100 s camera aimed DOWN at glass, rotated 180 (upside-down)",
                      notes="After ~100 s dog is only a reflection; hands deal cards."),
    "204641455": dict(identity="basset", outfit="grey-brown knit sweater + Brooklyn NYC cap (also bare-headed)", camera="C: handheld, glass desk, plant wall; from ~65 s aimed down at glass, rotated 180",
                      notes="Same upside-down glass-desk pattern; dog in reflection, hands with cards/trophy."),
    "205437203": dict(identity="basset", outfit="dark tweed jacket + white cap (also bare-headed)", camera="C: handheld, glass desk, plant wall, props; stable framing",
                      notes="Owner torso/arms in frame placing cap for first ~45 s."),
    "205632378": dict(identity="basset", outfit="maroon Lakers cap (sweater unclear)", camera="C: handheld; 120 fps source; almost entirely aimed straight down at glass desk, text upright (NOT rotated)",
                      notes="Only last ~minute looks at dog directly; elsewhere dog is an inverted reflection in the glass."),
}
T = {}


def t(ts, spec):
    for k, (v, n) in spec.items():
        T[f"{ts}_{k}"] = (v, n)


t("173427071", {"01": ("RHS", "lying dog, owner in frame"), "02": ("RHS", "lying dog, owner in frame"), "03": ("IS", "dog lying slumped"),
                "04": ("GOSA", "dog upright facing camera, reads paper, turns"), "05": ("IS", "dog lying"),
                "06": ("GOSA", "leaning on desk, face clear, hands on desk"), "07": ("GOS", "dog low, paper flick"),
                "08": ("GOS", "paper flick, dog low"), "09": ("GOS", "dog drops head"), "10": ("GOS", "second dog (basset) peeks in")})
t("183506636", {"01": ("RHS", "dog upright but owner head behind"), "02": ("GROS", "paper flying across dog face"), "03": ("ROS", "paper over face"),
                "04": ("ROSA", "head up facing camera, paper flicks"), "05": ("ROS", "dog lying, tongue out"), "06": ("ROS", "dog lying"),
                "07": ("IS", "dog gone, empty desk + robe: reject")})
t("185054441", {"01": ("GOS", "owner arm pulling jacket over dog"), "02": ("GHS", "owner face behind dog at end"), "03": ("GOS", "paper covers face"),
                "04": ("IOSA", "seated facing camera, hands on desk"), "05": ("GOS", "paper covers face mid-clip"), "06": ("GOSBA", "head bob; brief blur"),
                "07": ("IOSA", "seated facing camera, calm"), "08": ("GOS", "dog turns away/lies down")})
t("190637556", {"01": ("GHS", "owner lying across desk"), "02": ("RHSB", "owner tossing jacket, arm in frame"), "03": ("GOSA", "seated, hand on mug, paper"),
                "04": ("GOSB", "jacket thrown in first second, then ok"), "05": ("GOS", "paper covers face"), "06": ("GOSA", "thumbs-up gesture"),
                "07": ("GOSA", "both hands waving"), "08": ("RHSB", "owner head + jacket at end")})
t("191910187", {"01": ("RHSB", "owner pulling robe off dog"), "02": ("GOSA", "seated, reading paper"), "03": ("ROS", "paper partly covers face"),
                "04": ("GOSA", "hands gesturing, face clear"), "05": ("GOSA", "hand wave, paper flick"), "06": ("GOSA", "lifts mug"),
                "07": ("GOSA", "mug and paper"), "08": ("ROSB", "robe flung over dog"), "09": ("GOS", "head down on desk"),
                "10": ("RHS", "owner bent over in frame")})
t("203213817", {"01": ("IA", "seated facing camera, trucker cap, lamp changes colour"), "02": ("I", "head turned away/down"), "03": ("G", "dog close, turned away"),
                "04": ("I", "head resting on desk"), "05": ("IUF", "camera aimed down, rotated 180; dog reflection"), "06": ("IUF", "same, almost empty"),
                "07": ("RUFO", "reflection, hands + cart toy"), "08": ("RUFO", "hands lay cards, dog reflection"), "09": ("RUFO", "hands + cards, dog reflection"),
                "10": ("IUFO", "hands + cards"), "11": ("GUFO", "hands with cart toy, dog reflection")})
t("204641455", {"01": ("I", "profile, sweater, no cap; looking right"), "02": ("IH", "Brooklyn cap, facing camera, owner torso/arm at right"),
                "03": ("G", "extreme close-up head down"), "04": ("RUF", "dog in glass reflection, rotated 180"), "05": ("IUF", "faint reflection"),
                "06": ("RUF", "dog head in reflection"), "07": ("IUF", "trophy and Ouija only"), "08": ("RUFO", "hands + trophy"),
                "09": ("IUFO", "hands + trophy"), "10": ("RUFO", "hands + trophy"), "11": ("RUFO", "hands deal cards"), "12": ("IUFO", "cards + trophy")})
t("205437203", {"01": ("IH", "owner torso + arm placing cap"), "02": ("IH", "owner torso + arm placing cap"),
                "03": ("IOA", "white cap, dark tweed, faces camera by end; hand at top-left")})
t("205632378", {"01": ("IF", "glass desk, faint reflection"), "02": ("RFO", "dog reflection, mallet"), "03": ("RFO", "hands + cards"),
                "04": ("RFO", "hands, lime paper"), "05": ("GFO", "lime paper, dog reflection edge"), "06": ("IF", "lime paper only"),
                "07": ("IF", "props only"), "08": ("GF", "props, owner reflection"), "09": ("IF", "props only"),
                "10": ("GHF", "owner reflected torso + dog"), "11": ("GHF", "owner reflected torso"), "12": ("GHF", "owner + dog reflected"),
                "13": ("IHF", "owner sweater reflected"), "14": ("RFO", "hands with watches"), "15": ("RFO", "hand + dog reflection"),
                "16": ("RFO", "hands + cards"), "17": ("IOA", "Lakers cap, seated, faces camera; hand at top-right")})


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 24), b""):
            h.update(b)
    return h.hexdigest()


def main():
    shas = {}
    if os.path.exists(f"{ROOT}/sha256.txt"):
        for line in open(f"{ROOT}/sha256.txt"):
            h, n = line.split(None, 1)
            shas[n.strip().lstrip("*")] = h
    segs = {}
    for f in sorted(glob.glob(f"{ROOT}/segments_*.json")):
        segs.update(json.load(open(f)))
    tags = {k: [L[c] for c in v] for k, (v, n) in T.items()}
    json.dump({k: {"tags": tags[k], "note": T[k][1]} for k in T}, open(f"{M}/clip_tags.json", "w"), indent=1)
    if "--tags-only" in sys.argv:
        return
    out = {"videos": [], "outfit_counts": {}}
    for ts, v in VID.items():
        raw = f"{ROOT}/raw/PXL_20260820_{ts}.mp4"
        pr = json.loads(subprocess.check_output([FFP, "-v", "error", "-select_streams", "v:0", "-show_entries",
                                                 "stream=r_frame_rate,width,height:format=duration", "-of", "json", raw]))
        num, den = pr["streams"][0]["r_frame_rate"].split("/")
        name = os.path.basename(raw)
        rec = dict(filename=name, drive_file_name=name, size_bytes=os.path.getsize(raw), sha256=shas.get(name) or sha(raw),
                   duration_s=round(float(pr["format"]["duration"]), 2), fps=round(int(num) / int(den), 2),
                   resolution=f'{pr["streams"][0]["width"]}x{pr["streams"][0]["height"]}', **v, segments=[])
        for sg in segs[ts]["segments"]:
            k = f"{ts}_{sg['nn']}"
            tg = tags.get(k, [])
            if v["identity"] == "plate":
                tg = ["idle", "green_screen"]
            rec["segments"].append(dict(file=f"{ROOT}/cut/{v['identity']}/{k}.mp4", start_s=sg["start_s"], end_s=sg["end_s"], tags=tg,
                                        outfit=v["outfit"], note=T.get(k, ("", ""))[1], proxy_rotated_180="upside_down" in tg))
        out["videos"].append(rec)
        if v["identity"] != "plate":
            out["outfit_counts"].setdefault(v["identity"], {}).setdefault(v["outfit"], []).append(ts)
    out["outfit_counts"] = {i: {"count": len(d), "outfits": d} for i, d in out["outfit_counts"].items()}
    out["segment_count"] = sum(len(r["segments"]) for r in out["videos"])
    out["usable_anchor_count"] = {i: sum("usable_anchor" in s["tags"] for r in out["videos"] if r["identity"] == i for s in r["segments"])
                                  for i in ("corgi", "basset")}
    json.dump(out, open(f"{M}/clips.json", "w"), indent=1)
    print(out["segment_count"], out["usable_anchor_count"], {i: d["count"] for i, d in out["outfit_counts"].items()})


main()
