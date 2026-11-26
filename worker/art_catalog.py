#!/usr/bin/env python3
"""
Bestiary Art Catalog - Import, validate, and manage art assets from official packages.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import shutil
import stat
import sys
import tempfile
import uuid
import zipfile
from collections import Counter
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any

from PIL import Image
import io

OFFICIAL_PACKAGES = {
    "Bestiary_Characters.zip": 313,
    "Bestiary_Locations.zip": 1111,
    "Bestiary_Interiors_01-50.zip": 255,
}

EXPECTED_TOTAL = 1679
MAX_PACKAGE_SIZE = 500 * 1024 * 1024
MAX_ENTRY_SIZE = 64 * 1024 * 1024
MAX_TOTAL_SIZE = 2 * 1024 * 1024 * 1024
MAX_PNG_PIXELS = 40 * 1024 * 1024

RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
    "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9",
}

SCENE_SECTIONS = ("A_Background", "B_Foreground_Sides", "C_Ground_Floor", "D_Sky_Ceiling")

INDEX_PATHS = {
    "Bestiary_Characters.zip": "Bestiary_Art_Export/Characters/Image_Index.json",
    "Bestiary_Locations.zip": "Bestiary_Art_Export/Locations/Image_Index.json",
    "Bestiary_Interiors_01-50.zip": "Bestiary_Art_Export/Locations/Interiors_01-50_Index.json",
}

CSV_PATHS = {
    "Bestiary_Characters.zip": "Bestiary_Art_Export/Characters/Image_Index.csv",
    "Bestiary_Locations.zip": "Bestiary_Art_Export/Locations/Image_Index.csv",
    "Bestiary_Interiors_01-50.zip": "Bestiary_Art_Export/Locations/Interiors_01-50_Index.csv",
}

METADATA_FILES = {
    "Bestiary_Characters.zip": [
        "Bestiary_Art_Export/README.txt",
        "Bestiary_Art_Export/NAMING_NOTES.txt",
    ],
    "Bestiary_Locations.zip": [
        "Bestiary_Art_Export/README.txt",
        "Bestiary_Art_Export/NAMING_NOTES.txt",
    ],
    "Bestiary_Interiors_01-50.zip": [
        "Bestiary_Art_Export/README.txt",
        "Bestiary_Art_Export/NAMING_NOTES.txt",
    ],
}


@dataclass
class PackageInfo:
    name: str
    expected_png_count: int
    actual_png_count: int
    status: str
    archive_sha256: str


@dataclass
class AssetEntry:
    asset_id: str
    canonical_id: str | None
    display_name: str
    source_package: str
    source_filename: str
    source_path: str
    source_id: str
    section: str
    width: int
    height: int
    sha256: str
    has_alpha: bool
    transparent_pixel_count: int
    opaque_bbox: list[int] | None
    derivatives: list[str]
    identity_status: str
    index_records: dict[str, Any]


@dataclass
class SceneEntry:
    scene_id: str
    canonical_id: str
    display_name: str
    source_id: str
    sections: dict[str, str]
    complete: bool
    issues: list[str]


@dataclass
class Catalog:
    schema_version: int = 1
    packages: list[PackageInfo] = field(default_factory=list)
    assets: list[AssetEntry] = field(default_factory=list)
    scenes: list[SceneEntry] = field(default_factory=list)
    metadata: dict[str, str] = field(default_factory=dict)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def validate_windows_path(rel_path: str) -> bool:
    if not isinstance(rel_path, str) or not rel_path or rel_path != rel_path.strip() or "\\" in rel_path:
        return False
    parts = rel_path.split("/")
    for part in parts:
        if not part or part in (".", ".."):
            return False
        if any(c in part for c in ':<>"|?*') or any(ord(c) < 32 for c in part) or part.endswith((".", " ")):
            return False
        if part.endswith(":"):
            return False
        name_upper = part.upper()
        if name_upper in RESERVED_NAMES:
            return False
        if name_upper.rsplit(".", 1)[0] in RESERVED_NAMES:
            return False
    return True


def is_safe_destination(dest: Path, base: Path) -> bool:
    try:
        dest.resolve().relative_to(base.resolve())
    except (ValueError, OSError):
        return False
    for p in (dest, *dest.parents):
        if p.is_symlink():
            return False
    return True


def read_index_json(zf: zipfile.ZipFile, name: str) -> list[dict] | dict:
    with zf.open(name) as f:
        return json.load(f)


def read_csv_records(zf: zipfile.ZipFile, csv_name: str) -> dict[str, dict]:
    records = {}
    try:
        with zf.open(csv_name) as f:
            content = f.read().decode("utf-8-sig")
            reader = csv.DictReader(io.StringIO(content))
            for row in reader:
                key = row.get("file") or row.get("relative_path")
                if key:
                    if key in records:
                        raise ValueError(f"Duplicate CSV association: {key}")
                    records[key] = row
    except KeyError:
        pass
    return records


def read_metadata_files(zf: zipfile.ZipFile, meta_files: list[str]) -> dict[str, str]:
    metadata = {}
    for mf in meta_files:
        try:
            with zf.open(mf) as f:
                metadata[mf] = f.read().decode("utf-8")
        except KeyError:
            pass
    return metadata


def validate_png(data: bytes) -> tuple[int, int, bool, int, list[int] | None]:
    img = Image.open(io.BytesIO(data))
    width, height = img.size
    if img.format != "PNG" or width * height > MAX_PNG_PIXELS:
        raise ValueError(f"PNG exceeds max pixels: {width}x{height} > {MAX_PNG_PIXELS}")
    img.load()
    has_alpha = "A" in img.getbands() or "transparency" in img.info
    transparent_count = 0
    opaque_bbox = None
    if has_alpha:
        alpha = img.convert("RGBA").getchannel("A")
        bbox = alpha.getbbox()
        if bbox:
            opaque_bbox = list(bbox)
        transparent_count = alpha.histogram()[0]
    else:
        opaque_bbox = [0, 0, width, height]
    return width, height, has_alpha, transparent_count, opaque_bbox


def compute_asset_id(package_key: str, zip_filename: str, content_hash: str) -> str:
    return sha256_bytes(f"{package_key}|{zip_filename}|{content_hash}".encode())[:32]


def extract_package(
    package_key: str,
    zip_path: Path,
    asset_root: Path,
    expected_count: int | None,
) -> tuple[list[AssetEntry], list[dict], dict[str, dict], dict[str, str], int, str]:
    if zip_path.is_symlink() or not zip_path.is_file() or zip_path.stat().st_size > MAX_PACKAGE_SIZE:
        raise ValueError(f"Invalid or oversized archive: {package_key}")
    archive_sha = sha256_file(zip_path)
    assets = []
    index_records_all = []
    csv_records_all = {}
    metadata_all = {}
    png_count = 0
    total_size = 0

    index_path = INDEX_PATHS[package_key]
    csv_path = CSV_PATHS[package_key]
    meta_files = METADATA_FILES[package_key]

    with zipfile.ZipFile(zip_path, "r") as zf:
        seen_paths = set()
        for info in zf.infolist():
            name = info.filename.rstrip("/") if info.is_dir() else info.filename
            folded = name.casefold()
            if not validate_windows_path(name) or folded in seen_paths or stat.S_ISLNK(info.external_attr >> 16):
                raise ValueError(f"Unsafe path or duplicate archive path: {info.filename}")
            seen_paths.add(folded)
            if not info.is_dir() and Path(name).suffix.lower() not in {".png", ".json", ".csv", ".txt", ".md"}:
                raise ValueError(f"Unsupported archive content: {name}")
            if info.file_size > MAX_ENTRY_SIZE:
                raise ValueError(f"Entry {info.filename} exceeds {MAX_ENTRY_SIZE} bytes")
            total_size += info.file_size
            if total_size > MAX_TOTAL_SIZE:
                raise ValueError(f"Package total size exceeds {MAX_TOTAL_SIZE} bytes")

        png_entries = [info for info in zf.infolist() if info.filename.lower().endswith(".png")]
        if expected_count is not None and len(png_entries) != expected_count:
            raise ValueError(f"PNG count mismatch for {package_key}: expected {expected_count}, got {len(png_entries)}")

        index_data = read_index_json(zf, index_path)
        csv_records_all.update(read_csv_records(zf, csv_path))
        metadata_all.update(read_metadata_files(zf, [i.filename for i in zf.infolist() if i.filename.lower().endswith((".txt", ".md"))]))

        for info in png_entries:
            if not validate_windows_path(info.filename):
                raise ValueError(f"Unsafe path in archive: {info.filename}")

            dest = asset_root / info.filename
            if not is_safe_destination(dest, asset_root):
                raise ValueError(f"Unsafe destination: {dest}")

            data = zf.read(info.filename)
            width, height, has_alpha, transparent_count, opaque_bbox = validate_png(data)
            content_hash = sha256_bytes(data)
            asset_id = compute_asset_id(package_key, info.filename, content_hash)

            dest.parent.mkdir(parents=True, exist_ok=True)
            if dest.exists():
                if sha256_file(dest) != content_hash:
                    raise ValueError(f"Existing file hash mismatch: {dest}")
            else:
                dest.write_bytes(data)

            asset = AssetEntry(
                asset_id=asset_id,
                canonical_id=None,
                display_name="",
                source_package=package_key,
                source_filename=info.filename,
                source_path=info.filename,
                source_id="",
                section="",
                width=width,
                height=height,
                sha256=content_hash,
                has_alpha=has_alpha,
                transparent_pixel_count=transparent_count,
                opaque_bbox=opaque_bbox,
                derivatives=[],
                identity_status="review",
                index_records={},
            )
            assets.append(asset)
            png_count += 1

        if isinstance(index_data, dict) and "images" in index_data:
            rows = index_data["images"]
        elif isinstance(index_data, list):
            rows = index_data
        else:
            rows = []
        for row in rows:
            row_copy = dict(row)
            row_copy["_index_source"] = index_path
            row_copy["_package_key"] = package_key
            index_records_all.append(row_copy)

        for info in zf.infolist():
            if info.is_dir() or info.filename.lower().endswith(".png"):
                continue
            dest = asset_root / info.filename
            if not is_safe_destination(dest, asset_root):
                raise ValueError(f"Unsafe metadata destination: {info.filename}")
            data = zf.read(info)
            dest.parent.mkdir(parents=True, exist_ok=True)
            if dest.exists() and dest.read_bytes() != data:
                raise ValueError(f"Conflicting metadata: {info.filename}")
            if not dest.exists():
                dest.write_bytes(data)

    return assets, index_records_all, csv_records_all, metadata_all, png_count, archive_sha


def build_catalog(
    packages: dict[str, Path],
    asset_root: Path,
    expected_counts: dict | None = None,
) -> Catalog:
    catalog = Catalog()
    all_assets = []
    all_index_records = []
    all_csv_records = {}
    all_metadata = {}

    for name, path in packages.items():
        exp = expected_counts.get(name) if expected_counts else OFFICIAL_PACKAGES.get(name)
        assets, idx_records, csv_records, metadata, png_count, archive_sha = extract_package(
            name, path, asset_root, exp
        )
        all_assets.extend(assets)
        all_index_records.extend(idx_records)
        all_csv_records.update(csv_records)
        all_metadata.update(metadata)
        catalog.packages.append(PackageInfo(
            name=name,
            expected_png_count=exp or png_count,
            actual_png_count=png_count,
            status="verified",
            archive_sha256=archive_sha,
        ))

    if expected_counts is None:
        if sum(p.actual_png_count for p in catalog.packages) != EXPECTED_TOTAL:
            raise ValueError(f"Total PNG count mismatch: expected {EXPECTED_TOTAL}")

    def normalize_file_key(file_key: str) -> str:
        """Normalize file key by removing Bestiary_Art_Export/ prefix if present."""
        prefix = "Bestiary_Art_Export/"
        if file_key.startswith(prefix):
            return file_key[len(prefix):]
        return file_key

    asset_by_source: dict[tuple[str, str], AssetEntry] = {}
    for asset in all_assets:
        norm_key = normalize_file_key(asset.source_filename)
        asset_by_source[(asset.source_package, norm_key)] = asset

    for idx_rec in all_index_records:
        package_key = idx_rec.get("_package_key")
        file_key = idx_rec.get("file") or idx_rec.get("relative_path")
        if not file_key or not package_key:
            continue
        canonical_id = idx_rec.get("canonical_id")

        norm_file_key = normalize_file_key(file_key)
        asset_key = (package_key, norm_file_key)
        asset = asset_by_source.get(asset_key)
        if not asset:
            continue

        if "Interiors" in package_key:
            canon_num = idx_rec.get("canonical_number")
            if canon_num is not None:
                try:
                    canonical_id = f"Interior_{int(canon_num):03d}"
                except (ValueError, TypeError):
                    canonical_id = None
            else:
                canonical_id = None
            original_scene_id = idx_rec.get("original_scene_id")
        else:
            canonical_id = idx_rec.get("canonical_id")
            original_scene_id = None

        asset.canonical_id = canonical_id
        asset.display_name = idx_rec.get("name") or idx_rec.get("canonical_place") or idx_rec.get("displayed_label") or Path(file_key).stem
        asset.source_id = idx_rec.get("source_id", "")
        asset.section = idx_rec.get("section", "")
        asset.identity_status = "verified" if asset.canonical_id else "review"
        notes = " ".join(str(n) for n in (idx_rec.get("notes") or [] )).lower()
        if any(word in notes for word in ("possible", "ambiguous", "uncertain", "reserved", "unnamed")):
            asset.identity_status = "review"
        asset.index_records = {
            "json": {k: v for k, v in idx_rec.items() if k not in ("_index_source", "_package_key")},
            "csv": all_csv_records.get(file_key, {}),
        }
        if original_scene_id:
            asset.index_records["json"]["original_scene_id"] = original_scene_id

    for asset in all_assets:
        if not asset.index_records.get("json"):
            raise ValueError(f"PNG lacks exact JSON index association: {asset.source_filename}")
        record = asset.index_records["json"]
        if (int(record["width"]), int(record["height"])) != (asset.width, asset.height):
            raise ValueError(f"Index dimensions disagree: {asset.source_filename}")
        if asset.canonical_id is None:
            asset.identity_status = "review"
            asset.display_name = asset.display_name or Path(asset.source_filename).stem
        catalog.assets.append(asset)

    scene_map: dict[tuple[str, str], dict] = {}
    for asset in catalog.assets:
        if asset.section not in SCENE_SECTIONS:
            continue
        key = (asset.canonical_id or asset.display_name, asset.source_id)
        if key not in scene_map:
            scene_map[key] = {
                "canonical_id": asset.canonical_id or asset.display_name,
                "display_name": asset.display_name,
                "source_id": asset.source_id,
                "sections": {},
            }
        if asset.section in scene_map[key]["sections"]:
            scene_map[key]["sections"][asset.section] = "duplicate"
        else:
            scene_map[key]["sections"][asset.section] = asset.asset_id

    for (canon, src_id), scene_data in scene_map.items():
        sections_out = {}
        complete = True
        issues = []
        for sec in SCENE_SECTIONS:
            val = scene_data["sections"].get(sec)
            if val and val != "duplicate":
                sections_out[sec] = val
            else:
                sections_out[sec] = ""
                complete = False
                if val == "duplicate":
                    issues.append(f"duplicate_{sec}")
                else:
                    issues.append(f"missing_{sec}")
        scene_id = f"scene_{sha256_bytes(f'{canon}|{src_id}'.encode())[:12]}"
        catalog.scenes.append(SceneEntry(
            scene_id=scene_id,
            canonical_id=canon,
            display_name=scene_data["display_name"],
            source_id=src_id,
            sections=sections_out,
            complete=complete,
            issues=issues,
        ))

    catalog.metadata = all_metadata
    return catalog


def import_packages(
    packages: dict[str, Path],
    asset_root: Path,
    *,
    expected_counts: dict | None = None,
) -> dict:
    asset_root = Path(asset_root).absolute()
    if set(packages) - set(OFFICIAL_PACKAGES) or (expected_counts is None and set(packages) != set(OFFICIAL_PACKAGES)):
        raise ValueError("All three official packages are required")
    if not is_safe_destination(asset_root / "catalog.json", asset_root):
        raise ValueError("Asset root contains a symlink")
    asset_root.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".bestiary-import-", dir=asset_root.parent) as temporary:
        stage = Path(temporary) / "payload"
        stage.mkdir()
        catalog = build_catalog(packages, stage, expected_counts)
        (stage / "catalog.json").write_text(json.dumps(asdict(catalog), ensure_ascii=False), encoding="utf-8")
        verification = verify_catalog(stage)
        if not verification["ok"]:
            raise RuntimeError(f"Staged catalog invalid: {verification['issues']}")
        files = [p for p in stage.rglob("*") if p.is_file() and p.name != "catalog.json"]
        for source in files:
            target = asset_root / source.relative_to(stage)
            if not is_safe_destination(target, asset_root):
                raise ValueError("Unsafe extraction destination")
            if target.exists() and sha256_file(target) != sha256_file(source):
                raise ValueError(f"Original file collision: {source.relative_to(stage)}")
        asset_root.mkdir(parents=True, exist_ok=True)
        for source in files:
            target = asset_root / source.relative_to(stage)
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.exists():
                shutil.copyfile(source, target)
        pending = asset_root / (".catalog-" + uuid.uuid4().hex + ".json")
        pending.write_bytes((stage / "catalog.json").read_bytes())
        os.replace(pending, asset_root / "catalog.json")
    return asdict(catalog)


def load_catalog(asset_root: Path) -> dict:
    catalog_path = asset_root / "catalog.json"
    if not catalog_path.exists():
        raise FileNotFoundError("Catalog not found")
    return json.loads(catalog_path.read_text(encoding="utf-8"))


def verify_catalog(asset_root: Path) -> dict:
    catalog_path = asset_root / "catalog.json"
    if not catalog_path.exists():
        return {"ok": False, "issues": ["catalog.json not found"], "asset_count": 0, "package_counts": {}, "complete_scene_count": 0}

    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    issues = []
    asset_count = len(catalog.get("assets", []))
    package_counts = {}
    complete_scene_count = 0

    asset_by_id = {a["asset_id"]: a for a in catalog.get("assets", [])}
    if len(asset_by_id) != asset_count:
        issues.append("Duplicate asset ID")
    package_counts = dict(Counter(a["source_package"] for a in catalog.get("assets", [])))
    for pkg in catalog.get("packages", []):
        actual = package_counts.get(pkg["name"], 0)
        if actual != pkg["actual_png_count"] or actual != pkg["expected_png_count"]:
            issues.append(f"Package count mismatch: {pkg['name']}")

    for asset in catalog.get("assets", []):
        src_path = asset_root / asset["source_path"]
        if not validate_windows_path(asset["source_path"]) or not is_safe_destination(src_path, asset_root):
            issues.append(f"Unsafe source path: {asset['source_path']}")
            continue
        if not src_path.exists():
            issues.append(f"Missing file: {asset['source_path']}")
            continue
        if sha256_file(src_path) != asset["sha256"]:
            issues.append(f"Hash mismatch: {asset['source_path']}")
        try:
            with Image.open(src_path) as img:
                img.load()
                if img.size != (asset["width"], asset["height"]):
                    issues.append(f"Dimension mismatch: {asset['source_path']}")
        except Exception as e:
            issues.append(f"Decode error: {asset['source_path']}: {e}")

    scene_asset_ids = set()
    for scene in catalog.get("scenes", []):
        all_present = True
        seen_ids = set()
        for sec in SCENE_SECTIONS:
            asset_id = scene["sections"].get(sec, "")
            if not asset_id:
                all_present = False
                break
            if asset_id in seen_ids:
                issues.append(f"Duplicate asset_id in scene {scene['scene_id']}: {asset_id}")
                all_present = False
                break
            seen_ids.add(asset_id)
            scene_asset_ids.add(asset_id)
            source = asset_by_id.get(asset_id)
            if source is None or source["section"] != sec or source["source_id"] != scene["source_id"] or (source["canonical_id"] or source["display_name"]) != scene["canonical_id"]:
                issues.append(f"Scene identity, section or variant mismatch: {scene['scene_id']} / {sec}")
                all_present = False
        for issue in scene.get("issues", []):
            if issue.startswith("duplicate_"):
                issues.append(f"Duplicate section in scene {scene['scene_id']}: {issue}")
                all_present = False
                break
        if all_present:
            complete_scene_count += 1

    all_asset_ids = {a["asset_id"] for a in catalog.get("assets", [])}
    for aid in scene_asset_ids:
        if aid not in all_asset_ids:
            issues.append(f"Scene references unknown asset_id: {aid}")

    return {
        "ok": len(issues) == 0,
        "issues": issues,
        "asset_count": asset_count,
        "package_counts": package_counts,
        "complete_scene_count": complete_scene_count,
    }


def main():
    parser = argparse.ArgumentParser(description="Bestiary Art Catalog")
    parser.add_argument("--characters", type=Path, help="Path to Bestiary_Characters.zip")
    parser.add_argument("--locations", type=Path, help="Path to Bestiary_Locations.zip")
    parser.add_argument("--interiors", type=Path, help="Path to Bestiary_Interiors_01-50.zip")
    parser.add_argument("--asset-dir", type=Path, default=Path(os.environ.get("BESTIARY_ASSET_DIR", str(Path(__file__).resolve().parents[1] / "assets" / "bestiary"))))
    parser.add_argument("--verify", action="store_true", help="Verify existing catalog")
    args = parser.parse_args()

    asset_root = args.asset_dir.resolve()
    asset_root.mkdir(parents=True, exist_ok=True)

    if args.verify:
        result = verify_catalog(asset_root)
        print(json.dumps(result, separators=(",", ":")))
        sys.exit(0 if result["ok"] else 1)

    packages = {}
    if args.characters:
        packages["Bestiary_Characters.zip"] = args.characters.resolve()
    if args.locations:
        packages["Bestiary_Locations.zip"] = args.locations.resolve()
    if args.interiors:
        packages["Bestiary_Interiors_01-50.zip"] = args.interiors.resolve()

    if len(packages) != 3:
        print(json.dumps({"error": "All three packages required"}, separators=(",", ":")))
        sys.exit(1)

    try:
        catalog = import_packages(packages, asset_root)
        print(json.dumps({"ok": True, "assets": len(catalog["assets"]), "scenes": len(catalog["scenes"])}, separators=(",", ":")))
    except Exception as e:
        print(json.dumps({"error": str(e)}, separators=(",", ":")))
        sys.exit(1)


if __name__ == "__main__":
    main()
