# Bestiary 0.4 saved-art integration

This records the 0.4 artwork baseline. Version 0.5 adds [segmentation and facial rig / lip sync tools](desktop/asset-tools.md); later verification is recorded in `production/ART-TOOLS-RELEASE.json`.

Verified on Windows with Unity 6000.6.8f1 and the packaged Python worker. Build: `build/BestiaryStudio.exe`. Project: `D:/Bestiary-Studio`, branch `main`, local only; no public URL. NVIDIA coders authored the importer, derivatives, runtime and native library; the parent reviewed, corrected integration defects, built and exercised the real app.

## Actual package import

| Archive | Expected and verified PNGs | SHA256 |
|---|---:|---|
| Bestiary_Characters.zip | 313 | `f2ceacafd0fa402edacfeac61eba5f3d0ce9d23538cbc15bb8e24924ec2305fb` |
| Bestiary_Locations.zip | 1111 | `6eab6b6d3211fcfa2be87d67fb3ee5a29b52bcc6070a8ebe015adbc6f0f45560` |
| Bestiary_Interiors_01-50.zip | 255 | `fecace24de086785260387d9a3e96ff8142c51fa1d1603a36c4b314c2e4898f6` |

Total: **1,679 unchanged PNG originals**, **266 complete scene versions** (216 earlier location versions + 50 interiors), plus all nine unique index/README/naming metadata files. These are file/version counts, not unique identities. Original folder names are preserved under `assets/bestiary/Bestiary_Art_Export/Characters` and `/Locations`; the build has its own complete copy. Boards and original grids remain available as references.

All originals were flattened, opaque RGB PNGs. Runtime cutouts and environment masks are stored separately under `derivatives/`, with source hashes, exact filenames, crop/mask/trim parameters and immutable PNG hashes. Every visible RGB pixel in all nine demonstration derivatives was compared with its source crop and remained unchanged.

## Running native demonstrations

The Director and separate Program were opened and operated through native Windows UI. Verified: first-run source setup, canonical filter and sheet preview, checkerboard candidate review and Add Caller, Queue/Answer, Big Ben, Next Location to Jewel Changi, walk/stop/reduced motion, and End Call removing the caller from Program. Private setup and source paths remain outside Program. The release renderer requires reviewed source bindings; disabling source output pauses the stage. Runtime tests additionally verify mode round-trips, a fresh Engine restart, current scene/layer matching, custom PNG intake and source-only eligibility.

The reviewed first-launch manifest prepares **one character and two scene versions**. Other catalog entries are references awaiting explicit cutout/mask/staging review, not finished actors or scene rigs.

## Exact sources and derivative processing

### Chancellor Spreadsheet ? P-072 / S058

- Package: `Bestiary_Characters.zip`
- Exact source: `Bestiary_Art_Export/Characters/P-072_Chancellor_Spreadsheet/Character_P-072_Chancellor_Spreadsheet__S058__Sheet.png`
- Original dimensions: 1536 ? 1024; output: 367 ? 436
- Derivative: `derivatives/dbcfd623ba8e9133a5780fa730ab80fd/20b234baa0b52509d600f42a1faa9948.png`
- SHA256: `d637151cd2a913d9e633619c7c611b7bffe3feea451055ee8761b1282038ccc9`
- Processing: `{"crop":{"normalized":[0,0.048828125,0.24348958333333334,0.447265625],"pixel":[0,50,374,508]},"mask":{"mode":"edge_connected","color":[248,238,190],"tolerance":100,"feather":0,"erase_rects":[[0,0,1,0.015283842794759825],[0,0,0.21390374331550802,0.043668122270742356]],"min_component_area":64},"trim":[7,0,374,436],"steps":["crop","mask","trim"]}`

### Big Ben foreground ? L-001 / S023

- Package: `Bestiary_Locations.zip`
- Exact source: `Bestiary_Art_Export/Locations/Location_001_Big_Ben_Palace_of_Westminster/Location_001_Big_Ben_Palace_of_Westminster__S023__B_Foreground_Sides.png`
- Original dimensions: 254 ? 72; output: 254 ? 72
- Derivative: `derivatives/7ba33a979c421a53560c5c8422c19c6a/09ade64a674e481437088bfd6fb58336.png`
- SHA256: `aca34f456a103584d0a32bbb2c7beb434503d8e61780b9c3ae5af2ecfab9e3a1`
- Processing: `{"crop":{"normalized":null,"pixel":null},"mask":{"mode":"edge_connected","color":[255,247,222],"tolerance":35,"feather":0,"erase_rects":[[0,0,0.5708661417322834,0.2777777777777778],[0,0,0.09448818897637795,0.3611111111111111]],"min_component_area":64},"trim":[0,0,254,72],"steps":["mask","trim"]}`

