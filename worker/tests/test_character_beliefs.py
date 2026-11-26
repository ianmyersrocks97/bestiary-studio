import json, sys, hashlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from character_beliefs import CharacterBeliefs
ROOT=Path(__file__).resolve().parents[2]

def test_cast_coverage_and_identity():
    belief=CharacterBeliefs(ROOT); cast=json.loads((ROOT/'packages/voice-cast.json').read_text(encoding='utf-8-sig'))['callers']
    for c in cast:
        row=belief.get(c['canonical_id'],c['character_id']); assert row and row['name']==c['name']
    assert belief.get('P-001')['beliefs']==['maga']
    assert belief.get('P-073') is None
    legacy=json.loads((ROOT/'packages/characters.json').read_text(encoding='utf-8-sig'))['characters']
    for c in legacy: assert belief.get(c['source_sheet_id'],c['character_id'])['name']==c['name']
    assert belief.get('P-072')['name']=='Chancellor Spreadsheet'

def test_context_and_nonrepetition():
    b=CharacterBeliefs(ROOT); text=b.context('P-001'); assert 'MAGA' in text and "user's actual words" in text and 'interrupted' in text and 'kill phrase' in text
    one=b.next_pitch('P-001'); two=b.next_pitch('P-001',[one]); assert one!=two and b.farewell('P-001')
    assert b.get('P-999') is None and not b.context('P-999')

def test_adult_cast_and_pitch_rotation():
    b=CharacterBeliefs(ROOT)
    for row in b.book['characters']:
        text=b.context(row['canonical_id'],row.get('character_id'))
        if text: assert 'Adult tastes and delivery:' in text
        lines=row['conversion_lines']; recent=[]
        for _ in range(len(lines)*2):
            line=b.next_pitch(row['canonical_id'],recent,row.get('character_id'))
            if line:
                assert not recent or line!=recent[-1]
                recent.append(line)
        if recent: assert recent[:len(lines)]==recent[len(lines):]
    assert 'brass' in b.context('P-001') and 'conqueror' in b.context('P-002')

def test_source_hashes():
    b=CharacterBeliefs(ROOT)
    for src in b.book['sources']:
        assert hashlib.sha256(Path(src['path']).read_bytes()).hexdigest()==src['sha256']

def test_recorded_cast_has_distinct_character_agendas():
    b=CharacterBeliefs(ROOT)
    cast=json.loads((ROOT/'packages/voice-cast.json').read_text(encoding='utf-8-sig'))['callers']
    pitches=[]; foundations=[]
    for c in cast:
        row=b.get(c['canonical_id'],c['character_id'])
        assert len(row['foundational_beliefs']) >= 2
        assert len(row['conversion_lines']) >= 3
        assert len(set(row['conversion_lines'])) == len(row['conversion_lines'])
        assert 'packages/character-voices.json' in row['source_refs']
        pitches.extend(row['conversion_lines']); foundations.append(tuple(row['foundational_beliefs']))
    assert len(set(pitches))==len(pitches)
    assert len(set(foundations))==len(foundations)
    assert len(b.get('P-072')['foundational_beliefs'])>=2
    assert len(b.get('P-001')['foundational_beliefs'])>=2
