"""best.jpg: top usable_anchor frames per identity (picked by eye; edit PICKS) -> C:/dogs-work/clips/best.jpg"""
import subprocess, io
from PIL import Image, ImageDraw
FF = "C:/Users/ianmy/AppData/Local/Microsoft/WinGet/Packages/Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe/ffmpeg-9.0-full_build/bin/ffmpeg.exe"
C = "C:/dogs-work/clips"
PICKS = {"corgi": [("185054441_07", "navy jacket + light-blue shirt"), ("191910187_06", "brown robe + striped shirt"), ("190637556_03", "grey tweed blazer + black shirt")],
         "basset": [("203213817_01", "maroon sweater + orange/black cap"), ("205437203_03", "dark tweed + white cap"), ("205632378_17", "maroon Lakers cap")]}
TS = {"205437203_03": 7, "190637556_03": 0.5}
W, H = 640, 360
im = Image.new("RGB", (3 * W, 2 * (H + 20)))
d = ImageDraw.Draw(im)
for r, (ident, lst) in enumerate(PICKS.items()):
    for c, (k, label) in enumerate(lst):
        raw = subprocess.run([FF, "-v", "error", "-ss", str(TS.get(k, 3)), "-i", f"{C}/cut/{ident}/{k}.mp4", "-frames:v", "1", "-vf", f"scale={W}:{H}", "-f", "image2pipe", "-vcodec", "bmp", "-"], capture_output=True).stdout
        im.paste(Image.open(io.BytesIO(raw)), (c * W, r * (H + 20) + 20))
        d.text((c * W + 4, r * (H + 20) + 4), f"{ident} {k} | {label}", fill="yellow")
im.save(f"{C}/best.jpg", quality=88)
