"""Source-bound, reviewed 2D facial rig metadata for character derivatives."""
from __future__ import annotations

import hashlib
import json
import math
import os
import threading
import uuid
from pathlib import Path

from PIL import Image

try:  # Support both ``worker.art_rig`` and the worker's direct-module imports.
    from worker.art_derivatives import (
        _find_asset_any,
        _sha256_file,
        _validate_safe_rel,
        load_derivatives,
        resolve_artifact,
    )
    from worker.shared_mouths import resolve_library
except ImportError:  # pragma: no cover - exercised by worker runtime import path
    from art_derivatives import (
        _find_asset_any,
        _sha256_file,
        _validate_safe_rel,
        load_derivatives,
        resolve_artifact,
    )
    from shared_mouths import resolve_library

_LOCK = threading.RLock()
_MANIFEST_LIMIT = 4 * 1024 * 1024
_RIG_LIMIT = 4096
_LIMITATIONS = "2D source-pixel deformation only; does not generate phonemes or visemes."
_PHONEME_LIMITATIONS = "model-timed phoneme mapping uses reviewed 2D source sprites only; no generated anatomy."
_VISEMES = frozenset({"AI", "E", "O", "MBP", "FV", "L", "TH", "REST"})
_EMOTIONS = frozenset({"idle", "listen", "boredom", "confusion", "sadness", "anger", "fear", "surprise", "laugh", "disgust", "smug"})
_SIDES = frozenset({"left", "right"})


def _finite(value, label: str) -> float:
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError(f"{label} must be a finite number")
    return float(value)


def _rect(value, label: str, width: int, height: int) -> list[float] | None:
    if value is None:
        return None
    if not isinstance(value, list) or len(value) != 4:
        raise ValueError(f"{label} must be [x, y, width, height] or None")
    x, y, w, h = [_finite(v, label) for v in value]
    if x < 0 or y < 0 or w <= 0 or h <= 0 or x + w > 1 or y + h > 1:
        raise ValueError(f"{label} must be contained in normalized derivative bounds")
    if w * width < 2 or h * height < 2:
        raise ValueError(f"{label} must cover at least 2 pixels in each dimension")
    return [x, y, w, h]


def _binding(root: Path, derivative_id: str) -> tuple[dict, dict, str, int, int]:
    derivatives = load_derivatives(root)
    derivative = next((d for d in derivatives if d.get("derivative_id") == derivative_id), None)
    if derivative is None:
        raise KeyError(f"character derivative {derivative_id} not found")
    if derivative.get("kind") != "character":
        raise ValueError("facial rigs require a character derivative")
    source_id = derivative.get("source_asset_id")
    source, _ = _find_asset_any(root, source_id)
    if source.get("source_package") not in {"Bestiary_Characters.zip", "user-upload"}:
        raise ValueError("facial rig source must be a character sheet or custom sheet")
    if derivative.get("source_sha256") != source.get("sha256"):
        raise ValueError("derivative source hash does not match catalog")
    source_path = resolve_artifact(root, source_id)
    source_sha = _sha256_file(source_path)
    if source_sha != source.get("sha256"):
        raise ValueError("source hash mismatch")
    derivative_path = resolve_artifact(root, derivative_id)
    derivative_sha = _sha256_file(derivative_path)
    if derivative_sha != derivative.get("sha256"):
        raise ValueError("derivative hash mismatch")
    with Image.open(derivative_path) as image:
        width, height = image.size
    return derivative, source, derivative_sha, width, height


def _manifest_path(root: Path) -> Path:
    path = root / "rigs" / "manifest.json"
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError("symlink not allowed in rig manifest path")
    return path


def _read_manifest(root: Path) -> list[dict]:
    path = _manifest_path(root)
    if not path.exists():
        return []
    if path.stat().st_size > _MANIFEST_LIMIT:
        raise ValueError("rig manifest exceeds size limit")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except Exception as error:
        raise ValueError(f"rig manifest corrupt: {error}") from error
    if (not isinstance(value, dict) or value.get("schema_version") != 1
            or not isinstance(value.get("rigs"), list)
            or len(value["rigs"]) > _RIG_LIMIT
            or any(not isinstance(rig, dict) for rig in value["rigs"])):
        raise ValueError("rig manifest corrupt: invalid schema")
    return value["rigs"]


