using System;
using System.Collections;
using UnityEngine;
using UnityEngine.Networking;

[Serializable] public class CallLightingDto { public string profile; public float[] tint; public float exposure=1,fog; public bool interior,night; }
[Serializable] public class CallAmbienceDto { public string id,url; public float volume=.1f,duck_volume=.025f; public bool loop=true; public CallLightingDto lighting; }
[Serializable] public class CallAtmosphereDto { public bool enabled=true; public float haze=.12f,dust=.12f,lens=.12f; }

public partial class Studio {
    AudioSource ambientSource, callCueSource;
    AudioReverbFilter ambientRoom;
    AudioLowPassFilter ambientLowPass;
    string atmosphereCall="", atmosphereStatus="";
    string ambientKey="", ambientLoading="";
    int ambientVersion;
    Texture2D atmospherePixel, hazeTexture, lensTexture;
    void InitAtmosphere() {
        if(!program)return;
        var room=new GameObject("Scene ambience");room.transform.SetParent(transform,false);
        ambientSource=room.AddComponent<AudioSource>(); ambientSource.playOnAwake=false; ambientSource.spatialBlend=0;
        ambientRoom=room.AddComponent<AudioReverbFilter>();ambientRoom.reverbPreset=AudioReverbPreset.Room;ambientRoom.enabled=false;
        ambientLowPass=room.AddComponent<AudioLowPassFilter>();ambientLowPass.cutoffFrequency=16000;
        callCueSource=gameObject.AddComponent<AudioSource>(); callCueSource.playOnAwake=false; callCueSource.spatialBlend=0;
        atmospherePixel=new Texture2D(1,1,TextureFormat.RGBA32,false); atmospherePixel.SetPixel(0,0,Color.white); atmospherePixel.Apply();
        hazeTexture=CreateAtmosphereGradient(false); lensTexture=CreateAtmosphereGradient(true);
    }
    Texture2D CreateAtmosphereGradient(bool radial) {
        const int size=128; var texture=new Texture2D(size,size,TextureFormat.RGBA32,false); texture.wrapMode=TextureWrapMode.Clamp; texture.filterMode=FilterMode.Bilinear;
        var pixels=new Color[size*size];
        for(int y=0;y<size;y++)for(int x=0;x<size;x++) {
            float u=(x+.5f)/size, v=(y+.5f)/size;
            float opacity;
            if(radial) { float dx=(u-.5f)*2,dy=(v-.5f)*2; float r=Mathf.Sqrt(dx*dx+dy*dy); opacity=Mathf.Pow(Mathf.Clamp01(1-r),2.4f); }
            else { float bottom=Mathf.SmoothStep(0,1,1-v); opacity=bottom*bottom*(.72f+.28f*Mathf.Sin(u*Mathf.PI)); }
            pixels[y*size+x]=new Color(1,1,1,opacity);
        }
        texture.SetPixels(pixels);texture.Apply(false,true);return texture;
    }
    void DisposeAtmosphere() {
        ClearAtmosphere();
        if(callCueSource!=null){callCueSource.Stop();if(callCueSource.clip!=null)Destroy(callCueSource.clip);callCueSource.clip=null;}
        if(atmospherePixel!=null)Destroy(atmospherePixel);if(hazeTexture!=null)Destroy(hazeTexture);if(lensTexture!=null)Destroy(lensTexture);
        atmospherePixel=hazeTexture=lensTexture=null;
    }
    void ClearAtmosphere() {
        ambientVersion++; ambientKey=ambientLoading="";
        if(ambientSource!=null){ambientSource.Stop(); if(ambientSource.clip!=null)Destroy(ambientSource.clip); ambientSource.clip=null;}
    }
    void UpdateAtmosphere() {
        if(!program||ambientSource==null)return;
        if((!connected||outputMuted)&&callCueSource!=null)callCueSource.Stop();
        var call=publicState.character_call; var a=call?.ambience;
        string nextStatus=call?.status??"", nextCall=call?.call_id??"";
        if(connected&&!outputMuted&&nextCall==atmosphereCall&&nextStatus!=atmosphereStatus) {
            string cue=nextStatus=="active"&&atmosphereStatus=="incoming"?"connect":nextStatus=="ended"&&atmosphereStatus=="incoming"?"reject":nextStatus=="ended"&&atmosphereStatus=="active"?"end":"";
            if(cue!="")StartCoroutine(FetchCallCue(cue,nextCall,nextStatus));
        }
        atmosphereCall=nextCall; atmosphereStatus=nextStatus;
        bool active=connected&&!outputMuted&&call?.status=="active"&&a!=null&&!String.IsNullOrEmpty(a.id)&&!String.IsNullOrEmpty(a.url);
        if(!active){if(ambientKey!=""||ambientLoading!="")ClearAtmosphere();return;}
        string key=call.call_id+":"+a.id;
        ambientRoom.enabled=a.lighting?.interior==true;
        ambientLowPass.cutoffFrequency=a.lighting?.interior==true?6500:a.lighting?.night==true?8000:16000;
        if(key!=ambientKey&&key!=ambientLoading){ClearAtmosphere();ambientLoading=key;int version=ambientVersion;StartCoroutine(FetchAtmosphere(a,call.call_id,key,version));}
        bool speaking=publicState.host_speaking||(ActualVoiceSource()!=null&&ActualVoiceSource().isPlaying)||propSpeechBusy;
        ambientSource.volume=Mathf.MoveTowards(ambientSource.volume,Mathf.Clamp01(speaking?a.duck_volume:a.volume),Time.unscaledDeltaTime*.3f);
    }
    IEnumerator FetchAtmosphere(CallAmbienceDto a,string callId,string key,int version) {
        using(var req=UnityWebRequest.Get(baseUrl+a.url)) {
            req.SetRequestHeader("Authorization","Bearer "+token); req.timeout=20; yield return req.SendWebRequest();
            if(version!=ambientVersion||!connected||outputMuted||publicState.character_call?.status!="active"||publicState.character_call.call_id!=callId||publicState.character_call.ambience?.id!=a.id)yield break;
            ambientLoading=""; if(req.result!=UnityWebRequest.Result.Success)yield break;
            var clip=DecodeWav(req.downloadHandler.data); if(clip==null)yield break;
            ambientSource.clip=clip; ambientSource.loop=a.loop; ambientSource.volume=0; ambientSource.Play(); ambientKey=key;
        }
    }
    IEnumerator FetchCallCue(string cue,string callId,string expectedStatus) {
        int version=generation;
        using(var req=UnityWebRequest.Get(baseUrl+"/v1/character-call/ambience/"+cue)) {
            req.SetRequestHeader("Authorization","Bearer "+token); req.timeout=10; yield return req.SendWebRequest();
            if(version!=generation||!connected||outputMuted||publicState.character_call?.call_id!=callId||publicState.character_call.status!=expectedStatus||req.result!=UnityWebRequest.Result.Success)yield break;
            var clip=DecodeWav(req.downloadHandler.data); if(clip==null)yield break;
            if(callCueSource.clip!=null)Destroy(callCueSource.clip);callCueSource.clip=clip;callCueSource.volume=.1f;callCueSource.Play();
        }
    }
    void DrawCallAtmosphere(float w,float h,State s) {
        var a=s.character_call?.atmosphere; if(atmospherePixel==null||a==null||!a.enabled||s.character_call.status!="active")return;
        Color old=GUI.color;
        GUI.color=new Color(.65f,.73f,.8f,Mathf.Clamp01(a.haze)*.30f); GUI.DrawTexture(new Rect(0,h*.43f,w,h*.57f),hazeTexture);
        GUI.color=new Color(1f,.9f,.72f,Mathf.Clamp01(a.lens)*.24f); GUI.DrawTexture(new Rect(w*.66f,-h*.21f,w*.52f,h*.55f),lensTexture);
        if(!s.reduced_motion){GUI.color=new Color(1,1,1,Mathf.Clamp01(a.dust)*.3f);for(int i=0;i<12;i++){float x=Mathf.Repeat(i*.618f+Time.unscaledTime*.002f,1)*w;float y=Mathf.Repeat(i*.377f-Time.unscaledTime*.004f,1)*h;GUI.DrawTexture(new Rect(x,y,2,2),atmospherePixel);}}
        GUI.color=old;
    }
}
