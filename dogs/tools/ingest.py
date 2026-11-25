"""Copy uploaded dog photos into source-private/, hash them, and build contact sheets.

Usage: python -I dogs/tools/ingest.py
"""
import hashlib, json, shutil, sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageOps

ROOT = Path(__file__).resolve().parents[1]
ATT = Path.home() / ".t3/userdata/attachments"
PREFIX = "1fe2b5cc-662c-417c-bea4-1fa0dc1c4668-"
ORIG = ROOT / "source-private/originals"
SHEETS = ROOT / "source-private/sheets"


def load_map():
    rows = []
    for line in (ROOT / "manifests/upload-map.txt").read_text().splitlines():
        if line.strip() and not line.startswith("#"):
            label, att, batch = line.split()
            rows.append((label, att, int(batch)))
    return rows


def main():
    ORIG.mkdir(parents=True, exist_ok=True)
    SHEETS.mkdir(parents=True, exist_ok=True)
    rows = sorted(load_map())
    assert len({r[0] for r in rows}) == len(rows), "duplicate upload label"
    records = []
    for label, att, batch in rows:
        src = ATT / f"{PREFIX}{att}.jpg"
        dst = ORIG / f"{label}.jpg"
        if not dst.exists():
            shutil.copy2(src, dst)
        data = dst.read_bytes()
        with Image.open(dst) as im:
            w, h = ImageOps.exif_transpose(im).size
        records.append({"upload_label": f"{label}.jpg", "batch": batch, "file": f"source-private/originals/{label}.jpg",
                        "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data), "width": w, "height": h})
    dupes = {}
    for r in records:
        dupes.setdefault(r["sha256"], []).append(r["upload_label"])
    (ROOT / "manifests/photos/uploads.json").write_text(json.dumps(
        {"schema": "dogs.uploads.v1", "count": len(records), "byte_identical_groups": [v for v in dupes.values() if len(v) > 1],
         "photos": records}, indent=1))

    # contact sheets: 8 x 4 labeled thumbnails
    tw, th, per = 180, 320, 32
    for i in range(0, len(records), per):
        chunk = records[i:i + per]
        sheet = Image.new("RGB", (tw * 8, (th + 22) * 4), "black")
        d = ImageDraw.Draw(sheet)
        for j, r in enumerate(chunk):
            with Image.open(ROOT / r["file"]) as im:
                t = ImageOps.fit(ImageOps.exif_transpose(im).convert("RGB"), (tw, th))
            x, y = (j % 8) * tw, (j // 8) * (th + 22)
            sheet.paste(t, (x, y + 22))
            d.text((x + 4, y + 4), r["upload_label"][:-4], fill="yellow")
        sheet.save(SHEETS / f"sheet_{i // per + 1:02d}.jpg", quality=80)
    print(f"{len(records)} photos ingested; byte-identical groups: {[v for v in dupes.values() if len(v) > 1]}")


if __name__ == "__main__":
    sys.exit(main())
