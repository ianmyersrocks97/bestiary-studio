"""Continuous, local character performances; playback, rather than a timer, owns turns."""
from __future__ import annotations

import json
import math
import random
import threading
import time
import uuid
from pathlib import Path
from character_locations import CharacterLocations

EMOTIONS = {"idle", "listen", "boredom", "confusion", "sadness", "anger", "fear", "surprise", "laugh", "disgust", "smug"}
REHEARSAL_LINES = [
    "Bright blue bubbles burst beside the crooked clock.",
    "Six slippery silver snakes shuffled through the quiet square.",
    "Please pack five purple boxes with fresh velvet ribbons.",
    "Quick, joyful zebras zigzag past the buzzing fountain.",
]

# Original connective dialogue, separate from any sourced character quotations.
FLAVOUR = {
    "P-076": ("an acquisition opportunity", "My shareholders can hear this silence.", "I could acquire a more attentive audience."),
    "P-080": ("a growth market", "Your attention has lost market share.", "I monopolised this call and somehow lost the audience."),
    "P-079": ("an annex of my empire", "An imperial decree requires acknowledgement.", "You cannot leave an emperor on read."),
    "P-073": ("a place awaiting financial salvation", "I have offered a revelation. You have offered absolutely nothing.", "Even my disciples had the courtesy to panic."),
    "P-068": ("an unbalanced ledger", "There is still no entry in the response column.", "I have categorised this silence as a hostile audit."),
    "P-071": ("another victim of the cuts", "Have you cut the conversation budget as well?", "I am haunting an empty microphone."),
    "P-074": ("a promising graveyard for value", "I can resurrect a token. Apparently I cannot resurrect this conversation.", "The dead are better listeners."),
    "P-075": ("a recurring revenue opportunity", "Your silence is still billable.", "You may ignore me, but you cannot cancel me."),
}


