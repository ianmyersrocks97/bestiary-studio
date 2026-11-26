# Anchor contract (conductor, 2026-11-25)

Owner decisions on 25 Nov:
- Swag Sniffer gets a local Kokoro deep, relaxed voice.
- MOM Channel Surf may be edited and restarted once tested.
- Plan defaults apply: alternate dogs with a random first, templated cached lines, calm loop for missing expressions, basset loops shown as a rectangle (no alpha).

## Shape: Channel Surf owns the anchor layer, and the Bestiary worker stays untouched

Channel Surf's `CharacterCallBridge` already rings callers, watches status and launches the next one. Its overlay (browser source, full canvas, right half free) already sits in the OBS scene "Bestiary Calls". The anchor layer is added there:

`IDLE → (scheduler picks caller) → INTRODUCING (overlay plays dog intro clip with audio, centre-right emphasis) → ring/answer exactly as today → LIVE (dog silent loop in top-right PIP) → call ends → CLOSING (overlay plays same dog's outro clip) → COMPLETE → existing gap timer → next`

- Dog clips are pre-rendered: lip sync, audio and corgi captions are baked in. There is no runtime rendering, no LLM call and no extra STT.
- The next ring waits for COMPLETE or a bounded timeout. Manual controls always win.
- A single flag turns the layer off and restores today's behaviour exactly.

## Manifest: `D:/Bestiary-Studio/dogs/manifests/anchors.json` (written by the renderer, read by Channel Surf)

```json
{
 "schema": "bestiary.anchors.v1",
 "media_root": "C:/dogs-work/anchors",
 "anchors": {
  "swag_sniffer": {
   "display_name": "Swag Sniffer", "technical_id": "swag_sniffer", "voice": "kokoro:<voice id>",
   "pip_loop": "pip/swag_sniffer_trucker_cap_480p.mp4",
   "intros": {"<canonical_id>": [{"file": "intro/swag_sniffer/<canonical_id>_1.mp4", "duration_s": 5.2, "caption": "..."}],
              "_generic": [{"file": "...", "duration_s": 4.0, "caption": "..."}]},
   "outros": [{"file": "outro/swag_sniffer/1.mp4", "duration_s": 2.8, "caption": "..."}]
  },
  "cortisol_corgi": {"display_name": "Cortisol Corgi", "technical_id": "dog_02", "voice": "bark_caption", "...": "same keys"}
 }
}
```

- All file paths are relative to `media_root`.
- Clips are 1280x720 H.264, 30 fps, AAC, with `+faststart`. `pip_loop` is silent and seamless, 854x480.
- `<canonical_id>` is the caller key the Bestiary call packages use (`packages/character-calls.json` / `featured-calls.json` `canonical_id`).
- `_generic` intros say no name and are the fallback.
- Captions hold the line's text. For the corgi they are also burned into the clip.
