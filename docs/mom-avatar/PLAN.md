# MOM Inc — Three-Head Procedural ASCII Avatar

**Research and coding-agent build plan · 25 November 2026 · Version 1.0**  
**Owner:** Ian Myers  
**Deliverable:** A live, speech-ready MOM avatar generated entirely from code, with three heads on one body, dense purple character shading, the logo’s bob and glasses, and a background-independent silhouette.

## 1. Build decision

Build MOM as a **procedural 2.5D mesh character in the existing Unity character stage**, with three independent facial rigs sharing one torso. Generate her silhouette, face surfaces, hair, glasses, mouth geometry, morph targets, and glyph atlas from code. Render the animated character through a dedicated GPU ASCII pass, then add protected facial contours and a continuous outline.

The result should read as **MOM first, a three-headed character second, and a dense digital mosaic on closer inspection**. Fine characters must describe her cheeks, lips, nose, hair and clothing, while the larger shapes remain readable at the actual stream size.

Keep the character’s coverage separate from the glyph pattern: spaces between letters reveal MOM’s own dark-purple surface. They must not expose the changing background. Export the complete avatar as RGBA so backgrounds can be exchanged in the stage or in OBS.

**Scope of this document:** researched architecture, art direction, implementation sequence, interfaces and acceptance gates. No avatar has been built or benchmarked in this research pass. Repository paths below come from earlier project context; their current contents have not been inspected. Numerical settings are proposed starting values or acceptance targets, not measured performance.

## 2. What the references establish

| Supplied reference | Use in this build |
|---|---|
| `7399.webp` — MOM logo | Identity: geometric purple bob, blunt fringe, angular glasses, arched brows and defined nose/chin. The solid → pixel → binary progression supplies secondary material motifs. |
| `7402.png` — frontal three-headed figure | Primary anatomy/composition: one upper body, three visible necks, three readable faces, center head slightly higher. |
| `7400.png` and `7401.png` | Supporting references for connected anatomy and head separation. |
| `7405.webp` and `7406.webp` — dense portraits | Primary shading references: many small glyphs, continuous tonal modeling and recognizable facial planes. |
| `7403.png` — green character portrait | Supporting example of large features surviving glyph rendering. Purple MOM identity remains the color direction. |
| `7404.png` — sparse text contours | Contrast comparison: isolated characters and open backgrounds do not provide the requested surface density or separation. |

These are visual observations. Screenshots cannot establish the original software, shader code or asset licenses. Build the requested visual characteristics without claiming to have recovered the creators’ implementations. The anatomy photographs guide arrangement; their human likenesses and clothing are not the MOM design.

### Required design features

- One shared shoulder-and-upper-chest form with three genuine neck/head branches.
- The same recognizable MOM facial identity, bob and glasses on all three heads.
- Independent mouth, head, gaze, blink and expression controls for each head.
- Dense ASCII shading across the avatar, including all three faces.
- A continuous dark contour and pale outer rim that survive light, dark, purple and detailed backgrounds.
- Speech behavior compatible with the existing Bestiary system through an inspected, explicit adapter.
- Reproducible visual assets generated from source code and numeric parameters.

### Proposed composition defaults

Use the portrait stage as the primary composition. Start at 1080 × 1920, with all heads visible and enough upper torso to make their connection unambiguous. Provide a safe camera crop for existing landscape scenes without rebuilding the avatar.

The center head sits slightly higher. Side heads start at approximately 93% of center-head size and turn outward about 10–15 degrees. Keep their mouths clear of neighboring hair and shoulders. These values are art parameters, not fixed anatomy requirements.

MOM needs a camera profile that frames the **combined three-head bounds**. Existing Bestiary single-face over-zoom must not crop two heads out during ordinary speech. The initial supported view range should be modest: roughly ±25 degrees of yaw and ±12 degrees of pitch per head, verified for clipping and feature readability.

### Translating the logo’s three material facets

This assignment is a proposed default and must remain swappable in configuration:

| Head, from the viewer’s perspective | Material emphasis |
|---|---|
| Center | Most continuous facial form; rich general ASCII shading; clearest logo identity. |
| Left | The same face with stepped cell clusters and pixel accents concentrated toward the outer hair and cheek. |
| Right | The same face with restrained binary accents toward the outer hairline. |

All three retain the full shading vocabulary around mouths, cheeks and glasses. An entire head restricted to `0` and `1` would unnecessarily limit its tonal range. Peripheral binary accents must not dissolve the main silhouette. This does not assign three personalities or require three voices.

### Starting palette

| Use | Proposed sRGB color |
|---|---|
| Contour and mouth depth | `#100B1C` |
| Deep purple surface | `#27143B` |
| Main MOM purple | `#7138AB` |
| Light glyphs and facial highlights | `#C493F2` |
| Narrow outer rim | `#F3E6FF` |

These are tuning values, not verified brand swatches. Prefer an authoritative existing MOM palette if the source repository contains one. Keep the rim narrow; most of the character should remain visibly purple.

## 3. Research findings and reusable foundations

### Why the shader needs both tone and structure

The dense portrait references use character density to suggest volume. Preserving MOM’s lips, glasses and silhouette also requires attention to shape. The SIGGRAPH paper *Structure-based ASCII Art* distinguishes tone-based rendering from character matching that follows image structure. It provides research grounding, not a verified permissively licensed production implementation. [S1]

