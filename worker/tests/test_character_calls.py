"""Reproducible lifecycle and resumable-aside checks, with no live model use."""
import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from http.server import ThreadingHTTPServer
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server import Engine, make_handler

ROOT = Path(__file__).resolve().parents[2]


class Dialogue:
    installed = ready = True
    def generate(self, persona, question, timeout=18):
        return "The entire system is completely ridiculous."


class CharacterCallTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.e = Engine(ROOT, Path(self.tmp.name), True, Dialogue())
        self.e.art_runtime.bootstrap_demo()
        # Load the prepared source cast into an isolated profile, preserving the
        # actual caller identities without touching the production profile.
        cast = json.loads((ROOT / "packages/voice-cast.json").read_text())["callers"]
        cast += json.loads((ROOT / "packages/featured-callers.json").read_text())["callers"]
        for row in cast:
            rid = row["character_id"]
            # Asset preparation has its own source/hash regression suite. These
            # lifecycle tests bind its exact portable cast identities once.
            record = dict(character_id=rid, name=row["name"], source_sheet_id=row["canonical_id"], canonical_id=row["canonical_id"], persona=row["persona"], approved_rig=False, voice_status="configured_unverified")
            self.e.by_id[rid] = record
            self.e.art_runtime._valid_callers[rid] = record
            self.e.profile_ids[row["character_id"]] = "test-" + row["canonical_id"]
        self.rows = self.e.calls.assets.characters
        self.e.synthesize_phrase = lambda text, cid, current: (b"RIFF-test", 100, [])
        self.e.calls.preflight = lambda rid: None  # Source provenance is exercised by asset tests.
        self.e.calls.prepare_announcement = lambda current: b"RIFF-mom"
        self.e.calls.choose_location = lambda rid, requested=None: ""  # Registry assignments have their own source tests.
        self.e.whisper.model_path = ""  # Unit lifecycle checks never load inference models.
        self.e.cooldown = 0

    def tearDown(self):
        self.e.closed = True
        self.e.calls.props.reset()
        deadline = time.monotonic() + 2
        while self.e.generation_running and time.monotonic() < deadline:
            time.sleep(.01)
        self.e.store.db.close()
        self.tmp.cleanup()

    def event(self, event, cid="P-003", call="test-call", **extra):
        wait = extra.pop("wait", True)
        result = self.e.calls.receive(dict(event="character_call." + event, character_id=cid, call_id=call, **extra))
        if event == "incoming" and wait and result["state"]["status"] == "preparing":
            deadline = time.monotonic() + 3
            while self.e.calls.preparation and not self.e.calls.preparation["voice_ready"] and time.monotonic() < deadline:
                time.sleep(.005)
            self.e.calls.visuals_ready(self.e.calls.runtime_id(cid), call)
            result["state"] = self.e.calls.state()
        return result

    def test_all_37_incoming_answer_end_keep_identity_and_voice_settings(self):
        before = dict(self.e.profile_ids)
        original = {k: self.e.settings[k] for k in ("voice_backend", "voice_rehearsal_enabled")}
        for n, cid in enumerate(self.rows):
            with self.subTest(character=cid):
                call = "cast-call-" + str(n)
                incoming = self.event("incoming", cid, call)["state"]
                self.assertEqual((incoming["status"], incoming["character_id"], incoming["call_id"]), ("incoming", cid, call))
                self.assertIn(cid, incoming["ringtone_url"])
                active = self.event("answer", cid, call)["state"]
                self.assertEqual((active["status"], self.e.call_id), ("active", call))
                self.assertEqual(self.e.calls.canonical(self.e.active), cid)
                ended = self.event("end", cid, call)["state"]
                self.assertEqual(ended["status"], "ended")
                self.assertFalse(self.e.audio_segments)
                self.assertEqual({k: self.e.settings[k] for k in original}, original)
        self.assertEqual(self.e.profile_ids, before)

    def test_duplicates_busy_stale_and_missing_voice(self):
        self.event("incoming")
        self.assertEqual(self.event("incoming")["state"]["call_id"], "test-call")
        with self.assertRaisesRegex(RuntimeError, "busy"):
            self.event("incoming", "P-004", "other-call")
        with self.assertRaisesRegex(RuntimeError, "stale"):
            self.event("answer", call="stale")
        self.event("reject")
        self.assertEqual(self.e.calls.state()["reason"], "rejected")
        rid = self.e.calls.runtime_id("P-004")
        self.e.profile_ids.pop(rid)
        with self.assertRaisesRegex(RuntimeError, "character_voice_not_assigned"):
            self.event("incoming", "P-004", "missing-profile")

    def test_director_queue_waits_for_visual_and_voice_readiness(self):
        rid = self.e.calls.runtime_id("P-003")
        result = self.e.command(dict(command="prepare_character_call", character_id=rid, call_id="director-button"))
        self.assertEqual(result["state"]["character_call"]["status"], "preparing")
        self.assertFalse(self.e.pending)
        deadline = time.monotonic() + 2
        while not self.e.calls.preparation["voice_ready"] and time.monotonic() < deadline:
            time.sleep(.005)
        self.e.calls.visuals_ready(rid, "director-button")
        self.assertEqual(self.e.calls.state()["status"], "incoming")
        self.assertEqual(self.e.pending, rid)

    def test_timeout_and_program_loss_clear_resources(self):
        self.event("incoming")
        self.e.pending_since = time.monotonic() - self.e.arm_timeout - 1
        self.e.expire_pending()
        self.assertEqual(self.e.calls.state()["status"], "ended")
        self.event("incoming", call="second-call")
        self.event("answer", call="second-call")
        self.e.calls.program_seen = time.monotonic() - 20
        self.e.calls.tick()
        self.assertIsNone(self.e.active)
        self.assertEqual(self.e.calls.state()["reason"], "character_program_unavailable")

    def test_aside_before_first_response_sentence_keeps_both_playback_receipts(self):
        self.event("incoming")
        self.event("answer")
        e = self.e
        e.command(dict(command="interrupt", session_id=e.session, character_id=e.active,
                       turn_id=e.turn, sequence=e.sequence))
        response_sequence = e.sequence
        e.calls.props.tick(force=True)
        deadline = time.monotonic() + 2
        while e.calls.props.interruption["status"] == "generating" and time.monotonic() < deadline:
            time.sleep(.005)
        aside = e.calls.props.interruption
        self.assertEqual(aside["status"], "ready")
        e.calls.props.audio(aside["id"])
        body = dict(interruption_id=aside["id"], session_id=e.session, character_id=e.active)
        e.calls.props.playback(body)
        e.calls.props.playback(body, complete=True)
        text = "I heard your objection. Here is my actual response."
        e.publish_audio(e.session, e.turn, response_sequence, e.active, text, b"RIFF-test", 100)
        segment = e.audio_segments[e.audio_segment_id]
        e.command(dict(command="acknowledge_playback", session_id=e.session, character_id=e.active,
                       turn_id=e.turn, sequence=segment["sequence"], segment_id=segment["segment_id"], heard_text=text))
        self.assertEqual([row["text"] for row in e.store.history(e.active)[-2:]], [aside["text"], text])

    def test_aside_preserves_response_context_and_serializes_changes(self):
        self.event("incoming")
        self.event("answer")
        deadline = time.monotonic() + 3
        while self.e.generation_running and time.monotonic() < deadline: time.sleep(.01)
        e = self.e
        e.audio_segments.clear()
        e.publish_audio(e.session, e.turn, e.sequence + 1, e.active, "The whole system is completely", b"first", 400)
        e.publish_audio(e.session, e.turn, e.sequence + 1, e.active, "ridiculous, and nobody notices.", b"second", 500)
        original = {sid: dict(s) for sid, s in e.audio_segments.items()}
        text, turn, session = e.reply_text, e.turn, e.session
        gate, started = threading.Event(), threading.Event()
        def synth(remark, cid, current):
            started.set(); gate.wait(2)
            return b"aside", 200, []
        e.synthesize_phrase = synth
        e.calls.props.tick(force=True)
        self.assertTrue(started.wait(2))
        first = e.calls.props.interruption["id"]
        e.calls.props.tick(force=True)
        self.assertEqual(e.calls.props.interruption["id"], first)
        e.performance.host_speaking = True  # Asides may happen while the host talks.
        gate.set()
        deadline = time.monotonic() + 3
        while e.calls.props.interruption["status"] == "generating" and time.monotonic() < deadline: time.sleep(.01)
        aside = e.calls.props.interruption
        self.assertEqual(aside["status"], "ready")
        self.assertEqual(e.audio_segments, original)
        self.assertEqual((e.reply_text, e.turn, e.session), (text, turn, session))
        prop = e.calls.props.current
        hand = prop['hand']
        # The old timer teleported a visible prop to the other hand. Even an
        # expired timer must preserve the original reviewed contact now.
        e.calls.props.next_hand_at = time.monotonic() - 1
        e.calls.props.next_at = time.monotonic() + 30
        e.calls.props.tick()
        self.assertEqual(e.calls.props.current['hand'], hand)
        self.assertIn(prop["name"].casefold(), aside["text"].casefold())
        self.assertEqual(e.calls.props.audio(first), b"aside")
        body = dict(interruption_id=first, session_id=session, character_id=e.active)
        e.calls.props.playback(body)
        e.calls.props.playback(body, complete=True)
        self.assertEqual(e.calls.props.interruption["status"], "heard")
        self.assertEqual(e.audio_segments, original)
        self.assertEqual(e.store.history(e.active)[-1]["text"], aside["text"])

    def test_camera_selection_persists_and_rejects_unknown_mode(self):
        for mode in ("full_face", "widescreen", "ambient_listening"):
            self.e.command(dict(command="set_camera_mode", value=mode))
            self.assertEqual(self.e.program_state()["call_camera_mode"], mode)
        with self.assertRaises(ValueError):
            self.e.command(dict(command="set_camera_mode", value="high_shelf"))

    def test_preparation_needs_both_voice_and_decoded_art(self):
        result = self.event("incoming", wait=False)
        self.assertEqual(result["state"]["status"], "preparing")
        self.assertIsNone(self.e.pending)
        deadline = time.monotonic() + 3
        while not self.e.calls.preparation["voice_ready"] and time.monotonic() < deadline:
            time.sleep(.005)
        self.assertIsNone(self.e.pending)
        with self.assertRaisesRegex(RuntimeError, "not_ready"):
            self.event("answer")
        self.e.calls.visuals_ready(self.e.calls.runtime_id("P-003"), "test-call")
        self.assertEqual(self.e.calls.state()["status"], "incoming")
        self.event("answer")
        self.assertTrue(self.e.audio_segments)
        self.assertTrue(self.e.performance.enabled)
        self.assertFalse(self.e.performance.shuffle_cast)

    def test_mom_names_each_inbound_caller_without_changing_their_voice(self):
        profiles=dict(self.e.profile_ids)
        for cid,name in [('P-001','President Trumpet'),('P-002','The Orange Invader')]:
            call='announcement-'+cid
            state=self.event('incoming',cid,call)['state']
            self.assertEqual(state['announcement_text'],'MOM Inc. Inbound call from '+name+'.')
            self.assertTrue(state['announcement_url'].endswith(call))
            self.e.calls.inbound_announcement = None  # Also exercise uncached introduction generation.
            with patch.object(self.e.mom_voice,'synthesize',return_value=(b'RIFF-mom',150)) as synth:
                self.assertEqual(self.e.calls.announcement_audio(call),b'RIFF-mom')
                self.assertEqual(self.e.calls.announcement_audio(call),b'RIFF-mom')
                synth.assert_called_once()
                self.assertNotIn('character_id',synth.call_args.kwargs)
            self.event('reject',cid,call)
            with self.assertRaisesRegex(RuntimeError,'stale_call_announcement'):
                self.e.calls.announcement_audio(call)
        self.assertEqual(profiles,self.e.profile_ids)

    def test_voice_failure_never_starts_ringing_and_can_be_cancelled(self):
        def fail(*args): raise RuntimeError("voicebox_engine_unconfigured")
        self.e.synthesize_phrase = fail
        self.event("incoming", wait=False)
        deadline = time.monotonic() + 3
        while self.e.calls.state()["status"] == "preparing" and time.monotonic() < deadline:
            time.sleep(.005)
        self.assertEqual(self.e.calls.state()["status"], "error")
        self.assertIsNone(self.e.pending)
        self.assertIsNone(self.e.active)
        self.assertFalse(self.e.calls.prepared_audio)

    def test_hangup_phrase_preempts_model_and_deadline_ends_call(self):
        self.event("incoming")
        self.event("answer")
        self.assertTrue(90 <= self.e.calls.end_at - self.e.calls.active_since <= 120)
        self.e.ollama.installed = False
        self.e.command(dict(command="submit_text", character_id=self.e.active, session_id=self.e.session,
                            text="Mom, hang up!"))
        self.assertIsNone(self.e.active)
        self.assertEqual(self.e.calls.state()["reason"], "host_hangup_phrase")
        self.assertFalse(self.e.calls.prepared_audio)
        self.assertFalse(self.e.audio_segments)
        self.event("incoming", call="deadline")
        self.event("answer", call="deadline")
        self.e.calls.end_at = time.monotonic() - 1
        self.e.calls.tick()
        self.assertIsNone(self.e.active)
        self.assertEqual(self.e.calls.state()["reason"], "character_goodbye")

    def test_microphone_transcript_hangup_ends_before_dialogue(self):
        self.event("incoming")
        self.event("answer")
        e = self.e
        session, rid, turn, seq = e.session, e.active, e.turn, e.sequence
        class Whisper:
            status = "ready"
            def transcribe(self, path): return "Mom, hang up!"
        e.whisper = Whisper()
        e.ollama.installed = False  # The escape command never needs an LLM.
        http = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(e, "test-call-token", "127.0.0.1"))
        threading.Thread(target=http.serve_forever, daemon=True).start()
        try:
            request = urllib.request.Request(f"http://127.0.0.1:{http.server_port}/v1/audio/transcribe",
                data=b"RIFF" + b"\0" * 4 + b"WAVE" + b"\0" * 16,
                headers={"Authorization": "Bearer test-call-token", "Content-Type": "audio/wav",
                    "X-Session-Id": session, "X-Character-Id": rid, "X-Turn-Id": str(turn), "X-Sequence": str(seq)})
            with urllib.request.urlopen(request, timeout=5) as reply:
                result = json.load(reply)
            self.assertTrue(result["call_ended"])
            self.assertIsNone(e.active)
            ends = [v for v in e.calls.events if v["event"] == "character_call.end"]
            self.assertEqual(len(ends), 1)
            self.assertEqual(ends[0]["reason"], "host_hangup_phrase")
            self.assertFalse(e.calls.prepared_audio)
        finally:
            http.shutdown()
            http.server_close()


if __name__ == "__main__": unittest.main()
