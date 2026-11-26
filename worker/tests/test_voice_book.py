import hashlib
import json
from pathlib import Path

import pytest

from worker.voice_book import CLIP_CODES, FIELDS, read_recording_book, write_recording_book

PDF=Path(r'C:/Users/ianmy/.t3/userdata/attachments/ea3bc4e0-9af8-4f72-a118-4d2a0551d7a4-403a7e3c-5ff9-402d-8343-93788f5f3fd6-pdf.pdf')


@pytest.fixture(scope='module')
def book():
    if not PDF.is_file():pytest.skip('Actual recording-edition source PDF is not installed on this host')
    return read_recording_book(PDF)


def test_complete_canonical_roster_and_seven_clips(book):
    expected=[f'P-{i:03}' for i in range(1,119)]+[f'R-{i:03}' for i in range(1,27)]
    assert [c['id'] for c in book['characters']]==expected
    assert book['source_pages']==150 and book['total_clips']==1008
    assert book['pdf_sha256']==hashlib.sha256(PDF.read_bytes()).hexdigest()
    for c in book['characters']:
        assert tuple(c['clips'])==CLIP_CODES
        assert c['title'] and all(c['voice_card'].get(key) for key in FIELDS)
        for clip in c['clips'].values():
            assert clip['spoken_text'] and clip['delivery_direction']
            assert clip['delivery_direction'] not in clip['spoken_text']
            assert '\n' not in clip['spoken_text']
            assert 'SECONDS BETWEEN' not in clip['spoken_text']


def test_first_last_and_wrapped_name_and_dialogue(book):
    c={x['id']:x for x in book['characters']}
    assert c['P-001']['source_page']==7
    assert c['P-001']['clips']['L1']['spoken_text']=='I put a tariff on the clouds, and now even the weather is paying for my tremendous new ballroom.'
    assert c['P-001']['clips']['OUT']['spoken_text']=='Turn off his microphone; my version of democracy is still speaking!'
    assert c['P-003']['title']=='Xi Jinping / communist superhero concept'
    assert c['P-003']['clips']['L1']['spoken_text']=='America can keep its applause; I prefer a five-year plan in which communism wins and the microphones agree.'
    assert c['R-026']['source_page']==150
    assert c['R-026']['clips']['L1']['spoken_text']=='Mercy welcomes every stranger, but my checkpoint requires strangers to prove they were expected before mercy is allowed to recognize them.'
    assert c['R-026']['clips']['OUT']['spoken_text']=='Compassion cannot enter this checkpoint without the proper supporting documents!'
    assert c['R-026']['clips']['OUT']['delivery_direction']=='Make compassion sound like another person waiting for inspection.'


def test_saved_json_reopens_with_source_identity(tmp_path,book):
    out=tmp_path/'nested/book.json'
    write_recording_book(PDF,out)
    assert json.loads(out.read_text(encoding='utf-8'))==book
