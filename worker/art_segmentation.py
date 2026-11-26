"""Deterministic, reviewable sprite-sheet region detection."""
from __future__ import annotations

from collections import Counter
from pathlib import Path
import re
from typing import Any

from PIL import Image, ImageChops

try:  # worker is used both as a package and as the test/app source directory.
    from . import art_derivatives as _art
except ImportError:
    import art_derivatives as _art

_FOREGROUND_RUN = re.compile(b"\xff+")


def _finite_number(value: Any, name: str, low: float, high: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite number")
    value = float(value)
    if value != value or value in (float("inf"), float("-inf")) or not low <= value <= high:
        raise ValueError(f"{name} must be finite and between {low:g} and {high:g}")
    return value


def _integer(value: Any, name: str, low: int, high: int) -> int:
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{name} must be an integer from {low} to {high}")
    return value


def _validate_grid(grid: Any) -> tuple[int, int] | None:
    if grid is None:
        return None
    if not isinstance(grid, dict) or set(grid) != {"columns", "rows"}:
        raise ValueError("grid must contain exactly columns and rows")
    columns = _integer(grid["columns"], "grid columns", 1, 16)
    rows = _integer(grid["rows"], "grid rows", 1, 16)
    if columns * rows > 128:
        raise ValueError("grid may contain at most 128 cells")
    return columns, rows


def _edge_background(im: Image.Image) -> tuple[int, int, int]:
    rgb = im.convert("RGB")
    w, h = rgb.size
    # Sampling every few pixels bounds work while preserving common flat gutters.
    stride = max(1, (2 * w + 2 * h) // 4096)
    px = rgb.load()
    samples = []
    samples.extend(px[x, 0] for x in range(0, w, stride))
    if h > 1:
        samples.extend(px[x, h - 1] for x in range(0, w, stride))
    samples.extend(px[0, y] for y in range(1, h - 1, stride))
    if w > 1:
        samples.extend(px[w - 1, y] for y in range(1, h - 1, stride))
    # Modal edge color is more robust than the mean when sprites touch an edge.
    counts = Counter(samples)
    return min(counts, key=lambda color: (-counts[color], color))


def _foreground_mask(im: Image.Image, background: tuple[int, int, int] | None, tolerance: int) -> tuple[Image.Image, tuple[int, int, int] | None, str]:
    if "A" in im.getbands() and im.getchannel("A").getextrema() != (255, 255):
        alpha = im.getchannel("A")
        mask = alpha.point(lambda a: 255 if a else 0)
        return mask, background, "alpha"
    bg = background if background is not None else _edge_background(im)
    rgb = im.convert("RGB")
    channels = ImageChops.difference(rgb, Image.new("RGB", im.size, bg)).split()
    masks = [channel.point(lambda v: 255 if v > tolerance else 0) for channel in channels]
    mask = ImageChops.lighter(ImageChops.lighter(masks[0], masks[1]), masks[2])
    return mask, bg, "edge_color"


def _remove_long_rules(im: Image.Image, mask: Image.Image) -> Image.Image:
    """Remove long, dark horizontal/vertical strokes from the analysis mask."""
    w, h = im.size
    dark = im.convert("RGB").convert("L").point(lambda value: 255 if value < 85 else 0)
    erase = Image.new("L", im.size, 0)

    def collect(oriented: Image.Image, horizontal: bool) -> None:
        ow, oh = oriented.size
        data = oriented.tobytes()
        minimum = max(40, int(0.14 * ow))
        spans: list[tuple[int, int, int]] = []
        for y in range(oh):
            row = data[y * ow:(y + 1) * ow]
            for match in _FOREGROUND_RUN.finditer(row):
                left, right = match.span()
                if right - left >= minimum:
                    spans.append((y, left, right))
        # Expand line runs over a few adjacent rows to handle anti-aliased and
        # multi-pixel panel strokes. Only detected dark rule pixels are erased.
        for y, left, right in spans:
            if horizontal:
                erase.paste(255, (max(0, left - 1), max(0, y - 2), min(w, right + 1), min(h, y + 3)))
            else:
                # Rotating counter-clockwise maps oriented x to original y.
                erase.paste(255, (max(0, w - y - 3), max(0, left - 1), min(w, w - y + 2), min(h, right + 1)))

    collect(dark, True)
    collect(dark.transpose(Image.Transpose.ROTATE_90), False)
    return ImageChops.multiply(mask, ImageChops.invert(erase))


def _components(mask: Image.Image, max_runs: int = 250_000) -> list[dict[str, Any]]:
    """Find 4-connected regions by joining overlapping horizontal runs."""
    w, h = mask.size
    raw = mask.tobytes()
    parent: list[int] = []
    rank: list[int] = []
    runs: list[tuple[int, int, int, int]] = []  # y, left, right-exclusive, label

    def make() -> int:
        n = len(parent); parent.append(n); rank.append(0); return n

    def find(a: int) -> int:
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def union(a: int, b: int) -> None:
        a, b = find(a), find(b)
        if a == b: return
        if rank[a] < rank[b]: a, b = b, a
        parent[b] = a
        if rank[a] == rank[b]: rank[a] += 1

    previous: list[tuple[int, int, int]] = []
    for y in range(h):
        row = raw[y * w:(y + 1) * w]
        current: list[tuple[int, int, int]] = []
        for match in _FOREGROUND_RUN.finditer(row):
            left, right = match.span()
            label = make()
            if len(runs) >= max_runs:
                raise ValueError("foreground is too fragmented for safe segmentation; use grid fallback")
            for pl, pr, pid in previous:
                if pr <= left: continue
                if pl >= right: break
                union(label, pid)
            current.append((left, right, label))
            runs.append((y, left, right, label))
        previous = current

    stats: dict[int, list[int]] = {}
    for y, left, right, label in runs:
        root = find(label)
        if root not in stats:
            stats[root] = [left, y, right, y + 1, 0, 0]
        s = stats[root]
        s[0] = min(s[0], left); s[1] = min(s[1], y)
        s[2] = max(s[2], right); s[3] = max(s[3], y + 1)
        s[4] += right - left
        if left == 0 or right == w or y == 0 or y == h - 1: s[5] = 1
    return [{"pixel": s[:4], "area": s[4], "boundary_touch": bool(s[5])} for s in stats.values()]


def _merge_nearby(parts: list[dict[str, Any]], padding: int, image_size: tuple[int, int]) -> list[dict[str, Any]]:
    # Let smaller detached details join a nearby larger piece, while keeping
    # similarly sized neighboring sprites separate. Process large pieces first
    # so groups cannot grow by chaining across a dense sheet.
    gap = 12
    image_w, image_h = image_size
    groups: list[dict[str, Any]] = []
    for part in sorted(parts, key=lambda p: (-p["area"], p["pixel"][1], p["pixel"][0])):
        a = part["pixel"]
        part_w, part_h = a[2] - a[0], a[3] - a[1]
        elongated = max(part_w / max(1, part_h), part_h / max(1, part_w)) > 5
        matches = []
        if elongated:
            groups.append({"pixel": list(a), "area": part["area"], "boundary_touch": part["boundary_touch"], "_mergeable": False})
            continue
        for index, group in enumerate(groups):
            if not group.get("_mergeable", True):
                continue
            b = group["pixel"]
            group_w, group_h = b[2] - b[0], b[3] - b[1]
            if max(group_w / max(1, group_h), group_h / max(1, group_w)) > 5:
                continue
            union_bounds = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]
            if (union_bounds[2] - union_bounds[0] >= 0.55 * image_w
                    or union_bounds[3] - union_bounds[1] >= 0.60 * image_h):
                continue
            dx = max(0, b[0] - a[2], a[0] - b[2])
            dy = max(0, b[1] - a[3], a[1] - b[3])
            overlap_w = min(a[2], b[2]) - max(a[0], b[0])
            overlap_h = min(a[3], b[3]) - max(a[1], b[1])
            nested = ((a[0] <= b[0] and a[1] <= b[1] and a[2] >= b[2] and a[3] >= b[3])
                      or (b[0] <= a[0] and b[1] <= a[1] and b[2] >= a[2] and b[3] >= a[3]))
            if overlap_w > 0 and overlap_h > 0 and not nested:
                continue
            if dx <= gap and dy <= gap and (dx == 0 or dy == 0 or dx + dy <= gap) and part["area"] <= group["area"] * 0.4:
                matches.append((dx + dy, index))
        if matches:
            _, index = min(matches)
            group = groups[index]
            b = group["pixel"]
            group["pixel"] = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]
            group["area"] += part["area"]
            group["boundary_touch"] = group["boundary_touch"] or part["boundary_touch"]
        else:
            groups.append({"pixel": list(a), "area": part["area"], "boundary_touch": part["boundary_touch"], "_mergeable": True})
    return groups


