import sys, threading
from pathlib import Path
from types import SimpleNamespace
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from performance import Performance

class Store:
    def get_setting(self,k,d): return d
    def set_setting(self,k,v): pass
class Calls:
    beliefs=SimpleNamespace(book={'defaults':{'speaking_gap_seconds':[.4,1.2]}})
    farewell_due=False
    def managed(self): return True
    def agenda(self): return {'name':'Trumpet'}
    def pitch(self): return 'My actual agenda is MAGA.'
    def farewell(self): return 'Goodbye.'

def make(tmp_path):
    e=SimpleNamespace(root=tmp_path,by_id={'id':{'source_sheet_id':'P-001'}},store=Store(),settings={},calls=Calls(),lock=threading.RLock(),active='id',session='session',expression='smug',closed=False,generation_running=True)
    p=Performance(e,tmp_path); p.enabled=True
    return p,e

def test_managed_pitch_farewell_and_gap(tmp_path,monkeypatch):
    p,e=make(tmp_path); monkeypatch.setattr('performance.time.monotonic',lambda:100)
    assert p._line()[0]=='My actual agenda is MAGA.'
    e.calls.farewell_due=True; assert p._line()[0]=='Goodbye.'
    p.heard(); assert 100.4 <= p.next_at <= 101.2

def test_baseline_rotates_during_speech(tmp_path,monkeypatch):
    p,e=make(tmp_path); monkeypatch.setattr('performance.time.monotonic',lambda:100)
    p.tick(); first=e.expression; assert first in {'anger','sadness','smug','disgust'}
    p.emotion_next_at=0; p.tick(); assert e.expression in {'anger','sadness','smug','disgust'} and e.expression!=first

def test_measured_sound_session_validation_and_cooldown(tmp_path,monkeypatch):
    p,e=make(tmp_path); now=[100.]; monkeypatch.setattr('performance.time.monotonic',lambda:now[0])
    event={'session_id':'session','rms':.2,'peak':.8,'duration_ms':100}
    assert p.host_sound(event); assert e.expression in {'fear','surprise','laugh'}
    p.tick(); assert e.expression in {'fear','surprise','laugh'}
    assert not p.host_sound(event)
    now[0]=104; assert p.host_sound(event)
    with pytest.raises(RuntimeError): p.host_sound({**event,'session_id':'old'})
    for bad in [float('nan'),-1,1.1]:
        with pytest.raises(ValueError): p.host_sound({**event,'peak':bad})

def test_host_words_never_create_sound_reactions(tmp_path):
    p,e=make(tmp_path)
    for text in ('I love it','I am afraid','you are under arrest'):
        p.host_input(text); assert e.expression not in {'fear','surprise','laugh'}
