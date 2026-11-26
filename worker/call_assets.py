"""Read-only lookup and path validation for Character Call assets."""
from __future__ import annotations
import hashlib, json
from pathlib import Path, PurePosixPath

class CharacterCallAssets:
    def __init__(self, root, asset_root=None):
        self.root=Path(root).resolve()
        self.asset_root=Path(asset_root).resolve() if asset_root else (self.root/'assets'/'bestiary').resolve()
        self.package=json.loads((self.root/'packages/character-calls.json').read_text(encoding='utf-8'))
        if self.package.get('schema_version') != 1: raise ValueError('unsupported character-calls schema')
        featured=self.root/'packages/featured-calls.json'
        if featured.is_file():
            if featured.stat().st_size > 128*1024: raise ValueError('featured calls package too large')
            extra=json.loads(featured.read_text(encoding='utf-8'))
            if extra.get('schema_version') != 1: raise ValueError('unsupported featured-calls schema')
            self.package['characters']=[*self.package.get('characters',[]),*extra.get('characters',[])]
        self.characters={}
        for row in self.package.get('characters',[]):
            cid=row.get('canonical_id')
            if not cid or cid in self.characters: raise ValueError(f'invalid or duplicate canonical identity: {cid!r}')
            self.characters[cid]=row
        calibration=self.root/'packages/prop-grips.json'
        self.grips=json.loads(calibration.read_text(encoding='utf-8')).get('characters',{}) if calibration.is_file() else {}
    def get(self, canonical_id):
        try: return self.characters[canonical_id]
        except KeyError: raise KeyError(f'unknown canonical character identity: {canonical_id}') from None
    def resolve(self, path):
        rel=PurePosixPath(str(path))
        if rel.is_absolute() or '..' in rel.parts or '\\' in str(path): raise ValueError('unsafe asset path')
        target=(self.asset_root/Path(*rel.parts)).resolve()
        if not target.is_relative_to(self.asset_root): raise ValueError('asset path escapes asset root')
        if not target.is_file(): raise FileNotFoundError(str(path))
        return target
    def props(self, canonical_id):
        row=self.get(canonical_id); mp=self.resolve(row['prop_manifest'])
        manifest=json.loads(mp.read_text(encoding='utf-8'))
        if manifest.get('canonical_id') != canonical_id: raise ValueError('prop manifest identity mismatch')
        calibration=self.grips.get(canonical_id)
        for prop in manifest.get('props',[]):
            original=self.resolve(prop['original_path']); processed=self.resolve(prop['processed_path'])
            source=self.resolve(prop['source_path']) if prop.get('source_path') else None
            if source is not None and prop.get('source_sha256') and hashlib.sha256(source.read_bytes()).hexdigest()!=prop['source_sha256']: raise ValueError('source sheet provenance hash mismatch')
            if prop.get('original_sha256') and hashlib.sha256(original.read_bytes()).hexdigest()!=prop['original_sha256']: raise ValueError('original crop hash mismatch')
            if prop.get('sha256') and hashlib.sha256(processed.read_bytes()).hexdigest()!=prop['sha256']: raise ValueError('processed prop hash mismatch')
            if calibration:
                contact=calibration['props'].get(prop.get('id',prop.get('prop_id')))
                if not contact or contact['image_sha256']!=hashlib.sha256(processed.read_bytes()).hexdigest():
                    raise ValueError('prop contact calibration image mismatch')
                prop.update({k:v for k,v in contact.items() if k!='image_sha256'})
                prop['body_artifact_id']=calibration['body_artifact_id']
                prop['available_hands']=list(calibration['hands'])
                for hand,point in calibration['hands'].items(): prop[hand+'_hand']=point
                prop['body_mount']=calibration.get('body_mount')
                prop['offset']=[0,0]
                prop['float_amount']=0
                prop['rotation_degrees']=4 if calibration['hands'] else 0
        return manifest
    def file(self, canonical_id):
        row=self.get(canonical_id)
        return {'ringtone':self.resolve(row['ringtone']['path']), 'props':self.props(canonical_id)}
