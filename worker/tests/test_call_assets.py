import hashlib, json, math, struct, unittest, wave
from pathlib import Path
from PIL import Image
from worker.call_assets import CharacterCallAssets
ROOT=Path(__file__).resolve().parents[2]
class CallAssetsTests(unittest.TestCase):
 def test_exact_35_ringtones_and_mix(self):
  src=json.loads((ROOT/'packages/character-voices.json').read_text()); pkg=json.loads((ROOT/'packages/character-calls.json').read_text())
  self.assertEqual({x['id'] for x in src['characters']},{x['canonical_id'] for x in pkg['characters']})
  enrolled=json.loads((ROOT/'production/voice-intake-20261117/voice-synthesis/enrolled-profiles.json').read_text())['profiles']
  profile_ids={x['canonical_id']:x['profile_id'] for x in enrolled if x.get('profile_id')}
  self.assertEqual(len(profile_ids),35)
  hashes=set(); rms_values=[]
  for row in pkg['characters']:
   self.assertEqual(row.get('voice_profile_id'),profile_ids[row['canonical_id']])
   p=ROOT/'assets/bestiary'/row['ringtone']['path']; hashes.add(hashlib.sha256(p.read_bytes()).hexdigest())
   with wave.open(str(p),'rb') as w:
    self.assertEqual((w.getnchannels(),w.getsampwidth(),w.getframerate()),(1,2,24000)); self.assertAlmostEqual(w.getnframes()/w.getframerate(),2,places=3)
    samples=struct.unpack('<'+'h'*w.getnframes(),w.readframes(w.getnframes())); rms=math.sqrt(sum(s*s for s in samples)/len(samples))/32768
    peak=max(abs(s) for s in samples)/32768; rms_values.append(rms)
    self.assertGreater(rms,.18); self.assertLess(rms,.25); self.assertLess(peak,.95)
  self.assertEqual(len(hashes),35); self.assertLess(max(rms_values)-min(rms_values),.01)
 def test_exact_props_provenance_alpha_and_api(self):
  api=CharacterCallAssets(ROOT)
  self.assertEqual(api.get('P-003')['canonical_id'],'P-003')
  with self.assertRaises(KeyError): api.get('P-999')
  self.assertEqual(api.file('P-003')['ringtone'].suffix,'.wav')
  original_ids={x['canonical_id'] for x in json.loads((ROOT/'packages/character-calls.json').read_text())['characters']}
  manifests=[p for p in (ROOT/'assets/bestiary/characters').glob('*/props/manifest.json') if p.parts[-3] in original_ids]; self.assertEqual(len(manifests),35)
  for path in manifests:
   m=json.loads(path.read_text()); self.assertEqual(path.parts[-3],m['canonical_id'])
   self.assertGreaterEqual(len(m['props']),1)
   if m['canonical_id'] not in ('R-001','P-118'): self.assertGreaterEqual(len(m['props']),2)
   for prop in m['props']:
    self.assertGreaterEqual(len(prop['remarks']),3); self.assertIn('world_height',prop); self.assertIn('left_hand',prop); self.assertIn('right_hand',prop)
    for line in prop['remarks']:
     self.assertTrue(line.startswith('I '),line); self.assertIn(prop['name'],line)
    self.assertNotIn('object',prop['name'].lower())
    original=api.resolve(prop['original_path']); processed=api.resolve(prop['processed_path']); source=api.resolve(prop['source_path'])
    self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(),prop['source_sha256'])
    self.assertEqual(hashlib.sha256(original.read_bytes()).hexdigest(),prop['original_sha256'])
    self.assertEqual(hashlib.sha256(processed.read_bytes()).hexdigest(),prop['sha256'])
    im=Image.open(processed).convert('RGBA'); alpha=im.getchannel('A')
    self.assertIn(0,alpha.getextrema()); self.assertTrue(any(alpha.getpixel((x,0))==0 for x in range(im.width)))
  self.assertEqual(len([p for p in (ROOT/'assets/bestiary/ringtones').glob('*.wav') if p.stem in original_ids]),35)
 def test_featured_callers_retain_their_own_art_and_ringtone(self):
  api=CharacterCallAssets(ROOT)
  self.assertEqual(len(api.characters),37)
  for cid in ('P-001','P-002'):
   row=api.get(cid)
   self.assertEqual(row['canonical_id'],cid)
   self.assertTrue(api.file(cid)['ringtone'].is_file())
 def test_configured_asset_root_and_safe_paths(self):
  api=CharacterCallAssets(ROOT, asset_root=ROOT/'assets/bestiary')
  self.assertTrue(api.resolve('ringtones/P-003.wav').is_file())
  for path in ('../secret','/absolute','..\\escape'):
   with self.assertRaises(ValueError): api.resolve(path)
if __name__=='__main__': unittest.main()
