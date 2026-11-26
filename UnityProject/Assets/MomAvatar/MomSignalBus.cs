using System;
using System.Diagnostics;
using System.IO;
using UnityEngine;

/// <summary>Polls MOM's file signal bus (D:/MOM Rig/backtalk by default) at ~30 Hz and drives a MomSpeechAdapter.
/// Files: .voice_state (idle|listening|thinking|speaking), .voice_waveform (JSON {ts, samples[64]}), and the optional NEW .voice_cues
/// (one mom.avatar.cue/1 record + anchorQpc + qpcFrequency). Playhead = (now - anchor) / freq + calibrationOffsetSeconds, on the QPC clock
/// shared by Python perf_counter_ns and Stopwatch.GetTimestamp. Reads are non-locking (FileShare.ReadWrite|Delete); reads of the two small
/// files reuse one byte buffer, only the rare .voice_cues parse allocates.</summary>
public sealed class MomSignalBus : MonoBehaviour
{
    public const string DefaultDir = "D:/MOM Rig/backtalk";
    public string busDir = DefaultDir;
    public double calibrationOffsetSeconds = 0.0;
    public float pollHz = 30f;
    public bool pollFiles = true;                       // false: fixture mode, the bus only evaluates
    public MomSpeechAdapter adapter = new MomSpeechAdapter();
    public Action<int, float[]> sink;                   // (MomHead id 1 left / 2 center / 3 right, weights[9])  MARK: MERGE-SINK binds MomHeadRig.SetSpeechWeights
    public string Status = "";

    readonly byte[] buf = new byte[16384];
    readonly float[] wave = new float[64];
    float nextPoll;
    long cuesStamp = -1;
    bool wasSpeaking;

    /// <summary>Playhead / adapter-clock math. Both timestamps are QPC ticks with their own frequency. Result in seconds.</summary>
    public static double Playhead(long nowTicks, long nowFreq, long anchorQpc, long anchorFreq, double calibrationOffset)
    {
        return nowTicks / (double)nowFreq - anchorQpc / (double)anchorFreq + calibrationOffset;
    }
    public static double ClockNow(double calibrationOffset) { return Stopwatch.GetTimestamp() / (double)Stopwatch.Frequency + calibrationOffset; }

    public static string ArgValue(string name)
    {
        var a = Environment.GetCommandLineArgs();
        for (int i = 0; i < a.Length - 1; i++) if (a[i] == name) return a[i + 1];
        return null;
    }

    void Awake() { var d = ArgValue("-mom-bus"); if (!string.IsNullOrEmpty(d)) busDir = d; }

    void Update()
    {
        double now = ClockNow(calibrationOffsetSeconds);
        if (pollFiles && Time.unscaledTime >= nextPoll)
        {
            nextPoll = Time.unscaledTime + 1f / Mathf.Max(1f, pollHz);
            Poll(now);
        }
        var w = adapter.Evaluate(now);
        if (sink != null) for (int h = 0; h < MomSpeechAdapter.Heads; h++) sink(h + 1, w[h]);
    }

