"""Debug: contact strip of 8 sprites over body mouth. python -I dogs/tools/strip.py <id>"""
import json, sys
from pathlib import Path
from PIL import Image
D = Path(__file__).resolve().parents[1]
i = sys.argv[1]
lay = json.loads((D/"work/sheets"/f"{i}.layout.json").read_text())
cfg = json.loads((D/"config"/f"{i}.face.json").read_text())
sh = Image.open(D/"work/sheets"/f"{i}.png")
bw, bh = lay["body_box_px"][2:]
mx, my, mw, mh = [round(a*b) for a, b in zip(cfg["mouth_norm"], (bw, bh, bw, bh))]
pad = 70
cells = []
for v, (x, y, w, h) in lay["sprites"].items():
    c = Image.new("RGBA", (mw+2*pad, mh+2*pad), (50, 50, 60, 255))
    c.alpha_composite(sh.crop((0, 0, bw, bh)).crop((mx-pad, my-pad, mx+mw+pad, my+mh+pad)))
    c.alpha_composite(sh.crop((x, y, x+w, y+h)), (pad, pad)); cells.append(c)
W = cells[0].width
out = Image.new("RGB", (W*4, cells[0].height*2))
for k, c in enumerate(cells): out.paste(c.convert("RGB"), ((k % 4)*W, (k//4)*c.height))
out.save(D/"work/scratch"/f"{i}_strip.png")
