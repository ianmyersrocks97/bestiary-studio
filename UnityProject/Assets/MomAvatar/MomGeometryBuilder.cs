using System;
using System.Collections.Generic;
using UnityEngine;

public sealed class MomFaceInfo
{
    public float ly, mouthEdgeX, loOutY, upOutY, chinY;
    public int jLi, jUi;
    public int[] rowOf;            // grid row per source vertex
    public int[] lipUpSrc, lipLoSrc; // paired inner-lip source vertices inside the mouth columns
}

/// <summary>All meshes of one head in HEAD FRAME (origin = skull centre, face toward -Z).
/// Mouth parts are pivot-local: the pose controller places them at their pivot and moves them.</summary>
public sealed class MomHeadMeshes
{
    public MomHead head;
    public Mesh face, cranium, hairShell, hairFringe, hairSides, frame, lenses, brows, cavity, upperTeeth, lowerTeeth, tongue, eye;
    public Vector3 mouthPivot, tonguePivot, eyeL, eyeR;
    public int[] lipUp, lipLo;    // baked indices into face mesh (paired)
    public MomFaceInfo info;
}

public static class MomGeometryBuilder
{
    // ---------------------------------------------------------------- helpers
    static float Smooth(float a, float b, float x) { float t = Mathf.Clamp01((x - a) / (b - a)); return t * t * (3f - 2f * t); }
    static float G(float v, float s) { return Mathf.Exp(-(v * v) / (s * s)); }

    static float Cr(float[] xs, float[] vs, float x)
    {
        int n = xs.Length;
        if (x <= xs[0]) return vs[0];
        if (x >= xs[n - 1]) return vs[n - 1];
        int k = 0; while (k < n - 2 && x > xs[k + 1]) k++;
        float t = (x - xs[k]) / (xs[k + 1] - xs[k]);
        float p0 = vs[Mathf.Max(k - 1, 0)], p1 = vs[k], p2 = vs[k + 1], p3 = vs[Mathf.Min(k + 2, n - 1)];
        return 0.5f * ((2f * p1) + (-p0 + p2) * t + (2f * p0 - 5f * p1 + 4f * p2 - p3) * t * t + (-p0 + 3f * p1 - 3f * p2 + p3) * t * t * t);
    }
    public static float Wid(MomAvatarDefinition d, float y) { return Mathf.Max(0.0005f, Cr(d.widthY, d.widthW, y)); }
    public static float Dep(MomAvatarDefinition d, float y) { return Mathf.Max(0.002f, Cr(d.depthY, d.depthV, y)); }

    /// <summary>Base cranium/face depth without features: z at (x,y), negative toward the viewer.</summary>
    public static float SurfBase(MomAvatarDefinition d, float x, float y)
    {
        float W = Wid(d, y);
        float s = Mathf.Clamp(x / W, -1f, 1f);
        return -Dep(d, y) * Mathf.Sqrt(1f - s * s);
    }

    public static float Surf(MomAvatarDefinition d, float x, float y)
    {
        float z = SurfBase(d, x, y), ax = Mathf.Abs(x), ly = d.mouthLineY;
        float nr = Smooth(0.012f, -0.030f, y) * (1f - Smooth(-0.050f, -0.062f, y));
        float wN = 0.007f + 0.0075f * Smooth(-0.020f, -0.050f, y);
        z -= d.noseProtrude * nr * Mathf.Exp(-Mathf.Pow(ax / wN, 1.6f));
        z -= d.browRidge * G(y - 0.035f, 0.009f) * (1f - Smooth(0.060f, 0.085f, ax));
        z -= d.lipProtrude * G(y - (ly + 0.002f), 0.013f) * Mathf.Exp(-Mathf.Pow(x / 0.028f, 4f));
        z -= d.chinBump * G(y + 0.116f, 0.010f) * G(x, 0.016f);
        z -= 0.004f * G(y + 0.010f, 0.020f) * G(ax - 0.055f, 0.020f);
        return z;
    }

    static MomBaked Bake(MomAvatarDefinition d, MomPart p, MomHead h, Vector3 origin)
    {
        return MomMeshKit.Bake(p, (byte)h, origin, d.uvMin, d.uvMax);
    }

