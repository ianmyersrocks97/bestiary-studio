# Saved-art runtime API

All endpoints use the existing loopback worker bearer token. Runtime preparation persists in the selected ENGINE data directory at `art/runtime.json`; it is not stored in the source tree. Asset paths in catalogs and derivative manifests are portable paths relative to the common asset root.

Version 0.6 extends the reviewed `rig` on each runtime character with optional `viseme_frames:[{viseme,artifact_id,sha256}]`. Families are AI, E, O, MBP, FV, L, TH and REST, at most one binding each. Rigs live in `rigs/manifest.json` under the common asset root and verify original/body/mouth-sprite hashes. Assigned rigs use `lip_sync_mode:"phoneme"`; legacy rigs remain `audio_envelope`. Original record identities remain valid. Derivative `rig_approved` remains separate from facial review. Invalid rigs are omitted with a private issue while bodies/scenes remain available. Mouth sprites use derivative kind `item`, require transparent pixels and must belong to the body's exact source sheet.

`GET /v1/program` includes the current audio segment's `phoneme_timing:[{start_ms,end_ms,phoneme,viseme}]` and `timing_source` (`kokoro_pred_dur` or `unavailable`). Times are ordered model-duration predictions in milliseconds relative to the emitted WAV, bounded to 8,192 events, not forced alignment. Chunk offsets use exact sample counts and optional pitch resampling scales the full timeline. Program binds metadata only after revalidating the fetched audio's session/turn/sequence/character/segment, and selects shapes using `AudioSource.timeSamples`. Canceling or replacing audio invalidates its timeline. Missing metadata or speech-shape bindings use envelope motion; REST is neutral/closed. Providers without model timing continue working.

| Method | Path | Purpose |
|---|---|---|
| GET | `/v1/art/status` | Fast actual catalog counts, mode and private issues; not a full PNG scan on each poll |
| GET | `/v1/art/catalog` | Official/custom source entries, scene versions, derivative metadata |
| GET | `/v1/art/runtime` | Prepared callers and the CURRENT selected scene's four normalized layers |
| GET | `/v1/art/file/<artifact_id>` | Hash-checked registered PNG, maximum 16 MiB |
| POST | `/v1/art/configure` | `{asset_dir}`; PUT also supported |
| POST | `/v1/art/import` | `{characters_path,locations_path,interiors_path}`; quick asynchronous job |
| GET | `/v1/art/import/status` | Job status, progress, errors and completed asset/scene counts |
| POST | `/v1/art/custom` | `{path,display_name}`; unchanged custom PNG registration |
| POST | `/v1/art/derive` | `{asset_id,crop:[x,y,w,h],mask,kind}` |
| POST | `/v1/art/segment` | `{asset_id,tolerance?,min_area?,padding?,max_regions?,grid?:{columns,rows}}`; returns normalized top-left candidate crops and pixel bounds |
| POST | `/v1/art/rig` | `{derivative_id,mouth:[x,y,w,h],left_eye?,right_eye?,jaw_gain?,blink?,reviewed:true,mouth_frames?:[{artifact_id,threshold}],viseme_frames?:[{viseme,artifact_id,sha256?}]}` |
| POST | `/v1/art/add-caller` | `{derivative_id,persona,reviewed:true}` |
| POST | `/v1/art/activate-scene` | `{scene_id,overrides:[{section,artifact_id,x,y,w,h,travel}]}` |
| POST | `/v1/art/source-mode` | `{enabled:bool}`; PUT also supported |

`crop` is normalized TOP LEFT. `mask` is `{"mode":"none"}` or `{"mode":"edge_connected","color":[r,g,b],"tolerance":0..100,"feather":0..2}`. Expert derivative preparation also supports label erasure, component cleanup and alpha edge fades; see asset-derivatives.md. Character/environment kinds are separate. Derivative review flags remain distinct from caller registration and rig approval.

Callers receive deterministic UUIDs from canonical identity, source version and derivative ID. Display names come from indexed sources. Custom sources keep their own namespace, and uncertain/unnumbered identities retain the supplied names. Registered source callers receive complete Engine/Store/context entries immediately and at restart. A source character can enter the existing Queue/Answer pipeline in rehearsal; rig/voice readiness is not fabricated.

Scene bindings validate canonical ID, display name, source ID and role against the actual catalog. Overrides must derive from the corresponding exact source asset. B needs actual alpha==0 pixels; an RGBA channel alone is insufficient. A/C/D may be opaque. All coordinates are finite normalized floats: x/y within -2..2, width/height within (0,4], travel within 0..2. Duplicate or unknown roles are rejected.

Default layout: D=(0,0,1,.25), A=(0,.14,1,.72), C=(0,.82,1,.18), B=(0,.72,1,.28), with travel ratios .08/.3/.75/1.1 respectively. Rendering order is D ? A ? C ? character ? B. Source mode limits cast and location shuffling to valid prepared entries. Mode transitions stop/invalidate the old call, clear pending choices and reset shuffle bags; definitions remain saved. Restart restores source eligibility without starting audio. Engine and runtime locks use one consistent order.

`--source-demo` is used by the native launcher for first-run setup from the reviewed portable `packages/art-demo.json`. Every binding is validated before preparation is written. Existing runtime files prevent re-seeding. Missing/corrupt source state produces private issues and a source stage without unrelated substitutions.

The source root uses explicit saved configuration, then `BESTIARY_ASSET_DIR`, then `<engine_root>/assets/bestiary`. Configure is refused during an import. Jobs and statuses belong to each runtime; a second import while one is running returns 409. Catalog publication remains atomic. Full CRC, PNG decode, dimensions, source hashes and scene checks run during import or via `scripts/import_art_packages.py --verify`; normal status polling reports catalog state without repeatedly decoding all originals.
