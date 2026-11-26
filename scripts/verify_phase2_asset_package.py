#!/usr/bin/env python3
"""Audit and repair only manifest-referenced Phase Two portable build assets.

Source files under assets/bestiary are read-only. A build copy is repaired only
when its source is present and agrees with any manifest-declared SHA-256.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import wave
from collections import Counter
from pathlib import Path, PurePosixPath
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
ASSET_ROOT = ROOT / "assets" / "bestiary"
BUILD_ASSET_ROOT = ROOT / "build" / "assets" / "bestiary"
REPORT_PATH = ROOT / "production" / "phase2-native" / "asset-package-integrity.json"
PHASE2_PACKAGES = (
    "character-calls.json",
    "character-locations.json",
    "call-ambience.json",
    "featured-calls.json",
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def asset_rel(value: str) -> str:
    """Normalize manifest/package paths into safe asset-root-relative paths."""
    normalized = value.replace("\\", "/").strip()
    if normalized.startswith("/v1/") or not normalized:
        raise ValueError(f"Not an asset filesystem path: {value!r}")
    parts = PurePosixPath(normalized).parts
    if ".." in parts or PurePosixPath(normalized).is_absolute():
        raise ValueError(f"Unsafe asset path: {value!r}")
    if parts and parts[0] == "assets" and len(parts) >= 3 and parts[1] == "bestiary":
        parts = parts[2:]
    if not parts:
        raise ValueError(f"Empty asset path: {value!r}")
    return PurePosixPath(*parts).as_posix()


def main() -> int:
    issues: list[dict[str, str]] = []
    records: dict[str, dict[str, Any]] = {}
    packages: dict[str, dict[str, str]] = {}
    counts: Counter[str] = Counter()
    props_original: dict[str, str] = {}
    props_processed: dict[str, str] = {}
    ringtone_paths: list[tuple[str, str]] = []

    def add_asset(value: str, *, expected: str | None = None, category: str,
                  source_label: str = "") -> None:
        rel = asset_rel(value)
        previous = records.get(rel)
        if previous:
            if expected and previous.get("expected_sha256") not in (None, expected):
                issues.append({"kind": "conflicting_expected_hash", "path": rel,
                               "details": f"{previous.get('expected_sha256')} != {expected}"})
            if expected and not previous.get("expected_sha256"):
                previous["expected_sha256"] = expected
            previous["categories"] = sorted(set(previous["categories"]) | {category})
            if source_label and source_label not in previous["referenced_by"]:
                previous["referenced_by"].append(source_label)
            return
        records[rel] = {
            "path": rel,
            "categories": [category],
            "expected_sha256": expected,
            "referenced_by": [source_label] if source_label else [],
        }

    # The exact Phase Two packages are themselves part of the portable package.
    package_data: dict[str, Any] = {}
    for filename in PHASE2_PACKAGES:
        path = ROOT / "packages" / filename
        if not path.is_file():
            issues.append({"kind": "missing_source_package", "path": f"packages/{filename}"})
            continue
        package_data[filename] = load_json(path)
        packages[filename] = {"source_sha256": sha256_file(path)}

    calls = package_data.get("character-calls.json", {})
    chars = calls.get("characters", [])
    counts["call_characters"] = len(chars)
    for character in chars:
        cid = character.get("canonical_id", "")
        manifest_rel = asset_rel(character["prop_manifest"])
        manifest_path = ASSET_ROOT / Path(manifest_rel)
        add_asset(manifest_rel, category="prop_manifest", source_label=f"character-calls:{cid}")
        if not manifest_path.is_file():
            issues.append({"kind": "missing_prop_manifest", "path": manifest_rel})
            continue
        manifest = load_json(manifest_path)
        if manifest.get("canonical_id") != cid:
            issues.append({"kind": "prop_manifest_identity_mismatch", "path": manifest_rel,
                           "details": f"expected {cid}; found {manifest.get('canonical_id')}"})
        for prop in manifest.get("props", []):
            orig, proc = prop.get("original_path"), prop.get("processed_path")
            if orig:
                rel = asset_rel(orig)
                props_original[rel] = prop.get("original_sha256", "")
                add_asset(rel, expected=prop.get("original_sha256"), category="prop_original",
                          source_label=f"{cid}:{prop.get('id', prop.get('name', 'prop'))}")
            if proc:
                rel = asset_rel(proc)
                props_processed[rel] = prop.get("sha256", "")
                add_asset(rel, expected=prop.get("sha256"), category="prop_processed",
                          source_label=f"{cid}:{prop.get('id', prop.get('name', 'prop'))}")
            if prop.get("source_path"):
                add_asset(prop["source_path"], expected=prop.get("source_sha256"),
                          category="prop_source_art", source_label=f"{cid}:{prop.get('id', 'prop')}")
            counts["props"] += 1
        ringtone = character.get("ringtone", {}).get("path")
        if ringtone:
            ringtone_paths.append((cid, asset_rel(ringtone)))
            add_asset(ringtone, category="ringtone", source_label=f"character-calls:{cid}")

    # The two featured callers are additive. Include their authored package,
    # manifests and ringtones while keeping them distinct from the first-35 set.
    featured = package_data.get("featured-calls.json", {}).get("characters", [])
    counts["featured_additive_callers"] = len(featured)
    counts["featured_empty_prop_manifests"] = 0
    for character in featured:
        cid = character.get("canonical_id", "")
        manifest_rel = asset_rel(character["prop_manifest"])
        manifest_path = ASSET_ROOT / Path(manifest_rel)
        add_asset(manifest_rel, category="featured_prop_manifest", source_label=f"featured-calls:{cid}")
        if not manifest_path.is_file():
            issues.append({"kind": "missing_featured_prop_manifest", "path": manifest_rel})
        else:
            manifest = load_json(manifest_path)
            props = manifest.get("props", [])
            if not props:
                counts["featured_empty_prop_manifests"] += 1
            for prop in props:
                if prop.get("original_path"):
                    add_asset(prop["original_path"], expected=prop.get("original_sha256"),
                              category="featured_prop_original", source_label=f"featured-calls:{cid}")
                if prop.get("processed_path"):
                    add_asset(prop["processed_path"], expected=prop.get("sha256"),
                              category="featured_prop_processed", source_label=f"featured-calls:{cid}")
                if prop.get("source_path"):
                    add_asset(prop["source_path"], expected=prop.get("source_sha256"),
                              category="featured_prop_source_art", source_label=f"featured-calls:{cid}")
                counts["featured_props"] += 1
        ringtone = character.get("ringtone", {}).get("path")
        if ringtone:
            ringtone_paths.append((cid, asset_rel(ringtone)))
            add_asset(ringtone, category="featured_ringtone", source_label=f"featured-calls:{cid}")

    # Scene IDs selected by the package determine which processed scenes and
    # original source layers are runtime-referenced for this Phase Two cast.
    locations_pkg = package_data.get("character-locations.json", {})
    mapped_scene_ids = sorted({scene_id for entry in locations_pkg.get("characters", {}).values()
                               for scene_id in entry.get("location_ids", [])})
    counts["mapped_location_ids"] = len(mapped_scene_ids)
    counts["mapped_location_assignments"] = sum(
        len(entry.get("location_ids", [])) for entry in locations_pkg.get("characters", {}).values())
    counts["first35_location_assignments"] = sum(
        len(locations_pkg.get("characters", {}).get(cid, {}).get("location_ids", []))
        for cid in {c.get("canonical_id") for c in chars})
    counts["featured_location_assignments"] = sum(
        len(locations_pkg.get("characters", {}).get(cid, {}).get("location_ids", []))
        for cid in {c.get("canonical_id") for c in featured})
    location_dirs = {p.name: p for p in (ASSET_ROOT / "locations").iterdir() if p.is_dir()}
    counts["registered_location_scene_manifests"] = len(location_dirs)
    missing_mapped = sorted(set(mapped_scene_ids) - set(location_dirs))
    for scene_id in missing_mapped:
        issues.append({"kind": "mapped_location_scene_missing", "path": f"locations/{scene_id}"})
    counts["mapped_location_ids_present"] = len(set(mapped_scene_ids) & set(location_dirs))
    counts["mapped_location_scenes"] = len(mapped_scene_ids)
    if counts["registered_location_scene_manifests"] != 266:
        issues.append({"kind": "location_scene_manifest_count_mismatch", "path": "assets/bestiary/locations",
                       "details": f"expected 266; found {counts['registered_location_scene_manifests']}"})
    for scene_id, scene_dir in sorted(location_dirs.items()):
        manifest_path = scene_dir / "manifest.json"
        manifest_rel = manifest_path.relative_to(ASSET_ROOT).as_posix()
        add_asset(manifest_rel, category="location_manifest", source_label=f"character-locations:{scene_id}")
        if not manifest_path.is_file():
            issues.append({"kind": "missing_location_manifest", "path": manifest_rel})
            continue
        manifest = load_json(manifest_path)
        if manifest.get("scene_id") != scene_id:
            issues.append({"kind": "location_manifest_identity_mismatch", "path": manifest_rel,
                           "details": f"expected {scene_id}; found {manifest.get('scene_id')}"})
        for layer in manifest.get("layers", []):
            layer_file = layer.get("file")
            if layer_file:
                add_asset(layer_file, expected=layer.get("sha256"), category="location_processed",
                          source_label=f"{scene_id}:{layer.get('section', 'layer')}")
            source = layer.get("source", {})
            if source.get("path"):
                add_asset(source["path"], expected=source.get("sha256"), category="location_source_art",
                          source_label=f"{scene_id}:{layer.get('section', 'layer')}")
            counts["location_layers"] += 1
    if counts["location_layers"] != 1064:
        issues.append({"kind": "location_layer_count_mismatch", "path": "assets/bestiary/locations",
                       "details": f"expected 1064; found {counts['location_layers']}"})

    ambience = package_data.get("call-ambience.json", {})
    for item in ambience.get("items", []):
        for key, category in (("path", "ambience_or_cue_processed"), ("original", "ambience_or_cue_original")):
            if item.get(key):
                add_asset(item[key], expected=item.get("sha256" if key == "path" else "original_sha256"),
                          category=category, source_label=f"call-ambience:{item.get('id', 'unknown')}")
        license_id = item.get("license", "")
        if license_id in {"CC0-1.0", "CC-BY-4.0"}:
            license_path = f"audio/licenses/{license_id}.txt"
            add_asset(license_path, category="audio_license", source_label=f"call-ambience:{item.get('id', 'unknown')}")
    counts["ambience_and_cues"] = len(ambience.get("items", []))
    cue_ids = {"connect", "reject", "end"}
    counts["ambience_items"] = sum(item.get("id") not in cue_ids for item in ambience.get("items", []))
    counts["cue_items"] = sum(item.get("id") in cue_ids for item in ambience.get("items", []))
    counts["license_documents"] = sum(
        "audio_license" in record["categories"] for record in records.values())

    # Validate all source files first. No build copy is repaired from an
    # unverified source. Then synchronize only the referenced portable files.
    source_file_count = 0
    source_bytes = 0
    build_bytes = 0
    synced: list[dict[str, Any]] = []
    matching_build = 0
    for rel, rec in sorted(records.items()):
        source = ASSET_ROOT / Path(rel)
        if not source.is_file():
            issues.append({"kind": "missing_source_asset", "path": rel,
                           "details": ",".join(rec["categories"])})
            continue
        size = source.stat().st_size
        source_file_count += 1
        source_bytes += size
        actual = sha256_file(source)
        rec["source_size_bytes"] = size
        rec["source_sha256"] = actual
        expected = rec.get("expected_sha256")
        if expected and actual.lower() != expected.lower():
            issues.append({"kind": "source_hash_mismatch", "path": rel,
                           "details": f"expected {expected}; actual {actual}"})
            continue
        build = BUILD_ASSET_ROOT / Path(rel)
        if build.is_file() and build.stat().st_size == size and sha256_file(build) == actual:
            matching_build += 1
            build_bytes += build.stat().st_size
            rec["build_status"] = "matched"
            continue
        old_hash = sha256_file(build) if build.is_file() else None
        build.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, build)
        copied_hash = sha256_file(build)
        if copied_hash != actual:
            issues.append({"kind": "build_sync_verification_failed", "path": rel,
                           "details": f"source {actual}; copied {copied_hash}"})
            rec["build_status"] = "sync_failed"
            continue
        build_bytes += build.stat().st_size
        rec["build_status"] = "repaired_mismatch" if old_hash else "copied_missing"
        synced.append({"path": rel, "status": rec["build_status"],
                       "previous_build_sha256": old_hash, "source_sha256": actual,
                       "size_bytes": size})

    # Verify the metadata-correction pass preserved every referenced prop crop.
    for rel, expected in sorted({**props_original, **props_processed}.items()):
        actual = records.get(rel, {}).get("source_sha256")
        if expected and actual and expected != actual:
            issues.append({"kind": "prop_crop_hash_regression", "path": rel,
                           "details": f"manifest {expected}; source {actual}"})
    counts["prop_original_hashes_verified"] = sum(
        bool(h and records.get(p, {}).get("source_sha256") == h) for p, h in props_original.items())
    counts["prop_processed_hashes_verified"] = sum(
        bool(h and records.get(p, {}).get("source_sha256") == h) for p, h in props_processed.items())

    # Ringtones are generated PCM assets; check their declared playback format
    # and ensure each of the 35 callers has a distinct motif file hash.
    ringtone_hashes: dict[str, str] = {}
    ringtone_formats: list[dict[str, Any]] = []
    for cid, rel in ringtone_paths:
        rec = records.get(rel, {})
        digest = rec.get("source_sha256")
        if digest:
            ringtone_hashes[cid] = digest
        source_path = ASSET_ROOT / Path(rel)
        if not source_path.is_file():
            continue
        try:
            with wave.open(str(source_path), "rb") as wav:
                fmt = {
                    "path": rel,
                    "channels": wav.getnchannels(),
                    "sample_width_bytes": wav.getsampwidth(),
                    "sample_rate_hz": wav.getframerate(),
                    "frames": wav.getnframes(),
                }
            fmt["duration_seconds"] = round(fmt["frames"] / fmt["sample_rate_hz"], 6)
            fmt["canonical_id"] = cid
            fmt["caller_scope"] = "first35" if cid in {c.get("canonical_id") for c in chars} else "featured_additive"
            ringtone_formats.append(fmt)
            if (fmt["channels"], fmt["sample_width_bytes"], fmt["sample_rate_hz"]) != (1, 2, 24000):
                issues.append({"kind": "ringtone_format_mismatch", "path": rel,
                               "details": str(fmt)})
        except (wave.Error, EOFError, ZeroDivisionError) as exc:
            issues.append({"kind": "invalid_ringtone_wav", "path": rel, "details": str(exc)})
    counts["ringtones_with_expected_pcm_format"] = len(ringtone_formats)
    first35_ids = {c.get("canonical_id") for c in chars}
    featured_ids = {c.get("canonical_id") for c in featured}
    counts["first35_ringtone_hashes_unique"] = len({ringtone_hashes[cid] for cid in first35_ids if cid in ringtone_hashes})
    counts["featured_ringtone_hashes_unique"] = len({ringtone_hashes[cid] for cid in featured_ids if cid in ringtone_hashes})
    counts["all_ringtone_hashes_unique"] = len(set(ringtone_hashes.values()))
    if len([cid for cid, _ in ringtone_paths if cid in first35_ids]) != 35:
        issues.append({"kind": "ringtone_count_mismatch", "path": "packages/character-calls.json",
                       "details": f"expected 35; found {sum(cid in first35_ids for cid, _ in ringtone_paths)}"})
    if counts["first35_ringtone_hashes_unique"] != 35:
        issues.append({"kind": "first35_ringtone_hash_not_unique", "path": "packages/character-calls.json",
                       "details": f"expected 35 distinct; found {counts['first35_ringtone_hashes_unique']}"})
    if len(featured_ids) != 2 or counts["featured_ringtone_hashes_unique"] != 2:
        issues.append({"kind": "featured_ringtone_scope_mismatch", "path": "packages/featured-calls.json",
                       "details": f"expected 2 callers and distinct ringtones; found {len(featured_ids)} callers / {counts['featured_ringtone_hashes_unique']} hashes"})

    # Package JSONs also need to match the current source in the portable build.
    package_sync: list[dict[str, Any]] = []
    for filename, info in packages.items():
        source = ROOT / "packages" / filename
        target = ROOT / "build" / "packages" / filename
        actual = info["source_sha256"]
        if target.is_file() and sha256_file(target) == actual:
            info["build_status"] = "matched"
            continue
        old = sha256_file(target) if target.is_file() else None
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        copied = sha256_file(target)
        if copied != actual:
            issues.append({"kind": "package_sync_verification_failed", "path": f"packages/{filename}"})
            info["build_status"] = "sync_failed"
        else:
            info["build_status"] = "repaired_mismatch" if old else "copied_missing"
            package_sync.append({"path": f"packages/{filename}", "status": info["build_status"],
                                 "previous_build_sha256": old, "source_sha256": actual,
                                 "size_bytes": source.stat().st_size})

    report = {
        "schema_version": 1,
        "audit": "Phase Two manifest-referenced asset package source/build integrity",
        "source_root": "assets/bestiary",
        "portable_build_root": "build/assets/bestiary",
        "scope": {
            "packages": list(PHASE2_PACKAGES),
            "location_selection": "all registered 266 scene manifests and layers; mapped ID coverage reported separately",
            "props": "all first-35 props plus additive featured-call manifests/ringtones",
            "audio": "all ringtone, ambience, cue, original, processed and cited CC license paths",
            "source_mutation": False,
        },
        "counts": {
            **dict(counts),
            "referenced_asset_paths": len(records),
            "source_files_verified": source_file_count,
            "source_bytes_verified": source_bytes,
            "build_files_previously_matching": matching_build,
            "build_bytes_after_audit": build_bytes,
            "build_assets_copied_or_repaired": len(synced),
            "packages_copied_or_repaired": len(package_sync),
        },
        "packages": packages,
        "featured_callers": [{"canonical_id": c.get("canonical_id"), "name": c.get("name"),
                              "prop_count": len(load_json(ASSET_ROOT / Path(asset_rel(c["prop_manifest"]))).get("props", []))
                              if (ASSET_ROOT / Path(asset_rel(c["prop_manifest"]))).is_file() else None,
                              "ringtone": c.get("ringtone", {}).get("path")}
                             for c in featured],
        "location_mapping_coverage": {
            "unique_scene_ids_in_package": len(mapped_scene_ids),
            "assignment_count": counts["mapped_location_assignments"],
            "first35_assignments": counts["first35_location_assignments"],
            "featured_additive_assignments": counts["featured_location_assignments"],
            "mapped_ids_present": counts["mapped_location_ids_present"],
            "mapped_ids_missing": missing_mapped,
            "registered_scene_manifests_audited": counts["registered_location_scene_manifests"],
            "prepared_layers_audited": counts["location_layers"],
            "source_art_paths_verified": sum(
                "location_source_art" in rec["categories"] and "source_sha256" in rec for rec in records.values()),
        },
        "ringtone_formats": ringtone_formats,
        "build_sync": synced + package_sync,
        "issues": issues,
        "assets": [records[key] for key in sorted(records)],
        "result": "pass" if not issues else "issues_found",
    }
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "result": report["result"], "counts": report["counts"],
        "issues": len(issues), "issue_kinds": dict(Counter(i["kind"] for i in issues)),
        "synced": len(synced), "package_synced": len(package_sync),
        "report": str(REPORT_PATH),
    }, indent=2))
    return 0 if not issues else 2


if __name__ == "__main__":
    raise SystemExit(main())
