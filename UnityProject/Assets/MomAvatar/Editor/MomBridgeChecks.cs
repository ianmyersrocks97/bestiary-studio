using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Text;
using UnityEditor;
using UnityEngine;
using Debug = UnityEngine.Debug;

/// <summary>Gate 5 automated risks for the speech bridge. -executeMethod MomBridgeChecks.Run. Writes production/mom-avatar/evidence/gate5/checks.txt, exits 0/1.</summary>
public static class MomBridgeChecks
{
    static StringBuilder log; static int fails, total;

    static void Check(string name, bool ok, string detail)
    {
        total++; if (!ok) fails++;
        log.AppendLine((ok ? "PASS " : "FAIL ") + name + " | " + detail);
    }

    static MomCueRecord Rec(string turn, int seq, string head, params object[] c)   // (start, end, shape[, weight]) groups of 3
    {
        var r = new MomCueRecord { sessionId = "s", turnId = turn, segmentSequence = seq, headId = head };
        var l = new List<MomCueDto>();
        for (int i = 0; i < c.Length; i += 3) l.Add(new MomCueDto { startSeconds = Convert.ToDouble(c[i]), endSeconds = Convert.ToDouble(c[i + 1]), shape = (string)c[i + 2] });
        r.cues = l.ToArray(); return r;
    }

    static float[][] Step(MomSpeechAdapter a, double t0, double t1, double dt = 1.0 / 60)
    {
        float[][] w = null; for (double t = t0; t <= t1 + 1e-9; t += dt) w = a.Evaluate(t); return w;
    }

    public static void Run()
    {
        int code = 1;
        log = new StringBuilder(); fails = 0; total = 0;
        try
        {
            log.AppendLine("MomBridgeChecks " + DateTime.Now.ToString("s"));
            A_Mapping(); B_DuplicateObsoleteCancel(); C_Rest(); D_Routing(); E_Closure(); F_Malformed(); G_Qpc(); H_Contiguous(); I_FileBus();
            log.AppendLine("RESULT: " + (fails == 0 ? "PASS" : "FAIL") + " " + (total - fails) + "/" + total);
            code = fails == 0 ? 0 : 1;
        }
        catch (Exception e) { log.AppendLine("EXCEPTION " + e); code = 1; }
        var dir = Path.GetFullPath(Path.Combine(Application.dataPath, "../../production/mom-avatar/evidence/gate5"));
        Directory.CreateDirectory(dir);
        File.WriteAllText(Path.Combine(dir, "checks.txt"), log.ToString());
        Debug.Log(log.ToString());
        EditorApplication.Exit(code);
    }

