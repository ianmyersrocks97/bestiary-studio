using System;
using UnityEngine;

public static class StudioPart2Checks {
    static void Require(bool ok, string msg) {
        if (!ok) throw new Exception("StudioPart2Checks: " + msg);
    }

    static bool Finite(Vector3 v) => float.IsFinite(v.x) && float.IsFinite(v.y) && float.IsFinite(v.z);
    static bool Finite(Quaternion q) => float.IsFinite(q.x) && float.IsFinite(q.y) && float.IsFinite(q.z) && float.IsFinite(q.w);
    static float Range(float[] a, int start, int count) {
        float min = float.PositiveInfinity, max = float.NegativeInfinity;
        for (int i = start; i < start + count; i++) {
            if (a[i] < min) min = a[i];
            if (a[i] > max) max = a[i];
        }
        return max - min;
    }

    public static void Verify() {
        VerifyDirectorTransitions();
        VerifyCalibrationClamping();
        VerifyCameraZoom();
        VerifyStationarity();
        VerifyWorldPacing();
        StudioWorldSurfaceChecks.Verify();
        VerifyListeningTilt();
        Debug.Log("BESTIARY_PART2_CHECKS_OK");
    }

    static void VerifyDirectorTransitions() {
        var d = new ConversationCameraDirector();
        d.Reset("s1");
        Require(d.State == "idle", "director starts idle");
        d.Tick(true, false, false, false, "neutral", 0.1f);
        Require(d.State == "connecting", "connect -> connecting");
        for (int i = 0; i < 20; i++) d.Tick(true, false, false, false, "neutral", 0.1f);
        Require(d.State == "idle", "connected -> idle");
        d.Tick(true, false, true, true, "neutral", 0.1f);
        Require(d.State == "listening", "host speech wins -> listening even with audio true");
        d.Reset("s2");
        for (int i = 0; i < 20; i++) d.Tick(true, false, false, false, "neutral", 0.1f);
        d.Tick(true, false, false, true, "neutral", 0.1f);
        Require(d.State == "speaking", "speaking only when audioPlaying");
        d.Tick(true, false, false, false, "neutral", 0.1f);
        Require(d.State != "speaking", "audio false does not stay speaking");
    }

    static void VerifyCalibrationClamping() {
        var c = new SelfieCalibration {
            camera_mode = "bogus", movement_mode = "bogus", deformation_kind = "bogus",
            face_anchor = new float[] { float.NaN, float.PositiveInfinity },
            face_safe_rect = new float[] { float.NegativeInfinity, float.NaN, 2f, -1f },
            normal_distance = float.NaN, fov = float.PositiveInfinity,
            max_yaw = float.NaN, max_pitch = float.NegativeInfinity, roll_degrees = float.PositiveInfinity, deformation = float.NaN,
            route_half_length = float.NaN, route_speed = float.PositiveInfinity, overscan_x = float.NaN, overscan_y = float.NegativeInfinity
        };
        c.Clamp();
        Require(c.camera_mode == "selfie", "unsupported camera mode clamped");
        Require(c.movement_mode == "standing", "unsupported movement mode clamped");
        Require(c.deformation_kind == "humanoid", "unsupported deformation kind clamped");
        Require(float.IsFinite(c.normal_distance) && float.IsFinite(c.fov), "distance/fov finite after clamp");
        Require(float.IsFinite(c.max_yaw) && float.IsFinite(c.max_pitch) && float.IsFinite(c.roll_degrees) && float.IsFinite(c.deformation), "angles/deformation finite");
        Require(c.max_yaw >= 0 && c.max_yaw <= 12, "max_yaw modest");
        Require(c.max_pitch >= 0 && c.max_pitch <= 10, "max_pitch modest");
        Require(c.roll_degrees >= 0 && c.roll_degrees <= 3, "roll modest");
        Require(c.deformation >= 0 && c.deformation <= 0.06f, "deformation modest");
        foreach (float f in c.face_anchor) Require(float.IsFinite(f) && f >= 0 && f <= 1, "face_anchor within 0..1");
        foreach (float f in c.face_safe_rect) Require(float.IsFinite(f) && f >= 0 && f <= 1, "face_safe_rect within 0..1");
    }

