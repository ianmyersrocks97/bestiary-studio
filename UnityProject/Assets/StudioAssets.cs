using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using UnityEngine;
using UnityEngine.Networking;
using Debug = UnityEngine.Debug;

[Serializable] public class ArtStatusDto { public string asset_dir; public int png_count; public int scene_count; public string import_status; public string error; public bool source_mode; }
[Serializable] public class ArtAssetDto { public string asset_id; public string canonical_id; public string display_name; public string source_id; public string source_package; public string source_filename; public string section; public int width; public int height; public string identity_status; public bool has_alpha; public List<int> opaque_bbox; }
[Serializable] public class ArtSceneDto { public string scene_id; public string canonical_id; public string display_name; public string source_id; public bool complete; public string location_matches; }
[Serializable] public class ArtDerivativeDto { public string derivative_id; public string source_asset_id; public string source_package; public string source_filename; public string canonical_id; public string display_name; public string source_id; public string derivative_path; public string sha256; public int width; public int height; public bool has_alpha; public int transparent_pixel_count; public List<int> opaque_bbox; public CropData crop; public List<int> trim; public List<string> processing_steps; public string kind; public bool needs_review; public bool boundary_touch; public bool rig_approved; public string limitations; }
[Serializable] public class CropData { public List<float> normalized; public List<int> pixel; }
[Serializable] public class ArtCatalogDto { public ArtAssetDto[] assets; public ArtSceneDto[] scenes; public ArtDerivativeDto[] derivatives; public ArtRigDto[] rigs; public string rig_error; }
[Serializable] public class ArtRuntimeCharacterDto { public string character_id; public string name; public string canonical_id; public string source_id; public string artifact_id; public string body_url; public string source_package; public string source_filename; public string limitations; public string location_suggestions; public ArtRigDto rig; }
[Serializable] public class ArtRuntimeLayerDto { public string section; public string artifact_id; public string url; public float x; public float y; public float w; public float h; public float travel; public string treatment; }
[Serializable] public class ArtForegroundDto { public string object_id; public string artifact_id; public int native_width; public int native_height; public float world_width; public float world_height; public float scale; public float[] ground_anchor; public float x; public float depth; public float parallax; public string occlusion; public bool intentional_crop; public float[] crop; }
[Serializable] public class ArtRuntimeSceneDto { public string scene_id; public string name; public string canonical_id; public string source_id; public string environment; public ArtRuntimeLayerDto[] layers; public ArtForegroundDto[] foreground; }
[Serializable] public class ArtRuntimeDto { public bool source_mode; public ArtRuntimeCharacterDto[] characters; public ArtRuntimeSceneDto scene; }
[Serializable] public class ArtImportJobDto { public string job_id; }
[Serializable] public class ArtImportStatusDto { public string status; public int progress; public string message; public string error; public int asset_count; public int scene_count; }
[Serializable] public class ArtConfigureDto { public string asset_dir; }
[Serializable] public class ArtCustomDto { public string path; public string display_name; }
[Serializable] public class ArtImportRequestDto { public string characters_path, locations_path, interiors_path; }
[Serializable] public class ArtMaskDto { public string mode = "edge_connected"; public int[] color; public int tolerance; public int feather; }
[Serializable] public class ArtMaskNoneDto { public string mode = "none"; }
[Serializable] public class ArtDeriveDto { public string asset_id; public List<float> crop; public ArtMaskDto mask; public string kind; }
[Serializable] public class ArtDeriveNoneDto { public string asset_id; public List<float> crop; public ArtMaskNoneDto mask = new ArtMaskNoneDto(); public string kind; }
[Serializable] public class ArtAddCallerDto { public string derivative_id; public string persona; public bool reviewed; }
[Serializable] public class ArtActivateSceneDto { public string scene_id; public ArtOverrideDto[] overrides; }
[Serializable] public class ArtOverrideDto { public string section; public string artifact_id; public float x; public float y; public float w; public float h; public float travel; }
[Serializable] public class ArtSourceModeDto { public bool enabled; }
[Serializable] public class ArtCallerResultDto { public string character_id; public string name; public string canonical_id; public string source_id; public string artifact_id; public string body_url; public string source_package; public string source_filename; }
[Serializable] public class ArtFileInfoDto { public string asset_dir; public int png_count; public int scene_count; public string import_status; public string error; public bool source_mode; }

