using System;
using System.IO;
using System.Collections;
using System.Collections.Generic;
using UnityEngine;
using UnityEngine.Networking;

[Serializable] public class CharacterPropDto {
    public string id,name,url,hand,body_artifact_id,contact_kind;
    public int seed;
    public float world_height=.7f,float_amount,rotation_degrees=4,angle_degrees;
    public float[] left_hand,right_hand,offset,grip_anchor,body_mount;
}
[Serializable] public class PropInterruptionDto {
    public string id,text,prop_id,status,url,session_id,character_id;
    public int duration_ms,turn_id,sequence;
    public PhonemeCue[] phoneme_timing;
}
[Serializable] public class CharacterCallDto {
    public string status,character_id,runtime_character_id,call_id,name,reason,error,ringtone_url,call_camera_mode,prop_error,announcement_text,announcement_url;
    public float ringtone_volume=.72f,transition_seconds=.65f;
    public bool ringtone_loop=true;
    public bool managed,voice_ready,visual_ready;
    public CallAmbienceDto ambience;
    public CallAtmosphereDto atmosphere;
    public string location_id;
    public CharacterPropDto prop;
    public PropInterruptionDto prop_interruption;
}
[Serializable] public class CallSessionPointer { public string session_dir; }

public partial class Studio {
    AudioSource ringtone,propSpeech;
    bool propSpeechBusy,normalPausedForProp;
    float callConnectProgress;
    string ringingCall="",ringtoneLoading="",handledAside="";
    string visualReadyCall="",visualReadyLoading="",autoMicCall="",propTextureCall="";
    int callAudioVersion;
    readonly Dictionary<string,Texture2D> propTextures=new Dictionary<string,Texture2D>();
    readonly HashSet<string> loadingProps=new HashSet<string>();

