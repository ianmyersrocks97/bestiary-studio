using System;
using System.Collections.Generic;

// Speech adapter for the MOM three-head avatar (PLAN §7). Pure logic: no UnityEngine dependency.
// Internal shapes are by INDEX in CONTRACT order; bind Names to the MomShape enum at merge (MARK: MERGE-SHAPE-ENUM).

/// <summary>Internal mouth shapes and the phoneme/viseme mapping tables.</summary>
public static class MomSpeechShapes
{
    public const int REST = 0, MBP = 1, NARROW_EE_TEETH = 2, OPEN_EH = 3, OPEN_AA = 4, ROUND_O = 5, PUCKER_UW = 6, FV = 7, L = 8, Count = 9;
    public static readonly string[] Names = { "REST", "MBP", "NARROW_EE_TEETH", "OPEN_EH", "OPEN_AA", "ROUND_O", "PUCKER_UW", "FV", "L" };

    public static int IndexOf(string name)
    {
        if (name == null) return -1;
        for (int i = 0; i < Names.Length; i++) if (Names[i] == name) return i;
        return -1;
    }

    /// <summary>Kokoro/Misaki IPA codepoint to shape. second >= 0 for a Misaki diphthong capital: the cue time is split in half, first then second.
    /// Case matters only for the diphthong capitals A I W Y O Q; every other capital is folded to lower case.</summary>
    public static int Map(char c, out int second)
    {
        second = -1;
        switch (c)
        {
            case 'A': second = NARROW_EE_TEETH; return OPEN_EH;
            case 'I': second = NARROW_EE_TEETH; return OPEN_AA;
            case 'W': second = PUCKER_UW; return OPEN_AA;
            case 'Y': second = NARROW_EE_TEETH; return ROUND_O;
            case 'O': case 'Q': second = PUCKER_UW; return ROUND_O;
        }
        switch (char.ToLowerInvariant(c))
        {
            case 'm': case 'b': case 'p': return MBP;
            case 'f': case 'v': return FV;
            case 'l': case 'ɫ': case 'θ': case 'ð': return L;
            case 'u': case 'ʊ': case 'w': case 'ʍ': return PUCKER_UW;
            case 'o': case 'ɔ': case 'ɚ': case 'ɝ': return ROUND_O;
            case 'a': case 'ɑ': case 'ɒ': return OPEN_AA;
            case 'ɛ': case 'ə': case 'ʌ': case 'ɜ': case 'ɐ': case 'æ': case 'ɪ': case 'ᵊ': case 'ᵻ': return OPEN_EH;
            case 'i': case 'j': case 'e':
            case 's': case 'z': case 'ʃ': case 'ʒ': case 'ʧ': case 'ʤ': case 't': case 'd': case 'n': case 'k': case 'g': case 'ɡ':
            case 'ŋ': case 'h': case 'ɹ': case 'r': case 'ɾ': case 'x': case 'c': case 'ç': case 'ɣ': case 'ʔ': case 'ɦ': case 'ʂ':
            case 'ʐ': case 'ɕ': case 'ʑ': case 'ɥ': case 'ɰ': case 'ɻ': case 'ɽ': case 'ɨ': case 'ɘ': case 'ɤ': case 'ʏ': case 'y':
                return NARROW_EE_TEETH;
            default: return REST;   // silence, spaces, punctuation, stress and length marks, digits, unknowns
        }
    }

    /// <summary>Bestiary 8-viseme fallback, used only when a cue has no usable phoneme. Documented lossy grouping:
    /// AI->OPEN_AA (Bestiary's AI group also holds the EH vowels, so they open wide), E->NARROW_EE_TEETH, O->ROUND_O (PUCKER_UW is
    /// unreachable by viseme), MBP->MBP, FV->FV, L->L, TH->L (tongue visible), REST->REST. Unknown -> REST.</summary>
    public static int FromViseme(string v)
    {
        switch (v)
        {
            case "AI": return OPEN_AA;
            case "E": return NARROW_EE_TEETH;
            case "O": return ROUND_O;
            case "MBP": return MBP;
            case "FV": return FV;
            case "L": return L;
            case "TH": return L;
            default: return REST;
        }
    }

    public static float DefaultWeight(int shape)
    {
        switch (shape)
        {
            case MBP: return 1f;
            case OPEN_AA: return 0.9f;
            case NARROW_EE_TEETH: return 0.6f;
            default: return 0.8f;
        }
    }
}