AcerolaFX’s author describes an ASCII effect that combines edge information with luminance to preserve contours. Its release notes also flag compression as a weakness of fine ASCII imagery. That makes both edge-aware selection and final OBS-size inspection relevant to this build. [S2]

The proposed implementation below is an original, bounded real-time design informed by those approaches; it does not claim to reproduce the paper’s optimization or the reference screenshots’ unknown algorithms.

### What to reuse

| Foundation | Verified role | Use and limitation |
|---|---|---|
| **osASCII** — MIT | Real-time ASCII screen effect for Unity URP, with font support. | Evaluate its render-pass/atlas integration if Bestiary uses URP. Current-project compatibility, subject masks and alpha handling still require verification. [S3] |
| **AcerolaFX** — MIT | Edge-aware ASCII described by the author. | Reference for tone plus contour selection. It targets a different host pipeline; extract relevant ideas or reviewed code rather than import the effect wholesale. [S2] |
| **GarrettGunnell/Post-Processing** — MIT | Unity examples targeting the built-in pipeline, documented against Unity 2021.3.1. | Conditional reference if the current stage uses built-in rendering. The author describes it as implementation reference, not a generally production-ready package. [S4] |
| **Unity mesh APIs** | `Mesh.AddBlendShapeFrame` creates morph targets from vertex deltas. | Generate the facial rig in C#. Pin API usage to the installed project version. [S5] |
| **uLipSync** — MIT | Unity audio analysis with calibration, runtime analysis and prebaking. | Optional live fallback when the current speech system supplies no cues. Calibrate to MOM’s voice; do not treat it as guaranteed complete English phoneme recognition. [S6] |
| **Rhubarb Lip Sync** — MIT | Command-line mouth-cue generation for existing recordings; six core and three extended shapes. | Optional cached-clip/offline fallback and useful mouth-shape reference. Full-file analysis should not delay each live reply. [S7] |
| **KlakSpout** — Unlicense | Unity video transport for Windows Direct3D 11/12. | Use only if the existing output route needs it. Its documented URP alpha path uses a texture sender with alpha preservation. Audio routing remains separate. [S10] |

The p5.asciify repository is another readable WebGL reference, but it is archived. It does not justify introducing a browser renderer into the current Unity stage. [S13]

**Research conclusion:** useful open-source components exist for shading, speech analysis and video transport. None of these sources supplies the requested three-headed, code-authored MOM character. The identity geometry, facial rig, coverage-preserving composition and Bestiary adapter remain implementation work.

For any copied component, record the exact revision, files used, license and local changes in `THIRD_PARTY_NOTICES.md`. Inspect bundled font/asset licenses separately. Keep development reference projects out of the production dependency graph unless needed.

## 4. Inspect the existing system before choosing integration code

Earlier project context identifies `D:/Bestiary-Studio` as the Unity desktop caller project and `D:/MOM Rig` as an active MOM project. Inspect those scoped locations and their instructions; do not assume either path or the remembered Unity version describes the current checkout.

### Required discovery result

1. Identify the repository that actually owns the live MOM stage, its branch, working-tree state, `AGENTS.md`, Unity version, render pipeline and graphics API. Reuse a safe branch/worktree if needed.
2. Locate one working Bestiary character and trace only its relevant rig, mouth, audio playback and output code.
3. Record exact mouth/cue names, weight ranges, event fields, time units, cancellation behavior and package layout.
4. Identify how the current voice worker supplies timings, and which component owns audible playback.
5. Identify the existing OBS/video transport and whether it preserves alpha.
6. Create a compact compatibility map: **observed source contract → MOM internal control → proof fixture**.

Prior design material used a `speech.segment.ready` envelope with `schema_version`, `session_id`, `turn_id`, `sequence`, `audio_ref`, `sample_rate_hz`, `visemes`, `expression` and `gesture`. It placed cues relative to audio playback. Exact viseme names and the current implemented schema remain unverified; the checked-out code is authoritative.

Preserve the installed render pipeline. If it is URP, use the matching custom-pass/Render Graph APIs; Unity documents this extension route. If it is built-in, implement the same owned shader stages through that pipeline’s supported mechanism. Do not make a project-wide renderer upgrade a prerequisite for MOM. [S12]

Keep existing speech, character registration, director/program separation and interruption controls. The new avatar is a character implementation, not a replacement voice or conversation system.

## 5. Code-only character construction

### Definition of “entirely from code”

Authoritative visual sources are C# generators, HLSL shaders, numeric curves, configuration and embedded glyph definitions. Generated meshes, atlases, prefabs and build caches are permitted outputs. A clean checkout must regenerate them without a manually sculpted model, painted portrait texture or generated image.

The logo image is a design reference. Translate its proportions into editable control points; do not ship it as a face texture. Runtime inference or image generation is unnecessary for this renderer.

### Procedural surfaces

Build one reusable head generator with stable parameterization:

