using System;
using System.Collections.Generic;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;

/// <summary>Batch evidence for the MOM avatar geometry lane. Gate1() / Gate2() are -executeMethod entry points.</summary>
public static class MomAvatarCapture
{
    const float Fov = 22f;
    static string Root { get { return Path.GetFullPath(Path.Combine(Application.dataPath, "../../production/mom-avatar/evidence")); } }

    public static void Gate1() { Run("gate1", Gate1Impl); }
    public static void Gate2() { Run("gate2", Gate2Impl); }

    static void Run(string gate, Func<string, bool> body)
    {
        string dir = Path.Combine(Root, gate);
        bool ok = false;
        try { Directory.CreateDirectory(dir); ok = body(dir); }
        catch (Exception e) { Debug.LogError("MomAvatarCapture " + gate + " exception: " + e); File.WriteAllText(Path.Combine(dir, "FAILED.txt"), e.ToString()); }
        Debug.Log("MomAvatarCapture " + gate + (ok ? " PASS" : " FAIL"));
        EditorApplication.Exit(ok ? 0 : 1);
    }

    // ------------------------------------------------------------------ scene / camera
    static MomAvatar NewScene(out Camera cam)
    {
        EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
        MomAvatar av = MomAvatar.Build(); curAv = av;
        var cg = new GameObject("CaptureCamera");
        cam = cg.AddComponent<Camera>();
        cam.clearFlags = CameraClearFlags.SolidColor; cam.backgroundColor = new Color(0.5f, 0.5f, 0.5f, 1f);
        cam.cullingMask = 1 << MomAvatar.Layer; cam.fieldOfView = Fov; cam.nearClipPlane = 0.05f; cam.farClipPlane = 20f; cam.enabled = false;
        return av;
    }

    static void Aim(Camera cam, Vector3 centre, float halfH, float halfW, float aspect)
    {
        float t = Mathf.Tan(Fov * 0.5f * Mathf.Deg2Rad);
        float dist = Mathf.Max(halfH / t, halfW / (t * aspect));
        cam.transform.position = new Vector3(centre.x, centre.y, centre.z - dist);
        cam.transform.rotation = Quaternion.identity;
    }

    static void FrameFull(Camera cam, MomAvatar av, float aspect)
    {
        Bounds b = av.CombinedHeadBounds; float minY = -0.34f;
        Aim(cam, new Vector3(b.center.x, (b.max.y + minY) * 0.5f, b.center.z), (b.max.y - minY) * 0.5f * 1.05f, b.extents.x * 1.10f, aspect);
    }
    static void FrameHead(Camera cam, MomHeadRig r, float aspect, float down = 0f)
    {
        Bounds b = r.WorldBounds();
        Aim(cam, b.center - new Vector3(0f, down * 0.5f, 0f), (b.extents.y + down * 0.5f) * 1.06f, b.extents.x * 1.10f, aspect);
    }

    static MomAvatar curAv;
    /// <summary>Edit-mode Camera.Render does not refresh skinned blendshapes, so render a CPU-baked copy of each face.</summary>
    static void SyncFaces()
    {
        if (curAv == null) return;
        foreach (MomHead h in Heads)
        {
            MomHeadRig r = curAv.Head(h);
            Transform bf = r.Geo.Find("BakedFace");
            if (bf == null)
            {
                var g = new GameObject("BakedFace"); g.layer = MomAvatar.Layer; g.transform.SetParent(r.Geo, false);
                g.AddComponent<MeshFilter>().sharedMesh = new Mesh();
                g.AddComponent<MeshRenderer>().sharedMaterial = MomAvatarMaterials.Surface();
                bf = g.transform;
            }
            r.FaceRenderer.BakeMesh(bf.GetComponent<MeshFilter>().sharedMesh);
            r.FaceRenderer.forceRenderingOff = true;
        }
    }

    static void Png(Camera cam, int w, int h, string path)
    {
        SyncFaces();
        var rt = new RenderTexture(w, h, 24, RenderTextureFormat.ARGB32) { antiAliasing = 4 };
        cam.targetTexture = rt; cam.Render();
        RenderTexture.active = rt;
        var tex = new Texture2D(w, h, TextureFormat.RGB24, false);
        tex.ReadPixels(new Rect(0, 0, w, h), 0, 0); tex.Apply();
        File.WriteAllBytes(path, tex.EncodeToPNG());
        RenderTexture.active = null; cam.targetTexture = null;
        UnityEngine.Object.DestroyImmediate(rt); UnityEngine.Object.DestroyImmediate(tex);
    }

