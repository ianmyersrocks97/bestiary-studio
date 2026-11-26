using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using UnityEngine;

public partial class Studio {
    int artTab, artSceneRole;
    bool artBusy, artImporting, artReviewed, artImportExpanded, artRuntimeReady, artRuntimeInFlight;
    string artImportMessage = "", artAssetDir = "", artFilter = "", artSceneFilter = "";
    string artCharactersZip = "", artLocationsZip = "", artInteriorsZip = "", artCustomPath = "", artCustomName = "";
    string artSelectedSourceId = "", artSelectedDerivativeId = "", artSelectedSceneId = "", artSelectedCallerId = "";
    string artCropX = "0", artCropY = "0", artCropW = "1", artCropH = "1";
    bool artMaskEnabled;
    string artMaskR = "255", artMaskG = "247", artMaskB = "222", artMaskTolerance = "35";
    string artDeriveKind = "character", artDerivePersona = "";
    Vector2 artPageScroll, artSourcesScroll, artCallersScroll, artCandidatesScroll, artScenesScroll;
    float artPageHeight = 1400;
    readonly HashSet<string> artPendingTextures = new HashSet<string>();
    readonly Dictionary<string, float> artTextureRetry = new Dictionary<string, float>();
    readonly string[] artSections = { "D_Sky_Ceiling", "A_Background", "C_Ground_Floor", "B_Foreground_Sides" };
    readonly string[] artSceneArtifact = { "", "", "", "" };
    readonly string[] artSceneX = { "0", "0", "0", "0" }, artSceneY = { "0", "0.14", "0.82", "0.72" };
    readonly string[] artSceneW = { "1", "1", "1", "1" }, artSceneH = { "0.25", "0.72", "0.18", "0.28" };
    readonly string[] artSceneTravel = { "0.08", "0.3", "0.75", "1.1" };
    ArtAssetDto[] ArtAssets => artCatalog?.assets ?? Array.Empty<ArtAssetDto>();
    ArtDerivativeDto[] ArtDerivatives => artCatalog?.derivatives ?? Array.Empty<ArtDerivativeDto>();
    ArtSceneDto[] ArtScenes => artCatalog?.scenes ?? Array.Empty<ArtSceneDto>();
    ArtRuntimeCharacterDto[] ArtCallers => artRuntime?.characters ?? Array.Empty<ArtRuntimeCharacterDto>();
    GUIStyle ArtToggleStyle() {
        var style = new GUIStyle(GUI.skin.toggle) { fontSize = 18, wordWrap = true };
        foreach(var stateStyle in new[] { style.normal, style.hover, style.active, style.focused, style.onNormal, style.onHover, style.onActive, style.onFocused }) stateStyle.textColor = ink;
        return style;
    }
    public bool ArtConnectionIsCurrent(int value) => connected && generation == value;
    public void ReportArtError(string message) {
        if (!program) artImportMessage = message;
        Debug.LogWarning("Bestiary art: " + message);
    }
    void ResetArtConnection() {
        ResetArtTools();
        ClearFaceRigSurfaces();
        artTextureCache?.Clear();
        artTextureCache = new ArtTextureCache();
        artPendingTextures.Clear(); artTextureRetry.Clear();
        artRuntimeReady = artRuntimeInFlight = artBusy = artImporting = false;
        artRuntime = null; artCatalog = null; artStatus = null; artApi = null;
        artPollAt = 0;
    }
    Texture2D EnsureArtTexture(string id) {
        if (string.IsNullOrEmpty(id) || artTextureCache == null) return null;
        var cached = artTextureCache.Get(id);
        if (cached != null) return cached;
        if (!connected || artApi == null || artPendingTextures.Count >= 5 || artPendingTextures.Contains(id)) return null;
        if (artTextureRetry.TryGetValue(id, out var retry) && Time.unscaledTime < retry) return null;
        int g = generation;
        var cache = artTextureCache;
        artPendingTextures.Add(id);
        StartCoroutine(artApi.FetchTexture(id, tex => {
            if (g != generation) { if (tex != null) Destroy(tex); return; }
            artPendingTextures.Remove(id);
            if (tex != null) { cache.Put(id, tex); artTextureRetry.Remove(id); }
            else artTextureRetry[id] = Time.unscaledTime + 5;
        }, g));
        return null;
    }
    IEnumerator ArtMutation(IEnumerator request) {
        int g = generation; artBusy = true;
        try { yield return request; }
        finally { if (g == generation) artBusy = false; }
    }
    void OpenArtLibrary() {
        contPage = 6;
        if (!connected || artApi == null) return;
        StartCoroutine(RefreshArtStatus()); StartCoroutine(RefreshArtCatalog()); StartCoroutine(RefreshArtRuntime());
    }
    static string ArtShort(string id) => string.IsNullOrEmpty(id) ? "unassigned" : id.Substring(0, Math.Min(8, id.Length));
    static bool ArtContains(string value, string filter) => value != null && value.IndexOf(filter, StringComparison.OrdinalIgnoreCase) >= 0;
    static bool ArtNumber(string value, out float parsed) => float.TryParse(value, NumberStyles.Float, CultureInfo.InvariantCulture, out parsed) && !float.IsNaN(parsed) && !float.IsInfinity(parsed);
    void BrowseArt(ref string value, string extension) {
        try { var chosen = OpenFileDialog.Show("Select " + extension.ToUpperInvariant(), extension.ToUpperInvariant() + " files|*." + extension, extension); if (!string.IsNullOrEmpty(chosen)) value = chosen; }
        catch (Exception e) { ReportArtError("File picker: " + e.Message); }
    }
    void DrawAssetsPage() {
        GUI.matrix = Matrix4x4.TRS(Vector3.zero, Quaternion.identity, new Vector3(Screen.width / 1400f, Screen.height / 900f, 1));
        RectColor(new Rect(0, 0, 1400, 900), cream); RectColor(new Rect(0, 0, 1400, 76), ink);
        Text(new Rect(30, 17, 790, 48), "BESTIARY  /  ART LIBRARY", new GUIStyle(title) { normal = { textColor = cream } });
        DrawNav();
        if (Button(new Rect(1000, 15, 155, 45), "BACK TO CALL", yellow)) contPage = 0;
        if (Button(new Rect(1165, 15, 205, 45), "OPEN PROGRAM", yellow)) OpenProgram();
        string[] tabs = { "SOURCES", "CALLERS", "SCENES", "RUNTIME", "SEGMENTATION", "FACIAL RIG / LIP SYNC" };
        for (int i = 0; i < tabs.Length; i++) if (Button(new Rect(30 + i * 224, 84, 214, 40), tabs[i], artTab == i ? yellow : Color.white)) { artTab = i; artPageScroll = Vector2.zero; }
        Text(new Rect(30, 130, 1330, 44), connected ? artImportMessage : "Worker disconnected. Return to the call page to retry.", small);
        bool enabled = GUI.enabled;
        GUI.enabled = enabled && connected && artApi != null && !artBusy;
        artPageScroll = GUI.BeginScrollView(new Rect(20, 180, 1360, 700), artPageScroll, new Rect(0, 0, 1320, artPageHeight));
        float content = artTab == 0 ? DrawArtSources() : artTab == 1 ? DrawArtCallers() : artTab == 2 ? DrawArtScenes() : artTab == 3 ? DrawArtRuntime() : artTab == 4 ? DrawArtSegmentation() : DrawArtFacialRig();
        GUI.EndScrollView(); GUI.enabled = enabled;
        artPageHeight = Mathf.Max(690, content + 60);
    }
    void ArtPreview(Rect frame, string id) {
        DrawCheckerboard(frame);
        var tex = EnsureArtTexture(id);
        if (tex != null) GUI.DrawTexture(frame, tex, ScaleMode.ScaleToFit, true);
        else Text(frame, string.IsNullOrEmpty(id) ? "Select an image" : "Loading artwork; failed requests retry in five seconds.", small);
    }
    float DrawArtSources() {
        float y = 0;
        Text(new Rect(30, y, 810, 35), artStatus == null ? "Loading catalog status..." : $"Original PNGs: {artStatus.png_count}   Complete scene versions: {artStatus.scene_count}", label);
        if (Button(new Rect(910, y, 370, 35), artImportExpanded ? "HIDE IMPORT CONTROLS" : "PACKAGE & CUSTOM IMPORT", Color.white)) artImportExpanded = !artImportExpanded;
        y += 48;
        FieldRow("Asset directory (portable default)", ref artAssetDir, y);
        if (Button(new Rect(850, y, 210, 30), "CONFIGURE", yellow) && !string.IsNullOrWhiteSpace(artAssetDir)) {
            StartCoroutine(ArtMutation(artApi.Configure(artAssetDir, dto => {
                if (dto == null) return;
                artStatus = dto; artAssetDir = dto.asset_dir; artSourceMode = dto.source_mode;
                artTextureCache.Clear(); artPendingTextures.Clear(); artTextureRetry.Clear();
                artSelectedSourceId = artSelectedDerivativeId = artSelectedSceneId = "";
                ResetArtTools(); ClearFaceRigSurfaces();
                StartCoroutine(RefreshArtCatalog()); StartCoroutine(RefreshArtRuntime()); StartCoroutine(GetCast());
                artImportMessage = "Asset directory configured.";
            })));
        }
        if (Button(new Rect(1070, y, 210, 30), "REFRESH", Color.white)) { StartCoroutine(RefreshArtStatus()); StartCoroutine(RefreshArtCatalog()); }
        y += 48;
        if (artImportExpanded) {
            FieldRow("Bestiary_Characters.zip", ref artCharactersZip, y); if (Button(new Rect(850, y, 210, 30), "BROWSE ZIP", Color.white)) BrowseArt(ref artCharactersZip, "zip"); y += 40;
            FieldRow("Bestiary_Locations.zip", ref artLocationsZip, y); if (Button(new Rect(850, y, 210, 30), "BROWSE ZIP", Color.white)) BrowseArt(ref artLocationsZip, "zip"); y += 40;
            FieldRow("Bestiary_Interiors_01-50.zip", ref artInteriorsZip, y); if (Button(new Rect(850, y, 210, 30), "BROWSE ZIP", Color.white)) BrowseArt(ref artInteriorsZip, "zip"); y += 40;
            bool was = GUI.enabled; GUI.enabled = was && !artImporting && !string.IsNullOrEmpty(artCharactersZip) && !string.IsNullOrEmpty(artLocationsZip) && !string.IsNullOrEmpty(artInteriorsZip);
            if (Button(new Rect(280, y, 300, 38), artImporting ? "IMPORTING..." : "IMPORT ALL THREE", yellow)) {
                artImporting = true;
                StartCoroutine(ArtMutation(artApi.Import(artCharactersZip, artLocationsZip, artInteriorsZip, job => {
                    if (job == null) { artImporting = false; return; }
                    artImportMessage = "Import started. Originals are verified before the catalog is published."; StartCoroutine(PollImportStatus());
                })));
            }
            GUI.enabled = was; y += 48;
            FieldRow("Caller PNG path", ref artCustomPath, y); if (Button(new Rect(850, y, 210, 30), "BROWSE PNG", Color.white)) BrowseArt(ref artCustomPath, "png"); y += 40;
            FieldRow("Supplied character name", ref artCustomName, y);
            if (Button(new Rect(850, y, 210, 30), "IMPORT CUSTOM", yellow) && !string.IsNullOrWhiteSpace(artCustomName) && !string.IsNullOrWhiteSpace(artCustomPath)) {
                StartCoroutine(ArtMutation(artApi.AddCustom(artCustomPath, artCustomName, source => {
                    if (source == null) return;
                    artSelectedSourceId = source.asset_id; artSelectedDerivativeId = "";
                    artImportMessage = "Custom source imported unchanged. Select a body crop and prepare a candidate.";
                    StartCoroutine(RefreshArtCatalog());
                })));
            }
            y += 55;
        }
        FieldRow("Find name, canonical ID, S/I ID, role", ref artFilter, y); y += 45;
        var filtered = new List<ArtAssetDto>();
        foreach (var a in ArtAssets) if (string.IsNullOrEmpty(artFilter) || ArtContains(a.display_name, artFilter) || ArtContains(a.canonical_id, artFilter) || ArtContains(a.source_id, artFilter) || ArtContains(a.section, artFilter)) filtered.Add(a);
        Text(new Rect(30, y, 730, 28), $"{filtered.Count} source files match (includes sheets, variants, boards and grids)", small); y += 32;
        float top = y;
        artSourcesScroll = GUI.BeginScrollView(new Rect(30, y, 760, 320), artSourcesScroll, new Rect(0, 0, 735, Mathf.Max(310, filtered.Count * 48)));
        int first = Mathf.Max(0, Mathf.FloorToInt(artSourcesScroll.y / 48) - 1), last = Mathf.Min(filtered.Count, first + 10);
        for (int i = first; i < last; i++) {
            var a = filtered[i];
            if (Button(new Rect(0, i * 48, 730, 44), $"{a.display_name}  |  {a.canonical_id ?? "unassigned"} / {a.source_id}  |  {a.section}", a.asset_id == artSelectedSourceId ? yellow : Color.white)) { artSelectedSourceId = a.asset_id; artSelectedDerivativeId = ""; }
        }
        GUI.EndScrollView();
        var selectedSource = Array.Find(ArtAssets, a => a.asset_id == artSelectedSourceId);
        ArtPreview(new Rect(850, top, 430, 320), string.IsNullOrEmpty(artSelectedDerivativeId) ? artSelectedSourceId : artSelectedDerivativeId);
        y += 340;
        if (selectedSource == null) return y;
        Text(new Rect(30, y, 1260, 72), $"{selectedSource.display_name}  |  {selectedSource.canonical_id} / {selectedSource.source_id}  |  {selectedSource.width} x {selectedSource.height}  |  {selectedSource.identity_status}\n{selectedSource.source_package}\n{selectedSource.source_filename}", small); y += 82;
        Text(new Rect(30, y, 1260, 32), "BODY CROP: normalized 0-1 from TOP LEFT. Inspect available views; no hidden anatomy is generated.", label); y += 40;
        FieldRow("Crop X", ref artCropX, y); y += 38; FieldRow("Crop Y", ref artCropY, y); y += 38;
        FieldRow("Crop width", ref artCropW, y); y += 38; FieldRow("Crop height", ref artCropH, y); y += 42;
        artMaskEnabled = GUI.Toggle(new Rect(280, y, 650, 30), artMaskEnabled, "Remove background connected to the edge", ArtToggleStyle()); y += 38;
        if (artMaskEnabled) {
            FieldRow("Background red (0-255)", ref artMaskR, y); y += 38; FieldRow("Green", ref artMaskG, y); y += 38;
            FieldRow("Blue", ref artMaskB, y); y += 38; FieldRow("Tolerance (0-100)", ref artMaskTolerance, y); y += 38;
        }
        FieldRow("Kind: character or environment", ref artDeriveKind, y); y += 42;
        if (Button(new Rect(280, y, 360, 42), artBusy ? "PREPARING..." : "PREPARE CANDIDATE", yellow)) DeriveSelectedSource();
        return y + 60;
    }
    void DeriveSelectedSource() {
        if (!ArtNumber(artCropX, out var x) || !ArtNumber(artCropY, out var y) || !ArtNumber(artCropW, out var w) || !ArtNumber(artCropH, out var h) || x < 0 || y < 0 || w <= 0 || h <= 0 || x + w > 1 || y + h > 1) { ReportArtError("Crop must fit within 0-1."); return; }
        ArtMaskDto mask = null;
        if (artMaskEnabled) {
            if (!int.TryParse(artMaskR, out var r) || !int.TryParse(artMaskG, out var g) || !int.TryParse(artMaskB, out var b) || !int.TryParse(artMaskTolerance, out var t) || r < 0 || r > 255 || g < 0 || g > 255 || b < 0 || b > 255 || t < 0 || t > 100) { ReportArtError("RGB must be 0-255 and tolerance 0-100."); return; }
            mask = new ArtMaskDto { color = new[] { r, g, b }, tolerance = t, feather = 0 };
        }
        if (artDeriveKind != "character" && artDeriveKind != "environment") { ReportArtError("Kind must be character or environment."); return; }
        artImportMessage = "Preparing a traceable crop and alpha mask...";
        StartCoroutine(ArtMutation(artApi.Derive(artSelectedSourceId, new List<float> { x, y, w, h }, mask, artDeriveKind, derivative => {
            if (derivative == null) return;
            artSelectedDerivativeId = derivative.derivative_id; artReviewed = false; artDerivePersona = "";
            artImportMessage = $"Candidate {ArtShort(derivative.derivative_id)}: {derivative.width} x {derivative.height}; {derivative.transparent_pixel_count} transparent pixels; boundary: {derivative.boundary_touch}. Review before adding.";
            StartCoroutine(RefreshArtCatalog());
            if (derivative.kind == "character") { artTab = 1; artPageScroll = Vector2.zero; }
        })));
    }
    float DrawArtCallers() {
        Text(new Rect(30, 0, 1250, 36), "PREPARED CALLERS", title);
        float y = 45;
        artCallersScroll = GUI.BeginScrollView(new Rect(30, y, 1250, 150), artCallersScroll, new Rect(0, 0, 1210, Mathf.Max(145, ArtCallers.Length * 45)));
        for (int i = 0; i < ArtCallers.Length; i++) { var c = ArtCallers[i]; if (Button(new Rect(0, i * 45, 1205, 40), $"{c.name}  |  {c.canonical_id} / {c.source_id}  |  {ArtShort(c.character_id)}", c.character_id == artSelectedCallerId ? yellow : Color.white)) { artSelectedCallerId = c.character_id; artSelectedDerivativeId = c.artifact_id; artReviewed = false; } }
        GUI.EndScrollView(); y += 170;
        Text(new Rect(30, y, 1250, 35), "REVIEW A CHARACTER CANDIDATE", title); y += 42;
        var candidates = Array.FindAll(ArtDerivatives, d => d.kind == "character");
        artCandidatesScroll = GUI.BeginScrollView(new Rect(30, y, 760, 300), artCandidatesScroll, new Rect(0, 0, 735, Mathf.Max(290, candidates.Length * 52)));
        for (int i = 0; i < candidates.Length; i++) { var d = candidates[i]; if (Button(new Rect(0, i * 52, 730, 48), $"{d.display_name}  |  {d.canonical_id} / {d.source_id}  |  {ArtShort(d.derivative_id)}  |  alpha {d.transparent_pixel_count}, edge {d.boundary_touch}", d.derivative_id == artSelectedDerivativeId ? yellow : Color.white)) { artSelectedDerivativeId = d.derivative_id; artReviewed = false; artDerivePersona = ""; } }
        GUI.EndScrollView(); ArtPreview(new Rect(850, y, 430, 300), artSelectedDerivativeId); y += 320;
        var chosen = Array.Find(ArtDerivatives, d => d.derivative_id == artSelectedDerivativeId);
        if (chosen == null) return y;
        Text(new Rect(30, y, 1250, 80), $"{chosen.display_name}  |  {chosen.canonical_id} / {chosen.source_id}\n{chosen.source_package}: {chosen.source_filename}\n{chosen.limitations}. Rig approved: {chosen.rig_approved}.", small); y += 88;
        FieldRow("Caller persona (optional)", ref artDerivePersona, y); y += 42;
        artReviewed = GUI.Toggle(new Rect(280, y, 990, 35), artReviewed, "I inspected this cutout and its source identity and approve it for rehearsal.", ArtToggleStyle()); y += 45;
        bool was = GUI.enabled; GUI.enabled = was && artReviewed && chosen.kind == "character" && chosen.transparent_pixel_count > 0 && !chosen.boundary_touch;
        if (Button(new Rect(280, y, 360, 44), "ADD CALLER", yellow)) StartCoroutine(ArtMutation(artApi.AddCaller(chosen.derivative_id, artDerivePersona, true, caller => {
            if (caller == null) return; selected = caller.character_id; artSelectedCallerId = caller.character_id;
            artImportMessage = "Caller added: " + caller.name + ". Return to the call page to queue and answer.";
            StartCoroutine(GetCast()); StartCoroutine(RefreshArtRuntime()); artReviewed = false;
        })));
        GUI.enabled = was; y += 55;
        if (chosen.transparent_pixel_count == 0 || chosen.boundary_touch) Text(new Rect(280, y, 990, 50), "This candidate needs a better crop or mask before it can be added.", small);
        return y + 55;
    }
    float DrawArtScenes() {
        FieldRow("Find a scene name or L/Interior/S/I ID", ref artSceneFilter, 0);
        var scenes = Array.FindAll(ArtScenes, s => string.IsNullOrEmpty(artSceneFilter) || ArtContains(s.display_name, artSceneFilter) || ArtContains(s.canonical_id, artSceneFilter) || ArtContains(s.source_id, artSceneFilter));
        artScenesScroll = GUI.BeginScrollView(new Rect(30, 45, 1250, 260), artScenesScroll, new Rect(0, 0, 1210, Mathf.Max(250, scenes.Length * 45)));
        int first = Mathf.Max(0, Mathf.FloorToInt(artScenesScroll.y / 45) - 1), last = Mathf.Min(scenes.Length, first + 9);
        for (int i = first; i < last; i++) { var s = scenes[i]; if (Button(new Rect(0, i * 45, 1205, 40), $"{s.display_name}  |  {s.canonical_id} / {s.source_id}  |  four sections: {s.complete}", s.scene_id == artSelectedSceneId ? yellow : Color.white)) { if (artSelectedSceneId != s.scene_id) for (int j = 0; j < 4; j++) artSceneArtifact[j] = ""; artSelectedSceneId = s.scene_id; } }
        GUI.EndScrollView(); float y = 325;
        var chosen = Array.Find(ArtScenes, s => s.scene_id == artSelectedSceneId);
        if (chosen != null) {
            Text(new Rect(30, y, 1250, 36), $"{chosen.display_name}  |  {chosen.canonical_id} / {chosen.source_id}", title); y += 42;
            if(!String.IsNullOrEmpty(chosen.location_matches)) {
                Text(new Rect(30, y, 1250, 42), "LIKELY CALLERS: " + chosen.location_matches, small); y += 48;
            }
            for (int i = 0; i < artSections.Length; i++) {
                string sec = artSections[i];
                var source = Array.Find(ArtAssets, a => a.canonical_id == chosen.canonical_id && a.source_id == chosen.source_id && a.section == sec);
                if (Button(new Rect(30 + i * 315, y, 305, 48), sec + (source == null ? " / MISSING" : " / " + (string.IsNullOrEmpty(artSceneArtifact[i]) ? "original" : ArtShort(artSceneArtifact[i]))), artSceneRole == i ? yellow : Color.white)) artSceneRole = i;
            }
            y += 62;
            var roleSource = Array.Find(ArtAssets, a => a.canonical_id == chosen.canonical_id && a.source_id == chosen.source_id && a.section == artSections[artSceneRole]);
            if (roleSource != null) {
                Text(new Rect(30, y, 1250, 55), roleSource.source_filename, small); y += 60;
                string sourceId = roleSource.asset_id;
                var variants = Array.FindAll(ArtDerivatives, d => d.source_asset_id == sourceId && d.kind == "environment" && (artSceneRole != 3 || d.transparent_pixel_count > 0));
                if (Button(new Rect(30, y, 750, 35), artSceneRole == 3 ? "B REQUIRES A TRANSPARENT DERIVATIVE" : "USE ORIGINAL PAINTING", Color.white) && artSceneRole != 3) artSceneArtifact[artSceneRole] = "";
                y += 42;
                foreach (var d in variants) { if (Button(new Rect(30, y, 750, 38), $"{ArtShort(d.derivative_id)}  |  {d.width} x {d.height}  |  alpha {d.transparent_pixel_count} / edge {d.boundary_touch}", artSceneArtifact[artSceneRole] == d.derivative_id ? yellow : Color.white)) artSceneArtifact[artSceneRole] = d.derivative_id; y += 43; }
                ArtPreview(new Rect(850, y, 430, 200), string.IsNullOrEmpty(artSceneArtifact[artSceneRole]) ? sourceId : artSceneArtifact[artSceneRole]);
                FieldRow("Layer X (normalized)", ref artSceneX[artSceneRole], y); y += 38; FieldRow("Layer Y", ref artSceneY[artSceneRole], y); y += 38;
                FieldRow("Width", ref artSceneW[artSceneRole], y); y += 38; FieldRow("Height", ref artSceneH[artSceneRole], y); y += 38;
                FieldRow("Travel ratio", ref artSceneTravel[artSceneRole], y); y += 48;
                if (Button(new Rect(280, y, 350, 44), "STAGE MATCHED SCENE", yellow)) StageSelectedScene(chosen);
                y += 60;
            }
        }
        return DrawArtMode(y);
    }
    void StageSelectedScene(ArtSceneDto scene) {
        if (!scene.complete || string.IsNullOrEmpty(artSceneArtifact[3])) { ReportArtError("Choose a transparent B_Foreground_Sides derivative from this exact scene version."); return; }
        var overrides = new List<ArtOverrideDto>();
        for (int i = 0; i < 4; i++) if (!string.IsNullOrEmpty(artSceneArtifact[i])) {
            if (!ArtNumber(artSceneX[i], out var x) || !ArtNumber(artSceneY[i], out var y) || !ArtNumber(artSceneW[i], out var w) || !ArtNumber(artSceneH[i], out var h) || !ArtNumber(artSceneTravel[i], out var travel)) { ReportArtError("Layer values must be finite numbers."); return; }
            overrides.Add(new ArtOverrideDto { section = artSections[i], artifact_id = artSceneArtifact[i], x = x, y = y, w = w, h = h, travel = travel });
        }
        StartCoroutine(ArtMutation(artApi.ActivateScene(scene.scene_id, overrides.ToArray(), staged => { if (staged == null) return; artImportMessage = "Staged: " + staged.name + " / " + staged.source_id; StartCoroutine(RefreshArtRuntime()); pollAt = 0; })));
    }
    float DrawArtMode(float y) {
        Text(new Rect(30, y, 1250, 35), "SOURCE ART MODE", title); y += 42;
        Text(new Rect(30, y, 1250, 55), "Source output uses prepared callers and matching paintings. Preparation stays saved when output is paused. Use Segmentation to find cutouts and Facial Rig / Lip Sync to bind mouth and blink motion to a caller.", small); y += 62;
        bool was = GUI.enabled; GUI.enabled = was && (artSourceMode || ArtCallers.Length > 0 && artRuntime?.scene != null);
        if (Button(new Rect(280, y, 400, 44), artSourceMode ? "DISABLE SOURCE MODE" : "ENABLE SOURCE MODE", yellow)) StartCoroutine(ArtMutation(artApi.SetSourceMode(!artSourceMode, runtime => {
            if (runtime == null) return; artRuntime = runtime; artSourceMode = runtime.source_mode; artRuntimeReady = true;
            artImportMessage = artSourceMode ? "Source output enabled." : "Source output paused; preparation is saved.";
            StartCoroutine(GetCast()); pollAt = 0;
        })));
        GUI.enabled = was;
        return y + 65;
    }
    float DrawArtRuntime() {
        Text(new Rect(30, 0, 1250, 35), $"SOURCE MODE: {(artSourceMode ? "ON" : "OFF")}   |   PREPARED CALLERS: {ArtCallers.Length}", title);
        float y = 48;
        foreach (var c in ArtCallers) { Text(new Rect(30, y, 1250, 66), $"{c.name} / {c.canonical_id} / {c.source_id}\n{c.source_filename}\n{c.limitations}", small); y += 76; }
        if (artRuntime?.scene != null) {
            var scene = artRuntime.scene;
            Text(new Rect(30, y, 1250, 40), $"{scene.name} / {scene.canonical_id} / {scene.source_id}", label); y += 45;
            foreach (var layer in scene.layers ?? Array.Empty<ArtRuntimeLayerDto>()) { Text(new Rect(30, y, 1250, 32), $"{layer.section} / {layer.artifact_id} / ({layer.x}, {layer.y}, {layer.w}, {layer.h}) / travel {layer.travel}", small); y += 36; }
        }
        return DrawArtMode(y + 25);
    }
    IEnumerator PollImportStatus() {
        int g = generation;
        while (artImporting && ArtConnectionIsCurrent(g)) {
            yield return new WaitForSecondsRealtime(1);
            yield return artApi.GetImportStatus(dto => {
                if (dto == null) { artImporting = false; return; }
                artImportStatus = dto; artImportMessage = $"Import {dto.status}: {dto.progress}% {dto.message} {dto.error}";
                if (dto.status == "completed" || dto.status == "failed") {
                    artImporting = false; StartCoroutine(RefreshArtStatus()); StartCoroutine(RefreshArtCatalog());
                }
            });
        }
    }
    void DrawCheckerboard(Rect rect) {
        RectColor(rect, new Color(.76f, .76f, .76f));
        GUI.BeginGroup(rect);
        for (int y = 0; y * 20 < rect.height; y++) for (int x = 0; x * 20 < rect.width; x++) if ((x + y) % 2 == 0) RectColor(new Rect(x * 20, y * 20, Math.Min(20, rect.width - x * 20), Math.Min(20, rect.height - y * 20)), new Color(.9f, .9f, .9f));
        GUI.EndGroup();
    }
}
