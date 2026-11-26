import hashlib
import json
import math
import sys
import unittest
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "worker"))
from call_ambience import CallAmbience


class Tests(unittest.TestCase):
    def setUp(self):
        self.ambience = CallAmbience(ROOT)

    def test_assets_cues_and_existing_audio_contract(self):
        a = self.ambience
        pkg = a.package
        self.assertEqual(set(pkg["cues"]), {"connect", "reject", "end"})
        for row in pkg["items"]:
            path = a.file(row["id"])
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), row["sha256"])
            self.assertTrue(row["source_url"])
            self.assertTrue(row["license"])
            self.assertTrue((ROOT / row["original"]).is_file())
            with wave.open(str(path), "rb") as audio:
                self.assertEqual((audio.getnchannels(), audio.getsampwidth(), audio.getframerate()), (1, 2, 24000))
                samples = np.frombuffer(audio.readframes(audio.getnframes()), dtype="<i2").astype(float) / 32768
            self.assertGreater(len(samples), 0)
            self.assertLessEqual(np.max(np.abs(samples)), 1)
            if row["loop"]:
                self.assertTrue(10 <= len(samples) / 24000 <= 30)
                self.assertLess(np.max(np.abs(samples)), 10 ** (-10 / 20))
                self.assertLessEqual(20 * math.log10(np.sqrt(np.mean(samples * samples))), -27.9)
                self.assertLess(abs(samples[0] - samples[-1]), 0.02)
        self.assertEqual(a.select("Coffee shop")["id"], "cafe")
        self.assertEqual(a.select("rainy docks")["id"], "docks")
        self.assertFalse(a.cue("end")["loop"])
        with self.assertRaises(LookupError):
            a.cue("city")

    def test_sound_selection_uses_scene_words_and_environment(self):
        a = self.ambience
        cases = [
            ("Arashiyama Bamboo Grove, Kyoto", "exterior", "wind"),
            ("Sydney Harbour Bridge", "exterior", "docks"),
            ("Jewel Changi Airport", "interior", "cafe"),
            ("Capitol Hill, Washington, DC", "interior", "cafe"),
            ("Tiger's Nest Monastery, Bhutan", "exterior", "wind"),
            ("Paranal Observatory, Atacama", "interior", "cafe"),
            ("Rainy Old Havana", "interior", "rain"),
            ("Geirangerfjord, Norway", "exterior", "docks"),
            ("Maldives overwater bungalows", "exterior", "docks"),
            ("Mount Fuji", "exterior", "wind"),
            ("Bali rice terraces", "exterior", "wind"),
            ("Northern Lights, Iceland", "exterior", "wind"),
        ]
        for name, environment, expected in cases:
            with self.subTest(name=name):
                selected = a.select(name, environment)
                self.assertEqual(selected["id"], expected)
                self.assertEqual(selected["loop"], a.items[expected]["loop"])
                self.assertEqual(selected["volume"], a.items[expected]["volume"])
                self.assertEqual(selected["duck_volume"], a.items[expected].get("duck_volume", 0.025))
                self.assertTrue(selected["url"].endswith("/" + expected))

    def test_airport_and_lift_substring_regressions(self):
        a = self.ambience
        airport = a.select("Airport", "exterior")
        self.assertEqual(airport["id"], "cafe")
        self.assertNotEqual(airport["id"], "docks")
        self.assertEqual(a.select("Stonehenge", "exterior")["id"], "wind")
        self.assertEqual(a.select("uplifted Stonehenge", "exterior")["id"], "wind")
        self.assertEqual(a.select("Wadi Rum", "exterior")["id"], "wind")
        self.assertEqual(a.select("Lift lobby", "interior")["id"], "elevator")

    def test_lighting_contract_and_representative_palettes(self):
        a = self.ambience
        cases = [
            ("Jewel Changi Airport", "interior", "warm_indoor", True, False),
            ("Stonehenge", "exterior", "daylight", False, False),
            ("Wadi Rum, Jordan", "exterior", "desert_warm", False, False),
            ("Sydney Harbour Bridge", "exterior", "watery_cool", False, False),
            ("Rainy Old Havana", "interior", "rain_muted", True, False),
            ("Paranal Observatory, Atacama", "interior", "moon_cool", True, True),
            ("ICEHOTEL Winter, Jukkasjarvi", "interior", "watery_cool", True, False),
            ("Great Pyramids of Giza", "exterior", "desert_warm", False, False),
        ]
        for name, environment, profile, interior, night in cases:
            with self.subTest(name=name):
                lighting = a.select(name, environment)["lighting"]
                self.assertEqual(lighting["profile"], profile)
                self.assertEqual(lighting["interior"], interior)
                self.assertEqual(lighting["night"], night)
                self.assertEqual(len(lighting["tint"]), 3)
                self.assertTrue(all(math.isfinite(c) and 0 <= c <= 1 for c in lighting["tint"]))
                self.assertTrue(math.isfinite(lighting["exposure"]) and 0.6 <= lighting["exposure"] <= 1.3)
                self.assertTrue(math.isfinite(lighting["fog"]) and 0 <= lighting["fog"] <= 0.45)

    def test_all_manifest_locations_return_bounded_lighting(self):
        manifests = [json.loads(path.read_text(encoding="utf-8")) for path in (ROOT / "assets/bestiary/locations").glob("*/manifest.json")]
        self.assertEqual(len({row["name"] for row in manifests}), 151)
        for manifest in manifests:
            with self.subTest(name=manifest["name"]):
                result = self.ambience.select(manifest["name"], manifest["environment"])
                lighting = result["lighting"]
                self.assertIn(result["id"], self.ambience.items)
                self.assertEqual(lighting["interior"], manifest["environment"] == "interior")
                self.assertTrue(all(math.isfinite(c) and 0 <= c <= 1 for c in lighting["tint"]))
                self.assertTrue(math.isfinite(lighting["exposure"]) and 0.6 <= lighting["exposure"] <= 1.3)
                self.assertTrue(math.isfinite(lighting["fog"]) and 0 <= lighting["fog"] <= 0.45)

    def test_asset_paths_remain_confined_to_asset_root(self):
        a = self.ambience
        a.items["city"]["path"] = "../../outside.wav"
        with self.assertRaises(LookupError):
            a.select("ordinary street", "exterior")
        with self.assertRaises(LookupError):
            a.file("missing")


if __name__ == "__main__":
    unittest.main()