def _write_manifest(root: Path, rigs: list[dict]) -> None:
    path = _manifest_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps({"schema_version": 1, "rigs": rigs}, sort_keys=True,
                         separators=(",", ":"), ensure_ascii=False)
    if len(payload.encode("utf-8")) > _MANIFEST_LIMIT:
        raise ValueError("rig manifest exceeds size limit")
    tmp = path.with_name(f".tmp_{uuid.uuid4().hex}.json")
    try:
        with tmp.open("x", encoding="utf-8") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        tmp.replace(path)
    finally:
        if tmp.exists():
            tmp.unlink()


def _validate_record(root: Path, rig: dict) -> dict:
    required = {"rig_id", "derivative_id", "derivative_sha256", "source_asset_id",
                "source_sha256", "mouth", "left_eye", "right_eye", "jaw_gain",
                "blink", "reviewed", "schema_version", "lip_sync_mode", "limitations"}
    allowed = required | {"mouth_frames", "viseme_frames", "eye_frames", "mouth_library_id"}
    if (not required <= set(rig) or not set(rig) <= allowed
            or rig.get("schema_version") != 1 or rig.get("reviewed") is not True):
        raise ValueError("rig record corrupt: invalid fields or review state")
    library_id = rig.get("mouth_library_id")
    if library_id is not None and not isinstance(library_id, str):
        raise ValueError("mouth_library_id must be a string")
    library = None
    if library_id:
        library = resolve_library(root, library_id)
    derivative, source, deriv_sha, width, height = _binding(root, rig["derivative_id"])
    if (rig["derivative_sha256"] != deriv_sha or rig["source_asset_id"] != source["asset_id"]
            or rig["source_sha256"] != source["sha256"]):
        raise ValueError("rig source or derivative hash mismatch")
    viseme_frames = _viseme_frames(root, derivative, rig.get("viseme_frames", []), stored=True, library=library, library_id=library_id)
    if rig["lip_sync_mode"] == "phoneme":
        if not viseme_frames or rig["limitations"] != _PHONEME_LIMITATIONS:
            raise ValueError("rig record corrupt: unsupported rig mode")
    elif rig["lip_sync_mode"] == "audio_envelope":
        if rig["limitations"] != _LIMITATIONS or viseme_frames:
            raise ValueError("rig record corrupt: unsupported rig mode")
    else:
        raise ValueError("rig record corrupt: unsupported rig mode")
    if type(rig["blink"]) is not bool:
        raise ValueError("rig blink must be a boolean")
    _finite(rig["jaw_gain"], "jaw_gain")
    if not 0 <= rig["jaw_gain"] <= 2:
        raise ValueError("jaw_gain must be between 0 and 2")
    for key in ("mouth", "left_eye", "right_eye"):
        if key == "mouth" and rig[key] is None:
            raise ValueError("mouth rectangle is required")
        _rect(rig[key], key, width, height)
    frames = _frames(root, derivative, rig.get("mouth_frames", []), stored=True, library=library, library_id=library_id)
    eye_frames = _eye_frames(root, derivative, rig.get("eye_frames", []), stored=True)
    for frame in eye_frames:
        if rig.get(frame["side"] + "_eye") is None:
            raise ValueError("eye sprite requires its corresponding eye rectangle")
    expected = _rig_id(rig)
    if rig["rig_id"] != expected:
        raise ValueError("rig record corrupt: rig_id mismatch")
    validated = {**rig, "mouth_frames": frames, "viseme_frames": viseme_frames, "eye_frames": eye_frames}
    return validated