    static MomHead[] Heads = { MomHead.Left, MomHead.Center, MomHead.Right };
    static string HName(MomHead h) { return h.ToString().ToLowerInvariant(); }
    static void Rest(MomAvatar av)
    {
        foreach (MomHead h in Heads) { MomHeadRig r = av.Head(h); r.SetSpeechWeights(new float[9]); r.SetExpression(0, 0); r.SetPose(0, 0, 0); r.SetGaze(Vector2.zero); r.SetBlink(0); }
    }
    static float[] One(MomShape s, float v = 1f) { var w = new float[9]; w[(int)s] = v; return w; }

    // ------------------------------------------------------------------ determinism
    static void HashMesh(BinaryWriter bw, Mesh m)
    {
        foreach (Vector3 v in m.vertices) { bw.Write(v.x); bw.Write(v.y); bw.Write(v.z); }
        foreach (Vector3 v in m.normals) { bw.Write(v.x); bw.Write(v.y); bw.Write(v.z); }
        foreach (Vector2 v in m.uv) { bw.Write(v.x); bw.Write(v.y); }
        foreach (Color32 c in m.colors32) { bw.Write(c.r); bw.Write(c.g); bw.Write(c.b); bw.Write(c.a); }
        foreach (int i in m.triangles) bw.Write(i);
        for (int s = 0; s < m.blendShapeCount; s++)
        {
            bw.Write(m.GetBlendShapeName(s));
            for (int f = 0; f < m.GetBlendShapeFrameCount(s); f++)
            {
                bw.Write(m.GetBlendShapeFrameWeight(s, f));
                var dv = new Vector3[m.vertexCount]; var dn = new Vector3[m.vertexCount]; var dt = new Vector3[m.vertexCount];
                m.GetBlendShapeFrameVertices(s, f, dv, dn, dt);
                foreach (Vector3 v in dv) { bw.Write(v.x); bw.Write(v.y); bw.Write(v.z); }
                foreach (Vector3 v in dn) { bw.Write(v.x); bw.Write(v.y); bw.Write(v.z); }
            }
        }
    }
    static string AvatarHash(MomAvatar av)
    {
        using (var ms = new MemoryStream()) using (var bw = new BinaryWriter(ms))
        {
            HashMesh(bw, av.Bust);
            foreach (MomHead h in Heads)
            {
                MomHeadRig r = av.Head(h);
                foreach (Renderer rd in r.Renderers)
                {
                    bw.Write(rd.name);
                    HashMesh(bw, rd is SkinnedMeshRenderer ? ((SkinnedMeshRenderer)rd).sharedMesh : rd.GetComponent<MeshFilter>().sharedMesh);
                }
            }
            bw.Flush();
            using (var sha = SHA256.Create())
            {
                var sb = new StringBuilder(); foreach (byte b in sha.ComputeHash(ms.ToArray())) sb.Append(b.ToString("x2")); return sb.ToString();
            }
        }
    }

    // ------------------------------------------------------------------ Gate 1
    static bool Gate1Impl(string dir)
    {
        Camera cam; MomAvatar av = NewScene(out cam);
        int verts = av.TotalVertexCount();
        Png(Frame1080(cam, av), 1080, 1920, Path.Combine(dir, "front.png"));
        // per-head close-ups
        int[,] poses = { { -25, 0 }, { 0, 0 }, { 25, 0 }, { 0, 12 }, { 0, -12 } };
        foreach (MomHead h in Heads)
        {
            MomHeadRig r = av.Head(h); Rest(av); FrameHead(cam, r, 0.75f);
            for (int p = 0; p < poses.GetLength(0); p++)
            {
                r.SetPose(poses[p, 0], poses[p, 1], 0);
                Png(cam, 540, 720, Path.Combine(dir, string.Format("head_{0}_yaw{1}_pitch{2}.png", HName(h), poses[p, 0], poses[p, 1])));
            }
            r.SetPose(0, 0, 0);
        }
        // centre head 3/4 view facing screen right (next to the logo for comparison)
        Rest(av); MomHeadRig c = av.Head(MomHead.Center); FrameHead(cam, c, 0.72f);
        c.SetPose(38, 0, 0); Png(cam, 1024, 1024, Path.Combine(dir, "center_3q_right.png")); c.SetPose(0, 0, 0);
        // determinism
        string h1 = AvatarHash(av), cfg = av.Definition.ConfigHash();
        UnityEngine.Object.DestroyImmediate(av.gameObject);
        MomAvatar av2 = MomAvatar.Build(); string h2 = AvatarHash(av2);
        UnityEngine.Object.DestroyImmediate(av2.gameObject);
        bool det = h1 == h2, under = verts < 100000;
        File.WriteAllText(Path.Combine(dir, "determinism.txt"),
            "GeneratorVersion " + MomAvatarDefinition.GeneratorVersion + "\nConfigHash " + cfg + "\nBuild1 " + h1 + "\nBuild2 " + h2 +
            "\nmatch " + det + "\nTotalVertices " + verts + " (<100000: " + under + ")\n");
        File.WriteAllText(Path.Combine(dir, "README.md"),
            "# Gate 1 evidence (geometry)\n\n" +
            "- front.png: 1080x1920, all three heads and the shared bust, flat shading on mid-grey.\n" +
            "- head_<left|center|right>_yaw<-25|0|25>_pitch<0>.png and ..._pitch<12|-12>.png: per-head supported range.\n" +
            "- center_3q_right.png: centre head 3/4 view facing screen-right; compare_logo.png (Pillow) puts it beside docs/mom-avatar/ref-mom-logo.png.\n" +
            "- heads_<name>.png: Pillow contact strips of the five close-ups per head.\n" +
            "- determinism.txt: two independent builds hashed over every vertex/index/normal/uv/colour/blendshape array plus ConfigHash; they must match.\n");
        return det && under;
    }
    static Camera Frame1080(Camera cam, MomAvatar av) { Rest(av); FrameFull(cam, av, 1080f / 1920f); return cam; }

