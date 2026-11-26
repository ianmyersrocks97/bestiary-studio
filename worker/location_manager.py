from __future__ import annotations
import json, math, re, copy, threading
from collections import OrderedDict
from pathlib import Path
from PIL import Image, ImageChops
from art_catalog import SCENE_SECTIONS
from art_derivatives import _validate_safe_rel, _sha256_file, resolve_artifact

_SHARED_LOCK = threading.RLock()
_SHARED = OrderedDict()
_SHARED_LIMIT = 4

class LocationManager:
    """A cached, fail-closed registry of portable prepared scene manifests."""
    def __init__(self, root):
        self.root = Path(root)
        self.signature = None
        self.scenes = {}
        self.issues = []
        self.dependencies = set()
        self.files = {}

    def refresh(self, catalog):
        with _SHARED_LOCK:
            return self._refresh_locked(catalog)

    def _refresh_locked(self, catalog):
        directory = self.root / 'locations'
        paths = sorted(directory.glob('*/manifest.json')) if directory.exists() else []
        # Reuse only a snapshot validated for this root and unchanged catalog.
        catalog_file = self.root / 'catalog.json'
        cache_key = None
        if catalog_file.is_file():
            st = catalog_file.stat()
            cache_key = (str(self.root.resolve()), st.st_mtime_ns, st.st_ctime_ns, st.st_size)
            cached = _SHARED.get(cache_key)
            if cached and self.signature is None:
                self.dependencies = set(cached['dependencies'])
        # Only manifests and their direct dependencies are statted, never the whole art tree.
        sig = []
        for p in paths:
            try:
                st = p.stat(); sig.append((str(p), st.st_mtime_ns, st.st_size))
            except OSError: sig.append((str(p), None))
        for p in sorted(self.dependencies):
            try:
                st = p.stat(); sig.append((str(p), st.st_mtime_ns, st.st_ctime_ns, st.st_size))
            except OSError: sig.append((str(p), None))
        sig = tuple(sig)
        if sig == self.signature: return False
        cached = _SHARED.get(cache_key) if cache_key else None
        if cached and sig == cached['signature']:
            self.scenes = copy.deepcopy(cached['scenes'])
            self.issues = list(cached['issues'])
            self.files = dict(cached['files'])
            self.signature = sig
            _SHARED.move_to_end(cache_key)
            return True
        scenes, issues = {}, []
        files = {}
        self.dependencies = set()
        index = {s.scene_id: s for s in catalog.scenes}
        assets = {a.asset_id: a for a in catalog.assets}
        for p in paths:
            try:
                data = json.loads(p.read_text(encoding='utf-8'))
                scene = self._validate(data, p, index, assets)
                if scene['scene_id'] in scenes: raise ValueError('duplicate scene ID')
                scenes[scene['scene_id']] = scene
                for layer in data['layers']:
                    if 'file' in layer:
                        if layer['artifact_id'] in files: raise ValueError('duplicate layer artifact')
                        files[layer['artifact_id']] = (self.root / layer['file'], layer['sha256'])
                for obj in data.get('foreground', []):
                    if obj['artifact_id'] in files: raise ValueError('duplicate object artifact')
                    files[obj['artifact_id']] = (self.root / obj['file'], obj['sha256'])
            except (ValueError, KeyError, OSError, TypeError) as e:
                issues.append(f'Location {p.parent.name}: {e}')
        self.scenes, self.issues, self.files = scenes, issues, files
        # Capture the newly discovered dependencies in the same signature.
        sig = sig[:len(paths)]
        for p in sorted(self.dependencies):
            try:
                st = p.stat(); sig += ((str(p), st.st_mtime_ns, st.st_ctime_ns, st.st_size),)
            except OSError: sig += ((str(p), None),)
        self.signature = sig
        if cache_key:
            _SHARED[cache_key] = dict(signature=sig, dependencies=set(self.dependencies), scenes=copy.deepcopy(scenes), issues=list(issues), files=dict(files))
            _SHARED.move_to_end(cache_key)
            while len(_SHARED) > _SHARED_LIMIT: _SHARED.popitem(last=False)
        return True

    def _validate(self, data, manifest, index, assets):
        if data.get('schema_version') != 1: raise ValueError('unknown schema')
        environment=data.get('environment','')
        if 'environment' in data and environment not in ('interior','exterior'): raise ValueError('invalid environment')
        sid = data['scene_id']; source = index.get(sid)
        if not isinstance(sid,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}',sid) or manifest.parent.name != sid: raise ValueError('scene identity invalid')
        if any(not isinstance(data.get(k),str) or not data[k].strip() for k in ('canonical_id','source_id','name')): raise ValueError('scene identity invalid')
        if source and (not source.complete or (data['canonical_id'], data['source_id'], data['name']) != (source.canonical_id, source.source_id, source.display_name)): raise ValueError('scene identity mismatch')
        layers = data['layers']
        if len(layers) != 4 or [x['section'] for x in layers] != list(SCENE_SECTIONS): raise ValueError('invalid layer roles or ordering')
        for layer in layers:
            role = layer['section']; original = assets[source.sections[role]] if source else None
            provenance = layer['source']
            if original and (provenance['path'], provenance['sha256'], provenance['asset_id']) != (original.source_path, original.sha256, original.asset_id): raise ValueError('source provenance mismatch')
            path = _validate_safe_rel(self.root, provenance['path'])
            self.dependencies.add(path)
            if _sha256_file(path) != provenance['sha256']: raise ValueError('source hash mismatch')
            artifact = layer['artifact_id']
            if original and artifact == original.asset_id:
                pass
            else:
                if not artifact.startswith('location_'+sid+'_'): raise ValueError('invalid layer artifact ID')
                rel=layer['file']
                if not rel.startswith('locations/'+sid+'/'): raise ValueError('layer outside location')
                f=_validate_safe_rel(self.root,rel); self.dependencies.add(f)
                if _sha256_file(f) != layer['sha256']: raise ValueError('layer hash mismatch')
                with Image.open(f) as im, Image.open(path) as src:
                    if im.format != 'PNG' or im.width*im.height > 40000000: raise ValueError('invalid layer PNG')
                    box=layer['source_crop']
                    if len(box)!=4 or any(type(v) is not int for v in box) or not (0<=box[0]<box[2]<=src.width and 0<=box[1]<box[3]<=src.height): raise ValueError('invalid source crop')
                    crop=src.crop(tuple(box))
                    if im.size != crop.size or ImageChops.difference(im.convert('RGB'),crop.convert('RGB')).getbbox(): raise ValueError('processed layer differs from source crop')
                    alpha=im.convert('RGBA').getchannel('A'); source_alpha=crop.convert('RGBA').getchannel('A')
                    if layer.get('processing') == 'edge_connected_paper_v1':
                        if role != 'B_Foreground_Sides' or ImageChops.subtract(alpha,source_alpha).getbbox(): raise ValueError('invalid foreground mask')
                    elif ImageChops.difference(alpha,source_alpha).getbbox(): raise ValueError('processed alpha differs from source crop')
            if layer.get('treatment','behind_character') != 'behind_character': raise ValueError('unsupported layer treatment')
            for k in ('x','y','w','h','travel'):
                v=layer[k]
                if type(v) not in (int,float) or not math.isfinite(v) or abs(v)>4 or (k in ('w','h') and v<=0) or (k=='travel' and v<0): raise ValueError('invalid layer geometry')
        foreground=data.get('foreground', [])
        ids=set()
        for obj in foreground:
            if obj['object_id'] in ids: raise ValueError('duplicate object')
            ids.add(obj['object_id'])
            if not obj['artifact_id'].startswith('location_'): raise ValueError('invalid location artifact ID')
            objpath = _validate_safe_rel(self.root, obj['file'])
            if not obj['file'].startswith('locations/' + sid + '/'): raise ValueError('object outside location')
            self.dependencies.add(objpath)
            if _sha256_file(objpath) != obj['sha256']: raise ValueError('object hash mismatch')
            sourcepath = resolve_artifact(self.root, obj['source_artifact_id'])
            self.dependencies.add(sourcepath)
            if _sha256_file(sourcepath) != obj['source_sha256']: raise ValueError('object source hash mismatch')
            for k in ('world_width','world_height','scale','x','depth','parallax'):
                v=obj[k]
                if type(v) not in (float,int) or not math.isfinite(v) or (k in ('world_width','world_height','scale') and v<=0): raise ValueError('invalid object scale')
            if any(type(obj[k]) is not int or obj[k]<=0 for k in ('native_width','native_height')): raise ValueError('invalid native size')
            a=obj['ground_anchor']; c=obj['crop']
            if len(a)!=2 or any(type(v) not in (int,float) or not math.isfinite(v) or not 0<=v<=1 for v in a): raise ValueError('invalid anchor')
            if len(c)!=4 or any(type(v) not in (int,float) or not math.isfinite(v) for v in c) or c[0]<0 or c[1]<0 or c[2]<=0 or c[3]<=0 or c[0]+c[2]>1 or c[1]+c[3]>1: raise ValueError('invalid crop')
            if type(obj['intentional_crop']) is not bool or (c != [0,0,1,1] and not obj['intentional_crop']): raise ValueError('crop must be explicit')
            if obj['occlusion'] not in ('behind_character','in_front','peripheral'): raise ValueError('invalid occlusion')
            with Image.open(objpath) as im, Image.open(sourcepath) as src:
                if im.size != (obj['native_width'],obj['native_height']) or im.convert('RGBA').getchannel('A').getextrema()[0] == 255: raise ValueError('foreground must be transparent and native-sized')
                box = obj['source_crop']
                if len(box) != 4 or any(type(v) is not int for v in box) or not (0 <= box[0] < box[2] <= src.width and 0 <= box[1] < box[3] <= src.height): raise ValueError('invalid source crop')
                a=im.convert('RGBA'); b=src.convert('RGBA').crop(tuple(box))
                if a.size != b.size or ImageChops.difference(a.convert('RGB'),b.convert('RGB')).getbbox() or ImageChops.subtract(a.getchannel('A'),b.getchannel('A')).getbbox(): raise ValueError('foreground does not match source crop')
        return {k:data[k] for k in ('scene_id','name','canonical_id','source_id')} | {'environment':environment, 'layers':[{k:v for k,v in l.items() if k not in ('source','file','sha256','source_crop','crop_note','processing')} for l in layers], 'foreground':[{k:v for k,v in o.items() if k not in ('file','sha256','source_artifact_id','source_sha256','source_crop','processing')} for o in foreground]}
