# Acceptance gates and claim boundary

Current candidate is **0.3.0**, a clean-cutout, continuous MOM-voice rehearsal build. All eight transparent characters are integrated and inspected in the native player. Shared temporary lines, location commentary, silence-driven emotions, shuffled callers, directed reactions and opt-in hands-free conversation are implemented. Thirty-three worker tests, a real native MOM playback run and restart/caller/location checks passed. See `SHOW-AND-CUTOUTS-REPORT.md` and `candidate.json` for the current evidence and remaining gates. The table below preserves the initial preview baseline; its outstanding items are not a current release approval.

This is the first implementation pass, not a completed broadcast release. Source of requirements: reference/Bestiary-Studio-Character-Calls-Design.pdf, pages 2-11. Parent owns this production record; Terra/Luna own implementation.

| Gate | Required evidence | Current boundary |
| --- | --- | --- |
| 1 Desktop shell | Native built exe, separate Director/Program, local auth bus, one active/pending caller, focus continuity | Native rehearsal preview built and click-tested; authenticated bus and safe call lifecycle observed; full device setup still outstanding |
| 2 First performer | Approved Prompt Emperor calling view/clean face/true closed mouth, rig idle/gait/stop and convincing moving route | Source art available; previews remain unapproved |
| 3 Live interview | Selected mic + local STT + actual contextual Ollama responses + enrolled Voicebox identity; ten unscripted questions | Live audio not implemented/verified; no fallback voice |
| 4 Turn control | Delayed result rejection and actual audio cancellation; heard-only history | Sixteen worker tests include delayed results, stale end/attempts and bounded generation; native transport recovery passed; acoustic timing unmeasured |
| 5 Reusable cast | Runtime crop/mask/restore/rig/audition/save; valid data-only character/scene packages | Eight-character catalog/schema and archive validation tests pass; source previews are not rigs |
| 6 Show workflow | Armed incoming calls, DND/cooldown, episode brief, editable memory, clean OBS rehearsal | Queue and private/public separation first; OBS and auto-call rehearsal outstanding |
| 7 Release | Pinned private runtime/model setup, installer, clean-profile/offline/recovery/endurance checks | Development build first; no installer or finished release claim |

Eight canonical source characters: Venture Vulture (P-076), Market Capture (P-080), Prompt Emperor (P-079), Crypto Christ (P-073), Chancellor Spreadsheet (P-068), Budget Banshee (P-071), NFT Necromancer (P-074), Subscription Vampire (P-075). Crypto Christ source PDF and PNG are the same character. Roster positions are separate from printed sheet IDs.

Continuation update, 2026-11-16: saved setup/context/profile mappings, runtime calling crops, bounded local transcription, reference enrollment, opted-in Program audio delivery, and armed caller timeout/cooldown controls are implemented. Twenty-four worker tests, CLI smoke, real native saves/restart, QA-tone playback/cue/interruption, actual local Whisper HTTP transcription and installed Voicebox enrollment passed. See CONTINUATION-REPORT.md for evidence and its limits. Approved rigs, original voice audition, continuous conversation, lip sync, installer, OBS and endurance gates remain open; the table above describes the preceding preview baseline.

Review roles: Terra implements native app; Luna implements worker/packages; NVIDIA Nemotron independently reviews the integrated artifact. Parent assesses evidence and routes defects back to the coders. No parent implementation code.

Acceptance targets must be measured, never inferred from code: warm 50-turn latency median <=2s / p95 <=4s; interruption audio stop <=200ms after confirmed speech; lip sync <100ms reported with actual mode; 1080p30 under inference+OBS; 20-30 minute unscripted offline endurance and recovery test. These remain unverified until the full audio/render pipeline exists.
