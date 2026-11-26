import json
import io
import os
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from art_runtime import ArtRuntime, create_art_runtime
from art_catalog import import_packages, verify_catalog, OFFICIAL_PACKAGES
from art_derivatives import prepare_derivative, import_custom_source


def make_png(width: int = 100, height: int = 100, color: tuple = (255, 0, 0, 255)) -> bytes:
    img = Image.new("RGBA", (width, height), color)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def make_png_with_white_bg(width: int = 100, height: int = 100, fg_color: tuple = (255, 0, 0, 255)) -> bytes:
    """Create a PNG with white background and colored foreground circle - suitable for edge_connected masking."""
    img = Image.new("RGBA", (width, height), (255, 255, 255, 255))  # White background
    from PIL import ImageDraw
    draw = ImageDraw.Draw(img)
    # Draw a circle in the center with foreground color - larger margin to avoid boundary touch after cropping
    margin = 25
    draw.ellipse([margin, margin, width - margin, height - margin], fill=fg_color)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def make_png_opaque(width: int = 100, height: int = 100, color: tuple = (255, 0, 0, 255)) -> bytes:
    """Create a PNG without alpha channel (RGB only) - truly opaque."""
    img = Image.new("RGB", (width, height), color[:3])
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture
def temp_dirs():
    with tempfile.TemporaryDirectory() as engine_root, \
         tempfile.TemporaryDirectory() as data_dir, \
         tempfile.TemporaryDirectory() as asset_root:
        yield Path(engine_root), Path(data_dir), Path(asset_root)


@pytest.fixture
def mock_packages(temp_dirs):
    engine_root, data_dir, asset_root = temp_dirs
    packages = {}
    expected = {}
    
