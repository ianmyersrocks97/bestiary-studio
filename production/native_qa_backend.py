"""Loopback-only deterministic QA backend. Tone audio, never a character voice.

Used only with an isolated BESTIARY_DATA_DIR to exercise the built player.
No inference model or voice profile is downloaded or loaded.
"""
from __future__ import annotations

import argparse
import io
import json
import math
import struct
import threading
import time
import uuid
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PROFILE = "00000000-0000-4000-8000-000000000001"
MODEL = "bestiary-qa-fixture:latest"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args()
    jobs = {}
    events = []
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *unused):
            pass

        def send(self, data, status=200, kind="application/json"):
            raw = data if isinstance(data, bytes) else json.dumps(data).encode()
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            with lock:
                events.append(["GET", self.path])
            if self.path == "/api/tags":
                return self.send({"models": [{"name": MODEL}]})
            if self.path == "/profiles":
                return self.send([{"id": PROFILE, "name": "QA TONE - NOT A VOICE", "voice_type": "cloned", "sample_count": 1, "language": "en", "default_engine": "qwen"}])
            if self.path == "/profiles/" + PROFILE:
                return self.send({"id": PROFILE, "name": "QA TONE - NOT A VOICE", "voice_type": "cloned", "sample_count": 1, "language": "en", "default_engine": "qwen"})
            if self.path == "/models/status":
                return self.send({"models": [{"model_name": "qwen-tts-0.6B", "downloaded": True, "loaded": True}, {"model_name": "qwen-tts-1.7B", "downloaded": True, "loaded": True}]})
            if self.path == "/health":
                return self.send({"status": "healthy", "model_loaded": True, "backend_variant": "qa-fixture"})
            if self.path == "/qa/events":
                return self.send({"events": events})
            if self.path.startswith("/history/"):
                return self.send(jobs.get(self.path.rsplit("/", 1)[-1], {"status": "failed"}))
            if self.path.startswith("/audio/"):
                job = jobs.get(self.path.rsplit("/", 1)[-1])
                if job is None:
                    return self.send({"error": "not_found"}, 404)
                stream = io.BytesIO()
                rate, seconds = 24000, job["duration"]
                with wave.open(stream, "wb") as output:
                    output.setnchannels(1)
                    output.setsampwidth(2)
                    output.setframerate(rate)
                    output.writeframes(b"".join(struct.pack("<h", int(1000 * math.sin(2 * math.pi * 440 * n / rate))) for n in range(int(rate * seconds))))
                return self.send(stream.getvalue(), kind="audio/wav")
            return self.send({"error": "not_found"}, 404)

        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            if length < 0 or length > 65536:
                return self.send({"error": "invalid_length"}, 413)
            body = json.loads(self.rfile.read(length) or b"{}")
            with lock:
                events.append(["POST", self.path])
            if self.path == "/api/chat":
                message = body.get("messages", [{}])[-1].get("content", "")
                if "delay" in message.lower():
                    time.sleep(1)
                return self.send({"message": {"content": "QA fixture response for: " + message[:160]}, "done": True})
            if self.path == "/generate":
                gid = str(uuid.uuid4())
                text = body.get("text", "")
                job = {"id": gid, "status": "completed", "text": text, "duration": 12.0 if "long" in text.lower() else 0.8}
                jobs[gid] = job
                return self.send(job)
            if self.path.endswith("/cancel"):
                return self.send({"status": "cancelled"})
            return self.send({"error": "not_found"}, 404)

    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    args.runtime.parent.mkdir(parents=True, exist_ok=True)
    args.runtime.write_text(json.dumps({"base_url": f"http://127.0.0.1:{server.server_port}", "model": MODEL, "profile_id": PROFILE, "label": "QA tone fixture; not actual model/voice evidence"}), encoding="utf-8")
    print("QA tone fixture ready", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
