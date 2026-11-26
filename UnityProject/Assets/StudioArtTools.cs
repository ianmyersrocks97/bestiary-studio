using System;
using System.Collections;
using System.Collections.Generic;
using UnityEngine;

public partial class Studio {
    string artSegmentFilter = "", artSegmentTolerance = "35", artSegmentMinArea = "120";
    string artSegmentCols = "", artSegmentRows = "";
    string artRigFilter = "", artRigGain = "0.35";
    string artRigMouthSpriteId = "";
    string artRigSelectedViseme = "AI";
    string artRigSelectedEmotion = "idle";
    Dictionary<string, ArtVisemeFrameDto> artRigVisemeFrames = new Dictionary<string, ArtVisemeFrameDto>();
    string artRigEditingDerivativeId = "";
    string[] artRigMouth = { "", "", "", "" };
    string[] artRigLeftEye = { "", "", "", "" }, artRigRightEye = { "", "", "", "" };
    ArtSegmentationDto artSegmentation;
    ArtSegmentCandidateDto artSegmentManual;
    Vector2 artSegmentPreviewScroll, artSegmentDragStart;
    int artSegmentZoom = 1;
    bool artSegmentDragging;
    bool artSegmentShowRegions = true;
    string artSegmentSelectedCandidateId = "", artRigAnchor = "mouth";
    bool artRigBlink = true, artRigReviewed, artRigTestMotion;
    float artRigTestLevel;
    Vector2 artSegmentSourceScroll, artSegmentResultScroll, artRigDerivativeScroll;
    Rect artRigImageRect;
    bool artRigDragging;
    Vector2 artRigDragStart;

    public void ResetArtTools() {
        artSegmentation = null;
        artSegmentManual = null; artSegmentDragging = false;
        artSegmentPreviewScroll = Vector2.zero; artSegmentZoom = 1;
        artSegmentSelectedCandidateId = "";
        artSegmentSourceScroll = artSegmentResultScroll = artRigDerivativeScroll = Vector2.zero;
        artRigAnchor = "mouth";
        artRigReviewed = artRigDragging = false;
        artRigMouthSpriteId = "";
        artRigSelectedViseme = "AI";
        artRigSelectedEmotion = "idle";
        artRigVisemeFrames = new Dictionary<string, ArtVisemeFrameDto>();
        artRigEditingDerivativeId = "";
        artRigTestMotion = false;
        artRigTestLevel = 0;
    }

