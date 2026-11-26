using System;
using System.Collections.Generic;
using UnityEngine;

[Serializable] public class PhonemeCue {
    public float start_ms, end_ms;
    public string phoneme, viseme;
}

public partial class Studio {
    static readonly HashSet<string> PhonemeShapes = new HashSet<string> { "REST", "AI", "E", "O", "MBP", "FV", "L", "TH" };
    PhonemeCue[] playingPhonemes = Array.Empty<PhonemeCue>();
    string phonemeSegment = "", playingViseme = "REST", loggedViseme = "";
    int phonemeCursor;
    readonly HashSet<string> loggedPhonemeShapes = new HashSet<string>();

    void BindPhonemeTiming(PhonemeCue[] cues, string segment, float durationMs) {
        playingPhonemes = Array.Empty<PhonemeCue>(); phonemeSegment = "";
        playingViseme = "REST"; loggedViseme = ""; phonemeCursor = 0;
        loggedPhonemeShapes.Clear();
        if (cues == null || cues.Length == 0) return;
        if (cues.Length > 8192) return;
        float end = 0;
        foreach (var cue in cues) {
            if (cue == null || !PhonemeShapes.Contains(cue.viseme ?? "") || float.IsNaN(cue.start_ms) || float.IsNaN(cue.end_ms)
                || float.IsInfinity(cue.start_ms) || float.IsInfinity(cue.end_ms) || cue.start_ms < end
                || cue.end_ms < cue.start_ms || cue.end_ms > durationMs + .6f) {
                Debug.LogWarning("Bestiary rejected invalid phoneme timing; using envelope motion."); return;
            }
            end = cue.end_ms;
        }
        playingPhonemes = cues; phonemeSegment = segment;
        Debug.Log("Bestiary phoneme timeline bound segment=" + segment + " events=" + cues.Length + " duration_ms=" + durationMs.ToString("F1"));
    }

    void UpdatePhonemeShape() {
        var speech=ActualVoiceSource();
        bool speaking = connected && program && speech != null && speech.isPlaying && !outputMuted
            && ActualVoiceCurrent();
        if (!speaking) { playingViseme = "REST"; return; }
        if (phonemeSegment != ActualVoiceSegment() || playingPhonemes.Length == 0) { playingViseme = null; return; }
        float timeMs = speech.timeSamples * 1000f / speech.clip.frequency;
        // Audio playback owns the clock; renderer frame rate does not accumulate drift.
        if (phonemeCursor >= playingPhonemes.Length || timeMs < playingPhonemes[phonemeCursor].start_ms) phonemeCursor = 0;
        while (phonemeCursor < playingPhonemes.Length && timeMs >= playingPhonemes[phonemeCursor].end_ms) phonemeCursor++;
        playingViseme = phonemeCursor < playingPhonemes.Length && timeMs >= playingPhonemes[phonemeCursor].start_ms
            ? playingPhonemes[phonemeCursor].viseme : "REST";
        if (playingViseme != loggedViseme) {
            loggedViseme = playingViseme;
            // Bound release diagnostics to one entry per family per segment.
            if (loggedPhonemeShapes.Add(playingViseme))
                Debug.Log("Bestiary phoneme shape segment=" + playedSegment + " viseme=" + playingViseme + " time_ms=" + timeMs.ToString("F1"));
        }
        var caller = Array.Find(ArtCallers, c => c.character_id == publicState.character_id);
        foreach (var frame in caller?.rig?.viseme_frames ?? Array.Empty<ArtVisemeFrameDto>()) EnsureArtTexture(frame.artifact_id);
    }
}
