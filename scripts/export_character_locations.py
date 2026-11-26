"""Export a searchable review of the exact location map used by the player."""
from __future__ import annotations

import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "production" / "character-location-map.html"


def export(root=ROOT, output=OUTPUT):
    package = json.loads((root / "packages/character-locations.json").read_text(encoding="utf-8"))
    esc = html.escape
    character_rows = []
    for cid, row in package["characters"].items():
        choices = []
        for rank, (sid, weight) in enumerate(zip(row["location_ids"], row["weights"]), 1):
            name = package["locations"][sid]["name"]
            percent = round(weight / sum(row["weights"]) * 100)
            choices.append(f'<div class="choice"><span>{rank}. {esc(name)}</span><b>{percent}%</b>'
                           f'<div class="track"><i style="width:{percent}%"></i></div></div>')
        character_rows.append(f'<tr><td><strong>{esc(row["name"])}</strong><small>{cid}</small></td>'
                              f'<td>{"".join(choices)}<details><summary>Why these places</summary>{esc(row["reason"])}</details></td></tr>')
    places = {}
    for row in package["locations"].values():
        places.setdefault(row["name"], row)
    location_rows = []
    for name, row in sorted(places.items()):
        ranked = "".join(f'<li>{esc(c["name"])}</li>' for c in row["callers"][:3])
        other = "".join(f'<p><b>{esc(c["name"])}</b><br>{esc(c["reason"])}</p>' for c in row["callers"])
        location_rows.append(f'<tr><td><strong>{esc(name)}</strong><small>{esc(row["reason"])}</small></td>'
                             f'<td><ol>{ranked}</ol><details><summary>All fits and reasons</summary>{other}</details></td></tr>')
    template = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Bestiary character and location map</title><style>

*{box-sizing:border-box}body{margin:0;color:var(--foreground,#282331);font:14px var(--font-sans,system-ui,sans-serif)}
.counts{display:flex;gap:24px;flex-wrap:wrap;margin-bottom:18px}.counts b{font-size:26px;display:block}.counts span{color:var(--muted-foreground,#706b78)}
.controls{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:12px}button,input{font:inherit;color:inherit;border:1px solid var(--border,#d9d5df);border-radius:var(--radius,10px);padding:10px 12px;background:transparent}button{cursor:pointer}button[aria-pressed=true]{background:var(--primary,#7652b0);color:var(--primary-foreground,#fff);border-color:var(--primary,#7652b0)}input{flex:1;min-width:180px}input:focus-visible,button:focus-visible{outline:2px solid var(--primary,#7652b0);outline-offset:2px}
.scroll{max-height:500px;overflow:auto;border-block:1px solid var(--border,#d9d5df)}table{border-collapse:collapse;width:100%;table-layout:fixed}th{text-align:left;padding:12px 10px;background:var(--card,#faf9fc);position:sticky;top:0;z-index:1}td{vertical-align:top;padding:14px 10px;border-top:1px solid var(--border,#d9d5df)}th:first-child{width:33%}strong{font-weight:650}small{display:block;color:var(--muted-foreground,#706b78);margin-top:6px;line-height:1.5}.choice{display:grid;grid-template-columns:1fr 36px;gap:4px 10px;margin-bottom:9px;font-size:13px}.choice b{text-align:right}.track{grid-column:1/3;height:3px;background:var(--border,#d9d5df);border-radius:4px;overflow:hidden}.track i{display:block;height:3px;background:var(--chart-1,#7652b0)}details{color:var(--muted-foreground,#706b78);font-size:12px;line-height:1.5}summary{cursor:pointer;margin:8px 0}ol{margin:0;padding-left:20px}li{padding-bottom:8px}p{line-height:1.5}.note{font-size:12px;color:var(--muted-foreground,#706b78);margin-top:12px}.result{font-size:12px;color:var(--muted-foreground,#706b78);margin:0 0 10px}[hidden]{display:none!important}
@media(max-width:440px){th:first-child{width:35%}td,th{padding:12px 7px}.counts{gap:16px}.choice{font-size:12px}}
</style></head><body>
<div class="counts"><div><b>37</b><span>characters</span></div><div><b>151</b><span>named locations</span></div><div><b>266</b><span>scene versions</span></div></div>
<div class="controls"><button type="button" id="characters-tab" aria-pressed="true">By character</button><button type="button" id="locations-tab" aria-pressed="false">By location</button><input id="search" type="search" aria-label="Search characters or locations" placeholder="Find a character or place"></div>
<p class="result" id="result" role="status"></p>
<div class="scroll"><table id="characters"><thead><tr><th scope="col">Character</th><th scope="col">Likely locations</th></tr></thead><tbody>CHARACTER_ROWS</tbody></table>
<table id="locations" hidden><thead><tr><th scope="col">Location</th><th scope="col">Most likely callers</th></tr></thead><tbody>LOCATION_ROWS</tbody></table></div>
<p class="note">Automatic calls and caller rotation favor each character's three places at 60% / 30% / 10%. Next Location cycles those fits. Every supplied location remains available for manual staging. These are creative staging weights; alternate versions share the same caller ranking.</p>
<script>
let mode='characters';const q=document.getElementById('search');
function update(){const text=q.value.toLocaleLowerCase();let n=0;for(const id of ['characters','locations']){const table=document.getElementById(id);table.hidden=id!==mode;for(const row of table.tBodies[0].rows){row.hidden=!row.textContent.toLocaleLowerCase().includes(text);if(id===mode&&!row.hidden)n++}}document.getElementById('result').textContent=n+' '+(mode==='characters'?'characters':'locations')+' shown';for(const id of ['characters','locations'])document.getElementById(id+'-tab').setAttribute('aria-pressed',String(id===mode))}
q.addEventListener('input',update);for(const id of ['characters','locations'])document.getElementById(id+'-tab').addEventListener('click',()=>{mode=id;update()});update();
</script></body></html>"""
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(template.replace("CHARACTER_ROWS", "".join(character_rows)).replace("LOCATION_ROWS", "".join(location_rows)), encoding="utf-8")
    return output


if __name__ == "__main__":
    print(export())
