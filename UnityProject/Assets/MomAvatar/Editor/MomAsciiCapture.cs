using System;
using System.Collections.Generic;
using System.IO;
using System.Text;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;

/// <summary>Batch evidence for Gates 3 and 4. Uses the throwaway placeholder bust (Assets/MomAvatar/Dev).
/// -executeMethod MomAsciiCapture.Gate3 / Gate4. These tools may read the GPU back once; that is not the runtime path.</summary>
public static class MomAsciiCapture
{
    static string Dir(string gate)
    {
        var d = Path.GetFullPath(Path.Combine(Application.dataPath, "../../production/mom-avatar/evidence/" + gate));
        Directory.CreateDirectory(d); return d;
    }

    static MomAsciiPass Setup(out GameObject root)
    {
        EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
        root = MomAsciiPlaceholder.Build();
        var p = MomAsciiPass.Attach(root, 1080, 1920);
        p.FrameBounds(new Bounds(new Vector3(0f, 0.21f, 0f), new Vector3(0.64f, 0.52f, 0.25f)));   // placeholder: frame the three heads (real lane uses CombinedHeadBounds)
        p.background = MomBackground.PurpleGradient;
        return p;
    }

    public static void Gate3() { Run("gate3", Gate3Body); }
    public static void Gate4() { Run("gate4", Gate4Body); }

    static void Run(string gate, Func<string, string> body)
    {
        int code = 1;
        try
        {
            var dir = Dir(gate);
            string readme = body(dir);
            File.WriteAllText(Path.Combine(dir, "README.md"), readme);
            code = readme.Contains("RESULT: PASS") ? 0 : 1;
        }
        catch (Exception e) { Debug.LogError("MomAsciiCapture " + gate + " failed: " + e); code = 1; }
        EditorApplication.Exit(code);
    }

    // ----------------------------------------------------------------- helpers
    static void SavePng(Texture2D t, string path) { File.WriteAllBytes(path, t.EncodeToPNG()); }

    static Texture2D Box(Texture2D src, int f)
    {
        int w = src.width / f, h = src.height / f; var s = src.GetPixels32(); var o = new Color32[w * h];
        for (int y = 0; y < h; y++) for (int x = 0; x < w; x++)
        {
            int r = 0, g = 0, b = 0;
            for (int j = 0; j < f; j++) for (int i = 0; i < f; i++) { var c = s[(y * f + j) * src.width + x * f + i]; r += c.r; g += c.g; b += c.b; }
            int n = f * f; o[y * w + x] = new Color32((byte)(r / n), (byte)(g / n), (byte)(b / n), 255);
        }
        var t = new Texture2D(w, h, TextureFormat.RGBA32, false, true); t.SetPixels32(o); t.Apply(false, false); return t;
    }

    static Texture2D Crop(Texture2D src, int x, int y, int w, int h)
    {
        x = Mathf.Clamp(x, 0, src.width - w); y = Mathf.Clamp(y, 0, src.height - h);
        var s = src.GetPixels32(); var o = new Color32[w * h];
        for (int j = 0; j < h; j++) for (int i = 0; i < w; i++) o[j * w + i] = s[(y + j) * src.width + x + i];
        var t = new Texture2D(w, h, TextureFormat.RGBA32, false, true); t.SetPixels32(o); t.Apply(false, false); return t;
    }

    static Texture2D Upscale(Texture2D src, int f)
    {
        var s = src.GetPixels32(); int w = src.width * f, h = src.height * f; var o = new Color32[w * h];
        for (int y = 0; y < h; y++) for (int x = 0; x < w; x++) o[y * w + x] = s[(y / f) * src.width + x / f];
        var t = new Texture2D(w, h, TextureFormat.RGBA32, false, true); t.SetPixels32(o); t.Apply(false, false); return t;
    }