[Serializable] public class MomCueDto { public double startSeconds, endSeconds; public string shape, phoneme, viseme; public float weight = -1000f; /* -1000 = absent: use the shape default */ }

/// <summary>mom.avatar.cue/1. A cue may omit shape and carry phoneme (preferred) or viseme instead; Normalize resolves it and splits diphthongs.</summary>
[Serializable] public class MomCueRecord
{
    public string schema = "mom.avatar.cue/1";
    public string sessionId, turnId;
    public int segmentSequence;
    public string headId = "center";
    public string timeBase = "source_audio_seconds";
    public int sourceSampleRateHz = 24000;
    public MomCueDto[] cues = new MomCueDto[0];
}

/// <summary>The .voice_cues file: a cue record plus the QPC anchor of the instant that segment's audio began to play.
/// anchorQpc is in units of 1/qpcFrequency seconds (Python sends perf_counter_ns with qpcFrequency 1e9). cancel=true cancels (session, turn).</summary>
[Serializable] public class MomCueFile : MomCueRecord { public long anchorQpc; public long qpcFrequency; public bool cancel; }

public enum MomSubmit { Accepted, Rejected, Ignored }

public sealed class MomSpeechAdapter
{
    public const int Heads = 3, Left = 0, Center = 1, Right = 2, Chorus = 3;
    public const int MaxCues = 8192;
    public const double PhraseRestSeconds = 0.12, ContiguousGapSeconds = 0.10;
    public float FadeSeconds = 0.045f, ClosureFadeSeconds = 0.015f, StopFadeSeconds = 0.03f;

    sealed class Seg
    {
        public double startAbs; public double[] s, e; public int[] shape; public float[] w; public int n; public int cursor;
        public double FirstAbs { get { return startAbs + s[0]; } }
        public double EndAbs { get { return startAbs + e[n - 1]; } }
    }

    readonly List<Seg> segs = new List<Seg>();
    readonly Queue<string> deadOrder = new Queue<string>();
    readonly HashSet<string> dead = new HashSet<string>();
    string curKey; int lastSeq = -1;
    Seg lastSeg;
    int activeRoute = Center, pendingRoute = Center;
    bool speaking; float amplitude;
    double lastT = double.NaN;
    readonly float[][] cur = { new float[MomSpeechShapes.Count], new float[MomSpeechShapes.Count], new float[MomSpeechShapes.Count] };
    readonly float[] target = new float[MomSpeechShapes.Count];

    public string LastError { get; private set; }
    public bool Degraded { get; private set; }
    public string DegradedReason { get; private set; }
    public int ActiveRoute { get { return activeRoute; } }
    public int PendingRoute { get { return pendingRoute; } }
    public string CurrentTurnKey { get { return curKey; } }
    public int SegmentCount { get { return segs.Count; } }

    public static int ParseRoute(string head)
    {
        switch (head)
        {
            case "left": return Left; case "center": return Center; case "right": return Right; case "chorus": return Chorus;
            default: return -1;
        }
    }

    static bool Finite(double d) { return !(double.IsNaN(d) || double.IsInfinity(d)); }

