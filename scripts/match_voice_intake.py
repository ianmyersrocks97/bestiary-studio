"""Match performance content to canonical script text, never speaker identity."""
from __future__ import annotations

import argparse
import json
import re
import subprocess
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path


STOP = set('the a an and or but to of in my i you your it is as for that this with on be have has from by so are was we me its at when which can not'.split())


def tokens(text):
    return re.findall(r"[a-z0-9]+(?:'[a-z]+)?", text.lower().replace('\u2019', "'"))


def flatten(doc):
    result=[]
    for segment in doc['segments']:
        for word in segment['words']:
            for value in tokens(word['word']):
                result.append({'value':value,'start':word['start'],'end':word['end']})
    return result


def match_phrase(expected, words):
    target=tokens(expected)
    actual=[w['value'] for w in words]
    if len(target)<7:return None
    counts=Counter(actual)
    anchors=sorted([(counts[t],i,t) for i,t in enumerate(target) if t not in STOP and counts[t]],key=lambda x:x[0])[:4]
    starts=set()
    for count,offset,token in anchors:
        if count>50:continue
        for i,value in enumerate(actual):
            if value==token:
                for delta in [-4,-2,0,2,4]:starts.add(max(0,i-offset+delta))
    best=None
    for start in starts:
        for delta in [-6,-3,0,3,6,10]:
            end=min(len(actual),start+len(target)+delta)
            if end<=start:continue
            matcher=SequenceMatcher(None,target,actual[start:end],autojunk=False)
            score=matcher.ratio()
            if best is None or score>best[0]:
                blocks=[x for x in matcher.get_matching_blocks() if x.size]
                if not blocks:continue
                matched=sum(x.size for x in blocks)
                first=start+blocks[0].b;last=start+blocks[-1].b+blocks[-1].size-1
                best=(score,first,last,matched)
    if best is None or best[0]<.58 or best[3]/len(target)<.60:return None
    score,first,last,matched=best
    # Out-of-order/hallucinated word clocks cannot become an export range.
    start,end=words[first]['start'],words[last]['end']
    if not 1.0<=end-start<=65:return None
    return {'score':round(score,4),'start_seconds':max(0,round(start-.12,3)),
        'end_seconds':round(end+.18,3),'matched_words':matched,'script_words':len(target),
        'recognized_text':' '.join(actual[first:last+1]),
        'status':'script_match' if score>=.74 else 'review_match'}


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--work',type=Path,required=True)
    p.add_argument('--export',action='store_true')
    args=p.parse_args()
    book=json.loads((args.work/'recording-book.json').read_text(encoding='utf-8'))
    downloads=json.loads((args.work/'download-manifest.json').read_text(encoding='utf-8'))['recordings']
    transcript_docs=[json.loads(x.read_text(encoding='utf-8')) for x in (args.work/'transcripts').glob('*.json')]
    sources=[(doc,flatten(doc)) for doc in transcript_docs]
    rows=[]
    for character in book['characters']:
        matches=[]
        for code in ['L1','L2','L3','OUT']:
            phrase=character['clips'][code]['spoken_text']
            for doc,words in sources:
                result=match_phrase(phrase,words)
                if result:
                    matches.append({'clip_code':code,'source_filename':doc['source_filename'],
                        'source_sha256':doc['source_sha256'],'script_text':' '.join(phrase.split()),**result})
        strong=[m for m in matches if m['status']=='script_match']
        # One strong full sentence or two independent medium matches establish a candidate identity.
        identity='script_verified' if strong else 'review_needed' if len(matches)>=2 else 'no_script_match'
        if matches:
            rows.append({'canonical_id':character['id'],'name':character['title'],'identity_status':identity,
                'speaker_person_identity':'not inferred','matches':matches})
        print(character['id'],len(matches),identity,flush=True)
    report={'schema_version':1,'book_sha256':book['pdf_sha256'],
        'matching_method':'Timestamped local ASR matched to distinctive supplied script sentences; no real-person voice identification.',
        'limitations':'ASR word clocks and text matches require edit review. Nonverbal emotion sounds and spoken production notes are not automatically labeled as finished character clips.',
        'recordings':downloads,'characters':rows}
    (args.work/'voice-character-map.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    if args.export:
        clips=args.work/'clips';clips.mkdir(exist_ok=True)
        for character in rows:
            if character['identity_status']!='script_verified':continue
            for code in ['L1','L2','L3','OUT']:
                candidates=[x for x in character['matches'] if x['clip_code']==code and x['status']=='script_match']
                if not candidates:continue
                match=max(candidates,key=lambda x:x['score'])
                dest=clips/character['canonical_id']/(character['canonical_id']+'_'+code+'.wav')
                dest.parent.mkdir(exist_ok=True)
                subprocess.run(['ffmpeg','-nostdin','-y','-v','error','-ss',str(match['start_seconds']),
                    '-i',str(args.work/'originals'/match['source_filename']),'-t',str(round(match['end_seconds']-match['start_seconds'],3)),
                    '-ar','24000','-ac','1','-c:a','pcm_s16le',str(dest)],check=True)
                match['export_path']=str(dest.relative_to(args.work)).replace('\\','/')
        (args.work/'voice-character-map.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps({'matched_characters':len(rows),'verified':sum(x['identity_status']=='script_verified' for x in rows)}))


if __name__=='__main__':main()
