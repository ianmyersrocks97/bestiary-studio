"""Exercise the existing MOM ship takeover through its real local OBS source."""
import json
import time
import urllib.request
from pathlib import Path

BASE = 'http://127.0.0.1:8778'
OUT = Path(__file__).resolve().parents[1] / 'production/phase2-native/ship-takeover-regression.json'

def request(path, body=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(BASE + path, data=data, headers={
        'Content-Type': 'application/json', 'Origin': BASE})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.load(r)

before = request('/api/state')
assert not before['takeovers']['current'], 'Existing takeover already active'
assert before['characterCall']['status'] not in ('incoming', 'active'), 'Character call already active'
receipt = {'before_character_call': before['characterCall']['status'], 'samples': []}
receipt['cue'] = request('/api/takeover', {'id': 'mandated-pushups'})
OUT.parent.mkdir(parents=True, exist_ok=True)
start = time.monotonic()
while time.monotonic() - start < 150:
    state = request('/api/state')
    current = state['takeovers']['current']
    receipt['samples'].append({'seconds': round(time.monotonic()-start, 2), 'current': current})
    OUT.write_text(json.dumps(receipt, indent=2), encoding='utf-8')
    if not current:
        receipt.update(success=True, ended_seconds=round(time.monotonic()-start, 2))
        OUT.write_text(json.dumps(receipt, indent=2), encoding='utf-8')
        print('Existing ship takeover completed cleanly.', flush=True)
        break
    if len(receipt['samples']) == 1:
        print('Existing ship takeover is active in OBS.', flush=True)
    time.sleep(.5)
else:
    raise TimeoutError('Ship takeover failed to end')