| Component | Construction |
|---|---|
| Face and cranium | Landmark-controlled patches with shallow volume; defined jaw, chin, cheeks, brow ridge and nose. Use fixed patch connectivity and vertex indexing. |
| Mouth region | Dedicated inner/outer lip loops connected to the surrounding face; controlled corner, aperture and protrusion parameters. |
| Mouth interior | Opaque dark cavity, upper/lower teeth and tongue with explicit occlusion. |
| Hair | Separate curved surfaces for bob shell, blunt fringe and pointed side sections. Preserve crisp graphic boundaries. |
| Glasses | Curve-generated frame and bridge geometry attached rigidly to the skull; dark purple lenses in the initial version. |
| Body | One continuous bust with three neck branches; define the branch junctions deliberately so they read as one character. |

Use real shallow surface depth and normals to generate lighting information. A flat card can supply a silhouette but will not alone provide the facial-plane shading shown in the dense references. “2.5D” here means sculpted mesh surfaces designed for a controlled camera range, not a promise of unrestricted 360-degree anatomy.

Generate one neutral topology and derive all facial poses as displacements of those same indexed vertices. Resolve lip loops explicitly; a generic ellipsoid with a dark mouth oval is not the finished face.

Unity accepts morph data as position/normal/tangent deltas. Preserve the neutral mesh’s vertex correspondence and create shapes in the API’s required order. Generate appropriate deformed normals so light remains attached to the moving mouth and cheeks. [S5]

### Rig ownership

Use a generic/custom transform hierarchy: shared root and bust, then independent left/center/right neck and skull branches. Share immutable geometry and material resources where safe, but give every head its own renderer weights, pose state and cue scheduler.

For the first version, complete speech morphs own the jaw/lip movement together. Do not also rotate a jaw bone for the same opening. If existing Bestiary integration requires a jaw bone, make the mouth morphs residual to that bone and document the split.

The same pose controller must move separate lower-teeth and tongue geometry with the opening and maintain cavity coverage. A complete speech pose includes those component transforms/deformations as well as the face mesh; separate mouth components must not remain at their neutral positions while the lips move.

Hair and glasses follow the skull. Glasses must not stretch with vowels. Expression and speech combine through one pose controller so a smile cannot reopen an `MBP` closure or double the jaw displacement.

### Generated data contract

Produce explicit semantic regions for `skin`, `hair`, `glasses`, `brows`, `lips`, `mouthInterior`, `teeth`, `tongue`, `torso` and `outerAccents`, plus `headId`. Store stable local coordinates for procedural patterns. Region IDs are data, never color-graded values.

These masks serve feature protection, glyph selection and QA. Bind them to the geometry so they move with the face. Do not identify lips or glasses by guessing their final RGB color.

## 6. ASCII rendering and silhouette pipeline

```mermaid
flowchart TD
    A["Procedural meshes and rig pose"] --> B["Character buffers"]
    B --> C["Tone and edge glyph shading"]
    B --> D["Coverage and feature contours"]
    C --> E["Protected RGBA avatar"]
    D --> E
    E --> F["Transparent stage or OBS output"]
    E --> G["Preview compositor"]
    H["Interchangeable background"] --> G
```

### Pass 1 — Character buffers

Render MOM alone, before any scene background enters the calculation. Obtain lit color, geometric coverage, depth, normals and semantic IDs. Pack or reuse attachments after profiling; these are logical inputs, not a requirement for six full-resolution render targets.

Normal skin, hair, glasses and mouth-interior pixels are opaque. Only the outer boundary, intentional spaces between separated geometry and peripheral effects carry partial or zero coverage. Glyph brightness never determines character alpha.

### Pass 2 — Generate and calibrate the glyph atlas

Create a fixed-width glyph atlas from embedded bitmap or stroke definitions. Start with a curated set of approximately 48–80 printable ASCII characters, including punctuation, diagonal strokes, vertical/horizontal strokes and dense symbols. Include `0` and `1` for the binary motif. The exact set is a tunable code asset.

Measure each rendered glyph’s coverage and a small structural descriptor at atlas-generation time. Sort by measured coverage; do not assume a typed character string is already a monotonic brightness ramp. Keep the atlas generation deterministic, with padding to prevent neighboring glyph bleed.

Use point sampling for deliberate bitmap glyphs, or consistent distance-field sampling for stroke glyphs. Do not mix incompatible filtering rules across the pass.

### Pass 3 — Tone and structural matching

Analyze a linear, unpremultiplied scalar shading signal before the final purple palette. Use a fixed art-directed exposure/range so dark purple materials can still span the calibrated glyph vocabulary. Do not rank glyphs from gamma-encoded display RGB or normalize exposure independently every frame.

For each cell, gather covered subject samples rather than one pixel or the full background composite. Compute mean luminance, local variation, coverage and edge direction. Where a cell spans heads or materials, make a separate decision for each of at most two dominant visible `(headId, materialRegion)` keys. The final fragment selects its matching region's glyph. Any additional small region uses its protected base/contour rendering. This bounds the work while preventing two faces from being averaged into one glyph decision.

Use coverage-weighted luminance:

`cellTone = sum(sampleCoverage * sampleLuminance) / max(sum(sampleCoverage), epsilon)`

Here `sampleLuminance` is unassociated surface shading with coverage stored separately. If it comes from premultiplied color, unpremultiply safely before weighting; otherwise edge pixels would be darkened twice. Apply the calculation independently to each selected cell-region.

Choose a small candidate set from the appropriate tone band, then score structural similarity. An initial bounded rule can use:

