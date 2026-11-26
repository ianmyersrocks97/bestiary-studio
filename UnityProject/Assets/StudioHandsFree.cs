using System;
using System.Collections;
using System.Collections.Generic;
using System.Text;
using UnityEngine;
using UnityEngine.Networking;

[Serializable] public class HostPresence { public bool host_speaking; public string session_id; }
[Serializable] public class HostSoundEvent { public string session_id; public float rms,peak; public int duration_ms; }
public partial class Studio {
 float hfSoundAt;
 bool handsFree,hfSpeaking,hfProcessing,hfSignalReady,hfSignalFailed; int hfEpoch,hfRead,hfTurn,hfSequence; float hfEndQuiet=.4f; int hfCapturedQuietMs; long hfSpeechEndUtcMs; float hfThreshold=.018f,hfVoiceFor,hfQuietFor,hfResumeAt; string hfDevice,hfSession,hfCharacter,hfStatus=""; AudioClip hfClip;
 readonly List<float> hfUtterance=new List<float>(); readonly Queue<float> hfLead=new Queue<float>();
 void DrawHandsFree(){
  bool previous=GUI.enabled;GUI.enabled=previous&&connected&&!recording;
  if(Button(new Rect(30,763,290,36),handsFree?"STOP HANDS-FREE":"LISTEN HANDS-FREE",handsFree?new Color(.75f,.87f,.72f):Color.white)){if(handsFree)StopHandsFree();else EnableHandsFree();}GUI.enabled=previous;
  if(handsFree){Text(new Rect(30,801,290,23),"Use headphones  ·  "+hfDevice,small);Text(new Rect(30,825,150,22),"Speech threshold",small);hfThreshold=GUI.HorizontalSlider(new Rect(175,830,140,18),hfThreshold,.004f,.08f);Text(new Rect(30,847,145,22),"End quiet "+hfEndQuiet.ToString("0.00")+"s",small);hfEndQuiet=GUI.HorizontalSlider(new Rect(175,852,140,18),hfEndQuiet,.25f,.8f);Text(new Rect(30,872,290,24),hfStatus,small);}
  else {if(Button(new Rect(30,808,290,36),recording?"STOP & TRANSCRIBE":"RECORD HOST MIC",yellow)){if(recording)StopRecording();else StartRecording();}Text(new Rect(30,849,290,43),panelStatus,small);}
 }
 void EnableHandsFree(){
  if(recording||program||!connected||String.IsNullOrEmpty(state.session_id)){panelStatus="Start a show or answer a call first.";return;}
  hfDevice=setup.microphone_device;
  if(Array.IndexOf(Microphone.devices,hfDevice)<0){if(Microphone.devices.Length==0){panelStatus="No microphone is available.";return;}hfDevice=Microphone.devices[0];}
  handsFree=true;hfEpoch++;hfSession=state.session_id;hfCharacter=state.active_character_id;hfResumeAt=0;hfStatus="Listening";StartHandsFreeMic();
 }
 void StartHandsFreeMic(){try{hfClip=Microphone.Start(hfDevice,true,25,16000);hfRead=0;hfVoiceFor=hfQuietFor=0;hfLead.Clear();hfUtterance.Clear();hfStatus="Listening";}catch(Exception e){StopHandsFree();panelStatus="Microphone: "+e.Message;}}
 void StopHandsFree(){
  bool wasSpeaking=hfSpeaking;string session=hfSession;handsFree=false;hfEpoch++;hfSpeaking=false;hfProcessing=false;hfSignalReady=false;hfSignalFailed=false;StopHandsFreeMic();hfLead.Clear();hfUtterance.Clear();
  if(wasSpeaking&&connected&&!String.IsNullOrEmpty(session))StartCoroutine(HostPresenceSignal(false,session,-1));
 }
 void StopHandsFreeMic(){if(hfClip!=null){try{Microphone.End(hfDevice);}catch{}Destroy(hfClip);hfClip=null;}}
 void HandsFreeUpdate(){
  if(!handsFree||program)return;
  if(!connected||recording||String.IsNullOrEmpty(state.active_character_id)){StopHandsFree();return;}
  if(state.session_id!=hfSession||state.active_character_id!=hfCharacter){
   if(state.show_enabled&&!hfSpeaking&&!hfProcessing){hfEpoch++;hfSession=state.session_id;hfCharacter=state.active_character_id;StopHandsFreeMic();hfResumeAt=Time.unscaledTime+.25f;}
   else {StopHandsFree();return;}
  }
  if(hfProcessing)return;
  if(hfClip==null){if(Time.unscaledTime>=hfResumeAt&&!commandInFlight&&commands.Count==0)StartHandsFreeMic();return;}
  int pos=Microphone.GetPosition(hfDevice);if(pos<0){StopHandsFree();panelStatus="Microphone stopped.";return;}
  int frames=pos>=hfRead?pos-hfRead:hfClip.samples-hfRead+pos;if(frames<1)return;
  int channels=hfClip.channels;float[] block=new float[frames*channels];hfClip.GetData(block,hfRead);hfRead=pos;
  float sum=0,peak=0;foreach(float value in block){sum+=value*value;peak=Mathf.Max(peak,Mathf.Abs(value));}float seconds=(float)frames/hfClip.frequency;float rms=Mathf.Sqrt(sum/block.Length);bool speech=rms>=hfThreshold;
  if(state.character_call?.managed==true&&rms>=.025f&&peak>=.08f&&Time.unscaledTime>=hfSoundAt){hfSoundAt=Time.unscaledTime+3;StartCoroutine(HostSoundSignal(rms,peak,Mathf.Clamp(Mathf.RoundToInt(seconds*1000),10,2000),hfSession));}
  if(!hfSpeaking){foreach(float sample in block){hfLead.Enqueue(sample);while(hfLead.Count>hfClip.frequency*channels/3)hfLead.Dequeue();}hfVoiceFor=speech?hfVoiceFor+seconds:0;if(hfVoiceFor<.15f)return;
   hfSpeaking=true;hfSignalReady=false;hfSignalFailed=false;hfQuietFor=0;hfUtterance.AddRange(hfLead.ToArray());hfLead.Clear();StopProgramNow();hfStatus="Hearing you…";StartCoroutine(HostPresenceSignal(true,hfSession,hfEpoch));
  }else hfUtterance.AddRange(block);
  hfQuietFor=speech?0:hfQuietFor+seconds;
  if(hfQuietFor>=hfEndQuiet||hfUtterance.Count>hfClip.frequency*channels*18){hfCapturedQuietMs=Mathf.RoundToInt(hfQuietFor*1000);hfSpeechEndUtcMs=DateTimeOffset.UtcNow.ToUnixTimeMilliseconds()-hfCapturedQuietMs;int rate=hfClip.frequency;float[] samples=hfUtterance.ToArray();StopHandsFreeMic();hfProcessing=true;hfStatus="Transcribing…";StartCoroutine(HandsFreeTranscribe(Wav(samples,rate,channels),hfEpoch));}
 }
 IEnumerator HostSoundSignal(float rms,float peak,int duration,string session){
  using(var req=new UnityWebRequest(baseUrl+"/v1/character-call/host-sound","PUT")){
   req.uploadHandler=new UploadHandlerRaw(Encoding.UTF8.GetBytes(JsonUtility.ToJson(new HostSoundEvent{session_id=session,rms=rms,peak=peak,duration_ms=duration})));req.downloadHandler=new DownloadHandlerBuffer();req.SetRequestHeader("Authorization","Bearer "+token);req.SetRequestHeader("Content-Type","application/json");req.timeout=5;yield return req.SendWebRequest();
  }
 }
 IEnumerator HostPresenceSignal(bool speaking,string session,int epoch){
  int g=generation;if(speaking)revision++;int expectedRevision=revision;
  using(var req=new UnityWebRequest(baseUrl+"/v1/performance","PUT")){req.uploadHandler=new UploadHandlerRaw(Encoding.UTF8.GetBytes(JsonUtility.ToJson(new HostPresence{host_speaking=speaking,session_id=session})));req.downloadHandler=new DownloadHandlerBuffer();req.SetRequestHeader("Authorization","Bearer "+token);req.SetRequestHeader("Content-Type","application/json");req.timeout=10;yield return req.SendWebRequest();
   if(g!=generation||epoch!=hfEpoch||!handsFree)yield break;
   if(speaking&&expectedRevision!=revision){hfSignalFailed=true;yield break;}
   if(req.result==UnityWebRequest.Result.Success){var fresh=JsonUtility.FromJson<State>(req.downloadHandler.text);if(fresh!=null&&fresh.session_id==hfSession){if(speaking){state=fresh;revision++;hfTurn=fresh.turn_id;hfSequence=fresh.sequence;hfSignalReady=true;}}else hfSignalFailed=true;}else hfSignalFailed=true;
  }
 }
 IEnumerator HandsFreeTranscribe(byte[] bytes,int epoch){
  float until=Time.unscaledTime+11;while(handsFree&&epoch==hfEpoch&&!hfSignalReady&&!hfSignalFailed&&Time.unscaledTime<until)yield return null;
  if(!handsFree||epoch!=hfEpoch)yield break;
  string words=null;int g=generation;
  if(hfSignalReady&&!hfSignalFailed){using(var req=new UnityWebRequest(baseUrl+"/v1/audio/transcribe","POST")){
   req.uploadHandler=new UploadHandlerRaw(bytes);req.downloadHandler=new DownloadHandlerBuffer();req.SetRequestHeader("Authorization","Bearer "+token);req.SetRequestHeader("Content-Type","audio/wav");IdentityHeaders(req,hfSession,hfCharacter,hfTurn,hfSequence);req.SetRequestHeader("X-Vad-Quiet-Ms",hfCapturedQuietMs.ToString());req.SetRequestHeader("X-Speech-End-Utc-Ms",hfSpeechEndUtcMs.ToString());req.timeout=60;yield return req.SendWebRequest();
   if(!handsFree||epoch!=hfEpoch||g!=generation)yield break;
   if(req.result==UnityWebRequest.Result.Success){var result=JsonUtility.FromJson<TranscriptDto>(req.downloadHandler.text);if(result?.call_ended==true){StopHandsFree();StopProgramNow();panelStatus="Call ended: Mom hang up.";yield break;}if(result!=null)words=result.text;}else hfStatus="Could not transcribe. Listening again…";
  }}else hfStatus="Could not interrupt caller. Listening again…";
  if(!handsFree||epoch!=hfEpoch)yield break;
  if(!String.IsNullOrWhiteSpace(words)&&state.session_id==hfSession&&state.active_character_id==hfCharacter&&state.turn_id==hfTurn){transcript+="HOST / MIC: "+words+"\n";Send("submit_text",text:words);hfStatus="Sent: "+words;while(handsFree&&epoch==hfEpoch&&(commands.Count>0||commandInFlight))yield return null;}
  yield return HostPresenceSignal(false,hfSession,epoch);
  if(epoch!=hfEpoch||!handsFree)yield break;hfSpeaking=false;hfProcessing=false;hfSignalReady=false;hfSignalFailed=false;hfUtterance.Clear();hfResumeAt=Time.unscaledTime+.4f;
 }
}