    static int ReadShared(string path, byte[] b)
    {
        try
        {
            using (var f = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete))
                return f.Read(b, 0, b.Length);
        }
        catch (IOException) { return -1; }
        catch (UnauthorizedAccessException) { return -1; }
    }

    static bool StartsWith(byte[] b, int n, string s)
    {
        int i = 0; while (i < n && (b[i] == ' ' || b[i] == '\n' || b[i] == '\r' || b[i] == '\t' || b[i] == 0xEF || b[i] == 0xBB || b[i] == 0xBF)) i++;
        if (n - i < s.Length) return false;
        for (int k = 0; k < s.Length; k++) if (b[i + k] != s[k]) return false;
        return true;
    }

    /// <summary>One poll. Public so the checks and tools can drive it with a synthetic clock.</summary>
    public void Poll(double now)
    {
        string dir = busDir;
        int n = ReadShared(Path.Combine(dir, ".voice_state"), buf);
        bool speaking = n > 0 && StartsWith(buf, n, "speaking");
        adapter.SetSpeaking(speaking);

        // cues: parse only when the file changed
        string cuesPath = Path.Combine(dir, ".voice_cues");
        long stamp = -1;
        try { if (File.Exists(cuesPath)) stamp = File.GetLastWriteTimeUtc(cuesPath).Ticks; } catch (IOException) { }
        if (stamp >= 0 && stamp != cuesStamp)
        {
            cuesStamp = stamp;
            int cn = ReadShared(cuesPath, buf);
            if (cn > 0) HandleCues(System.Text.Encoding.UTF8.GetString(buf, 0, cn), now);
        }

        if (speaking)
        {
            // waveform fallback: the amplitude mouth runs only while no fresh cues cover this playhead
            string wavePath = Path.Combine(dir, ".voice_waveform");
            bool fresh = false;
            try { fresh = File.Exists(wavePath) && (DateTime.UtcNow - File.GetLastWriteTimeUtc(wavePath)).TotalSeconds < 0.4; } catch (IOException) { }
            int wn = fresh ? ReadShared(wavePath, buf) : -1;
            if (wn > 0 && ParseWaveLevel(wn, out float level))
            {
                adapter.SetAmplitude(level);
                if (!adapter.HasFreshCues(now) && !adapter.Degraded)
                    adapter.SetDegraded("amplitude only: no fresh .voice_cues (backtalk cue patch not applied, or non-Kokoro voice)");
            }
        }
        else if (wasSpeaking) adapter.SetAmplitude(0f);
        wasSpeaking = speaking;
        Status = speaking ? (adapter.Degraded ? "speaking(degraded)" : "speaking") : "idle";
    }

    void HandleCues(string json, double now)
    {
        MomCueFile f;
        try { f = JsonUtility.FromJson<MomCueFile>(json); } catch (Exception) { f = null; }
        if (f == null) { UnityEngine.Debug.LogWarning("MomSignalBus: unreadable .voice_cues"); return; }
        if (f.cancel) { adapter.Cancel(f.sessionId, f.turnId); return; }
        if (f.qpcFrequency <= 0 || f.anchorQpc <= 0) { UnityEngine.Debug.LogWarning("MomSignalBus: .voice_cues without a QPC anchor"); return; }
        double segStart = f.anchorQpc / (double)f.qpcFrequency;
        double clockNow = Stopwatch.GetTimestamp() / (double)Stopwatch.Frequency;   // anchor domain, offset-free
        if (segStart > clockNow + 10.0) { UnityEngine.Debug.LogWarning("MomSignalBus: .voice_cues anchor is in the future (stale file from another boot?)"); return; }
        var r = adapter.Submit(f, segStart);   // adapter clock = QPC seconds + calibration offset; segStart stays the raw anchor
        if (r == MomSubmit.Rejected) UnityEngine.Debug.LogWarning("MomSignalBus: cue record rejected: " + adapter.LastError);
    }

    // Parses {"ts":..,"samples":[...]} into wave[]; level = RMS scaled. Peak > 1.5 means int16 units.
    bool ParseWaveLevel(int n, out float level)
    {
        level = 0f;
        int i = 0, count = 0;
        // find "samples"
        for (; i + 8 < n; i++) if (buf[i] == 's' && buf[i + 1] == 'a' && buf[i + 2] == 'm' && buf[i + 3] == 'p' && buf[i + 4] == 'l' && buf[i + 5] == 'e' && buf[i + 6] == 's') break;
        while (i < n && buf[i] != '[') i++;
        i++;
        while (i < n && count < wave.Length)
        {
            while (i < n && (buf[i] == ' ' || buf[i] == ',' || buf[i] == '\n' || buf[i] == '\r')) i++;
            if (i >= n || buf[i] == ']') break;
            bool neg = false; if (buf[i] == '-') { neg = true; i++; }
            double v = 0; while (i < n && buf[i] >= '0' && buf[i] <= '9') { v = v * 10 + (buf[i] - '0'); i++; }
            if (i < n && buf[i] == '.') { i++; double sc = 0.1; while (i < n && buf[i] >= '0' && buf[i] <= '9') { v += (buf[i] - '0') * sc; sc *= 0.1; i++; } }
            if (i < n && (buf[i] == 'e' || buf[i] == 'E')) { i++; bool en = false; if (i < n && (buf[i] == '-' || buf[i] == '+')) { en = buf[i] == '-'; i++; } int ex = 0; while (i < n && buf[i] >= '0' && buf[i] <= '9') { ex = ex * 10 + (buf[i] - '0'); i++; } v *= Math.Pow(10, en ? -ex : ex); }
            wave[count++] = (float)(neg ? -v : v);
        }
        if (count == 0) return false;
        float peak = 0f, sum = 0f;
        for (int k = 0; k < count; k++) { float a = Mathf.Abs(wave[k]); if (a > peak) peak = a; }
        float scale = peak > 1.5f ? 1f / 32768f : 1f;
        for (int k = 0; k < count; k++) { float a = wave[k] * scale; sum += a * a; }
        level = Mathf.Clamp01(Mathf.Sqrt(sum / count) * 4f);
        return true;
    }
}
