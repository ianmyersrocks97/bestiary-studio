using System;
using System.IO;
using System.Diagnostics;
using System.Collections;
using System.Collections.Generic;
using System.Threading;
using System.Runtime.InteropServices;
using UnityEngine;
using UnityEngine.Networking;
using Debug = UnityEngine.Debug;

[Serializable] public class Health { public bool ollama_ready; public bool ollama_model_installed; public string fault_code; public string ollama_status; public bool voice_ready; public bool transcription_ready; public bool voice_rehearsal_enabled; public string fault_message; }
[Serializable] public class RuntimeInfo { public string base_url; public int port; }
[Serializable] public class Character { public string id; public string character_id; public string name; public string source_sheet_id; public string location_suggestions; }
[Serializable] public class CastEnvelope { public Character[] characters; }
[Serializable] public class AudioSegmentDto { public string segment_id,text; public int sequence,duration_ms; public bool acknowledged; public PhonemeCue[] phoneme_timing; }
[Serializable] public class State { public string call_id,call_camera_mode; public CharacterCallDto character_call; public AudioSegmentDto[] audio_segments; public bool generation_complete,host_speaking;  public bool show_enabled, shuffle_cast; public string scene_id, scene_name, scene_resource, emotion, attention, show_beat, quote_text, voice_backend; public float emotion_intensity; public int ignored_beats; public string call_state; public string state; public string topic; public string call_reason; public string episode_brief; public string character_id; public string active_character_id; public string pending_character_id; public string pending_character_name; public string pending_attempt_id; public int queue_count; public string last_error_message; public bool rehearsal_mode; public bool voice_rehearsal_enabled; public string session_id; public int turn_id; public int sequence; public string reply_text; public string reply_status; public string reply_session_id; public int reply_turn_id; public int reply_sequence; public string motion; public bool reduced_motion; public string message; public string fault; public string transcript; public string readiness; public string cue; public string audio_segment_id; public string audio_text; public int audio_duration_ms; public int audio_sequence; public string word_timing_csv; public PhonemeCue[] phoneme_timing; public string timing_source; }
[Serializable] public class Command { public string command; public string character_id; public string text; public string cue; public string value; public string attempt_id; public string session_id; public int turn_id; public int sequence; public string heard_text; public string segment_id; public string interruption_id; public string call_id; }
[Serializable] public class StateEnvelope { public State state; }
public class PendingCommand { public string action, character, text, value, session, attempt; }
[Serializable] public class BasicCommand { public string command; public string value; }
[Serializable] public class IntCommand { public string command; public int value; }
[Serializable] public class BoolCommand { public string command; public bool value; }

public partial class Studio : MonoBehaviour {
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern bool SetWindowText(IntPtr hWnd, string text);
  [DllImport("user32.dll")] static extern bool EnumWindows(EnumWindowsProc callback, IntPtr lParam);
  [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr hWnd,out uint processId);
  delegate bool EnumWindowsProc(IntPtr hWnd,IntPtr data);
  bool program, connected, pollInFlight, commandInFlight, restarting, healthInFlight; float healthAt; int generation, revision; float reattachAt; readonly Queue<PendingCommand> commands=new Queue<PendingCommand>(); string token, baseUrl, sessionDir, status="Starting local worker | ", selected="", typed="", transcript="", lastProgram="";
  State state=new State(), publicState=new State(); Health health=new Health(); Character[] cast=new Character[0]; Texture2D[] sheets; Texture2D white; Process worker, child; Mutex directorMutex; float pollAt, phase, route, walkPhase; Vector2 castScroll, logScroll; GUIStyle label, small, title, button, card, field; bool styles;
  readonly string[] sheetNames={"P-068-Chancellor-Spreadsheet","P-071-Budget-Banshee","P-073-Crypto-Christ","P-074-NFT-Necromancer","P-075-Subscription-Vampire","P-076-Venture-Vulture","P-079-Prompt-Emperor","P-080-Market-Capture"};
  readonly Color ink=new Color(.18f,.12f,.24f), cream=new Color(1f,.97f,.88f), purple=new Color(.42f,.24f,.66f), yellow=new Color(1f,.83f,.27f), muted=new Color(.47f,.40f,.48f);
  int contPage; float artPollAt;
  string disconnectedAudioSession="", disconnectedAudioCharacter=""; int disconnectedAudioTurn;
  ArtApi artApi;
  ArtStatusDto artStatus;
  ArtCatalogDto artCatalog;
  ArtRuntimeDto artRuntime;
  ArtImportStatusDto artImportStatus;
  bool artSourceMode;
  ArtTextureCache artTextureCache;

