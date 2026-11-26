from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import sqlite3
import sys
import threading
import time
import urllib.error
import urllib.request
import urllib.parse
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from conversation_stream import stream_phrases
from character_beliefs import DIALOGUE_GUIDANCE
from performance import Performance
from mom_voice import MomVoice
from art_runtime import ArtRuntime, create_art_runtime
from phoneme_timing import validate_timeline
from character_voices import load_voices, dialogue_context
from character_calls import CharacterCallController, CAMERA_MODES, is_hangup_phrase

VERSION = 1
MAX_BODY = 64 * 1024
MAX_REPLY = 8_000
CUES = {"idle", "listen", "surprise", "laugh", "farewell", "present"}
MOTIONS = {"walk", "stop"}
ASSET_STATUSES = {"source_preview_only", "approved_rig"}
VOICE_STATUSES = {"unconfigured", "configured_unverified", "verified"}


def read_json(path: Path, limit: int = MAX_BODY) -> Any:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
        raise ValueError("invalid_file")
    with path.open("r", encoding="utf-8-sig") as f:
        return json.load(f)


def safe_package_path(root: Path, value: str, max_length: int = 260) -> Path:
    if not isinstance(value, str) or len(value) > max_length or not value or "\\" in value:
        raise ValueError("invalid_path")
    if any(segment in {".", ".."} for segment in value.split("/")):
        raise ValueError("invalid_path")
    rel = Path(value)
    if rel.is_absolute() or any(part in {"..", "."} for part in rel.parts):
        raise ValueError("invalid_path")
    target = root / rel
    cursor = root
    for part in rel.parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ValueError("invalid_path")
    if not target.resolve().is_relative_to(root.resolve()):
        raise ValueError("invalid_path")
    return target


def load_catalog(root: Path) -> list[dict[str, Any]]:
    doc = read_json(root / "packages" / "characters.json", 256 * 1024)
    if not isinstance(doc, dict) or type(doc.get("schema_version")) is not int or doc.get("schema_version") != 1 or doc.get("package_type") != "character_catalog":
        raise ValueError("invalid_catalog")
    entries = doc.get("characters")
    if not isinstance(entries, list) or len(entries) > 100:
        raise ValueError("invalid_catalog")
    ids: set[str] = set()
    result = []
    required = {"character_id", "name", "aliases", "source_sheet_id", "roster_position", "source_preview_path", "persona", "asset_status", "voice_status", "approved_rig"}
    for item in entries:
        if not isinstance(item, dict) or not required.issubset(item):
            raise ValueError("invalid_character")
        try:
            cid = str(uuid.UUID(item["character_id"])) if isinstance(item["character_id"], str) else ""
        except (ValueError, TypeError, AttributeError):
            cid = ""
        name = item["name"]
        persona = item["persona"]
        source_id = item["source_sheet_id"]
        aliases = item["aliases"]
        position = item["roster_position"]
        preview = item["source_preview_path"]
        asset_status = item["asset_status"]
        voice_status = item["voice_status"]
        approved_rig = item["approved_rig"]
        if (not cid or cid in ids or not isinstance(name, str) or not name.strip() or len(name) > 100
                or not isinstance(persona, str) or not 20 <= len(persona) <= 1200
                or not isinstance(source_id, str) or not re.fullmatch(r"P-[0-9]{3}", source_id)
                or not isinstance(aliases, list) or len(aliases) > 20
                or any(not isinstance(alias, str) or not alias.strip() or len(alias) > 100 for alias in aliases)
                or len({alias.casefold() for alias in aliases}) != len(aliases)
                or (position is not None and (type(position) is not int or not 1 <= position <= 10000))
                or not isinstance(preview, str) or not preview
                or not isinstance(asset_status, str) or asset_status not in ASSET_STATUSES
                or not isinstance(voice_status, str) or voice_status not in VOICE_STATUSES
                or not isinstance(approved_rig, bool)
                or approved_rig != (asset_status == "approved_rig")):
            raise ValueError("invalid_character")
        ids.add(cid)
        safe_package_path(root, preview)
        item["character_id"] = cid
        result.append(item)
    return result


