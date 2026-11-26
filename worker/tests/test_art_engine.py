"""Exercise source-art intake through the actual worker and call engine."""
import json
import sys
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from art_catalog import import_packages
from server import Engine, make_handler
from test_art_runtime import temp_dirs, mock_packages, make_png_with_white_bg
from test_worker import FakeOllama

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def art_http(temp_dirs, mock_packages):
    _, data_dir, asset_root = temp_dirs
    packages, expected = mock_packages
    import_packages(packages, asset_root, expected_counts=expected)
    engine = Engine(ROOT, data_dir, True, FakeOllama())
    engine.art_runtime.configure(str(asset_root))
    token = "fixture-bearer-token-for-art-engine"
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(engine, token, "127.0.0.1"))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    def request(path, method="GET", body=None, authorized=True):
        data = json.dumps(body).encode() if body is not None else None
        headers = {"Content-Type": "application/json"}
        if authorized:
            headers["Authorization"] = "Bearer " + token
        req = urllib.request.Request(f"http://127.0.0.1:{server.server_port}" + path,
                                     data=data, headers=headers, method=method)
        try:
            response = urllib.request.urlopen(req, timeout=5)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            content = response.read()
            if response.headers.get_content_type() == "application/json":
                content = json.loads(content)
            return response.status, content

    yield engine, asset_root, data_dir, request
    server.shutdown()
    server.server_close()
    thread.join(timeout=3)
    engine.performance.stop()
    engine.store.db.close()


def prepare_caller(engine, asset_root):
    path = asset_root / "caller-sheet.png"
    path.write_bytes(make_png_with_white_bg())
    source = engine.art_runtime.add_custom(str(path), "Fixture Caller")
    return engine.art_runtime.derive(source["asset_id"], None,
                                    {"mode": "edge_connected", "color": [255, 255, 255],
                                     "tolerance": 0, "feather": 0}, "character")


def prepare_scene(engine):
    scene = engine.art_runtime.catalog()["scenes"][0]
    derivative = engine.art_runtime.derive(scene["sections"]["B_Foreground_Sides"], None,
                                         {"mode": "edge_connected", "color": [255, 255, 255],
                                          "tolerance": 0, "feather": 0}, "environment")
    return scene, [{"section": "B_Foreground_Sides", "artifact_id": derivative["derivative_id"],
                    "x": 0, "y": .72, "w": 1, "h": .28, "travel": 1.1}]


def test_real_art_routes_and_bearer(art_http):
    engine, asset_root, _, request = art_http
    assert request("/v1/art/catalog", authorized=False)[0] == 401
    assert request("/v1/art/import/status")[0] == 200
    code, configured = request("/v1/art/configure", "POST", {"asset_dir": str(asset_root)})
    assert code == 200, configured
    assert configured["asset_dir"] == str(asset_root.resolve())
    code, result = request("/v1/art/source-mode", "POST", {"enabled": True})
    assert code == 400, result  # No prepared caller or scene yet.
    asset_id = engine.art_runtime.catalog()["assets"][0]["asset_id"]
    assert request("/v1/art/file/" + asset_id, authorized=False)[0] == 401
    code, png = request("/v1/art/file/" + asset_id)
    assert code == 200 and png.startswith(b"\x89PNG\r\n\x1a\n")
    assert request("/v1/art/file/unknown")[0] == 404