    // ---------------------------------------------------------------- head
    public static MomHeadMeshes BuildHead(MomAvatarDefinition d, MomHead head)
    {
        var hm = new MomHeadMeshes { head = head };
        float ly = d.mouthLineY;

        MomFaceInfo fi;
        MomPart face = BuildFace(d, out fi);
        hm.info = fi;
        MomBaked fb = Bake(d, face, head, Vector3.zero);
        hm.face = fb.ToMesh("MomFace_" + head);
        MomMorphBuilder.Build(face, fi, fb, hm.face);
        hm.lipUp = new int[fi.lipUpSrc.Length]; hm.lipLo = new int[fi.lipLoSrc.Length];
        for (int i = 0; i < hm.lipUp.Length; i++) { hm.lipUp[i] = fb.srcToBaked[fi.lipUpSrc[i]]; hm.lipLo[i] = fb.srcToBaked[fi.lipLoSrc[i]]; }

        hm.cranium = Bake(d, BuildCranium(d), head, Vector3.zero).ToMesh("MomCranium_" + head);
        MomPart shell, fringe, sides;
        BuildHair(d, out shell, out fringe, out sides);
        hm.hairShell = Bake(d, shell, head, Vector3.zero).ToMesh("MomHairShell_" + head);
        hm.hairFringe = Bake(d, fringe, head, Vector3.zero).ToMesh("MomHairFringe_" + head);
        hm.hairSides = Bake(d, sides, head, Vector3.zero).ToMesh("MomHairSides_" + head);

        MomPart frame, lenses; Vector3 eL, eR;
        BuildGlasses(d, out frame, out lenses, out eL, out eR);
        hm.frame = Bake(d, frame, head, Vector3.zero).ToMesh("MomGlassesFrame_" + head);
        hm.lenses = Bake(d, lenses, head, Vector3.zero).ToMesh("MomLenses_" + head);
        hm.eyeL = eL; hm.eyeR = eR;
        hm.brows = Bake(d, BuildBrows(d), head, Vector3.zero).ToMesh("MomBrows_" + head);
        hm.eye = Bake(d, BuildEye(), head, Vector3.zero).ToMesh("MomEye_" + head);

        hm.mouthPivot = new Vector3(0f, ly, 0f);
        Vector3 pv = hm.mouthPivot;
        hm.cavity = Bake(d, BuildCavity(d, fi), head, pv).ToMesh("MomCavity_" + head);
        hm.upperTeeth = Bake(d, BuildTeeth(d, true), head, pv).ToMesh("MomUpperTeeth_" + head);
        hm.lowerTeeth = Bake(d, BuildTeeth(d, false), head, pv).ToMesh("MomLowerTeeth_" + head);
        hm.tonguePivot = new Vector3(0f, ly - 0.009f, Surf(d, 0f, ly) + 0.036f);
        hm.tongue = Bake(d, BuildTongue(), head, hm.tonguePivot).ToMesh("MomTongue_" + head);
        return hm;
    }

    // ---- face grid with dedicated welded lip loops
    static MomPart BuildFace(MomAvatarDefinition d, out MomFaceInfo fi)
    {
        var f = new MomPart(); fi = new MomFaceInfo();
        float ly = d.mouthLineY, loOut = ly - 0.0155f, upOut = ly + 0.0124f;
        var ys = new List<float>();
        int nb = Mathf.Max(1, Mathf.RoundToInt((loOut - d.chinY) / 0.0064f));
        for (int k = 0; k < nb; k++) ys.Add(d.chinY + (loOut - d.chinY) * k / nb);
        int jLo = ys.Count; ys.Add(loOut);
        ys.Add(ly - 0.0116f); ys.Add(ly - 0.0078f); ys.Add(ly - 0.0039f);
        int jLi = ys.Count; ys.Add(ly);
        int jUi = ys.Count; ys.Add(ly);
        ys.Add(ly + 0.0031f); ys.Add(ly + 0.0062f); ys.Add(ly + 0.0093f);
        int jUo = ys.Count; ys.Add(upOut);
        int nt = Mathf.Max(1, Mathf.RoundToInt((d.crownY - upOut) / 0.0068f));
        for (int k = 1; k <= nt; k++) ys.Add(upOut + (d.crownY - upOut) * k / nt);
        int ny = ys.Count, nx = 109;
        float th0 = -d.thetaMaxDeg * Mathf.Deg2Rad;
        var th = new float[nx];
        for (int i = 0; i < nx; i++) th[i] = Mathf.Lerp(th0, -th0, i / (float)(nx - 1));
        float xl = Wid(d, ly), edge = 1e9f;
        for (int i = 0; i < nx; i++) { float ax = Mathf.Abs(xl * Mathf.Sin(th[i])); if (ax >= d.mouthHalfWeld && ax < edge) edge = ax; }

        var idx = new int[ny, nx];
        var rowOf = new List<int>();
        var up = new List<int>(); var lo = new List<int>();
        for (int j = 0; j < ny; j++)
            for (int i = 0; i < nx; i++)
            {
                bool welded = j == jUi && Mathf.Abs(xl * Mathf.Sin(th[i])) >= d.mouthHalfWeld;
                if (welded) { idx[j, i] = idx[jLi, i]; continue; }
                float x = Wid(d, ys[j]) * Mathf.Sin(th[i]);
                idx[j, i] = f.V(new Vector3(x, ys[j], Surf(d, x, ys[j])));
                rowOf.Add(j);
            }
        for (int i = 0; i < nx; i++)
            if (idx[jUi, i] != idx[jLi, i]) { up.Add(idx[jUi, i]); lo.Add(idx[jLi, i]); }
        for (int j = 0; j < ny - 1; j++)
        {
            if (j == jLi) continue; // the aperture band is deliberately not a surface
            for (int i = 0; i < nx - 1; i++)
            {
                int a = idx[j, i], b = idx[j, i + 1], c = idx[j + 1, i + 1], e = idx[j + 1, i];
                byte r = MomRegion.Skin;
                if (j >= jLo && j < jUo) r = MomRegion.Lips; // refined per triangle below
                f.Quad(a, b, c, e, r);
            }
        }
        for (int t = 0; t + 1 < f.TR.Count; t += 2) // both triangles of a quad share one decision
        {
            if (f.TR[t] != MomRegion.Lips) continue;
            Vector3 cc = Vector3.zero; for (int q = 0; q < 6; q++) cc += f.P[f.T[3 * t + q]]; cc /= 6f;
            float dy = cc.y - ly, ex, ey;
            if (dy >= 0f) { ex = cc.x / 0.030f; ey = dy / 0.0128f; } else { ex = cc.x / 0.026f; ey = -dy / 0.0160f; }
            if (ex * ex + ey * ey >= 1f) { f.TR[t] = MomRegion.Skin; f.TR[t + 1] = MomRegion.Skin; }
        }
        f.OrientMajority(p => new Vector3(p.x, p.y * 0.3f, p.z));
        fi.ly = ly; fi.mouthEdgeX = edge; fi.loOutY = loOut; fi.upOutY = upOut; fi.chinY = d.chinY; fi.jLi = jLi; fi.jUi = jUi;
        fi.rowOf = rowOf.ToArray(); fi.lipUpSrc = up.ToArray(); fi.lipLoSrc = lo.ToArray();
        return f;
    }

