"""Audit generated rehearsal WAVs with cached CPU ASR; likeness needs an audition."""
import array
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sys
import wave


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "production/voice-intake-20261117/voice-synthesis"
REPORT = OUTPUT / "generated-speech-audit.json"


def words(text):
    return re.findall(r"[a-z0-9]+", text.casefold().replace("’", "'"))


def word_error_rate(expected, actual):
    left, right = words(expected), words(actual)
    previous = list(range(len(right) + 1))
    for i, token in enumerate(left, 1):
        row = [i]
        for j, other in enumerate(right, 1):
            row.append(min(row[-1] + 1, previous[j] + 1, previous[j - 1] + (token != other)))
        previous = row
    return round(previous[-1] / max(1, len(left)), 3)


def main():
    from faster_whisper import WhisperModel
    cache = Path.home() / ".cache/huggingface/hub/models--Systran--faster-whisper-small.en/snapshots"
    candidates = [p for p in cache.glob("*") if (p / "model.bin").is_file()]
    if len(candidates) != 1:
        raise RuntimeError("Expected one existing cached CPU ASR model")
    model = WhisperModel(str(candidates[0]), device="cpu", compute_type="int8", cpu_threads=2, local_files_only=True)
    source = json.loads((OUTPUT / "generated-cast-verification.json").read_text(encoding="utf-8"))
    report = json.loads(REPORT.read_text(encoding="utf-8")) if REPORT.exists() else {
        "kind": "Automated content and signal audit; not voice-likeness approval or heard-history",
        "asr_model": "cached faster-whisper small.en CPU int8", "characters": []}
    prior = {item["canonical_id"]: item for item in report["characters"]}
    for item in source["characters"]:
        cid = item["canonical_id"]
        path = OUTPUT / item["wav_filename"]
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != item["wav_sha256"]:
            raise ValueError("Generated WAV hash changed: " + cid)
        if prior.get(cid, {}).get("wav_sha256") == digest:
            continue
        with wave.open(str(path), "rb") as wav:
            if wav.getsampwidth() != 2 or wav.getnchannels() not in (1, 2):
                raise ValueError("Expected PCM16 WAV: " + cid)
            samples = array.array("h", wav.readframes(wav.getnframes()))
        if sys.byteorder != "little":
            samples.byteswap()
        rms = (sum(s * s for s in samples) / max(1, len(samples))) ** 0.5 / 32768
        clipped = sum(abs(s) >= 32760 for s in samples) / max(1, len(samples))
        segments, _ = model.transcribe(str(path), language="en", beam_size=3, vad_filter=False, condition_on_previous_text=False)
        transcript = " ".join(segment.text.strip() for segment in segments)
        error_rate = word_error_rate(item["new_dialogue"], transcript)
        flags = []
        if rms < 0.005:
            flags.append("very_quiet_or_silent")
        if clipped > 0.01:
            flags.append("possible_clipping")
        if not transcript or error_rate > 0.35:
            flags.append("speech_content_needs_review")
        prior[cid] = {"canonical_id": cid, "wav_sha256": digest, "expected_text": item["new_dialogue"],
            "asr_text": transcript, "asr_word_error_rate": error_rate, "rms": round(rms, 5),
            "clipped_fraction": round(clipped, 6), "review_flags": flags, "voice_similarity_audition": "pending"}
        report["characters"] = list(prior.values())
        report["audited"] = len(prior)
        report["flagged"] = sum(bool(row["review_flags"]) for row in prior.values())
        report["updated_utc"] = datetime.now(timezone.utc).isoformat()
        REPORT.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        print(cid, "speech audit", "review" if flags else "pass", len(prior), flush=True)


if __name__ == "__main__":
    main()
