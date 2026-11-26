"""Build seams.jpg, loops_sheet.jpg and manifests/loops.json from C:/dogs-work/loops/_t outputs."""
import json, glob, os, numpy as np, cv2
OUT = "C:/dogs-work/loops"
res = [json.load(open(f)) for f in sorted(glob.glob(OUT + "/_t/*.json")) if not f.endswith("picks.json")]
res = [r for r in res if r.get("slug") and not r["slug"].startswith("_")]
def lab(im, t):
    return cv2.putText(cv2.putText(im, t, (6, 22), 0, .6, (0, 0, 0), 4), t, (6, 22), 0, .6, (0, 255, 255), 1)
seam_rows, mids = [], []
for r in res:
    p = np.load("%s/_t/%s_pair.npy" % (OUT, r["slug"]))
    a, b = [cv2.cvtColor(cv2.resize(x, (480, 270)), cv2.COLOR_RGB2BGR) for x in p]
    d = np.clip(cv2.absdiff(a, b) * 4, 0, 255)
    seam_rows.append(np.hstack([lab(a, "%s/%s LAST" % (r["identity"], r["slug"])), lab(b, "FIRST  x%.2f" % r["seam_score"]), lab(d, "diff x4")]))
    m = cv2.imread("%s/_t/%s_mid.jpg" % (OUT, r["slug"]))
    mids.append(lab(cv2.resize(m, (480, 270)), "%s/%s %.1fs" % (r["identity"], r["slug"], r["duration_s"])))
cv2.imwrite(OUT + "/seams.jpg", np.vstack(seam_rows))
while len(mids) % 3: mids.append(np.zeros_like(mids[0]))
cv2.imwrite(OUT + "/loops_sheet.jpg", np.vstack([np.hstack(mids[i:i+3]) for i in range(0, len(mids), 3)]))
json.dump({"loops": res}, open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "manifests", "loops.json"), "w"), indent=1)
print(len(res), "loops")
