# Live call runtime report (step 1: audit + baseline)

Date: 2026-11-25. Audit only; no anchor code written. Rule: `unknown` = not verified. No keys, auth headers or transcripts are recorded here.

Line numbers refer to the working tree as it stood on 2026-11-25 (it carries another lane's uncommitted Phase Two code, preserved on `snapshot/phase2-dirty-20261125`), so they can differ from HEAD for `worker/server.py`, `worker/performance.py`, `StudioShow.cs`.

## 1. Code identity

| Item | Value |
|---|---|
| Repo / branch / HEAD | `D:/Bestiary-Studio`, `w/dogs`, `b604c1a` (dogs commits on top of main `83b830a`). 218 dirty/untracked entries belong to another lane (Phase Two 0.8); not touched. |
| Launch entry (owner) | `D:\Bestiary-Studio\build\BestiaryStudio.exe` (no args). It spawns the worker `python worker/server.py --rehearsal --source-demo --port 0 --token-file <tmp>/token --runtime-info <tmp>/runtime.json` and a second `BestiaryStudio.exe --program --session <tmp>` (the Program window). Note: the owner restarted the Director at 16:34 (pid 31280 became 31072); both runs had identical command lines and settings. Data dir = default `%LOCALAPPDATA%/BestiaryStudio`. |
| Worker | `worker/server.py` (HTTP, `Engine`:322, `make_handler`:959, `command`:540, ticker :1463), `worker/performance.py`, `worker/character_calls.py`, `worker/call_assets.py`, `worker/conversation_stream.py`, `worker/mom_voice.py`. |
| Renderer | Unity IMGUI app, `UnityProject/Assets/Studio.cs`, `StudioCallPresentation.cs` (Program panel), `StudioCharacterCalls.cs`, `StudioContinuation.cs` (audio fetch/ack), `StudioHandsFree.cs` (mic), `StudioShow.cs` (show buttons). |
| Automatic scheduler | NOT in this repo. It is `CharacterCallBridge.tick_lines` / `_ring` in `C:\Users\ianmy\Documents\Codex\Apps\MOM Channel Surf\character_calls.py` (the MOM Channel Surf server on :8778, `server.py:52`). The worker only reacts to its `character_call.*` events. |
| Overlay | `http://127.0.0.1:8778/overlay.html` (MOM Channel Surf). `character-calls.js` there polls `/api/state` and shows the incoming/on-air card. |

## 2. Dialogue AI

| Field | Observed |
|---|---|
| Provider/backend | Local Ollama, `http://127.0.0.1:11434`, runner `llamacpp`. Code: `Ollama` class (server.py:181); streaming call `stream_phrases` -> `POST /api/chat` (conversation_stream.py:107), `stream:true`, `think:false`, `keep_alive:"30m"`, `num_ctx 4096`, `num_predict 160`, prompt limited to 6000 chars. |
| Requested model | Owner's worker `/v1/settings`: `ollama_model = myr5-hold-local:latest` (only model in `ollama list`, 5.6 GB, modified 5 weeks ago). Both owner sessions (before and after the 16:34 restart) report the same. |
| Observed model | My isolated worker with the same setting: Ollama `/api/ps` during the turn listed `myr5-hold-local:latest`, family `qwen35`, 9.0B, Q4_K_M, `size_vram` 5.34 GB, `context_length` 4096, 100% GPU. Direct `/api/chat` reply metadata `model` = `myr5-hold-local:latest`. Requested and observed match. The Ollama build identifier of the "myr5-hold-local" fine-tune (base weights) = `unknown`. |
| Fallback | None in code. If `ollama_model` is empty it picks the first discovered model (server.py:414); on failure the turn becomes `reply_status=failed`, `last_error=generation_failed` (server.py:917). No cloud route exists. |
| Cold start finding | 18 s HTTP timeout (conversation_stream.py, `timeout=18`). With the model unloaded, the first request took 47 s (21 s prompt eval) and the worker turn failed `generation_failed`. Warm: 80 to 130 ms first token in isolation. |
| Who speaks without the LLM | In a managed (automatic) call, scripted "belief pitch" lines and the farewell come from `character-beliefs.json` via `CharacterCallController.pitch/farewell` (character_calls.py:231/242), pre-synthesised in `prepare` (:276). The LLM only answers real host speech (`submit_text`, server.py:677). |

## 3. Speech recognition

faster-whisper `small.en`, CPU, int8 (`FasterWhisper`, server.py:237/251, model path from `%USERPROFILE%/.cache/huggingface/hub/models--Systran--faster-whisper-small.en`). Unity `StudioHandsFree.cs:66-80` records the host mic ("Desktop Microphone (Wireless ME RX)" configured), VAD in Unity, then `POST /v1/audio/transcribe` (server.py:1199), then `submit_text`. Literal hangup phrase "mom hang up" is checked before the model (character_calls.py:27, server.py:1228). The owner's worker health showed `transcription_ready: true`, `microphone_status: unavailable` (no hands-free session running at audit time). Separately OBS runs the LocalVocal plugin (ggml-tiny.en) feeding the "LocalVocal Subtitles" text source; that is OBS-side only and not wired to the worker.

## 4. Voice

| Voice | Path | Evidence |
|---|---|---|
| Callers | Voicebox (`voicebox-server-cuda.exe`, port 17493), Qwen TTS 0.6B clone per character. `voicebox_audio` server.py:264 -> `_synthesize_phrase` :828. Managed calls force `voice_backend=voicebox` (character_calls.py:344). | Voicebox `/profiles`: 37 cloned profiles (`Bestiary P-xxx / R-xxx`), engine `qwen`; `/models/status`: `qwen-tts-0.6B` loaded. Owner's `voice_backend=voicebox`. |
| MOM intro announcement | MOM Kokoro (`mom_voice.py`, child process in `D:\MOM Rig\backtalk\.venv`, Kokoro-82M CPU, voices bf_isabella / bm_lewis). Text "MOM Inc. Inbound call from <name>." (character_calls.py:468, `announcement_audio` :478). | Voice host log `%LOCALAPPDATA%/BestiaryStudio/voice/tmp/mom-voice/mom-voice-host.log`. |
| Cortisol Corgi (dog_02) | LOCKED 2026-08-24 (vault Supporting Cast): does NOT speak. Ian's own dog noises, grain-reversed, barks high 1.4x / low 0.72x, growls, whines, captions carry the words. Scripts `D:\MOM Rig\scripts\corgi-split.py`, `corgi-barks.py` (sounds in `D:\MOM Rig\assets\corgi-sounds\`: bark-01..17, growl-01..07, whine-01..02, huff-01, roomtone), `corgi-voice.py` (Kokoro grain-reverse variant, the rejected alternative). **Owner direction 2026-11-25 (verified via coordinator): he is super nervous and speaks really fast in his own dog language, so he always needs subtitles.** No existing Bestiary voice profile. The `dogs` branch has a bark-audio talking loop (`dog_02_barks_1.mp4`, audio `corgi_vocal.wav`) and a Kokoro-spoken test (`dog_02_1.mp4`, "Welcome back to the Bestiary..."), the latter contradicts the locked voice and must not ship. | files above |
| Sag Sniffer / "Swag Sniffer" (`swag_sniffer`, basset) | NONE found. Vault: scripts exist as text only (Sag Fortune Scripts 0821); Sag Intro v3 is silent (prompt says soundscape silence); Sag Sniffer Page Spec mentions "Sag's voice" but defines no voice; `sag_intro_h3.py` / `sag_site_clips_h3.py` are video-only (MiniMax H3). `OBS Library/Ready to Air/Sag Sniffer/Live 16x9/` has only the intro mp4. No Voicebox profile; none in `packages/voice-cast.json` / `characters.json`. | `unknown` whether Ian intends a human/clone voice for him. |

## 5. Routing and event sources

Real flow, by symbol (selection -> answer -> speech -> playback -> end -> next):

1. Select: MOM server `CharacterCallBridge._ring` (character_calls.py:326) picks `lines['next'][0]` or a random non-recent roster id, then `event({'event':'character_call.incoming', character_id, call_id=uuid4})` (:357) -> POST worker `/v1/character-call/event` (server.py:1165) -> `CharacterCallController.receive` (character_calls.py:498). Triggered by `tick_lines` (:305): lines `left>0`, `gap` (default 60 s) since free, and `air_free()` (server.py:52) true. Manual alternatives: Director QUEUE button (`prepare_character_call` command, server.py:552), "Start Show"/"Next caller" via `PUT /v1/performance` (`Performance.configure`, performance.py:142; `switch_character`:299) for the older non-managed show.
2. Prepare: `CharacterCallController.prepare` (:276) in a thread: preflight art, load Whisper, synthesise greeting/conversion lines/farewell in the caller's clone, then MOM announcement; `visuals_ready` (Unity `call_visual_ready`) -> `finish_preparation` (:333) -> `command queue` (server.py:561) -> status `incoming`.
3. Ring + announce: Unity `PlayCharacterRingtone` (StudioCharacterCalls.cs:134) plays the MOM announcement, waits for it to end, then loops the ringtone. OBS adapter (MOM server `OBSOverlayAdapter.tick`, character_calls.py:62) turns on the hidden "Bestiary Program Video" capture while status is incoming/active.
4. Answer: overlay ANSWER button (`character-calls.js` -> `/api/character-call`) or Director ANSWER -> `receive` `character_call.answer` -> `command answer` (server.py:569) -> `answered` (character_calls.py:370) -> `start_conversation` (:344): publishes the cached greeting audio. Call end time `end_at` = random between `call_min/max_seconds` of the belief book defaults.
5. Speech/transcript: host mic -> Whisper -> `submit_text` (server.py:677) -> `_generate` (:862) -> Ollama stream -> per-phrase `synthesize_phrase` (:818) -> `publish_audio` (:779). Between host turns `Performance.tick` (performance.py:439) speaks scripted pitches via `_speak` (:485).
6. Playback: Unity Program polls `GET /v1/program` every 100 ms, `FetchAudio` (StudioContinuation.cs:92) downloads the segment, plays, posts `playback_started`, then `acknowledge_playback` (server.py:716) which marks "heard" and calls `Performance.heard` (performance.py:356).
7. End: `CharacterCallController.tick` (character_calls.py:563): `end_at` reached, or farewell heard and >=90 s, or Program lease lost, calls `hangup` (:376) -> `command end` (server.py:596) -> `performance.stop` + `_invalidate` -> `sync` (:408) sets status `ended`, emits `character_call.end`, restores voice settings. Other ends: host says "mom hang up", overlay/Director end, decline/timeout.
8. Next: the MOM server polls `/v1/character-call/status` every 0.5 s (`_run`, :239); when status leaves preparing/incoming/active it sets `free_since`, and `tick_lines` rings the next caller after `gap` seconds if `left>0`. The only gate is the gap; nothing waits for any outro.

Event sources available: worker event log `engine.calls.events` (`character_call.incoming|active|answer|reject|end|error`, `emit` character_calls.py:398, `GET /v1/character-call/events?after=N` server.py:1002), `GET /v1/state` and `/v1/program` fields (`call_state`, `character_call.status`, `speech_sequence`, `audio_segments`, `reply_status`, `host_speaking`, `emotion`, `turn_id`, `phoneme_timing`), Unity logs "Bestiary audio started/completed".

## 6. Runtime behaviour

Controlled call: my own worker, `--rehearsal --data-dir C:/dogs-work/audit/data`, settings copied (`ollama_model`, `voicebox_url`, `voice_backend=voicebox`; no secrets), caller "Crypto Christ" (repo cast has only 8 characters; voice profile borrowed from `Bestiary P-073`, which is a different character, so identity is a test stand-in). Typed host line "Caller, what do you believe about the market today?" through `submit_text`. Mic/VAD/STT and Program playback were not in this path, so speech-end and playback-start stages are `unknown`.

| Turn | first_token | first_phrase | first_audio_ready (Voicebox clone) |
|---|---|---|---|
| warm, sample 1 | 1.55 s | 1.64 s | 33.3 s |
| warm, sample 2 | 3.09 s | 4.09 s | 32.6 s |
| other attempts | cold model: failed at the 18 s timeout; two turns during the owner's Director restart hit 9 to 12 s first token and `voice_generation_failed` |

Observed first audible response to a live host line therefore ~33 s (n=2), versus the worker's own target p50 1.5 s / p95 2.5 s (`latency_report`, server.py:809). The LLM is not the bottleneck; Voicebox Qwen clone synthesis (~28 to 31 s for one short phrase) is, with the GPU shared by OBS, Unity, Ollama 9B and the Voicebox. This is why the managed call pre-synthesises greeting/pitches/farewell in `prepare`. For anchors this means intro/outro lines must be cached ahead of the call. MOM Kokoro CPU latency for the announcement: `unknown` (not measured; the owner's host log showed Kokoro "pipeline ready").

