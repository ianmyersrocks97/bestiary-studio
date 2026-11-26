import hashlib
import json
import shutil
import tempfile
from pathlib import Path

import pytest
from PIL import Image

from worker.art_derivatives import (
    prepare_derivative,
    load_derivatives,
    resolve_artifact,
    import_custom_source,
    _MAX_PX,
    _MAX_FILE_BYTES,
)


def test_label_erasure_and_small_debris_preserve_source_colors():
    from PIL import ImageDraw
    from worker.art_derivatives import _apply_mask
    original = Image.new("RGBA", (20, 20), (255, 255, 255, 255))
    draw = ImageDraw.Draw(original)
    draw.rectangle((2, 2, 5, 5), fill=(20, 20, 20, 255))
    draw.rectangle((10, 8, 17, 17), fill=(90, 50, 140, 255))
    original.putpixel((18, 1), (200, 20, 20, 255))
    result = _apply_mask(original.copy(), {"mode": "edge_connected", "color": [255, 255, 255], "tolerance": 0, "erase_rects": [[0, 0, .4, .35]], "min_component_area": 4})
    assert result.getpixel((3, 3))[3] == 0
    assert result.getpixel((18, 1))[3] == 0
    assert result.getpixel((12, 10)) == original.getpixel((12, 10))
    assert result.convert("RGB").tobytes() == original.convert("RGB").tobytes()


def test_component_threshold_and_color_reject_boolean_values():
    from worker.art_derivatives import _apply_mask
    image = Image.new("RGBA", (12, 12), (255, 255, 255, 255))
    with pytest.raises(ValueError):
        _apply_mask(image, {"mode": "none", "min_component_area": True})
    with pytest.raises(ValueError):
        _apply_mask(image, {"mode": "edge_connected", "color": [True, 255, 255]})


def _make_rgba(w: int, h: int, color: tuple[int, int, int, int]) -> Image.Image:
    return Image.new("RGBA", (w, h), color)


def _make_rgb(w: int, h: int, color: tuple[int, int, int]) -> Image.Image:
    return Image.new("RGB", (w, h), color)


def _write_png(path: Path, im: Image.Image):
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path, format="PNG")


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


@pytest.fixture
def temp_root():
    tmp = Path(tempfile.mkdtemp(prefix="bestiary_test_"))
    yield tmp
    shutil.rmtree(tmp, ignore_errors=True)


@pytest.fixture
def catalog_root(temp_root):
    assets_dir = temp_root / "assets"
    assets_dir.mkdir()
    src_png = assets_dir / "char_base.png"
    im = _make_rgba(100, 100, (255, 100, 50, 255))
    _write_png(src_png, im)
    sha = _sha256_file(src_png)
    catalog = {
        "schema_version": 1,
        "assets": [
            {
                "asset_id": "char_001",
                "canonical_id": "Character_001",
                "display_name": "Test Character",
                "source_package": "base_pack",
                "source_filename": "char_base.png",
                "source_path": "assets/char_base.png",
                "source_id": "char_001_src",
                "width": 100,
                "height": 100,
                "sha256": sha,
            }
        ],
    }
    (temp_root / "catalog.json").write_text(json.dumps(catalog), encoding="utf-8")
    return temp_root


class TestAlphaRetention:
    def test_prepare_derivative_rgba_preserved_mask_none(self, catalog_root):
        entry = prepare_derivative(catalog_root, "char_001", mask={"mode": "none"}, kind="character")
        deriv_path = catalog_root / entry["derivative_path"]
        with Image.open(deriv_path) as im:
            assert im.mode == "RGBA"
            alpha = im.split()[-1]
            assert all(p == 255 for p in alpha.get_flattened_data())
        assert entry["has_alpha"] is True
        assert entry["transparent_pixel_count"] == 0

    def test_prepare_derivative_no_mask_rgba(self, catalog_root):
        entry = prepare_derivative(catalog_root, "char_001", kind="character")
        deriv_path = catalog_root / entry["derivative_path"]
        with Image.open(deriv_path) as im:
            assert im.mode == "RGBA"
        assert entry["has_alpha"] is True


