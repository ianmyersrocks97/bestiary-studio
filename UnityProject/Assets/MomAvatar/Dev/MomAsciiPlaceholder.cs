using System;
using System.Collections.Generic;
using UnityEngine;
using UnityEngine.Rendering;

/// <summary>
/// THROWAWAY test geometry for the shading lane. Follows docs/mom-avatar/CONTRACT.md exactly:
/// colors32.r = regionId, .g = headId, layer 30, uv0 = stable local coords, real normals.
/// One bust, three necks, three ellipsoid heads (centre higher, sides 0.93 scale turned outward) with hair cap (2),
/// glasses ring (3) + lenses (4), brows (5), lips band (6) + mouth interior (7), skin (1), torso (10).
/// The real geometry lane's MomAvatar replaces this; nothing here may use that lane's type names.
/// </summary>
public static class MomAsciiPlaceholder
{
    public const int Layer = 30;
    const float RX = 0.095f, RY = 0.13f, RZ = 0.10f;

    public static GameObject Build()
    {
        var b = new Builder();
        // headId: 1 left (viewer's left = -X, turned outward => yaw +), 2 centre, 3 right
        Head(b, 1, new Vector3(-0.20f, 0.27f, 0.025f), 0.93f, +12f);
        Head(b, 2, new Vector3(0f, 0.31f, 0f), 1.0f, 0f);
        Head(b, 3, new Vector3(0.20f, 0.27f, 0.025f), 0.93f, -12f);
        Bust(b);
        var go = new GameObject("MomAsciiPlaceholderRoot");
        var child = new GameObject("Body");
        child.transform.SetParent(go.transform, false);
        child.layer = Layer; go.layer = Layer;
        var mf = child.AddComponent<MeshFilter>(); mf.sharedMesh = b.ToMesh();
        var mr = child.AddComponent<MeshRenderer>();
        var sh = Shader.Find("MomAvatar/Surface");
        mr.sharedMaterial = new Material(sh) { name = "MomAsciiPlaceholderMaterial" };
        return go;
    }

    // ---------------------------------------------------------------- builder
    sealed class Builder
    {
        public List<Vector3> v = new List<Vector3>(), n = new List<Vector3>();
        public List<Vector2> uv = new List<Vector2>();
        public List<Color32> c = new List<Color32>();
        public List<int> t = new List<int>();

        public int V(Matrix4x4 m, Vector3 lp, Vector3 ln, Vector2 u, byte region, byte head)
        {
            v.Add(m.MultiplyPoint3x4(lp)); n.Add(m.MultiplyVector(ln).normalized); uv.Add(u);
            c.Add(new Color32(region, head, 0, 255)); return v.Count - 1;
        }
        public void Tri(int a, int b, int d)
        {
            var cr = Vector3.Cross(v[b] - v[a], v[d] - v[a]);
            if (cr.sqrMagnitude < 1e-14f) return;
            var nn = n[a] + n[b] + n[d];
            if (Vector3.Dot(cr, nn) < 0) { int x = b; b = d; d = x; }   // front face = normal side (Unity clockwise winding)
            t.Add(a); t.Add(b); t.Add(d);
        }
        // regular grid, rows x cols vertices; wrapU closes the columns
        public void Grid(int rows, int cols, bool wrapCols, Func<int, int, int> vert)
        {
            var idx = new int[rows, cols];
            for (int r = 0; r < rows; r++) for (int k = 0; k < cols; k++) idx[r, k] = vert(r, k);
            int kc = wrapCols ? cols : cols - 1;
            for (int r = 0; r + 1 < rows; r++) for (int k = 0; k < kc; k++)
            {
                int k1 = (k + 1) % cols;
                Tri(idx[r, k], idx[r + 1, k], idx[r + 1, k1]); Tri(idx[r, k], idx[r + 1, k1], idx[r, k1]);
            }
        }
        public Mesh ToMesh()
        {
            var m = new Mesh { name = "MomAsciiPlaceholder", indexFormat = IndexFormat.UInt32 };
            m.SetVertices(v); m.SetNormals(n); m.SetUVs(0, uv); m.SetColors(c); m.SetTriangles(t, 0);
            m.RecalculateBounds(); return m;
        }
    }

    static Vector3 EP(Vector3 r, float theta, float phi)
    { return new Vector3(r.x * Mathf.Sin(theta) * Mathf.Sin(phi), r.y * Mathf.Cos(theta), -r.z * Mathf.Sin(theta) * Mathf.Cos(phi)); }
    static Vector3 EN(Vector3 r, Vector3 p) { return new Vector3(p.x / (r.x * r.x), p.y / (r.y * r.y), p.z / (r.z * r.z)).normalized; }
    static Vector2 HeadUV(Vector3 p) { return new Vector2(p.x / RX * 0.5f + 0.5f, p.y / RY * 0.5f + 0.5f); }