def test_added_caller_reaches_queue_answer_and_restart(art_http):
    engine, asset_root, data_dir, request = art_http
    derivative = prepare_caller(engine, asset_root)
    code, added = request("/v1/art/add-caller", "POST", {
        "derivative_id": derivative["derivative_id"], "persona": "A helpful fixture caller.",
        "reviewed": True})
    assert code == 200, added
    cid = added["character_id"]
    assert added["name"] == "Fixture Caller"
    assert cid in {c["character_id"] for c in request("/v1/characters")[1]["characters"]}
    assert cid in engine.by_id
    assert engine.store.context(cid, "")["persona"] == "A helpful fixture caller."
    code, queued = request("/v1/command", "POST", {"command": "queue", "character_id": cid})
    assert code == 200, queued
    code, answered = request("/v1/command", "POST", {"command": "answer", "character_id": cid,
        "attempt_id": queued["state"]["pending_attempt_id"]})
    assert code == 200 and answered["state"]["active_character_id"] == cid
    assert request("/v1/program")[1]["character_id"] == cid
    restarted = Engine(ROOT, data_dir, True, FakeOllama())
    try:
        assert cid in restarted.by_id
        assert restarted.art_runtime.runtime_dto()["characters"][0]["name"] == "Fixture Caller"
        assert restarted.active is None and not restarted.performance.enabled
    finally:
        restarted.store.db.close()


def test_source_mode_filters_engine_and_preserves_preparation(art_http):
    engine, asset_root, _, request = art_http
    legacy = set(engine.by_id)
    derivative = prepare_caller(engine, asset_root)
    code, caller = request("/v1/art/add-caller", "POST", {
        "derivative_id": derivative["derivative_id"], "persona": "Fixture persona", "reviewed": True})
    assert code == 200, caller
    scene, overrides = prepare_scene(engine)
    code, staged = request("/v1/art/activate-scene", "POST", {"scene_id": scene["scene_id"], "overrides": overrides})
    assert code == 200, staged
    assert len(staged["layers"]) == 4
    assert all(0 < layer["w"] <= 2 and 0 < layer["h"] <= 1 for layer in staged["layers"])
    code, result = request("/v1/art/source-mode", "POST", {"enabled": True})
    assert code == 200 and result["source_mode"], result
    assert set(engine.by_id) == {caller["character_id"]}
    assert set(engine.performance.characters) == {caller["character_id"]}
    assert {s["scene_id"] for s in engine.performance.scenes} == {scene["scene_id"]}
    assert request("/v1/command", "POST", {"command": "queue", "character_id": next(iter(legacy))})[0] != 200
    assert engine.active is None and not engine.performance.enabled and not engine.audio_segments
    code, result = request("/v1/art/source-mode", "POST", {"enabled": False})
    assert code == 200 and not result["source_mode"], result
    assert result["characters"] and result["scene"]
    assert legacy <= set(engine.by_id)


def test_custom_source_is_visible_in_catalog(art_http):
    engine, asset_root, _, request = art_http
    path = asset_root / "new-sheet.png"
    path.write_bytes(make_png_with_white_bg())
    code, source = request("/v1/art/custom", "POST", {"path": str(path), "display_name": "New Caller"})
    assert code == 200, source
    assets = request("/v1/art/catalog")[1]["assets"]
    assert source["asset_id"] in {asset["asset_id"] for asset in assets}


def test_prepared_identity_survives_mode_roundtrip_and_engine_restart(art_http):
    engine, asset_root, data_dir, request = art_http
    derivative = prepare_caller(engine, asset_root)
    caller = request("/v1/art/add-caller", "POST", {"derivative_id": derivative["derivative_id"], "persona": "A fixture persona", "reviewed": True})[1]
    scene, overrides = prepare_scene(engine)
    assert request("/v1/art/activate-scene", "POST", {"scene_id": scene["scene_id"], "overrides": overrides})[0] == 200
    before = request("/v1/art/source-mode", "POST", {"enabled": True})[1]
    assert request("/v1/art/source-mode", "POST", {"enabled": False})[0] == 200
    again = request("/v1/art/source-mode", "POST", {"enabled": True})[1]
    assert again["characters"] == before["characters"]
    assert again["scene"] == before["scene"]
    restarted = Engine(ROOT, data_dir, True, FakeOllama())
    try:
        assert set(restarted.by_id) == {caller["character_id"]}
        assert restarted.characters_dto()["count"] == 1
        assert restarted.art_runtime.runtime_dto()["scene"] == before["scene"]
        assert not restarted.performance.enabled and not restarted.audio_segments
    finally:
        restarted.store.db.close()


