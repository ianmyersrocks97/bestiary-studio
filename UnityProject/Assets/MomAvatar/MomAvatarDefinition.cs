using System;
using System.Security.Cryptography;
using System.Text;
using UnityEngine;

/// <summary>Region ids written to mesh.colors32.r (CONTRACT).</summary>
public static class MomRegion
{
    public const byte None = 0, Skin = 1, Hair = 2, Frame = 3, Lens = 4, Brows = 5, Lips = 6,
        MouthInterior = 7, Teeth = 8, Tongue = 9, Torso = 10, Accent = 11, Eyes = 12;
}

/// <summary>All art parameters for the MOM avatar. Numbers only; the generator is pure code.</summary>
[Serializable]
public sealed class MomAvatarDefinition
{
    public const int GeneratorVersion = 1;
    public int generatorVersion = GeneratorVersion;

    // ---- head arrangement (world units; MOM faces -Z, centre head root = its neck pivot at the origin)
    public float sideSpacing = 0.20f;
    public float sideDrop = 0.025f;      // side heads sit lower than the centre head
    public float sideBack = 0.035f;      // and slightly behind
    public float sideScale = 0.93f;
    public float sideOutwardYaw = 12f;   // degrees, turned away from centre
    public Vector3 neckPivot = new Vector3(0f, -0.085f, 0.02f); // head-frame neck pivot (head frame origin = skull centre)

    // ---- face landmarks (head frame)
    public float chinY = -0.125f, crownY = 0.134f, thetaMaxDeg = 85f;
    public float[] widthY = { -0.125f, -0.108f, -0.085f, -0.055f, -0.020f, 0.030f, 0.080f, 0.110f, 0.125f, 0.134f };
    public float[] widthW = { 0.018f, 0.042f, 0.066f, 0.082f, 0.088f, 0.088f, 0.084f, 0.074f, 0.050f, 0.004f };
    public float[] depthY = { -0.125f, -0.110f, -0.080f, -0.030f, 0.040f, 0.100f, 0.134f };
    public float[] depthV = { 0.040f, 0.062f, 0.072f, 0.076f, 0.078f, 0.070f, 0.020f };
    public float noseProtrude = 0.031f, browRidge = 0.006f, chinBump = 0.008f, lipProtrude = 0.0075f;
    public float mouthLineY = -0.084f, mouthHalfWeld = 0.026f, lipW = 0.032f, lipH = 0.0165f;

    // ---- hair (bob)
    public float hairA = 0.108f, hairB = 0.100f, hairZ0 = 0.012f, hairTop = 0.156f, hairWidestY = 0.040f;
    public float hairShellBottom = 0.096f, fringeBottom = 0.070f, fringeHalfDeg = 48f;
    public float bobTipY = -0.125f, bobBackY = -0.085f, tipPull = 0.28f, hairThick = 0.0045f;

    // ---- glasses
    public float glassesClear = 0.011f, frameThick = 0.0062f, frameDepth = 0.006f;

    // ---- bust
    public float shoulderTopY = -0.12f, neckRadius = 0.046f;

    // ---- uv0 box in head frame (uv0 runs 0..1 across the head: u right, v up)
    public Vector2 uvMin = new Vector2(-0.125f, -0.17f), uvMax = new Vector2(0.125f, 0.17f);

    // ---- palette (tuning values from CONTRACT; shader may override)
    public Color contour = new Color32(0x10, 0x0B, 0x1C, 255);
    public Color deep = new Color32(0x27, 0x14, 0x3B, 255);
    public Color main = new Color32(0x71, 0x38, 0xAB, 255);
    public Color light = new Color32(0xC4, 0x93, 0xF2, 255);
    public Color rim = new Color32(0xF3, 0xE6, 0xFF, 255);

    public Vector3 HeadRoot(MomHead h)
    {
        if (h == MomHead.Center) return Vector3.zero;
        float s = h == MomHead.Left ? -1f : 1f;
        return new Vector3(s * sideSpacing, -sideDrop, sideBack);
    }
    public float HeadScale(MomHead h) { return h == MomHead.Center ? 1f : sideScale; }
    /// <summary>Base yaw in degrees, positive = toward screen-right.</summary>
    public float HeadBaseYaw(MomHead h) { return h == MomHead.Center ? 0f : (h == MomHead.Left ? -sideOutwardYaw : sideOutwardYaw); }

    public string ConfigHash()
    {
        using (var sha = SHA256.Create())
        {
            byte[] b = sha.ComputeHash(Encoding.UTF8.GetBytes(JsonUtility.ToJson(this)));
            var sb = new StringBuilder();
            foreach (byte x in b) sb.Append(x.ToString("x2"));
            return sb.ToString();
        }
    }
}