    // (a) --------------------------------------------------------------------------
    static void A_Mapping()
    {
        const int R = MomSpeechShapes.REST, M = MomSpeechShapes.MBP, N = MomSpeechShapes.NARROW_EE_TEETH, EH = MomSpeechShapes.OPEN_EH, AA = MomSpeechShapes.OPEN_AA, O = MomSpeechShapes.ROUND_O, UW = MomSpeechShapes.PUCKER_UW, FV = MomSpeechShapes.FV, L = MomSpeechShapes.L;
        var table = new List<KeyValuePair<string, int>>();
        Action<string, int> add = (chars, shape) => { foreach (char c in chars) table.Add(new KeyValuePair<string, int>(c.ToString(), shape)); };
        add(" .,!?;:'\"-()…ˈˌːˑ0", R); add("mbp", M); add("fv", FV); add("lɫθð", L);
        add("ije", N); add("szʃʒʧʤtdnkgɡŋhɹrɾ", N); add("ɛəʌɜɐæɪᵊᵻ", EH); add("aɑɒ", AA); add("oɔɚɝ", O); add("uʊwʍ", UW);
        int bad = 0; var badList = new StringBuilder();
        foreach (var kv in table)
        {
            int sec; int got = MomSpeechShapes.Map(kv.Key[0], out sec);
            if (got != kv.Value || sec != -1) { bad++; badList.Append(kv.Key + "->" + MomSpeechShapes.Names[got] + " "); }
        }
        Check("a1 phoneme table", bad == 0, table.Count + " symbols checked, " + bad + " wrong " + badList);

        var dip = new[] { new object[] { 'A', EH, N }, new object[] { 'I', AA, N }, new object[] { 'W', AA, UW }, new object[] { 'Y', O, N }, new object[] { 'O', O, UW }, new object[] { 'Q', O, UW } };
        int dbad = 0;
        foreach (var d in dip)
        {
            var rec = new MomCueRecord { sessionId = "s", turnId = "t", cues = new[] { new MomCueDto { startSeconds = 1.0, endSeconds = 1.2, phoneme = d[0].ToString() } } };
            List<int> sh; List<double> st, en; List<float> w;
            string err = MomSpeechAdapter.Normalize(rec, out sh, out st, out en, out w);
            bool ok = err == null && sh.Count == 2 && sh[0] == (int)d[1] && sh[1] == (int)d[2] && Math.Abs(en[0] - 1.1) < 1e-9 && Math.Abs(st[1] - 1.1) < 1e-9 && Math.Abs(en[1] - 1.2) < 1e-9;
            if (!ok) dbad++;
        }
        Check("a2 diphthong split halves time", dbad == 0, dip.Length + " capitals, " + dbad + " wrong");

        var vis = new Dictionary<string, int> { { "AI", AA }, { "E", N }, { "O", O }, { "MBP", M }, { "FV", FV }, { "L", L }, { "TH", L }, { "REST", R } };
        int vbad = 0; foreach (var kv in vis) if (MomSpeechShapes.FromViseme(kv.Key) != kv.Value) vbad++;
        // viseme-only cue goes through Normalize
        var vr = new MomCueRecord { sessionId = "s", turnId = "t", cues = new[] { new MomCueDto { startSeconds = 0, endSeconds = 0.1, viseme = "TH" } } };
        List<int> s2; List<double> a2, b2; List<float> c2; MomSpeechAdapter.Normalize(vr, out s2, out a2, out b2, out c2);
        Check("a3 viseme fallback", vbad == 0 && s2.Count == 1 && s2[0] == L, vis.Count + " visemes, " + vbad + " wrong, TH cue -> " + MomSpeechShapes.Names[s2.Count > 0 ? s2[0] : 0]);
        Check("a4 names in contract order", string.Join(",", MomSpeechShapes.Names) == "REST,MBP,NARROW_EE_TEETH,OPEN_EH,OPEN_AA,ROUND_O,PUCKER_UW,FV,L", "9 names");
    }

    // (b) --------------------------------------------------------------------------
    static void B_DuplicateObsoleteCancel()
    {
        var a = new MomSpeechAdapter(); a.SetSpeaking(true);
        var r0 = a.Submit(Rec("A", 0, "center", 0, 0.2, "OPEN_AA"), 0);
        var dup = a.Submit(Rec("A", 0, "center", 0, 0.2, "OPEN_AA"), 0);
        var r1 = a.Submit(Rec("A", 1, "center", 0, 0.2, "OPEN_AA"), 1);
        var obs = a.Submit(Rec("A", 0, "center", 0, 0.2, "OPEN_AA"), 2);
        Check("b1 duplicate and obsolete sequence ignored", r0 == MomSubmit.Accepted && dup == MomSubmit.Ignored && r1 == MomSubmit.Accepted && obs == MomSubmit.Ignored && a.SegmentCount == 2, r0 + "," + dup + "," + r1 + "," + obs + " segs=" + a.SegmentCount);
        var b = a.Submit(Rec("B", 0, "center", 0, 0.2, "OPEN_AA"), 3);
        var oldA = a.Submit(Rec("A", 9, "center", 0, 0.2, "OPEN_AA"), 4);
        Check("b2 older turn after newer ignored", b == MomSubmit.Accepted && oldA == MomSubmit.Ignored && a.SegmentCount == 1, b + "," + oldA);

        var c = new MomSpeechAdapter(); c.SetSpeaking(true);
        c.Submit(Rec("T", 0, "center", 0, 5, "OPEN_AA"), 0);
        var w = Step(c, 0, 0.5); float open = w[1][MomSpeechShapes.OPEN_AA];
        c.Cancel("s", "T");
        var late = c.Submit(Rec("T", 7, "center", 0, 5, "OPEN_AA"), 0.5);
        var w2 = Step(c, 0.5, 0.7);
        Check("b3 cancelled turn cannot revive", open > 0.85f && late == MomSubmit.Ignored && c.SegmentCount == 0 && w2[1][MomSpeechShapes.OPEN_AA] < 0.001f && w2[1][0] > 0.999f,
            "open before=" + open.ToString("F2") + " late=" + late + " after: AA=" + w2[1][MomSpeechShapes.OPEN_AA].ToString("F3") + " REST=" + w2[1][0].ToString("F3"));
    }

