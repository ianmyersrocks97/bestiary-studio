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
