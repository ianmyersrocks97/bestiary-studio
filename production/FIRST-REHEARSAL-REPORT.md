# First native rehearsal report

Target: D:/Bestiary-Studio, local main, no remote or live website. Artifact: build/BestiaryStudio.exe, native Windows Unity 6000.6.8f1. This is a development preview with installed Python 3.11, source-art previews and silent rehearsal mode. It is not the completed application described in the PDF.

Verified on Ian's Windows desktop through the native computer-use tools on 16 November 2026:
- First build loaded all eight canonical source characters; selecting Prompt Emperor showed the correct supplied artwork.
- Answered a queued Prompt Emperor rehearsal call; opened a separate stable-titled Bestiary Studio - Program process with the correct caller and scenery. Program displayed no app private controls or transcript.
- Closed Director through its native window; both Director and Program windows exited, and Terra verified the app-owned Python worker exited too. Unrelated Unity and other apps remained running.
- Rebuilt after real UI issues were fixed. In the revised native player, selected Market Capture; Queue visibly showed ringing and the queued name; Answer showed connected; End returned idle.
- Walk changed to Stop Walk and reduced-motion changed to Motion: Low, matching worker state.
- Opened Program after hang-up: scenery only, no stale caller or private control/transcript.

Transport evidence from Terra: worker bound 127.0.0.1 only; authenticated health reported silent rehearsal with voice/transcription false and eight cast members; unauthenticated health returned HTTP 401.

Parent reran worker unittest suite from project root: all seven passed (1.041 seconds). Tests cover catalog/path validation, archive traversal/executable rejection, call session invalidation, delayed interrupted replies, private generated text with no unheard-history writes, cue identities, auth/body limits and public projection.

Native helper limitation: when Program covered Director, a Director screenshot showed the covering Program surface; AX Minimize returned coordinate input geometry is unavailable. No app hang-up failure was inferred. The revised End test was performed before opening Program, with its result then checked in actual Program.

Not tested/complete: real microphone capture, live STT, configured Ollama inference, voice enrollment or synthesis, caller audio/lip sync, approved layered rigs, runtime art editor, autonomous caller rules, OBS capture, offline provisioning, installer, latency/frame-rate targets, 20-30 minute endurance/recovery rehearsal. No prerecorded or generated voice was substituted.

Independent NVIDIA Nemotron review is the next gate; its result must be recorded separately. Source and packaging hashes are in production/candidate.json.

## Lifecycle and recovery correction pass

Parent reproduced a stale end from old session A terminating replacement session B in an isolated Engine. Luna corrected session identity checks, added a per-attempt ID for answer/decline, and bounded generation to one active request with explicit generation_busy rejection. The parent reran all ten worker tests successfully after these changes (1.344 seconds); Luna also passed the launched HTTP smoke.

Terra corrected public-state clearing on transport failure, added explicit worker Retry, serialized command requests, applied command acknowledgment state immediately, and prevented old poll responses from overwriting newer state. Command intent keeps its original call/attempt identity.

Terra's native player regression connected Prompt Emperor and enabled walking, then stopped only its owned worker PID 49252. Program visibly cleared the caller to stationary scenery. Director showed disconnected and Retry. Retry started fresh worker PID 52236; the existing Program reattached and showed a newly accepted Market Capture with no stale Prompt Emperor. End, queue Venture Vulture, answer, two consecutive cue acknowledgments, and end passed. The parent then inspected the final Director window: eight source characters, idle call state, explicit silent rehearsal and unready voice/transcription/model/rig.

These checks cover the development preview and controlled worker recovery. They do not establish exhaustive packet reordering, audio cancellation timing, real voices, OBS capture or release readiness.

## Verified review followup

The full Nemotron verdict is saved in NEMOTRON-REVIEW.md, with evidence and objections in REVIEW-DISPOSITION.md. Several reported races were already guarded; no duplicate socket precheck, weakening of locks, auto inference probe, or invented rig/voice dependency was added.

Focused repros confirmed and Luna fixed: a reaction cue discarding a pending reply, unready live mode accepting a call, and invalid catalog metadata loading. Generation now survives unrelated cues and still rejects old session/turn work; live queue/answer fail before mutation when prerequisites are absent; catalog validation enforces the declared types, enums and rig flags while keeping voice and rig status independent. Health distinguishes service/rehearsal readiness from live readiness and explicit language model states. Terra updated private model labels and punctuation. No startup model loading was introduced.

Parent reran sixteen worker tests successfully (1.757 seconds), including success/failure after cues, stale sessions/attempts, busy generation, catalog contradiction/type rejection, installed/unprobed model status and live-mode rejection without mutation. Luna passed the CLI HTTP smoke and Python compilation. Terra rebuilt and checked actual Windows queue -> ringing -> answer -> connected -> end -> idle with Local model: not configured; other model-status UI branches are covered by worker values/mappings but were not exercised natively. Packaged worker/schemas/packages match source; compiled runtime hashes are updated in candidate.json.

A bounded NVIDIA Nemotron re-check follows this corrected candidate. The overall software remains the documented development preview with live voices, STT, approved rigs, runtime art editing, installer and OBS/endurance gates unfinished.

## Preview review closed

NVIDIA Nemotron Ultra re-checked source ea9c511788cd9423ef0c30d48f6dd8bfc4c74aa6 and returned No findings for the scoped fixes. The verdict is retained in NEMOTRON-RECHECK.md. Final artifact audit matched all sixteen source, compiled runtime and packaged-resource hashes. The first development preview is reviewed; the full product gates above remain open.
