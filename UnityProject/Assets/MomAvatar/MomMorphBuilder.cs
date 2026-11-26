using System;
using UnityEngine;

/// <summary>Per-shape numbers shared by the face blendshapes AND the pose controller (teeth, tongue, cavity),
/// so every mouth component follows the same pose. All values at weight 1, metres in head frame.</summary>
public struct MomShapeParams
{
    public float lower;      // lower inner lip / jaw drop
    public float upper;      // upper inner lip rise
    public float widthScale; // mouth corner spread (1 = none)
    public float protrude;   // lips toward the viewer
    public float lowerBack;  // lower lip pulled back (FV)
    public float thin;       // lips pressed thinner (MBP)
    public float tongueRot;  // degrees, tongue tip raise
    public MomShapeParams(float lo, float up, float ws, float pr, float back, float thn, float tr)
    { lower = lo; upper = up; widthScale = ws; protrude = pr; lowerBack = back; thin = thn; tongueRot = tr; }
}

public static class MomMouthTable
{
    public const int ShapeCount = 9;
    public static readonly MomShapeParams[] S = new MomShapeParams[ShapeCount]
    {
        new MomShapeParams(0f,     0f,     1f,    0f,     0f,     0f,   0f),  // REST (zero deltas)
        new MomShapeParams(0f,     0f,     0.97f, 0f,     0f,     0.30f,0f),  // MBP
        new MomShapeParams(0.010f, 0.003f, 1.20f, 0f,     0f,     0f,   0f),  // NARROW_EE_TEETH
        new MomShapeParams(0.030f, 0.004f, 1.06f, 0f,     0f,     0f,   0f),  // OPEN_EH
        new MomShapeParams(0.046f, 0.006f, 0.98f, 0f,     0f,     0f,   0f),  // OPEN_AA
        new MomShapeParams(0.034f, 0.006f, 0.78f, 0.010f, 0f,     0f,   0f),  // ROUND_O
        new MomShapeParams(0.012f, 0.004f, 0.58f, 0.016f, 0f,     0f,   0f),  // PUCKER_UW
        new MomShapeParams(0.0085f,0.012f, 1.02f, 0f,     0.004f, 0f,   0f),  // FV
        new MomShapeParams(0.026f, 0.003f, 1.08f, 0f,     0f,     0f,   38f), // L
    };
    public const int Smile = 9, BrowRaise = 10; // blendshape indices after the nine speech shapes
    public const float TongueFollowsJaw = 0.5f;
}

public static class MomMorphBuilder
{
    static float Smooth(float a, float b, float x) { float t = Mathf.Clamp01((x - a) / (b - a)); return t * t * (3f - 2f * t); }
    static float G(float v, float s) { return Mathf.Exp(-(v * v) / (s * s)); }

    /// <summary>Delta of one speech shape at weight 1 for a rest vertex. j = grid row of the vertex.</summary>
    public static Vector3 SpeechDelta(MomShapeParams sp, Vector3 p, int j, MomFaceInfo fi)
    {
        float x = p.x, y = p.y, ly = fi.ly, me = fi.mouthEdgeX;
        float u = Mathf.Clamp01(1f - (x / me) * (x / me));
        float pIn = Mathf.Pow(u, 0.7f);
        float wide = G(x, 1.5f * me);
        bool inner = j == fi.jLi || j == fi.jUi;
        float px = inner ? pIn : Mathf.Max(pIn, wide);
        var d = Vector3.zero;
        if (y < ly - 1e-6f || j == fi.jLi)
        {
            float fL = y >= fi.loOutY ? 1f : Mathf.Lerp(1f, 0.85f, (fi.loOutY - y) / (fi.loOutY - fi.chinY));
            d.y -= sp.lower * px * fL;
            d.z += sp.lowerBack * px * fL;
        }
        else if (y > ly + 1e-6f || j == fi.jUi)
        {
            float fU = y <= fi.upOutY ? 1f : 1f - Smooth(fi.upOutY, ly + 0.045f, y);
            d.y += sp.upper * px * fU;
        }
        d.x += x * (sp.widthScale - 1f) * G(x, 0.045f) * G(y - ly, 0.02f);
        d.z -= sp.protrude * G(y - ly, 0.018f) * G(x, 0.035f);
        if (!inner && y >= fi.loOutY - 1e-6f && y <= fi.upOutY + 1e-6f) d.y -= (y - ly) * sp.thin * G(x, 0.04f);
        return d;
    }

    public static Vector3 SmileDelta(Vector3 p, MomFaceInfo fi)
    {
        float x = p.x, y = p.y, ly = fi.ly, ax = Mathf.Abs(x);
        float corner = G(ax - 0.028f, 0.016f) * G(y - ly, 0.022f);
        float cheek = G(ax - 0.060f, 0.020f) * G(y + 0.030f, 0.030f);
        return new Vector3(x * 0.10f * G(x, 0.05f) * G(y - ly, 0.02f), 0.010f * corner + 0.004f * cheek, 0f);
    }

    public static Vector3 BrowRaiseDelta(Vector3 p)
    {
        return new Vector3(0f, 0.004f * G(p.y - 0.04f, 0.02f) * (1f - Smooth(0.05f, 0.088f, Mathf.Abs(p.x))), 0f);
    }

    /// <summary>Adds the 11 blendshapes (9 speech in MomShape order, then smile, browRaise) at frame weight 100.</summary>
    public static void Build(MomPart face, MomFaceInfo fi, MomBaked baked, Mesh mesh)
    {
        int n = face.P.Count;
        Vector3[] restN = MomMeshKit.Normals(face.P, face.T);
        string[] names = { "REST", "MBP", "NARROW_EE_TEETH", "OPEN_EH", "OPEN_AA", "ROUND_O", "PUCKER_UW", "FV", "L", "smile", "browRaise" };
        for (int s = 0; s < names.Length; s++)
        {
            var dp = new Vector3[n];
            if (s != 0)
                for (int v = 0; v < n; v++)
                {
                    Vector3 p = face.P[v];
                    if (s < MomMouthTable.ShapeCount) dp[v] = SpeechDelta(MomMouthTable.S[s], p, fi.rowOf[v], fi);
                    else if (s == MomMouthTable.Smile) dp[v] = SmileDelta(p, fi);
                    else dp[v] = BrowRaiseDelta(p);
                }
            var def = new Vector3[n];
            for (int v = 0; v < n; v++) def[v] = face.P[v] + dp[v];
            Vector3[] defN = MomMeshKit.Normals(def, face.T);
            int bc = baked.pos.Length;
            var bp = new Vector3[bc]; var bn = new Vector3[bc];
            for (int b = 0; b < bc; b++)
            {
                int src = baked.bakedToSrc[b];
                bp[b] = dp[src]; bn[b] = defN[src] - restN[src];
            }
            mesh.AddBlendShapeFrame(names[s], 100f, bp, bn, new Vector3[bc]);
        }
    }
}
