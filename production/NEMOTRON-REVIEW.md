# NVIDIA Nemotron review as returned

Candidate source: 7ab904aa704d4045ec4b4e141bb0dad56f5675cb. Model: nvidia/nvidia/nemotron-3-ultra-550b-a55b, reasoning variant none. This is the reviewer report verbatim; validated disposition is recorded separately in REVIEW-DISPOSITION.md. It is not a release approval.

[P1] D:\Bestiary-Studio\worker\server.py:181-182
**Trigger**: Ollama `/api/tags` returns the requested model name in the list, so `installed = True` and `error = "inference_not_verified"`.  
**Impact**: Health endpoint reports `ollama_model_installed: true` while `ollama_ready: false` and `fault_code: "inference_not_verified"`. The Director's `StateEnvelope` surfaces this as `last_error_code` and `last_error_message: "Local operation failed; see Director diagnostics."`, but the worker never actually attempts inference. A human operator sees "configured" and "ready" mismatched with no actionable signal.  
**Correction**: Either (a) perform a one-token probe generation at startup to set `ready` and `error` correctly, or (b) rename `inference_not_verified` to `inference_unprobed` and keep `ready=false` consistently.

[P1] D:\Bestiary-Studio\worker\server.py:355-359
**Trigger**: A Director `submit_text` arrives while the background `_generate` thread from the previous session is still running (the `finally` block clears `generation_running` after the lock is released).  
**Impact**: The identity check `_identity` validates `session_id`, `active_character_id`, and `call_state`, but does not check `generation_running`. If the old thread finishes after `interrupt` or `end` invalidated the session, it will still execute the `reply_text = answer` assignment inside `if session != self.session ... return`, because the check is inside the lock but the assignment happens after the check passes. This can overwrite the new session's reply with the old session's text.  
**Correction**: Move the `generation_running` guard into `_identity` or require the background thread to re-check identity *after* acquiring the lock and before writing any fields.

[P2] D:\Bestiary-Studio\UnityProject\Assets\Studio.cs:73-78
**Trigger**: `LaunchWorker` deletes `runtime.json` and `token` files, then starts the worker. If the worker crashes before writing the new files, `Attach` times out and the Director shows "Worker disconnected: ...".  
**Impact**: The old session directory is deleted in `OnApplicationQuit`, but if the Director crashes or is killed, the temp directory persists with stale `runtime.json`/`token`. On next launch, `Attach` reads the stale files, connects to a dead port, and shows "Local worker connected ? silent rehearsal" while `pollInFlight` loops forever against a 404.  
**Correction**: In `Attach`, after reading `candidateUrl`, verify the port is actually listening (e.g., `TcpClient` connect with 100ms timeout) before proceeding to `/v1/health`.

[P2] D:\Bestiary-Studio\UnityProject\Assets\Studio.cs:93-94
**Trigger**: Poll runs every 250ms. If a `command` response is delayed (network hiccup, GC pause), the next poll fires before `commandInFlight` clears.  
**Impact**: The poll reads a state that does not yet include the command's effects (sequence, reply fields). The Director's local `state` is overwritten with stale data, causing visual flicker and potential `stale_turn` on subsequent cues.  
**Correction**: Gate the poll behind `!commandInFlight` (already done) *and* a `revision` check: increment `revision` in `Send` and only apply poll result if `r == revision` (already done in lambda). However, the poll lambda captures `r` at launch; if a command completes and bumps `revision` *after* the poll started but *before* it returns, the stale poll still applies. Fix: re-read `revision` inside the lock after the web request returns, or use a monotonically increasing `pollGeneration` that commands also increment.

[P2] D:\Bestiary-Studio\worker\server.py:276-290
**Trigger**: `end` command with matching `session_id` and `character_id` calls `_invalidate`, which increments `turn` and `sequence`. The SQL `UPDATE calls SET ended_at` uses the old `call_id`.  
**Impact**: The `calls` table row for the ended call gets `ended_at` set correctly, but `turn` and `sequence` in memory have already advanced. A subsequent `history` query for the ended character will show the new `turn_id`/`sequence` (which are empty) instead of the final values.  
**Correction**: Capture `call_id`, `turn`, `sequence` before calling `_invalidate`, and use those captured values for the SQL update.

[P3] D:\Bestiary-Studio\schemas\character-catalog.schema.json:1
**Trigger**: The schema requires `voice_status` enum `["unconfigured","configured_unverified","verified"]` and `approved_rig: boolean`. The worker's `load_catalog` validates `asset_status` and `voice_status` but does not enforce that `approved_rig == true` implies `asset_status == "approved_rig"` and `voice_status == "verified"`.  
**Impact**: A catalog entry could claim `approved_rig: true` with `asset_status: "source_preview_only"` and `voice_status: "unconfigured"`. The worker would load it and the Director would show it as approved.  
**Correction**: Add cross-field validation in `load_catalog` (or a post-load pass) that enforces the logical dependency.

[P3] D:\Bestiary-Studio\worker\tests\test_worker.py:108-131
**Trigger**: `test_generation_is_bounded_and_old_session_cannot_publish` starts a generation, ends the session, starts a new session with a different character, and expects `generation_busy` on the new session's `submit_text`.  
**Impact**: The test passes because `generation_running` is still true from the first thread. However, the first thread's `_generate` will eventually acquire the lock and write `reply_text`/`reply_status` for the *old* session (the identity check `cid != self.active` fails because `self.active` is now the new character). The test asserts `reply_text == ""` and `reply_status == "empty"` after the old thread finishes, but the old thread's `finally` block clears `generation_running` without resetting the reply fields if the identity check failed. The test passes only because the old thread's `reply_text` assignment is skipped, but `reply_status` remains `"generating"` from the new session's `submit_text` call. The final assertions are checking the *new* session's fields, which were never set because the second `submit_text` was rejected. This is a test logic gap, not a code defect.  
**Correction**: Strengthen the test to verify that the old thread's `finally` block does not leave `reply_status == "generating"` on the new session.

**Verdict**: This first development preview is functionally coherent for the documented happy paths: Director ↔ Worker handshake, queue/answer/decline/end semantics, session invalidation, cue allowlist, and generation bounding all behave as specified. The ten worker tests pass and cover the critical state transitions. The three P1 issues are correctness gaps that could surface under load or race conditions; the two P2 issues affect robustness of reconnect and poll timing. No P0 (data loss, security, or silent corruption) defects found. Residual test gaps: no test for Ollama inference readiness probe, no test for stale poll overwriting command state, no test for Director reconnect against stale `runtime.json`, and no cross-field catalog validation test.

