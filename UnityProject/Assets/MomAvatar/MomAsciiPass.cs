using System;
using System.IO;
using System.Security.Cryptography;
using UnityEngine;
using UnityEngine.Rendering;

public enum MomBackground { Black = 0, White = 1, MidGrey = 2, MomPurple = 3, PurpleGradient = 4, Checkerboard = 5, MovingFootage = 6 }
public enum MomMotif { General = 0, PixelClusters = 1, Binary = 2 }
public enum MomAlphaConvention { Premultiplied = 0, Straight = 1 }

/// <summary>
/// MOM ASCII pipeline driver (built-in render pipeline, D3D11). Drives a dedicated camera that culls ONLY layer 30 and
/// runs: subject MRT buffers -> cell analysis -> expand -> outline -> AvatarRGBA (+ PreviewComposite).
///
/// Buffer formats
///   ShadeBuffer  ARGBFloat linear  : r = linear shading scalar L (unpremultiplied), g = geometric coverage (1 inside, 0 outside), b = eye depth (m), a = 1
///   IdBuffer     ARGBHalf  linear  : r = regionId, g = headId, b/a = uv0 (point-sampled, never filtered or resolved; no MSAA)
///   CellBuffer   ARGBHalf  point   : 2 texels per cell (dominant / second (head,region) key): (key, glyph, inkTone, motifCode)
///   BodyBuffer   ARGB32            : full-res underfill + glyph + contours, premultiplied by coverage
///   AvatarRGBA   ARGB32            : PREMULTIPLIED final avatar (outline included). Never contains the background.
///   PreviewComposite ARGB32        : Cout = Cavatar + Cbg * (1 - A), alpha 1
/// </summary>
[DisallowMultipleComponent]
public sealed class MomAsciiPass : MonoBehaviour
{
    public const int AvatarLayer = 30;

    [Header("Output")]
    public int width = 1080;
    public int height = 1920;
    public int cellW = 8, cellH = 12;                     // native cell size (max 16x12 = 192 samples)
    public bool autoRender = false;                       // render every LateUpdate (otherwise call RenderNow())

    [Header("Framing")]
    public float fieldOfView = 24f;
    public float framePadding = 1.08f;

    [Header("Palette (sRGB tuning values)")]
    public Color contour = Hex("#100B1C");
    public Color deep = Hex("#27143B");
    public Color mainPurple = Hex("#7138AB");
    public Color light = Hex("#C493F2");
    public Color rim = Hex("#F3E6FF");

    [Header("Fixed art-directed tone mapping (no per-frame normalisation)")]
    public float toneLo = 0.03f;
    public float toneHi = 0.80f;
    public float inkGamma = 0.85f;
    public float structureWeight = 0.5f;

    [Header("Head -> motif assignment (index = headId: 0 bust, 1 left, 2 centre, 3 right). Configurable.")]
    public MomMotif[] headMotif = { MomMotif.General, MomMotif.PixelClusters, MomMotif.General, MomMotif.Binary };
    [Tooltip("Outward direction along uv0.x per headId (-1 = toward u=0, +1 = toward u=1, 0 = none).")]
    public float[] headOutward = { 0f, -1f, 0f, 1f };
    public float motifOnset = 0.15f, pixelGrid = 9f, binaryGrid = 22f, binaryOnset = 0.30f;

    [Header("Contours and outline (pixels at native resolution)")]
    public float protectedContourPx = 2.5f;               // glasses frame, bob/fringe, lip boundary, mouth corners
    public float headContourPx = 2.5f;                    // internal separation between overlapping heads/bust
    public float depthEdge = 0.004f;                      // metres
    public float outlineDarkPx = 5f;
    public float outlineLightPx = 2.5f;

    [Header("Preview")]
    public MomBackground background = MomBackground.MomPurple;
    public float backgroundTime = 0f;

    public RenderTexture ShadeBuffer { get; private set; }
    public RenderTexture IdBuffer { get; private set; }
    public RenderTexture CellBuffer { get; private set; }
    public RenderTexture BodyBuffer { get; private set; }
    /// <summary>Premultiplied RGBA avatar, no background. Straight/premult conversion happens only in MomOutputBridge / MomPngExporter.</summary>
    public RenderTexture AvatarRGBA { get; private set; }
    public RenderTexture PreviewComposite { get; private set; }
    public Camera SubjectCamera { get { return cam; } }
    public MomGlyphAtlasBuilder.Result Atlas { get { return atlas; } }

    static MomGlyphAtlasBuilder.Result atlas;
    Camera cam;
    Material asciiMat, compMat;
    RenderBuffer[] mrt = new RenderBuffer[2];
    Bounds frame; bool hasFrame; int bw, bh;

