# Native continuation, 2026-11-16

Target: `D:/Bestiary-Studio/build/BestiaryStudio.exe`, local `main`, no remote/public URL. Unity 6000.6.8f1 Windows player, Python 3.11 worker. This continues the reviewed silent preview; it is not a finished broadcast release.

## Delivered

- Native Prepare screens for installed model/profile discovery, saved setup and explicit probes; cached local Faster Whisper discovery without loading it on startup.
- Typed conversation and bounded microphone recording, local CPU transcription, review-before-send, and private readiness refresh.
- Original performance reference recording and local WAV save, corrected transcript and Voicebox 0.5.0 enrollment; Unicode metadata supported.
- Explicit voice-rehearsal opt-in; authenticated Program-only WAV playback with a Program AudioListener, sample-clock completion acknowledgment, mute and interrupt. Silent mode remains silent. Segment identity survives unrelated cues and rejects obsolete sessions/turns.
- Persisted episode topic/reason/brief, editable character persona/memory, heard history, profile mappings, eligible callers, DND, timeout and cooldown.
- Runtime art-crop preview/save/reset, shared by Director and Program without rebuilding. Art remains unapproved source imagery.
- Quick-use and OBS configuration guide: `docs/desktop/quick-use.md`.

## Observed checks

Parent ran all 24 worker tests successfully (3.551 seconds) and the launched CLI HTTP smoke on the finalized source. `git diff --check` passed. Source/packaged server SHA-256 matched. The final native rebuild completed successfully; launcher EXE bytes alone do not identify a Unity code change, so candidate.json also hashes Assembly-CSharp and data.

Actual target EXE ran outside Editor with isolated `BESTIARY_DATA_DIR=D:/temp/BestiaryNativeQA/data`; its owned worker and separate Program were observed. Native Queue -> ringing -> Answer -> connected passed. Program showed only scenery/source character, with no private transcript, setup or diagnostics. Director labels were inspected after fixing punctuation corruption.

A deterministic loopback **QA tone fixture**, not a real character voice or language model, exercised the built Program pipeline. A completed 19,200-sample segment produced one heard entry. A 96,000-sample segment survived a reaction cue and was acknowledged once. The native Interrupt button stopped a 288,000-sample segment in progress, cleared its public identity, and left heard count unchanged; its start log has no completion log. This demonstrates sample-clock delivery/cancellation, not acoustic latency or voice quality. Timing below 200 ms was not measured.

Silent mode produced private text with no segment and no heard entry. Native Save Character persisted a test memory; Native Save Crop wrote the per-character JSON. After closing Director (which closed its owned Program/worker) and restarting the actual EXE, selected model, profile, topic, memory, three completed heard entries, DND, disabled arming and crop were restored. The native readiness display updated after real transcription and an explicit fixture-model probe.

Parent reproduced timeout -> immediate repeat ringing; the worker now applies persisted cooldown after timeout/decline/end. Final live HTTP check queued an eligible caller, expired it after five seconds, and rejected the immediate repeat. DND and disabled arming were restored in test data.

The real cached Faster Whisper small.en model transcribed the 5.4-second offline QA speech clip exactly: `This is a transcription test. The purple emperor walked down the street.` Direct CPU int8 initialization took 0.985 seconds and transcription 2.359 seconds. The actual authenticated player-worker transcription endpoint also returned those words and marked transcription ready. This used a generated test WAV, not physical microphone speech.

The installed Voicebox 0.5.0 server accepted a WAV/reference transcript through the new worker enrollment route in an isolated database, preserving a Unicode name and one reference sample. No synthesis model was loaded and no original character voice was approved. Voicebox's list endpoint reported sample_count=1, while its profile-detail endpoint reported 0 for the same stored sample; the explicit samples endpoint confirmed the row. The original user Voicebox database initially had zero profiles/samples and was not changed.

The existing Ollama Qwen3.5 9B model was explicitly tested without replacing an active model. Cold inference timed out at 40 seconds and was canceled; a subsequent warm tiny request returned `OK` in 8.625 seconds. This fails the design's 2-second median/4-second p95 target and does not validate interview latency. Product discovery never loads it automatically.

QA artifacts were kept under `D:/temp/BestiaryNativeQA`; test persona/profile/history stayed outside normal application data. The task-owned tone backend and isolated Voicebox server were stopped. The normal target was reopened using its default data directory.

## Remaining gates

Original character performances and compatible local cloning weights still need setup/audition. Voice quality, physical microphone capture, continuous listening/VAD, echo cancellation, partial-word timing and phoneme lip sync remain unverified or unfinished. The current transcription workflow is record -> review -> send. With no word timings, only completed playback segments are remembered; interrupted partial segments are omitted conservatively.

Source crops do not supply transparent layered rigs, closed-mouth states, approved views, authored gait or finished painted routes. Package import/rig editing, pinned private runtime/installer, automatic dependency provisioning, OBS capture, offline unscripted interviews and 20-30 minute endurance/performance gates remain open. The earlier Nemotron review applies to the previous preview; it does not certify this continuation.