    // ------------------------------------------------------------------ Gate 2
    static Vector3[] Bake(MomHeadRig r) { var m = new Mesh(); r.FaceRenderer.BakeMesh(m); Vector3[] v = m.vertices; UnityEngine.Object.DestroyImmediate(m); return v; }
    static float MaxDiff(Vector3[] a, Vector3[] b) { float m = 0f; for (int i = 0; i < a.Length; i++) m = Mathf.Max(m, (a[i] - b[i]).magnitude); return m; }
    static float[] Snapshot(MomHeadRig r)
    {
        var l = new List<float>();
        foreach (Transform t in new[] { r.Skull, r.Cavity, r.UpperTeeth, r.LowerTeeth, r.Tongue, r.Brows, r.EyeL, r.EyeR, r.Glasses, r.Lenses })
        { Vector3 p = t.localPosition, s = t.localScale; Quaternion q = t.localRotation; l.AddRange(new[] { p.x, p.y, p.z, s.x, s.y, s.z, q.x, q.y, q.z, q.w }); }
        return l.ToArray();
    }
    static float SnapDiff(float[] a, float[] b) { float m = 0f; for (int i = 0; i < a.Length; i++) m = Mathf.Max(m, Mathf.Abs(a[i] - b[i])); return m; }
    static Matrix4x4 GlassesRel(MomHeadRig r, Transform t) { return r.Skull.worldToLocalMatrix * t.localToWorldMatrix; }
    static float MatDiff(Matrix4x4 a, Matrix4x4 b) { float m = 0f; for (int i = 0; i < 16; i++) m = Mathf.Max(m, Mathf.Abs(a[i] - b[i])); return m; }
    static float LipGap(MomHeadRig r)
    {
        Vector3[] v = Bake(r); float g = 0f; Mesh m = r.Meshes.face;
        for (int i = 0; i < r.Meshes.lipUp.Length; i++) g = Mathf.Max(g, (v[r.Meshes.lipUp[i]] - v[r.Meshes.lipLo[i]]).magnitude);
        return g;
    }

