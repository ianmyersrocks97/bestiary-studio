"""Launch the real CLI and exercise its authenticated HTTP surface."""
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PYTHON = Path(r"C:/Users/ianmy/AppData/Local/Programs/Python/Python311/python.exe")


def request(url, token, method="GET", body=None):
    payload = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=payload, method=method, headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=2) as response:
        return json.loads(response.read())


def main():
    with tempfile.TemporaryDirectory(prefix="bestiary-http-smoke-") as temp:
        temp = Path(temp)
        token = "smoke-" + os.urandom(32).hex()
        (temp / "token").write_text(token, encoding="utf-8")
        proc = subprocess.Popen([str(PYTHON), str(ROOT / "worker/server.py"), "--root", str(ROOT), "--token-file", str(temp / "token"), "--runtime-info", str(temp / "runtime.json"), "--data-dir", str(temp / "data"), "--rehearsal"], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(100):
                if (temp / "runtime.json").exists():
                    break
                if proc.poll() is not None:
                    raise RuntimeError("worker exited during startup")
                time.sleep(.05)
            runtime = json.loads((temp / "runtime.json").read_text(encoding="utf-8"))
            health = request(runtime["base_url"] + "/v1/health", token)
            cast = request(runtime["base_url"] + "/v1/characters", token)
            cid = cast["characters"][0]["character_id"]
            queued = request(runtime["base_url"] + "/v1/command", token, "POST", {"command": "queue", "character_id": cid})["state"]
            state = request(runtime["base_url"] + "/v1/command", token, "POST", {"command": "answer", "character_id": cid, "attempt_id": queued["pending_attempt_id"]})["state"]
            program = request(runtime["base_url"] + "/v1/program", token)
            assert runtime["host"] == "127.0.0.1" and runtime["port"] > 0
            assert health["mode"] == "silent_rehearsal" and health["voice_ready"] is False
            assert cast["count"] == 8 and state["call_state"] == "connected"
            assert program["speech_text"] == "" and program["rehearsal_mode"] is True
            print(json.dumps({"base_url": runtime["base_url"], "cast_count": cast["count"], "call_state": state["call_state"], "voice_ready": health["voice_ready"], "program_speech_empty": not program["speech_text"]}))
            request(runtime["base_url"] + "/v1/command", token, "POST", {"command": "shutdown"})
            proc.wait(timeout=3)
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=3)


if __name__ == "__main__":
    main()