    /// <summary>Validates a record WHOLE and resolves phoneme/viseme cues to shapes. Returns null on success, else the reason.</summary>
    public static string Normalize(MomCueRecord r, out List<int> shapes, out List<double> starts, out List<double> ends, out List<float> weights)
    {
        shapes = new List<int>(); starts = new List<double>(); ends = new List<double>(); weights = new List<float>();
        if (r == null) return "null_record";
        if (r.schema != "mom.avatar.cue/1") return "bad_schema";
        if (string.IsNullOrEmpty(r.sessionId) || string.IsNullOrEmpty(r.turnId)) return "missing_session_or_turn";
        if (r.segmentSequence < 0) return "bad_sequence";
        if (!string.IsNullOrEmpty(r.headId) && ParseRoute(r.headId) < 0) return "bad_head";
        if (r.timeBase != "source_audio_seconds") return "bad_time_base";
        if (r.sourceSampleRateHz <= 0 || r.sourceSampleRateHz > 192000) return "bad_sample_rate";
        if (r.cues == null || r.cues.Length == 0) return "no_cues";
        if (r.cues.Length > MaxCues) return "too_many_cues";
        double prevEnd = 0;
        for (int i = 0; i < r.cues.Length; i++)
        {
            var c = r.cues[i];
            if (c == null) return "null_cue";
            if (!Finite(c.startSeconds) || !Finite(c.endSeconds) || float.IsNaN(c.weight) || float.IsInfinity(c.weight)) return "non_finite";
            if (c.startSeconds < 0 || c.endSeconds < c.startSeconds) return "bad_cue_time";
            if (c.startSeconds < prevEnd - 1e-6) return "out_of_order_or_overlap";
            prevEnd = c.endSeconds;
            int shape, second = -1;
            if (!string.IsNullOrEmpty(c.shape))
            {
                shape = MomSpeechShapes.IndexOf(c.shape);
                if (shape < 0) return "unknown_shape";
            }
            else if (!string.IsNullOrEmpty(c.phoneme) && c.phoneme.Length == 1) shape = MomSpeechShapes.Map(c.phoneme[0], out second);
            else if (!string.IsNullOrEmpty(c.viseme)) shape = MomSpeechShapes.FromViseme(c.viseme);
            else if (c.phoneme != null && c.phoneme.Length == 0) shape = MomSpeechShapes.REST;   // BOS/EOS marker
            else return "unknown_shape";
            float w;
            if (c.weight == -1000f) w = MomSpeechShapes.DefaultWeight(shape);
            else if (c.weight < 0f || c.weight > 1f) return "weight_out_of_range";
            else w = c.weight;
            if (shape == MomSpeechShapes.REST) w = 1f;
            if (second >= 0)
            {
                double mid = 0.5 * (c.startSeconds + c.endSeconds);
                shapes.Add(shape); starts.Add(c.startSeconds); ends.Add(mid); weights.Add(w);
                shapes.Add(second); starts.Add(mid); ends.Add(c.endSeconds); weights.Add(w);
            }
            else { shapes.Add(shape); starts.Add(c.startSeconds); ends.Add(c.endSeconds); weights.Add(w); }
        }
        return null;
    }

    /// <summary>segmentStartSeconds = the instant (same clock as Evaluate's argument) that this segment's audio began to play.</summary>
    public MomSubmit Submit(MomCueRecord r, double segmentStartSeconds)
    {
        List<int> sh; List<double> st, en; List<float> w;
        string err = Normalize(r, out sh, out st, out en, out w);
        if (err == null && !Finite(segmentStartSeconds)) err = "bad_anchor";
        if (err != null) { LastError = err; return MomSubmit.Rejected; }
        string key = r.sessionId + "\u001f" + r.turnId;
        if (dead.Contains(key)) { LastError = "dead_turn"; return MomSubmit.Ignored; }
        if (key == curKey)
        {
            if (r.segmentSequence <= lastSeq) { LastError = "duplicate_or_obsolete"; return MomSubmit.Ignored; }
        }
        else
        {
            if (curKey != null) MarkDead(curKey);   // superseded: an older turn can never come back
            curKey = key; segs.Clear(); lastSeg = null;
        }
        lastSeq = r.segmentSequence;
        var seg = new Seg { startAbs = segmentStartSeconds, n = sh.Count };
        seg.s = st.ToArray(); seg.e = en.ToArray(); seg.shape = sh.ToArray(); seg.w = w.ToArray();
        segs.Add(seg);
        while (segs.Count > 16) segs.RemoveAt(0);
        int route = ParseRoute(r.headId);
        if (route >= 0) pendingRoute = route;
        Degraded = false; DegradedReason = null; LastError = null;
        return MomSubmit.Accepted;
    }

    void MarkDead(string key)
    {
        if (dead.Add(key)) { deadOrder.Enqueue(key); if (deadOrder.Count > 512) dead.Remove(deadOrder.Dequeue()); }
    }

    /// <summary>Clears the turn's cues; later records for it are ignored (the last 512 dead turns are remembered).</summary>
    public void Cancel(string sessionId, string turnId)
    {
        string key = sessionId + "\u001f" + turnId;
        MarkDead(key);
        if (key == curKey) { segs.Clear(); lastSeg = null; lastSeq = -1; curKey = null; }
    }