    static bool Gate2Impl(string dir)
    {
        Camera cam; MomAvatar av = NewScene(out cam);
        string cells = Path.Combine(dir, "cells"); Directory.CreateDirectory(cells);
        var chk = new StringBuilder(); bool ok = true;
        Action<bool, string> rec = (pass, msg) => { chk.AppendLine((pass ? "PASS " : "FAIL ") + msg); if (!pass) ok = false; };
        const float eps = 1e-5f;

        // -------- contact sheet cells
        foreach (MomHead h in Heads)
        {
            Rest(av); FrameHead(cam, av.Head(h), 0.8f, 0.05f);
            for (int s = 0; s < 9; s++)
            {
                Rest(av); av.Head(h).SetSpeechWeights(One((MomShape)s));
                Png(cam, 400, 500, Path.Combine(cells, string.Format("{0}_{1}_{2}.png", HName(h), s, (MomShape)s)));
            }
        }
        // -------- weight sweep (centre, OPEN_AA 0..1 in 6 steps)
        Rest(av); MomHeadRig cr = av.Head(MomHead.Center); FrameHead(cam, cr, 0.8f, 0.05f);
        for (int i = 0; i < 6; i++) { cr.SetSpeechWeights(One(MomShape.OPEN_AA, i / 5f)); Png(cam, 400, 500, Path.Combine(dir, "sweep_" + i + ".png")); }
        // -------- smile + MBP closure proof
        Rest(av);
        Png(cam, 400, 500, Path.Combine(dir, "closure_0_rest.png"));
        cr.SetExpression(1, 0); Png(cam, 400, 500, Path.Combine(dir, "closure_1_smile.png"));
        cr.SetExpression(0, 0); cr.SetSpeechWeights(One(MomShape.MBP)); Png(cam, 400, 500, Path.Combine(dir, "closure_2_mbp.png"));
        cr.SetExpression(1, 0); Png(cam, 400, 500, Path.Combine(dir, "closure_3_mbp_plus_smile.png"));
        var mix = One(MomShape.MBP); mix[(int)MomShape.OPEN_AA] = 1f; cr.SetSpeechWeights(mix); Png(cam, 400, 500, Path.Combine(dir, "closure_4_mbp_plus_aa_plus_smile.png"));
        Rest(av);
        cr.SetSpeechWeights(One(MomShape.OPEN_AA)); cr.SetExpression(1, 1); Png(cam, 400, 500, Path.Combine(dir, "closure_5_aa_plus_smile_brow.png"));
        Rest(av);

        // -------- automated checks
        Vector3[][] baseV = new Vector3[4][]; float[][] baseS = new float[4][];
        foreach (MomHead h in Heads) { baseV[(int)h] = Bake(av.Head(h)); baseS[(int)h] = Snapshot(av.Head(h)); }
        var glassRest = new Dictionary<MomHead, Matrix4x4[]>();
        foreach (MomHead h in Heads) glassRest[h] = new[] { GlassesRel(av.Head(h), av.Head(h).Glasses), GlassesRel(av.Head(h), av.Head(h).Lenses) };
        float worstOther = 0f, worstOtherT = 0f, worstGlassM = 0f, minSelf = 1e9f, worstFollow = 0f;
        for (int hi = 0; hi < 3; hi++)
        {
            MomHead h = Heads[hi]; MomHeadRig r = av.Head(h);
            for (int s = 1; s <= 10; s++)
            {
                Rest(av);
                if (s <= 8) r.SetSpeechWeights(One((MomShape)s)); else if (s == 9) r.SetExpression(1, 0); else r.SetExpression(0, 1);
                r.SetPose(20, 8, 3); r.SetGaze(new Vector2(1, 1)); r.SetBlink(1);
                foreach (MomHead o in Heads)
                {
                    if (o == h) continue;
                    worstOther = Mathf.Max(worstOther, MaxDiff(Bake(av.Head(o)), baseV[(int)o]));
                    worstOtherT = Mathf.Max(worstOtherT, SnapDiff(Snapshot(av.Head(o)), baseS[(int)o]));
                }
                Matrix4x4[] g = { GlassesRel(r, r.Glasses), GlassesRel(r, r.Lenses) };
                r.SetPose(0, 0, 0);
                Matrix4x4[] g0 = { GlassesRel(r, r.Glasses), GlassesRel(r, r.Lenses) };
                worstGlassM = Mathf.Max(worstGlassM, MatDiff(g0[0], glassRest[h][0]), MatDiff(g0[1], glassRest[h][1]), MatDiff(g[0], glassRest[h][0]), MatDiff(g[1], glassRest[h][1]));
                minSelf = Mathf.Min(minSelf, MaxDiff(Bake(r), baseV[(int)h]));
                // mouth parts follow the face: lower teeth dy equals the centre-column lower lip dy
                if (s <= 8)
                {
                    Vector3[] vv = Bake(r); int best = 0; float bx = 1e9f;
                    for (int i = 0; i < r.Meshes.lipLo.Length; i++) { float ax = Mathf.Abs(baseV[(int)h][r.Meshes.lipLo[i]].x); if (ax < bx) { bx = ax; best = i; } }
                    float lipDy = vv[r.Meshes.lipLo[best]].y - baseV[(int)h][r.Meshes.lipLo[best]].y;
                    float teethDy = r.LowerTeeth.localPosition.y - r.Meshes.mouthPivot.y;
                    worstFollow = Mathf.Max(worstFollow, Mathf.Abs(lipDy - teethDy));
                }
            }
        }
        Rest(av);
        rec(worstOther <= eps && worstOtherT <= eps, "independence: other heads' deformed face vertices unchanged (max " + worstOther.ToString("G3") + ") and part transforms unchanged (max " + worstOtherT.ToString("G3") + ") for 3 heads x 10 shapes with pose/gaze/blink");
        rec(minSelf > 1e-4f, "non-vacuous: the driven head's own face deforms for every shape (min max-displacement " + minSelf.ToString("G3") + ")");
        rec(worstGlassM <= eps, "glasses: frame+lens mesh unskinned, transform relative to the skull identical across every shape (max " + worstGlassM.ToString("G3") + ")");
        rec(worstFollow <= 1e-4f, "lower teeth follow the lower lip exactly (max |lipDy-teethDy| " + worstFollow.ToString("G3") + ")");
        // lip loop closure
        float gMbp = 0, gRest = 0, gRaw = 0, gAA = 0;
        foreach (MomHead h in Heads)
        {
            MomHeadRig r = av.Head(h); Rest(av); gRest = Mathf.Max(gRest, LipGap(r));
            r.SetSpeechWeights(One(MomShape.MBP)); gMbp = Mathf.Max(gMbp, LipGap(r));
            r.SetExpression(1, 0); r.SetSpeechWeights(One(MomShape.MBP)); gMbp = Mathf.Max(gMbp, LipGap(r));
            Rest(av);
            r.FaceRenderer.SetBlendShapeWeight((int)MomShape.MBP, 100f); r.FaceRenderer.SetBlendShapeWeight(MomMouthTable.Smile, 100f);
            gRaw = Mathf.Max(gRaw, LipGap(r));
            Rest(av); r.SetSpeechWeights(One(MomShape.OPEN_AA)); gAA = Mathf.Max(gAA, LipGap(r));
        }
        Rest(av);
        rec(gRest <= eps, "REST lip-loop gap " + gRest.ToString("G3") + " <= " + eps);
        rec(gMbp <= eps, "MBP (also with smile=1 through the controller) lip-loop gap " + gMbp.ToString("G3") + " <= " + eps);
        rec(gRaw <= eps, "raw blendshapes MBP=100 + smile=100 (controller bypassed) lip-loop gap " + gRaw.ToString("G3") + " <= " + eps + " (geometry seals by construction)");
        rec(gAA > 0.03f, "non-vacuous: OPEN_AA aperture " + gAA.ToString("G3") + " > 0.03");
        // weight normalisation
        var t1 = MomPoseController.Normalise(new float[] { float.NaN, 2f, -1f, float.PositiveInfinity, 0.5f, 0f, 0f, 0f, 0f });
        bool fin = true, rng = true; float sum1 = 0f; foreach (float f in t1) { if (float.IsNaN(f) || float.IsInfinity(f)) fin = false; if (f < 0f || f > 1f) rng = false; sum1 += f; }
        rec(fin && rng && sum1 <= 1f + 1e-5f, "NaN/Inf/negative/over-1 inputs -> finite, in [0,1], sum " + sum1.ToString("G4"));
        var t2 = MomPoseController.Normalise(new float[] { 1, 1, 1, 1, 1, 1, 1, 1, 1 }); float sum2 = 0f; foreach (float f in t2) sum2 += f;
        rec(Mathf.Abs(sum2 - 1f) <= 1e-5f, "sum over 1 scaled down to exactly 1 (got " + sum2.ToString("G6") + ")");
        float sm = 1f; var t3 = MomPoseController.Resolve(mix, ref sm);
        rec(t3[(int)MomShape.OPEN_AA] == 0f && sm == 0f && t3[(int)MomShape.MBP] == 1f, "MBP=1 wins over OPEN_AA=1 and smile=1 (AA " + t3[(int)MomShape.OPEN_AA] + ", smile " + sm + ")");
        File.WriteAllText(Path.Combine(dir, "checks.txt"), chk.ToString());
        File.WriteAllText(Path.Combine(dir, "README.md"),
            "# Gate 2 evidence (mouth rig)\n\n" +
            "- cells/<head>_<shapeIndex>_<SHAPE>.png: that head at the shape =1.0, other heads at REST. contact_sheet_3x9.png (Pillow) is rows left/center/right, cols the nine shapes.\n" +
            "- sweep_0..5.png and sweep_strip.png: centre head OPEN_AA weight 0, .2, .4, .6, .8, 1.\n" +
            "- closure_*.png and closure_strip.png: REST, smile, MBP, MBP+smile (still sealed), MBP+AA+smile (MBP wins), AA+smile+browRaise.\n" +
            "- checks.txt: automated independence, glasses, lip-gap and weight-normalisation checks, with measured numbers.\n");
        return ok;
    }
}
