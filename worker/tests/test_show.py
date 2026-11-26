from __future__ import annotations

import io
import sys
import tempfile
import threading
import time
import unittest
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server import Engine

ROOT = Path(__file__).resolve().parents[2]


class Model:
    installed = True
    ready = False
    models = ["test"]
    def generate(self, persona, question, timeout=18):
        self.context = persona
        return "I heard your question about " + question


class Voice:
    def available(self):
        return True
    def synthesize(self, text, **kwargs):
        stream = io.BytesIO()
        with wave.open(stream, "wb") as wav:
            wav.setparams((1, 2, 24000, 2400, "NONE", ""))
            wav.writeframes(b"\0\0" * 2400)
        return stream.getvalue(), 100
    def close(self):
        pass


class ShowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.e = Engine(ROOT, Path(self.tmp.name), True, Model())
        self.e.mom_voice = Voice()
        self.p = self.e.performance

    def tearDown(self):
        self.p.enabled = False
        if self.p.worker:
            self.p.worker.join(2)
        self.e.store.db.close()
        self.tmp.cleanup()

    def speak(self):
        self.p.next_at = 0
        self.p.tick()
        self.p.worker.join(2)
        self.assertTrue(self.e.audio_segment_id)

    def acknowledge(self):
        e = self.e
        return e.command({"command": "acknowledge_playback", "session_id": e.session, "character_id": e.active,
                          "turn_id": e.turn, "sequence": e.sequence, "segment_id": e.audio_segment_id, "heard_text": e.audio_text})

    def test_only_completed_playback_drives_silence_reactions(self):
        self.assertFalse(self.p.enabled)
        self.p.configure({"enabled": True})
        self.speak()
        original_segment = self.e.audio_segment_id
        for _ in range(4):
            self.p.next_at = 0
            self.p.tick()
        self.assertEqual(self.p.ignored, 0)
        self.assertEqual(self.e.audio_segment_id, original_segment)
        self.assertEqual(self.e.store.count_heard(self.e.active), 0)
        expected = ["confusion", "boredom", "sadness", "anger", "disgust", "smug", "confusion", "boredom"]
        for emotion in expected:
            self.acknowledge()
            self.speak()
            self.assertEqual(self.e.expression, emotion)
            self.assertIn(self.p.scene["name"], self.e.audio_text)
        self.assertEqual(self.p.ignored, 8)
        self.assertEqual(self.e.store.count_heard(self.e.active), 8)

    def test_shuffled_cast_is_a_no_repeat_bag_with_new_session(self):
        self.p.configure({"enabled": True})
        callers, sessions = [self.e.active], [self.e.session]
        for _ in range(len(self.e.characters) - 1):
            self.p.configure({"action": "next_character"})
            callers.append(self.e.active)
            sessions.append(self.e.session)
            self.assertEqual(self.e.motion, "walk")
        self.assertEqual(len(set(callers)), len(self.e.characters))
        self.assertEqual(len(set(sessions)), len(self.e.characters))
        self.assertTrue(all(s.get("resource") for s in self.p.scenes))

    def test_next_caller_covers_each_caller_location_pair_before_repeating(self):
        self.p.configure({"enabled": True})
        pairs = {(self.e.active, self.p.scene["scene_id"])}
        total = len(self.e.characters) * len(self.p.scenes)
        for _ in range(total - 1):
            old = (self.e.active, self.p.scene["scene_id"])
            self.p.configure({"action": "next_character"})
            pair = (self.e.active, self.p.scene["scene_id"])
            self.assertNotEqual(pair, old)
            pairs.add(pair)
        self.assertEqual(len(pairs), total)

    def test_manual_next_location_visits_every_scene(self):
        seen = {self.p.scene["scene_id"]}
        for _ in range(len(self.p.scenes) - 1):
            previous = self.p.scene["scene_id"]
            self.p.configure({"action": "next_location"})
            self.assertNotEqual(self.p.scene["scene_id"], previous)
            seen.add(self.p.scene["scene_id"])
        self.assertEqual(seen, {s["scene_id"] for s in self.p.scenes})

    def test_starting_show_on_an_existing_call_starts_its_rotation_clock(self):
        cid = self.e.characters[0]["character_id"]
        queued = self.e.command({"command": "queue", "character_id": cid})["state"]
        self.e.command({"command": "answer", "character_id": cid, "attempt_id": queued["pending_attempt_id"]})
        started = time.monotonic()
        self.p.configure({"enabled": True})
        self.assertEqual(self.e.active, cid)
        self.assertGreaterEqual(self.p.caller_since, started)
        self.assertEqual(self.e.motion, "walk")

    def test_old_voice_cannot_publish_after_caller_change_pause_or_end(self):
        for action in ("next_character", "pause", "end"):
            entered, release = threading.Event(), threading.Event()
            class Delayed(Voice):
                def synthesize(self, text, **kwargs):
                    entered.set()
                    release.wait(2)
                    return super().synthesize(text, **kwargs)
            self.e.mom_voice = Delayed()
            self.p.configure({"enabled": True})
            self.p.tick()
            self.assertTrue(entered.wait(1))
            old = self.e.session
            if action == "pause":
                self.p.configure({"enabled": False})
            elif action == "end":
                self.e.command({"command": "end", "session_id": old, "character_id": self.e.active})
            else:
                self.p.configure({"action": action})
            release.set()
            self.p.worker.join(2)
            self.assertFalse(self.e.audio_segment_id)
            self.assertFalse(self.e.generation_running)
            if action == "next_character":
                self.assertNotEqual(old, self.e.session)
            else:
                self.assertFalse(self.p.enabled)

    def test_current_host_speech_resets_attention_and_invalidates_audio(self):
        self.p.configure({"enabled": True})
        self.speak()
        old_turn = self.e.turn
        self.p.ignored = 4
        with self.assertRaises(RuntimeError):
            self.p.configure({"host_speaking": True, "session_id": "old"})
        self.p.configure({"host_speaking": True, "session_id": self.e.session})
        self.assertGreater(self.e.turn, old_turn)
        self.assertFalse(self.e.audio_segment_id)
        self.assertEqual(self.p.ignored, 0)
        self.assertEqual(self.p.attention, "engaged")
        self.p.tick()
        self.assertFalse(self.e.audio_segment_id)
        self.p.configure({"host_speaking": False, "session_id": self.e.session})

    def test_host_question_uses_scene_and_spoken_reply_preserves_mom_backend(self):
        self.p.configure({"enabled": True})
        self.e.command({"command": "submit_text", "session_id": self.e.session, "character_id": self.e.active, "text": "why are you a fraud?"})
        deadline = time.monotonic() + 2
        while self.e.generation_running and time.monotonic() < deadline:
            time.sleep(.01)
        self.assertIn(self.p.scene["name"], self.e.ollama.context)
        self.assertIn("fraud", self.e.audio_text)
        self.assertEqual(self.e.expression, "anger")
        self.assertEqual(self.p.ignored, 0)
        self.assertTrue(self.e.audio_segment_id)
        self.assertEqual(self.e.settings["voice_backend"], "mom_kokoro")

    def test_adult_context_stays_bounded_and_arrivals_have_no_forced_question(self):
        self.p.configure({"enabled": True})
        cid=self.e.active
        self.e.store.save_context(cid,self.e.by_id[cid]["persona"],"saved memory "*1000,"episode "*1000)
        for i in range(12): self.e.store.heard("fixture",cid,i,i,"old heard line "+str(i)+" x"*1000)
        context=self.e._dialogue_context(cid)
        self.assertLessEqual(len(context),6000)
        self.assertIn("uncensored profanity",context)
        self.assertIn("specific beliefs conflict",context)
        self.assertIn(self.e.by_id[cid]["name"],context)
        self.assertNotIn("old heard line 0 ",context)
        self.assertNotIn("Are you with me?",self.p._line()[0])

    def test_user_quote_provenance_is_kept_and_used(self):
        self.p.configure({"enabled": True})
        self.e.store.set_setting("quotes:" + self.e.active, '[{"text":"A verified character saying.","source":"Ian supplied script"}]')
        self.speak()
        self.assertIn("A verified character saying.", self.e.audio_text)
        self.assertEqual(self.p.quote_source, "Ian supplied script")
        with self.assertRaises(ValueError):
            self.p.configure({"action": "emotion", "emotion": "not-allowlisted"})

    def test_catalog_rehearsal_lines_include_source_and_changed_bank_resets_safely(self):
        self.p.configure({"enabled": True})
        art = self.p.characters[self.e.active]
        art["quotes"] = []
        art["rehearsal_lines"] = [{"text": "Character-specific line.", "source": "Reviewed rehearsal catalog"}]
        self.p._line()
        self.assertEqual(self.p.quote, "Character-specific line.")
        self.assertEqual(self.p.quote_source, "Reviewed rehearsal catalog")
        self.e.store.set_setting("quotes:" + self.e.active, '[{"text":"New sourced line.","source":"Host supplied"}]')
        self.p._line()
        self.assertEqual(self.p.quote, "New sourced line.")
        self.assertEqual(self.p.quote_source, "Host supplied")

    def test_manual_caller_change_during_host_speech_cannot_stall_show(self):
        self.p.configure({"enabled": True})
        self.p.configure({"host_speaking": True, "session_id": self.e.session})
        self.p.configure({"action": "next_character"})
        self.assertFalse(self.p.host_speaking)
        self.speak()

    def test_caller_change_preserves_explicit_stop_motion(self):
        self.p.configure({"enabled": True})
        self.e.motion = "stop"
        self.p.configure({"action": "next_character"})
        self.assertEqual(self.e.motion, "stop")

    def test_explicit_scene_change_cancels_a_queued_host_answer(self):
        self.p.configure({"enabled": True})
        self.p.pending_host = (self.e.session, self.e.active, "This was asked in the old scene.")
        self.p.configure({"action": "next_location"})
        self.assertIsNone(self.p.pending_host)


if __name__ == "__main__":
    unittest.main()
