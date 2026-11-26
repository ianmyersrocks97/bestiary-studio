"""Timing must follow the actual chunks, resampling, and active audio identity."""
import io
from pathlib import Path
import sys
from types import SimpleNamespace
import wave

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mom_voice_host
from mom_voice import SpeechResult
from server import Engine

ROOT = Path(__file__).resolve().parents[2]


class Result:
    def __init__(self, phonemes, durations, samples):
        self.phonemes = phonemes
        self.pred_dur = durations
        self.audio = np.zeros(samples, dtype=np.float32)

    def __iter__(self):
        yield "unused text"
        yield self.phonemes
        yield self.audio


class Pipeline:
    model = SimpleNamespace(vocab={"m": 1, "a": 2, "o": 3})

    def __init__(self, results):
        self.results = results

    def __call__(self, *args, **kwargs):
        return self.results


def test_host_keeps_chunk_boundaries_and_rescales_to_resampled_audio(tmp_path, monkeypatch):
    monkeypatch.setattr(mom_voice_host, "_pitch_adjust", lambda audio, *_: np.repeat(audio, 2))
    response = mom_voice_host._render(Pipeline([
        Result("ma", [1, 3, 2, 2], 2400), Result("o", [2, 4, 2], 1200)]),
        {"id": "abc123", "text": "test", "temp_dir": str(tmp_path / "tmp" / "mom-voice")}, "bf_isabella", .85)
    cues = response["phoneme_timing"]
    with wave.open(str(tmp_path / "tmp" / "mom-voice" / response["wav"]), "rb") as wav:
        assert wav.getnframes() == 7200
    assert cues[3]["end_ms"] == cues[4]["start_ms"] == 200
    assert cues[-1]["end_ms"] == 300
    assert response["timing_source"] == "kokoro_pred_dur"


def test_missing_durations_keep_audio_and_drop_partial_timeline(tmp_path):
    response = mom_voice_host._render(Pipeline([
        Result("ma", [1, 3, 2, 2], 2400), Result("o", None, 1200)]),
        {"id": "abc123", "text": "test", "temp_dir": str(tmp_path / "tmp" / "mom-voice")}, "bf_isabella", .85)
    assert response["samples"] == 3600
    assert response["phoneme_timing"] == []
    assert response["timing_source"] == "unavailable"


@pytest.mark.parametrize("change", ["pause", "end", "next_character"])
def test_timeline_belongs_to_segment_and_clears_on_invalidation(tmp_path, change):
    engine = Engine(ROOT, tmp_path, True, SimpleNamespace(installed=True, ready=False, models=[]))
    try:
        engine.performance.configure({"enabled": True})
        identity = engine.session, engine.turn, engine.sequence, engine.active
        cues = [{"start_ms": 0, "end_ms": 100, "phoneme": "m", "viseme": "MBP"}]
        engine.publish_audio(*identity, "hello", b"audio", 100, phoneme_timing=cues)
        assert engine.program_state()["phoneme_timing"] == cues
        original_segment = engine.audio_segment_id
        with pytest.raises(ValueError):
            engine.publish_audio(*identity, "bad", b"audio", 1, phoneme_timing=cues)
        assert engine.audio_segment_id == original_segment
        if change == "pause":
            engine.performance.configure({"enabled": False})
        elif change == "end":
            engine.command({"command": "end", "session_id": engine.session, "character_id": engine.active})
        else:
            engine.performance.configure({"action": "next_character"})
        assert engine.program_state()["phoneme_timing"] == []
        engine.publish_audio(*identity, "stale", b"audio", 100, phoneme_timing=cues)
        assert engine.program_state()["phoneme_timing"] == []
    finally:
        engine.performance.enabled = False
        engine.mom_voice.close()
        engine.store.db.close()


def test_speech_result_preserves_two_value_provider_api():
    speech = SpeechResult(b"wav", 100, [{"viseme": "MBP"}], "kokoro_pred_dur")
    audio, duration = speech
    assert (audio, duration) == (b"wav", 100)
