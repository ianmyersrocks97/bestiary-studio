from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from phoneme_timing import build_timeline, phoneme_to_viseme, validate_timeline


def test_uses_model_weights_with_bos_eos_and_exact_audio_end():
    timeline = build_timeline("mpa", [2, 1, 3, 4, 2], 1200, sample_rate=24000)

    assert [e["phoneme"] for e in timeline] == ["", "m", "p", "a", ""]
    assert [e["viseme"] for e in timeline] == ["REST", "MBP", "MBP", "AI", "REST"]
    assert [e["start_ms"] for e in timeline] == [0, 8.333, 12.5, 25, 41.667]
    assert [e["end_ms"] for e in timeline] == [8.333, 12.5, 25, 41.667, 50]
    assert timeline[-1]["end_ms"] == round(1200 * 1000 / 24000, 3)
    assert len({e["end_ms"] - e["start_ms"] for e in timeline}) > 1


def test_filters_vocab_before_duration_count_and_keeps_unknown_symbols_as_rest():
    timeline = build_timeline("ˈa?", [1, 2, 4, 3], 100, vocab={"a", "?"})

    assert [e["phoneme"] for e in timeline] == ["", "a", "?", ""]
    assert [e["viseme"] for e in timeline] == ["REST", "AI", "REST", "REST"]
    with pytest.raises(ValueError, match="duration_count_mismatch"):
        build_timeline("ˈa?", [1, 2, 3], 100, vocab={"a", "?"})


def test_offsets_allow_chunk_concatenation_without_drift():
    first = build_timeline("a", [1, 2, 1], 1000, start_ms=7.125)
    second = build_timeline("i", [1, 2, 1], 500, start_ms=first[-1]["end_ms"])

    assert first[0]["start_ms"] == 7.125
    assert second[0]["start_ms"] == first[-1]["end_ms"]
    assert second[-1]["end_ms"] == 69.625
    assert validate_timeline(first + second, 62.5 + 7.125) == first + second


@pytest.mark.parametrize("symbol,viseme", [
    ("m", "MBP"), ("b", "MBP"), ("p", "MBP"), ("f", "FV"), ("v", "FV"),
    ("l", "L"), ("θ", "TH"), ("ð", "TH"), ("ɪ", "AI"), ("æ", "AI"),
    ("i", "E"), ("e", "E"), ("ɛ", "E"), ("u", "O"), ("ʊ", "O"),
    ("o", "O"), ("ɔ", "O"), ("w", "O"), ("k", "E"), ("ˈ", "REST"),
    (" ", "REST"), ("?", "REST"), ("A", "E"), ("I", "AI"),
    ("O", "O"), ("Q", "O"), ("W", "O"), ("Y", "O"),
    ("ʤ", "E"), ("ʧ", "E"), ("ɡ", "E"), ("ᵊ", "E"), ("ᵻ", "E"), ("ʌ", "AI"),
])
def test_phoneme_mapping(symbol, viseme):
    assert phoneme_to_viseme(symbol) == viseme


def test_validator_copies_valid_events_and_accepts_none():
    events = [{"start_ms": 0, "end_ms": 1.234, "phoneme": "m", "viseme": "MBP"}]
    copied = validate_timeline(events, 1)
    assert copied == events
    assert copied[0] is not events[0]
    assert validate_timeline(None, 0) == []


@pytest.mark.parametrize("events,duration", [
    ([{"start_ms": 0, "end_ms": float("nan"), "phoneme": "a", "viseme": "AI"}], 10),
    ([{"start_ms": True, "end_ms": 1, "phoneme": "a", "viseme": "AI"}], 10),
    ([{"start_ms": 2, "end_ms": 1, "phoneme": "a", "viseme": "AI"}], 10),
    ([{"start_ms": 0, "end_ms": 2, "phoneme": "a", "viseme": "AI"},
      {"start_ms": 1, "end_ms": 3, "phoneme": "b", "viseme": "MBP"}], 10),
    ([{"start_ms": 0, "end_ms": 10.6, "phoneme": "a", "viseme": "AI"}], 10),
    ([{"start_ms": 0, "end_ms": 1, "phoneme": "a", "viseme": "UNKNOWN"}], 10),
])
def test_validator_rejects_invalid_timeline(events, duration):
    with pytest.raises(ValueError):
        validate_timeline(events, duration)


@pytest.mark.parametrize("args", [
    ("a", [1, 0, 1], 10), ("a", [1, True, 1], 10), ("a", [1, 2], 10),
    ("a", [1, 2, 1], True), ("a", [1, 2, 1], 10, {"start_ms": float("nan")}),
])
def test_builder_rejects_bad_weights_counts_and_bounds(args):
    if len(args) == 3:
        phonemes, durations, count = args
        with pytest.raises(ValueError):
            build_timeline(phonemes, durations, count)
    else:
        phonemes, durations, count, kwargs = args
        with pytest.raises(ValueError):
            build_timeline(phonemes, durations, count, **kwargs)