class Performance:
    def __init__(self, engine, data_dir: Path):
        self.e = engine
        self.data_dir = data_dir
        self.rng = random.Random()
        self.locations = CharacterLocations(engine.root)
        self.catalog = {"characters": [], "scenes": []}
        path = engine.root / "packages" / "performance.json"
        if path.is_file() and path.stat().st_size < 1024 * 1024:
            self.catalog = json.loads(path.read_text(encoding="utf-8-sig"))
        self.characters = {c["character_id"]: c for c in self.catalog.get("characters", []) if c.get("character_id") in engine.by_id}
        self.scenes = [{**s, "scene_id": s.get("scene_id", s.get("id"))} for s in self.catalog.get("scenes", []) if s.get("scene_id", s.get("id"))]
        if not self.scenes:
            self.scenes = [{"scene_id": "default-street", "name": "Default Street", "resource": "", "description": "painted city street"}]
        self.scene = self.scenes[0]
        self.enabled = False  # Opening/restarting the application never starts unsolicited audio.
        self.shuffle_cast = engine.store.get_setting("show_shuffle_cast", "true") == "true"
        self.rotate_seconds = self._saved_int("show_rotate_seconds", 100, 20, 1800)
        self.pause_seconds = self._saved_int("show_pause_seconds", 5, 1, 60)
        self.reaction_seconds = self._saved_int("show_reaction_seconds", 12, 3, 120)
        self.ignored = 0
        self.intensity = .3
        self.attention = "waiting"
        self.beat = "ready"
        self.quote = ""
        self.quote_source = ""
        self.next_at = 0.0
        self.caller_since = 0.0
        self.completed_beats = 0
        self.last_host_at = 0.0
        self.last_heard_at = 0.0
        self.playback_deadline = 0.0
        self.cast_bag = []
        self.scene_bag = []
        self.scene_signature = ()
        self.line_bags = {}
        self.pair_bag = []
        self.pair_signature = ()
        self.job = 0
        self.worker = None
        self.forced_emotion = ""
        self.heard_host = False
        self.host_speaking = False
        self.pending_host = None
        self.emotion_min_seconds = 4.0
        self.emotion_max_seconds = 8.0
        self.emotion_next_at = 0.0
        self.reaction_until = 0.0
        self.last_sound_reaction = float("-inf")
        self.last_baseline_emotion = ""

    def _managed(self):
        calls = getattr(self.e, "calls", None)
        return bool(calls and callable(getattr(calls, "managed", None)) and calls.managed())

    def _emotion_tick(self, now):
        if not self._managed() or now < self.reaction_until or now < self.emotion_next_at:
            return
        choices = [v for v in ("anger", "sadness", "smug", "disgust") if v != self.last_baseline_emotion]
        self.last_baseline_emotion = self.rng.choice(choices)
        self.e.expression = self.last_baseline_emotion
        self.intensity = .8
        self.emotion_next_at = now + self.rng.uniform(self.emotion_min_seconds, self.emotion_max_seconds)

    def host_sound(self, body):
        if not isinstance(body, dict) or set(body) != {"session_id", "rms", "peak", "duration_ms"}:
            raise ValueError("invalid_sound_event")
        for key in ("rms", "peak", "duration_ms"):
            v = body[key]
            if type(v) not in (int, float) or not math.isfinite(v): raise ValueError("invalid_sound_event")
        rms, peak, duration = body["rms"], body["peak"], body["duration_ms"]
        if not (0 <= rms <= peak <= 1 and 10 <= duration <= 2000): raise ValueError("invalid_sound_event")
        with self.e.lock:
            if body["session_id"] != self.e.session or not self.e.active: raise RuntimeError("stale_session")
            now = time.monotonic()
            if not self._managed() or peak < .65 or rms < .12 or now - self.last_sound_reaction < 3:
                return False
            self.e.expression = self.rng.choice(("fear", "surprise", "laugh"))
            self.intensity = .95
            self.reaction_until = now + 2.0
            self.last_sound_reaction = now
            self.emotion_next_at = self.reaction_until
            return True

    def _saved_int(self, key, default, lo, hi):
        try:
            return max(lo, min(hi, int(self.e.store.get_setting(key, str(default)))))
        except ValueError:
            return default

    def state(self):
        return {"show_enabled": self.enabled, "shuffle_cast": self.shuffle_cast,
                "rotate_seconds": self.rotate_seconds, "pause_seconds": self.pause_seconds,
                "reaction_seconds": self.reaction_seconds, "scene_id": self.scene["scene_id"],
                "scene_name": self.scene.get("name", ""), "scene_resource": self.scene.get("resource", self.scene.get("image", "")),
                "emotion": self.e.expression, "emotion_intensity": self.intensity,
                "attention": self.attention, "ignored_beats": self.ignored, "show_beat": self.beat,
                "quote_text": self.quote, "quote_source": self.quote_source,
                "voice_backend": self.e.settings.get("voice_backend", "voicebox"), "host_speaking": self.host_speaking,
                "location_callers": self.locations.likely_callers(self.scene["scene_id"])}

    def canonical(self, runtime_id):
        row = self.e.by_id.get(runtime_id) or {}
        return row.get("canonical_id") or row.get("source_sheet_id", "")

    def location_candidates(self, runtime_id):
        return self.locations.candidates(self.canonical(runtime_id), {s["scene_id"] for s in self.scenes})

    def configure(self, body):
        allowed = {"enabled", "shuffle_cast", "rotate_seconds", "pause_seconds", "reaction_seconds", "scene_id", "action", "emotion", "host_speaking", "session_id", "emotion_min_seconds", "emotion_max_seconds"}
        if set(body) - allowed:
            raise ValueError("invalid_performance_setting")
        for key in ("enabled", "shuffle_cast", "host_speaking"):
            if key in body and type(body[key]) is not bool:
                raise ValueError("invalid_boolean")
        for key, lo, hi in (("rotate_seconds", 20, 1800), ("pause_seconds", 1, 60), ("reaction_seconds", 3, 120)):
            if key in body and (type(body[key]) is not int or not lo <= body[key] <= hi):
                raise ValueError("invalid_timing")
        for key in ("emotion_min_seconds", "emotion_max_seconds"):
            if key in body and (type(body[key]) not in (int, float) or not math.isfinite(body[key]) or not 1 <= body[key] <= 30): raise ValueError("invalid_timing")
        if body.get("emotion_min_seconds", self.emotion_min_seconds) > body.get("emotion_max_seconds", self.emotion_max_seconds): raise ValueError("invalid_timing")
        if "scene_id" in body and body["scene_id"] not in {s["scene_id"] for s in self.scenes}:
            raise ValueError("unknown_scene")
        action = body.get("action", "")
        if action not in {"", "next_character", "next_location", "beat", "emotion"}:
            raise ValueError("invalid_performance_action")
        if action == "emotion" and body.get("emotion") not in EMOTIONS:
            raise ValueError("invalid_emotion")
        e = self.e
        with e.lock:
            if "host_speaking" in body and body.get("session_id") != e.session:
                raise RuntimeError("stale_session")
            for key in ("shuffle_cast", "rotate_seconds", "pause_seconds", "reaction_seconds"):
                if key in body:
                    setattr(self, key, body[key])
                    e.store.set_setting("show_" + key, str(body[key]).lower())
            for key in ("emotion_min_seconds", "emotion_max_seconds"):
                if key in body: setattr(self, key, float(body[key]))
            if "host_speaking" in body:
                speaking = body["host_speaking"]
                if speaking and not self.host_speaking:
                    self.host_input("")
                    self.cancel_turn()
                    e.expression = "listen"
                self.host_speaking = speaking
                self.next_at = time.monotonic() + self.reaction_seconds
            if "enabled" in body:
                if body["enabled"]:
                    # Start Show defaults the unconfigured rehearsal cast only.
                    # An explicitly saved voice choice remains independent of dialogue.
                    if not e.store.get_setting("voice_backend", ""):
                        e.configure("voice_backend", "mom_kokoro")
                    if e.settings["voice_backend"]=="mom_kokoro" and not e.mom_voice.available():
                        raise RuntimeError("mom_voice_unavailable")
                    e.configure("voice_rehearsal_enabled", True)
                    e.select_existing_model()
                    self.enabled = True
                    if not e.active:
                        self.switch_character()
                    self.caller_since = time.monotonic()
                    self.next_at = time.monotonic()
                    e.motion = "walk"
                else:
                    self.stop()
            if "scene_id" in body:
                self.scene = next(s for s in self.scenes if s["scene_id"] == body["scene_id"])
                self.cancel_turn()
                self.next_at = time.monotonic()
            if action == "next_character":
                self.switch_character()
            elif action == "next_location":
                self.next_scene()
                self.cancel_turn()
                self.next_at = time.monotonic()
            elif action == "emotion":
                self.forced_emotion = body["emotion"]
                e.expression = self.forced_emotion
                self.intensity = .95
                self.reaction_until = time.monotonic() + 2.0
                self.cancel_turn()
                self.next_at = time.monotonic()
            elif action == "beat":
                self.next_at = time.monotonic()
            return {**self.state(), **e.director_state()}

    def cancel_turn(self):
        e = self.e
        self.pending_host = None
        self.job += 1
        e.turn += 1
        e.sequence += 1
        e.audio_segments.clear()
        e.audio_segment_id = e.audio_text = ""
        e.audio_duration_ms = 0
        e.program_playing = False
        e.reply_status = "interrupted"
        e.generation_complete = True
        self.playback_deadline = 0

    def stop(self):
        self.enabled = False
        self.host_speaking = False
        self.pending_host = None
        self.cancel_turn()
        self.beat = "paused"

    def _draw(self, bag, values, avoid=None):
        if not bag:
            bag.extend(values)
            self.rng.shuffle(bag)
            if len(bag) > 1 and bag[-1] == avoid:
                bag[0], bag[-1] = bag[-1], bag[0]
        return bag.pop()

    def next_scene(self):
        assigned = self.location_candidates(self.e.active)
        ids = [sid for sid, _ in assigned] if assigned else [s["scene_id"] for s in self.scenes]
        signature = tuple(ids)
        if signature != self.scene_signature:
            self.scene_bag.clear()
            self.scene_signature = signature
        if not self.scene_bag:
            self.scene_bag = [sid for sid in ids if sid != self.scene["scene_id"]]
            self.rng.shuffle(self.scene_bag)
            if not self.scene_bag:
                self.scene_bag = [self.scene["scene_id"]]
        sid = self.scene_bag.pop()
        self.scene = next(s for s in self.scenes if s["scene_id"] == sid)

    def _pair_values(self):
        candidates = list(self.characters) or list(self.e.by_id)
        return [(cid, scene["scene_id"]) for cid in candidates for scene in self.scenes]

    def _next_pair(self, avoid=None):
        # Prepared mapped callers rotate fairly, and each draws from its own
        # weighted locations. Legacy/unmapped catalogs retain pair coverage.
        callers = list(self.characters) or list(self.e.by_id)
        if any(self.location_candidates(cid) for cid in callers):
            signature = ("assigned", tuple(callers))
            if signature != self.pair_signature:
                self.cast_bag.clear()
                self.pair_signature = signature
            cid = self._draw(self.cast_bag, callers, avoid[0] if avoid else None)
            available = {s["scene_id"] for s in self.scenes}
            sid = self.locations.choose(self.canonical(cid), available, self.rng)
            return cid, sid or self.rng.choice(sorted(available))
        values = self._pair_values()
        signature = tuple(values)
        if signature != self.pair_signature:
            self.pair_bag = []
            self.pair_signature = signature
        if not self.pair_bag:
            callers = list(dict.fromkeys(cid for cid, _ in values))
            scenes = list(dict.fromkeys(sid for _, sid in values))
            self.rng.shuffle(callers)
            self.rng.shuffle(scenes)
            self.pair_bag = [(cid, scenes[(round_no + index) % len(scenes)])
                             for round_no in range(len(scenes)) for index, cid in enumerate(callers)]
        eligible = [i for i, pair in enumerate(self.pair_bag)
                    if (not avoid or pair[0] != avoid[0]) and pair != avoid]
        if not eligible:
            eligible = [i for i, pair in enumerate(self.pair_bag) if pair != avoid] or list(range(len(self.pair_bag)))
        index = eligible[0]
        return self.pair_bag.pop(index)

    def switch_character(self):
        e = self.e
        was_stopped = e.motion == "stop"
        self.cancel_turn()
        self.host_speaking = False
        if e.active:
            old, _ = e._invalidate()
            if old:
                with e.store.lock:
                    e.store.db.execute("UPDATE calls SET ended_at=? WHERE call_id=?", (time.time(), old))
                    e.store.db.commit()
        old_pair = (e.active, self.scene["scene_id"]) if e.active else None
        cid, sid = self._next_pair(old_pair)
        e.active = cid
        e.queue = [x for x in e.queue if x != cid]
        e._refresh_pending_state()
        e.session = str(uuid.uuid4())
        e.call_id = str(uuid.uuid4())
        e.turn = e.sequence = 0
        e.call_state = "connected"
        e.motion = "stop" if was_stopped else ("walk" if self.enabled else "idle")
        e.reply_text = ""
        e.reply_status = "empty"
        e.expression = "smug"
        with e.store.lock:
            e.store.db.execute("INSERT INTO calls(call_id,character_id,started_at) VALUES(?,?,?)", (e.call_id, cid, time.time()))
            e.store.db.commit()
        self.scene = next(s for s in self.scenes if s["scene_id"] == sid)
        self.ignored = self.completed_beats = 0
        self.caller_since = time.monotonic()
        self.next_at = self.caller_since
        self.last_host_at = self.caller_since
        self.heard_host = False
        self.attention = "waiting"

    def host_input(self, text):
        self.last_host_at = time.monotonic()
        self.ignored = 0
        self.attention = "engaged"
        self.heard_host = True
        self.next_at = self.last_host_at + self.reaction_seconds
        low = text.casefold()
        if any(w in low for w in ("wrong", "liar", "fraud", "boring", "shut up", "hate")):
            emotion = "anger"
        elif any(w in low for w in ("love", "brilliant", "great", "thank", "amazing")):
            emotion = "smug"
        elif any(w in low for w in ("cancel", "bankrupt", "arrest", "audit", "lost everything")):
            emotion = "sadness"
        elif any(w in low for w in ("gross", "disgust", "nasty")):
            emotion = "disgust"
        elif "?" in low:
            emotion = "confusion"
        else:
            emotion = "listen"
        self.e.expression = emotion
        self.intensity = .8

    def heard(self):
        now = time.monotonic()
        self.completed_beats += 1
        self.last_heard_at = now
        if self._managed():
            defaults = self.e.calls.beliefs.book.get("defaults", {})
            gap = defaults.get("speaking_gap_seconds", [.4, 1.2])
            self.next_at = now + self.rng.uniform(float(gap[0]), float(gap[1]))
        else:
            self.next_at = now + (self.reaction_seconds if self.completed_beats == 1 or self.heard_host else self.pause_seconds)
        self.heard_host = False
        self.playback_deadline = 0
        self.beat = "awaiting_host"

    def _line(self):
        e = self.e
        c = e.by_id[e.active]
        if self._managed() and e.calls.agenda():
            text = e.calls.farewell() if e.calls.farewell_due else e.calls.pitch()
            if text:
                self.quote, self.quote_source = text, "original character belief pitch"
                self.beat = "belief_pitch"
                return text[:1200], e.expression
        art = self.characters.get(e.active, {})
        try:
            saved = json.loads(e.store.get_setting("quotes:" + e.active, "[]"))
        except (TypeError, ValueError):
            saved = []
        def valid(items):
            return [q for q in items if isinstance(q, dict) and isinstance(q.get("text"), str) and q["text"].strip() and isinstance(q.get("source"), str) and q["source"].strip()]
        quotes = valid(saved if isinstance(saved, list) else []) + valid(art.get("quotes", []))
        rehearsal = valid(art.get("rehearsal_lines", []))
        generic = [{"text": text, "source": "Temporary sound-rich rehearsal sentence requested by Ian."} for text in REHEARSAL_LINES]
        lines = quotes or rehearsal or generic
        if lines:
            fingerprint = tuple((line["text"], line["source"]) for line in lines)
            entry = self.line_bags.get(e.active)
            if not entry or entry["fingerprint"] != fingerprint:
                entry = {"fingerprint": fingerprint, "bag": []}
                self.line_bags[e.active] = entry
            index = self._draw(entry["bag"], list(range(len(lines))))
            line = lines[index]
            self.quote = line.get("text", "") if isinstance(line, dict) else str(line)
            self.quote_source = line.get("source", "original rehearsal line") if isinstance(line, dict) else "original rehearsal line"
        else:
            self.quote = ""
            self.quote_source = "original connective dialogue"
        opportunity, waiting, furious = FLAVOUR.get(c["source_sheet_id"], ("an opportunity", "Are you listening?", "I would like an answer."))
        location = self.scene.get("name", "this street")
        details = self.scene.get("description", "")
        scene_line = f"Here at {location}, I see {opportunity}."
        if details:
            scene_line = self.rng.choice([scene_line, f"Look at {location}. {details.rstrip('.')}.", f"I came to {location} for {opportunity}."])
        if self.completed_beats == 0:
            emotion = "smug"
            speech = " ".join(x for x in (self.quote, scene_line) if x)
            self.beat = "arrival"
        else:
            self.ignored += 1
            self.attention = "ignored"
            emotion = ("confusion", "boredom", "sadness", "anger", "disgust", "smug")[(self.ignored - 1) % 6]
            reactions = {
                "confusion": "Hello? I am talking to you. Was that a response, or have you left me here?",
                "boredom": waiting,
                "sadness": "I rehearsed this. I thought you would at least pretend to care.",
                "anger": furious + " Answer me!",
                "disgust": "This is revolting. Even the scenery is giving me more attention than you are.",
                "laugh": "Wonderful. I have become my own audience. Ha! An exclusive engagement for absolutely nobody.",
                "fear": "Wait. Is this still connected? Have I been talking to an empty room this whole time?",
                "smug": "Fine. Your silence is agreement. I am recording it as unanimous support.",
            }
            speech = " ".join(x for x in (self.quote if self.ignored % 2 == 0 else "", scene_line, reactions[emotion]) if x)
            self.beat = "ignored_reaction"
        if self.forced_emotion:
            emotion = self.forced_emotion
            self.forced_emotion = ""
            reactions = {"anger": furious + " Answer me!", "fear": "That is deeply alarming. I may need to leave immediately.", "sadness": "I wanted this visit to mean something to you.", "surprise": "What? Here? Nobody prepared me for that!", "laugh": "Ha! This entire place is a magnificent joke, and I intend to take the credit.", "disgust": "I find this entire arrangement personally offensive.", "smug": "Naturally, this all confirms how right I have always been.", "confusion": "Explain this to me. Slowly. It appears reality has made an error.", "boredom": waiting, "idle": "Let us take a moment.", "listen": "Go on. I am listening."}
            speech = scene_line + " " + reactions.get(emotion, waiting)
            self.beat = "directed_reaction"
        self.intensity = min(1.0, .4 + self.ignored * .13) if self.beat != "directed_reaction" else .95
        e.expression = emotion
        return speech[:1200], emotion

    def tick(self):
        e = self.e
        with e.lock:
            if self.pending_host and not e.generation_running:
                session, cid, text = self.pending_host
                self.pending_host = None
                if session == e.session and cid == e.active:
                    e.command({"command": "submit_text", "session_id": session, "character_id": cid, "text": text})
                return
            if not self.enabled or e.closed or not e.active:
                return
            now = time.monotonic()
            if not self.host_speaking:
                self._emotion_tick(now)
            if self.host_speaking:
                return
            if e.generation_running:
                return
            if e.audio_segment_id and e.reply_status != "heard":
                if self.playback_deadline and now > self.playback_deadline:
                    # No Program/paused audio is not interpreted as an ignoring host.
                    self.cancel_turn()
                    self.enabled = False
                    self.beat = "program_not_playing"
                    e.last_error = "program_playback_timeout"
                return
            if now < self.next_at:
                return
            if self.shuffle_cast and self.completed_beats >= 2 and now - self.caller_since >= self.rotate_seconds:
                self.switch_character()
            text, emotion = self._line()
            e.turn += 1
            e.sequence += 1
            e.audio_segments.clear()
            e.audio_segment_id = e.audio_text = ""
            e.audio_duration_ms = 0
            e.reply_text = text
            e.reply_status = "generating"
            e.reply_session, e.reply_turn, e.reply_sequence = e.session, e.turn, e.sequence
            e.generation_running = True
            e.generation_complete = False
            self.job += 1
            job = self.job
            self.worker = threading.Thread(target=self._speak, args=(job, e.session, e.turn, e.sequence, e.active, text, emotion), daemon=True)
            self.worker.start()

    def _speak(self, job, session, turn, seq, cid, text, emotion):
        e = self.e
        current = lambda: self.enabled and job == self.job and session == e.session and turn == e.turn and cid == e.active
        try:
            audio,duration,timing = e.synthesize_phrase(text,cid,current)
            with e.lock:
                if not current():
                    return
                e.publish_audio(session, turn, seq, cid, text, audio, duration,
                    phoneme_timing=timing)
                e.reply_status = "ready"
                e.ready_voice = True
                e.last_error = ""
                self.playback_deadline = time.monotonic() + duration / 1000 + 30
        except Exception as exc:
            with e.lock:
                if current():
                    e.reply_status = "failed"
                    e.last_error = "mom_voice_generation_failed"
                    self.enabled = False
                    self.beat = "voice_unavailable"
        finally:
            with e.lock:
                if current():
                    e.generation_complete = True
                    if e.audio_segments and all(s.get("acknowledged") for s in e.audio_segments.values()) and e.reply_status!="heard":
                        e.reply_status="heard";self.heard()
                e.generation_running = False