`score = toneError + structureWeight * patchError + historyPenalty`

Here `patchError` compares small normalized sample/atlas descriptors; the history penalty is valid only for the same surface and pose neighborhood. Edge direction can narrow candidates before scoring. Evaluate a small fixed candidate count, initially no more than eight per selected cell-region, rather than an unbounded optimization.

Compute at cell resolution and expand the chosen glyph in the final pass. Never instantiate thousands of text objects or read back the rendered image to the CPU each frame.

### Pass 4 — Protect identity and speech features

The bob outline, glasses frame/bridge, brow, nose boundary, lip boundary and mouth corners need protected contour information. Keep glyph shading inside these forms, and draw their fine contours after the glyph pass when required for readability.

Use a continuous purple underfill beneath the characters. Dense shading should still carry the surface detail; the underfill prevents the face becoming a transparent lattice. The mouth cavity stays opaque and dark when the lips open.

Use the same full-resolution coverage for the final clip even when glyph choice uses coarser cells. A square cell must not extend the face beyond its real silhouette or punch a rectangular hole through the lips.

### Pass 5 — Continuous outline

Construct the external outline from the **union of character coverage**, not luminance or individual text strokes. At 1080-pixel portrait width, start with a dark band approximately 4–6 pixels wide and a pale-lilac outer band approximately 2–3 pixels wide. Tune at the final presentation size.

For binary coverage `M` and dilation `D`, a conceptual construction is:

- Dark external band: `D(M, rDark) - M`.
- Pale band: `D(M, rDark + rLight) - D(M, rDark)`.

Use an antialiased implementation and include both bands in output alpha. Preserve visible internal separation between overlapping heads using depth/ID-aware dark contours. Do not draw every hidden head border through another head or place a bright halo around every neck junction.

A dark/light pair improves separation across backgrounds; it is not a guarantee against every possible image. The acceptance backgrounds in Section 11 determine whether widths and colors need adjustment.

### Pass 6 — RGBA and background composition

Maintain premultiplied RGBA internally: transparent pixels have zero RGB, and the outline contributes both color and alpha. For an opaque background, preview composition is `Cout = CavatarPremultiplied + Cbackground * (1 - Aavatar)`.

Determine whether the actual output receiver expects straight or premultiplied alpha. Convert once at that boundary when necessary; do not guess or multiply twice. PNG still export should use its intended straight-alpha representation with guarded unpremultiplication.

Expose two separate render products: `AvatarRGBA` and `PreviewComposite`. Background selection affects only the latter or OBS’s background layer. It must not alter facial lighting, mouth timing or glyph analysis.

### Temporal stability and delivery scale

Keep atlas ordering and candidate selection deterministic. Start with a fixed output grid and threshold hysteresis. If history is used across movement, reproject it using surface identity/motion; otherwise discard it when the visible surface, pose or cell correspondence changes. Never retain stale mouth imagery just to stabilize characters.

Procedural hair patterns and binary accents use stable local coordinates and a fixed seed. Idle animation may move the character, but a paused pose/light/camera must produce a stable image. Disable uncontrolled time-based random glyph replacement.

Judge glyph size in the final OBS composite. A 6 × 9-pixel cell at native portrait resolution may disappear after substantial downscaling. Begin with roughly 6 × 9 or 8 × 12 native cells for a detailed close view; increase source cell size if the stage is displayed smaller. Preserve at least about 4 × 6 visible pixels per readable glyph as an initial tuning target, then verify with the actual encoder.

Protect silhouette and speech before spending resolution on microscopic text. Do not inherit Little Boyfriend’s low-frame-rate setting: this avatar’s timing needs its own stream-tested defaults.

## 7. Speech rig and Bestiary compatibility

### Proposed canonical mouth set

Implement five vowel-oriented targets plus closure and useful consonant shapes. These are **new internal names**, not claims about Bestiary’s current identifiers. The adapter must map observed Bestiary cues into them.

| Internal shape | Visible target | Rhubarb adapter input |
|---|---|---|
| `REST` | Relaxed, closed lips | X |
| `MBP` | Firm closed-lip contact | A |
| `NARROW_EE_TEETH` | Narrow opening, spread corners, teeth visible | B |
| `OPEN_EH` | Medium opening | C |
| `OPEN_AA` | Large opening | D |
| `ROUND_O` | Moderately rounded opening | E |
| `PUCKER_UW` | Small, protruded rounded lips | F |
| `FV` | Upper teeth contact lower lip | G |
| `L` | Raised tongue visible behind upper teeth | H |

Rhubarb’s codes describe grouped mouth shapes, not a one-to-one phoneme alphabet. For example, B includes several consonants and an EE-like vowel. Its documented mouth inventory supports the mapping above. [S7]

Five written vowel letters are not sufficient timing information. An English “I” sound can require an open-to-narrow transition; written “O” may need a round-to-puckered transition. Use the provider’s spoken-sound cues and timing, not a scan for vowel letters in generated text. If an existing seven-state rig has fewer distinctions, document the grouping instead of pretending it provides nine independent states.

### Per-head controls

Each head exposes a namespace such as `head.left`, `head.center` and `head.right`, with its own speech weights, head rotation, gaze, eyelids and brows. A single pose compositor combines speech, expression and idle motion.