    static MomPart BuildCranium(MomAvatarDefinition d)
    {
        var f = new MomPart();
        var ys = new List<float>();
        for (int k = 0; k <= 36; k++) ys.Add(Mathf.Lerp(d.chinY, d.crownY, k / 36f));
        int nx = 40;
        var idx = new int[ys.Count, nx];
        for (int j = 0; j < ys.Count; j++)
            for (int i = 0; i < nx; i++)
            {
                float t = Mathf.Lerp(d.thetaMaxDeg, 360f - d.thetaMaxDeg, i / (float)(nx - 1)) * Mathf.Deg2Rad;
                float x = Wid(d, ys[j]) * Mathf.Sin(t), z = -Dep(d, ys[j]) * Mathf.Cos(t);
                idx[j, i] = f.V(new Vector3(x, ys[j], z));
            }
        for (int j = 0; j < ys.Count - 1; j++)
            for (int i = 0; i < nx - 1; i++)
                f.Quad(idx[j, i], idx[j, i + 1], idx[j + 1, i + 1], idx[j + 1, i], MomRegion.Hair);
        f.OrientMajority(p => new Vector3(p.x, 0f, p.z));
        return f;
    }

    // ---- hair
    static float HairS(MomAvatarDefinition d, float y)
    {
        if (y >= d.hairWidestY)
        {
            float t = Mathf.Clamp01((y - d.hairWidestY) / (d.hairTop - d.hairWidestY));
            return Mathf.Pow(Mathf.Max(0f, 1f - t * t), 0.4f);
        }
        float u = (d.hairWidestY - y) / 0.15f;
        return 1f - 0.07f * Mathf.Pow(u, 1.5f);
    }
    static Vector3 HairPt(MomAvatarDefinition d, float phiDeg, float y, float off)
    {
        float s = HairS(d, y), a = d.hairA * s + (s > 0.001f ? off : 0f), b = d.hairB * s + (s > 0.001f ? off : 0f);
        float ph = phiDeg * Mathf.Deg2Rad;
        float x = a * Mathf.Sin(ph), z = d.hairZ0 - b * Mathf.Cos(ph);
        x *= 1f - d.tipPull * Smooth(-0.02f, -0.11f, y);
        return new Vector3(x, y, z);
    }

    static void BuildHair(MomAvatarDefinition d, out MomPart shell, out MomPart fringe, out MomPart sides)
    {
        Func<Vector3, Vector3> outward = p => p - new Vector3(0f, 0.04f, d.hairZ0);
        // shell: dome + everything above the bottom cut, dome rows by superellipse angle
        shell = new MomPart();
        int nPhi = 72, R = 12;
        float tb = Mathf.Clamp01((d.hairShellBottom - d.hairWidestY) / (d.hairTop - d.hairWidestY));
        float psiB = Mathf.Asin(tb), psiE = 1.45f;
        var ring = new int[R + 1, nPhi];
        for (int k = 0; k <= R; k++)
        {
            float psi = Mathf.Lerp(psiB, psiE, k / (float)R);
            float y = d.hairWidestY + (d.hairTop - d.hairWidestY) * Mathf.Sin(psi);
            for (int i = 0; i < nPhi; i++) ring[k, i] = shell.V(HairPt(d, -180f + 360f * i / nPhi, y, 0f));
        }
        int pole = shell.V(new Vector3(0f, d.hairTop, d.hairZ0));
        for (int k = 0; k < R; k++)
            for (int i = 0; i < nPhi; i++)
                shell.Quad(ring[k, i], ring[k, (i + 1) % nPhi], ring[k + 1, (i + 1) % nPhi], ring[k + 1, i], MomRegion.Hair);
        for (int i = 0; i < nPhi; i++) shell.Tri(ring[R, i], ring[R, (i + 1) % nPhi], pole, MomRegion.Hair);
        shell.OrientMajority(outward); shell.Thicken(d.hairThick);

        // fringe: blunt, with a few cut strands (notches)
        fringe = new MomPart();
        float fh = d.fringeHalfDeg; int nc = Mathf.RoundToInt(fh * 2f) + 1, nr = 6;
        float[] nc0 = { -34f, -15f, 18f, 37f }, nd = { 0.020f, 0.014f, 0.017f, 0.012f };
        var fi = new int[nr + 1, nc];
        for (int i = 0; i < nc; i++)
        {
            float phi = -fh + 2f * fh * i / (nc - 1), notch = 0f;
            for (int q = 0; q < nc0.Length; q++) notch = Mathf.Max(notch, nd[q] * Mathf.Max(0f, 1f - Mathf.Abs(phi - nc0[q]) / 1.6f));
            float yb = d.fringeBottom + notch;
            for (int k = 0; k <= nr; k++) fi[k, i] = fringe.V(HairPt(d, phi, Mathf.Lerp(d.hairShellBottom + 0.004f, yb, k / (float)nr), 0.0015f));
        }
        for (int k = 0; k < nr; k++) for (int i = 0; i < nc - 1; i++) fringe.Quad(fi[k, i], fi[k, i + 1], fi[k + 1, i + 1], fi[k + 1, i], MomRegion.Hair);
        fringe.OrientMajority(outward); fringe.Thicken(d.hairThick);

        // pointed side sections + back of the bob
        sides = new MomPart();
        var A = new List<float>();
        for (float a = fh; a <= fh + 4.01f; a += 1f) A.Add(a);
        for (float a = fh + 8f; a < 180f; a += 6f) A.Add(a);
        A.Add(180f);
        var phis = new List<float>();
        for (int i = 0; i < A.Count; i++) phis.Add(A[i]);
        for (int i = A.Count - 2; i >= 0; i--) phis.Add(360f - A[i]);
        int rows = 14;
        var si = new int[rows, phis.Count];
        for (int i = 0; i < phis.Count; i++)
        {
            float a = phis[i] > 180f ? 360f - phis[i] : phis[i], yb;
            if (a <= fh + 0.001f) yb = d.fringeBottom + 0.008f;
            else if (a <= fh + 4.01f) yb = Mathf.Lerp(d.fringeBottom + 0.008f, d.bobTipY, (a - fh) / 4f);
            else yb = Mathf.Lerp(d.bobTipY, d.bobBackY, (a - (fh + 4f)) / (180f - (fh + 4f)));
            for (int k = 0; k < rows; k++) si[k, i] = sides.V(HairPt(d, phis[i], Mathf.Lerp(d.hairShellBottom + 0.004f, yb, k / (float)(rows - 1)), 0.0015f));
        }
        for (int k = 0; k < rows - 1; k++) for (int i = 0; i < phis.Count - 1; i++) sides.Quad(si[k, i], si[k, i + 1], si[k + 1, i + 1], si[k + 1, i], MomRegion.Hair);
        sides.OrientMajority(outward); sides.Thicken(d.hairThick);
    }