    float DrawArtSegmentation() {
        Text(new Rect(30, 0, 1200, 38), "SEGMENTATION  /  FIND SUPPLIED REGIONS", title);
        Text(new Rect(30, 42, 1250, 46), "Detect likely cutout regions from a registered source. Inspect the numbered boxes before preparing any crop.", small);
        float y = 95;
        FieldRow("Find source name or source ID", ref artSegmentFilter, y); y += 43;
        var sources = new List<ArtAssetDto>();
        foreach (var asset in ArtAssets) {
            if (string.IsNullOrEmpty(artSegmentFilter) || ArtContains(asset.display_name, artSegmentFilter)
                || ArtContains(asset.canonical_id, artSegmentFilter) || ArtContains(asset.source_id, artSegmentFilter)
                || ArtContains(asset.section, artSegmentFilter)) sources.Add(asset);
        }
        Text(new Rect(30, y, 690, 28), $"{sources.Count} registered sources", small); y += 30;
        for (int zoomIndex = 0; zoomIndex < 3; zoomIndex++) {
            int zoom = 1 << zoomIndex;
            if (Button(new Rect(500 + zoomIndex * 115, y - 32, 105, 28), "ZOOM " + zoom + "x", artSegmentZoom == zoom ? yellow : Color.white)) artSegmentZoom = zoom;
        }
        artSegmentShowRegions = GUI.Toggle(new Rect(870, y - 32, 400, 28), artSegmentShowRegions, "Show detected regions", ArtToggleStyle());
        float listTop = y;
        artSegmentSourceScroll = GUI.BeginScrollView(new Rect(30, listTop, 455, 275), artSegmentSourceScroll,
            new Rect(0, 0, 430, Mathf.Max(265, sources.Count * 43)));
        int first = Mathf.Max(0, Mathf.FloorToInt(artSegmentSourceScroll.y / 43) - 1);
        int last = Mathf.Min(sources.Count, first + 8);
        for (int i = first; i < last; i++) {
            var source = sources[i];
            if (Button(new Rect(0, i * 43, 425, 39), $"{source.display_name}  |  {source.source_id}",
                source.asset_id == artSelectedSourceId ? yellow : Color.white)) SelectSegmentationSource(source.asset_id);
        }
        GUI.EndScrollView();
        Text(new Rect(30, listTop + 316, 1250, 30), "Detect first, then drag on the source to refine a mouth or cutout. Zoom and scroll for detail.", small);
        DrawSegmentationPreview(new Rect(500, listTop, 780, 312));
        y = listTop + 354;
        FieldRow("Color tolerance (0-100)", ref artSegmentTolerance, y); y += 38;
        FieldRow("Minimum region area (px)", ref artSegmentMinArea, y); y += 38;
        FieldRow("Optional grid columns", ref artSegmentCols, y); y += 38;
        FieldRow("Optional grid rows", ref artSegmentRows, y); y += 44;
        int tolerance = 0, minArea = 0;
        bool valid = int.TryParse(artSegmentTolerance, out tolerance) && tolerance >= 0 && tolerance <= 100
            && int.TryParse(artSegmentMinArea, out minArea) && minArea >= 0;
        bool hasCols = int.TryParse(artSegmentCols, out var columns);
        bool hasRows = int.TryParse(artSegmentRows, out var rows);
        bool gridValid = (string.IsNullOrWhiteSpace(artSegmentCols) && string.IsNullOrWhiteSpace(artSegmentRows))
            || (hasCols && hasRows && columns > 0 && rows > 0);
        bool was = GUI.enabled;
        GUI.enabled = was && valid && gridValid && !string.IsNullOrEmpty(artSelectedSourceId) && !artBusy;
        if (Button(new Rect(280, y, 360, 42), "DETECT REGIONS", yellow)) DetectArtRegions(tolerance, minArea,
            string.IsNullOrWhiteSpace(artSegmentCols) ? (ArtGridDto)null : new ArtGridDto { columns = columns, rows = rows });
        GUI.enabled = was; y += 52;
        if (!valid || !gridValid) Text(new Rect(280, y, 900, 32), "Enter tolerance 0-100, minimum area 0+, and both grid dimensions or leave both blank.", small);
        y += 38;
        if (artSegmentation != null && artSegmentation.asset_id == artSelectedSourceId) {
            Text(new Rect(30, y, 1250, 35), $"Detected {artSegmentation.candidates?.Length ?? 0} candidates  |  {artSegmentation.image_width} × {artSegmentation.image_height}  |  {artSegmentation.mode}", label); y += 40;
            if (artSegmentation.warnings != null && artSegmentation.warnings.Length > 0) {
                Text(new Rect(30, y, 1250, 42), string.Join("  •  ", artSegmentation.warnings), small); y += 48;
            }
            var candidates = SegmentCandidates();
            artSegmentResultScroll = GUI.BeginScrollView(new Rect(30, y, 850, 210), artSegmentResultScroll,
                new Rect(0, 0, 825, Mathf.Max(200, candidates.Length * 48)));
            for (int i = 0; i < candidates.Length; i++) {
                var candidate = candidates[i];
                int[] pixels = candidate.pixel ?? Array.Empty<int>();
                string pixelText = pixels.Length >= 4 ? $"{pixels[0]},{pixels[1]}  {pixels[2]}×{pixels[3]}" : "pixel bounds unavailable";
                string caption = $"{i + 1}. {candidate.label}  |  {pixelText}  |  area {candidate.area}{(candidate.boundary_touch ? "  | edge" : "")}";
                if (Button(new Rect(0, i * 48, 820, 43), caption,
                    candidate.candidate_id == artSegmentSelectedCandidateId ? yellow : Color.white)) artSegmentSelectedCandidateId = candidate.candidate_id;
            }
            GUI.EndScrollView();
            var selected = Array.Find(candidates, c => c.candidate_id == artSegmentSelectedCandidateId);
            if (Button(new Rect(920, y + 8, 330, 42), "PREPARE SELECTED CUTOUT", yellow) && selected != null) PrepareSegmentCandidate(selected);
            if (Button(new Rect(920, y + 58, 330, 42), "PREPARE MOUTH SPRITE", Color.white) && selected != null) PrepareMouthSprite(selected);
            y += 224;
        }
        return y + 50;
    }

    void SelectSegmentationSource(string sourceId) {
        if (artSelectedSourceId == sourceId) return;
        artSelectedSourceId = sourceId;
        artSegmentation = null;
        artSegmentManual = null; artSegmentDragging = false; artSegmentPreviewScroll = Vector2.zero;
        artSegmentSelectedCandidateId = "";
    }

    void DetectArtRegions(int tolerance, int minArea, ArtGridDto grid) {
        artSegmentation = null;
        artSegmentManual = null; artSegmentDragging = false;
        artSegmentSelectedCandidateId = "";
        var request = new ArtSegmentRequestDto {
            asset_id = artSelectedSourceId, tolerance = tolerance, min_area = minArea,
            padding = 8, max_regions = 48, grid = grid
        };
        StartCoroutine(ArtMutation(artApi.Segment(request, result => {
            if (result == null || result.asset_id != artSelectedSourceId) return;
            artSegmentation = result;
            artImportMessage = $"Segmentation found {result.candidates?.Length ?? 0} regions from the selected source.";
        })));
    }

