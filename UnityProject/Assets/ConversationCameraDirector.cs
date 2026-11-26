using UnityEngine;
public class ConversationCameraDirector {
    public string State="idle";
    bool wasConnected;float connectedFor,reactionFor,cooldown;string lastEmotion="";
    public void Reset(string session) {State="idle";wasConnected=false;connectedFor=reactionFor=cooldown=0;lastEmotion="";}
    public string Tick(bool connected,bool incoming,bool hostSpeaking,bool audioPlaying,string emotion,float dt) {
        dt=SelfieCalibration.Finite(dt,0,0,.1f);cooldown=Mathf.Max(0,cooldown-dt);reactionFor=Mathf.Max(0,reactionFor-dt);
        if(!connected){wasConnected=false;connectedFor=0;reactionFor=0;lastEmotion=emotion;return State=incoming?"incoming":"offline";}
        if(!wasConnected){connectedFor=0;wasConnected=true;lastEmotion=emotion;}
        connectedFor+=dt;
        bool changed=emotion!=lastEmotion;lastEmotion=emotion;
        if(hostSpeaking){reactionFor=0;return State="listening";}
        if(audioPlaying){reactionFor=0;return State="speaking";}
        if(connectedFor<1.5f)return State="connecting";
        if(changed&&cooldown<=0&&!string.IsNullOrEmpty(emotion)&&emotion!="idle"&&emotion!="neutral"&&emotion!="listen") {reactionFor=.65f;cooldown=8;}
        return State=reactionFor>0?"reaction":"idle";
    }
}