class TestMaskBoundary:
    def test_mask_removes_only_boundary_cream(self, catalog_root):
        assets_dir = catalog_root / "assets"
        im = _make_rgba(200, 200, (255, 253, 240, 255))
        for y in range(50, 150):
            for x in range(50, 150):
                im.putpixel((x, y), (255, 255, 255, 255))
        src_png = assets_dir / "cream_boundary.png"
        _write_png(src_png, im)
        sha = _sha256_file(src_png)
        catalog = json.loads((catalog_root / "catalog.json").read_text(encoding="utf-8"))
        catalog["assets"].append({
            "asset_id": "cream_test",
            "canonical_id": "Cream_Test",
            "display_name": "Cream Boundary Test",
            "source_package": "test",
            "source_filename": "cream_boundary.png",
            "source_path": "assets/cream_boundary.png",
            "source_id": "cream_src",
            "width": 200,
            "height": 200,
            "sha256": sha,
        })
        (catalog_root / "catalog.json").write_text(json.dumps(catalog), encoding="utf-8")

        entry = prepare_derivative(
            catalog_root,
            "cream_test",
            mask={"mode": "edge_connected", "color": [255, 253, 240], "tolerance": 5, "feather": 0},
            kind="character",
        )
        deriv_path = catalog_root / entry["derivative_path"]
        with Image.open(deriv_path) as out:
            alpha = out.split()[-1]
            # After trim with 8px padding, white region is at [8:108, 8:108] in 116x116 image
            # Check a point well inside the white region
            assert alpha.getpixel((50, 50)) == 255, "interior white was removed"
            assert alpha.getpixel((80, 80)) == 255, "interior white was removed"
            # Check that padding is transparent
            assert alpha.getpixel((0, 0)) == 0
            assert alpha.getpixel((115, 115)) == 0


class TestHashIntegrity:
    def test_png_sha_matches_file_and_resolver(self, catalog_root):
        entry = prepare_derivative(catalog_root, "char_001", kind="character")
        deriv_path = catalog_root / entry["derivative_path"]
        file_sha = _sha256_file(deriv_path)
        assert file_sha == entry["sha256"]
        resolved = resolve_artifact(catalog_root, entry["derivative_id"])
        assert resolved == deriv_path
        assert _sha256_file(resolved) == entry["sha256"]


class TestCustomOnlyWorkflow:
    def test_custom_import_prepare_resolve(self, temp_root):
        src = temp_root / "custom_src.png"
        im = _make_rgba(64, 64, (100, 200, 50, 200))
        _write_png(src, im)
        entry = import_custom_source(temp_root, src, "My Custom Char")
        assert entry["asset_id"].startswith("custom-")
        assert entry["section"] == "custom"
        custom_cat = temp_root / "custom" / "catalog.json"
        assert custom_cat.exists()

        deriv = prepare_derivative(temp_root, entry["asset_id"], kind="character")
        assert deriv["source_package"] == "user-upload"
        assert deriv["derivative_id"] in load_derivatives(temp_root)[0]["derivative_id"]

        resolved = resolve_artifact(temp_root, deriv["derivative_id"])
        assert resolved.exists()
        assert _sha256_file(resolved) == deriv["sha256"]


