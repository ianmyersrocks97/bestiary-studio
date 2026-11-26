# MOM avatar: FLAT v2 contract (overrides PLAN §5 3D mesh and §6 underfill/outline)

Ian, 25 Nov 2026: **"It should be flat and with all ascii as the only drawer"**, plus a **new visual standard**. The references are design guidance only. Never copy them into `Assets/` or sample them at runtime.
- `C:/Users/ianmy/.t3/userdata/attachments/fafac7d0-b521-4c7d-b9f4-314c099bbabd-577245ac-fc29-496e-8b8d-699929c6af6f.png` — violet, **primary**
- `C:/Users/ianmy/.t3/userdata/attachments/fafac7d0-b521-4c7d-b9f4-314c099bbabd-c51c16f5-6eb1-41fe-9588-f6bec0874009.png` — violet, with aiguillette ropes
- `C:/Users/ianmy/.t3/userdata/attachments/fafac7d0-b521-4c7d-b9f4-314c099bbabd-4bada585-0feb-4350-9cb8-84dd43060538.png` — mono white with violet accents
- `C:/Users/ianmy/.t3/userdata/attachments/fafac7d0-b521-4c7d-b9f4-314c099bbabd-47cfb52a-16bf-445c-af7d-42d49b42c710.png` — matrix green with violet

## Rules
- **Flat.** MOM is a 2D procedural drawing authored in code: SDF and vector shapes, control points and tone gradients.
  - No meshes, no 3D lighting, no camera render of geometry.
  - The 3D geometry lane (branch w/mom-avatar) is abandoned and must not be merged.
- **ASCII is the only drawer.** Every visible pixel of `AvatarRGBA` is glyph ink or that glyph's own glow.
  - No solid fills, no underfill, no outline bands, no shaded surfaces.
  - Gaps between glyphs are alpha 0.
- **Look**, from the references:
  - Dense small glyphs (~150 columns across 1080 px). Binary `0`/`1` dominate, with ASCII strokes and punctuation for edges.
  - Bright lilac on dark. Tone is carried by glyph brightness and density.
  - **Hair** is drawn as vertical strand columns of glyphs following the hair flow.
  - **Contours** are brighter continuous glyph chains: glasses frames, jaw/cheek, lips, collar, epaulette rims.
  - Soft glow.
  - The jacket bottom and epaulette fringes **dissolve into falling binary rain**, with sparse binary rain behind the figure.
- **Composition**, portrait 1080×1920:
  - **Center head**: frontal, chin slightly raised, largest and highest.
  - **Left head**: in profile facing **left**. **Right head**: in profile facing **right**. Both have chins tilted up and sit behind/beside the center at shoulder height, partly behind the center's hair.
  - **One body**: a military dress jacket with:
    - a high stand collar with laurel insignia;
    - big epaulettes with long fringe;
    - round buttons;
    - a wings/eagle emblem on the left chest;
    - ribbon bars and a star on the right chest;
    - optional aiguillette ropes.
- **Identity**: blunt-fringe bob to the jaw, pale cat-eye glasses with dark lenses, strong cheekbones, sharp nose, full lips, defined chin.
- **Themes**: `violet` (default), `mono`, `matrix`, selected by one switch.
- **Mouths**: each head animates its lips in 2D from the 9 `MomShape` weights (aperture, width, rounding/protrusion, teeth and tongue visibility). Profile heads animate in profile (lips part, jaw drops). REST and MBP are sealed.

## Source buffers (art lane writes, renderer lane reads), full resolution, every frame
- `Shade` ARGBFloat:
  - `r` = tone 0..1 (linear, art-directed)
  - `g` = coverage, 0 or 1
  - `ba` = local flow direction, unit 2D: hair strand direction; elsewhere the dominant contour tangent or (0,1)
- `Id` ARGBHalf, never filtered:
  - `r` = regionId
  - `g` = headId
  - `ba` = stable local coords (head-local or body-local, 0..1, u right, v up)
- regionId:
  - 1 skin, 2 hair, 3 glassesFrame, 4 lens, 5 brows, 6 lips, 7 mouthInterior, 8 teeth, 9 tongue
  - 10 jacket, 11 outerAccents, 13 insignia/buttons/emblems (bright detail), 14 epauletteFringe, 15 rainSource
  - headId: 0 body, 1 left, 2 center, 3 right
- Renderer entry point: `MomAsciiPass.SetSource(RenderTexture shade, RenderTexture id)`. When a source is set, the pass skips its camera render.

## Pose API (art lane implements, in 2D; the bridge binds to it unchanged)
`MomAvatar.Build(def)`, `Head(MomHead)`, `CombinedHeadBounds`, and `MomHeadRig.SetSpeechWeights(float[9]) / SetPose(yaw,pitch,roll) / SetGaze / SetBlink / SetExpression`. These are the same names, signatures, enums and weight rules as `CONTRACT.md`.
- In 2D, `SetPose` is a small offset: yaw becomes a slight sideways shift/squash, pitch a vertical tilt, roll a rotation. Range ±5°.
- Gaze and blink may do nothing behind dark lenses, but must be callable.
