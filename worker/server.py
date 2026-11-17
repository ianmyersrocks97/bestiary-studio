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
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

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

    def history(self, character_id: str) -> list[dict[str, Any]]:
        with self.lock:
            rows = self.db.execute("SELECT turn_id,sequence,text,heard_at FROM heard_turns WHERE character_id=? ORDER BY id DESC LIMIT 50", (character_id,)).fetchall()
        return [{"turn_id": r[0], "sequence": r[1], "text": r[2], "heard_at": r[3]} for r in reversed(rows)]

    def count_heard(self, character_id: str) -> int:
        with self.lock:
            return int(self.db.execute("SELECT COUNT(*) FROM heard_turns WHERE character_id=?", (character_id,)).fetchone()[0])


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

    def generate(self, persona: str, question: str, timeout: float = 18) -> str:
        # Preserve Ollama's existing residency setting. This worker never unloads
        # or swaps a model as a side effect of a conversation turn.
        payload = {"model": self.model, "stream": False, "messages": [{"role": "system", "content": persona + " Be concise and answer the user's actual question."}, {"role": "user", "content": question}], "options": {"num_predict": 240}}
        req = urllib.request.Request(self.endpoint + "/api/chat", data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=timeout) as res:
            doc = json.loads(res.read(256 * 1024))
        answer = doc.get("message", {}).get("content", "")
        if not isinstance(answer, str) or not answer.strip() or len(answer) > MAX_REPLY:
            raise RuntimeError("empty_or_oversized_reply")
        return answer.strip()


