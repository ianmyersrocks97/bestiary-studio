using System;
using System.Collections;
using System.Collections.Generic;
using UnityEngine;
using UnityEngine.Networking;

[Serializable] public class ShowCatalog { public ShowCharacter[] characters; public ShowScene[] scenes; }
[Serializable] public class ShowCharacter { public string character_id, body_resource; public ShowExpression[] expressions; public ShowMouth mouth_rect; public ShowMouthFrame[] mouth_frames; public string mouth_open_resource,mouth_closed_resource; }
[Serializable] public class ShowExpression { public string emotion, resource; }
[Serializable] public class ShowScene { public string id, name, resource; }
[Serializable] public class ShowMouthFrame { public float amplitude; public string resource; }
[Serializable] public class ShowMouth { public float x,y,w,h; }
[Serializable] public class PerformanceAction { public string action,emotion; }

public partial class Studio {
  ShowCatalog showCatalog=new ShowCatalog();
  readonly Dictionary<string,Texture2D> showTextures=new Dictionary<string,Texture2D>();
  readonly float[] mouthSamples=new float[256]; float mouthLevel; bool performanceBusy;
  string lipReportedSegment="";
  string showNotice="";
  readonly string[] showEmotions={"anger","surprise","laugh","sadness","fear","disgust","smug"};
  void InitShow(){var json=Resources.Load<TextAsset>("Performances/catalog");if(json!=null)try{showCatalog=JsonUtility.FromJson<ShowCatalog>(json.text)??new ShowCatalog();}catch(Exception e){Debug.LogWarning("Performance catalog: "+e.Message);} }
  void ShowUpdate(){
    float target=0;
    var speech=ActualVoiceSource();
    if(program&&speech!=null&&speech.isPlaying&&!outputMuted&&ActualVoiceCurrent()){
      // The decoded PCM is available even when a Windows audio device returns
      // an empty output buffer. timeSamples still follows the playing clip.
      var clip = speech.clip;
      if(clip != null) {
        int frames = Mathf.Max(1, mouthSamples.Length / clip.channels);
        int offset = Mathf.Clamp(speech.timeSamples, 0, Mathf.Max(0, clip.samples - frames));
        if(clip.GetData(mouthSamples, offset)) {
          float sum=0;foreach(float v in mouthSamples)sum+=v*v;target=Mathf.Clamp01(Mathf.Sqrt(sum/mouthSamples.Length)*9f);
          if(target>.12f && lipReportedSegment != playedSegment) {
            lipReportedSegment=playedSegment;
            Debug.Log("Bestiary lip sync sampled segment="+playedSegment+" level="+target.ToString("F3")+" sample="+offset);
          }
        }
      }
    }
    mouthLevel=Mathf.Lerp(mouthLevel,target,1-Mathf.Exp(-Time.unscaledDeltaTime*(target>mouthLevel?24:18)));
    if(target==0&&(!program||playback==null||!playback.isPlaying))mouthLevel=0;
    UpdatePhonemeShape();
  }
  Texture2D ShowTexture(string resource){if(String.IsNullOrEmpty(resource))return null;Texture2D tex;if(!showTextures.TryGetValue(resource,out tex)){tex=Resources.Load<Texture2D>(resource);showTextures[resource]=tex;}return tex;}
  ShowCharacter ShowRig(string id){if(showCatalog.characters!=null)foreach(var c in showCatalog.characters)if(c.character_id==id)return c;return null;}
  Texture2D ShowBody(ShowCharacter rig,string emotion){if(rig==null)return null;if(rig.expressions!=null)foreach(var expression in rig.expressions)if(expression.emotion==emotion){var tex=ShowTexture(expression.resource);if(tex!=null)return tex;}return ShowTexture(rig.body_resource);}
  string SceneResource(State s){if(!String.IsNullOrEmpty(s.scene_resource))return s.scene_resource;if(showCatalog.scenes!=null)foreach(var scene in showCatalog.scenes)if(scene.id==s.scene_id)return scene.resource;return showCatalog.scenes!=null&&showCatalog.scenes.Length>0?showCatalog.scenes[0].resource:null;}
  string ShowDescription(){return (state.show_enabled?"SHOW RUNNING":"SHOW PAUSED")+"  ·  "+(String.IsNullOrEmpty(state.emotion)?"listening":state.emotion)+"\n"+(state.reply_status=="generating"?"Preparing voice":state.reply_status=="heard"?"Waiting for you":state.show_beat??"");}
  void Performance(string action=null,string emotion=null,bool? enabled=null){
    if(!connected||performanceBusy)return;
    if(action=="next_character"||action=="next_location"||action=="emotion"||enabled==false)StopProgramNow();
    if(enabled==true)OpenProgram();
    string body=enabled.HasValue ? "{\"enabled\":"+(enabled.Value?"true":"false")+"}" : JsonUtility.ToJson(new PerformanceAction{action=action,emotion=emotion});
    StartCoroutine(SetPerformance(body));
  }
  IEnumerator SetPerformance(string body){
    performanceBusy=true;revision++;int g=generation;
    using(var req=new UnityWebRequest(baseUrl+"/v1/performance","PUT")){
      req.uploadHandler=new UploadHandlerRaw(System.Text.Encoding.UTF8.GetBytes(body));req.downloadHandler=new DownloadHandlerBuffer();req.SetRequestHeader("Content-Type","application/json");req.SetRequestHeader("Authorization","Bearer "+token);req.timeout=30;yield return req.SendWebRequest();
      if(g==generation){if(req.result==UnityWebRequest.Result.Success){try{state=JsonUtility.FromJson<State>(req.downloadHandler.text);revision++;status="Local worker connected - "+(state.voice_rehearsal_enabled?"MOM voice":"silent rehearsal");showNotice="";}catch{showNotice="Could not read show response.";}}else showNotice=String.IsNullOrEmpty(req.downloadHandler.text)?req.error:req.downloadHandler.text;}
    }
    performanceBusy=false;pollAt=0;
  }
  void DrawShowControls(){
    RectColor(new Rect(950,185,420,165),Color.white);
    bool wasEnabled=GUI.enabled;GUI.enabled=wasEnabled&&connected&&!performanceBusy&&!commandInFlight&&commands.Count==0;
    if(Button(new Rect(963,197,394,48),performanceBusy?"UPDATING SHOW...":state.show_enabled?"PAUSE SHOW":"START SHOW",state.show_enabled?new Color(.94f,.70f,.60f):yellow))Performance(enabled:!state.show_enabled);
    if(Button(new Rect(963,254,190,39),"NEXT CALLER",Color.white))Performance("next_character");
    if(Button(new Rect(1163,254,194,39),"NEXT LOCATION",Color.white))Performance("next_location");GUI.enabled=wasEnabled;
    Text(new Rect(963,303,394,42),String.IsNullOrEmpty(showNotice)?(state.show_enabled?"ON AIR  ·  ":"PAUSED  ·  ")+(state.scene_name??"Ready to begin")+"\n"+(state.attention??"listening")+"  ·  ignored beats: "+state.ignored_beats:showNotice,small);
  }
  void DrawEmotionControls(){
    Text(new Rect(955,718,410,24),"CALLER REACTION  /  "+(state.emotion??"neutral"),small);
    bool previous=GUI.enabled;GUI.enabled=previous&&connected&&!performanceBusy&&!commandInFlight&&commands.Count==0;
    for(int i=0;i<showEmotions.Length;i++){string emotion=showEmotions[i];int col=i%3,row=i/3;if(Button(new Rect(955+col*140,749+row*42,130,35),emotion.ToUpperInvariant(),state.emotion==emotion?yellow:Color.white))Performance("emotion",emotion);}
    GUI.enabled=previous;
  }
  void DrawQuoteEditor(){
    Text(new Rect(30,650,1100,30),"CHARACTER QUOTES  /  one established saying per line",label);
    quotes.quotes_text=GUI.TextArea(new Rect(280,690,800,170),quotes.quotes_text??"",new GUIStyle(field){wordWrap=true});
    FieldRow("Quote source",ref quotes.source,880);
    if(Button(new Rect(280,930,250,42),"SAVE QUOTE BANK",yellow)){quotes.character_id=selected;StartCoroutine(Api("PUT","/v1/quotes",JsonUtility.ToJson(quotes),null,s=>panelStatus="Character quotes saved for the show."));}
  }
  void DrawShowPreview(Rect rect){string id=Active(state);if(String.IsNullOrEmpty(id))id=selected;DrawShowStage(rect,state,id);}
  void DrawShowStage(Rect viewport,State s,string id){ DrawSelfieStage(viewport,s,id); }
  void DrawLegacyStage(float width, float height, float cameraX, float cameraY, float gait, State s, string id){
    var background=ShowTexture(SceneResource(s));
    if(background!=null){
      float cover=Mathf.Max(width/background.width,height/background.height)*1.06f;
      float bw=background.width*cover,bh=background.height*cover;
      float travel=s.reduced_motion?0:Mathf.Sin(route*.0018f)*Mathf.Max(0,(bw-width)*.42f);
      GUI.DrawTexture(new Rect((width-bw)*.5f+cameraX+travel,(height-bh)*.5f+cameraY,bw,bh),background,ScaleMode.StretchToFill);
    }else RectColor(new Rect(0,0,width,height),new Color(.22f,.18f,.28f));
    if(!String.IsNullOrEmpty(id)){
      var rig=ShowRig(id);var body=ShowBody(rig,s.emotion);float bob=gait*height*.005f;
      Rect actor;
      if(body!=null){
        float ah=height*.9f,aw=ah*body.width/body.height;
        if(aw>width*.84f){aw=width*.84f;ah=aw*body.height/body.width;}
        float feeling=Mathf.Clamp01(s.emotion_intensity);float actingX=0,actingY=0,actingRoll=0;
        if(!s.reduced_motion){
          if(s.emotion=="anger"){actingX=Mathf.Sin(phase*24)*width*.0025f*feeling;actingRoll=-1.8f*feeling;}
          else if(s.emotion=="fear"){actingX=Mathf.Sin(phase*29)*width*.002f*feeling;actingRoll=Mathf.Sin(phase*18)*.8f*feeling;}
          else if(s.emotion=="laugh"){actingY=-Mathf.Abs(Mathf.Sin(phase*8))*height*.012f*feeling;actingRoll=Mathf.Sin(phase*4)*2.5f*feeling;}
          else if(s.emotion=="surprise"){actingY=-height*.014f*feeling;actingRoll=2*feeling;}
          else if(s.emotion=="sadness"){actingY=height*.012f*feeling;actingRoll=-3*feeling;}
          else if(s.emotion=="disgust")actingRoll=3*feeling;
          else if(s.emotion=="smug")actingRoll=-1.4f*feeling;
        }
        actor=new Rect((width-aw)*.5f+cameraX*.24f+actingX,height-ah-height*.04f+bob+actingY,aw,ah);
        Matrix4x4 saved=GUI.matrix;
        if(!s.reduced_motion)GUIUtility.RotateAroundPivot(gait*.7f+actingRoll,new Vector2(actor.center.x,actor.yMax));
        GUI.DrawTexture(actor,body,ScaleMode.StretchToFill,true);
        if(rig.mouth_frames!=null&&rig.mouth_frames.Length>0){
          float level=program?mouthLevel:0;string resource=rig.mouth_frames[0].resource;
          foreach(var frame in rig.mouth_frames)if(level>=frame.amplitude)resource=frame.resource;
          var mouth=ShowTexture(resource);if(mouth!=null)GUI.DrawTexture(actor,mouth,ScaleMode.StretchToFill,true);
        }
        GUI.matrix=saved;
      }else {actor=new Rect(width*.32f,height*.09f,width*.36f,height*.84f);Artwork(actor,id);}
    }
  }
  void DrawSourceLayer(ArtRuntimeLayerDto layer, float width, float height, float cameraX, float cameraY, float travelRoute) {
    if(layer == null) return;
    var texture = EnsureArtTexture(layer.artifact_id);
    if(texture == null) return;
    float extra = .04f * layer.travel;
    float dw = width * layer.w * (1 + extra), dh = height * layer.h;
    float dx = width * layer.x - width * layer.w * extra * .5f + cameraX * layer.travel + travelRoute * width * .008f * layer.travel;
    float dy = height * layer.y + cameraY * layer.travel;
    GUI.DrawTexture(new Rect(dx, dy, dw, dh), texture, ScaleMode.StretchToFill, true);
  }
  void DrawSourceModeStage(float width, float height, float cameraX, float cameraY, float gait, State s, string id) {
    var layers = artRuntime?.scene?.layers;
    if(layers == null) { if(!program) showNotice="Source scene is missing. Prepare its four paintings in Art Library."; return; }
    float travelRoute = s.reduced_motion ? 0 : Mathf.Sin(route * .0018f);
    foreach(string section in new[] {"D_Sky_Ceiling", "A_Background", "C_Ground_Floor"})
      DrawSourceLayer(Array.Find(layers, layer => layer.section == section), width, height, cameraX, cameraY, travelRoute);
    if(!String.IsNullOrEmpty(id)) {
      var caller = Array.Find(artRuntime.characters ?? Array.Empty<ArtRuntimeCharacterDto>(), c => c.character_id == id);
      var body = caller == null ? null : EnsureArtTexture(caller.artifact_id);
      if(body != null) {
        if(!program && showNotice.StartsWith("Source body is unavailable")) showNotice="";
        float ah=height*.9f, aw=ah*body.width/body.height;
        if(aw>width*.84f){aw=width*.84f;ah=aw*body.height/body.width;}
        float feeling=Mathf.Clamp01(s.emotion_intensity), actingX=0, actingY=0, actingRoll=0;
        if(!s.reduced_motion){
          if(s.emotion=="anger"){actingX=Mathf.Sin(phase*24)*width*.0025f*feeling;actingRoll=-1.8f*feeling;}
          else if(s.emotion=="fear"){actingX=Mathf.Sin(phase*29)*width*.002f*feeling;actingRoll=Mathf.Sin(phase*18)*.8f*feeling;}
          else if(s.emotion=="laugh"){actingY=-Mathf.Abs(Mathf.Sin(phase*8))*height*.012f*feeling;actingRoll=Mathf.Sin(phase*4)*2.5f*feeling;}
          else if(s.emotion=="surprise"){actingY=-height*.014f*feeling;actingRoll=2*feeling;}
          else if(s.emotion=="sadness"){actingY=height*.012f*feeling;actingRoll=-3*feeling;}
          else if(s.emotion=="disgust")actingRoll=3*feeling;
          else if(s.emotion=="smug")actingRoll=-1.4f*feeling;
        }
        var actor=new Rect((width-aw)*.5f+cameraX*.24f+actingX,height-ah-height*.04f+gait*height*.005f+actingY,aw,ah);
        Matrix4x4 saved=GUI.matrix;
        if(!s.reduced_motion)GUIUtility.RotateAroundPivot(gait*.7f+actingRoll,new Vector2(actor.center.x,actor.yMax));
        float blink = !s.reduced_motion && caller.rig != null && caller.rig.blink ? FaceBlink(Time.unscaledTime) : 0;
        DrawRiggedArt(actor, body, caller.rig != null && caller.rig.reviewed ? caller.rig : null, program ? mouthLevel : 0, blink, program ? playingViseme : "REST", s.emotion);
        GUI.matrix=saved;
      } else if(!program) showNotice="Source body is unavailable. Check the selected cutout in Art Library.";
    }
    DrawSourceLayer(Array.Find(layers, layer => layer.section == "B_Foreground_Sides"), width, height, cameraX, cameraY, travelRoute);
  }
}