def test_next_location_changes_the_source_runtime_layers_together(art_http):
    engine, asset_root, _, request = art_http
    derivative = prepare_caller(engine, asset_root)
    assert request("/v1/art/add-caller", "POST", {"derivative_id": derivative["derivative_id"], "persona": "Fixture", "reviewed": True})[0] == 200
    scenes = engine.art_runtime.catalog()["scenes"][:2]
    expected = {}
    for scene in scenes:
        derivative = engine.art_runtime.derive(scene["sections"]["B_Foreground_Sides"], None, {"mode": "edge_connected", "color": [255, 255, 255], "tolerance": 0, "feather": 0}, "environment")
        code, staged = request("/v1/art/activate-scene", "POST", {"scene_id": scene["scene_id"], "overrides": [{"section": "B_Foreground_Sides", "artifact_id": derivative["derivative_id"]}]})
        assert code == 200, staged
        expected[scene["scene_id"]] = staged
    assert request("/v1/art/source-mode", "POST", {"enabled": True})[0] == 200
    first = request("/v1/art/runtime")[1]["scene"]
    code, state = request("/v1/performance", "PUT", {"action": "next_location"})
    assert code == 200, state
    second = request("/v1/art/runtime")[1]["scene"]
    assert first["scene_id"] != second["scene_id"]
    assert second == expected[second["scene_id"]]


def test_ranked_location_labels_survive_source_art_refresh_and_manual_answer(art_http):
    engine, asset_root, _, request = art_http
    derivative = prepare_caller(engine, asset_root)
    code, caller = request("/v1/art/add-caller", "POST",
                           {"derivative_id": derivative["derivative_id"], "persona": "Fixture", "reviewed": True})
    assert code == 200
    scene, overrides = prepare_scene(engine)
    assert request("/v1/art/activate-scene", "POST", {"scene_id": scene["scene_id"], "overrides": overrides})[0] == 200
    assert request("/v1/art/source-mode", "POST", {"enabled": True})[0] == 200
    policy = engine.performance.locations
    policy.characters[caller["canonical_id"]] = {"location_ids": [scene["scene_id"]], "weights": [6]}
    policy.locations[scene["scene_id"]] = {"name": scene["display_name"],
        "callers": [{"name": caller["name"]}]}
    characters = request("/v1/characters")[1]["characters"]
    runtime = request("/v1/art/runtime")[1]["characters"]
    expected = "MOST LIKELY: " + scene["display_name"] + " (100%)"
    assert characters[0]["location_suggestions"] == expected
    assert runtime[0]["location_suggestions"] == expected
    listed = next(s for s in request("/v1/art/catalog")[1]["scenes"] if s["scene_id"] == scene["scene_id"])
    assert listed["location_matches"] == "1. " + caller["name"]
    queued = request("/v1/command", "POST", {"command": "queue", "character_id": caller["character_id"]})[1]["state"]
    code, answered = request("/v1/command", "POST", {"command": "answer",
        "character_id": caller["character_id"], "attempt_id": queued["pending_attempt_id"]})
    assert code == 200
    assert answered["state"]["scene_id"] == scene["scene_id"]


def test_custom_only_directory_supports_the_sheet_workflow(art_http):
    engine, asset_root, _, request = art_http
    fresh = asset_root / "custom-only"
    assert request("/v1/art/configure", "POST", {"asset_dir": str(fresh)})[0] == 200
    derivative = prepare_caller(engine, fresh)
    code, catalog = request("/v1/art/catalog")
    assert code == 200 and len(catalog["assets"]) == 1 and not catalog["scenes"]
    assert request("/v1/art/add-caller", "POST", {"derivative_id": derivative["derivative_id"], "persona": "Fixture", "reviewed": True})[0] == 200