    // ---- glasses
    static readonly Vector2[] LensCtrl =
    {
        new Vector2(0.010f, 0.017f), new Vector2(0.030f, 0.024f), new Vector2(0.054f, 0.031f), new Vector2(0.076f, 0.038f),
        new Vector2(0.074f, 0.028f), new Vector2(0.064f, 0.012f), new Vector2(0.050f, 0.000f), new Vector2(0.034f, -0.005f),
        new Vector2(0.020f, -0.002f), new Vector2(0.012f, 0.005f)
    };

    static Vector2[] LensOutline(int per)
    {
        int n = LensCtrl.Length; var o = new Vector2[n * per];
        for (int s = 0; s < n; s++)
        {
            Vector2 p0 = LensCtrl[(s + n - 1) % n], p1 = LensCtrl[s], p2 = LensCtrl[(s + 1) % n], p3 = LensCtrl[(s + 2) % n];
            for (int k = 0; k < per; k++)
            {
                float t = k / (float)per;
                o[s * per + k] = 0.5f * ((2f * p1) + (-p0 + p2) * t + (2f * p0 - 5f * p1 + 4f * p2 - p3) * t * t + (-p0 + 3f * p1 - 3f * p2 + p3) * t * t * t);
            }
        }
        return o;
    }

    static void AddStrip(MomPart part, Vector3[] a, Vector3[] b, byte r, Func<Vector3, Vector3> hint)
    {
        int t0 = part.TR.Count, n = a.Length;
        var ia = new int[n]; var ib = new int[n];
        for (int i = 0; i < n; i++) { ia[i] = part.V(a[i]); ib[i] = part.V(b[i]); }
        for (int i = 0; i < n; i++) { int j = (i + 1) % n; part.Quad(ia[i], ia[j], ib[j], ib[i], r); }
        part.OrientRange(t0, hint);
    }

    static void AddSweep(MomPart part, Vector3[] path, float hw, float hh, byte r)
    {
        int n = path.Length;
        var c = new Vector3[4][];
        for (int q = 0; q < 4; q++) c[q] = new Vector3[n];
        for (int i = 0; i < n; i++)
        {
            Vector3 t = (path[Mathf.Min(i + 1, n - 1)] - path[Mathf.Max(i - 1, 0)]).normalized;
            Vector3 side = Vector3.Cross(Vector3.up, t).normalized, up = Vector3.up;
            c[0][i] = path[i] + side * hw + up * hh; c[1][i] = path[i] + side * hw - up * hh;
            c[2][i] = path[i] - side * hw - up * hh; c[3][i] = path[i] - side * hw + up * hh;
        }
        Func<Vector3, Vector3> hint = p =>
        {
            float best = 1e9f; Vector3 bp = path[0];
            for (int i = 0; i < n; i++) { float m = (path[i] - p).sqrMagnitude; if (m < best) { best = m; bp = path[i]; } }
            return p - bp;
        };
        for (int q = 0; q < 4; q++)
        {
            int t0 = part.TR.Count; int q2 = (q + 1) % 4;
            var ia = new int[n]; var ib = new int[n];
            for (int i = 0; i < n; i++) { ia[i] = part.V(c[q][i]); ib[i] = part.V(c[q2][i]); }
            for (int i = 0; i < n - 1; i++) part.Quad(ia[i], ia[i + 1], ib[i + 1], ib[i], r);
            part.OrientRange(t0, hint);
        }
    }

