"""Transcribe local performance references with cached CPU Whisper, preserving timestamps."""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--input", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--model", type=Path)
    p.add_argument("--file", action="append", default=[])
    args = p.parse_args()
    from faster_whisper import WhisperModel
    if args.model:
        model_path = args.model
    else:
        snapshots = Path.home() / '.cache/huggingface/hub/models--Systran--faster-whisper-small.en/snapshots'
        candidates = [x for x in snapshots.glob('*') if (x / 'model.bin').is_file()]
        if len(candidates) != 1:
            raise RuntimeError('Choose an existing cached Whisper model explicitly')
        model_path = candidates[0]
    args.output.mkdir(parents=True, exist_ok=True)
    print('Loading cached Whisper small.en on CPU int8', flush=True)
    model = WhisperModel(str(model_path), device='cpu', compute_type='int8', cpu_threads=6, local_files_only=True)
    files = [args.input / x for x in args.file] if args.file else sorted(args.input.glob('*.mp3'), key=lambda x: x.stat().st_size)
    for source in files:
        target = args.output / (source.stem.rstrip() + '.json')
        sha = hashlib.sha256(source.read_bytes()).hexdigest()
        if target.is_file() and json.loads(target.read_text(encoding='utf-8')).get('source_sha256') == sha:
            print('Already transcribed: ' + source.name, flush=True)
            continue
        print('Transcribing ' + source.name, flush=True)
        segments, info = model.transcribe(str(source), language='en', beam_size=3,
            word_timestamps=True, vad_filter=True, condition_on_previous_text=False,
            initial_prompt='Political Bestiary. President Trumpet, Orange Invader, Xi Jinping, Putin Prison, King John Boom, Supreme Little Rocket, Bibi the Bunker King, Sleepy Joe Bot, Kamala Chameleon, Bernie Sandstorm, Elon Husk, Suck the Suck, Macaroni. Character IDs. Pickup.')
        rows = []
        for s in segments:
            rows.append({'start': round(s.start,3), 'end': round(s.end,3), 'text': s.text.strip(),
                'avg_logprob': s.avg_logprob, 'no_speech_prob': s.no_speech_prob,
                'words': [{'start':round(w.start,3),'end':round(w.end,3),'word':w.word,'probability':w.probability} for w in (s.words or [])]})
            if len(rows) % 20 == 0:
                print(f'  {source.name}: {s.end:.1f}s / {info.duration:.1f}s', flush=True)
        result = {'source_filename':source.name,'source_sha256':sha,'model':str(model_path),
            'device':'cpu','compute_type':'int8','duration_seconds':info.duration,
            'language':info.language,'created_utc':datetime.now(timezone.utc).isoformat(),
            'limitations':'ASR model predictions; nonverbal performances require waveform and listening review. Speaker identity is not inferred.',
            'segments':rows}
        target.write_text(json.dumps(result,indent=2),encoding='utf-8')
        (args.output/(source.stem.rstrip()+'.txt')).write_text('\n'.join(f"{s['start']:8.2f} - {s['end']:8.2f}  {s['text']}" for s in rows),encoding='utf-8')
        print(f'Saved {target.name}: {len(rows)} segments', flush=True)


if __name__ == '__main__':
    main()
