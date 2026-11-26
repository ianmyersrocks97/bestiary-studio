from __future__ import annotations
import hashlib
import io
import json
import os
import re
import threading
import uuid
from pathlib import Path
from typing import Any, Literal

from PIL import Image, ImageChops, ImageFilter

_MAX_PX = 40_000_000
_MAX_FILE_BYTES = 64 * 1024 * 1024
_TRIM_PAD = 8
_LOCK = threading.RLock()
_CUSTOM_LOCK = threading.RLock()

VALID_KINDS = frozenset({"character", "item", "environment", "effect", "ui"})


def _checked_root(value: Path) -> Path:
    root = Path(value).absolute()
    if any(p.is_symlink() for p in (root, *root.parents)):
        raise ValueError("symlink not allowed in asset root")
    return root.resolve()


def _sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _validate_safe_rel(root: Path, rel: str) -> Path:
    if not isinstance(rel, str) or not rel:
        raise ValueError("relative path must be non-empty string")
    if "\\" in rel or ":" in rel or rel.startswith("/") or rel.startswith("..") or any(p in (".", "..") for p in rel.split("/")):
        raise ValueError("unsafe path component")
    full = root / rel
    try:
        full_resolved = full.resolve(strict=False)
    except Exception as e:
        raise ValueError(f"cannot resolve path: {e}")
    root_resolved = root.resolve(strict=False)
    try:
        full_resolved.relative_to(root_resolved)
    except ValueError:
        raise ValueError("path escapes root")
    current = full
    while current != root and current != current.parent:
        try:
            if current.is_symlink():
                raise ValueError("symlink not allowed in path")
        except OSError:
            pass
        current = current.parent
    if full.is_symlink():
        raise ValueError("symlink not allowed at leaf")
    return full


def _load_catalog(root: Path) -> dict:
    cat_path = root / "catalog.json"
    if not cat_path.exists():
        raise FileNotFoundError("catalog.json not found")
    with cat_path.open("r", encoding="utf-8") as f:
        return json.load(f)


def _load_custom_catalog(root: Path) -> dict:
    cat_path = root / "custom" / "catalog.json"
    if not cat_path.exists():
        return {"schema_version": 1, "assets": []}
    with cat_path.open("r", encoding="utf-8") as f:
        return json.load(f)


def _find_asset_any(root: Path, asset_id: str) -> tuple[dict, bool]:
    cat_path = root / "catalog.json"
    if cat_path.exists():
        with cat_path.open("r", encoding="utf-8") as f:
            cat = json.load(f)
        for a in cat.get("assets", []):
            if a.get("asset_id") == asset_id:
                return a, True
    custom_cat = _load_custom_catalog(root)
    for a in custom_cat.get("assets", []):
        if a.get("asset_id") == asset_id:
            return a, False
    raise KeyError(f"asset {asset_id} not in catalogs")


def _read_image_safe(path: Path) -> Image.Image:
    if path.stat().st_size > _MAX_FILE_BYTES:
        raise ValueError("file too large")
    with Image.open(path) as im:
        if im.format != "PNG":
            raise ValueError("only PNG format accepted")
        if im.width * im.height > _MAX_PX:
            raise ValueError("image exceeds pixel cap")
        im.load()
        # Return an in-memory copy so the source file handle closes before
        # downstream crop/mask work, including when the caller raises.
        return im.copy()


def _ensure_rgba(im: Image.Image) -> Image.Image:
    if im.mode == "RGBA":
        return im
    return im.convert("RGBA")


def _crop_im(im: Image.Image, crop: list[float]) -> tuple[Image.Image, tuple[int, int, int, int]]:
    if not (isinstance(crop, list) and len(crop) == 4):
        raise ValueError("crop must be [x,y,w,h]")
    x, y, w, h = crop
    for v in (x, y, w, h):
        if not isinstance(v, (int, float)) or isinstance(v, bool):
            raise ValueError("crop values must be finite numbers")
        if not (v == v and v != float("inf") and v != float("-inf")):
            raise ValueError("crop values must be finite numbers")
    if not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0 and 0.0 < w <= 1.0 and 0.0 < h <= 1.0):
        raise ValueError("crop out of 0..1 range")
    if x + w > 1.0 + 1e-12 or y + h > 1.0 + 1e-12:
        raise ValueError("crop exceeds source bounds")
    left = int(x * im.width)
    top = int(y * im.height)
    right = min(im.width, int((x + w) * im.width + 0.999999))
    bottom = min(im.height, int((y + h) * im.height + 0.999999))
    if right - left < 2 or bottom - top < 2:
        raise ValueError("crop too small (<2px)")
    return im.crop((left, top, right, bottom)), (left, top, right, bottom)


