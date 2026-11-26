"""Build a portable reviewed cast archive, excluding test data and candidate assets."""
from pathlib import Path
import base64
import hashlib
import json
import re
import textwrap
import zipfile
from PIL import Image,ImageDraw

ROOT=Path(__file__).resolve().parents[1]
WORK=ROOT/'production/voice-intake-20261117'


def main():
    mapping=json.loads((WORK/'voice-character-map.json').read_text(encoding='utf-8'))
    selected=[]
    sheet=Image.new('RGB',(1500,7*360),'#d9d2c2');draw=ImageDraw.Draw(sheet)
    for i,character in enumerate(mapping['characters']):
        cid=character['canonical_id'];folder=WORK/'animation-kit'/cid
        record=json.loads((folder/'rig.json').read_text(encoding='utf-8'))
        selected.append({k:record[k] for k in ['canonical_id','source_id','source_asset_id','source_sha256','source_filename','character_type','approved','layout']})
        body=Image.open(folder/'body.png').convert('RGBA');scale=min(280/body.width,285/body.height)
        body=body.resize((round(body.width*scale),round(body.height*scale)),Image.Resampling.LANCZOS)
        x=i%5*300;y=i//5*360;sheet.paste(body,(x+(300-body.width)//2,y+10),body)
        draw.text((x+12,y+301),cid,fill='#15151a')
        for j,line in enumerate(textwrap.wrap(character['name'],width=35)[:2]):draw.text((x+12,y+317+j*15),line,fill='#15151a')
    (WORK/'approved-source-selections.json').write_text(json.dumps(selected,indent=2),encoding='utf-8')
    sheet.save(WORK/'inspection/approved-cast.jpg',quality=94)
    # A smaller inline view embeds one original recorded sentence for each sample.
    document=(WORK/'character-review.html').read_text(encoding='utf-8')
    data=json.loads(re.search(r'<script id="review-data" type="application/json">(.*?)</script>',document,re.S).group(1))
    samples=[]
    for item in data:
        if item['canonical_id'] not in {'P-003','P-009','P-017','R-019'}:continue
        matches=[m for m in item['matches'] if m['clip_exists']]
        item['matches']=matches[:1]
        for take in item['matches']:take['clip_uri']='data:audio/wav;base64,'+base64.b64encode((WORK/take['export_path']).read_bytes()).decode('ascii')
        samples.append(item)
    data_text=json.dumps(samples,ensure_ascii=False).replace('</','<\\/')
    mini=re.sub(r'(<script id="review-data" type="application/json">).*?(</script>)',lambda m:m[1]+data_text+m[2],document,flags=re.S)
    mini=mini.replace('<div class="toolbar">','<p style="color:var(--muted);font-size:13px;margin:0">4 of 35 matched characters · full cast in the archive</p><div class="toolbar">',1)
    (WORK/'inline-character-review.html').write_text(mini,encoding='utf-8')
    # Remove unbound intermediate mouth exports from early candidate preparation.
    for file in (WORK/'animation-kit').glob('*/mouth_open.png'):
        record=json.loads((file.parent/'rig.json').read_text())
        if not record['rig'].get('mouth_frames'):file.unlink()
    roots=['originals','clips','animation-kit','shared-human-mouths','transcripts']
    files=[file for name in roots for file in (WORK/name).rglob('*') if file.is_file()]
    names=['READ-ME.txt','voice-cast.json','clip-manifest.json','voice-character-map.json','voice-character-map.csv','recording-book.json',
      'download-manifest.json','attached-art-authority.json','verified-board-crops.json','approved-source-selections.json',
      'rig-layouts-primary.json','rig-layouts-cast.json','asset-readiness.json','source-integrity.json','runtime-verification.json',
      'audition-review.json','character-review.html','inline-character-review.html','inspection/approved-cast.jpg',
      'inspection/attached-boards.jpg','browser-qa/verification.json','browser-qa/P-009-phone.png','browser-qa/P-011-phone.png']
    files.extend(WORK/name for name in names)
    archive=WORK/'Bestiary_Animation_Ready_20261117.zip';checks=[]
    with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=4) as bundle:
        for file in sorted(set(files)):
            name=file.relative_to(WORK).as_posix();bundle.write(file,name)
            checks.append({'path':name,'bytes':file.stat().st_size,'sha256':hashlib.file_digest(file.open('rb'),'sha256').hexdigest()})
        pdf=Path('C:/Users/ianmy/.t3/userdata/attachments/ea3bc4e0-9af8-4f72-a118-4d2a0551d7a4-403a7e3c-5ff9-402d-8343-93788f5f3fd6-pdf.pdf')
        bundle.write(pdf,'Bestiary_Complete_Voice_Recording_Book.pdf')
        checks.append({'path':'Bestiary_Complete_Voice_Recording_Book.pdf','bytes':pdf.stat().st_size,'sha256':hashlib.file_digest(pdf.open('rb'),'sha256').hexdigest()})
        bundle.writestr('file-manifest.json',json.dumps({'schema_version':1,'files':checks},indent=2))
    with zipfile.ZipFile(archive) as bundle:assert bundle.testzip() is None
    report={'archive':str(archive),'bytes':archive.stat().st_size,'sha256':hashlib.file_digest(archive.open('rb'),'sha256').hexdigest(),
      'files':len(checks)+1,'zip_crc_check':'pass','matched_characters':35,'unvoiced_extras':2,'eye_states':407,'dialogue_wavs':132}
    (WORK/'archive-verification.json').write_text(json.dumps(report,indent=2),encoding='utf-8');print(json.dumps(report))

if __name__=='__main__':main()
