using System;
using System.Collections.Generic;
using System.IO;
using UnityEngine;

[Serializable] public class SelfiePreset { public string kind; public SelfieCalibration calibration; }
[Serializable] public class SelfieCharacterPreset { public string canonical_id, source_id, kind, full_face_artifact_id, full_face_provenance; public float[] full_face_rect; }
[Serializable] public class SelfieForegroundPreset { public string artifact_id; public float left_uv_height=1, right_uv_height=1, left_uv_width=.24f, right_uv_width=.24f; }
[Serializable] public class SelfieCatalog {
    public SelfieCalibration defaults;
    public SelfiePreset[] profiles;
    public SelfieCharacterPreset[] characters;
    public SelfieForegroundPreset[] foreground;
}

public partial class Studio {
    readonly Dictionary<string, SelfieCalibration> cameraCalibrations = new Dictionary<string, SelfieCalibration>();
    SelfieCatalog cameraCatalog;
    float cameraReloadAt;
    string cameraEditId = "", cameraNotice = "";
    SelfieCalibration cameraEdit;

    string CameraPath(string id) {
        return Guid.TryParse(id, out var parsed) ? Path.Combine(DataDir(), "camera", parsed.ToString("N") + ".json") : null;
    }
    SelfieCalibration CopyCamera(SelfieCalibration c) => JsonUtility.FromJson<SelfieCalibration>(JsonUtility.ToJson(c ?? new SelfieCalibration()));
    SelfieCalibration CameraCalibration(string id) {
        if (Time.unscaledTime >= cameraReloadAt) { cameraReloadAt = Time.unscaledTime + 1; cameraCalibrations.Clear(); }
        id = id ?? "";
        if (cameraCalibrations.TryGetValue(id, out var cached)) return cached;
        if (cameraCatalog == null) {
            cameraCatalog = new SelfieCatalog();
            string path = Path.GetFullPath(Path.Combine(Application.dataPath, "..", "packages", "selfie-camera.json"));
            try { if (File.Exists(path)) cameraCatalog = JsonUtility.FromJson<SelfieCatalog>(File.ReadAllText(path)) ?? cameraCatalog; }
            catch (Exception e) { Debug.LogWarning("Bestiary camera package: " + e.Message); }
        }
        var c = CopyCamera(cameraCatalog.defaults);
        var caller = Array.Find(ArtCallers, item => item.character_id == id);
        var preset = Array.Find(cameraCatalog.characters ?? Array.Empty<SelfieCharacterPreset>(), item =>
            !String.IsNullOrEmpty(item.canonical_id) && item.canonical_id == caller?.canonical_id ||
            !String.IsNullOrEmpty(item.source_id) && item.source_id == caller?.source_id);
        var profile = Array.Find(cameraCatalog.profiles ?? Array.Empty<SelfiePreset>(), item => item.kind == preset?.kind);
        if (profile?.calibration != null) c = CopyCamera(profile.calibration);
        // Reviewed source anchors, rather than a guessed face, establish the crop.
        var rig = caller?.rig;
        if (rig != null && rig.reviewed && rig.mouth != null && rig.mouth.Length == 4) {
            float x = rig.mouth[0], y = rig.mouth[1], xmax = x + rig.mouth[2], ymax = y + rig.mouth[3];
            foreach (var eye in new[] { rig.left_eye, rig.right_eye }) if (eye != null && eye.Length == 4 && eye[2] > 0 && eye[3] > 0) {
                x = Mathf.Min(x, eye[0]); y = Mathf.Min(y, eye[1]); xmax = Mathf.Max(xmax, eye[0] + eye[2]); ymax = Mathf.Max(ymax, eye[1] + eye[3]);
            }
            c.face_anchor = new[] { (x + xmax) * .5f, (y + ymax) * .5f };
            c.face_safe_rect = new[] { Mathf.Max(0, x - .025f), Mathf.Max(0, y - .025f), xmax - x + .05f, ymax - y + .05f };
        }
        string saved = CameraPath(id);
        try { if (saved != null && File.Exists(saved) && new FileInfo(saved).Length <= 16384) c = JsonUtility.FromJson<SelfieCalibration>(File.ReadAllText(saved)) ?? c; }
        catch (Exception e) { Debug.LogWarning("Bestiary saved camera: " + e.Message); }
        // Crop is tied to the exact reviewed artifact, never just its display name.
        var fullFace = Array.Find(cameraCatalog.characters ?? Array.Empty<SelfieCharacterPreset>(), item => item.full_face_artifact_id == caller?.artifact_id && item.full_face_rect != null && item.full_face_rect.Length == 4);
        c.full_face_rect = fullFace?.full_face_rect;
        c.Clamp(); cameraCalibrations[id] = c; return c;
    }