def _remove_small_components(im: Image.Image, minimum: int) -> Image.Image:
    if type(minimum) is not int or not 0 <= minimum <= 4096:
        raise ValueError("min_component_area must be an integer from 0 to 4096")
    if not minimum:
        return im
    from collections import deque
    width, height = im.size
    alpha = bytearray(im.getchannel("A").tobytes())
    seen = bytearray(len(alpha))
    for seed in range(len(alpha)):
        if not alpha[seed] or seen[seed]:
            continue
        queue = deque([seed])
        seen[seed] = 1
        small = []
        count = 0
        while queue:
            position = queue.popleft()
            count += 1
            if count < minimum:
                small.append(position)
            x, y = position % width, position // width
            for adjacent in ((position - 1 if x else -1), (position + 1 if x + 1 < width else -1), (position - width if y else -1), (position + width if y + 1 < height else -1)):
                if adjacent >= 0 and alpha[adjacent] and not seen[adjacent]:
                    seen[adjacent] = 1
                    queue.append(adjacent)
        if count < minimum:
            for position in small:
                alpha[position] = 0
    im.putalpha(Image.frombytes("L", im.size, bytes(alpha)))
    return im


def _fade_rows(im: Image.Image, rows) -> Image.Image:
    if not isinstance(rows, list) or len(rows) != 2 or any(type(n) is not int or not 0 <= n < im.height for n in rows) or sum(rows) >= im.height:
        raise ValueError("fade_rows must be [top,bottom] pixel counts leaving an opaque middle")
    top, bottom = rows
    if top or bottom:
        ramp = Image.new("L", (1, im.height))
        ramp.putdata([min(255, round(255 * y / top) if top else 255,
            round(255 * (im.height - 1 - y) / bottom) if bottom else 255) for y in range(im.height)])
        im.putalpha(ImageChops.multiply(im.getchannel("A"), ramp.resize(im.size, Image.Resampling.NEAREST)))
    return im


def _keep_largest_component(im: Image.Image, enabled=False) -> Image.Image:
    if type(enabled) is not bool:
        raise ValueError("keep_largest_component must be a boolean")
    if not enabled:
        return im
    from collections import deque
    width,height=im.size
    alpha=bytearray(im.getchannel("A").tobytes())
    seen=bytearray(len(alpha));largest=[]
    for seed,value in enumerate(alpha):
        if not value or seen[seed]:continue
        queue=deque([seed]);seen[seed]=1;component=[]
        while queue:
            at=queue.popleft();component.append(at)
            x,y=at%width,at//width
            for adjacent in (at-1 if x else -1,at+1 if x+1<width else -1,at-width if y else -1,at+width if y+1<height else -1):
                if adjacent>=0 and alpha[adjacent] and not seen[adjacent]:
                    seen[adjacent]=1;queue.append(adjacent)
        if len(component)>len(largest):largest=component
    output=bytearray(len(alpha))
    for at in largest:output[at]=alpha[at]
    im.putalpha(Image.frombytes("L",im.size,bytes(output)))
    return im


