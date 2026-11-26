"""Enroll the 35 actor references in local Voicebox, optionally bind a Director."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import secrets
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parents[1]


def request(base, route, data=None, headers=None, method=None):
    if urllib.parse.urlparse(base).hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise ValueError("Only local voice services are supported")
    if data is not None and not isinstance(data, bytes):
        data = json.dumps(data).encode("utf-8")
        headers = {"Content-Type": "application/json", **(headers or {})}
    req = urllib.request.Request(base.rstrip("/") + route, data=data, headers=headers or {}, method=method)
    with urllib.request.urlopen(req, timeout=60) as response:
        return json.load(response)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--voicebox", default="http://127.0.0.1:17493")
    parser.add_argument("--session-dir", type=Path)
    parser.add_argument("--report", type=Path, default=ROOT / "production/voice-intake-20261117/voice-synthesis/enrolled-profiles.json")
    args = parser.parse_args()
    package_path = ROOT / "packages/character-voices.json"
    package = json.loads(package_path.read_text(encoding="utf-8"))
    voices = {c["id"]: c for c in package["characters"]}
    if len(voices) != 35 or len(package["references"]) != 35:
        raise ValueError("This task is scoped to the 35 recorded characters")
    existing = request(args.voicebox, "/profiles")
    result = {"schema_version": 1, "backend": args.voicebox, "engine": "qwen",
              "package_sha256": hashlib.sha256(package_path.read_bytes()).hexdigest(), "profiles": []}
    args.report.parent.mkdir(parents=True, exist_ok=True)
    for ref in package["references"]:
        cid = ref["canonical_id"]
        path = (ROOT / ref["reference_path"]).resolve()
        if not path.is_relative_to((ROOT / "production/voice-intake-20261117/clips").resolve()):
            raise ValueError("Voice reference must come from the existing supplied recordings")
        audio = path.read_bytes()
        if hashlib.sha256(audio).hexdigest() != ref["reference_sha256"]:
            raise ValueError("Actor reference changed: " + cid)
        name = ("Bestiary " + cid + " - " + voices[cid]["title"])[:100]
        description = "Bestiary actor recording; ASR-selected rehearsal reference; audition pending. reference-sha256=" + ref["reference_sha256"]
        profile = next((p for p in existing if p.get("name") == name and p.get("description") == description), None)
        if profile is None:
            v = voices[cid]
            persona = "You are " + v["title"] + ". " + " ".join(v["voice_card"].values())
            persona += " Character dialogue examples: " + " ".join(v["clips"][k]["spoken_text"] for k in ("L1", "L2", "L3"))
            profile = request(args.voicebox, "/profiles", {"name": name, "description": description,
                "language": "en", "voice_type": "cloned", "default_engine": "qwen", "personality": persona[:2000]})
        pid = str(profile["id"])
        samples = request(args.voicebox, "/profiles/" + urllib.parse.quote(pid, safe="") + "/samples")
        if not samples:
            boundary = "----Bestiary" + secrets.token_hex(16)
            payload = (f'--{boundary}\r\nContent-Disposition: form-data; name="reference_text"\r\n\r\n'
                       f'{ref["reference_text"]}\r\n--{boundary}\r\n'
                       'Content-Disposition: form-data; name="file"; filename="reference.wav"\r\n'
                       'Content-Type: audio/wav\r\n\r\n').encode("utf-8") + audio + f"\r\n--{boundary}--\r\n".encode()
            sample = request(args.voicebox, "/profiles/" + urllib.parse.quote(pid, safe="") + "/samples",
                             payload, {"Content-Type": "multipart/form-data; boundary=" + boundary})
            samples = [sample]
        result["profiles"].append({"canonical_id": cid, "character_id": ref["character_id"],
            "name": ref["name"], "profile_id": pid, "sample_ids": [s["id"] for s in samples],
            "reference_sha256": ref["reference_sha256"], "status": "enrolled_unverified"})
        args.report.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
        print(cid, pid, "enrolled", flush=True)
    if args.session_dir:
        # Register the existing reviewed visual cast, preserving other callers.
        from activate_voice_cast import activate
        activate(ROOT / "packages/voice-cast.json", args.session_dir)
        runtime = json.loads((args.session_dir / "runtime.json").read_text(encoding="utf-8"))
        headers = {"Authorization": "Bearer " + (args.session_dir / "token").read_text().strip()}
        for row in result["profiles"]:
            request(runtime["base_url"], "/v1/settings", {"character_id": row["character_id"],
                    "voice_profile_id": row["profile_id"]}, headers, "PUT")
        request(runtime["base_url"], "/v1/settings", {"voice_backend": "voicebox", "voice_rehearsal_enabled": True}, headers, "PUT")
        result["director_bound"] = True
        args.report.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print("Enrolled", len(result["profiles"]), "original character voice references.", flush=True)


if __name__ == "__main__":
    main()
