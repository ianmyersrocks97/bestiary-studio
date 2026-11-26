using System;
using System.Collections.Generic;
using System.Globalization;
using System.Text;
using UnityEngine;

/// <summary>
/// Deterministic glyph atlas. All bitmaps are authored in code as stroke primitives (original work, no third-party font)
/// and rasterised onto an 8x12 cell. Glyphs are measured (coverage + 2x3 structure grid) and sorted by measured coverage.
/// </summary>
public static class MomGlyphAtlasBuilder
{
    public const int GlyphSetVersion = 1;
    public const int GW = 8, GH = 12;       // glyph bitmap size
    public const int Pad = 1;               // gutter around each glyph in the atlas
    public const int TileW = GW + 2 * Pad, TileH = GH + 2 * Pad;
    public const int Columns = 16;

    public sealed class Glyph
    {
        public string label; public char ch; public string ops; public float thick;
        public bool[] bits = new bool[GW * GH];  // row 0 = TOP
        public float coverage;                   // ink fraction 0..1
        public float[] grid = new float[6];      // 2 cols x 3 rows, index = row*2+col, ink fraction in each sub-block
    }

    public sealed class Result
    {
        public List<Glyph> ramp;               // sorted ascending by coverage; index == atlas tile index
        public int blockIndex;                 // full-cell solid tile (not in ramp)
        public int zeroIndex, oneIndex;        // tile indices of '0' and '1'
        public Texture2D atlas;                // R8, point, clamp
        public Texture2D desc;                 // RGBAFloat, ramp.Count x 2 (see shader)
        public int version = GlyphSetVersion;
        public int atlasCols, atlasRows;
    }