    void DrawSegmentationPreview(Rect frame) {
        DrawCheckerboard(frame);
        var texture = EnsureArtTexture(artSelectedSourceId);
        if (texture == null) { Text(frame, string.IsNullOrEmpty(artSelectedSourceId) ? "Choose a registered source" : "Loading source artwork…", small); return; }
        Rect fitted = ArtFit(new Rect(0, 0, frame.width - 18, frame.height - 18), texture);
        float contentW = Mathf.Max(frame.width - 18, fitted.width * artSegmentZoom);
        float contentH = Mathf.Max(frame.height - 18, fitted.height * artSegmentZoom);
        artSegmentPreviewScroll = GUI.BeginScrollView(frame, artSegmentPreviewScroll, new Rect(0, 0, contentW, contentH));
        fitted = new Rect((contentW - fitted.width * artSegmentZoom) * .5f, (contentH - fitted.height * artSegmentZoom) * .5f, fitted.width * artSegmentZoom, fitted.height * artSegmentZoom);
        GUI.DrawTexture(fitted, texture, ScaleMode.StretchToFill, true);
        if (artSegmentation == null || artSegmentation.asset_id != artSelectedSourceId) { GUI.EndScrollView(); return; }
        var regions = SegmentCandidates();
        for (int i = 0; i < regions.Length; i++) {
            var region = regions[i];
            if (!artSegmentShowRegions && region.candidate_id != artSegmentSelectedCandidateId) continue;
            if (region.crop == null || region.crop.Length < 4) continue;
            Rect box = new Rect(fitted.x + region.crop[0] * fitted.width, fitted.y + region.crop[1] * fitted.height,
                region.crop[2] * fitted.width, region.crop[3] * fitted.height);
            Color c = region.candidate_id == artSegmentSelectedCandidateId ? yellow : new Color(.25f, .95f, .72f);
            DrawArtOutline(box, c, 2);
            Rect badge = new Rect(box.x, box.y, 38, 30);
            RectColor(badge, c); Text(badge, (i + 1).ToString(), new GUIStyle(label) { alignment = TextAnchor.MiddleCenter, normal = { textColor = ink } });
        }
        var evt = Event.current;
        if (GUI.enabled && evt.type == EventType.MouseDown && evt.button == 0 && fitted.Contains(evt.mousePosition)) {
            artSegmentDragStart = new Vector2(Mathf.Clamp01((evt.mousePosition.x - fitted.x) / fitted.width), Mathf.Clamp01((evt.mousePosition.y - fitted.y) / fitted.height));
            artSegmentDragging = true; evt.Use();
        } else if (artSegmentDragging && GUI.enabled && evt.type == EventType.MouseDrag) {
            float px = Mathf.Clamp01((evt.mousePosition.x - fitted.x) / fitted.width), py = Mathf.Clamp01((evt.mousePosition.y - fitted.y) / fitted.height);
            float left = Mathf.Min(artSegmentDragStart.x, px), top = Mathf.Min(artSegmentDragStart.y, py);
            float w = Mathf.Abs(px - artSegmentDragStart.x), h = Mathf.Abs(py - artSegmentDragStart.y);
            artSegmentManual = new ArtSegmentCandidateDto { candidate_id = "manual", label = "Refined crop", crop = new[] { left, top, w, h },
                pixel = new[] { Mathf.FloorToInt(left * texture.width), Mathf.FloorToInt(top * texture.height), Mathf.CeilToInt((left + w) * texture.width), Mathf.CeilToInt((top + h) * texture.height) } };
            artSegmentSelectedCandidateId = "manual"; evt.Use();
        } else if (artSegmentDragging && (evt.type == EventType.MouseUp || evt.rawType == EventType.MouseUp)) { artSegmentDragging = false; evt.Use(); }
        GUI.EndScrollView();
    }
    ArtSegmentCandidateDto[] SegmentCandidates() {
        var candidates = new List<ArtSegmentCandidateDto>(artSegmentation?.candidates ?? Array.Empty<ArtSegmentCandidateDto>());
        if (artSegmentManual != null) candidates.Insert(0, artSegmentManual);
        return candidates.ToArray();
    }

    void DrawArtOutline(Rect rect, Color color, float width) {
        RectColor(new Rect(rect.x, rect.y, rect.width, width), color);
        RectColor(new Rect(rect.x, rect.yMax - width, rect.width, width), color);
        RectColor(new Rect(rect.x, rect.y, width, rect.height), color);
        RectColor(new Rect(rect.xMax - width, rect.y, width, rect.height), color);
    }

    void PrepareSegmentCandidate(ArtSegmentCandidateDto candidate) {
        if (candidate == null || candidate.crop == null || candidate.crop.Length < 4) return;
        artCropX = candidate.crop[0].ToString("0.######", System.Globalization.CultureInfo.InvariantCulture);
        artCropY = candidate.crop[1].ToString("0.######", System.Globalization.CultureInfo.InvariantCulture);
        artCropW = candidate.crop[2].ToString("0.######", System.Globalization.CultureInfo.InvariantCulture);
        artCropH = candidate.crop[3].ToString("0.######", System.Globalization.CultureInfo.InvariantCulture);
        artMaskEnabled = artSegmentation.background != null && artSegmentation.background.Length == 3;
        if (artSegmentation.background != null && artSegmentation.background.Length >= 3) {
            artMaskR = artSegmentation.background[0].ToString();
            artMaskG = artSegmentation.background[1].ToString();
            artMaskB = artSegmentation.background[2].ToString();
        }
        artMaskTolerance = artSegmentTolerance;
        var source = Array.Find(ArtAssets, a => a.asset_id == artSelectedSourceId);
        artDeriveKind = source != null && (source.source_package == "Bestiary_Characters.zip" || source.source_package == "user-upload")
            ? "character" : "environment";
        artTab = 0;
        artPageScroll = Vector2.zero;
        DeriveSelectedSource();
    }

