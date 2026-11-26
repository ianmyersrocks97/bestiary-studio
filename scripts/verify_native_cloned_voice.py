"""Exercise a real Program reply and observe its acknowledgements without faking them."""
import argparse
import json
from pathlib import Path
import time
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "production/voice-intake-20261117/voice-synthesis"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--session-dir", type=Path, required=True)
    args = parser.parse_args()
    session_dir = args.session_dir.resolve(strict=True)
    base = json.loads((session_dir / "runtime.json").read_text(encoding="utf-8"))["base_url"].rstrip("/")
    if urllib.parse.urlparse(base).hostname not in {"localhost", "127.0.0.1", "::1"} or not base.startswith("http://"):
        raise ValueError("Native verification requires a local Director session")
    token = (session_dir / "token").read_text(encoding="utf-8").strip()

    def request(path, payload=None, cid=None):
        headers = {"Authorization": "Bearer " + token, "Content-Type": "application/json"}
        if cid:
            headers["X-Character-Id"] = cid
        body = json.dumps(payload).encode() if payload is not None else None
        req = urllib.request.Request(base + path, data=body, headers=headers)
        with urllib.request.urlopen(req, timeout=15) as response:
            return json.load(response)

    profiles = json.loads((OUTPUT / "enrolled-profiles.json").read_text(encoding="utf-8"))["profiles"]
    if len(profiles) != 35:
        raise ValueError("Expected exactly35 enrolled characters")
    bindings = {}
    for row in profiles:
        settings = request("/v1/settings", cid=row["character_id"])
        if settings["voice_backend"] != "voicebox" or settings["voice_profile_id"] != row["profile_id"]:
            raise ValueError("Native voice binding mismatch: " + row["canonical_id"])
        bindings[row["character_id"]] = row["profile_id"]
    target = next(row for row in profiles if row["canonical_id"] == "P-004")
    cid = target["character_id"]
    state = request("/v1/state")
    if state["call_state"] == "idle":
        state = request("/v1/command", {"command": "queue", "character_id": cid})["state"]
        state = request("/v1/command", {"command": "answer", "character_id": cid,
            "attempt_id": state["pending_attempt_id"]})["state"]
    if state["active_character_id"] != cid or state["call_state"] != "connected":
        raise ValueError("Unexpected active caller; no existing call was interrupted")
    baseline = state["heard_turn_count"]
    question = "In five words, why are you calling?"
    started = time.monotonic()
    request("/v1/command", {"command": "submit_text", "character_id": cid, "session_id": state["session_id"], "text": question})
    first_text = first_audio = None
    while time.monotonic() - started < 180:
        state = request("/v1/state")
        program = request("/v1/program")
        elapsed = time.monotonic() - started
        if state.get("reply_text") and first_text is None:
            first_text = round(elapsed, 3)
        if program.get("audio_segments") and first_audio is None:
            first_audio = round(elapsed, 3)
        if state.get("reply_status") == "failed" or state.get("last_error_code"):
            raise RuntimeError("Native cloned reply failed: " + state.get("last_error_code", ""))
        segments = program.get("audio_segments", [])
        if state.get("reply_status") == "heard" and state["heard_turn_count"] > baseline:
            if not segments or not all(segment["acknowledged"] for segment in segments):
                raise ValueError("Missing real Program playback acknowledgements")
            report = {"status": "native_cloned_reply_played_and_acknowledged", "session_dir": str(session_dir),
                "canonical_id": target["canonical_id"], "profile_id": target["profile_id"], "backend": "voicebox",
                "question": question, "fresh_reply": state["reply_text"], "segments": segments,
                "time_to_text_seconds": first_text, "time_to_audio_available_seconds": first_audio,
                "time_to_heard_seconds": round(elapsed, 3), "bindings_verified": len(bindings),
                "limits": "Typed input and real Program acknowledgements. Physical microphone, speaker audibility and voice likeness were not measured."}
            for bound_id, profile_id in bindings.items():
                if request("/v1/settings", cid=bound_id)["voice_profile_id"] != profile_id:
                    raise ValueError("A voice mapping changed during playback verification")
            request("/v1/command", {"command": "end", "character_id": cid, "session_id": state["session_id"]})
            report["call_ended_cleanly"] = True
            (OUTPUT / "native-cloned-voice-verification.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
            print("Real Program cloned reply verified;35bindings preserved; call ended", flush=True)
            return
        time.sleep(0.25)
    raise TimeoutError("Native Program did not acknowledge the cloned reply before the deadline")


if __name__ == "__main__":
    main()