Interruption/cancellation: `cancel_turn` (performance.py:219), `submit_text` while generating cancels and re-queues the host text (server.py:681), `interrupt` command bumps turn (server.py:707), every callback is identity-checked (session, character, turn, sequence), stale audio is rejected. Props can interrupt mid-phrase (`PropInterruptionManager`). Queue: one pending slot (`pending_slot_full`), `do_not_disturb`, cooldown 30 s per caller (`cooldown`), audio queue limit 16 segments, call lines list up to 20 ids. A manual `character_call_busy` / `playout_busy` check makes ringing wait while a video/takeover/lesson plays (`air_free`, MOM server.py:52,128).

Baseline at 16:30 to 16:36 with the owner's Director idle, OBS open, no call: CPU Ryzen 7 5800 (16 threads) ~70% average over 10 s (many background processes); RAM 64 GB total, ~35 GB available; GPU RTX 5070 Ti 16 GB: 31 to 35% utilisation, 5.4 GB used with no model loaded in Ollama (Voicebox ~2.1 GB, OBS, Unity). With the 9B model resident GPU memory rose to 10.8 GB, and to 15.8 of 16.3 GB while Ollama plus Voicebox were busy at once: essentially no VRAM headroom for a second model or a heavy dog video decode. I unloaded the model afterwards (`ollama stop`), GPU back to 4.8 GB.

