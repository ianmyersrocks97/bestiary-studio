#!/usr/bin/env python3
"""
Tests for Bestiary Art Catalog.
"""

import json
import tempfile
import zipfile
from pathlib import Path

import pytest

from worker.art_catalog import (
    OFFICIAL_PACKAGES,
    EXPECTED_TOTAL,
    SCENE_SECTIONS,
    validate_windows_path,
    is_safe_destination,
    sha256_bytes,
    sha256_file,
    validate_png,
    compute_asset_id,
    extract_package,
    build_catalog,
    import_packages,
    load_catalog,
    verify_catalog,
    Catalog,
    AssetEntry,
    SceneEntry,
    PackageInfo,
)


def make_png_bytes(width: int = 100, height: int = 100, mode: str = "RGB") -> bytes:
    from PIL import Image
    import io
    img = Image.new(mode, (width, height), color="red")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def get_png_prefix(package_key: str) -> str:
    """Get the PNG directory prefix for a package."""
    if "Characters" in package_key:
        return "Bestiary_Art_Export/Characters"
    elif "Locations" in package_key:
        return "Bestiary_Art_Export/Locations"
    elif "Interiors" in package_key:
        return "Bestiary_Art_Export/Locations"
    return f"Bestiary_Art_Export/{package_key.replace('.zip', '')}"


def make_test_zip(zip_path: Path, package_key: str, png_count: int, index_data: list | dict, csv_rows: list[dict] | None = None):
    """Create a test ZIP with the expected structure."""
    png_prefix = get_png_prefix(package_key)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for i in range(png_count):
            png_data = make_png_bytes(64, 64)
            zf.writestr(f"{png_prefix}/asset_{i:03d}.png", png_data)

        index_name = {
            "Bestiary_Characters.zip": "Bestiary_Art_Export/Characters/Image_Index.json",
            "Bestiary_Locations.zip": "Bestiary_Art_Export/Locations/Image_Index.json",
            "Bestiary_Interiors_01-50.zip": "Bestiary_Art_Export/Locations/Interiors_01-50_Index.json",
        }[package_key]
        rows = index_data.get("images", []) if isinstance(index_data, dict) else index_data
        for record in rows:
            record.setdefault("width", 64)
            record.setdefault("height", 64)
        zf.writestr(index_name, json.dumps(index_data).encode())

        csv_name = {
            "Bestiary_Characters.zip": "Bestiary_Art_Export/Characters/Image_Index.csv",
            "Bestiary_Locations.zip": "Bestiary_Art_Export/Locations/Image_Index.csv",
            "Bestiary_Interiors_01-50.zip": "Bestiary_Art_Export/Locations/Interiors_01-50_Index.csv",
        }[package_key]
        if csv_rows:
            import csv
            import io
            buf = io.StringIO()
            writer = csv.DictWriter(buf, fieldnames=["file", "canonical_id", "name", "section", "source_id"])
            writer.writeheader()
            for row in csv_rows:
                writer.writerow(row)
            zf.writestr(csv_name, buf.getvalue().encode())

        for meta in [
            "Bestiary_Art_Export/README.txt",
            f"Bestiary_Art_Export/{'Characters' if 'Characters' in package_key else 'Locations'}/NAMING_NOTES.txt",
        ]:
            zf.writestr(meta, f"Test metadata for {meta}")


def make_index_record(package_key: str, index: int, canonical_id: str, name: str, section: str, source_id: str) -> dict:
    """Create an index record with the correct file path for the package."""
    png_prefix = get_png_prefix(package_key)
    return {
        "file": f"{png_prefix}/asset_{index:03d}.png",
        "canonical_id": canonical_id,
        "name": name,
        "section": section,
        "source_id": source_id,
    }


