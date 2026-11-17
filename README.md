# Bestiary Studio desktop prototype

Native Unity 6000.6.8f1 Windows desktop. Run `build/BestiaryStudio.exe` to open Director, then choose **Open Program**. Program is a separate process of the same executable; capture its `Bestiary Studio - Program` window in OBS. Director is private and silent.

This build starts in **silent rehearsal**. The supplied sheets are source previews, not approved rigs. Voice, microphone transcription, playback, lip sync, installer, and a finished broadcast interview are not implemented. Generated text, when the configured local model is available, is private and unheard; no synthetic or stock voice fallback is used.

Rebuild with PowerShell `./scripts/build.ps1` on a machine with the Unity editor at the path configured in that script. The development build requires Python 3.11: it looks for `build/python/python.exe`, then `BESTIARY_PYTHON`, then the Python installation on Ian's machine. The script copies the worker, schemas, and cast package alongside the player. Worker data defaults to `%LOCALAPPDATA%/BestiaryStudio`; a private per-launch token and runtime info are placed in a temporary session directory. The Director owns its worker and Program child.
