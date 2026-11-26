"""Call presentation and playful accessories, using the existing engine and voice path.

No renderer, voice model, OBS scene, or character memory is owned by this module.
The Program player owns ringtone and speech playback; the worker owns identity.
"""
from __future__ import annotations

import copy
import json
import random
import re
import threading
import time
import uuid
from urllib.parse import quote
from collections import OrderedDict

from call_assets import CharacterCallAssets
from call_ambience import CallAmbience
from character_beliefs import CharacterBeliefs


CAMERA_MODES = {"widescreen", "full_face", "ambient_listening"}
CALL_EVENTS = {"character_call." + x for x in ("incoming", "answer", "reject", "active", "end", "error")}


def is_hangup_phrase(text):
    """A literal spoken escape command, evaluated before any dialogue model."""
    return bool(re.search(r"\bmom\s+hang\s+up\b", re.sub(r"[^\w\s]", " ", str(text)).casefold()))


class PropInterruptionManager:
    """A single priority aside; normal response segments and their cursor survive it."""

    def __init__(self, controller):
        self.controller = controller
        self.e = controller.e
        self.rng = controller.rng
        self.identity = ""
        self.current = None
        self.interruption = None
        self.next_at = 0.0
        self.visible_until = self.next_hand_at = 0.0
        self.last_remarks = {}
        self.serial = 0
        self.error = ""

    def reset(self):
        self.serial += 1
        self.identity = self.e.session
        self.current = None
        self.interruption = None
        self.next_at = time.monotonic() + 4
        self.visible_until = self.next_hand_at = 0.0
        self.error = ""

    def tick(self, force=False):
        e = self.e
        if self.identity != e.session:
            self.reset()
        if not e.active or not e.session or e.closed:
            return
        if self.interruption and self.interruption["status"] in {"generating", "ready", "playing"}:
            # A missing Program must not hold a pending interruption forever.
            if time.monotonic() - self.interruption["created"] > 120:
                self.interruption["status"] = "failed"
                self.error = "prop_playback_timeout"
            else:
                return
        if not force and time.monotonic() < self.next_at:
            now = time.monotonic()
            if self.current and self.visible_until and now >= self.visible_until:
                self.current = None
            return
        cid = self.controller.canonical(e.active)
        if (not self.controller.assets or cid not in self.controller.assets.characters or
                self.controller.assets.get(cid).get("character_id") != e.active):
            return
        manifest = self.controller.assets.props(cid)
        choices = manifest.get("props", [])
        if not choices:
            self.next_at = time.monotonic() + 30
            return
        eligible = [p for p in choices if p.get("id", p.get("prop_id")) != (self.current or {}).get("id")]
        prop = copy.deepcopy(self.rng.choice(eligible or choices))
        prop_id = prop.get("id", prop.get("prop_id"))
        if not prop_id or not prop.get("name"):
            raise ValueError("invalid_prop_identity")
        prop["id"] = prop_id
        # Pick an available source-art contact once. A visible prop never jumps
        # across the body while its aside or the interrupted sentence is playing.
        hands = prop.get("available_hands", ["left", "right"])
        prop["hand"] = self.rng.choice(hands) if hands else "body"
        prop["seed"] = self.rng.randrange(100000)
        prop["url"] = f"/v1/character-call/prop/{cid}/{prop_id}"
        remarks = prop.get("remarks", [])
        if not remarks or any(not isinstance(x, str) or not x.strip() or len(x) > 240 for x in remarks):
            raise ValueError("prop_remarks_required")
        recent = self.last_remarks.get((cid, prop_id), "")
        remark = self.rng.choice([x for x in remarks if x != recent] or remarks)
        self.last_remarks[(cid, prop_id)] = remark
        self.serial += 1
        serial, session, character = self.serial, e.session, e.active
        self.interruption = {"id": str(uuid.uuid4()), "text": remark, "prop_id": prop_id,
                             "status": "generating", "created": time.monotonic(), "duration_ms": 0,
                             "phoneme_timing": [], "session_id": session, "character_id": character}
        defaults = self.controller.defaults
        lo = float(defaults.get("prop_cooldown_min", 12))
        hi = max(lo, float(defaults.get("prop_cooldown_max", 28)))
        self.next_at = time.monotonic() + self.rng.uniform(max(2, lo), max(2, hi))
        # A visual change and its aside are published together after generation.
        if not e.settings["voice_rehearsal_enabled"]:
            self.current = prop
            self.visible_until = time.monotonic() + self.rng.uniform(3, 6)
            self.next_hand_at = time.monotonic() + self.rng.uniform(2, 4)
            self.interruption["status"] = "silent"
            self.error = "prop_voice_disabled"
            return
        current = lambda: serial == self.serial and session == e.session and character == e.active and not e.closed

        def generate():
            try:
                audio, duration, timing = e.synthesize_phrase(remark, character, current)
                with e.lock:
                    if not current():
                        return
                    e.sequence += 1
                    self.current = prop
                    self.visible_until = 0
                    self.next_hand_at = time.monotonic() + self.rng.uniform(3, 5)
                    self.interruption.update(status="ready", audio=audio, duration_ms=duration,
                                             phoneme_timing=timing or [], sequence=e.sequence, turn_id=e.turn)
                    self.interruption["url"] = "/v1/character-call/interruption/" + self.interruption["id"]
                    self.error = ""
            except Exception as exc:
                with e.lock:
                    if current():
                        self.interruption["status"] = "failed"
                        self.error = str(exc) if str(exc) == "character_voice_not_assigned" else "prop_voice_generation_failed"
                        self.controller.emit("character_call.error", reason=self.error)

        threading.Thread(target=generate, name="character-prop-aside", daemon=True).start()

    def state(self):
        aside = {k: copy.deepcopy(v) for k, v in (self.interruption or {}).items() if k not in {"audio", "created"}}
        return {"prop": copy.deepcopy(self.current), "prop_interruption": aside, "prop_error": self.error}

    def audio(self, interruption_id):
        aside = self.interruption or {}
        if aside.get("id") != interruption_id or aside.get("session_id") != self.e.session or aside.get("status") not in {"ready", "playing"}:
            raise RuntimeError("stale_prop_interruption")
        aside["fetched"] = True
        return aside["audio"]

    def playback(self, body, complete=False):
        aside = self.interruption or {}
        if (body.get("interruption_id") != aside.get("id") or body.get("session_id") != self.e.session
                or body.get("character_id") != self.e.active or aside.get("session_id") != self.e.session):
            raise RuntimeError("stale_prop_interruption")
        if aside.get("status") == "heard" and complete:
            return
        if not aside.get("fetched") or aside.get("status") not in {"ready", "playing"}:
            raise RuntimeError("prop_audio_not_fetched")
        if complete:
            if aside.get("status") != "playing":
                raise RuntimeError("prop_audio_not_playing")
            self.e.store.heard(self.e.call_id, self.e.active, aside["turn_id"], aside["sequence"], aside["text"])
            aside["status"] = "heard"
            aside.pop("audio", None)
            self.next_at = max(self.next_at, time.monotonic() + 4)
            defaults = self.controller.defaults
            lo = max(1, float(defaults.get("prop_visible_min", 3)))
            hi = max(lo, float(defaults.get("prop_visible_max", 6)))
            self.visible_until = time.monotonic() + self.rng.uniform(lo, hi)
        else:
            aside["status"] = "playing"


