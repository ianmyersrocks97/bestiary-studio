"""The native first-run example uses reviewed sources and respects later operator choices."""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from art_runtime import create_art_runtime
from test_art_runtime import temp_dirs, mock_packages, imported_catalog


def test_portable_first_run_demo_keeps_source_preparation(temp_dirs, imported_catalog, monkeypatch):
    engine_root, data_dir, asset_root = temp_dirs
    source = imported_catalog.catalog()["assets"][0]
    derivative = imported_catalog.derive(source["asset_id"], None,
        {"mode": "edge_connected", "color": [255, 255, 255], "tolerance": 0, "feather": 0}, "character")
    scene = imported_catalog.catalog()["scenes"][0]
    foreground = imported_catalog.derive(scene["sections"]["B_Foreground_Sides"], None,
        {"mode": "edge_connected", "color": [255, 255, 255], "tolerance": 0, "feather": 0}, "environment")
    prepared = imported_catalog.activate_scene(scene["scene_id"], [{"section": "B_Foreground_Sides", "artifact_id": foreground["derivative_id"]}])
    (engine_root / "packages").mkdir()
    (engine_root / "packages" / "art-demo.json").write_text(json.dumps({"schema_version": 1,
        "callers": [{"derivative_id": derivative["derivative_id"], "canonical_id": source["canonical_id"], "source_id": source["source_id"], "reviewed": True}],
        "scenes": [prepared], "initial_scene_id": prepared["scene_id"]}), encoding="utf-8")
    monkeypatch.setenv("BESTIARY_ASSET_DIR", str(asset_root))
    fresh = create_art_runtime(engine_root, data_dir / "fresh-native-profile")
    assert fresh.bootstrap_demo()
    state = fresh.runtime_dto()
    assert state["source_mode"] and len(state["characters"]) == 1 and len(state["scene"]["layers"]) == 4
    fresh.set_source_mode(False)
    restarted = create_art_runtime(engine_root, data_dir / "fresh-native-profile")
    assert not restarted.bootstrap_demo()
    assert not restarted.runtime_dto()["source_mode"]
    assert restarted.runtime_dto()["characters"] == state["characters"]
