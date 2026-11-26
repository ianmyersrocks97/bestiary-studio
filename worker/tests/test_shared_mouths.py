import hashlib
import json

import pytest
from PIL import Image

from worker.art_derivatives import prepare_derivative
from worker.art_rig import find_rig, load_rigs, save_rig
from worker.shared_mouths import load_mouth_libraries, resolve_library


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


def _mouth_sprite(root, asset_id="hero"):
    return prepare_derivative(root, asset_id, crop=[0, 0, .5, 1],
        mask={"mode": "none", "erase_rects": [[0, 0, .4, 1]]}, kind="item")


def _write_library(root, libraries):
    path = root / "rigs" / "mouth-libraries.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"schema_version": 1, "libraries": libraries}), encoding="utf-8")
    return path


def _library_frame(sprite):
    return {"viseme": "AI", "artifact_id": sprite["derivative_id"],
            "sha256": sprite["sha256"]}


def test_empty_alpha_mouth_is_rejected(rig_root):
    root, _ = rig_root
    sprite = _mouth_sprite(root)
    path = root / sprite["derivative_path"]
    with Image.open(path) as image:
        empty = image.convert("RGBA")
        empty.putalpha(0)
        empty.save(path)
    sprite["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    manifest = root / "derivatives" / "manifest.json"
    entries = json.loads(manifest.read_text())
    for entry in entries:
        if entry["derivative_id"] == sprite["derivative_id"]:
            entry["sha256"] = sprite["sha256"]
    manifest.write_text(json.dumps(entries), encoding="utf-8")
    _write_library(root, [{"library_id": "empty", "approved": True, "character_type": "human", "frames": [_library_frame(sprite)]}])
    with pytest.raises(ValueError, match="no visible pixels"):
        resolve_library(root, "empty")


def test_changed_library_source_bytes_are_rejected(rig_root):
    root, _ = rig_root
    sprite = _mouth_sprite(root)
    _write_library(root, [{"library_id": "changed", "approved": True, "character_type": "human", "frames": [_library_frame(sprite)]}])
    Image.new("RGBA", (80, 60), (1, 2, 3, 255)).save(root / "source.png")
    with pytest.raises(ValueError, match="source hash mismatch"):
        resolve_library(root, "changed")


def test_approved_human_library_reuse_succeeds_roundtrip(rig_root):
    root, body = rig_root
    sprite = _mouth_sprite(root)
    _write_library(root, [{
        "library_id": "human-basic-v1", "approved": True, "character_type": "human",
        "frames": [_library_frame(sprite)],
    }])
    resolved = resolve_library(root, "human-basic-v1")
    assert resolved["library_id"] == "human-basic-v1"
    assert resolved["approved"] is True

    saved = save_rig(root, body["derivative_id"], mouth=[.3, .6, .4, .2],
        reviewed=True, mouth_library_id="human-basic-v1",
        viseme_frames=[{"viseme": "AI", "artifact_id": sprite["derivative_id"]}])
    assert saved["mouth_library_id"] == "human-basic-v1"
    assert saved["lip_sync_mode"] == "phoneme"
    loaded = load_rigs(root)
    assert loaded[0]["mouth_library_id"] == "human-basic-v1"
    assert find_rig(root, body["derivative_id"])["mouth_library_id"] == "human-basic-v1"


def test_empty_string_clears_mouth_library_id(rig_root):
    root, body = rig_root
    sprite = _mouth_sprite(root)
    _write_library(root, [{
        "library_id": "human-basic-v1", "approved": True, "character_type": "human",
        "frames": [_library_frame(sprite)],
    }])
    first = save_rig(root, body["derivative_id"], mouth=[.3, .6, .4, .2],
        reviewed=True, mouth_library_id="human-basic-v1",
        viseme_frames=[{"viseme": "AI", "artifact_id": sprite["derivative_id"]}])
    assert first["mouth_library_id"] == "human-basic-v1"
    second = save_rig(root, body["derivative_id"], mouth=[.3, .6, .4, .2],
        reviewed=True, mouth_library_id="")
    assert second.get("mouth_library_id") is None
    assert "mouth_library_id" not in second
    loaded = load_rigs(root)
    assert loaded[0].get("mouth_library_id") is None


def test_none_preserves_existing_mouth_library_id(rig_root):
    root, body = rig_root
    sprite = _mouth_sprite(root)
    _write_library(root, [{
        "library_id": "human-basic-v1", "approved": True, "character_type": "human",
        "frames": [_library_frame(sprite)],
    }])
    first = save_rig(root, body["derivative_id"], mouth=[.3, .6, .4, .2],
        reviewed=True, mouth_library_id="human-basic-v1",
        viseme_frames=[{"viseme": "AI", "artifact_id": sprite["derivative_id"]}])
    second = save_rig(root, body["derivative_id"], mouth=[.3, .6, .4, .2],
        reviewed=True)  # None preserves
    assert second["mouth_library_id"] == "human-basic-v1"


def test_cross_sheet_viseme_without_library_fails(rig_root):
    root, body = rig_root
    sprite = _mouth_sprite(root)
    second_source = root / "second.png"
    second_source.write_bytes((root / "source.png").read_bytes())
    catalog = json.loads((root / "catalog.json").read_text(encoding="utf-8"))
    catalog["assets"].append({**catalog["assets"][0], "asset_id": "other",
        "canonical_id": "Other", "display_name": "Other", "source_filename": second_source.name,
        "source_path": second_source.name, "sha256": hashlib.sha256(second_source.read_bytes()).hexdigest()})
    (root / "catalog.json").write_text(json.dumps(catalog), encoding="utf-8")
    other_sprite = _mouth_sprite(root, "other")
    with pytest.raises(ValueError, match="exact source sheet"):
        save_rig(root, body["derivative_id"], mouth=[.3, .6, .4, .2], reviewed=True,
                 viseme_frames=[{"viseme": "AI", "artifact_id": other_sprite["derivative_id"]}])


def test_cross_sheet_viseme_with_library_exact_match_succeeds(rig_root):
    root, body = rig_root
    sprite = _mouth_sprite(root)
    second_source = root / "second.png"
    second_source.write_bytes((root / "source.png").read_bytes())
    catalog = json.loads((root / "catalog.json").read_text(encoding="utf-8"))
    catalog["assets"].append({**catalog["assets"][0], "asset_id": "other",
        "canonical_id": "Other", "display_name": "Other", "source_filename": second_source.name,
        "source_path": second_source.name, "sha256": hashlib.sha256(second_source.read_bytes()).hexdigest()})
    (root / "catalog.json").write_text(json.dumps(catalog), encoding="utf-8")
    other_sprite = _mouth_sprite(root, "other")
    _write_library(root, [{
        "library_id": "human-basic-v1", "approved": True, "character_type": "human",
        "frames": [_library_frame(other_sprite)],
    }])
    saved = save_rig(root, body["derivative_id"], mouth=[.3, .6, .4, .2],
        reviewed=True, mouth_library_id="human-basic-v1",
        viseme_frames=[{"viseme": "AI", "artifact_id": other_sprite["derivative_id"]}])
    assert saved["mouth_library_id"] == "human-basic-v1"
    assert saved["viseme_frames"][0]["artifact_id"] == other_sprite["derivative_id"]
    assert saved["viseme_frames"][0]["sha256"] == other_sprite["sha256"]


def test_cross_sheet_viseme_with_library_wrong_sha_fails(rig_root):
    root, body = rig_root
    sprite = _mouth_sprite(root)
    second_source = root / "second.png"
    second_source.write_bytes((root / "source.png").read_bytes())
    catalog = json.loads((root / "catalog.json").read_text(encoding="utf-8"))
    catalog["assets"].append({**catalog["assets"][0], "asset_id": "other",
        "canonical_id": "Other", "display_name": "Other", "source_filename": second_source.name,
        "source_path": second_source.name, "sha256": hashlib.sha256(second_source.read_bytes()).hexdigest()})
    (root / "catalog.json").write_text(json.dumps(catalog), encoding="utf-8")
    other_sprite = _mouth_sprite(root, "other")
    # Library binds viseme E to other_sprite (valid); rig binds viseme AI to other_sprite -> no exact match.
    _write_library(root, [{
        "library_id": "human-basic-v1", "approved": True, "character_type": "human",
        "frames": [{"viseme": "E", "artifact_id": other_sprite["derivative_id"],
                    "sha256": other_sprite["sha256"]}],
    }])
    with pytest.raises(ValueError, match="does not exactly match selected mouth library"):
        save_rig(root, body["derivative_id"], mouth=[.3, .6, .4, .2], reviewed=True,
                 mouth_library_id="human-basic-v1",
                 viseme_frames=[{"viseme": "AI", "artifact_id": other_sprite["derivative_id"]}])


def test_unknown_library_fails(rig_root):
    root, body = rig_root
    with pytest.raises(ValueError, match="not found"):
        save_rig(root, body["derivative_id"], mouth=[.3, .6, .4, .2], reviewed=True,
                 mouth_library_id="does-not-exist")


def test_unapproved_library_fails(rig_root):
    root, body = rig_root
    _write_library(root, [{
        "library_id": "human-basic-v1", "approved": False, "character_type": "human",
        "frames": [],
    }])
    with pytest.raises(ValueError, match="not approved"):
        save_rig(root, body["derivative_id"], mouth=[.3, .6, .4, .2], reviewed=True,
                 mouth_library_id="human-basic-v1")


def test_wrong_family_library_fails(rig_root):
    root, body = rig_root
    _write_library(root, [{
        "library_id": "creature-basic-v1", "approved": True, "character_type": "creature",
        "frames": [],
    }])
    with pytest.raises(ValueError, match="character_type must be 'human'"):
        save_rig(root, body["derivative_id"], mouth=[.3, .6, .4, .2], reviewed=True,
                 mouth_library_id="creature-basic-v1")


def test_tampered_library_hash_fails(rig_root):
    root, body = rig_root
    sprite = _mouth_sprite(root)
    _write_library(root, [{
        "library_id": "human-basic-v1", "approved": True, "character_type": "human",
        "frames": [{**_library_frame(sprite), "sha256": "0" * 64}],
    }])
    with pytest.raises(ValueError, match="hash mismatch"):
        save_rig(root, body["derivative_id"], mouth=[.3, .6, .4, .2], reviewed=True,
                 mouth_library_id="human-basic-v1")


def test_missing_library_file_loads_empty(rig_root):
    root, body = rig_root
    saved = save_rig(root, body["derivative_id"], mouth=[.3, .6, .4, .2], reviewed=True)
    assert saved.get("mouth_library_id") is None
    assert load_mouth_libraries(root) == []


def test_library_duplicate_ids_and_visemes_fail(tmp_path):
    source = tmp_path / "source.png"
    Image.new("RGBA", (80, 60), (120, 90, 70, 255)).save(source)
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    (tmp_path / "catalog.json").write_text(json.dumps({"schema_version": 1, "assets": [{
        "asset_id": "hero", "canonical_id": "Hero", "display_name": "Hero",
        "source_package": "Bestiary_Characters.zip", "source_filename": source.name,
        "source_path": source.name, "source_id": "hero-v1", "width": 80,
        "height": 60, "sha256": digest,
    }]}), encoding="utf-8")
    sprite = prepare_derivative(tmp_path, "hero", kind="item")
    path = tmp_path / "rigs" / "mouth-libraries.json"
    path.parent.mkdir()
    path.write_text(json.dumps({"schema_version": 1, "libraries": [
        {"library_id": "human-basic-v1", "approved": True, "character_type": "human",
         "frames": [{"viseme": "AI", "artifact_id": sprite["derivative_id"],
                     "sha256": sprite["sha256"]}]},
        {"library_id": "human-basic-v1", "approved": True, "character_type": "human",
         "frames": []},
    ]}), encoding="utf-8")
    with pytest.raises(ValueError, match="not unique"):
        resolve_library(tmp_path, "human-basic-v1")


def test_library_schema_version_and_bad_json_fail(tmp_path):
    path = tmp_path / "rigs" / "mouth-libraries.json"
    path.parent.mkdir()
    path.write_text("{broken", encoding="utf-8")
    with pytest.raises(ValueError, match="corrupt"):
        load_mouth_libraries(tmp_path)
    path.write_text(json.dumps({"schema_version": 2, "libraries": []}), encoding="utf-8")
    with pytest.raises(ValueError, match="invalid schema"):
        load_mouth_libraries(tmp_path)
