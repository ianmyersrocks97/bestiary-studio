"""Register both dogs through the real Bestiary worker routes on an ISOLATED data dir (dogs/work/data).
python -I dogs/tools/register.py [--fresh]  -> dogs/manifests/characters.json
Registers the v2 (real-pixel) sheets from dogs/work/sheets (build them first with mouths.py).
--fresh wipes the isolated data dir (C:/dogs-work/data) first; make sure no worker is running on it.
Never touches %LOCALAPPDATA%/BestiaryStudio: the worker is started with --data-dir dogs/work/data and the art root is
pointed at dogs/work/data/assets via /v1/art/configure before anything is written."""
import json
import secrets
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

DOGS = Path(__file__).resolve().parents[1]
ROOT = DOGS.parent
DATA = (DOGS / "work" / "data").resolve()  # dogs/work is a junction to C: (D: was full 25 Nov); resolve() avoids the worker symlink guard
PY = sys.executable
IDS = {"swag_sniffer": {"display_name": "Swag Sniffer",
                        "persona": "Swag Sniffer — DRAFT. Seated alien anchor of the MOM Inc Bestiary show whose head is a real basset hound's; introduces callers, listens, comments. Voice/persona to be finalized by owner."},
       "dog_02": {"display_name": "Corgi (dog_02)",
                  "persona": "Corgi (dog_02) — DRAFT preview character. Name, role and voice unassigned by owner."}}
VISEMES = ["AI", "E", "O", "MBP", "FV", "L", "TH", "REST"]


class Api:
    def __init__(self, base, token):
        self.base, self.h = base, {"Authorization": "Bearer " + token, "Content-Type": "application/json"}

    def call(self, path, body=None):
        req = urllib.request.Request(self.base + path, data=None if body is None else json.dumps(body).encode(), headers=self.h)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"{path} -> {e.code} {e.read().decode()[:300]}") from None


def connect():
    """Start the rehearsal worker on the isolated data dir (or reuse the one this script started)."""
    DATA.mkdir(parents=True, exist_ok=True)
    tok, info = DATA / "token.txt", DATA / "runtime.json"
    if info.exists() and tok.exists():
        try:
            rt = json.loads(info.read_text())
            api = Api(rt["base_url"], tok.read_text().strip())
            api.call("/v1/art/status")
            return api, None
        except Exception:
            info.unlink(missing_ok=True)
    tok.write_text(secrets.token_urlsafe(48))
    proc = subprocess.Popen([PY, str(ROOT / "worker" / "server.py"), "--token-file", str(tok), "--runtime-info", str(info),
                             "--rehearsal", "--data-dir", str(DATA)], stdout=open(DATA / "worker.log", "w"), stderr=subprocess.STDOUT)
    for _ in range(240):
        if info.exists():
            break
        time.sleep(.5)
    rt = json.loads(info.read_text())
    return Api(rt["base_url"], tok.read_text().strip()), proc


def crop(px, sz, total):  # normalized so art_derivatives._crop_im lands exactly on the pixel box
    return (px + .0005) / total, (sz - .501) / total


def register(api, ident):
    cfg = json.loads((DOGS / "config" / f"{ident}.face.json").read_text(encoding="utf-8"))
    lay = json.loads((DOGS / "work/sheets" / f"{ident}.layout.json").read_text())
    cw, ch = lay["sheet_size"]
    bw, bh = lay["body_box_px"][2:]
    asset = api.call("/v1/art/custom", {"path": str(DOGS / "work/sheets" / f"{ident}.png"), "display_name": IDS[ident]["display_name"]})
    aid = asset["asset_id"]
    _, w = crop(0, bw, cw)
    body = api.call("/v1/art/derive", {"asset_id": aid, "crop": [0.0, 0.0, w, 1.0], "mask": {"mode": "none"}, "kind": "character"})
    assert (body["width"], body["height"]) == (bw, bh), ("body trim moved the rect space", body["width"], body["height"], bw, bh)
    mouths = {}
    for v in VISEMES:
        x, y, mw, mh = lay["sprites"][v]
        (fx, fw), (fy, fh) = crop(x, mw, cw), crop(y, mh, ch)
        d = api.call("/v1/art/derive", {"asset_id": aid, "crop": [fx, fy, fw, fh], "mask": {"mode": "none"}, "kind": "item"})
        assert (d["width"], d["height"]) == (mw, mh), (v, d["width"], d["height"])
        mouths[v] = d
    caller = api.call("/v1/art/add-caller", {"derivative_id": body["derivative_id"], "persona": IDS[ident]["persona"], "reviewed": True})
    rig = api.call("/v1/art/rig", {"derivative_id": body["derivative_id"], "mouth": cfg["mouth_norm"],
                                   "left_eye": cfg["eye_norm"]["left"], "right_eye": cfg["eye_norm"]["right"],
                                   "jaw_gain": cfg["jaw_gain"], "blink": True, "reviewed": True,
                                   "mouth_frames": [{"artifact_id": mouths["AI"]["derivative_id"], "threshold": .12}],
                                   "viseme_frames": [{"viseme": v, "artifact_id": mouths[v]["derivative_id"]} for v in VISEMES]})
    return {"identity_id": ident, "source_asset_id": aid, "character_id": caller.get("character_id"),
            "body_derivative_id": body["derivative_id"], "mouth_derivative_ids": {v: m["derivative_id"] for v, m in mouths.items()},
            "rig_id": rig["rig_id"], "lip_sync_mode": rig["lip_sync_mode"], "status": "draft", "caller_entry": caller}


def main():
    for i in IDS:
        assert json.loads((DOGS / "config" / f"{i}.face.json").read_text(encoding="utf-8")).get("version") == 3, f"{i}: face.json is not v3"
    if "--fresh" in sys.argv:
        shutil.rmtree(DATA, ignore_errors=False) if DATA.exists() else None
        print("wiped", DATA)
    api, proc = connect()
    api.call("/v1/art/configure", {"asset_dir": str(DATA / "assets")})
    try:
        out = [register(api, i) for i in IDS]
    except BaseException:
        if proc:
            proc.terminate()  # never leave the isolated worker running after a failed registration
        raise
    runtime = api.call("/v1/art/runtime")
    by_art = {c["artifact_id"]: c for c in runtime["characters"]}
    for rec in out:
        c = by_art[rec["body_derivative_id"]]
        assert c["rig"]["lip_sync_mode"] == "phoneme", c["rig"]
        assert len({f["artifact_id"] for f in c["rig"]["viseme_frames"]}) == 8
        rec["character_id"] = c["character_id"]
        rec["runtime_lip_sync_mode"] = c["rig"]["lip_sync_mode"]
    assert len({r["body_derivative_id"] for r in out}) == 2 and not set(out[0]["mouth_derivative_ids"].values()) & set(out[1]["mouth_derivative_ids"].values())
    for r in out:
        r.pop("caller_entry")
    (DOGS / "manifests" / "characters.json").write_text(json.dumps({"worker_data_dir": str(DATA), "characters": out}, indent=1), encoding="utf-8")
    print(json.dumps(out, indent=1))
    if proc:
        proc.terminate()


if __name__ == "__main__":
    main()
