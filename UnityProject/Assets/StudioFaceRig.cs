using System.Collections.Generic;
using UnityEngine;

public partial class Studio {
    Material faceRigMaterial;
    readonly Dictionary<Texture2D, RenderTexture> faceRigSurfaces = new Dictionary<Texture2D, RenderTexture>();

    static Rect ArtFit(Rect frame, Texture texture) {
        if (texture == null) return frame;
        float scale = Mathf.Min(frame.width / texture.width, frame.height / texture.height);
        float w = texture.width * scale, h = texture.height * scale;
        return new Rect(frame.x + (frame.width - w) * .5f, frame.y + (frame.height - h) * .5f, w, h);
    }
    static float FaceBlink(float time) {
        float cycle = Mathf.Repeat(time, 4.7f);
        return cycle < .18f ? Mathf.Sin(cycle / .18f * Mathf.PI) : 0;
    }
    void ClearFaceRigSurfaces() {
        foreach (var rt in faceRigSurfaces.Values) { rt.Release(); Destroy(rt); }
        faceRigSurfaces.Clear();
        if (faceRigMaterial != null) Destroy(faceRigMaterial);
        faceRigMaterial = null;
    }
    static Vector4 FaceRect(float[] value) {
        return value != null && value.Length == 4 ? new Vector4(value[0], value[1], value[2], value[3]) : Vector4.zero;
    }
    static Vector4 EyeEmotionPose(string emotion) {
        switch (emotion) {
            case "anger": return new Vector4(.74f, .74f, .25f, -.25f);
            case "sadness": return new Vector4(.72f, .72f, -.28f, .28f);
            case "boredom": return new Vector4(.45f, .45f, 0, 0);
            case "confusion": return new Vector4(1.05f, .58f, -.12f, 0);
            case "fear": return new Vector4(1.18f, 1.18f, -.08f, .08f);
            case "surprise": return new Vector4(1.3f, 1.3f, 0, 0);
            case "laugh": return new Vector4(.22f, .22f, -.08f, .08f);
            case "disgust": return new Vector4(.55f, .78f, .12f, -.12f);
            case "smug": return new Vector4(.62f, .72f, 0, 0);
            default: return new Vector4(1, 1, 0, 0);
        }
    }
    Texture2D EyeSprite(ArtRigDto rig, string emotion, string side) {
        var frames = rig.eye_frames ?? System.Array.Empty<ArtEyeFrameDto>();
        var frame = System.Array.Find(frames, f => f != null && f.emotion == emotion && f.side == side);
        return frame != null ? EnsureArtTexture(frame.artifact_id) : null;
    }
    static Vector4 FaceAnchor(ArtRigDto rig) {
        float x = rig.mouth[0], y = rig.mouth[1], right = x + rig.mouth[2], bottom = y + rig.mouth[3];
        foreach (var eye in new[] { rig.left_eye, rig.right_eye }) {
            if (eye == null || eye.Length != 4) continue;
            x = Mathf.Min(x, eye[0]); y = Mathf.Min(y, eye[1]);
            right = Mathf.Max(right, eye[0] + eye[2]); bottom = Mathf.Max(bottom, eye[1] + eye[3]);
        }
        float w = Mathf.Max(.08f, right - x), h = Mathf.Max(.08f, bottom - y);
        return new Vector4(x + w * .5f, y + h * .5f, w * 1.5f, h * 1.65f);
    }
    void DrawRiggedArt(Rect target, Texture2D source, ArtRigDto rig, float level, float blink, string viseme = null, string emotion = "idle", float proximity = 0, float deformation = 0) {
        if (source == null) return;
        if (rig == null || rig.mouth == null || rig.mouth.Length != 4 || rig.mouth[2] <= 0 || rig.mouth[3] <= 0) {
            StageTexture(target, source); return;
        }
        if (faceRigMaterial == null) {
            var shader = Resources.Load<Shader>("SourceFaceRig");
            if (shader != null && shader.isSupported) faceRigMaterial = new Material(shader);
        }
        float jawLevel = viseme == "REST" || viseme == "MBP" ? 0 : level;
        Texture2D leftEyeSprite = EyeSprite(rig, emotion, "left"), rightEyeSprite = EyeSprite(rig, emotion, "right");
        string mouthArtifact = SourceMouthArtifact(rig, jawLevel, viseme);
        Texture2D mouthSprite = mouthArtifact != null ? EnsureArtTexture(mouthArtifact) : null;
        if (faceRigMaterial == null) { StageTexture(target, source); DrawSourceMouth(target, rig, jawLevel, viseme); return; }
        var key = source;
        if (!faceRigSurfaces.TryGetValue(key, out var surface)) {
            // Tool previews may browse many candidates. Bound GPU memory to four images.
            if (faceRigSurfaces.Count >= 4) {
                foreach (var old in faceRigSurfaces.Values) { old.Release(); Destroy(old); }
                faceRigSurfaces.Clear();
            }
            float scale = Mathf.Min(1, 2048f / Mathf.Max(source.width, source.height));
            surface = new RenderTexture(Mathf.Max(2, Mathf.RoundToInt(source.width * scale)), Mathf.Max(2, Mathf.RoundToInt(source.height * scale)), 0, RenderTextureFormat.ARGB32);
            surface.filterMode = FilterMode.Bilinear;
            surface.wrapMode = TextureWrapMode.Clamp;
            surface.Create(); faceRigSurfaces[key] = surface;
        }
        if (Event.current.type == EventType.Repaint) {
            faceRigMaterial.SetVector("_Mouth", FaceRect(rig.mouth));
            faceRigMaterial.SetVector("_LeftEye", FaceRect(rig.left_eye));
            faceRigMaterial.SetVector("_RightEye", FaceRect(rig.right_eye));
            var pose = EyeEmotionPose(emotion);
            // Authored expression sprites already contain the intended emotion.
            if (leftEyeSprite != null) { pose.x = 1; pose.z = 0; }
            if (rightEyeSprite != null) { pose.y = 1; pose.w = 0; }
            faceRigMaterial.SetVector("_EyePose", pose);
            faceRigMaterial.SetTexture("_LeftEyeSprite", leftEyeSprite != null ? leftEyeSprite : Texture2D.blackTexture);
            faceRigMaterial.SetTexture("_RightEyeSprite", rightEyeSprite != null ? rightEyeSprite : Texture2D.blackTexture);
            faceRigMaterial.SetVector("_EyeSprites", new Vector4(leftEyeSprite != null ? 1 : 0, rightEyeSprite != null ? 1 : 0, 0, 0));
            faceRigMaterial.SetVector("_FaceAnchor", FaceAnchor(rig));
            faceRigMaterial.SetFloat("_Proximity", Mathf.Clamp01(proximity));
            faceRigMaterial.SetFloat("_Deformation", Mathf.Clamp01(deformation));
            faceRigMaterial.SetTexture("_MouthSprite", mouthSprite != null ? mouthSprite : Texture2D.blackTexture);
            faceRigMaterial.SetFloat("_HasMouthSprite", mouthSprite != null ? 1 : 0);
            if (mouthSprite != null) {
                var placement = SourceMouthPlacement(new Rect(0, 0, 1, 1), mouthSprite, rig, jawLevel, source.width, source.height);
                faceRigMaterial.SetVector("_MouthSpriteRegion", new Vector4(placement.x, placement.y, placement.width, placement.height));
            }
            faceRigMaterial.SetFloat("_Level", Mathf.Clamp01(jawLevel));
            faceRigMaterial.SetFloat("_Blink", rig.blink ? Mathf.Clamp01(blink) : 0);
            faceRigMaterial.SetFloat("_Gain", Mathf.Clamp(rig.jaw_gain, 0, 2));
            var previous = RenderTexture.active;
            try { Graphics.Blit(source, surface, faceRigMaterial); }
            finally { RenderTexture.active = previous; }
        }
        StageTexture(target, surface);
    }
    string SourceMouthArtifact(ArtRigDto rig, float level, string viseme) {
        string artifact = null;
        if (viseme != null && rig.lip_sync_mode == "phoneme") {
            var mapped = System.Array.Find(rig.viseme_frames ?? System.Array.Empty<ArtVisemeFrameDto>(), f => f.viseme == viseme);
            if (mapped != null) artifact = mapped.artifact_id;
            else if (viseme == "REST") return null;
        }
        ArtRigFrameDto frame = null;
        foreach (var candidate in rig.mouth_frames ?? System.Array.Empty<ArtRigFrameDto>())
            if (level >= candidate.threshold && (frame == null || candidate.threshold > frame.threshold)) frame = candidate;
        if (artifact == null) artifact = frame?.artifact_id;
        return artifact;
    }
    static Rect SourceMouthPlacement(Rect target, Texture2D texture, ArtRigDto rig, float level, int bodyWidth = 0, int bodyHeight = 0) {
        var box = rig.mouth;
        var rect = new Rect(target.x + target.width * box[0], target.y + target.height * box[1], target.width * box[2], target.height * box[3]);
        if (bodyWidth > 0 && bodyHeight > 0) {
            // Fit in body-pixel space before converting to normalized shader coordinates.
            var pixelRect = new Rect(box[0] * bodyWidth, box[1] * bodyHeight, box[2] * bodyWidth, box[3] * bodyHeight);
            pixelRect = ArtFit(pixelRect, texture);
            rect = new Rect(pixelRect.x / bodyWidth, pixelRect.y / bodyHeight, pixelRect.width / bodyWidth, pixelRect.height / bodyHeight);
        } else rect = ArtFit(rect, texture);
        float height = rect.height * (1 + Mathf.Clamp01(level) * rig.jaw_gain * .7f);
        rect.y -= (height - rect.height) * .5f; rect.height = height;
        return rect;
    }
    void DrawSourceMouth(Rect target, ArtRigDto rig, float level, string viseme) {
        var artifact = SourceMouthArtifact(rig, level, viseme);
        if (artifact == null) return;
        var texture = EnsureArtTexture(artifact);
        if (texture == null) return;
        var rect = SourceMouthPlacement(target, texture, rig, level);
        StageTexture(rect, texture);
    }
}