class TestValidators:
    def test_validate_windows_path_valid(self):
        assert validate_windows_path("folder/file.png")
        assert validate_windows_path("Bestiary_Art_Export/Characters/asset.png")

    def test_validate_windows_path_invalid(self):
        assert not validate_windows_path("")
        assert not validate_windows_path("../evil.png")
        assert not validate_windows_path("folder/..")
        assert not validate_windows_path("CON.png")
        assert not validate_windows_path("folder/AUX.txt")
        assert not validate_windows_path("folder/file:.png")
        assert not validate_windows_path("folder/COM1.png")

    def test_is_safe_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            dest = base / "sub" / "file.png"
            assert is_safe_destination(dest, base)
            dest_outside = Path(tmp).parent / "evil.png"
            assert not is_safe_destination(dest_outside, base)

    def test_sha256_bytes(self):
        assert sha256_bytes(b"test") == hashlib.sha256(b"test").hexdigest()

    def test_sha256_file(self):
        with tempfile.NamedTemporaryFile(delete=False) as f:
            f.write(b"hello")
            f.flush()
            assert sha256_file(Path(f.name)) == hashlib.sha256(b"hello").hexdigest()
        Path(f.name).unlink()

    def test_validate_png(self):
        png_data = make_png_bytes(100, 50)
        w, h, has_alpha, tp, bbox = validate_png(png_data)
        assert w == 100
        assert h == 50
        assert has_alpha is False
        assert tp == 0
        assert bbox == [0, 0, 100, 50]

    def test_validate_png_rgba(self):
        png_data = make_png_bytes(100, 50, "RGBA")
        w, h, has_alpha, tp, bbox = validate_png(png_data)
        assert has_alpha is True
        assert bbox is not None

    def test_validate_png_max_pixels(self):
        with pytest.raises(ValueError, match="exceeds max pixels"):
            validate_png(make_png_bytes(7000, 7000))

    def test_compute_asset_id(self):
        aid = compute_asset_id("pkg.zip", "file.png", "abc123")
        assert len(aid) == 32


class TestExtractPackage:
    def test_extract_characters(self):
        with tempfile.TemporaryDirectory() as tmp:
            zip_path = Path(tmp) / "Bestiary_Characters.zip"
            index_data = [
                {"file": "Bestiary_Art_Export/Characters/asset_000.png", "canonical_id": "P-001", "name": "Test", "section": "A_Background", "source_id": "src1"},
            ]
            make_test_zip(zip_path, "Bestiary_Characters.zip", 1, index_data)
            asset_root = Path(tmp) / "assets"
            assets, idx_records, csv_records, metadata, png_count, archive_sha = extract_package(
                "Bestiary_Characters.zip", zip_path, asset_root, 1
            )
            assert png_count == 1
            assert len(assets) == 1
            assert assets[0].source_package == "Bestiary_Characters.zip"
            assert assets[0].source_path.startswith("Bestiary_Art_Export/")
            assert len(idx_records) == 1
            assert "README.txt" in "".join(metadata.keys())

    def test_extract_interiors_canonical_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            zip_path = Path(tmp) / "Bestiary_Interiors_01-50.zip"
            index_data = {
                "images": [
                    {"relative_path": "Bestiary_Art_Export/Locations/Interiors_01-50/asset_000.png", "canonical_number": 1, "canonical_place": "Test Place", "original_scene_id": "SCN-001", "source_id": "src1", "section": "A_Background"},
                ]
            }
            make_test_zip(zip_path, "Bestiary_Interiors_01-50.zip", 1, index_data)
            asset_root = Path(tmp) / "assets"
            assets, idx_records, csv_records, metadata, png_count, archive_sha = extract_package(
                "Bestiary_Interiors_01-50.zip", zip_path, asset_root, 1
            )
            assert png_count == 1
            assert len(idx_records) == 1
            assert idx_records[0]["canonical_number"] == 1
            assert idx_records[0]["original_scene_id"] == "SCN-001"

    def test_extract_png_count_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            zip_path = Path(tmp) / "Bestiary_Characters.zip"
            make_test_zip(zip_path, "Bestiary_Characters.zip", 5, [])
            asset_root = Path(tmp) / "assets"
            with pytest.raises(ValueError, match="PNG count mismatch"):
                extract_package("Bestiary_Characters.zip", zip_path, asset_root, 3)

    def test_extract_unsafe_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            zip_path = Path(tmp) / "Bestiary_Characters.zip"
            with zipfile.ZipFile(zip_path, "w") as zf:
                png_data = make_png_bytes(64, 64)
                zf.writestr("../evil.png", png_data)
                zf.writestr("Bestiary_Art_Export/Characters/Image_Index.json", "[]")
                zf.writestr("Bestiary_Art_Export/Characters/Image_Index.csv", "file,canonical_id\n")
            asset_root = Path(tmp) / "assets"
            with pytest.raises(ValueError, match="Unsafe path"):
                extract_package("Bestiary_Characters.zip", zip_path, asset_root, 1)


