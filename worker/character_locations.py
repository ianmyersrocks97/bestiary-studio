"""Shared ranked location choices for incoming calls and native show controls."""
from __future__ import annotations

import json
import math
from pathlib import Path


class CharacterLocations:
    def __init__(self, root):
        path = Path(root) / "packages" / "character-locations.json"
        self.package = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
        self.characters = self.package.get("characters", {})
        self.locations = self.package.get("locations", {})
        self.selection = self.package.get("defaults", {}).get("selection", "current")
        if self.package and self.package.get("schema_version") != 1:
            raise ValueError("unsupported character-locations schema")
        for cid, row in self.characters.items():
            ids = row.get("location_ids", [])
            weights = row.get("weights", [1] * len(ids))
            if (not ids or len(weights) != len(ids)
                    or any(not isinstance(sid, str) or not sid for sid in ids)
                    or len(set(ids)) != len(ids)
                    or any(type(w) not in (int, float) or not math.isfinite(w) or w <= 0 for w in weights)):
                raise ValueError(f"invalid character location choices: {cid}")

    def candidates(self, canonical_id, available):
        row = self.characters.get(canonical_id, {})
        ids = row.get("location_ids", [])
        return [(sid, weight) for sid, weight in zip(ids, row.get("weights", [1] * len(ids))) if sid in available]

    def choose(self, canonical_id, available, rng):
        candidates = self.candidates(canonical_id, available)
        if not candidates:
            return ""
        ids, weights = zip(*candidates)
        if self.selection == "assigned_weighted":
            return rng.choices(ids, weights=weights, k=1)[0]
        if self.selection == "assigned_random":
            return rng.choice(ids)
        return ""

    def suggestions(self, canonical_id, available):
        candidates = self.candidates(canonical_id, available)
        if not candidates:
            return ""
        total = sum(w for _, w in candidates)
        labels = [f"{self.locations.get(sid, {}).get('name', sid)} ({weight / total:.0%})" for sid, weight in candidates]
        return "MOST LIKELY: " + labels[0] + ("\nALSO: " + " / ".join(labels[1:]) if len(labels) > 1 else "")

    def likely_callers(self, scene_id):
        return " / ".join(f"{i}. {row['name']}" for i, row in enumerate(self.locations.get(scene_id, {}).get("callers", [])[:3], 1))
