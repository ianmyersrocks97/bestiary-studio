"""Generate new local dialogue and a cloned WAV for each supplied character."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import sys
import time
import urllib.request
import wave

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "worker"))
from character_voices import load_voices, dialogue_context
from server import voicebox_audio


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="myr5-hold-local:latest")
    parser.add_argument("--voicebox", default="http://127.0.0.1:17493")
    args = parser.parse_args()
    output = ROOT / "production/voice-intake-20261117/voice-synthesis"
    profiles = json.loads((output / "enrolled-profiles.json").read_text(encoding="utf-8"))["profiles"]
    voices = load_voices(ROOT)
    report_path = output / "generated-cast-verification.json"
    report = json.loads(report_path.read_text(encoding="utf-8")) if report_path.exists() else {
        "engine": "Qwen3-TTS-12Hz-0.6B-Base via local CUDA Voicebox 0.5.0", "dialogue_model": args.model,
        "kind": "new synthetic rehearsal dialogue; not heard-history or human voice-similarity approval", "characters": []}
    completed = {c["canonical_id"] for c in report["characters"] if (output / c["wav_filename"]).exists()}
    questions = ["What do you actually want from this call?", "What happens if I disagree?", "Can you offer a simple solution?"]
    for index, profile in enumerate(profiles):
        cid = profile["canonical_id"]
        if cid in completed:
            continue
        started = time.monotonic()
        question = questions[index % len(questions)]
        persona = dialogue_context(profile, voices)
        payload = {"model": args.model, "think": False, "stream": False, "keep_alive": "30m",
            "messages": [{"role": "system", "content": persona + "\nReply with one short spoken sentence, maximum 12 words. No reasoning or stage directions."},
                         {"role": "user", "content": question}], "options": {"num_ctx": 2048, "num_predict": 80}}
        req = urllib.request.Request("http://127.0.0.1:11434/api/chat", data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as response:
            text = json.load(response)["message"]["content"].strip()
        if not text or len(text) > 1500 or "<think>" in text:
            raise ValueError("Invalid spoken dialogue for " + cid)
        if text in [c["spoken_text"] for c in voices[cid]["clips"].values()]:
            raise ValueError("Model repeated a supplied recording line: " + cid)
        text_ready = time.monotonic()
        deadline = time.monotonic() + 90
        try:
            audio, duration = voicebox_audio(args.voicebox, profile["profile_id"], text, timeout=100,
                is_current=lambda: time.monotonic() < deadline)
        except Exception as error:
            report.setdefault("attempt_failures", []).append({"canonical_id": cid, "new_dialogue": text, "error": str(error)})
            report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
            print(cid, "generation needs retry:", str(error), flush=True)
            continue
        with wave.open(io.BytesIO(audio), "rb") as wav:
            seconds = wav.getnframes() / wav.getframerate()
            if not 0.3 <= seconds <= 60 or wav.getnchannels() not in (1, 2):
                raise ValueError("Invalid generated WAV for " + cid)
        filename = cid + "-new-dialogue.wav"
        (output / filename).write_bytes(audio)
        report["characters"].append({"canonical_id": cid, "name": profile["name"],
            "profile_id": profile["profile_id"], "question": question, "new_dialogue": text,
            "wav_filename": filename, "wav_sha256": hashlib.sha256(audio).hexdigest(),
            "duration_ms": duration, "decoded_seconds": round(seconds, 3),
            "dialogue_seconds": round(text_ready - started, 3),
            "synthesis_seconds": round(time.monotonic() - text_ready, 3),
            "reference_sha256": profile["reference_sha256"], "voice_similarity_audition": "pending"})
        report["completed"] = len(report["characters"])
        report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        print(cid, "new dialogue and WAV verified", report["completed"], "/ 35", flush=True)
    print("Verified", len(report["characters"]), "new character replies and generated WAVs.", flush=True)


if __name__ == "__main__":
    main()