    static readonly int _SubjA = Shader.PropertyToID("_SubjA"), _SubjB = Shader.PropertyToID("_SubjB"), _CellTex = Shader.PropertyToID("_CellTex"),
        _BodyTex = Shader.PropertyToID("_BodyTex"), _GlyphDesc = Shader.PropertyToID("_GlyphDesc"), _GlyphAtlas = Shader.PropertyToID("_GlyphAtlas"),
        _BufSize = Shader.PropertyToID("_BufSize"), _OutSize = Shader.PropertyToID("_OutSize"), _Tone = Shader.PropertyToID("_Tone"),
        _GlyphInfo = Shader.PropertyToID("_GlyphInfo"), _AtlasInfo = Shader.PropertyToID("_AtlasInfo"), _HeadMotif = Shader.PropertyToID("_HeadMotif"),
        _HeadOut = Shader.PropertyToID("_HeadOut"), _MotifP = Shader.PropertyToID("_MotifP"), _Contour = Shader.PropertyToID("_Contour"),
        _OutlineP = Shader.PropertyToID("_OutlineP"), _Deep = Shader.PropertyToID("_Deep"), _Main = Shader.PropertyToID("_Main"),
        _Light = Shader.PropertyToID("_Light"), _Rim = Shader.PropertyToID("_Rim"), _Ink0 = Shader.PropertyToID("_Ink0"),
        _Avatar = Shader.PropertyToID("_Avatar"), _BgMode = Shader.PropertyToID("_BgMode"), _BgTime = Shader.PropertyToID("_BgTime"), _BgRes = Shader.PropertyToID("_BgRes");

    static Color Hex(string h) { Color c; ColorUtility.TryParseHtmlString(h, out c); return c; }

    /// <summary>Attach to a root whose renderers are on layer 30 (sets the layer recursively if needed). Frames the renderers' combined bounds.</summary>
    public static MomAsciiPass Attach(GameObject root, int w = 1080, int h = 1920)
    {
        SetLayer(root.transform, AvatarLayer);
        var go = new GameObject("MomAsciiPass");
        go.transform.SetParent(root.transform.parent, false);
        var p = go.AddComponent<MomAsciiPass>();
        p.width = w; p.height = h;
        p.FrameRenderers(root);
        return p;
    }
    static void SetLayer(Transform t, int l) { t.gameObject.layer = l; for (int i = 0; i < t.childCount; i++) SetLayer(t.GetChild(i), l); }

    public void FrameRenderers(GameObject root)
    {
        var rs = root.GetComponentsInChildren<Renderer>();
        if (rs.Length == 0) return;
        var b = rs[0].bounds; for (int i = 1; i < rs.Length; i++) b.Encapsulate(rs[i].bounds);
        FrameBounds(b);
    }
    public void FrameBounds(Bounds b) { frame = b; hasFrame = true; }

    void EnsureResources()
    {
        if (atlas == null) atlas = MomGlyphAtlasBuilder.Build();
        if (asciiMat == null) asciiMat = new Material(Shader.Find("Hidden/MomAvatar/Ascii")) { hideFlags = HideFlags.HideAndDontSave };
        if (compMat == null) compMat = new Material(Shader.Find("Hidden/MomAvatar/Composite")) { hideFlags = HideFlags.HideAndDontSave };
        if (cam == null)
        {
            var go = new GameObject("MomAsciiCamera") { hideFlags = HideFlags.HideAndDontSave };
            go.transform.SetParent(transform, false);
            cam = go.AddComponent<Camera>();
            cam.enabled = false; cam.cullingMask = 1 << AvatarLayer; cam.clearFlags = CameraClearFlags.SolidColor;
            cam.backgroundColor = new Color(0, 0, 0, 0); cam.allowMSAA = false; cam.allowHDR = false; cam.allowDynamicResolution = false;
            cam.renderingPath = RenderingPath.Forward; cam.useOcclusionCulling = false;
        }
        if (ShadeBuffer == null || ShadeBuffer.width != width || ShadeBuffer.height != height || bw != cellW || bh != cellH)
        {
            Release();
            ShadeBuffer = Make(width, height, 24, RenderTextureFormat.ARGBFloat, "MomShade");
            IdBuffer = Make(width, height, 0, RenderTextureFormat.ARGBHalf, "MomId");
            CellBuffer = Make(((width + cellW - 1) / cellW) * 2, (height + cellH - 1) / cellH, 0, RenderTextureFormat.ARGBHalf, "MomCell");
            BodyBuffer = Make(width, height, 0, RenderTextureFormat.ARGB32, "MomBody");
            AvatarRGBA = Make(width, height, 0, RenderTextureFormat.ARGB32, "MomAvatarRGBA");
            PreviewComposite = Make(width, height, 0, RenderTextureFormat.ARGB32, "MomPreview");
            bw = cellW; bh = cellH;
        }
    }
    static RenderTexture Make(int w, int h, int depth, RenderTextureFormat f, string name)
    {
        var rt = new RenderTexture(w, h, depth, f, RenderTextureReadWrite.Linear) { name = name, filterMode = FilterMode.Point, wrapMode = TextureWrapMode.Clamp, useMipMap = false, autoGenerateMips = false, antiAliasing = 1 };
        rt.Create(); return rt;
    }
    void Release()
    {
        foreach (var rt in new[] { ShadeBuffer, IdBuffer, CellBuffer, BodyBuffer, AvatarRGBA, PreviewComposite }) if (rt != null) { rt.Release(); DestroyImmediate(rt); }
    }
    void OnDestroy() { Release(); if (cam != null) DestroyImmediate(cam.gameObject); }

