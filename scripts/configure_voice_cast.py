"""Measured selections for the recorded cast. Original catalog pixels stay immutable."""
import json
from pathlib import Path
import sys
from PIL import Image

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'worker'))
from art_derivatives import import_custom_source

def main():
    root=ROOT/'assets/bestiary';work=ROOT/'production/voice-intake-20261117'
    catalog=json.loads((root/'catalog.json').read_text())['assets']
    selected=json.loads((work/'selected-voiced-sheets.json').read_text())
    book={x['id']:x for x in json.loads((work/'recording-book.json').read_text())['characters']}
    layouts=[]
    # x,y,width,height on the existing sheet; no inferred unseen view.
    data={
      'P-011':([3,117,475,857],[211,293,184,94],[283,419,94,47],'human'),
      'P-016':([7,157,378,680],None,[80,464,238,35],'creature'),
      'P-017':([24,121,384,642],[201,261,98,69],[229,379,57,32],'human'),
      'P-018':([33,103,358,662],[199,291,112,83],[271,397,39,23],'creature'),
      'P-019':([12,119,410,545],[117,219,156,66],[161,299,74,26],'creature'),
      'P-020':([2,114,464,781],[174,315,116,81],[130,411,139,104],'creature'),
      'P-038':([13,121,363,565],[143,188,65,63],[145,265,70,58],'human'),
      'P-039':([389,461,214,234],[458,549,82,30],[465,584,46,17],'creature'),
      'P-073':([0,56,365,471],[167,204,88,48],[172,256,98,32],'creature'),
      'R-001':([10,78,437,657],[224,269,98,64],[240,342,59,65],'creature'),
      'R-005':([0,96,440,634],[181,233,133,82],[204,341,76,85],'creature'),
      'R-006':([0,104,510,596],[203,305,109,59],[230,373,57,58],'creature'),
      'R-007':([4,100,526,548],[199,277,113,73],[248,349,53,30],'creature'),
      'R-008':([0,100,412,535],[139,175,143,81],[173,278,68,22],'creature'),
      'R-009':([0,97,455,612],[198,226,114,77],[204,303,87,30],'creature'),
      'R-010':([0,102,447,573],[194,171,118,72],[195,255,89,37],'creature'),
      'R-012':([0,91,455,580],[186,205,111,75],[208,322,70,33],'human'),
      'R-014':([1,65,380,532],[185,200,100,54],[157,300,101,30],'creature'),
      'R-015':([6,72,351,535],[127,201,88,69],[140,268,59,39],'creature'),
      'R-016':([0,75,390,489],[150,211,105,70],[182,282,62,55],'creature'),
      'R-019':([4,59,365,510],[151,126,85,73],[150,229,67,67],'human'),
    }
    for cid,(body,eyes,mouth,kind) in data.items():
        source=next(x for x in selected if x['canonical_id']==cid)
        l={'canonical_id':cid,'source_id':source['source_id'],'source_asset_id':source['asset_id'],
           'source_dimensions':[source['width'],source['height']],'body_crop_px':body,
           'eye_pair_px':eyes,'mouth_px':mouth,'character_type':kind,'jaw_gain':.12,
           'eye_pair_poses':{},'review_note':'Existing supplied sheet, front key art. Original eyes use runtime emotion controls; no replacement design or invented views.'}
        if cid=='P-016':l.update(left_eye_px=[106,365,69,74],right_eye_px=[220,365,71,74],jaw_gain=.04)
        if cid in ['P-039','R-008','R-009','R-014']:l['jaw_gain']=0
        if cid in ['P-011','P-017']:l['use_human_mouth_library']=True
        if cid in ['R-014','R-015','R-016','R-019']:l['body_mask']={'color':[255,235,180],'tolerance':100}
        if cid=='R-007':l['body_mask']={'erase_rects':[[0,542/548,1,6/548]]}
        if cid=='R-006':l['body_mask']={'erase_rects':[[495/510,0,15/510,1],[487/510,355/596,23/510,40/596]]}
        if cid=='R-009':l['body_mask']={'erase_rects':[[440/455,0,15/455,1],[410/455,405/612,45/455,207/612]]}
        if cid=='R-014':l['body_mask']['erase_rects']=[[370/380,0,10/380,270/532],[376/380,0,4/380,1]]
        if cid=='R-016':l['body_mask']['erase_rects']=[[372/390,0,18/390,177/489],[370/390,265/489,20/390,224/489],[384/390,0,6/390,1],[377/390,245/489,13/390,15/489]]
        layouts.append(l)
    # These four earlier individual sheets use a different design (or have no individual sheet).
    # Register exact board crops with explicit provenance, leaving original boards/catalog unchanged.
    crops=[
      ('P-021','S224',[855,528,369,473],[1010,669,82,64],[979,741,120,70]),
      ('P-022','S224',[1184,499,351,501],[1360,656,88,45],[1330,720,107,54]),
      ('P-023','S222',[550,0,380,496],[726,102,114,48],[772,151,40,27]),
      ('P-028','S222',[585,511,388,484],[738,576,94,65],[750,648,100,43]),
      ('P-029','S222',[893,511,383,484],[1094,562,85,56],[1134,641,80,38]),
      ('P-030','S222',[1267,515,268,480],[1304,608,82,69],[1330,696,51,33]),
      ('P-118','S209',[597,510,322,394],[724,528,82,48],[760,570,47,48]),
    ]
    provenance=[]
    for cid,sid,box,eyes,mouth in crops:
        source=next(x for x in catalog if x['source_id']==sid and '_Source_Boards' in x['source_path'])
        x,y,w,h=box;target=work/'board-crops'/f'{cid}-{sid}.png';target.parent.mkdir(exist_ok=True)
        Image.open(root/source['source_path']).crop((x,y,x+w,y+h)).save(target)
        custom=import_custom_source(root,target,book[cid]['title'])
        custom.update(canonical_id=cid,identity_status='verified',source_id=sid+'-'+cid,
          provenance={'source_asset_id':source['asset_id'],'source_sha256':source['sha256'],
                      'source_path':source['source_path'],'crop_px':box,'exact_source_pixels':True})
        path=root/'custom/catalog.json';cat=json.loads(path.read_text());cat['assets']=[custom if a['asset_id']==custom['asset_id'] else a for a in cat['assets']];path.write_text(json.dumps(cat,indent=2),encoding='utf-8')
        rel=lambda b:[b[0]-x,b[1]-y,b[2],b[3]]
        layouts.append({'canonical_id':cid,'source_id':custom['source_id'],'source_asset_id':custom['asset_id'],
          'source_dimensions':[w,h],'body_crop_px':[0,0,w,h],'eye_pair_px':rel(eyes),
          'mouth_px':rel(mouth),'jaw_gain':.08 if cid!='P-023' else 0,'character_type':'creature',
          'eye_pair_poses':{},'review_note':'Exact matching design from supplied reference board; original source crop and hash recorded. No individual matching design was available.'})
        provenance.append({'canonical_id':cid,**custom})
        if cid=='P-021':layouts[-1]['body_mask']={'tolerance':28,'erase_rects':[[0,410/473,35/369,55/473]]}
    (work/'verified-board-crops.json').write_text(json.dumps(provenance,indent=2),encoding='utf-8')
    (work/'rig-layouts-cast.json').write_text(json.dumps(layouts,indent=2),encoding='utf-8')
    # The earlier whole-expression cutouts leave remnants of the underlying eyebrows.
    # Bind source eye geometry instead; keep the measured originals in revision history.
    p=work/'rig-layouts-primary.json';primary=json.loads(p.read_text())
    for l in primary:
        l['eye_pair_poses']={}
        l['review_note']='Matching supplied design. Original source eyes animated by runtime openness/tilt; whole-expression overlays rejected during visual QA.'
        l['mouth_open_crop_px']=None
    p.write_text(json.dumps(primary,indent=2),encoding='utf-8')
    print('Configured',len(layouts),'cast layouts plus',len(primary),'primary layouts')

if __name__=='__main__':main()