Clamp speech weights to finite values in `[0, 1]` and scale them down only when their sum exceeds 1; neutral receives the remaining `1 - sum(weights)`. Treat `REST` as the zero-deformation neutral pose, rather than adding a second overlapping rest deformation. Author generated Unity blendshape endpoints at `frameWeight = 100` and convert the internal weight to `100 * weight` at the renderer boundary. Map any different upstream range explicitly.

Constrain combinations that would intersect lips or teeth. Closed-lip speech has priority over smile/open-mouth expressions. Head motion, gaze and body breathing must continue independently of the mouth schedule.

Provide a developer rig panel with head selection, one control for each mouth target, weight sweep, pause, deterministic fixture playback and an expression overlay. Keep this panel outside the live program output.

### Speaking-head routing

Default to the center head speaking while the other two blink, look and react subtly. Route an utterance to left or right without rebuilding or resetting the character. Bind the speaking head when a segment is scheduled; a normal head switch takes effect at the next phrase boundary.

An explicit chorus route may send the same cues to all three mouths while playing the audio only once. Independent simultaneous voices require separate stems and schedules; they are not required for the first completion gate. Shared mesh resources must never cause accidental shared mouth weights.

### Cue source priority

1. **Use the current Bestiary/provider cues** when they already describe the played audio.
2. **Use existing alignment or cached cue generation** for prerecorded lines and available complete chunks.
3. **Use calibrated live analysis only where needed.** uLipSync provides runtime and prebaked workflows; calibrate a profile against MOM’s actual delivered voice. [S6]
4. An amplitude-only opening is a clearly reported degraded state, not completion of the vowel-rig requirement.

Perform analysis on the intended MOM voice stem after any transformation that changes its timing or acoustic identity. Do not analyze OBS’s entire mix. Rhubarb is suitable for available recordings; keep that work off the render thread and off the critical path of a fresh live reply. [S7]

### Playback timing

The player owns time. Unity’s `AudioSettings.dspTime` derives from processed audio samples, and `AudioSource.PlayScheduled` uses that timeline. They provide the relevant clock for scheduled clips. [S8][S9]

For an uninterrupted, normal-speed scheduled clip:

`cueTimeSeconds = playbackDspTime - segmentScheduledStartDspTime`

For streaming, pauses, seeking or changed playback rate, use the player’s actual source-audio playhead and its documented mapping. Keep source sample rate distinct from the output device rate. Do not use time since receipt of the language-model text or time since the worker finished synthesizing.

On temporary buffer starvation, do not advance cues through unheard audio; hold or close the mouth according to the playback owner's state, then resume against the real source playhead. An audio-device reset invalidates the old DSP anchor and requires a fresh mapping before cues resume.

Account for short pose transitions without smearing closures. Start with 30–60 ms transitions as a tuning range, shorter where a brief closure requires it. Record the final audio/video output to calibrate any device or OBS offset.

### Proposed internal cue record

This is an internal adapter target, not a replacement for the existing public worker protocol:

```json
{
  "schema": "mom.avatar.cue/1",
  "sessionId": "fixture-session",
  "turnId": "fixture-turn",
  "segmentSequence": 0,
  "headId": "center",
  "timeBase": "source_audio_seconds",
  "sourceSampleRateHz": 48000,
  "cues": [
    { "startSeconds": 0.00, "endSeconds": 0.08, "shape": "MBP", "weight": 1.0 },
    { "startSeconds": 0.08, "endSeconds": 0.30, "shape": "OPEN_AA", "weight": 0.9 },
    { "startSeconds": 0.30, "endSeconds": 0.40, "shape": "REST", "weight": 1.0 }
  ]
}
```

The sample is a synthetic rig fixture, not a transcription of a real phrase. Resolve audio through the current player’s trusted reference mechanism. Permit head routing through an existing extension point or an internal side table if the worker schema cannot safely accept a new field.

Validate session/turn ownership, segment sequence, timing bounds, allowlisted shapes and finite normalized weights. Ignore duplicate and obsolete events. On interruption, stop or cancel through the existing playback owner, clear obsolete cues and return mouths to rest. Background changes must not touch this state.

At normal audio/cue completion, return to rest unless a scheduled contiguous segment supplies the next pose. A worker message boundary alone must not force a visible closure between continuous speech chunks.

## 8. Transparent output and interchangeable backgrounds

Reuse the existing transport if it correctly carries alpha. Otherwise evaluate KlakSpout for the current Windows setup after confirming Direct3D compatibility. Its documented sending format is RGBA8; use a final conversion target if internal buffers use another format. Spout carries video, so preserve the separate existing audio path. [S10]

The author’s Unity-to-OBS sample specifies an alpha-capable RenderTexture, Texture capture and `Keep Alpha`. It also calls for URP Alpha Processing when post-processing is used and warns that Game View does not provide the required alpha. Treat the sample as workflow documentation; verify licensing before copying its project files. [S11]

Provide these operational outputs:

| Output | Purpose |
|---|---|
| Transparent `AvatarRGBA` | Live foreground in OBS or another compositor. |
| Background preview | Inspect solid colors, images and video behind the same avatar. |
| RGBA PNG stills | Inspect alpha, mouth poses and outline quality. |
| Normal OBS recording | Judge actual stream size, compression, audio/video alignment and background changes. |