    static void BuildGlasses(MomAvatarDefinition d, out MomPart frame, out MomPart lenses, out Vector3 eyeL, out Vector3 eyeR)
    {
        frame = new MomPart(); lenses = new MomPart();
        Vector2[] ol = LensOutline(8); int n = ol.Length;
        float clear = d.glassesClear;
        Func<float, float, float> zf = (x, y) => SurfBase(d, x, y) - clear - 0.003f;
        eyeL = eyeR = Vector3.zero;
        for (int sgn = -1; sgn <= 1; sgn += 2)
        {
            var Q = new Vector3[n]; var Rr = new Vector3[n]; var Qb = new Vector3[n]; var Rb = new Vector3[n];
            Vector2 cen = Vector2.zero; for (int i = 0; i < n; i++) cen += ol[i]; cen /= n;
            for (int i = 0; i < n; i++)
            {
                Vector2 t = (ol[(i + 1) % n] - ol[(i + n - 1) % n]).normalized, nrm = new Vector2(-t.y, t.x);
                float th = d.frameThick + 0.004f * Smooth(0.050f, 0.076f, ol[i].x) * Smooth(0.015f, 0.035f, ol[i].y);
                Vector2 o = ol[i] + nrm * th;
                float qx = sgn * ol[i].x, rx = sgn * o.x;
                Q[i] = new Vector3(qx, ol[i].y, zf(qx, ol[i].y)); Rr[i] = new Vector3(rx, o.y, zf(rx, o.y));
                Qb[i] = Q[i] + new Vector3(0, 0, d.frameDepth); Rb[i] = Rr[i] + new Vector3(0, 0, d.frameDepth);
            }
            Vector3 lc = new Vector3(sgn * cen.x, cen.y, 0f);
            AddStrip(frame, Q, Rr, MomRegion.Frame, p => new Vector3(0, 0, -1));
            AddStrip(frame, Rr, Rb, MomRegion.Frame, p => new Vector3(p.x - lc.x, p.y - lc.y, 0f));
            AddStrip(frame, Qb, Q, MomRegion.Frame, p => new Vector3(lc.x - p.x, lc.y - p.y, 0f));
            // lens: dark dish, slightly recessed behind the frame front
            int cv = lenses.V(new Vector3(lc.x, lc.y, zf(lc.x, lc.y) + 0.002f));
            int K = 3; var ring = new int[K, n];
            for (int k = 0; k < K; k++)
                for (int i = 0; i < n; i++)
                {
                    Vector2 p2 = Vector2.Lerp(new Vector2(cen.x, cen.y), ol[i], (k + 1) / (float)K);
                    float px = sgn * p2.x;
                    ring[k, i] = lenses.V(new Vector3(px, p2.y, zf(px, p2.y) + 0.002f));
                }
            int t0 = lenses.TR.Count;
            for (int i = 0; i < n; i++) lenses.Tri(cv, ring[0, (i + 1) % n], ring[0, i], MomRegion.Lens);
            for (int k = 0; k < K - 1; k++) for (int i = 0; i < n; i++) { int j = (i + 1) % n; lenses.Quad(ring[k, i], ring[k, j], ring[k + 1, j], ring[k + 1, i], MomRegion.Lens); }
            lenses.OrientRange(t0, p => new Vector3(0, 0, -1));
            Vector3 eye = new Vector3(lc.x + sgn * 0.002f, lc.y - 0.002f, zf(lc.x, lc.y) + 0.002f - 0.0008f);
            if (sgn < 0) eyeL = eye; else eyeR = eye;
            // temple arm
            var arm = new List<Vector3>();
            float yA = 0.036f, Wa = Wid(d, yA) + 0.004f;
            float thA = Mathf.Asin(Mathf.Clamp01(0.078f / Wa));
            for (int k = 0; k <= 8; k++)
            {
                float t = Mathf.Lerp(thA, 2.0f, k / 8f);
                float x = sgn * Wa * Mathf.Sin(t), z = -Dep(d, yA) * Mathf.Cos(t) - clear * (1f - k / 8f);
                arm.Add(new Vector3(x, yA, z));
            }
            AddSweep(frame, arm.ToArray(), 0.0017f, 0.0022f, MomRegion.Frame);
        }
        // bridge over the nose
        var br = new List<Vector3>();
        for (int k = 0; k <= 8; k++)
        {
            float x = Mathf.Lerp(-0.0125f, 0.0125f, k / 8f), y = 0.0215f + 0.003f * (1f - (x / 0.0125f) * (x / 0.0125f));
            br.Add(new Vector3(x, y, zf(x, y) + 0.003f));
        }
        AddSweep(frame, br.ToArray(), 0.003f, 0.0032f, MomRegion.Frame);
    }

    // ---- brows (region 5)
    static MomPart BuildBrows(MomAvatarDefinition d)
    {
        var b = new MomPart();
        Vector3[] ctrl = { new Vector3(0.009f, 0.046f, 0.0075f), new Vector3(0.022f, 0.0515f, 0.009f), new Vector3(0.040f, 0.0595f, 0.010f),
            new Vector3(0.058f, 0.0635f, 0.0085f), new Vector3(0.074f, 0.0585f, 0.0050f), new Vector3(0.084f, 0.0480f, 0.0015f) };
        int per = 4, n = (ctrl.Length - 1) * per + 1;
        var pts = new Vector3[n];
        for (int s = 0; s < ctrl.Length - 1; s++)
        {
            Vector3 p0 = ctrl[Mathf.Max(s - 1, 0)], p1 = ctrl[s], p2 = ctrl[s + 1], p3 = ctrl[Mathf.Min(s + 2, ctrl.Length - 1)];
            for (int k = 0; k < per; k++)
            {
                float t = k / (float)per;
                pts[s * per + k] = 0.5f * ((2f * p1) + (-p0 + p2) * t + (2f * p0 - 5f * p1 + 4f * p2 - p3) * t * t + (-p0 + 3f * p1 - 3f * p2 + p3) * t * t * t);
            }
        }
        pts[n - 1] = ctrl[ctrl.Length - 1];
        for (int sgn = -1; sgn <= 1; sgn += 2)
        {
            var top = new int[n]; var bot = new int[n];
            for (int i = 0; i < n; i++)
            {
                float x = sgn * pts[i].x, h = pts[i].z * 0.5f;
                top[i] = b.V(new Vector3(x, pts[i].y + h, Surf(d, x, pts[i].y + h) - 0.003f));
                bot[i] = b.V(new Vector3(x, pts[i].y - h, Surf(d, x, pts[i].y - h) - 0.003f));
            }
            for (int i = 0; i < n - 1; i++) b.Quad(top[i], top[i + 1], bot[i + 1], bot[i], MomRegion.Brows);
        }
        b.OrientMajority(p => new Vector3(0, 0, -1));
        b.Thicken(0.003f);
        return b;
    }