## 7. Integration (layout, overlay, OBS)

- Program window: Unity `--program`, 960x1080 opaque, drawn by `DrawCallerPanel` (StudioCallPresentation.cs:9): header "MOM INC. / CHARACTER CALL", name, portrait rect `221.25,90,517.5x920`, gold/purple frame, status footer. It contains the caller only; there is no right half in Unity.
- OBS (running, pid 31316, OBS 32.2.2, D3D11 on RTX 5070 Ti, 1920x1080 @ 30 fps): scene collection "Bestiary Studio Part 2" (switched 16:01), current scene "Bestiary Calls" with items: `Host Microphone` (wasapi input), `Bestiary Program Video` (window capture of "Bestiary Studio - Program", pos 0,0, **disabled while idle**, enabled by the MOM OBS adapter during incoming/active), `Bestiary Program Audio` (process audio capture), `MOM INK Overlay` (browser source `http://127.0.0.1:8778/overlay.html`, 1920x1080 at y -45), `LocalVocal Subtitles` (GDI+ text, 1880x145 at x 960, y 987.5, 72 pt, white with black outline; fed by the LocalVocal plugin from the mic). So the right half of the canvas is the overlay/other OBS sources, not Unity.
- Subtitle/caption paths that already exist: (a) OBS `LocalVocal Subtitles` text source (mic transcription; do not hijack, LocalVocal owns it); (b) MOM overlay `takeover.js` `.takeover-caption` (takeover/lesson sessions only); (c) `dogs/tools/say_loop.py --subtitle` burns white-on-dark captions into a generated talking loop video; (d) Unity `Text()` IMGUI can draw captions in the Program panel but that panel is only the left half. No caption layer exists for call overlays.
- Dog assets in the worker: the owner's worker has 38 art characters and none are dogs. Dog rigs live only in `C:/dogs-work/data` (see `dogs/manifests/characters.json`, status `draft`).

