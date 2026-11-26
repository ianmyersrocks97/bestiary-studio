import hashlib
import json

import pytest
from PIL import Image, ImageDraw

from worker.art_derivatives import prepare_derivative
from worker.art_rig import _rig_id, load_rigs, save_rig


@pytest.fixture
def eyes(tmp_path):
    image=Image.new('RGBA',(100,100),(0,0,0,0))
    draw=ImageDraw.Draw(image)
    draw.rectangle((10,10,90,90),fill=(200,100,40,255))
    draw.ellipse((25,22,42,39),fill='white')
    source=tmp_path/'hero.png';image.save(source)
    row={'asset_id':'hero','canonical_id':'P-001','display_name':'Hero','source_id':'S001',
        'source_package':'Bestiary_Characters.zip','source_filename':source.name,'source_path':source.name,
        'width':100,'height':100,'sha256':hashlib.sha256(source.read_bytes()).hexdigest()}
    (tmp_path/'catalog.json').write_text(json.dumps({'schema_version':1,'assets':[row]}))
    body=prepare_derivative(tmp_path,'hero',kind='character')
    eye=prepare_derivative(tmp_path,'hero',crop=[.2,.15,.3,.3],
        mask={'mode':'none','erase_rects':[[0,0,.1,1]]},kind='item')
    return tmp_path,body,eye


def options(eye):
    return {'mouth':[.3,.6,.4,.2],'left_eye':[.2,.2,.2,.2],'right_eye':[.6,.2,.2,.2],
        'reviewed':True,'eye_frames':[{'emotion':'anger','side':'left','artifact_id':eye['derivative_id']}]}


def test_eye_frames_roundtrip_preserve_and_clear(eyes):
    root,body,eye=eyes
    first=save_rig(root,body['derivative_id'],**options(eye))
    assert first['eye_frames'][0]['sha256']==eye['sha256']
    assert load_rigs(root)==[first]
    args=options(eye);args.pop('eye_frames')
    assert save_rig(root,body['derivative_id'],**args)==first
    cleared=save_rig(root,body['derivative_id'],**args,eye_frames=[])
    assert cleared['eye_frames']==[] and cleared['rig_id']!=first['rig_id']


def test_legacy_rig_without_eye_frames_keeps_its_id(eyes):
    root,body,eye=eyes
    args=options(eye);args.pop('eye_frames')
    rig=save_rig(root,body['derivative_id'],**args)
    rig.pop('eye_frames');rig['rig_id']=_rig_id(rig)
    (root/'rigs/manifest.json').write_text(json.dumps({'schema_version':1,'rigs':[rig]}))
    loaded=load_rigs(root)[0]
    assert loaded['eye_frames']==[] and loaded['rig_id']==rig['rig_id']


@pytest.mark.parametrize('bad',[
    {'emotion':[],'side':'left','artifact_id':'x'},
    {'emotion':'rage','side':'left','artifact_id':'x'},
    {'emotion':'anger','side':'up','artifact_id':'x'},
    {'emotion':'anger','side':'left','artifact_id':'x','extra':1},
    {'side':'left','artifact_id':'x'},
    {'emotion':'anger','side':'left','artifact_id':'x','sha256':False},
])
def test_invalid_eye_frames_fail_as_validation_errors(eyes,bad):
    root,body,eye=eyes
    args=options(eye);args['eye_frames']=[bad]
    with pytest.raises(ValueError):save_rig(root,body['derivative_id'],**args)


def test_duplicate_missing_anchor_and_input_hash_are_rejected(eyes):
    root,body,eye=eyes
    args=options(eye)
    args['eye_frames']*=2
    with pytest.raises(ValueError,match='duplicate'):save_rig(root,body['derivative_id'],**args)
    args=options(eye);args['left_eye']=None
    with pytest.raises(ValueError,match='rectangle'):save_rig(root,body['derivative_id'],**args)
    args=options(eye);args['eye_frames'][0]['sha256']='0'*64
    with pytest.raises(ValueError,match='hash mismatch'):save_rig(root,body['derivative_id'],**args)


def test_stored_tampering_and_cross_source_are_rejected(eyes):
    root,body,eye=eyes
    saved=save_rig(root,body['derivative_id'],**options(eye))
    path=root/'rigs/manifest.json'
    saved['eye_frames'][0]['sha256']='0'*64;saved['rig_id']=_rig_id(saved)
    path.write_text(json.dumps({'schema_version':1,'rigs':[saved]}))
    with pytest.raises(ValueError,match='eye sprite hash'):load_rigs(root)
    # A different source identity must not borrow eyes even when its PNG bytes match.
    catalog=json.loads((root/'catalog.json').read_text())
    catalog['assets'].append({**catalog['assets'][0],'asset_id':'other','canonical_id':'P-002'})
    (root/'catalog.json').write_text(json.dumps(catalog))
    other=prepare_derivative(root,'other',kind='character')
    with pytest.raises(ValueError,match='exact source sheet'):
        save_rig(root,other['derivative_id'],**options(eye))