    // label, char, ops, thickness (distance threshold; 0.65 = 1px stroke, 1.0 = bold)
    static readonly string[][] Defs =
    {
        new[]{"space"," ",""},
        new[]{"dot",".","B3,9,4,10"},
        new[]{"grave","`","L2,1,3,3"},
        new[]{"apos","'","L4,1,4,3"},
        new[]{"comma",",","B3,9,4,10 P3,11"},
        new[]{"colon",":","B3,5,4,6 B3,9,4,10"},
        new[]{"minus","-","L1,6,6,6"},
        new[]{"under","_","L0,11,7,11"},
        new[]{"tilde","~","L1,7,2,5 L2,5,4,7 L4,7,5,5 L5,5,6,6"},
        new[]{"caret","^","L1,5,3.5,2 L3.5,2,6,5"},
        new[]{"equals","=","L1,5,6,5 L1,8,6,8"},
        new[]{"plus","+","L3.5,3,3.5,9 L1,6,6,6"},
        new[]{"star","*","L3.5,3,3.5,9 L1,4,6,8 L1,8,6,4"},
        new[]{"bang","!","L3.5,1,3.5,7 B3,9,4,10"},
        new[]{"pipe","|","L3.5,0,3.5,11"},
        new[]{"slash","/","L6,1,1,10"},
        new[]{"bslash","\\","L1,1,6,10"},
        new[]{"lparen","(","L4.5,1,2.5,3 L2.5,3,2.5,8 L2.5,8,4.5,10"},
        new[]{"rparen",")","L2.5,1,4.5,3 L4.5,3,4.5,8 L4.5,8,2.5,10"},
        new[]{"lt","<","L6,2,1,6 L1,6,6,10"},
        new[]{"gt",">","L1,2,6,6 L6,6,1,10"},
        new[]{"q","?","Q1,3 2,1 5,1 6,3 4,6 3.5,7 B3,9,4,10"},
        new[]{"i","i","L3.5,4,3.5,10 B3,2,4,2 L2,4,3.5,4 L2,10,5,10"},
        new[]{"l","l","L3.5,1,3.5,10 L2,1,3.5,1 L2,10,5,10"},
        new[]{"t","t","L3,2,3,9 L1,4,5,4 Q3,9 4,10 5,10 6,9"},
        new[]{"r","r","L1,4,1,10 Q1,6 3,4 5,4 6,5"},
        new[]{"c","c","Q6,5 5,4 2,4 1,5 1,9 2,10 5,10 6,9"},
        new[]{"o","o","Q2,4 5,4 6,5 6,9 5,10 2,10 1,9 1,5 2,4"},
        new[]{"v","v","L1,4,3.5,10 L3.5,10,6,4"},
        new[]{"x","x","L1,4,6,10 L6,4,1,10"},
        new[]{"z","z","Q1,4 6,4 1,10 6,10"},
        new[]{"n","n","L1,4,1,10 Q1,5 2,4 5,4 6,5 6,10"},
        new[]{"u","u","L6,4,6,10 Q1,4 1,9 2,10 5,10 6,9"},
        new[]{"a","a","Q1,5 2,4 5,4 6,5 6,10 Q6,7 2,7 1,8 1,9 2,10 5,10 6,9"},
        new[]{"e","e","Q1,7 6,7 6,5 5,4 2,4 1,5 1,9 2,10 5,10 6,9"},
        new[]{"s","s","Q6,5 5,4 2,4 1,5 2,7 5,7 6,8 6,9 5,10 2,10 1,9"},
        new[]{"b","b","L1,1,1,10 Q1,5 2,4 5,4 6,5 6,9 5,10 2,10 1,9"},
        new[]{"d","d","L6,1,6,10 Q6,5 5,4 2,4 1,5 1,9 2,10 5,10 6,9"},
        new[]{"p","p","L1,4,1,11 Q1,5 2,4 5,4 6,5 6,8 5,10 2,10 1,9"},
        new[]{"zero","0","Q2,1 5,1 6,2 6,9 5,10 2,10 1,9 1,2 2,1"},
        new[]{"one","1","L4,1,4,10 L2,3,4,1 L2,10,6,10"},
        new[]{"two","2","Q1,3 2,1 5,1 6,2 6,4 1,10 6,10"},
        new[]{"three","3","Q1,2 2,1 5,1 6,2 6,4 5,5 3,5 Q5,5 6,6 6,9 5,10 2,10 1,9"},
        new[]{"five","5","Q6,1 1,1 1,5 5,5 6,6 6,9 5,10 2,10 1,9"},
        new[]{"seven","7","Q1,1 6,1 3,10"},
        new[]{"eight","8","E3.5,3.5,2.5,2.5 E3.5,7.5,2.5,2.5"},
        new[]{"pct","%","E2,2.5,1,1.5 E5,8.5,1,1.5 L6,1,1,10"},
        new[]{"amp","&","Q6,10 2,5 2,2 3,1 4,1 5,2 5,3 1,8 1,9 2,10 4,10 6,6"},
        new[]{"hash","#","L2,1,2,10 L5,1,5,10 L1,4,6,4 L1,7,6,7"},
        new[]{"dollar","$","L3.5,0,3.5,11 Q6,3 5,2 2,2 1,3 2,5 5,6 6,8 5,9 2,9 1,8"},
        new[]{"at","@","E3.5,5.5,3,4.5 E3.5,5.5,1,1.5 L4.5,4,4.5,8"},
        new[]{"M","M","L1,1,1,10 L6,1,6,10 L1,1,3.5,6 L6,1,3.5,6"},
        new[]{"W","W","L1,1,2,10 L2,10,3.5,5 L3.5,5,5,10 L5,10,6,1"},
        new[]{"B","B","L1,1,1,10 Q1,1 5,1 6,2 6,4 5,5 1,5 Q1,5 5,5 6,6 6,9 5,10 1,10"},
        new[]{"X","X","L1,1,6,10 L6,1,1,10"},
        // bold variants (thick strokes) extend the dense end of the ramp
        new[]{"hash_b","#","L2,1,2,10 L5,1,5,10 L1,4,6,4 L1,7,6,7","1.0"},
        new[]{"at_b","@","E3.5,5.5,3,4.5 E3.5,5.5,1,1.5 L4.5,4,4.5,8","1.0"},
        new[]{"M_b","M","L1,1,1,10 L6,1,6,10 L1,1,3.5,6 L6,1,3.5,6","1.0"},
        new[]{"W_b","W","L1,1,2,10 L2,10,3.5,5 L3.5,5,5,10 L5,10,6,1","1.0"},
        new[]{"B_b","B","L1,1,1,10 Q1,1 5,1 6,2 6,4 5,5 1,5 Q1,5 5,5 6,6 6,9 5,10 1,10","1.0"},
        new[]{"eight_b","8","E3.5,3.5,2.5,2.5 E3.5,7.5,2.5,2.5","1.0"},
        new[]{"amp_b","&","Q6,10 2,5 2,2 3,1 4,1 5,2 5,3 1,8 1,9 2,10 4,10 6,6","1.0"},
        new[]{"dollar_b","$","L3.5,0,3.5,11 Q6,3 5,2 2,2 1,3 2,5 5,6 6,8 5,9 2,9 1,8","1.0"},
        new[]{"pct_b","%","E2,2.5,1,1.5 E5,8.5,1,1.5 L6,1,1,10","1.0"},
        new[]{"X_b","X","L1,1,6,10 L6,1,1,10","1.0"},
        // dense symbols (non-ASCII dither tiles) so the tone range reaches near-solid
        new[]{"dither25","░","D"},
        new[]{"dither50","▒","C"},
        new[]{"dither75","▓","T"},
    };