Do not assume an ordinary MP4 preserves alpha. A transparent still/sequence and the actual live receiver are sufficient for this release’s transparency evidence.

Keep glow off by default. If later enabled, make its coverage explicit; color-only bloom can leave fringe artifacts. Replace backgrounds without rebuilding materials, reinitializing rig state or changing the lighting used for glyph selection.

## 9. Implementation modules and resource targets

Fit modules into the repository’s existing conventions. The following are proposed ownership boundaries, not discovered file paths:

| Module | Responsibility |
|---|---|
| `MomAvatarDefinition` | Dimensions, landmarks, palette, head arrangement and named art parameters. |
| `MomGeometryBuilder` | Deterministic bust, head, hair, glasses and mouth generation. |
| `MomMorphBuilder` | Stable target deltas, normals and pose bounds. |
| `MomPoseController` | Independent heads; speech/expression/idle composition. |
| `BestiaryMomAdapter` | Observed protocol mapping, routing and cancellation. |
| `MomGlyphAtlasBuilder` | Code glyph definitions, atlas, coverage ranking and descriptors. |
| `MomAsciiPass` | Subject-only cell analysis and glyph shading. |
| `MomContourPass` | Feature protection, external dual outline and internal visible boundaries. |
| `MomOutputBridge` | Final alpha convention, output texture and existing transport adapter. |
| `MomValidationStage` | Rig controls, background fixtures, capture and timing overlays. |

Keep defaults and derived caches separate. Store the generator version, configuration hash and glyph-set version with regenerated assets. Repeated generation from the same source should produce the same geometry/atlas data within the documented platform assumptions.

### Initial performance targets

Ian’s reported system has an RTX 5070 Ti with 16 GB-class VRAM and 64 GB RAM, shared with OBS, camera inputs and local AI work. Treat the following as budgets to test on that workload, not hardware performance claims:

| Resource or behavior | Initial target |
|---|---|
| Primary output | 1080 × 1920 at 30 fps; enable 60 fps only after measured headroom. |
| Incremental avatar GPU time | At most 8 ms at the 95th percentile under the representative stream setup. |
| Incremental main-thread work | At most 2 ms at the 95th percentile after initialization. |
| Avatar meshes, atlases and render buffers | At most 512 MiB of measured/attributed additional GPU resources. |
| Geometry | Begin below 100,000 vertices across all heads and bust; increase only to solve visible defects. |
| Steady-state allocations | No avoidable managed allocation per rendered frame in avatar code. |
| Known-cue audio/video offset | At most 80 ms absolute offset in the final recorded output after calibration. |
| Cancellation | No obsolete cue reactivation; visible rest within 100 ms after actual playback stops. |

Record baseline and avatar-enabled results using the same resolution, OBS composition and representative camera/AI workload. Do not quote empty-scene frame rate as proof of live readiness.

If the budget fails, reduce intermediate-buffer precision/resolution where valid, expensive contour matching and peripheral accents before reducing mouth/outline quality. Cell size alone does not necessarily lower full-screen shading cost. Keep quality changes discrete and avoid oscillating grid size during speech.

## 10. Build sequence and completion gates

### Gate 0 — Inspect and bind

Produce a short inventory of the actual project version, pipeline, mouth schema, audio clock and output transport. Trace a known working character. Choose the integration location and write the compatibility map. Record the baseline workload.

**Exit:** the implementation can name the exact existing interfaces it will call. If a repository is unavailable, build the isolated fixture stage and mark integration pending rather than invent compatibility.

### Gate 1 — Establish MOM’s face and three-head form

Implement the procedural neutral head, bob and glasses; then instantiate all three heads on the shared bust. Use simple lit colors initially. Add the external contour and confirm anatomy and camera limits.

**Exit:** source-generated captures show one body, three clear faces, MOM’s bob/glasses and readable silhouettes. A flat-color view must already resemble the supplied logo. This is an evidence gate the coder can execute; it does not require a new approval pause for routine parameter tuning.

### Gate 2 — Prove the mouth rig

Generate the canonical mouth shapes, cavity, teeth and tongue. Implement the rig panel and independent head state. Sweep every target and representative expression combinations. Map the real Bestiary cue inventory.

**Exit:** every head can independently perform rest, closure, five vowel-oriented poses and the selected consonant poses without stretching glasses, leaking the background or moving another head’s mouth.

### Gate 3 — Build dense glyph shading

Generate the atlas, implement subject-only analysis, then add tone and structural matching. Protect identity regions. Tune purple values, cell sizes and material motifs against the supplied dense portraits.

**Exit:** the paused image is stable; cheeks, nose, lips and bob retain form; all nine mouth targets remain distinguishable where their visible geometry differs. Inspect both full-size and intended stream-size captures.

### Gate 4 — Prove background independence

Complete the two-band silhouette, internal head contours, alpha handling and output bridge. Switch between solid, detailed and moving backgrounds while speech fixtures run.

**Exit:** no character-shaped background leakage, clipped outline, dark/bright matte fringe or head/neck confusion in the actual OBS receiver. The avatar-only buffer remains unchanged when only the background changes and the pose/light/camera are held fixed.