    void PrepareMouthSprite(ArtSegmentCandidateDto candidate) {
        if (candidate == null || candidate.crop == null || candidate.crop.Length < 4) return;
        ArtMaskDto mask = null;
        if (artSegmentation.background != null && artSegmentation.background.Length == 3) {
            if (artSegmentation.background == null || artSegmentation.background.Length < 3
                || !int.TryParse(artSegmentTolerance, out var tolerance) || tolerance < 0 || tolerance > 100) {
                ReportArtError("The detected background color or tolerance is unavailable for this mouth crop."); return;
            }
            mask = new ArtMaskDto { color = new[] { artSegmentation.background[0], artSegmentation.background[1], artSegmentation.background[2] }, tolerance = tolerance, feather = 0 };
        }
        var crop = new List<float> { candidate.crop[0], candidate.crop[1], candidate.crop[2], candidate.crop[3] };
        artImportMessage = "Preparing supplied mouth artwork as an item derivative...";
        StartCoroutine(ArtMutation(artApi.Derive(artSelectedSourceId, crop, mask, "item", derivative => {
            if (derivative == null) return;
            artImportMessage = "Source mouth sprite prepared. Select it on the Facial Rig page.";
            StartCoroutine(RefreshArtCatalog());
            artTab = 5;
            artPageScroll = Vector2.zero;
        })));
    }