    // ----------------------------------------------------------------- Gate 3
    static string Gate3Body(string dir)
    {
        GameObject root; var p = Setup(out root);
        var sb = new StringBuilder("# Gate 3 evidence — dense glyph shading (placeholder geometry)\n\n");
        var hashes = new List<string>();
        for (int i = 0; i < 3; i++) { p.RenderNow(); hashes.Add(MomPngExporter.Hash(MomPngExporter.Read(p.AvatarRGBA))); }
        bool stable = hashes[0] == hashes[1] && hashes[1] == hashes[2];

        var full = MomPngExporter.Read(p.PreviewComposite);
        SavePng(full, Path.Combine(dir, "full_1080x1920.png"));
        SavePng(Box(full, 2), Path.Combine(dir, "stream_540x960.png"));
        SavePng(Box(full, 3), Path.Combine(dir, "stream_360x640.png"));
        // centre-face close crop (from centre head position projected through the subject camera)
        var sp = p.SubjectCamera.WorldToScreenPoint(new Vector3(0f, 0.31f, 0f));
        SavePng(Crop(full, (int)sp.x - 270, (int)sp.y - 300, 540, 600), Path.Combine(dir, "closeup_center_face.png"));
        // left / right head crops for the motif check
        var spl = p.SubjectCamera.WorldToScreenPoint(new Vector3(-0.20f, 0.27f, 0f));
        var spr = p.SubjectCamera.WorldToScreenPoint(new Vector3(0.20f, 0.27f, 0f));
        SavePng(Crop(full, (int)spl.x - 240, (int)spl.y - 270, 480, 540), Path.Combine(dir, "closeup_left_head.png"));
        SavePng(Crop(full, (int)spr.x - 240, (int)spr.y - 270, 480, 540), Path.Combine(dir, "closeup_right_head.png"));
        // avatar alone (straight alpha)
        int viol = MomPngExporter.SaveStraightPng(p.AvatarRGBA, Path.Combine(dir, "avatar_alpha_straight.png"));
        // atlas + ranking
        var at = p.Atlas.atlas; var px = at.GetPixels32();
        var rgba = new Color32[px.Length]; for (int i = 0; i < px.Length; i++) rgba[i] = new Color32(px[i].r, px[i].r, px[i].r, 255);
        var atex = new Texture2D(at.width, at.height, TextureFormat.RGBA32, false, true); atex.SetPixels32(rgba); atex.Apply(false, false);
        SavePng(Upscale(atex, 4), Path.Combine(dir, "atlas.png"));
        File.WriteAllText(Path.Combine(dir, "atlas_ranking.txt"), MomGlyphAtlasBuilder.RankingDump(p.Atlas));

        sb.AppendLine("- glyphs: " + p.Atlas.ramp.Count + " (+1 solid block), glyph-set version " + p.Atlas.version + ", tile " + MomGlyphAtlasBuilder.GW + "x" + MomGlyphAtlasBuilder.GH + " + " + MomGlyphAtlasBuilder.Pad + "px pad");
        sb.AppendLine("- cell: " + p.cellW + "x" + p.cellH + " at " + p.width + "x" + p.height);
        sb.AppendLine("- stability (same frozen pose, 3 renders), AvatarRGBA hashes: " + string.Join(" / ", hashes) + " -> " + (stable ? "EQUAL" : "DIFFERENT"));
        sb.AppendLine("- premultiplied violations seen by the PNG exporter: " + viol);
        sb.AppendLine("\nFiles: full_1080x1920.png, stream_540x960.png, stream_360x640.png, closeup_center_face.png, closeup_left_head.png, closeup_right_head.png, avatar_alpha_straight.png, atlas.png (4x), atlas_ranking.txt");
        sb.AppendLine("\nRESULT: " + (stable ? "PASS (automated stability); visual quality judged separately by reading the PNGs" : "FAIL"));
        return sb.ToString();
    }