### Gate 5 — Connect live Bestiary speech

Integrate through the adapter and current playback owner. Demonstrate center/left/right routing, explicit chorus, interruption, resumption, stale-event rejection and a background switch during speech. Reuse existing voices and clips for calibration.

**Exit:** final recorded audio and mouth motion satisfy the timing target, cues cannot revive a cancelled turn, and one representative existing Bestiary character still speaks correctly.

### Gate 6 — Measure and hand off

Run a ten-minute representative stream session after warm-up. Capture GPU/main-thread timing, resource use, OBS render lag and any cue/output errors. Tune only the bottlenecks that prevent the agreed output.

**Exit:** deliver a runnable build or project scene, reproducible generator, source changes, configuration, dependency notices, concise usage instructions and the evidence below. Identify any unmet gate explicitly.

## 11. Acceptance matrix

| Check | Required evidence |
|---|---|
| Code authorship | Clean regeneration succeeds without a hand-authored model or portrait texture; source parameters are present. |
| MOM identity | Side-by-side reference review: bob shape, fringe, glasses, brow and facial proportions remain recognizable. |
| Three-head anatomy | Front and supported-angle captures show three distinct neck/head branches joined to one bust. |
| Speech shapes | A 3 × 9 head/shape contact sheet plus a weight-sweep clip. |
| Independent rigs | One head talks while the other two keep their resting mouths; each can be selected in turn. |
| True closure | `REST` and `MBP` seal the lips; expressions cannot reopen `MBP`. |
| Feature preservation | Glasses and lip boundaries remain readable after ASCII shading and OBS scaling. |
| Opaque interior | Skin, hair and mouth cavity remain opaque between glyphs; alpha inspection confirms it. |
| Background resilience | Same pose over black, white, midgray, MOM-purple, a purple gradient, detailed checkerboard and moving footage. |
| Background independence | With avatar animation paused, changing only the background does not alter `AvatarRGBA`. |
| Temporal stability | Freeze pose/light/camera and verify stable output; a slow head movement has no random glyph boiling or stale mouth trails. |
| Audio synchronization | Record known-cue phrases and compare visible closures/openings to the played stem; document measured offset. |
| Interruptions | Cancel during an open vowel, inject a delayed obsolete cue and prove it cannot reactivate speech. |
| Output alpha | Transparent PNG plus the real OBS composite show clean dark/light edges and no black rectangular backing. |
| Performance | Baseline-versus-enabled measurements with the actual representative stream workload. |
| Existing behavior | One known Bestiary character completes its normal speech/cancel path after integration. |

Use a short diagnostic clip covering sustained AA/EH/EE/OH/OO, clear M/B/P closures, F/V contact, L, ordinary conversation and silence. “MOM makes purple promises” is a useful additional closure-rich fixture; also use a real existing MOM line.

Automate only checks that resolve material risks: deterministic generation, adapter mapping/obsolete-turn rejection and output coverage. Use actual rendered evidence for anatomy, glyph quality, contact poses and final compositing. Avoid a large test suite that merely repeats configuration values.

## 12. Bounded work, context and cost controls

Apply any stricter existing project/user limits first. The defaults here are proposed implementation-session ceilings, not permission to purchase services:

- At most **two implementation workers in parallel**, with one integration owner.
- At most **80,000 aggregate billed model tokens** per autonomous implementation session, counting cached input as well as ordinary input and output.
- At most **US$10 incremental metered model cost** within an already authorized budget, whichever limit is reached first. New runtime services, accounts, subscriptions and paid asset purchases have a **US$0 budget** for this task.
- If cost telemetry is unavailable, do not introduce a newly metered call path; use existing authorized tooling and enforce the token ceiling that can be measured.
- At most **three targeted repair attempts for the same failing gate** before recording the concrete failure and a bounded continuation packet.

The integration owner reads this plan once and maintains a short task index. Workers receive only their assigned sections, relevant code excerpts, interface definitions and the current acceptance failure. Do not repeatedly attach the entire project history, tool inventory, research pages or this full plan.

| Work packet | Required context |
|---|---|
| Geometry/rig | Sections 2, 5 and 7; actual rig contract; generator files; reference roles. |
| Shading/composition | Sections 2, 6 and 8; actual render pipeline; buffer contract; shader files. |
| Integration/verification | Sections 4 and 7–11; observed event/output contract; relevant evidence and changes. |

Keep initial worker packets around 1,500–3,000 tokens, excluding only the specific source files needed for the task. Use targeted `rg` searches before reads. Cap broad tool output; preserve full logs on disk and pass short error excerpts.

At each gate, write a rolling checkpoint of at most 600 tokens with commit/worktree identity, changed files, verified behavior, remaining failure, cost/tokens used and the next command or decision. Replace stale summaries. Hand work to a fresh bounded context when the active thread grows past its configured budget.

Cache stable, small instructions when supported, but measure cache-read charges. Do not assume cached context is free. Record `input_tokens`, `cached_input_tokens`, `output_tokens`, spend and completed gates without double-counting cached tokens already included in the provider’s input total. Report repeated-context overhead and billed tokens per accepted gate.

If a hard ceiling is reached, save the work and its precise continuation state. Do not launch another agent or silently reset the cost counter. A budget stop is incomplete work and must be reported as such.

