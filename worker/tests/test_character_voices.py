import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "worker"))
from character_voices import load_voices, dialogue_context
from server import voicebox_audio


class CharacterVoiceTests(unittest.TestCase):
    def test_only_recorded_cast_gets_canonical_dialogue(self):
        voices = load_voices(ROOT)
        cast = json.loads((ROOT / "packages/voice-cast.json").read_text(encoding="utf-8"))["callers"]
        cast += json.loads((ROOT / "packages/featured-callers.json").read_text(encoding="utf-8"))["callers"]
        self.assertEqual(set(voices), {c["canonical_id"] for c in cast})
        self.assertEqual(len(voices), 37)
        for character in cast:
            with self.subTest(character=character["canonical_id"]):
                context = dialogue_context(character, voices, "anger")
                self.assertIn(character["name"], context)
                for code in ("L1", "L2", "L3"):
                    self.assertIn(voices[character["canonical_id"]]["clips"][code]["spoken_text"], context)
                self.assertIn("fresh thought", context)
                self.assertIn("Delivery guidance (silent):", context)
        self.assertEqual(dialogue_context({"source_sheet_id": "P-073"}, voices), "")
        self.assertIn("President Trumpet",dialogue_context({"canonical_id": "P-001"}, voices))
        self.assertIn("Orange Invader",dialogue_context({"canonical_id": "P-002"}, voices))

    def test_qwen_uses_small_installed_clone_or_preserves_loaded_model(self):
        for models, expected in [
            ([{"model_name": "qwen-tts-0.6B", "downloaded": True}], "0.6B"),
            ([{"model_name": "qwen-tts-0.6B", "downloaded": True},
              {"model_name": "qwen-tts-1.7B", "downloaded": True, "loaded": True}], "1.7B"),
        ]:
            with self.subTest(size=expected):
                replies = [io.BytesIO(b'{"default_engine":"qwen"}'),
                           io.BytesIO(json.dumps({"models": models}).encode()),
                           io.BytesIO(b'{"id":"test-generation"}'),
                           io.BytesIO(b'{"status":"completed","duration":1.25}'), io.BytesIO(b"test-wav")]
                with patch("server.urllib.request.urlopen", side_effect=replies) as http:
                    audio, duration = voicebox_audio("http://127.0.0.1:17493", "profile", "A fresh line.")
                self.assertEqual((audio, duration), (b"test-wav", 1250))
                generation = json.loads(http.call_args_list[2].args[0].data)
                self.assertEqual(generation["model_size"], expected)
                self.assertFalse(generation["personality"])

    def test_status_poll_timeout_recovers_without_duplicate_generation(self):
        replies = [io.BytesIO(b'{"default_engine":"qwen"}'),
                   io.BytesIO(b'{"models":[{"model_name":"qwen-tts-0.6B","downloaded":true}]}'),
                   io.BytesIO(b'{"id":"slow-status"}'), TimeoutError("poll timed out"),
                   io.BytesIO(b'{"status":"completed","duration":1}'), io.BytesIO(b"test-wav")]
        with patch("server.urllib.request.urlopen", side_effect=replies) as http:
            self.assertEqual(voicebox_audio("http://127.0.0.1:17493", "profile", "Fresh."), (b"test-wav", 1000))
        self.assertEqual(sum(call.args[0].full_url.endswith("/generate") for call in http.call_args_list), 1)

    def test_overall_timeout_cancels_inflight_generation(self):
        replies = [io.BytesIO(b'{"default_engine":"qwen"}'),
                   io.BytesIO(b'{"models":[{"model_name":"qwen-tts-0.6B","downloaded":true}]}'),
                   io.BytesIO(b'{"id":"timed-out"}'), io.BytesIO(b'{}')]
        with patch("server.urllib.request.urlopen", side_effect=replies) as http:
            with self.assertRaisesRegex(RuntimeError, "voicebox_timeout"):
                voicebox_audio("http://127.0.0.1:17493", "profile", "Fresh.", timeout=0)
        self.assertEqual(http.call_args.args[0].full_url, "http://127.0.0.1:17493/generate/timed-out/cancel")


if __name__ == "__main__":
    unittest.main()