def _frames(root: Path, body: dict, frames, *, stored=False, library=None, library_id=None):
    if not isinstance(frames, list) or len(frames) > 8:
        raise ValueError("mouth_frames must be a list of up to eight source sprites")
    derivatives = {d["derivative_id"]: d for d in load_derivatives(root)} if frames else {}
    result = []
    for frame in frames:
        allowed = {"artifact_id", "threshold", "sha256"} if stored else {"artifact_id", "threshold"}
        # Unity sends an empty SHA on requests; it is always computed here.
        if not isinstance(frame, dict) or set(frame) - (allowed | {"sha256"}) or not {"artifact_id", "threshold"} <= set(frame):
            raise ValueError("mouth frame requires artifact_id and threshold")
        threshold = _finite(frame["threshold"], "mouth frame threshold")
        if not 0 <= threshold <= 1:
            raise ValueError("mouth frame threshold must be within 0 to 1")
        artifact_id = frame["artifact_id"]
        derivative = derivatives.get(artifact_id)
        cross_sheet = derivative is None or derivative.get("source_asset_id") != body["source_asset_id"] or derivative.get("source_sha256") != body["source_sha256"]
        path = resolve_artifact(root, artifact_id)
        sha = _sha256_file(path)
        if cross_sheet:
            if library is None:
                raise ValueError("mouth sprite must be an item from the body's exact source sheet")
            if not any(entry.get("artifact_id") == artifact_id and entry.get("sha256") == sha for entry in library.get("frames", [])):
                raise ValueError("mouth sprite is not in the selected mouth library")
        else:
            if (not derivative or derivative.get("kind") != "item"
                    or derivative.get("source_asset_id") != body["source_asset_id"]
                    or derivative.get("source_sha256") != body["source_sha256"]):
                raise ValueError("mouth sprite must be an item from the body's exact source sheet")
        if stored and frame.get("sha256") != sha:
            raise ValueError("mouth sprite hash mismatch")
        with Image.open(path) as image:
            if image.convert("RGBA").getchannel("A").histogram()[0] == 0:
                raise ValueError("mouth sprite needs a transparent background")
        result.append({"artifact_id": frame["artifact_id"], "sha256": sha, "threshold": threshold})
    result.sort(key=lambda frame: frame["threshold"])
    if len({frame["threshold"] for frame in result}) != len(result):
        raise ValueError("mouth sprite thresholds must be distinct")
    return result


def _viseme_frames(root: Path, body: dict, frames, *, stored=False, library=None, library_id=None):
    if not isinstance(frames, list) or len(frames) > 8:
        raise ValueError("viseme_frames must be a list of up to eight source sprites")
    derivatives = {d["derivative_id"]: d for d in load_derivatives(root)} if frames else {}
    result = []
    seen = set()
    for frame in frames:
        if not isinstance(frame, dict):
            raise ValueError("viseme frame requires viseme and artifact_id")
        required = {"viseme", "artifact_id", "sha256"} if stored else {"viseme", "artifact_id"}
        allowed = required | ({"sha256"} if not stored else set())
        if set(frame) - allowed or not required <= set(frame):
            raise ValueError("viseme frame requires viseme and artifact_id")
        viseme, artifact_id = frame["viseme"], frame["artifact_id"]
        if not isinstance(viseme, str) or viseme not in _VISEMES:
            raise ValueError("viseme must be one of AI, E, O, MBP, FV, L, TH, REST")
        if viseme in seen:
            raise ValueError("viseme frames must not contain duplicate visemes")
        seen.add(viseme)
        if not isinstance(artifact_id, str) or not artifact_id:
            raise ValueError("viseme artifact_id must be a non-empty string")
        derivative = derivatives.get(artifact_id)
        cross_sheet = derivative is None or derivative.get("source_asset_id") != body["source_asset_id"] or derivative.get("source_sha256") != body["source_sha256"]
        path = resolve_artifact(root, artifact_id)
        sha = _sha256_file(path)
        if cross_sheet:
            if library is None:
                raise ValueError("viseme sprite must be an item from the body's exact source sheet")
            if not any(entry.get("viseme") == viseme and entry.get("artifact_id") == artifact_id and entry.get("sha256") == sha for entry in library.get("frames", [])):
                raise ValueError("viseme binding does not exactly match selected mouth library")
        else:
            if (not derivative or derivative.get("kind") != "item"
                    or derivative.get("source_asset_id") != body["source_asset_id"]
                    or derivative.get("source_sha256") != body["source_sha256"]):
                raise ValueError("viseme sprite must be an item from the body's exact source sheet")
        if stored and (not isinstance(frame["sha256"], str) or frame["sha256"] != sha):
            raise ValueError("viseme sprite hash mismatch")
        if not stored and "sha256" in frame:
            if not isinstance(frame["sha256"], str):
                raise ValueError("viseme sha256 must be a string")
            if frame["sha256"] and frame["sha256"] != sha:
                raise ValueError("viseme sprite hash mismatch")
        with Image.open(path) as image:
            if image.convert("RGBA").getchannel("A").histogram()[0] == 0:
                raise ValueError("viseme sprite needs a transparent background")
        result.append({"viseme": viseme, "artifact_id": artifact_id, "sha256": sha})
    return result


