# NVIDIA Nemotron re-check

Reviewed source: ea9c511788cd9423ef0c30d48f6dd8bfc4c74aa6 on local main. Model: nvidia/nvidia/nemotron-3-ultra-550b-a55b, variant none. Scope: the silent rehearsal development preview and verified lifecycle, readiness and catalog fixes. This is not finished-release approval.

**No findings.**

**Verdict.** The three confirmed repros (delayed generation identity, unready live mutation, malformed catalog) are corrected in the current source with sixteen passing tests. The identity/session/turn guards are enforced under the same lock; generation_busy precedes any reply mutation; live queue/answer reject before state or call-db changes; catalog validation enforces declared enums and rig/voice consistency without coupling them. Unity Director preview never claims approved rigs; polling revision comparison runs on the main thread; end invalidation captures the old call_id and updates only ended_at. All deferred features (microphone/STT, voice playback, approved rigs/runtime editor, installer, OBS, endurance) remain explicitly unimplemented and are not flagged. No actionable defect remains in the reviewed scope.

Final artifact audit: all sixteen source, compiled runtime and packaged-resource hash checks matched the reviewed candidate. Sixteen worker tests pass; native call flow and controlled worker recovery are documented in FIRST-REHEARSAL-REPORT.md and docs/desktop/verification.md.

