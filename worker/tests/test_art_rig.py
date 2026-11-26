import hashlib
import json

import pytest
from PIL import Image

from worker.art_derivatives import prepare_derivative
from worker.art_rig import _rig_id, find_rig, load_rigs, save_rig


@pytest.fixture
def rig_root(tmp_path):
    source = tmp_path / "source.png"
    Image.new("RGBA", (80, 60), (120, 90, 70, 255)).save(source)
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    (tmp_path / "catalog.json").write_text(json.dumps({"schema_version": 1, "assets": [{
        "asset_id": "hero", "canonical_id": "Hero", "display_name": "Hero",
        "source_package": "Bestiary_Characters.zip", "source_filename": source.name,
        "source_path": source.name, "source_id": "hero-v1", "width": 80,
        "height": 60, "sha256": digest,
    }]}), encoding="utf-8")
    derivative = prepare_derivative(tmp_path, "hero", kind="character")
    return tmp_path, derivative


def test_reviewed_rig_persists_and_is_deterministic_on_update(rig_root):
    root, derivative = rig_root
    args = {"mouth": [.3, .62, .4, .18], "left_eye": [.22, .3, .15, .1],
            "right_eye": [.63, .3, .15, .1], "reviewed": True}
    first = save_rig(root, derivative["derivative_id"], **args)
    reopened = load_rigs(root)
    assert reopened == [first]
    assert find_rig(root, derivative["derivative_id"]) == first
    second = save_rig(root, derivative["derivative_id"], **args)
    assert second == first
    assert len(load_rigs(root)) == 1
    assert first["lip_sync_mode"] == "audio_envelope"
    assert "2D" in first["limitations"] and "visemes" in first["limitations"]
    assert "source_path" not in first and "derivative_path" not in first


def test_rig_is_bound_to_current_source_and_derivative_bytes(rig_root):
    root, derivative = rig_root
    save_rig(root, derivative["derivative_id"], mouth=[.3, .6, .4, .2], reviewed=True)
    source = root / "source.png"
    source.write_bytes(source.read_bytes() + b"tampered")
    with pytest.raises(ValueError, match="source hash"):
        find_rig(root, derivative["derivative_id"])


def test_derivative_tampering_invalidates_existing_rig(rig_root):
    root, derivative = rig_root
    save_rig(root, derivative["derivative_id"], mouth=[.3, .6, .4, .2], reviewed=True)
    path = root / derivative["derivative_path"]
    path.write_bytes(path.read_bytes() + b"tampered")
    with pytest.raises(ValueError, match="derivative hash"):
        load_rigs(root)


@pytest.mark.parametrize("mouth", [
    [-.01, .2, .2, .2], [.8, .2, .3, .2], [.2, .2, 0, .2],
    [.2, .2, float("nan"), .2], [True, .2, .2, .2], [.2, .2, .01, .02],
])
def test_invalid_mouth_bounds_and_values_are_rejected(rig_root, mouth):
    root, derivative = rig_root
    with pytest.raises(ValueError):
        save_rig(root, derivative["derivative_id"], mouth=mouth, reviewed=True)


@pytest.mark.parametrize("kwargs", [
    {"reviewed": False}, {"reviewed": 1}, {"blink": 1},
    {"jaw_gain": float("nan")}, {"jaw_gain": True}, {"jaw_gain": 2.1},
])
def test_unreviewed_and_invalid_scalar_options_are_rejected(rig_root, kwargs):
    root, derivative = rig_root
    options = {"mouth": [.3, .6, .4, .2], "reviewed": True}
    options.update(kwargs)
    with pytest.raises(ValueError):
        save_rig(root, derivative["derivative_id"], **options)


def test_non_character_derivative_is_rejected(rig_root):
    root, _ = rig_root
    derivative = prepare_derivative(root, "hero", kind="item")
    with pytest.raises(ValueError, match="character derivative"):
        save_rig(root, derivative["derivative_id"], mouth=[.3, .6, .4, .2], reviewed=True)