def _apply_mask(im: Image.Image, mask: dict) -> Image.Image:
    if not isinstance(mask, dict):
        raise ValueError("mask must be a dict")
    allowed_keys = {"mode", "color", "tolerance", "feather", "erase_rects", "min_component_area", "fade_rows", "keep_largest_component"}
    extra = set(mask.keys()) - allowed_keys
    if extra:
        raise ValueError(f"mask contains unknown keys: {sorted(extra)}")
    mode = mask.get("mode")
    if mode is None:
        raise ValueError("mask mode required")
    rgba = _ensure_rgba(im)
    erased = mask.get("erase_rects", [])
    if not isinstance(erased, list) or len(erased) > 16:
        raise ValueError("erase_rects must contain up to 16 normalized rectangles")
    for rect in erased:
        _, bounds = _crop_im(rgba, rect)
        alpha = rgba.getchannel("A")
        alpha.paste(0, bounds)
        rgba.putalpha(alpha)
    if mode == "none":
        return _fade_rows(_keep_largest_component(_remove_small_components(rgba, mask.get("min_component_area", 0)),mask.get("keep_largest_component",False)), mask.get("fade_rows", [0, 0]))
    if mode != "edge_connected":
        raise ValueError(f"unknown mask mode: {mode}")
    color = mask.get("color")
    if not (isinstance(color, list) and len(color) == 3 and all(type(c) is int and 0 <= c <= 255 for c in color)):
        raise ValueError("mask color must be [r,g,b] 0..255 ints")
    tol = mask.get("tolerance", 0)
    if not (isinstance(tol, int) and not isinstance(tol, bool) and 0 <= tol <= 100):
        raise ValueError("tolerance must be int 0..100")
    feather = mask.get("feather", 0)
    if not (isinstance(feather, int) and not isinstance(feather, bool) and 0 <= feather <= 2):
        raise ValueError("feather must be int 0..2")
    w, h = rgba.size
    target_r, target_g, target_b = color

    def close(px) -> bool:
        return abs(px[0] - target_r) <= tol and abs(px[1] - target_g) <= tol and abs(px[2] - target_b) <= tol

    rgba.load()
    visited = bytearray(w * h)
    from collections import deque
    q = deque()
    for i in range(w):
        if close(rgba.getpixel((i, 0))):
            q.append((i, 0))
        if close(rgba.getpixel((i, h - 1))):
            q.append((i, h - 1))
    for j in range(h):
        if close(rgba.getpixel((0, j))):
            q.append((0, j))
        if close(rgba.getpixel((w - 1, j))):
            q.append((w - 1, j))
    dirs = [(1, 0), (-1, 0), (0, 1), (0, -1)]
    while q:
        x, y = q.popleft()
        if visited[y * w + x]:
            continue
        visited[y * w + x] = True
        px = rgba.getpixel((x, y))
        if not close(px):
            continue
        rgba.putpixel((x, y), (px[0], px[1], px[2], 0))
        for dx, dy in dirs:
            nx, ny = x + dx, y + dy
            if 0 <= nx < w and 0 <= ny < h and not visited[ny * w + nx]:
                q.append((nx, ny))
    if feather:
        alpha = rgba.split()[3]
        for _ in range(feather):
            alpha = alpha.filter(ImageFilter.ModeFilter(3))
        rgba.putalpha(alpha)
    return _fade_rows(_keep_largest_component(_remove_small_components(rgba, mask.get("min_component_area", 0)),mask.get("keep_largest_component",False)), mask.get("fade_rows", [0, 0]))


def _trim_alpha(im: Image.Image) -> tuple[Image.Image, tuple[int, int, int, int] | None]:
    alpha = im.split()[-1]
    bbox = alpha.getbbox()
    if bbox is None:
        return im, None
    l, t, r, b = bbox
    l = max(0, l - _TRIM_PAD)
    t = max(0, t - _TRIM_PAD)
    r = min(im.width, r + _TRIM_PAD)
    b = min(im.height, b + _TRIM_PAD)
    return im.crop((l, t, r, b)), (l, t, r, b)


def _opaque_bbox_alpha(im: Image.Image) -> list[int] | None:
    alpha = im.split()[-1]
    bbox = alpha.getbbox()
    if bbox is None:
        return None
    return list(bbox)


def _boundary_touch_alpha(im: Image.Image) -> bool:
    alpha = im.split()[-1]
    w, h = alpha.size
    for x in range(w):
        if alpha.getpixel((x, 0)) > 0 or alpha.getpixel((x, h - 1)) > 0:
            return True
    for y in range(h):
        if alpha.getpixel((0, y)) > 0 or alpha.getpixel((w - 1, y)) > 0:
            return True
    return False


def _deriv_id(asset_id: str, src_sha: str, params: dict, out_png_bytes: bytes) -> str:
    h = hashlib.sha256()
    h.update(asset_id.encode())
    h.update(src_sha.encode())
    h.update(json.dumps(params, sort_keys=True, separators=(",", ":")).encode())
    h.update(out_png_bytes)
    return h.hexdigest()[:32]


