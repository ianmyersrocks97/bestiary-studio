# Continued build: usable production tools

Target confirmed 2026-11-16: `D:/Bestiary-Studio`, clean local `main` at `a1659ac`, no remote or public URL. Replace `build/BestiaryStudio.exe` and accompanying data only after preserving the existing rehearsal lifecycle. Current user request authorizes continued implementation and native validation.

Ownership: Terra owns UnityProject, scripts, README and docs/desktop. Luna owns worker, packages, schemas and docs/worker. Parent owns production records, dependency discovery, integrated tests and native UI verification. No child delegates. Use the existing Python stdlib/Unity facilities. Do not touch unrelated processes or load/swap/download large models automatically.

Routing: Ruflo hooks_route returned no-match/default coder confidence .3; hooks_model_route gave an advisory Opus heuristic. Laya is down. Actual implementation follows the project's Terra native / Luna worker lanes, using the available Codex subscription workers; no new paid API provider.

Deliver this pass:

- Saved setup with installed Ollama model selection, local Voicebox URL/profile mapping, local Faster Whisper model path, microphone selection and explicit capability probes. Discovery must not load models. Inference/audition is explicit.
- Episode topic/call reason/brief, editable per-character memory and persona, private generated conversation with real context, saved history and diagnostics.
- Armed incoming calls with eligible cast, timing, timeout, DND and cooldown. Rehearsal stays clearly labeled, live readiness stays honest.
- Microphone capture plus a bounded transcription path, Voicebox profile discovery and synthesis adapter, authenticated WAV delivery and Program-owned playback, interruption/mute controls and heard-only acknowledgments. Missing backend/profile/model should produce useful private setup status; never substitute a voice or canned generated reply.
- Runtime calling-view crop configuration saved outside build resources, used in Director and Program without rebuilding. This is an art preparation tool, not automatic approval of source art or a finished talking rig.

Freeze the additive API between lanes immediately in `worker/API_CONTRACT.md`; flat DTOs compatible with JsonUtility. Existing auth, one pending/active caller, attempt/session/turn invalidation, bounded generation and sanitized Program remain invariant. Terra and Luna must message each other directly with exact contract details before dependent implementation.

Audio implementation requirements: Program fetches audio only through authenticated loopback endpoints. Every segment has session, turn, character, sequence and unique segment identity; reject stale results after fetch as well as before. Program stops audio on local interrupt/hangup intent and worker/public identity changes. Never persist unheard generated text. WAV response may use a separately bounded binary endpoint. Real backend integration must match installed/upstream version evidence. Keep Director silent for caller speech; microphone reference audition is an explicit private action. Partial playback acknowledgments must conservatively save only the heard prefix.

Verification: retain existing 16 worker tests and HTTP smoke; add meaningful tests for persisted configuration, context/memory, scheduler/timeout/DND, stale audio and duplicate acknowledgment. Build actual player outside Editor and verify saved state after restart and call/program regressions. Record precisely which backend/physical microphone/voice checks were or were not possible. Full approved rig, voice identity, OBS and endurance gates may remain open; do not label this finished broadcast release.
