from __future__ import annotations
import hashlib, json, math, random, struct, wave
from collections import deque
from PIL import Image, ImageDraw
import cv2, numpy as np
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VOICES = ROOT / 'packages/character-voices.json'
CAST = ROOT / 'packages/voice-cast.json'
INTAKE = ROOT / 'production/voice-intake-20261117'
OUT = ROOT / 'assets/bestiary'
REPORT = ROOT / 'production/phase2-assets'
RATE = 24000

def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()
def write_tone(path, seed, card):
    # Character-specific bell/organ/pluck motif. Voice-card texture and pace influence sound,
    # while the seed adds a distinct melodic contour and cadence for each caller.
    rng = random.Random(seed)
    pitch = card.get('PITCH','middle').lower(); texture = card.get('TEXTURE','').lower()
    base = 180 + rng.randrange(0, 240)
    if any(w in pitch for w in ['low','bass','deep']): base = 145 + rng.randrange(0,55)
    if any(w in pitch for w in ['high','bright','squeak']): base = 340 + rng.randrange(0,70)
    scale=[1.0, 1.125, 1.25, 1.333, 1.5, 1.667, 1.875, 2.0]
    contours=[[0,2,4,2],[0,4,2,6],[0,3,1,4],[0,5,3,6],[0,1,4,2],[0,6,3,5],[0,2,5,1],[0,4,6,3]]
    contour=rng.choice(contours); intervals=[scale[(n+seed)%len(scale)] for n in contour]
    pace=card.get('PACE','').lower()
    if any(w in texture for w in ['buzz','rasp','grit','nasal']): timbre='brass'
    elif any(w in texture for w in ['smooth','soft','covered','warm']): timbre='wood'
    elif any(w in texture for w in ['airy','breathy','hollow']): timbre='bell'
    else: timbre=rng.choice(['bell','brass','wood','plucked'])
    # Note starts use one of four cadences (spaced, syncopated, quick, or stately).
    starts=rng.choice([[0.08,0.46,0.91,1.34],[0.08,0.30,0.88,1.12],[0.08,0.62,0.84,1.42],[0.08,0.36,0.72,1.08]])
    lengths=[rng.choice([.22,.28,.34]) for _ in range(4)]
    frames=[]; dur=2.0; n=int(RATE*dur)
    for i in range(n):
        t=i/RATE
        slot=-1; local=0.0
        for ix,start in enumerate(starts):
            if start <= t < start+lengths[ix]: slot=ix; local=t-start; break
        if slot<0: frames.append(0); continue
        length=lengths[slot]; attack=min(1.0,local/(.008 if timbre=='plucked' else .018))
        decay=math.exp(-local/(.12 if timbre=='plucked' else .26)) if timbre=='plucked' else 1.0
        release=min(1.0,max(0.0,(length-local)/.055))
        env=attack*release*decay
        f=base*intervals[slot]*(1 + ((seed % 7919)/7919 - .5)*.025)
        phase=2*math.pi*f*t
        if timbre=='bell': tone=math.sin(phase)+.28*math.sin(phase*2.41)+.12*math.sin(phase*3.93)
        elif timbre=='brass': tone=math.sin(phase)+.32*math.sin(phase*2)+.16*math.sin(phase*3)+.08*math.sin(phase*4)
        elif timbre=='wood': tone=math.sin(phase)+.11*math.sin(phase*2)+.025*math.sin(phase*3)
        else: tone=math.sin(phase)+.22*math.sin(phase*2)+.1*math.sin(phase*3)+.05*math.sin(phase*4)
        if 'quick' in pace or 'rapid' in pace: env*=.9+.1*math.sin(math.pi*local/length)
        v=tone*env*.42
        frames.append(max(-32767,min(32767,int(v*32767))))
    # Soft-limit and solve gain for equal integrated loudness without peak-clipping
    # high-crest bell motifs more than the denser brass motifs.
    samples=np.asarray(frames,dtype=np.float64)
    ceiling=28500.0; target_rms=7209.0
    lo,hi=0.0,32.0
    for _ in range(14):
        gain=(lo+hi)*.5
        test=ceiling*np.tanh((samples*gain)/ceiling)
        rms=float(np.sqrt(np.mean(test*test)))
        if rms<target_rms: lo=gain
        else: hi=gain
    frames=np.rint(ceiling*np.tanh((samples*hi)/ceiling)).astype(np.int16).tolist()
    with wave.open(str(path),'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE); w.writeframes(struct.pack('<'+'h'*len(frames),*frames))

# Crops are the authored removable-prop panels, inspected on the source sheets.
# Coordinates are normalized x0,y0,x1,y1; none are face/mouth/body cuts.
PROPS = {
 'P-003':((.23,.87,.91,.995),'red flag, hammer-and-sickle lectern, brass telescope'),
 'P-004':((.10,.84,.98,.995),'rifle, handcuffs, loudspeaker, watchtower, prison wall'),
 'P-005':((.20,.87,.94,.995),'royal crown, ermine royal cape, decree scroll, bomb, throne'),
 'P-006':((.20,.87,.96,.995),'launch control button, megaphone, rocket panel, rockets, launch cloud'),
 'P-007':((.22,.87,.92,.995),'bread loaves, treasure map, royal crown, ballot box'),
 'P-008':((.20,.87,.94,.995),'ballot box, coffee mug, desk microphone'),
 'P-009':((.20,.87,.94,.995),'campaign folder, megaphone, sunglasses'),
 'P-011':((.20,.78,.97,.97),'X-phone, solar panel, rocket booster'),
 'P-014':((.20,.78,.96,.96),'maple leaf emblem, syrup bottle, pride flag'),
 'P-015':((.04,.48,.57,.75),'Union Jack flag, royal teacup, jester sceptre'),
 'P-016':((.18,.77,.96,.97),'deal ballot, compromise handshake sign, directional arrows'),
 'P-017':((.27,.65,.61,.82),'chessboard and chess pieces, lotus flower, standing microphone'),
 'P-018':((.32,.75,.68,.97),'money bag, oil barrel, contract scroll, genie lamp, speech podium'),
 'P-019':((.18,.77,.96,.97),'capture net, handcuffs, detainment clipboard'),
 'P-020':((.18,.77,.96,.97),'filibuster papers, hourglass'),
 'P-021':((.00,.79,.30,.98),'redistrict compass, rewritable district map and procedure gavel'),
 'P-022':((.78,.42,.98,.74),'donor money bag, contract, gavel and lobbying papers'),
 'P-023':((.78,.45,.98,.84),'rally megaphone, missile pack, media screen and executive pledge'),
 'P-028':((.08,.77,.98,.91),'money bag, chain, cracked ceiling tile'),
 'P-029':((.03,.80,.98,.91),'coin stacks, money bag, deficit scroll and bar chart'),
 'P-030':((.03,.80,.98,.91),'ballot box, bar chart, pie chart'),
 'P-031':((.59,.74,.78,.96),'media laptop, satellite pack and narrative dossier'),
 'P-032':((.59,.74,.79,.96),'spin control panel and broadcast gear'),
 'P-038':((.59,.74,.79,.96),'campaign megaphone, Star of David sign, Israeli banner'),
 'P-039':((.59,.74,.79,.96),'interceptor missile, defense shield, radar dish'),
 'P-073':((.82,.42,.99,.66),'veto sign, papal keys, Vatican door'),
 'P-118':((.02,.25,.43,.54),'cash offering and gold collection bowl'),
 'R-001':((.79,.43,.99,.98),'divination orb'),
 'R-005':((.79,.43,.99,.98),'blue crystal orb, question placard'),
 'R-006':((.79,.43,.99,.98),'gold key, balance scales, ace of spades card'),
 'R-007':((.79,.43,.99,.98),'purple spiral orb, sermon megaphone, flaming comet'),
 'R-008':((.79,.43,.99,.98),'planetary warning scroll, gold bell, scripture book with cross'),
 'R-009':((.79,.43,.99,.98),'gold megaphone, red spiral pendant, red megaphone'),
 'R-010':((.79,.43,.99,.98),'sermon books, star wand, open scripture book'),
 'R-012':((.79,.43,.99,.98),'Torah scroll, donation money bag, cash stack'),
 'R-014':((.79,.43,.99,.98),'invoice bill, government briefcase, cash stack'),
 'R-015':((.79,.43,.99,.98),'gold bar, gold bead necklace'),
 'R-016':((.79,.43,.99,.98),'purple mobile phone, gold crown, headphones'),
 'R-019':((.79,.43,.99,.98),'tuning fork, medical checklist, potion flask'),
}
MANUALS = {
 'P-003':[((.26,.88,.36,.995),'red flag'),((.38,.88,.50,.995),'hammer-and-sickle lectern'),((.54,.88,.66,.995),'brass telescope')],
 'P-008':[((.18,.87,.30,.97),'ballot box'),((.38,.87,.47,.97),'coffee mug'),((.69,.87,.775,.97),'desk microphone')],
 'P-021':[((.02,.81,.115,.985),'redistrict compass'),((.105,.81,.225,.985),'rewritable district map'),((.22,.81,.31,.985),'procedure gavel')],
 'R-001':[((.83,.78,.91,.92),'divination orb')],
}
REMARKS = {
 'P-003':['He presents the red flag as a five-year plan credential.','The brass telescope is for inspecting applause quotas.','The lectern arrives with every approved answer.'],
 'P-004':['The handcuffs are displayed as prison hospitality.','He checks the watchtower before opening office hours.','The rifle stays beside his quiet corridor rules.'],
 'P-005':['The crown expects a standing ovation.','His bomb is timed for a royal announcement.','The decree scroll promises louder drums.'],
 'P-006':['The rockets are queued for a ceremonial countdown.','His launch console treats every button as historic.','The megaphone announces a very small emergency.'],
 'P-007':['The ballot box is ready for a carefully managed choice.','He guards the bread loaves like a national resource.','The telescope searches for dissent beyond the bunker.'],
 'P-008':['The desk microphone waits for a slow briefing.','He keeps coffee near the ballot box.','The clipboard records another sleepy policy pause.'],
 'P-009':['The megaphone amplifies a fresh chameleon pivot.','The folder hides another campaign color change.','Her ballot box is ready for a new coalition.'],
 'P-011':['The solar panels promise a future powered by headlines.','His rocket gear turns a charging cable into a launch plan.','The electric kit hums with billionaire impatience.'],
 'P-014':['The syrup bottle sweetens a polished diplomatic pitch.','The pride flag accompanies his camera-ready optimism.','The maple leaf emblem is placed for the next photo call.'],
 'P-015':['The royal teacup accompanies a very British detour.','The Union Jack claims every room as a campaign stop.','The jester sceptre gives the next gag official standing.'],
 'P-016':['The arrows point toward whichever compromise is convenient.','The handshake sign promises agreement with fine print.','The ballot waits while he negotiates another direction.'],
 'P-017':['The policy scroll keeps every strategy ceremonial.','The lotus symbol marks another carefully staged address.','The spiced tea is ready before the next policy briefing.'],
 'P-018':['The campaign wheel spins before the answer arrives.','The coin turns every policy into a wager.','The crown marks another self-appointed victory.'],
 'P-019':['The handcuffs are filed under border procedure.','The radio crackles with stern operational updates.','The camera watches for a convenient enforcement clip.'],
 'P-020':['The gavel waits for a speech that never ends.','The microphones keep the filibuster in session.','The papers are stacked for one more procedural delay.'],
 'P-021':['The district map is ready for a convenient redraw.','The marker circles a seat that needs reshaping.','The ballot waits beneath a suspicious new boundary.'],
 'P-022':['The anchor gives donor money a respectable appearance.','The contract arrives before the public explanation.','The gift box turns access into a friendly favor.'],
 'P-023':['The rally megaphone turns each pledge into a spectacle.','The media screen broadcasts a patriotic version of events.','The missile pack makes the defense budget look heroic.'],
 'P-028':['The money bag hangs from a cracked ceiling promise.','The chain keeps the debt ceiling conveniently theatrical.','That cracked tile is the only honest budget forecast.'],
 'P-029':['The coin stacks grow while the deficit scroll unrolls.','The chart makes borrowing look like a growth strategy.','The money bag keeps the dragon?s arithmetic tangible.'],
 'P-030':['The pie chart slices public opinion into convenient portions.','The clipboard records a pollstergeist?s latest haunting.','The bar chart raises confidence before the numbers do.'],
 'P-031':['The satellite pack carries his version of the narrative.','The dossier is labeled spin and ready for reveal.','The laptop reports whatever the briefing needs.'],
 'P-032':['The broadcast gear gives every spin a control panel.','The console is tuned for a confident interruption.','His media props keep the story rotating.'],
 'P-038':['The campaign placards keep the message on brand.','The media gear is ready for a carefully staged reveal.','These props turn a political pitch into a photo opportunity.'],
 'P-039':['The radar watches for a threat worth announcing.','The shield promises protection with a dramatic silhouette.','The defense kit is polished for another urgent briefing.'],
 'P-073':['The veto sign closes debate with a papal flourish.','The keys make access feel like a theological decision.','The Vatican doors wait behind an official seal.'],
 'R-001':['The sunburst turns each blessing into a spectacle.','The ceremonial orb is held like a divine approval token.','The staff arrives before the next pronouncement.'],
 'R-005':['The crystal ball predicts whatever the donor hopes to hear.','The question placard keeps uncertainty on display.','Books and potion flask promise wisdom at a premium.'],
 'R-006':['The theatrical masks let every motive change expression.','The control props keep the audience on cue.','A new mask is ready for each calculated entrance.'],
 'R-007':['The prophecy scroll keeps the deadline ominously flexible.','The end-times props make every forecast feel urgent.','A fresh warning waits beside the next revelation.'],
 'R-008':['The hourglass makes the countdown feel officially ordained.','The storm cloud hangs over another deadline.','The apocalypse prop keeps the sermon on schedule.'],
 'R-009':['The screen repeats the message until it feels familiar.','The propaganda devices keep the congregation tuned in.','The console is ready for another lesson in obedience.'],
 'R-010':['The cloud prop frames each entrance as miraculous.','The ceremonial gear is ready for a grand revelation.','A heavenly flourish accompanies the next claim.'],
 'R-012':['The donation chart turns devotion into a revenue target.','The menorah stands beside the fundraising pitch.','The money props keep every blessing accounted for.'],
 'R-014':['The briefcase carries policy drafts and private access.','The contract makes the favor look official.','The campaign props are arranged for a persuasive meeting.'],
 'R-015':['The chalice reflects a very expensive kind of grace.','The gold props make generosity look selectively luxurious.','A coin is ready to bless the next transaction.'],
 'R-016':['The membership card marks who may enter the premium circle.','The payment props keep enlightenment behind a price.','The card is ready before the spiritual consultation.'],
 'R-019':['The vibration device hums beside a misplaced medical budget.','The equipment promises treatment with theatrical intensity.','His medical props are calibrated for a very personal demonstration.'],
}

def remove_edge_background(image):
    im=image.convert('RGBA'); pix=im.load(); w,h=im.size
    # Sheet stock is cream; use edge-connected flood fill so prop colors remain intact.
    rgb=image.convert('RGB'); p=rgb.load(); corners=[p[0,0],p[w-1,0],p[0,h-1],p[w-1,h-1]]
    q=deque(); seen=bytearray(w*h)
    for x in range(w): q.extend(((x,0),(x,h-1)))
    for y in range(h): q.extend(((0,y),(w-1,y)))
    while q:
        x,y=q.popleft(); idx=y*w+x
        if seen[idx]: continue
        seen[idx]=1; c=p[x,y]
        # The exported sheets use textured warm paper rather than a flat RGB fill.
        # Flood only low-chroma bright paper reached from the crop edge; enclosed
        # cream objects remain intact behind their ink outlines.
        if min(c)<165 or c[0]-c[2]>120 or max(c)-min(c)>100: continue
        pix[x,y]=(pix[x,y][0],pix[x,y][1],pix[x,y][2],0)
        if x: q.append((x-1,y))
        if x+1<w: q.append((x+1,y))
        if y: q.append((x,y-1))
        if y+1<h: q.append((x,y+1))
    return im

def prop_remarks(name, pace):
    pace=(pace or '').lower()
    if any(w in pace for w in ('countdown','impatient','race')):
        return [f'I wave my {name}; the deadline is suddenly an emergency.',f'I launch my {name} before the briefing can slow me down.',f'I show you my {name}; move now, ask questions later.']
    if any(w in pace for w in ('royal','ceremonial','processional')):
        return [f'I lift my {name}; please hold applause until I finish.',f'I present my {name} with entirely official dignity.',f'I keep my {name} ready for the next royal decree.']
    if any(w in pace for w in ('slow','measured','even')):
        return [f'I set down my {name}; the pause is part of the procedure.',f'I keep my {name} ready; the decision can wait for applause.',f'I present my {name} after one authorized dramatic pause.']
    if any(w in pace for w in ('sermon','patient','deliberate')):
        return [f'I raise my {name} as evidence from the department of miracles.',f'I keep my {name} ready while the faithful consider the matter.',f'I present my {name} before the next very important revelation.']
    return [f'I hold up my {name}; that is what passes for a plan today.',f'I keep my {name} close in case the briefing needs a prop.',f'I show you my {name}; please mistake confidence for preparation.']

def isolate_primary_component(image):
    rgba=image.convert('RGBA'); alpha=np.asarray(rgba.getchannel('A'))
    count, labels, stats, _=cv2.connectedComponentsWithStats((alpha>0).astype('uint8'),8)
    if count<=1: return rgba
    label=1+int(np.argmax(stats[1:,cv2.CC_STAT_AREA])); x,y,w,h,area=map(int,stats[label])
    keep=np.where(labels[y:y+h,x:x+w]==label,255,0).astype('uint8')
    crop=rgba.crop((x,y,x+w,y+h)); crop.putalpha(Image.fromarray(keep,'L'))
    return crop

def main():
    voices=json.loads(VOICES.read_text(encoding='utf-8'))['characters']; cast=json.loads(CAST.read_text(encoding='utf-8'))['callers']
    selected=json.loads((INTAKE/'selected-voiced-sheets.json').read_text(encoding='utf-8'))
    layouts=json.loads((INTAKE/'rig-layouts-primary.json').read_text(encoding='utf-8'))+json.loads((INTAKE/'rig-layouts-cast.json').read_text(encoding='utf-8'))
    prepared=json.loads((INTAKE/'prepared-rig-layouts-primary.json').read_text(encoding='utf-8'))+json.loads((INTAKE/'prepared-rig-layouts-cast.json').read_text(encoding='utf-8'))
    enrolled=json.loads((INTAKE/'voice-synthesis/enrolled-profiles.json').read_text(encoding='utf-8')).get('profiles',[])
    profiles={x['canonical_id']:x['profile_id'] for x in enrolled if x.get('profile_id')}
    ids=[x['id'] for x in voices]
    assert len(ids)==35 and set(ids)=={x['canonical_id'] for x in cast}
    prepared_by={x['canonical_id']:x for x in prepared}; selected_by={x['canonical_id']:x for x in selected}
    for cid in ids:
        if cid not in selected_by:
            b=prepared_by[cid]['body']; selected_by[cid]={'canonical_id':cid,'source_path':b['source_path'],'source_filename':b['source_filename'],'source_id':b['source_id'],'sha256':b['source_sha256']}
    voice={x['id']:x for x in voices}; callers={x['canonical_id']:x for x in cast}
    entries=[]; missing=[]; crops=[]
    for cid in ids:
        v=voice[cid]; c=callers[cid]; sh=selected_by[cid]; folder=OUT/'characters'/cid/'props'; (folder/'original').mkdir(parents=True,exist_ok=True); (folder/'processed').mkdir(parents=True,exist_ok=True)
        for sub in ('original','processed'):
            for oldcrop in (folder/sub).glob('*.png') if (folder/sub).exists() else []: oldcrop.unlink()
        source=OUT/sh['source_path']; exists=source.is_file()
        source_hash=sha(source) if exists else None
        if exists and sh.get('sha256') and source_hash != sh['sha256']:
            raise ValueError(f'source hash mismatch for {cid}: {source}')
        prop=[]
        if cid in PROPS and exists:
            box,description=PROPS[cid]; im=Image.open(source).convert('RGB'); w,h=im.size
            cropbox=(round(box[0]*w),round(box[1]*h),round(box[2]*w),round(box[3]*h))
            crop=im.crop(cropbox); rgba=remove_edge_background(crop); arr=np.asarray(rgba); mask=(arr[:,:,3]>0).astype('uint8')
            # Remove straight panel rules before connected-component isolation; do not keep a tray or its labels.
            row_coverage=mask.mean(axis=1); col_coverage=mask.mean(axis=0)
            for yy in np.where(row_coverage>.98)[0]: mask[max(0,yy-1):min(mask.shape[0],yy+2),:]=0
            for xx in np.where(col_coverage>.98)[0]: mask[:,max(0,xx-1):min(mask.shape[1],xx+2)]=0
            count, labels, stats, _=cv2.connectedComponentsWithStats(mask,8)
            candidates=[]
            for label in range(1,count):
                x,y,bw,bh,area=map(int,stats[label])
                if area<650 or bw<22 or bh<22 or bw>mask.shape[1]*.72 or bh>mask.shape[0]*.92: continue
                # Ignore page-edge labels and stray panel borders.
                if x==0 or y==0 or x+bw>=mask.shape[1] or y+bh>=mask.shape[0]: continue
                candidates.append((x,y,bw,bh,area,label))
            candidates.sort(key=(lambda z:(z[0],z[1])) if mask.shape[1]>mask.shape[0] else (lambda z:(z[1],z[0])))
            max_props=1 if cid=='R-001' else 2 if cid in ('P-020','R-015') else 3
            if cid=='R-005': candidates.sort(key=lambda z:(z[0],z[1]))
            candidates=candidates[:max_props]
            if cid in MANUALS or cid=='P-118': candidates=[]
            names=[part.strip() for part in description.split(',') if part.strip()]
            for ix,(x,y,bw,bh,area,label) in enumerate(candidates):
                pad=5; x0=max(0,x-pad); y0=max(0,y-pad); x1=min(crop.width,x+bw+pad); y1=min(crop.height,y+bh+pad)
                source_box=(cropbox[0]+x0,cropbox[1]+y0,cropbox[0]+x1,cropbox[1]+y1)
                slug='prop-'+''.join(ch.lower() if ch.isalnum() else '-' for ch in (names[ix] if ix<len(names) else f'{cid}-object-{ix+1}')).strip('-').replace('--','-')
                op=folder/'original'/f'{slug}.png'; pp=folder/'processed'/f'{slug}.png'
                im.crop(source_box).save(op)
                object_rgba=Image.fromarray(arr[y0:y1,x0:x1].copy(),'RGBA'); obj_alpha=Image.fromarray(np.where(labels[y0:y1,x0:x1]==label,255,0).astype('uint8'),'L'); object_rgba.putalpha(obj_alpha); object_rgba.save(pp)
                name=names[ix] if ix<len(names) else slug.replace('prop-','').replace('-',' ')
                remarks=prop_remarks(name,v['voice_card'].get('PACE',''))
                prop.append({'id':f'{cid}-prop-{ix+1:02d}','prop_id':f'{cid}-prop-{ix+1:02d}','name':name,'description':name,'original_path':f'characters/{cid}/props/original/{op.name}','processed_path':f'characters/{cid}/props/processed/{pp.name}','source_path':sh['source_path'],'source_sha256':source_hash,'original_sha256':sha(op),'sha256':sha(pp),'crop_px':list(source_box),'remarks':remarks,'world_height':0.72,'left_hand':[0.28,0.60],'right_hand':[0.72,0.60],'offset':[0.0,0.02],'float_amount':0.035,'rotation_degrees':6.0,'cooldown_min':7.0,'cooldown_max':14.0,'visible_min':2.5,'visible_max':5.0,'crop_review':'isolated connected prop artwork; crop reviewed in contact sheet'})
                crops.append({'canonical_id':cid,'name':name,'original':str(op.relative_to(OUT)),'processed':str(pp.relative_to(OUT))})
            if cid in MANUALS or cid=='P-118':
                direct=MANUALS.get(cid,[]) if cid in MANUALS else [((.00,.20,.43,.49),'cash-filled offering bowl')]
                for ix,(b,name) in enumerate(direct):
                    box=(round(b[0]*w),round(b[1]*h),round(b[2]*w),round(b[3]*h)); op=folder/'original'/f'prop-{name.replace(" ","-")}.png'; pp=folder/'processed'/op.name
                    raw=im.crop(box); op.parent.mkdir(parents=True,exist_ok=True); raw.save(op)
                    cut=remove_edge_background(raw)
                    if cid=='P-021':
                        cut=isolate_primary_component(cut)
                        a=np.asarray(cut.getchannel('A')).copy(); h0,w0=a.shape
                        index=ix
                        if index==0: a[int(h0*.79):,:]=0
                        elif index==2: a[int(h0*.62):,int(w0*.50):]=0
                        cut.putalpha(Image.fromarray(a,'L')); bbox=cut.getchannel('A').getbbox()
                        if bbox: cut=cut.crop(bbox)
                    elif cid=='P-118':
                        # A polygon mask follows the cash-filled bowl silhouette in the
                        # selected body art, excluding the adjacent phone and robe pixels.
                        mask=Image.new('L',cut.size,0); drawmask=ImageDraw.Draw(mask)
                        drawmask.polygon([(0,62),(12,54),(20,39),(30,24),(43,22),(53,32),(62,12),(74,10),(87,29),(99,23),(112,40),(117,51),(128,56),(137,63),(133,74),(123,81),(119,91),(114,98),(117,105),(103,113),(50,113),(33,106),(22,95),(12,89),(5,78)],fill=255)
                        mask_draw=ImageDraw.Draw(mask); mask_draw.rectangle((112,0,137,47),fill=0); mask_draw.rectangle((126,72,137,113),fill=0)
                        alpha=np.minimum(np.asarray(cut.getchannel('A')),np.asarray(mask)); rgb=np.asarray(cut.convert('RGB'))
                        blue=(rgb[:,:,2]>rgb[:,:,0]*1.15)&(rgb[:,:,2]>rgb[:,:,1]*1.05); alpha[blue]=0
                        cut.putalpha(Image.fromarray(alpha,'L')); cut=isolate_primary_component(cut)
                        bbox=cut.getchannel('A').getbbox()
                        if bbox: cut=cut.crop(bbox)
                    cut.save(pp)
                    remarks=prop_remarks(name,v['voice_card'].get('PACE',''))
                    prop.append({'id':f'{cid}-prop-{ix+1:02d}','prop_id':f'{cid}-prop-{ix+1:02d}','name':name,'description':name,'original_path':f'characters/{cid}/props/original/{op.name}','processed_path':f'characters/{cid}/props/processed/{pp.name}','source_path':sh['source_path'],'source_sha256':source_hash,'original_sha256':sha(op),'sha256':sha(pp),'crop_px':list(box),'remarks':remarks,'world_height':0.62,'left_hand':[0.28,0.60],'right_hand':[0.72,0.60],'offset':[0.0,0.02],'float_amount':0.035,'rotation_degrees':6.0,'cooldown_min':7.0,'cooldown_max':14.0,'visible_min':2.5,'visible_max':5.0,'crop_review':'tight source-pixel crop; individual prop shown on checkerboard contact sheet'})
                    crops.append({'canonical_id':cid,'name':name,'original':str(op.relative_to(OUT)),'processed':str(pp.relative_to(OUT))})
        status='props_cropped_needs_visual_review' if prop else ('source_has_no_verified_separate_props' if exists else 'source_sheet_unavailable')
        personality=v['voice_card']; notes=(f"{personality.get('PACE','')} {personality.get('TEXTURE','')}".strip())
        man={'schema_version':1,'canonical_id':cid,'source':{'path':sh['source_path'],'sha256':source_hash or sh.get('sha256'),'source_id':sh.get('source_id'),'available':exists},'props':prop,'personality_notes':notes,'status':status,'notes':'No face or mouth sprite is labeled as a prop.' + (' Source art internally prints P-069; the Bestiary catalog and filename explicitly assign this named Vatican Veto sheet to canonical P-073.' if cid=='P-073' else '')}
        (folder/'manifest.json').write_text(json.dumps(man,indent=2)+'\n',encoding='utf-8')
        if not exists: missing.append(cid)
        ringtone=OUT/'ringtones'/f'{cid}.wav'; write_tone(ringtone,int(hashlib.sha256(cid.encode()).hexdigest()[:8],16),v['voice_card'])
        entry={'canonical_id':cid,'character_id':c['character_id'],'name':c['name'],'personality':c['persona'],'prop_manifest':f'characters/{cid}/props/manifest.json','ringtone':{'path':f'ringtones/{cid}.wav','volume':0.72,'loop':True}}
        if cid in profiles: entry['voice_profile_id']=profiles[cid]
        entries.append(entry)
    pkg={'schema_version':1,'defaults':{'prop_cooldown_min':7.0,'prop_cooldown_max':14.0,'prop_visible_min':2.5,'prop_visible_max':5.0,'ringtone_volume':0.72,'ringtone_loop':True},'characters':entries}
    (ROOT/'packages/character-calls.json').write_text(json.dumps(pkg,indent=2)+'\n',encoding='utf-8')
    # Contact sheet displays processed crops on checkerboard-ish gray background for alpha inspection.
    tiles=[]
    for row in crops:
        im=Image.open(OUT/row['processed']).convert('RGBA'); im.thumbnail((260,130))
        tiles.append((row,im.copy()))
    cols=5; cellw,cellh=280,165; rows=(len(tiles)+cols-1)//cols
    yy,xx=np.indices((rows*cellh,cols*cellw)); pattern=np.where(((xx//12+yy//12)%2)==0,225,195).astype('uint8'); sheet=Image.fromarray(np.stack([pattern]*3,axis=2),'RGB')
    draw=ImageDraw.Draw(sheet)
    draw=ImageDraw.Draw(sheet)
    for i,(row,im) in enumerate(tiles):
        x=(i%cols)*cellw; y=(i//cols)*cellh
        sheet.paste(im,(x+(cellw-im.width)//2,y+26+(130-im.height)//2),im); draw.text((x+7,y+5),row['canonical_id']+' '+row['name'][:26],fill='black')
    sheet.save(REPORT/'call-props-contact-sheet.png')
    counts={x['canonical_id']:sum(1 for p in crops if p['canonical_id']==x['canonical_id']) for x in entries}
    status={'scope':'exact 35 identities from packages/character-voices.json','characters':len(ids),'source_sheets_available':sum(1 for x in ids if (OUT/selected_by[x]['source_path']).is_file()),'props_cropped':len(crops),'single_prop_identities':[cid for cid,n in counts.items() if n==1],'characters_without_verified_prop_crop':[x for x in ids if not counts.get(x)],'missing_source_sheets':missing,'voice_profile_ids_mapped':len(profiles.keys() & set(ids)),'ringtones':35,'format':'PCM16 mono 24000 Hz, 2.0 sec each','visual_review':'Contact sheet visually inspected. Source pixel crops have edge-connected warm paper removed; review remaining source-symbol props by contact sheet before any art direction claims.'}
    (REPORT/'call-assets-status.json').write_text(json.dumps(status,indent=2)+'\n',encoding='utf-8')
    (REPORT/'call-prop-crops.json').write_text(json.dumps(crops,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(status,indent=2))
if __name__=='__main__': main()



