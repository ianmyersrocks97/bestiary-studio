"""Audio queue publication, acknowledgement, and playback ordering."""
from __future__ import annotations

import time
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server import Engine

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


class AudioQueueTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp = tempfile.TemporaryDirectory()
        self.engine = Engine(ROOT, Path(self.tmp.name), True, FakeOllama())
        self.cid = self.engine.characters[0]["character_id"]
        queued = self.engine.command({"command": "queue", "character_id": self.cid})["state"]
        state = self.engine.command({"command": "answer", "character_id": self.cid,
                                     "attempt_id": queued["pending_attempt_id"]})["state"]
        self.session = state["session_id"]

    def tearDown(self):
        self.engine.store.db.close()
        self.tmp.cleanup()

    def publish(self, seq, text="segment text", duration=100, phoneme_timing=None, turn=None, index=None):
        e = self.engine
        t = e.turn if turn is None else turn
        return e.publish_audio(self.session, t, seq, self.cid, text, b"RIFF-audio", duration,
                               phoneme_timing=phoneme_timing)

    def segment(self, sid):
        return self.engine.audio_segments[sid]

    def test_publication_assigns_unique_sequences_and_bounds_segments(self):
        e = self.engine
        self.publish(5, "first", 100)
        self.publish(5, "second", 100)
        self.publish(5, "third", 100)
        segs = sorted(e.audio_segments.values(), key=lambda s: s["sequence"])
        self.assertEqual([s["sequence"] for s in segs], [5, 6, 7])
        self.assertEqual(e.sequence, 7)
        self.assertEqual([s["text"] for s in segs], ["first", "second", "third"])
        # Bound: publishing past 16 does not grow the queue.
        for i in range(13):
            self.publish(100+i,f"seg{i}",100)
        with self.assertRaisesRegex(RuntimeError,"audio_queue_full"):
            self.publish(200,"must never disappear silently",100)
        self.assertEqual(len(e.audio_segments),16)

    def test_legacy_pointer_stays_on_first_unacknowledged_when_appending(self):
        e = self.engine
        self.publish(1, "first", 100)
        head = e.audio_segment_id
        self.publish(2, "second", 100)
        self.assertEqual(e.audio_segment_id, head)
        self.assertEqual(e.audio_text, "first")

    def test_earlier_ack_while_later_exists_saves_correct_text(self):
        e = self.engine
        self.publish(1, "alpha", 100)
        self.publish(2, "beta", 100)
        seg1 = [s for s in e.audio_segments.values() if s["sequence"] == 1][0]
        body = {"command": "acknowledge_playback", "session_id": self.session, "character_id": self.cid,
                "turn_id": e.turn, "sequence": seg1["sequence"], "segment_id": seg1["segment_id"],
                "heard_text": "alpha"}
        e.command(body)
        self.assertEqual(e.store.history(self.cid)[-1]["text"], "alpha")
        # Second segment remains unacknowledged and head moves to it.
        head = [s for s in e.audio_segments.values() if not s["acknowledged"]][0]
        self.assertEqual(e.audio_segment_id, head["segment_id"])
        self.assertEqual(e.audio_text, "beta")

    def test_out_of_order_ack_rejected(self):
        e = self.engine
        self.publish(1, "alpha", 100)
        self.publish(2, "beta", 100)
        seg2 = [s for s in e.audio_segments.values() if s["sequence"] == 2][0]
        body = {"command": "acknowledge_playback", "session_id": self.session, "character_id": self.cid,
                "turn_id": e.turn, "sequence": seg2["sequence"], "segment_id": seg2["segment_id"],
                "heard_text": "beta"}
        with self.assertRaisesRegex(RuntimeError, "stale_or_duplicate_ack"):
            e.command(body)
        self.assertFalse(seg2["acknowledged"])

    def test_stale_ack_rejected(self):
        e = self.engine
        self.publish(1, "alpha", 100)
        seg = list(e.audio_segments.values())[0]
        e.command({"command": "acknowledge_playback", "session_id": self.session, "character_id": self.cid,
                   "turn_id": e.turn, "sequence": seg["sequence"], "segment_id": seg["segment_id"],
                   "heard_text": "alpha"})
        with self.assertRaisesRegex(RuntimeError, "stale_or_duplicate_ack"):
            e.command({"command": "acknowledge_playback", "session_id": self.session, "character_id": self.cid,
                       "turn_id": e.turn, "sequence": seg["sequence"], "segment_id": seg["segment_id"],
                       "heard_text": "alpha"})

    def test_full_text_required_for_stored_segment(self):
        e = self.engine
        self.publish(1, "alpha beta gamma", 100)
        seg = list(e.audio_segments.values())[0]
        with self.assertRaisesRegex(ValueError, "invalid_heard_text"):
            e.command({"command": "acknowledge_playback", "session_id": self.session, "character_id": self.cid,
                       "turn_id": e.turn, "sequence": seg["sequence"], "segment_id": seg["segment_id"],
                       "heard_text": "alpha"})
        self.assertFalse(seg["acknowledged"])

    def test_failed_playback_invalidates_queue_without_recording_heard(self):
        e=self.engine
        self.publish(1,"unheard",100)
        sid=e.audio_segment_id
        previous=e.turn
        e.command({"command":"playback_failed","session_id":self.session,"character_id":self.cid,"turn_id":e.turn,"segment_id":sid})
        self.assertGreater(e.turn,previous)
        self.assertFalse(e.audio_segments)
        self.assertEqual(e.last_error,"program_audio_failed")
        self.assertFalse(e.store.history(self.cid))

    def test_acknowledged_audio_frees_capacity_without_losing_metadata(self):
        e=self.engine
        for index in range(16): self.publish(index,"phrase "+str(index),100)
        head=e.audio_segments[e.audio_segment_id]
        e.command({"command":"acknowledge_playback","session_id":self.session,"character_id":self.cid,"turn_id":e.turn,"sequence":head["sequence"],"segment_id":head["segment_id"],"heard_text":head["text"]})
        self.assertNotIn("audio",head)
        self.publish(17,"next phrase",100)
        self.assertEqual(len(e.audio_segments),17)
        self.assertEqual(sum(not s["acknowledged"] for s in e.audio_segments.values()),16)

    def test_public_metadata_excludes_audio_bytes(self):
        e = self.engine
        self.publish(1, "alpha", 100, phoneme_timing=[{"start_ms": 0, "end_ms": 100, "phoneme": "a", "viseme": "REST"}])
        doc = e.program_state()
        self.assertIn("audio_segments", doc)
        item = doc["audio_segments"][0]
        self.assertEqual(set(item), {"segment_id", "text", "duration_ms", "sequence", "phoneme_timing", "acknowledged"})
        self.assertNotIn("audio", item)
        self.assertEqual(item["text"], "alpha")
        self.assertEqual(item["duration_ms"], 100)
        self.assertEqual(item["sequence"], 1)
        self.assertFalse(item["acknowledged"])
        # Legacy public fields point at the head segment.
        self.assertEqual(doc["audio_text"], "alpha")
        self.assertEqual(doc["audio_segment_id"], item["segment_id"])
        self.assertEqual(doc["pending_character_id"], "")
        self.assertEqual(doc["pending_character_name"], "")
        self.assertTrue(doc["generation_complete"])

    def test_playback_started_sets_playing_and_is_idempotent(self):
        e = self.engine
        self.publish(1, "alpha", 100)
        seg = list(e.audio_segments.values())[0]
        e.command({"command": "playback_started", "session_id": self.session, "character_id": self.cid,
                   "turn_id": e.turn, "sequence": seg["sequence"], "segment_id": seg["segment_id"]})
        self.assertTrue(e.program_playing)
        self.assertIsInstance(seg["playback_started"], float)
        start = seg["playback_started"]
        e.command({"command": "playback_started", "session_id": self.session, "character_id": self.cid,
                   "turn_id": e.turn, "sequence": seg["sequence"], "segment_id": seg["segment_id"]})
        self.assertEqual(seg["playback_started"], start)

    def test_ack_sets_playing_false(self):
        e = self.engine
        self.publish(1, "alpha", 100)
        seg = list(e.audio_segments.values())[0]
        e.command({"command": "playback_started", "session_id": self.session, "character_id": self.cid,
                   "turn_id": e.turn, "sequence": seg["sequence"], "segment_id": seg["segment_id"]})
        self.assertTrue(e.program_playing)
        e.command({"command": "acknowledge_playback", "session_id": self.session, "character_id": self.cid,
                   "turn_id": e.turn, "sequence": seg["sequence"], "segment_id": seg["segment_id"],
                   "heard_text": "alpha"})
        self.assertFalse(e.program_playing)

    def test_all_acknowledged_marks_heard(self):
        e = self.engine
        e.generation_complete = True
        self.publish(1, "alpha", 100)
        self.publish(2, "beta", 100)
        for s in sorted(e.audio_segments.values(), key=lambda x: x["sequence"]):
            e.command({"command": "acknowledge_playback", "session_id": self.session, "character_id": self.cid,
                       "turn_id": e.turn, "sequence": s["sequence"], "segment_id": s["segment_id"],
                       "heard_text": s["text"]})
        self.assertEqual(e.reply_status, "heard")
        self.assertEqual(e.store.count_heard(self.cid), 2)

    def test_not_all_acknowledged_stays_ready(self):
        e = self.engine
        e.generation_complete = True
        self.publish(1, "alpha", 100)
        self.publish(2, "beta", 100)
        seg1 = [s for s in e.audio_segments.values() if s["sequence"] == 1][0]
        e.command({"command": "acknowledge_playback", "session_id": self.session, "character_id": self.cid,
                   "turn_id": e.turn, "sequence": seg1["sequence"], "segment_id": seg1["segment_id"],
                   "heard_text": "alpha"})
        self.assertEqual(e.reply_status, "ready")


if __name__ == "__main__": unittest.main()