  void Start() {
    Application.runInBackground=true; QualitySettings.vSyncCount=0; Application.targetFrameRate=30;
    var args=Environment.GetCommandLineArgs(); program=Array.IndexOf(args,"--program")>=0;
    if(program) { Screen.SetResolution(960,1080,FullScreenMode.Windowed); sessionDir=Arg(args,"--session"); StartCoroutine(Attach()); }
    else { bool created; directorMutex=new Mutex(true,"Local\\BestiaryStudioDirector",out created); if(!created) { Application.Quit(); return; } Screen.SetResolution(1400,900,FullScreenMode.Windowed); StartCoroutine(LaunchWorker()); }
    white=new Texture2D(1,1); white.SetPixel(0,0,Color.white); white.Apply();
    sheets=new Texture2D[sheetNames.Length]; for(int i=0;i<sheets.Length;i++) sheets[i]=Resources.Load<Texture2D>("Sheets/"+sheetNames[i]);
    StartCoroutine(SetTitle()); InitContinuation(); InitShow(); InitCharacterCalls(); InitAtmosphere();
  }
  string Arg(string[] args,string name) { int i=Array.IndexOf(args,name); return i>=0 && i+1<args.Length?args[i+1]:""; }
  IEnumerator SetTitle(){ for(int i=0;i<15;i++){ yield return new WaitForSecondsRealtime(.2f); uint own=(uint)Process.GetCurrentProcess().Id; EnumWindows((h,d)=>{uint pid; GetWindowThreadProcessId(h,out pid); if(pid==own) SetWindowText(h,program?"Bestiary Studio - Program":"Bestiary Studio - Director"); return true;},IntPtr.Zero); } }
  IEnumerator LaunchWorker(){
    restarting=true; CancelRecording(); connected=false; generation++; ResetArtConnection(); commands.Clear(); state=new State(); health=new Health();
    if(String.IsNullOrEmpty(sessionDir)){sessionDir=Path.Combine(Path.GetTempPath(),"BestiaryStudio-"+Guid.NewGuid().ToString("N")); Directory.CreateDirectory(sessionDir);}
    string info=Path.Combine(sessionDir,"runtime.json"); try { if(File.Exists(info)) File.Delete(info); if(worker!=null&&!worker.HasExited){worker.Kill(); worker.WaitForExit(3000);} } catch(Exception e){status="Cannot restart owned worker: "+e.Message; restarting=false; yield break;}
    var secretBytes=new byte[32]; using(var rng=System.Security.Cryptography.RandomNumberGenerator.Create()) rng.GetBytes(secretBytes); token=BitConverter.ToString(secretBytes).Replace("-","").ToLowerInvariant(); File.WriteAllText(Path.Combine(sessionDir,"token"),token);
    string workerPath=Path.Combine(Application.dataPath,"..","worker","server.py");
    string dataArg=Environment.GetEnvironmentVariable("BESTIARY_DATA_DIR"); dataArg=String.IsNullOrEmpty(dataArg)?"":" --data-dir \""+dataArg.Replace("\"","")+"\"";
    string python=Path.GetFullPath(Path.Combine(Application.dataPath,"..","python","python.exe")); if(!File.Exists(python)) python=Environment.GetEnvironmentVariable("BESTIARY_PYTHON"); if(String.IsNullOrEmpty(python)){var installed=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"Programs","Python","Python311","python.exe");python=File.Exists(installed)?installed:"python";}
    status="Starting local worker...";
    try { var p=new ProcessStartInfo(python,"\""+workerPath+"\" --rehearsal --source-demo --port 0 --token-file \""+Path.Combine(sessionDir,"token")+"\" --runtime-info \""+info+"\""+dataArg); p.UseShellExecute=false; p.CreateNoWindow=true; worker=Process.Start(p); }
    catch(Exception e){status="Worker could not start: "+e.Message; restarting=false; yield break;}
    yield return Attach(); PublishCharacterCallSession(); restarting=false;
  }
  IEnumerator Attach(){
    float deadline=Time.realtimeSinceStartup+(program?1f:60f); string info=Path.Combine(sessionDir??"","runtime.json"), secret=Path.Combine(sessionDir??"","token");
    while(Time.realtimeSinceStartup<deadline && (!File.Exists(info)||!File.Exists(secret))) yield return new WaitForSecondsRealtime(.1f);
    string candidateToken=null, candidateUrl=null;
    try { candidateToken=File.ReadAllText(secret).Trim(); var rt=JsonUtility.FromJson<RuntimeInfo>(File.ReadAllText(info)); candidateUrl=String.IsNullOrEmpty(rt.base_url)?"http://127.0.0.1:"+rt.port:rt.base_url; }
    catch(Exception e){if(!program)status="Worker unavailable: "+e.Message; yield break;}
    token=candidateToken; baseUrl=candidateUrl; int attachGeneration=++generation; bool ok=false;
    yield return Request("/v1/health",null,s=>{ok=true; if(!program)health=JsonUtility.FromJson<Health>(s);},attachGeneration);
    if(ok && program && !String.IsNullOrEmpty(disconnectedAudioSession)) {
      State fresh=null;
      yield return Request("/v1/program",null,s=>fresh=JsonUtility.FromJson<State>(s),attachGeneration);
      if(fresh==null||attachGeneration!=generation)yield break;
      bool interruptedTurn=fresh.session_id==disconnectedAudioSession&&Active(fresh)==disconnectedAudioCharacter&&fresh.turn_id==disconnectedAudioTurn;
      bool pendingAudio=!fresh.generation_complete||Array.Exists(fresh.audio_segments??Array.Empty<AudioSegmentDto>(),s=>!s.acknowledged);
      if(interruptedTurn&&pendingAudio) {
        bool cancelled=false;
        var cancel=new Command{command="interrupt",session_id=fresh.session_id,character_id=Active(fresh),turn_id=fresh.turn_id,sequence=fresh.sequence};
        yield return Request("/v1/command",JsonUtility.ToJson(cancel),_=>cancelled=true,attachGeneration);
        if(!cancelled||attachGeneration!=generation)yield break;
      }
      disconnectedAudioSession=disconnectedAudioCharacter="";
    }
    if(ok && attachGeneration==generation){
      connected=true; status="Local worker connected - "+(health.voice_rehearsal_enabled?"voice rehearsal":"silent rehearsal");
      ResetArtConnection();
      artApi = new ArtApi(this, baseUrl, token, generation);
      StartCoroutine(GetCast());
      StartCoroutine(RefreshArtRuntime());
      if(!program) { StartCoroutine(RefreshArtStatus()); StartCoroutine(RefreshArtCatalog()); }
    }
  }
  void Disconnect(string reason){
    if(program&&connected&&!String.IsNullOrEmpty(publicState.session_id)) {
      disconnectedAudioSession=publicState.session_id;disconnectedAudioCharacter=Active(publicState);disconnectedAudioTurn=publicState.turn_id;
    }
    ClearAudioPlayback();
    if(!connected && !program) status="Worker disconnected: "+reason+". Retry worker to restart safely.";
    else if(!program) status="Worker disconnected: "+reason+". Retry worker to restart safely.";
    StopHandsFree(); CancelRecording(); connected=false; generation++; ResetArtConnection(); commands.Clear(); state=new State(); publicState=new State(); health=new Health(); Debug.Log("Bestiary transport disconnected; public scene cleared and motion stopped.");
    var sources = FindObjectsByType<AudioSource>(FindObjectsInactive.Include, FindObjectsSortMode.None);
    foreach(var source in sources) source.Stop();
  }
  IEnumerator Request(string path,string body,Action<string> done,int requestGeneration){
    using(var req=new UnityWebRequest(baseUrl+path,body==null?"GET":"POST")){
      req.downloadHandler=new DownloadHandlerBuffer(); if(body!=null){req.uploadHandler=new UploadHandlerRaw(System.Text.Encoding.UTF8.GetBytes(body)); req.SetRequestHeader("Content-Type","application/json");}
      req.SetRequestHeader("Authorization","Bearer "+token); req.timeout=3; yield return req.SendWebRequest();
      if(requestGeneration!=generation) yield break;
      if(req.result==UnityWebRequest.Result.Success) done(req.downloadHandler.text);
      else if(req.responseCode==0 || req.responseCode>=500 || body==null || req.responseCode==401 || req.responseCode==403){Disconnect(req.error);}
      else if(!program) status="Command error ("+req.responseCode+"): "+req.downloadHandler.text;
    }
  }
  IEnumerator GetCast(){int g=generation; yield return Request("/v1/characters",null,s=>{try{var c=JsonUtility.FromJson<CastEnvelope>(s);cast=c.characters??new Character[0]; if(Array.Find(cast,item=>Id(item)==selected)==null) selected=cast.Length>0?Id(cast[0]):""; if(!program && cast.Length>0) LoadPanels();}catch(Exception e){if(!program)status=e.Message;}},g); }
  string Id(Character c){return String.IsNullOrEmpty(c.character_id)?c.id:c.character_id;}
  void Update(){
    if(!program && child!=null && child.HasExited){child.Dispose();child=null;Send("end",state.active_character_id);status="Program closed. Call ended safely; reopen Program.";}
    ContinuationUpdate(); if(program)CheckAudio(); ShowUpdate(); HandsFreeUpdate(); SelfieUpdate(); CharacterCallsUpdate(); UpdateAtmosphere(); phase+=Time.unscaledDeltaTime; if(connected && (program?publicState:state).motion=="walk"&&!(program?publicState:state).reduced_motion){route+=Time.unscaledDeltaTime*25;walkPhase+=Time.unscaledDeltaTime;}
    if(!connected && !restarting && (program||worker!=null&&!worker.HasExited) && Time.unscaledTime>=reattachAt){reattachAt=Time.unscaledTime+1; StartCoroutine(ReattachProgram());}
    if(connected&&!performanceBusy&&!pollInFlight&&!commandInFlight&&commands.Count==0&&Time.unscaledTime>=pollAt){pollAt=Time.unscaledTime+.10f;StartCoroutine(Poll());}
    if(!program && connected&&!performanceBusy&&!commandInFlight&&commands.Count>0) StartCoroutine(RunCommand());
    if(!program && connected&&!healthInFlight&&Time.unscaledTime>=healthAt){healthAt=Time.unscaledTime+3f;StartCoroutine(RefreshHealth());}
    if(connected && artApi != null && !artRuntimeInFlight && Time.unscaledTime >= artPollAt) {
      artPollAt = Time.unscaledTime + 1.5f;
      StartCoroutine(PollArtRuntime());
    }
  }
  IEnumerator RefreshHealth(){healthInFlight=true;int g=generation;yield return Request("/v1/health",null,s=>health=JsonUtility.FromJson<Health>(s),g);healthInFlight=false;}
  IEnumerator ReattachProgram(){restarting=true; yield return Attach(); restarting=false;}
  IEnumerator Poll(){pollInFlight=true; int g=generation, r=revision; yield return Request(program?"/v1/program":"/v1/state",null,s=>{if(r!=revision)return; try{if(program) { publicState=JsonUtility.FromJson<State>(s); CheckAudio(); } else {state=JsonUtility.FromJson<State>(s);if(status.StartsWith("Local worker connected"))status="Local worker connected - "+(state.voice_rehearsal_enabled?"voice rehearsal":"silent rehearsal");}}catch(Exception e){Disconnect("invalid state response: "+e.Message);}},g); pollInFlight=false;}
  IEnumerator PollArtRuntime(){
    if(artApi == null || artRuntimeInFlight) yield break;
    artRuntimeInFlight = true;
    int currentGen = generation;
    yield return artApi.GetRuntime(dto => {
      if(currentGen != generation) return;
      if(dto != null) {
        artRuntime = dto; artSourceMode = dto.source_mode; artRuntimeReady = true;
        if(dto.source_mode && dto.characters != null) {
          bool changed=cast.Length!=dto.characters.Length;
          for(int i=0;!changed&&i<cast.Length;i++)changed=Id(cast[i])!=dto.characters[i].character_id||cast[i].name!=dto.characters[i].name;
          if(changed) {
            cast=Array.ConvertAll(dto.characters,c=>new Character{id=c.character_id,character_id=c.character_id,name=c.name,source_sheet_id=c.source_id,location_suggestions=c.location_suggestions});
            if(Array.Find(cast,c=>Id(c)==selected)==null){selected=cast.Length>0?Id(cast[0]):"";if(!program&&cast.Length>0)LoadPanels();}
          }
        }
      }
    });
    if(currentGen == generation) artRuntimeInFlight = false;
  }
  IEnumerator RefreshArtStatus(){
    if(artApi == null) yield break;
    yield return artApi.GetStatus(dto => { if(dto != null) { artStatus = dto; artSourceMode = dto.source_mode; if(String.IsNullOrEmpty(artAssetDir))artAssetDir=dto.asset_dir; } });
  }
  IEnumerator RefreshArtCatalog(){
    if(artApi == null) yield break;
    yield return artApi.GetCatalog(dto => { artCatalog = dto; if (!String.IsNullOrEmpty(dto?.rig_error)) ReportArtError(dto.rig_error); });
  }
  IEnumerator RefreshArtRuntime(){
    yield return PollArtRuntime();
  }
  void Send(string action,string character=null,string text=null,string value=null){
    if(!connected){status="Worker disconnected. Retry worker to restart safely.";return;}
    if(commands.Count>=16){status="Command queue full; wait for the current operation.";return;}
    revision++; commands.Enqueue(new PendingCommand{action=action,character=character,text=text,value=value,session=state.session_id,attempt=state.pending_attempt_id});
  }
  IEnumerator RunCommand(){
    commandInFlight=true; var next=commands.Dequeue(); int g=generation;
    if((next.action=="cue"||next.action=="submit_text"||next.action=="end"||next.action=="interrupt") && next.session!=state.session_id){status="Call changed; queued action was not sent.";commandInFlight=false;yield break;}
    if((next.action=="answer"||next.action=="decline") && (String.IsNullOrEmpty(next.attempt)||next.attempt!=state.pending_attempt_id)){status="Incoming call changed; queued action was not sent.";commandInFlight=false;yield break;}
    string id=next.character;
    if(next.action=="answer"||next.action=="decline") id=state.pending_character_id;
    else if(next.action=="cue"||next.action=="submit_text"||next.action=="end"||next.action=="interrupt") id=state.active_character_id;
    else if(next.action=="queue") id=next.character;
    if(String.IsNullOrEmpty(id)) id=null;
    var cmd=new Command{command=next.action,character_id=id,text=next.text,value=next.value,cue=next.text,attempt_id=next.attempt,session_id=state.session_id,turn_id=state.turn_id,sequence=state.sequence};
    int intValue; int.TryParse(next.value,out intValue);
    string body=next.action=="set_cooldown"?JsonUtility.ToJson(new IntCommand{command=next.action,value=intValue}):(next.action=="set_reduced_motion"||next.action=="set_dnd")?JsonUtility.ToJson(new BoolCommand{command=next.action,value=next.value=="true"}):next.action=="set_motion"||next.action=="set_camera_mode"||next.action=="end"&&id==null?JsonUtility.ToJson(new BasicCommand{command=next.action,value=next.value}):JsonUtility.ToJson(cmd);
    yield return Request("/v1/command",body,s=>{try{var result=JsonUtility.FromJson<StateEnvelope>(s);if(result==null||result.state==null)throw new Exception("missing command state");state=result.state;Debug.Log("Bestiary command acknowledged: "+next.action+" state="+state.call_state);status="Local worker connected - "+(state.voice_rehearsal_enabled?"voice rehearsal":"silent rehearsal");if(next.action=="submit_text")transcript+="HOST: "+next.text+"\n";}catch(Exception e){Disconnect("invalid command response: "+e.Message);}},g);
    commandInFlight=false;
  }
  void OpenProgram(){ if(child!=null&&!child.HasExited) return; try { var p=new ProcessStartInfo(Application.dataPath+"/../BestiaryStudio.exe","--program --session \""+sessionDir+"\"");p.UseShellExecute=true;child=Process.Start(p);}catch(Exception e){status=e.Message;} }
