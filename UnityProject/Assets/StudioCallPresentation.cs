using System;
using UnityEngine;

public partial class Studio {
  const float PanelWidth = 960f;
  const float PanelHeight = 1080f;
  static readonly Rect PortraitRect = new Rect(221.25f, 90f, 517.5f, 920f);

  void DrawCallerPanel(State s) {
    var matrix = GUI.matrix;
    try {
      float scale = Mathf.Min(Screen.width / PanelWidth, Screen.height / PanelHeight);
      GUI.matrix = Matrix4x4.TRS(new Vector3((Screen.width-PanelWidth*scale)*.5f,(Screen.height-PanelHeight*scale)*.5f,0), Quaternion.identity, new Vector3(scale, scale, 1));
      RectColor(new Rect(0, 0, PanelWidth, PanelHeight), ink);

      bool connectedCall = connected && s.call_state == "connected" && !String.IsNullOrEmpty(Active(s));
      bool incoming = connected && !String.IsNullOrEmpty(s.pending_character_id);

      string statusText = "";
      if (connectedCall) statusText = "CONNECTED";
      else if (incoming) statusText = "INCOMING CALL";
      else if (!String.IsNullOrEmpty(s.call_state) && s.call_state == "ended") statusText = "ENDED";
      else if (!connected) statusText = "DISCONNECTED";
      else statusText = s.character_call?.status=="preparing"?"PREPARING CALLER":"IDLE";

      string name = connectedCall ? DisplayName(Active(s)) : incoming ? s.pending_character_name ?? "" : "";

      if (connectedCall) {
        DrawSelfieStage(PortraitRect, s, Active(s));
        if(callConnectProgress<1) {
          Color prior=GUI.color;GUI.color=new Color(prior.r,prior.g,prior.b,1-callConnectProgress);
          DrawIncomingPortrait(PortraitRect,s,Active(s));GUI.color=prior;
        }
      } else if (incoming) {
        DrawIncomingPortrait(PortraitRect, s);
      } else {
        RectColor(PortraitRect, new Color(.10f, .06f, .12f));
        Text(PortraitRect, String.IsNullOrEmpty(name) ? "No caller" : name, new GUIStyle(small) { normal = { textColor = cream }, alignment = TextAnchor.MiddleCenter });
      }

      // A rotating GUI group also rotates its clip. Cover that overscan with the
      // stationary panel before drawing its header, status and footer.
      RectColor(new Rect(0, 0, PortraitRect.x, PanelHeight), ink);
      RectColor(new Rect(PortraitRect.xMax, 0, PanelWidth-PortraitRect.xMax, PanelHeight), ink);
      RectColor(new Rect(PortraitRect.x, 0, PortraitRect.width, PortraitRect.y), ink);
      RectColor(new Rect(PortraitRect.x, PortraitRect.yMax, PortraitRect.width, PanelHeight-PortraitRect.yMax), ink);
      var gold=new Color(.914f,.729f,.38f);var purple=new Color(.424f,.208f,.596f);
      RectColor(new Rect(5,5,PanelWidth-10,4),gold);RectColor(new Rect(5,PanelHeight-9,PanelWidth-10,4),gold);
      RectColor(new Rect(5,5,4,PanelHeight-10),gold);RectColor(new Rect(PanelWidth-9,5,4,PanelHeight-10),gold);
      RectColor(new Rect(10,10,PanelWidth-20,3),purple);RectColor(new Rect(10,PanelHeight-13,PanelWidth-20,3),purple);
      Text(new Rect(30, 8, 860, 24), incoming?"MOM INC.  /  INBOUND CALL":"MOM INC.  /  CHARACTER CALL", new GUIStyle(small) { normal = { textColor = gold } });
      Text(new Rect(30, 32, 900, 40), name, new GUIStyle(title) { normal = { textColor = cream }, fontSize = 26, fontStyle = FontStyle.Bold });
      Text(new Rect(24, 110, 180, 80), statusText, new GUIStyle(small) { normal = { textColor = yellow } });
      RectColor(new Rect(0, PanelHeight - 46, PanelWidth, 46), new Color(.10f, .06f, .12f));
      Text(new Rect(30, PanelHeight - 42, 860, 30), statusText, new GUIStyle(small) { normal = { textColor = cream } });
    } finally {
      GUI.matrix = matrix;
      GUI.color = Color.white;
    }
  }

  void DrawIncomingPortrait(Rect video, State s, string incomingId=null) {
    RectColor(video, new Color(.10f, .06f, .12f));
    var caller = FindRuntimeCaller(incomingId??s.pending_character_id);
    var tex = caller != null ? EnsureArtTexture(caller.artifact_id) : null;
    if (tex != null) {
      var cal = CameraCalibration(incomingId??s.pending_character_id);
      var uv = FaceCropUV(cal, tex);
      float size=video.width*.8f;
      var face = new Rect(video.center.x-size*.5f,video.center.y-size*.5f,size,size);
      GUI.BeginGroup(face);
      try {
        float bodyWidth=face.width/uv.width, bodyHeight=face.height/uv.height;
        var body=new Rect(-uv.x*bodyWidth,-(1-uv.y-uv.height)*bodyHeight,bodyWidth,bodyHeight);
        DrawRiggedArt(body,tex,caller.rig != null && caller.rig.reviewed ? caller.rig : null,0,0,"REST","idle");
      } finally { GUI.EndGroup(); }
    } else {
      RectColor(video, new Color(.10f, .06f, .12f));
      Text(video, "Waiting for caller artwork...", new GUIStyle(small) { normal = { textColor = cream }, alignment = TextAnchor.MiddleCenter });
    }
  }

  ArtRuntimeCharacterDto FindRuntimeCaller(string id) {
    if (artRuntime == null || artRuntime.characters == null) return null;
    foreach (var c in artRuntime.characters) {
      if (c.character_id == id) return c;
    }
    return null;
  }

  static Rect FaceCropUV(SelfieCalibration cal, Texture texture) {
    cal.Clamp();
    float[] anchor = cal.face_anchor ?? new[] { 0.5f, 0.35f };
    float[] safe = cal.face_safe_rect ?? new[] { 0.28f, 0.22f, 0.44f, 0.28f };
    float cx = Mathf.Clamp01(anchor[0]);
    float cy = Mathf.Clamp01(anchor[1]);
    float size = Mathf.Min(Mathf.Max(safe[2]*texture.width,safe[3]*texture.height)*1.45f,Mathf.Min(texture.width,texture.height));
    float w=size/texture.width,h=size/texture.height;
    float x0 = Mathf.Clamp(cx-w*.5f,0,1-w);
    float y0 = Mathf.Clamp(cy-h*.5f,0,1-h);
    // source coordinates y from TOP -> UV y = 1 - y - h
    return new Rect(x0, 1f-y0-h, w, h);
  }
}
