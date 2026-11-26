# Speech-bridge checkpoint (branch w/mom-bridge, on the shading lane)

## Built (UnityProject/Assets/MomAvatar/)
MomSpeechAdapter.cs (mapping, mom.avatar.cue/1, validation, scheduler, routing, degraded mode), MomSignalBus.cs (file bus, QPC playhead),
MomAvatarBoot.cs (+ MomFixturePlayer), Editor/MomBridgeChecks.cs, Editor/MomBridgePlay.cs (editor play-mode boot run).
Schema extension: a cue may omit `shape` and carry `phoneme` (preferred, mapped in C#, diphthongs split) or `viseme`; `headId:""` = keep route;
`.voice_cues` may be `{cancel:true,sessionId,turnId}`.

## Gate 0 answers
- Bestiary intros carry NO phoneme timing on the Unity side. mom_voice.synthesize returns SpeechResult(wav, ms, timing), but
  character_calls.prepare_announcement / announcement_audio keep only the WAV, the route serves WAV, and the call DTO has only
  announcement_url/text. Missing: timing returned by the worker route (or a sidecar JSON) + DTO field. Intro hook NOT built, StudioCharacterCalls.cs untouched.
- Studio.cs: no Awake/OnEnable in any Assets/*.cs. All launch work (Mutex, worker/Program spawn, SetResolution) is in Studio.Start. Boot runs AfterSceneLoad
  (after Awake, before Start) and disables+destroys every scene MonoBehaviour (found 1: Studio) and disables existing cameras.

## Results
checks.txt: 27/27 PASS (evidence/gate5/checks.txt). Editor play-mode boot of the real Studio scene with -mom-avatar -mom-fixture: boot line, fixture
loops and head-2 shape changes logged, no Studio worker start, no errors from our code (one unrelated Unity SearchDatabase exception).
NOT tested: standalone player build, OBS Game Capture alpha, borderless/transparent window in a built player, real backtalk audio, calibration offset
against recorded audio+video (Gate 5 exit), left/right/chorus on real geometry, a Bestiary character still speaking.

## Merge marks
MERGE-SHAPE-ENUM (Names -> MomShape), MERGE-FACTORY and MERGE-BOUNDS and MERGE-SINK (MomAvatarBoot.cs), patch: docs/mom-avatar/backtalk-cues.patch (draft, needs Ian).
