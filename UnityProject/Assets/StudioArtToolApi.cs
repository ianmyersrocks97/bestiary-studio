using System;
using System.Collections;
using UnityEngine;

[Serializable] public class ArtGridDto { public int columns, rows; }
[Serializable] public class ArtSegmentRequestDto {
    public string asset_id;
    public int tolerance = 35, min_area = 120, padding = 8, max_regions = 48;
    public ArtGridDto grid;
}
[Serializable] public class ArtSegmentAutoDto {
    public string asset_id;
    public int tolerance, min_area, padding, max_regions;
}
[Serializable] public class ArtSegmentCandidateDto {
    public string candidate_id, label;
    public float[] crop;
    public int[] pixel;
    public int area;
    public bool boundary_touch;
}
[Serializable] public class ArtSegmentationDto {
    public string asset_id, source_sha256, mode;
    public int image_width, image_height;
    public int[] background;
    public ArtSegmentCandidateDto[] candidates;
    public string[] warnings;
}
[Serializable] public class ArtRigDto {
    public string rig_id, derivative_id, derivative_sha256, source_asset_id, source_sha256, lip_sync_mode, limitations, mouth_library_id;
    public float[] mouth, left_eye, right_eye;
    public float jaw_gain = .35f;
    public bool blink, reviewed;
    public ArtRigFrameDto[] mouth_frames;
    public ArtVisemeFrameDto[] viseme_frames;
    public ArtEyeFrameDto[] eye_frames;
}
[Serializable] public class ArtRigFrameDto { public string artifact_id, sha256; public float threshold; }
[Serializable] public class ArtVisemeFrameDto { public string viseme, artifact_id, sha256; }
[Serializable] public class ArtEyeFrameDto { public string emotion, side, artifact_id, sha256; }
[Serializable] public class ArtRigRequestDto {
    public string derivative_id, mouth_library_id;
    public float[] mouth, left_eye, right_eye;
    public float jaw_gain = .35f;
    public bool blink = true, reviewed;
    public ArtRigFrameDto[] mouth_frames;
    public ArtVisemeFrameDto[] viseme_frames;
    public ArtEyeFrameDto[] eye_frames;
}
public partial class ArtApi {
    public IEnumerator Segment(ArtSegmentRequestDto body, Action<ArtSegmentationDto> onDone) {
        string json = body.grid != null ? JsonUtility.ToJson(body) : JsonUtility.ToJson(new ArtSegmentAutoDto {
            asset_id = body.asset_id, tolerance = body.tolerance, min_area = body.min_area, padding = body.padding, max_regions = body.max_regions
        });
        yield return Request<ArtSegmentationDto>("/v1/art/segment", json, onDone);
    }
    public IEnumerator SaveRig(ArtRigRequestDto body, Action<ArtRigDto> onDone) {
        // JsonUtility serializes absent arrays as []; the worker uses null for optional eyes.
        string json = JsonUtility.ToJson(body);
        if (body.left_eye == null || body.left_eye.Length == 0) json = json.Replace("\"left_eye\":[]", "\"left_eye\":null");
        if (body.right_eye == null || body.right_eye.Length == 0) json = json.Replace("\"right_eye\":[]", "\"right_eye\":null");
        yield return Request<ArtRigDto>("/v1/art/rig", json, onDone);
    }
}
