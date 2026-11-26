"""Thread-safe bridge from the stdlib worker to the MOM Kokoro runtime.

The heavy TTS stack runs in one persistent child under MOM Rig's venv. The
adapter itself uses only the Python standard library.
"""
from __future__ import annotations

import json
import io
from dataclasses import dataclass, field
import os
import queue
import subprocess
import threading
import time
import uuid
import wave
from pathlib import Path
from typing import Callable
from phoneme_timing import validate_timeline


_PYTHON = Path(r"D:\MOM Rig\backtalk\.venv\Scripts\python.exe")
_MODEL_CACHE = Path(os.environ.get("HF_HUB_CACHE", r"D:\hf-cache\hub")) / "models--hexgrad--Kokoro-82M" / "snapshots"
_SAMPLE_RATE = 24000
_MAX_TEXT = 4000
_INITIAL_TIMEOUT = 180.0  # Cold CPU imports can exceed one minute on the art drive.
_WARM_TIMEOUT = 25.0


@dataclass
class SpeechResult:
    audio: bytes
    duration_ms: int
    phoneme_timing: list[dict] = field(default_factory=list)
    timing_source: str = "unavailable"

    def __iter__(self):
        # Preserve the existing two-value audio API for callers and providers.
        yield self.audio
        yield self.duration_ms


def _cached_assets_available() -> bool:
    try:
        for snapshot in _MODEL_CACHE.iterdir():
            if not snapshot.is_dir():
                continue
            if not (snapshot / "config.json").is_file():
                continue
            if not (snapshot / "kokoro-v1_0.pth").is_file():
                continue
            if all((snapshot / "voices" / f"{name}.pt").is_file()
                   for name in ("bf_isabella", "bm_lewis")):
                return True
    except OSError:
        pass
    return False


