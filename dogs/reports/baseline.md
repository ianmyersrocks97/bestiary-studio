# G0 baseline — dogs on Bestiary Studio (2026-11-25)

Repo D:/Bestiary-Studio, branch `w/dogs` (from main 83b830a). main's working tree carries ~1.4k lines of
UNCOMMITTED Phase Two (0.8) work from another lane, last touched 2026-11-17. Never commit or revert those files;
commit only `dogs/` (and any file you add) on `w/dogs`.

## Photos (verified)
- 137 uploads, hashed in `dogs/manifests/photos/uploads.json`; originals `dogs/source-private/originals/<label>.jpg` (gitignored).
- `swag_sniffer` (basset hound) = 85 photos (batch 2). `dog_02` (corgi) = 52 (batch 1). Identity checked visually on contact sheets.
- Plan-listed but not uploaded: hound 7423 7436 7513 7520 7547 7549; corgi 7559 7560 7571 7574.
- Neutral picks: swag_sniffer **7553** (lying frontal, paws forward, full ears); dog_02 **7465** (frontal, upright ears, closed mouth, ruff).
  Mouth references: corgi 7435/7443/7444/7530 (open), hound 7521–7524 (parted), 7475 (howl).
- Costume/table videos: NOT found on disk. G2/G5 wardrobe blocked until Ian supplies them; G1/G1B do not need them.
- Cutouts: `python -I dogs/tools/cutout.py <labels>` (rembg isnet-general-use, CPU) -> `dogs/work/cutouts/`.

## Interfaces to reuse (file:line from discovery)
- Register (source mode): `POST /v1/art/custom` (art_derivatives.py:481, PNG only) -> `POST /v1/art/derive`
  (prepare_derivative :366; kind=character body, kind=item mouths) -> `POST /v1/art/add-caller` (server.py:1377,
  art_runtime.py:490; derivative_id, persona <=1200, reviewed=true; transparent, no edge contact).
- Rig: `POST /v1/art/rig` (server.py:1333, art_rig.py save_rig :370, validate :132). mouth/left_eye/right_eye normalized
  [x,y,w,h], jaw_gain 0..2, blink, reviewed, viseme_frames (AI,E,O,MBP,FV,L,TH,REST) -> lip_sync_mode "phoneme".
  Viseme sprites MUST be kind=item derivatives of the SAME source PNG as the body (shared mouth libraries are human-only).
  No sprites -> audio_envelope jaw deformation (SourceFaceRig shader, _Level/_Gain). Example: scripts/prepare_facial_demo.py.
- Voice: MOM Kokoro (worker/mom_voice.py MomVoice.synthesize, host mom_voice_host.py), phoneme timeline via
  worker/phoneme_timing.py build_timeline {start_ms,end_ms,phoneme,viseme}. Per-character pace: CHARACTER_PACE (mom_voice.py:20).
  scripts/verify_phoneme_audio.py shows direct synth of arbitrary text -> WAV + timeline.
- Speak path in app: Performance._speak (performance.py:485) = engine.synthesize_phrase + publish_audio. No "say text" route.
- Lifecycle: POST /v1/command queue/answer/end/interrupt; GET /v1/state, /v1/program. Worker: `python worker/server.py
  --token-file X --runtime-info Y --rehearsal --data-dir D`. Tests: `python -m unittest discover -s worker/tests`.
- Output: Program window 960x1080 opaque, 9:16 panel; OBS window capture + overlay http://127.0.0.1:8778/overlay.html.
- Persona/memory: sqlite per character_id; PUT /v1/character-context (X-Character-Id).
