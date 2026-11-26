"""Build source-pixel animation parts from measured sheet layouts; approval is separate."""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

from PIL import Image, ImageDraw

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'worker'))
from art_derivatives import prepare_derivative
from art_rig import save_rig


def norm(box,w,h):
    x,y,bw,bh=box
    return [x/w,y/h,bw/w,bh/h]


def split_pair(box):
    x,y,w,h=box
    half=w//2
    return [x,y,half,h],[x+half,y,w-half,h]


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--layouts',type=Path,required=True)
    p.add_argument('--approve',action='store_true')
    args=p.parse_args()
    work=ROOT/'production/voice-intake-20261117';asset_root=ROOT/'assets/bestiary'
    layouts=json.loads(args.layouts.read_text(encoding='utf-8'))
    if isinstance(layouts,dict):layouts=layouts.get('characters',layouts.get('layouts',[]))
    exports=[]
    for layout in layouts:
        w,h=layout['source_dimensions'];cid=layout['canonical_id'];aid=layout['source_asset_id']
        body_mask={'mode':'edge_connected','color':[255,247,222],'tolerance':65,'feather':0,'min_component_area':45,'keep_largest_component':True}
        body_mask.update(layout.get('body_mask',{}))
        body=prepare_derivative(asset_root,aid,crop=norm(layout['body_crop_px'],w,h),mask=body_mask,kind='character')
        offset_x=layout['body_crop_px'][0]+body['trim'][0];offset_y=layout['body_crop_px'][1]+body['trim'][1]
        def anchor(rect):
            if rect is None:return None
            x,y,rw,rh=rect
            return norm([x-offset_x,y-offset_y,rw,rh],body['width'],body['height'])
        eyes=split_pair(layout['eye_pair_px']) if layout.get('eye_pair_px') else (layout.get('left_eye_px'),layout.get('right_eye_px'))
        target=work/'animation-kit'/cid;target.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(asset_root/body['derivative_path'],target/'body.png')
        frames=[];eye_images={}
        def part(rect,name):
            if rect is None:return None
            rim_x=min(.2,2.1/rect[2]);rim_y=min(.2,2.1/rect[3])
            # Keep the original skin and linework inside the patch; alpha only on the outer paper-free rim.
            item=prepare_derivative(asset_root,aid,crop=norm(rect,w,h),
                mask={'mode':'none','erase_rects':[[0,0,1,rim_y],[0,1-rim_y,1,rim_y],[0,0,rim_x,1],[1-rim_x,0,rim_x,1]]},kind='item')
            shutil.copyfile(asset_root/item['derivative_path'],target/(name+'.png'))
            return item
        poses={}
        for emotion,pair in layout.get('eye_pair_poses',{}).items():poses[emotion]=dict(zip(['left','right'],split_pair(pair)))
        pose_emotions={'neutral':['idle','listen'],'half_lid':['boredom','smug'],'wide':['surprise','fear'],'narrow':['anger','disgust'],'closed':['laugh']}
        for pose in layout.get('eye_poses',[]):
            for emotion in pose_emotions.get(pose['pose'],[]):
                poses[emotion]={'left':pose.get('left_crop_px'),'right':pose.get('right_crop_px')}
        for emotion,sides in poses.items():
            for side,rect in sides.items():
                if rect is None:continue
                item=part(rect,'eyes_'+emotion+'_'+side)
                frames.append({'emotion':emotion,'side':side,'artifact_id':item['derivative_id'],'sha256':item['sha256']})
                eye_images[(emotion,side)]=target/('eyes_'+emotion+'_'+side+'.png')
        for old in target.glob('eyes_*.png'):
            if old not in eye_images.values():old.unlink()
        mouth=part(layout.get('mouth_open_crop_px'),'mouth_open')
        if mouth is None and (target/'mouth_open.png').exists():(target/'mouth_open.png').unlink()
        rig_args={'mouth':anchor(layout['mouth_px']),'left_eye':anchor(eyes[0]),'right_eye':anchor(eyes[1]),
            'jaw_gain':layout.get('jaw_gain',.15),'blink':True,'reviewed':True,
            'mouth_frames':[{'artifact_id':mouth['derivative_id'],'threshold':.12}] if mouth else [],'eye_frames':frames}
        if layout.get('use_human_mouth_library'):
            if layout.get('character_type')!='human':raise ValueError('shared human mouths require a human character')
            library=json.loads((asset_root/'rigs/mouth-libraries.json').read_text(encoding='utf-8'))['libraries'][0]
            rig_args['mouth_library_id']=library['library_id']
            rig_args['viseme_frames']=library['frames']
            rig_args['mouth_frames']=[{'artifact_id':library['frames'][0]['artifact_id'],'threshold':.12}]
        rig=save_rig(asset_root,body['derivative_id'],**rig_args) if args.approve else {'derivative_id':body['derivative_id'],**rig_args}
        record={'canonical_id':cid,'source_id':layout['source_id'],'source_asset_id':aid,
            'source_sha256':body['source_sha256'],'source_filename':body['source_filename'],
            'character_type':layout.get('character_type','creature'),'body':body,'rig':rig,
            'export_path':str(target.relative_to(work)).replace('\\','/'),'approved':args.approve,
            'layout':layout,'limitations':'2D front-view source art. Missing authored emotions use source-pixel eye deformation. Mouth assets are reused; no new anatomy or unseen views.'}
        (target/'rig.json').write_text(json.dumps(record,indent=2),encoding='utf-8')
        image=Image.open(target/'body.png').convert('RGBA')
        # This board shows the exact exported eye patches on the actual cutout for review.
        emotions=['idle','anger','sadness','surprise','fear','laugh','smug','boredom','confusion','disgust']
        cellw,cellh=300,430
        board=Image.new('RGB',(cellw*5,cellh*2),'#343c4b');draw=ImageDraw.Draw(board)
        for i,emotion in enumerate(emotions):
            actor=image.copy()
            for side,rect in zip(['left','right'],[rig_args['left_eye'],rig_args['right_eye']]):
                if rect and (emotion,side) in eye_images:
                    patch=Image.open(eye_images[(emotion,side)]).convert('RGBA')
                    x,y,rw,rh=rect;box=(round(x*actor.width),round(y*actor.height),max(2,round(rw*actor.width)),max(2,round(rh*actor.height)))
                    patch=patch.resize(box[2:],Image.Resampling.NEAREST);actor.alpha_composite(patch,box[:2])
            scale=min((cellw-20)/actor.width,(cellh-55)/actor.height)
            actor=actor.resize((round(actor.width*scale),round(actor.height*scale)),Image.Resampling.LANCZOS)
            left=(i%5)*cellw;top=(i//5)*cellh
            for gy in range(top+40,top+cellh,12):
                for gx in range(left,left+cellw,12):draw.rectangle((gx,gy,gx+11,gy+11),fill='#697080' if ((gx-left)//12+(gy-top-40)//12)%2 else '#848b98')
            board.paste(actor,(left+(cellw-actor.width)//2,top+45),actor)
            draw.text((left+8,top+5),cid+' '+emotion,fill='white')
            draw.text((left+8,top+20),'source sprite' if any(e==emotion for e,s in eye_images) else 'runtime pixel deformation',fill='#ffd93d')
        board.save(work/'inspection'/('prepared-'+cid+'.jpg'),quality=93)
        exports.append(record)
        print(cid,body['width'],body['height'],'eyes',len(frames),'boundary',body['boundary_touch'],flush=True)
    outfile=work/('prepared-'+args.layouts.stem+'.json')
    outfile.write_text(json.dumps(exports,indent=2),encoding='utf-8')
    print(str(outfile))


if __name__=='__main__':main()
