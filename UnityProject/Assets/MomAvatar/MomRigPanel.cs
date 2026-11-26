using UnityEngine;

/// <summary>Runtime IMGUI dev panel. Never part of a program output render. Add to any GameObject next to a MomAvatar.</summary>
public sealed class MomRigPanel : MonoBehaviour
{
    public MomAvatar avatar;
    int head = 1; bool paused, sweep; int sweepShape = (int)MomShape.OPEN_AA;
    readonly float[] w = new float[MomMouthTable.ShapeCount];
    float smile, brow, t;

    void Update()
    {
        if (avatar == null) avatar = FindObjectOfType<MomAvatar>();
        if (avatar == null) return;
        if (sweep && !paused) { t += Time.deltaTime * 0.5f; for (int i = 0; i < w.Length; i++) w[i] = 0f; w[sweepShape] = Mathf.PingPong(t, 1f); }
        MomHeadRig r = avatar.Head((MomHead)(head + 1));
        r.SetSpeechWeights(w); r.SetExpression(smile, brow);
    }

    void OnGUI()
    {
        GUILayout.BeginArea(new Rect(10, 10, 260, Screen.height - 20), GUI.skin.box);
        head = GUILayout.Toolbar(head, new[] { "Left", "Center", "Right" });
        for (int i = 1; i < w.Length; i++) { GUILayout.Label(((MomShape)i).ToString()); w[i] = GUILayout.HorizontalSlider(w[i], 0f, 1f); }
        GUILayout.Label("smile"); smile = GUILayout.HorizontalSlider(smile, 0f, 1f);
        GUILayout.Label("brow raise"); brow = GUILayout.HorizontalSlider(brow, 0f, 1f);
        sweep = GUILayout.Toggle(sweep, "sweep " + (MomShape)sweepShape);
        paused = GUILayout.Toggle(paused, "pause");
        GUILayout.EndArea();
    }
}