    // ----------------------------------------------------------------- Gate 4
    static string Gate4Body(string dir)
    {
        GameObject root; var p = Setup(out root);
        var rep = new StringBuilder(); bool all = true;
        Action<string, bool> line = (s, ok) => { rep.AppendLine((ok ? "PASS  " : "FAIL  ") + s); all &= ok; };

        // (a) avatar hash across every background (full pipeline re-run each time)
        var hashes = new List<string>(); var tiles = new List<Texture2D>();
        foreach (MomBackground bg in Enum.GetValues(typeof(MomBackground)))
        {
            p.background = bg; p.backgroundTime = 1.7f; p.RenderNow();
            hashes.Add(MomPngExporter.Hash(MomPngExporter.Read(p.AvatarRGBA)));
            tiles.Add(Box(MomPngExporter.Read(p.PreviewComposite), 3));
        }
        bool aEq = true; foreach (var h in hashes) aEq &= h == hashes[0];
        line("(a) AvatarRGBA hash identical across 7 backgrounds: " + string.Join(",", hashes) , aEq);

        // contact sheet 4x2 of 360x640
        int tw = tiles[0].width, th = tiles[0].height;
        var sheet = new Texture2D(tw * 4, th * 2, TextureFormat.RGBA32, false, true);
        for (int i = 0; i < tiles.Count; i++) sheet.SetPixels32((i % 4) * tw, (1 - i / 4) * th, tw, th, tiles[i].GetPixels32());
        sheet.Apply(false, false); SavePng(sheet, Path.Combine(dir, "contact_sheet_7_backgrounds.png"));
        p.background = MomBackground.PurpleGradient; p.RenderNow();
        int viol = MomPngExporter.SaveStraightPng(p.AvatarRGBA, Path.Combine(dir, "avatar_alpha_straight.png"));
        SavePng(MomPngExporter.Read(p.PreviewComposite), Path.Combine(dir, "full_gradient_1080x1920.png"));

        // read buffers once (editor tool only)
        var av = MomPngExporter.Read(p.AvatarRGBA).GetPixels32();
        var shade = ReadFloat(p.ShadeBuffer); var ids = ReadFloat(p.IdBuffer);
        int W = p.width, H = p.height; var cov = new bool[W * H]; int covered = 0;
        for (int i = 0; i < cov.Length; i++) { cov[i] = shade[i].g > 0.5f; if (cov[i]) covered++; }

        // (b) interior opacity
        int interior = 0, holes = 0;
        for (int i = 0; i < cov.Length; i++) if (cov[i] && Mathf.RoundToInt(ids[i].r) != 0) { interior++; if (av[i].a != 255) holes++; }
        line("(b) interior pixels (region!=0, coverage==1): " + interior + ", alpha<1: " + holes, holes == 0 && interior > 0);

        // (c) premultiplied correctness
        int bad = 0, zeroA = 0;
        for (int i = 0; i < av.Length; i++) if (av[i].a == 0) { zeroA++; if (av[i].r != 0 || av[i].g != 0 || av[i].b != 0) bad++; }
        line("(c) alpha==0 pixels: " + zeroA + ", with non-zero RGB: " + bad + "; exporter premult violations: " + viol, bad == 0 && viol == 0);

        // (d) outline bands around the whole silhouette (exact euclidean distance on a boundary window)
        float rd = p.outlineDarkPx, rt = p.outlineDarkPx + p.outlineLightPx; int R = Mathf.CeilToInt(rt + 1f);
        var mark = new bool[W * H]; var cand = new List<int>();
        for (int y = 1; y < H - 1; y++) for (int x = 1; x < W - 1; x++)
        {
            int i = y * W + x; if (!cov[i]) continue;
            if (cov[i - 1] && cov[i + 1] && cov[i - W] && cov[i + W]) continue;            // boundary pixels of coverage only
            for (int dy = -R; dy <= R; dy++) for (int dx = -R; dx <= R; dx++)
            {
                int qx = x + dx, qy = y + dy; if (qx < 0 || qy < 0 || qx >= W || qy >= H) continue;
                int q = qy * W + qx; if (!cov[q] && !mark[q]) { mark[q] = true; cand.Add(q); }
            }
        }
        int darkN = 0, darkOk = 0, paleN = 0, paleOk = 0, farN = 0, farOk = 0;
        foreach (int q in cand)
        {
            int qx = q % W, qy = q / W; float best = 1e9f;
            for (int dy = -R; dy <= R; dy++) for (int dx = -R; dx <= R; dx++)
            {
                int x = qx + dx, y = qy + dy; if (x < 0 || y < 0 || x >= W || y >= H) continue;
                if (cov[y * W + x]) { float d = Mathf.Sqrt(dx * dx + dy * dy); if (d < best) best = d; }
            }
            var c = av[q];
            if (best <= rd - 0.55f) { darkN++; if (c.a == 255 && c.r < 70 && c.g < 70 && c.b < 90) darkOk++; }
            else if (best >= rd + 0.55f && best <= rt - 0.55f) { paleN++; if (c.a == 255 && c.r >= 200 && c.g >= 200 && c.b >= 215) paleOk++; }
            else if (best >= rt + 0.55f) { farN++; if (c.a == 0) farOk++; }
        }
        float fd = darkN == 0 ? 0 : darkOk / (float)darkN, fp = paleN == 0 ? 0 : paleOk / (float)paleN, ff = farN == 0 ? 1 : farOk / (float)farN;
        line("(d) outline: dark band " + darkOk + "/" + darkN + " (" + (fd * 100).ToString("F2") + "%), pale band " + paleOk + "/" + paleN + " (" + (fp * 100).ToString("F2") + "%), beyond band alpha==0 " + farOk + "/" + farN + " (" + (ff * 100).ToString("F2") + "%); silhouette pixels covered=" + covered,
            fd >= 0.995f && fp >= 0.99f && ff >= 0.995f);

        // (e) paused frame stability (hash of AvatarRGBA and PreviewComposite over 3 more renders)
        var eh = new List<string>(); var ph = new List<string>();
        for (int i = 0; i < 3; i++) { p.RenderNow(); eh.Add(MomPngExporter.Hash(MomPngExporter.Read(p.AvatarRGBA))); ph.Add(MomPngExporter.Hash(MomPngExporter.Read(p.PreviewComposite))); }
        line("(e) paused frame stable: avatar " + string.Join("/", eh) + " preview " + string.Join("/", ph), eh[0] == eh[1] && eh[1] == eh[2] && ph[0] == ph[1] && ph[1] == ph[2]);

        File.WriteAllText(Path.Combine(dir, "checks.txt"), rep.ToString());
        return "# Gate 4 evidence — background independence (placeholder geometry)\n\n```\n" + rep + "```\n\nFiles: contact_sheet_7_backgrounds.png (4x2, 360x640 tiles: black, white, mid-grey, MOM purple, purple gradient, checkerboard, moving footage), avatar_alpha_straight.png, full_gradient_1080x1920.png, checks.txt\n\nRESULT: " + (all ? "PASS" : "FAIL") + "\n";
    }

    static Color[] ReadFloat(RenderTexture rt)
    {
        var prev = RenderTexture.active; RenderTexture.active = rt;
        var t = new Texture2D(rt.width, rt.height, rt.format == RenderTextureFormat.ARGBHalf ? TextureFormat.RGBAHalf : TextureFormat.RGBAFloat, false, true);
        t.ReadPixels(new Rect(0, 0, rt.width, rt.height), 0, 0); t.Apply(false, false);
        RenderTexture.active = prev; var c = t.GetPixels(); UnityEngine.Object.DestroyImmediate(t); return c;
    }
}
