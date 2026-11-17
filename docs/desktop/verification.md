# Desktop verification

2026-11-16: Native Windows Unity 6000.6.8f1 player built at `D:/Bestiary-Studio/build/BestiaryStudio.exe` from the local `main` workspace. Launched outside the editor as Director PID 43084. It started app-owned Python worker PID 46476 bound to 127.0.0.1. Authenticated health returned silent rehearsal, voice false, transcription false, and the cast endpoint returned eight characters. Public program state started idle. The installed Python 3.11 is a development dependency; the build is not a self-contained installer.

The application has no approved talking rig, voice enrollment, caller audio, microphone capture, lip sync, sustained broadcast validation, or OBS capture proof. Source sheets are previews. The native checks below cover the rehearsal shell only.

Native window pass on the initial build: selecting Prompt Emperor, queueing and answering connected the correct caller, and Open Program launched a separate titled 1920×1080 window without private controls. The initial Director failed to display its pending caller and showed the wrong movement action; both were corrected in the subsequent rebuild. Closing Director also terminated its owned Program and worker. The subsequent regression passed as described below.

Transport check on the initial run: the worker listener was bound to 127.0.0.1 only, and unauthenticated health returned HTTP 401. The second build completed successfully and was relaunched for regression.

Latest-build native regression, performed by the parent: selected Market Capture; QUEUE visibly showed ringing and the queued name; ANSWER showed connected; END returned to idle. WALK changed to STOP WALK, and the reduced-motion labels matched the worker state. Opening Program after hangup showed scenery only, with no stale caller or private UI.


2026-11-16 transport and ordering regression, rebuilt native player: Director PID 49160 and separately launched Program PID 14436 connected to the app-owned worker PID 49252. The test queued and answered Prompt Emperor and set walking. Terminating that specific owned worker produced a connection error in both player logs; Program visibly removed the caller and held the scenery still, while Director showed a disconnected message and Retry. Retry created a replacement worker PID 52236 and Program reattached in an empty scene. A new Market Capture call appeared correctly after reconnection. Director UI then ended that call, queued and answered Venture Vulture, accepted two consecutive cue clicks, and ended to idle. The Director log records both cue acknowledgments and the queue/answer/end states. This checks one real failure/recovery and rapid-cue path; it is not an exhaustive network reordering test or voice/OBS validation. The test-only Program was closed afterward.