public partial class ArtApi {
    Studio studio;
    string baseUrl;
    string token;
    int generation;

    public ArtApi(Studio studio, string baseUrl, string token, int generation) {
        this.studio = studio;
        this.baseUrl = baseUrl;
        this.token = token;
        this.generation = generation;
    }

    public IEnumerator GetStatus(Action<ArtStatusDto> onDone) {
        yield return Request<ArtStatusDto>("/v1/art/status", null, onDone);
    }

    public IEnumerator GetCatalog(Action<ArtCatalogDto> onDone) {
        yield return Request<ArtCatalogDto>("/v1/art/catalog", null, onDone);
    }

    public IEnumerator GetRuntime(Action<ArtRuntimeDto> onDone) {
        yield return Request<ArtRuntimeDto>("/v1/art/runtime", null, onDone);
    }

    public IEnumerator Configure(string assetDir, Action<ArtStatusDto> onDone) {
        var body = JsonUtility.ToJson(new ArtConfigureDto { asset_dir = assetDir });
        yield return Request<ArtStatusDto>("/v1/art/configure", body, onDone);
    }

    public IEnumerator Import(string charactersPath, string locationsPath, string interiorsPath, Action<ArtImportJobDto> onDone) {
        var body = JsonUtility.ToJson(new ArtImportRequestDto { characters_path = charactersPath, locations_path = locationsPath, interiors_path = interiorsPath });
        yield return Request<ArtImportJobDto>("/v1/art/import", body, onDone);
    }

    public IEnumerator GetImportStatus(Action<ArtImportStatusDto> onDone) {
        yield return Request<ArtImportStatusDto>("/v1/art/import/status", null, onDone);
    }

    public IEnumerator AddCustom(string path, string displayName, Action<ArtAssetDto> onDone) {
        var body = JsonUtility.ToJson(new ArtCustomDto { path = path, display_name = displayName });
        yield return Request<ArtAssetDto>("/v1/art/custom", body, onDone);
    }

    public IEnumerator Derive(string assetId, List<float> crop, ArtMaskDto mask, string kind, Action<ArtDerivativeDto> onDone) {
        var body = mask == null
            ? JsonUtility.ToJson(new ArtDeriveNoneDto { asset_id = assetId, crop = crop, kind = kind })
            : JsonUtility.ToJson(new ArtDeriveDto { asset_id = assetId, crop = crop, mask = mask, kind = kind });
        yield return Request<ArtDerivativeDto>("/v1/art/derive", body, onDone);
    }

    public IEnumerator AddCaller(string derivativeId, string persona, bool reviewed, Action<ArtCallerResultDto> onDone) {
        var body = JsonUtility.ToJson(new ArtAddCallerDto { derivative_id = derivativeId, persona = persona, reviewed = reviewed });
        yield return Request<ArtCallerResultDto>("/v1/art/add-caller", body, onDone);
    }

    public IEnumerator ActivateScene(string sceneId, ArtOverrideDto[] overrides, Action<ArtRuntimeSceneDto> onDone) {
        var body = JsonUtility.ToJson(new ArtActivateSceneDto { scene_id = sceneId, overrides = overrides });
        yield return Request<ArtRuntimeSceneDto>("/v1/art/activate-scene", body, onDone);
    }

    public IEnumerator SetSourceMode(bool enabled, Action<ArtRuntimeDto> onDone) {
        var body = JsonUtility.ToJson(new ArtSourceModeDto { enabled = enabled });
        yield return Request<ArtRuntimeDto>("/v1/art/source-mode", body, onDone);
    }