    void CameraSlider(string caption, ref float value, float y, float min, float max) {
        Text(new Rect(30, y, 250, 26), caption, small);
        value = GUI.HorizontalSlider(new Rect(285, y + 8, 390, 22), value, min, max);
        Text(new Rect(690, y, 110, 28), value.ToString("0.###"), small);
    }
    void DrawCameraEditor() {
        if (cameraEdit == null || cameraEditId != selected) { cameraEditId = selected; cameraEdit = CopyCamera(CameraCalibration(selected)); cameraNotice = ""; }
        var c = cameraEdit;
        Text(new Rect(30, 0, 1200, 38), "CAMERA & WORLD  /  " + DisplayName(selected), title);
        Text(new Rect(30, 43, 1200, 40), "Source coordinates start at the top left. Keep eyes and mouth inside the safe crop. Front-view art permits modest phone angles.", small);
        if (Button(new Rect(30, 95, 220, 40), "STANDING SELFIE", c.camera_mode == "selfie" && c.movement_mode == "standing" ? yellow : Color.white)) { c.camera_mode = "selfie"; c.movement_mode = "standing"; }
        if (Button(new Rect(265, 95, 220, 40), "PACING SELFIE", c.camera_mode == "selfie" && c.movement_mode == "pacing" ? yellow : Color.white)) { c.camera_mode = "selfie"; c.movement_mode = "pacing"; }
        if (Button(new Rect(500, 95, 220, 40), "FIXED CAMERA", c.camera_mode == "fixed" ? yellow : Color.white)) c.camera_mode = "fixed";
        float y = 155;
        CameraSlider("Face anchor X", ref c.face_anchor[0], y, .02f, .98f); y += 37;
        CameraSlider("Face anchor Y", ref c.face_anchor[1], y, .02f, .98f); y += 37;
        string[] edges = { "Safe face left", "Safe face top", "Safe face width", "Safe face height" };
        for (int i = 0; i < 4; i++) { CameraSlider(edges[i], ref c.face_safe_rect[i], y, i < 2 ? 0 : .02f, 1); y += 37; }
        CameraSlider("Arm distance (safe minimum applies)", ref c.normal_distance, y, 2, 15); y += 37;
        CameraSlider("Vertical field of view", ref c.fov, y, 25, 65); y += 37;
        CameraSlider("Allowed horizontal angle", ref c.max_yaw, y, 0, 12); y += 37;
        CameraSlider("Allowed vertical angle", ref c.max_pitch, y, 0, 10); y += 37;
        CameraSlider("Listening high / low angle", ref c.listening_pitch_degrees, y, 0, 35); y += 37;
        CameraSlider("Hand roll (degrees)", ref c.roll_degrees, y, 0, 3); y += 37;
        CameraSlider("Near-face deformation", ref c.deformation, y, 0, .06f); y += 37;
        CameraSlider("Route half length", ref c.route_half_length, y, 0, 3); y += 37;
        CameraSlider("Pacing speed", ref c.route_speed, y, 0, 1); y += 37;
        CameraSlider("Horizontal overscan", ref c.overscan_x, y, 1.3f, 4); y += 37;
        CameraSlider("Vertical overscan", ref c.overscan_y, y, 1.3f, 4); y += 37;
        CameraSlider("Background size (wide view)", ref c.background_scale, y, .4f, 1.25f); y += 37;
        CameraSlider("Close-view scenery blur", ref c.depth_blur, y, 0, 16); y += 45;
        string[] kinds = { "humanoid", "beak", "monitor", "nonhuman" };
        for (int i = 0; i < kinds.Length; i++) if (Button(new Rect(30 + i * 180, y, 168, 36), kinds[i].ToUpperInvariant(), c.deformation_kind == kinds[i] ? yellow : Color.white)) {
            c.deformation_kind = kinds[i]; c.deformation = kinds[i] == "monitor" ? .008f : kinds[i] == "beak" ? .012f : .025f;
        }
        y += 52; c.Clamp();
        if (Button(new Rect(30, y, 285, 42), "SAVE CAMERA & WORLD", yellow)) {
            string path = CameraPath(selected);
            try { if (path == null) throw new InvalidOperationException("Select a caller first."); Directory.CreateDirectory(Path.GetDirectoryName(path)); string temp = path + ".tmp"; File.WriteAllText(temp, JsonUtility.ToJson(c, true)); File.Copy(temp, path, true); File.Delete(temp); cameraCalibrations.Clear(); cameraNotice = "Saved. Program reloads this calibration within one second."; }
            catch (Exception e) { cameraNotice = "Camera save: " + e.Message; }
        }
        if (Button(new Rect(335, y, 285, 42), "RESET TO SOURCE ANCHORS", Color.white)) {
            try { string path = CameraPath(selected); if (path != null && File.Exists(path)) File.Delete(path); cameraCalibrations.Clear(); cameraEdit = CopyCamera(CameraCalibration(selected)); cameraNotice = "Restored source anchors and package defaults."; }
            catch (Exception e) { cameraNotice = e.Message; }
        }
        Text(new Rect(30, y + 55, 1240, 55), cameraNotice, label);
        Text(new Rect(840, 150, 420, 90), "ON AIR CAMERA: " + (selfiePose.state ?? "idle") + "\nFace size " + selfiePose.framing.ToString("0.00") + "x  /  route " + selfieWorld.RoutePosition.ToString("0.00"), small);
        DrawSelfieStage(new Rect(840, 250, 340, 604), program ? publicState : state, Active(program ? publicState : state));
    }
}
