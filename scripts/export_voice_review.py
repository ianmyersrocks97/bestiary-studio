#!/usr/bin/env python3
"""Export a self-contained HTML voice/character review from prepared animation kits.

Reads <work>/animation-kit/<cid>/rig.json (+ body.png, eyes_<emotion>_<side>.png)
and <work>/voice-character-map.json, then writes a single self-contained HTML
review page. Body and eye sprites are embedded as base64 data URIs; audio clips
are referenced by relative path under <work>/clips/ (never base64).
"""
from __future__ import annotations

import argparse
import base64
import html
import json
import sys
from pathlib import Path

EMOTIONS = ["idle", "listen", "boredom", "confusion", "sadness", "anger", "fear", "surprise", "laugh", "disgust", "smug"]
SIDES = ("left", "right")

CSS_VARS = {
    "--foreground": "#eaeaea",
    "--muted": "#9aa0a6",
    "--card": "#161a1f",
    "--border": "#333a44",
    "--primary": "#7c9aff",
    "--radius": "8px",
}


def data_uri(path: Path) -> str:
    import mimetypes

    b = path.read_bytes()
    mime, _ = mimetypes.guess_type(str(path))
    if not mime:
        mime = "application/octet-stream"
    return "data:" + mime + ";base64," + base64.b64encode(b).decode("ascii")


def load_json(path: Path):
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def aspect_fit(iw, ih, cw, ch):
    if iw <= 0 or ih <= 0 or cw <= 0 or ch <= 0:
        return 0, 0, 0, 0
    scale = min(cw / iw, ch / ih)
    w = iw * scale
    h = ih * scale
    return (cw - w) / 2, (ch - h) / 2, w, h


def build_html(work: Path, output: Path) -> str:
    map_path = work / "voice-character-map.json"
    vmap = load_json(map_path) if map_path.exists() else {"characters": [], "recordings": []}
    characters = vmap.get("characters", [])

    kit_root = work / "animation-kit"
    clips_root = work / "clips"

    rigs = {}
    if kit_root.is_dir():
        for entry in sorted(kit_root.iterdir()):
            rig_file = entry / "rig.json"
            if rig_file.is_file():
                try:
                    rig = load_json(rig_file)
                except Exception:
                    continue
                rigs[rig.get("canonical_id") or entry.name] = rig

    ordered = sorted(characters, key=lambda c: (0 if c.get("canonical_id") in rigs else 1, c.get("canonical_id", "")))

    char_data = []
    for c in ordered:
        cid = c.get("canonical_id", "")
        name = c.get("name", "")
        rig = rigs.get(cid)
        if rig is None:
            char_data.append({"canonical_id": cid, "name": name, "identity_status": c.get("identity_status", ""),
                "speaker_person_identity": c.get("speaker_person_identity", ""), "character_type": c.get("character_type", ""),
                "source_id": c.get("source_id", ""), "source_sha256": c.get("source_sha256", ""),
                "reviewed": False, "approved": False, "body_uri": None, "body_size": None, "eyes": {},
                "rig_anchors": {}, "has_mouth_open": False, "matches": [],
                "limitations": "No prepared animation kit on disk."})
            continue
        body_rel = rig.get("export_path") or cid
        if body_rel.startswith("animation-kit/"):
            body_rel = body_rel[len("animation-kit/"):]
        body_path = kit_root / body_rel / "body.png"
        body_uri = data_uri(body_path) if body_path.exists() else None
        body_size = None
        if body_path.exists():
            from PIL import Image
            with Image.open(body_path) as im:
                body_size = list(im.size)
        rig_block = rig.get("rig", {}) or {}
        eye_index = {(ef.get("emotion"), ef.get("side")): ef for ef in (rig_block.get("eye_frames") or [])}
        eyes = {}
        for emo in EMOTIONS:
            for side in SIDES:
                ef = eye_index.get((emo, side))
                img_path = kit_root / body_rel / ("eyes_" + emo + "_" + side + ".png")
                eyes[f"{emo}_{side}"] = {"uri": data_uri(img_path), "sha256": ef.get("sha256", ""),
                    "artifact_id": ef.get("artifact_id", "")} if (ef and img_path.exists()) else "missing"
        anchors = {"left_eye": rig_block.get("left_eye"), "right_eye": rig_block.get("right_eye")}
        mouth_open_path = kit_root / body_rel / "mouth_open.png"
        matches = []
        for m in c.get("matches", []) or []:
            export_path = m.get("export_path") or ""
            clip_path = work / export_path
            matches.append({"clip_code": m.get("clip_code", ""), "status": m.get("status", ""), "score": m.get("score"),
                "start_seconds": m.get("start_seconds"), "end_seconds": m.get("end_seconds"),
                "script_text": m.get("script_text", ""), "recognized_text": m.get("recognized_text", ""),
                "matched_words": m.get("matched_words"), "script_words": m.get("script_words"),
                "source_filename": m.get("source_filename", ""), "source_sha256": m.get("source_sha256", ""),
                "export_path": export_path, "clip_exists": clip_path.is_file(),
                "clip_uri": export_path.replace("\\", "/")})
        char_data.append({"canonical_id": cid, "name": name, "identity_status": c.get("identity_status", ""),
            "speaker_person_identity": c.get("speaker_person_identity", ""),
            "character_type": rig.get("character_type", c.get("character_type", "")),
            "source_id": rig.get("source_id", c.get("source_id", "")),
            "source_sha256": rig.get("source_sha256", c.get("source_sha256", "")),
            "source_filename": rig.get("source_filename", ""),
            "reviewed": bool(rig_block.get("reviewed")), "approved": bool(rig.get("approved")),
            "rig_approved": bool(rig.get("approved") and rig_block.get("reviewed")), "body_uri": body_uri,
            "body_size": body_size, "eyes": eyes, "rig_anchors": anchors,
            "has_mouth_open": mouth_open_path.exists(), "matches": matches,
            "limitations": rig.get("limitations", "")})

    var_css = "\n".join(f"  {k}: {v};" for k, v in CSS_VARS.items())
    js_data = json.dumps(char_data, ensure_ascii=False)
    html_doc = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Character Voice Review</title>
