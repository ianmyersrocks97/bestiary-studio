"""Prepare inspected, same-sheet phoneme mouths for the portable caller demo."""
from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "worker"))
from art_derivatives import load_derivatives, prepare_derivative
from art_rig import save_rig


def main():
    asset_root = ROOT / "assets" / "bestiary"
    demo = json.loads((ROOT / "packages" / "art-demo.json").read_text(encoding="utf-8"))
    body_id = demo["callers"][0]["derivative_id"]
    body = next(item for item in load_derivatives(asset_root) if item["derivative_id"] == body_id)
    # Inspected printed visemes; each crop excludes its label and panel border.
    crops = {"AI": [309, 552, 61, 29], "E": [385, 552, 55, 29],
             "O": [463, 550, 25, 32], "MBP": [514, 554, 52, 25],
             "FV": [578, 554, 49, 26], "L": [640, 552, 50, 30],
             "TH": [704, 552, 57, 30]}
    mouths = {viseme: prepare_derivative(asset_root, body["source_asset_id"],
        crop=[x / 1536, y / 1024, w / 1536, h / 1024],
        mask={"mode": "edge_connected", "color": [255, 248, 225], "tolerance": 70, "feather": 0}, kind="item")
        for viseme, (x, y, w, h) in crops.items()}
    mouth = mouths["AI"]
    frames = [{"viseme": viseme, "artifact_id": item["derivative_id"]}
              for viseme, item in mouths.items()]
    frames.append({"viseme": "REST", "artifact_id": mouths["MBP"]["derivative_id"]})
    rig = save_rig(asset_root, body_id, mouth=[.39, .49, .23, .09],
        left_eye=[.36, .35, .14, .13], right_eye=[.52, .35, .15, .13],
        jaw_gain=.35, blink=True, reviewed=True,
        mouth_frames=[{"artifact_id": mouth["derivative_id"], "threshold": .12}],
        viseme_frames=frames)
    report = {"source_asset_id": body["source_asset_id"], "source_sha256": body["source_sha256"],
        "source_filename": body["source_filename"], "body_derivative_id": body_id,
        "mouth_derivative": mouth, "viseme_derivatives": mouths, "source_crops_px": crops, "rig": rig,
        "review": "Seven printed source mouths and final body inspected. REST reuses the closed M/B/P shape. Native preview and runtime checks recorded separately."}
    path = ROOT / "production" / "FACIAL-DEMO.json"
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({"rig_id": rig["rig_id"], "mouth_paths": {
        key: str(asset_root / item["derivative_path"]) for key, item in mouths.items()}}))


if __name__ == "__main__":
    main()
