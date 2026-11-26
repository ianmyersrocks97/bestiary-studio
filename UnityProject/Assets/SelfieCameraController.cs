using System;
using UnityEngine;

[Serializable] public class SelfieCalibration {
    public string camera_mode="selfie", movement_mode="standing", deformation_kind="humanoid";
    public float[] face_anchor={.5f,.35f}, face_safe_rect={.28f,.22f,.44f,.28f};
    public float[] full_face_rect;
    public float normal_distance=5, fov=42, max_yaw=6, max_pitch=5, roll_degrees=2, deformation=.025f;
    public float route_half_length=1, route_speed=.32f, overscan_x=1.65f, overscan_y=1.6f;
    public float listening_pitch_degrees=28f;
    public float background_scale=.75f, depth_blur=8f;
    public float ambient_dwell_min=5f, ambient_dwell_max=9f, ambient_transition=2f;
    public float FloorHeight => Mathf.Min(-.5f,(face_anchor[1]-1)*5f+.04f);
    public bool supports_turn;
    public void Clamp() {
        camera_mode=camera_mode=="fixed"?"fixed":"selfie";
        movement_mode=movement_mode=="pacing"?"pacing":"standing";
        if(Array.IndexOf(new[]{"humanoid","beak","monitor","nonhuman"},deformation_kind)<0)deformation_kind="humanoid";
        if(face_anchor==null||face_anchor.Length!=2)face_anchor=new[]{.5f,.35f};
        if(face_safe_rect==null||face_safe_rect.Length!=4)face_safe_rect=new[]{.28f,.22f,.44f,.28f};
        face_anchor[0]=Finite(face_anchor[0],.5f,.02f,.98f);face_anchor[1]=Finite(face_anchor[1],.35f,.02f,.98f);
        face_safe_rect[0]=Finite(face_safe_rect[0],.28f,0,.95f);face_safe_rect[1]=Finite(face_safe_rect[1],.22f,0,.95f);
        face_safe_rect[2]=Finite(face_safe_rect[2],.44f,.02f,1-face_safe_rect[0]);face_safe_rect[3]=Finite(face_safe_rect[3],.28f,0,1-face_safe_rect[1]);
        normal_distance=Finite(normal_distance,5,1,20);fov=Finite(fov,42,25,65);
        max_yaw=Finite(max_yaw,6,0,12);max_pitch=Finite(max_pitch,5,0,10);roll_degrees=Finite(roll_degrees,2,0,3);
        deformation=Finite(deformation,.025f,0,.06f);route_half_length=Finite(route_half_length,1,0,3);route_speed=Finite(route_speed,.32f,0,1);
        overscan_x=Finite(overscan_x,1.65f,1.3f,4);overscan_y=Finite(overscan_y,1.6f,1.3f,4);
        listening_pitch_degrees=Finite(listening_pitch_degrees,28f,0,35f);
        ambient_dwell_min=Finite(ambient_dwell_min,5f,.2f,120f); ambient_dwell_max=Finite(ambient_dwell_max,9f,ambient_dwell_min,120f); ambient_transition=Finite(ambient_transition,2f,.1f,15f);
        background_scale=Finite(background_scale,.75f,.4f,1.25f);depth_blur=Finite(depth_blur,8f,0,16);
    }
    public static float Finite(float value,float fallback,float lo,float hi) => float.IsNaN(value)||float.IsInfinity(value)?fallback:Mathf.Clamp(value,lo,hi);
}
public struct SelfiePose { public Vector3 position,target;public Quaternion rotation;public float distance,framing,proximity,roll,listeningTilt;public string state; }
public class SelfieCameraController {
    public SelfiePose Pose;
    public string AmbientBehavior { get; private set; } = "HighShelf";
    public float TransitionRemaining { get; private set; }
    float ambientHold, ambientTilt; Vector3 aim; int ambientIndex=-1; string lastMode="";
    public static float FullFaceDistance(float[] bounds, float bodyAspect, float fov, float viewportAspect=9f/16f) {
        if(bounds==null || bounds.Length<4) bounds=new[]{.28f,.22f,.44f,.28f};
        float tangent=Mathf.Tan(fov*Mathf.Deg2Rad*.5f);
        return Mathf.Max(.05f, Mathf.Min(bounds[2]*5f*Mathf.Max(.01f,bodyAspect)/(2*tangent*viewportAspect), bounds[3]*5f/(2*tangent))*.92f);
    }
    System.Random rng=new System.Random(1);float elapsed,nextGrip,gripX,gripY,gripRoll,choice=.5f,framing=1.9f,armMotion,noiseSeed;Vector3 offset;float roll;bool initial=true;
    float listeningTilt,listeningSign=1f,listeningHold;bool wasListening,listeningHasEntered;
    public void Reset(string seed) {
        int hash=17;foreach(char ch in seed??"")hash=unchecked(hash*31+ch);
        rng=new System.Random(hash);elapsed=nextGrip=armMotion=0;noiseSeed=Unit()*500;offset=Vector3.zero;roll=0;framing=1.9f;initial=true;
        ambientIndex=-1; ambientHold=ambientTilt=0; aim=Vector3.zero; TransitionRemaining=0; lastMode=""; AmbientBehavior="HighShelf";
        listeningTilt=0;listeningSign=1f;listeningHold=0;wasListening=false;listeningHasEntered=false;
    }
    float Unit() => (float)rng.NextDouble();
    public SelfiePose Tick(SelfieCalibration c,string state,bool reducedMotion,float dt,float gaitPhase,float gaitAmount, string mode="legacy", float faceDistance=0, Vector3 faceAim=default(Vector3)) {
        if(c==null)c=new SelfieCalibration();c.Clamp();dt=SelfieCalibration.Finite(dt,0,0,.1f);elapsed+=dt;
        bool stable=reducedMotion||c.camera_mode=="fixed";
        if(mode!="ambient_listening" && mode!="widescreen" && mode!="full_face") mode="legacy";
        if(mode!=lastMode) { TransitionRemaining=c.ambient_transition; lastMode=mode; }
        TransitionRemaining=Mathf.Max(0,TransitionRemaining-dt);
        if(mode=="ambient_listening") {
            ambientHold-=dt;
            if(ambientIndex<0 || (ambientHold<=0 && TransitionRemaining<=0)) {
                int pick=rng.Next(ambientIndex<0?4:3); if(ambientIndex>=0 && pick>=ambientIndex) pick++;
                ambientIndex=pick; AmbientBehavior=new[]{"HighShelf","LowShelf","Pacing","FaceZoom"}[pick];
                ambientHold=c.ambient_dwell_min+Unit()*(c.ambient_dwell_max-c.ambient_dwell_min); TransitionRemaining=c.ambient_transition;
            }
        }
        bool listening=state=="listening";
        float tiltVel=0;
        if(!stable) {
            if(listening && !wasListening) {
                listeningSign = listeningHasEntered ? -listeningSign : 1f;
                listeningHasEntered=true;
                listeningHold = 4f + Unit()*3f;
            }
            if(listening) {
                listeningHold -= dt;
                if(listeningHold <= 0) { listeningSign = -listeningSign; listeningHold = 4f + Unit()*3f; }
            }
            float prevTilt=listeningTilt;
            float easeTarget = listening ? listeningSign : 0f;
            float tiltSpeed=1.8f;
            listeningTilt = Mathf.Lerp(listeningTilt, easeTarget, 1-Mathf.Exp(-dt*tiltSpeed));
            tiltVel = dt>0 ? Mathf.Abs((listeningTilt-prevTilt)/dt) : 0f;
        } else {
            listeningTilt = 0f;
        }
        wasListening = listening;
        if(elapsed>=nextGrip) {gripX=(Unit()*2-1)*.65f;gripY=(Unit()*2-1)*.65f;gripRoll=(Unit()*2-1);choice=Unit();nextGrip=elapsed+3+Unit()*4;}
        float target=state=="connecting"?1.9f:state=="speaking"?Mathf.Lerp(1.2f,1.5f,choice):state=="listening"?Mathf.Lerp(1,1.7f,choice):state=="reaction"?1.9f:1.15f;
        if(stable)target=c.camera_mode=="fixed"?1:1.15f;
        if(mode=="widescreen") target=1f;
        else if(mode=="full_face") target=c.normal_distance/Mathf.Max(.05f,faceDistance);
        else if(mode=="ambient_listening") target=AmbientBehavior=="FaceZoom" ? c.normal_distance/Mathf.Max(.05f,faceDistance) : 1f;
        float previousFraming=framing;
        framing=initial || (stable && mode=="legacy")?target:Mathf.Lerp(framing,target,1-Mathf.Exp(-dt*(mode=="legacy"?2.8f:4f/c.ambient_transition)));
        float zoomSpeed=dt>0&&!initial?Mathf.Abs(framing-previousFraming)/dt:0;
        float motionInput=Mathf.Clamp01(zoomSpeed/.65f + tiltVel/2f);
        armMotion=stable?0:Mathf.Lerp(armMotion,motionInput,1-Mathf.Exp(-dt*8));
        float distance=c.normal_distance/framing;
        float jitterX=(Mathf.PerlinNoise(noiseSeed,elapsed*7)-.5f)*2;
        float jitterY=(Mathf.PerlinNoise(noiseSeed+37,elapsed*6.3f)-.5f)*2;
        float yaw=stable?0:Mathf.Clamp(gripX+Mathf.Sin(elapsed*.67f)*.12f+jitterX*armMotion*.34f,-1,1)*c.max_yaw;
        float pitch=stable?0:Mathf.Clamp(gripY+Mathf.Sin(elapsed*.43f)*.12f+jitterY*armMotion*.34f,-1,1)*c.max_pitch;
        float tiltTarget=mode=="ambient_listening" ? (AmbientBehavior=="HighShelf"?1:AmbientBehavior=="LowShelf"?-1:0) : mode=="legacy"?listeningTilt:0;
        ambientTilt=Mathf.Lerp(ambientTilt,tiltTarget,1-Mathf.Exp(-dt*4f/c.ambient_transition));
        float totalPitch = pitch + (mode=="legacy" ? listeningTilt : ambientTilt) * c.listening_pitch_degrees;
        var desired=new Vector3(Mathf.Tan(yaw*Mathf.Deg2Rad)*distance,Mathf.Tan(totalPitch*Mathf.Deg2Rad)*distance,0);
        if(!stable)desired.y+=Mathf.Sin(gaitPhase*2)*Mathf.Clamp01(gaitAmount)*.035f;
        desired.y=Mathf.Max(desired.y,c.FloorHeight+.25f);
        offset=stable?Vector3.zero:Vector3.Lerp(offset,desired,1-Mathf.Exp(-dt*(2.4f+armMotion*8)));
        float desiredRoll=stable?0:Mathf.Clamp(gripRoll*.5f+Mathf.Sin(elapsed*1.1f)*.2f+jitterX*armMotion*.75f,-1,1)*c.roll_degrees;
        roll=stable?0:Mathf.Lerp(roll,desiredRoll,1-Mathf.Exp(-dt*(2.6f+armMotion*8)));
        bool closeAim=mode=="full_face" || (mode=="ambient_listening" && AmbientBehavior=="FaceZoom");
        float aimWeight=closeAim?1f:mode=="legacy"?Mathf.Clamp01((framing-1f)/.9f):0f;
        aim=initial?faceAim*aimWeight:Vector3.Lerp(aim,faceAim*aimWeight,1-Mathf.Exp(-dt*4f/c.ambient_transition));
        Vector3 position=aim+new Vector3(offset.x,offset.y,-distance);
        Pose=new SelfiePose{position=position,target=aim,rotation=Quaternion.LookRotation(aim-position,Vector3.up)*Quaternion.Euler(0,0,roll),distance=distance,framing=framing,proximity=Mathf.Clamp01(framing-1),roll=roll,listeningTilt=listeningTilt,state=state};initial=false;
        return Pose;
    }
}