# Characters package - solid colors (no masking needed)
    char_pkg = asset_root / "Bestiary_Characters.zip"
    char_pkg.parent.mkdir(parents=True, exist_ok=True)
    char_png_count = min(OFFICIAL_PACKAGES["Bestiary_Characters.zip"], 10)
    expected["Bestiary_Characters.zip"] = char_png_count
    with zipfile.ZipFile(char_pkg, 'w') as zf:
        for i in range(char_png_count):
            zf.writestr("Bestiary_Art_Export/Characters/test_%d.png" % i, make_png_with_white_bg(100, 100, (255, i*25%256, 0, 255)))
        images = [{'file': 'Bestiary_Art_Export/Characters/test_%d.png' % i, 'canonical_id': 'P-001_Char_%d' % i, 'source_id': 'P-001', 'section': '', 'name': 'Char %d' % i, 'width': 100, 'height': 100} for i in range(char_png_count)]
        zf.writestr("Bestiary_Art_Export/Characters/Image_Index.json", json.dumps({'images': images}))
        csv_lines = ['Bestiary_Art_Export/Characters/test_%d.png,P-001_Char_%d,P-001,,Char %d,100,100' % (i, i, i) for i in range(char_png_count)]
        zf.writestr("Bestiary_Art_Export/Characters/Image_Index.csv", 'file,canonical_id,source_id,section,name,width,height\n' + '\n'.join(csv_lines))
    packages["Bestiary_Characters.zip"] = char_pkg
    
    # Locations package - images with white background for masking
    loc_pkg = asset_root / "Bestiary_Locations.zip"
    loc_pkg.parent.mkdir(parents=True, exist_ok=True)
    loc_png_count = 8
    expected["Bestiary_Locations.zip"] = loc_png_count
    with zipfile.ZipFile(loc_pkg, 'w') as zf:
        all_images = []
        all_csv = []
        idx = 0
        for scene_idx in range(2):
            scene_canon = "L-001_Scene_%d" % scene_idx
            for sec in ["A_Background", "B_Foreground_Sides", "C_Ground_Floor", "D_Sky_Ceiling"]:
                fname = 'test_%d.png' % idx
                # Use different foreground colors for each asset
                fg_color = (idx*30%256, 100, 50, 255)
                zf.writestr("Bestiary_Art_Export/Locations/" + fname, make_png_with_white_bg(100, 100, fg_color))
                all_images.append({'file': 'Bestiary_Art_Export/Locations/' + fname, 'canonical_id': scene_canon, 'source_id': 'L-001', 'section': sec, 'name': scene_canon, 'width': 100, 'height': 100})
                all_csv.append('Bestiary_Art_Export/Locations/%s,%s,L-001,%s,%s,100,100' % (fname, scene_canon, sec, scene_canon))
                idx += 1
        zf.writestr("Bestiary_Art_Export/Locations/Image_Index.json", json.dumps({'images': all_images}))
        zf.writestr("Bestiary_Art_Export/Locations/Image_Index.csv", 'file,canonical_id,source_id,section,name,width,height\n' + '\n'.join(all_csv))
    packages["Bestiary_Locations.zip"] = loc_pkg
    
    # Interiors package - images with white background for masking
    int_pkg = asset_root / "Bestiary_Interiors_01-50.zip"
    int_pkg.parent.mkdir(parents=True, exist_ok=True)
    int_png_count = 8
    expected["Bestiary_Interiors_01-50.zip"] = int_png_count
    with zipfile.ZipFile(int_pkg, 'w') as zf:
        all_images = []
        all_csv = []
        idx = 0
        for scene_idx in range(2):
            scene_canon = "I-001_Scene_%d" % scene_idx
            for sec in ["A_Background", "B_Foreground_Sides", "C_Ground_Floor", "D_Sky_Ceiling"]:
                fname = 'test_%d.png' % idx
                fg_color = (idx*30%256, 100, 50, 255)
                zf.writestr("Bestiary_Art_Export/Locations/Interiors_01-50/" + fname, make_png_with_white_bg(100, 100, fg_color))
                all_images.append({'file': 'Bestiary_Art_Export/Locations/Interiors_01-50/' + fname, 'canonical_id': scene_canon, 'source_id': 'I-001', 'section': sec, 'name': scene_canon, 'width': 100, 'height': 100})
                all_csv.append('Bestiary_Art_Export/Locations/Interiors_01-50/%s,%s,I-001,%s,%s,100,100' % (fname, scene_canon, sec, scene_canon))
                idx += 1
        zf.writestr("Bestiary_Art_Export/Locations/Interiors_01-50_Index.json", json.dumps({'images': all_images}))
        zf.writestr("Bestiary_Art_Export/Locations/Interiors_01-50_Index.csv", 'file,canonical_id,source_id,section,name,width,height\n' + '\n'.join(all_csv))
    packages["Bestiary_Interiors_01-50.zip"] = int_pkg
    
    return packages, expected


@pytest.fixture
def imported_catalog(temp_dirs, mock_packages):
    engine_root, data_dir, asset_root = temp_dirs
    packages, expected = mock_packages
    import_packages(packages, asset_root, expected_counts=expected)
    runtime = create_art_runtime(engine_root, data_dir)
    runtime.configure(str(asset_root))
    return runtime


def test_status_before_import(temp_dirs):
    engine_root, data_dir, asset_root = temp_dirs
    runtime = create_art_runtime(engine_root, data_dir)
    runtime.configure(str(asset_root))
    status = runtime.status()
    assert status["import_status"] == "not_imported"
    assert status["png_count"] == 0
    assert status["scene_count"] == 0
    assert status["source_mode"] is False


def test_catalog_after_import(imported_catalog):
    catalog = imported_catalog.catalog()
    assert "assets" in catalog
    assert "scenes" in catalog
    assert "derivatives" in catalog
    assert len(catalog["assets"]) > 0
    assert len(catalog["scenes"]) > 0


def test_runtime_dto_initial(imported_catalog):
    dto = imported_catalog.runtime_dto()
    assert dto["source_mode"] is False
    assert dto["characters"] == []
    assert dto["scene"] is None


def test_configure_asset_dir(temp_dirs):
    engine_root, data_dir, asset_root = temp_dirs
    runtime = create_art_runtime(engine_root, data_dir)
    new_dir = asset_root / "new_assets"
    result = runtime.configure(str(new_dir))
    assert result["asset_dir"] == str(new_dir.resolve())
    assert new_dir.exists()