    public IEnumerator FetchTexture(string artifactId, Action<Texture2D> onDone, int requestGen) {
        string url = baseUrl + "/v1/art/file/" + UnityWebRequest.EscapeURL(artifactId);
        using (var req = new UnityWebRequest(url, "GET")) {
            var download = new ArtPngDownload();
            req.downloadHandler = download;
            req.SetRequestHeader("Authorization", "Bearer " + token);
            req.timeout = 30;
            yield return req.SendWebRequest();
            if (requestGen != generation || !studio.ArtConnectionIsCurrent(generation)) yield break;
            if (req.result == UnityWebRequest.Result.Success) {
                var bytes = download.Bytes;
                Texture2D tex = null;
                try {
                    if (bytes.Length < 24 || bytes[0] != 137 || bytes[1] != 80 || bytes[2] != 78 || bytes[3] != 71)
                        throw new InvalidDataException("Worker did not return a PNG.");
                    long w = ArtPngDownload.BigEndian(bytes, 16), h = ArtPngDownload.BigEndian(bytes, 20);
                    if (w < 1 || h < 1 || w * h > 40L * 1024 * 1024)
                        throw new InvalidDataException("PNG exceeds the pixel limit.");
                    tex = new Texture2D(2, 2, TextureFormat.RGBA32, false);
                    if (!ImageConversion.LoadImage(tex, bytes, true)) throw new InvalidDataException("PNG could not be decoded.");
                } catch (Exception e) {
                    if (tex != null) UnityEngine.Object.Destroy(tex);
                    studio.ReportArtError(e.Message);
                    onDone?.Invoke(null);
                    yield break;
                }
                tex.filterMode = FilterMode.Bilinear;
                tex.wrapMode = TextureWrapMode.Clamp;
                onDone?.Invoke(tex);
            } else {
                studio.ReportArtError($"Artwork could not load ({req.responseCode}). Select it again to retry.");
                onDone?.Invoke(null);
            }
        }
    }

    IEnumerator Request<T>(string path, string body, Action<T> onDone) where T : class {
        using (var req = new UnityWebRequest(baseUrl + path, body == null ? "GET" : "POST")) {
            req.downloadHandler = new DownloadHandlerBuffer();
            if (body != null) {
                req.uploadHandler = new UploadHandlerRaw(Encoding.UTF8.GetBytes(body));
                req.SetRequestHeader("Content-Type", "application/json");
            }
            req.SetRequestHeader("Authorization", "Bearer " + token);
            req.timeout = body == null ? 5 : 60;
            yield return req.SendWebRequest();
            if (!studio.ArtConnectionIsCurrent(generation)) yield break;
            if (req.result == UnityWebRequest.Result.Success) {
                T dto = null;
                try {
                    dto = JsonUtility.FromJson<T>(req.downloadHandler.text);
                } catch (Exception e) {
                    studio.ReportArtError("Artwork response could not be read: " + e.Message);
                }
                onDone?.Invoke(dto);
            } else {
                string detail = req.downloadHandler.text;
                try { detail = JsonUtility.FromJson<ArtErrorDto>(detail)?.message ?? detail; } catch { }
                studio.ReportArtError($"Artwork request failed ({req.responseCode}): {detail}");
                onDone?.Invoke(null);
            }
        }
    }
}

[Serializable] public class ArtErrorDto { public string message; }

// Abort before buffering more than the server's 16 MiB file limit.
public sealed class ArtPngDownload : DownloadHandlerScript {
    const int Limit = 16 * 1024 * 1024;
    readonly MemoryStream buffer = new MemoryStream();
    bool tooLarge;
    public ArtPngDownload() : base(new byte[32768]) { }
    public byte[] Bytes => buffer.ToArray();
    protected override void ReceiveContentLengthHeader(ulong length) { tooLarge = length > Limit; }
    protected override bool ReceiveData(byte[] data, int length) {
        if (tooLarge || buffer.Length + length > Limit) return false;
        if (data != null && length > 0) buffer.Write(data, 0, length);
        return true;
    }
    public static uint BigEndian(byte[] bytes, int offset) {
        return (uint)bytes[offset] << 24 | (uint)bytes[offset + 1] << 16 | (uint)bytes[offset + 2] << 8 | bytes[offset + 3];
    }
}

public class ArtTextureCache {
    readonly Dictionary<string, Texture2D> cache = new Dictionary<string, Texture2D>();
    readonly LinkedList<string> recency = new LinkedList<string>();
    long bytes;