## 8. Anchor seams

| Seam | Exact function | Minimal hook |
|---|---|---|
| (a) caller selected | `CharacterCallBridge._ring` (MOM `character_calls.py:326`, event emitted at :336); worker side `CharacterCallController.receive` branch `character_call.incoming` (character_calls.py:498-545, `self.requests[call]=rid` + `prepare`) | Choose the dog here, keyed by `call_id`, stored in the worker (e.g. `controller.anchor[call_id]`) and returned in `state()` (:441), because `receive` already owns the `call_id` and `prepare` can prefetch intro/outro assets in the same thread (:288). |
| (b) caller becomes visible / speaks | Visible: Unity `DrawCallerPanel` shows the portrait once `call_state=="connected"` (StudioCallPresentation.cs:16,28) and OBS adapter enables the Program capture at `incoming` (MOM character_calls.py:62). Speaks: `start_conversation` publishes the greeting (character_calls.py:344-366, `publish_audio`). Existing intro slot already present: MOM announcement played by `PlayCharacterRingtone` (StudioCharacterCalls.cs:134-151) before the ring, text from `announcement_text` (:468). | Intro gate = replace/extend the MOM announcement: `announcement_audio` (:478) returns the audio Unity plays before ringing; make it return the dog's intro audio (or add `anchor_intro_url` to `state()` and play it in the same coroutine), and delay `answer`/greeting until it completes (the coroutine already waits `while(ringtone.isPlaying)`, :145). The dog is shown by the overlay/OBS layer while status==incoming. |
| (c) call ends | `CharacterCallController.hangup` (character_calls.py:376) -> `Engine.command end` (server.py:596) -> `sync` (:408-440) emitting `character_call.end` and status `ended` | Outro gate: in `sync`, instead of going straight to `ended` for a managed call, enter a new `closing` status (new value in `CALL_EVENTS`/status set at character_calls.py:24 and MOM `_set` allowlist, character_calls.py:216) while the outro plays; how Unity reacts to a new status value is `unknown` and must be checked in `CharacterCallsUpdate` (StudioCharacterCalls.cs:69). Emit one `character_call.complete` when outro playback acks. |
| (d) next caller launched | `CharacterCallBridge.tick_lines` (MOM character_calls.py:305-324), lines :314-315 (any status in preparing/incoming/active blocks and resets `free_since`) and :322 `air_free()` | Cheapest: include the new `closing` status in the :314 tuple and in `character_call_busy` (MOM server.py:128), so the next ring cannot overlap the outro; add a bounded timeout in the worker. The existing 60 s gap already absorbs a short outro, but it is a timer, not a gate. |

