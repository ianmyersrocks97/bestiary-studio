# Native saved-art intake

Open **Art Library** in the Director. The Program contains only the stage; paths, source identities, review controls and errors stay private.

## First launch

A fresh native profile reads `packages/art-demo.json`, validates its source/derivative bindings, and prepares one reviewed character and two scene versions. No audio starts. Existing saved preparation and the operator's mode choice take precedence on later launches. Queue, Answer and Open Program display the caller. Next Location cycles through prepared versions.

## Sources

The catalog keeps canonical IDs separate from printed labels, and S/I source versions remain visible. Filter by name, canonical ID, source ID or section. Selecting a filtered row keeps that exact asset ID, previews the original and displays its exact filename/package. Boards and original grids are references, not runtime layers.

Expand **Package & Custom Import** to browse the three ZIPs or import a supplied PNG and name. Official imports run as one background job and publish only after validation. Directory configuration changes the common asset root. Custom PNGs are copied unchanged, hashed and recorded separately; names never receive invented P/R/Interior assignments.

Crop values use normalized coordinates from the TOP LEFT. Choose character or environment. Optional edge-connected masking takes RGB and tolerance; it preserves source RGB and changes alpha only. Prepare Candidate creates an immutable PNG and sidecar. Scroll to reach crop/mask controls.

## Callers

Choose a character candidate and inspect it on the checkerboard. Source filename, canonical/source IDs, boundary status and limitations remain visible. An acceptable candidate needs real transparent pixels and an intact body inside the image boundary. Enter an optional persona, explicitly check the review box, and click Add Caller. It appears in the cast immediately and persists across restart. Review permits a cutout rehearsal; it does not approve a facial rig or voice identity.

## Scenes

Filter and select a scene by canonical identity AND source version. D, A, C and B each refer to their corresponding indexed painting. Select a role to choose an optional environment derivative and set its normalized rectangle/travel. B requires a transparent derivative of that exact B painting. A/C/D may use originals or corresponding derivatives. Stage Matched Scene validates all four roles, identities and variants together. Changing scenes clears the editor's previous override selections.

Enable Source Mode after a caller and scene are prepared. Only registered source callers and prepared source scenes are eligible. Disabling/re-enabling preserves all preparation. Disabling source output pauses the released stage. Next Location and automatic location selection share the same prepared scene registry, and Program follows the selected scene's four layers.

## Rendering and limits

Both windows poll runtime metadata at a bounded 1.5-second interval. PNGs use bearer authentication, a 16 MiB download cap, a 40M-pixel cap, one pending request per artifact, retry delay, and a 50-entry/192 MiB texture cache. Only selected previews and active bodies/layers are requested. Connection changes clear caches and reject stale callbacks. The released stage draws only prepared catalogued artwork; disabling output or losing a binding produces a neutral stage.

The prepared character uses the source front-view body with motion and emotion transforms. Version 0.5 adds reviewed 2D mouth/eye rigs, optional source mouth sprites, audio-envelope lip sync and automatic region suggestions. See [the segmentation and facial tools](asset-tools.md). Other views still require preparation; additional scenes need masks and staging review before runtime use.
