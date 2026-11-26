"""Verify actual saved art through the packaged worker without model or audio startup."""
from __future__ import annotations
import argparse
import hashlib
import json
import sys
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from PIL import Image, ImageChops


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--build-root", type=Path, required=True)
    parser.add_argument("--data-dir", type=Path, required=True, help="Isolated rehearsal data; never the normal user profile")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    project = Path(__file__).resolve().parents[1]
    root = args.build_root.resolve()
    sys.path.insert(0, str(root / "worker"))
    from art_catalog import verify_catalog, OFFICIAL_PACKAGES
    from server import Engine, make_handler

    class SilentModel:
        ready = installed = False
        models = []
        status = "unconfigured"
        error = ""

    assets = root / "assets" / "bestiary"
    verification = verify_catalog(assets)
    assert verification["ok"], verification
    assert verification["asset_count"] == 1679
    original_catalog = json.loads((assets / "catalog.json").read_text(encoding="utf-8"))
    assert {p["name"]: p["actual_png_count"] for p in original_catalog["packages"]} == OFFICIAL_PACKAGES
    demonstrations = json.loads((project / "production" / "ART-DEMONSTRATIONS.json").read_text(encoding="utf-8"))
    original_by_id = {a["asset_id"]: a for a in original_catalog["assets"]}
    for derivative in demonstrations:
        source = original_by_id[derivative["source_asset_id"]]
        original_path, output_path = assets / source["source_path"], assets / derivative["derivative_path"]
        assert hashlib.sha256(original_path.read_bytes()).hexdigest() == derivative["source_sha256"]
        assert hashlib.sha256(output_path.read_bytes()).hexdigest() == derivative["sha256"]
        with Image.open(original_path) as original, Image.open(output_path) as result:
            expected = original.convert("RGB")
            if derivative["crop"]["pixel"]:
                expected = expected.crop(derivative["crop"]["pixel"])
            if derivative["trim"]:
                expected = expected.crop(derivative["trim"])
            assert expected.size == result.size
            difference = ImageChops.difference(expected, result.convert("RGB"))
            channels = difference.split()
            changed = ImageChops.lighter(ImageChops.lighter(channels[0], channels[1]), channels[2]).point(lambda v: 255 if v else 0)
            visible = result.convert("RGBA").getchannel("A").point(lambda v: 255 if v else 0)
            assert ImageChops.multiply(changed, visible).getbbox() is None, derivative["derivative_id"]

    engine = Engine(root, args.data_dir.resolve(), True, SilentModel())
    token = hashlib.sha256(str(args.data_dir.resolve()).encode()).hexdigest()  # local fixture only, never included in output
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(engine, token, "127.0.0.1"))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    def request(path, method="GET", body=None, authorized=True):
        headers = {"Content-Type": "application/json"}
        if authorized:
            headers["Authorization"] = "Bearer " + token
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(f"http://127.0.0.1:{server.server_port}" + path, data=data, method=method, headers=headers)
        try:
            response = urllib.request.urlopen(req, timeout=20)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            payload = response.read()
            if response.headers.get_content_type() == "application/json":
                payload = json.loads(payload)
            return response.status, payload
    def api(path, method="GET", body=None):
        code, result = request(path, method, body)
        assert code == 200, (path, code, result)
        return result
    def command(action, **fields):
        state = api("/v1/state")
        return api("/v1/command", "POST", {"command": action, "session_id": state["session_id"],
            "turn_id": state["turn_id"], "sequence": state["sequence"], **fields})["state"]
    evidence = {"verification": verification, "package_counts": OFFICIAL_PACKAGES, "derivative_count_checked": len(demonstrations),
        "visible_rgb_unchanged": True, "caller": None, "scenes": [], "http_checks": []}
    try:
        assert request("/v1/art/catalog", authorized=False)[0] == 401
        assert request("/v1/art/file/unknown")[0] == 404
        api("/v1/art/import/status")
        status = api("/v1/art/status")
        assert status["png_count"] == 1679 and status["scene_count"] == 266
        character = demonstrations[0]
        caller = api("/v1/art/add-caller", "POST", {"derivative_id": character["derivative_id"], "persona": "You are Chancellor Spreadsheet. Preserve the supplied character's identity, bureaucratic manner and accounting satire.", "reviewed": True})
        assert (caller["canonical_id"], caller["source_id"], caller["name"]) == ("P-072", "S058", "Chancellor Spreadsheet")
        evidence["caller"] = caller
        catalog = api("/v1/art/catalog")
        for canonical, variant in (("L-001", "S023"), ("Interior_001", "I001")):
            scene = next(s for s in catalog["scenes"] if s["canonical_id"] == canonical and s["source_id"] == variant)
            prepared = [d for d in demonstrations if d["canonical_id"] == canonical and d["source_id"] == variant]
            layouts = {"D_Sky_Ceiling": (0, 0, 1, .25, .08), "A_Background": (0, .14, 1, .72, .3),
                "C_Ground_Floor": (0, .82, 1, .18, .75), "B_Foreground_Sides": (-.08, .72, 1.16, .28, 1.1)}
            overrides = []
            for derivative in prepared:
                role = original_by_id[derivative["source_asset_id"]]["section"]
                x, y, w, h, travel = layouts[role]
                overrides.append({"section": role, "artifact_id": derivative["derivative_id"], "x": x, "y": y, "w": w, "h": h, "travel": travel})
            staged = api("/v1/art/activate-scene", "POST", {"scene_id": scene["scene_id"], "overrides": overrides})
            assert len(staged["layers"]) == 4
            for layer in staged["layers"]:
                code, png = request(layer["url"])
                assert code == 200 and png.startswith(b"\x89PNG\r\n\x1a\n")
            evidence["scenes"].append(staged)
        source_mode = api("/v1/art/source-mode", "POST", {"enabled": True})
        assert len(api("/v1/characters")["characters"]) == 1
        assert all(c["character_id"] == caller["character_id"] for c in api("/v1/characters")["characters"])
        original_preparation = source_mode["characters"]
        api("/v1/art/source-mode", "POST", {"enabled": False})
        assert api("/v1/art/source-mode", "POST", {"enabled": True})["characters"] == original_preparation
        queued = command("queue", character_id=caller["character_id"])
        connected = command("answer", character_id=caller["character_id"], attempt_id=queued["pending_attempt_id"])
        assert connected["active_character_id"] == caller["character_id"]
        assert api("/v1/program")["character_id"] == caller["character_id"]
        assert command("set_motion", value="walk")["motion"] == "walk"
        assert command("set_reduced_motion", value=True)["reduced_motion"]
        assert command("set_motion", value="stop")["motion"] == "stop"
        command("set_reduced_motion", value=False)
        command("end", character_id=caller["character_id"])
        assert not api("/v1/program")["character_id"] and not engine.audio_segments
        # Save Big Ben as the initial native scene; both prepared versions remain available.
        big_ben = evidence["scenes"][0]
        api("/v1/art/activate-scene", "POST", {"scene_id": big_ben["scene_id"], "overrides": big_ben["layers"]})
        restarted = Engine(root, args.data_dir.resolve(), True, SilentModel())
        try:
            assert set(restarted.by_id) == {caller["character_id"]}
            assert len(restarted.performance.scenes) == 2
            assert restarted.art_runtime.runtime_dto()["scene"]["scene_id"] == big_ben["scene_id"]
            assert not restarted.active and not restarted.performance.enabled and not restarted.audio_segments
        finally:
            restarted.store.db.close()
        evidence["http_checks"] = ["bearer auth", "known PNG URLs", "canonical identity", "four matching roles per variant", "source-only cast", "mode round-trip", "queue/answer/end", "walk/stop/reduced motion", "restart persistence", "two prepared scene versions", "no audio startup"]
    finally:
        server.shutdown(); server.server_close(); thread.join(timeout=3)
        engine.performance.stop(); engine.store.db.close()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(evidence, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"ok": True, "pngs": 1679, "scene_versions": 266, "checked_derivatives": len(demonstrations), "caller": evidence["caller"]["name"], "report": str(args.output)}))


if __name__ == "__main__":
    main()
