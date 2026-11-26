import hashlib
import json
import math
from pathlib import Path
import sys

import pytest
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from art_segmentation import segment_sheet


def _register(root: Path, image: Image.Image, asset_id="sheet_01") -> tuple[Path, bytes]:
    source = root / "sheets" / "sprite.png"
    source.parent.mkdir(parents=True)
    image.save(source, format="PNG")
    source_bytes = source.read_bytes()
    sha = hashlib.sha256(source_bytes).hexdigest()
    (root / "catalog.json").write_text(json.dumps({"schema_version": 1, "assets": [{
        "asset_id": asset_id, "source_path": "sheets/sprite.png", "sha256": sha,
    }]}), encoding="utf-8")
    return source, source_bytes


def test_alpha_sheet_groups_detached_parts_is_deterministic_and_preserves_source(tmp_path):
    im = Image.new("RGBA", (100, 60), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)
    draw.rectangle((8, 8, 19, 28), fill=(240, 40, 30, 255))
    draw.rectangle((24, 11, 31, 21), fill=(240, 40, 30, 255))  # detached hand / fragment
    draw.rectangle((65, 35, 84, 52), fill=(30, 80, 230, 255))
    source, before = _register(tmp_path, im)

    first = segment_sheet(tmp_path, "sheet_01", min_area=20, padding=4)
    second = segment_sheet(tmp_path, "sheet_01", min_area=20, padding=4)

    assert first == second
    assert first["mode"] == "alpha"
    assert first["background"] is None
    assert len(first["candidates"]) == 2
    assert first["candidates"][0]["pixel"] == [8, 8, 32, 29]
    assert first["candidates"][0]["area"] == 12 * 21 + 8 * 11
    assert first["candidates"][1]["pixel"] == [65, 35, 85, 53]
    crop = first["candidates"][0]["crop"]
    assert crop == [0.04, 0.06666667, 0.32, 0.48333333]
    assert all(0 <= x <= 1 and 0 <= y <= 1 and x + cw <= 1.00000001 and y + ch <= 1.00000001
               for x, y, cw, ch in (item["crop"] for item in first["candidates"]))
    x, y, cw, ch = crop
    # Reconstruct with floor/ceil like normalized crop consumers do; allow a
    # one-pixel rounding tolerance while confirming the padded bounds enclose it.
    assert math.floor(x * 100) <= 4 and math.floor(y * 60) <= 4
    assert math.ceil((x + cw) * 100) >= 36 and math.ceil((y + ch) * 60) >= 33
    assert source.read_bytes() == before


def test_opaque_sheet_estimates_edge_background_and_finds_sprites(tmp_path):
    im = Image.new("RGB", (80, 50), (245, 240, 230))
    draw = ImageDraw.Draw(im)
    draw.rectangle((10, 12, 24, 30), fill=(20, 30, 40))
    draw.rectangle((51, 8, 69, 37), fill=(180, 45, 60))
    _register(tmp_path, im)

    result = segment_sheet(tmp_path, "sheet_01", tolerance=10, min_area=10)
    assert result["background"] == [245, 240, 230]
    assert result["mode"] == "edge_color"
    assert [item["pixel"] for item in result["candidates"]] == [[51, 8, 70, 38], [10, 12, 25, 31]]


def test_fully_opaque_rgba_uses_color_detection(tmp_path):
    im = Image.new("RGBA", (40, 24), (250, 245, 230, 255))
    ImageDraw.Draw(im).rectangle((8, 6, 18, 17), fill=(30, 40, 50, 255))
    _register(tmp_path, im)
    result = segment_sheet(tmp_path, "sheet_01", min_area=5)
    assert result["mode"] == "edge_color"
    assert result["background"] == [250, 245, 230]
    assert len(result["candidates"]) == 1
    x, y, cw, ch = result["candidates"][0]["crop"]
    l, t, r, b = result["candidates"][0]["pixel"]
    assert l / 40 - 0.2 <= x <= l / 40
    assert t / 24 - 1 / 3 <= y <= t / 24
    assert x + cw >= r / 40 and y + ch >= b / 24


def test_long_panel_rules_are_removed_for_segmentation_only(tmp_path):
    im = Image.new("RGB", (160, 90), (250, 250, 250))
    draw = ImageDraw.Draw(im)
    draw.rectangle((8, 8, 151, 81), outline=(20, 20, 20), width=3)
    draw.line((80, 8, 80, 81), fill=(20, 20, 20), width=3)
    draw.rectangle((23, 25, 54, 62), fill=(210, 40, 35))
    draw.rectangle((104, 25, 135, 62), fill=(30, 90, 210))
    source, before = _register(tmp_path, im)

    result = segment_sheet(tmp_path, "sheet_01", min_area=30, tolerance=15, max_regions=2)

    assert "long dark rules removed from analysis to separate dense sheet panels" in result["warnings"]
    assert len(result["candidates"]) == 2
    assert [c["pixel"] for c in result["candidates"]] == [[23, 25, 55, 63], [104, 25, 136, 63]]
    assert source.read_bytes() == before


def test_grid_fallback_cells_bounds_and_validation(tmp_path):
    _register(tmp_path, Image.new("RGBA", (16, 12), (1, 2, 3, 0)))
    result = segment_sheet(tmp_path, "sheet_01", grid={"columns": 4, "rows": 2})
    assert result["mode"] == "grid"
    assert len(result["candidates"]) == 8
    assert result["candidates"][0]["pixel"] == [0, 0, 4, 6]
    assert result["candidates"][-1]["pixel"] == [12, 6, 16, 12]
    for grid in ({"columns": True, "rows": 2}, {"columns": 16, "rows": 9}, {"columns": 2}, {"columns": 9, "rows": 1}):
        with pytest.raises(ValueError):
            segment_sheet(tmp_path, "sheet_01", grid=grid)


@pytest.mark.parametrize("kwargs", [
    {"tolerance": float("nan")}, {"min_area": True}, {"padding": -1},
    {"max_regions": 0}, {"background": [0, 1, 256]}, {"unknown": 1},
])
def test_rejects_invalid_options(tmp_path, kwargs):
    _register(tmp_path, Image.new("RGB", (10, 10), (255, 255, 255)))
    with pytest.raises((ValueError, TypeError)):
        segment_sheet(tmp_path, "sheet_01", **kwargs)


def test_rejects_catalog_hash_mismatch(tmp_path):
    source, _ = _register(tmp_path, Image.new("RGBA", (8, 8), (0, 0, 0, 0)))
    source.write_bytes(b"changed")
    with pytest.raises(ValueError, match="source hash mismatch"):
        segment_sheet(tmp_path, "sheet_01")