<style>
:root{VARCSS}
html,body{background:transparent;color:var(--foreground);font-family:system-ui,-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;margin:0;padding:0;line-height:1.5}
body{display:flex;flex-direction:column;gap:12px;box-sizing:border-box}
.toolbar{display:flex;flex-wrap:wrap;gap:8px;align-items:center;border:1px solid var(--border);background:var(--card);border-radius:var(--radius);padding:10px 12px}
label{font-size:13px;color:var(--muted);margin-right:6px;white-space:nowrap}
select{background:transparent;color:var(--foreground);border:1px solid var(--border);border-radius:var(--radius);padding:6px 8px;font:inherit;min-width:220px}
.emotions{display:flex;flex-wrap:wrap;gap:6px;margin-top:10px}
button.emotion{background:transparent;color:var(--muted);border:1px solid var(--border);border-radius:var(--radius);padding:6px 10px;font:inherit;cursor:pointer}
button.emotion.active{border-color:var(--primary);color:var(--primary)}
button.emotion:disabled{opacity:0.5;cursor:not-allowed}
.stage{border:1px solid var(--border);background:var(--card);border-radius:var(--radius);padding:12px;display:flex;flex-direction:column;gap:10px;align-items:center}
canvas.preview{background:transparent;max-width:100%;width:360px;height:auto;display:block}
.missing{color:var(--muted);font-size:13px;text-align:center}
.meta{display:flex;flex-wrap:wrap;gap:10px 14px;font-size:12px;color:var(--muted);width:100%}
.meta b{color:var(--foreground)}
.audio{width:100%}
.clips{display:flex;flex-direction:column;gap:8px;width:100%}
.clip{border:1px solid var(--border);background:var(--card);border-radius:var(--radius);padding:8px 10px;display:flex;flex-direction:column;gap:6px;align-items:flex-start}
.clip .head{display:flex;flex-wrap:wrap;gap:8px;align-items:baseline;width:100%}
.clip .code{color:var(--primary);font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px}
.clip .score{color:var(--muted);font-size:12px}
.clip .status{font-size:11px;color:var(--muted);text-transform:uppercase;letter-spacing:0.06em}
.transcript{font-size:13px;color:var(--foreground);white-space:pre-wrap;width:100%}
.recognized{font-size:12px;color:var(--muted);white-space:pre-wrap;margin-top:4px}
.timestamps{font-size:12px;color:var(--muted);font-family:ui-monospace,SFMono-Regular,Menlo,monospace}
.noaudio{color:var(--muted);font-size:13px}
.provenance{font-size:12px;color:var(--muted);margin-top:8px;border-top:1px solid var(--border);padding-top:8px;width:100%}
.provenance,.timestamps,.transcript,.recognized{overflow-wrap:anywhere;min-width:0}
@media (max-width:560px){button.emotion{padding:5px 8px;font-size:12px}}
</style>
</head>
<body>
<div class="toolbar"><label for="character">Character</label><select id="character"></select><div class="emotions" id="emotions"></div></div>
<div class="stage"><canvas class="preview" id="preview" width="512" height="512"></canvas><p class="missing" id="missing"></p><div class="meta" id="meta"></div></div>
<div class="clips" id="clips"></div>
<script id="review-data" type="application/json">__REVIEW_DATA__</script>
<script>
const DATA=JSON.parse(document.getElementById('review-data').textContent);
const emotions=__EMOTIONS__;
const sel=document.getElementById('character'),emoBox=document.getElementById('emotions'),canvas=document.getElementById('preview');
const ctx=canvas.getContext('2d'),missing=document.getElementById('missing'),meta=document.getElementById('meta'),clipsEl=document.getElementById('clips');
let state={char:null,emotion:'idle'};
function setText(el,t){el.textContent=t;}
function escapeAttr(s){return String(s).replace(/&/g,'&amp;').replace(/"/g,'&quot;').replace(/'/g,'&#39;').replace(/</g,'&lt;').replace(/>/g,'&gt;');}
function textOrNa(v){return v===null||v===undefined?'n/a':v;}
function aspectFit(iw,ih,cw,ch){if(!iw||!ih||!cw||!ch)return[0,0,0,0];const s=Math.min(cw/iw,ch/ih);return[(cw-iw*s)/2,(ch-ih*s)/2,iw*s,ih*s];}
function renderEmotions(){emoBox.innerHTML='';emotions.forEach(e=>{const b=document.createElement('button');b.type='button';b.className='emotion'+(e===state.emotion?' active':'');b.setAttribute('aria-pressed',e===state.emotion);setText(b,e.charAt(0).toUpperCase()+e.slice(1));b.onclick=()=>{state.emotion=e;renderEmotions();drawPreview(state.char);};emoBox.appendChild(b);});}
const POSES={anger:[.74,.74,.25,-.25],sadness:[.72,.72,-.28,.28],boredom:[.45,.45,0,0],confusion:[1.05,.58,-.12,0],fear:[1.18,1.18,-.08,.08],surprise:[1.3,1.3,0,0],laugh:[.22,.22,-.08,.08],disgust:[.55,.78,.12,-.12],smug:[.62,.72,0,0]};
function smooth(a,b,x){const t=Math.max(0,Math.min(1,(x-a)/(b-a)));return t*t*(3-2*t);}
function eyeY(x,y,e,op,tilt){
 if(!e||!e[2]||!e[3])return y;
 const [ex,ey,ew,eh]=e,weight=1-smooth(.35,1,Math.abs(x-ex-ew*.5)/Math.max(ew*.85,.0001));
 const scale=Math.max(.08,1+(op-1)*weight),center=ey+eh*.5,sl=Math.max(0,ey-eh*2),sh=Math.min(1,ey+eh*3);
 const lo=Math.max(sl+.0001,center-eh*scale*.5),hi=Math.min(sh-.0001,center+eh*scale*.5);
 if(y>sl&&y<sh){if(y<lo)y=sl+(ey-sl)*(y-sl)/Math.max(.0001,lo-sl);else if(y<=hi)y=ey+eh*(y-lo)/Math.max(.0001,hi-lo);else y=ey+eh+(sh-ey-eh)*(y-hi)/Math.max(.0001,sh-hi);}
 return y+tilt*(x-ex-ew*.5)/Math.max(.0001,ew)*eh*weight*(1-smooth(eh*.65,eh*1.8,Math.abs(y-ey-eh*.5)));
}
function eyePreview(img,char,emotion){
 const pose=POSES[emotion];if(!pose)return img;
 const buf=document.createElement('canvas'),s=Math.min(1,420/Math.max(img.width,img.height));buf.width=Math.round(img.width*s);buf.height=Math.round(img.height*s);
 const g=buf.getContext('2d',{willReadFrequently:true});g.drawImage(img,0,0,buf.width,buf.height);
 const src=g.getImageData(0,0,buf.width,buf.height),out=g.createImageData(buf.width,buf.height),w=buf.width,h=buf.height,an=char.rig_anchors||{};
 for(let y=0;y<h;y++)for(let x=0;x<w;x++){
   let py=eyeY((x+.5)/w,(y+.5)/h,an.left_eye,pose[0],pose[2]);py=eyeY((x+.5)/w,py,an.right_eye,pose[1],pose[3]);
   const fy=Math.max(0,Math.min(h-1,py*h-.5)),ya=Math.floor(fy),yb=Math.min(h-1,ya+1),t=fy-ya,i=(y*w+x)*4,ia=(ya*w+x)*4,ib=(yb*w+x)*4;
   for(let c=0;c<4;c++)out.data[i+c]=src.data[ia+c]*(1-t)+src.data[ib+c]*t;
 }g.putImageData(out,0,0);return buf;
}
let paintRequest=0;
function drawPreview(char){
  const request=++paintRequest,emotion=state.emotion;
  const bodyUri=char.body_uri;canvas.style.display=bodyUri?'block':'none';missing.textContent='';
  if(!bodyUri){missing.textContent='No body.png prepared for this character.';ctx.clearRect(0,0,canvas.width,canvas.height);return;}
  const img=new Image();img.onload=()=>{
    if(request!==paintRequest)return;
    const dpr=Math.max(1,window.devicePixelRatio||1);const cw=512,ch=512;
    canvas.width=cw*dpr;canvas.height=ch*dpr;ctx.setTransform(dpr,0,0,dpr,0,0);
    const [ox,oy,w,h]=aspectFit(img.width,img.height,cw,ch);
    ctx.clearRect(0,0,cw,ch);ctx.drawImage(eyePreview(img,char,emotion),ox,oy,w,h);
    const anchors=char.rig_anchors||{},le=anchors.left_eye,re=anchors.right_eye;
    const l=char.eyes[state.emotion+'_left'],r=char.eyes[state.emotion+'_right'];
    const drawEye=(eye,rect)=>{
      if(!eye||eye==='missing')return;
      const eimg=new Image();eimg.onload=()=>{
        if(request!==paintRequest)return;
        ctx.drawImage(eimg,ox+rect[0]*w,oy+rect[1]*h,rect[2]*w,rect[3]*h);};eimg.src=eye.uri;};
    if(le&&l)drawEye(l,le);if(re&&r)drawEye(r,re);
    const lm=char.eyes[state.emotion+'_left'],rm=char.eyes[state.emotion+'_right'];
    if((le&&(!lm||lm==='missing'))||(re&&(!rm||rm==='missing'))){
      missing.textContent='Original source eyes · '+emotion+' · 2D deformation preview';}};img.src=bodyUri;}
function renderMeta(char){
  meta.innerHTML='';const row=document.createElement('div');row.className='meta';
  [['Canonical ID',char.canonical_id],['Name',char.name],['Type',char.character_type],['Source ID',char.source_id],
   ['Reviewed',String(!!char.reviewed)],['Approved',String(!!char.approved)],['Rig approved',String(!!char.rig_approved)]].forEach(([k,v])=>{
    const d=document.createElement('div'),t=document.createElement('b'),s=document.createElement('span');
    setText(t,k+':');setText(s,v);d.appendChild(t);d.appendChild(document.createTextNode(' '));d.appendChild(s);row.appendChild(d);});
  meta.appendChild(row);
  if(char.limitations){const p=document.createElement('p');p.style.fontSize='12px';p.style.color='var(--muted)';p.style.margin='8px 0 0 0';p.style.width='100%';setText(p,'Limitations: '+char.limitations);meta.appendChild(p);}
  const prov=document.createElement('div');prov.className='provenance';const b=document.createElement('b');setText(b,'Provenance:');
  prov.appendChild(b);prov.appendChild(document.createTextNode(' source_id='+escapeAttr(char.source_id)+' source_sha256='+escapeAttr(char.source_sha256)+' type='+escapeAttr(char.character_type)+' reviewed='+String(!!char.reviewed)+' approved='+String(!!char.approved)));
  meta.appendChild(prov);}
function renderClips(char){
  clipsEl.innerHTML='';
  if(!char.matches||!char.matches.length){const p=document.createElement('p');p.className='noaudio';setText(p,'No matched voice clips.');clipsEl.appendChild(p);return;}
  char.matches.forEach(m=>{
    const wrap=document.createElement('div');wrap.className='clip';const head=document.createElement('div');head.className='head';
    const code=document.createElement('span');code.className='code';setText(code,(m.clip_code||'').toUpperCase());
    const status=document.createElement('span');status.className='status';setText(status,textOrNa(m.status));
    const score=document.createElement('span');score.className='score';
    const sc=m.score===null||m.score===undefined?'n/a':Number(m.score).toFixed(3);
    setText(score,'score '+sc+' matched '+(m.matched_words===null?'n/a':m.matched_words)+'/'+(m.script_words===null?'n/a':m.script_words)+' words');
    head.appendChild(code);head.appendChild(status);head.appendChild(score);wrap.appendChild(head);
    const ts=document.createElement('div');ts.className='timestamps';
    setText(ts,'source time '+(m.start_seconds===null?'n/a':m.start_seconds)+'s \u2192 '+(m.end_seconds===null?'n/a':m.end_seconds)+'s source file: '+escapeAttr(m.source_filename)+' ('+escapeAttr(m.source_sha256)+')');
    wrap.appendChild(ts);
    const tr=document.createElement('div');tr.className='transcript';setText(tr,m.script_text||'');wrap.appendChild(tr);
    if(m.recognized_text){const rec=document.createElement('div');rec.className='recognized';setText(rec,'ASR: '+m.recognized_text);wrap.appendChild(rec);}
    const au=document.createElement('audio');au.className='audio';au.controls=true;
    if(m.clip_exists){au.src=m.clip_uri;}else{au.src='';const p=document.createElement('p');p.className='noaudio';setText(p,'Audio clip not found on disk: '+escapeAttr(m.export_path)+' \u2014 source/time record only.');wrap.appendChild(p);}
    wrap.appendChild(au);clipsEl.appendChild(wrap);});}
function render(){const c=state.char;if(!c)return;renderMeta(c);renderClips(c);drawPreview(c);}
sel.onchange=()=>{state.char=DATA.find(x=>x.canonical_id===sel.value)||null;render();};
(function(){DATA.forEach(c=>{const o=document.createElement('option');o.value=c.canonical_id;setText(o,(c.name||'')+' \u2014 '+c.canonical_id);sel.appendChild(o);});if(DATA.length){state.char=DATA[0];sel.value=DATA[0].canonical_id;}renderEmotions();render();})();
</script>
</body>
</html>"""
    html_doc = html_doc.replace("VARCSS", var_css).replace("__REVIEW_DATA__", js_data.replace("</", "<\\/")).replace("__EMOTIONS__", json.dumps(EMOTIONS, ensure_ascii=False))
    output.write_text(html_doc, encoding="utf-8")
    return html_doc


def main():
    ap = argparse.ArgumentParser(description="Export a self-contained HTML character voice review.")
    ap.add_argument("--work", default="production/voice-intake-20261117")
    ap.add_argument("--output", default=None)
    args = ap.parse_args()
    root = Path(__file__).resolve().parents[1]
    work = (root / args.work).resolve()
    if not work.is_dir():
        print(f"error: work dir not found: {work}", file=sys.stderr)
        return 2
    output = Path(args.output) if args.output else work / "character-review.html"
    if not output.is_absolute():
        output = root / output
    output.parent.mkdir(parents=True, exist_ok=True)
    build_html(work, output)
    print(f"wrote {output} ({output.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
