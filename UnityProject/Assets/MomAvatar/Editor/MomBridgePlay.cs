using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;

/// <summary>Runs the real Studio scene in editor play mode with -mom-avatar on the command line, for ~8 s, then exits.
/// -executeMethod MomBridgePlay.Go -mom-avatar -mom-fixture -mom-log (no -quit). The log must show MomAvatarBoot and MomFixture lines and no Studio worker launch.</summary>
[InitializeOnLoad]
public static class MomBridgePlay
{
    static double start;
    static MomBridgePlay()
    {
        if (!SessionState.GetBool("momplay", false)) return;
        EditorApplication.update += () =>
        {
            if (!EditorApplication.isPlaying) return;
            if (start == 0) start = EditorApplication.timeSinceStartup;
            if (EditorApplication.timeSinceStartup - start > 8) { Debug.Log("MomBridgePlay: done"); EditorApplication.Exit(0); }
        };
    }
    public static void Go()
    {
        EditorSceneManager.OpenScene("Assets/Scenes/Studio.unity");
        SessionState.SetBool("momplay", true);
        EditorApplication.EnterPlaymode();
    }
}