def test_import_packages_job(temp_dirs, mock_packages):
    engine_root, data_dir, asset_root = temp_dirs
    runtime = create_art_runtime(engine_root, data_dir)
    runtime.configure(str(asset_root))
    
    packages, expected = mock_packages
    chars = str(packages["Bestiary_Characters.zip"])
    locs = str(packages["Bestiary_Locations.zip"])
    inters = str(packages["Bestiary_Interiors_01-50.zip"])
    
    job_id = runtime.import_packages_job(chars, locs, inters, expected_counts=expected)
    assert job_id
    
    for _ in range(50):
        status = runtime.import_status()
        if status["status"] in ("completed", "failed"):
            break
        time.sleep(0.1)
    
    status = runtime.import_status()
    assert status["status"] == "completed"
    assert status["result"]["asset_count"] > 0


def test_custom_asset_import(imported_catalog):
    asset_root = imported_catalog._get_asset_root()
    custom_png = asset_root / "custom_test.png"
    from PIL import Image
    img = Image.new("RGBA", (100, 100), (255, 0, 0, 128))
    img.save(custom_png)
    
    entry = imported_catalog.add_custom(str(custom_png), "Test Custom Asset")
    assert entry["asset_id"].startswith("custom-")
    assert entry["display_name"] == "Test Custom Asset"
    assert entry["identity_status"] == "custom"
    assert entry["source_package"] == "user-upload"


def test_derive_character(imported_catalog):
    catalog = imported_catalog.catalog()
    asset_id = catalog["assets"][0]["asset_id"]
    
    entry = imported_catalog.derive(
        asset_id=asset_id,
        crop=[0.1, 0.1, 0.8, 0.8],
        mask={"mode": "edge_connected", "color": [255, 255, 255], "tolerance": 10, "feather": 1},
        kind="character"
    )
    assert "derivative_id" in entry
    assert entry["has_alpha"] is True
    assert entry["kind"] == "character"
    assert entry["needs_review"] is True


def test_derive_environment(imported_catalog):
    catalog = imported_catalog.catalog()
    asset_id = catalog["assets"][0]["asset_id"]
    
    entry = imported_catalog.derive(
        asset_id=asset_id,
        crop=None,
        mask={"mode": "none"},
        kind="environment"
    )
    assert entry["kind"] == "environment"


def test_add_caller_requires_transparent(imported_catalog):
    catalog = imported_catalog.catalog()
    asset_id = catalog["assets"][0]["asset_id"]
    
    deriv = imported_catalog.derive(
        asset_id=asset_id,
        crop=[0.1, 0.1, 0.8, 0.8],
        mask={"mode": "none"},
        kind="character"
    )
    deriv_id = deriv["derivative_id"]
    
    with pytest.raises(ValueError, match="reviewed must be true"):
        imported_catalog.add_caller(deriv_id, "Test persona", reviewed=False)


def test_add_caller_rejects_opaque(imported_catalog):
    catalog = imported_catalog.catalog()
    # Find a location asset (not character) for testing
    loc_asset = next((a for a in catalog["assets"] if a["source_package"] == "Bestiary_Characters.zip"), None)
    assert loc_asset is not None
    asset_id = loc_asset["asset_id"]
    
    deriv = imported_catalog.derive(
        asset_id=asset_id,
        crop=[0.1, 0.1, 0.8, 0.8],
        mask={"mode": "none"},
        kind="character"
    )
    deriv_id = deriv["derivative_id"]
    
    # Opaque derivative on white-bg image touches boundary, so boundary_touch check fires first
    with pytest.raises(ValueError, match="transparent"):
        imported_catalog.add_caller(deriv_id, "Test persona", reviewed=True)