void OnApplicationQuit(){ClearCharacterCallAudio();DisposeAtmosphere();RemoveCharacterCallSession();StopHandsFree();CancelRecording();selfieWorldSurface.Dispose();stageComposite.Dispose();ClearFaceRigSurfaces();artTextureCache?.Clear();if(program)return; try {if(child!=null&&!child.HasExited)child.Kill();}catch{} try {if(worker!=null&&!worker.HasExited)worker.Kill();}catch{} try{if(directorMutex!=null)directorMutex.ReleaseMutex();}catch{} try{if(Directory.Exists(sessionDir))Directory.Delete(sessionDir,true);}catch{} }
  string ModelStatus(){
    if(!connected) return "worker disconnected";
    switch(health.ollama_status){
      case "unconfigured": return "not configured";
      case "selected_model_uninstalled": return "selected model not installed";
      case "service_unavailable": return "service unavailable";
      case "installed_unprobed": return "installed; inference unverified";
      case "inference_verified": return "inference verified";
      case "inference_failed": return "inference failed";
      default: return health.ollama_ready?"inference verified":health.ollama_model_installed?"installed; inference unverified":"unavailable or unverified";
    }
  }
  void Init(){if(styles)return;styles=true; label=new GUIStyle(GUI.skin.label){fontSize=18,normal={textColor=ink},wordWrap=true}; small=new GUIStyle(label){fontSize=14}; title=new GUIStyle(label){fontSize=28,fontStyle=FontStyle.Bold};button=new GUIStyle(GUI.skin.button){fontSize=16,fontStyle=FontStyle.Bold,wordWrap=true}; card=new GUIStyle(GUI.skin.box); field=new GUIStyle(GUI.skin.textField){fontSize=17};}
  void RectColor(Rect r,Color c){GUI.color=c;StageTexture(r,white);GUI.color=Color.white;}
  void Text(Rect r,string s,GUIStyle style){GUI.Label(r,s??"",style);}
  bool Button(Rect r,string s,Color c){RectColor(r,c); GUI.color=ink; bool b=GUI.Button(r,s,button);GUI.color=Color.white;return b;}
  string Active(State s){return String.IsNullOrEmpty(s.active_character_id)?s.character_id:s.active_character_id;}
  string DisplayName(string id){foreach(var c in cast)if(Id(c)==id)return c.name;return id??"";}
  int SheetIndex(string id){string x=(DisplayName(id)+" "+id).ToLowerInvariant();for(int i=0;i<sheetNames.Length;i++){string n=sheetNames[i].Substring(6).Replace('-',' ').ToLowerInvariant();if(x.Contains(n))return i;}return -1;}
  void Artwork(Rect r,string id){int i=SheetIndex(id); if(i>=0 && sheets!=null&&sheets[i]!=null){GUI.DrawTextureWithTexCoords(r,sheets[i],CropFor(id),true);} }
  void OnGUI(){Init(); if(program) DrawProgram();else if(contPage==0) DrawDirector();else if(contPage==6) DrawAssetsPage();else DrawContinuation();}
  void DrawDirector(){
    float sx=Screen.width/1400f, sy=Screen.height/900f;GUI.matrix=Matrix4x4.TRS(Vector3.zero,Quaternion.identity,new Vector3(sx,sy,1));
    RectColor(new Rect(0,0,1400,900),cream);RectColor(new Rect(0,0,1400,76),ink);Text(new Rect(30,17,850,48),"THE POLITICAL BESTIARY   /   DIRECTOR",new GUIStyle(title){normal={textColor=cream}});
    if(Button(new Rect(1000,15,155,45),"ART LIBRARY",yellow))OpenArtLibrary();
    if(Button(new Rect(1165,15,205,45),"OPEN PROGRAM",yellow))OpenProgram();
    DrawNav(); if(Button(new Rect(695,17,155,42),"CAMERA / WORLD",yellow))contPage=7; Text(new Rect(30,96,280,35),"CAST  /  "+cast.Length,title);Text(new Rect(30,133,280,40),"Select a caller to prepare",small);RectColor(new Rect(25,175,300,580),new Color(.94f,.90f,.84f));
    castScroll=GUI.BeginScrollView(new Rect(30,180,290,570),castScroll,new Rect(0,0,260,cast.Length*62));for(int i=0;i<cast.Length;i++){var c=cast[i];if(Button(new Rect(0,i*62,255,54),c.name,Id(c)==selected?yellow:Color.white))selected=Id(c);}GUI.EndScrollView();
    Text(new Rect(355,96,610,36),"CALL PREVIEW",title);Text(new Rect(355,132,600,25),String.IsNullOrEmpty(state.scene_name)?"Choose a caller or start the show":state.scene_name,small);
    DrawShowPreview(new Rect(350,170,575,340));
    var locationCharacter=Array.Find(cast,c=>Id(c)==selected);
    Text(new Rect(355,559,570,54),locationCharacter?.location_suggestions??"",small);
    Text(new Rect(355,620,570,30),DisplayName(String.IsNullOrEmpty(Active(state))?selected:Active(state)),title);Text(new Rect(355,656,570,45),ShowDescription(),label);
    Text(new Rect(955,96,410,36),"PRIVATE CONTROL ROOM",title);Text(new Rect(955,137,285,50),status,small); if(!connected && !restarting && Button(new Rect(1245,135,120,38),"RETRY",yellow)) StartCoroutine(LaunchWorker());
    DrawShowControls();
    Text(new Rect(955,365,400,27),"CALL  /  "+(state.call_state??state.state??"starting")+(String.IsNullOrEmpty(state.pending_character_name)?"":"   |   QUEUED: "+state.pending_character_name),label);
    if(Button(new Rect(955,405,125,44),"QUEUE",yellow))Send("prepare_character_call",selected);if(Button(new Rect(1090,405,125,44),"ANSWER",new Color(.72f,.86f,.70f)))Send("answer",state.pending_character_id);if(Button(new Rect(1225,405,140,44),"DECLINE",Color.white))Send("decline",state.pending_character_id);
    if(Button(new Rect(955,460,195,44),"END CALL",new Color(.92f,.68f,.66f))){ StopHandsFree(); CancelRecording(); StopProgramNow(); Send("end");}if(Button(new Rect(1160,460,205,44),state.motion=="walk"?"STOP WALK":"WALK",Color.white)){Send("set_motion",value:state.motion=="walk"?"stop":"walk");}
    if(Button(new Rect(955,515,195,44),state.reduced_motion?"MOTION: LOW":"REDUCE MOTION",Color.white)){Send("set_reduced_motion",value:state.reduced_motion?"false":"true");}if(Button(new Rect(1160,515,205,44),"INTERRUPT",Color.white)){StopProgramNow();Send("interrupt");}
    Text(new Rect(955,580,410,25),"HOST INPUT  /  PRIVATE",small);typed=GUI.TextField(new Rect(955,610,410,40),typed,field);if(Button(new Rect(955,660,195,40),"CUE REACTION",Color.white))Send("cue",character:state.active_character_id,text:"listen");if(Button(new Rect(1195,660,170,40),"SEND",yellow)){Send("submit_text",character:state.active_character_id,text:typed);typed="";}
    DrawEmotionControls(); DrawCallCameraControls();
    DrawHandsFree();
    Text(new Rect(355,710,540,25),"PRIVATE TRANSCRIPT",small);logScroll=GUI.BeginScrollView(new Rect(355,740,570,130),logScroll,new Rect(0,0,540,Mathf.Max(130,transcript.Length/60*24)));Text(new Rect(0,0,530,300),transcript+(String.IsNullOrEmpty(state.reply_text)?"":"\nCALLER / "+(state.reply_status??"preparing")+": "+state.reply_text),label);GUI.EndScrollView();
  }
  void DrawProgram(){ DrawCallerPanel(publicState); }
}
