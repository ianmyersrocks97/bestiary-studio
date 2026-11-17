from __future__ import annotations
import json
import io
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
import sys
import zipfile
from http.server import ThreadingHTTPServer
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server import Engine, Ollama, make_handler, safe_package_path, load_catalog
from importer import validate_archive

ROOT = Path(__file__).resolve().parents[2]

class FakeOllama:
    ready = False
    installed = True
    models = ["installed:latest"]
    error = ""
    status = "installed_unprobed"
    def mark_inference_verified(self):
        self.ready = True; self.status = "inference_verified"
    def mark_inference_failed(self):
        self.ready = False; self.status = "inference_failed"
    def generate(self, persona, question, timeout=18):
        return "A fresh answer to: " + question

class WorkerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.engine = Engine(ROOT, Path(self.tmp.name), True, FakeOllama())
        self.cid = self.engine.characters[0]["character_id"]
    def tearDown(self):
        self.engine.store.db.close()
        self.tmp.cleanup()
    def cmd(self, command, **kw):
        return self.engine.command({"command": command, **kw})["state"]
    def connect(self):
        queued = self.cmd("queue", character_id=self.cid)
        state = self.cmd("answer", character_id=self.cid, attempt_id=queued["pending_attempt_id"])
        return state["session_id"]

    def test_catalog_and_safe_paths(self):
        self.assertEqual(len(load_catalog(ROOT)), 8)
        self.assertEqual(safe_package_path(ROOT, "reference/sheets/P-073-Crypto-Christ.png").name, "P-073-Crypto-Christ.png")
        for value in ("../secret", "C:/secret", "reference\\sheets\\x.png", "./x"):
            with self.assertRaises(ValueError): safe_package_path(ROOT, value)

    def test_catalog_rejects_invalid_enum_types_and_contradictory_rig(self):
        source = load_catalog(ROOT)[0]
        temp_root = Path(self.tmp.name)
        package_dir = temp_root / "packages"; package_dir.mkdir()
        catalog_path = package_dir / "characters.json"
        invalid = [
            ("asset_status", "not_a_schema_value"),
            ("voice_status", "approved"),
            ("approved_rig", "true"),
            ("source_sheet_id", "P-7"),
            ("roster_position", True),
            ("aliases", ["ok", 5]),
            ("approved_rig", True),
        ]
        for key, value in invalid:
            item = dict(source); item[key] = value
            # approved_rig True conflicts with source_preview_only.
            catalog_path.write_text(json.dumps({"schema_version":1,"package_type":"character_catalog","characters":[item]}), encoding="utf-8")
            with self.subTest(key=key, value=value), self.assertRaises(ValueError): load_catalog(temp_root)
        # Rig approval and voice verification remain independent dimensions.
        item = dict(source); item["asset_status"] = "approved_rig"; item["approved_rig"] = True; item["voice_status"] = "unconfigured"
        catalog_path.write_text(json.dumps({"schema_version":1,"package_type":"character_catalog","characters":[item]}), encoding="utf-8")
        self.assertEqual(load_catalog(temp_root)[0]["voice_status"], "unconfigured")

    def test_ollama_readiness_states_never_claim_inference_from_tags(self):
        unconfigured = Ollama("http://127.0.0.1:11434", "")
        self.assertEqual(unconfigured.status, "unconfigured")
        with patch("server.urllib.request.urlopen", side_effect=urllib.error.URLError("offline")):
            unavailable = Ollama("http://127.0.0.1:11434", "local-model")
        self.assertEqual(unavailable.status, "service_unavailable")
        with patch("server.urllib.request.urlopen", return_value=io.BytesIO(b'{"models":[]}')):
            missing = Ollama("http://127.0.0.1:11434", "local-model")
        self.assertEqual(missing.status, "selected_model_uninstalled")
        with patch("server.urllib.request.urlopen", return_value=io.BytesIO(b'{"models":[{"name":"local-model"}]}')):
            installed = Ollama("http://127.0.0.1:11434", "local-model")
        self.assertEqual(installed.status, "installed_unprobed")
        self.assertFalse(installed.ready)
        installed.mark_inference_verified()
        self.assertEqual(installed.status, "inference_verified")
        self.assertTrue(installed.ready)

    def test_archive_validation_rejects_traversal_and_executable(self):
        manifest = {"schema_version":1,"package_type":"character","character_id":self.cid,"name":"Test","source_sheet_id":"P-001","persona":"A sufficiently detailed test persona.","asset_status":"source_preview_only","approved_rig":False}
        with zipfile.ZipFile(Path(self.tmp.name)/"ok.zip", "w") as z:
            z.writestr("character.json", json.dumps(manifest))
            z.writestr("persona.json", "{}")
        self.assertEqual(validate_archive(Path(self.tmp.name)/"ok.zip")["file_count"], 2)
        for filename in ("../escape.txt", "run.ps1"):
            bad = Path(self.tmp.name)/("bad" + str(len(filename)) + ".zip")
            with zipfile.ZipFile(bad, "w") as z:
                z.writestr("character.json", json.dumps(manifest))
                z.writestr(filename, "payload")
            with self.assertRaises(ValueError): validate_archive(bad)

    def test_queue_answer_end_and_session_invalidation(self):
        other = self.engine.characters[1]["character_id"]
        self.cmd("queue", character_id=self.cid)
        with self.assertRaisesRegex(RuntimeError, "pending_slot_full"):
            self.cmd("queue", character_id=other)
        self.assertEqual(self.engine.pending, self.cid)
        self.assertEqual(self.engine.queue, [self.cid])
        self.assertEqual(self.engine.call_state, "ringing")
        attempt_a = self.engine.pending_attempt_id
        session = self.cmd("answer", character_id=self.cid, attempt_id=attempt_a)["session_id"]
        self.assertNotEqual(session, "")
        self.cmd("queue", character_id=other)
        self.cmd("end", character_id=self.cid, session_id=session)
        self.assertEqual(self.engine.session, "")
        with self.assertRaisesRegex(RuntimeError, "stale_session"):
            self.cmd("submit_text", session_id=session, character_id=self.cid, text="Are you there?")
        self.assertEqual(self.engine.pending, other)
        self.assertEqual(self.engine.call_state, "ringing")

    def test_stale_end_cannot_end_replacement_session(self):
        session_a = self.connect()
        self.cmd("end", character_id=self.cid, session_id=session_a)
        # A duplicate end is idempotent while A is still the last ended call.
        self.cmd("end", character_id=self.cid, session_id=session_a)
        second = self.engine.characters[1]["character_id"]
        attempt_b = self.cmd("queue", character_id=second)["pending_attempt_id"]
        session_b = self.cmd("answer", character_id=second, attempt_id=attempt_b)["session_id"]
        with self.assertRaisesRegex(RuntimeError, "stale_session"):
            self.cmd("end", character_id=self.cid, session_id=session_a)
        self.assertEqual(self.engine.session, session_b)
        self.assertEqual(self.engine.active, second)
        self.assertEqual(self.engine.call_state, "connected")

    def test_stale_pending_attempt_cannot_answer_or_decline_retry(self):
        attempt_old = self.cmd("queue", character_id=self.cid)["pending_attempt_id"]
        self.cmd("decline", character_id=self.cid, attempt_id=attempt_old)
        attempt_new = self.cmd("queue", character_id=self.cid)["pending_attempt_id"]
        self.assertNotEqual(attempt_old, attempt_new)
        for command in ("answer", "decline"):
            with self.assertRaisesRegex(RuntimeError, "stale_attempt"):
                self.cmd(command, character_id=self.cid, attempt_id=attempt_old)
        self.assertEqual(self.engine.pending, self.cid)
        self.assertEqual(self.engine.pending_attempt_id, attempt_new)
        self.assertEqual(self.engine.call_state, "ringing")

    def test_unready_live_mode_rejects_queue_and_answer_without_mutation(self):
        live = Engine(ROOT, Path(self.tmp.name)/"live", False, FakeOllama())
        cid = live.characters[0]["character_id"]
        before = live.director_state()
        with self.assertRaisesRegex(RuntimeError, "live_not_ready"):
            live.command({"command":"queue","character_id":cid})
        self.assertEqual(live.queue, [])
        self.assertEqual(live.director_state(), before)
        # Seed a prior queue state to prove answer independently guards readiness.
        live.queue = [cid]; live.pending = cid; live.pending_attempt_id = "test-attempt"
        before_answer = live.director_state()
        with self.assertRaisesRegex(RuntimeError, "live_not_ready"):
            live.command({"command":"answer","character_id":cid,"attempt_id":"test-attempt"})
        self.assertEqual(live.director_state(), before_answer)
        self.assertEqual(live.store.db.execute("SELECT COUNT(*) FROM calls").fetchone()[0], 0)
        health = live.health("127.0.0.1", 0)
        self.assertFalse(health["ready"]); self.assertFalse(health["live_ready"])
        self.assertTrue(health["service_ready"]); self.assertEqual(health["mode"], "live_unready")
        self.assertEqual(health["ollama_status"], "installed_unprobed")
        self.assertEqual(health["fault_code"], "installed_unprobed")
        self.assertFalse(live.characters_dto()["characters"][0]["call_ready"])
        live.store.db.close()

    def test_rehearsal_health_is_service_ready_but_not_live_ready(self):
        health = self.engine.health("127.0.0.1", 0)
        self.assertTrue(health["service_ready"])
        self.assertTrue(health["ready"])
        self.assertFalse(health["live_ready"])
        self.assertEqual(health["mode"], "silent_rehearsal")
        self.assertFalse(health["voice_ready"])
        self.assertFalse(health["microphone_ready"])

    def test_generation_completes_after_cue_and_updates_identity(self):
        started = threading.Event(); release = threading.Event()
        def delayed(persona, question, timeout=18):
            started.set(); release.wait(2); return "answer survived cue"
        self.engine.ollama.generate = delayed
        session = self.connect()
        self.cmd("submit_text", session_id=session, character_id=self.cid, text="Question")
        self.assertTrue(started.wait(1))
        before = self.engine.director_state()
        self.cmd("cue", session_id=session, character_id=self.cid, turn_id=before["turn_id"], sequence=before["sequence"], cue="listen")
        release.set()
        for _ in range(100):
            state = self.engine.director_state()
            if state["reply_status"] == "ready": break
            time.sleep(.01)
        self.assertEqual(state["reply_text"], "answer survived cue")
        self.assertEqual(state["reply_sequence"], state["sequence"])
        self.assertEqual(state["reply_turn_id"], state["turn_id"])
        self.assertFalse(self.engine.generation_running)
        self.assertEqual(self.engine.ollama.status, "inference_verified")

    def test_generation_error_after_cue_reports_failed_current_reply(self):
        started = threading.Event(); release = threading.Event()
        def delayed_failure(persona, question, timeout=18):
            started.set(); release.wait(2); raise RuntimeError("test backend error")
        self.engine.ollama.generate = delayed_failure
        session = self.connect()
        self.cmd("submit_text", session_id=session, character_id=self.cid, text="Question")
        self.assertTrue(started.wait(1))
        before = self.engine.director_state()
        self.cmd("cue", session_id=session, character_id=self.cid, turn_id=before["turn_id"], sequence=before["sequence"], cue="listen")
        release.set()
        for _ in range(100):
            state = self.engine.director_state()
            if state["reply_status"] == "failed": break
            time.sleep(.01)
        self.assertEqual(state["reply_status"], "failed")
        self.assertEqual(state["reply_sequence"], state["sequence"])
        self.assertEqual(state["last_error_code"], "generation_failed")
        self.assertEqual(self.engine.ollama.status, "inference_failed")

    def test_generation_is_bounded_and_old_session_cannot_publish(self):
        started = threading.Event(); release = threading.Event(); calls = []
        def delayed(persona, question, timeout=18):
            calls.append(question); started.set(); release.wait(2); return "late " + question
        self.engine.ollama.generate = delayed
        session = self.connect()
        self.cmd("submit_text", session_id=session, character_id=self.cid, text="first")
        self.assertTrue(started.wait(1))
        state = self.engine.director_state()
        with self.assertRaisesRegex(RuntimeError, "generation_busy"):
            self.cmd("submit_text", session_id=session, character_id=self.cid, text="second")
        self.assertEqual(len(calls), 1)
        self.cmd("end", session_id=session, character_id=self.cid)
        replacement = self.engine.characters[1]["character_id"]
        attempt = self.cmd("queue", character_id=replacement)["pending_attempt_id"]
        next_session = self.cmd("answer", character_id=replacement, attempt_id=attempt)["session_id"]
        with self.assertRaisesRegex(RuntimeError, "generation_busy"):
            self.cmd("submit_text", session_id=next_session, character_id=replacement, text="new session")
        release.set()
        for _ in range(100):
            if not self.engine.generation_running: break
            time.sleep(.01)
        self.assertEqual(self.engine.reply_text, "")
        self.assertEqual(self.engine.reply_status, "empty")

    def test_interruption_rejects_delayed_result(self):
        started = threading.Event(); release = threading.Event()
        def delayed(persona, question, timeout=18):
            started.set(); release.wait(2); return "late answer"
        self.engine.ollama.generate = delayed
        session = self.connect()
        self.cmd("submit_text", session_id=session, character_id=self.cid, text="Question")
        self.assertTrue(started.wait(1))
        state = self.engine.director_state()
        self.cmd("interrupt", session_id=session, character_id=self.cid, turn_id=state["turn_id"], sequence=state["sequence"])
        release.set(); time.sleep(.05)
        self.assertEqual(self.engine.reply_text, "")
        self.assertEqual(self.engine.program_state()["speech_text"], "")

    def test_private_state_and_unheard_history(self):
        session = self.connect()
        self.cmd("submit_text", session_id=session, character_id=self.cid, text="What is the question?")
        for _ in range(100):
            state = self.engine.director_state()
            if state["reply_status"] == "ready": break
            time.sleep(.01)
        self.assertEqual(state["reply_text"], "A fresh answer to: What is the question?")
        self.assertEqual(self.engine.program_state()["speech_text"], "")
        self.assertEqual(self.engine.store.count_heard(self.cid), 0)
        with self.assertRaisesRegex(RuntimeError, "playback_unavailable"):
            self.cmd("acknowledge_playback", session_id=session, character_id=self.cid, turn_id=state["turn_id"], sequence=state["sequence"], heard_text=state["reply_text"])
        self.assertEqual(self.engine.store.count_heard(self.cid), 0)

    def test_sequence_dedup_and_cue_allowlist(self):
        session = self.connect()
        state = self.engine.director_state()
        with self.assertRaisesRegex(ValueError, "cue_not_allowed"):
            self.cmd("cue", session_id=session, character_id=self.cid, cue="run_shell", turn_id=state["turn_id"], sequence=state["sequence"])
        state = self.engine.director_state()
        self.cmd("cue", session_id=session, character_id=self.cid, cue="laugh", turn_id=state["turn_id"], sequence=state["sequence"])
        state = self.engine.director_state()
        with self.assertRaisesRegex(RuntimeError, "stale_turn"):
            self.cmd("cue", session_id=session, character_id=self.cid, cue="idle", turn_id=state["turn_id"]-1, sequence=state["sequence"]-1)

    def test_auth_limits_flat_program_and_runtime_info(self):
        token = "test-secret-" + "x" * 40
        server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.engine, token, "127.0.0.1"))
        thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
        base = f"http://127.0.0.1:{server.server_port}"
        try:
            with self.assertRaises(urllib.error.HTTPError) as err:
                urllib.request.urlopen(base + "/v1/state")
            self.assertEqual(err.exception.code, 401)
            req = urllib.request.Request(base + "/v1/program", headers={"Authorization":"Bearer " + token})
            doc = json.loads(urllib.request.urlopen(req).read())
            self.assertEqual(doc["speech_text"], "")
            self.assertNotIn("reply_text", doc)
            payload = b"{" + b" " * (64 * 1024)
            req = urllib.request.Request(base + "/v1/command", data=payload, headers={"Authorization":"Bearer " + token,"Content-Type":"application/json"}, method="POST")
            with self.assertRaises(urllib.error.HTTPError) as err:
                urllib.request.urlopen(req)
            self.assertEqual(err.exception.code, 413)
        finally:
            server.shutdown(); server.server_close()

if __name__ == "__main__": unittest.main()

