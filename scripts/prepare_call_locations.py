from pathlib import Path
import json, sys, hashlib
from PIL import Image, ImageDraw
import numpy as np
import cv2
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'worker'))
from art_catalog import SCENE_SECTIONS

def environment_for(canonical_id):
    value=canonical_id.casefold()
    return 'interior' if (value.startswith(('interior_','i-','georgian spa hotel room -','bridge engineers workroom -')) or value=='london parliamentary office') else 'exterior'

def main():
    root=ROOT/'assets'/'bestiary'; catalog=json.loads((root/'catalog.json').read_text(encoding='utf8')); assets={a['asset_id']:a for a in catalog['assets']}
    defaults={'D_Sky_Ceiling':(0,0,1,.25,.08),'A_Background':(0,.14,1,.72,.3),'C_Ground_Floor':(0,.82,1,.18,.75),'B_Foreground_Sides':(0,.72,1,.28,1.1)}
    count=0
    for s in catalog['scenes']:
        if not s['complete']: continue
        target=root/'locations'/s['scene_id']/'manifest.json'
        if target.exists(): continue
        layers=[]
        for role in SCENE_SECTIONS:
            a=assets[s['sections'][role]]; x,y,w,h,t=defaults[role]
            layers.append(dict(section=role,artifact_id=a['asset_id'],url='/v1/art/file/'+a['asset_id'],x=x,y=y,w=w,h=h,travel=t,source=dict(asset_id=a['asset_id'],path=a['source_path'],sha256=a['sha256'])))
        manifest=dict(schema_version=1,scene_id=s['scene_id'],name=s['display_name'],canonical_id=s['canonical_id'],source_id=s['source_id'],environment=environment_for(s['canonical_id']),layers=layers,foreground=[])
        target.parent.mkdir(parents=True,exist_ok=True); target.write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf8'); count+=1
    print(f'Created {count} manifests')

def prepare_crops():
    root=ROOT/'assets'/'bestiary'; report=[]
    for manifest in sorted((root/'locations').glob('*/manifest.json')):
        data=json.loads(manifest.read_text(encoding='utf8'))
        background=next(x for x in data['layers'] if x['section']=='A_Background')
        with Image.open(root/background['source']['path']) as bg:
            unlabelled = bg.width / bg.height < 1.6
        for layer in data['layers']:
            role=layer['section']
            source=root/layer['source']['path']
            with Image.open(source) as original:
                # The section badge is approximately 7.5% of board width high.
                # Cap the loss for unusually shallow panels; all clipping is recorded.
                cap=.34 if role=='A_Background' else .70
                top=0 if unlabelled else min(max(1,round(original.width*(.075 if role=='A_Background' else .105))),max(1,int(original.height*cap)))
                if role == 'B_Foreground_Sides': top=0
                box=(0,top,original.width,original.height) if unlabelled else (1,top,max(2,original.width-1),max(top+1,original.height-1))
                cropped=original.crop(box)
                if role == 'B_Foreground_Sides' and not unlabelled:
                    a=np.array(cropped.convert('RGBA')); rgb=a[:,:,:3].astype(int)
                    paper=(rgb[:,:,0]>190)&(rgb[:,:,1]>175)&(rgb[:,:,2]>140)&((rgb[:,:,0]-rgb[:,:,2])<85)&((rgb[:,:,0]-rgb[:,:,1])<45)
                    _,labels,_,_=cv2.connectedComponentsWithStats(paper.astype('uint8'),8)
                    edge=set(np.unique(np.concatenate((labels[0,:],labels[-1,:],labels[:,0],labels[:,-1])))); edge.discard(0)
                    a[:,:,3][np.isin(labels,list(edge))]=0
                    # Remove the printed badge and title only in the top-left header area.
                    a[:min(a.shape[0],round(original.width*.105)), :min(a.shape[1],round(original.width*.64)), 3]=0
                    cropped=Image.fromarray(a)
                    layer['processing']='edge_connected_paper_v1'
                else:
                    layer.pop('processing',None)
                rel=f"locations/{data['scene_id']}/{role}.png"; target=root/rel
                cropped.save(target)
                layer.update(artifact_id=f"location_{data['scene_id']}_{role}",url=f"/v1/art/file/location_{data['scene_id']}_{role}",file=rel,sha256=hashlib.sha256(target.read_bytes()).hexdigest(),source_crop=list(box),crop_note=('Unlabelled source preserved in full; B may be opaque.' if unlabelled else 'Intentional header/border removal; original artwork overlapping the title or panel edges may be clipped.'))
                report.append(dict(scene_id=data['scene_id'],name=data['name'],section=role,source_size=list(original.size),crop=list(box),top_fraction=round(top/original.height,4)))
        manifest.write_text(json.dumps(data,indent=2,ensure_ascii=False)+'\n',encoding='utf8')
    dest=ROOT/'production'/'phase2-locations'; dest.mkdir(parents=True,exist_ok=True)
    (dest/'crop-readiness.json').write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n',encoding='utf8')
    print(f'Prepared {len(report)} source-pixel layer crops across {len(report)//4} scenes')
def contact_sheets():
    root=ROOT/'assets'/'bestiary'; manifests=sorted((root/'locations').glob('*/manifest.json'))
    dest=ROOT/'production'/'phase2-locations'/'audit'; dest.mkdir(parents=True,exist_ok=True)
    for start in range(0,len(manifests),24):
        canvas=Image.new('RGB',(1200,24*95),'#777'); draw=ImageDraw.Draw(canvas)
        for n,path in enumerate(manifests[start:start+24]):
            data=json.loads(path.read_text(encoding='utf8')); y=n*95
            draw.text((3,y+2),f"{start+n+1}: {data['name'][:28]} {data['scene_id']}",fill='white')
            images={l['section']:Image.open(root/l['file']).convert('RGBA') for l in data['layers']}
            for j,role in enumerate(('A_Background','B_Foreground_Sides','C_Ground_Floor','D_Sky_Ceiling')):
                im=images[role]; im.thumbnail((190,65)); x=230+j*195
                canvas.paste(im,(x,y+22),im)
            # A readable layer composite for audit only; native staging controls geometry.
            comp=Image.new('RGBA',(170,65),(110,110,110,255))
            for role in ('D_Sky_Ceiling','A_Background','C_Ground_Floor','B_Foreground_Sides'):
                im=images[role].copy(); im.thumbnail((170,65)); comp.alpha_composite(im,((170-im.width)//2,0 if role=='D_Sky_Ceiling' else 65-im.height))
            canvas.paste(comp.convert('RGB'),(1015,y+22))
        canvas.save(dest/f"locations-{start+1:03d}-{min(start+24,len(manifests)):03d}.jpg",quality=88)
    print(f'Audited {len(manifests)} manifests in {(len(manifests)+23)//24} contact sheets')

if __name__=='__main__':
    main()
    if '--prepare-crops' in sys.argv: prepare_crops()
    if '--contact-sheets' in sys.argv: contact_sheets()
