using System.Collections.Generic;
using UnityEngine;

public enum MomHead { Left = 1, Center = 2, Right = 3 }
public enum MomShape { REST, MBP, NARROW_EE_TEETH, OPEN_EH, OPEN_AA, ROUND_O, PUCKER_UW, FV, L } // index = blendshape order

/// <summary>Weight resolution shared by the rig, the checks and the panel.</summary>
public static class MomPoseController
{
    public const int N = MomMouthTable.ShapeCount;

    static float[] Sanitise(float[] w)
    {
        var o = new float[N];
        for (int i = 0; i < N; i++)
        {
            float v = (w != null && i < w.Length) ? w[i] : 0f;
            if (float.IsNaN(v) || float.IsInfinity(v)) v = 0f;
            o[i] = Mathf.Clamp01(v);
        }
        return o;
    }

    /// <summary>Finite, clamped to [0,1], scaled down when the sum exceeds 1 (PLAN section 7).</summary>
    public static float[] Normalise(float[] w)
    {
        float[] o = Sanitise(w); float sum = 0f;
        for (int i = 0; i < N; i++) sum += o[i];
        if (sum > 1f) for (int i = 0; i < N; i++) o[i] /= sum;
        return o;
    }

    /// <summary>Full resolution: sanitise, MBP closure wins over every other shape and the smile, then sum normalise.</summary>
    public static float[] Resolve(float[] raw, ref float smile)
    {
        float[] o = Sanitise(raw);
        if (float.IsNaN(smile) || float.IsInfinity(smile)) smile = 0f;
        smile = Mathf.Clamp01(smile);
        float mbp = o[(int)MomShape.MBP];
        if (mbp > 0f)
        {
            for (int i = 0; i < N; i++) if (i != (int)MomShape.MBP) o[i] *= 1f - mbp;
            smile *= 1f - mbp;
        }
        return Normalise(o);
    }
}

public sealed class MomHeadRig
{
    public MomHead Id;
    public Transform Root, Skull, Geo, Face, Cavity, UpperTeeth, LowerTeeth, Tongue, Brows, EyeL, EyeR, Glasses, Lenses;
    public SkinnedMeshRenderer FaceRenderer;
    public MomHeadMeshes Meshes;
    public List<Renderer> Renderers = new List<Renderer>();
    public MomAvatarDefinition Def;

    float[] raw = new float[MomPoseController.N];
    float yaw, pitch, roll, blink, smile, brow;
    Vector2 gaze;
    public float[] ResolvedWeights { get; private set; }
    public float ResolvedSmile { get; private set; }

    /// <summary>Length 9, indexed by MomShape. Non-finite values become 0, values are clamped to [0,1], and the set is scaled down when the sum exceeds 1.</summary>
    public void SetSpeechWeights(float[] w)
    {
        for (int i = 0; i < raw.Length; i++) raw[i] = (w != null && i < w.Length) ? w[i] : 0f;
        Apply();
    }
    /// <summary>Degrees. yaw &gt; 0 turns the face toward screen-right, pitch &gt; 0 looks up.</summary>
    public void SetPose(float yawDeg, float pitchDeg, float rollDeg) { yaw = yawDeg; pitch = pitchDeg; roll = rollDeg; Apply(); }
    public void SetGaze(Vector2 dir) { gaze = new Vector2(Mathf.Clamp(dir.x, -1f, 1f), Mathf.Clamp(dir.y, -1f, 1f)); Apply(); }
    public void SetBlink(float closed01) { blink = Mathf.Clamp01(closed01); Apply(); }
    public void SetExpression(float smile01, float browRaise01) { smile = smile01; brow = Mathf.Clamp01(browRaise01); Apply(); }