    float DrawArtFacialRig() {
        Text(new Rect(30, 0, 1250, 38), "FACIAL RIG  /  REVIEWED 2D REGIONS", title);
        Text(new Rect(30, 42, 1250, 45), "Mark visible mouth and eye pixels, then assign supplied mouth art to timed speech shapes. Use the quiet preview to inspect each shape.", small);
        float y = 95;
        FieldRow("Find character or derivative ID", ref artRigFilter, y); y += 43;
        var candidates = new List<ArtDerivativeDto>();
        foreach (var derivative in ArtDerivatives) {
            if (derivative.kind != "character") continue;
            if (string.IsNullOrEmpty(artRigFilter) || ArtContains(derivative.display_name, artRigFilter)
                || ArtContains(derivative.canonical_id, artRigFilter) || ArtContains(derivative.source_id, artRigFilter)
                || ArtContains(derivative.derivative_id, artRigFilter)) candidates.Add(derivative);
        }
        artRigDerivativeScroll = GUI.BeginScrollView(new Rect(30, y, 455, 205), artRigDerivativeScroll,
            new Rect(0, 0, 430, Mathf.Max(195, candidates.Count * 46)));
        int first = Mathf.Max(0, Mathf.FloorToInt(artRigDerivativeScroll.y / 46) - 1);
        int last = Mathf.Min(candidates.Count, first + 6);
        for (int i = first; i < last; i++) {
            var derivative = candidates[i];
            string caller = Array.Exists(ArtCallers, c => c.artifact_id == derivative.derivative_id) ? "  | prepared caller" : "";
            if (Button(new Rect(0, i * 46, 425, 42), $"{derivative.display_name}  |  {ArtShort(derivative.derivative_id)}{caller}",
                derivative.derivative_id == artSelectedDerivativeId ? yellow : Color.white)) SelectRigDerivative(derivative.derivative_id);
        }
        GUI.EndScrollView();
        var chosen = Array.Find(ArtDerivatives, d => d.derivative_id == artSelectedDerivativeId && d.kind == "character");
        if (chosen == null) {
            Text(new Rect(510, y + 35, 700, 70), "Choose a reviewed character derivative to start placing facial regions.", label);
            return y + 270;
        }
        if (artRigEditingDerivativeId != chosen.derivative_id) {
            artRigEditingDerivativeId = chosen.derivative_id;
            LoadRigIntoEditor(chosen.derivative_id); artRigReviewed = false;
        }
        Texture2D sourceTexture = EnsureArtTexture(chosen.derivative_id);
        Rect originalFrame = new Rect(510, y, 350, 230);
        Rect motionFrame = new Rect(900, y, 350, 230);
        DrawCheckerboard(originalFrame);
        if (sourceTexture != null) {
            artRigImageRect = ArtFit(originalFrame, sourceTexture);
            GUI.DrawTexture(artRigImageRect, sourceTexture, ScaleMode.StretchToFill, true);
            DrawRigAnchors(artRigImageRect);
            HandleRigDrag(artRigImageRect);
        } else Text(originalFrame, "Loading body derivative…", small);
        DrawCheckerboard(motionFrame);
        var draft = BuildRigDraft(chosen.derivative_id);
        if (sourceTexture != null) DrawRiggedArt(ArtFit(motionFrame, sourceTexture), sourceTexture, draft,
            artRigTestMotion ? artRigTestLevel : 0f, artRigTestMotion && artRigBlink ? FaceBlink(Time.unscaledTime) : 0f,
            artRigTestMotion && draft.viseme_frames != null && draft.viseme_frames.Length > 0 ? artRigSelectedViseme : null, artRigSelectedEmotion);
        Text(new Rect(510, y + 232, 350, 28), "Visible source pixels / drag to place", small);
        Text(new Rect(900, y + 232, 350, 28), "Quiet preview / " + artRigSelectedViseme + " / " + artRigSelectedEmotion, small);
        artRigTestMotion = GUI.Toggle(new Rect(510, y + 266, 360, 32), artRigTestMotion, "Test silent mouth motion", ArtToggleStyle());
        artRigTestLevel = GUI.HorizontalSlider(new Rect(900, y + 275, 245, 24), artRigTestLevel, 0f, 1f);
        Text(new Rect(1155, y + 266, 125, 30), $"{artRigTestLevel:0.00}", small);
        string[] previewVisemes = { "AI", "E", "O", "MBP", "FV", "L", "TH", "REST" };
        for (int i = 0; i < previewVisemes.Length; i++) {
            if (Button(new Rect(510 + i * 94, y + 310, 87, 30), previewVisemes[i],
                artRigSelectedViseme == previewVisemes[i] ? yellow : Color.white)) artRigSelectedViseme = previewVisemes[i];
        }
        string[] eyeEmotions = { "idle", "listen", "anger", "sadness", "surprise", "laugh", "fear", "smug", "confusion", "boredom", "disgust" };
        for (int i = 0; i < eyeEmotions.Length; i++) {
            if (Button(new Rect(510 + (i % 6) * 124, y + 348 + (i / 6) * 34, 117, 30), eyeEmotions[i],
                artRigSelectedEmotion == eyeEmotions[i] ? yellow : Color.white)) artRigSelectedEmotion = eyeEmotions[i];
        }
        y += 426;
        Text(new Rect(30, y, 450, 32), "ANCHOR TO VISIBLE FEATURES", label); y += 38;
        string[] anchors = { "mouth", "left_eye", "right_eye" };
        string[] anchorLabels = { "MOUTH / JAW", "LEFT EYE", "RIGHT EYE" };
        for (int i = 0; i < anchors.Length; i++) {
            if (Button(new Rect(30 + i * 235, y, 220, 40), anchorLabels[i], artRigAnchor == anchors[i] ? yellow : Color.white)) artRigAnchor = anchors[i];
        }
        if (artRigAnchor != "mouth" && Button(new Rect(750, y, 190, 40), "CLEAR SELECTED REGION", Color.white)) { SetRigRect(artRigAnchor, null); artRigReviewed = false; }
        y += 52;
        DrawRigRectFields("Mouth x / y / w / h", artRigMouth, ref y, "mouth");
        DrawRigRectFields("Left eye x / y / w / h (optional)", artRigLeftEye, ref y, "left_eye");
        DrawRigRectFields("Right eye x / y / w / h (optional)", artRigRightEye, ref y, "right_eye");
        Text(new Rect(30, y, 1240, 30), "OPTIONAL SOURCE MOUTH SPRITE", label); y += 34;
        Text(new Rect(30, y, 1220, 34), "Choose supplied mouth artwork cut from the same source sheet. It appears when the audio envelope crosses its threshold.", small); y += 38;
        var mouthSprites = Array.FindAll(ArtDerivatives, d => d.kind == "item" && d.source_asset_id == chosen.source_asset_id);
        if (Button(new Rect(30, y, 400, 38), string.IsNullOrEmpty(artRigMouthSpriteId) ? "NO MOUTH SPRITE" : "CLEAR MOUTH SPRITE", Color.white)) {
            artRigMouthSpriteId = ""; artRigReviewed = false;
        }
        y += 43;
        foreach (var sprite in mouthSprites) {
            if (Button(new Rect(30, y, 610, 36), $"{ArtShort(sprite.derivative_id)}  |  {sprite.width} x {sprite.height}{(sprite.derivative_id == artRigMouthSpriteId ? "  | selected" : "")}",
                sprite.derivative_id == artRigMouthSpriteId ? yellow : Color.white)) {
                artRigMouthSpriteId = sprite.derivative_id; artRigReviewed = false;
            }
            y += 40;
        }
        if (mouthSprites.Length == 0) { Text(new Rect(30, y, 800, 30), "No source mouth sprites prepared for this body sheet yet. Use Segmentation → PREPARE MOUTH SPRITE.", small); y += 34; }
        Text(new Rect(30, y, 1240, 30), "PHONEME MOUTH SHAPES  /  REVIEWED SOURCE ART", label); y += 34;
        Text(new Rect(30, y, 1240, 28), "Assign transparent source mouths to timed families. Unassigned speech shapes use envelope motion; REST stays quiet.", small); y += 32;
        string[] visemes = { "AI", "E", "O", "MBP", "FV", "L", "TH", "REST" };
        for (int i = 0; i < visemes.Length; i++) {
            string viseme = visemes[i];
            if (Button(new Rect(30 + i * 150, y, 142, 36), viseme, artRigSelectedViseme == viseme ? yellow : Color.white))
                artRigSelectedViseme = viseme;
        }
        y += 42;
        var assignedViseme = artRigVisemeFrames.TryGetValue(artRigSelectedViseme, out var assigned) ? assigned : null;
        var assignedSprite = assignedViseme == null ? null : Array.Find(ArtDerivatives,
            d => d.derivative_id == assignedViseme.artifact_id && d.kind == "item" && d.source_asset_id == chosen.source_asset_id);
        Text(new Rect(30, y, 1240, 30), assignedSprite == null
            ? $"{artRigSelectedViseme}: no source mouth assigned"
            : $"{artRigSelectedViseme}: {ArtShort(assignedSprite.derivative_id)}  |  {assignedSprite.width} x {assignedSprite.height}", small);
        y += 32;
        var visemeSprites = Array.FindAll(ArtDerivatives, d => d.kind == "item" && d.source_asset_id == chosen.source_asset_id
            && d.has_alpha && d.transparent_pixel_count > 0 && !string.IsNullOrEmpty(d.sha256));
        if (Button(new Rect(30, y, 240, 34), "CLEAR " + artRigSelectedViseme, Color.white)) {
            if (artRigVisemeFrames.Remove(artRigSelectedViseme)) artRigReviewed = false;
        }
        int perRow = 3;
        for (int i = 0; i < visemeSprites.Length; i++) {
            var sprite = visemeSprites[i];
            int column = i % perRow, row = i / perRow;
            bool isAssigned = assignedViseme != null && assignedViseme.artifact_id == sprite.derivative_id;
            float spriteX = 285 + column * 335, spriteY = y + row * 62;
            var thumbnail = new Rect(spriteX, spriteY, 70, 54);
            DrawCheckerboard(thumbnail);
            var mouthTexture = EnsureArtTexture(sprite.derivative_id);
            if (mouthTexture != null) GUI.DrawTexture(ArtFit(thumbnail, mouthTexture), mouthTexture, ScaleMode.StretchToFill, true);
            if (Button(new Rect(spriteX + 76, spriteY + 7, 249, 40),
                $"{ArtShort(sprite.derivative_id)}  |  {sprite.width} x {sprite.height}{(isAssigned ? "  | assigned" : "")}",
                isAssigned ? yellow : Color.white)) {
                artRigVisemeFrames[artRigSelectedViseme] = new ArtVisemeFrameDto {
                    viseme = artRigSelectedViseme, artifact_id = sprite.derivative_id, sha256 = sprite.sha256
                };
                artRigReviewed = false;
            }
        }
        y += Mathf.Max(38, ((visemeSprites.Length + perRow - 1) / perRow) * 62);
        if (visemeSprites.Length == 0) {
            Text(new Rect(30, y, 1240, 28), "No transparent same-source item sprites available. Prepare a mouth crop in Segmentation.", small);
            y += 32;
        }
        Text(new Rect(30, y, 1240, 28), $"Timed shapes: {artRigVisemeFrames.Count}/8 assigned. Quiet preview: {artRigSelectedViseme}. Missing speech shapes use envelope motion.", small);
        y += 34;
        string oldGain = artRigGain;
        FieldRow("Jaw gain (0-2)", ref artRigGain, y); if (oldGain != artRigGain) artRigReviewed = false; y += 40;
        bool oldBlink = artRigBlink;
        artRigBlink = GUI.Toggle(new Rect(280, y, 400, 32), artRigBlink, "Enable simple eye blink", ArtToggleStyle());
        if (oldBlink != artRigBlink) artRigReviewed = false;
        y += 42;
        Text(new Rect(30, y, 1250, 42), "The jaw and blink use reviewed 2D source pixels. Phoneme timing selects only assigned source sprites; no anatomy is generated.", small); y += 48;
        artRigReviewed = GUI.Toggle(new Rect(280, y, 950, 34), artRigReviewed,
            "I checked these anchors against the supplied body and approve this 2D facial rig.", ArtToggleStyle());
        y += 44;
        float gain = 0;
        bool inputsValid = ValidRigFields(artRigMouth, required: true) && ValidRigFields(artRigLeftEye, false)
            && ValidRigFields(artRigRightEye, false) && ArtNumber(artRigGain, out gain) && gain >= 0 && gain <= 2;
        bool was = GUI.enabled;
        GUI.enabled = was && artRigReviewed && inputsValid && !artBusy;
        if (Button(new Rect(280, y, 360, 44), "SAVE REVIEWED RIG", yellow)) SaveSelectedRig(chosen.derivative_id, gain);
        GUI.enabled = was;
        if (!inputsValid) Text(new Rect(660, y + 4, 600, 34), "Regions must be contained, finite, at least 2 px, and jaw gain 0-2.", small);
        var existing = Array.Find(artCatalog?.rigs ?? Array.Empty<ArtRigDto>(), rig => rig.derivative_id == chosen.derivative_id);
        if (existing != null) Text(new Rect(30, y + 54, 1240, 32), $"Saved rig {ArtShort(existing.rig_id)}  |  {existing.lip_sync_mode}  |  reviewed {existing.reviewed}", small);
        return y + 105;
    }

