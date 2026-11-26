# Shading lane checkpoint (branch w/mom-ascii)

## Gate 3 — dense glyph shading: PASS (automated) + visually reviewed
Evidence: `production/mom-avatar/evidence/gate3/` (full 1080x1920, 540x960, 360x640, centre/left/right close-ups, atlas.png, atlas_ranking.txt, README.md).
- 68 code-authored glyphs + solid block, sorted by measured coverage (0.03 .. 0.84), glyph-set v1. Non-ASCII dither tiles carry a 0.08 selection penalty so letters win.
- Frozen pose rendered 3x: AvatarRGBA hash CB1382DE315E754E x3 (equal).
- Looked at the PNGs: brows, cat-eye glasses, lips, nose read at 540x960 and 360x640; hair darker than skin; left head shows stepped pixel clusters on the outer cheek/hair, right head sparse 0/1 near the outer hairline.

## Gate 4 — background independence: PASS (5/5 automated)
Evidence: `.../gate4/` (contact_sheet_7_backgrounds.png, avatar_alpha_straight.png, full_gradient_1080x1920.png, checks.txt).
(a) avatar hash identical over 7 backgrounds; (b) 637,425 interior px, 0 with alpha<1; (c) 1,391,481 alpha==0 px, 0 with RGB; (d) dark band 26736/26736, pale band 6556/6556, beyond-band alpha 0 17917/17917; (e) 3 re-renders identical (avatar + preview).

## Licence note
Unity batch needed Unity Hub running + signed in (started Hub 4.0.2 once; then entitlements resolved). Gate runs take ~15 s after first import.

## Not done / open
Real OBS Game Capture "Allow Transparency" receiver NOT tested; no speech/mouth-shape checks (placeholder has no rig); no temporal history/hysteresis; uv0 orientation assumed (see final reply).