class TestBuildCatalog:
    def test_build_catalog_basic(self):
        with tempfile.TemporaryDirectory() as tmp:
            packages = {}
            for key, count in OFFICIAL_PACKAGES.items():
                zip_path = Path(tmp) / key
                if "Interiors" in key:
                    index_data = {
                        "images": [
                            {"relative_path": f"{get_png_prefix(key)}/asset_{i:03d}.png", "canonical_number": i, "canonical_place": f"Place {i}", "original_scene_id": f"SCN-{i:03d}", "source_id": f"src{i}", "section": ""}
                            for i in range(min(count, 3))
                        ]
                    }
                else:
                    index_data = [
                        make_index_record(key, i, f"ID-{i:03d}", f"Name {i}", "", f"src{i}")
                        for i in range(min(count, 3))
                    ]
                make_test_zip(zip_path, key, min(count, 3), index_data)
                packages[key] = zip_path

            asset_root = Path(tmp) / "assets"
            expected_counts = {k: min(v, 3) for k, v in OFFICIAL_PACKAGES.items()}
            catalog = build_catalog(packages, asset_root, expected_counts)

            assert isinstance(catalog, Catalog)
            assert len(catalog.packages) == 3
            assert len(catalog.assets) == 9
            for asset in catalog.assets:
                assert asset.canonical_id is not None
                assert asset.identity_status == "verified"
                assert asset.source_path.startswith("Bestiary_Art_Export/")

    def test_build_catalog_interiors_canonical_id_format(self):
        with tempfile.TemporaryDirectory() as tmp:
            zip_path = Path(tmp) / "Bestiary_Interiors_01-50.zip"
            index_data = {
                "images": [
                    {"relative_path": "Bestiary_Art_Export/Locations/asset_000.png", "canonical_number": 5, "canonical_place": "Place", "original_scene_id": "SCN-001", "source_id": "src1", "section": "A_Background"},
                    {"relative_path": "Bestiary_Art_Export/Locations/asset_001.png", "canonical_number": None, "canonical_place": "Unnumbered", "original_scene_id": "SCN-002", "source_id": "src2", "section": "A_Background"},
                ]
            }
            make_test_zip(zip_path, "Bestiary_Interiors_01-50.zip", 2, index_data)
            packages = {"Bestiary_Interiors_01-50.zip": zip_path}
            asset_root = Path(tmp) / "assets"
            expected_counts = {"Bestiary_Interiors_01-50.zip": 2}
            catalog = build_catalog(packages, asset_root, expected_counts)

            interior_assets = [a for a in catalog.assets if a.source_package == "Bestiary_Interiors_01-50.zip"]
            assert interior_assets[0].canonical_id == "Interior_005"
            assert interior_assets[0].index_records["json"]["original_scene_id"] == "SCN-001"
            assert interior_assets[1].canonical_id is None
            assert interior_assets[1].identity_status == "review"

    def test_build_catalog_scene_grouping(self):
        with tempfile.TemporaryDirectory() as tmp:
            zip_path = Path(tmp) / "Bestiary_Characters.zip"
            index_data = [
                make_index_record("Bestiary_Characters.zip", i, "SCENE-001", "Test Scene", sec, "SRC-001")
                for i, sec in enumerate(SCENE_SECTIONS)
            ]
            make_test_zip(zip_path, "Bestiary_Characters.zip", 4, index_data)
            packages = {"Bestiary_Characters.zip": zip_path}
            asset_root = Path(tmp) / "assets"
            expected_counts = {"Bestiary_Characters.zip": 4}
            catalog = build_catalog(packages, asset_root, expected_counts)

            assert len(catalog.scenes) == 1
            scene = catalog.scenes[0]
            assert scene.canonical_id == "SCENE-001"
            assert scene.source_id == "SRC-001"
            assert scene.complete is True
            assert scene.issues == []
            for sec in SCENE_SECTIONS:
                assert sec in scene.sections
                assert scene.sections[sec] != ""

    def test_build_catalog_scene_missing_section(self):
        with tempfile.TemporaryDirectory() as tmp:
            zip_path = Path(tmp) / "Bestiary_Characters.zip"
            index_data = [
                make_index_record("Bestiary_Characters.zip", 0, "SCENE-001", "Test Scene", "A_Background", "SRC-001"),
                make_index_record("Bestiary_Characters.zip", 1, "SCENE-001", "Test Scene", "B_Foreground_Sides", "SRC-001"),
            ]
            make_test_zip(zip_path, "Bestiary_Characters.zip", 2, index_data)
            packages = {"Bestiary_Characters.zip": zip_path}
            asset_root = Path(tmp) / "assets"
            expected_counts = {"Bestiary_Characters.zip": 2}
            catalog = build_catalog(packages, asset_root, expected_counts)

            assert len(catalog.scenes) == 1
            scene = catalog.scenes[0]
            assert scene.complete is False
            assert any("missing_C_Ground_Floor" in i for i in scene.issues)
            assert any("missing_D_Sky_Ceiling" in i for i in scene.issues)

    def test_build_catalog_scene_duplicate_section(self):
        with tempfile.TemporaryDirectory() as tmp:
            zip_path = Path(tmp) / "Bestiary_Characters.zip"
            index_data = [
                make_index_record("Bestiary_Characters.zip", 0, "SCENE-001", "Test Scene", "A_Background", "SRC-001"),
                make_index_record("Bestiary_Characters.zip", 1, "SCENE-001", "Test Scene", "A_Background", "SRC-001"),
                make_index_record("Bestiary_Characters.zip", 2, "SCENE-001", "Test Scene", "B_Foreground_Sides", "SRC-001"),
                make_index_record("Bestiary_Characters.zip", 3, "SCENE-001", "Test Scene", "C_Ground_Floor", "SRC-001"),
                make_index_record("Bestiary_Characters.zip", 4, "SCENE-001", "Test Scene", "D_Sky_Ceiling", "SRC-001"),
            ]
            make_test_zip(zip_path, "Bestiary_Characters.zip", 5, index_data)
            packages = {"Bestiary_Characters.zip": zip_path}
            asset_root = Path(tmp) / "assets"
            expected_counts = {"Bestiary_Characters.zip": 5}
            catalog = build_catalog(packages, asset_root, expected_counts)

            assert len(catalog.scenes) == 1
            scene = catalog.scenes[0]
            assert scene.complete is False
            assert any("duplicate_A_Background" in i for i in scene.issues)

    def test_build_catalog_total_count_enforced_only_without_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            packages = {}
            for key in OFFICIAL_PACKAGES:
                zip_path = Path(tmp) / key
                make_test_zip(zip_path, key, 1, [])
                packages[key] = zip_path

            asset_root = Path(tmp) / "assets"
            with pytest.raises(ValueError, match="PNG count mismatch for Bestiary_Characters.zip"):
                build_catalog(packages, asset_root, expected_counts=None)

    def test_build_catalog_total_count_not_enforced_with_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            packages = {}
            for key in OFFICIAL_PACKAGES:
                zip_path = Path(tmp) / key
                make_test_zip(zip_path, key, 1, [make_index_record(key, 0, "ID-001", "Fixture", "sheet", "S001")])
                packages[key] = zip_path

            asset_root = Path(tmp) / "assets"
            expected_counts = {k: 1 for k in OFFICIAL_PACKAGES}
            catalog = build_catalog(packages, asset_root, expected_counts)
            assert len(catalog.assets) == 3


