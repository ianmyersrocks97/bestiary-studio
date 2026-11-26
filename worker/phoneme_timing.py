"""Bounded model-predicted phoneme timing and viseme mapping."""
from __future__ import annotations

import math
from collections.abc import Mapping

MAX_EVENTS = 8192
MAX_SAMPLE_COUNT = 24_000 * 60 * 10
MAX_SAMPLE_RATE = 192_000
VISEMES = frozenset({"REST", "AI", "E", "O", "MBP", "FV", "L", "TH"})


def phoneme_to_viseme(phoneme: str) -> str:
    """Map IPA/Kokoro symbols to the supported mouth-shape vocabulary."""
    if not isinstance(phoneme, str) or len(phoneme) != 1:
        return "REST"
    # Misaki represents several diphthongs with case-sensitive single symbols.
    special = {"A": "E", "I": "AI", "O": "O", "Q": "O", "W": "O", "Y": "O",
               "ʤ": "E", "ʧ": "E", "ɡ": "E", "ᵊ": "E", "ᵻ": "E"}
    if phoneme in special:
        return special[phoneme]
    p = phoneme.casefold()
    if p.isspace() or p in ".,!?;:'\"-–—()[]{}…ˈˌːˑ" or p in "0123456789":
        return "REST"
    if p in "mbp":
        return "MBP"
    if p in "fv":
        return "FV"
    if p == "l":
        return "L"
    if p in {"θ", "ð"}:
        return "TH"
    if p in {"u", "ʊ", "o", "ɔ", "w", "ɒ"}:
        return "O"
    if p in {"a", "ɑ", "æ", "ɪ", "ɜ", "ɚ", "ɝ", "ɐ", "ʌ"}:
        return "AI"
    if p in {"i", "e", "ɛ", "ə", "ɨ", "ɘ", "ɞ", "ɤ", "y", "ʏ", "j"}:
        return "E"
    # Unknowns, including stress/length marks, are safe rests. Known consonants
    # tend to use the neutral open shape; this includes k/g/h and diphthong
    # glide symbols not covered by the rounded-vowel group above.
    if p in "bcdfghjklmnprstvxyzʃʒŋɹɻɾɽɫçxɣʔʕɦʍʂʐɕʑɥɰ":
        return "E"
    return "REST"


def _finite_number(value, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"invalid_{name}")
    try:
        result = float(value)
    except OverflowError as exc:
        raise ValueError(f"invalid_{name}") from exc
    if not math.isfinite(result):
        raise ValueError(f"invalid_{name}")
    return result


def build_timeline(phonemes: str, durations: list[int], sample_count: int, *,
                   sample_rate: int = 24000, vocab=None,
                   start_ms: float = 0) -> list[dict]:
    """Build predicted events, scaled to the exact emitted audio duration.

    ``durations`` must contain one positive model weight for BOS, every
    retained phoneme codepoint, and EOS. The returned timings are predictions,
    not audio forced alignment.
    """
    if not isinstance(phonemes, str):
        raise ValueError("invalid_phonemes")
    if not isinstance(durations, list) or len(durations) > MAX_EVENTS:
        raise ValueError("invalid_durations")
    if type(sample_count) is not int or not 0 < sample_count <= MAX_SAMPLE_COUNT:
        raise ValueError("invalid_sample_count")
    if type(sample_rate) is not int or not 0 < sample_rate <= MAX_SAMPLE_RATE:
        raise ValueError("invalid_sample_rate")
    offset = _finite_number(start_ms, "start_ms")
    if offset < 0:
        raise ValueError("invalid_start_ms")

    chars = list(phonemes)
    if vocab is not None:
        try:
            chars = [char for char in chars if char in vocab]
        except TypeError as exc:
            raise ValueError("invalid_vocab") from exc
    if len(chars) + 2 != len(durations) or len(durations) > MAX_EVENTS:
        raise ValueError("duration_count_mismatch")
    if any(type(weight) is not int or not 0 < weight <= 2**31 - 1 for weight in durations):
        raise ValueError("invalid_duration_weight")

    total = sum(durations)
    if total <= 0:
        raise ValueError("invalid_duration_weight")
    actual_ms = sample_count * 1000.0 / sample_rate
    weights = [durations[0], *durations[1:-1], durations[-1]]
    labels = ["", *chars, ""]
    visemes = ["REST", *(phoneme_to_viseme(char) for char in chars), "REST"]
    events = []
    cumulative = 0
    previous = round(offset, 3)
    for index, (weight, label, viseme) in enumerate(zip(weights, labels, visemes)):
        cumulative += weight
        end = offset + actual_ms * cumulative / total
        if index == len(weights) - 1:
            end = offset + actual_ms
        end = round(end, 3)
        events.append({"start_ms": previous, "end_ms": end,
                       "phoneme": label, "viseme": viseme})
        previous = end
    return events


def validate_timeline(events, duration_ms: float) -> list[dict]:
    """Validate and copy a bounded, ordered timeline; ``None`` means empty."""
    if events is None:
        return []
    if not isinstance(events, list) or len(events) > MAX_EVENTS:
        raise ValueError("invalid_timeline")
    duration = _finite_number(duration_ms, "duration_ms")
    if duration < 0:
        raise ValueError("invalid_duration_ms")
    result = []
    prior_end = 0.0
    required = {"start_ms", "end_ms", "phoneme", "viseme"}
    for event in events:
        if not isinstance(event, Mapping) or set(event) != required:
            raise ValueError("invalid_timeline_event")
        start = _finite_number(event["start_ms"], "timeline_start")
        end = _finite_number(event["end_ms"], "timeline_end")
        if start < 0 or end < start or start < prior_end or end > duration + 0.5:
            raise ValueError("invalid_timeline_order")
        if (not isinstance(event["phoneme"], str) or
                not isinstance(event["viseme"], str) or event["viseme"] not in VISEMES):
            raise ValueError("invalid_timeline_label")
        result.append({"start_ms": start, "end_ms": end,
                       "phoneme": event["phoneme"], "viseme": event["viseme"]})
        prior_end = end
    return result