    public void SetRoute(string head) { int r = ParseRoute(head); if (r >= 0) pendingRoute = r; }
    public void SetRoute(int route) { if (route >= 0 && route <= Chorus) pendingRoute = route; }
    public void SetSpeaking(bool value) { speaking = value; }
    public void SetAmplitude(float level01) { amplitude = level01 < 0f ? 0f : level01 > 1f ? 1f : level01; }
    /// <summary>Amplitude-only mouth. Never counts as vowel-rig completion (PLAN §7 priority 4).</summary>
    public void SetDegraded(string reason) { Degraded = true; DegradedReason = reason; }
    public void ClearDegraded() { Degraded = false; DegradedReason = null; }
    public bool HasFreshCues(double t) { return segs.Count > 0 && segs[segs.Count - 1].EndAbs > t - 0.25; }

    // found = a cue (or a held contiguous pose) applies at t. over = nothing more is scheduled at t (boundary); false inside a gap between cues.
    bool Resolve(double t, out int shape, out float weight, out double cueLen, out Seg seg, out bool over)
    {
        shape = 0; weight = 1f; cueLen = 0; seg = null; over = true;
        int si = -1;
        for (int i = 0; i < segs.Count; i++) if (segs[i].FirstAbs <= t) si = i;
        if (si < 0) return false;
        seg = segs[si];
        double local = t - seg.startAbs;
        if (seg.cursor >= seg.n || local < seg.s[seg.cursor]) seg.cursor = 0;
        int j = seg.cursor;
        while (j < seg.n && local >= seg.e[j]) j++;
        seg.cursor = j < seg.n ? j : seg.n - 1;
        if (j < seg.n && local >= seg.s[j]) { shape = seg.shape[j]; weight = seg.w[j]; cueLen = seg.e[j] - seg.s[j]; over = false; return true; }
        if (j >= seg.n)
        {
            // contiguous next segment: keep the last pose, no forced closure between chunks
            if (si + 1 < segs.Count && segs[si + 1].FirstAbs - seg.EndAbs <= ContiguousGapSeconds)
            {
                int last = seg.n - 1; shape = seg.shape[last]; weight = seg.w[last]; over = false; return true;
            }
            return false;
        }
        over = false;   // gap between cues: REST, not a phrase boundary
        return false;
    }

    /// <summary>Per-head weights (length 9; index 0 REST = remainder) at the playhead. Arrays are reused: copy if you keep them. Call with monotonic t.</summary>
    public float[][] Evaluate(double t)
    {
        double dt = double.IsNaN(lastT) ? 0.0 : t - lastT;
        if (dt < 0) dt = 0; else if (dt > 0.25) dt = 0.25;
        lastT = t;

        Array.Clear(target, 0, target.Length);
        bool boundary = true, closure = false, stopping = !speaking, amplitudeMode = false;
        if (speaking)
        {
            int shape; float w; double len; bool over; Seg seg;
            bool found = Resolve(t, out shape, out w, out len, out seg, out over);
            if (found)
            {
                if (shape != MomSpeechShapes.REST) target[shape] = w;
                closure = shape == MomSpeechShapes.MBP;
                boundary = (shape == MomSpeechShapes.REST && len >= PhraseRestSeconds) || seg != lastSeg;
                lastSeg = seg;
            }
            else
            {
                boundary = over || segs.Count == 0;
                if (over) lastSeg = null;
                if (Degraded && !HasFreshCues(t)) { target[MomSpeechShapes.OPEN_EH] = amplitude * 0.9f; amplitudeMode = true; }
            }
        }
        else lastSeg = null;
        if (pendingRoute != activeRoute && boundary) activeRoute = pendingRoute;

        for (int h = 0; h < Heads; h++)
        {
            bool active = activeRoute == Chorus || activeRoute == h;
            var c = cur[h];
            float sum = 0f;
            for (int k = 1; k < MomSpeechShapes.Count; k++)
            {
                float tg = active ? target[k] : 0f;
                float fade;
                if (stopping) fade = StopFadeSeconds;
                else if (tg > c[k]) fade = k == MomSpeechShapes.MBP ? ClosureFadeSeconds : (amplitudeMode ? 0.02f : FadeSeconds);
                else fade = closure ? ClosureFadeSeconds : (amplitudeMode ? 0.06f : FadeSeconds);   // everything yields fast into a closure
                float step = (float)(dt / fade);
                if (c[k] < tg) c[k] = Math.Min(tg, c[k] + step); else c[k] = Math.Max(tg, c[k] - step);
                sum += c[k];
            }
            c[0] = sum >= 1f ? 0f : 1f - sum;
        }
        return cur;
    }
}