## 13. Coding-agent execution prompt

> Implement the MOM Inc Three-Head Procedural ASCII Avatar described in this document. Begin by inspecting the actual live MOM/Bestiary repositories and their instructions. Preserve the working speech system and render pipeline. Establish the exact compatibility map before changing integration code.
>
> Generate the character entirely from code: one bust, three neck/head branches, logo-faithful bob and glasses, stable facial topology, independent mouth morphs and a reproducible glyph atlas. Complete the silhouette and mouth rig before polishing dense ASCII shading.
>
> Build subject-only GPU tone/structure shading with an opaque purple underfill, protected glasses/lips, continuous dark outline and narrow pale rim. Preserve independent geometric alpha. Export transparent RGBA through the existing verified route, and allow the background to change without disturbing speech or shading.
>
> Implement the inspected Bestiary adapter, audio-playhead scheduling, head routing and obsolete-cue rejection. Do not claim the proposed internal shape names already exist upstream. Use the five vowel-oriented targets plus closure and consonant poses in Section 7, with a documented mapping from the actual provider.
>
> Work through Gates 0–6 and provide the acceptance evidence. Keep routine fixes autonomous within the existing authorization and Section 12 budgets. Do not stop after a neutral preview or after adding an ASCII filter: the completed result includes three functional speech rigs, background resilience and working stage integration.
>
> The handoff must state what changed, how to launch it, measured timing/resource results, the exact integration contract, any unmet gate and the next concrete step. Keep the handoff in Markdown. Never claim a test, source inspection or performance result that was not actually completed.

## 14. Research sources

Primary project documentation and author sources were reviewed on **25 November 2026**. Repository revision and compatibility must be pinned during implementation.

- **[S1] Structure-based ASCII Art — Xu, Zhang and Wong, SIGGRAPH 2010.** [Author’s paper page](https://ttwong12.github.io/papers/asciiart/asciiart.html). Research basis for structural character matching; not an implementation license grant.
- **[S2] AcerolaFX.** [Author’s ASCII release notes](https://github.com/GarrettGunnell/AcerolaFX/releases), [repository](https://github.com/GarrettGunnell/AcerolaFX), [MIT license](https://github.com/GarrettGunnell/AcerolaFX/blob/main/LICENSE.md). Edge-aware behavior verified from the release description; the exact ASCII shader source was not inspected in this research pass.
- **[S3] osASCII.** [Repository](https://github.com/michael-sacco/osASCII), [MIT license](https://github.com/michael-sacco/osASCII/blob/main/LICENSE). Unity URP ASCII implementation reference; compatibility with the user’s checkout is untested.
- **[S4] GarrettGunnell/Post-Processing.** [Repository and implementation caveats](https://github.com/GarrettGunnell/Post-Processing), [MIT license](https://github.com/GarrettGunnell/Post-Processing/blob/main/LICENSE.md). Conditional built-in-pipeline reference.
- **[S5] Unity Mesh.AddBlendShapeFrame.** [Official API documentation](https://docs.unity.com/en-us/engine/6000.5/script-reference/unityengine/mesh/addblendshapeframe). Procedural morph creation and delta-array requirements; use documentation matching the installed version.
- **[S6] uLipSync.** [Repository and calibration documentation](https://github.com/hecomi/uLipSync), [MIT license](https://github.com/hecomi/uLipSync/blob/main/LICENSE.md). Optional calibrated runtime/prebaked analysis.
- **[S7] Rhubarb Lip Sync.** [Repository and mouth-shape definitions](https://github.com/DanielSWolf/rhubarb-lip-sync), [license and dependency notices](https://github.com/DanielSWolf/rhubarb-lip-sync/blob/master/LICENSE.md). Recorded-audio cue generation and adapter reference.
- **[S8] Unity AudioSettings.dspTime.** [Official API documentation](https://docs.unity.com/en-us/engine/6000.0/script-reference/unityengine/audiosettings/dsptime). Audio-system clock.
- **[S9] Unity AudioSource.PlayScheduled.** [Official API documentation](https://docs.unity.com/en-us/engine/6000.0/script-reference/unityengine/audiosource/playscheduled). Scheduling against that clock.
- **[S10] KlakSpout.** [Repository and output requirements](https://github.com/keijiro/KlakSpout), [license](https://github.com/keijiro/KlakSpout/blob/main/LICENSE). Windows Direct3D video sharing, format and alpha controls.
- **[S11] Unity–OBS Alpha Workflow Sample.** [Author’s workflow documentation](https://github.com/keijiro/Unity-OBS-AlphaWorkflowSample). Alpha-capable texture capture, preservation settings and post-processing cautions.
- **[S12] Unity URP rendering documentation.** [Custom render-pass workflow](https://docs.unity.com/en-us/engine/6000.6/manual/render-pipelines/universal-render-pipeline/customizing-urp/custom-rendering-pass-workflow-in-urp), [URP asset and Alpha Processing reference](https://docs.unity.com/en-us/engine/6000.0/manual/render-pipelines/universal-render-pipeline/urp-reference/universalrp-asset). Match the checked-out project’s version.
- **[S13] p5.asciify.** [Repository](https://github.com/humanbydefinition/p5.asciify). Archived WebGL comparison/reference; not selected as a production dependency.