class TestImportPackages:
    def test_import_packages_atomic_save_then_verify(self):
        with tempfile.TemporaryDirectory() as tmp:
            packages = {}
            for key, count in OFFICIAL_PACKAGES.items():
                zip_path = Path(tmp) / key
                index_data = [
                    {"file": f"Bestiary_Art_Export/{'Characters' if 'Characters' in key else 'Locations'}/asset_{i:03d}.png", "canonical_id": f"ID-{i:03d}", "name": f"Name {i}", "section": "", "source_id": f"src{i}"}
                    for i in range(min(count, 2))
                ]
                make_test_zip(zip_path, key, min(count, 2), index_data)
                packages[key] = zip_path

            asset_root = Path(tmp) / "assets"
            expected_counts = {k: min(v, 2) for k, v in OFFICIAL_PACKAGES.items()}

            catalog_dict = import_packages(packages, asset_root, expected_counts=expected_counts)
            catalog_path = asset_root / "catalog.json"
            assert catalog_path.exists()

            loaded = load_catalog(asset_root)
            assert loaded["schema_version"] == 1
            assert len(loaded["assets"]) == 6

    def test_import_packages_fails_verification(self):
        with tempfile.TemporaryDirectory() as tmp:
            packages = {}
            for key in OFFICIAL_PACKAGES:
                zip_path = Path(tmp) / key
                make_test_zip(zip_path, key, 1, [])
                packages[key] = zip_path

            asset_root = Path(tmp) / "assets"
            expected_counts = {k: 1 for k in OFFICIAL_PACKAGES}

            with pytest.raises(ValueError, match="index association"):
                import_packages(packages, asset_root, expected_counts=expected_counts)
            assert not (asset_root / "catalog.json").exists()
            assert not (asset_root / "Bestiary_Art_Export").exists()