    static float[] F(string s)
    {
        var p = s.Split(',');
        var r = new float[p.Length];
        for (int i = 0; i < p.Length; i++) r[i] = float.Parse(p[i], CultureInfo.InvariantCulture);
        return r;
    }

    static float SegDist(float px, float py, float x0, float y0, float x1, float y1)
    {
        float dx = x1 - x0, dy = y1 - y0, l2 = dx * dx + dy * dy;
        float t = l2 < 1e-6f ? 0 : Mathf.Clamp01(((px - x0) * dx + (py - y0) * dy) / l2);
        float qx = x0 + t * dx - px, qy = y0 + t * dy - py;
        return Mathf.Sqrt(qx * qx + qy * qy);
    }

    static void Raster(Glyph g)
    {
        if (g.ops == "D" || g.ops == "C" || g.ops == "T")   // dither tiles
        {
            for (int y = 0; y < GH; y++) for (int x = 0; x < GW; x++)
            {
                bool on = g.ops == "C" ? ((x + y) & 1) == 0
                        : g.ops == "D" ? ((x & 1) == 0 && (y & 1) == 0)
                        : !((x & 1) == 1 && (y & 1) == 1);
                g.bits[y * GW + x] = on;
            }
            return;
        }
        var segs = new List<float[]>(); var fills = new List<float[]>(); var ells = new List<float[]>();
        var toks = g.ops.Split(new[] { ' ' }, StringSplitOptions.RemoveEmptyEntries);
        for (int i = 0; i < toks.Length; i++)
        {
            char c = toks[i][0];
            if (c == 'L') segs.Add(F(toks[i].Substring(1)));
            else if (c == 'B') fills.Add(F(toks[i].Substring(1)));
            else if (c == 'E') ells.Add(F(toks[i].Substring(1)));
            else if (c == 'P') { var p = F(toks[i].Substring(1)); segs.Add(new[] { p[0], p[1], p[0], p[1] }); }
            else if (c == 'Q')
            {
                var pts = new List<float[]> { F(toks[i].Substring(1)) };
                int j = i + 1;
                while (j < toks.Length && char.IsDigit(toks[j][0])) { pts.Add(F(toks[j])); j++; }
                for (int k = 0; k + 1 < pts.Count; k++) segs.Add(new[] { pts[k][0], pts[k][1], pts[k + 1][0], pts[k + 1][1] });
            }
        }
        for (int y = 0; y < GH; y++) for (int x = 0; x < GW; x++)
        {
            bool on = false;
            foreach (var s in segs) if (SegDist(x, y, s[0], s[1], s[2], s[3]) <= g.thick) { on = true; break; }
            if (!on) foreach (var b in fills) if (x >= b[0] && x <= b[2] && y >= b[1] && y <= b[3]) { on = true; break; }
            if (!on) foreach (var e in ells)
            {
                float nx = (x - e[0]) / e[2], ny = (y - e[1]) / e[3];
                float d = Mathf.Abs(Mathf.Sqrt(nx * nx + ny * ny) - 1f) * Mathf.Min(e[2], e[3]);
                if (d <= g.thick) { on = true; break; }
            }
            g.bits[y * GW + x] = on;
        }
    }

