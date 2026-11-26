# Asset Derivatives System

## Overview

The asset derivatives system produces immutable, review-ready derivative assets from canonical source images. All derivatives preserve original source pixels with transparent alpha, never redrawing or inventing imagery.

## Public API

### `prepare_derivative(root, asset_id, *, crop=None, mask=None, kind='character')`

Creates a derivative asset from a registered source.

**Parameters:**
- `root` (Path): Catalog root directory containing `catalog.json` and `assets/`
- `asset_id` (str): Registered asset identifier from catalog
- `crop` (list[float] | None): Normalized crop `[x, y, w, h]` in 0..1 range, top-left origin. Min 2px output.
- `mask` (dict | None): Edge-connected background removal:
  - `mode`: `"edge_connected"` or `"none"`
  - `color`: `[r, g, b]` target color (0..255 ints)
  - `tolerance`: 0..100 int
  - `feather`: 0..2 int (alpha-only feathering)
  - `erase_rects`: optional list of up to 16 normalized top-left rectangles, used to exclude printed label regions by changing alpha only
  - `min_component_area`: optional 0..4096 pixel threshold for removing disconnected mask debris; defaults to zero so small props are retained
  - `fade_rows`: optional `[top,bottom]` pixel counts for alpha-only transitions between flattened scene paintings; their sum must be smaller than the cropped image height. RGB remains unchanged.
- `kind` (str): One of `character`, `item`, `environment`, `effect`, `ui`

**Returns:** Derivative metadata dict with fields:
- `derivative_id`: Deterministic SHA256 prefix (32 chars) from asset_id, source_sha, params, output PNG bytes
- `source_package`, `source_filename`, `source_path`, `source_asset_id`, `source_sha256`
- `canonical_id`, `display_name`, `source_id`
- `derivative_path`: POSIX path relative to root (`derivatives/{asset_id}/{deriv_id}.png`)
- `sha256`: SHA256 of saved PNG file bytes
- `width`, `height`: Final dimensions
- `has_alpha`: Always `true`
- `transparent_pixel_count`: Count of alpha==0 pixels
- `opaque_bbox`: `[l, t, r, b]` of non-transparent pixels in the saved derivative canvas
- `crop`: `{normalized: [...], pixel: [l, t, r, b]}`
- `mask`: Echo of input mask params
- `trim`: `[l, t, r, b]` within the cropped source canvas, with up to 8px padding, or `null`
- `processing_steps`: Ordered list e.g. `["crop", "mask", "trim"]`
- `kind`: Echo of input kind
- `needs_review`: Always `true` (candidate, no auto rig)
- `boundary_touch`: `true` if opaque pixels touch the source crop boundary before trimming
- `rig_approved`: Always `false`
- `limitations`: `"single view, no fabricated mouth/eyes/hidden anatomy"`

**Guarantees:**
- Deterministic & idempotent: same inputs → same `derivative_id` and byte-identical PNG
- Source never mutated; rehashed on every call
- Atomic write: UUID-named temp files + `RLock`, replaced only on success
- Reuse existing derivative only if saved PNG hash matches computed hash
- Manifest error raises (never silently resets)

### `load_derivatives(root)`

Returns list of all derivative manifest entries.

### `resolve_artifact(root, id)`

Resolves an artifact ID (source `asset_id` or derivative `derivative_id`) to its absolute file path. Only searches registered catalogs and manifest — never scans arbitrary PNG folders. Verifies stored SHA256 matches file.

### `import_custom_source(root, path, display_name)`

Imports a user PNG into the custom registry.

**Parameters:**
- `root` (Path): Catalog root
- `path` (Path): Source PNG file (symlinks rejected, copied byte-for-byte)
- `display_name` (str): Max 200 chars, no control chars, trimmed

**Returns:** Custom asset entry with:
- `asset_id`: `custom-{sha256}`; importing the same original again retains its identity
- `canonical_id`: `Custom_{sha12}`
- `source_path`: `custom/sources/{sha}.png` (POSIX)
- `section`: `"custom"`
- `identity_status`: `"custom"`

