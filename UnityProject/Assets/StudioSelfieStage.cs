using System;
using UnityEngine;

public partial class Studio {
    readonly SelfieCameraController selfieCamera = new SelfieCameraController();
    readonly ConversationCameraDirector conversationCamera = new ConversationCameraDirector();
    readonly WorldDirector selfieWorld = new WorldDirector();
    SelfiePose selfiePose;
    SelfieCalibration liveCameraCalibration = new SelfieCalibration();
    string selfieIdentity = "";
    float selfieBreath;

    void SelfieUpdate() {
        var s = program ? publicState : state;
        string id = Active(s);
        if(String.IsNullOrEmpty(id))id=!String.IsNullOrEmpty(s.pending_character_id)?s.pending_character_id:program?"":selected;
        string identity = (s.session_id ?? "") + ":" + id;
        if (selfieIdentity != identity) {
            selfieIdentity = identity; selfieCamera.Reset(identity); conversationCamera.Reset(identity); selfieWorld.Reset();
        }
        liveCameraCalibration = CameraCalibration(id);
        var caller = Array.Find(ArtCallers, c => c.character_id == id);
        var body = caller == null ? null : EnsureArtTexture(caller.artifact_id);
        if (body != null) {
            // At the closest allowed distance the eyes and mouth still fit with a margin.
            float bodyWidth = 5f * body.width / body.height;
            float halfFaceWidth = Mathf.Max(Mathf.Abs(liveCameraCalibration.face_safe_rect[0] - liveCameraCalibration.face_anchor[0]), Mathf.Abs(liveCameraCalibration.face_safe_rect[0] + liveCameraCalibration.face_safe_rect[2] - liveCameraCalibration.face_anchor[0])) * bodyWidth;
            float halfFaceHeight = Mathf.Max(Mathf.Abs(liveCameraCalibration.face_safe_rect[1] - liveCameraCalibration.face_anchor[1]), Mathf.Abs(liveCameraCalibration.face_safe_rect[1] + liveCameraCalibration.face_safe_rect[3] - liveCameraCalibration.face_anchor[1])) * 5f;
            float tangent = Mathf.Tan(liveCameraCalibration.fov * Mathf.Deg2Rad * .5f);
            float safeDistance = Mathf.Max(halfFaceWidth / (tangent * 9f / 16f), halfFaceHeight / tangent) * 2.3f;
            liveCameraCalibration.normal_distance = Mathf.Max(liveCameraCalibration.normal_distance, safeDistance);
        }
        float faceDistance = SelfieCameraController.FullFaceDistance(liveCameraCalibration.face_safe_rect, body != null ? (float)body.width/body.height : 1f, liveCameraCalibration.fov);
        Vector3 faceAim=Vector3.zero;
        var crop=liveCameraCalibration.full_face_rect;
        if(body!=null && crop!=null && crop.Length==4) {
            faceDistance=Mathf.Max(.05f,crop[3]*5f/(2f*Mathf.Tan(liveCameraCalibration.fov*Mathf.Deg2Rad*.5f)));
            faceAim=new Vector3((crop[0]+crop[2]*.5f-liveCameraCalibration.face_anchor[0])*5f*body.width/body.height,
                (liveCameraCalibration.face_anchor[1]-(crop[1]+crop[3]*.43f))*5f,0);
        }
        bool onCall = connected && s.call_state == "connected" && !string.IsNullOrEmpty(id);
        bool playing = program && ((playback != null && playback.isPlaying && AudioIdentityCurrent()) || (propSpeech != null && propSpeech.isPlaying)) && !outputMuted;
        string cameraState = conversationCamera.Tick(onCall, !string.IsNullOrEmpty(s.pending_character_id), s.host_speaking, playing, s.emotion, Time.unscaledDeltaTime);
        selfieWorld.Tick(liveCameraCalibration, onCall && (s.motion == "walk" || (s.call_camera_mode == "ambient_listening" && selfieCamera.AmbientBehavior == "Pacing")), s.reduced_motion, Time.unscaledDeltaTime, s.call_camera_mode == "ambient_listening" && selfieCamera.AmbientBehavior == "Pacing");
        selfiePose = selfieCamera.Tick(liveCameraCalibration, cameraState, s.reduced_motion, Time.unscaledDeltaTime, selfieWorld.GaitPhase, selfieWorld.GaitAmount, onCall?s.call_camera_mode:"widescreen", faceDistance, faceAim);
        selfieBreath += Time.unscaledDeltaTime;
    }

