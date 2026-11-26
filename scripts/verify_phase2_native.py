"""Exercise the real MOM bridge and Program player; never sends playback ACKs."""
from __future__ import annotations
import argparse
import json
import os
import subprocess
import time
import urllib.request
import urllib.error
from pathlib import Path
from phase2_native_probe import NativeSession


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--character', default='P-003')
    p.add_argument('--call', required=True)
    p.add_argument('--kill', action='store_true')
    p.add_argument('--kill-at', type=float, default=65)
    p.add_argument('--question', help='Submit one real host question through the existing conversation pipeline')
    p.add_argument('--location', default='current')
    p.add_argument('--capture', action='store_true', help='Save real OBS screenshots after camera transitions settle')
    p.add_argument('--fixed-camera', choices=['widescreen', 'full_face', 'ambient_listening'], help='Hold one camera mode for prop/scenery inspection')
    p.add_argument('--capture-props', action='store_true', help='Capture stable, newly visible prop contacts')
    p.add_argument('--wait-for-playout', type=float, default=0, help='Wait for an existing MOM presentation to finish before requesting the call')
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    n = NativeSession()
    receipt = {'character_id': args.character, 'call_id': args.call, 'session_dir': str(n.session),
               'transport': 'MOM INK localhost overlay -> authenticated native worker',
               'physical_microphone': False, 'playback_acknowledgements': 'Only real Program emits them', 'samples': []}

    def capture(label):
        target = args.output.with_name(args.output.stem + '-' + label + '.png').resolve()
        request_file = args.output.with_name(args.output.stem + '-capture-request.json').resolve()
        request_file.write_text(json.dumps({'requestType': 'SaveSourceScreenshot', 'requestData': {
            'sourceName': 'Bestiary Calls', 'imageFormat': 'png', 'imageFilePath': str(target),
            'imageWidth': 1920, 'imageHeight': 1080}}), encoding='utf-8')
        node = Path(os.environ['ProgramFiles']) / 'nodejs/node.exe'
        subprocess.run([str(node), str(Path(__file__).with_name('obs-control.mjs')), str(request_file)],
                       check=True, timeout=15, capture_output=True)
        receipt.setdefault('obs_screenshots', {})[label] = str(target)

    def save():
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(receipt, indent=2), encoding='utf-8')

    def event(action):
        body = {'event': 'character_call.' + action, 'character_id': args.character, 'call_id': args.call}
        if action == 'incoming': body['location_id'] = args.location
        req = urllib.request.Request('http://127.0.0.1:8778/api/character-call', data=json.dumps(body).encode(),
            headers={'Content-Type': 'application/json', 'Origin': 'http://127.0.0.1:8778'})
        until=time.monotonic()+args.wait_for_playout
        waiting=False
        while True:
            try:
                with urllib.request.urlopen(req, timeout=30) as r: return json.load(r)
            except urllib.error.HTTPError as error:
                detail=error.read().decode('utf-8',errors='replace')
                if action!='incoming' or error.code!=409 or 'MOM is presenting' not in detail or time.monotonic()>=until:
                    raise RuntimeError(str(error)+': '+detail) from error
                if not waiting: print('Waiting for the current MOM presentation to finish.',flush=True);waiting=True
                time.sleep(1)

    start = time.monotonic()
    event('incoming')
    receipt['playout_wait_seconds']=round(time.monotonic()-start,3)
    start=time.monotonic()
    print('Requested incoming call through MOM INK.', flush=True)
    deadline = start + 300
    while time.monotonic() < deadline:
        call = n.request('/v1/character-call/status')
        if call['status'] == 'incoming': break
        if call['status'] == 'error': raise RuntimeError(call.get('error'))
        time.sleep(.5)
    else: raise TimeoutError('Caller never became ready')
    receipt['preparation_seconds'] = round(time.monotonic() - start, 3)
    receipt['incoming'] = call
    # Verify the real player has spoken the introduction and started its tone.
    log = Path(os.environ['USERPROFILE']) / 'AppData/LocalLow/MYR5/Bestiary Studio/Player.log'
    until = time.monotonic() + 15
    while time.monotonic() < until:
        text = log.read_text(encoding='utf-8', errors='replace') if log.is_file() else ''
        if 'Bestiary ringtone started character=' + args.character + ' call=' + args.call in text: break
        time.sleep(.25)
    receipt['named_introduction_played'] = 'Bestiary MOM introduction completed call=' + args.call in text
    receipt['ringtone_played'] = 'Bestiary ringtone started character=' + args.character + ' call=' + args.call in text
    if args.capture: capture('incoming')
    event('answer')
    connected = time.monotonic()
    print('Answered in the real Program; beginning camera and prop observation.', flush=True)
    modes = [(5, 'full_face'), (18, 'widescreen'), (30, 'ambient_listening')]
    captures = [(14, 'full-face'), (24, 'widescreen'), (40, 'ambient')]
    if args.fixed_camera:
        n.command('set_camera_mode', value=args.fixed_camera)
        modes = []
        captures = [(14, args.fixed_camera), (40, args.fixed_camera + '-later')]
    prop_seen, prop_pending, prop_since = set(), None, 0
    last_count = -1
    max_count = 0
    asked = False
    while time.monotonic() - connected < 135:
        state = n.request('/v1/state')
        call = state['character_call']
        elapsed = time.monotonic() - connected
        receipt['samples'].append({'seconds': round(elapsed, 2), 'status': call['status'],
            'camera': state['call_camera_mode'], 'emotion': state['emotion'], 'reply_status': state['reply_status'],
            'heard_turn_count': state['heard_turn_count'], 'turn_id': state['turn_id'],
            'reply_text': state['reply_text'], 'last_error_code': state['last_error_code'],
            'prop': call.get('prop'), 'aside': call.get('prop_interruption')})
        if state['heard_turn_count'] != last_count:
            last_count = state['heard_turn_count']
            print('Real heard count:', last_count, 'elapsed', round(elapsed, 1), flush=True)
        max_count = max(max_count, state['heard_turn_count'])
        if call['status'] == 'ended':
            receipt['ended'] = call
            receipt['active_seconds'] = round(elapsed, 3)
            break
        if modes and elapsed >= modes[0][0]:
            _, mode = modes.pop(0)
            n.command('set_camera_mode', value=mode)
            print('Camera:', mode, flush=True)
        if args.capture and captures and elapsed >= captures[0][0]:
            _, label = captures.pop(0)
            capture(label)
        prop = call.get('prop')
        contact = (prop.get('id'), prop.get('hand')) if prop else None
        if contact != prop_pending:
            prop_pending, prop_since = contact, elapsed
        if args.capture and args.capture_props and contact and contact not in prop_seen and elapsed-prop_since >= 1:
            capture('prop-' + str(contact[0]) + '-' + str(contact[1]))
            prop_seen.add(contact)
            receipt.setdefault('prop_contacts_captured', []).append(prop)
        if args.question and not asked and elapsed >= 25:
            receipt['host_question'] = args.question
            n.command('interrupt')
            receipt['host_question_submission'] = n.command('submit_text', text=args.question)
            asked = True
            print('Submitted real host question.', flush=True)
        if args.kill and elapsed >= args.kill_at:
            n.request('/v1/performance', {'host_speaking': True, 'session_id': state['session_id']}, 'PUT')
            state = n.request('/v1/state')
            wav = Path(__file__).resolve().parents[1] / 'production/phase2-native/mom-hang-up-fixture.wav'
            headers = {**n.headers, 'Content-Type': 'audio/wav', 'X-Session-Id': state['session_id'],
                       'X-Character-Id': state['active_character_id'], 'X-Turn-Id': str(state['turn_id']),
                       'X-Sequence': str(state['sequence'])}
            req = urllib.request.Request(n.info['base_url'] + '/v1/audio/transcribe', data=wav.read_bytes(), headers=headers)
            with urllib.request.urlopen(req, timeout=60) as r: receipt['actual_asr_kill'] = json.load(r)
            print('Actual local ASR kill result:', receipt['actual_asr_kill'], flush=True)
            args.kill = False
        save()
        time.sleep(.5)
    else:
        event('end')
        raise RuntimeError('Call exceeded its maximum duration')
    receipt['events'] = n.request('/v1/character-call/events')['events']
    receipt['program_log'] = log.read_text(encoding='utf-8', errors='replace')
    # End clears the live session counters; use evidence observed while active.
    receipt['heard_turn_count_max'] = max_count
    receipt['success'] = receipt.get('ended', {}).get('reason') in {'character_goodbye', 'host_hangup_phrase'} and max_count > 0
    save()
    if not receipt['success']: raise RuntimeError('Native call verification failed')
    print('Verified clean native call end:', receipt['ended']['reason'], flush=True)


if __name__ == '__main__': main()
