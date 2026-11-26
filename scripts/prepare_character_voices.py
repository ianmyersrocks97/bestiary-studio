"""Package canonical dialogue and select traceable, short actor references."""
from __future__ import annotations

import argparse
import hashlib
import json
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def prepare(work, output):
    book = json.loads((work / "recording-book.json").read_text(encoding="utf-8"))
    matches = json.loads((work / "voice-character-map.json").read_text(encoding="utf-8"))
    cast = json.loads((work / "voice-cast.json").read_text(encoding="utf-8"))
    cast_ids = {c["canonical_id"]: c["character_id"] for c in cast["callers"]}
    characters = [c for c in book["characters"] if c["id"] in cast_ids]
    if len(characters) != 35:
        raise ValueError("Expected exactly the 35 supplied recorded characters")
    if matches["book_sha256"] != book["pdf_sha256"]:
        raise ValueError("Dialogue book and recordings have different source identities")
    references = []
    for character in matches["characters"]:
        cid = character["canonical_id"]
        candidates = [m for m in character["matches"] if m.get("export_path")
                      and 3 <= m["end_seconds"] - m["start_seconds"] <= 15]
        if not candidates:
            raise ValueError("No 3-15 second reference for " + cid)
        # Prefer well-matched normal dialogue over an isolated outburst.
        take = max(candidates, key=lambda m: m["score"] - (0.08 if m["clip_code"] == "OUT" else 0))
        source = (work / take["export_path"]).resolve()
        if not source.is_relative_to((work / "clips").resolve()):
            raise ValueError("Reference outside the imported clip library")
        with wave.open(str(source), "rb") as wav:
            if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) != (1, 2, 24000):
                raise ValueError("Expected 24 kHz mono PCM16 actor recording")
            duration = wav.getnframes() / wav.getframerate()
        references.append({"canonical_id": cid, "character_id": cast_ids[cid],
            "name": character["name"], "clip_code": take["clip_code"],
            "reference_path": source.relative_to(ROOT).as_posix(),
            "reference_sha256": digest(source), "duration_seconds": round(duration, 4),
            "reference_text": take["recognized_text"], "script_text": take["script_text"],
            "transcript_basis": "Timestamped local Whisper ASR of the performance; script is kept separately",
            "audition_reviewed": False, "match_score": take["score"],
            "source_filename": take["source_filename"], "source_sha256": take["source_sha256"],
            "start_seconds": take["start_seconds"], "end_seconds": take["end_seconds"]})
    write(output, {"schema_version": 1, "title": book["title"],
        "source_book_sha256": book["pdf_sha256"], "characters": characters,
        "references": references, "recorded_characters": len(references),
        "limitations": "References are ASR-selected rehearsal candidates, not human-audition-approved voices. "
                        "Scoped to Ian's 35 recorded characters."})
    return {"characters": len(characters), "references": len(references),
            "book_sha256": book["pdf_sha256"], "package_sha256": digest(output)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, default=ROOT / "production/voice-intake-20261117")
    parser.add_argument("--output", type=Path, default=ROOT / "packages/character-voices.json")
    args = parser.parse_args()
    result = prepare(args.work.resolve(), args.output.resolve())
    write(args.work / "voice-synthesis/preparation.json", result)
    print(json.dumps(result))


if __name__ == "__main__":
    main()
