"""Kokoro synth with any voice + pred_dur timing, without touching worker/. Same output shape as say_preview.synth.
Client: synth(text, voice, speed) -> (wav bytes, timeline, 'kokoro_pred_dur'). Spawns this file as a host under MOM Rig's venv
(the only place kokoro is installed), CPU only. Voice = bare name (cached or C:/dogs-work/anchors/voices/<name>.pt)."""
import io, json, os, subprocess, sys, wave
from pathlib import Path

VENV = r"D:\MOM Rig\backtalk\.venv\Scripts\python.exe"
VOICES = Path("C:/dogs-work/anchors/voices")
WORKER = Path(__file__).resolve().parents[2] / "worker"
RATE = 24000
_host = None


def _voice_arg(v):
    p = VOICES / f"{v}.pt"
    return str(p) if p.is_file() else v


def _serve():  # runs inside the venv
    sys.path.insert(0, str(WORKER))
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", CUDA_VISIBLE_DEVICES="")
    for c in (r"C:\Program Files\eSpeak NG\libespeak-ng.dll", r"C:\Program Files (x86)\eSpeak NG\libespeak-ng.dll"):
        if Path(c).is_file():
            os.environ.setdefault("PHONEMIZER_ESPEAK_LIBRARY", c)
    out = sys.stdout
    sys.stdout = sys.stderr
    import numpy as np, soundfile as sf, torch
    from kokoro import KPipeline
    from phoneme_timing import build_timeline, validate_timeline
    torch.set_num_threads(4)
    pipes = {}
    out.write(json.dumps({"ready": True}) + "\n"); out.flush()
    for line in sys.stdin:
        try:
            r = json.loads(line)
            lang = Path(r["voice"]).stem[0]
            pipe = pipes.get(lang) or pipes.setdefault(lang, KPipeline(lang_code=lang, device="cpu"))
            chunks, timing, off = [], [], 0
            for res in pipe(r["text"], voice=r["voice"], speed=r["speed"]):
                _, ph, a = res
                c = np.asarray(a.numpy() if hasattr(a, "numpy") else a, dtype=np.float32).reshape(-1)
                if not c.size:
                    continue
                chunks.append(c)
                d = res.pred_dur
                d = d.tolist() if hasattr(d, "tolist") else list(d)
                timing.extend(build_timeline(ph, d, int(c.size), sample_rate=RATE, vocab=pipe.model.vocab, start_ms=off * 1000 / RATE))
                off += int(c.size)
            audio = np.concatenate(chunks)
            timing = validate_timeline(timing, len(audio) * 1000 / RATE)
            sf.write(r["wav"], np.clip(audio, -1, 1), RATE, format="WAV", subtype="PCM_16")
            resp = {"ok": True, "timeline": timing}
        except Exception as e:
            resp = {"ok": False, "error": f"{type(e).__name__}: {e}"}
        out.write(json.dumps(resp) + "\n"); out.flush()


def synth(text, voice, speed=0.9):
    global _host
    if _host is None or _host.poll() is not None:
        _host = subprocess.Popen([VENV, "-I", str(Path(__file__).resolve()), "--serve"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 stderr=open(VOICES.parent / "voice_host.log", "ab"), text=True, encoding="utf-8")
        if not json.loads(_host.stdout.readline()).get("ready"):
            raise RuntimeError("kokoro host failed to start")
    wav = VOICES.parent / "_synth.wav"
    _host.stdin.write(json.dumps({"text": text, "voice": _voice_arg(voice), "speed": speed, "wav": str(wav)}) + "\n"); _host.stdin.flush()
    r = json.loads(_host.stdout.readline())
    if not r["ok"]:
        raise RuntimeError(r["error"])
    return wav.read_bytes(), r["timeline"], "kokoro_pred_dur"


if __name__ == "__main__" and "--serve" in sys.argv:
    _serve()