    // A single perspective projection supplies ALL parallax. No layer.travel multiplier
    // is applied in this path. Painted planes remain front views within authored limits.
    Rect ProjectSelfie(Vector3 center, float w, float h, float width, float height) {
        Vector3 cameraPosition = selfiePose.position + Vector3.right * selfieWorld.RoutePosition;
        Quaternion view = Quaternion.Inverse(Quaternion.LookRotation(selfiePose.target-selfiePose.position, Vector3.up));
        Vector3 p = view * (center - cameraPosition);
        float focal = height / (2 * Mathf.Tan(liveCameraCalibration.fov * Mathf.Deg2Rad * .5f));
        float scale = focal / Mathf.Max(.025f, p.z);
        float projectedWidth=w*scale*Mathf.Abs((view*Vector3.right).x);
        float projectedHeight=h*scale*Mathf.Abs((view*Vector3.up).y);
        return new Rect(width*.5f+p.x*scale-projectedWidth*.5f,height*.43f-p.y*scale-projectedHeight*.5f,projectedWidth,projectedHeight);
    }
    Vector2 ProjectSelfiePoint(Vector3 point,float width,float height) {
        Vector3 position=selfiePose.position+Vector3.right*selfieWorld.RoutePosition;
        var view=Quaternion.Inverse(Quaternion.LookRotation(selfiePose.target-selfiePose.position,Vector3.up));
        Vector3 p=view*(point-position);
        float scale=height/(2*Mathf.Tan(liveCameraCalibration.fov*Mathf.Deg2Rad*.5f)*Mathf.Max(.025f,p.z));
        return new Vector2(width*.5f+p.x*scale,height*.43f-p.y*scale);
    }

    void SelfiePlane(ArtRuntimeLayerDto layer, Vector3 center, float w, float h, float width, float height, Rect? uv = null) {
        if (layer == null) return;
        var texture = EnsureArtTexture(layer.artifact_id); if (texture == null) return;
        var rect = ProjectSelfie(center, w, h, width, height);
        StageTexture(rect, texture, uv);
    }

    public static Vector2 ForegroundWorldSize(float worldWidth, float worldHeight, float scale, float aspect) {
        scale = scale > 0 ? scale : 1f;
        if (worldWidth <= 0 && worldHeight <= 0) worldHeight = 5f;
        if (worldWidth <= 0) worldWidth = worldHeight * Mathf.Max(.01f, aspect);
        if (worldHeight <= 0) worldHeight = worldWidth / Mathf.Max(.01f, aspect);
        return new Vector2(worldWidth * scale, worldHeight * scale);
    }
    void DrawForegroundObjects(ArtForegroundDto[] objects, bool front, float w, float h,bool worldSides=false) {
        if (objects == null) return;
        foreach (var item in objects) {
            if (item == null || (item.occlusion != "behind_character") != front) continue;
            if(worldSides&&item.occlusion=="peripheral")continue;
            var tex = EnsureArtTexture(item.artifact_id); if (tex == null) continue;
            var size = ForegroundWorldSize(item.world_width, item.world_height, item.scale, (float)tex.width / tex.height);
            float ax = item.ground_anchor != null && item.ground_anchor.Length >= 2 ? item.ground_anchor[0] : .5f;
            float ay = item.ground_anchor != null && item.ground_anchor.Length >= 2 ? item.ground_anchor[1] : 1f;
            float parallax = item.parallax > 0 ? item.parallax : 1f;
            float x = item.x + selfieWorld.RoutePosition * (1f - parallax) + (.5f - ax) * size.x;
            float y = SelfieWorldSurface.FloorHeight(liveCameraCalibration) + (ay - .5f) * size.y;
            if(item.occlusion=="peripheral") {
                int side=item.x<0?-1:1;
                float viewHalf=liveCameraCalibration.normal_distance*Mathf.Tan(liveCameraCalibration.fov*Mathf.Deg2Rad*.5f)*9f/16f;
                var corners=SelfieWorldSurface.RailCorners(Mathf.Max(1.4f,viewHalf*.66f),size.x,size.y,SelfieWorldSurface.FloorHeight(liveCameraCalibration),item.depth,side);
                var projected=new Vector2[4];
                for(int i=0;i<4;i++)projected[i]=ProjectSelfiePoint(corners[side>0?new[]{1,0,3,2}[i]:i],w,h);
                var uv=new Rect(0,0,1,1);
                if(item.intentional_crop&&item.crop!=null&&item.crop.Length>=4){var crop=item.crop;uv=new Rect(crop[0],1-crop[1]-crop[3],crop[2],crop[3]);}
                StageQuad(tex,projected,uv);continue;
            }
            var rect = ProjectSelfie(new Vector3(x, y, item.depth), size.x, size.y, w, h);
            if (item.intentional_crop && item.crop != null && item.crop.Length >= 4) {
                var c = item.crop; StageTexture(rect, tex, new Rect(c[0], 1f-c[1]-c[3], c[2], c[3]));
            } else StageTexture(rect, tex);
        }
    }

