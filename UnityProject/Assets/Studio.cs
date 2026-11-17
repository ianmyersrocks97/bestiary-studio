using System;
using System.IO;
using System.Diagnostics;
using System.Collections;
using System.Threading;
using System.Runtime.InteropServices;
using UnityEngine;
using UnityEngine.Networking;
using Debug = UnityEngine.Debug;

[Serializable] public class Health { public bool ollama_ready; public bool voice_ready; public bool transcription_ready; public string fault_message; }
[Serializable] public class RuntimeInfo { public string base_url; public int port; }
[Serializable] public class Character { public string id; public string character_id; public string name; public string source_sheet_id; }
[Serializable] public class CastEnvelope { public Character[] characters; }
[Serializable] public class State { public string call_state; public string state; public string character_id; public string active_character_id; public string pending_character_id; public string pending_character_name; public int queue_count; public string last_error_message; public bool rehearsal_mode; public string session_id; public int turn_id; public int sequence; public string reply_text; public string reply_status; public string reply_session_id; public int reply_turn_id; public int reply_sequence; public string motion; public bool reduced_motion; public string message; public string fault; public string transcript; public string readiness; public string cue; }
[Serializable] public class Command { public string command; public string character_id; public string text; public string cue; public string value; public string session_id; public int turn_id; public int sequence; }
[Serializable] public class BoolCommand { public string command; public bool value; }