class Engine:
    def __init__(self, root: Path, data_dir: Path, rehearsal: bool, ollama: Ollama):
        self.root = root.resolve()
        self.characters = load_catalog(self.root)
        self.by_id = {c["character_id"]: c for c in self.characters}
        self.store = Store(data_dir / "bestiary.sqlite3", self.characters)
        self.rehearsal = rehearsal
        self.ollama = ollama
        self.lock = threading.RLock()
        self.queue: list[str] = []
        self.active: str | None = None
        self.pending: str | None = None
        self.pending_attempt_id = ""
        self.call_state = "idle"
        self.session = ""
        self.last_ended_session = ""
        self.last_ended_character = ""
        self.call_id = ""
        self.turn = 0
        self.sequence = 0
        self.motion = "stop"
        self.reduced = False
        self.dnd = False
        self.cooldown = 30
        self.last_ended: dict[str, float] = {}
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
        self.closed = False
        self.last_error = ""
        self.generation_running = False

    def _char(self, cid: str | None) -> dict[str, Any] | None:
        return self.by_id.get(cid) if cid else None

    def director_state(self) -> dict[str, Any]:
        with self.lock:
            c = self._char(self.active)
            p = self._char(self.pending)
            return {"protocol_version": VERSION, "mode": "director", "call_state": self.call_state, "active_character_id": self.active or "", "active_character_name": c["name"] if c else "", "pending_character_id": self.pending or "", "pending_character_name": p["name"] if p else "", "pending_attempt_id": self.pending_attempt_id, "queue_count": len(self.queue), "session_id": self.session, "call_id": self.call_id, "turn_id": self.turn, "sequence": self.sequence, "motion": self.motion, "reduced_motion": self.reduced, "dnd": self.dnd, "cooldown_seconds": self.cooldown, "last_error_code": self.last_error, "last_error_message": "" if not self.last_error else "Local operation failed; see Director diagnostics.", "rehearsal_mode": self.rehearsal, "heard_turn_count": self.store.count_heard(self.active) if self.active else 0, "reply_text": self.reply_text, "reply_status": self.reply_status, "reply_session_id": self.reply_session, "reply_turn_id": self.reply_turn, "reply_sequence": self.reply_sequence}

    def program_state(self) -> dict[str, Any]:
        c = self._char(self.active)
        return {"protocol_version": VERSION, "scene_id": "default-street", "call_state": self.call_state, "character_id": self.active or "", "character_name": c["name"] if c else "", "source_preview_path": c["source_preview_path"] if c else "", "motion": self.motion, "reduced_motion": self.reduced, "expression": self.expression, "gesture": self.gesture, "speech_text": self.program_text if self.program_playing else "", "speech_sequence": self.sequence if self.program_playing else 0, "session_id": self.session, "turn_id": self.turn, "sequence": self.sequence, "rehearsal_mode": self.rehearsal, "status_label": "SILENT REHEARSAL" if self.rehearsal else "VOICE NOT CONFIGURED"}

    def characters_dto(self) -> dict[str, Any]:
        items = []
        for c in self.characters:
            items.append({"character_id": c["character_id"], "name": c["name"], "aliases_csv": ", ".join(c["aliases"]), "source_sheet_id": c["source_sheet_id"], "roster_position": c["roster_position"] or 0, "source_preview_path": c["source_preview_path"], "asset_status": c["asset_status"], "voice_status": c["voice_status"], "call_ready": self._live_call_ready(c["character_id"])})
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
        self.pending = new_pending
        if self.active:
            self.call_state = "connected"
        elif self.rehearsal and self.pending:
            self.call_state = "ringing"
        else:
            self.call_state = "idle"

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
                self.active = target; self.queue = [x for x in self.queue if x != target]
                self._refresh_pending_state()
                self.session = str(uuid.uuid4()); self.call_id = str(uuid.uuid4()); self.turn = 0; self.sequence = 0
                self.call_state = "connected"; self.reply_status = "empty"; self.reply_text = ""
                self.store.db.execute("INSERT INTO calls(call_id,character_id,started_at) VALUES(?,?,?)", (self.call_id,target,time.time())); self.store.db.commit()
            elif cmd == "decline":
                target = cid or self.pending
                if not self.pending or body.get("attempt_id") != self.pending_attempt_id or target != self.pending: raise RuntimeError("stale_attempt")
                self.queue = [x for x in self.queue if x != target]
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
                call, ended = self._invalidate()
                if call:
                    with self.store.lock:
                        self.store.db.execute("UPDATE calls SET ended_at=? WHERE call_id=?", (time.time(), call)); self.store.db.commit()
                    self.last_ended[ended] = time.time()
            elif cmd == "shutdown":
                call, ended = self._invalidate()
                if call:
                    with self.store.lock:
                        self.store.db.execute("UPDATE calls SET ended_at=? WHERE call_id=?", (time.time(), call)); self.store.db.commit()
                    self.last_ended[ended] = time.time()
                if cmd == "shutdown": self.closed = True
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
            elif cmd == "set_cooldown":
                value = body.get("value")
                if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= 3600: raise ValueError("invalid_cooldown")
                self.cooldown = value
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
                if not self.ollama.installed: raise RuntimeError("ollama_model_not_installed")
                if self.generation_running: raise RuntimeError("generation_busy")
                self.turn += 1; self.sequence += 1
                session, turn, seq, char_id = self.session, self.turn, self.sequence, self.active
                self.reply_text = ""; self.reply_status = "generating"; self.reply_session = session; self.reply_turn = turn; self.reply_sequence = seq
                persona = self.by_id[char_id]["persona"]
                self.generation_running = True
                threading.Thread(target=self._generate, args=(session, turn, seq, char_id, persona, text.strip()), daemon=True).start()
            elif cmd == "interrupt":
                self._identity(body, require_turn=True)
                self.turn += 1; self.sequence += 1
                self.reply_text = ""; self.reply_status = "interrupted"; self.reply_turn = self.turn; self.reply_sequence = self.sequence
                self.program_text = ""; self.program_playing = False
            elif cmd == "acknowledge_playback":
                self._identity(body, require_turn=True)
                # No voice backend is implemented yet, so generated text can
                # never be claimed as heard by this worker.
                raise RuntimeError("playback_unavailable")
                tid, seq = body.get("turn_id"), body.get("sequence")
                if tid != self.turn or seq != self.sequence or self.reply_status != "ready" or self.reply_session != self.session or self.reply_turn != tid or self.reply_sequence != seq:
                    raise RuntimeError("stale_or_duplicate_ack")
                heard = body.get("heard_text")
                if not isinstance(heard, str) or heard != self.reply_text or not heard.strip() or len(heard) > MAX_REPLY:
                    raise ValueError("invalid_heard_text")
                if not self.store.heard(self.call_id, self.active, tid, seq, heard): raise RuntimeError("duplicate_ack")
                self.reply_status = "heard"
            else:
                raise LookupError("unknown_command")
            return {"state": self.director_state()}

    def _identity(self, body: dict[str, Any], require_turn: bool = False) -> None:
        if body.get("session_id") != self.session: raise RuntimeError("stale_session")
        if not self.active or self.call_state != "connected": raise RuntimeError("no_active_call")
        if "character_id" in body and str(uuid.UUID(body["character_id"])) != self.active: raise RuntimeError("stale_character")
        if require_turn and (body.get("turn_id") != self.turn or body.get("sequence") != self.sequence): raise RuntimeError("stale_turn")

    def _generate(self, session: str, turn: int, seq: int, cid: str, persona: str, question: str) -> None:
        try:
            answer = self.ollama.generate(persona, question)
            if hasattr(self.ollama, "mark_inference_verified"):
                self.ollama.mark_inference_verified()
            with self.lock:
                if session != self.session or turn != self.turn or cid != self.active: return
                self.reply_text = answer; self.reply_status = "ready"; self.reply_sequence = self.sequence
        except Exception as exc:
            if hasattr(self.ollama, "mark_inference_failed"):
                self.ollama.mark_inference_failed()
            with self.lock:
                if session != self.session or turn != self.turn or cid != self.active: return
                self.reply_text = ""; self.reply_status = "failed"; self.reply_sequence = self.sequence; self.last_error = "generation_failed"
        finally:
            with self.lock:
                self.generation_running = False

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
        return {"protocol_version": VERSION, "service_ready": True, "ready": ready, "live_ready": live_ready, "mode": "silent_rehearsal" if self.rehearsal else "live_ready" if live_ready else "live_unready", "bound_host": host, "bound_port": port, "ollama_status": ollama_status, "ollama_ready": self.ollama.ready, "ollama_model_installed": self.ollama.installed, "ollama_model_count": len(self.ollama.models), "voice_status": voice_status, "voice_ready": self.ready_voice, "microphone_status": microphone_status, "microphone_ready": self.ready_mic, "transcription_ready": False, "fault_code": fault_code, "fault_message": fault_message}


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

        def authorized(self) -> bool:
            supplied = self.headers.get("Authorization", "")
            return secrets.compare_digest(supplied, "Bearer " + token)

        def do_GET(self) -> None:
            if not self.authorized(): return self.send(401, {"error":"unauthorized","message":"Bearer token required."})
            try:
                path = self.path.split("?",1)[0]
                if path == "/v1/health": payload = engine.health(host, self.server.server_port)
                elif path == "/v1/state": payload = engine.director_state()
                elif path == "/v1/program": payload = engine.program_state()
                elif path == "/v1/characters": payload = engine.characters_dto()
                elif path == "/v1/history":
                    cid = self.headers.get("X-Character-Id", "")
                    if cid not in engine.by_id: return self.send(404, {"error":"unknown_character","message":"Character not found."})
                    payload = {"character_id":cid,"count":engine.store.count_heard(cid),"heard_turns":engine.store.history(cid)}
                else: return self.send(404, {"error":"not_found","message":"Unknown endpoint."})
                self.send(200, payload)
            except Exception: self.send(503, {"error":"unavailable","message":"Worker state unavailable."})

        def do_POST(self) -> None:
            if not self.authorized(): return self.send(401, {"error":"unauthorized","message":"Bearer token required."})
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
    parser.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    parser.add_argument("--ollama-model", default="")
    args = parser.parse_args(argv)
    try:
        token = args.token_file.read_text(encoding="utf-8").strip()
        if len(token) < 32 or len(token) > 512: raise ValueError("token must be 32..512 characters")
        engine = Engine(args.root, args.data_dir, args.rehearsal, Ollama(args.ollama_url, args.ollama_model))
        server = Server(("127.0.0.1", args.port), make_handler(engine, token, "127.0.0.1"))
        port = server.server_port
        atomic_write(args.runtime_info, {"host":"127.0.0.1","port":port,"base_url":f"http://127.0.0.1:{port}","pid":os.getpid(),"protocol_version":VERSION})
        try: server.serve_forever(poll_interval=0.2)
        except KeyboardInterrupt: pass
        finally: server.server_close(); engine.store.db.close()
    except Exception as exc:
        print(f"bestiary-worker: startup failed ({type(exc).__name__})", file=sys.stderr)
        return 2
    return 0

if __name__ == "__main__":
    raise SystemExit(main())