    void InitCharacterCalls() {
        if(!program)return;
        ringtone=gameObject.AddComponent<AudioSource>();ringtone.playOnAwake=false;ringtone.spatialBlend=0;
        propSpeech=gameObject.AddComponent<AudioSource>();propSpeech.playOnAwake=false;propSpeech.spatialBlend=0;
    }
    AudioSource ActualVoiceSource() => propSpeech!=null&&propSpeech.isPlaying?propSpeech:playback;
    bool ActualVoiceCurrent() => propSpeech!=null&&propSpeech.isPlaying ? PropCallCurrent(publicState.session_id,Active(publicState)) : AudioIdentityCurrent();
    string ActualVoiceSegment() => propSpeech!=null&&propSpeech.isPlaying?publicState.character_call?.prop_interruption?.id:playedSegment;
    string CallPointerPath() => Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"BestiaryStudio","character-call-session.json");
    void PublishCharacterCallSession() {
        // Isolated test profiles never steal the production overlay's pointer.
        if(program||!connected||!String.IsNullOrEmpty(Environment.GetEnvironmentVariable("BESTIARY_DATA_DIR")))return;
        try{string path=CallPointerPath();Directory.CreateDirectory(Path.GetDirectoryName(path));File.WriteAllText(path,JsonUtility.ToJson(new CallSessionPointer{session_dir=sessionDir}));}catch(Exception e){Debug.LogWarning("Call overlay session: "+e.Message);}
    }
    void RemoveCharacterCallSession() {
        if(program)return;
        try{string path=CallPointerPath();if(File.Exists(path)&&JsonUtility.FromJson<CallSessionPointer>(File.ReadAllText(path))?.session_dir==sessionDir)File.Delete(path);}catch{}
    }
    void ClearCharacterCallAudio() {
        callAudioVersion++;ringingCall=ringtoneLoading="";
        if(ringtone!=null){ringtone.Stop();if(ringtone.clip!=null)Destroy(ringtone.clip);ringtone.clip=null;}
        if(propSpeech!=null){propSpeech.Stop();if(propSpeech.clip!=null)Destroy(propSpeech.clip);propSpeech.clip=null;}
        propSpeechBusy=false;
        ClearAtmosphere();
        foreach(var tex in propTextures.Values)if(tex!=null)Destroy(tex);
        propTextures.Clear();loadingProps.Clear();propTextureCall="";
    }
    void CharacterCallsUpdate() {
        var shown=program?publicState:state;
        callConnectProgress=Mathf.MoveTowards(callConnectProgress,shown.call_state=="connected"?1:0,Time.unscaledDeltaTime/.65f);
        if(!program) {
            // Incoming MOM calls automatically make the existing Program surface
            // available; this never enables speech or starts the show itself.
            if(connected&&(state.character_call?.status=="incoming"||state.character_call?.status=="preparing")&&(child==null||child.HasExited))OpenProgram();
            if(connected&&state.character_call?.managed==true&&state.character_call.status=="active"&&autoMicCall!=state.character_call.call_id) {
                if(!handsFree) {
                    if(Array.IndexOf(Microphone.devices,setup.microphone_device)>=0){EnableHandsFree();if(handsFree)autoMicCall=state.character_call.call_id;}
                    else panelStatus="Select the host microphone to enable conversation and 'Mom hang up'.";
                }else autoMicCall=state.character_call.call_id;
            }
            return;
        }
        var call=publicState.character_call;
        if(connected&&call?.status=="preparing"&&visualReadyCall!=call.call_id&&visualReadyLoading!=call.call_id&&CallVisualResourcesReady(call)) {
            visualReadyLoading=call.call_id;StartCoroutine(AcknowledgeCallVisuals(call));
        }
        if(propTextureCall!=""&&(call?.status!="active"||propTextureCall!=call.call_id)) {
            foreach(var tex in propTextures.Values)if(tex!=null)Destroy(tex);propTextures.Clear();propTextureCall="";
        }
        if(call?.status=="active")propTextureCall=call.call_id;
        bool incoming=connected&&!outputMuted&&call?.status=="incoming"&&!String.IsNullOrEmpty(call.ringtone_url);
        if(!incoming) {
            if(!String.IsNullOrEmpty(ringingCall)||!String.IsNullOrEmpty(ringtoneLoading)) {
                callAudioVersion++;ringingCall=ringtoneLoading="";if(ringtone!=null){ringtone.Stop();if(ringtone.clip!=null)Destroy(ringtone.clip);ringtone.clip=null;}
            }
        } else if(ringingCall!=call.call_id&&ringtoneLoading!=call.call_id) {
            if(ringtone!=null)ringtone.Stop();
            int version=++callAudioVersion;ringtoneLoading=call.call_id;
            StartCoroutine(PlayCharacterRingtone(call,version));
        }
        var aside=call?.prop_interruption;
        if(connected&&!outputMuted&&call?.status=="active"&&!propSpeechBusy&&aside?.status=="ready"&&aside.id!=handledAside) {
            handledAside=aside.id;StartCoroutine(PlayPropInterruption(aside,publicState.session_id,Active(publicState)));
        }
        if(propSpeechBusy&&(!connected||outputMuted||call?.status!="active")) {
            if(propSpeech!=null)propSpeech.Stop();
        }
        if(!propSpeechBusy&&call?.status!="active"&&propSpeech!=null&&propSpeech.clip!=null){propSpeech.Stop();Destroy(propSpeech.clip);propSpeech.clip=null;}
    }
    bool CallVisualResourcesReady(CharacterCallDto call) {
        var caller=FindRuntimeCaller(call.runtime_character_id);
        if(!artRuntimeReady||caller==null||artRuntime.scene?.layers==null||artRuntime.scene.scene_id!=call.location_id)return false;
        bool ready=EnsureArtTexture(caller.artifact_id)!=null;
        foreach(var layer in artRuntime.scene.layers)ready=(EnsureArtTexture(layer.artifact_id)!=null)&&ready;
        foreach(var item in artRuntime.scene.foreground??Array.Empty<ArtForegroundDto>())ready=(EnsureArtTexture(item.artifact_id)!=null)&&ready;
        var rig=caller.rig;
        if(rig!=null&&rig.reviewed) {
            foreach(var frame in rig.eye_frames??Array.Empty<ArtEyeFrameDto>())ready=(EnsureArtTexture(frame.artifact_id)!=null)&&ready;
            foreach(var frame in rig.viseme_frames??Array.Empty<ArtVisemeFrameDto>())ready=(EnsureArtTexture(frame.artifact_id)!=null)&&ready;
            foreach(var frame in rig.mouth_frames??Array.Empty<ArtRigFrameDto>())ready=(EnsureArtTexture(frame.artifact_id)!=null)&&ready;
        }
        return ready;
    }
    IEnumerator AcknowledgeCallVisuals(CharacterCallDto call) {
        string id=call.call_id;int g=generation;
        var cmd=new Command{command="call_visual_ready",character_id=call.runtime_character_id,call_id=id};
        yield return Api("POST","/v1/command",JsonUtility.ToJson(cmd),null,json=>{
            if(g!=generation)return;
            try{var result=JsonUtility.FromJson<StateEnvelope>(json)?.state;if(result?.character_call?.call_id==id){publicState=result;visualReadyCall=id;Debug.Log("Bestiary call artwork ready call="+id);}}catch{}
        });
        visualReadyLoading="";
    }
    IEnumerator PlayCharacterRingtone(CharacterCallDto call,int version) {
        if(!String.IsNullOrEmpty(call.announcement_url)) {
            using(var intro=UnityWebRequest.Get(baseUrl+call.announcement_url)) {
                intro.SetRequestHeader("Authorization","Bearer "+token);intro.timeout=65;yield return intro.SendWebRequest();
                if(!IncomingCallCurrent(call,version))yield break;
                if(intro.result==UnityWebRequest.Result.Success) {
                    var announcement=DecodeWav(intro.downloadHandler.data);
                    if(announcement!=null) {
                        if(ringtone.clip!=null)Destroy(ringtone.clip);
                        ringtone.clip=announcement;ringtone.volume=1;ringtone.loop=false;ringtone.Play();
                        Debug.Log("Bestiary MOM introduction started call="+call.call_id+" text="+call.announcement_text);
                        while(ringtone.isPlaying&&IncomingCallCurrent(call,version))yield return null;
                        if(!IncomingCallCurrent(call,version)){ringtone.Stop();yield break;}
                        Debug.Log("Bestiary MOM introduction completed call="+call.call_id);
                    }
                } else Debug.LogWarning("MOM inbound introduction unavailable for call="+call.call_id);
            }
        }
        using(var req=UnityWebRequest.Get(baseUrl+call.ringtone_url)) {
            req.SetRequestHeader("Authorization","Bearer "+token);req.timeout=15;yield return req.SendWebRequest();
            if(version!=callAudioVersion||!connected||outputMuted||publicState.character_call?.status!="incoming"||publicState.character_call.call_id!=call.call_id)yield break;
            ringtoneLoading="";
            if(req.result!=UnityWebRequest.Result.Success){Debug.LogWarning("Character ringtone unavailable.");yield break;}
            var clip=DecodeWav(req.downloadHandler.data);if(clip==null)yield break;
            if(ringtone.clip!=null)Destroy(ringtone.clip);ringtone.clip=clip;ringtone.volume=Mathf.Clamp01(call.ringtone_volume);ringtone.loop=call.ringtone_loop;ringtone.Play();ringingCall=call.call_id;
            Debug.Log("Bestiary ringtone started character="+call.character_id+" call="+call.call_id);
        }
    }
    bool IncomingCallCurrent(CharacterCallDto call,int version) => version==callAudioVersion&&connected&&!outputMuted&&publicState.character_call?.status=="incoming"&&publicState.character_call.call_id==call.call_id;
    bool PropCallCurrent(string session,string character) => connected&&!outputMuted&&publicState.call_state=="connected"&&publicState.session_id==session&&Active(publicState)==character;
    IEnumerator PlayPropInterruption(PropInterruptionDto aside,string session,string character) {
        int g=generation;bool paused=false;PhonemeCue[] prior=playingPhonemes;string priorSegment=phonemeSegment;
        propSpeechBusy=true;
        try {
            using(var req=UnityWebRequest.Get(baseUrl+aside.url)) {
                req.SetRequestHeader("Authorization","Bearer "+token);req.timeout=30;yield return req.SendWebRequest();
                if(g!=generation||!PropCallCurrent(session,character))yield break;
                if(req.result!=UnityWebRequest.Result.Success){yield return PropPlaybackCommand("prop_playback_failed",aside,session,character);yield break;}
                var clip=DecodeWav(req.downloadHandler.data);if(clip==null){yield return PropPlaybackCommand("prop_playback_failed",aside,session,character);yield break;}
                // Pause only at the actual audio sample cursor. The normal fetch
                // coroutine stays alive and resumes the same clip afterwards.
                paused=playback!=null&&playback.isPlaying;normalPausedForProp=paused;if(paused)playback.Pause();
                if(propSpeech.clip!=null)Destroy(propSpeech.clip);propSpeech.clip=clip;
                BindPhonemeTiming(aside.phoneme_timing,aside.id,clip.length*1000);
                bool accepted=false;
                yield return PropPlaybackCommand("prop_playback_started",aside,session,character,ok=>accepted=ok);
                if(!accepted||!PropCallCurrent(session,character)||publicState.character_call?.prop_interruption?.id!=aside.id)yield break;
                propSpeech.Play();double started=AudioSettings.dspTime;
                Debug.Log("Bestiary prop interruption started prop="+aside.prop_id+" id="+aside.id);
                while(propSpeech.isPlaying&&PropCallCurrent(session,character)&&publicState.character_call?.prop_interruption?.id==aside.id)yield return null;
                if(PropCallCurrent(session,character)&&AudioSettings.dspTime-started>=clip.length-.03)
                    yield return PropPlaybackCommand("prop_playback_complete",aside,session,character);
            }
        } finally {
            if(propSpeech!=null)propSpeech.Stop();propSpeechBusy=false;normalPausedForProp=false;
            BindPhonemeTiming(prior,priorSegment,playback?.clip!=null?playback.clip.length*1000:0);
            if(paused&&PropCallCurrent(session,character)&&AudioIdentityCurrent())playback.UnPause();
            Debug.Log("Bestiary prop interruption finished id="+aside.id+" resume="+paused);
        }
    }
    IEnumerator PropPlaybackCommand(string action,PropInterruptionDto aside,string session,string character,Action<bool> done=null) {
        var cmd=new Command{command=action,interruption_id=aside.id,session_id=session,character_id=character};
        bool accepted=false;
        yield return Api("POST","/v1/command",JsonUtility.ToJson(cmd),null,json=>{
            try {
                var result=JsonUtility.FromJson<StateEnvelope>(json)?.state;
                var current=result?.character_call?.prop_interruption;
                accepted=current?.id==aside.id&&(action!="prop_playback_started"||current.status=="playing");
                if(accepted)publicState=result;
            }catch{}
        });
        done?.Invoke(accepted);
    }
    Texture2D CharacterPropTexture(string url) {
        if(String.IsNullOrEmpty(url))return null;
        if(propTextures.TryGetValue(url,out var tex))return tex;
        if(loadingProps.Add(url))StartCoroutine(FetchCharacterProp(url));return null;
    }
    IEnumerator FetchCharacterProp(string url) {
        int g=generation;
        string requestedCall=publicState.character_call?.call_id;
        using(var req=UnityWebRequest.Get(baseUrl+url)) {
            req.SetRequestHeader("Authorization","Bearer "+token);req.timeout=20;yield return req.SendWebRequest();
            if(g==generation&&publicState.character_call?.status=="active"&&publicState.character_call.call_id==requestedCall&&req.result==UnityWebRequest.Result.Success&&req.downloadHandler.data.Length<=16*1024*1024) {
                var tex=new Texture2D(2,2,TextureFormat.RGBA32,false);
                if(ImageConversion.LoadImage(tex,req.downloadHandler.data)){tex.filterMode=FilterMode.Bilinear;propTextures[url]=tex;}else Destroy(tex);
            }
        }
        loadingProps.Remove(url);
    }
    public static Rect GripRect(Vector2 hand,Vector2 grip,float width,float height) => new Rect(hand.x-grip.x*width,hand.y-grip.y*height,width,height);
    void DrawCharacterProp(Rect actor,CharacterPropDto prop,bool reducedMotion,string bodyArtifactId) {
        if(prop==null)return;var tex=CharacterPropTexture(prop.url);if(tex==null)return;
        if(!string.IsNullOrEmpty(prop.body_artifact_id)&&prop.body_artifact_id!=bodyArtifactId)return;
        var anchor=prop.hand=="body"?prop.body_mount:prop.hand=="left"?prop.left_hand:prop.right_hand;
        if(anchor==null||anchor.Length<2||prop.grip_anchor==null||prop.grip_anchor.Length<2)return;
        var hand=new Vector2(actor.x+actor.width*Mathf.Clamp01(anchor[0]),actor.y+actor.height*Mathf.Clamp01(anchor[1]));
        var grip=new Vector2(Mathf.Clamp01(prop.grip_anchor[0]),Mathf.Clamp01(prop.grip_anchor[1]));
        float phase=Time.unscaledTime+prop.seed*.137f;
        float height=actor.height*Mathf.Clamp(prop.world_height/5f,.05f,.35f),width=height*tex.width/tex.height;
        var saved=GUI.matrix;var savedStage=stageMatrix;
        try {
            float angle=prop.angle_degrees+(reducedMotion?0:Mathf.Sin(phase*.6f)*Mathf.Clamp(prop.rotation_degrees,0,6));
            StageRotate(angle,hand);
            StageTexture(GripRect(hand,grip,width,height),tex);
        } finally {GUI.matrix=saved;stageMatrix=savedStage;}
    }
    void DrawCallCameraControls() {
        string[] modes={"widescreen","full_face","ambient_listening"};string[] labels={"WIDESCREEN","FULL FACE","AMBIENT LISTENING"};
        for(int i=0;i<3;i++)if(Button(new Rect(350+i*193,516,184,35),labels[i],state.call_camera_mode==modes[i]?yellow:Color.white))Send("set_camera_mode",value:modes[i]);
    }
}
