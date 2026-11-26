"""Package reviewed image-space contacts without changing source prop art."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def prepare(root=ROOT):
    audit = json.loads((root / 'production/prop-hand-calibration/anchors.json').read_text(encoding='utf-8'))
    characters = {}
    for cid, row in audit['characters'].items():
        body = row['body_source']
        source = root / 'assets/bestiary' / body['path']
        if hashlib.sha256(source.read_bytes()).hexdigest() != body['sha256']:
            raise ValueError(f'{cid}: reviewed body image changed')
        hands = {hand.removesuffix('_hand'): data['point'] for hand, data in row['hands'].items()
                 if data['available'] and data['point'] is not None}
        mount = row.get('body_mount', {}).get('point')
        if not hands and not mount:
            raise ValueError(f'{cid}: no reviewed attachment contact')
        props = {}
        for item in row['props']:
            grip = item['grip_anchor'].get('point')
            contact = grip or item.get('support_anchor', {}).get('point')
            if contact is None:
                raise ValueError(f'{cid}/{item["prop_id"]}: missing image contact')
            image = root / 'assets/bestiary' / item['image']
            props[item['prop_id']] = {
                'grip_anchor': contact,
                'contact_kind': 'body_mount' if not hands else 'hand_grip' if grip else 'palm_support',
                'angle_degrees': item.get('suggested_rotation_deg') or 0,
                'image_sha256': hashlib.sha256(image.read_bytes()).hexdigest(),
            }
        characters[cid] = {'body_artifact_id': body['derivative_id'], 'body_sha256': body['sha256'],
                           'hands': hands, 'body_mount': mount, 'props': props}
    result = {'schema_version': 1, 'coordinate_convention': 'normalized full source image, top-left origin',
              'characters': characters}
    path = root / 'packages/prop-grips.json'
    path.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print(f'Packaged contacts for {len(characters)} bodies and {sum(len(x["props"]) for x in characters.values())} props')
    return result


if __name__ == '__main__':
    prepare()
