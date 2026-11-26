"""Audit configured portrait crops against source alpha and marked mouth bounds.

Source-only evidence: it does not validate animation, transitions, or that a
rig rectangle contains recognizable mouth ink. Known artwork exceptions are
recorded explicitly rather than treated as successful mouth framing.
"""
import json
from pathlib import Path
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
ART_NOTES = {
    'P-004': 'No distinguishable mouth; marked region includes protruding nose.',
    'P-005': 'No distinguishable mouth beneath moustache.',
    'P-029': 'Mouth follows snout silhouette; surrounding pixels are transparent.',
    'R-008': 'No distinguishable mouth in source art.',
    'P-007': 'No distinguishable mouth in source art.',
    'P-030': 'No distinguishable mouth in source art.',
    'P-039': 'No distinguishable mouth in source art.',
    'R-009': 'No distinguishable mouth in source art.',
    'R-012': 'Beard obscures any distinguishable mouth.',
    'R-014': 'No distinguishable mouth in source art.',
}

def main():
    assets = ROOT / 'assets/bestiary'
    cast = json.loads((ROOT / 'packages/voice-cast.json').read_text())['callers']
    configs = {x['canonical_id']: x for x in json.loads((ROOT / 'packages/selfie-camera.json').read_text())['characters']}
    rigs = {x['derivative_id']: x for x in json.loads((assets / 'rigs/manifest.json').read_text())['rigs']}
    raw = json.loads((assets / 'derivatives/manifest.json').read_text())
    bodies = {x['derivative_id']: x for x in (raw['derivatives'] if isinstance(raw, dict) else raw)}
    sheet = Image.new('RGB', (7 * 160, 5 * 300), '#351941')
    draw = ImageDraw.Draw(sheet)
    results = []
    for i, c in enumerate(cast):
        ident = c['canonical_id']; body = bodies[c['derivative_id']]
        im = Image.open(assets / body['derivative_path']).convert('RGBA')
        rig = rigs[c['derivative_id']]; mouth = rig['mouth']; config = configs.get(ident, {})
        rect = config.get('full_face_rect') if config.get('full_face_artifact_id') == c['derivative_id'] else None
        result = {'canonical_id': ident, 'artifact_id': c['derivative_id'], 'source_mouth_rect': mouth,
                  'configured_crop': rect, 'art_note': ART_NOTES.get(ident), 'verified_mouth': False}
        x, y = (i % 7) * 160, (i // 7) * 300
        if rect:
            rx, ry, rw, rh = rect
            box = (round(rx*im.width), round(ry*im.height), round((rx+rw)*im.width), round((ry+rh)*im.height))
            crop = im.crop(box)
            tile = Image.new('RGB', (150,267), '#888888')
            tile.paste(crop.resize((150,267)), (0,0), crop.resize((150,267)))
            sheet.paste(tile, (x+5,y+25))
            mouth_box=(round(mouth[0]*im.width),round(mouth[1]*im.height),round((mouth[0]+mouth[2])*im.width),round((mouth[1]+mouth[3])*im.height))
            mouth_alpha=im.getchannel('A').crop(mouth_box)
            mouth_transparent=sum(count for value,count in enumerate(mouth_alpha.histogram()) if value < 240)
            whole_contains = rx <= mouth[0] and ry <= mouth[1] and rx+rw >= mouth[0]+mouth[2] and ry+rh >= mouth[1]+mouth[3]
            contains = rx <= mouth[0]+mouth[2]*.3 and ry <= mouth[1]+mouth[3]*.1 and rx+rw >= mouth[0]+mouth[2]*.7 and ry+rh >= mouth[1]+mouth[3]*.9
            # Match the generator's 5% guard plus its 2-pixel margin.
            cx=(box[0]+box[2])/2; cy=(box[1]+box[3])/2
            gw=round((box[2]-box[0])*1.05)+2; gh=round((box[3]-box[1])*1.05)+2
            guard=(round(cx-gw/2), round(cy-gh/2), round(cx-gw/2)+gw, round(cy-gh/2)+gh)
            in_image=guard[0]>=0 and guard[1]>=0 and guard[2]<=im.width and guard[3]<=im.height
            alpha_min=im.getchannel('A').crop(guard).getextrema()[0] if in_image else 0
            result.update(crop_px=box, mouth_annotation_px=mouth_box, mouth_annotation_alpha_below_240=mouth_transparent, whole_mouth_annotation_in_crop=whole_contains, central_mouth_region_in_crop=contains, guard_alpha_min=alpha_min,
                          verified_mouth=bool(contains and alpha_min>=240 and ident not in ART_NOTES))
            status = 'bounds+alpha' if result['verified_mouth'] else 'ISSUE'
        else:
            status='NO CONFIGURED CROP'
        draw.text((x+5,y+3), ident+' '+status, fill='white')
        results.append(result)
    out=ROOT/'production/phase2-native'; out.mkdir(exist_ok=True)
    sheet.save(out/'full-face-source-coverage.png')
    report={'scope':'Configured source crop and 5% alpha guard only; verified_mouth covers only the central annotated region. Whole annotation containment and source alpha are separately reported. Mouth bounds are rig annotations, not independent proof of mouth ink. Native motion and transitions not tested.',
            'characters':results,'issues':[r['canonical_id'] for r in results if not r['verified_mouth']]}
    (out/'full-face-source-coverage.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({'characters':len(results),'issues':report['issues']}))

if __name__ == '__main__': main()