    // surface point on the head ellipsoid for local (x,y), pushed outward by off
    static void Surf(float x, float y, float off, out Vector3 p, out Vector3 nrm)
    {
        var r = new Vector3(RX, RY, RZ);
        float q = 1f - (x / RX) * (x / RX) - (y / RY) * (y / RY);
        float z = -RZ * Mathf.Sqrt(Mathf.Max(q, 0.02f));
        var s = new Vector3(x, y, z);
        nrm = EN(r, s); p = s + nrm * off;
    }

    static void Ribbon(Builder b, Matrix4x4 m, byte region, byte head, int n, Func<int, Vector2> outer, Func<int, Vector2> inner, bool loop, float off)
    {
        int a = 0;
        var oi = new int[n]; var ii = new int[n];
        for (int i = 0; i < n; i++)
        {
            var o = outer(i); var q = inner(i);
            Vector3 po, no, pi, ni; Surf(o.x, o.y, off, out po, out no); Surf(q.x, q.y, off, out pi, out ni);
            oi[i] = b.V(m, po, no, HeadUV(po), region, head); ii[i] = b.V(m, pi, ni, HeadUV(pi), region, head);
        }
        int cnt = loop ? n : n - 1;
        for (int i = 0; i < cnt; i++) { int j = (i + 1) % n; b.Tri(oi[i], ii[i], ii[j]); b.Tri(oi[i], ii[j], oi[j]); a++; }
    }

    static void Fill(Builder b, Matrix4x4 m, byte region, byte head, Vector2 c, float ea, float eb, float rot, float off, int n = 24)
    {
        var rc = new int[n]; float cs = Mathf.Cos(rot), sn = Mathf.Sin(rot);
        Vector3 p, nn; Surf(c.x, c.y, off, out p, out nn);
        int ctr = b.V(m, p, nn, HeadUV(p), region, head);
        for (int i = 0; i < n; i++)
        {
            float a = i / (float)n * Mathf.PI * 2f; float x = ea * Mathf.Cos(a), y = eb * Mathf.Sin(a);
            Surf(c.x + x * cs - y * sn, c.y + x * sn + y * cs, off, out p, out nn);
            rc[i] = b.V(m, p, nn, HeadUV(p), region, head);
        }
        for (int i = 0; i < n; i++) b.Tri(ctr, rc[i], rc[(i + 1) % n]);
    }

