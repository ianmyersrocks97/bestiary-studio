"""Read the recording edition's canonical IDs and font-separated performance copy."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from pypdf import PdfReader

CLIP_CODES=('L1','L2','L3','ANG','SAD','LAUGH','OUT')
FIELDS=('PITCH','TEXTURE','PACE','ARTICULATION','RESET')


def _clean(value):
    return ' '.join(value.split())


def parse_character_page(page, page_number):
    text=page.extract_text()
    lines=text.splitlines()
    identity=re.match(r'^([PR]-\d{3})\s*/\s*RECORDING\s+(\d+)\s+OF\s+144\s*/\s*PACKET\s+(\d+)',lines[0]) if lines else None
    if identity is None:return None
    pitch=next(i for i,value in enumerate(lines) if value.startswith('PITCH '))
    title=_clean(' '.join(lines[1:pitch]))
    card_start=text.index('PITCH ')
    card_end=text.index('VOICE CARD / SILENT GUIDANCE',card_start)
    card=text[card_start:card_end]
    field_matches=list(re.finditer(r'(?m)^(PITCH|TEXTURE|PACE|ARTICULATION|RESET)\s+',card))
    voice={match.group(1):_clean(card[match.end():field_matches[i+1].start() if i+1<len(field_matches) else len(card)]) for i,match in enumerate(field_matches)}
    parts={code:{'spoken_text':[],'delivery_direction':[]} for code in CLIP_CODES}
    active=None
    markers=[]
    def visit(chunk,cm,tm,font,size):
        nonlocal active
        value=chunk.strip()
        if not value:return
        marker=re.match(r'^\d{2}\s*/\s*(L1|L2|L3|ANG|SAD|LAUGH|OUT)\s*/',value)
        if marker:
            active=marker.group(1);markers.append(active);return
        if value.startswith('2 SECONDS BETWEEN CLIPS'):
            active=None;return
        if active is None:return
        font_name=str((font or {}).get('/BaseFont',''))
        italic='Oblique' in font_name or 'Italic' in font_name
        if abs(float(size)-12.3)<.15 and not italic:
            parts[active]['spoken_text'].append(value)
        elif abs(float(size)-9.25)<.15 and italic:
            parts[active]['delivery_direction'].append(value)
    page.extract_text(visitor_text=visit)
    clips={code:{key:_clean(' '.join(value)) for key,value in parts[code].items()} for code in CLIP_CODES}
    if tuple(markers)!=CLIP_CODES or set(voice)!=set(FIELDS) or not title:
        raise ValueError(f'Unexpected recording-page structure on page {page_number}')
    if any(not clip['spoken_text'] or not clip['delivery_direction'] for clip in clips.values()):
        raise ValueError(f'Missing font-classified performance copy on page {page_number}')
    return {'id':identity.group(1),'title':title,'source_page':page_number,
        'recording_index':int(identity.group(2)),'packet':int(identity.group(3)),
        'voice_card':voice,'clips':clips}


def read_recording_book(source_pdf_path):
    source=Path(source_pdf_path)
    reader=PdfReader(source)
    characters=[result for i,page in enumerate(reader.pages) if (result:=parse_character_page(page,i+1)) is not None]
    expected=[f'P-{i:03}' for i in range(1,119)]+[f'R-{i:03}' for i in range(1,27)]
    if [c['id'] for c in characters]!=expected:
        raise ValueError('Recording book must contain the complete ordered 144-character canonical roster')
    return {'schema_version':1,'title':'The Political Bestiary - Complete Voice Recording Book',
        'pdf_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'source_filename':source.name,
        'source_pages':len(reader.pages),'total_characters':len(characters),'total_clips':len(characters)*7,
        'extraction':'12.3pt regular spoken copy; 9.25pt italic silent direction, verified on every clip.',
        'characters':characters}


def write_recording_book(source_pdf_path,output_json_path):
    book=read_recording_book(source_pdf_path)
    output=Path(output_json_path);output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(book,indent=2,ensure_ascii=False),encoding='utf-8')
    return book