public class Studio : MonoBehaviour {
 [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern bool SetWindowText(IntPtr hWnd, string text);
 [DllImport("user32.dll")] static extern bool EnumWindows(EnumWindowsProc callback, IntPtr lParam);
 [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr hWnd,out uint processId);
 delegate bool EnumWindowsProc(IntPtr hWnd,IntPtr data);
 bool program, connected, walking=true, reduced; string token, baseUrl, sessionDir, status="Starting local worker…", selected="", typed="", transcript="", lastProgram="";
 State state=new State(), publicState=new State(); Health health=new Health(); Character[] cast=new Character[0]; Texture2D[] sheets; Texture2D white; Process worker, child; Mutex directorMutex; float pollAt, phase, route, walkPhase; Vector2 castScroll, logScroll; GUIStyle label, small, title, button, card, field; bool styles;
 readonly string[] sheetNames={"P-068-Chancellor-Spreadsheet","P-071-Budget-Banshee","P-073-Crypto-Christ","P-074-NFT-Necromancer","P-075-Subscription-Vampire","P-076-Venture-Vulture","P-079-Prompt-Emperor","P-080-Market-Capture"};
 readonly Color ink=new Color(.18f,.12f,.24f), cream=new Color(1f,.97f,.88f), purple=new Color(.42f,.24f,.66f), yellow=new Color(1f,.83f,.27f), muted=new Color(.47f,.40f,.48f);
 void Start() {
  Application.runInBackground=true; QualitySettings.vSyncCount=0; Application.targetFrameRate=30;
  var args=Environment.GetCommandLineArgs(); program=Array.IndexOf(args,"--program")>=0;
  if(program) { Screen.SetResolution(1920,1080,FullScreenMode.Windowed); sessionDir=Arg(args,"--session"); StartCoroutine(Attach()); }
  else { bool created; directorMutex=new Mutex(true,"Local\\BestiaryStudioDirector",out created); if(!created) { Application.Quit(); return; } Screen.SetResolution(1400,900,FullScreenMode.Windowed); StartCoroutine(LaunchWorker()); }
  white=new Texture2D(1,1); white.SetPixel(0,0,Color.white); white.Apply();
  sheets=new Texture2D[sheetNames.Length]; for(int i=0;i<sheets.Length;i++) sheets[i]=Resources.Load<Texture2D>("Sheets/"+sheetNames[i]);
  StartCoroutine(SetTitle());
 }
 string Arg(string[] args,string name) { int i=Array.IndexOf(args,name); return i>=0 && i+1<args.Length?args[i+1]:""; }
 IEnumerator SetTitle(){ for(int i=0;i<15;i++){ yield return new WaitForSecondsRealtime(.2f); uint own=(uint)Process.GetCurrentProcess().Id; EnumWindows((h,d)=>{uint pid; GetWindowThreadProcessId(h,out pid); if(pid==own) SetWindowText(h,program?"Bestiary Studio - Program":"Bestiary Studio - Director"); return true;},IntPtr.Zero); } }
 IEnumerator LaunchWorker(){
  sessionDir=Path.Combine(Path.GetTempPath(),"BestiaryStudio-"+Guid.NewGuid().ToString("N")); Directory.CreateDirectory(sessionDir);
  var secretBytes=new byte[32]; using(var rng=System.Security.Cryptography.RandomNumberGenerator.Create()) rng.GetBytes(secretBytes); token=BitConverter.ToString(secretBytes).Replace("-","").ToLowerInvariant(); File.WriteAllText(Path.Combine(sessionDir,"token"),token);
  string workerPath=Path.Combine(Application.dataPath,"..","worker","server.py");
  string python=Path.GetFullPath(Path.Combine(Application.dataPath,"..","python","python.exe")); if(!File.Exists(python)) python=Environment.GetEnvironmentVariable("BESTIARY_PYTHON"); if(String.IsNullOrEmpty(python)) python=@"C:\Users\ianmy\AppData\Local\Programs\Python\Python311\python.exe";
  try { var p=new ProcessStartInfo(python,"\""+workerPath+"\" --rehearsal --port 0 --token-file \""+Path.Combine(sessionDir,"token")+"\" --runtime-info \""+Path.Combine(sessionDir,"runtime.json")+"\""); p.UseShellExecute=false; p.CreateNoWindow=true; worker=Process.Start(p); }
  catch(Exception e){status="Worker could not start: "+e.Message; yield break;}
  yield return Attach();
 }
 IEnumerator Attach(){
  float deadline=Time.realtimeSinceStartup+12; string info=Path.Combine(sessionDir??"","runtime.json"), secret=Path.Combine(sessionDir??"","token");
  while(Time.realtimeSinceStartup<deadline && (!File.Exists(info)||!File.Exists(secret))) yield return new WaitForSecondsRealtime(.1f);
  try { token=File.ReadAllText(secret).Trim(); var rt=JsonUtility.FromJson<RuntimeInfo>(File.ReadAllText(info)); baseUrl=String.IsNullOrEmpty(rt.base_url)?"http://127.0.0.1:"+rt.port:rt.base_url; status="Local worker connected"; connected=true; }
  catch(Exception e){status="Worker unavailable: "+e.Message;}
  if(connected) { StartCoroutine(GetCast()); if(!program) StartCoroutine(GetHealth()); }
 }
 IEnumerator Request(string path,string body,Action<string> done){
  using(var req=new UnityWebRequest(baseUrl+path,body==null?"GET":"POST")){
   req.downloadHandler=new DownloadHandlerBuffer(); if(body!=null){req.uploadHandler=new UploadHandlerRaw(System.Text.Encoding.UTF8.GetBytes(body)); req.SetRequestHeader("Content-Type","application/json");}
   req.SetRequestHeader("Authorization","Bearer "+token); req.timeout=3; yield return req.SendWebRequest();
   if(req.result==UnityWebRequest.Result.Success) done(req.downloadHandler.text); else { if(!program) status="Worker: "+req.error+" "+req.downloadHandler.text; }
  }
 }
 IEnumerator GetHealth(){ yield return Request("/v1/health",null,s=>{try{health=JsonUtility.FromJson<Health>(s);}catch{}}); }
 IEnumerator GetCast(){ yield return Request("/v1/characters",null,s=>{try{var c=JsonUtility.FromJson<CastEnvelope>(s);cast=c.characters??new Character[0]; if(cast.Length>0) selected=Id(cast[0]);}catch(Exception e){status=e.Message;}}); }
 string Id(Character c){return String.IsNullOrEmpty(c.character_id)?c.id:c.character_id;}
 void Update(){ if(!program && child!=null && child.HasExited){child.Dispose();child=null;Send("end",state.active_character_id);status="Program closed. Call ended safely; reopen Program.";} phase+=Time.unscaledDeltaTime; if(publicState.motion=="walk"&&!publicState.reduced_motion){ route+=Time.unscaledDeltaTime*25; walkPhase+=Time.unscaledDeltaTime; } if(connected&&Time.unscaledTime>=pollAt){pollAt=Time.unscaledTime+.25f;StartCoroutine(Poll());} }
 IEnumerator Poll(){yield return Request(program?"/v1/program":"/v1/state",null,s=>{try{if(program) publicState=JsonUtility.FromJson<State>(s);else state=JsonUtility.FromJson<State>(s);}catch(Exception e){if(!program)status=e.Message;}});}
 void Send(string action,string character=null,string text=null,string value=null){if(!connected)return;var cmd=new Command{command=action,character_id=character??selected,text=text,value=value,cue=text,session_id=state.session_id,turn_id=state.turn_id,sequence=state.sequence}; string body=action=="set_reduced_motion"?JsonUtility.ToJson(new BoolCommand{command=action,value=value=="true"}):JsonUtility.ToJson(cmd);StartCoroutine(Request("/v1/command",body,s=>{status="Local worker connected";if(action=="submit_text")transcript+="HOST: "+text+"\n";}));}
 void OpenProgram(){ if(child!=null&&!child.HasExited) return; try { var p=new ProcessStartInfo(Application.dataPath+"/../BestiaryStudio.exe","--program --session \""+sessionDir+"\"");p.UseShellExecute=true;child=Process.Start(p);}catch(Exception e){status=e.Message;} }
 void OnApplicationQuit(){if(program)return; try {if(child!=null&&!child.HasExited)child.Kill();}catch{} try {if(worker!=null&&!worker.HasExited)worker.Kill();}catch{} try{if(directorMutex!=null)directorMutex.ReleaseMutex();}catch{} try{if(Directory.Exists(sessionDir))Directory.Delete(sessionDir,true);}catch{} }
 void Init(){if(styles)return;styles=true; label=new GUIStyle(GUI.skin.label){fontSize=18,normal={textColor=ink},wordWrap=true}; small=new GUIStyle(label){fontSize=14}; title=new GUIStyle(label){fontSize=28,fontStyle=FontStyle.Bold};button=new GUIStyle(GUI.skin.button){fontSize=16,fontStyle=FontStyle.Bold,wordWrap=true}; card=new GUIStyle(GUI.skin.box); field=new GUIStyle(GUI.skin.textField){fontSize=17};}
 void RectColor(Rect r,Color c){GUI.color=c;GUI.DrawTexture(r,white);GUI.color=Color.white;}
 void Text(Rect r,string s,GUIStyle style){GUI.Label(r,s??"",style);}
 bool Button(Rect r,string s,Color c){RectColor(r,c); GUI.color=ink; bool b=GUI.Button(r,s,button);GUI.color=Color.white;return b;}
 string Active(State s){return String.IsNullOrEmpty(s.active_character_id)?s.character_id:s.active_character_id;}
 string DisplayName(string id){foreach(var c in cast)if(Id(c)==id)return c.name;return id??"";}
 int SheetIndex(string id){string x=(DisplayName(id)+" "+id).ToLowerInvariant();for(int i=0;i<sheetNames.Length;i++){string n=sheetNames[i].Substring(6).Replace('-',' ').ToLowerInvariant();if(x.Contains(n))return i;}return 6;}
 void Artwork(Rect r,string id){int i=SheetIndex(id); if(sheets!=null&&sheets[i]!=null){GUI.DrawTextureWithTexCoords(r,sheets[i],new Rect(0,.47f,.24f,.48f),true);} }
 void OnGUI(){Init(); if(program) DrawProgram();else DrawDirector();}
 void DrawDirector(){
  float sx=Screen.width/1400f, sy=Screen.height/900f;GUI.matrix=Matrix4x4.TRS(Vector3.zero,Quaternion.identity,new Vector3(sx,sy,1));
  RectColor(new Rect(0,0,1400,900),cream);RectColor(new Rect(0,0,1400,76),ink);Text(new Rect(30,17,850,48),"THE POLITICAL BESTIARY   /   DIRECTOR",new GUIStyle(title){normal={textColor=cream}});if(Button(new Rect(1165,15,205,45),"OPEN PROGRAM  ?",yellow))OpenProgram();
  Text(new Rect(30,96,280,35),"CAST  /  "+cast.Length,title);Text(new Rect(30,133,280,40),"Select a caller to prepare",small);RectColor(new Rect(25,175,300,580),new Color(.94f,.90f,.84f));
  castScroll=GUI.BeginScrollView(new Rect(30,180,290,570),castScroll,new Rect(0,0,260,cast.Length*62));for(int i=0;i<cast.Length;i++){var c=cast[i];if(Button(new Rect(0,i*62,255,54),c.name,Id(c)==selected?yellow:Color.white))selected=Id(c);}GUI.EndScrollView();
  Text(new Rect(355,96,610,36),"CALL PREVIEW",title);Text(new Rect(355,132,600,25),"SOURCE ART PREVIEW  •  UNAPPROVED RIG",small);
  RectColor(new Rect(350,170,575,400),new Color(.83f,.77f,.91f));Artwork(new Rect(495,180,285,380),selected);
  Text(new Rect(355,585,570,30),DisplayName(selected),title);Text(new Rect(355,622,570,60),"Silent rehearsal • no enrolled voice or talking rig is claimed.",label);
  Text(new Rect(955,96,410,36),"PRIVATE CONTROL ROOM",title);Text(new Rect(955,137,400,50),status,small);
  RectColor(new Rect(950,185,420,160),Color.white);Text(new Rect(970,200,380,28),"READINESS",label);Text(new Rect(970,233,380,95),"Voice: "+(health.voice_ready?"ready":"not ready")+"  •  Transcription: "+(health.transcription_ready?"ready":"not ready")+"\nLocal model: "+(health.ollama_ready?"ready":"not configured")+"  •  Rig: awaiting approval\n"+(state.last_error_message??""),small);
  Text(new Rect(955,365,400,27),"CALL  /  "+(state.call_state??state.state??"starting")+(String.IsNullOrEmpty(state.pending_character_name)?"":"  •  QUEUED: "+state.pending_character_name),label);
  if(Button(new Rect(955,405,125,44),"QUEUE",yellow))Send("queue");if(Button(new Rect(1090,405,125,44),"ANSWER",new Color(.72f,.86f,.70f)))Send("answer",state.pending_character_id);if(Button(new Rect(1225,405,140,44),"DECLINE",Color.white))Send("decline",state.pending_character_id);
  if(Button(new Rect(955,460,195,44),"END CALL",new Color(.92f,.68f,.66f)))Send("end");if(Button(new Rect(1160,460,205,44),state.motion=="walk"?"STOP WALK":"WALK",Color.white)){Send("set_motion",value:state.motion=="walk"?"stop":"walk");}
  if(Button(new Rect(955,515,195,44),state.reduced_motion?"MOTION: LOW":"REDUCE MOTION",Color.white)){Send("set_reduced_motion",value:state.reduced_motion?"false":"true");}if(Button(new Rect(1160,515,205,44),"CUE REACTION",Color.white))Send("cue",character:state.active_character_id,text:"listen");
  Text(new Rect(955,580,410,25),"HOST INPUT  /  PRIVATE",small);typed=GUI.TextField(new Rect(955,610,410,40),typed,field);if(Button(new Rect(1195,660,170,40),"SEND",yellow)){Send("submit_text",character:state.active_character_id,text:typed);typed="";}
  Text(new Rect(355,710,540,25),"PRIVATE TRANSCRIPT",small);logScroll=GUI.BeginScrollView(new Rect(355,740,570,130),logScroll,new Rect(0,0,540,Mathf.Max(130,transcript.Length/60*24)));Text(new Rect(0,0,530,300),transcript+(String.IsNullOrEmpty(state.reply_text)?"":"\nGENERATED / UNHEARD: "+state.reply_text),label);GUI.EndScrollView();
 }
 void DrawProgram(){
  float sx=Screen.width/1920f,sy=Screen.height/1080f;GUI.matrix=Matrix4x4.TRS(Vector3.zero,Quaternion.identity,new Vector3(sx,sy,1));
  RectColor(new Rect(0,0,1920,1080),new Color(.79f,.76f,.89f));RectColor(new Rect(0,0,1920,460),new Color(.78f,.83f,.90f));RectColor(new Rect(0,460,1920,620),new Color(.69f,.60f,.72f));
  bool moving=publicState.motion=="walk"&&!publicState.reduced_motion;float drift=route;
  for(int i=-2;i<12;i++){float x=i*250-(drift*.3f%250);RectColor(new Rect(x,300+(i%3)*35,180,370),new Color(.56f,.48f,.66f));RectColor(new Rect(x+25,350+(i%3)*35,40,70),yellow);}
  for(int i=-2;i<8;i++){float x=i*380-(drift*.7f%380);RectColor(new Rect(x,620,245,460),new Color(.48f,.37f,.55f));RectColor(new Rect(x+25,670,120,110),new Color(.86f,.78f,.65f));}
  RectColor(new Rect(160,75,1600,12),ink);RectColor(new Rect(160,993,1600,12),ink);RectColor(new Rect(160,75,12,930),ink);RectColor(new Rect(1748,75,12,930),ink);
  string id=Active(publicState);if(!String.IsNullOrEmpty(id)){float bob=moving?Mathf.Sin(walkPhase*4)*5:Mathf.Sin(phase*1.2f)*2;Artwork(new Rect(620,110+bob,680,820),id);}
 }
}











