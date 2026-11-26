import hashlib
import json
import random
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

from scripts.prepare_character_locations import ASSET_ROOT, OUT_PATH, ROOT, build_package, load_location_manifests

sys.path.insert(0, str(ROOT / "worker"))
from character_locations import CharacterLocations
from character_calls import CharacterCallController
from performance import Performance


def source_snapshot():
    _, sources = load_location_manifests(ASSET_ROOT)
    return {path: hashlib.sha256(path.read_bytes()).hexdigest() for path, _ in sources}


class CharacterLocationPackageTests(unittest.TestCase):
    def test_complete_mapping_is_reproducible_bidirectional_and_preserves_art(self):
        before = source_snapshot()
        package = build_package(ROOT)
        self.assertEqual(before, source_snapshot())
        self.assertEqual(package, json.loads(OUT_PATH.read_text(encoding="utf-8")))
        self.assertEqual(package["counts"], {"characters": 37, "locations": 151, "scene_versions": 266})
        self.assertEqual(package["defaults"], {"selection": "assigned_weighted"})
        calls = []
        for filename in ("character-calls.json", "featured-calls.json"):
            calls.extend(json.loads((ROOT / "packages" / filename).read_text(encoding="utf-8"))["characters"])
        self.assertEqual(set(package["characters"]), {c["canonical_id"] for c in calls})
        registered, sources = load_location_manifests(ASSET_ROOT)
        self.assertEqual(set(package["locations"]), set(registered))
        for cid, row in package["characters"].items():
            self.assertEqual(len(set(row["location_ids"])), 3, cid)
            self.assertEqual(row["weights"], [6, 3, 1])
            self.assertTrue(row["reason"].strip())
            for sid in row["location_ids"]:
                self.assertIn(sid, registered)
                self.assertIn(cid, [c["canonical_id"] for c in package["locations"][sid]["callers"]])
        by_name = {}
        for sid, row in package["locations"].items():
            self.assertEqual(row["name"], registered[sid]["name"])
            self.assertGreaterEqual(len(row["callers"]), 3)
            scores = [c["score"] for c in row["callers"]]
            self.assertEqual(scores, sorted(scores, reverse=True))
            self.assertEqual(row["callers"], by_name.setdefault(row["name"], row["callers"]))
            self.assertEqual(registered[row["preferred_scene_id"]]["name"], row["name"])
        self.assertIn("scene_36348729fdc2", package["characters"]["P-008"]["location_ids"])
        self.assertIn("scene_52db70f90d78", package["characters"]["P-006"]["location_ids"])
        self.assertEqual(len(sources), 1064)


class RuntimeLocationTests(unittest.TestCase):
    def setUp(self):
        self.locations = CharacterLocations(ROOT)
        self.available = set(self.locations.locations)
        self.rows = self.locations.characters
        by_id = {r["character_id"]: dict(canonical_id=cid) for cid, r in self.rows.items()}
        self.e = SimpleNamespace(root=ROOT, by_id=by_id, active="",
            store=SimpleNamespace(get_setting=lambda key, default: default))
        self.p = Performance(self.e, ROOT)
        self.p.scenes = [dict(scene_id=sid, name=row["name"]) for sid, row in self.locations.locations.items()]
        self.p.scene = self.p.scenes[0]
        self.p.characters = by_id
        self.p.rng = random.Random(23)

    def test_each_character_draws_only_its_weighted_locations(self):
        rng = random.Random(11)
        for cid, row in self.rows.items():
            with self.subTest(character=cid):
                samples = Counter(self.locations.choose(cid, self.available, rng) for _ in range(5000))
                self.assertEqual(set(samples), set(row["location_ids"]))
                for sid, expected in zip(row["location_ids"], (.6, .3, .1)):
                    self.assertAlmostEqual(samples[sid] / 5000, expected, delta=.04)

    def test_missing_scene_renormalizes_and_never_uses_an_unrelated_location(self):
        row = self.rows["P-001"]
        _, second, third = row["location_ids"]
        available = {second, third}
        rng = random.Random(15)
        samples = Counter(self.locations.choose("P-001", available, rng) for _ in range(4000))
        self.assertAlmostEqual(samples[second] / 4000, .75, delta=.04)
        self.assertIn("(75%)", self.locations.suggestions("P-001", available))
        self.assertEqual(self.locations.choose("P-001", set(), rng), "")
        self.assertEqual(self.locations.choose("unmapped", self.available, rng), "")

    def test_incoming_calls_honor_ranked_defaults_and_explicit_overrides(self):
        c = CharacterCallController.__new__(CharacterCallController)
        c.e = SimpleNamespace(performance=self.p)
        c.locations = self.locations
        c.rng = random.Random(22)
        c.canonical = lambda rid: self.p.canonical(rid)
        for cid, row in self.rows.items():
            self.assertIn(c.choose_location(row["character_id"]), row["location_ids"])
        rid = self.rows["P-001"]["character_id"]
        elsewhere = next(sid for sid in self.available if sid not in self.rows["P-001"]["location_ids"])
        self.assertEqual(c.choose_location(rid, elsewhere), elsewhere)
        self.assertEqual(c.choose_location(rid, "current"), "")
        self.assertIn(c.choose_location(rid, "random"), self.available)
        with self.assertRaisesRegex(LookupError, "character_location_unavailable"):
            c.choose_location(rid, "missing")

    def test_show_rotates_every_caller_without_crossing_location_assignments(self):
        previous = None
        for _ in range(4):
            seen = set()
            for _ in range(37):
                cid, sid = self.p._next_pair(previous)
                self.assertNotIn(cid, seen)
                if previous:
                    self.assertNotEqual(cid, previous[0])
                seen.add(cid)
                self.assertIn(sid, self.rows[self.p.canonical(cid)]["location_ids"])
                previous = (cid, sid)
            self.assertEqual(seen, set(self.e.by_id))

    def test_next_location_refreshes_its_bag_when_caller_changes(self):
        for row in self.rows.values():
            self.e.active = row["character_id"]
            seen = {self.p.scene["scene_id"]} & set(row["location_ids"])
            for _ in range(3 - len(seen)):
                self.p.next_scene()
                seen.add(self.p.scene["scene_id"])
            self.assertEqual(seen, set(row["location_ids"]), row["name"])

    def test_reload_keeps_identical_rankings_and_invalid_weights_fail(self):
        self.assertEqual(CharacterLocations(ROOT).package, self.locations.package)
        for weights in ([0, 3, 1], [6, float("nan"), 1], [6], [True, 3, 1]):
            with tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                (root / "packages").mkdir()
                package = {"schema_version": 1, "characters": {"C": {"location_ids": ["a", "b", "c"], "weights": weights}}}
                (root / "packages/character-locations.json").write_text(json.dumps(package))
                with self.assertRaises(ValueError):
                    CharacterLocations(root)


if __name__ == "__main__":
    unittest.main()