def test_add_caller_with_transparent(imported_catalog):
    catalog = imported_catalog.catalog()
    # Use a location asset for scene-related tests
    loc_asset = next((a for a in catalog["assets"] if a["source_package"] == "Bestiary_Characters.zip"), None)
    assert loc_asset is not None
    asset_id = loc_asset["asset_id"]
    
    # Create derivative with crop that ensures no boundary touch after masking
    # Use a smaller crop inset from edges
    deriv = imported_catalog.derive(
        asset_id=asset_id,
        crop=[0.2, 0.2, 0.6, 0.6],
        mask={"mode": "edge_connected", "color": [255, 255, 255], "tolerance": 10, "feather": 1},
        kind="character"
    )
    deriv_id = deriv["derivative_id"]
    
    caller = imported_catalog.add_caller(deriv_id, "Test persona", reviewed=True)
    assert "character_id" in caller
    assert caller["body_url"] == f"/v1/art/file/{deriv_id}"
    
    dto = imported_catalog.runtime_dto()
    assert len(dto["characters"]) == 1
    assert dto["characters"][0]["character_id"] == caller["character_id"]


def test_activate_scene_requires_all_four(imported_catalog):
    catalog = imported_catalog.catalog()
    scene = catalog["scenes"][0]
    scene_id = scene["scene_id"]
    
    with pytest.raises(ValueError, match="B_Foreground_Sides requires"):
        imported_catalog.activate_scene(scene_id, [])


def test_activate_scene_with_b_override(imported_catalog):
    cat = imported_catalog.catalog()
    scene = cat["scenes"][0]
    scene_id = scene["scene_id"]
    
    # Get the source asset for B_Foreground_Sides section
    b_source_asset_id = scene["sections"].get("B_Foreground_Sides", "")
    assert b_source_asset_id
    
    # Create derivative from the correct source asset
    deriv = imported_catalog.derive(
        asset_id=b_source_asset_id,
        crop=[0.2, 0.2, 0.6, 0.6],
        mask={"mode": "edge_connected", "color": [255, 255, 255], "tolerance": 10, "feather": 1},
        kind="environment"
    )
    deriv_id = deriv["derivative_id"]
    
    overrides = [{"section": "B_Foreground_Sides", "artifact_id": deriv_id}]
    result = imported_catalog.activate_scene(scene_id, overrides)
    
    assert result["scene_id"] == scene_id
    layers = result["layers"]
    b_layer = next(l for l in layers if l["section"] == "B_Foreground_Sides")
    assert b_layer["artifact_id"] == deriv_id
    assert b_layer["url"] == f"/v1/art/file/{deriv_id}"

    # A subsequent manual selection must reuse the validated transparent
    # foreground rather than falling back to the opaque source sheet.
    restored = imported_catalog.activate_scene(scene_id, [])
    assert restored["layers"] == result["layers"]


def test_activate_scene_rejects_opaque_b(imported_catalog):
    cat = imported_catalog.catalog()
    scene = cat["scenes"][0]
    scene_id = scene["scene_id"]
    
    # Get the source asset for B_Foreground_Sides section
    b_source_asset_id = scene["sections"].get("B_Foreground_Sides", "")
    assert b_source_asset_id
    
    # Use the actual B source asset but create derivative with mask=none (keeps alpha)
    # The transparency check in activate_scene checks has_alpha which is always True for derivatives
    # So this test verifies the source asset mapping check works
    b_deriv = imported_catalog.derive(
        asset_id=b_source_asset_id,
        crop=[0.2, 0.2, 0.6, 0.6],
        mask={"mode": "none"},
        kind="environment"
    )
    b_deriv_id = b_deriv["derivative_id"]
    
    # RGBA without transparent pixels must be rejected.
    overrides = [{"section": "B_Foreground_Sides", "artifact_id": b_deriv_id}]
    with pytest.raises(ValueError, match="transparent"):
        imported_catalog.activate_scene(scene_id, overrides)
    
    # Test that using a derivative from a different source asset is rejected
    a_source_asset_id = scene["sections"].get("A_Background", "")
    a_deriv = imported_catalog.derive(
        asset_id=a_source_asset_id,
        crop=[0.2, 0.2, 0.6, 0.6],
        mask={"mode": "none"},
        kind="environment"
    )
    a_deriv_id = a_deriv["derivative_id"]
    
    overrides_wrong = [{"section": "B_Foreground_Sides", "artifact_id": a_deriv_id}]
    with pytest.raises(ValueError, match="must map to source asset"):
        imported_catalog.activate_scene(scene_id, overrides_wrong)


