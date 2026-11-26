# MOM three-head avatar: shared contract

Integration owner: Claude (conductor). Plan: `docs/mom-avatar/PLAN.md`. Read only the sections your brief names.

## Ground truth (Gate 0, inspected 25 Nov 2026)
- Unity **6000.6.8f1**, **built-in render pipeline** (no URP package), Windows **D3D11 only**.
  Editor: `C:/Users/ianmy/Unity/Hub/Editor/6000.6.8f1/Editor/Unity.exe`
- Bestiary speech cues (`Assets/StudioPhonemes.cs`): `PhonemeCue { float start_ms, end_ms; string phoneme, viseme; }`.
  `viseme` ∈ `REST AI E O MBP FV L TH`. `phoneme` is one Kokoro/Misaki IPA codepoint (worker/phoneme_timing.py).
  Clock = `AudioSource.timeSamples * 1000 / clip.frequency` (source-audio time). Interrupt = `audioStopVersion` bump + stop.
- Program output today = a 960×1080 window that OBS **window-captures (no alpha)**. OBS has no Spout or NDI plugin.
  Alpha route to test: OBS **Game Capture with "Allow Transparency"** on a D3D11 window. No new installs.
- Identity reference: `docs/mom-avatar/ref-mom-logo.png` (3/4 profile, facing right: geometric bob, blunt fringe with a few cut strands,
  pointed bob tips at the jaw, white **cat-eye** glasses with dark lenses, angry arched brows, sharp nose, full defined lips, defined chin).
  It is a design reference only. Never put it in `Assets/` or sample it at runtime.

## File ownership
- All new runtime code goes in `UnityProject/Assets/MomAvatar/`, editor code in `Assets/MomAvatar/Editor/`, and shaders in `Assets/MomAvatar/Resources/`.
- **Do not edit** existing `Assets/Studio*.cs`, `Assets/Editor/StudioBuilder.cs`, ProjectSettings or Packages. Add no packages.
- Evidence: `production/mom-avatar/evidence/<gate>/` (PNG + short `README.md`). Logs: `production/mom-avatar/logs/`.
- Commit only your own files on your own branch. Never touch `D:/Bestiary-Studio`.

## Geometry → shading data contract (geometry writes it, shading reads it)
- Root `MomAvatar` GameObject. All MOM renderers sit on **layer 30**.
- `mesh.colors32`: `r` = regionId, `g` = headId, `b` = 0 (reserved), `a` = 255.
  - regionId: 0 none, 1 skin, 2 hair, 3 glassesFrame, 4 lens, 5 brows, 6 lips, 7 mouthInterior, 8 teeth, 9 tongue, 10 torso, 11 outerAccents, 12 eyes.
  - headId: 0 bust/shared, 1 left, 2 center, 3 right (left and right as seen by the viewer).
- `uv0` = stable local 2D coordinates in that part's own head or bust space (hair and binary patterns use these, never screen space).
- Real normals on every surface; morph targets carry delta normals.
- Every MOM renderer uses `MomAvatarMaterials.Surface()` → shader **`MomAvatar/Surface`** in `Resources/MomAvatarSurface.shader`.
  Geometry ships a minimal lit version (palette by regionId). **Shading owns the final file** and may rewrite it.
  Geometry must not depend on any shader property.
- MOM faces **−Z**. The capture camera sits on −Z looking +Z. Y is up. The center head is ~0.26 units chin-to-crown.

## Pose API (geometry owns; shading, the adapter and the rig panel consume it)
```csharp
public enum MomHead { Left = 1, Center = 2, Right = 3 }
public enum MomShape { REST, MBP, NARROW_EE_TEETH, OPEN_EH, OPEN_AA, ROUND_O, PUCKER_UW, FV, L } // index = blendshape order
public sealed class MomAvatar : MonoBehaviour {
    public static MomAvatar Build(MomAvatarDefinition def = null); // deterministic
    public MomHeadRig Head(MomHead h);
    public Bounds CombinedHeadBounds { get; }                     // camera framing for all three heads
}
public sealed class MomHeadRig {
    public void SetSpeechWeights(float[] w);  // length 9, indexed by MomShape; clamp per PLAN §7
    public void SetPose(float yawDeg, float pitchDeg, float rollDeg);
    public void SetGaze(Vector2 dir);         // -1..1
    public void SetBlink(float closed01);
    public void SetExpression(float smile, float browRaise);
}
```
- Weights: finite and clamped to [0,1]. Scale them down when the sum > 1. REST = zero deformation. Unity frame weight = 100 × weight.
- MBP closure wins over smile/open. Teeth, tongue and cavity follow the same pose. Glasses never stretch.
- Determinism: `MomAvatarDefinition.GeneratorVersion` + `ConfigHash()` (SHA-256 of `JsonUtility.ToJson(def)`).

## Palette (tuning values)
`#100B1C` contour/mouth depth · `#27143B` deep surface · `#7138AB` main purple · `#C493F2` light glyphs/highlights · `#F3E6FF` narrow rim.

## Batch runs
GPU rendering is needed, so **never pass `-nographics`**:
```
"C:/Users/ianmy/Unity/Hub/Editor/6000.6.8f1/Editor/Unity.exe" -batchmode -quit -projectPath "<worktree>/UnityProject" \
  -executeMethod <Class.Method> -logFile "<worktree>/production/mom-avatar/logs/<name>.log"
```
- The first run in a fresh worktree imports the project and takes several minutes.
- One Unity process per worktree at a time.
- Kill stuck processes **by PID only**, never `taskkill /IM`.
- Grep logs for `error CS` and `Exception`. Pass short excerpts only, never whole logs.