    // The stock B layer is a wide composite, not a single freestanding prop.
    // Draw its left and right source portions behind the caller, preserving the
    // source pixels' aspect and anchoring the bottom edge at the world floor.
    void DrawCompositeForeground(ArtRuntimeLayerDto foreground, float w, float h) {
        if (foreground == null) return;
        var tex = EnsureArtTexture(foreground.artifact_id); if (tex == null || tex.height <= 0) return;
        var preset = Array.Find(cameraCatalog?.foreground ?? Array.Empty<SelfieForegroundPreset>(), item => item.artifact_id == foreground.artifact_id);
        float leftU = Mathf.Clamp(preset?.left_uv_width ?? .30f, .1f, .45f);
        float rightU = Mathf.Clamp(preset?.right_uv_width ?? .30f, .1f, .45f);
        float leftV = Mathf.Clamp(preset?.left_uv_height ?? 1f, .1f, 1f);
        float rightV = Mathf.Clamp(preset?.right_uv_height ?? 1f, .1f, 1f);
        float worldHeight = 6f, aspect = (float)tex.width / tex.height;
        float leftWidth = worldHeight * aspect * leftU / leftV;
        float rightWidth = worldHeight * aspect * rightU / rightV;
        float floor = SelfieWorldSurface.FloorHeight(liveCameraCalibration);
        float viewHalf = liveCameraCalibration.normal_distance * Mathf.Tan(liveCameraCalibration.fov * Mathf.Deg2Rad * .5f) * 9f / 16f;
        float inner = Mathf.Max(1.4f, viewHalf * .55f);
        const float depth = 1.5f;
        SelfiePlane(foreground, new Vector3(-inner-leftWidth*.5f, floor+worldHeight*.5f, depth), leftWidth, worldHeight, w, h, new Rect(0, 0, leftU, leftV));
        SelfiePlane(foreground, new Vector3(inner+rightWidth*.5f, floor+worldHeight*.5f, depth), rightWidth, worldHeight, w, h, new Rect(1-rightU, 0, rightU, rightV));
    }

    void DrawSelfieStage(Rect viewport, State s, string id) {
        float h=Mathf.Min(viewport.height,viewport.width*16f/9f),w=h*9f/16f;
        var portrait=new Rect(viewport.center.x-w*.5f,viewport.center.y-h*.5f,w,h);
        RectColor(viewport,ink);
        if(!connected||!artRuntimeReady||artRuntime==null||!artRuntime.source_mode)return;
        GUI.BeginGroup(portrait);
        var savedGui=GUI.matrix;
        try {
            if(Event.current.type==EventType.Repaint&&stageComposite.Ensure(Mathf.CeilToInt(w),Mathf.CeilToInt(h))) {
                var previous=RenderTexture.active;
                composingStage=true;stageMatrix=Matrix4x4.identity;
                try {
                    RenderTexture.active=stageComposite.Raw;GL.Clear(true,true,new Color(.16f,.13f,.20f,1));
                    DrawSelfieContent(w,h,s,id);
                } finally {composingStage=false;stageMatrix=Matrix4x4.identity;RenderTexture.active=previous;GUI.matrix=savedGui;}
            }
            if(stageComposite.Raw!=null) {
                Texture image=Event.current.type==EventType.Repaint?stageComposite.Grade(FootageSettings(),s.character_call?.ambience?.lighting,s.reduced_motion):(FootageSettings().enabled?(Texture)stageComposite.Filtered:stageComposite.Raw);
                GUI.DrawTexture(new Rect(0,0,w,h),image,ScaleMode.StretchToFill,true);
                DrawFootageHud(w,h,s);
            }
        } finally {GUI.matrix=savedGui;GUI.EndGroup();}
    }

