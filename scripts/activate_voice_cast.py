"""Add the reviewed recorded cast to a running local Director without replacing callers."""
import argparse
import json
from pathlib import Path
import urllib.request
from urllib.parse import urlparse


def activate(manifest_path, session_dir):
    manifest=json.loads(Path(manifest_path).read_text(encoding='utf-8'))
    session=Path(session_dir)
    base=json.loads((session/'runtime.json').read_text(encoding='utf-8'))['base_url'].rstrip('/')
    parsed=urlparse(base)
    if parsed.scheme!='http' or parsed.hostname not in {'127.0.0.1','localhost','::1'}:
        raise ValueError('Director session must use local loopback HTTP')
    token=(session/'token').read_text(encoding='utf-8').strip()
    added=[]
    for row in manifest['callers']:
        if row.get('reviewed') is not True:raise ValueError('Caller has not been reviewed')
        body=json.dumps({key:row[key] for key in ['derivative_id','persona','reviewed']}).encode()
        request=urllib.request.Request(base+'/v1/art/add-caller',data=body,
          headers={'Content-Type':'application/json','Authorization':'Bearer '+token})
        with urllib.request.urlopen(request,timeout=60) as response:value=json.load(response)
        if value.get('canonical_id')!=row['canonical_id']:raise ValueError('Imported caller identity mismatch')
        added.append(value)
        print(row['canonical_id'],value['character_id'],flush=True)
    return added


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest',type=Path,default=Path(__file__).resolve().parents[1]/'packages/voice-cast.json')
    parser.add_argument('--session-dir',type=Path,required=True,help='Director session containing runtime.json and token')
    parser.add_argument('--report',type=Path)
    args=parser.parse_args()
    added=activate(args.manifest,args.session_dir)
    if args.report:args.report.write_text(json.dumps({'imported':len(added),'callers':added},indent=2),encoding='utf-8')
    print('Imported',len(added),'reviewed callers; existing callers retained.')

if __name__=='__main__':main()
