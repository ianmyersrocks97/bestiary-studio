"""Safe validation for data-only character package archives."""
from __future__ import annotations

import json
import stat
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

MAX_ARCHIVE = 50 * 1024 * 1024
MAX_ENTRY = 20 * 1024 * 1024
MAX_FILES = 1000
EXECUTABLE_SUFFIXES = {".exe", ".dll", ".py", ".pyc", ".bat", ".cmd", ".ps1", ".sh", ".com", ".msi"}


def validate_archive(path: Path) -> dict[str, Any]:
    """Validate a ZIP without extracting it; reject links, traversal and code."""
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_ARCHIVE:
        raise ValueError("invalid_archive")
    try:
        with zipfile.ZipFile(path) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_FILES:
                raise ValueError("too_many_files")
            total = 0
            names: set[str] = set()
            for info in entries:
                name = info.filename
                rel = PurePosixPath(name)
                mode = (info.external_attr >> 16) & 0xFFFF
                if (not name or name.startswith(("/", "\\")) or "\\" in name
                        or any(part in {".", ".."} for part in name.split("/"))
                        or rel.is_absolute() or ":" in rel.parts[0]
                        or name in names or stat.S_ISLNK(mode)):
                    raise ValueError("unsafe_archive_path")
                names.add(name)
                if not info.is_dir() and Path(name).suffix.lower() in EXECUTABLE_SUFFIXES:
                    raise ValueError("executable_content_forbidden")
                if info.file_size > MAX_ENTRY:
                    raise ValueError("entry_too_large")
                total += info.file_size
                if total > MAX_ARCHIVE:
                    raise ValueError("archive_uncompressed_too_large")
                if info.compress_size and info.file_size / info.compress_size > 200:
                    raise ValueError("suspicious_compression_ratio")
            if "character.json" not in names:
                raise ValueError("character_manifest_missing")
            raw = archive.read("character.json")
            if len(raw) > 64 * 1024:
                raise ValueError("manifest_too_large")
            manifest = json.loads(raw)
            validate_manifest(manifest)
            return {"file_count": len(entries), "uncompressed_size": total, "manifest": manifest}
    except (zipfile.BadZipFile, OSError, json.JSONDecodeError) as exc:
        raise ValueError("invalid_archive") from exc


def validate_manifest(doc: Any) -> None:
    if not isinstance(doc, dict) or doc.get("schema_version") != 1 or doc.get("package_type") != "character":
        raise ValueError("invalid_character_manifest")
    required = {"character_id", "name", "source_sheet_id", "persona", "asset_status", "approved_rig"}
    if not required.issubset(doc) or not isinstance(doc["name"], str) or not 1 <= len(doc["name"]) <= 100:
        raise ValueError("invalid_character_manifest")
    if not isinstance(doc["persona"], str) or not 20 <= len(doc["persona"]) <= 1200:
        raise ValueError("invalid_character_manifest")
    if doc["asset_status"] not in {"source_preview_only", "approved_rig"} or not isinstance(doc["approved_rig"], bool):
        raise ValueError("invalid_character_manifest")
    # Approved status cannot be asserted by untrusted imported metadata.
    if doc["approved_rig"] or doc["asset_status"] == "approved_rig":
        raise ValueError("approval_requires_director_review")
