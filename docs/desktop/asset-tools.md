# Segmentation and facial rigging

Bestiary Studio 0.6: `D:/Bestiary-Studio/build/BestiaryStudio.exe`, branch `main`, local Windows release with no public URL. Open **Art Library** to find both sections.

## Segmentation

1. Select a registered source, using the name/source filter if needed.
2. Leave grid fields blank for automatic detection, then click **Detect Regions**. Transparent images use alpha; opaque sheets use an inferred edge color. Dense sheets also receive conservative panel-rule analysis. Originals stay unchanged.
3. Inspect the numbered regions and warnings. Choose a region in the list. Use 1x/2x/4x zoom and the preview's scrollbars for detail. Drag a tighter rectangle over a body or mouth to create a refined crop.
4. **Prepare Selected Cutout** sends the normalized crop and background mask to the existing review workflow. Inspect the checkerboard and source identity, then **Add Caller**. This still requires an intact body and actual transparent pixels.
5. **Prepare Mouth Sprite** saves the selected drawing as an item derivative. It can then be assigned to a facial rig from the same source sheet.

If automatic regions remain joined, provide grid rows and columns, or refine the crop by dragging. Detection proposes regions; text, labels, and borders can still need manual exclusion. It does not label anatomy or rig every character automatically.

## Facial Rig / Lip Sync

1. Choose the body derivative. Existing saved settings load for that exact derivative.
2. Select **Mouth / Jaw**, **Left Eye**, or **Right Eye**, then drag a rectangle on the original preview. Rectangles use normalized top-left coordinates on the final derivative, with numeric controls for precision. Eyes are optional and may be cleared.
3. Optionally choose a transparent mouth sprite prepared from this body's exact source sheet. The Program displays it above the 0.12 audio-envelope threshold. The runtime also supports up to eight threshold frames through the API.
4. Under **Phoneme Mouth Shapes**, select AI, E, O, MBP, FV, L, TH or REST, then choose a same-source mouth thumbnail. Repeat for each supplied drawing. REST can use the closed MBP drawing; an unassigned REST leaves the neutral body visible. **Clear** removes only the selected assignment.
5. Enable **Test Silent Mouth Motion**, select a family and inspect the quiet preview above. The envelope slider also previews jaw deformation. Set jaw gain (0–2) and blink preference.
6. Inspect the anchors, assignments and preview, check the review box, then **Save Reviewed Rig**. Any binding or anchor edit resets review. Saved rigs appear automatically on already registered callers using that body.
7. Return to the call screen, queue and answer the caller, and open Program. **Start Show** uses the installed local MOM/Kokoro voice with model-predicted phoneme times. Program follows the WAV's actual playing sample position. Pause, mute, interrupt, call changes, and stopped playback close speech motion; reduced motion disables automatic blinks and body movement.

This is source-based 2D animation. Kokoro's per-phoneme duration predictions are calibrated to each emitted audio chunk, then rescaled if pitch processing changes its length. They are not forced acoustic alignment. Timelines stay attached to their audio segment/session; canceled audio cannot drive a later caller. Other providers without timing use amplitude motion. Missing speech-shape assignments use the existing envelope mouth, while REST remains quiet. A body with a pre-existing expression may need a neutral derivative before adding a separate mouth sprite.

## Persistence and provenance

`rigs/manifest.json` resides under the configured asset directory. Every rig binds the body, original sheet, and optional mouth sprite hashes. Invalid bindings disable the rig and appear as a private Art Library issue; source bodies and scenes remain available. New cutouts and mouth sprites retain immutable derivative manifests. Runtime caller registration remains in the existing data directory.

The included demo uses the existing Chancellor body and all seven printed mouths on its 1536×1024 sheet, excluding labels and panel borders. Exact crops, processing, hashes, assignments and anchor coordinates are in `production/FACIAL-DEMO.json`; `scripts/prepare_facial_demo.py` reproduces them. Mouth rendering adds supplied transparent drawings.

Run `python scripts/verify_phoneme_audio.py` to exercise the installed offline voice. It records a real WAV and its complete timeline under `production/native-phoneme-qa`. This requires the existing MOM Rig environment and cached Kokoro model. The duration API is implemented by the installed Kokoro pipeline's `Result.pred_dur` and model vocabulary ([upstream pipeline](https://github.com/hexgrad/kokoro/blob/main/kokoro/pipeline.py), [model](https://github.com/hexgrad/kokoro/blob/main/kokoro/model.py)).
