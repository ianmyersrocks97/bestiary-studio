using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using UnityEngine;

/// <summary>Standalone MOM avatar mode inside the existing BestiaryStudio player. Active ONLY with `-mom-avatar` on the command line.
/// Studio.cs has no Awake/OnEnable (nor does any other Assets/*.cs): everything (worker launch, Program launch, Mutex, SetResolution) runs in
/// Studio.Start. AfterSceneLoad fires after Awake/OnEnable and before the first Start, so disabling (then destroying) every scene
/// MonoBehaviour here means Studio.Start never runs.
/// Args: -mom-avatar, -mom-fixture, -mom-size WxH (default 608x1080), -mom-bus dir, -mom-offset seconds, -mom-log.
/// Borderless: also pass -popupwindow (the Win32 fallback below applies it at runtime too).</summary>
public static class MomAvatarBoot
{
    // MARK: MERGE-FACTORY. At merge swap the next line to:  () => MomAvatar.Build().gameObject
    public static Func<GameObject> AvatarFactory = () => MomAsciiPlaceholder.Build();

    // MARK: MERGE-SINK. At merge replace with: (id, w) => avatar.Head((MomHead)id).SetSpeechWeights(w)
    public static Action<int, float[]> MakePlaceholderSink(bool log)
    {
        var last = new int[4];
        return (id, w) =>
        {
            int best = 0; for (int k = 1; k < w.Length; k++) if (w[k] > w[best] + 1e-4f) best = k;
            if (log && best != last[id]) { last[id] = best; Debug.Log("MomAvatar head " + id + " -> " + MomSpeechShapes.Names[best] + " " + w[best].ToString("F2")); }
        };
    }

    static bool Has(string a) { return Array.IndexOf(Environment.GetCommandLineArgs(), a) >= 0; }

    [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.AfterSceneLoad)]
    static void Boot()
    {
        if (!Has("-mom-avatar")) return;
        // 1. no Studio: disable BEFORE Start, then destroy
        int killed = 0;
        foreach (var mb in UnityEngine.Object.FindObjectsByType<MonoBehaviour>(FindObjectsInactive.Include))
        {
            if (mb == null) continue;
            var t = mb.GetType();
            if (t.Namespace != null && t.Namespace.StartsWith("UnityEngine")) continue;
            mb.enabled = false; UnityEngine.Object.Destroy(mb); killed++;
        }
        foreach (var c in UnityEngine.Object.FindObjectsByType<Camera>(FindObjectsInactive.Include)) c.enabled = false;
        Application.runInBackground = true; QualitySettings.vSyncCount = 1;

        int w = 608, h = 1080;
        var size = MomSignalBus.ArgValue("-mom-size");
        if (!string.IsNullOrEmpty(size))
        {
            var p = size.ToLowerInvariant().Split('x'); int pw, ph;
            if (p.Length == 2 && int.TryParse(p[0], out pw) && int.TryParse(p[1], out ph) && pw > 63 && ph > 63) { w = pw; h = ph; }
        }
        Screen.SetResolution(w, h, FullScreenMode.Windowed);
        MakeBorderless(w, h);

        // 2. avatar + ASCII pass + transparent bridge
        var root = AvatarFactory();
        var pass = MomAsciiPass.Attach(root, w, h);
        pass.autoRender = true;
        // MARK: MERGE-BOUNDS. Real avatar: pass.FrameBounds(avatar.CombinedHeadBounds);
        pass.FrameBounds(new Bounds(new Vector3(0f, 0.21f, 0f), new Vector3(0.64f, 0.52f, 0.25f)));
        var camGo = new GameObject("MomBridgeCamera");
        var cam = camGo.AddComponent<Camera>(); cam.depth = 100; cam.allowHDR = false; cam.allowMSAA = false;
        var bridge = camGo.AddComponent<MomOutputBridge>(); bridge.source = pass;   // clears to (0,0,0,0)

        // 3. bus or fixture -> adapter -> sink
        var host = new GameObject("MomAvatarHost");
        var bus = host.AddComponent<MomSignalBus>();
        bus.sink = MakePlaceholderSink(Has("-mom-log"));
        double off; var offArg = MomSignalBus.ArgValue("-mom-offset");
        if (!string.IsNullOrEmpty(offArg) && double.TryParse(offArg, System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out off)) bus.calibrationOffsetSeconds = off;
        bool fixture = Has("-mom-fixture");
        bus.pollFiles = !fixture;
        if (fixture) host.AddComponent<MomFixturePlayer>().bus = bus;
        Debug.Log("MomAvatarBoot: standalone avatar mode " + (fixture ? "fixture" : "bus=" + bus.busDir) + " " + w + "x" + h + "; disabled " + killed + " scene components (Studio never started)");
    }