    void SelectRigDerivative(string derivativeId) {
        if (artSelectedDerivativeId == derivativeId && artRigEditingDerivativeId == derivativeId) return;
        artSelectedDerivativeId = derivativeId;
        artRigReviewed = false;
        artRigAnchor = "mouth";
        artRigTestLevel = 0;
        LoadRigIntoEditor(derivativeId);
        artRigEditingDerivativeId = derivativeId;
    }

    void LoadRigIntoEditor(string derivativeId) {
        var rig = Array.Find(artCatalog?.rigs ?? Array.Empty<ArtRigDto>(), r => r.derivative_id == derivativeId);
        if (rig == null) {
            artRigMouth = new[] { "", "", "", "" };
            artRigLeftEye = new[] { "", "", "", "" };
            artRigRightEye = new[] { "", "", "", "" };
            artRigGain = "0.35"; artRigBlink = true; artRigMouthSpriteId = "";
            artRigVisemeFrames = new Dictionary<string, ArtVisemeFrameDto>();
            artRigSelectedViseme = "AI";
            return;
        }
        artRigMouth = RigRectText(rig.mouth);
        artRigLeftEye = RigRectText(rig.left_eye);
        artRigRightEye = RigRectText(rig.right_eye);
        artRigGain = rig.jaw_gain.ToString("0.###", System.Globalization.CultureInfo.InvariantCulture);
        artRigBlink = rig.blink;
        artRigMouthSpriteId = rig.mouth_frames != null && rig.mouth_frames.Length > 0 ? rig.mouth_frames[0].artifact_id : "";
        artRigVisemeFrames = new Dictionary<string, ArtVisemeFrameDto>();
        if (rig.viseme_frames != null) foreach (var frame in rig.viseme_frames) {
            if (frame != null && !string.IsNullOrEmpty(frame.viseme) && !string.IsNullOrEmpty(frame.artifact_id))
                artRigVisemeFrames[frame.viseme] = new ArtVisemeFrameDto {
                    viseme = frame.viseme, artifact_id = frame.artifact_id, sha256 = frame.sha256
                };
        }
        artRigSelectedViseme = "AI";
    }

