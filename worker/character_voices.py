"""Canonical performance examples, separate from private character memory."""
from __future__ import annotations

import json
import re
from pathlib import Path


def load_voices(root: Path) -> dict:
    path = Path(root) / "packages" / "character-voices.json"
    if not path.is_file():
        return {}
    if path.stat().st_size > 1024 * 1024:
        raise ValueError("Character voice book exceeds 1 MiB")
    book = json.loads(path.read_text(encoding="utf-8"))
    featured = Path(root) / "packages" / "featured-voices.json"
    if featured.is_file():
        if featured.stat().st_size > 128 * 1024: raise ValueError("Featured voice book exceeds 128 KiB")
        extra = json.loads(featured.read_text(encoding="utf-8"))
        if extra.get("schema_version") != 1: raise ValueError("Unknown featured voice book")
        book["characters"] = [*book["characters"], *extra["characters"]]
    if book.get("schema_version") != 1:
        raise ValueError("Unknown character voice book")
    result = {}
    for item in book["characters"]:
        cid = item["id"]
        if not re.fullmatch(r"[PR]-\d{3}", cid) or cid in result:
            raise ValueError("Invalid canonical voice identity")
        if not isinstance(item["title"], str) or not item["title"].strip():
            raise ValueError("Missing character name")
        fields = list(item["voice_card"].values())
        fields += [value for clip in item["clips"].values() for value in clip.values()]
        if any(not isinstance(s, str) or not 0 < len(s) <= 2000 for s in fields):
            raise ValueError("Invalid character voice guidance")
        result[cid] = item
    return result


def dialogue_context(character: dict, voices: dict, emotion="idle") -> str:
    # Legacy preview sheet numbers predate the canonical recording roster.
    # Only an explicit canonical binding may select a recording-book persona.
    voice = voices.get(character.get("canonical_id"))
    if voice is None:
        return ""
    clips = voice["clips"]
    lines = [
        "Canonical fictional character: " + voice["title"],
        "Performance: " + " ".join(voice["voice_card"].values()),
        "Character dialogue examples (characterization, not lines to repeat):",
    ]
    lines.extend(clips[code]["spoken_text"] for code in ("L1", "L2", "L3"))
    direction = {"anger": "OUT", "sadness": "SAD", "laugh": "LAUGH"}.get(emotion)
    if direction:
        lines.append("Delivery guidance (silent): " + clips[direction]["delivery_direction"])
    lines.append("Answer the host's actual words with a fresh thought in this character's idiom and worldview. "
                 "Use conversational rhythm. Do not recite the examples, read delivery instructions, "
                 "add stage directions, or invent events from a previous conversation.")
    return "\n".join(lines)
