"""Private JSON-lines Kokoro host for :mod:`mom_voice`.

Run only under MOM Rig's venv. Stdout is a strict JSON-lines protocol; all
Kokoro, torch and phonemizer diagnostics go to the adapter-owned log file.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import sys
from pathlib import Path
from phoneme_timing import build_timeline, validate_timeline


RATE = 24000
BLEND = "bf_isabella,bf_isabella,bm_lewis"
BASE_SPEED = 0.85
CHARACTER_PACE = {
    "2e338c80-dc80-5a0b-af52-44322324a870": 1.08,  # Venture Vulture
    "da33081b-34aa-574c-a776-ac98d277a5a9": 1.04,  # Market Capture
    "0e0b82f8-8415-5e87-ad21-5e13f2cccd43": 0.96,  # Prompt Emperor
    "5901db5d-f1a4-5477-a0cf-ff6850389884": 0.90,  # Crypto Christ
    "37341642-7467-515a-8395-aa5db12dbf0f": 0.94,  # Chancellor Spreadsheet
    "98ebcc71-2163-5fc0-878f-1d33cfa74074": 1.10,  # Budget Banshee
    "d7481656-4fbc-5a08-8e51-e46be83bc145": 1.02,  # NFT Necromancer
    "0cb20a53-e6be-521e-b2b7-9609d30cc54f": 0.90,  # Subscription Vampire
}
EMOTION_PACE = {
    "anger": 1.12, "sadness": 0.85, "fear": 1.10, "boredom": 0.88,
    "smug": 0.95, "laugh": 1.08, "surprise": 1.13, "confusion": 0.94,
    "disgust": 0.95,
}


def _settings() -> tuple[str, float]:
    voice, speed = BLEND, BASE_SPEED
    try:
        cfg = json.loads(Path(r"D:\MOM Rig\backtalk\backtalk.json").read_text(encoding="utf-8"))
        voice = cfg.get("voice", voice)
        speed = float(cfg.get("speed", speed))
    except (OSError, ValueError, TypeError):
        pass
    return (BLEND if voice != BLEND else voice, max(0.5, min(1.5, speed)))


def _ensure_espeak() -> None:
    if os.environ.get("PHONEMIZER_ESPEAK_LIBRARY"):
        return
    candidates = (
        r"C:\Program Files\eSpeak NG\libespeak-ng.dll",
        r"C:\Program Files (x86)\eSpeak NG\libespeak-ng.dll",
    )
    for candidate in candidates:
        if Path(candidate).is_file():
            os.environ["PHONEMIZER_ESPEAK_LIBRARY"] = candidate
            return


def _speed_multiplier(data_dir: Path, character_id: str, emotion: str) -> float:
    """Read optional per-character delivery speed from worker-owned data."""
    character_factor = CHARACTER_PACE.get(character_id, 1.0)
    paths = ((data_dir / "character_delivery.json", data_dir / "characters.json")
             if character_id else ())
    for path in paths:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            continue
        records = (data.get("character_delivery", data.get("characters", data))
                   if isinstance(data, dict) else data)
        if isinstance(records, dict):
            record = records.get(character_id)
        elif isinstance(records, list):
            record = next((item for item in records if isinstance(item, dict) and
                           item.get("id", item.get("character_id")) == character_id), None)
        else:
            record = None
        if isinstance(record, dict):
            delivery = record.get("character_delivery")
            if isinstance(delivery, dict):
                value = delivery.get("speed_multiplier", delivery.get("speed", 1.0))
            elif isinstance(delivery, (int, float)):
                value = delivery
            else:
                value = record.get("speed_multiplier", record.get("speed"))
                if value is None:
                    continue
        elif isinstance(record, (int, float)):
            value = record
        else:
            continue
        try:
            character_factor = float(value)
            break
        except (TypeError, ValueError):
            break
    return max(0.6, min(1.25, character_factor * EMOTION_PACE.get(emotion.lower(), 1.0)))


def _pitch_adjust(audio, character_id: str, emotion: str):
    """Optional tiny deterministic resampling shift, changing pitch and duration."""
    if os.environ.get("MOM_VOICE_PITCH_VARIATION", "").lower() not in ("1", "true", "yes"):
        return audio
    import hashlib
    import numpy as np

    digest = hashlib.sha256((character_id + "\0" + emotion).encode("utf-8")).digest()
    factor = 0.99 + (digest[0] / 255.0) * 0.02
    count = len(audio)
    if count < 16 or abs(factor - 1.0) < 0.001:
        return audio
    shifted_count = max(2, round(count / factor))
    return np.asarray(np.interp(np.linspace(0, count - 1, shifted_count),
                                np.arange(count), audio), dtype=np.float32)


def _render(pipe, request: dict, voice: str, base_speed: float) -> dict:
    import numpy as np
    import soundfile as sf

    text = str(request.get("text", "")).strip()
    rid = str(request.get("id", ""))
    if not rid or any(ch not in "0123456789abcdef" for ch in rid.lower()):
        raise ValueError("bad request id")
    if not text or len(text) > 4000:
        raise ValueError("text is empty or too long")
    data_dir = Path(request["temp_dir"]).resolve().parent.parent
    temp_dir = Path(request["temp_dir"]).resolve()
    owned_root = (data_dir / "tmp" / "mom-voice").resolve()
    if temp_dir != owned_root:
        raise ValueError("invalid adapter temp directory")
    temp_dir.mkdir(parents=True, exist_ok=True)
    speed = max(0.6, min(1.25, base_speed * _speed_multiplier(
        data_dir, str(request.get("character_id", "")), str(request.get("emotion", "idle")))))
    chunks, timing = [], []
    sample_offset = 0
    timing_error = ""
    for result in pipe(text, voice=voice, speed=speed):
        _, phonemes, audio = result
        chunk = np.asarray(audio.numpy() if hasattr(audio, "numpy") else audio,
                           dtype=np.float32).reshape(-1)
        if chunk.size:
            chunks.append(chunk)
            durations = getattr(result, "pred_dur", None)
            try:
                if durations is None:
                    raise ValueError("The speech engine did not return phoneme durations")
                durations = durations.tolist() if hasattr(durations, "tolist") else list(durations)
                timing.extend(build_timeline(phonemes, durations, int(chunk.size),
                    sample_rate=RATE, vocab=pipe.model.vocab, start_ms=sample_offset * 1000 / RATE))
            except (ValueError, TypeError, AttributeError) as error:
                timing_error = str(error)
            sample_offset += int(chunk.size)
    if not chunks:
        raise RuntimeError("Kokoro returned no audio")
    audio = np.concatenate(chunks)
    audio = _pitch_adjust(audio, str(request.get("character_id", "")),
                          str(request.get("emotion", "idle")))
    if timing_error:
        timing = []
    elif sample_offset:
        scale = len(audio) / sample_offset
        timing = [{**event, "start_ms": round(event["start_ms"] * scale, 3),
                   "end_ms": round(event["end_ms"] * scale, 3)} for event in timing]
        try:
            timing = validate_timeline(timing, len(audio) * 1000 / RATE)
        except ValueError as error:
            timing, timing_error = [], str(error)
    path = temp_dir / f"mom-voice-{rid}.wav"
    sf.write(str(path), np.clip(audio, -1.0, 1.0), RATE, format="WAV", subtype="PCM_16")
    return {"id": rid, "wav": path.name, "sample_rate": RATE,
            "samples": int(len(audio)), "phoneme_timing": timing,
            "timing_source": "kokoro_pred_dur" if timing else "unavailable",
            "timing_error": timing_error}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", required=True, type=Path)
    args = parser.parse_args()
    protocol_out = sys.stdout
    data_dir = args.data_dir.resolve()
    log_path = data_dir / "tmp" / "mom-voice" / "mom-voice-host.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log = log_path.open("a", encoding="utf-8", buffering=1)
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    os.environ["CUDA_VISIBLE_DEVICES"] = ""
    os.environ["CUDA_VISIBLE_DEVICES_0"] = ""
    _ensure_espeak()
    voice, speed = _settings()
    try:
        with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
            log.write('Starting cached MOM CPU voice imports.\n')
            import torch
            log.write('Torch imported; loading the cached Kokoro pipeline.\n')
            torch.set_num_threads(max(1, min(4, os.cpu_count() or 1)))
            from kokoro import KPipeline
            pipe = KPipeline(lang_code=voice[0], device="cpu")
            log.write('Cached MOM CPU pipeline ready.\n')
        protocol_out.write(json.dumps({"ready": True}) + "\n")
        protocol_out.flush()
        for line in sys.stdin:
            request = None
            try:
                request = json.loads(line)
                if request.get("command") == "close":
                    break
                with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
                    response = _render(pipe, request, voice, speed)
                protocol_out.write(json.dumps(response, ensure_ascii=False) + "\n")
            except Exception as exc:
                protocol_out.write(json.dumps({"id": request.get("id") if isinstance(request, dict) else "",
                                              "error": f"{type(exc).__name__}: {exc}"}) + "\n")
            protocol_out.flush()
    except Exception as exc:
        log.write(f"host startup failed: {type(exc).__name__}: {exc}\n")
        protocol_out.write(json.dumps({"ready": False, "error": f"{type(exc).__name__}: {exc}"}) + "\n")
        protocol_out.flush()
        return 1
    finally:
        log.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
