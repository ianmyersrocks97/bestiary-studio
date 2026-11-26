# Anchor checkpoint, step 1 (2026-11-25)

Full evidence: `D:/Bestiary-Studio/docs/live-call-runtime-report.md`. Nothing implemented.

## Verified facts

- Engine: Unity Program window + Python worker (`worker/server.py`) + local Ollama. Dialogue model requested and observed: `myr5-hold-local:latest` (qwen35, 9.0B Q4_K_M, local llamacpp, no cloud, no fallback). STT: faster-whisper small.en on CPU. Caller voices: Voicebox Qwen TTS 0.6B clones (37 profiles). MOM's intro line: Kokoro.
- The automatic scheduler is not in this repo: `CharacterCallBridge.tick_lines/_ring` in MOM Channel Surf (`...Documents/Codex/Apps/MOM Channel Surf/character_calls.py:305/326`) rings the next caller after a gap (default 60 s) once status leaves preparing/incoming/active. The worker (`CharacterCallController`, `character_calls.py`) emits `character_call.incoming|active|answer|end`.
- The worker already has an intro slot: the MOM announcement (`announcement_audio`, played by `PlayCharacterRingtone`, StudioCharacterCalls.cs:134) plays before the ring and the coroutine waits for it.
- There is no outro slot: `hangup -> end -> sync` goes straight to `ended`, and the next ring only waits for the gap timer.
- Latency is the main risk: a live Voicebox clone line took ~33 s to first audio (n=2); first LLM token was 1.5 to 3 s warm, 47 s cold (worker timeout is 18 s, so a cold model fails the turn). The caller path hides this by pre-synthesising lines in `prepare`; dog intro/outro audio must be cached the same way.
- GPU: 5.4 GB used idle, 10.8 GB with the 9B model loaded, up to 15.8 of 16.3 GB when Ollama and Voicebox are both active. No headroom for a heavy extra decode; CPU was ~70% busy at baseline.
- OBS: running, collection "Bestiary Studio Part 2", scene "Bestiary Calls" 1920x1080@30: Host Mic, Bestiary Program Video (window capture of the 960x1080 Program, off while idle, toggled by the MOM OBS adapter), Program Audio, MOM INK Overlay (browser source on :8778, full canvas), LocalVocal Subtitles (text source fed by the mic). The right half of the canvas is the overlay, so the dog PIP belongs in the overlay (or a new OBS item), not Unity.
- No caption layer exists for calls. `LocalVocal Subtitles` belongs to the mic plugin; `.takeover-caption` is takeover-only; `say_loop.py --subtitle` burns captions into a pre-rendered clip.
- Cortisol Corgi (verified owner direction 25 Nov): he is super nervous and speaks really fast in his own dog language, so he always needs subtitles. Matches the locked 24 Aug voice: Ian's dog noises, grain-reversed, barks, growls, whines; no TTS. Recipe: `corgi-barks.py` plan tokens + `corgi-voice.py fit()` for sizing to caption length. Sounds in `D:\MOM Rig\assets\corgi-sounds`.
- Sag Sniffer ("Swag Sniffer"): no voice exists anywhere (intro v3 silent, no profile, page spec only says "Sag's voice").
- Dog assets: corgi has 4 alpha loops (2 good calm, 1 gesture, 1 weak) + a bark talking loop; basset has 3 mp4 loops (no alpha, 1 weak) and no talking loop. Photo rigs are `draft`, mouth visemes only, and live only in `C:/dogs-work/data` (the owner's worker has no dogs). No expression clips exist for any of AMUSED, SKEPTICAL, SURPRISED, CONCERNED, CONFUSED, INTERRUPTED; listening states can only reuse the calm loop.

## Decisions needed from the owner

1. Sag Sniffer voice: a cloned/TTS voice (which?), a stylised dog vocalisation like the corgi with captions, or a recorded take. Without this he cannot introduce or close.
2. Where the dog window lives: inside the MOM overlay browser source (recommended; needs edits to files outside this repo, in MOM Channel Surf) or a new OBS scene item driven by the OBS adapter.
3. Approve touching MOM Channel Surf `character_calls.py` / `server.py` / `character-calls.js` (outside `D:/Bestiary-Studio`), since the scheduler and overlay live there.
4. Rotation: alternate with a random first dog (the plan's proposed default) or fixed per caller type.
5. Are intro/outro lines templated (cached, short, e.g. "Next caller: <name>") rather than LLM-written? Recommended, because live synthesis is ~30 s.
6. Basset visuals: ship with the three mp4 loops (no alpha, rectangular window) or key them first; drop the weak `white_cap` and `pink_robe` loops.
7. Whether missing expressions may fall back to the calm loop for launch (plan allows it), with only the corgi `brown_robe` wave as an excited stand-in.

## Recommended smallest path for steps 2 to 6

2. Registry: one JSON (`dogs/manifests/anchors.json`) listing per dog: loop files, voice kind (`bark_caption` or TBD), caption flag, and the neutral loop; validate files exist on startup, missing states map to neutral. No new engine.
3. Lifecycle (worker, `character_calls.py`): store `anchor[call_id]` at `receive` incoming; add status `closing` in `sync` for managed calls with a bounded timeout and a single `character_call.complete`; add `closing` to MOM's busy checks (`tick_lines` and `character_call_busy`). Intro reuses the announcement slot.
4. Voice cues: pre-generate in `prepare` (same thread as the greeting): corgi bark track + caption text sized to the line; basset per decision 1. Serve via a new `/v1/character-call/anchor/<call_id>/<intro|outro>` like the announcement route; Unity plays it in `PlayCharacterRingtone` and a short outro coroutine, mutes it during LIVE.
5. Composition: overlay layer in `character-calls.js` driven by `state.anchor` (dog, loop URL, caption, mode intro/pip/outro), top-right 480x270 PIP; loops served as silent video. Intro/outro centre emphasis via CSS transform. Preserve the Program capture and left panel unchanged.
6. Reactions: start minimal: IDLE/listening calm loop, one excited stand-in; subscribe to `GET /v1/character-call/events` plus `state.host_speaking` / `reply_status`, with cooldowns from the plan. Add events only if the poll cadence is too coarse. Expression clips are a separate capture task.

Safety: all work stays in `dogs/`, `docs/live-call-runtime-report.md` and (after owner approval) the MOM files; never commit the other lane's dirty files; keep the owner's live Director untouched while testing on an isolated `--data-dir`. Test with models warm and Voicebox idle, and pre-warm Ollama (cold start exceeds the 18 s timeout).