    static void Head(Builder b, int headId, Vector3 pos, float scale, float yaw)
    {
        var m = Matrix4x4.TRS(pos, Quaternion.Euler(0, yaw, 0), Vector3.one * scale);
        byte h = (byte)headId;
        var r = new Vector3(RX, RY, RZ);

        // skin ellipsoid
        b.Grid(29, 41, true, (i, k) =>
        {
            float th = i / 28f * Mathf.PI, ph = k / 40f * Mathf.PI * 2f; var p = EP(r, th, ph);
            return b.V(m, p, EN(r, p), HeadUV(p), 1, h);
        });

        // nose bump
        var nr = new Vector3(0.020f, 0.048f, 0.028f);
        var nm = m * Matrix4x4.Translate(new Vector3(0, -0.15f * RY, -RZ * 0.92f));
        b.Grid(13, 17, true, (i, k) =>
        {
            float th = i / 12f * Mathf.PI, ph = k / 16f * Mathf.PI * 2f; var p = EP(nr, th, ph);
            return b.V(nm, p, EN(nr, p), HeadUV(p + new Vector3(0, -0.15f * RY, 0)), 1, h);
        });

        // hair cap: bob with blunt fringe, deeper at the sides (jaw tips)
        var hr = r * 1.07f;
        b.Grid(14, 65, true, (i, k) =>
        {
            float ph = k / 64f * Mathf.PI * 2f;
            float pw = Mathf.Abs(Mathf.Repeat(ph + Mathf.PI, Mathf.PI * 2f) - Mathf.PI);       // 0 front .. pi back
            float fb = Mathf.SmoothStep(0f, 1f, Mathf.InverseLerp(0.9f, 1.5f, pw));
            float ly = Mathf.Lerp(0.52f, -0.55f, fb) - 0.14f * Mathf.Exp(-Mathf.Pow((pw - 1.65f) / 0.28f, 2f));
            float thLow = Mathf.Acos(Mathf.Clamp(ly, -0.98f, 0.98f));
            float th = Mathf.Lerp(0f, thLow, i / 13f);
            var p = EP(hr, th, ph);
            return b.V(m, p, EN(hr, p), new Vector2(p.x / hr.x * 0.5f + 0.5f, p.y / hr.y * 0.5f + 0.5f), 2, h);
        });

        // glasses: cat-eye rings (3) with lenses (4) and a bridge
        for (int e = -1; e <= 1; e += 2)
        {
            var c = new Vector2(e * 0.40f * RX, 0.06f * RY);
            float rot = -e * 0.22f, cs = Mathf.Cos(rot), sn = Mathf.Sin(rot);
            float A = 0.31f * RX, B = 0.19f * RY, w = 0.011f;
            Func<float, float, Vector2> pt = (x, y) => new Vector2(c.x + x * cs - y * sn, c.y + x * sn + y * cs);
            Func<int, float> ang = i => i / 32f * Mathf.PI * 2f;
            // cat-eye: lift the outer corner
            Func<int, float, float, Vector2> ell = (i, a, bb) =>
            {
                float t = ang(i); float x = a * Mathf.Cos(t), y = bb * Mathf.Sin(t);
                if (Mathf.Sign(x) == e) y += 0.35f * Mathf.Abs(x);
                return pt(x, y);
            };
            Ribbon(b, m, 3, h, 32, i => ell(i, A, B), i => ell(i, A - w, B - w), true, 0.0045f);
            Ribbon(b, m, 4, h, 32, i => ell(i, A - w, B - w), i => pt(0, 0.04f * RY), true, 0.0035f);
        }
        {   // bridge
            Func<int, Vector2> top = i => new Vector2(Mathf.Lerp(-0.14f, 0.14f, i / 5f) * RX, 0.09f * RY + 0.005f);
            Func<int, Vector2> bot = i => new Vector2(Mathf.Lerp(-0.14f, 0.14f, i / 5f) * RX, 0.09f * RY - 0.007f);
            Ribbon(b, m, 3, h, 6, top, bot, false, 0.0045f);
        }

        // angry arched brows (5)
        for (int e = -1; e <= 1; e += 2)
        {
            Func<int, float, Vector2> bp = (i, wd) =>
            {
                float s = i / 8f; float x = e * (0.10f + 0.55f * s) * RX;
                float y = RY * (0.27f + 0.15f * s + 0.04f * Mathf.Sin(Mathf.PI * s)) + wd;
                return new Vector2(x, y);
            };
            Ribbon(b, m, 5, h, 9, i => bp(i, 0.008f), i => bp(i, -0.004f), false, 0.0045f);
        }

        // lips (6) and mouth interior (7)
        var mc = new Vector2(0, -0.46f * RY);
        Func<int, float, float, Vector2> me = (i, a, bb) =>
        { float t = i / 32f * Mathf.PI * 2f; float x = a * Mathf.Cos(t); float y = bb * Mathf.Sin(t) * (Mathf.Sin(t) > 0 ? 0.8f : 1.15f); return mc + new Vector2(x, y); };
        Fill(b, m, 7, h, mc, 0.21f * RX, 0.020f * RY, 0f, 0.0025f, 32);
        Ribbon(b, m, 6, h, 32, i => me(i, 0.34f * RX, 0.14f * RY), i => me(i, 0.21f * RX, 0.020f * RY), true, 0.004f);

        // neck (region 1, same headId so heads/necks separate from the bust)
        var nA = new Vector3(pos.x * 0.92f, pos.y - 0.115f * scale, pos.z * 0.6f);
        var nB = new Vector3(pos.x * 0.55f, 0.05f, 0.015f);
        float nrad = 0.040f * scale;
        var axis = (nB - nA).normalized; var side = Vector3.Cross(axis, Vector3.forward).normalized; var fwd = Vector3.Cross(side, axis);
        b.Grid(6, 17, true, (i, k) =>
        {
            float ph = k / 16f * Mathf.PI * 2f; var radial = side * Mathf.Cos(ph) + fwd * Mathf.Sin(ph);
            var p = Vector3.Lerp(nA, nB, i / 5f) + radial * nrad * (1f + 0.15f * (i / 5f));
            return b.V(Matrix4x4.identity, p, radial, new Vector2(k / 16f, i / 5f), 1, h);
        });
    }

    static void Bust(Builder b)
    {
        var r = new Vector3(0.34f, 0.15f, 0.12f);
        var m = Matrix4x4.Translate(new Vector3(0, -0.02f, 0.02f));
        b.Grid(25, 49, true, (i, k) =>
        {
            float th = i / 24f * Mathf.PI, ph = k / 48f * Mathf.PI * 2f; var p = EP(r, th, ph);
            return b.V(m, p, EN(r, p), new Vector2(p.x / r.x * 0.5f + 0.5f, p.y / r.y * 0.5f + 0.5f), 10, 0);
        });
    }
}