def test_activate_scene_rejects_wrong_source_asset(imported_catalog):
    cat = imported_catalog.catalog()
    scene = cat["scenes"][0]
    scene_id = scene["scene_id"]
    
    asset_id_a = cat["assets"][0]["asset_id"]
    asset_id_b = cat["assets"][1]["asset_id"] if len(cat["assets"]) > 1 else asset_id_a
    
    deriv = imported_catalog.derive(
        asset_id=asset_id_a,
        crop=[0.1, 0.1, 0.8, 0.8],
        mask={"mode": "edge_connected", "color": [255, 255, 255], "tolerance": 10, "feather": 1},
        kind="environment"
    )
    deriv_id = deriv["derivative_id"]
    
    overrides = [{"section": "B_Foreground_Sides", "artifact_id": deriv_id, "x": 0, "y": 0, "w": 100, "h": 100, "travel": 0.3}]
    
    if deriv.get("source_asset_id") != asset_id_b:
        with pytest.raises(ValueError, match="must map to source asset"):
            imported_catalog.activate_scene(scene_id, overrides)


def test_source_mode_toggle(imported_catalog):
    dto = imported_catalog.runtime_dto()
    assert dto["source_mode"] is False
    
    cat = imported_catalog.catalog()
    # Use location asset for caller
    loc_asset = next((a for a in cat["assets"] if a["source_package"] == "Bestiary_Characters.zip"), None)
    assert loc_asset is not None
    asset_id = loc_asset["asset_id"]
    deriv = imported_catalog.derive(
        asset_id=asset_id,
        crop=[0.2, 0.2, 0.6, 0.6],
        mask={"mode": "edge_connected", "color": [255, 255, 255], "tolerance": 10, "feather": 1},
        kind="character"
    )
    deriv_id = deriv["derivative_id"]
    imported_catalog.add_caller(deriv_id, "Test persona", reviewed=True)
    
    scene = cat["scenes"][0]
    scene_id = scene["scene_id"]
    b_source_asset_id = scene["sections"].get("B_Foreground_Sides", "")
    b_deriv = imported_catalog.derive(
        asset_id=b_source_asset_id,
        crop=[0.2, 0.2, 0.6, 0.6],
        mask={"mode": "edge_connected", "color": [255, 255, 255], "tolerance": 10, "feather": 1},
        kind="environment"
    )
    b_deriv_id = b_deriv["derivative_id"]
    overrides = [{"section": "B_Foreground_Sides", "artifact_id": b_deriv_id}]
    imported_catalog.activate_scene(scene_id, overrides)
    
    result = imported_catalog.set_source_mode(True)
    assert result["source_mode"] is True
    
    dto = imported_catalog.runtime_dto()
    assert dto["source_mode"] is True
    
    result = imported_catalog.set_source_mode(False)
    assert result["source_mode"] is False
    
    dto = imported_catalog.runtime_dto()
    assert dto["source_mode"] is False
    assert len(dto["characters"]) == 1
    assert dto["scene"]["scene_id"] == scene_id


def test_source_mode_requires_caller_and_scene(imported_catalog):
    with pytest.raises(ValueError, match="At least one caller"):
        imported_catalog.set_source_mode(True)


def test_source_mode_rejects_opaque_caller(imported_catalog):
    source = imported_catalog.catalog()["assets"][0]
    derivative = imported_catalog.derive(source["asset_id"], None, {"mode": "none"}, "character")
    assert derivative["transparent_pixel_count"] == 0
    with pytest.raises(ValueError, match="transparent"):
        imported_catalog.add_caller(derivative["derivative_id"], "Fixture", True)


def test_file_serving(imported_catalog):
    cat = imported_catalog.catalog()
    asset_id = cat["assets"][0]["asset_id"]
    
    path, size = imported_catalog.serve_file(asset_id)
    assert path.exists()
    assert size > 0
    assert size <= 16 * 1024 * 1024


def test_file_serving_unknown_id(imported_catalog):
    with pytest.raises(KeyError):
        imported_catalog.serve_file("unknown-asset-id")