def segment_sheet(root: Path, asset_id: str, *, background=None, tolerance=35,
                  min_area=120, padding=8, max_regions=48, grid=None) -> dict:
    """Return deterministic sprite region suggestions from a registered PNG."""
    if not isinstance(asset_id, str) or re.fullmatch(r"[A-Za-z0-9_-]{1,96}", asset_id) is None:
        raise ValueError("unsafe asset ID")
    tolerance = int(_finite_number(tolerance, "tolerance", 0, 255))
    min_area = _integer(min_area, "min_area", 0, 40_000_000)
    padding = _integer(padding, "padding", 0, 4096)
    max_regions = _integer(max_regions, "max_regions", 1, 128)
    grid_spec = _validate_grid(grid)
    if background is not None:
        if not isinstance(background, (list, tuple)) or len(background) != 3:
            raise ValueError("background must be [r,g,b]")
        background = tuple(_integer(c, "background channel", 0, 255) for c in background)

    root = _art._checked_root(Path(root))
    asset, _ = _art._find_asset_any(root, asset_id)
    source = _art._validate_safe_rel(root, asset["source_path"])
    source_sha = _art._sha256_file(source)
    if source_sha != asset.get("sha256"):
        raise ValueError("source hash mismatch")
    im = _art._read_image_safe(source)
    w, h = im.size
    mask, bg, mode = _foreground_mask(im, background, tolerance)
    warnings: list[str] = []

    if grid_spec:
        columns, rows = grid_spec
        if w // columns < 2 or h // rows < 2:
            raise ValueError("grid cells must be at least 2 pixels wide and high")
        regions = []
        for row in range(rows):
            for col in range(columns):
                l, t = col * w // columns, row * h // rows
                r, b = (col + 1) * w // columns, (row + 1) * h // rows
                cell = mask.crop((l, t, r, b))
                regions.append({"pixel": [l, t, r, b], "area": cell.histogram()[255],
                                "boundary_touch": bool((l == 0 or t == 0 or r == w or b == h) and cell.getbbox())})
        mode = "grid"
    else:
        components = _components(mask)
        regions = [c for c in components if c["area"] >= min_area]
        # Dense panel sheets contain many text fragments and joined border
        # strokes. Remove long dark rules only from the analysis mask and retry.
        if mode == "edge_color" and len(regions) > max_regions:
            ruled_mask = _remove_long_rules(im, mask)
            ruled_components = _components(ruled_mask)
            ruled_regions = [c for c in ruled_components if c["area"] >= min_area]
            if len(ruled_regions) > 1:
                regions = ruled_regions
                warnings.append("long dark rules removed from analysis to separate dense sheet panels")
        if len(regions) < len(components):
            warnings.append("small components excluded; review omitted marks and labels")
        regions = _merge_nearby(regions, padding, (w, h))
        if not regions:
            warnings.append("no regions met min_area")
        elif len(regions) == 1:
            l, t, r, b = regions[0]["pixel"]
            if (r - l) * (b - t) >= 0.45 * w * h:
                warnings.append("one connected region spans most of the sheet; text, borders, or grid lines may be joined")
    if len(regions) > max_regions:
        warnings.append(f"region count capped at {max_regions}; remaining regions omitted")
        regions.sort(key=lambda p: (-p["area"], p["pixel"][1], p["pixel"][0]))
        regions = regions[:max_regions]
    regions.sort(key=lambda p: (p["pixel"][1], p["pixel"][0], p["pixel"][3], p["pixel"][2]))

    candidates = []
    for index, region in enumerate(regions, 1):
        l, t, r, b = region["pixel"]
        crop_l, crop_t = max(0, l - padding), max(0, t - padding)
        crop_r, crop_b = min(w, r + padding), min(h, b + padding)
        crop = [round(crop_l / w, 8), round(crop_t / h, 8),
                round((crop_r - crop_l) / w, 8), round((crop_b - crop_t) / h, 8)]
        candidates.append({"candidate_id": f"{asset_id}-region-{index:02d}", "label": f"Region {index:02d}",
                           "crop": crop, "pixel": region["pixel"], "area": region["area"],
                           "boundary_touch": region["boundary_touch"]})
    return {"asset_id": asset_id, "source_sha256": source_sha, "image_width": w, "image_height": h,
            "background": list(bg) if bg is not None else None, "mode": mode, "candidates": candidates,
            "limitations": ["regions are visual suggestions; review each crop", "disconnected marks may be grouped by proximity"],
            "warnings": warnings}