    public void Apply()
    {
        float sm = smile;
        float[] w = MomPoseController.Resolve(raw, ref sm);
        ResolvedWeights = w; ResolvedSmile = sm;
        for (int i = 0; i < MomPoseController.N; i++) FaceRenderer.SetBlendShapeWeight(i, 100f * w[i]);
        FaceRenderer.SetBlendShapeWeight(MomMouthTable.Smile, 100f * sm);
        FaceRenderer.SetBlendShapeWeight(MomMouthTable.BrowRaise, 100f * brow);

        // teeth, tongue and cavity follow the exact same shape table as the face morphs
        float lo = 0f, up = 0f, ws = 1f, pr = 0f, back = 0f, rot = 0f;
        for (int i = 0; i < MomPoseController.N; i++)
        {
            MomShapeParams p = MomMouthTable.S[i];
            lo += w[i] * p.lower; up += w[i] * p.upper; ws += w[i] * (p.widthScale - 1f);
            pr += w[i] * p.protrude; back += w[i] * p.lowerBack; rot += w[i] * p.tongueRot;
        }
        Vector3 mp = Meshes.mouthPivot;
        Cavity.localPosition = mp; Cavity.localScale = new Vector3(ws, 0.0145f + 0.85f * lo + up, 1f);
        UpperTeeth.localPosition = mp + new Vector3(0f, up, -pr * 0.5f); UpperTeeth.localScale = new Vector3(ws, 1f, 1f);
        LowerTeeth.localPosition = mp + new Vector3(0f, -lo, -pr * 0.5f + back); LowerTeeth.localScale = new Vector3(ws, 1f, 1f);
        Tongue.localPosition = Meshes.tonguePivot + new Vector3(0f, -MomMouthTable.TongueFollowsJaw * lo, 0f);
        Tongue.localRotation = Quaternion.Euler(rot, 0f, 0f);

        Skull.localRotation = Quaternion.Euler(pitch, -yaw, roll);
        Brows.localPosition = new Vector3(0f, 0.008f * brow, 0f);
        Vector3 g = new Vector3(gaze.x * 0.008f, gaze.y * 0.005f, 0f);
        float sy = Mathf.Lerp(1f, 0.08f, blink);
        EyeL.localPosition = Meshes.eyeL + g; EyeR.localPosition = Meshes.eyeR + g;
        EyeL.localScale = new Vector3(1f, sy, 1f); EyeR.localScale = new Vector3(1f, sy, 1f);
    }

    /// <summary>World-space bounds of this head's renderers (rest mesh bounds, current transforms).</summary>
    public Bounds WorldBounds()
    {
        bool first = true; Bounds b = new Bounds();
        foreach (Renderer r in Renderers)
        {
            Mesh m = r is SkinnedMeshRenderer ? ((SkinnedMeshRenderer)r).sharedMesh : r.GetComponent<MeshFilter>().sharedMesh;
            Bounds mb = m.bounds; Vector3 c = mb.center, e = mb.extents;
            for (int k = 0; k < 8; k++)
            {
                Vector3 p = r.transform.TransformPoint(c + new Vector3((k & 1) == 0 ? -e.x : e.x, (k & 2) == 0 ? -e.y : e.y, (k & 4) == 0 ? -e.z : e.z));
                if (first) { b = new Bounds(p, Vector3.zero); first = false; } else b.Encapsulate(p);
            }
        }
        return b;
    }
}

public sealed class MomAvatar : MonoBehaviour
{
    public const int Layer = 30;
    public MomAvatarDefinition Definition;
    public Mesh Bust;
    readonly Dictionary<MomHead, MomHeadRig> heads = new Dictionary<MomHead, MomHeadRig>();

    public MomHeadRig Head(MomHead h) { return heads[h]; }

    /// <summary>Union of all three heads' bounds (camera framing).</summary>
    public Bounds CombinedHeadBounds
    {
        get
        {
            Bounds b = heads[MomHead.Left].WorldBounds();
            b.Encapsulate(heads[MomHead.Center].WorldBounds());
            b.Encapsulate(heads[MomHead.Right].WorldBounds());
            return b;
        }
    }