    static void Measure(Glyph g)
    {
        int n = 0; var sum = new float[6]; var cnt = new float[6];
        for (int y = 0; y < GH; y++) for (int x = 0; x < GW; x++)
        {
            int c = x * 2 / GW, r = y * 3 / GH, k = r * 2 + c;
            cnt[k]++; if (g.bits[y * GW + x]) { n++; sum[k]++; }
        }
        g.coverage = n / (float)(GW * GH);
        for (int k = 0; k < 6; k++) g.grid[k] = sum[k] / cnt[k];
    }

    public static Result Build()
    {
        var list = new List<Glyph>();
        foreach (var d in Defs)
        {
            var g = new Glyph { label = d[0], ch = d[1][0], ops = d[2], thick = d.Length > 3 ? float.Parse(d[3], CultureInfo.InvariantCulture) : 0.65f };
            Raster(g); Measure(g); list.Add(g);
        }
        // deterministic sort: measured coverage, then label
        list.Sort((a, b) => { int c = a.coverage.CompareTo(b.coverage); return c != 0 ? c : string.CompareOrdinal(a.label, b.label); });
        var r = new Result { ramp = list };
        for (int i = 0; i < list.Count; i++) { if (list[i].label == "zero") r.zeroIndex = i; if (list[i].label == "one") r.oneIndex = i; }
        r.blockIndex = list.Count;

        int total = list.Count + 1;
        r.atlasCols = Columns; r.atlasRows = (total + Columns - 1) / Columns;
        int W = r.atlasCols * TileW, H = r.atlasRows * TileH;
        var px = new byte[W * H];
        for (int i = 0; i < total; i++)
        {
            int ox = (i % Columns) * TileW, oy = (i / Columns) * TileH;
            for (int y = 0; y < GH; y++) for (int x = 0; x < GW; x++)
            {
                bool on = i == r.blockIndex ? true : list[i].bits[y * GW + x];
                // row 0 of bits = top; texture y=0 is bottom
                px[(oy + Pad + (GH - 1 - y)) * W + ox + Pad + x] = (byte)(on ? 255 : 0);
            }
        }
        r.atlas = new Texture2D(W, H, TextureFormat.R8, false, true) { filterMode = FilterMode.Point, wrapMode = TextureWrapMode.Clamp, name = "MomGlyphAtlas_v" + GlyphSetVersion };
        r.atlas.SetPixelData(px, 0); r.atlas.Apply(false, false);

        var dc = new Color[list.Count * 2];
        for (int i = 0; i < list.Count; i++)
        {
            var g = list[i];
            // row0 (y=0): grid r0c0, r0c1, r1c0, r1c1 ; row1 (y=1): r2c0, r2c1, coverage, 0
            dc[i] = new Color(g.grid[0], g.grid[1], g.grid[2], g.grid[3]);
            dc[list.Count + i] = new Color(g.grid[4], g.grid[5], g.coverage, g.label.StartsWith("dither") ? 0.08f : 0f);  // w = selection penalty (non-ASCII tiles only win when letters cannot reach the tone)
        }
        r.desc = new Texture2D(list.Count, 2, TextureFormat.RGBAFloat, false, true) { filterMode = FilterMode.Point, wrapMode = TextureWrapMode.Clamp, name = "MomGlyphDesc" };
        r.desc.SetPixels(dc); r.desc.Apply(false, false);
        return r;
    }

    public static string RankingDump(Result r)
    {
        var sb = new StringBuilder();
        sb.AppendLine("glyph-set version " + r.version + "  glyphs=" + r.ramp.Count + "  tile=" + GW + "x" + GH + "+pad" + Pad + "  blockIndex=" + r.blockIndex);
        sb.AppendLine("idx  label      char  coverage  grid(r0c0 r0c1 | r1c0 r1c1 | r2c0 r2c1)");
        for (int i = 0; i < r.ramp.Count; i++)
        {
            var g = r.ramp[i];
            sb.AppendLine(i.ToString("D2") + "   " + g.label.PadRight(10) + " '" + (g.ch < 128 ? g.ch.ToString() : "u" + ((int)g.ch).ToString("X4")) + "'  " + g.coverage.ToString("F3", CultureInfo.InvariantCulture) + "     "
                + string.Format(CultureInfo.InvariantCulture, "{0:F2} {1:F2} | {2:F2} {3:F2} | {4:F2} {5:F2}", g.grid[0], g.grid[1], g.grid[2], g.grid[3], g.grid[4], g.grid[5]));
        }
        return sb.ToString();
    }
}