    static MomPart BuildEye()
    {
        var e = new MomPart(); int c = e.V(Vector3.zero); int seg = 14; var r = new int[seg];
        for (int i = 0; i < seg; i++) { float a = i * 2f * Mathf.PI / seg; r[i] = e.V(new Vector3(0.0066f * Mathf.Cos(a), 0.0048f * Mathf.Sin(a), 0f)); }
        for (int i = 0; i < seg; i++) e.Tri(c, r[i], r[(i + 1) % seg], MomRegion.Eyes);
        e.OrientEach(p => new Vector3(0, 0, -1));
        return e;
    }

    // ---- mouth interior (pivot-local; y: +0.4 .. -1, scaled by the pose controller)
    static MomPart BuildCavity(MomAvatarDefinition d, MomFaceInfo fi)
    {
        var c = new MomPart();
        float ly = d.mouthLineY, xe = fi.mouthEdgeX + 0.004f;
        int K = 9; float yT = 0.4f, yB = -1f;
        float zb = Surf(d, 0f, ly) + 0.045f;
        var zf = new float[K]; var xs = new float[K];
        for (int k = 0; k < K; k++) { xs[k] = Mathf.Lerp(-xe, xe, k / (float)(K - 1)); zf[k] = Surf(d, xs[k], ly) + 0.003f; }
        const float tp = 0.55f; // the bottom of the pocket is narrower so it stays inside the chin when the jaw drops
        for (int k = 0; k < K - 1; k++)
        {
            c.Quad(c.V(new Vector3(xs[k], yT, zf[k])), c.V(new Vector3(xs[k + 1], yT, zf[k + 1])), c.V(new Vector3(xs[k + 1], yT, zb)), c.V(new Vector3(xs[k], yT, zb)), MomRegion.MouthInterior);
            c.Quad(c.V(new Vector3(xs[k] * tp, yB, zf[k])), c.V(new Vector3(xs[k + 1] * tp, yB, zf[k + 1])), c.V(new Vector3(xs[k + 1] * tp, yB, zb)), c.V(new Vector3(xs[k] * tp, yB, zb)), MomRegion.MouthInterior);
            c.Quad(c.V(new Vector3(xs[k], yT, zb)), c.V(new Vector3(xs[k + 1], yT, zb)), c.V(new Vector3(xs[k + 1] * tp, yB, zb)), c.V(new Vector3(xs[k] * tp, yB, zb)), MomRegion.MouthInterior);
        }
        for (int s = 0; s < 2; s++)
        {
            int k = s == 0 ? 0 : K - 1;
            c.Quad(c.V(new Vector3(xs[k], yT, zf[k])), c.V(new Vector3(xs[k] * tp, yB, zf[k])), c.V(new Vector3(xs[k] * tp, yB, zb)), c.V(new Vector3(xs[k], yT, zb)), MomRegion.MouthInterior);
        }
        Vector3 inner = new Vector3(0f, -0.3f, (zf[K / 2] + zb) * 0.5f);
        c.OrientEach(p => inner - p);
        return c;
    }

    static MomPart BuildTeeth(MomAvatarDefinition d, bool upper)
    {
        var t = new MomPart(); float ly = d.mouthLineY; int K = 11; float hx = 0.019f;
        var top = new int[K]; var bot = new int[K];
        for (int k = 0; k < K; k++)
        {
            float x = Mathf.Lerp(-hx, hx, k / (float)(K - 1)), q = (x / hx) * (x / hx);
            float z = Surf(d, x, ly) + (upper ? 0.006f : 0.009f);
            float yt = upper ? 0.012f : 0.002f, yb = upper ? -0.0075f + 0.0012f * q : -0.010f;
            top[k] = t.V(new Vector3(x, yt, z)); bot[k] = t.V(new Vector3(x, yb, z));
        }
        for (int k = 0; k < K - 1; k++) t.Quad(top[k], top[k + 1], bot[k + 1], bot[k], MomRegion.Teeth);
        t.OrientMajority(p => new Vector3(0, 0, -1));
        t.Thicken(0.003f);
        return t;
    }