    static string[] RigRectText(float[] rect) {
        if (rect == null || rect.Length < 4) return new[] { "", "", "", "" };
        var values = new string[4];
        for (int i = 0; i < 4; i++) values[i] = rect[i].ToString("0.######", System.Globalization.CultureInfo.InvariantCulture);
        return values;
    }

    void DrawRigRectFields(string labelText, string[] values, ref float y, string region) {
        Text(new Rect(30, y, 340, 30), labelText, small);
        string[] parts = { "x", "y", "width", "height" };
        for (int i = 0; i < 4; i++) {
            float x = 380 + i * 210;
            Text(new Rect(x, y, 55, 28), parts[i], small);
            string prior = values[i];
            values[i] = GUI.TextField(new Rect(x + 48, y, 145, 30), values[i] ?? "", field);
            if (prior != values[i]) artRigReviewed = false;
        }
        if (region != "mouth" && Button(new Rect(1240, y, 55, 30), "CLR", Color.white)) { SetRigRect(region, null); artRigReviewed = false; }
        y += 38;
    }

    bool ValidRigFields(string[] fields, bool required) {
        bool empty = true;
        foreach (var value in fields) if (!string.IsNullOrWhiteSpace(value)) empty = false;
        if (empty) return !required;
        if (fields.Length != 4) return false;
        var numbers = new float[4];
        for (int i = 0; i < 4; i++) if (!ArtNumber(fields[i], out numbers[i])) return false;
        var derivative = Array.Find(ArtDerivatives, d => d.derivative_id == artSelectedDerivativeId);
        return derivative != null && numbers[0] >= 0 && numbers[1] >= 0 && numbers[2] > 0 && numbers[3] > 0
            && numbers[0] + numbers[2] <= 1 && numbers[1] + numbers[3] <= 1
            && numbers[2] * derivative.width >= 2 && numbers[3] * derivative.height >= 2;
    }

    float[] ParseRigRect(string[] fields) {
        if (!ValidRigFields(fields, false) || string.IsNullOrWhiteSpace(fields[0]) && string.IsNullOrWhiteSpace(fields[1])
            && string.IsNullOrWhiteSpace(fields[2]) && string.IsNullOrWhiteSpace(fields[3])) return null;
        var rect = new float[4];
        for (int i = 0; i < 4; i++) ArtNumber(fields[i], out rect[i]);
        return rect;
    }

    ArtRigDto BuildRigDraft(string derivativeId) {
        var saved = Array.Find(artCatalog?.rigs ?? Array.Empty<ArtRigDto>(), r => r.derivative_id == derivativeId);
        return new ArtRigDto {
            rig_id = saved?.rig_id ?? "draft", derivative_id = derivativeId,
            source_asset_id = saved?.source_asset_id,
            mouth = ParseRigRect(artRigMouth), left_eye = ParseRigRect(artRigLeftEye), right_eye = ParseRigRect(artRigRightEye),
            mouth_frames = MouthFrameFor(derivativeId),
            viseme_frames = VisemeFramesFor(derivativeId),
            eye_frames = saved?.eye_frames,
            mouth_library_id = saved?.mouth_library_id,
            jaw_gain = ArtNumber(artRigGain, out var gain) ? gain : .35f,
            blink = artRigBlink, reviewed = artRigReviewed,
            lip_sync_mode = artRigVisemeFrames.Count > 0 ? "phoneme" : "audio_envelope",
            limitations = artRigVisemeFrames.Count > 0
                ? "Model-timed phoneme mapping uses reviewed 2D source sprites only; no generated anatomy."
                : "2D source-pixel deformation only; does not generate phonemes or visemes."
        };
    }

    ArtVisemeFrameDto[] VisemeFramesFor(string derivativeId) {
        var body = Array.Find(ArtDerivatives, d => d.derivative_id == derivativeId);
        if (body == null || artRigVisemeFrames.Count == 0) return Array.Empty<ArtVisemeFrameDto>();
        string[] order = { "AI", "E", "O", "MBP", "FV", "L", "TH", "REST" };
        var frames = new List<ArtVisemeFrameDto>();
        foreach (string viseme in order) {
            if (!artRigVisemeFrames.TryGetValue(viseme, out var frame) || frame == null) continue;
            frames.Add(new ArtVisemeFrameDto { viseme = viseme, artifact_id = frame.artifact_id, sha256 = frame.sha256 });
        }
        return frames.ToArray();
    }

    ArtRigFrameDto[] MouthFrameFor(string derivativeId) {
        if (string.IsNullOrEmpty(artRigMouthSpriteId)) return Array.Empty<ArtRigFrameDto>();
        var body = Array.Find(ArtDerivatives, d => d.derivative_id == derivativeId);
        var sprite = Array.Find(ArtDerivatives, d => d.derivative_id == artRigMouthSpriteId && d.kind == "item");
        if (body == null || sprite == null || sprite.source_asset_id != body.source_asset_id || string.IsNullOrEmpty(sprite.sha256)) return Array.Empty<ArtRigFrameDto>();
        return new[] { new ArtRigFrameDto { artifact_id = sprite.derivative_id, sha256 = sprite.sha256, threshold = .12f } };
    }

