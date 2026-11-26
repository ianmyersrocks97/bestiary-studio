from __future__ import annotations

import io
import json
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from conversation_stream import PhraseBuffer, stream_phrases  # noqa: E402


class FakeResponse:
    """Fake urllib response yielding NDJSON bytes lines."""

    def __init__(self, lines):
        self._lines = [ln if isinstance(ln, bytes) else ln.encode() for ln in lines]
        self._index = 0
        self.closed = False

    def __iter__(self):
        return self

    def __next__(self):
        if self._index >= len(self._lines):
            raise StopIteration
        line = self._lines[self._index]
        self._index += 1
        return line

    def read(self, n=-1):
        return b"".join(self._lines)

    def close(self):
        self.closed = True


def ndjson(obj, done=False):
    line = dict(obj)
    if done:
        line["done"] = True
    return json.dumps(line)


class ConversationStreamTests(unittest.TestCase):
    def _stream(self, lines, **kw):
        fake = FakeResponse(lines)
        opener = patch("conversation_stream.urllib.request.urlopen", return_value=fake).start()
        self.addCleanup(patch.stopall)
        return stream_phrases("http://127.0.0.1:1", "m", "persona", "q", **kw), fake

    def test_chunks_before_done_yield_phrases(self):
        stream, _ = self._stream([
            ndjson({"message": {"content": "Hello there. "}}),
            ndjson({"message": {"content": "How are you"}}),
            ndjson({}, done=True),
        ])
        got = list(stream)
        self.assertEqual(got, ["Hello there.", "How are you"])

    def test_ignore_reasoning_thinking(self):
        stream, _ = self._stream([
            ndjson({"message": {"content": "", "thinking": "secret chain"}}),
            ndjson({"message": {"content": "Hi."}}),
            ndjson({}, done=True),
        ])
        self.assertEqual(list(stream), ["Hi."])

    def test_callbacks_fire_once(self):
        token_calls = []
        phrase_calls = []
        stream, _ = self._stream([
            ndjson({"message": {"content": "First bit. "}}),
            ndjson({"message": {"content": "Second bit."}}),
            ndjson({}, done=True),
        ],
            on_first_token=lambda: token_calls.append(1),
            on_first_phrase=lambda: phrase_calls.append(1),
        )
        got = list(stream)
        self.assertEqual(len(token_calls), 1)
        self.assertEqual(len(phrase_calls), 1)
        self.assertEqual(got, ["First bit.", "Second bit."])

    def test_stale_cancellation_stops_output(self):
        current = [True]
        stream, _ = self._stream([
            ndjson({"message": {"content": "A. "}}),
            ndjson({"message": {"content": "B. "}}),
            ndjson({}, done=True),
        ], is_current=lambda: current[0])
        got = []
        it = iter(stream)
        got.append(next(it))
        current[0] = False
        with self.assertRaises(StopIteration):
            next(it)
        self.assertEqual(got, ["A."])

    def test_sentences_decimal_abbreviation_long_phrase(self):
        buf = PhraseBuffer()
        got = []
        got += buf.feed("Dr. Smith went to the U.S.A. e.g. test. Price is 3.14 now. ")
        got += buf.feed("Mr. Jones said hi.")
        got += buf.finish()
        self.assertEqual(got[-1], "Mr. Jones said hi.")
        self.assertIn("Price is 3.14 now.", got)

        long_buf = PhraseBuffer()
        long_out = []
        long_out += long_buf.feed("word " * 40)
        self.assertTrue(long_out, "long unpunctuated text should release by word cap")

        clause_buf = PhraseBuffer()
        clause_out = []
        clause_out += clause_buf.feed("one two three four five six seven eight, nine ten.")
        self.assertTrue(any("," in p for p in clause_out), "clause break after >=8 words")

    def test_final_done_content_and_token_boundary_numbers(self):
        stream, fake = self._stream([ndjson({"message": {"content": "A final reply."}}, done=True)])
        self.assertEqual(list(stream), ["A final reply."])
        self.assertTrue(fake.closed)
        buf = PhraseBuffer()
        self.assertEqual(buf.feed("Hello Dr."), [])
        self.assertEqual(buf.feed(" Smith paid 3."), [])
        result = buf.feed("14 today. Next") + buf.finish()
        self.assertEqual(result, ["Hello Dr. Smith paid 3.14 today.", "Next"])

    def test_error_and_limits(self):
        # HTTP error
        with patch("conversation_stream.urllib.request.urlopen", side_effect=OSError("down")):
            with self.assertRaises(RuntimeError):
                list(stream_phrases("http://x", "m", "p", "q"))

        # malformed line
        stream, _ = self._stream(["not json"])
        with self.assertRaises(RuntimeError):
            list(stream)

        # error field in doc
        stream, _ = self._stream([ndjson({"error": "boom"})])
        with self.assertRaises(RuntimeError):
            list(stream)

        # oversize total content
        stream, _ = self._stream([
            ndjson({"message": {"content": "x" * 9000}}),
        ])
        with self.assertRaises(RuntimeError):
            list(stream)


if __name__ == "__main__":
    unittest.main()