### Jewel Changi foreground ? Interior_001 / I001

- Package: `Bestiary_Interiors_01-50.zip`
- Exact source: `Bestiary_Art_Export/Locations/Location_Interior_001_Jewel_Changi_Airport/Location_Interior_001_Jewel_Changi_Airport__I001__B_Foreground_Sides.png`
- Original dimensions: 267 ? 71; output: 267 ? 71
- Derivative: `derivatives/ca5069d01d3663ef43c43c9a500925a9/f091dcb0d79ec56201d650d945fae314.png`
- SHA256: `11862f6eebdfa068c4e4b74567d67bec404a54a4ee317d409b993a41f116caf5`
- Processing: `{"crop":{"normalized":null,"pixel":null},"mask":{"mode":"edge_connected","color":[255,247,222],"tolerance":35,"feather":0,"erase_rects":[[0,0,0.0898876404494382,0.352112676056338],[0.07865168539325842,0,0.5543071161048689,0.19718309859154928]],"min_component_area":64},"trim":[0,0,267,71],"steps":["mask","trim"]}`

### L-001 A_Background ? L-001 / S023

- Package: `Bestiary_Locations.zip`
- Exact source: `Bestiary_Art_Export/Locations/Location_001_Big_Ben_Palace_of_Westminster/Location_001_Big_Ben_Palace_of_Westminster__S023__A_Background.png`
- Original dimensions: 420 ? 161; output: 420 ? 135
- Derivative: `derivatives/5085a599cfd6f83c4cfd82b996b0939d/87c028be009f147256a1007363d46fc5.png`
- SHA256: `bb8971ab8cde2713c68293940760b78a6a605dd69113e68b66437d2b2d0da328`
- Processing: `{"crop":{"normalized":[0,0.16149068322981366,1,0.8385093167701864],"pixel":[0,26,420,161]},"mask":{"mode":"none","fade_rows":[8,4]},"trim":[0,0,420,135],"steps":["crop","mask","trim"]}`

### L-001 C_Ground_Floor ? L-001 / S023

- Package: `Bestiary_Locations.zip`
- Exact source: `Bestiary_Art_Export/Locations/Location_001_Big_Ben_Palace_of_Westminster/Location_001_Big_Ben_Palace_of_Westminster__S023__C_Ground_Floor.png`
- Original dimensions: 254 ? 47; output: 254 ? 21
- Derivative: `derivatives/474772596efa0fd7f651ccae01ff7fb2/188de9d6527cc4c7cfe5343b41a9a85f.png`
- SHA256: `b64990a06c414ee87ad89279fd0391e71cda91531e05ab7042eb7347e2badcdf`
- Processing: `{"crop":{"normalized":[0,0.5531914893617021,1,0.44680851063829785],"pixel":[0,26,254,47]},"mask":{"mode":"none","fade_rows":[2,0]},"trim":[0,0,254,21],"steps":["crop","mask","trim"]}`

### L-001 D_Sky_Ceiling ? L-001 / S023

- Package: `Bestiary_Locations.zip`
- Exact source: `Bestiary_Art_Export/Locations/Location_001_Big_Ben_Palace_of_Westminster/Location_001_Big_Ben_Palace_of_Westminster__S023__D_Sky_Ceiling.png`
- Original dimensions: 254 ? 37; output: 254 ? 11
- Derivative: `derivatives/37da4a3ec0f1e0c7acbb4a58e16b4938/598c865a6c5b7b8308b7f13ea3a87195.png`
- SHA256: `4231871712a1f7d6edf2083f7dfd990486cf4d0658e239c684dcae18ca7bc05e`
- Processing: `{"crop":{"normalized":[0,0.7027027027027027,1,0.2972972972972973],"pixel":[0,26,254,37]},"mask":{"mode":"none"},"trim":[0,0,254,11],"steps":["crop","mask","trim"]}`

### Interior_001 A_Background ? Interior_001 / I001

- Package: `Bestiary_Interiors_01-50.zip`
- Exact source: `Bestiary_Art_Export/Locations/Location_Interior_001_Jewel_Changi_Airport/Location_Interior_001_Jewel_Changi_Airport__I001__A_Background.png`
- Original dimensions: 438 ? 177; output: 438 ? 151
- Derivative: `derivatives/285e741c9cbe4c9cb89ac6b56f30412d/4ad06810cd84afbe55f404f77b04fdc4.png`
- SHA256: `aaddcbe51cdb4c38baa2931021ee32a35c9640752b89a4dae9e9e0e248d7f661`
- Processing: `{"crop":{"normalized":[0,0.14689265536723164,1,0.8531073446327684],"pixel":[0,26,438,177]},"mask":{"mode":"none","fade_rows":[8,4]},"trim":[0,0,438,151],"steps":["crop","mask","trim"]}`