    void PlaceCamera()
    {
        if (!hasFrame) return;
        float aspect = width / (float)height;
        float tanV = Mathf.Tan(fieldOfView * 0.5f * Mathf.Deg2Rad);
        float dV = frame.extents.y * framePadding / tanV;
        float dH = frame.extents.x * framePadding / (tanV * aspect);
        float d = Mathf.Max(dV, dH) + frame.extents.z;
        cam.transform.position = new Vector3(frame.center.x, frame.center.y, frame.center.z - d);   // MOM faces -Z: camera on -Z looking +Z
        cam.transform.rotation = Quaternion.identity;
        cam.orthographic = false; cam.fieldOfView = fieldOfView; cam.aspect = aspect;
        cam.nearClipPlane = Mathf.Max(0.05f, d - frame.extents.z * 3f); cam.farClipPlane = d + frame.extents.z * 3f;
    }

    void LateUpdate() { if (autoRender) RenderNow(); }

    /// <summary>Renders the whole pipeline now. No CPU readback, no per-frame managed allocation.</summary>
    public void RenderNow()
    {
        EnsureResources();
        PlaceCamera();

        // pass 1: subject-only MRT buffers (background never enters). IDs live in their own non-resolved target.
        mrt[0] = ShadeBuffer.colorBuffer; mrt[1] = IdBuffer.colorBuffer;
        cam.SetTargetBuffers(mrt, ShadeBuffer.depthBuffer);
        Shader.EnableKeyword("MOM_BUFFERS");
        cam.Render();
        Shader.DisableKeyword("MOM_BUFFERS");

        var m = asciiMat;
        m.SetTexture(_SubjA, ShadeBuffer); m.SetTexture(_SubjB, IdBuffer);
        m.SetTexture(_GlyphDesc, atlas.desc); m.SetTexture(_GlyphAtlas, atlas.atlas);
        m.SetVector(_BufSize, new Vector4(width, height, cellW, cellH));
        m.SetVector(_Tone, new Vector4(toneLo, toneHi, inkGamma, structureWeight));
        m.SetVector(_GlyphInfo, new Vector4(atlas.ramp.Count, atlas.zeroIndex, atlas.oneIndex, atlas.blockIndex));
        m.SetVector(_AtlasInfo, new Vector4(MomGlyphAtlasBuilder.TileW, MomGlyphAtlasBuilder.TileH, MomGlyphAtlasBuilder.Pad, MomGlyphAtlasBuilder.Columns));
        m.SetVector(_HeadMotif, new Vector4(Motif(0), Motif(1), Motif(2), Motif(3)));
        m.SetVector(_HeadOut, new Vector4(Out(0), Out(1), Out(2), Out(3)));
        m.SetVector(_MotifP, new Vector4(motifOnset, pixelGrid, binaryGrid, binaryOnset));
        m.SetVector(_Contour, new Vector4(protectedContourPx, headContourPx, depthEdge, 0));
        m.SetVector(_OutlineP, new Vector4(outlineDarkPx, outlineLightPx, 0, 0));
        m.SetVector(_Deep, deep); m.SetVector(_Main, mainPurple); m.SetVector(_Light, light); m.SetVector(_Rim, rim); m.SetVector(_Ink0, contour);

        // pass 3: cell analysis
        m.SetVector(_OutSize, new Vector4(CellBuffer.width, CellBuffer.height, 0, 0));
        Graphics.Blit(Texture2D.blackTexture, CellBuffer, m, 0);
        m.SetTexture(_CellTex, CellBuffer);
        // expand + pass 4 protected contours
        m.SetVector(_OutSize, new Vector4(width, height, 0, 0));
        Graphics.Blit(Texture2D.blackTexture, BodyBuffer, m, 1);
        // pass 5 outline -> pass 6 premultiplied AvatarRGBA
        m.SetTexture(_BodyTex, BodyBuffer);
        Graphics.Blit(Texture2D.blackTexture, AvatarRGBA, m, 2);

        // preview: background affects ONLY this target
        compMat.SetTexture(_Avatar, AvatarRGBA);
        compMat.SetFloat(_BgMode, (float)background); compMat.SetFloat(_BgTime, backgroundTime); compMat.SetVector(_BgRes, new Vector4(width, height, 0, 0));
        Graphics.Blit(AvatarRGBA, PreviewComposite, compMat, 0);
    }