def test_persistence_across_restart(temp_dirs, mock_packages):
    engine_root, data_dir, asset_root = temp_dirs
    packages, expected = mock_packages
    
    runtime1 = create_art_runtime(engine_root, data_dir)
    runtime1.configure(str(asset_root))
    
    import_packages(packages, asset_root, expected_counts=expected)
    
    cat = runtime1.catalog()
    loc_asset = next((a for a in cat["assets"] if a["source_package"] == "Bestiary_Characters.zip"), None)
    assert loc_asset is not None
    asset_id = loc_asset["asset_id"]
    deriv = runtime1.derive(
        asset_id=asset_id,
        crop=[0.2, 0.2, 0.6, 0.6],
        mask={"mode": "edge_connected", "color": [255, 255, 255], "tolerance": 10, "feather": 1},
        kind="character"
    )
    deriv_id = deriv["derivative_id"]
    runtime1.add_caller(deriv_id, "Test persona", reviewed=True)
    
    scene = cat["scenes"][0]
    scene_id = scene["scene_id"]
    b_source_asset_id = scene["sections"].get("B_Foreground_Sides", "")
    b_deriv = runtime1.derive(
        asset_id=b_source_asset_id,
        crop=[0.2, 0.2, 0.6, 0.6],
        mask={"mode": "edge_connected", "color": [255, 255, 255], "tolerance": 10, "feather": 1},
        kind="environment"
    )
    b_deriv_id = b_deriv["derivative_id"]
    overrides = [{"section": "B_Foreground_Sides", "artifact_id": b_deriv_id}]
    runtime1.activate_scene(scene_id, overrides)
    runtime1.set_source_mode(True)
    
    runtime2 = create_art_runtime(engine_root, data_dir)
    runtime2.configure(str(asset_root))
    
    dto = runtime2.runtime_dto()
    assert dto["source_mode"] is True
    assert len(dto["characters"]) == 1
    assert dto["scene"] is not None


def test_no_global_state_leak(temp_dirs, mock_packages):
    engine_root, data_dir1, asset_root = temp_dirs
    data_dir2 = data_dir1.parent / f"data2_{uuid.uuid4().hex[:8]}"
    data_dir2.mkdir()
    packages, expected = mock_packages
    
    import_packages(packages, asset_root, expected_counts=expected)
    
    runtime1 = create_art_runtime(engine_root, data_dir1)
    runtime1.configure(str(asset_root))
    
    cat = runtime1.catalog()
    loc_asset = next((a for a in cat["assets"] if a["source_package"] == "Bestiary_Characters.zip"), None)
    assert loc_asset is not None
    asset_id = loc_asset["asset_id"]
    deriv = runtime1.derive(
        asset_id=asset_id,
        crop=[0.2, 0.2, 0.6, 0.6],
        mask={"mode": "edge_connected", "color": [255, 255, 255], "tolerance": 10, "feather": 1},
        kind="character"
    )
    deriv_id = deriv["derivative_id"]
    runtime1.add_caller(deriv_id, "Test persona", reviewed=True)
    
    runtime2 = create_art_runtime(engine_root, data_dir2)
    runtime2.configure(str(asset_root))
    
    dto = runtime2.runtime_dto()
    assert dto["characters"] == []
    assert dto["source_mode"] is False


def test_malformed_derive_request(imported_catalog):
    with pytest.raises(KeyError):
        imported_catalog.derive("invalid-id", None, {"mode": "none"}, "character")
    
    with pytest.raises(KeyError):
        imported_catalog.derive("invalid-id", [0.1, 0.1], {"mode": "none"}, "character")
    
    with pytest.raises(KeyError):
        imported_catalog.derive("invalid-id", None, {"mode": "invalid"}, "character")


def test_malformed_add_caller(imported_catalog):
    with pytest.raises(ValueError):
        imported_catalog.add_caller("invalid-id", "persona", reviewed=False)
    
    with pytest.raises(KeyError):
        imported_catalog.add_caller("", "persona", reviewed=True)