def _atomic_write_png(path: Path, png_bytes: bytes):
    tmp_name = f".tmp_{uuid.uuid4().hex}.png"
    tmp = path.with_name(tmp_name)
    with _LOCK:
        if path.is_symlink():
            raise ValueError("symlink not allowed for output")
        if path.exists():
            if path.read_bytes() != png_bytes:
                raise ValueError("immutable output collision")
            return
        tmp.write_bytes(png_bytes)
        tmp.replace(path)


def _atomic_write_json(path: Path, obj: dict):
    tmp_name = f".tmp_{uuid.uuid4().hex}.json"
    tmp = path.with_name(tmp_name)
    with _LOCK:
        tmp.write_text(json.dumps(obj, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)


def _update_manifest(root: Path, entry: dict):
    manifest_path = root / "derivatives" / "manifest.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    with _LOCK:
        manifest = []
        if manifest_path.exists():
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            except Exception as e:
                raise ValueError(f"manifest corrupt: {e}")
        manifest = [e for e in manifest if e.get("derivative_id") != entry["derivative_id"]]
        manifest.append(entry)
        _atomic_write_json(manifest_path, manifest)


def prepare_derivative(
    asset_root: Path,
    asset_id: str,
    *,
    crop: list[float] | None = None,
    mask: dict | None = None,
    kind: str = "character",
) -> dict:
    if kind not in VALID_KINDS:
        raise ValueError(f"unknown kind: {kind}, valid: {sorted(VALID_KINDS)}")
    asset_root = _checked_root(asset_root)
    if not isinstance(asset_id, str) or re.fullmatch(r"[A-Za-z0-9_-]{1,96}", asset_id) is None:
        raise ValueError("unsafe asset ID")
    asset, is_official = _find_asset_any(asset_root, asset_id)
    src_rel = asset["source_path"]
    src_path = _validate_safe_rel(asset_root, src_rel)
    src_sha = _sha256_file(src_path)
    if src_sha != asset.get("sha256"):
        raise ValueError("source hash mismatch")
    im = _read_image_safe(src_path)
    im = _ensure_rgba(im)
    crop_px = None
    processing_steps: list[str] = []
    if crop:
        im, crop_px = _crop_im(im, crop)
        processing_steps.append("crop")
    if mask:
        im = _apply_mask(im, mask)
        processing_steps.append("mask")
    boundary_flag = _boundary_touch_alpha(im)
    im, trim_box = _trim_alpha(im)
    processing_steps.append("trim")
    if im.split()[-1].getbbox() is None:
        raise ValueError("fully transparent output")
    buffer = io.BytesIO()
    im.save(buffer, format="PNG")
    out_png_bytes = buffer.getvalue()
    deriv_id = _deriv_id(asset_id, src_sha, {"crop": crop, "mask": mask, "kind": kind}, out_png_bytes)
    deriv_dir = _validate_safe_rel(asset_root, "derivatives/" + asset_id)
    deriv_dir.mkdir(parents=True, exist_ok=True)
    png_path = deriv_dir / f"{deriv_id}.png"
    json_path = deriv_dir / f"{deriv_id}.json"
    _atomic_write_png(png_path, out_png_bytes)
    actual_sha = _sha256_bytes(out_png_bytes)
    transparent_count = im.getchannel("A").histogram()[0]
    opaque_bbox = _opaque_bbox_alpha(im)
    entry = {
        "derivative_id": deriv_id,
        "source_package": asset["source_package"],
        "source_filename": asset["source_filename"],
        "source_path": asset["source_path"],
        "source_asset_id": asset_id,
        "source_sha256": src_sha,
        "canonical_id": asset.get("canonical_id"),
        "display_name": asset.get("display_name"),
        "source_id": asset.get("source_id"),
        "derivative_path": str((Path("derivatives") / asset_id / f"{deriv_id}.png").as_posix()),
        "sha256": actual_sha,
        "width": im.width,
        "height": im.height,
        "has_alpha": True,
        "transparent_pixel_count": transparent_count,
        "opaque_bbox": opaque_bbox,
        "crop": {"normalized": crop, "pixel": crop_px},
        "mask": mask,
        "trim": list(trim_box) if trim_box else None,
        "processing_steps": processing_steps,
        "kind": kind,
        "needs_review": True,
        "boundary_touch": boundary_flag,
        "rig_approved": False,
        "limitations": "single view, no fabricated mouth/eyes/hidden anatomy",
    }
    _atomic_write_json(json_path, entry)
    _update_manifest(asset_root, entry)
    return entry


def load_derivatives(asset_root: Path) -> list:
    manifest_path = Path(asset_root) / "derivatives" / "manifest.json"
    if not manifest_path.exists():
        return []
    with manifest_path.open("r", encoding="utf-8") as f:
        return json.load(f)


def resolve_artifact(asset_root: Path, artifact_id: str) -> Path:
    asset_root = _checked_root(asset_root)
    cat_path = asset_root / "catalog.json"
    if cat_path.exists():
        with cat_path.open("r", encoding="utf-8") as f:
            cat = json.load(f)
        for a in cat.get("assets", []):
            if a.get("asset_id") == artifact_id:
                p = _validate_safe_rel(asset_root, a["source_path"])
                if _sha256_file(p) != a.get("sha256"):
                    raise ValueError("source hash mismatch")
                return p
    custom_cat = _load_custom_catalog(asset_root)
    for a in custom_cat.get("assets", []):
        if a.get("asset_id") == artifact_id:
            p = _validate_safe_rel(asset_root, a["source_path"])
            if _sha256_file(p) != a.get("sha256"):
                raise ValueError("source hash mismatch")
            return p
    manifest = load_derivatives(asset_root)
    for entry in manifest:
        if entry.get("derivative_id") == artifact_id:
            p = _validate_safe_rel(asset_root, entry["derivative_path"])
            if _sha256_file(p) != entry.get("sha256"):
                raise ValueError("derivative hash mismatch")
            return p
    raise KeyError(f"artifact {artifact_id} not found")


def import_custom_source(asset_root: Path, source_path: Path, display_name: str) -> dict:
    asset_root = _checked_root(asset_root)
    if not isinstance(display_name, str) or not display_name.strip() or len(display_name) > 200:
        raise ValueError("display_name must be non-empty string up to 200 characters")
    if any(ord(c) < 32 or ord(c) == 127 for c in display_name):
        raise ValueError("display_name contains control characters")
    source_path = Path(source_path).absolute()
    if any(p.is_symlink() for p in (source_path, *source_path.parents)):
        raise ValueError("symlink not allowed")
    source_path = source_path.resolve()
    if source_path.stat().st_size > _MAX_FILE_BYTES:
        raise ValueError("file too large")
    with Image.open(source_path) as im:
        if im.format != "PNG":
            raise ValueError("only PNG accepted")
        if im.width * im.height > _MAX_PX:
            raise ValueError("image exceeds pixel cap")
        im.load()
        source_width, source_height = im.size
    src_bytes = source_path.read_bytes()
    sha = _sha256_bytes(src_bytes)
    short = sha[:12]
    custom_id = f"custom-{sha}"
    custom_src = _validate_safe_rel(asset_root, f"custom/sources/{sha}.png")
    custom_src.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write_png(custom_src, src_bytes)
    custom_cat_path = asset_root / "custom" / "catalog.json"
    if not isinstance(display_name, str):
        raise ValueError("display_name must be string")
    if any(ord(c) < 32 or ord(c) == 127 for c in display_name):
        raise ValueError("display_name contains control characters")
    display_name = display_name[:200].strip() or "Custom Asset"
    entry = {
        "schema_version": 1,
        "asset_id": custom_id,
        "canonical_id": f"Custom_{short}",
        "display_name": display_name,
        "source_package": "user-upload",
        "source_filename": source_path.name,
        "source_path": str((Path("custom") / "sources" / f"{sha}.png").as_posix()),
        "source_id": short,
        "section": "custom",
        "width": source_width,
        "height": source_height,
        "sha256": sha,
        "derivatives": [],
        "identity_status": "custom",
    }
    with _CUSTOM_LOCK:
        if custom_cat_path.exists():
            cat = json.loads(custom_cat_path.read_text(encoding="utf-8"))
        else:
            cat = {"schema_version": 1, "assets": []}
        cat["assets"] = [a for a in cat["assets"] if a.get("asset_id") != custom_id]
        cat["assets"].append(entry)
        _atomic_write_json(custom_cat_path, cat)
    return entry