    float Motif(int i) { return headMotif != null && i < headMotif.Length ? (float)headMotif[i] : 0f; }
    float Out(int i) { return headOutward != null && i < headOutward.Length ? headOutward[i] : 0f; }

    /// <summary>Preview-only: change the background without touching AvatarRGBA (re-runs the composite pass only).</summary>
    public void SetBackground(MomBackground bg, float time = 0f)
    {
        background = bg; backgroundTime = time;
        if (AvatarRGBA == null) return;
        compMat.SetTexture(_Avatar, AvatarRGBA);
        compMat.SetFloat(_BgMode, (float)bg); compMat.SetFloat(_BgTime, time); compMat.SetVector(_BgRes, new Vector4(width, height, 0, 0));
        Graphics.Blit(AvatarRGBA, PreviewComposite, compMat, 0);
    }
}

/// <summary>Writes AvatarRGBA to the screen/backbuffer with alpha preserved. Attach to a camera that renders nothing (it is configured here).
/// The alpha convention is one explicit switch and is applied exactly once, in the bridge shader. OBS route to test: Game Capture + "Allow Transparency".</summary>
[RequireComponent(typeof(Camera))]
public sealed class MomOutputBridge : MonoBehaviour
{
    public MomAsciiPass source;
    public MomAlphaConvention convention = MomAlphaConvention.Premultiplied;
    public bool showPreview = false;      // debugging: output PreviewComposite instead of AvatarRGBA
    Material mat;

    void OnEnable()
    {
        var c = GetComponent<Camera>();
        c.cullingMask = 0; c.clearFlags = CameraClearFlags.SolidColor; c.backgroundColor = new Color(0, 0, 0, 0);
    }
    void OnRenderImage(RenderTexture src, RenderTexture dst)
    {
        if (source == null || source.AvatarRGBA == null) { Graphics.Blit(src, dst); return; }
        if (mat == null) mat = new Material(Shader.Find("Hidden/MomAvatar/Composite")) { hideFlags = HideFlags.HideAndDontSave };
        mat.SetFloat("_Straight", convention == MomAlphaConvention.Straight && !showPreview ? 1f : 0f);
        Graphics.Blit(showPreview ? source.PreviewComposite : source.AvatarRGBA, dst, mat, 1);
    }
}

/// <summary>Editor/tool-time readback and straight-alpha PNG export. Not part of the runtime path.</summary>
public static class MomPngExporter
{
    public static Texture2D Read(RenderTexture rt)
    {
        var prev = RenderTexture.active; RenderTexture.active = rt;
        var t = new Texture2D(rt.width, rt.height, TextureFormat.RGBA32, false, true);
        t.ReadPixels(new Rect(0, 0, rt.width, rt.height), 0, 0); t.Apply(false, false);
        RenderTexture.active = prev; return t;
    }

    public static string Hash(Texture2D t)
    {
        using (var sha = SHA256.Create()) return BitConverter.ToString(sha.ComputeHash(t.GetRawTextureData())).Replace("-", "").Substring(0, 16);
    }

    /// <summary>Premultiplied RGBA8 -> straight RGBA8. Guarded: a==0 -> rgb 0; rgb is clamped to alpha first (rounding noise), then divided.</summary>
    public static Color32[] ToStraight(Color32[] pm, out int violations)
    {
        violations = 0; var o = new Color32[pm.Length];
        for (int i = 0; i < pm.Length; i++)
        {
            var p = pm[i]; if (p.a == 0) { o[i] = new Color32(0, 0, 0, 0); if (p.r + p.g + p.b != 0) violations++; continue; }
            if (p.r > p.a + 1 || p.g > p.a + 1 || p.b > p.a + 1) violations++;
            float s = 255f / p.a;
            o[i] = new Color32((byte)Mathf.Min(255, Mathf.RoundToInt(Mathf.Min(p.r, p.a) * s)), (byte)Mathf.Min(255, Mathf.RoundToInt(Mathf.Min(p.g, p.a) * s)),
                (byte)Mathf.Min(255, Mathf.RoundToInt(Mathf.Min(p.b, p.a) * s)), p.a);
        }
        return o;
    }

    public static int SaveStraightPng(RenderTexture avatarPremult, string path)
    {
        var t = Read(avatarPremult); int v; var s = ToStraight(t.GetPixels32(), out v);
        t.SetPixels32(s); t.Apply(false, false);
        File.WriteAllBytes(path, t.EncodeToPNG()); UnityEngine.Object.DestroyImmediate(t); return v;
    }
}
