# Shading lane checkpoint (branch w/mom-ascii)

## Status: code complete, NOT yet run in Unity (blocked by licence)
Unity 6000.6.8f1 batch mode exits with `No valid Unity Editor license found` / `Access token is unavailable`
(Unity Hub 4.0.2 is installed but not signed in; the geometry lane's import.log shows the same failure).
Needs Ian: sign in to Unity Hub once (activates the Personal licence). Then run, from this worktree:
`Unity.exe -batchmode -quit -projectPath C:/bestiary-work/mom-ascii/UnityProject -executeMethod MomAsciiCapture.Gate3 -logFile production/mom-avatar/logs/gate3.log` (then `.Gate4`).

## Verified without Unity
- C#: all `Assets/MomAvatar/**/*.cs` compile clean with Unity's bundled Roslyn against the UnityEngine/UnityEditor reference DLLs.
- Shaders: every pass of MomAvatarSurface (with/without MOM_BUFFERS), MomAscii (3 passes), MomComposite (2 passes) compiles with fxc vs_5_0/ps_5_0 (UnityCG stubbed). Only integer-divide perf warnings.
- No render evidence exists yet; no visual or numeric check has been run.

## Files
- `MomGlyphAtlasBuilder.cs` 67 code-authored glyphs (stroke primitives, 8x12, no third-party font) + solid block, coverage+2x3 descriptor, sorted by measured coverage.
- `MomAsciiPass.cs` pass driver, `MomOutputBridge`, `MomPngExporter`, enums (MomBackground, MomMotif, MomAlphaConvention).
- `Resources/MomAvatarSurface.shader` (owned), `MomAscii.shader` (analysis/expand/outline), `MomComposite.shader` (7 background fixtures + bridge).
- `Dev/MomAsciiPlaceholder.cs` throwaway three-head bust. `Editor/MomAsciiCapture.cs` Gate3()/Gate4().