Mapping of the plan's events to what exists:

| Plan event | Existing source |
|---|---|
| `call.selected(call_id, caller_id)` | `character_call.incoming` (`emit`, character_calls.py:398; `/v1/character-call/events`) |
| `host.speech.started/ended` | Unity hands-free VAD (`StudioHandsFree.cs`) and `PUT /v1/character-call/host-sound` (server.py:1096, `host_sound` performance.py:98), `state.host_speaking`. No worker event log entry. |
| `host.transcript.final` | `/v1/audio/transcribe` result then `submit_text`; Unity-side only, plus private `transcript`. |
| `caller.response.ready` | `reply_status` ready/streaming, `reply_text`, `emotion` (`state.emotion`, `expression`). |
| `caller.audio.started` | Unity posts `playback_started` command, latency stage `playback_started` (server.py:793 `mark_latency`); Unity log "Bestiary audio started". |
| `caller.audio.ended` | `acknowledge_playback` (server.py:716), `reply_status=="heard"`, `Performance.heard`. |
| `call.interrupted` | `interrupt` command (server.py:707) / `cancel_turn`; `reply_status=="interrupted"`; no event log entry. |
| `call.ended(call_id, reason)` | `character_call.end` with `reason` (host_hangup, host_hangup_phrase, character_goodbye, character_program_unavailable, timeout, cancelled, rejected). |

Gaps: the worker has no pub/sub; MOM polls at 0.5 s, Unity at 100 ms. A thin adapter needs only to extend `emit` (character_calls.py:398) with host/caller audio events and read them from `GET /v1/character-call/events?after=`.

