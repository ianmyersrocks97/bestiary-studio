import sys, tempfile, unittest, json, hashlib
from pathlib import Path
from types import SimpleNamespace
from PIL import Image
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from location_manager import LocationManager
from art_catalog import SCENE_SECTIONS

class LocationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name); self.assets=[]; self.layers=[]; sections={}
        for role in SCENE_SECTIONS:
            name=role+'.png'; p=self.root/name; Image.new('RGB',(8,8),'red').save(p); h=hashlib.sha256(p.read_bytes()).hexdigest(); aid=role
            self.assets.append(SimpleNamespace(asset_id=aid,source_path=name,sha256=h)); sections[role]=aid
            self.layers.append(dict(section=role,artifact_id=aid,url='/v1/art/file/'+aid,x=0,y=0,w=1,h=1,travel=0,source=dict(asset_id=aid,path=name,sha256=h)))
        self.catalog=SimpleNamespace(assets=self.assets,scenes=[SimpleNamespace(scene_id='test',complete=True,sections=sections,canonical_id='C',source_id='S',display_name='Test')]); self.data=dict(schema_version=1,scene_id='test',name='Test',canonical_id='C',source_id='S',layers=self.layers,foreground=[]); self.manifest=self.root/'locations'/'test'/'manifest.json'; self.manifest.parent.mkdir(parents=True); self.save(); self.manager=LocationManager(self.root)
    def tearDown(self): self.tmp.cleanup()
    def save(self): self.manifest.write_text(json.dumps(self.data),encoding='utf8')
    def test_discovery_and_cache(self):
        self.assertTrue(self.manager.refresh(self.catalog)); self.assertIn('test',self.manager.scenes); self.assertFalse(self.manager.refresh(self.catalog))
        self.data['name']='changed'; self.save(); self.assertTrue(self.manager.refresh(self.catalog)); self.assertNotIn('test',self.manager.scenes)
    def test_bad_layers_paths_scale_and_order(self):
        for mutate in (lambda d:d['layers'].pop(), lambda d:d['layers'].reverse(), lambda d:d['layers'][0]['source'].update(path='../escape'), lambda d:d['layers'][0].update(w=-1)):
            with self.subTest(mutate=mutate):
                original=json.loads(json.dumps(self.data)); mutate(self.data); self.save(); manager=LocationManager(self.root); manager.refresh(self.catalog); self.assertFalse(manager.scenes); self.data=original
    def test_shared_cache_and_changed_source(self):
        (self.root/'catalog.json').write_text('{}')
        self.manager.refresh(self.catalog)
        other=LocationManager(self.root); other.refresh(self.catalog)
        self.assertIn('test',other.scenes)
        p=self.root/self.layers[0]['source']['path']; p.write_bytes(b'changed')
        third=LocationManager(self.root); third.refresh(self.catalog)
        self.assertNotIn('test',third.scenes)
    def test_new_self_contained_scene(self):
        self.catalog.scenes = []
        for layer in self.data["layers"]:
            rel="locations/test/" + layer["section"] + ".png"
            target=self.root/rel; target.write_bytes((self.root/layer["source"]["path"]).read_bytes())
            layer.update(artifact_id="location_test_"+layer["section"], file=rel, sha256=hashlib.sha256(target.read_bytes()).hexdigest(), source_crop=[0,0,8,8])
        self.save(); self.manager.refresh(self.catalog)
        self.assertIn("test",self.manager.scenes)
        self.assertEqual(len(self.manager.files),4)
        self.data['layers'][0]['source_crop']=[0,0,7,8]; self.save()
        self.manager.refresh(self.catalog); self.assertNotIn('test',self.manager.scenes)
        self.data['layers'][0]['source_crop']=[0,0,8,8]; self.save(); self.manager.refresh(self.catalog); self.assertIn('test',self.manager.scenes)
        target.write_bytes(b"tampered"); self.manager.refresh(self.catalog)
        self.assertNotIn("test",self.manager.scenes)
    def test_environment_metadata(self):
        self.data['environment']='interior'; self.save(); self.manager.refresh(self.catalog)
        self.assertEqual(self.manager.scenes['test']['environment'],'interior')
        self.data['environment']='cave'; self.save(); self.manager.refresh(self.catalog)
        self.assertNotIn('test',self.manager.scenes)
    def test_manifest_environment_refreshes_an_existing_prepared_scene(self):
        from art_runtime import ArtRuntime, RuntimeScene
        runtime=ArtRuntime(self.root,self.root/'profile')
        runtime._asset_root=self.root; runtime._locations=self.manager
        runtime._load_catalog_if_needed=lambda:self.catalog
        prepared=RuntimeScene('test','Test','C','S',[],environment='')
        runtime._scenes={'test':prepared};runtime._valid_scenes={'test':prepared}
        for environment in ('interior','exterior'):
            self.data['environment']=environment;self.save();runtime._refresh_locations()
            self.assertEqual(prepared.environment,environment)
    def test_missing_source(self):
        (self.root/self.layers[0]['source']['path']).unlink(); self.manager.refresh(self.catalog); self.assertFalse(self.manager.scenes)
if __name__=='__main__': unittest.main()