class TestVerifyCatalog:
    def test_mixed_scene_variant_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            key = "Bestiary_Locations.zip"
            archive = base / key
            rows = [make_index_record(key, i, "L-001", "Place", section, "S001") for i, section in enumerate(SCENE_SECTIONS)]
            make_test_zip(archive, key, 4, rows)
            root = base / "assets"
            catalog = import_packages({key: archive}, root, expected_counts={key: 4})
            catalog["assets"][1]["source_id"] = "S002"
            (root / "catalog.json").write_text(json.dumps(catalog))
            report = verify_catalog(root)
            assert not report["ok"]
            assert any("variant mismatch" in issue for issue in report["issues"])

    def test_package_count_is_recomputed(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            key = "Bestiary_Characters.zip"
            archive = base / key
            make_test_zip(archive, key, 1, [make_index_record(key, 0, "P-001", "Name", "sheet", "S001")])
            root = base / "assets"
            catalog = import_packages({key: archive}, root, expected_counts={key: 1})
            catalog["packages"][0]["actual_png_count"] = 2
            (root / "catalog.json").write_text(json.dumps(catalog))
            assert not verify_catalog(root)["ok"]

    def test_verify_catalog_ok(self):
        with tempfile.TemporaryDirectory() as tmp:
            packages = {}
            for key in OFFICIAL_PACKAGES:
                zip_path = Path(tmp) / key
                index_data = [make_index_record(key, 0, "ID-001", "Name", "", "src1")]
                make_test_zip(zip_path, key, 1, index_data)
                packages[key] = zip_path

            asset_root = Path(tmp) / "assets"
            expected_counts = {k: 1 for k in OFFICIAL_PACKAGES}
            import_packages(packages, asset_root, expected_counts=expected_counts)

            result = verify_catalog(asset_root)
            assert result["ok"] is True
            assert result["asset_count"] == 3
            assert result["complete_scene_count"] == 0

    def test_verify_catalog_missing_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            packages = {}
            for key in OFFICIAL_PACKAGES:
                zip_path = Path(tmp) / key
                index_data = [make_index_record(key, 0, "ID-001", "Name", "", "src1")]
                make_test_zip(zip_path, key, 1, index_data)
                packages[key] = zip_path

            asset_root = Path(tmp) / "assets"
            expected_counts = {k: 1 for k in OFFICIAL_PACKAGES}
            import_packages(packages, asset_root, expected_counts=expected_counts)

            png_path = asset_root / get_png_prefix("Bestiary_Characters.zip") / "asset_000.png"
            png_path.unlink()

            result = verify_catalog(asset_root)
            assert result["ok"] is False
            assert any("Missing file" in i for i in result["issues"])

    def test_verify_catalog_hash_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            packages = {}
            for key in OFFICIAL_PACKAGES:
                zip_path = Path(tmp) / key
                index_data = [make_index_record(key, 0, "ID-001", "Name", "", "src1")]
                make_test_zip(zip_path, key, 1, index_data)
                packages[key] = zip_path

            asset_root = Path(tmp) / "assets"
            expected_counts = {k: 1 for k in OFFICIAL_PACKAGES}
            import_packages(packages, asset_root, expected_counts=expected_counts)

            png_path = asset_root / get_png_prefix("Bestiary_Characters.zip") / "asset_000.png"
            png_path.write_bytes(b"corrupted")

            result = verify_catalog(asset_root)
            assert result["ok"] is False
            assert any("Hash mismatch" in i for i in result["issues"])

    def test_verify_catalog_complete_scene(self):
        with tempfile.TemporaryDirectory() as tmp:
            zip_path = Path(tmp) / "Bestiary_Characters.zip"
            index_data = [
                make_index_record("Bestiary_Characters.zip", i, "SCENE-001", "Test Scene", sec, "SRC-001")
                for i, sec in enumerate(SCENE_SECTIONS)
            ]
            make_test_zip(zip_path, "Bestiary_Characters.zip", 4, index_data)
            packages = {"Bestiary_Characters.zip": zip_path}
            asset_root = Path(tmp) / "assets"
            expected_counts = {"Bestiary_Characters.zip": 4}
            import_packages(packages, asset_root, expected_counts=expected_counts)

            result = verify_catalog(asset_root)
            assert result["complete_scene_count"] == 1

    def test_verify_catalog_scene_duplicate_asset_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            zip_path = Path(tmp) / "Bestiary_Characters.zip"
            index_data = [
                make_index_record("Bestiary_Characters.zip", 0, "SCENE-001", "Test Scene", "A_Background", "SRC-001"),
                make_index_record("Bestiary_Characters.zip", 1, "SCENE-001", "Test Scene", "A_Background", "SRC-001"),
                make_index_record("Bestiary_Characters.zip", 2, "SCENE-001", "Test Scene", "B_Foreground_Sides", "SRC-001"),
                make_index_record("Bestiary_Characters.zip", 3, "SCENE-001", "Test Scene", "C_Ground_Floor", "SRC-001"),
                make_index_record("Bestiary_Characters.zip", 4, "SCENE-001", "Test Scene", "D_Sky_Ceiling", "SRC-001"),
            ]
            make_test_zip(zip_path, "Bestiary_Characters.zip", 5, index_data)
            packages = {"Bestiary_Characters.zip": zip_path}
            asset_root = Path(tmp) / "assets"
            expected_counts = {"Bestiary_Characters.zip": 5}

            with pytest.raises(RuntimeError, match="Duplicate section"):
                import_packages(packages, asset_root, expected_counts=expected_counts)


import hashlib

if __name__ == "__main__":
    pytest.main([__file__, "-v"])