    void DrawSelfieContent(float w,float h,State s,string id) {
        RectColor(new Rect(0, 0, w, h), new Color(.16f, .13f, .20f));
        if (!connected || !artRuntimeReady || artRuntime == null || !artRuntime.source_mode) return;
        var layers = artRuntime.scene?.layers ?? Array.Empty<ArtRuntimeLayerDto>();
        var background = Array.Find(layers, l => l.section == "A_Background");
        var sky = Array.Find(layers, l => l.section == "D_Sky_Ceiling");
        var ground = Array.Find(layers, l => l.section == "C_Ground_Floor");
        var foreground = Array.Find(layers, l => l.section == "B_Foreground_Sides");
        // Overscan covers the widest phone view, allowed angles, roll and full route.
        float far = liveCameraCalibration.normal_distance + 8;
        float worldH = far * 2 * Mathf.Tan(liveCameraCalibration.fov * Mathf.Deg2Rad * .5f) * liveCameraCalibration.overscan_y + 6;
        float worldW = worldH * liveCameraCalibration.overscan_x + liveCameraCalibration.route_half_length * 2;
        // Render the world camera's roll inside its texture. Rotating that
        // texture through IMGUI would also rotate the group's clip edge.
        bool paintedWorld=DrawSelfieWorld(w,h,background,sky,ground);
        StageRotate(-selfiePose.roll, new Vector2(w * .5f, h * .43f));
        if (!paintedWorld) {
            SelfiePlane(sky,new Vector3(0,0,12),worldW*1.3f,worldH*1.3f,w,h);
            var bg=background==null?null:EnsureArtTexture(background.artifact_id);
            if(bg!=null) {
                float coverH=Mathf.Max(worldH,worldW*bg.height/bg.width);
                SelfiePlane(background,new Vector3(0,-1,7),coverH*bg.width/bg.height,coverH,w,h);
            }
            SelfiePlane(ground,new Vector3(0,-5,2),worldW,5,w,h);
        }
        var objects = artRuntime.scene?.foreground;
        if (!paintedWorld && (objects == null || objects.Length == 0)) DrawCompositeForeground(foreground, w, h);
        DrawForegroundObjects(objects, false, w, h,paintedWorld);
        var caller = Array.Find(ArtCallers, c => c.character_id == id);
        var body = caller == null ? null : EnsureArtTexture(caller.artifact_id);
        if (body != null) {
            float bh = 5, bw = bh * body.width / body.height;
            var anchor = liveCameraCalibration.face_anchor;
            float breath = s.reduced_motion ? 0 : Mathf.Sin(selfieBreath * 1.8f) * .012f;
            float bob = s.reduced_motion ? 0 : Mathf.Sin(selfieWorld.GaitPhase * 2) * selfieWorld.GaitAmount * .035f;
            var center = new Vector3(selfieWorld.RoutePosition + (.5f - anchor[0]) * bw, (anchor[1] - .5f) * bh + breath + bob, 0);
            Rect actor = ProjectSelfie(center, bw, bh, w, h);
            float blink = !s.reduced_motion && caller.rig != null && caller.rig.blink ? FaceBlink(Time.unscaledTime) : 0;
            DrawRiggedArt(actor, body, caller.rig != null && caller.rig.reviewed ? caller.rig : null, program ? mouthLevel : 0, blink, program ? playingViseme : "REST", s.emotion, selfiePose.proximity, liveCameraCalibration.deformation);
            DrawCharacterProp(actor, s.character_call?.prop, s.reduced_motion,caller.artifact_id);
        }
        DrawForegroundObjects(objects, true, w, h,paintedWorld);
    }
}
