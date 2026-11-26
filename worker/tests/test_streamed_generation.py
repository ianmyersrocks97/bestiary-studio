"""Prove publication before reply completion and rejection of late old-turn audio."""
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server import Engine, Ollama


def make_engine(directory):
    model = Ollama("http://127.0.0.1:1", "")
    engine = Engine(Path(__file__).resolve().parents[2], Path(directory), True, model)
    engine.ollama.model = "fixture"
    engine.ollama.installed = True
    cid = engine.characters[0]["character_id"]
    queued = engine.command({"command": "queue", "character_id": cid})["state"]
    engine.command({"command": "answer", "character_id": cid, "attempt_id": queued["pending_attempt_id"]})
    engine.settings.update(voice_rehearsal_enabled=True, voice_backend="mom_kokoro")
    engine.synthesize_phrase = lambda *unused: (b"RIFF-fixture", 100, None)
    return engine, cid


def test_first_phrase_plays_before_second_exists_and_heard_history_is_ordered():
    with tempfile.TemporaryDirectory() as directory:
        e, cid = make_engine(directory)
        blocked, release = threading.Event(), threading.Event()
        def stream(*args, **kwargs):
            kwargs["on_first_token"](); kwargs["on_first_phrase"]()
            yield "First phrase."
            blocked.set(); release.wait(2)
            yield "Second phrase."
        e.generation_running = True; e.generation_complete = False
        e.latency = {"source": "typed_text", "submitted": time.monotonic()}
        with patch("server.stream_phrases", stream):
            worker = threading.Thread(target=e._generate, args=(e.session, e.turn, e.sequence, cid, "persona", "question"))
            worker.start()
            try:
                assert blocked.wait(1)
                state = e.program_state()
                assert not state["generation_complete"] and len(state["audio_segments"]) == 1
                first = state["audio_segments"][0]
                command = dict(session_id=e.session, character_id=cid, turn_id=e.turn, sequence=first["sequence"], segment_id=first["segment_id"])
                e.command(dict(command, command="playback_started"))
                e.command(dict(command, command="acknowledge_playback", heard_text=first["text"]))
                assert e.reply_status == "streaming"
                release.set(); worker.join(2)
                assert not worker.is_alive() and e.generation_complete
                second = e.program_state()["audio_segments"][1]
                e.command(dict(command, command="acknowledge_playback", sequence=second["sequence"], segment_id=second["segment_id"], heard_text=second["text"]))
                assert e.reply_status == "heard"
                assert [row["text"] for row in e.store.history(cid)] == ["First phrase.", "Second phrase."]
                report = e.latency_report()
                assert report["microphone_samples"] == 0  # Typed data never proves the mic target.
                assert report["samples"][0]["stages_ms"]["playback_started"] >= 0
            finally:
                release.set(); worker.join(2); e.store.db.close()


def test_interrupt_drops_old_audio_and_all_late_phrases():
    with tempfile.TemporaryDirectory() as directory:
        e, cid = make_engine(directory)
        blocked, release, closed = threading.Event(), threading.Event(), threading.Event()
        def stream(*args, **kwargs):
            try:
                yield "First phrase."
                blocked.set(); release.wait(2)
                yield "Old late phrase."
            finally: closed.set()
        e.generation_running = True; e.generation_complete = False
        with patch("server.stream_phrases", stream):
            worker = threading.Thread(target=e._generate, args=(e.session, e.turn, e.sequence, cid, "persona", "question"))
            worker.start()
            try:
                assert blocked.wait(1)
                e.command(dict(command="interrupt", session_id=e.session, character_id=cid, turn_id=e.turn, sequence=e.sequence))
                release.set(); worker.join(2)
                assert closed.is_set() and not worker.is_alive()
                assert not e.audio_segments and e.reply_status == "interrupted"
                assert not e.store.history(cid)
            finally:
                release.set(); worker.join(2); e.store.db.close()
