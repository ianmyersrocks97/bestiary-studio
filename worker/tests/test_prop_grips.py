import hashlib
import json
import time
import unittest
from pathlib import Path
from worker.call_assets import CharacterCallAssets

ROOT = Path(__file__).resolve().parents[2]


class PropGripTests(unittest.TestCase):
    def test_every_prepared_prop_uses_its_reviewed_body_and_image_contact(self):
        api = CharacterCallAssets(ROOT)
        self.assertEqual(len(api.grips), 37)
        count = 0
        for cid, calibration in api.grips.items():
            for prop in api.props(cid)['props']:
                count += 1
                self.assertEqual(prop['body_artifact_id'], calibration['body_artifact_id'])
                self.assertEqual(prop['offset'], [0, 0])
                self.assertEqual(prop['float_amount'], 0)
                self.assertTrue(all(0 <= x <= 1 for x in prop['grip_anchor']))
                self.assertEqual(len(prop['grip_anchor']), 2)
                hands = prop['available_hands']
                self.assertTrue(hands or prop['body_mount'])
                for hand in hands:
                    self.assertEqual(prop[hand + '_hand'], calibration['hands'][hand])
                    self.assertTrue(all(0 <= x <= 1 for x in prop[hand + '_hand']))
        self.assertEqual(count, 93)
        self.assertEqual(api.props('P-001')['props'], [])
        self.assertEqual(api.props('P-002')['props'], [])

    def test_contact_is_rejected_if_the_prop_pixels_change(self):
        api = CharacterCallAssets(ROOT)
        api.grips['P-003']['props']['P-003-prop-01']['image_sha256'] = 'wrong'
        with self.assertRaisesRegex(ValueError, 'calibration image mismatch'):
            api.props('P-003')

    def test_body_contacts_match_the_current_cast_derivatives(self):
        api = CharacterCallAssets(ROOT)
        callers = []
        for name in ('voice-cast', 'featured-callers'):
            callers += json.loads((ROOT / f'packages/{name}.json').read_text())['callers']
        for caller in callers:
            calibration = api.grips[caller['canonical_id']]
            self.assertEqual(calibration['body_artifact_id'], caller['derivative_id'])
            audit = json.loads((ROOT / 'production/prop-hand-calibration/anchors.json').read_text())['characters'][caller['canonical_id']]
            body = ROOT / 'assets/bestiary' / audit['body_source']['path']
            self.assertEqual(hashlib.sha256(body.read_bytes()).hexdigest(), calibration['body_sha256'])


if __name__ == '__main__':
    unittest.main()