    // (c) --------------------------------------------------------------------------
    static void C_Rest()
    {
        var a = new MomSpeechAdapter(); a.SetSpeaking(true);
        a.Submit(Rec("A", 0, "center", 0, 10, "OPEN_AA"), 0);
        var w = Step(a, 0, 0.5); float before = w[1][MomSpeechShapes.OPEN_AA];
        double tStop = 0.5; a.SetSpeaking(false);
        double reached = -1;
        for (double t = tStop; t <= tStop + 0.2; t += 1.0 / 60) { var x = a.Evaluate(t); if (reached < 0 && x[1][0] >= 0.999f) reached = t - tStop; }
        Check("c1 rest within 100 ms of stop (adapter, 60 Hz steps)", before > 0.85f && reached >= 0 && reached <= 0.1, "open=" + before.ToString("F2") + " rest reached after " + (reached * 1000).ToString("F1") + " ms");
        // 30 Hz poll steps (worst case the bus renders at)
        var b = new MomSpeechAdapter(); b.SetSpeaking(true); b.Submit(Rec("A", 0, "center", 0, 10, "OPEN_AA"), 0); Step(b, 0, 0.5, 1.0 / 30); b.SetSpeaking(false);
        double r2 = -1; for (double t = 0.5; t <= 0.7; t += 1.0 / 30) { var x = b.Evaluate(t); if (r2 < 0 && x[1][0] >= 0.999f) r2 = t - 0.5; }
        Check("c2 rest within 100 ms at 30 Hz steps", r2 >= 0 && r2 <= 0.1, (r2 * 1000).ToString("F1") + " ms");
    }