def test_corrupt_manifest_fails_visibly(rig_root):
    root, _ = rig_root
    path = root / "rigs" / "manifest.json"
    path.parent.mkdir()
    path.write_text("{broken", encoding="utf-8")
    with pytest.raises(ValueError, match="manifest corrupt"):
        load_rigs(root)


def _mouth_sprite(root, asset_id="hero"):
    return prepare_derivative(root, asset_id, crop=[0, 0, .5, 1],
        mask={"mode": "none", "erase_rects": [[0, 0, .4, 1]]}, kind="item")


def test_phoneme_viseme_bindings_persist_for_all_supported_families(rig_root):
    root, body = rig_root
    sprite = _mouth_sprite(root)
    visemes = ["AI", "E", "O", "MBP", "FV", "L", "TH", "REST"]
    frames = [{"viseme": viseme, "artifact_id": sprite["derivative_id"]} for viseme in visemes]
    frames[0]["sha256"] = sprite["sha256"]

    saved = save_rig(root, body["derivative_id"], mouth=[.3, .6, .4, .2],
        reviewed=True, viseme_frames=frames)

    assert saved["lip_sync_mode"] == "phoneme"
    assert "model-timed" in saved["limitations"] and "2D source sprites" in saved["limitations"]
    assert [frame["viseme"] for frame in saved["viseme_frames"]] == visemes
    assert all(frame["sha256"] == sprite["sha256"] for frame in saved["viseme_frames"])
    assert load_rigs(root) == [saved]


def test_legacy_rig_record_without_viseme_field_still_loads(rig_root):
    root, body = rig_root
    saved = save_rig(root, body["derivative_id"], mouth=[.3, .6, .4, .2], reviewed=True)
    legacy = dict(saved)
    legacy.pop("viseme_frames")
    legacy["rig_id"] = _rig_id(legacy)
    manifest_path = root / "rigs" / "manifest.json"
    manifest_path.write_text(json.dumps({"schema_version": 1, "rigs": [legacy]}), encoding="utf-8")

    loaded = load_rigs(root)

    assert loaded[0]["rig_id"] == legacy["rig_id"]
    assert loaded[0]["viseme_frames"] == []


def test_viseme_duplicate_cross_source_and_stored_hash_are_rejected(rig_root):
    root, body = rig_root
    sprite = _mouth_sprite(root)
    frame = {"viseme": "AI", "artifact_id": sprite["derivative_id"]}
    with pytest.raises(ValueError, match="duplicate visemes"):
        save_rig(root, body["derivative_id"], mouth=[.3, .6, .4, .2], reviewed=True,
                 viseme_frames=[frame, frame])

    second_source = root / "second.png"
    second_source.write_bytes((root / "source.png").read_bytes())
    catalog_path = root / "catalog.json"
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    catalog["assets"].append({**catalog["assets"][0], "asset_id": "other",
        "canonical_id": "Other", "display_name": "Other", "source_filename": second_source.name,
        "source_path": second_source.name, "sha256": hashlib.sha256(second_source.read_bytes()).hexdigest()})
    catalog_path.write_text(json.dumps(catalog), encoding="utf-8")
    other_sprite = _mouth_sprite(root, "other")
    with pytest.raises(ValueError, match="exact source sheet"):
        save_rig(root, body["derivative_id"], mouth=[.3, .6, .4, .2], reviewed=True,
                 viseme_frames=[{"viseme": "AI", "artifact_id": other_sprite["derivative_id"]}])

    saved = save_rig(root, body["derivative_id"], mouth=[.3, .6, .4, .2],
        reviewed=True, viseme_frames=[frame])
    manifest_path = root / "rigs" / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["rigs"][0]["viseme_frames"][0]["sha256"] = "0" * 64
    manifest["rigs"][0]["rig_id"] = _rig_id(manifest["rigs"][0])
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="viseme sprite hash mismatch"):
        load_rigs(root)