class Store:
    def __init__(self, path: Path, characters: list[dict[str, Any]]):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        with self.lock:
            self.db.executescript("""
                CREATE TABLE IF NOT EXISTS characters(character_id TEXT PRIMARY KEY,name TEXT NOT NULL,source_sheet_id TEXT NOT NULL,roster_position INTEGER,persona TEXT NOT NULL,asset_status TEXT NOT NULL,voice_status TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS calls(call_id TEXT PRIMARY KEY,character_id TEXT NOT NULL,started_at REAL NOT NULL,ended_at REAL);
                CREATE TABLE IF NOT EXISTS heard_turns(id INTEGER PRIMARY KEY AUTOINCREMENT,call_id TEXT NOT NULL,turn_id INTEGER NOT NULL,sequence INTEGER NOT NULL,character_id TEXT NOT NULL,text TEXT NOT NULL,heard_at REAL NOT NULL,UNIQUE(call_id,turn_id,sequence));
                CREATE TABLE IF NOT EXISTS memory(character_id TEXT PRIMARY KEY,notes TEXT NOT NULL DEFAULT '',updated_at REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS character_context(character_id TEXT PRIMARY KEY,persona TEXT NOT NULL,memory TEXT NOT NULL DEFAULT '',episode_brief TEXT NOT NULL DEFAULT '');
                CREATE TABLE IF NOT EXISTS voice_profiles(character_id TEXT PRIMARY KEY,profile_id TEXT NOT NULL DEFAULT '');
                CREATE TABLE IF NOT EXISTS caller_cooldowns(character_id TEXT PRIMARY KEY,last_at REAL NOT NULL);
            """)
            for c in characters:
                self.db.execute("INSERT INTO characters VALUES(?,?,?,?,?,?,?) ON CONFLICT(character_id) DO UPDATE SET name=excluded.name,source_sheet_id=excluded.source_sheet_id,roster_position=excluded.roster_position,persona=excluded.persona,asset_status=excluded.asset_status,voice_status=excluded.voice_status", (c["character_id"], c["name"], c["source_sheet_id"], c["roster_position"], c["persona"], c["asset_status"], c["voice_status"]))
            self.db.commit()

    def heard(self, call_id: str, character_id: str, turn_id: int, sequence: int, text: str) -> bool:
        with self.lock:
            try:
                self.db.execute("INSERT INTO heard_turns(call_id,turn_id,sequence,character_id,text,heard_at) VALUES(?,?,?,?,?,?)", (call_id, turn_id, sequence, character_id, text, time.time()))
                self.db.commit()
                return True
            except sqlite3.IntegrityError:
                return False

    def get_setting(self, key: str, default: str) -> str:
        with self.lock:
            row = self.db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
            return str(row[0]) if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self.lock:
            self.db.execute("INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value)); self.db.commit()

    def context(self, character_id: str, default_persona: str) -> dict[str, str]:
        with self.lock:
            row = self.db.execute("SELECT persona,memory,episode_brief FROM character_context WHERE character_id=?", (character_id,)).fetchone()
        return {"character_id": character_id, "persona": row[0], "memory": row[1], "episode_brief": row[2]} if row else {"character_id": character_id, "persona": default_persona, "memory": "", "episode_brief": ""}

    def save_context(self, character_id: str, persona: str, memory: str, episode_brief: str) -> None:
        with self.lock:
            self.db.execute("INSERT INTO character_context VALUES(?,?,?,?) ON CONFLICT(character_id) DO UPDATE SET persona=excluded.persona,memory=excluded.memory,episode_brief=excluded.episode_brief", (character_id, persona, memory, episode_brief)); self.db.commit()

    def mark_cooldown(self, character_id: str, timestamp: float) -> None:
        with self.lock:
            self.db.execute("INSERT INTO caller_cooldowns VALUES(?,?) ON CONFLICT(character_id) DO UPDATE SET last_at=excluded.last_at",(character_id,timestamp)); self.db.commit()

    def load_cooldowns(self) -> dict[str,float]:
        with self.lock: rows=self.db.execute("SELECT character_id,last_at FROM caller_cooldowns").fetchall()
        return {str(cid):float(ts) for cid,ts in rows}

    def history(self, character_id: str) -> list[dict[str, Any]]:
        with self.lock:
            rows = self.db.execute("SELECT turn_id,sequence,text,heard_at FROM heard_turns WHERE character_id=? ORDER BY id DESC LIMIT 50", (character_id,)).fetchall()
        return [{"turn_id": r[0], "sequence": r[1], "text": r[2], "heard_at": r[3]} for r in reversed(rows)]

    def count_heard(self, character_id: str) -> int:
        with self.lock:
            return int(self.db.execute("SELECT COUNT(*) FROM heard_turns WHERE character_id=?", (character_id,)).fetchone()[0])

    def get_all_characters(self) -> list[dict[str, Any]]:
        with self.lock:
            rows = self.db.execute("SELECT character_id,name,source_sheet_id,roster_position,persona,asset_status,voice_status FROM characters").fetchall()
        return [{"character_id": r[0], "name": r[1], "source_sheet_id": r[2], "roster_position": r[3], "persona": r[4], "asset_status": r[5], "voice_status": r[6]} for r in rows]


class Ollama:
    def __init__(self, endpoint: str, model: str):
        self.endpoint = endpoint.rstrip("/")
        self.model = model
        self.ready = False
        self.installed = False
        self.models: list[str] = []
        self.status = "unconfigured"
        self.error = "model_not_selected"
        if not model:
            return
        try:
            req = urllib.request.Request(self.endpoint + "/api/tags", headers={"Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=1.5) as res:
                doc = json.loads(res.read(256 * 1024))
            self.models = [str(m.get("name", "")) for m in doc.get("models", []) if isinstance(m, dict)]
            self.installed = model in self.models
            # Listing proves installation only, not inference readiness.
            self.ready = False
            self.status = "installed_unprobed" if self.installed else "selected_model_uninstalled"
            self.error = "inference_not_verified" if self.installed else "configured_model_not_installed"
        except Exception:
            self.status = "service_unavailable"
            self.error = "ollama_unavailable"

    def mark_inference_verified(self) -> None:
        self.ready = True
        self.status = "inference_verified"
        self.error = ""

    def mark_inference_failed(self) -> None:
        self.ready = False
        self.status = "inference_failed"
        self.error = "inference_failed"

    @staticmethod
    def discover(endpoint: str) -> list[str]:
        try:
            req=urllib.request.Request(endpoint.rstrip("/")+"/api/tags",headers={"Accept":"application/json"})
            with urllib.request.urlopen(req,timeout=2) as res: doc=json.loads(res.read(256*1024))
            return [str(m.get("name","")) for m in doc.get("models",[]) if isinstance(m,dict) and m.get("name")]
        except Exception: return []

    def generate(self, persona: str, question: str, timeout: float = 18) -> str:
        # Preserve Ollama's existing residency setting. This worker never unloads
        # or swaps a model as a side effect of a conversation turn.
        payload = {"model": self.model, "stream": False, "think": False, "messages": [{"role": "system", "content": (persona[:6000] + "\nAnswer the actual question in at most two short spoken sentences. Do not expose private reasoning.")}, {"role": "user", "content": question[:4000]}], "options": {"num_ctx": 4096, "num_predict": 240}}
        req = urllib.request.Request(self.endpoint + "/api/chat", data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=timeout) as res:
            doc = json.loads(res.read(256 * 1024))
        answer = doc.get("message", {}).get("content", "")
        if not isinstance(answer, str) or not answer.strip() or len(answer) > MAX_REPLY:
            raise RuntimeError("empty_or_oversized_reply")
        return answer.strip()


class FasterWhisper:
    @staticmethod
    def discover_cached() -> str:
        root=Path.home()/".cache"/"huggingface"/"hub"/"models--Systran--faster-whisper-small.en"/"snapshots"
        try:
            candidates=[p for p in list(root.iterdir())[:8] if p.is_dir() and (p/"model.bin").is_file() and (p/"config.json").is_file()]
            return str(candidates[0]) if len(candidates)==1 else ""
        except OSError: return ""

    def __init__(self, model_path: str):
        self.model_path = model_path
        self.model = None
        self.status = "unconfigured" if not model_path else "unprobed"

    def load(self):
        if self.model is None:
            if not self.model_path or not Path(self.model_path).is_dir(): raise RuntimeError("whisper_model_missing")
            from faster_whisper import WhisperModel
            self.model = WhisperModel(self.model_path, device="cpu", compute_type="int8")
        self.status = "ready"

    def transcribe(self, wav_path: Path) -> str:
        self.load()
        segments, _ = self.model.transcribe(str(wav_path), beam_size=1, vad_filter=True)
        return " ".join(s.text.strip() for s in segments).strip()[:4000]


def voicebox_audio(base_url: str, profile_id: str, text: str, timeout: float = 120, is_current=None) -> tuple[bytes, int]:
    base=base_url.rstrip("/")
    req=urllib.request.Request(base+"/profiles/"+urllib.parse.quote(profile_id,safe=""),headers={"Accept":"application/json"})
    with urllib.request.urlopen(req,timeout=5) as res: profile=json.loads(res.read(64*1024))
    engine=profile.get("default_engine") or profile.get("preset_engine")
    if engine not in {"qwen","qwen_custom_voice","luxtts","chatterbox","chatterbox_turbo","tada","kokoro"}: raise RuntimeError("voicebox_engine_unconfigured")
    req=urllib.request.Request(base+"/models/status",headers={"Accept":"application/json"})
    with urllib.request.urlopen(req,timeout=5) as res: models=json.loads(res.read(256*1024)).get("models",[])
    installed={m.get("model_name") for m in models if isinstance(m,dict) and m.get("downloaded")}
    model_size="1.7B"
    if engine.startswith("qwen"):
        prefix="qwen-custom-voice-" if engine=="qwen_custom_voice" else "qwen-tts-"
        # Reuse the loaded model; otherwise prefer the smaller installed clone model.
        sizes=[m["model_name"][len(prefix):] for m in models if isinstance(m,dict) and m.get("loaded") and m.get("model_name","").startswith(prefix)]
        model_size=next((size for size in sizes+["0.6B","1.7B"] if prefix+size in installed),"1.7B")
        model_key=prefix+model_size
    else:
        model_key={"chatterbox":"chatterbox-tts","chatterbox_turbo":"chatterbox-turbo","tada":"tada-1b","luxtts":"luxtts","kokoro":"kokoro"}.get(engine,engine)
    if not any(m.get("model_name")==model_key and m.get("downloaded") for m in models if isinstance(m,dict)): raise RuntimeError("voicebox_model_not_installed")
    payload={"profile_id":profile_id,"text":text,"language":"en","model_size":model_size if engine.startswith("qwen") else None,"engine":engine,"personality":False,"max_chunk_chars":400,"normalize":True}
    req=urllib.request.Request(base+"/generate",data=json.dumps(payload).encode(),headers={"Content-Type":"application/json"},method="POST")
    with urllib.request.urlopen(req,timeout=10) as res: generation=json.loads(res.read(64*1024))
    gid=str(generation.get("id", ""))
    if not gid or len(gid)>100: raise RuntimeError("voicebox_invalid_generation")
    def cancel_generation():
        req=urllib.request.Request(base+"/generate/"+urllib.parse.quote(gid,safe="")+"/cancel",data=b"{}",headers={"Content-Type":"application/json"},method="POST")
        try: urllib.request.urlopen(req,timeout=2).close()
        except Exception: pass
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        if is_current is not None and not is_current():
            cancel_generation()
            raise RuntimeError("voicebox_cancelled")
        req=urllib.request.Request(base+"/history/"+urllib.parse.quote(gid,safe=""),headers={"Accept":"application/json"})
        try:
            with urllib.request.urlopen(req,timeout=5) as res: status=json.loads(res.read(64*1024))
        except (TimeoutError, urllib.error.URLError) as error:
            if isinstance(error, urllib.error.URLError) and not isinstance(error.reason, TimeoutError):
                cancel_generation()
                raise
            continue
        if status.get("status")=="failed": raise RuntimeError("voicebox_generation_failed")
        if status.get("status")=="completed":
            req=urllib.request.Request(base+"/audio/"+urllib.parse.quote(gid,safe=""))
            with urllib.request.urlopen(req,timeout=10) as res:
                audio=res.read(8*1024*1024+1)
            if len(audio)>8*1024*1024: raise RuntimeError("voicebox_audio_too_large")
            return audio, int(float(status.get("duration") or 0)*1000)
        time.sleep(.35)
    cancel_generation()
    raise RuntimeError("voicebox_timeout")


def decode_header_text(value: str) -> str:
    """Decode URL-encoded UTF-8 header content; plain ASCII stays unchanged."""
    return urllib.parse.unquote(value, encoding="utf-8", errors="strict")


class Engine:
    def __init__(self, root: Path, data_dir: Path, rehearsal: bool, ollama: Ollama):
        self.root = root.resolve()
        self.character_voices = load_voices(self.root)
        self.characters = load_catalog(self.root)
        self.by_id = {c["character_id"]: c for c in self.characters}
        self.store = Store(data_dir / "bestiary.sqlite3", self.characters)
        self.rehearsal = rehearsal
        self.ollama = ollama
        self.lock = threading.RLock()
        self.speech_lock = threading.Lock()
        self.queue: list[str] = []
        self.active: str | None = None
        self.pending: str | None = None
        self.pending_attempt_id = ""
        self.pending_since = 0.0
        self.call_state = "idle"
        self.session = ""
        self.last_ended_session = ""
        self.last_ended_character = ""
        self.call_id = ""
        self.turn = 0
        self.sequence = 0
        self.motion = "stop"
        self.reduced = False
        self.dnd = self.store.get_setting("dnd","false")=="true"
        try: self.cooldown = max(0,min(3600,int(self.store.get_setting("cooldown_seconds","30"))))
        except ValueError: self.cooldown=30
        self.last_ended: dict[str, float] = self.store.load_cooldowns()
        self.reply_text = ""
        self.reply_status = "empty"
        self.reply_session = ""
        self.reply_turn = 0
        self.reply_sequence = 0
        self.expression = "idle"
        self.gesture = ""
        self.program_text = ""
        self.program_playing = False
        self.ready_voice = False
        self.ready_mic = False
        self.transcription_verified = False
        self.closed = False
        self.last_error = ""
        self.generation_running = False
        self.settings = {
            "ollama_url": self.store.get_setting("ollama_url", getattr(ollama, "endpoint", "http://127.0.0.1:11434")),
            "ollama_model": self.store.get_setting("ollama_model", getattr(ollama, "model", "")),
            "voicebox_url": self.store.get_setting("voicebox_url", "http://127.0.0.1:17493"),
            "whisper_model_path": self.store.get_setting("whisper_model_path", ""),
            "microphone_device": self.store.get_setting("microphone_device", ""),
            "voice_rehearsal_enabled": self.store.get_setting("voice_rehearsal_enabled", "false") == "true",
            "voice_backend": self.store.get_setting("voice_backend", "voicebox"),
        }
        if not self.settings["whisper_model_path"]:
            discovered=FasterWhisper.discover_cached()
            if discovered:
                self.settings["whisper_model_path"]=discovered
                self.store.set_setting("whisper_model_path",discovered)
        self.profile_ids: dict[str, str] = {}
        self.whisper = FasterWhisper(self.settings["whisper_model_path"])
        if isinstance(ollama, Ollama):
            self.ollama = Ollama(self.settings["ollama_url"], self.settings["ollama_model"])
        self._load_profiles()
        self.arm_enabled = self.store.get_setting("arm_enabled","false")=="true"
        try: self.arm_timeout=max(5,min(3600,int(self.store.get_setting("arm_timeout","30"))))
        except ValueError: self.arm_timeout=30
        self.arm_eligible=[x for x in self.store.get_setting("arm_eligible","").split(",") if x in self.by_id]
        self.topic = self.store.get_setting("topic","")
        self.call_reason = self.store.get_setting("call_reason","")
        self.episode_brief = self.store.get_setting("episode_brief","")
        self.audio_segments: dict[str, dict[str, Any]] = {}
        self.audio_text = ""
        self.audio_segment_id = ""
        self.audio_duration_ms = 0
        self.generation_complete = True
        self.latency = {}
        self.latency_samples = []
        self.pending_transcript = None

        self.mom_voice = MomVoice(data_dir / "voice")
        self.performance = Performance(self, data_dir)
        self.art_runtime = create_art_runtime(self.root, data_dir)
        self.art_runtime.bind_engine(self)
        self.calls = CharacterCallController(self)

    def _load_profiles(self) -> None:
        with self.store.lock:
            rows=self.store.db.execute("SELECT character_id,profile_id FROM voice_profiles").fetchall()
        self.profile_ids={str(r[0]):str(r[1]) for r in rows}

    def select_existing_model(self) -> None:
        # An explicit Start Show adopts the sole installed model; startup remains inert.
        if isinstance(self.ollama, Ollama) and not self.settings["ollama_model"]:
            names = Ollama.discover(self.settings["ollama_url"])
            if len(names) == 1:
                self.configure("ollama_model", names[0])

    def configure(self, key: str, value: Any) -> None:
        if key not in self.settings: raise ValueError("invalid_setting")
        if key == "voice_backend" and value not in {"voicebox", "mom_kokoro"}: raise ValueError("invalid_voice_backend")
        if key == "voice_rehearsal_enabled":
            if not isinstance(value,bool): raise ValueError("invalid_setting")
            self.settings[key]=value; self.store.set_setting(key,"true" if value else "false"); return
        if not isinstance(value,str): raise ValueError("invalid_setting")
        self.settings[key] = value
        self.store.set_setting(key, value)
        if key in {"ollama_url", "ollama_model"}:
            self.ollama = Ollama(self.settings["ollama_url"], self.settings["ollama_model"])
        if key == "whisper_model_path":
            self.whisper = FasterWhisper(value)

    def _char(self, cid: str | None) -> dict[str, Any] | None:
        return self.by_id.get(cid) if cid else None

    def director_state(self) -> dict[str, Any]:
        with self.lock:
            c = self._char(self.active)
            p = self._char(self.pending)
            return {**self.calls.presentation(), **self.performance.state(), "protocol_version": VERSION, "mode": "voice_rehearsal" if self.rehearsal and self.settings["voice_rehearsal_enabled"] else "silent_rehearsal" if self.rehearsal else "director", "call_state": self.call_state, "active_character_id": self.active or "", "active_character_name": c["name"] if c else "", "pending_character_id": self.pending or "", "pending_character_name": p["name"] if p else "", "pending_attempt_id": self.pending_attempt_id, "queue_count": len(self.queue), "session_id": self.session, "call_id": self.call_id, "turn_id": self.turn, "sequence": self.sequence, "motion": self.motion, "reduced_motion": self.reduced, "dnd": self.dnd, "cooldown_seconds": self.cooldown, "topic":self.topic,"call_reason":self.call_reason,"episode_brief":self.episode_brief,"last_error_code": self.last_error, "last_error_message": "" if not self.last_error else "Local operation failed; see Director diagnostics.", "rehearsal_mode": self.rehearsal, "voice_rehearsal_enabled": self.settings["voice_rehearsal_enabled"], "heard_turn_count": self.store.count_heard(self.active) if self.active else 0, "reply_text": self.reply_text, "reply_status": self.reply_status, "reply_session_id": self.reply_session, "reply_turn_id": self.reply_turn, "reply_sequence": self.reply_sequence}

    def program_state(self) -> dict[str, Any]:
        with self.lock:
            c = self._char(self.active)
            p = self._char(self.pending)
            head = self._select_audio_head()
            segment = head or {}
            segments = []
            for sid, s in sorted(self.audio_segments.items(), key=lambda kv: kv[1].get("sequence", 0)):
                if s.get("session") != self.session or s.get("turn") != self.turn or s.get("character") != self.active:
                    continue
                segments.append({"segment_id": s.get("segment_id", sid), "text": s.get("text", ""),
                                 "duration_ms": s.get("duration_ms", 0), "sequence": s.get("sequence", 0),
                                 "phoneme_timing": s.get("phoneme_timing", []),
                                 "acknowledged": s.get("acknowledged", False)})
            self.calls.program_seen = time.monotonic()
            return {**self.calls.presentation(), "phoneme_timing": segment.get("phoneme_timing", []),
                "timing_source": "kokoro_pred_dur" if segment.get("phoneme_timing") else "unavailable",
                **{k:v for k,v in self.performance.state().items() if k not in {"quote_source"}}, "protocol_version": VERSION, "call_state": self.call_state, "character_id": self.active or "", "character_name": c["name"] if c else "", "source_preview_path": c["source_preview_path"] if c else "", "motion": self.motion, "reduced_motion": self.reduced, "expression": self.expression, "gesture": self.gesture, "speech_text": "", "audio_segment_id": segment.get("segment_id", ""), "audio_text": segment.get("text", self.audio_text), "audio_duration_ms": segment.get("duration_ms", self.audio_duration_ms), "word_timing_csv":"", "audio_sequence": segment.get("sequence", 0), "speech_sequence": self.sequence if self.audio_segment_id else 0, "session_id": self.session, "turn_id": self.turn, "sequence": self.sequence, "pending_character_id": self.pending or "", "pending_character_name": p["name"] if p else "", "generation_complete": self.generation_complete, "host_speaking": self.performance.host_speaking, "audio_segments": segments, "rehearsal_mode": self.rehearsal, "voice_rehearsal_enabled":self.settings["voice_rehearsal_enabled"], "status_label": "VOICE REHEARSAL" if self.rehearsal and self.settings["voice_rehearsal_enabled"] else "SILENT REHEARSAL" if self.rehearsal else "VOICE NOT CONFIGURED"}

    def _select_audio_head(self) -> dict[str, Any] | None:
        ordered = sorted(((sid,s) for sid,s in self.audio_segments.items() if s.get("session")==self.session and s.get("turn")==self.turn and s.get("character")==self.active), key=lambda kv: kv[1].get("sequence",0))
        unacked = [(sid, s) for sid, s in ordered if not s.get("acknowledged")]
        head = unacked[0] if unacked else (ordered[-1] if ordered else None)
        if head:
            sid, seg = head
            self.audio_segment_id = seg.get("segment_id", sid)
            self.audio_text = seg.get("text", self.audio_text)
            self.audio_duration_ms = seg.get("duration_ms", self.audio_duration_ms)
        else:
            self.audio_segment_id = ""
            self.audio_text = ""
            self.audio_duration_ms = 0
        return {**head[1],"segment_id":head[0]} if head else None


    def characters_dto(self) -> dict[str, Any]:
        items = []
        for c in self.characters:
            items.append({"character_id": c["character_id"], "name": c["name"], "aliases_csv": ", ".join(c["aliases"]), "source_sheet_id": c["source_sheet_id"], "roster_position": c["roster_position"] or 0, "source_preview_path": c["source_preview_path"], "asset_status": c["asset_status"], "voice_status": c["voice_status"], "call_ready": self._live_call_ready(c["character_id"])})
            items[-1]["location_suggestions"] = self.performance.locations.suggestions(
                self.performance.canonical(c["character_id"]), {s["scene_id"] for s in self.performance.scenes})
        priority={"P-001":0,"P-002":1}
        items.sort(key=lambda c:priority.get(self.by_id[c["character_id"]].get("canonical_id"),2))
        return {"schema_version": VERSION, "count": len(items), "characters": items}

    def _live_call_ready(self, character_id: str) -> bool:
        character = self.by_id.get(character_id)
        if not character:
            return False
        # Rig approval and voice verification are separate requirements.
        return bool(self.ready_mic and self.ready_voice and self.ollama.ready and character["approved_rig"] and character["voice_status"] == "verified")

    def _invalidate(self, state: str = "idle") -> tuple[str, str]:
        old_call = self.call_id
        old_char = self.active
        # Invalidate identity first; delayed generation observes a mismatch.
        self.last_ended_session = self.session
        self.last_ended_character = old_char or ""
        self.session = ""
        self.turn += 1
        self.sequence += 1
        self.program_playing = False
        self.program_text = ""
        self.audio_segments.clear(); self.audio_segment_id=""; self.audio_text=""; self.audio_duration_ms=0
        self.reply_text = ""
        self.reply_status = "empty"
        self.reply_session = ""
        self.active = None
        self.call_id = ""
        self.call_state = state
        self.motion = "stop"
        self.expression = "idle"
        self.gesture = ""
        self._refresh_pending_state()
        return old_call, old_char or ""

    def _refresh_pending_state(self) -> None:
        new_pending = self.queue[0] if self.queue else None
        if new_pending != self.pending:
            self.pending_attempt_id = str(uuid.uuid4()) if new_pending else ""
            self.pending_since = time.monotonic() if new_pending else 0.0
        self.pending = new_pending
        if self.active:
            self.call_state = "connected"
        elif self.rehearsal and self.pending:
            self.call_state = "ringing"
        else:
            self.call_state = "idle"

    def expire_pending(self) -> bool:
        with self.lock:
            if self.pending and not self.active and time.monotonic()-self.pending_since >= self.arm_timeout:
                expired=self.pending
                self.queue=[x for x in self.queue if x!=expired]
                self.last_ended[expired]=time.time(); self.store.mark_cooldown(expired,self.last_ended[expired])
                self._refresh_pending_state(); return True
            return False

    def command(self, body: dict[str, Any]) -> dict[str, Any]:
        cmd = body.get("command")
        if not isinstance(cmd, str):
            raise ValueError("invalid_command")
        with self.lock:
            if self.closed and cmd != "shutdown":
                raise RuntimeError("worker_closed")
            cid = body.get("character_id")
            if cid is not None:
                cid = str(uuid.UUID(cid))
                if cid not in self.by_id:
                    raise LookupError("unknown_character")
            if cmd == "prepare_character_call":
                if not cid: raise ValueError("character_required")
                prepared = self.calls.assets and any(row.get("character_id") == cid for row in self.calls.assets.characters.values())
                if prepared:
                    self.calls.receive({"event": "character_call.incoming", "character_id": cid,
                                        "call_id": body.get("call_id") or str(uuid.uuid4())})
                    return {"state": self.director_state()}
                # Older cast/tool clients keep their original queue behavior.
                cmd = "queue"
            if cmd == "queue":
                if not cid: raise ValueError("character_required")
                if not self.rehearsal and not self._live_call_ready(cid): raise RuntimeError("live_not_ready")
                if cid == self.active or cid == self.pending or cid in self.queue: pass
                elif self.dnd: raise RuntimeError("do_not_disturb")
                elif time.time() - self.last_ended.get(cid, 0) < self.cooldown: raise RuntimeError("cooldown")
                elif self.pending: raise RuntimeError("pending_slot_full")
                else: self.queue.append(cid); self._refresh_pending_state()
            elif cmd == "answer":
                if self.active: raise RuntimeError("caller_already_active")
                target = cid or self.pending
                if not self.pending or body.get("attempt_id") != self.pending_attempt_id: raise RuntimeError("stale_attempt")
                if target != self.pending: raise RuntimeError("stale_attempt")
                if not target or target not in self.queue and target != self.pending: raise RuntimeError("caller_not_queued")
                if not self.rehearsal and not self._live_call_ready(target): raise RuntimeError("live_not_ready")
                incoming_call_id = self.calls.call_id_for(target)
                # Managed calls already chose a scene during visual preparation,
                # including explicit overrides. Manual Queue/Answer uses the same
                # ranked default without replacing a prepared call's location.
                if incoming_call_id not in self.calls.requests:
                    location = self.calls.choose_location(target)
                    if location:
                        self.art_runtime.activate_scene(location, [])
                self.active = target; self.queue = [x for x in self.queue if x != target]
                self._refresh_pending_state()
                self.session = str(uuid.uuid4()); self.call_id = incoming_call_id; self.turn = 0; self.sequence = 0
                self.call_state = "connected"; self.reply_status = "empty"; self.reply_text = ""
                self.store.db.execute("INSERT INTO calls(call_id,character_id,started_at) VALUES(?,?,?)", (self.call_id,target,time.time())); self.store.db.commit()
                self.calls.answered()
            elif cmd == "decline":
                target = cid or self.pending
                if not self.pending or body.get("attempt_id") != self.pending_attempt_id or target != self.pending: raise RuntimeError("stale_attempt")
                self.queue = [x for x in self.queue if x != target]
                self.last_ended[target]=time.time(); self.store.mark_cooldown(target,self.last_ended[target])
                self._refresh_pending_state()
            elif cmd == "end":
                supplied_session = body.get("session_id")
                supplied_character = cid
                if self.active:
                    if supplied_session != self.session or supplied_character != self.active: raise RuntimeError("stale_session")
                elif supplied_session and supplied_session == self.last_ended_session and supplied_character == self.last_ended_character:
                    return {"state": self.director_state()}
                else:
                    raise RuntimeError("stale_session")
                self.performance.stop()
                call, ended = self._invalidate()
                if call:
                    with self.store.lock:
                        self.store.db.execute("UPDATE calls SET ended_at=? WHERE call_id=?", (time.time(), call)); self.store.db.commit()
                    self.last_ended[ended] = time.time()
                    self.store.mark_cooldown(ended,self.last_ended[ended])
            elif cmd == "shutdown":
                self.performance.stop()
                call, ended = self._invalidate()
                if call:
                    with self.store.lock:
                        self.store.db.execute("UPDATE calls SET ended_at=? WHERE call_id=?", (time.time(), call)); self.store.db.commit()
                    self.last_ended[ended] = time.time()
                    self.store.mark_cooldown(ended,self.last_ended[ended])
                if cmd == "shutdown": self.closed = True
            elif cmd == "set_camera_mode":
                value = body.get("value")
                if value not in CAMERA_MODES: raise ValueError("invalid_camera_mode")
                self.calls.camera_mode = value
                self.store.set_setting("call_camera_mode", value)
            elif cmd == "call_visual_ready":
                self.calls.visuals_ready(cid, body.get("call_id"))
            elif cmd == "next_prop":
                self._identity(body)
                self.calls.props.tick(force=True)
            elif cmd in {"prop_playback_started", "prop_playback_complete", "prop_playback_failed"}:
                self._identity(body)
                if cmd == "prop_playback_failed":
                    aside = self.calls.props.interruption or {}
                    if aside.get("id") != body.get("interruption_id"): raise RuntimeError("stale_prop_interruption")
                    aside["status"] = "failed"
                    aside.pop("audio", None)
                    self.calls.props.error = "prop_audio_playback_failed"
                else:
                    self.calls.props.playback(body, complete=cmd == "prop_playback_complete")
            elif cmd == "set_motion":
                value = body.get("value")
                if value not in MOTIONS: raise ValueError("invalid_motion")
                self.motion = value
            elif cmd == "set_reduced_motion":
                value = body.get("value")
                if not isinstance(value, bool): raise ValueError("invalid_boolean")
                self.reduced = value
            elif cmd == "set_dnd":
                value = body.get("value")
                if not isinstance(value, bool): raise ValueError("invalid_boolean")
                self.dnd = value
                self.store.set_setting("dnd","true" if value else "false")
            elif cmd == "set_cooldown":
                value = body.get("value")
                if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= 3600: raise ValueError("invalid_cooldown")
                self.cooldown = value
                self.store.set_setting("cooldown_seconds",str(value))
            elif cmd == "set_topic":
                topic=body.get("topic",""); reason=body.get("reason",""); brief=body.get("brief","")
                if any(not isinstance(v,str) or len(v)>4000 for v in (topic,reason,brief)): raise ValueError("invalid_topic")
                self.topic,self.call_reason,self.episode_brief=topic,reason,brief
                self.store.set_setting("topic",topic); self.store.set_setting("call_reason",reason); self.store.set_setting("episode_brief",brief)
            elif cmd == "arm":
                value=body.get("value")
                if not isinstance(value,bool): raise ValueError("invalid_boolean")
                self.arm_enabled=value; self.store.set_setting("arm_enabled","true" if value else "false")
            elif cmd == "cue":
                self._identity(body, require_turn=True)
                cue = body.get("cue")
                if cue not in CUES: raise ValueError("cue_not_allowed")
                self.expression = cue if cue in {"idle", "listen", "surprise", "laugh"} else self.expression
                self.gesture = cue if cue in {"present", "farewell"} else ""
                self.sequence += 1
                if self.reply_status in {"ready", "failed"} and self.reply_session == self.session and self.reply_turn == self.turn:
                    self.reply_sequence = self.sequence
            elif cmd == "submit_text":
                self._identity(body)
                text = body.get("text")
                if not isinstance(text, str) or not text.strip() or len(text) > 4000: raise ValueError("invalid_text")
                if is_hangup_phrase(text):
                    self.calls.hangup("host_hangup_phrase")
                    return {"state": self.director_state()}
                if not self.ollama.installed: raise RuntimeError("ollama_model_not_installed")
                if self.generation_running:
                    self.performance.cancel_turn()
                    self.performance.host_input(text)
                    self.performance.pending_host = (self.session, self.active, text.strip())
                    self.reply_status = "waiting_for_cancel"
                    return {"state": self.director_state()}
                self.performance.host_input(text)
                self.turn += 1; self.sequence += 1
                self.audio_segments.clear(); self.audio_segment_id=""; self.audio_text=""; self.audio_duration_ms=0
                session, turn, seq, char_id = self.session, self.turn, self.sequence, self.active
                self.reply_text = ""; self.reply_status = "generating"; self.reply_session = session; self.reply_turn = turn; self.reply_sequence = seq
                persona = self._dialogue_context(char_id)
                self.generation_running = True
                self.generation_complete = False
                self.latency = {"session_id": session, "turn_id": turn, "character_id": char_id, "source": "typed_text", "submitted": time.monotonic()}
                pending=self.pending_transcript
                if pending and pending["session"]==session and pending["character"]==char_id and pending["text"]==text.strip() and time.monotonic()-pending["transcript_ready"]<30:
                    self.latency.update({k:pending[k] for k in ("speech_end","transcript_ready")})
                    self.latency["source"]="microphone"
                    self.latency["speech_end_source"]=pending["speech_end_source"]
                self.pending_transcript=None
                threading.Thread(target=self._generate, args=(session, turn, seq, char_id, persona, text.strip()), daemon=True).start()
            elif cmd == "interrupt":
                self._identity(body, require_turn=True)
                self.calls.props.reset()
                self.turn += 1; self.sequence += 1
                self.reply_text = ""; self.reply_status = "interrupted"; self.reply_turn = self.turn; self.reply_sequence = self.sequence
                self.program_text = ""; self.program_playing = False
                self.audio_segments.clear(); self.audio_segment_id=""; self.audio_text=""; self.audio_duration_ms=0
                self.performance.next_at = time.monotonic() + self.performance.reaction_seconds
            elif cmd == "acknowledge_playback":
                if body.get("session_id") != self.session or not self.active or body.get("character_id") != self.active or body.get("turn_id") != self.turn: raise RuntimeError("stale_turn")
                tid, seq = body.get("turn_id"), body.get("sequence")
                segment_id=body.get("segment_id",self.audio_segment_id)
                segment=self.audio_segments.get(segment_id)
                if tid != self.turn or not segment or seq != segment["sequence"] or segment["session"]!=self.session or segment["turn"]!=tid or segment["character"]!=self.active or segment["acknowledged"]:
                    raise RuntimeError("stale_or_duplicate_ack")
                ordered = sorted(self.audio_segments.values(), key=lambda s: s.get("sequence", 0))
                for s in ordered:
                    if s.get("sequence", 0) < segment.get("sequence", 0) and not s.get("acknowledged"):
                        raise RuntimeError("stale_or_duplicate_ack")
                    if s.get("sequence", 0) >= segment.get("sequence", 0):
                        break
                heard = body.get("heard_text")
                if not isinstance(heard, str) or not heard.strip() or len(heard) > MAX_REPLY:
                    raise ValueError("invalid_heard_text")
                expected = segment.get("text")
                if expected is not None:
                    if heard.strip() != expected:
                        raise ValueError("invalid_heard_text")
                else:
                    if not self.audio_text.startswith(heard):
                        raise ValueError("invalid_heard_text")
                if not self.store.heard(self.call_id, self.active, tid, seq, heard): raise RuntimeError("duplicate_ack")
                segment["acknowledged"]=True
                segment.pop("audio",None)
                self.program_playing = False
                self._select_audio_head()
                if self.generation_complete and all(s.get("acknowledged") for s in self.audio_segments.values()):
                    self.reply_status = "heard"
                    self.performance.heard()
                else:
                    self.reply_status = "ready" if self.generation_complete else "streaming"
            elif cmd == "playback_failed":
                self._identity(body)
                segment=self.audio_segments.get(body.get("segment_id"))
                if body.get("turn_id")!=self.turn or not segment or segment.get("session")!=self.session or segment.get("character")!=self.active:
                    raise RuntimeError("stale_turn")
                if not segment.get("acknowledged"):
                    self.performance.cancel_turn()
                    self.last_error="program_audio_failed"
            elif cmd == "playback_started":
                if body.get("session_id") != self.session or not self.active or body.get("character_id") != self.active or body.get("turn_id") != self.turn: raise RuntimeError("stale_turn")
                tid = body.get("turn_id")
                seq = body.get("sequence")
                segment_id = body.get("segment_id", self.audio_segment_id)
                segment = self.audio_segments.get(segment_id)
                if tid != self.turn or not segment or seq != segment.get("sequence") or segment.get("session") != self.session or segment.get("turn") != tid or segment.get("character") != self.active:
                    raise RuntimeError("stale_or_duplicate_ack")
                if segment.get("acknowledged"):
                    raise RuntimeError("stale_or_duplicate_ack")
                self.program_playing = True
                segment.setdefault("playback_started", time.monotonic())
                self.mark_latency("playback_started", self.session, self.turn, self.active)
            else:
                raise LookupError("unknown_command")
            return {"state": self.director_state()}

    def _identity(self, body: dict[str, Any], require_turn: bool = False) -> None:
        if body.get("session_id") != self.session: raise RuntimeError("stale_session")
        if not self.active or self.call_state != "connected": raise RuntimeError("no_active_call")
        if "character_id" in body and str(uuid.UUID(body["character_id"])) != self.active: raise RuntimeError("stale_character")
        if require_turn and (body.get("turn_id") != self.turn or body.get("sequence") != self.sequence): raise RuntimeError("stale_turn")

    def publish_audio(self, session, turn, seq, cid, text, audio, duration, phoneme_timing=None) -> None:
        if session != self.session or turn != self.turn or cid != self.active:
            return
        timing = validate_timeline(phoneme_timing, duration)
        if sum(not s.get("acknowledged") for s in self.audio_segments.values()) >= 16:
            raise RuntimeError("audio_queue_full")
        sid = secrets.token_urlsafe(24)
        # A priority prop aside can reserve a sequence while the first normal
        # sentence is still synthesizing. Never reuse that heard-history key.
        sequence = seq if not self.audio_segments and self.sequence == seq else max(self.sequence + 1, seq)
        self.sequence = sequence
        self.audio_segments[sid] = {"audio": audio, "segment_id": sid, "session": session, "turn": turn, "sequence": sequence, "character": cid, "text": text, "duration_ms": duration, "acknowledged": False, "fetched": False, "created": time.monotonic(), "phoneme_timing": timing}
        self._select_audio_head()

    def mark_latency(self, name, session, turn, cid):
        with self.lock:
            if (session,turn,cid) != (self.session,self.turn,self.active):
                return
            if name in self.latency: return
            self.latency[name]=time.monotonic()
            if name=="playback_started" and "submitted" in self.latency:
                self.latency_samples.append(self._latency_snapshot())
                self.latency_samples=self.latency_samples[-200:]

    def _latency_snapshot(self):
        origin=self.latency.get("speech_end",self.latency.get("submitted",time.monotonic()))
        fields=("speech_end","transcript_ready","submitted","first_token","first_phrase","first_audio_ready","playback_started")
        return {"source":self.latency.get("source","unmeasured"),"speech_end_source":self.latency.get("speech_end_source","not_applicable"),
                "stages_ms":{k:round((self.latency[k]-origin)*1000,2) for k in fields if k in self.latency}}

    def latency_report(self):
        with self.lock:
            import math
            eligible=sorted(sample["stages_ms"]["playback_started"] for sample in self.latency_samples if sample["source"]=="microphone" and "playback_started" in sample["stages_ms"])
            return {"current":self._latency_snapshot(),"samples":self.latency_samples,"microphone_samples":len(eligible),
                "p50_ms":eligible[max(0,math.ceil(len(eligible)*.5)-1)] if eligible else None,
                "p95_ms":eligible[max(0,math.ceil(len(eligible)*.95)-1)] if eligible else None,
                "targets_ms":{"p50":1500,"p95":2500},"note":"Typed turns exclude microphone/VAD/STT. Microphone speech end uses the native last-voice estimate. Playback start is reported by Program immediately after AudioSource.Play; HTTP transit is included."}

    def synthesize_phrase(self, text, cid, current):
        # Priority asides share the established model and identity. Only one
        # synthesis job from this worker uses that pipeline at a time.
        if not current(): raise RuntimeError("speech_cancelled")
        cached = self.calls.cached_audio(cid, text)
        if cached is not None: return cached
        with self.speech_lock:
            if not current(): raise RuntimeError("speech_cancelled")
            return self._synthesize_phrase(text, cid, current)

    def _synthesize_phrase(self, text, cid, current):
        if self.settings["voice_backend"] == "mom_kokoro" and not self.calls.requires_clone(cid):
            result = self.mom_voice.synthesize(text, character_id=cid, emotion=self.expression, is_current=current)
            audio,duration = result
            return audio,duration,getattr(result,"phoneme_timing",None)
        profile = self.profile_ids.get(cid, "")
        if not profile:
            raise RuntimeError("character_voice_not_assigned")
        audio,duration = voicebox_audio(self.settings["voicebox_url"],profile,text,is_current=current)
        return audio,duration,None

    def _dialogue_context(self, cid: str) -> str:
        character = self.by_id[cid]
        ctx = self.store.context(cid, character["persona"])
        sections = ["Character: " + character["name"], ctx["persona"][:900], DIALOGUE_GUIDANCE]
        if self.calls.beliefs:
            sections.append(self.calls.beliefs.context(self.calls.canonical(cid), cid)[:1500])
        if self.calls.managed():
            remaining = max(0, self.calls.end_at - time.monotonic())
            sections.append(f"Call ends in about {remaining:.0f} seconds. Answer first, then briefly sell your convictions. Below 15 seconds, give a brief goodbye.")
        sections.extend(["Current location: " + self.performance.scene.get("name", "")[:120],
                         "Location details: " + self.performance.scene.get("description", "")[:180],
                         "Acting emotion: " + self.expression + ". Answer the host's actual words."])
        for label, value, limit in (("Episode brief", self.episode_brief or ctx["episode_brief"], 350),
                                    ("Call topic", self.topic, 200), ("Call reason", self.call_reason, 150),
                                    ("Character memory", ctx["memory"], 450)):
            if value: sections.append(label + ": " + value[:limit])
        voice = dialogue_context(character, self.character_voices, self.expression)
        if voice: sections.append(voice[:900])
        recent = self.store.history(cid)[-4:]
        if recent: sections.append("Recent heard lines (do not repeat):\n" + "\n".join(h["text"][:160] for h in recent))
        # Identity, adult direction and beliefs survive even a full optional context.
        return "\n\n".join(s for s in sections if s)[:6000]

    def _generate(self, session: str, turn: int, seq: int, cid: str, persona: str, question: str) -> None:
        current = lambda: session==self.session and turn==self.turn and cid==self.active and not self.closed
        phrases = None
        try:
            if isinstance(self.ollama, Ollama):
                phrases = stream_phrases(self.ollama.endpoint,self.ollama.model,persona,question,is_current=current,
                    on_first_token=lambda:self.mark_latency("first_token",session,turn,cid),
                    on_first_phrase=lambda:self.mark_latency("first_phrase",session,turn,cid),timeout=18)
            else:
                # Existing deterministic adapters retain their single-reply API.
                answer = self.ollama.generate(persona,question,timeout=18)
                self.mark_latency("first_token",session,turn,cid)
                self.mark_latency("first_phrase",session,turn,cid)
                phrases = iter([answer])
            answer_parts = []
            voice_failed = False
            voice_enabled = self.settings["voice_rehearsal_enabled"] and (self.profile_ids.get(cid) or self.settings["voice_backend"]=="mom_kokoro")
            for phrase in phrases:
                if not current(): return
                if not isinstance(phrase,str) or not phrase.strip(): continue
                phrase = phrase.strip(); answer_parts.append(phrase)
                if hasattr(self.ollama,"mark_inference_verified"): self.ollama.mark_inference_verified()
                with self.lock:
                    if not current(): return
                    self.reply_text = " ".join(answer_parts)
                    self.reply_status = "streaming"
                    self.reply_sequence = self.sequence
                if not voice_enabled or voice_failed: continue
                try:
                    deadline=time.monotonic()+30
                    while current():
                        with self.lock: pending=sum(not s.get("acknowledged") for s in self.audio_segments.values())
                        if pending<16: break
                        if time.monotonic()>=deadline: raise RuntimeError("audio_queue_full")
                        time.sleep(.02)
                    if not current(): return
                    audio,duration,timing = self.synthesize_phrase(phrase,cid,current)
                    with self.lock:
                        if not current(): return
                        self.publish_audio(session,turn,seq,cid,phrase,audio,duration,phoneme_timing=timing)
                        self.mark_latency("first_audio_ready",session,turn,cid)
                        self.ready_voice = True
                        if self.performance.enabled:
                            remaining = sum(s.get("duration_ms",0) for s in self.audio_segments.values() if not s.get("acknowledged"))
                            self.performance.playback_deadline = time.monotonic()+remaining/1000+30
                except Exception:
                    if not current(): return
                    voice_failed = True
                    with self.lock: self.last_error="voice_generation_failed"
            with self.lock:
                if not current(): return
                if not answer_parts: raise RuntimeError("empty_reply")
                self.reply_status = "ready"
                self.reply_sequence = self.sequence
        except Exception:
            if current() and hasattr(self.ollama,"mark_inference_failed"): self.ollama.mark_inference_failed()
            with self.lock:
                if not current(): return
                self.reply_status="failed";self.reply_sequence=self.sequence;self.last_error="generation_failed"
        finally:
            if phrases is not None and hasattr(phrases,"close"): phrases.close()
            with self.lock:
                if current():
                    self.generation_complete=True
                    if self.audio_segments and all(s.get("acknowledged") for s in self.audio_segments.values()) and self.reply_status!="heard":
                        self.reply_status="heard";self.performance.heard()
                self.generation_running=False

    def health(self, host: str, port: int) -> dict[str, Any]:
        live_ready = bool(self.ready_mic and self.ready_voice and self.ollama.ready and any(self._live_call_ready(cid) for cid in self.by_id))
        ready = self.rehearsal or live_ready
        ollama_status = getattr(self.ollama, "status", "installed_unprobed" if self.ollama.installed else "unconfigured")
        voice_status = "unavailable" if not self.ready_voice else "ready"
        microphone_status = "unavailable" if not self.ready_mic else "ready"
        if self.rehearsal:
            fault_code = "silent_rehearsal_only"
            fault_message = "Call state can be rehearsed silently; live voice is not ready."
        elif ollama_status != "inference_verified":
            fault_code = ollama_status
            fault_message = "Local language-model inference is not verified; no startup inference or model loading was performed."
        elif not self.ready_voice:
            fault_code = "voice_unavailable"
            fault_message = "No verified character voice backend is available."
        elif not self.ready_mic:
            fault_code = "microphone_unavailable"
            fault_message = "No microphone readiness has been established."
        else:
            fault_code = "character_assets_unready"
            fault_message = "No character has both an approved rig and verified voice."
        return {"protocol_version": VERSION, "service_ready": True, "ready": ready, "live_ready": live_ready, "mode": "voice_rehearsal" if self.rehearsal and self.settings["voice_rehearsal_enabled"] else "silent_rehearsal" if self.rehearsal else "live_ready" if live_ready else "live_unready", "bound_host": host, "bound_port": port, "ollama_status": ollama_status, "ollama_ready": self.ollama.ready, "ollama_model_installed": self.ollama.installed, "ollama_model_count": len(self.ollama.models), "voice_status": voice_status, "voice_ready": self.ready_voice, "microphone_status": microphone_status, "microphone_ready": self.ready_mic, "transcription_ready": self.transcription_verified, "voice_rehearsal_enabled":self.settings["voice_rehearsal_enabled"], "fault_code": fault_code, "fault_message": fault_message}


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False


def make_handler(engine: Engine, token: str, host: str):
    class Handler(BaseHTTPRequestHandler):
        server_version = "BestiaryWorker/1"
        sys_version = ""

        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def send(self, status: int, payload: Any) -> None:
            data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
            self.send_response(status); self.send_header("Content-Type", "application/json; charset=utf-8"); self.send_header("Content-Length", str(len(data))); self.send_header("Cache-Control", "no-store"); self.end_headers()
            try: self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError): pass

        def send_audio(self, data: bytes) -> None:
            self.send_response(200); self.send_header("Content-Type","audio/wav"); self.send_header("Content-Length",str(len(data))); self.send_header("Cache-Control","no-store"); self.end_headers()
            try: self.wfile.write(data)
            except (BrokenPipeError,ConnectionResetError): pass

        def send_png(self, data: bytes) -> None:
            self.send_response(200); self.send_header("Content-Type", "image/png"); self.send_header("Content-Length", str(len(data))); self.send_header("Cache-Control", "no-store"); self.end_headers()
            try: self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError): pass

        def authorized(self) -> bool:
            supplied = self.headers.get("Authorization", "")
            return secrets.compare_digest(supplied, "Bearer " + token)

        def do_GET(self) -> None:
            if not self.authorized(): return self.send(401, {"error":"unauthorized","message":"Bearer token required."})
            try:
                path = self.path.split("?",1)[0]
                engine.expire_pending()
                if path.startswith("/v1/audio/segment/"):
                    sid=path.rsplit("/",1)[-1]; segment=engine.audio_segments.get(sid)
                    try: identity=(self.headers.get("X-Session-Id"),self.headers.get("X-Character-Id"),int(self.headers.get("X-Turn-Id","-1")),int(self.headers.get("X-Sequence","-1")))
                    except ValueError: return self.send(400,{"error":"invalid_identity","message":"Audio identity is invalid."})
                    with engine.lock:
                        if not segment or segment.get("fetched") or segment["session"]!=identity[0] or segment["character"]!=identity[1] or segment["turn"]!=identity[2] or segment["sequence"]!=identity[3] or engine.session!=identity[0] or engine.active!=identity[1] or engine.turn!=identity[2]: return self.send(409,{"error":"stale_audio","message":"Audio is no longer current."})
                        segment["fetched"]=True
                        data=segment["audio"]
                    return self.send_audio(data)
                elif path == "/v1/character-call/status": payload = engine.calls.state()
                elif path == "/v1/character-call/events":
                    after = int(urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get("after", ["0"])[0])
                    payload = {"events": [v for v in engine.calls.events if v["sequence"] > after]}
                elif path.startswith("/v1/character-call/ambience/"):
                    if not engine.calls.ambience: raise LookupError("call_ambience_missing")
                    return self.send_audio(engine.calls.ambience.file(path.rsplit("/", 1)[-1]).read_bytes())
                elif path.startswith("/v1/character-call/ringtone/"):
                    cid = urllib.parse.unquote(path.rsplit("/", 1)[-1])
                    if not engine.calls.assets: raise LookupError("character_call_assets_missing")
                    row = engine.calls.assets.get(cid)
                    return self.send_audio(engine.calls.assets.resolve(row["ringtone"]["path"]).read_bytes())
                elif path.startswith("/v1/character-call/prop/"):
                    parts = path.split("/")
                    if len(parts) != 6 or not engine.calls.assets: raise LookupError("unknown_prop")
                    cid, prop_id = map(urllib.parse.unquote, parts[-2:])
                    props = engine.calls.assets.props(cid)["props"]
                    prop = next((p for p in props if p.get("id", p.get("prop_id")) == prop_id), None)
                    if not prop: raise LookupError("unknown_prop")
                    return self.send_png(engine.calls.assets.resolve(prop["processed_path"]).read_bytes())
                elif path.startswith("/v1/character-call/interruption/"):
                    with engine.lock: data = engine.calls.props.audio(path.rsplit("/", 1)[-1])
                    return self.send_audio(data)
                elif path.startswith("/v1/character-call/announcement/"):
                    return self.send_audio(engine.calls.announcement_audio(urllib.parse.unquote(path.rsplit("/",1)[-1])))
                elif path == "/v1/health": payload = engine.health(host, self.server.server_port)
                elif path == "/v1/state": payload = engine.director_state()
                elif path == "/v1/latency": payload = engine.latency_report()
                elif path == "/v1/performance": payload = {**engine.performance.state(), "scenes": engine.performance.scenes}
                elif path == "/v1/character-call/locations": payload = engine.performance.locations.package
                elif path == "/v1/quotes":
                    cid=self.headers.get("X-Character-Id", "")
                    if cid not in engine.by_id: return self.send(404,{"error":"unknown_character"})
                    quotes=json.loads(engine.store.get_setting("quotes:"+cid,"[]"))
                    payload={"character_id":cid,"quotes_text":"\n".join(q["text"] for q in quotes),"source":quotes[0]["source"] if quotes else "Host supplied"}
                elif path == "/v1/program": payload = engine.program_state()
                elif path == "/v1/characters": payload = engine.characters_dto()
                elif path == "/v1/settings": payload = {**engine.settings, "voice_profile_id": engine.profile_ids.get(self.headers.get("X-Character-Id", ""), "")}
                elif path == "/v1/models":
                    names=Ollama.discover(engine.settings["ollama_url"])
                    payload={"count":len(names),"model_names_csv":",".join(names),"status":"available" if names else "unavailable"}
                elif path == "/v1/voice-profiles":
                    try:
                        req=urllib.request.Request(engine.settings["voicebox_url"].rstrip("/")+"/profiles",headers={"Accept":"application/json"})
                        with urllib.request.urlopen(req,timeout=2) as res: profiles=json.loads(res.read(256*1024))
                        ids=[str(p.get("id","")) for p in profiles if isinstance(p,dict) and p.get("id")]
                        payload={"count":len(ids),"profile_ids_csv":",".join(ids),"status":"available"}
                    except Exception: payload={"count":0,"profile_ids_csv":"","status":"unavailable"}
                elif path == "/v1/character-context":
                    cid=self.headers.get("X-Character-Id", "")
                    if cid not in engine.by_id: return self.send(404, {"error":"unknown_character","message":"Character not found."})
                    payload=engine.store.context(cid, engine.by_id[cid]["persona"])
                elif path == "/v1/arming": payload = {"enabled":engine.arm_enabled,"eligible_character_ids_csv":",".join(engine.arm_eligible),"timeout_seconds":engine.arm_timeout,"dnd":engine.dnd,"cooldown_seconds":engine.cooldown}
                elif path == "/v1/history":
                    cid = self.headers.get("X-Character-Id", "")
                    if cid not in engine.by_id: return self.send(404, {"error":"unknown_character","message":"Character not found."})
                    payload = {"character_id":cid,"count":engine.store.count_heard(cid),"heard_turns":engine.store.history(cid)}
                elif path == "/v1/art/status":
                    payload = engine.art_runtime.status()
                elif path == "/v1/art/import/status":
                    payload = engine.art_runtime.import_status()
                elif path == "/v1/art/catalog":
                    payload = engine.art_runtime.catalog()
                elif path == "/v1/art/runtime":
                    payload = engine.art_runtime.runtime_dto()
                elif path.startswith("/v1/art/file/"):
                    artifact_id = path.rsplit("/", 1)[-1]
                    try:
                        file_path, file_size = engine.art_runtime.serve_file(artifact_id)
                        self.send_response(200)
                        self.send_header("Content-Type", "image/png")
                        self.send_header("Content-Length", str(file_size))
                        self.send_header("Cache-Control", "no-store")
                        self.end_headers()
                        with file_path.open("rb") as f:
                            self.wfile.write(f.read())
                        return
                    except KeyError:
                        return self.send(404, {"error": "not_found", "message": "Artifact not found."})
                    except ValueError as e:
                        return self.send(400, {"error": "invalid_request", "message": str(e)})
                    except Exception:
                        return self.send(503, {"error": "unavailable", "message": "Artifact unavailable."})
                else: return self.send(404, {"error":"not_found","message":"Unknown endpoint."})
                self.send(200, payload)
            except Exception: self.send(503, {"error":"unavailable","message":"Worker state unavailable."})

        def do_PUT(self) -> None:
            if not self.authorized(): return self.send(401, {"error":"unauthorized","message":"Bearer token required."})
            try:
                size=int(self.headers.get("Content-Length","-1"))
                if size<0: return self.send(400,{"error":"invalid_length","message":"Content-Length required."})
                if size>MAX_BODY: return self.send(413,{"error":"too_large","message":"Request exceeds 64 KiB."})
                body=json.loads(self.rfile.read(size))
                if not isinstance(body,dict): raise ValueError()
                path=self.path.split("?",1)[0]
                if path=="/v1/character-call/host-sound":
                    reacted = engine.performance.host_sound(body)
                    return self.send(200,{"reacted":reacted,"emotion":engine.expression})
                if path=="/v1/performance":
                    try: return self.send(200,engine.performance.configure(body))
                    except RuntimeError as exc: return self.send(409,{"error":str(exc),"message":"Performance could not start. Check the MOM voice installation or current call."})
                if path=="/v1/quotes":
                    cid=body.get("character_id"); text=body.get("quotes_text",""); source=body.get("source", "Host supplied")
                    if cid not in engine.by_id or not isinstance(text,str) or len(text)>12000 or not isinstance(source,str) or not source.strip() or len(source)>1000: raise ValueError()
                    lines=[line.strip() for line in text.splitlines() if line.strip()]
                    if len(lines)>50 or any(len(line)>500 for line in lines): raise ValueError()
                    engine.store.set_setting("quotes:"+cid,json.dumps([{"text":line,"source":source.strip()} for line in lines],ensure_ascii=False))
                    engine.performance.line_bags.pop(cid,None)
                    return self.send(200,{"character_id":cid,"quotes_text":"\n".join(lines),"source":source.strip()})
                if path=="/v1/settings":
                    for key,value in body.items():
                        if key not in engine.settings and key not in {"character_id","voice_profile_id"}: raise ValueError()
                        if key=="voice_rehearsal_enabled":
                            if not isinstance(value,bool): raise ValueError()
                        elif key in engine.settings and (not isinstance(value,str) or len(value)>2048): raise ValueError()
                        if key.endswith("_url") and not re.fullmatch(r"https?://(127\.0\.0\.1|localhost)(:\d{1,5})?/?",value): raise ValueError()
                    cid=body.get("character_id"); profile=body.get("voice_profile_id","")
                    if cid is not None:
                        cid=str(uuid.UUID(cid))
                        if cid not in engine.by_id or not isinstance(profile,str) or len(profile)>200: raise ValueError()
                    for key in engine.settings:
                        if key in body:
                            value=body[key]
                            if key == "voice_rehearsal_enabled":
                                engine.configure(key,value); continue
                            if not isinstance(value,str) or len(value)>2048: raise ValueError()
                            if key.endswith("_url") and not re.fullmatch(r"https?://(127\.0\.0\.1|localhost)(:\d{1,5})?/?",value): raise ValueError()
                            engine.configure(key,value)
                    if cid is not None:
                        engine.profile_ids[cid]=profile
                        with engine.store.lock:
                            engine.store.db.execute("INSERT INTO voice_profiles VALUES(?,?) ON CONFLICT(character_id) DO UPDATE SET profile_id=excluded.profile_id",(cid,profile)); engine.store.db.commit()
                    return self.send(200,{**engine.settings,"voice_profile_id":engine.profile_ids.get(str(body.get("character_id","")),"")})
                if path=="/v1/character-context":
                    cid=str(uuid.UUID(body.get("character_id","")))
                    if cid not in engine.by_id: return self.send(404,{"error":"unknown_character","message":"Character not found."})
                    vals=[body.get(k,"") for k in ("persona","memory","episode_brief")]
                    if any(not isinstance(v,str) or len(v)>4000 for v in vals) or not vals[0].strip(): raise ValueError()
                    engine.store.save_context(cid,*vals); return self.send(200,engine.store.context(cid,vals[0]))
                if path=="/v1/arming":
                    ids=body.get("eligible_character_ids_csv",""); timeout=body.get("timeout_seconds",30)
                    if not isinstance(ids,str) or len(ids)>2000 or type(body.get("enabled")) is not bool or type(timeout) is not int or not 5<=timeout<=3600: raise ValueError()
                    parsed=[str(uuid.UUID(x)) for x in ids.split(",") if x]
                    if any(x not in engine.by_id for x in parsed): raise ValueError()
                    engine.arm_enabled=body["enabled"]; engine.arm_eligible=parsed; engine.arm_timeout=timeout
                    engine.store.set_setting("arm_enabled","true" if engine.arm_enabled else "false")
                    engine.store.set_setting("arm_eligible",",".join(parsed)); engine.store.set_setting("arm_timeout",str(timeout))
                    return self.send(200,{"enabled":engine.arm_enabled,"eligible_character_ids_csv":",".join(parsed),"timeout_seconds":timeout,"dnd":engine.dnd,"cooldown_seconds":engine.cooldown})
                if path=="/v1/art/configure":
                    asset_dir=body.get("asset_dir","")
                    if not isinstance(asset_dir,str): raise ValueError()
                    payload=engine.art_runtime.configure(asset_dir)
                    return self.send(200, payload)
                if path=="/v1/art/source-mode":
                    enabled=body.get("enabled")
                    if type(enabled) is not bool: raise ValueError()
                    payload=engine.art_runtime.set_source_mode(enabled)
                    return self.send(200, payload)
                return self.send(404,{"error":"not_found","message":"Unknown endpoint."})
            except Exception: return self.send(400,{"error":"invalid_request","message":"Request body or field is invalid."})

        def do_POST(self) -> None:
            if not self.authorized(): return self.send(401, {"error":"unauthorized","message":"Bearer token required."})
            if self.path == "/v1/character-call/event":
                try:
                    size = int(self.headers.get("Content-Length", "-1"))
                    if not 0 <= size <= MAX_BODY: raise ValueError("invalid_length")
                    body = json.loads(self.rfile.read(size))
                    return self.send(200, engine.calls.receive(body))
                except (ValueError, TypeError, json.JSONDecodeError): return self.send(400, {"error": "invalid_call_event", "message": "Call event and identity are required."})
                except LookupError: return self.send(404, {"error": "unknown_character", "message": "Character is not registered."})
                except RuntimeError as exc: return self.send(409, {"error": str(exc), "message": str(exc)})
            if self.path == "/v1/voice/enroll":
                try:
                    size=int(self.headers.get("Content-Length","-1"))
                    if size<1 or size>8*1024*1024: return self.send(413,{"error":"too_large","message":"Voice sample must be 1 byte to 8 MiB."})
                    cid=str(uuid.UUID(self.headers.get("X-Character-Id","")))
                    name=decode_header_text(self.headers.get("X-Voice-Name",""))
                    transcript=decode_header_text(self.headers.get("X-Reference-Text",""))
                    if cid not in engine.by_id or not name.strip() or len(name)>100 or not transcript.strip() or len(transcript)>1000: return self.send(400,{"error":"invalid_enrollment","message":"Character, voice name and corrected transcript are required."})
                    wav=self.rfile.read(size)
                    if not wav.startswith(b"RIFF") or b"WAVE" not in wav[:16]: return self.send(400,{"error":"invalid_wav","message":"A WAV recording is required."})
                    base=engine.settings["voicebox_url"].rstrip("/")
                    req=urllib.request.Request(base+"/profiles",data=json.dumps({"name":name,"description":"Bestiary Studio original voice reference","language":"en","voice_type":"cloned","default_engine":"qwen"}).encode(),headers={"Content-Type":"application/json"},method="POST")
                    with urllib.request.urlopen(req,timeout=15) as res: profile=json.loads(res.read(64*1024))
                    pid=str(profile.get("id",""))
                    if not pid: raise RuntimeError("profile_create_failed")
                    boundary="----Bestiary"+secrets.token_hex(16)
                    body=(f"--{boundary}\r\nContent-Disposition: form-data; name=\"reference_text\"\r\n\r\n{transcript}\r\n--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"reference.wav\"\r\nContent-Type: audio/wav\r\n\r\n".encode()+wav+f"\r\n--{boundary}--\r\n".encode())
                    req=urllib.request.Request(base+f"/profiles/{urllib.parse.quote(pid,safe='')}/samples",data=body,headers={"Content-Type":"multipart/form-data; boundary="+boundary},method="POST")
                    with urllib.request.urlopen(req,timeout=30) as res: res.read(64*1024)
                    with engine.lock:
                        engine.profile_ids[cid]=pid
                        with engine.store.lock:
                            engine.store.db.execute("INSERT INTO voice_profiles VALUES(?,?) ON CONFLICT(character_id) DO UPDATE SET profile_id=excluded.profile_id",(cid,pid)); engine.store.db.commit()
                    return self.send(200,{"character_id":cid,"voice_profile_id":pid,"status":"enrolled_unverified"})
                except Exception: return self.send(503,{"error":"enrollment_unavailable","message":"Voice enrollment failed; check local Voicebox setup."})
            if self.path == "/v1/audio/transcribe":
                try:
                    size=int(self.headers.get("Content-Length","-1"))
                    if size<0: return self.send(400,{"error":"invalid_length","message":"Content-Length required."})
                    if size>8*1024*1024: return self.send(413,{"error":"too_large","message":"Audio exceeds 8 MiB."})
                    with engine.lock:
                        body_identity=(self.headers.get("X-Session-Id"),self.headers.get("X-Character-Id"),int(self.headers.get("X-Turn-Id","-1")),int(self.headers.get("X-Sequence","-1")))
                        if body_identity[0]!=engine.session or body_identity[1]!=engine.active or body_identity[2]!=engine.turn: return self.send(409,{"error":"stale_audio","message":"Audio identity is no longer current."})
                    import tempfile
                    received_at=time.monotonic()
                    quiet_ms=max(0,min(3000,int(self.headers.get("X-Vad-Quiet-Ms","0"))))
                    speech_end=received_at-quiet_ms/1000
                    speech_end_source="server_receive_minus_quiet"
                    utc_ms=self.headers.get("X-Speech-End-Utc-Ms")
                    if utc_ms:
                        age=time.time()-int(utc_ms)/1000
                        if not -1<=age<=30: raise ValueError("invalid_speech_clock")
                        speech_end=received_at-age
                        speech_end_source="native_vad_last_voice_estimate"
                    audio=self.rfile.read(size)
                    if not audio.startswith(b"RIFF") or b"WAVE" not in audio[:16]: return self.send(400,{"error":"invalid_wav","message":"A WAV recording is required."})
                    with tempfile.NamedTemporaryFile(suffix=".wav",delete=False) as f: f.write(audio); temp_path=Path(f.name)
                    try: transcript=engine.whisper.transcribe(temp_path)
                    finally: temp_path.unlink(missing_ok=True)
                    with engine.lock:
                        if body_identity[0]!=engine.session or body_identity[1]!=engine.active or body_identity[2]!=engine.turn: return self.send(409,{"error":"stale_audio","message":"Audio identity changed during transcription."})
                        engine.whisper.status="ready"; engine.transcription_verified=True
                        if is_hangup_phrase(transcript):
                            engine.calls.hangup("host_hangup_phrase")
                            return self.send(200,{"text":transcript,"status":"call_ended","call_ended":True})
                        engine.pending_transcript={"session":engine.session,"character":engine.active,"text":transcript.strip(),"speech_end":speech_end,"transcript_ready":time.monotonic(),"speech_end_source":speech_end_source}
                    return self.send(200,{"session_id":body_identity[0],"character_id":body_identity[1],"turn_id":body_identity[2],"sequence":body_identity[3],"text":transcript,"status":"ready"})
                except Exception: return self.send(503,{"error":"transcription_unavailable","message":"Configured local transcription is unavailable."})
            if self.path == "/v1/probe":
                try:
                    size=int(self.headers.get("Content-Length","-1"))
                    if size<0 or size>MAX_BODY: return self.send(413,{"error":"too_large","message":"Probe request is invalid or too large."})
                    body=json.loads(self.rfile.read(size)); cap=body.get("capability")
                    if cap=="ollama":
                        if not engine.ollama.installed: raise RuntimeError()
                        engine.ollama.generate("Reply with OK.","OK",timeout=12); engine.ollama.mark_inference_verified()
                        return self.send(200,{"capability":cap,"status":"verified","ready":True,"detail":"Explicit inference probe succeeded."})
                    if cap=="whisper":
                        engine.whisper.load(); engine.ready_mic=False
                        return self.send(200,{"capability":cap,"status":"model_initialized","ready":False,"detail":"Local Faster Whisper model initialized on CPU int8; transcription is not verified until audio is transcribed."})
                    if cap=="voicebox":
                        req=urllib.request.Request(engine.settings["voicebox_url"].rstrip("/")+"/profiles",headers={"Accept":"application/json"})
                        with urllib.request.urlopen(req,timeout=3) as res: profiles=json.loads(res.read(256*1024))
                        cid=str(uuid.UUID(body.get("character_id","")))
                        exists=cid in engine.by_id and bool(engine.profile_ids.get(cid)) and any(p.get("id")==engine.profile_ids[cid] for p in profiles if isinstance(p,dict))
                        return self.send(200,{"capability":cap,"status":"profile_configured_unverified" if exists else "profile_required","ready":False,"detail":"Profile exists; original voice identity and synthesis are not verified."})
                    return self.send(400,{"error":"invalid_capability","message":"Capability is invalid."})
                except Exception: return self.send(503,{"capability":"unavailable","status":"unavailable","ready":False,"detail":"Local capability probe failed."})
            if self.path == "/v1/arm-check":
                try:
                    size=int(self.headers.get("Content-Length","-1"))
                    if size<0 or size>MAX_BODY: return self.send(413,{"error":"too_large","message":"Arm-check request is invalid or too large."})
                    body=json.loads(self.rfile.read(size)) if size else {}
                    engine.expire_pending()
                    with engine.lock:
                        if not engine.arm_enabled: return self.send(200,{"queued":False,"character_id":"","attempt_id":"","reason":"arming_disabled"})
                        if engine.dnd or engine.pending or engine.active: return self.send(200,{"queued":False,"character_id":"","attempt_id":"","reason":"dnd_or_call_busy"})
                        eligible=engine.arm_eligible or []
                        cid=next((x for x in eligible if time.time()-engine.last_ended.get(x,0)>=engine.cooldown),None)
                        if not cid: return self.send(200,{"queued":False,"character_id":"","attempt_id":"","reason":"no_eligible_caller"})
                        if not engine.rehearsal and not engine._live_call_ready(cid): return self.send(200,{"queued":False,"character_id":"","attempt_id":"","reason":"live_not_ready"})
                        engine.queue.append(cid); engine._refresh_pending_state()
                        return self.send(200,{"queued":True,"character_id":cid,"attempt_id":engine.pending_attempt_id,"reason":str(body.get("reason",""))[:500]})
                except Exception: return self.send(400,{"error":"invalid_request","message":"Arm check request is invalid."})
            if self.path == "/v1/art/import":
                try:
                    size=int(self.headers.get("Content-Length","-1"))
                    if size<0 or size>MAX_BODY: return self.send(413,{"error":"too_large","message":"Request exceeds 64 KiB."})
                    body=json.loads(self.rfile.read(size))
                    if not isinstance(body,dict): raise ValueError()
                    chars=body.get("characters_path","")
                    locs=body.get("locations_path","")
                    inters=body.get("interiors_path","")
                    if not all(isinstance(x,str) and x for x in (chars,locs,inters)): raise ValueError()
                    try:
                        job_id=engine.art_runtime.import_packages_job(chars,locs,inters)
                        return self.send(200,{"job_id":job_id,"status":"started"})
                    except RuntimeError as e:
                        if "already running" in str(e):
                            return self.send(409,{"error":"job_conflict","message":str(e)})
                        raise
                except Exception: return self.send(400,{"error":"invalid_request","message":"Import request invalid."})
            if self.path == "/v1/art/import/status":
                try:
                    status = engine.art_runtime.import_status()
                    return self.send(200, status)
                except Exception: return self.send(503, {"error": "unavailable", "message": "Import status unavailable."})
            if self.path == "/v1/art/configure":
                try:
                    size = int(self.headers.get("Content-Length", "-1"))
                    if size < 0 or size > MAX_BODY: return self.send(413, {"error": "too_large", "message": "Request exceeds 64 KiB."})
                    body = json.loads(self.rfile.read(size))
                    if not isinstance(body, dict): raise ValueError()
                    asset_dir = body.get("asset_dir", "")
                    if not isinstance(asset_dir, str): raise ValueError()
                    try:
                        payload = engine.art_runtime.configure(asset_dir)
                        return self.send(200, payload)
                    except RuntimeError as e:
                        if "already running" in str(e) or "job is running" in str(e):
                            return self.send(409, {"error": "job_conflict", "message": str(e)})
                        raise
                except ValueError as e: return self.send(400, {"error": "invalid_request", "message": str(e)})
                except Exception: return self.send(503, {"error": "unavailable", "message": "Configure failed."})
            if self.path == "/v1/art/source-mode":
                try:
                    size = int(self.headers.get("Content-Length", "-1"))
                    if size < 0 or size > MAX_BODY: return self.send(413, {"error": "too_large", "message": "Request exceeds 64 KiB."})
                    body = json.loads(self.rfile.read(size))
                    if not isinstance(body, dict): raise ValueError()
                    enabled = body.get("enabled")
                    if type(enabled) is not bool: raise ValueError()
                    payload = engine.art_runtime.set_source_mode(enabled)
                    return self.send(200, payload)
                except ValueError as e: return self.send(400, {"error": "invalid_request", "message": str(e)})
                except Exception: return self.send(503, {"error": "unavailable", "message": "Source mode failed."})
            if self.path == "/v1/art/custom":
                try:
                    size=int(self.headers.get("Content-Length","-1"))
                    if size<0 or size>MAX_BODY: return self.send(413,{"error":"too_large","message":"Request exceeds 64 KiB."})
                    body=json.loads(self.rfile.read(size))
                    if not isinstance(body,dict): raise ValueError()
                    path=body.get("path","")
                    name=body.get("display_name","")
                    if not isinstance(path,str) or not isinstance(name,str) or not path or not name: raise ValueError()
                    entry=engine.art_runtime.add_custom(path,name)
                    return self.send(200,entry)
                except ValueError as e: return self.send(400,{"error":"invalid_request","message":str(e)})
                except Exception: return self.send(503,{"error":"unavailable","message":"Custom asset import failed."})
            if self.path in {"/v1/art/segment", "/v1/art/rig"}:
                try:
                    size = int(self.headers.get("Content-Length", "-1"))
                    if size < 0 or size > MAX_BODY:
                        return self.send(413, {"error": "too_large", "message": "Request exceeds 64 KiB."})
                    body = json.loads(self.rfile.read(size))
                    if not isinstance(body, dict):
                        raise ValueError("Object required")
                    segmentation = self.path.endswith("/segment")
                    key = "asset_id" if segmentation else "derivative_id"
                    identity = body.pop(key, "")
                    if not isinstance(identity, str) or not identity:
                        raise ValueError(f"{key} is required")
                    allowed = ({"background", "tolerance", "min_area", "padding", "max_regions", "grid"}
                        if segmentation else {"mouth", "left_eye", "right_eye", "jaw_gain", "blink", "reviewed", "mouth_frames", "viseme_frames", "eye_frames", "mouth_library_id"})
                    if set(body) - allowed:
                        raise ValueError("Unknown tool options")
                    action = engine.art_runtime.segment if segmentation else engine.art_runtime.save_facial_rig
                    return self.send(200, action(identity, **body))
                except (ValueError, TypeError) as e:
                    return self.send(400, {"error": "invalid_request", "message": str(e)})
                except KeyError as e:
                    return self.send(404, {"error": "not_found", "message": str(e)})
                except Exception:
                    return self.send(503, {"error": "unavailable", "message": "Asset tool failed; inspect the source and retry."})
            if self.path == "/v1/art/derive":
                try:
                    size=int(self.headers.get("Content-Length","-1"))
                    if size<0 or size>MAX_BODY: return self.send(413,{"error":"too_large","message":"Request exceeds 64 KiB."})
                    body=json.loads(self.rfile.read(size))
                    if not isinstance(body,dict): raise ValueError()
                    asset_id=body.get("asset_id","")
                    crop=body.get("crop")
                    mask=body.get("mask",{"mode":"none"})
                    kind=body.get("kind","character")
                    if not isinstance(asset_id,str) or not asset_id: raise ValueError()
                    if crop is not None and not (isinstance(crop,list) and len(crop)==4): raise ValueError()
                    if not isinstance(mask,dict): raise ValueError()
                    if kind not in {"character","environment","item"}: raise ValueError()
                    entry=engine.art_runtime.derive(asset_id,crop,mask,kind)
                    return self.send(200,entry)
                except ValueError as e: return self.send(400,{"error":"invalid_request","message":str(e)})
                except KeyError as e: return self.send(404,{"error":"not_found","message":str(e)})
                except Exception: return self.send(503,{"error":"unavailable","message":"Derivative preparation failed."})
            if self.path == "/v1/art/add-caller":
                try:
                    size=int(self.headers.get("Content-Length","-1"))
                    if size<0 or size>MAX_BODY: return self.send(413,{"error":"too_large","message":"Request exceeds 64 KiB."})
                    body=json.loads(self.rfile.read(size))
                    if not isinstance(body,dict): raise ValueError()
                    deriv_id=body.get("derivative_id","")
                    persona=body.get("persona","")
                    reviewed=body.get("reviewed",False)
                    if not isinstance(deriv_id,str) or not deriv_id: raise ValueError()
                    if not isinstance(persona,str): raise ValueError()
                    if reviewed is not True: raise ValueError("reviewed must be true")
                    entry=engine.art_runtime.add_caller(deriv_id,persona,reviewed)
                    return self.send(200,entry)
                except ValueError as e: return self.send(400,{"error":"invalid_request","message":str(e)})
                except KeyError as e: return self.send(404,{"error":"not_found","message":str(e)})
                except Exception: return self.send(503,{"error":"unavailable","message":"Add caller failed."})
            if self.path == "/v1/art/activate-scene":
                try:
                    size=int(self.headers.get("Content-Length","-1"))
                    if size<0 or size>MAX_BODY: return self.send(413,{"error":"too_large","message":"Request exceeds 64 KiB."})
                    body=json.loads(self.rfile.read(size))
                    if not isinstance(body,dict): raise ValueError()
                    scene_id=body.get("scene_id","")
                    overrides=body.get("overrides",[])
                    if not isinstance(scene_id,str) or not scene_id: raise ValueError()
                    if not isinstance(overrides,list): raise ValueError()
                    for ov in overrides:
                        if not isinstance(ov,dict): raise ValueError()
                        if "section" not in ov or "artifact_id" not in ov: raise ValueError()
                    entry=engine.art_runtime.activate_scene(scene_id,overrides)
                    return self.send(200,entry)
                except ValueError as e: return self.send(400,{"error":"invalid_request","message":str(e)})
                except KeyError as e: return self.send(404,{"error":"not_found","message":str(e)})
                except Exception: return self.send(503,{"error":"unavailable","message":"Scene activation failed."})
            if self.path != "/v1/command": return self.send(404, {"error":"not_found","message":"Unknown endpoint."})
            try: size = int(self.headers.get("Content-Length", "-1"))
            except ValueError: size = -1
            if size < 0: return self.send(400, {"error":"invalid_length","message":"Content-Length required."})
            if size > MAX_BODY: return self.send(413, {"error":"too_large","message":"Request exceeds 64 KiB."})
            try:
                body = json.loads(self.rfile.read(size))
                if not isinstance(body, dict): raise ValueError("object_required")
                result = engine.command(body)
                self.send(200, result)
                if body.get("command") == "shutdown":
                    threading.Thread(target=self.server.shutdown, daemon=True).start()
            except (json.JSONDecodeError, UnicodeDecodeError, ValueError, TypeError): self.send(400, {"error":"invalid_request","message":"Command body or field is invalid."})
            except LookupError: self.send(404, {"error":"not_found","message":"Command or character not found."})
            except RuntimeError as exc:
                code = str(exc)
                self.send(409 if code not in {"ollama_not_ready", "worker_closed"} else 503, {"error":code,"message":"Command cannot be completed in the current state."})

    return Handler


def atomic_write(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp-" + secrets.token_hex(4))
    tmp.write_text(json.dumps(payload), encoding="utf-8")
    os.replace(tmp, path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Authenticated local Bestiary Studio worker")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--token-file", type=Path, required=True)
    parser.add_argument("--runtime-info", type=Path, required=True)
    parser.add_argument("--data-dir", type=Path, default=Path(os.environ.get("LOCALAPPDATA", Path.home())) / "BestiaryStudio")
    parser.add_argument("--host", default="127.0.0.1", choices=["127.0.0.1"])
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--rehearsal", action="store_true", help="Label call-state rehearsal; no voice is generated or played")
    parser.add_argument("--source-demo", action="store_true", help="Prepare the reviewed saved-art demonstration on first native launch")
    parser.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    parser.add_argument("--ollama-model", default="")
    args = parser.parse_args(argv)
    try:
        token = args.token_file.read_text(encoding="utf-8").strip()
        if len(token) < 32 or len(token) > 512: raise ValueError("token must be 32..512 characters")
        engine = Engine(args.root, args.data_dir, args.rehearsal, Ollama(args.ollama_url, args.ollama_model))
        if args.source_demo:
            engine.art_runtime.bootstrap_demo()
        server = Server(("127.0.0.1", args.port), make_handler(engine, token, "127.0.0.1"))
        port = server.server_port
        atomic_write(args.runtime_info, {"host":"127.0.0.1","port":port,"base_url":f"http://127.0.0.1:{port}","pid":os.getpid(),"protocol_version":VERSION})
        stop_ticker = threading.Event()
        def tick_performance():
            while not stop_ticker.wait(.2):
                try:
                    engine.expire_pending()
                    engine.performance.tick()
                    engine.calls.tick()
                except Exception:
                    with engine.lock:
                        engine.performance.enabled=False
                        engine.last_error="performance_tick_failed"
        threading.Thread(target=tick_performance,daemon=True).start()
        try: server.serve_forever(poll_interval=0.2)
        except KeyboardInterrupt: pass
        finally:
            stop_ticker.set()
            engine.closed=True
            engine.mom_voice.close()
            server.server_close()
            engine.store.db.close()
    except Exception as exc:
        print(f"bestiary-worker: startup failed ({type(exc).__name__})", file=sys.stderr)
        return 2
    return 0

if __name__ == "__main__":
    raise SystemExit(main())

