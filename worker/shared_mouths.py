"""Reviewed reusable mouth libraries bound to facial rigs."""
from __future__ import annotations

import json
from pathlib import Path

from PIL import Image

try:  # Support both ``worker.shared_mouths`` and direct-module imports.
    from worker.art_derivatives import _sha256_file, load_derivatives, resolve_artifact
except ImportError:  # pragma: no cover - exercised by worker runtime import path
    from art_derivatives import _sha256_file, load_derivatives, resolve_artifact

_LIBRARY_LIMIT = 4 * 1024 * 1024
_VISEMES = frozenset({"AI", "E", "O", "MBP", "FV", "L", "TH", "REST"})


def _library_path(root: Path) -> Path:
    path = root / "rigs" / "mouth-libraries.json"
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError("symlink not allowed in mouth library path")
    return path


def load_mouth_libraries(root: Path) -> list[dict]:
    path = _library_path(root)
    if not path.exists():
        return []
    if path.stat().st_size > _LIBRARY_LIMIT:
        raise ValueError("mouth library exceeds size limit")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except Exception as error:
        raise ValueError(f"mouth library corrupt: {error}") from error
    if (not isinstance(value, dict) or value.get("schema_version") != 1
            or not isinstance(value.get("libraries"), list)
            or any(not isinstance(lib, dict) for lib in value["libraries"])):
        raise ValueError("mouth library corrupt: invalid schema")
    return value["libraries"]


def _validate_library_structure(library: dict, libraries: list[dict]) -> None:
    library_id = library.get("library_id")
    if not isinstance(library_id, str) or not library_id:
        raise ValueError("mouth library library_id must be a non-empty string")
    if any(other is not library and other.get("library_id") == library_id for other in libraries):
        raise ValueError(f"mouth library {library_id} is not unique")
    if library.get("approved") is not True:
        raise ValueError(f"mouth library {library_id} is not approved")
    character_type = library.get("character_type")
    if character_type != "human":
        raise ValueError("mouth library character_type must be 'human'")
    frames = library.get("frames")
    if not isinstance(frames, list) or len(frames) > 8:
        raise ValueError("mouth library frames must be a list of up to eight visemes")
    seen = set()
    for frame in frames:
        if not isinstance(frame, dict) or set(frame) != {"viseme", "artifact_id", "sha256"}:
            raise ValueError("mouth library frame requires viseme, artifact_id, and sha256")
        viseme = frame["viseme"]
        if not isinstance(viseme, str) or viseme not in _VISEMES:
            raise ValueError("mouth library viseme must be one of AI, E, O, MBP, FV, L, TH, REST")
        if viseme in seen:
            raise ValueError("mouth library visemes must be unique")
        seen.add(viseme)
        if not isinstance(frame["artifact_id"], str) or not frame["artifact_id"]:
            raise ValueError("mouth library artifact_id must be a non-empty string")
        if not isinstance(frame["sha256"], str) or not frame["sha256"]:
            raise ValueError("mouth library sha256 must be a non-empty string")


def _validate_library_frame(root: Path, library: dict, frame: dict) -> None:
    artifact_id = frame["artifact_id"]
    derivatives = {d["derivative_id"]: d for d in load_derivatives(root)}
    derivative = derivatives.get(artifact_id)
    if not derivative or derivative.get("kind") != "item":
        raise ValueError(f"mouth library frame {artifact_id} is not an item derivative")
    source_asset_id = derivative.get("source_asset_id")
    if not isinstance(source_asset_id, str) or not source_asset_id:
        raise ValueError(f"mouth library frame {artifact_id} has no source asset")
    try:
        from worker.art_derivatives import _find_asset_any
    except ImportError:  # pragma: no cover - exercised by worker runtime import path
        from art_derivatives import _find_asset_any
    source, _ = _find_asset_any(root, source_asset_id)
    if derivative.get("source_sha256") != source.get("sha256"):
        raise ValueError(f"mouth library frame {artifact_id} source hash mismatch")
    if _sha256_file(resolve_artifact(root, source_asset_id)) != source.get("sha256"):
        raise ValueError(f"mouth library frame {artifact_id} source bytes mismatch")
    path = resolve_artifact(root, artifact_id)
    sha = _sha256_file(path)
    if sha != frame["sha256"]:
        raise ValueError(f"mouth library frame {artifact_id} hash mismatch")
    with Image.open(path) as image:
        alpha = image.convert("RGBA").getchannel("A")
        if alpha.getbbox() is None:
            raise ValueError(f"mouth library frame {artifact_id} has no visible pixels")
        if alpha.histogram()[0] == 0:
            raise ValueError(f"mouth library frame {artifact_id} needs a transparent background")


def resolve_library(root: Path, library_id: str) -> dict:
    libraries = load_mouth_libraries(root)
    library = next((lib for lib in libraries if lib.get("library_id") == library_id), None)
    if library is None:
        raise ValueError(f"mouth library {library_id} not found")
    _validate_library_structure(library, libraries)
    for frame in library.get("frames", []):
        _validate_library_frame(root, library, frame)
    return library


def library_frame_by_viseme(library: dict, viseme: str) -> dict | None:
    return next((frame for frame in library.get("frames", []) if frame.get("viseme") == viseme), None)


def library_contains_artifact(library: dict, artifact_id: str, sha256: str) -> bool:
    return any(frame.get("artifact_id") == artifact_id and frame.get("sha256") == sha256
               for frame in library.get("frames", []))