#if UNITY_STANDALONE_WIN && !UNITY_EDITOR
    [DllImport("user32.dll")] static extern IntPtr GetActiveWindow();
    [DllImport("user32.dll")] static extern int SetWindowLong(IntPtr hWnd, int nIndex, int dwNewLong);
    [DllImport("user32.dll")] static extern bool SetWindowPos(IntPtr hWnd, IntPtr after, int x, int y, int cx, int cy, uint flags);
    static void MakeBorderless(int w, int h)
    {
        try
        {
            var hwnd = GetActiveWindow(); if (hwnd == IntPtr.Zero) return;
            SetWindowLong(hwnd, -16, unchecked((int)0x90000000));       // GWL_STYLE = WS_POPUP | WS_VISIBLE
            SetWindowPos(hwnd, IntPtr.Zero, 40, 40, w, h, 0x0020 | 0x0040);   // SWP_FRAMECHANGED | SWP_SHOWWINDOW
        }
        catch (Exception e) { Debug.LogWarning("MomAvatarBoot borderless failed: " + e.Message); }
    }
#else
    static void MakeBorderless(int w, int h) { }
#endif
}

/// <summary>Built-in fixture: "MOM makes purple promises" (hand-authored cues, closure rich), looping center, left, right, chorus. No bus.</summary>
public sealed class MomFixturePlayer : MonoBehaviour
{
    public MomSignalBus bus;
    static readonly string[] Routes = { "center", "left", "right", "chorus" };
    int loop, seq; double nextStart = double.NaN; const double Length = 2.4, Gap = 0.8;
    string session = "fixture-session";

    // phoneme-level authoring: (start, end, shape). MBP closures on M/P, diphthong "makes" splits eh->ee by hand.
    static readonly object[][] Line =
    {
        new object[]{0.00,0.07,"MBP"}, new object[]{0.07,0.22,"OPEN_AA"}, new object[]{0.22,0.30,"MBP"}, new object[]{0.30,0.36,"REST"},
        new object[]{0.36,0.43,"MBP"}, new object[]{0.43,0.52,"OPEN_EH"}, new object[]{0.52,0.60,"NARROW_EE_TEETH"}, new object[]{0.60,0.66,"NARROW_EE_TEETH"}, new object[]{0.66,0.74,"NARROW_EE_TEETH"}, new object[]{0.74,0.80,"REST"},
        new object[]{0.80,0.87,"MBP"}, new object[]{0.87,0.98,"OPEN_EH"}, new object[]{0.98,1.04,"NARROW_EE_TEETH"}, new object[]{1.04,1.10,"MBP"}, new object[]{1.10,1.16,"OPEN_EH"}, new object[]{1.16,1.26,"L"}, new object[]{1.26,1.34,"REST"},
        new object[]{1.34,1.40,"MBP"}, new object[]{1.40,1.46,"NARROW_EE_TEETH"}, new object[]{1.46,1.58,"OPEN_AA"}, new object[]{1.58,1.66,"MBP"}, new object[]{1.66,1.74,"OPEN_EH"}, new object[]{1.74,1.82,"NARROW_EE_TEETH"}, new object[]{1.82,1.88,"OPEN_EH"}, new object[]{1.88,1.98,"NARROW_EE_TEETH"}, new object[]{1.98,2.40,"REST"},
    };

    public static MomCueRecord BuildRecord(string session, string turn, int seq, string head)
    {
        var r = new MomCueRecord { sessionId = session, turnId = turn, segmentSequence = seq, headId = head, sourceSampleRateHz = 24000, cues = new MomCueDto[Line.Length] };
        for (int i = 0; i < Line.Length; i++) r.cues[i] = new MomCueDto { startSeconds = (double)Line[i][0], endSeconds = (double)Line[i][1], shape = (string)Line[i][2] };
        return r;
    }

    void Update()
    {
        if (bus == null) return;
        double now = MomSignalBus.ClockNow(bus.calibrationOffsetSeconds);
        bus.adapter.SetSpeaking(true);
        if (double.IsNaN(nextStart)) nextStart = now + 0.5;
        if (now >= nextStart - 0.05)
        {
            string head = Routes[loop % Routes.Length];
            // each loop is one new turn on one route; the route applies at that segment's start (a phrase boundary)
            bus.adapter.Submit(BuildRecord(session, "fx-" + loop, 0, head), nextStart);
            Debug.Log("MomFixture loop " + loop + " route=" + head);
            loop++; seq++; nextStart += Length + Gap;
        }
    }
}