class MomVoice:
    """Persistent, offline MOM voice renderer.

    ``data_dir`` owns all generated temporary WAV files. ``available`` only
    checks local prerequisites and never starts a model or downloads assets.
    """

    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir).resolve()
        self._temp_dir = self.data_dir / "tmp" / "mom-voice"
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[str] | None = None
        self._responses: queue.Queue[str | None] = queue.Queue()
        self._reader: threading.Thread | None = None
        self._stderr_file = None
        self._ready = False
        self._closed = False
        self._has_synthesized = False

    def available(self) -> bool:
        return (not self._closed and _PYTHON.is_file() and
                _cached_assets_available())

    def synthesize(
        self,
        text: str,
        character_id: str = "",
        emotion: str = "idle",
        is_current: Callable[[], bool] | None = None,
    ) -> SpeechResult:
        text = str(text).strip()
        if not text:
            return SpeechResult(b"", 0)
        if len(text) > _MAX_TEXT:
            raise ValueError(f"voice text exceeds {_MAX_TEXT} characters")
        if is_current is not None and not is_current():
            return SpeechResult(b"", 0)
        with self._lock:
            if self._closed:
                raise RuntimeError("MOM voice adapter is closed")
            if not self.available():
                raise RuntimeError("MOM Kokoro voice runtime or cached assets unavailable")
            started = time.monotonic()
            timeout = _WARM_TIMEOUT if self._has_synthesized else _INITIAL_TIMEOUT
            self._ensure_host(max(0.01, timeout - (time.monotonic() - started)))
            remaining = timeout - (time.monotonic() - started)
            if remaining <= 0:
                self._stop_host()
                raise TimeoutError("MOM voice synthesis timed out")
            rid = uuid.uuid4().hex
            req = {"id": rid, "text": text, "character_id": str(character_id),
                   "emotion": str(emotion), "temp_dir": str(self._temp_dir)}
            self._proc.stdin.write(json.dumps(req, ensure_ascii=False) + "\n")
            self._proc.stdin.flush()
            response = self._next_message(remaining)
            try:
                result = json.loads(response)
            except (ValueError, TypeError) as exc:
                self._stop_host()
                raise RuntimeError("invalid MOM voice host response") from exc
            if result.get("id") != rid:
                self._stop_host()
                raise RuntimeError("MOM voice host response id mismatch")
            if result.get("error"):
                raise RuntimeError(result["error"])
            output = self._temp_dir / f"mom-voice-{rid}.wav"
            try:
                wav_bytes = output.read_bytes()
            finally:
                output.unlink(missing_ok=True)
            if is_current is not None and not is_current():
                return SpeechResult(b"", 0)
            self._has_synthesized = True
            with wave.open(io.BytesIO(wav_bytes), "rb") as wav:
                duration = wav.getnframes() * 1000 / wav.getframerate()
            try:
                timing = validate_timeline(result.get("phoneme_timing"), duration)
            except ValueError as error:
                timing = []
                print("Bestiary phoneme timing rejected; using envelope motion: " + str(error), flush=True)
            if result.get("timing_error"):
                print("Bestiary phoneme timing unavailable: " + str(result["timing_error"])[:200], flush=True)
            return SpeechResult(wav_bytes, round(duration), timing,
                "kokoro_pred_dur" if timing else "unavailable")

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._stop_host()

    def _ensure_host(self, startup_timeout: float) -> None:
        if self._proc and self._proc.poll() is None and self._ready:
            return
        self._stop_host()
        self._temp_dir.mkdir(parents=True, exist_ok=True)
        host = Path(__file__).with_name("mom_voice_host.py")
        env = os.environ.copy()
        env.update({"HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1",
                    "HF_HUB_CACHE": str(_MODEL_CACHE.parents[1]),
                    "PYTHONIOENCODING": "utf-8",
                    "CUDA_VISIBLE_DEVICES": "", "CUDA_VISIBLE_DEVICES_0": ""})
        env.setdefault("HF_HOME", str(_MODEL_CACHE.parents[2]))
        self._stderr_file = (self._temp_dir / "mom-voice-host.log").open("ab")
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        self._proc = subprocess.Popen(
            [str(_PYTHON), "-u", str(host), "--data-dir", str(self.data_dir)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=self._stderr_file, text=True, encoding="utf-8",
            errors="replace", bufsize=1, cwd=str(host.parent), env=env,
            creationflags=flags)
        self._responses = queue.Queue()
        self._reader = threading.Thread(target=self._read_stdout, daemon=True,
                                        name="mom-voice-protocol")
        self._reader.start()
        ready = self._next_message(startup_timeout)
        try:
            message = json.loads(ready)
        except ValueError as exc:
            self._stop_host()
            raise RuntimeError("invalid MOM voice host startup response") from exc
        if message.get("ready") is not True:
            self._stop_host()
            raise RuntimeError(message.get("error", "MOM voice host failed to start"))
        self._ready = True

    def _read_stdout(self) -> None:
        proc = self._proc
        try:
            if proc and proc.stdout:
                for line in proc.stdout:
                    self._responses.put(line)
        finally:
            self._responses.put(None)

    def _next_message(self, timeout: float) -> str:
        try:
            line = self._responses.get(timeout=timeout)
        except queue.Empty as exc:
            self._stop_host()
            raise TimeoutError("MOM voice host exceeded its synthesis timeout") from exc
        if line is None:
            self._stop_host()
            raise RuntimeError("MOM voice host exited unexpectedly")
        return line.strip()

    def _stop_host(self) -> None:
        proc, self._proc = self._proc, None
        self._ready = False
        if proc:
            try:
                if proc.poll() is None and proc.stdin:
                    proc.stdin.write('{"command":"close"}\n')
                    proc.stdin.flush()
                    proc.wait(timeout=2)
            except Exception:
                try:
                    proc.kill()
                    proc.wait(timeout=2)
                except Exception:
                    pass
            for stream in (proc.stdin, proc.stdout):
                try:
                    if stream:
                        stream.close()
                except Exception:
                    pass
        if self._stderr_file:
            try:
                self._stderr_file.close()
            except Exception:
                pass
            self._stderr_file = None
        # Remove only files with this adapter's private, generated prefix.
        if self._temp_dir.exists():
            for path in self._temp_dir.glob("mom-voice-*.wav"):
                try:
                    path.unlink()
                except OSError:
                    pass