Captions for Cortisol Corgi (owner direction): his intro/outro text must be shown as subtitles synced to a fast bark track. Best existing carrier: the MOM overlay (`character-calls.js`/`character-calls.css`, polls `/api/state`, 1920x1080 browser source already in the scene) can host both the dog video and a caption element in one layer; add `anchor_caption` text + duration to the worker state. `LocalVocal Subtitles` must not be reused. Files live outside this repo (MOM Channel Surf), so the change needs an owner OK. Audio: build the bark track with the `corgi-barks.py` recipe (plan tokens per caption window, round-robin over `D:\MOM Rig\assets\corgi-sounds`), sized to the caption length with `atempo` as in `corgi-voice.py` `fit()` (fast = shorter windows).

## 9. Anchor asset inventory

| | Cortisol Corgi (`dog_02`, corgi) | Sag Sniffer / Swag Sniffer (`swag_sniffer`, basset) |
|---|---|---|
| Voice | Locked: bark/growl/whine vocalisation + captions. Sounds exist in `D:\MOM Rig\assets\corgi-sounds`. Needs: a short generator for line-sized bark tracks at nervous fast pace. No voice profile exists. | None. Silent intro only. Needs an owner decision (see checkpoint). |
| Rig (photo rig) | `characters.json`: body derivative + 8 viseme mouths (AI,E,O,MBP,FV,L,TH,REST), `lip_sync_mode phoneme`, status `draft`, in `C:/dogs-work/data` only. Face config `dogs/config/dog_02.face.json`, loops config `dog_02.loops.json`. | Same structure (`swag_sniffer.face.json`, body frame 7511, mouth frames 7522, status `draft`). `swag_sniffer.loops.json` exists; talking geometry for the basset loops is unverified (no basset talking loop produced). |
| Loops (`dogs/manifests/loops.json`, `C:/dogs-work/loops`) | 4 seamless desk loops with `_alpha.webm`: `grey_tweed` (3.5 s calm, seam 0.92), `navy_jacket` (3.03 s calm, best, seam 1.09), `brown_robe` (3.27 s gesture: waves + pants, seam 0.71), `pink_robe` (3.0 s weak: dog small, glass reflection keyed patchily). All 30 fps 1920x1080 + 720p proxy. | 3 loops, mp4 only, no alpha: `trucker_cap` (3.0 s calm, seam 1.2, stabilised), `lakers_cap` (3.0 s calm head down), `white_cap` (3.23 s WEAK, head lifts, ghosting). |
| Talking loops (`C:/dogs-work/talk`, in progress by another agent) | `dog_02_barks_1.mp4` (5.42 s, bark audio, envelope timing, navy_jacket), `dog_02_1.mp4` (5.58 s, Kokoro speech, test only; contradicts locked voice) plus 720p copies. | none |
| Raw clips | `clips.json`: 87 segments, 14 usable corgi anchors; `clip_tags.json` has free-text notes only (e.g. "thumbs-up gesture", "head drops", "both hands waving", "lying, tongue out"), no expression labels. | 3 usable basset anchors, one clip where the basset peeks in. |

Reaction table versus assets (both dogs): `IDLE` = calm loop exists. `LISTEN_HOST`, `LISTEN_CALLER` = same calm loop only (no attentive variant, no eye/head control; the photo rig has only mouth visemes, no verified eye frames). `AMUSED`, `SKEPTICAL`, `SURPRISED`, `CONCERNED`, `CONFUSED`, `INTERRUPTED` = no expression clip exists; at most corgi `brown_robe` (wave + pant) as an "amused/excited" stand-in and loosely tagged raw clips that are unverified. `RETURN_IDLE` = loop restart (14-frame crossfade at the seam). Gaps: all six expressive states for both dogs, any basset alpha/keyed loop, any basset talking loop, a basset voice, any dog caption layer, any outro/intro audio for either dog, and the "mouth must not move while listening" check (corgi `brown_robe` pants).

## 10. Unknowns

Sag Sniffer voice; MOM Kokoro latency; Unity-measured playback-start latency; whether the owner wants the dog window as an OBS item or inside the overlay; exact base weights of `myr5-hold-local`; OBS CPU/GPU cost of an added alpha video (not measured: OBS and the owner's session were not changed).