def test_environment_painting_cannot_become_a_caller(art_http):
    engine, _, _, request = art_http
    scene = engine.art_runtime.catalog()["scenes"][0]
    derivative = engine.art_runtime.derive(scene["sections"]["A_Background"], None, {"mode": "edge_connected", "color": [255, 255, 255], "tolerance": 0, "feather": 0}, "character")
    code, error = request("/v1/art/add-caller", "POST", {"derivative_id": derivative["derivative_id"], "persona": "Fixture", "reviewed": True})
    assert code == 400 and "character source" in error["message"]


def test_import_job_concurrency_rejected(art_http, monkeypatch):
    engine, asset_root, _, request = art_http
    entered, release = threading.Event(), threading.Event()
    def blocked_import(*args, **kwargs):
        entered.set()
        assert release.wait(5)
        raise ValueError("fixture import completed")
    monkeypatch.setattr("art_runtime.import_packages", blocked_import)
    packages = {"characters_path": str(asset_root / "Bestiary_Characters.zip"),
                "locations_path": str(asset_root / "Bestiary_Locations.zip"),
                "interiors_path": str(asset_root / "Bestiary_Interiors_01-50.zip")}
    try:
        assert request("/v1/art/import", "POST", packages)[0] == 200
        assert entered.wait(2)
        code, result = request("/v1/art/import", "POST", packages)
        assert code == 409, result
        assert result["error"] == "job_conflict"
    finally:
        release.set()


def test_add_caller_rejects_opaque_derivative(art_http):
    """Caller derivative must have transparent pixels (has_alpha with actual transparent pixels)."""
    engine, asset_root, _, request = art_http
    # Create a derivative without transparency (mask=none on white-bg image)
    path = asset_root / "opaque-sheet.png"
    path.write_bytes(make_png_with_white_bg())
    source = engine.art_runtime.add_custom(str(path), "Opaque Caller")
    deriv = engine.art_runtime.derive(
        source["asset_id"], None,
        {"mode": "none"}, "character"
    )
    code, result = request("/v1/art/add-caller", "POST", {
        "derivative_id": deriv["derivative_id"], "persona": "Test", "reviewed": True})
    assert code == 400, result
    assert "transparent" in str(result).lower() or "alpha" in str(result).lower()


def test_activate_scene_rejects_invalid_layer_values(art_http):
    """Layer x/y must be in [-2,2], w/h in (0,4], travel in [0,2]."""
    engine, asset_root, _, request = art_http
    derivative = prepare_caller(engine, asset_root)
    code, caller = request("/v1/art/add-caller", "POST", {
        "derivative_id": derivative["derivative_id"], "persona": "Fixture", "reviewed": True})
    assert code == 200, caller
    scene = engine.art_runtime.catalog()["scenes"][0]
    scene_id = scene["scene_id"]
    b_source_asset_id = scene["sections"]["B_Foreground_Sides"]
    b_deriv = engine.art_runtime.derive(b_source_asset_id, None,
                                        {"mode": "edge_connected", "color": [255, 255, 255], "tolerance": 0, "feather": 0}, "environment")
    # Test x out of range
    overrides = [{"section": "B_Foreground_Sides", "artifact_id": b_deriv["derivative_id"],
                  "x": 3.0, "y": 0, "w": 1, "h": 1, "travel": 1}]
    code, result = request("/v1/art/activate-scene", "POST", {"scene_id": scene_id, "overrides": overrides})
    assert code == 400, result
    # Test w out of range
    overrides = [{"section": "B_Foreground_Sides", "artifact_id": b_deriv["derivative_id"],
                  "x": 0, "y": 0, "w": 5.0, "h": 1, "travel": 1}]
    code, result = request("/v1/art/activate-scene", "POST", {"scene_id": scene_id, "overrides": overrides})
    assert code == 400, result
    # Test travel out of range
    overrides = [{"section": "B_Foreground_Sides", "artifact_id": b_deriv["derivative_id"],
                  "x": 0, "y": 0, "w": 1, "h": 1, "travel": 3.0}]
    code, result = request("/v1/art/activate-scene", "POST", {"scene_id": scene_id, "overrides": overrides})
    assert code == 400, result