    // (d) --------------------------------------------------------------------------
    static void D_Routing()
    {
        var a = new MomSpeechAdapter(); a.SetSpeaking(true);
        a.Submit(Rec("A", 0, "center", 0, 0.5, "OPEN_AA", 0.5, 0.7, "REST", 0.7, 1.4, "OPEN_AA"), 0);
        Step(a, 0, 0.2); a.SetRoute("left");
        var w = Step(a, 0.2, 0.45); float leftMid = w[0][MomSpeechShapes.OPEN_AA], cMid = w[1][MomSpeechShapes.OPEN_AA];
        Check("d1 route waits for phrase boundary", leftMid == 0f && cMid > 0.85f && a.ActiveRoute == MomSpeechAdapter.Center && a.PendingRoute == MomSpeechAdapter.Left, "mid-phrase left=" + leftMid.ToString("F2") + " center=" + cMid.ToString("F2"));
        w = Step(a, 0.45, 1.0);
        Check("d2 switch applied after 200 ms REST", a.ActiveRoute == MomSpeechAdapter.Left && w[0][MomSpeechShapes.OPEN_AA] > 0.85f && w[1][MomSpeechShapes.OPEN_AA] < 0.001f && w[2][MomSpeechShapes.OPEN_AA] == 0f, "left=" + w[0][MomSpeechShapes.OPEN_AA].ToString("F2") + " center=" + w[1][MomSpeechShapes.OPEN_AA].ToString("F3"));

        var s = new MomSpeechAdapter(); s.SetSpeaking(true);   // a 80 ms REST is not a phrase boundary
        s.Submit(Rec("A", 0, "center", 0, 0.5, "OPEN_AA", 0.5, 0.58, "REST", 0.58, 1.4, "OPEN_AA"), 0);
        Step(s, 0, 0.3); s.SetRoute("right"); Step(s, 0.3, 0.7);
        Check("d3 short REST (<120 ms) is not a boundary", s.ActiveRoute == MomSpeechAdapter.Center, "active=" + s.ActiveRoute);

        var c = new MomSpeechAdapter(); c.SetSpeaking(true); c.SetRoute("chorus");
        c.Submit(Rec("A", 0, "chorus", 0.1, 0.6, "OPEN_AA"), 0);
        w = Step(c, 0, 0.4);
        Check("d4 chorus drives all three heads", w[0][MomSpeechShapes.OPEN_AA] > 0.85f && Math.Abs(w[0][MomSpeechShapes.OPEN_AA] - w[1][MomSpeechShapes.OPEN_AA]) < 1e-6 && Math.Abs(w[2][MomSpeechShapes.OPEN_AA] - w[1][MomSpeechShapes.OPEN_AA]) < 1e-6,
            "L/C/R AA=" + w[0][MomSpeechShapes.OPEN_AA].ToString("F2") + "/" + w[1][MomSpeechShapes.OPEN_AA].ToString("F2") + "/" + w[2][MomSpeechShapes.OPEN_AA].ToString("F2"));

        var d = new MomSpeechAdapter(); d.SetSpeaking(true); d.Submit(Rec("A", 0, "center", 0, 1, "OPEN_AA", 1, 1.3, "MBP"), 0);
        float maxOther = 0f; for (double t = 0; t <= 1.3; t += 1.0 / 60) { var x = d.Evaluate(t); for (int k = 1; k < 9; k++) { maxOther = Math.Max(maxOther, x[0][k]); maxOther = Math.Max(maxOther, x[2][k]); } }
        var xx = d.Evaluate(1.31);
        Check("d5 non-speaking heads stay REST", maxOther == 0f && xx[0][0] == 1f && xx[2][0] == 1f, "max non-REST weight on left/right = " + maxOther);
    }

    // (e) --------------------------------------------------------------------------
    static void E_Closure()
    {
        var a = new MomSpeechAdapter(); a.SetSpeaking(true);
        a.Submit(Rec("A", 0, "center", 0, 0.2, "OPEN_AA", 0.2, 0.3, "MBP", 0.3, 0.6, "OPEN_EH"), 0);
        double firstClosed = -1; float minOpenAt = 1f; float worstSum = 0f; float[] m = null;
        for (double t = 0; t <= 0.6; t += 1.0 / 120)
        {
            var x = a.Evaluate(t);
            if (t >= 0.2) { if (firstClosed < 0 && x[1][1] >= 0.999f && x[1][4] <= 0.001f) firstClosed = t - 0.2; }
            if (t >= 0.2 && t < 0.3 && x[1][1] > 0.999f) worstSum = Math.Max(worstSum, x[1][4] + x[1][3]);
            if (t >= 0.2 && t < 0.3) minOpenAt = Math.Min(minOpenAt, x[1][1]);
            if (Math.Abs(t - 0.29) < 1.0 / 240) m = (float[])x[1].Clone();
        }
        Check("e1 MBP weight 1 evaluates closed with crossfade", firstClosed >= 0 && firstClosed <= 0.03 && m != null && m[1] >= 0.999f && worstSum <= 0.001f,
            "closed " + (firstClosed * 1000).ToString("F1") + " ms after cue start; at 290 ms MBP=" + (m != null ? m[1] : -1f).ToString("F3") + " AA=" + (m != null ? m[4] : -1f).ToString("F3") + " (80 ms closure)");
        var t2 = new MomSpeechAdapter(); t2.SetSpeaking(true);   // a 50 ms closure still reaches full
        t2.Submit(Rec("A", 0, "center", 0, 0.2, "OPEN_AA", 0.2, 0.25, "MBP", 0.25, 0.5, "OPEN_AA"), 0);
        float peak = 0f; for (double t = 0; t <= 0.5; t += 1.0 / 120) peak = Math.Max(peak, t2.Evaluate(t)[1][1]);
        Check("e2 50 ms closure reaches full", peak >= 0.999f, "peak MBP=" + peak.ToString("F3"));
    }