### Interior_001 C_Ground_Floor ? Interior_001 / I001

- Package: `Bestiary_Interiors_01-50.zip`
- Exact source: `Bestiary_Art_Export/Locations/Location_Interior_001_Jewel_Changi_Airport/Location_Interior_001_Jewel_Changi_Airport__I001__C_Ground_Floor.png`
- Original dimensions: 267 ? 50; output: 267 ? 24
- Derivative: `derivatives/5a34a36e311c5aa4fa4ac7b28c627333/d60cebc60ac157bf7a45791a09787623.png`
- SHA256: `c83ba8959a62361c2529738502cc6621950d5f30ec9a53116b4f34a43bf15a56`
- Processing: `{"crop":{"normalized":[0,0.52,1,0.48],"pixel":[0,26,267,50]},"mask":{"mode":"none","fade_rows":[2,0]},"trim":[0,0,267,24],"steps":["crop","mask","trim"]}`

### Interior_001 D_Sky_Ceiling ? Interior_001 / I001

- Package: `Bestiary_Interiors_01-50.zip`
- Exact source: `Bestiary_Art_Export/Locations/Location_Interior_001_Jewel_Changi_Airport/Location_Interior_001_Jewel_Changi_Airport__I001__D_Sky_Ceiling.png`
- Original dimensions: 267 ? 51; output: 267 ? 25
- Derivative: `derivatives/bb1a8f6a4d46b014e0e596080efeebad/ed31cece04762e35d9300ec5ed0b304b.png`
- SHA256: `eadd468dcda0de8934ed62b34553d21bb4ad09858e28b656685c9a1665d8d19f`
- Processing: `{"crop":{"normalized":[0,0.5098039215686274,1,0.49019607843137253],"pixel":[0,26,267,51]},"mask":{"mode":"none"},"trim":[0,0,267,25],"steps":["crop","mask","trim"]}`

Character preparation isolates the front hero view, removes edge-connected paper, excludes printed corner labels, removes detached mask debris, then trims with padding. B foreground derivatives remove connected paper and printed labels while retaining the painted objects; their natural painted panel edges remain documented boundary touches. A/C/D crop the full printed heading row. A and C additionally fade edge rows through alpha only to soften joins; no background is painted in and no RGB is redrawn.

## Missing artwork, identity review and unfinished work

- No required archive or expected original PNG is missing. The chosen runtime source/derivative references resolve and all four roles share the exact canonical identity and S/I version.
- **174 file entries** carry review flags. This is not 174 unique uncertain identities: flags also cover source boards, unnumbered/reserved records and naming conflicts. Supplied names remain intact. S085 Admiral Straitjacket retains the uncertain note; S108 Vote Miner, S109 Media Mogul and S110 Hasbara Hero remain unnumbered; S224 remains a reference group rather than invented individual assignments. P and R namespaces, L numbering, Interior numbering, and all S/I identifiers remain separate. The Chancellor uses verified P-072/S058 despite the printed P-068 label.
- The current caller is a source cutout with body motion and emotion transforms. Full automatic sheet segmentation, per-view rigs, source mouth/eye animation, lip sync and automatic caller voice identity are incomplete. The sheet?s available additional views/visemes are retained for future rigging.
- Environment panels are saved low-resolution crops with painted-in boundaries. The two demonstrations have explicit masks/layouts; additional scenes require the same preparation and visual review.
- Physical microphone, echo cancellation, voice services/model inference, OBS capture and sustained live broadcast readiness were not validated in this artwork integration. No phone-call transport or installer was added.

## Reproduce verification

```powershell
python -m pytest worker/tests -q
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/build.ps1
python scripts/verify_art_runtime.py --build-root build --data-dir D:/temp/BestiaryAssetQA-20261117/data --output production/ART-RUNTIME-VERIFICATION.json
```

The isolated QA data directory is separate from the normal user profile. Evidence: `production/ART-CATALOG.json` (the complete served asset/derivative catalog), `production/ART-SOURCE-AUDIT.json`, `production/ART-DEMONSTRATIONS.json`, `production/ART-RUNTIME-VERIFICATION.json`, `production/native-art-qa/`, and `build-unity.log`. The test suite passed 125 tests with two Windows symlink-capability skips; final verification results are recorded beside the build.