    static void VerifyCameraZoom() {
        var ctrl = new SelfieCameraController();
        var c = new SelfieCalibration(); c.Clamp();
        ctrl.Reset("zoom");
        SelfiePose prev = ctrl.Tick(c, "connecting", false, 1f / 30f, 0f, 0f);
        float[] framings = new float[120];
        float[] posX = new float[120];
        for (int i = 0; i < 120; i++) {
            SelfiePose p = ctrl.Tick(c, "speaking", false, 1f / 30f, i * 0.1f, 0.5f);
            Require(Finite(p.position) && Finite(p.rotation) && float.IsFinite(p.distance) && float.IsFinite(p.framing) && float.IsFinite(p.roll), "pose finite");
            Require(p.framing <= 2.0001f, "framing <= 2");
            Require(p.distance > 0, "distance > 0");
            Require(Mathf.Abs(p.framing - prev.framing) < 0.13f, "successive framing change < 0.13");
            framings[i] = p.framing;
            posX[i] = p.position.x;
            prev = p;
        }
        int distinct = 0;
        for (int i = 1; i < 120; i++) if (Mathf.Abs(framings[i] - framings[i - 1]) > 1e-5f) distinct++;
        Require(distinct > 20, "many distinct intermediate zoom sizes");
        Require(Range(posX, 0, 40) > Range(posX, 80, 40) + 0.001f, "more instability during zoom than when settled");
    }

    static void VerifyStationarity() {
        var cFixed = new SelfieCalibration { camera_mode = "fixed" }; cFixed.Clamp();
        var ctrlF = new SelfieCameraController();
        ctrlF.Reset("fixed");
        SelfiePose first = ctrlF.Tick(cFixed, "speaking", false, 0.05f, 0.7f, 0.8f);
        for (int i = 0; i < 30; i++) {
            SelfiePose p = ctrlF.Tick(cFixed, i % 3 == 0 ? "listening" : (i % 2 == 0 ? "speaking" : "reaction"), false, 0.01f * (i + 1), i * 0.3f, i % 2 == 0 ? 1f : 0f);
            Require(p.position == first.position && p.framing == first.framing && p.distance == first.distance, "fixed camera exactly constant");
            Require(p.roll == 0, "fixed camera zero roll");
        }
        var cRM = new SelfieCalibration(); cRM.Clamp();
        var ctrlR = new SelfieCameraController();
        ctrlR.Reset("rm");
        SelfiePose r0 = ctrlR.Tick(cRM, "speaking", true, 0.05f, 0.7f, 0.8f);
        for (int i = 0; i < 20; i++) {
            SelfiePose p = ctrlR.Tick(cRM, "listening", true, 0.04f, 0.2f, 0.9f);
            Require(p.position == r0.position && p.framing == r0.framing && p.distance == r0.distance, "reduced motion stationary");
        }
    }

    static void VerifyWorldPacing() {
        var cW = new SelfieCalibration { movement_mode = "pacing", camera_mode = "selfie", route_half_length = 1f, route_speed = 0.32f }; cW.Clamp();
        var wd = new WorldDirector();
        float dt = 1f / 60f;
        int frames = (int)(60f / dt);
        wd.Reset();
        bool allFinite = true;
        float minPos = float.PositiveInfinity, maxPos = float.NegativeInfinity;
        bool sawNegDir = false, sawPosDir = false;
        for (int i = 0; i < frames; i++) {
            wd.Tick(cW, true, false, dt);
            allFinite &= float.IsFinite(wd.RoutePosition) && float.IsFinite(wd.GaitPhase) && float.IsFinite(wd.GaitAmount) && float.IsFinite(wd.Direction) && float.IsFinite(wd.TurnBlend);
            if (wd.RoutePosition < minPos) minPos = wd.RoutePosition;
            if (wd.RoutePosition > maxPos) maxPos = wd.RoutePosition;
            if (wd.Direction < 0) sawNegDir = true;
            if (wd.Direction > 0) sawPosDir = true;
        }
        Require(allFinite, "world pacing all finite");
        Require(minPos >= -1.0001f && maxPos <= 1.0001f, "pacing stays inside halfLength");
        Require(minPos < -0.3f && maxPos > 0.3f, "pacing visits both sides");
        Require(sawNegDir && sawPosDir, "pacing reverses smoothly");
        wd.Reset();
        for (int i = 0; i < 100; i++) wd.Tick(cW, false, false, dt);
        Require(Mathf.Abs(wd.RoutePosition) < 1e-4f, "standing no travel");
        wd.Reset();
        for (int i = 0; i < 100; i++) wd.Tick(cW, true, false, dt);
        float hold = wd.RoutePosition;
        for (int i = 0; i < 200; i++) wd.Tick(cW, false, false, dt);
        float held = wd.RoutePosition;
        for (int i = 0; i < 50; i++) wd.Tick(cW, false, false, dt);
        Require(Mathf.Abs(wd.RoutePosition - held) < 1e-4f, "stop holds position after deceleration");
        Require(float.IsFinite(wd.RoutePosition), "stopped position finite");
    }

