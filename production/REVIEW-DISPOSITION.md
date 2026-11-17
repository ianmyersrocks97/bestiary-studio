# Review disposition and verified repros

Review target: main at 7ab904aa704d4045ec4b4e141bb0dad56f5675cb. Parent production oversight checked the report against the actual source and isolated fake-backend repros. Terra and Luna implement changes.

| Reviewer finding | Disposition and evidence at reviewed commit |
| --- | --- |
| Ollama readiness mismatch | Partially accepted as UI clarity. Listing a model proves installed status, not inference. Health error is separate from Engine.last_error, so the claimed StateEnvelope error propagation is absent. Keep no automatic inference at startup; show installed/unprobed, unconfigured and unavailable distinctly. |
| Old generation overwrites new session | Rejected. server.py:364-366 checks identity and assigns reply fields in the same lock scope. submit_text:326 rejects generation_busy before mutating turn/reply state. The existing replacement-session test checks empty text AND status. Preserve these protections. |
| Stale temp files reused on launch | Rejected. Studio.cs:45 creates a fresh GUID directory for a new Director; :64 performs authenticated health before connected=true; request failure clears state. Existing Program retry behavior is explicit and tested. No extra unauthenticated socket precheck is needed. |
| Stale poll overwrites command result | Rejected. Studio.cs:89 gates on no command in flight; :97 increments revision on enqueue; :93 compares the captured poll revision with the current field inside the response callback. Unity coroutine callbacks run on the main thread. No concurrent field read/assignment gap was demonstrated. |
| End invalidation corrupts history | Rejected. Store.history selects persisted heard_turns rows, not Engine.turn/sequence. The calls update uses the captured old call ID and only changes ended_at. |
| Catalog cross-field metadata | Partially accepted, with corrected scope. load_catalog does not fully validate the declared fields/enums and accepts contradictory rig status. Director currently always labels previews unapproved; the report's claim it displays approved status is absent. Rig approval and voice verification are independent and must not be coupled. |
| Replacement-session test logic | Rejected as described. Test lines130-131 already assert empty reply text and status. The rejected second submit does not set generating because the busy check precedes those writes. |

Focused parent repros (temporary Engine/SQLite and fake backend only; no real model loading):

- A delayed generation followed by a valid listen cue and then completion left generation_running=false, reply_status=generating, reply_text empty. The cue advances the performance event sequence and the generation result incorrectly uses that sequence as cancellation identity. Fixed by Luna; new success/failure-after-cue tests preserve session/turn invalidation.
- Engine(rehearsal=false) with missing language/voice/microphone capabilities accepted queue and answer, entered connected, and health.ready was true. Fixed by Luna; live queue/answer reject before mutation, with explicit silent rehearsal available.
- A catalog with asset_status=not_a_schema_value and approved_rig=true loaded successfully. Fixed by Luna; runtime validation enforces declared primitive types/enums and consistent rig flags without coupling voice verification.

Native desktop regression already passed worker loss -> cleared Program -> explicit Retry -> fresh worker -> fresh call; serialized cues and normal queue/answer/end passed. These are retained as regressions. No live audio, approved rig, installer or OBS/endurance release gate is implied.

Routing: Ruflo gave a default coder suggestion and a Haiku heuristic; Ian's explicit Terra/Luna model choices remain in force. All implementation stays with those existing lanes. A fresh bounded Nemotron re-check follows the verified fixes and includes these objections.


All three confirmed repros are corrected with sixteen passing tests. Native readiness rebuild/call lifecycle passed. A fresh bounded Nemotron re-check is pending; no completed release approval is implied.

Final re-check: NVIDIA Nemotron returned No findings for candidate ea9c511788cd9423ef0c30d48f6dd8bfc4c74aa6. All verified first-preview findings are closed; this does not approve the unfinished full release. See NEMOTRON-RECHECK.md.