class TestPathSecurity:
    def test_bad_paths_rejected(self, catalog_root):
        # Test that custom import rejects symlinks
        import tempfile
        tmp = Path(tempfile.mkdtemp(prefix="symlink_test_"))
        try:
            real = tmp / "real.png"
            _write_png(real, _make_rgba(10, 10, (255, 0, 0, 255)))
            link = tmp / "evil.png"
            try:
                link.symlink_to(real)
                from worker.art_derivatives import import_custom_source
                with pytest.raises(ValueError, match="symlink"):
                    import_custom_source(tmp, link, "Evil")
            except OSError:
                pytest.skip("symlinks not supported")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_mask_unknown_keys_rejected(self, catalog_root):
        with pytest.raises(ValueError, match="unknown keys"):
            prepare_derivative(catalog_root, "char_001", mask={"mode": "edge_connected", "color": [255, 255, 255], "evil": "hack"})

    def test_mask_invalid_tolerance_rejected(self, catalog_root):
        with pytest.raises(ValueError, match="tolerance"):
            prepare_derivative(catalog_root, "char_001", mask={"mode": "edge_connected", "color": [255, 255, 255], "tolerance": 101})

    def test_mask_bool_rejected(self, catalog_root):
        with pytest.raises(ValueError):
            prepare_derivative(catalog_root, "char_001", mask={"mode": "edge_connected", "color": [255, 255, 255], "tolerance": True})

    def test_crop_nan_rejected(self, catalog_root):
        with pytest.raises(ValueError):
            prepare_derivative(catalog_root, "char_001", crop=[0.1, 0.1, float("nan"), 0.5])

    def test_symlink_rejected(self, catalog_root, temp_root):
        real = temp_root / "real.png"
        _write_png(real, _make_rgba(10, 10, (255, 0, 0, 255)))
        link = temp_root / "assets" / "evil.png"
        try:
            link.symlink_to(real)
        except OSError:
            pytest.skip("symlinks not supported")
        with pytest.raises(ValueError, match="symlink"):
            import_custom_source(catalog_root, link, "Evil")


class TestSourceImmutability:
    def test_source_unchanged_after_prepare(self, catalog_root):
        src_path = catalog_root / "assets" / "char_base.png"
        orig_sha = _sha256_file(src_path)
        prepare_derivative(catalog_root, "char_001", kind="character")
        assert _sha256_file(src_path) == orig_sha

    def test_repeat_params_same_deriv_id(self, catalog_root):
        e1 = prepare_derivative(catalog_root, "char_001", crop=[0.1, 0.1, 0.5, 0.5], kind="character")
        e2 = prepare_derivative(catalog_root, "char_001", crop=[0.1, 0.1, 0.5, 0.5], kind="character")
        assert e1["derivative_id"] == e2["derivative_id"]


class TestDerivativeTampering:
    def test_tampered_derivative_rejected(self, catalog_root):
        entry = prepare_derivative(catalog_root, "char_001", kind="character")
        deriv_path = catalog_root / entry["derivative_path"]
        with Image.open(deriv_path) as im:
            im.putpixel((0, 0), (0, 0, 0, 255))
            im.save(deriv_path, format="PNG")
        with pytest.raises(ValueError, match="derivative hash mismatch"):
            resolve_artifact(catalog_root, entry["derivative_id"])


class TestMetadataCompleteness:
    def test_entry_has_all_required_fields(self, catalog_root):
        # Use a mask color that doesn't match the source (which is 255,100,50)
        entry = prepare_derivative(catalog_root, "char_001", crop=[0.1, 0.1, 0.5, 0.5], mask={"mode": "edge_connected", "color": [0, 0, 255], "tolerance": 10}, kind="character")
        required = [
            "derivative_id", "source_package", "source_filename", "source_path",
            "source_asset_id", "source_sha256", "canonical_id", "display_name",
            "source_id", "derivative_path", "sha256", "width", "height",
            "has_alpha", "transparent_pixel_count", "opaque_bbox",
            "crop", "mask", "trim", "processing_steps",
            "kind", "needs_review", "boundary_touch", "rig_approved", "limitations",
        ]
        for k in required:
            assert k in entry, f"missing field: {k}"
        assert entry["rig_approved"] is False
        assert entry["needs_review"] is True
        assert entry["kind"] == "character"
        assert "single view" in entry["limitations"]
        assert entry["has_alpha"] is True
        assert isinstance(entry["transparent_pixel_count"], int)
        assert entry["crop"]["normalized"] == [0.1, 0.1, 0.5, 0.5]
        assert entry["crop"]["pixel"] is not None


