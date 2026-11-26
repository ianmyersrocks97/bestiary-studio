#!/usr/bin/env python3
"""Read-only voice identity and portable runtime release audit.

The global SQLite database is opened using mode=ro. Source and build files are
only compared; this audit never changes profile, source, or build data.
"""
from __future__ import annotations

import ast
import hashlib
import json
import os
import sqlite3
import subprocess
from pathlib import Path
from typing import Any
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
REPORT_PATH = ROOT / "production" / "phase2-native" / "source-and-profile-final.json"
EXPECTED_VOICEBOX_SEGMENT_SHA256 = "18b233dcf32f95daa9b486be6c4b6e176b992792938db34709e006a50b314242"
FIRST35_RECEIPT = ROOT / "production" / "voice-intake-20261117" / "voice-synthesis" / "enrolled-profiles.json"
FEATURED_RECEIPT = ROOT / "production" / "featured-callers-20261117" / "enrolled-profiles.json"
RUNTIME_PACKAGES = (ROOT / "packages").glob("*.json")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def read_receipt(path: Path) -> list[dict[str, Any]]:
    return json.loads(path.read_text(encoding="utf-8")).get("profiles", [])


def read_global_profiles(db_path: Path) -> tuple[dict[str, str], int]:
    if not db_path.is_file():
        raise FileNotFoundError(f"global voice database not found: {db_path}")
    uri = db_path.resolve().as_uri() + "?mode=ro"
    connection = sqlite3.connect(uri, uri=True)
    try:
        connection.execute("PRAGMA query_only=ON")
        rows = connection.execute("SELECT character_id, profile_id FROM voice_profiles").fetchall()
        return {str(character_id): str(profile_id) for character_id, profile_id in rows}, len(rows)
    finally:
        connection.close()


def verify_bindings() -> dict[str, Any]:
    first35 = read_receipt(FIRST35_RECEIPT)
    featured = read_receipt(FEATURED_RECEIPT)
    expected = first35 + featured
    db_dir = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "BestiaryStudio"
    db_path = db_dir / "bestiary.sqlite3"
    bindings, row_count = read_global_profiles(db_path)

    mismatches: list[dict[str, str]] = []
    by_scope: dict[str, dict[str, Any]] = {}
    for scope, profiles in (("original35", first35), ("featured_additive2", featured)):
        matches = 0
        for item in profiles:
            cid, expected_profile = item.get("character_id", ""), item.get("profile_id", "")
            if bindings.get(cid) == expected_profile:
                matches += 1
            else:
                mismatches.append({"scope": scope, "canonical_id": item.get("canonical_id", ""),
                                   "status": "missing" if cid not in bindings else "changed"})
        by_scope[scope] = {"receipt_count": len(profiles), "matches": matches,
                           "all_match": matches == len(profiles)}
    return {
        "database": "%LOCALAPPDATA%/BestiaryStudio/bestiary.sqlite3",
        "database_open_mode": "ro",
        "profile_rows": row_count,
        "first35": by_scope["original35"],
        "featured_additive2": by_scope["featured_additive2"],
        "original35_and_featured2_all_match": len(expected) == 37 and not mismatches,
        "mismatches": mismatches,
        # These one-way hashes let a reviewer correlate the exact bindings
        # without writing profile IDs into the release report.
        "receipt_binding_sha256": sha256_text("\n".join(
            f"{p.get('canonical_id','')}:{p.get('character_id','')}:{p.get('profile_id','')}" for p in expected)),
        "database_binding_sha256": sha256_text("\n".join(
            f"{p.get('canonical_id','')}:{p.get('character_id','')}:{p.get('profile_id','')}"
            for p in expected if bindings.get(p.get("character_id", "")) == p.get("profile_id", ""))),
    }


def verify_voicebox_segment() -> dict[str, Any]:
    source_path = ROOT / "worker" / "server.py"
    source = source_path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(source_path))
    candidates = [node for node in tree.body
                  if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == "voicebox_audio"]
    if len(candidates) != 1:
        raise RuntimeError(f"expected one top-level voicebox_audio definition, found {len(candidates)}")
    segment = ast.get_source_segment(source, candidates[0])
    if segment is None:
        raise RuntimeError("could not extract voicebox_audio source segment")
    digest = sha256_text(segment)
    return {
        "source": "worker/server.py::voicebox_audio",
        "sha256": digest,
        "expected_baseline_sha256": EXPECTED_VOICEBOX_SEGMENT_SHA256,
        "matches_expected": digest == EXPECTED_VOICEBOX_SEGMENT_SHA256,
        "source_lines": [candidates[0].lineno, candidates[0].end_lineno],
    }


