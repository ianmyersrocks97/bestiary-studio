"""Validate and package recorded character rigs without touching the native runtime."""
from pathlib import Path
import csv
import hashlib
import json
import shutil
import sys
import wave
import uuid

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'worker'))
from art_rig import load_rigs
from art_derivatives import resolve_artifact
from art_runtime import create_art_runtime
from shared_mouths import resolve_library


def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def write(path,value):path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(value,indent=2,ensure_ascii=False),encoding='utf-8')


def main():
    work=ROOT/'production/voice-intake-20261117';root=ROOT/'assets/bestiary'
    voices=json.loads((work/'voice-character-map.json').read_text(encoding='utf-8'))
    book=json.loads((work/'recording-book.json').read_text(encoding='utf-8'))
    indexed={c['id']:c for c in book['characters']}
    rigs={r['derivative_id']:r for r in load_rigs(root)}
    callers=[];audio=[]
    for character in voices['characters']:
        cid=character['canonical_id'];record=json.loads((work/'animation-kit'/cid/'rig.json').read_text(encoding='utf-8'))
        body=record['body'];rig=rigs[body['derivative_id']]
        assert record['approved'] and rig['reviewed'] and not body['boundary_touch'],cid
        assert digest(resolve_artifact(root,body['derivative_id']))==body['sha256']
        assert record['character_type']=='human' or not rig.get('mouth_library_id'),cid
        assert record['rig']['rig_id']==rig['rig_id']
        em=json.loads((work/'animation-kit'/cid/'emotions/manifest.json').read_text())
        assert len(em['emotions'])==11 and em['source_body_sha256']==body['sha256'],cid
        for emotion in em['emotions']:
            assert (work/'animation-kit'/cid/'emotions'/(emotion['emotion']+'.png')).exists()
        takes=[]
        for match in character['matches']:
            if not match.get('export_path'):continue
            path=work/match['export_path']
            with wave.open(str(path),'rb') as wav:
                assert wav.getnchannels()==1 and wav.getsampwidth()==2 and wav.getframerate()==24000
                duration=wav.getnframes()/wav.getframerate()
            take={key:match[key] for key in ['clip_code','source_filename','source_sha256','start_seconds','end_seconds','score','script_text','export_path']}
            take.update(canonical_id=cid,name=character['name'],sha256=digest(path),duration_seconds=round(duration,4),sample_rate=24000,channels=1,audition_reviewed=False)
            takes.append(take);audio.append(take)
        assert takes,cid
        runtime_id=str(uuid.uuid5(uuid.NAMESPACE_DNS,'|'.join(['caller',cid,record['source_id'],body['derivative_id']])))
        persona=f"You are {character['name']}, the supplied fictional Bestiary satire character. Preserve this character's design and manner. "
        persona+='Voice direction: '+' '.join(indexed[cid]['voice_card'].values())
        callers.append({'canonical_id':cid,'name':character['name'],'source_id':record['source_id'],
          'source_asset_id':record['source_asset_id'],'source_sha256':record['source_sha256'],'character_id':runtime_id,
          'derivative_id':body['derivative_id'],'rig_id':rig['rig_id'],'character_type':record['character_type'],
          'persona':persona[:1200],'reviewed':True,'voice_identity_basis':'distinct supplied script text; person identity not inferred',
          'voice_takes':takes,'lip_sync_mode':rig['lip_sync_mode'],'mouth_library_id':rig.get('mouth_library_id','')})
        write(work/'animation-kit'/cid/'voice-takes.json',{'canonical_id':cid,'takes':takes,'nonverbal_reactions':'not automatically segmented or audition-approved'})
    assert len(callers)==35 and len(audio)==132
    manifest={'schema_version':1,'name':'Bestiary recorded cast 2026-11-17','callers':callers,
      'recording_count':len(voices['recordings']),'audio_clip_count':len(audio),'book_sha256':book['pdf_sha256'],
      'audio_root':'production/voice-intake-20261117','runtime_import':'scripts/activate_voice_cast.py --session-dir <Director session>',
      'audio_usage':'Audition/take library. These recorded lines do not create cloned or generated voices.'}
    write(ROOT/'packages/voice-cast.json',manifest);write(work/'voice-cast.json',manifest)
    write(work/'clip-manifest.json',{'schema_version':1,'clips':audio})
    columns=['canonical_id','name','clip_code','source_filename','start_seconds','end_seconds','score','export_path','sha256','audition_reviewed']
    with (work/'voice-character-map.csv').open('w',newline='',encoding='utf-8-sig') as stream:
        writer=csv.DictWriter(stream,fieldnames=columns,extrasaction='ignore');writer.writeheader();writer.writerows(audio)
    library=resolve_library(root,'human-existing-v1');mouthdir=work/'shared-human-mouths';mouthdir.mkdir(exist_ok=True)
    for frame in library['frames']:
        shutil.copyfile(resolve_artifact(root,frame['artifact_id']),mouthdir/(frame['viseme']+'.png'))
    write(mouthdir/'manifest.json',library)
    # Exercise the production registry code against a separate offline profile, then restart it.
    data=work/'runtime-validation';runtime=create_art_runtime(ROOT,data)
    runtime.bootstrap_demo()
    before={c['canonical_id'] for c in runtime.runtime_dto()['characters']}
    for caller in callers:runtime.add_caller(caller['derivative_id'],caller['persona'],True)
    saved=runtime.runtime_dto();restarted=create_art_runtime(ROOT,data).runtime_dto()
    assert {c['character_id'] for c in saved['characters']}=={c['character_id'] for c in restarted['characters']}
    after={c['canonical_id'] for c in restarted['characters']}
    assert set(c['canonical_id'] for c in callers)<=after and 'P-072' in after
    write(work/'runtime-verification.json',{'ok':True,'mode':'production registry code; isolated offline profile, no running player touched',
       'imported_cast':35,'preserved_chancellor':True,'registered_after_restart':len(restarted['characters']),
       'canonical_ids':sorted(after),'all_recorded_clips_decode':132,'all_recorded_cast_rigs':35,'all_recorded_cast_eye_states':385})
    notes={
      'schema_version':1,'matching_basis':'Script content and explicit spoken slates, no real-person voice identification.',
      'script_matched_characters':35,'complete_nonverbal_clip_sets':0,
      'slate_conflict':{'source':'2026_11_17_12_23_12.mp3','slate_seconds':[793.32,800.22],'spoken_slate':'Dr. Spinn',
         'dialogue_seconds':[805.4,846.05],'script_character':'P-038 The Goy Boy','reason':'All four distinctive spoken sentences match P-038 rather than P-032.'},
      'partial_or_improvised_takes':[
        {'canonical_id':'P-031','source':'2026_11_17_12_23_12.mp3','seconds':[739.54,789.7],'status':'explicit Narrative Ninja slate; whispered partial script needs audition'},
        {'canonical_id':'P-015','source':'a lot.mp3','seconds':[113.8,155.48],'status':'explicit Boris slate and improvised voice, no supplied full-sentence script match'}],
      'production_directions_only':[
        {'source':'a lot.mp3','seconds':[0.72,24.02],'characters':['P-010'],'direction':'wind/sandstorm'},
        {'source':'a lot.mp3','seconds':[74.19,113.8],'characters':['P-012','P-013','P-014'],'direction':'vacuum, wet noodle, Canadian sorry voice; mixed spoken examples and directions'}],
      'reaction_review':'ANG/SAD/LAUGH sounds remain in the seven untouched originals. ASR alone cannot establish their exact boundaries.'}
    write(work/'audition-review.json',notes)
    (work/'READ-ME.txt').write_text(
      'BESTIARY RECORDED CAST\n\n7 original Drive recordings, 41.75 minutes; remote SHA-256 verified.\n'
      '35 characters matched by distinctive lines from the supplied 144-character recording book.\n'
      '132 selected dialogue WAVs: 24 kHz mono PCM16. ASR timestamps need audition before final edits.\n'
      'animation-kit contains 35 matched characters plus President Trumpet and Orange Invader as two unvoiced extras.\n'
      'Each kit: transparent body.png, saved rig.json, 11 source-pixel eye emotion renders, source/clip metadata.\n'
      'These are 2D deformation rigs and emotion renders, with attached eyes/mouths; unseen views are not drawn.\n'
      'Human mouth reuse is selected for P-011 and P-017. Creature mouths retain their original shape.\n'
      'Open character-review.html for local cast/eye/audio review. Keep clips/ alongside it.\n'
      'voice-character-map.csv lists every selected take with source filename, timestamps and hash.\n'
      'audition-review.json records the Dr. Spinn / Goy Boy slate conflict, partial takes and reactions needing audition.\n'
      'For a running Director use scripts/activate_voice_cast.py --session-dir <Director session>.\n'
      'This adds all35 visual callers and preserves Chancellor. Recorded takes are an audition library; live voice synthesis is separate.\n',encoding='utf-8')
    print('Validated35 cast rigs,132 WAVs,385 eye states and36 persisted callers including Chancellor.')

if __name__=='__main__':main()