    // (f) --------------------------------------------------------------------------
    static void F_Malformed()
    {
        var a = new MomSpeechAdapter(); a.SetSpeaking(true);
        a.Submit(Rec("A", 0, "center", 0, 0.2, "OPEN_AA"), 0);
        string keyBefore = a.CurrentTurnKey; int segBefore = a.SegmentCount;
        var cases = new Dictionary<string, MomCueRecord>();
        var nan = Rec("N", 0, "center", 0, 0.1, "OPEN_AA", 0.1, 0.2, "MBP"); nan.cues[1].startSeconds = double.NaN; cases["NaN time"] = nan;
        var inf = Rec("N", 0, "center", 0, 0.1, "OPEN_AA"); inf.cues[0].endSeconds = double.PositiveInfinity; cases["Infinity time"] = inf;
        cases["overlap"] = Rec("N", 0, "center", 0, 0.2, "OPEN_AA", 0.1, 0.3, "MBP");
        cases["out of order"] = Rec("N", 0, "center", 0.5, 0.6, "OPEN_AA", 0.1, 0.2, "MBP");
        cases["unknown shape"] = Rec("N", 0, "center", 0, 0.2, "SMILE");
        var wt = Rec("N", 0, "center", 0, 0.2, "OPEN_AA"); wt.cues[0].weight = 1.5f; cases["weight 1.5"] = wt;
        var wn = Rec("N", 0, "center", 0, 0.2, "OPEN_AA"); wn.cues[0].weight = float.NaN; cases["weight NaN"] = wn;
        var big = new MomCueRecord { sessionId = "s", turnId = "N", cues = new MomCueDto[8193] };
        for (int i = 0; i < big.cues.Length; i++) big.cues[i] = new MomCueDto { startSeconds = i * 0.01, endSeconds = i * 0.01 + 0.01, shape = "REST" };
        cases["8193 cues"] = big;
        var good = new MomCueRecord { sessionId = "s", turnId = "G", cues = new MomCueDto[8192] };
        for (int i = 0; i < good.cues.Length; i++) good.cues[i] = new MomCueDto { startSeconds = i * 0.01, endSeconds = i * 0.01 + 0.01, shape = "REST" };
        int rejected = 0; var names = new StringBuilder();
        foreach (var kv in cases) { var r = a.Submit(kv.Value, 0); if (r == MomSubmit.Rejected) rejected++; else names.Append(kv.Key + "!=Rejected "); }
        Check("f1 malformed records rejected whole", rejected == cases.Count && a.CurrentTurnKey == keyBefore && a.SegmentCount == segBefore, rejected + "/" + cases.Count + " rejected, state unchanged " + names);
        var okRes = new MomSpeechAdapter().Submit(good, 0);
        Check("f2 8192 cues accepted (boundary)", okRes == MomSubmit.Accepted, okRes.ToString());
    }

    // (g) --------------------------------------------------------------------------
    static void G_Qpc()
    {
        long freq = 10000000, anchor = 123456789012L;
        double p1 = MomSignalBus.Playhead(anchor + 5000000, freq, anchor, freq, 0.0);
        double p2 = MomSignalBus.Playhead(anchor + 5000000, freq, anchor, freq, 0.02);
        long ns = 1000000000L; double p3 = MomSignalBus.Playhead(anchor + 5000000, freq, anchor * 100, ns, 0.0);   // anchor in ns (Python), now in 10 MHz ticks, same instant when anchor ns = anchor*100
        double pb = MomSignalBus.Playhead(anchor - 1000000, freq, anchor, freq, 0.0);
        Check("g1 playhead math", Math.Abs(p1 - 0.5) < 1e-9 && Math.Abs(p2 - 0.52) < 1e-9 && Math.Abs(p3 - 0.5) < 1e-9 && Math.Abs(pb + 0.1) < 1e-9,
            "0.5 s -> " + p1.ToString("F9") + "; +20 ms offset -> " + p2.ToString("F9") + "; ns anchor -> " + p3.ToString("F9") + "; before anchor -> " + pb.ToString("F9"));
        // end to end: anchor-derived segment start drives the cue at the right playhead
        var a = new MomSpeechAdapter(); a.SetSpeaking(true);
        a.Submit(Rec("Q", 0, "center", 0.0, 0.2, "MBP", 0.2, 0.6, "OPEN_AA"), anchor / (double)freq);
        double clockAtAnchor = anchor / (double)freq;
        Step(a, clockAtAnchor - 0.05, clockAtAnchor + 0.1);
        var w = Step(a, clockAtAnchor + 0.1, clockAtAnchor + 0.15);   // inside MBP
        float mbp = w[1][1];
        w = Step(a, clockAtAnchor + 0.15, clockAtAnchor + 0.4);       // inside OPEN_AA
        Check("g2 cue time maps through anchor", mbp > 0.999f && w[1][4] > 0.85f, "t+0.15 s MBP=" + mbp.ToString("F2") + ", t+0.40 s AA=" + w[1][4].ToString("F2"));
        Check("g3 Stopwatch is QPC", Stopwatch.Frequency > 0 && Stopwatch.IsHighResolution, "Stopwatch.Frequency=" + Stopwatch.Frequency + " HighRes=" + Stopwatch.IsHighResolution);
    }

