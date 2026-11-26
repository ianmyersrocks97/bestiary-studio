"""Prove a real character call reserves MOM playout, restoring saved timing."""
import json
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE = 'http://127.0.0.1:8778'
OUT = Path(__file__).resolve().parents[1] / 'production/phase2-native/playout-reservation-native.json'

def request(path, body=None):
    req = urllib.request.Request(BASE + path, data=None if body is None else json.dumps(body).encode(),
                                 headers={'Content-Type': 'application/json', 'Origin': BASE})
    with urllib.request.urlopen(req, timeout=10) as response:
        return json.load(response)

state = request('/api/state')
assert state['characterCall']['status'] in ('preparing', 'incoming', 'active')
keys = ('takeoverGapMin', 'takeoverGapMax')
saved = {key: state['config'][key] for key in keys}
receipt = {'call_id': state['characterCall']['call_id'], 'saved_timing': saved, 'samples': []}
try:
    request('/api/settings', {key: 0 for key in keys})
    # The takeover is due immediately, yet must stay off air during the call.
    for _ in range(8):
        state = request('/api/state')
        sample = {'character': state['characterCall']['status'], 'takeover': state['takeovers']['current'],
                  'lesson': state['lessons']['current'], 'video': state['videos']['current']}
        receipt['samples'].append(sample)
        assert sample['character'] in ('preparing', 'incoming', 'active')
        assert not any(sample[k] for k in ('takeover', 'lesson', 'video'))
        time.sleep(.25)
    try:
        request('/api/takeover', {'id': 'mandated-pushups'})
        raise AssertionError('Manual takeover interrupted the character call')
    except urllib.error.HTTPError as error:
        receipt['manual_takeover_response'] = {'status': error.code, 'body': json.load(error)}
        assert error.code == 409
    receipt['success'] = True
finally:
    restored = request('/api/settings', saved)
    receipt['timing_restored'] = all(restored['config'][key] == value for key, value in saved.items())
    OUT.write_text(json.dumps(receipt, indent=2), encoding='utf-8')
    assert receipt['timing_restored']
print('Verified automatic and manual ship takeovers wait for the character call; saved timing restored.')