def _validate_eye_frame(frame: dict, *, stored: bool = False) -> dict:
    if not isinstance(frame, dict):
        raise ValueError("eye frame requires emotion, side, artifact_id, and sha256")
    required = {"emotion", "side", "artifact_id", "sha256"} if stored else {"emotion", "side", "artifact_id"}
    allowed = required | ({"sha256"} if not stored else set())
    if set(frame) - allowed or not required <= set(frame):
        raise ValueError("eye frame requires emotion, side, artifact_id, and sha256")
    emotion = frame["emotion"]
    side = frame["side"]
    if not isinstance(emotion, str) or emotion not in _EMOTIONS:
        raise ValueError(f"emotion must be one of {sorted(_EMOTIONS)}")
    if not isinstance(side, str) or side not in _SIDES:
        raise ValueError(f"side must be one of {sorted(_SIDES)}")
    if not isinstance(frame["artifact_id"], str) or not frame["artifact_id"]:
        raise ValueError("artifact_id must be a non-empty string")
    if stored and (not isinstance(frame["sha256"], str) or frame["sha256"] == ""):
        raise ValueError("eye frame sha256 must be a non-empty string when stored")
    if not stored and "sha256" in frame and not isinstance(frame["sha256"], str):
        raise ValueError("eye frame sha256 must be a string")
    return {"emotion": emotion, "side": side, "artifact_id": frame["artifact_id"]}


def _eye_frames(root: Path, body: dict, frames: list, *, stored: bool = False) -> list:
    if not isinstance(frames, list) or len(frames) > 22:
        raise ValueError("eye_frames must be a list of up to twenty-two source sprites")
    derivatives = {d["derivative_id"]: d for d in load_derivatives(root)} if frames else {}
    result = []
    seen = set()
    for frame in frames:
        checked = _validate_eye_frame(frame, stored=stored)
        emotion = checked["emotion"]
        side = checked["side"]
        key = (emotion, side)
        if key in seen:
            raise ValueError("eye frames must not contain duplicate (emotion, side) pairs")
        seen.add(key)
        if not isinstance(emotion, str) or emotion not in _EMOTIONS:
            raise ValueError(f"emotion must be one of {sorted(_EMOTIONS)}")
        if not isinstance(side, str) or side not in _SIDES:
            raise ValueError(f"side must be one of {sorted(_SIDES)}")
        artifact_id = frame["artifact_id"]
        if not isinstance(artifact_id, str) or not artifact_id:
            raise ValueError("artifact_id must be a non-empty string")
        if stored and "sha256" not in frame:
            raise ValueError("eye frame sha256 is required when stored")
        if stored and (not isinstance(frame["sha256"], str) or frame["sha256"] == ""):
            raise ValueError("eye frame sha256 must be a non-empty string when stored")
        derivative = derivatives.get(artifact_id)
        if (not derivative or derivative.get("kind") != "item"
                or derivative.get("source_asset_id") != body["source_asset_id"]
                or derivative.get("source_sha256") != body["source_sha256"]):
            raise ValueError("eye sprite must be an item from the body's exact source sheet")
        path = resolve_artifact(root, artifact_id)
        sha_computed = _sha256_file(path)
        if (stored or frame.get("sha256")) and frame.get("sha256") != sha_computed:
            raise ValueError("eye sprite hash mismatch")
        # Check fully transparent
        with Image.open(path) as image:
            alpha = image.convert("RGBA").getchannel("A")
            if alpha.histogram()[0] == 0:
                raise ValueError("eye sprite needs a transparent background")
            if alpha.getbbox() is None:
                raise ValueError("eye sprite must have visible pixels")
        entry = {"emotion": emotion, "side": side, "artifact_id": artifact_id, "sha256": sha_computed}
        result.append(entry)
    result.sort(key=lambda f: (f["emotion"], f["side"]))
    return result


