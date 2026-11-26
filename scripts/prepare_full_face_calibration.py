"""Calibrate source-based mouth crops without changing source art or face rigs.

Crop bounds include the annotated speaking area with margin. Some artwork has
no visible mouth; its annotated speaking area is retained as an approximation.
Transparency and animation are audited separately by verify_call_framing.py.
"""
import json
from pathlib import Path
from PIL import Image
import cv2
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
NOTES={'P-004':'No distinct mouth; use nose/speaking area.', 'P-005':'No distinct mouth; use moustache/speaking area.', 'P-029':'Mouth follows snout silhouette; transparent pixels are unavoidable.', 'R-008':'No distinct mouth; use face/speaking area.', 'P-007':'No distinct mouth; use marked speaking area.', 'P-030':'No distinct mouth; use marked speaking area.', 'P-039':'No distinct mouth; use marked speaking area.', 'R-009':'No distinct mouth; use marked speaking area.', 'R-012':'Beard obscures any distinct mouth; use marked speaking area.', 'R-014':'No distinct mouth; use marked speaking area.'}

def main():
    assets=ROOT/'assets/bestiary'; package=ROOT/'packages/selfie-camera.json'
    catalog=json.loads(package.read_text()); cast=json.loads((ROOT/'packages/voice-cast.json').read_text())['callers']
    rigs={x['derivative_id']:x for x in json.loads((assets/'rigs/manifest.json').read_text())['rigs']}
    raw=json.loads((assets/'derivatives/manifest.json').read_text()); bodies={x['derivative_id']:x for x in (raw['derivatives'] if isinstance(raw,dict) else raw)}
    existing={x['canonical_id']:x for x in catalog['characters']}
    for c in cast:
        ident=c['canonical_id']; rig=rigs[c['derivative_id']]; mouth=rig['mouth']
        im=Image.open(assets/bodies[c['derivative_id']]['derivative_path']); w,h=im.size
        entry=existing.setdefault(ident,{'canonical_id':ident})
        # Retain the reviewed mouth center and its middle segment. Search
        # only opaque rectangles with a 5% motion guard; never displace the
        # target outside the central 60% of the frame to gain opacity.
        mx=(mouth[0]+mouth[2]/2)*w; my=(mouth[1]+mouth[3]/2)*h
        eyes=[r for r in (rig.get('left_eye'),rig.get('right_eye')) if r and r[2]>0 and r[3]>0]
        mouth_w=mouth[2]*w; mouth_h=mouth[3]*h
        eye_y=min((r[1]*h for r in eyes),default=my-mouth_h)
        desired=max(mouth_w*1.24*16/9, mouth_h*2.5, (my-eye_y)*1.65, 16)
        bad=np.asarray(im.convert('RGBA').getchannel('A'))<240
        integral=cv2.integral(bad.astype(np.uint8),sdepth=cv2.CV_32S)
        best=None
        for hh in range(int(min(desired,h)),7,-1):
            ww=max(2,round(hh*9/16)); gw=round(ww*1.05)+2; gh=round(hh*1.05)+2
            if gw>w or gh>h or ww < mouth_w*.4 or hh < mouth_h*.8: continue
            sums=integral[gh:,gw:]-integral[:-gh,gw:]-integral[gh:,:-gw]+integral[:-gh,:-gw]
            ys,xs=np.where(sums==0)
            if not len(xs): continue
            cxs=xs+gw/2; cys=ys+gh/2
            valid=(abs(cxs-mx)<=ww*.25)&(abs(cys-my)<=hh*.25)
            if not np.any(valid): continue
            ids=np.flatnonzero(valid); j=ids[np.argmin(((cxs[ids]-mx)/ww)**2+((cys[ids]-my)/hh+.08)**2)]
            best=(cxs[j],cys[j],ww,hh); break
        if best:
            cx,cy,width,height=best
        else:
            # Keep the target even if the required source silhouette is transparent.
            height=desired; width=height*9/16; cx=mx; cy=my-height*.08
        rect=[(cx-width/2)/w,(cy-height/2)/h,width/w,height/h]
        entry.update(full_face_rect=rect,full_face_artifact_id=c['derivative_id'],
                     full_face_provenance='source speaking-area center, opaque crop with 5% guard where possible; source alpha audited separately',
                     mouth_target=mouth, facial_bounds=[min([mouth[0]]+[r[0] for r in eyes]),min([mouth[1]]+[r[1] for r in eyes]),max([mouth[0]+mouth[2]]+[r[0]+r[2] for r in eyes])-min([mouth[0]]+[r[0] for r in eyes]),max([mouth[1]+mouth[3]]+[r[1]+r[3] for r in eyes])-min([mouth[1]]+[r[1] for r in eyes])])
        if ident in NOTES: entry['mouth_target_note']=NOTES[ident]
        else: entry.pop('mouth_target_note',None)
    catalog['characters']=list(existing.values()); package.write_text(json.dumps(catalog,indent=2)+'\n')
    print('calibrated',len(cast),'speaking-area crops')
if __name__=='__main__':main()