    static MomPart BuildTongue()
    {
        var t = new MomPart(); int U = 7, V = 7; var g = new int[V + 1, U + 1];
        for (int v = 0; v <= V; v++)
        {
            float fv = v / (float)V, hw = 0.011f * Mathf.Sqrt(Mathf.Max(0.01f, 1f - Mathf.Pow(fv, 2.4f)));
            for (int u = 0; u <= U; u++)
            {
                float s = 2f * u / U - 1f;
                g[v, u] = t.V(new Vector3(hw * s, 0.0015f * (1f - s * s), -fv * 0.024f));
            }
        }
        for (int v = 0; v < V; v++) for (int u = 0; u < U; u++) t.Quad(g[v, u], g[v, u + 1], g[v + 1, u + 1], g[v + 1, u], MomRegion.Tongue);
        t.OrientMajority(p => Vector3.up);
        t.Thicken(0.005f);
        return t;
    }

    // ---------------------------------------------------------------- bust (one continuous SDF surface)
    static float SMin(float a, float b, float k)
    {
        float h = Mathf.Clamp01(0.5f + 0.5f * (b - a) / k);
        return Mathf.Lerp(b, a, h) - k * h * (1f - h);
    }
    static float Capsule(Vector3 p, Vector3 a, Vector3 b, float r)
    {
        Vector3 pa = p - a, ba = b - a; float h = Mathf.Clamp01(Vector3.Dot(pa, ba) / Vector3.Dot(ba, ba));
        return (pa - ba * h).magnitude - r;
    }
    static readonly Vector3 TorsoC = new Vector3(0f, -0.30f, 0.02f), TorsoR = new Vector3(0.34f, 0.20f, 0.12f);
    static float TorsoSdf(Vector3 p)
    {
        float P = 3f;
        float k = Mathf.Pow(Mathf.Pow(Mathf.Abs((p.x - TorsoC.x) / TorsoR.x), P) + Mathf.Pow(Mathf.Abs((p.y - TorsoC.y) / TorsoR.y), P) + Mathf.Pow(Mathf.Abs((p.z - TorsoC.z) / TorsoR.z), P), 1f / P);
        return Mathf.Max((k - 1f) * 0.12f, -(p.y + 0.40f));
    }
    static float TorsoTop(float x) { float q = Mathf.Pow(Mathf.Abs(x) / TorsoR.x, 3f); return TorsoC.y + TorsoR.y * Mathf.Pow(Mathf.Max(0f, 1f - q), 1f / 3f); }

    public static Mesh BuildBust(MomAvatarDefinition d)
    {
        MomHead[] hs = { MomHead.Left, MomHead.Center, MomHead.Right };
        var tops = new Vector3[3]; var bots = new Vector3[3];
        for (int i = 0; i < 3; i++)
        {
            Vector3 r = d.HeadRoot(hs[i]);
            tops[i] = r + new Vector3(0f, -0.01f, 0f);
            bots[i] = new Vector3(r.x, -0.30f, r.z);
        }
        Func<Vector3, float> neckOnly = p =>
        {
            float m = 1e9f;
            for (int i = 0; i < 3; i++) m = Mathf.Min(m, Capsule(p, tops[i], bots[i], d.neckRadius));
            return m;
        };
        Func<Vector3, float> sdf = p => SMin(TorsoSdf(p), neckOnly(p), 0.045f);

        float h = 0.006f;
        Vector3 mn = new Vector3(-0.42f, -0.64f, -0.17f), mx = new Vector3(0.42f, 0.03f, 0.21f);
        int nx = Mathf.CeilToInt((mx.x - mn.x) / h) + 1, ny = Mathf.CeilToInt((mx.y - mn.y) / h) + 1, nz = Mathf.CeilToInt((mx.z - mn.z) / h) + 1;
        var F = new float[nx * ny * nz];
        Func<int, int, int, int> gi = (i, j, k) => (k * ny + j) * nx + i;
        for (int k = 0; k < nz; k++) for (int j = 0; j < ny; j++) for (int i = 0; i < nx; i++)
            F[gi(i, j, k)] = sdf(mn + new Vector3(i * h, j * h, k * h));
        var part = new MomPart();
        int cx = nx - 1, cy = ny - 1, cz = nz - 1;
        var cell = new int[cx * cy * cz];
        for (int c = 0; c < cell.Length; c++) cell[c] = -1;
        Func<int, int, int, int> ci = (i, j, k) => (k * cy + j) * cx + i;
        int[,] co = { { 0, 0, 0 }, { 1, 0, 0 }, { 1, 1, 0 }, { 0, 1, 0 }, { 0, 0, 1 }, { 1, 0, 1 }, { 1, 1, 1 }, { 0, 1, 1 } };
        int[,] ed = { { 0, 1 }, { 1, 2 }, { 2, 3 }, { 3, 0 }, { 4, 5 }, { 5, 6 }, { 6, 7 }, { 7, 4 }, { 0, 4 }, { 1, 5 }, { 2, 6 }, { 3, 7 } };
        var v8 = new float[8];
        for (int k = 0; k < cz; k++) for (int j = 0; j < cy; j++) for (int i = 0; i < cx; i++)
        {
            int neg = 0;
            for (int q = 0; q < 8; q++) { v8[q] = F[gi(i + co[q, 0], j + co[q, 1], k + co[q, 2])]; if (v8[q] < 0f) neg++; }
            if (neg == 0 || neg == 8) continue;
            Vector3 sum = Vector3.zero; int cnt = 0;
            for (int e = 0; e < 12; e++)
            {
                int a = ed[e, 0], b = ed[e, 1];
                if ((v8[a] < 0f) == (v8[b] < 0f)) continue;
                float t = v8[a] / (v8[a] - v8[b]);
                Vector3 pa = new Vector3(co[a, 0], co[a, 1], co[a, 2]), pb = new Vector3(co[b, 0], co[b, 1], co[b, 2]);
                sum += Vector3.Lerp(pa, pb, t); cnt++;
            }
            sum /= cnt;
            cell[ci(i, j, k)] = part.V(mn + new Vector3((i + sum.x) * h, (j + sum.y) * h, (k + sum.z) * h));
        }
        Func<Vector3, Vector3> grad = p =>
        {
            float e = 0.003f;
            return new Vector3(sdf(p + new Vector3(e, 0, 0)) - sdf(p - new Vector3(e, 0, 0)), sdf(p + new Vector3(0, e, 0)) - sdf(p - new Vector3(0, e, 0)), sdf(p + new Vector3(0, 0, e)) - sdf(p - new Vector3(0, 0, e)));
        };
        Action<int, int, int, int> emit = (a, b, c, e) =>
        {
            if (a < 0 || b < 0 || c < 0 || e < 0) return;
            Vector3 cen = (part.P[a] + part.P[b] + part.P[c] + part.P[e]) * 0.25f;
            part.Quad(a, b, c, e, BustRegion(d, tops, cen, neckOnly, sdf));
        };
        for (int k = 1; k < cz; k++) for (int j = 1; j < cy; j++) for (int i = 0; i < cx; i++)
            if ((F[gi(i, j, k)] < 0f) != (F[gi(i + 1, j, k)] < 0f)) emit(cell[ci(i, j, k)], cell[ci(i, j - 1, k)], cell[ci(i, j - 1, k - 1)], cell[ci(i, j, k - 1)]);
        for (int k = 1; k < cz; k++) for (int j = 0; j < cy; j++) for (int i = 1; i < cx; i++)
            if ((F[gi(i, j, k)] < 0f) != (F[gi(i, j + 1, k)] < 0f)) emit(cell[ci(i, j, k)], cell[ci(i - 1, j, k)], cell[ci(i - 1, j, k - 1)], cell[ci(i, j, k - 1)]);
        for (int k = 0; k < cz; k++) for (int j = 1; j < cy; j++) for (int i = 1; i < cx; i++)
            if ((F[gi(i, j, k)] < 0f) != (F[gi(i, j, k + 1)] < 0f)) emit(cell[ci(i, j, k)], cell[ci(i - 1, j, k)], cell[ci(i - 1, j - 1, k)], cell[ci(i, j - 1, k)]);
        part.OrientEach(p => grad(p));
        for (int i = 0; i < 3; i++) AddCollar(part, sdf, tops[i], TorsoTop(tops[i].x) + 0.010f);
        // uv0: 0..1 across the bust, u right, v up
        Vector3 lo = new Vector3(1e9f, 1e9f, 1e9f), hi = -lo;
        foreach (Vector3 p in part.P) { lo = Vector3.Min(lo, p); hi = Vector3.Max(hi, p); }
        MomBaked bk = MomMeshKit.Bake(part, 0, Vector3.zero, new Vector2(lo.x, lo.y), new Vector2(hi.x, hi.y));
        return bk.ToMesh("MomBust");
    }