def _rig_id(rig: dict) -> str:
    identity = {key: rig[key] for key in (
        "derivative_id", "derivative_sha256", "source_asset_id", "source_sha256",
        "mouth", "left_eye", "right_eye", "jaw_gain", "blink", "reviewed",
        "schema_version", "lip_sync_mode", "limitations")}
    if rig.get("mouth_library_id"):
        identity["mouth_library_id"] = rig["mouth_library_id"]
    if "mouth_frames" in rig:
        identity["mouth_frames"] = rig["mouth_frames"]
    if "viseme_frames" in rig:
        identity["viseme_frames"] = rig["viseme_frames"]
    if "eye_frames" in rig:
        identity["eye_frames"] = rig["eye_frames"]
    digest = hashlib.sha256(json.dumps(identity, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return digest[:32]


def load_rigs(root: Path) -> list[dict]:
    root = Path(root).absolute()
    with _LOCK:
        rigs = _read_manifest(root)
        validated = [_validate_record(root, rig) for rig in rigs]
        ids = [rig["derivative_id"] for rig in validated]
        if len(ids) != len(set(ids)):
            raise ValueError("rig manifest corrupt: duplicate derivative binding")
        return validated


def find_rig(root: Path, derivative_id: str) -> dict | None:
    return next((rig for rig in load_rigs(root) if rig["derivative_id"] == derivative_id), None)


def save_rig(root: Path, derivative_id: str, *, mouth: list[float],
             left_eye: list[float] | None = None, right_eye: list[float] | None = None,
             jaw_gain: float = 0.35, blink: bool = True, reviewed: bool = False,
             mouth_frames: list[dict] | None = None,
             viseme_frames: list[dict] | None = None,
             eye_frames: list[dict] | None = None,
             mouth_library_id: str | None = None) -> dict:
    if mouth is None:
        raise ValueError("mouth rectangle is required")
    if reviewed is not True:
        raise ValueError("reviewed must be true before saving a facial rig")
    if type(blink) is not bool:
        raise ValueError("blink must be a boolean")
    gain = _finite(jaw_gain, "jaw_gain")
    if not 0 <= gain <= 2:
        raise ValueError("jaw_gain must be between 0 and 2")
    root = Path(root).absolute()
    with _LOCK:
        derivative, source, deriv_sha, width, height = _binding(root, derivative_id)
        # Resolve the mouth library (None preserves, "" clears, nonempty validates).
        current_manifest = _read_manifest(root)
        existing_rig = next((r for r in current_manifest if r.get("derivative_id") == derivative_id), None)
        if mouth_library_id is None:
            rig_library_id = existing_rig.get("mouth_library_id") if existing_rig else None
        elif mouth_library_id == "":
            rig_library_id = None
        else:
            rig_library_id = mouth_library_id
        library = None
        if rig_library_id:
            library = resolve_library(root, rig_library_id)
        stored_visemes = _viseme_frames(root, derivative, viseme_frames if viseme_frames is not None else [], library=library, library_id=rig_library_id)
        lip_sync_mode = "phoneme" if stored_visemes else "audio_envelope"
        # Handle eye_frames: None means preserve existing, [] means clear, list uses provided
        if eye_frames is None:
            prior_frames = existing_rig.get("eye_frames", []) if existing_rig else []
            rig_eye_frames = _eye_frames(root, derivative, prior_frames, stored=True)
        else:
            rig_eye_frames = _eye_frames(root, derivative, eye_frames)
        rig_mouth_frames = _frames(root, derivative, mouth_frames if mouth_frames is not None else [], library=library, library_id=rig_library_id)
        rig = {
            "rig_id": "", "derivative_id": derivative_id,
            "derivative_sha256": deriv_sha, "source_asset_id": source["asset_id"],
            "source_sha256": source["sha256"],
            "mouth": _rect(mouth, "mouth", width, height),
            "left_eye": _rect(left_eye, "left_eye", width, height),
            "right_eye": _rect(right_eye, "right_eye", width, height),
            "jaw_gain": gain, "blink": blink, "reviewed": True,
            "schema_version": 1, "lip_sync_mode": lip_sync_mode,
            "limitations": _PHONEME_LIMITATIONS if stored_visemes else _LIMITATIONS,
            "mouth_frames": rig_mouth_frames,
            "viseme_frames": stored_visemes,
            "eye_frames": rig_eye_frames,
        }
        if rig_library_id:
            rig["mouth_library_id"] = rig_library_id
        for frame in rig_eye_frames:
            if rig.get(frame["side"] + "_eye") is None:
                raise ValueError("eye sprite requires its corresponding eye rectangle")
        rig["rig_id"] = _rig_id(rig)
        current = _read_manifest(root)
        if not any(r.get("derivative_id") == derivative_id for r in current) and len(current) >= _RIG_LIMIT:
            raise ValueError("rig manifest has reached its entry limit")
        updated = [r for r in current if r.get("derivative_id") != derivative_id]
        updated.append(rig)
        _write_manifest(root, updated)
        return dict(rig)
