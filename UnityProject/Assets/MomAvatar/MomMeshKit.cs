using System;
using System.Collections.Generic;
using UnityEngine;

/// <summary>Editable source geometry: shared source vertices, per-triangle region.</summary>
public sealed class MomPart
{
    public readonly List<Vector3> P = new List<Vector3>();
    public readonly List<int> T = new List<int>();
    public readonly List<byte> TR = new List<byte>();

    public int V(Vector3 p) { P.Add(p); return P.Count - 1; }
    public void Tri(int a, int b, int c, byte r) { T.Add(a); T.Add(b); T.Add(c); TR.Add(r); }
    public void Quad(int a, int b, int c, int d, byte r) { Tri(a, b, c, r); Tri(a, c, d, r); }

    public static Vector3 Cross(Vector3 a, Vector3 b, Vector3 c) { return Vector3.Cross(b - a, c - a); }

    /// <summary>Flip every triangle if the area-weighted majority points against hint(centroid).</summary>
    public void OrientMajority(Func<Vector3, Vector3> hint)
    {
        float s = 0f;
        for (int t = 0; t < TR.Count; t++)
        {
            Vector3 a = P[T[3 * t]], b = P[T[3 * t + 1]], c = P[T[3 * t + 2]];
            s += Vector3.Dot(Cross(a, b, c), hint((a + b + c) / 3f));
        }
        if (s < 0f) FlipAll();
    }
    public void OrientEach(Func<Vector3, Vector3> hint)
    {
        for (int t = 0; t < TR.Count; t++)
        {
            Vector3 a = P[T[3 * t]], b = P[T[3 * t + 1]], c = P[T[3 * t + 2]];
            if (Vector3.Dot(Cross(a, b, c), hint((a + b + c) / 3f)) < 0f) { int x = T[3 * t + 1]; T[3 * t + 1] = T[3 * t + 2]; T[3 * t + 2] = x; }
        }
    }
    public void OrientRange(int tri0, Func<Vector3, Vector3> hint)
    {
        float s = 0f;
        for (int t = tri0; t < TR.Count; t++)
        {
            Vector3 a = P[T[3 * t]], b = P[T[3 * t + 1]], c = P[T[3 * t + 2]];
            s += Vector3.Dot(Cross(a, b, c), hint((a + b + c) / 3f));
        }
        if (s < 0f)
            for (int t = tri0; t < TR.Count; t++) { int x = T[3 * t + 1]; T[3 * t + 1] = T[3 * t + 2]; T[3 * t + 2] = x; }
    }
    public void FlipAll()
    {
        for (int t = 0; t < TR.Count; t++) { int x = T[3 * t + 1]; T[3 * t + 1] = T[3 * t + 2]; T[3 * t + 2] = x; }
    }

    /// <summary>Make a thin solid out of an oriented sheet: inner copy offset by -normal*t plus boundary walls.</summary>
    public void Thicken(float t)
    {
        Vector3[] n = MomMeshKit.Normals(P, T);
        int n0 = P.Count, t0 = TR.Count;
        for (int i = 0; i < n0; i++) P.Add(P[i] - n[i] * t);
        var edges = new Dictionary<long, int>();
        for (int k = 0; k < t0; k++)
            for (int e = 0; e < 3; e++)
            {
                int a = T[3 * k + e], b = T[3 * k + (e + 1) % 3];
                long key = a < b ? ((long)a << 32) | (uint)b : ((long)b << 32) | (uint)a;
                int c; edges.TryGetValue(key, out c); edges[key] = c + 1;
            }
        for (int k = 0; k < t0; k++)
            Tri(T[3 * k] + n0, T[3 * k + 2] + n0, T[3 * k + 1] + n0, TR[k]);
        for (int k = 0; k < t0; k++)
        {
            Vector3 cen = (P[T[3 * k]] + P[T[3 * k + 1]] + P[T[3 * k + 2]]) / 3f;
            for (int e = 0; e < 3; e++)
            {
                int a = T[3 * k + e], b = T[3 * k + (e + 1) % 3];
                long key = a < b ? ((long)a << 32) | (uint)b : ((long)b << 32) | (uint)a;
                if (edges[key] != 1) continue;
                Vector3 outDir = (P[a] + P[b]) * 0.5f - cen;
                if (Vector3.Dot(Cross(P[a], P[b], P[b + n0]), outDir) >= 0f) { Tri(a, b, b + n0, TR[k]); Tri(a, b + n0, a + n0, TR[k]); }
                else { Tri(a, b + n0, b, TR[k]); Tri(a, a + n0, b + n0, TR[k]); }
            }
        }
    }
}

public sealed class MomBaked
{
    public Vector3[] pos, nor; public Vector2[] uv; public Color32[] col; public int[] tris;
    public int[] srcToBaked, bakedToSrc;
    public Mesh ToMesh(string name)
    {
        var m = new Mesh { name = name };
        if (pos.Length > 65000) m.indexFormat = UnityEngine.Rendering.IndexFormat.UInt32;
        m.vertices = pos; m.normals = nor; m.uv = uv; m.colors32 = col; m.triangles = tris;
        m.RecalculateBounds();
        return m;
    }
}

public static class MomMeshKit
{
    public static Vector3[] Normals(IList<Vector3> p, IList<int> t)
    {
        var n = new Vector3[p.Count];
        for (int k = 0; k < t.Count; k += 3)
        {
            Vector3 c = MomPart.Cross(p[t[k]], p[t[k + 1]], p[t[k + 2]]);
            n[t[k]] += c; n[t[k + 1]] += c; n[t[k + 2]] += c;
        }
        for (int i = 0; i < n.Length; i++) n[i] = n[i].sqrMagnitude > 1e-20f ? n[i].normalized : new Vector3(0, 0, -1);
        return n;
    }

    /// <summary>Split source vertices per region (so regionId never interpolates across a boundary) and emit a mesh.
    /// uvOrigin lets pivot-local parts compute head-frame uv. uv0 = (x,y) in the uv box: 0..1, u right, v up.</summary>
    public static MomBaked Bake(MomPart part, byte headId, Vector3 uvOrigin, Vector2 uvMin, Vector2 uvMax)
    {
        Vector3[] n = Normals(part.P, part.T);
        var map = new Dictionary<long, int>();
        var pos = new List<Vector3>(); var nor = new List<Vector3>(); var uv = new List<Vector2>();
        var col = new List<Color32>(); var b2s = new List<int>();
        var s2b = new int[part.P.Count]; for (int i = 0; i < s2b.Length; i++) s2b[i] = -1;
        var tris = new int[part.T.Count];
        for (int k = 0; k < part.T.Count; k++)
        {
            int s = part.T[k]; byte r = part.TR[k / 3];
            long key = ((long)s << 8) | r;
            int idx;
            if (!map.TryGetValue(key, out idx))
            {
                idx = pos.Count; map[key] = idx;
                Vector3 p = part.P[s];
                pos.Add(p); nor.Add(n[s]);
                Vector3 hp = p + uvOrigin;
                uv.Add(new Vector2((hp.x - uvMin.x) / (uvMax.x - uvMin.x), (hp.y - uvMin.y) / (uvMax.y - uvMin.y)));
                col.Add(new Color32(r, headId, 0, 255)); b2s.Add(s);
                if (s2b[s] < 0) s2b[s] = idx;
            }
            tris[k] = idx;
        }
        return new MomBaked { pos = pos.ToArray(), nor = nor.ToArray(), uv = uv.ToArray(), col = col.ToArray(), tris = tris, srcToBaked = s2b, bakedToSrc = b2s.ToArray() };
    }
}