class CharacterCallController:
    def __init__(self, engine, rng=None):
        self.e = engine
        self.rng = rng or random.Random()
        self.assets = None
        self.asset_error = ""
        try:
            self.assets = CharacterCallAssets(engine.root, engine.art_runtime._get_asset_root())
        except FileNotFoundError:
            self.asset_error = "character_call_package_missing"
        except (ValueError, KeyError, TypeError) as exc:
            self.asset_error = "character_call_package_invalid"
        self.defaults = self.assets.package.get("defaults", {}) if self.assets else {}
        self.locations = engine.performance.locations
        self.camera_mode = engine.store.get_setting("call_camera_mode", "ambient_listening")
        if self.camera_mode not in CAMERA_MODES:
            self.camera_mode = "ambient_listening"
        self.events = []
        self.event_sequence = 0
        self.requests = OrderedDict()
        self.current = {"status": "idle", "character_id": "", "runtime_character_id": "", "call_id": "", "name": "", "reason": "", "error": ""}
        self.incoming_override = None
        self.program_seen = 0.0
        self.active_since = 0.0
        self.voice_settings = None
        self.inbound_announcement = None
        self.performance_settings = None
        try:
            self.beliefs = CharacterBeliefs(engine.root)
            self.ambience = CallAmbience(engine.root, engine.art_runtime._get_asset_root())
        except FileNotFoundError:
            self.beliefs = self.ambience = None
        self.preparation = None
        self.preparation_serial = 0
        self.prepared_audio = {}
        self.recent_pitches = []
        self.end_at = 0.0
        self.farewell_sent = False
        self.end_reason = ""
        self.props = PropInterruptionManager(self)

    def managed(self):
        return bool(self.e.active and self.e.call_id in self.requests)

    def requires_clone(self, character):
        return bool((self.managed() and character == self.e.active) or
                    (self.preparation and self.preparation["runtime_character_id"] == character))

    def agenda(self):
        rid = self.e.active or self.current["runtime_character_id"]
        return self.beliefs.get(self.canonical(rid), rid) if self.beliefs else None

    def pitch(self):
        rid = self.e.active or self.current["runtime_character_id"]
        line = self.beliefs.next_pitch(self.canonical(rid), self.recent_pitches, rid)
        self.recent_pitches.append(line)
        self.recent_pitches = self.recent_pitches[-8:]
        return line

    @property
    def farewell_due(self):
        return self.managed() and not self.farewell_sent and time.monotonic() >= self.end_at - 14

    def farewell(self):
        self.farewell_sent = True
        return self.beliefs.farewell(self.canonical(self.e.active), self.e.active)

    def cached_audio(self, cid, text):
        return self.prepared_audio.get((cid, self.e.profile_ids.get(cid), text))

    def preflight(self, rid):
        """Read the actual prepared body and location before opening a call."""
        runtime = self.e.art_runtime.runtime_dto()
        caller = next((c for c in runtime.get("characters", []) if c["character_id"] == rid), None)
        if not runtime.get("source_mode") or not caller:
            raise RuntimeError("character_visual_assets_missing")
        self.e.art_runtime.serve_file(caller["artifact_id"])
        scene = runtime.get("scene") or {}
        layers = scene.get("layers", [])
        if len(layers) != 4:
            raise RuntimeError("character_location_incomplete")
        for layer in layers:
            self.e.art_runtime.serve_file(layer["artifact_id"])
        self.assets.file(self.canonical(rid))

    def choose_location(self, rid, requested=None):
        available = {s["scene_id"] for s in self.e.performance.scenes}
        if requested == "current":
            return ""
        if requested == "random":
            return self.rng.choice(sorted(available)) if available else ""
        if requested:
            if not isinstance(requested, str) or requested not in available:
                raise LookupError("character_location_unavailable")
            return requested
        return self.locations.choose(self.canonical(rid), available, self.rng)

    def prepare(self, rid, call):
        self.preparation_serial += 1
        serial = self.preparation_serial
        self.inbound_announcement = None
        self.prepared_audio.clear()
        self.recent_pitches.clear()
        self.preparation = {"runtime_character_id": rid, "call_id": call, "voice_ready": False,
                            "visual_ready": False, "started": time.monotonic(), "serial": serial}
        self.current = {"status": "preparing", "runtime_character_id": rid, "character_id": self.canonical(rid),
                        "call_id": call, "name": self.e.by_id[rid]["name"], "reason": "", "error": ""}
        current = lambda: self.preparation is not None and serial == self.preparation_serial and not self.e.closed

        def load():
            try:
                self.preflight(rid)
                if not current():
                    return
                # Warm the already configured CPU recognizer before the host
                # needs the spoken escape command. No models are downloaded.
                if getattr(self.e.whisper, "model_path", ""):
                    self.e.whisper.load()
                greeting = self.pitch()
                farewell = self.beliefs.farewell(self.canonical(rid), rid)
                # Both ends of the performance are prepared using its bound clone.
                # No ring or live camera is exposed while this model is loading.
                lines = list(dict.fromkeys([greeting, *self.agenda()["conversion_lines"], farewell]))
                for text in lines:
                    if not text or not current():
                        return
                    audio = self.e.synthesize_phrase(text, rid, current)
                    with self.e.lock:
                        if not current():
                            return
                        self.prepared_audio[(rid, self.e.profile_ids.get(rid), text)] = audio
                intro = self.prepare_announcement(current)
                with self.e.lock:
                    if current():
                        self.inbound_announcement = (call, intro)
                        self.preparation.update(voice_ready=True, greeting=greeting)
                        self.finish_preparation()
            except Exception as exc:
                with self.e.lock:
                    if current():
                        self.current.update(status="error", error=str(exc), reason="preparation_failed")
                        self.emit("character_call.error", str(exc))
                        self.preparation = None
                        self.prepared_audio.clear()

        threading.Thread(target=load, name="character-call-prepare", daemon=True).start()

    def visuals_ready(self, rid, call):
        p = self.preparation
        if not p or p["call_id"] != call or p["runtime_character_id"] != rid:
            raise RuntimeError("stale_call_preparation")
        p["visual_ready"] = True
        self.finish_preparation()

    def finish_preparation(self):
        p = self.preparation
        if not p or not p["voice_ready"] or not p["visual_ready"] or self.current["status"] != "preparing":
            return
        self.incoming_override = p["call_id"]
        try:
            self.e.command({"command": "queue", "character_id": p["runtime_character_id"]})
            self.sync()
        finally:
            self.incoming_override = None

    def start_conversation(self):
        e, p = self.e, self.preparation
        if not p or not p.get("voice_ready") or not p.get("visual_ready"):
            raise RuntimeError("character_not_ready")
        self.voice_settings = {k: e.settings[k] for k in ("voice_backend", "voice_rehearsal_enabled")}
        e.settings.update(voice_backend="voicebox", voice_rehearsal_enabled=True)
        self.performance_settings = {"enabled": e.performance.enabled, "shuffle_cast": e.performance.shuffle_cast}
        e.performance.enabled = True
        e.performance.shuffle_cast = False
        e.performance.completed_beats = 0
        e.performance.host_speaking = False
        e.expression, e.motion = "smug", "stop"
        text = p["greeting"]
        audio, duration, timing = self.cached_audio(e.active, text)
        e.turn += 1
        e.sequence += 1
        e.reply_text, e.reply_status = text, "ready"
        e.reply_session, e.reply_turn, e.reply_sequence = e.session, e.turn, e.sequence
        e.generation_complete = True
        e.publish_audio(e.session, e.turn, e.sequence, e.active, text, audio, duration, phoneme_timing=timing)
        e.performance.playback_deadline = time.monotonic() + duration / 1000 + 30
        self.preparation = None
        self.farewell_sent = False
        d = self.beliefs.book["defaults"]
        self.end_at = self.active_since + self.rng.uniform(d["call_min_seconds"], d["call_max_seconds"])

    def answered(self):
        if self.e.call_id in self.requests:
            self.emit("character_call.answer")
            self.sync()
            self.start_conversation()

    def hangup(self, reason="host_hangup"):
        if self.e.active:
            self.end_reason = reason
            self.e.command({"command": "end", "character_id": self.e.active, "session_id": self.e.session})
            self.sync()

    def canonical(self, runtime_id):
        if self.assets:
            for cid, row in self.assets.characters.items():
                if row.get("character_id") == runtime_id:
                    return cid
        return (self.e.by_id.get(runtime_id) or {}).get("source_sheet_id", "")

    def runtime_id(self, cid):
        if cid in self.e.by_id:
            return cid
        if self.assets and cid in self.assets.characters:
            rid = self.assets.get(cid).get("character_id")
            if rid in self.e.by_id:
                return rid
        raise LookupError("unknown_character")

    def emit(self, event, reason=""):
        self.event_sequence += 1
        self.events.append({"event": event, "character_id": self.current["character_id"],
                            "call_id": self.current["call_id"], "sequence": self.event_sequence, "reason": reason})
        self.events = self.events[-128:]

    def call_id_for(self, runtime_id):
        self.sync()
        return self.current["call_id"] if self.current["runtime_character_id"] == runtime_id and self.current["status"] == "incoming" else str(uuid.uuid4())

    def sync(self):
        e, old = self.e, self.current
        if e.active and e.session:
            if old["status"] != "active" or old["runtime_character_id"] != e.active or old["call_id"] != e.call_id:
                self.current = {"status": "active", "runtime_character_id": e.active, "character_id": self.canonical(e.active),
                                "call_id": e.call_id, "name": e.by_id[e.active]["name"], "reason": "", "error": ""}
                self.active_since = time.monotonic()
                self.program_seen = 0
                self.props.reset()
                self.emit("character_call.active")
        elif e.pending:
            if old["status"] != "incoming" or old["runtime_character_id"] != e.pending:
                external_id = self.incoming_override or e.pending_attempt_id
                self.current = {"status": "incoming", "runtime_character_id": e.pending, "character_id": self.canonical(e.pending),
                                "call_id": external_id, "name": e.by_id[e.pending]["name"], "reason": "", "error": ""}
                self.emit("character_call.incoming")
        elif old["status"] in {"active", "incoming"}:
            self.current = {**old, "status": "ended", "reason": self.end_reason or ("ended" if old["status"] == "active" else "timeout")}
            self.end_reason = ""
            self.props.reset()
            self.preparation_serial += 1
            self.preparation = None
            self.prepared_audio.clear()
            self.inbound_announcement = None
            self.emit("character_call.end", self.current["reason"])
            if self.voice_settings is not None:
                self.e.settings.update(self.voice_settings)
                self.voice_settings = None
            if self.performance_settings is not None:
                self.e.performance.shuffle_cast = self.performance_settings["shuffle_cast"]
                self.e.performance.enabled = self.performance_settings["enabled"]
                self.performance_settings = None

    def state(self):
        self.sync()
        result = dict(self.current)
        result["managed"] = self.current["call_id"] in self.requests
        cid = result["character_id"]
        if (self.assets and cid in self.assets.characters and
                self.assets.get(cid).get("character_id") == result["runtime_character_id"]):
            ring = self.assets.get(cid)["ringtone"]
            result.update(ringtone_url="/v1/character-call/ringtone/" + cid,
                          ringtone_volume=ring.get("volume", .72), ringtone_loop=ring.get("loop", True))
        scene = self.e.performance.scene
        try:
            ambient = self.ambience.select(scene.get("name", ""), scene.get("environment", scene.get("type", ""))) if self.ambience else {}
        except (LookupError, OSError):
            ambient = {}
            result["ambience_error"] = "call_ambience_unavailable"
        result.update(location_id=scene.get("scene_id", ""), ambience=ambient,
                      atmosphere={"enabled": True, "haze": .12, "dust": .12, "lens": .12},
                      call_camera_mode=self.camera_mode, transition_seconds=.65, **self.props.state())
        if self.preparation:
            result.update(voice_ready=self.preparation["voice_ready"], visual_ready=self.preparation["visual_ready"])
        if self.managed():
            result["remaining_seconds"] = max(0, round(self.end_at - time.monotonic(), 1))
        if result['status']=='incoming':
            result.update(announcement_text=self.announcement_text(),announcement_url='/v1/character-call/announcement/'+quote(result['call_id'],safe=''))
        return result

    def announcement_text(self):
        name=self.current['name'].split('/')[0].strip()
        return 'MOM Inc. Inbound call from '+name+'.'

    def prepare_announcement(self, current):
        audio, duration = self.e.mom_voice.synthesize(self.announcement_text(), emotion='idle', is_current=current)
        if not audio or duration <= 0:
            raise RuntimeError('call_announcement_unavailable')
        return audio

    def announcement_audio(self, call_id):
        with self.e.lock:
            self.sync()
            if self.current['status']!='incoming' or self.current['call_id']!=call_id:
                raise RuntimeError('stale_call_announcement')
            if self.inbound_announcement and self.inbound_announcement[0]==call_id:
                return self.inbound_announcement[1]
            text=self.announcement_text()
        current=lambda:self.current['status']=='incoming' and self.current['call_id']==call_id and not self.e.closed
        # MOM introduces the caller in her voice; the caller's clone is unchanged.
        audio,duration=self.e.mom_voice.synthesize(text,emotion='idle',is_current=current)
        with self.e.lock:
            if not current(): raise RuntimeError('stale_call_announcement')
            if not audio or duration<=0: raise RuntimeError('call_announcement_unavailable')
            self.inbound_announcement=(call_id,audio)
            return audio

    def presentation(self):
        return {"call_camera_mode": self.camera_mode, "character_call": self.state(), "call_id": self.e.call_id or self.current["call_id"]}

    def receive(self, body):
        if not isinstance(body, dict) or body.get("event") not in CALL_EVENTS - {"character_call.active", "character_call.error"}:
            raise ValueError("invalid_call_event")
        event, cid, call = body["event"], body.get("character_id"), body.get("call_id")
        if not isinstance(cid, str) or not isinstance(call, str) or not 1 <= len(call) <= 100 or any(ord(ch) < 32 for ch in call):
            raise ValueError("call_identity_required")
        with self.e.lock:
            self.sync()
            rid = self.runtime_id(cid)
            if event == "character_call.incoming":
                if call in self.requests:
                    if self.requests[call] != rid:
                        raise RuntimeError("duplicate_call_identity_mismatch")
                    return {"state": self.state(), "events": self.events[-6:]}
                if self.e.active or self.e.pending or self.current["status"] == "preparing":
                    raise RuntimeError("character_call_busy")
                if self.e.dnd:
                    raise RuntimeError("do_not_disturb")
                if time.time() - self.e.last_ended.get(rid, 0) < self.e.cooldown:
                    raise RuntimeError("cooldown")
                canonical = self.canonical(rid)
                if not self.assets or canonical not in self.assets.characters:
                    raise RuntimeError(self.asset_error or "character_call_assets_missing")
                if self.assets.get(canonical).get("character_id") != rid:
                    raise RuntimeError("character_call_identity_mismatch")
                # Report a missing voice; never replace it with a different identity.
                if not self.e.profile_ids.get(rid):
                    raise RuntimeError("character_voice_not_assigned")
                if self.e.art_runtime._state.source_mode and rid not in self.e.art_runtime._valid_callers:
                    raise RuntimeError("character_visual_assets_missing")
                location = self.choose_location(rid, body.get("location_id"))
                if location:
                    self.e.art_runtime.activate_scene(location, [])
                self.requests[call] = rid
                while len(self.requests) > 128:
                    self.requests.popitem(last=False)
                self.prepare(rid, call)
            else:
                if self.current["call_id"] != call or self.current["runtime_character_id"] != rid:
                    raise RuntimeError("stale_character_call")
                if event == "character_call.answer":
                    if self.current["status"] == "active":
                        return {"state": self.state(), "events": self.events[-6:]}
                    if self.current["status"] != "incoming":
                        raise RuntimeError("character_not_ready")
                    self.e.command({"command": "answer", "character_id": rid, "attempt_id": self.e.pending_attempt_id})
                elif self.current["status"] == "preparing":
                    self.preparation_serial += 1
                    self.preparation = None
                    self.prepared_audio.clear()
                    self.current.update(status="ended", reason="cancelled")
                    self.emit("character_call.reject" if event.endswith("reject") else "character_call.end", "cancelled")
                elif event == "character_call.reject":
                    self.e.command({"command": "decline", "character_id": rid, "attempt_id": self.e.pending_attempt_id})
                    self.current.update(status="ended", reason="rejected")
                    self.emit("character_call.reject", "rejected")
                elif self.current["status"] == "incoming":
                    self.e.command({"command": "decline", "character_id": rid, "attempt_id": self.e.pending_attempt_id})
                    self.current.update(status="ended", reason="cancelled")
                    self.emit("character_call.end", "cancelled")
                elif self.current["status"] == "active":
                    self.e.command({"command": "end", "character_id": rid, "session_id": self.e.session})
            self.sync()
            return {"state": self.state(), "events": self.events[-6:]}

    def tick(self):
        with self.e.lock:
            self.sync()
            if self.preparation and time.monotonic() - self.preparation["started"] > 300:
                self.preparation_serial += 1
                self.preparation = None
                self.prepared_audio.clear()
                self.current.update(status="error", error="character_preparation_timeout", reason="preparation_failed")
                self.emit("character_call.error", "character_preparation_timeout")
            if self.e.active:
                # Program sends GET /v1/program every 100ms. Its absence ends only
                # this call, leaving MOM INK's existing overlays undisturbed.
                lease = self.program_seen or self.active_since
                timeout = 15 if self.program_seen else 60
                if self.e.call_id in self.requests and lease and time.monotonic() - lease > timeout:
                    self.emit("character_call.error", "character_program_unavailable")
                    self.hangup("character_program_unavailable")
                    self.current.update(reason="character_program_unavailable", error="character_program_unavailable")
                    return
                if self.managed() and (time.monotonic() >= self.end_at or
                        (self.farewell_sent and self.e.reply_status == "heard" and time.monotonic() - self.active_since >= 90)):
                    self.hangup("character_goodbye")
                    return
                self.props.tick()

