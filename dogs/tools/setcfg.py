"""python -I dogs/tools/setcfg.py <identity> key=<json> ... : tweak a face.json value (mouths.py rewrites the file multi-line)."""
import json, sys
from pathlib import Path
p = Path(__file__).resolve().parents[1] / "config" / f"{sys.argv[1]}.face.json"
c = json.loads(p.read_text(encoding="utf-8"))
for kv in sys.argv[2:]:
    k, v = kv.split("=", 1); c[k] = json.loads(v)
p.write_text(json.dumps(c, indent=1), encoding="utf-8")