class TestUnknownKind:
    def test_unknown_kind_rejected(self, catalog_root):
        with pytest.raises(ValueError, match="unknown kind"):
            prepare_derivative(catalog_root, "char_001", kind="invalid_kind")


class TestSizeLimits:
    def test_large_file_rejected(self, temp_root):
        big = temp_root / "big.png"
        im = _make_rgba(8000, 8000, (255, 255, 255, 255))
        _write_png(big, im)
        with pytest.raises(ValueError, match="pixel cap|too large"):
            import_custom_source(temp_root, big, "Big")


class TestOpaqueBBoxFromAlpha:
    def test_opaque_bbox_from_alpha_not_rgb(self, catalog_root):
        assets_dir = catalog_root / "assets"
        im = _make_rgba(100, 100, (0, 0, 0, 0))
        for y in range(20, 80):
            for x in range(20, 80):
                im.putpixel((x, y), (255, 0, 0, 255))
        src_png = assets_dir / "alpha_bbox.png"
        _write_png(src_png, im)
        sha = _sha256_file(src_png)
        catalog = json.loads((catalog_root / "catalog.json").read_text(encoding="utf-8"))
        catalog["assets"].append({
            "asset_id": "alpha_bbox",
            "canonical_id": "Alpha_BBox",
            "display_name": "Alpha BBox Test",
            "source_package": "test",
            "source_filename": "alpha_bbox.png",
            "source_path": "assets/alpha_bbox.png",
            "source_id": "ab_src",
            "width": 100,
            "height": 100,
            "sha256": sha,
        })
        (catalog_root / "catalog.json").write_text(json.dumps(catalog), encoding="utf-8")
        entry = prepare_derivative(catalog_root, "alpha_bbox", kind="character")
        assert entry["opaque_bbox"] == [8, 8, 68, 68]
        assert entry["trim"] == [12, 12, 88, 88]


class TestTrimAndCropOrder:
    def test_boundary_flag_before_trim(self, catalog_root):
        assets_dir = catalog_root / "assets"
        im = _make_rgba(100, 100, (255, 255, 255, 255))
        for y in range(10, 90):
            for x in range(10, 90):
                im.putpixel((x, y), (255, 0, 0, 255))
        src_png = assets_dir / "boundary.png"
        _write_png(src_png, im)
        sha = _sha256_file(src_png)
        catalog = json.loads((catalog_root / "catalog.json").read_text(encoding="utf-8"))
        catalog["assets"].append({
            "asset_id": "boundary_test",
            "canonical_id": "Boundary_Test",
            "display_name": "Boundary Test",
            "source_package": "test",
            "source_filename": "boundary.png",
            "source_path": "assets/boundary.png",
            "source_id": "bt_src",
            "width": 100,
            "height": 100,
            "sha256": sha,
        })
        (catalog_root / "catalog.json").write_text(json.dumps(catalog), encoding="utf-8")
        entry = prepare_derivative(catalog_root, "boundary_test", crop=[0.0, 0.0, 1.0, 1.0], kind="character")
        assert entry["boundary_touch"] is True
        assert entry["needs_review"] is True


if __name__ == "__main__":
    pytest.main([__file__, "-v"])


def test_scene_alpha_fade_preserves_existing_alpha_and_rgb():
    from art_derivatives import _apply_mask
    image = Image.new("RGBA", (12, 10), (71, 83, 97, 128))
    result = _apply_mask(image, {"mode": "none", "fade_rows": [2, 1]})
    assert result.getpixel((5, 0)) == (71, 83, 97, 0)
    assert result.getpixel((5, 1)) == (71, 83, 97, 64)
    assert result.getpixel((5, 5)) == (71, 83, 97, 128)
    assert result.getpixel((5, 9)) == (71, 83, 97, 0)
    with pytest.raises(ValueError):
        _apply_mask(image, {"mode": "none", "fade_rows": [True, 0]})