def audit_runtime_files() -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    groups = ((ROOT / "worker", ROOT / "build" / "worker", "worker"),
              (ROOT / "packages", ROOT / "build" / "packages", "packages"))
    results: list[dict[str, Any]] = []
    all_mismatches: list[dict[str, Any]] = []
    for source_dir, build_dir, group in groups:
        expected = {p.name: p for p in source_dir.glob("*.py" if group == "worker" else "*.json")
                    if p.is_file()}
        existing = {p.name: p for p in build_dir.glob("*.py" if group == "worker" else "*.json")
                    if p.is_file()} if build_dir.is_dir() else {}
        matching = 0
        for name, source in sorted(expected.items()):
            source_hash = sha256_file(source)
            target = build_dir / name
            target_hash = sha256_file(target) if target.is_file() else None
            if target_hash == source_hash:
                matching += 1
                results.append({"path": f"{group}/{name}", "status": "matched", "sha256": source_hash})
                continue
            status = "missing" if target_hash is None else "stale"
            results.append({"path": f"{group}/{name}", "status": status,
                            "source_sha256": source_hash, "build_sha256": target_hash})
            all_mismatches.append({"path": f"{group}/{name}",
                                   "kind": "missing_build_copy" if target_hash is None else "stale_build_copy",
                                   "build_sha256": target_hash, "source_sha256": source_hash,
                                   "repaired": False})
        extras = sorted(set(existing) - set(expected))
        if extras:
            # Do not delete build-only files. Surface them for release review.
            all_mismatches.extend({"path": f"{group}/{name}", "kind": "build_only_extra"} for name in extras)
        groupsummary = {"source_file_count": len(expected), "matched": matching,
                        "mismatched_or_missing": len(expected) - matching,
                        "build_only_extras": extras}
        if group == "worker":
            summary_worker = groupsummary
        else:
            summary_packages = groupsummary
    return {"worker_python": summary_worker, "package_json": summary_packages}, results, all_mismatches


def current_commit() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                              check=True, capture_output=True, text=True).stdout.strip()
    except Exception:
        return "unavailable"


def current_branch() -> str:
    try:
        return subprocess.run(["git", "branch", "--show-current"], cwd=ROOT,
                              check=True, capture_output=True, text=True).stdout.strip()
    except Exception:
        return "unavailable"


def binary_identity(relative: str) -> dict[str, Any]:
    path = ROOT / Path(relative)
    if not path.is_file():
        return {"path": relative, "exists": False}
    return {"path": relative, "exists": True, "size_bytes": path.stat().st_size,
            "sha256": sha256_file(path)}


def main() -> int:
    binding = verify_bindings()
    voicebox = verify_voicebox_segment()
    runtime_summary, runtime_files, runtime_mismatches = audit_runtime_files()
    binary = {
        "base_commit": current_commit(),
        "unity_player": binary_identity("build/BestiaryStudio.exe"),
        "assembly_csharp": binary_identity("build/BestiaryStudio_Data/Managed/Assembly-CSharp.dll"),
    }
    errors: list[str] = []
    if binding["mismatches"] or not binding["original35_and_featured2_all_match"]:
        errors.append("voice_profile_binding_mismatch")
    if not voicebox["matches_expected"]:
        errors.append("voicebox_audio_source_segment_changed")
    if runtime_mismatches:
        errors.append("runtime_source_build_mismatch")
    report = {
        "schema_version": 1,
        "result": "pass" if not errors else "issues_found",
        "errors": errors,
        "source_branch": current_branch(),
        "source_branch_base": binary["base_commit"],
        "voice_profile_bindings": binding,
        "voicebox_audio_source_segment": voicebox,
        "runtime_comparison": runtime_summary,
        "runtime_files": runtime_files,
        "runtime_mismatches": runtime_mismatches,
        "release_binaries": binary,
        "verification": {
            "sqlite_read_only": True,
            "source_artifacts_modified": False,
            "enrollment_or_inference_performed": False,
            "worker_and_package_comparison_is_read_only": True,
        },
    }
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "result": report["result"], "errors": errors,
        "profile_rows": binding["profile_rows"],
        "first35": binding["first35"], "featured_additive2": binding["featured_additive2"],
        "voicebox_audio_matches": voicebox["matches_expected"],
        "runtime_comparison": runtime_summary,
        "runtime_mismatches": runtime_mismatches,
        "release_binaries": binary,
        "report": str(REPORT_PATH),
    }, indent=2))
    return 0 if not errors else 2


if __name__ == "__main__":
    raise SystemExit(main())
