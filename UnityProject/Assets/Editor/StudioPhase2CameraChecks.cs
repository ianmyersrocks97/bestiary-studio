using System;
using System.Collections.Generic;
using UnityEngine;

public static class StudioPhase2CameraChecks {
    static void Require(bool value, string message) { if (!value) throw new Exception("StudioPhase2CameraChecks: " + message); }
    public static void Verify() {
        foreach (float aspect in new[]{.45f, 1.4f, 2.2f}) {
            float[] bounds={.2f,.2f,.5f,.25f};
            float distance=SelfieCameraController.FullFaceDistance(bounds,aspect,42);
            float tan=Mathf.Tan(21*Mathf.Deg2Rad);
            float width=bounds[2]*5*aspect/(2*distance*tan*(9f/16f));
            float height=bounds[3]*5/(2*distance*tan);
            Require(Mathf.Min(width,height)>1, "reviewed feature bounds fill viewport for each body aspect");
        }
        var c=new SelfieCalibration { ambient_dwell_min=.2f,ambient_dwell_max=.2f,ambient_transition=.3f };
        var camera=new SelfieCameraController(); camera.Reset("phase2");
        var seen=new HashSet<string>(); string previous=""; int changes=0;
        for(int i=0;i<2000;i++) {
            camera.Tick(c,"listening",false,.1f,0,0,"ambient_listening",1);
            string behavior=camera.AmbientBehavior; seen.Add(behavior);
            if(behavior!=previous) { if(previous!="") changes++; previous=behavior; }
        }
        Require(seen.Count==4 && changes>4,"all ambient choices are exercised");
        var before=camera.Pose; var after=camera.Tick(c,"listening",false,.01f,0,0,"full_face",1);
        Require(Mathf.Abs(after.distance-before.distance)<2,"manual mode transition is smooth");
        for(int i=0;i<300;i++) camera.Tick(c,"speaking",false,.1f,0,0,"full_face",1);
        Require(Mathf.Abs(camera.Pose.distance-1)<.02f,"manual face framing persists while speaking");
        var size=Studio.ForegroundWorldSize(2,7,1.5f,.5f);
        Require(Mathf.Abs(size.x-3)<.001f && Mathf.Abs(size.y-10.5f)<.001f,"foreground world size uses authored scale");
        Debug.Log("BESTIARY_PHASE2_CAMERA_CHECKS_OK");
    }
}
