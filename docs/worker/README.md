# Worker

The worker uses Python 3.11 standard library only. Create a random per-launch token in a private file (at least 32 characters), then run:

```powershell
$py = 'C:/Users/ianmy/AppData/Local/Programs/Python/Python311/python.exe'
& $py worker/server.py --token-file $env:TEMP/bestiary-token.txt --runtime-info $env:TEMP/bestiary-runtime.json --rehearsal
```

It binds only to `127.0.0.1`, chooses an ephemeral port by default and writes `base_url` and port to runtime-info atomically. Pass `--ollama-model NAME` only for an installed model the Director explicitly selected. Startup probes `/api/tags` without loading a model; generation requests use the selected local model with bounded timeout and `keep_alive: 0`. No voice or microphone adapter is currently configured, so live voice readiness remains false and Program speech stays blank. Rehearsal is labeled and only exercises call state.

Run worker tests with:

```powershell
& $py -m unittest discover -s worker/tests -v
```

Data lives in the `--data-dir` SQLite database. No generated text enters heard history; the caller must send matching `acknowledge_playback` only after actual Program playback. The performance show uses saved sourced lines first, then sourced catalog `rehearsal_lines` for that caller, and finally the shared generic articulation lines. Caller rotation shuffles every caller/location pairing before repeating a pairing; manual Next Location independently visits the full scene set. Caller changes keep an explicitly stopped motion state.