    static void AddCollar(MomPart part, Func<Vector3, float> sdf, Vector3 axis, float y)
    {
        float lo = 0.01f, hi = 0.11f; Vector3 c = new Vector3(axis.x, y, axis.z);
        for (int it = 0; it < 30; it++) { float m = 0.5f * (lo + hi); if (sdf(c + new Vector3(0, 0, -m)) < 0f) lo = m; else hi = m; }
        float R = lo + 0.001f, r = 0.0085f; int nu = 40, nv = 8;
        int t0 = part.TR.Count; var g = new int[nu, nv];
        for (int u = 0; u < nu; u++)
            for (int v = 0; v < nv; v++)
            {
                float a = u * 2f * Mathf.PI / nu, b = v * 2f * Mathf.PI / nv;
                g[u, v] = part.V(c + new Vector3(Mathf.Cos(a) * (R + r * Mathf.Cos(b)), r * 0.8f * Mathf.Sin(b), Mathf.Sin(a) * (R + r * Mathf.Cos(b))));
            }
        for (int u = 0; u < nu; u++) for (int v = 0; v < nv; v++)
            part.Quad(g[u, v], g[(u + 1) % nu, v], g[(u + 1) % nu, (v + 1) % nv], g[u, (v + 1) % nv], MomRegion.Accent);
        for (int t = t0; t < part.TR.Count; t++)
        {
            Vector3 a = part.P[part.T[3 * t]], b = part.P[part.T[3 * t + 1]], d = part.P[part.T[3 * t + 2]], cen = (a + b + d) / 3f;
            Vector2 rad = new Vector2(cen.x - c.x, cen.z - c.z).normalized;
            Vector3 core = c + new Vector3(rad.x * R, 0f, rad.y * R);
            if (Vector3.Dot(MomPart.Cross(a, b, d), cen - core) < 0f) { int x = part.T[3 * t + 1]; part.T[3 * t + 1] = part.T[3 * t + 2]; part.T[3 * t + 2] = x; }
        }
    }

    static byte BustRegion(MomAvatarDefinition d, Vector3[] tops, Vector3 p, Func<Vector3, float> neckOnly, Func<Vector3, float> sdf)
    {
        for (int i = 0; i < 3; i++)
        {
            float dx = p.x - tops[i].x, dz = p.z - tops[i].z;
            if (dx * dx + dz * dz < 0.07f * 0.07f && p.y > TorsoTop(tops[i].x) + 0.012f) return MomRegion.Skin;
        }
        return MomRegion.Torso;
    }
}
