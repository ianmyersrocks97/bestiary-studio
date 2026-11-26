"""Enroll Ian's two supplied performances and optionally bind the native Director."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import secrets
import urllib.parse

from enroll_character_voices import request
from activate_voice_cast import activate

ROOT=Path(__file__).resolve().parents[1]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--voicebox',default='http://127.0.0.1:17493')
    parser.add_argument('--session-dir',type=Path)
    args=parser.parse_args()
    book=json.loads((ROOT/'packages/featured-voices.json').read_text(encoding='utf-8'))
    voices={row['id']:row for row in book['characters']}
    if set(voices)!={'P-001','P-002'} or len(book['references'])!=2:
        raise ValueError('Expected the two supplied featured performances')
    existing=request(args.voicebox,'/profiles')
    report={'schema_version':1,'backend':args.voicebox,'profiles':[]}
    out=ROOT/'production/featured-callers-20261117/enrolled-profiles.json'
    for ref in book['references']:
        cid=ref['canonical_id']; source=(ROOT/ref['reference_path']).resolve()
        if not source.is_relative_to((ROOT/'packages/voice-references').resolve()):
            raise ValueError('Reference must be packaged source speech')
        audio=source.read_bytes()
        if hashlib.sha256(audio).hexdigest()!=ref['reference_sha256']:
            raise ValueError('Reference hash changed: '+cid)
        voice=voices[cid]; name='Bestiary '+cid+' - '+voice['title']
        description='Ian supplied featured caller recording. reference-sha256='+ref['reference_sha256']
        profile=next((p for p in existing if p.get('name')==name and p.get('description')==description),None)
        if profile is None:
            profile=request(args.voicebox,'/profiles',{'name':name,'description':description,
                'language':'en','voice_type':'cloned','default_engine':'qwen',
                'personality':('You are '+voice['title']+'. '+' '.join(voice['voice_card'].values()))[:2000]})
        pid=str(profile['id']); route='/profiles/'+urllib.parse.quote(pid,safe='')+'/samples'
        samples=request(args.voicebox,route)
        if not samples:
            boundary='----BestiaryFeatured'+secrets.token_hex(16)
            body=(f'--{boundary}\r\nContent-Disposition: form-data; name="reference_text"\r\n\r\n'
                  f'{ref["reference_text"]}\r\n--{boundary}\r\n'
                  'Content-Disposition: form-data; name="file"; filename="reference.wav"\r\n'
                  'Content-Type: audio/wav\r\n\r\n').encode()+audio+f'\r\n--{boundary}--\r\n'.encode()
            samples=[request(args.voicebox,route,body,{'Content-Type':'multipart/form-data; boundary='+boundary})]
        report['profiles'].append({'canonical_id':cid,'character_id':ref['character_id'],'name':ref['name'],
            'profile_id':pid,'reference_sha256':ref['reference_sha256'],'sample_ids':[s['id'] for s in samples]})
        out.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
        print(cid,'voice enrolled',flush=True)
    if args.session_dir:
        activate(ROOT/'packages/featured-callers.json',args.session_dir)
        session=args.session_dir
        base=json.loads((session/'runtime.json').read_text())['base_url']
        headers={'Authorization':'Bearer '+(session/'token').read_text().strip()}
        for row in report['profiles']:
            request(base,'/v1/settings',{'character_id':row['character_id'],'voice_profile_id':row['profile_id']},headers,'PUT')
        report['director_bound']=True
        out.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
        print('Both source callers bound; prior voice mappings retained.',flush=True)


if __name__=='__main__': main()