    // (h) bonus: contiguous chunks ---------------------------------------------------
    static void H_Contiguous()
    {
        var a = new MomSpeechAdapter(); a.SetSpeaking(true);
        a.Submit(Rec("A", 0, "center", 0, 0.3, "OPEN_AA"), 0);
        a.Submit(Rec("A", 1, "center", 0, 0.3, "OPEN_AA"), 0.32);   // 20 ms gap between chunks
        float min = 1f; for (double t = 0.0; t <= 0.6; t += 1.0 / 120) { var x = a.Evaluate(t); if (t >= 0.15) min = Math.Min(min, x[1][4]); }
        Check("h1 contiguous chunks do not force a closure", min > 0.85f, "min AA across chunk boundary = " + min.ToString("F2"));
    }

    // (i) the real file path: state + cues + cancel through MomSignalBus.Poll -----------
    static void I_FileBus()
    {
        string dir = Path.Combine(Path.GetTempPath(), "mom-bridge-check-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(dir);
        var go = new GameObject("busCheck"); var bus = go.AddComponent<MomSignalBus>(); bus.busDir = dir;
        try
        {
            long qf = Stopwatch.Frequency; long anchor = Stopwatch.GetTimestamp() - qf / 20;   // audio began 50 ms ago
            var f = new MomCueFile { sessionId = "S", turnId = "T1", segmentSequence = 0, headId = "left", anchorQpc = anchor, qpcFrequency = qf };
            f.cues = new[] { new MomCueDto { startSeconds = 0, endSeconds = 3, shape = "OPEN_AA" } };
            File.WriteAllText(Path.Combine(dir, ".voice_state"), "speaking");
            File.WriteAllText(Path.Combine(dir, ".voice_cues"), JsonUtility.ToJson(f));
            double now = MomSignalBus.ClockNow(0);
            bus.Poll(now);
            float[][] w = null; double t = now; for (; t < now + 0.3; t += 1.0 / 60) w = bus.adapter.Evaluate(t);
            Check("i1 file bus: speaking + cues drive the routed head", bus.adapter.SegmentCount == 1 && !bus.adapter.Degraded && w[0][4] > 0.85f && w[1][4] == 0f, "left AA=" + w[0][4].ToString("F2") + " center AA=" + w[1][4].ToString("F2") + " status=" + bus.Status);
            File.WriteAllText(Path.Combine(dir, ".voice_state"), "idle");
            bus.Poll(t); double tStop = t; double reached = -1;
            for (; t <= tStop + 0.2; t += 1.0 / 60) { w = bus.adapter.Evaluate(t); if (reached < 0 && w[0][0] >= 0.999f) reached = t - tStop; }
            Check("i2 file bus: .voice_state idle -> rest within 100 ms", reached >= 0 && reached <= 0.1, (reached * 1000).ToString("F1") + " ms");
            // older (session, turn, seq) record is ignored
            File.WriteAllText(Path.Combine(dir, ".voice_state"), "speaking");
            f.segmentSequence = 0; f.anchorQpc = Stopwatch.GetTimestamp();
            System.Threading.Thread.Sleep(30);
            File.WriteAllText(Path.Combine(dir, ".voice_cues"), JsonUtility.ToJson(f));
            bus.Poll(MomSignalBus.ClockNow(0));
            Check("i3 file bus: duplicate (session,turn,seq) ignored", bus.adapter.SegmentCount == 1 && bus.adapter.LastError == "duplicate_or_obsolete", "segments=" + bus.adapter.SegmentCount + " err=" + bus.adapter.LastError);
            // waveform only, no cues in a fresh dir: degraded
            string dir2 = Path.Combine(dir, "wave"); Directory.CreateDirectory(dir2);
            var bus2 = new GameObject("bus2").AddComponent<MomSignalBus>(); bus2.busDir = dir2;
            File.WriteAllText(Path.Combine(dir2, ".voice_state"), "speaking");
            var sb = new StringBuilder("{\"ts\":1.0,\"samples\":["); for (int i = 0; i < 64; i++) sb.Append(i > 0 ? "," : "").Append(i % 2 == 0 ? "8000.0" : "-8000.0"); sb.Append("]}");
            File.WriteAllText(Path.Combine(dir2, ".voice_waveform"), sb.ToString());
            double n2 = MomSignalBus.ClockNow(0); bus2.Poll(n2); float[][] w2 = null; for (double u = n2; u < n2 + 0.3; u += 1.0 / 60) w2 = bus2.adapter.Evaluate(u);
            Check("i4 waveform without cues -> degraded amplitude mode", bus2.adapter.Degraded && !string.IsNullOrEmpty(bus2.adapter.DegradedReason) && w2[1][3] > 0.2f && w2[1][4] == 0f, "Degraded=" + bus2.adapter.Degraded + " EH=" + w2[1][3].ToString("F2") + " reason=" + bus2.adapter.DegradedReason);
            UnityEngine.Object.DestroyImmediate(bus2.gameObject);
            // a record shaped exactly like the backtalk patch writes it (phoneme cues, headId "", anchor in perf_counter_ns)
            string dir3 = Path.Combine(dir, "py"); Directory.CreateDirectory(dir3);
            var bus3 = new GameObject("bus3").AddComponent<MomSignalBus>(); bus3.busDir = dir3;
            long anchorNs = (long)((Stopwatch.GetTimestamp() / (double)Stopwatch.Frequency - 0.2) * 1e9);
            File.WriteAllText(Path.Combine(dir3, ".voice_state"), "speaking");
            File.WriteAllText(Path.Combine(dir3, ".voice_cues"), "{\"schema\":\"mom.avatar.cue/1\",\"sessionId\":\"backtalk-1-2\",\"turnId\":\"1\",\"segmentSequence\":0,\"headId\":\"\",\"timeBase\":\"source_audio_seconds\",\"sourceSampleRateHz\":24000,\"cues\":[{\"startSeconds\":0.0,\"endSeconds\":0.12,\"phoneme\":\"\"},{\"startSeconds\":0.12,\"endSeconds\":0.5,\"phoneme\":\"ɑ\"}],\"anchorQpc\":" + anchorNs + ",\"qpcFrequency\":1000000000}");
            double n3 = MomSignalBus.ClockNow(0); bus3.Poll(n3); float[][] w3 = null; for (double u = n3; u < n3 + 0.1; u += 1.0 / 60) w3 = bus3.adapter.Evaluate(u);
            Check("i5 file bus: backtalk-shaped record (phoneme cues, ns anchor, headId empty)", bus3.adapter.SegmentCount == 1 && w3[1][4] > 0.85f && bus3.adapter.ActiveRoute == MomSpeechAdapter.Center, "segments=" + bus3.adapter.SegmentCount + " center AA=" + w3[1][4].ToString("F2") + " err=" + bus3.adapter.LastError);
            UnityEngine.Object.DestroyImmediate(bus3.gameObject);
        }
        finally { UnityEngine.Object.DestroyImmediate(go); try { Directory.Delete(dir, true); } catch (IOException) { } }
    }
}