    public Texture2D Get(string artifactId) {
        if (string.IsNullOrEmpty(artifactId)) return null;
        cache.TryGetValue(artifactId, out var tex);
        if (tex != null) { recency.Remove(artifactId); recency.AddLast(artifactId); }
        return tex;
    }

    public void Put(string artifactId, Texture2D tex) {
        if (tex == null) return;
        Remove(artifactId);
        long size = (long)tex.width * tex.height * 4;
        while (recency.Count > 0 && (cache.Count >= 50 || bytes + size > 192L * 1024 * 1024)) Remove(recency.First.Value);
        cache[artifactId] = tex;
        recency.AddLast(artifactId);
        bytes += size;
    }

    public void Clear() {
        foreach (var tex in cache.Values) {
            if (tex != null) UnityEngine.Object.Destroy(tex);
        }
        cache.Clear();
        recency.Clear();
        bytes = 0;
    }

    public void Remove(string artifactId) {
        if (cache.TryGetValue(artifactId, out var tex) && tex != null) {
            bytes -= (long)tex.width * tex.height * 4;
            UnityEngine.Object.Destroy(tex);
            cache.Remove(artifactId);
            recency.Remove(artifactId);
        }
    }
}

public class OpenFileDialog {
    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    struct OPENFILENAME {
        public int lStructSize;
        public IntPtr hwndOwner;
        public IntPtr hInstance;
        public string lpstrFilter;
        public string lpstrCustomFilter;
        public int nMaxCustFilter;
        public int nFilterIndex;
        public StringBuilder lpstrFile;
        public int nMaxFile;
        public string lpstrFileTitle;
        public int nMaxFileTitle;
        public string lpstrInitialDir;
        public string lpstrTitle;
        public int Flags;
        public short nFileOffset;
        public short nFileExtension;
        public string lpstrDefExt;
        public IntPtr lCustData;
        public IntPtr lpfnHook;
        public string lpTemplateName;
        public IntPtr pvReserved;
        public int dwReserved;
    }

    [DllImport("comdlg32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern bool GetOpenFileNameW(ref OPENFILENAME ofn);

    const int OFN_FILEMUSTEXIST = 0x1000;
    const int OFN_PATHMUSTEXIST = 0x0800;
    const int OFN_NOCHANGEDIR = 0x0008;

    public static string Show(string title, string filter, string defaultExt) {
        var ofn = new OPENFILENAME();
        ofn.lStructSize = System.Runtime.InteropServices.Marshal.SizeOf(typeof(OPENFILENAME));
        ofn.hwndOwner = IntPtr.Zero;
        ofn.lpstrFilter = filter.Replace("|", "\0") + "\0\0";
        ofn.nFilterIndex = 1;
        ofn.lpstrFile = new StringBuilder(260);
        ofn.nMaxFile = 260;
        ofn.lpstrTitle = title;
        ofn.Flags = OFN_FILEMUSTEXIST | OFN_PATHMUSTEXIST | OFN_NOCHANGEDIR;
        ofn.lpstrDefExt = defaultExt;
        if (GetOpenFileNameW(ref ofn)) {
            return ofn.lpstrFile.ToString();
        }
        return null;
    }

    public static string ShowFolder(string title, string initialDir) {
        var ofn = new OPENFILENAME();
        ofn.lStructSize = System.Runtime.InteropServices.Marshal.SizeOf(typeof(OPENFILENAME));
        ofn.hwndOwner = IntPtr.Zero;
        ofn.lpstrFilter = "";
        ofn.nFilterIndex = 1;
        ofn.lpstrFile = new StringBuilder(260);
        ofn.nMaxFile = 260;
        ofn.lpstrTitle = title;
        ofn.lpstrInitialDir = initialDir;
        ofn.Flags = OFN_FILEMUSTEXIST | OFN_PATHMUSTEXIST | OFN_NOCHANGEDIR | 0x00000020;
        ofn.lpstrDefExt = "";
        if (GetOpenFileNameW(ref ofn)) {
            return System.IO.Path.GetDirectoryName(ofn.lpstrFile.ToString());
        }
        return null;
    }
}

