"""Copy a dated Drive recording batch without modifying its remote originals."""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path


def run(*args):
    return subprocess.run(args, check=True, capture_output=True, text=True, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", required=True)
    parser.add_argument("--remote", default="gdrive:")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    original_dir = args.output / "originals"
    original_dir.mkdir(exist_ok=True)
    found = json.loads(run("rclone", "lsjson", args.remote, "--recursive", "--files-only",
        "--include", "*.mp3", "--include", "*.wav", "--include", "*.m4a",
        "--include", "*.aac", "--include", "*.ogg", "--hash").stdout)
    (args.output / "drive-audio-inventory.json").write_text(json.dumps(found, indent=2), encoding="utf-8")
    selected = [entry for entry in found if entry["ModTime"][:10] == args.date]
    names = [entry["Name"] for entry in selected]
    if len(names) != len(set(names)):
        raise ValueError("Duplicate recording names require explicit ID-based resolution")
    records = []
    for entry in selected:
        if Path(entry["Name"]).name != entry["Name"]:
            raise ValueError("Unsafe recording filename")
        target = original_dir / entry["Name"]
        expected_sha = entry.get("Hashes", {}).get("sha256")
        already_valid = target.is_file() and expected_sha and hashlib.sha256(target.read_bytes()).hexdigest() == expected_sha
        if not already_valid:
            run("rclone", "copyto", args.remote + entry["Path"], str(target), "--checksum")
        data = target.read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        if len(data) != entry["Size"] or (expected_sha and sha != expected_sha):
            raise ValueError(f"Drive checksum verification failed: {target.name}")
        probe = json.loads(run("ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(target)).stdout)
        audio = next(s for s in probe["streams"] if s["codec_type"] == "audio")
        record = {"filename": target.name, "local_path": str(target.resolve()),
            "drive_id": entry["ID"], "drive_path": entry["Path"],
            "drive_url": "https://drive.google.com/file/d/" + entry["ID"] + "/view",
            "drive_modified": entry["ModTime"], "bytes": len(data), "sha256": sha,
            "drive_sha256_match": bool(expected_sha and sha == expected_sha),
            "duration_seconds": float(probe["format"]["duration"]),
            "sample_rate": int(audio["sample_rate"]), "channels": audio["channels"],
            "codec": audio["codec_name"]}
        records.append(record)
        print(json.dumps(record), flush=True)
    manifest = {"batch_date": args.date, "downloaded_utc": datetime.now(timezone.utc).isoformat(),
        "remote": args.remote, "recordings": records}
    (args.output / "download-manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Verified {len(records)} original recordings")


if __name__ == "__main__":
    main()
