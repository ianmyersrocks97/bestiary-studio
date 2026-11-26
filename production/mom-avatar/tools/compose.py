import sys, os
from PIL import Image, ImageDraw
ev = os.path.join(os.path.dirname(__file__), '..', 'evidence')
def lab(im, t):
    d = ImageDraw.Draw(im); d.rectangle([0,0,len(t)*7+6,14], fill=(0,0,0)); d.text((3,2), t, fill=(255,255,255)); return im
def gate1():
    g = os.path.join(ev, 'gate1')
    a = Image.open(os.path.join(g, 'center_3q_right.png')).convert('RGB')
    b = Image.open(os.path.join(os.path.dirname(__file__), '..', '..', '..', 'docs', 'mom-avatar', 'ref-mom-logo.png')).convert('RGBA')
    bg = Image.new('RGBA', b.size, (128,128,128,255)); bg.alpha_composite(b); b = bg.convert('RGB').resize((1024,1024))
    out = Image.new('RGB', (2048,1024)); out.paste(b,(0,0)); out.paste(a,(1024,0))
    out.save(os.path.join(g, 'compare_logo.png'))
    for h in ('left','center','right'):
        tiles = [Image.open(os.path.join(g, f'head_{h}_yaw{y}_pitch{p}.png')).convert('RGB') for y,p in ((-25,0),(0,0),(25,0),(0,12),(0,-12))]
        for t,(y,p) in zip(tiles, ((-25,0),(0,0),(25,0),(0,12),(0,-12))): lab(t, f'yaw {y} pitch {p}')
        w,hh = tiles[0].size; s = Image.new('RGB', (w*5, hh))
        for i,t in enumerate(tiles): s.paste(t,(i*w,0))
        s.save(os.path.join(g, f'heads_{h}.png'))
def gate2():
    g = os.path.join(ev, 'gate2'); names = ['REST','MBP','NARROW_EE_TEETH','OPEN_EH','OPEN_AA','ROUND_O','PUCKER_UW','FV','L']
    W,H = 400,500; sheet = Image.new('RGB', (W*9, H*3))
    for r,h in enumerate(('left','center','right')):
        for c,n in enumerate(names):
            im = Image.open(os.path.join(g,'cells',f'{h}_{c}_{n}.png')).convert('RGB'); lab(im, f'{h} {n}'); sheet.paste(im,(c*W,r*H))
    sheet.save(os.path.join(g,'contact_sheet_3x9.png'))
    strip = Image.new('RGB',(W*6,H))
    for i in range(6):
        im = Image.open(os.path.join(g,f'sweep_{i}.png')).convert('RGB'); lab(im, f'OPEN_AA {i/5:.1f}'); strip.paste(im,(i*W,0))
    strip.save(os.path.join(g,'sweep_strip.png'))
    cl = ['closure_0_rest','closure_1_smile','closure_2_mbp','closure_3_mbp_plus_smile','closure_4_mbp_plus_aa_plus_smile','closure_5_aa_plus_smile_brow']
    strip = Image.new('RGB',(W*6,H))
    for i,n in enumerate(cl):
        im = Image.open(os.path.join(g,n+'.png')).convert('RGB'); lab(im, n[10:]); strip.paste(im,(i*W,0))
    strip.save(os.path.join(g,'closure_strip.png'))
{'gate1':gate1,'gate2':gate2}[sys.argv[1]]()