    void DrawRigAnchors(Rect image) {
        DrawRigAnchor(image, artRigMouth, yellow);
        DrawRigAnchor(image, artRigLeftEye, new Color(.3f, .9f, 1f));
        DrawRigAnchor(image, artRigRightEye, new Color(1f, .45f, .75f));
    }

    void DrawRigAnchor(Rect image, string[] fields, Color color) {
        if (!ValidRigFields(fields, false) || string.IsNullOrWhiteSpace(fields[0])) return;
        var rect = new float[4];
        for (int i = 0; i < 4; i++) if (!ArtNumber(fields[i], out rect[i])) return;
        DrawArtOutline(new Rect(image.x + rect[0] * image.width, image.y + rect[1] * image.height,
            rect[2] * image.width, rect[3] * image.height), color, 2);
    }

    void HandleRigDrag(Rect image) {
        var evt = Event.current;
        if (evt == null || !GUI.enabled) return;
        if (evt.type == EventType.MouseDown && evt.button == 0 && image.Contains(evt.mousePosition)) {
            artRigDragging = true;
            artRigDragStart = new Vector2(Mathf.Clamp01((evt.mousePosition.x - image.x) / image.width), Mathf.Clamp01((evt.mousePosition.y - image.y) / image.height));
            if (artRigAnchor == "mouth") artRigMouth = StartRigRect(evt.mousePosition, image);
            else if (artRigAnchor == "left_eye") artRigLeftEye = StartRigRect(evt.mousePosition, image);
            else artRigRightEye = StartRigRect(evt.mousePosition, image);
            artRigReviewed = false;
            evt.Use();
        } else if (artRigDragging && evt.type == EventType.MouseDrag) {
            Vector2 point = new Vector2(Mathf.Clamp01((evt.mousePosition.x - image.x) / image.width),
                Mathf.Clamp01((evt.mousePosition.y - image.y) / image.height));
            float left = Mathf.Min(artRigDragStart.x, point.x), top = Mathf.Min(artRigDragStart.y, point.y);
            float width = Mathf.Max(.002f, Mathf.Abs(point.x - artRigDragStart.x)), height = Mathf.Max(.002f, Mathf.Abs(point.y - artRigDragStart.y));
            SetRigRect(artRigAnchor, new[] { left, top, Mathf.Min(width, 1 - left), Mathf.Min(height, 1 - top) });
            artRigReviewed = false;
            evt.Use();
        } else if (artRigDragging && (evt.type == EventType.MouseUp || evt.rawType == EventType.MouseUp)) {
            artRigDragging = false;
            evt.Use();
        }
    }

    static string[] StartRigRect(Vector2 point, Rect image) {
        float x = Mathf.Clamp01((point.x - image.x) / image.width), y = Mathf.Clamp01((point.y - image.y) / image.height);
        return new[] { x.ToString("0.######", System.Globalization.CultureInfo.InvariantCulture), y.ToString("0.######", System.Globalization.CultureInfo.InvariantCulture), "0.002", "0.002" };
    }

    float[] CurrentRigRect() {
        var fields = artRigAnchor == "mouth" ? artRigMouth : artRigAnchor == "left_eye" ? artRigLeftEye : artRigRightEye;
        var rect = new float[4];
        if (!ValidRigFields(fields, false) || !ArtNumber(fields[0], out rect[0]) || !ArtNumber(fields[1], out rect[1])) return new[] { .5f, .5f, .002f, .002f };
        for (int i = 2; i < 4; i++) if (!ArtNumber(fields[i], out rect[i])) rect[i] = .002f;
        return rect;
    }

    void SetRigRect(string region, float[] rect) {
        string[] values = rect == null ? new[] { "", "", "", "" } : RigRectText(rect);
        if (region == "mouth") artRigMouth = values;
        else if (region == "left_eye") artRigLeftEye = values;
        else artRigRightEye = values;
    }

    void SaveSelectedRig(string derivativeId, float gain) {
        var saved = Array.Find(artCatalog?.rigs ?? Array.Empty<ArtRigDto>(), r => r.derivative_id == derivativeId);
        var request = new ArtRigRequestDto {
            derivative_id = derivativeId, mouth = ParseRigRect(artRigMouth),
            left_eye = ParseRigRect(artRigLeftEye), right_eye = ParseRigRect(artRigRightEye),
            mouth_frames = MouthFrameFor(derivativeId),
            viseme_frames = VisemeFramesFor(derivativeId),
            eye_frames = saved?.eye_frames ?? Array.Empty<ArtEyeFrameDto>(),
            mouth_library_id = saved?.mouth_library_id ?? "",
            jaw_gain = gain, blink = artRigBlink, reviewed = true
        };
        StartCoroutine(ArtMutation(artApi.SaveRig(request, rig => {
            if (rig == null) return;
            artRigReviewed = true;
            artImportMessage = rig.lip_sync_mode == "phoneme"
                ? "Reviewed facial rig saved. Program follows timed source mouths when speech timing is available."
                : "Reviewed facial rig saved. Program follows the audio envelope.";
            StartCoroutine(RefreshArtCatalog()); StartCoroutine(RefreshArtRuntime());
        })));
    }
}
