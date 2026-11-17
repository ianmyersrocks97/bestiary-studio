# Clean cutouts and continuous rehearsal, 0.3.0

Target: `D:/Bestiary-Studio/build/BestiaryStudio.exe`, local branch `main`, no remote or public URL. This is a local rehearsal build. Original source sheets and supplied PDFs remain unchanged.

## Clean character assets

All eight characters have separate transparent PNGs in `production/clean-character-cutouts-v1` and `UnityProject/Assets/Resources/Performances/Cutouts/v1`. The named export ZIP is `production/Bestiary-clean-character-cutouts-v1.zip`. Background paper, sheet furniture, labels and yellow oval backplates were removed using the built-in image generation edit tool. Each character's own colors, light fills, outlines and attached props were retained, including Crypto Christ's coin halo. Prompts and source/output provenance are in `cutout-provenance.json`; alpha statistics are in `cutout-alpha-check.json`.

All eight were inspected on a checkerboard and individually in the built native Director over scenery. Prompt Emperor and NFT Necromancer were also inspected in the separate Program output. Whole silhouettes, feet, crowns and props fit the stage. Legacy expression/mouth textures are no longer referenced, so a reaction cannot restore the old backplates. New cutout canvases need registered facial layers before facial or phoneme animation can be claimed.

## Rehearsal behavior

- Start Show explicitly opens Program and starts local speech; application startup remains paused and silent.
- Cast and locations use shuffle bags. Four shared, temporary sound-rich sentences replace the absent quote bank, as Ian requested. Characters add location details and react to continued host silence with escalating and varied emotions.
- Completed native playback acknowledgements schedule silence reactions. Missing or muted Program output is not counted as an ignoring host. Caller/location changes, pause, hangup, interruption and host speech invalidate stale output.
- The existing MOM Kokoro runtime uses the established `bf_isabella,bf_isabella,bm_lewis` blend at the established base pace, with modest delivery changes. It runs on CPU with cached local weights. No voice enrollment is needed for this temporary delivery.
- Typed host questions reach the selected local Ollama model with character, location and heard-history context. Opt-in hands-free capture adds microphone speech detection, immediate local interruption, local transcription and automatic submission. Manual record/review/send remains available.
- Whole-cutout motion supplies walking and body reactions. Caller changes preserve walking; STOP freezes route/gait/camera movement. These are cutout performances, not completed layered facial rigs.

## Checks observed

The final Unity build succeeded. All **33 worker tests** passed; the launched CLI HTTP smoke and `git diff --check` passed. Tests include the silence/emotion cycle, no-repeat shuffle, playback completion, old-result rejection, host presence, real question context, quote provenance, caller changes during speech, pending-answer cancellation and starting the show on an already connected call.

The actual built EXE was restarted with isolated `BESTIARY_DATA_DIR=D:/temp/BestiaryShowQA/native-data`. Native queue -> ringing -> answer -> connected, typed question -> contextual reply, Start Show, next caller, next location, anger cue, pause and hangup were observed. After the final motion fix, native Next Caller retained STOP WALK and new caller/location artwork. All eight clean cutouts rendered in the final build. Director remained private; Program contained scenery and the character.

The isolated rehearsal was closed, and the final EXE was reopened with its normal application data. Its connected, paused, silent startup and clean Venture Vulture preview were observed. The app was left open in that state for Ian.

Real MOM speech was synthesized and played by the built Program. Its logs record start and completion for 249,600- and 307,200-sample segments in distinct caller sessions, followed by heard acknowledgements and an automatic silence reaction. A separate real MOM smoke WAV is 24 kHz mono PCM16, 97,200 samples / 4.05 seconds; cold synthesis took 17.39 seconds. A real installed-model short request took 4.203 seconds cold. These are individual observations, not latency acceptance statistics.

Evidence is retained under `D:/temp/BestiaryShowQA`, including `program-final.log`, `director-candidate.log`, `first-native-program.log`, `MOM-voice-smoke.wav`, and `clean-cutout-checkerboard.png`. Build/package hashes and source preservation checks are recorded in `candidate.json`.

## Remaining acceptance

Physical microphone/hands-free speech and acoustic voice quality need Ian's actual microphone/headphone rehearsal. Echo cancellation, registered facial layers and phoneme lip sync, original character voice recordings, OBS capture, installer/private runtime packaging, measured interruption/interview latency and 20-30 minute offline endurance remain open. A canceled synthesis result is rejected immediately, but its local CPU computation can occupy the renderer until its bounded completion/timeout. The previous Nemotron approval covered an earlier preview; it does not approve this build.
