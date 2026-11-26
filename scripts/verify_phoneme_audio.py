"""Exercise installed offline Kokoro and record its real WAV/timeline together."""
import io
import json
from pathlib import Path
import shutil
import sys
import tempfile
import wave

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "worker"))
from mom_voice import MomVoice
from phoneme_timing import validate_timeline


def main():
    output = ROOT / "production" / "native-phoneme-qa"
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="BestiaryPhonemeQA-") as directory:
        voice = MomVoice(Path(directory))
        try:
            assert voice.available(), "Installed offline Kokoro is unavailable"
            text = "Please move my very blue balloon. I feel the full value of this wonderful spreadsheet."
            speech = voice.synthesize(text, character_id="37341642-7467-515a-8395-aa5db12dbf0f")
            with wave.open(io.BytesIO(speech.audio), "rb") as wav:
                duration = wav.getnframes() * 1000 / wav.getframerate()
                samples, rate = wav.getnframes(), wav.getframerate()
            timeline = validate_timeline(speech.phoneme_timing, duration)
            assert timeline and speech.timing_source == "kokoro_pred_dur"
            assert abs(timeline[-1]["end_ms"] - duration) < .002
            shapes = sorted({event["viseme"] for event in timeline})
            assert set(shapes) == {"AI", "E", "O", "MBP", "FV", "L", "TH", "REST"}
            (output / "isolated-tts.wav").write_bytes(speech.audio)
            report = {"text": text, "timing_source": speech.timing_source,
                      "duration_ms": duration, "samples": samples, "sample_rate": rate,
                      "event_count": len(timeline), "shapes": shapes, "phoneme_timing": timeline}
            (output / "isolated-tts.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
            print(json.dumps({key: value for key, value in report.items() if key != "phoneme_timing"}))
        finally:
            voice.close()
            log = Path(directory) / "tmp" / "mom-voice" / "mom-voice-host.log"
            if log.exists():
                shutil.copyfile(log, output / "isolated-tts-host.log")


if __name__ == "__main__":
    main()