**Guarantees:**
- Thread-locked atomic custom catalog write (`_CUSTOM_LOCK`)
- Source bytes copied unchanged; SHA256 recorded
- Size limit 64MB, pixel limit 40M enforced before full decode
- PNG format required

## Catalog Structure

### Official Catalog (`catalog.json`)
```json
{
  "schema_version": 1,
  "assets": [
    {
      "asset_id": "char_001",
      "canonical_id": "Character_001",
      "display_name": "Test Character",
      "source_package": "base_pack",
      "source_filename": "char_base.png",
      "source_path": "assets/char_base.png",
      "source_id": "char_001_src",
      "width": 100,
      "height": 100,
      "sha256": "..."
    }
  ]
}
```

### Custom Catalog (`custom/catalog.json`)
```json
{
  "schema_version": 1,
  "assets": [
    {
      "asset_id": "custom-a1b2c3d4e5f6",
      "canonical_id": "Custom_abcdef123456",
      "display_name": "My Custom Char",
      "source_package": "user-upload",
      "source_filename": "custom_src.png",
      "source_path": "custom/sources/abcdef1234567890abcdef1234567890abcdef12.png",
      "source_id": "abcdef123456",
      "section": "custom",
      "width": 64,
      "height": 64,
      "sha256": "abcdef1234567890abcdef1234567890abcdef1234567890abcdef1234567890",
      "derivatives": [],
      "identity_status": "custom"
    }
  ]
}
```

### Derivative Manifest (`derivatives/manifest.json`)
Array of derivative metadata entries (same structure as `prepare_derivative` return).

## Processing Pipeline

1. **Load & Validate**: Source PNG loaded, size/pixel limits checked, SHA256 verified against catalog
2. **Ensure RGBA**: Convert to RGBA (preserves alpha; never drops to RGB)
3. **Crop** (optional): Normalized `[x,y,w,h]` → pixel coordinates, floor/ceil, min 2px
4. **Mask** (optional): Edge-connected flood fill from image borders, 4-connected, removes only boundary-connected regions matching target color ± tolerance. Interior detail preserved. Optional alpha-only feather (ModeFilter 3x3).
5. **Trim**: Alpha bbox + 8px padding, clamped to image bounds. Records trim box in original coordinates.
6. **Validate**: Reject fully transparent output
7. **Boundary Flag**: Check if opaque pixels touch derivative edge (after trim)
8. **Save**: Atomic PNG + sidecar JSON write
9. **Manifest**: Atomic append/replace by `derivative_id`

## Security

- **Path Validation**: All relative paths validated before resolve — no backslash, colon, `..`, absolute paths, or symlinks in any ancestor or leaf
- **Symlink Rejection**: Both source and custom import reject symlinks before resolution
- **Size Limits**: 64MB file, 40M pixels enforced before full decode
- **Hash Verification**: Source and derivative SHA256 verified on every resolve

## Determinism

- `derivative_id` = SHA256(asset_id + source_sha + JSON(params) + output_PNG_bytes)[:32]
- All params sorted/normalized in ID computation
- Same inputs → identical output PNG bytes → identical derivative_id

## Limitations

- Single view only; no multi-angle synthesis
- No fabricated mouth, eyes, or hidden anatomy
- No rig approval; all derivatives marked `needs_review: true`, `rig_approved: false`
- Mask only removes edge-connected regions; no global color removal
- Feather is alpha-only (ModeFilter), no color bleed

## Testing

Run unit tests:
```bash
python -m pytest worker/tests/test_art_derivatives.py -v
```

Tests cover:
- Alpha retention (mask=none and no mask)
- Mask boundary precision (only boundary cream removed, interior white preserved)
- PNG SHA256 matches file and resolver
- Custom-only import → prepare → resolve workflow
- Path security (symlinks, unknown mask keys, invalid tolerance, bool params, NaN crop)
- Source immutability (rehashed, never mutated; repeat params → same ID)
- Derivative tampering rejected (hash mismatch on resolve)
- Metadata completeness (all required fields present)
- Unknown kind rejected
- Size limits enforced
- Opaque bbox from alpha (not RGB), includes trim padding
- Boundary flag computed before trim, all processing steps recorded
