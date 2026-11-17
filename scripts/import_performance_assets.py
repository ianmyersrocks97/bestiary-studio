#!/usr/bin/env python3
"""Register reviewed transparent Bestiary cutouts and downloaded scene art.

Requires Pillow. Character PNGs are preserved exactly as generated and
visually checked. Downloaded background boards are cropped to scene panels.
These cutouts do not claim to be approved layered animation rigs.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import uuid
from pathlib import Path

from PIL import Image


ROOT_DEFAULT = Path(__file__).resolve().parents[1]
DOWNLOADS_DEFAULT = Path.home() / "Downloads"

# id, canonical name, sheet id, filename, expressions in left-to-right order.
CAST = [
    ("37341642-7467-515a-8395-aa5db12dbf0f", "Chancellor Spreadsheet", "P-068", "P-068-Chancellor-Spreadsheet.png", ["neutral", "smug", "anger", "surprise", "calculating", "triumphant"]),
    ("98ebcc71-2163-5fc0-878f-1d33cfa74074", "Budget Banshee", "P-071", "P-071-Budget-Banshee.png", ["neutral", "smug", "anger", "surprise", "wailing", "scheming"]),
    ("5901db5d-f1a4-5477-a0cf-ff6850389884", "Crypto Christ", "P-073", "P-073-Crypto-Christ.png", ["neutral", "smug", "anger", "surprise", "laugh", "zealous"]),
    ("d7481656-4fbc-5a08-8e51-e46be83bc145", "NFT Necromancer", "P-074", "P-074-NFT-Necromancer.png", ["neutral", "smug", "anger", "surprise", "cackling", "skeptical"]),
    ("0cb20a53-e6be-521e-b2b7-9609d30cc54f", "Subscription Vampire", "P-075", "P-075-Subscription-Vampire.png", ["neutral", "smug", "anger", "surprise", "hungry", "delighted"]),
    ("2e338c80-dc80-5a0b-af52-44322324a870", "Venture Vulture", "P-076", "P-076-Venture-Vulture.png", ["neutral", "smug", "anger", "surprise", "laugh", "scheming"]),
    ("0e0b82f8-8415-5e87-ad21-5e13f2cccd43", "Prompt Emperor", "P-079", "P-079-Prompt-Emperor.png", ["neutral", "smug", "anger", "surprise", "laugh", "scheming"]),
    ("da33081b-34aa-574c-a776-ac98d277a5a9", "Market Capture", "P-080", "P-080-Market-Capture.png", ["neutral", "smug", "anger", "surprise", "laugh", "scheming"]),
]

PAPER_KEY = (214, 207, 190)

def connected_paper_to_alpha(image: Image.Image) -> Image.Image:
    """Make only exterior, paper-colored pixels transparent."""
    rgba = image.convert("RGBA")
    pixels = rgba.load()
    width, height = rgba.size
    seen = bytearray(width * height)
    stack: list[tuple[int, int]] = []

    def is_paper(x: int, y: int) -> bool:
        r, g, b, _ = pixels[x, y]
        # Warm low-saturation board paper, excluding near-white character fills.
        return r > 205 and g > 197 and 176 < b < 240 and 12 < r - b < 50 and 10 < g - b < 48 and r - g < 42

    for x in range(width):
        stack.append((x, 0))
        stack.append((x, height - 1))
    for y in range(1, height - 1):
        stack.append((0, y))
        stack.append((width - 1, y))

    while stack:
        x, y = stack.pop()
        index = y * width + x
        if seen[index] or not is_paper(x, y):
            continue
        seen[index] = 1
        pixels[x, y] = (0, 0, 0, 0)
        if x:
            stack.append((x - 1, y))
        if x + 1 < width:
            stack.append((x + 1, y))
        if y:
            stack.append((x, y - 1))
        if y + 1 < height:
            stack.append((x, y + 1))

    return rgba


def trim_alpha(image: Image.Image, padding: int = 8) -> Image.Image:
    alpha = image.getchannel("A")
    box = alpha.getbbox()
    if not box:
        raise ValueError("crop contained no artwork after paper removal")
    left, top, right, bottom = box
    return image.crop((max(0, left - padding), max(0, top - padding), min(image.width, right + padding), min(image.height, bottom + padding)))


def save_texture(image: Image.Image, destination: Path, source_id: str) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    image.save(destination, "PNG", optimize=True)
    guid = uuid.uuid5(uuid.NAMESPACE_URL, f"bestiary-performance:{source_id}:{destination.relative_to(destination.parents[3]).as_posix()}").hex
    # Minimal valid TextureImporter meta; Unity can reserialize it on import.
    destination.with_suffix(destination.suffix + ".meta").write_text(
        "fileFormatVersion: 2\n"
        f"guid: {guid}\n"
        "TextureImporter:\n"
        "  internalIDToNameTable: []\n"
        "  externalObjects: {}\n"
        "  serializedVersion: 13\n"
        "  mipmaps:\n"
        "    mipMapMode: 0\n"
        "    enableMipMap: 1\n"
        "    sRGBTexture: 1\n"
        "    linearTexture: 0\n"
        "    fadeOut: 0\n"
        "    borderMipMap: 0\n"
        "    mipMapsPreserveCoverage: 0\n"
        "    alphaTestReferenceValue: 0.5\n"
        "    mipMapFadeDistanceStart: 1\n"
        "    mipMapFadeDistanceEnd: 3\n"
        "  isReadable: 1\n"
        "  streamingMipmaps: 0\n"
        "  textureSettings:\n"
        "    serializedVersion: 2\n"
        "    filterMode: 1\n"
        "    aniso: 1\n"
        "    mipBias: 0\n"
        "    wrapU: 0\n"
        "    wrapV: 0\n"
        "    wrapW: 0\n"
        "  maxTextureSize: 2048\n"
        "  textureType: 0\n"
        "  textureShape: 1\n"
        "  alphaIsTransparency: 1\n"
        "  userData: \n"
        "  assetBundleName: \n"
        "  assetBundleVariant: \n",
        encoding="utf-8",
    )


def extensionless(path: Path, resources_root: Path) -> str:
    return path.relative_to(resources_root).with_suffix("").as_posix()


def add_rehearsal_line(name: str, line: str) -> dict[str, str]:
    return {"text": line, "source": "Temporary generic rehearsal line; shared across cast, not character canon."}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT_DEFAULT)
    parser.add_argument("--downloads", type=Path, default=DOWNLOADS_DEFAULT)
    args = parser.parse_args()
    root = args.root.resolve()
    reference = root / "reference" / "sheets"
    cutout_provenance_path = root / "production" / "cutout-provenance.json"
    cutout_provenance = json.loads(cutout_provenance_path.read_text(encoding="utf-8"))
    cutouts_by_id = {item["id"]: item for item in cutout_provenance["assets"]}
    resources_root = root / "UnityProject" / "Assets" / "Resources"
    char_out = resources_root / "Performances" / "Characters"
    scene_out = resources_root / "Performances" / "Scenes"
    char_out.mkdir(parents=True, exist_ok=True)
    scene_out.mkdir(parents=True, exist_ok=True)
    for stale_body in char_out.glob("p*-body.png"):
        stale_body.unlink()
        stale_meta = stale_body.with_suffix(stale_body.suffix + ".meta")
        if stale_meta.exists():
            stale_meta.unlink()
    for stale_expression in char_out.glob("p*-*.png"):
        if stale_expression.name.endswith("-body.png"):
            continue
        stale_expression.unlink()
        stale_meta = stale_expression.with_suffix(stale_expression.suffix + ".meta")
        if stale_meta.exists():
            stale_meta.unlink()

    # Register the separately generated and inspected v1 cutouts without
    # modifying them. Legacy crop assets are deliberately not referenced.
    characters = []
    for char_id, name, sheet_id, filename, emotion_labels in CAST:
        source_path = reference / filename
        if not source_path.is_file():
            raise FileNotFoundError(source_path)
        asset_stem = sheet_id.lower().replace("-", "")
        cutout_meta = cutouts_by_id.get(asset_stem)
        if not cutout_meta:
            raise KeyError(f"Missing clean-cutout provenance for {sheet_id}")
        cutout_path = resources_root / "Performances" / "Cutouts" / "v1" / f"{asset_stem}.png"
        if not cutout_path.is_file():
            raise FileNotFoundError(f"Expected reviewed transparent cutout: {cutout_path}")
        cutout = Image.open(cutout_path).convert("RGBA")
        if cutout.getchannel("A").getextrema()[0] == 255:
            raise ValueError(f"Cutout has no transparent pixels: {cutout_path}")

        character = {
            "character_id": char_id,
            "name": name,
            "source_sheet_id": sheet_id,
            "source_expression_labels": emotion_labels,
            "source_sheet": f"reference/sheets/{filename}",
            "source_provenance": f"Original {sheet_id} character production sheet; imported from local Bestiary-Studio/reference/sheets/{filename}.",
            "asset_status": "source_preview_only",
            "approved_rig": False,
            "body_resource": extensionless(cutout_path, resources_root),
            "expressions": [],
            "clean_cutout": {
                "resource": extensionless(cutout_path, resources_root),
                "version": "v1",
                "width": cutout.width,
                "height": cutout.height,
                "alpha_transparency_verified": True,
                "operation": cutout_provenance["operation"],
                "tool": cutout_provenance["tool"],
                "source_sheet": f"reference/sheets/{filename}",
                "source_output": cutout_meta["source_output"],
                "prompt": cutout_meta["prompt"],
                "provenance_file": "production/cutout-provenance.json",
            },
            "quotes": [],
            "rehearsal_lines": [],
        }
        characters.append(character)

    # Lines are intentionally authored originals for local call-flow rehearsal.
    # They are separate from sourced canon quotes; no historic quotes were found.
    shared_rehearsal = [
        "Bright blue bubbles burst beside the crooked clock.",
        "Six slippery silver snakes shuffled through the quiet square.",
        "Please pack five purple boxes with fresh velvet ribbons.",
        "Quick, joyful zebras zigzag past the buzzing fountain.",
    ]
    for character in characters:
        character["rehearsal_lines"] = [add_rehearsal_line(character["name"], line) for line in shared_rehearsal]

    # Two downloaded background boards are cropped to individual panels with
    # their identifying labels excluded. A third full landscape image is also
    # imported. All source locations are retained for provenance.
    alien_board = args.downloads / "Agent Image - A 916 vertical reference board titled ALIEN HOMEWORLD BIOMES in bold white sans-serif.png"
    classroom = args.downloads / "Agent Image - A bright surreal classroom interior_ walls painted in bold vertical stripes of red_ ye.png"
    if alien_board.is_file():
        board = Image.open(alien_board).convert("RGB")
        # Column 4 (Metal), row 2 (city skyline), landscape portion only.
        metal = board.crop((812, 871, 1058, 1354))
        # Column 2 (Frost), row 3 (ice landscape), excluding its printed label.
        frost = board.crop((279, 1524, 527, 2009))
        for scene_id, title, crop in [
            ("metal-skyline", "Metal Skyline", metal),
            ("frost-biome", "Frost Biome", frost),
        ]:
            out = scene_out / f"{scene_id}.png"
            save_texture(crop, out, scene_id)
            characters_source = {
                "id": scene_id,
                "scene_id": scene_id,
                "name": title,
                "description": ("Iron towers and curved bridges rise above a silver city."
                                if scene_id == "metal-skyline"
                                else "Jagged blue ice spires catch the green light of an aurora."),
                "resource": extensionless(out, resources_root),
                "source": f"Downloaded image board: {alien_board}; cropped panel {title} from the Alien Homeworld Biomes board.",
            }
            if "scenes" not in locals():
                scenes = []
            scenes.append(characters_source)
    else:
        scenes = []
    if classroom.is_file():
        target = scene_out / "classroom.png"
        shutil.copy2(classroom, target)
        guid = uuid.uuid5(uuid.NAMESPACE_URL, f"bestiary-performance:classroom:{target.name}").hex
        target.with_suffix(".png.meta").write_text(
            "fileFormatVersion: 2\n"
            f"guid: {guid}\n"
            "TextureImporter:\n  internalIDToNameTable: []\n  externalObjects: {}\n"
            "  serializedVersion: 13\n  mipmaps:\n    enableMipMap: 1\n    sRGBTexture: 1\n"
            "  isReadable: 1\n  textureSettings:\n    serializedVersion: 2\n    filterMode: 1\n"
            "    wrapU: 0\n    wrapV: 0\n  maxTextureSize: 2048\n  textureType: 0\n"
            "  alphaIsTransparency: 0\n  userData: \n  assetBundleName: \n  assetBundleVariant: \n",
            encoding="utf-8",
        )
        if "scenes" not in locals():
            scenes = []
        scenes.append({
            "id": "classroom",
            "scene_id": "classroom",
            "name": "Striped Classroom",
            "description": "Bright striped walls surround a chalkboard and wooden desks.",
            "resource": extensionless(target, resources_root),
            "source": f"Downloaded landscape image: {classroom}; copied whole with no content edits.",
        })

    manifest = {
        "schema_version": 1,
        "package_type": "performance_catalog",
        "source_notes": [
            "Character bodies use reviewed v1 transparent cutouts from the unchanged production sheets. Per-character cutout prompts and generation provenance are preserved in clean_cutout and production/cutout-provenance.json.",
            "Clean-cutout canvas registration differs from legacy sheet crops, so legacy expression and mouth resources are disabled.",
            "No canonical character quotations were present in the public package, design PDF, or targeted public studio cast materials. quotes arrays are empty; rehearsal_lines are original and explicitly labeled.",
            "Scene art is copied/cropped from local Downloads and is not character-specific canon.",
        ],
        "characters": characters,
        "scenes": scenes,
    }
    manifest_path = root / "packages" / "performance.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (resources_root / "Performances" / "catalog.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Imported {len(characters)} characters, {sum(len(c['expressions']) for c in characters)} expression panels, and {len(scenes)} scenes")
    print(f"Catalog: {manifest_path}")


if __name__ == "__main__":
    main()