    static void VerifyListeningTilt() {
        var c = new SelfieCalibration(); c.Clamp();
        Require(c.listening_pitch_degrees >= 0 && c.listening_pitch_degrees <= 35, "listening pitch clamped 0..35");
        Require(c.max_pitch >= 0 && c.max_pitch <= 10, "normal grip pitch bounded 0..10");

        // First listening entry sustained high (+1), hold does not expire within the window.
        var a = new SelfieCameraController(); a.Reset("listen-a");
        bool sawPositive=false, sawNegative=false;
        float firstSustained=0;
        for (int i=0;i<100;i++) {
            SelfiePose p = a.Tick(c, "listening", false, 1f/30f, 0f, 0f);
            Require(Finite(p.position) && Finite(p.rotation) && float.IsFinite(p.distance) && float.IsFinite(p.framing), "listening pose finite");
            Require(p.framing >= 1f && p.framing <= 1.7001f, "listening framing within 1..1.7");
            if (p.listeningTilt > 0.1f) sawPositive=true;
            if (p.listeningTilt < -0.1f) sawNegative=true;
            if (i >= 50) firstSustained = p.listeningTilt;
        }
        Require(sawPositive && !sawNegative, "first listening entry sustained high");
        Require(firstSustained > 0.5f, "first entry tilt reaches high");
        Require(a.Pose.position.y > 0, "high phone camera sits above face");
        Require(a.Pose.framing < 2f, "listening does not close all views to 2x");

        // Leaving eases to near 0 (no snap).
        for (int i=0;i<120;i++) a.Tick(c, "speaking", false, 1f/30f, 0f, 0f);
        Require(Mathf.Abs(a.Pose.listeningTilt) < 0.05f, "leaving listening settles near 0");

        // Next entry sustained low (-1).
        for (int i=0;i<100;i++) {
            SelfiePose p = a.Tick(c, "listening", false, 1f/30f, 0f, 0f);
            if (p.listeningTilt < -0.1f) sawNegative=true;
            if (p.listeningTilt > 0.1f) sawPositive=true;
        }
        Require(a.Pose.listeningTilt < -0.5f, "next entry sustained low");
        Require(a.Pose.position.y < 0, "low phone camera sits below face");

        // Long listening: both signs seen as the hold expires and alternates.
        var b = new SelfieCameraController(); b.Reset("listen-b");
        sawPositive=false; sawNegative=false;
        for (int i=0;i<300;i++) {
            SelfiePose p = b.Tick(c, "listening", false, 0.5f, 0f, 0f);
            if (p.listeningTilt > 0.1f) sawPositive=true;
            if (p.listeningTilt < -0.1f) sawNegative=true;
        }
        Require(sawPositive && sawNegative, "both signs seen in long listening");

        // Per-frame tilt has no jump.
        var d = new SelfieCameraController(); d.Reset("listen-d");
        float prev=0; bool noJump=true;
        for (int i=0;i<100;i++) {
            SelfiePose p = d.Tick(c, "listening", false, 1f/30f, 0f, 0f);
            if (i>0 && Mathf.Abs(p.listeningTilt-prev) > 0.5f) noJump=false;
            prev=p.listeningTilt;
        }
        Require(noJump, "per-frame tilt no jump");

        // Exactly zero listeningTilt for fixed and reduced motion.
        var cf = new SelfieCalibration { camera_mode = "fixed" }; cf.Clamp();
        var f = new SelfieCameraController(); f.Reset("fixed-listen");
        for (int i=0;i<50;i++) { SelfiePose p = f.Tick(cf, "listening", false, 0.05f, 0f, 0f); Require(p.listeningTilt == 0f, "fixed camera exactly zero listeningTilt"); }
        var cr = new SelfieCalibration(); cr.Clamp();
        var r = new SelfieCameraController(); r.Reset("rm-listen");
        for (int i=0;i<50;i++) { SelfiePose p = r.Tick(cr, "listening", true, 0.05f, 0f, 0f); Require(p.listeningTilt == 0f, "reduced motion exactly zero listeningTilt"); }
    }
}