    public int TotalVertexCount()
    {
        int n = 0;
        foreach (MeshFilter f in GetComponentsInChildren<MeshFilter>()) n += f.sharedMesh.vertexCount;
        foreach (SkinnedMeshRenderer s in GetComponentsInChildren<SkinnedMeshRenderer>()) n += s.sharedMesh.vertexCount;
        return n;
    }

    public static MomAvatar Build(MomAvatarDefinition def = null)
    {
        if (def == null) def = new MomAvatarDefinition();
        var go = new GameObject("MomAvatar");
        var av = go.AddComponent<MomAvatar>();
        av.Definition = def;
        av.Bust = MomGeometryBuilder.BuildBust(def);
        Material mat = MomAvatarMaterials.Surface();
        var bust = new GameObject("Bust"); bust.transform.SetParent(go.transform, false);
        bust.AddComponent<MeshFilter>().sharedMesh = av.Bust;
        bust.AddComponent<MeshRenderer>().sharedMaterial = mat;

        foreach (MomHead h in new[] { MomHead.Left, MomHead.Center, MomHead.Right })
        {
            MomHeadMeshes m = MomGeometryBuilder.BuildHead(def, h);
            var rig = new MomHeadRig { Id = h, Meshes = m, Def = def };
            rig.Root = Child(go.transform, "Head_" + h);
            rig.Root.localPosition = def.HeadRoot(h);
            rig.Root.localScale = Vector3.one * def.HeadScale(h);
            rig.Root.localRotation = Quaternion.Euler(0f, -def.HeadBaseYaw(h), 0f);
            rig.Skull = Child(rig.Root, "Skull");
            rig.Geo = Child(rig.Skull, "Geo"); rig.Geo.localPosition = -def.neckPivot;

            var faceGo = Child(rig.Geo, "Face"); rig.Face = faceGo;
            var smr = faceGo.gameObject.AddComponent<SkinnedMeshRenderer>();
            smr.sharedMesh = m.face; smr.sharedMaterial = mat; smr.updateWhenOffscreen = true;
            Bounds lb = m.face.bounds; lb.Expand(0.08f); smr.localBounds = lb;
            rig.FaceRenderer = smr; rig.Renderers.Add(smr);
            Part(rig, "Cranium", m.cranium, mat); Part(rig, "HairShell", m.hairShell, mat);
            Part(rig, "HairFringe", m.hairFringe, mat); Part(rig, "HairSides", m.hairSides, mat);
            rig.Glasses = Part(rig, "GlassesFrame", m.frame, mat); rig.Lenses = Part(rig, "Lenses", m.lenses, mat);
            rig.Brows = Part(rig, "Brows", m.brows, mat);
            rig.EyeL = Part(rig, "EyeL", m.eye, mat); rig.EyeR = Part(rig, "EyeR", m.eye, mat);
            rig.Cavity = Part(rig, "MouthCavity", m.cavity, mat);
            rig.UpperTeeth = Part(rig, "UpperTeeth", m.upperTeeth, mat);
            rig.LowerTeeth = Part(rig, "LowerTeeth", m.lowerTeeth, mat);
            rig.Tongue = Part(rig, "Tongue", m.tongue, mat);
            av.heads[h] = rig;
            rig.Apply();
        }
        foreach (Transform t in go.GetComponentsInChildren<Transform>(true)) t.gameObject.layer = Layer;
        return av;
    }

    static Transform Child(Transform parent, string name)
    {
        var g = new GameObject(name); g.transform.SetParent(parent, false); return g.transform;
    }
    static Transform Part(MomHeadRig rig, string name, Mesh mesh, Material mat)
    {
        Transform t = Child(rig.Geo, name);
        t.gameObject.AddComponent<MeshFilter>().sharedMesh = mesh;
        var r = t.gameObject.AddComponent<MeshRenderer>(); r.sharedMaterial = mat;
        rig.Renderers.Add(r);
        return t;
    }
}
