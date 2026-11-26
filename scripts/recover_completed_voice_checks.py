"""Recover completed verification WAVs after a transient local API poll timeout."""
from datetime import datetime
import hashlib
import io
import json
from pathlib import Path
import urllib.parse
import urllib.request
import wave

OUTPUT = Path(__file__).resolve().parents[1] / "production/voice-intake-20261117/voice-synthesis"


def main():
    profiles = json.loads((OUTPUT / "enrolled-profiles.json").read_text(encoding="utf-8"))["profiles"]
    path = OUTPUT / "generated-cast-verification.json"
    report = json.loads(path.read_text(encoding="utf-8"))
    done = {row["canonical_id"] for row in report["characters"]}
    if len(profiles) != 35 or len({row["canonical_id"] for row in profiles}) != 35:
        raise ValueError("Expected exactly35 enrolled identities")
    questions = ["What do you actually want from this call?", "What happens if I disagree?", "Can you offer a simple solution?"]
    for index, row in enumerate(profiles):
        cid = row["canonical_id"]
        if cid in done:
            continue
        expected = {f["new_dialogue"] for f in report.get("attempt_failures", []) if f["canonical_id"] == cid}
        query = urllib.parse.urlencode({"profile_id": row["profile_id"], "limit": 10})
        with urllib.request.urlopen("http://127.0.0.1:17493/history?" + query, timeout=15) as response:
            items = json.load(response)["items"]
        matches = [j for j in items if j["status"] == "completed" and j["text"] in expected and j.get("engine") == "qwen"]
        if not matches:
            raise ValueError("No matching completed rehearsal generation: " + cid)
        job = matches[0]
        with urllib.request.urlopen("http://127.0.0.1:17493/audio/" + urllib.parse.quote(job["id"], safe=""), timeout=20) as response:
            audio = response.read(8 * 1024 * 1024 + 1)
        if len(audio) > 8 * 1024 * 1024:
            raise ValueError("Audio exceeds verification size limit")
        with wave.open(io.BytesIO(audio), "rb") as wav:
            seconds = wav.getnframes() / wav.getframerate()
            if not 0.3 <= seconds <= 60 or wav.getnchannels() not in (1, 2):
                raise ValueError("Invalid generated WAV: " + cid)
        versions = job.get("versions") or []
        elapsed = (datetime.fromisoformat(versions[0]["created_at"]) - datetime.fromisoformat(job["created_at"])).total_seconds() if versions else None
        filename = cid + "-new-dialogue.wav"
        target = OUTPUT / filename
        if target.parent != OUTPUT or not cid.replace("-", "").isalnum():
            raise ValueError("Unexpected canonical output identity")
        target.write_bytes(audio)
        report["characters"].append({"canonical_id": cid, "name": row["name"], "profile_id": row["profile_id"],
            "question": questions[index % 3], "new_dialogue": job["text"], "wav_filename": filename,
            "wav_sha256": hashlib.sha256(audio).hexdigest(), "duration_ms": round(seconds * 1000),
            "decoded_seconds": round(seconds, 3), "dialogue_seconds": None,
            "synthesis_seconds": round(elapsed, 3) if elapsed is not None else None,
            "reference_sha256": row["reference_sha256"], "recovered_completed_generation_id": job["id"],
            "recovery_reason": "Transient status-poll HTTP timeout; existing completed audio recovered without duplicate inference",
            "voice_similarity_audition": "pending"})
        print(cid, "completed original WAV recovered", flush=True)
    order = {row["canonical_id"]: i for i, row in enumerate(profiles)}
    report["characters"].sort(key=lambda row: order[row["canonical_id"]])
    report["completed"] = len(report["characters"])
    if report["completed"] != 35 or len({r["canonical_id"] for r in report["characters"]}) != 35:
        raise ValueError("The recorded cast verification is incomplete")
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print("All35 fresh-dialogue WAVs verified", flush=True)


if __name__ == "__main__":
    main()
