using UnityEngine;

public static class MomAvatarMaterials
{
    static Material cached;
    /// <summary>The one material every MOM renderer uses (shader MomAvatar/Surface).</summary>
    public static Material Surface()
    {
        if (cached == null)
        {
            Shader s = Shader.Find("MomAvatar/Surface");
            if (s == null) s = Resources.Load<Shader>("MomAvatarSurface");
            cached = new Material(s) { name = "MomAvatarSurface", hideFlags = HideFlags.DontSave };
        }
        return cached;
    }
}