def test_malformed_activate_scene(imported_catalog):
    with pytest.raises(KeyError):
        imported_catalog.activate_scene("invalid-scene", "not-a-list")
    
    with pytest.raises(KeyError):
        imported_catalog.activate_scene("invalid-scene", [{"section": "A_Background"}])


def test_standalone_intake_creates_only_prepared_metadata(imported_catalog):
    cat = imported_catalog.catalog()
    loc_asset = next((a for a in cat["assets"] if a["source_package"] == "Bestiary_Characters.zip"), None)
    assert loc_asset is not None
    asset_id = loc_asset["asset_id"]
    
    deriv = imported_catalog.derive(
        asset_id=asset_id,
        crop=[0.2, 0.2, 0.6, 0.6],
        mask={"mode": "edge_connected", "color": [255, 255, 255], "tolerance": 10, "feather": 1},
        kind="character"
    )
    deriv_id = deriv["derivative_id"]
    imported_catalog.add_caller(deriv_id, "Test persona", reviewed=True)
    
    dto = imported_catalog.runtime_dto()
    assert not dto["source_mode"] and len(dto["characters"]) == 1
    assert dto["scene"] is None


def test_legacy_catalog_still_accessible(imported_catalog):
    dto = imported_catalog.runtime_dto()
    cat = imported_catalog.catalog()
    assert len(cat["assets"]) > 0
    assert len(cat["scenes"]) > 0


import zipfile
from PIL import Image


def test_rig_snapshot_reuses_validation_and_rejects_changed_png(temp_dirs, monkeypatch):
    engine_root, data_dir, asset_root = temp_dirs
    runtime = ArtRuntime(engine_root, data_dir)
    runtime.configure(str(asset_root))
    source = asset_root / "source.PNG"
    source.write_bytes(make_png())
    calls = []
    def validate(root):
        calls.append(root)
        if source.read_bytes() != make_png():
            raise ValueError("source hash changed")
        return [{"rig_id": "reviewed", "mouth": [0, 0, .2, .2]}]
    monkeypatch.setattr("art_runtime.load_rigs", validate)
    rigs, error = runtime._rig_snapshot()
    assert not error and len(calls) == 1
    rigs[0]["mouth"][0] = 99
    assert runtime._rig_snapshot()[0][0]["mouth"][0] == 0
    assert len(calls) == 1
    source.write_bytes(b"changed PNG")
    rigs, error = runtime._rig_snapshot()
    assert rigs == [] and "hash changed" in error and len(calls) == 2


def test_rig_snapshot_invalidates_binding_and_library_changes(temp_dirs, monkeypatch):
    engine_root, data_dir, asset_root = temp_dirs
    runtime = ArtRuntime(engine_root, data_dir)
    runtime.configure(str(asset_root))
    calls = []
    monkeypatch.setattr("art_runtime.load_rigs", lambda root: calls.append(root) or [])
    runtime._rig_snapshot()
    for name in ("derivatives/manifest.json", "rigs/manifest.json", "rigs/mouth-libraries.json", "custom/catalog.json"):
        path = asset_root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('{"changed":true}')
        runtime._rig_snapshot()
    assert len(calls) == 5
    (asset_root / "rigs/mouth-libraries.json").unlink()
    runtime._rig_snapshot()
    assert len(calls) == 6


def test_runtime_hash_validation_does_not_hold_call_state_lock(temp_dirs, monkeypatch):
    from types import SimpleNamespace
    engine_root, data_dir, asset_root = temp_dirs
    runtime = ArtRuntime(engine_root, data_dir)
    runtime.configure(str(asset_root))
    runtime._engine = SimpleNamespace(lock=threading.RLock())
    validating, release = threading.Event(), threading.Event()
    def validate(root):
        validating.set()
        assert release.wait(2)
        return []
    monkeypatch.setattr("art_runtime.load_rigs", validate)
    thread = threading.Thread(target=runtime.runtime_dto)
    thread.start()
    try:
        assert validating.wait(1)
        assert runtime._engine.lock.acquire(timeout=.1), "state/audio/interrupt must remain available during rig validation"
        runtime._engine.lock.release()
    finally:
        release.set(); thread.join(2)
    assert not thread.is_alive()
