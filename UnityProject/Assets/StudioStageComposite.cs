using System;
using System.IO;
using UnityEngine;

[Serializable] public class FootageFilterSettings {
    public bool enabled=true,hud=true;
    public float fisheye=-.18f,fisheye_k2=.02f,fog_max=.32f,tint_strength=.08f,beam=.45f,vignette=.65f,grain=9f,static_noise=5f;
    public int seed=11;
    public float[] tint={150f/255f,190f/255f,150f/255f};
}

// One composed portrait is graded once, including source body, grips and scenery.
// Source PNGs remain untouched. The same surface serves Director and Program.
public sealed class BestiaryStageComposite {
    public RenderTexture Raw {get;private set;}
    public RenderTexture Filtered {get;private set;}
    Material sprite,filter;
    static void Release(UnityEngine.Object item) {if(Application.isPlaying)UnityEngine.Object.Destroy(item);else UnityEngine.Object.DestroyImmediate(item);}
    public bool Ensure(int width,int height) {
        if(sprite==null) {
            var shader=Resources.Load<Shader>("BestiaryStageSprite");
            var grade=Resources.Load<Shader>("BestiaryFootageFilters");
            if(shader==null||grade==null||!shader.isSupported||!grade.isSupported)return false;
            sprite=new Material(shader){hideFlags=HideFlags.HideAndDontSave};
            filter=new Material(grade){hideFlags=HideFlags.HideAndDontSave};
        }
        width=Mathf.Max(16,width);height=Mathf.Max(16,height);
        if(Raw!=null&&Raw.width==width&&Raw.height==height)return true;
        ReleaseTargets();
        Raw=Target(width,height,"Bestiary composed source");
        Filtered=Target(width,height,"Bestiary cursed footage");return true;
    }
    static RenderTexture Target(int w,int h,string name) {
        var rt=new RenderTexture(w,h,0,RenderTextureFormat.ARGB32){name=name,hideFlags=HideFlags.HideAndDontSave,filterMode=FilterMode.Bilinear,wrapMode=TextureWrapMode.Clamp};
        rt.Create();return rt;
    }
    public void Draw(Texture texture,Vector2[] corners,Rect uv,Color color,Matrix4x4 transform) {
        if(texture==null||Raw==null)return;
        RenderTexture.active=Raw;
        GL.PushMatrix();
        try {
            GL.LoadPixelMatrix(0,Raw.width,Raw.height,0);
            sprite.SetTexture("_MainTex",texture);sprite.SetColor("_Color",color);sprite.SetPass(0);
            GL.Begin(GL.QUADS);
            for(int i=0;i<4;i++) {
                GL.TexCoord2(i==0||i==3?uv.xMin:uv.xMax,i<2?uv.yMax:uv.yMin);
                Vector3 p=transform.MultiplyPoint3x4(corners[i]);GL.Vertex3(p.x,p.y,0);
            }
            GL.End();
        } finally {GL.PopMatrix();}
    }
    public Texture Grade(FootageFilterSettings settings,CallLightingDto lighting,bool reducedMotion) {
        if(!settings.enabled)return Raw;
        filter.SetVector("_Fisheye",new Vector4(settings.fisheye,settings.fisheye_k2,0,0));
        var tint=settings.tint;
        filter.SetVector("_Tint",new Vector4(tint!=null&&tint.Length==3?tint[0]:.588f,tint!=null&&tint.Length==3?tint[1]:.745f,tint!=null&&tint.Length==3?tint[2]:.588f,Mathf.Clamp01(settings.tint_strength)));
        var scene=lighting?.tint;
        filter.SetVector("_SceneLight",new Vector4(scene!=null&&scene.Length==3?scene[0]:1,scene!=null&&scene.Length==3?scene[1]:1,scene!=null&&scene.Length==3?scene[2]:1,lighting==null?1:Mathf.Clamp(lighting.exposure,.6f,1.3f)));
        filter.SetVector("_Atmosphere",new Vector4(Mathf.Clamp01(settings.fog_max),Mathf.Clamp01(settings.beam),Mathf.Clamp01(settings.vignette),0));
        filter.SetVector("_Noise",new Vector4(Mathf.Clamp(settings.grain,0,32)/255f,Mathf.Clamp(settings.static_noise,0,32)/255f,settings.seed+(reducedMotion?0:Mathf.Floor(Time.unscaledTime*24)),0));
        var old=RenderTexture.active;
        try {Graphics.Blit(Raw,Filtered,filter);}finally{RenderTexture.active=old;}
        return Filtered;
    }
    void ReleaseTargets() {if(Raw!=null){Raw.Release();Release(Raw);}if(Filtered!=null){Filtered.Release();Release(Filtered);}Raw=Filtered=null;}
    public void Dispose(){ReleaseTargets();if(sprite!=null)Release(sprite);if(filter!=null)Release(filter);sprite=filter=null;}
}

public partial class Studio {
    readonly BestiaryStageComposite stageComposite=new BestiaryStageComposite();
    FootageFilterSettings footageFilters;
    bool composingStage;
    Matrix4x4 stageMatrix=Matrix4x4.identity;
    FootageFilterSettings FootageSettings() {
        if(footageFilters!=null)return footageFilters;
        footageFilters=new FootageFilterSettings();
        try {
            string path=Path.GetFullPath(Path.Combine(Application.dataPath,"..","packages","camera-filters.json"));
            if(File.Exists(path))footageFilters=JsonUtility.FromJson<FootageFilterSettings>(File.ReadAllText(path))??footageFilters;
        } catch(Exception e){Debug.LogWarning("Bestiary footage settings: "+e.Message);}
        return footageFilters;
    }
    void StageTexture(Rect rect,Texture texture,Rect? uv=null) {
        if(!composingStage){if(uv.HasValue)GUI.DrawTextureWithTexCoords(rect,texture,uv.Value,true);else GUI.DrawTexture(rect,texture,ScaleMode.StretchToFill,true);return;}
        StageQuad(texture,new[]{new Vector2(rect.xMin,rect.yMin),new Vector2(rect.xMax,rect.yMin),new Vector2(rect.xMax,rect.yMax),new Vector2(rect.xMin,rect.yMax)},uv??new Rect(0,0,1,1));
    }
    void StageQuad(Texture texture,Vector2[] corners,Rect uv) {stageComposite.Draw(texture,corners,uv,GUI.color,stageMatrix);}
    void StageRotate(float angle,Vector2 pivot) {
        if(!composingStage){GUIUtility.RotateAroundPivot(angle,pivot);return;}
        stageMatrix=stageMatrix*Matrix4x4.Translate(pivot)*Matrix4x4.Rotate(Quaternion.Euler(0,0,angle))*Matrix4x4.Translate(-pivot);
    }
    void DrawFootageHud(float w,float h,State s) {
        if(!FootageSettings().enabled||!FootageSettings().hud||s.call_state!="connected")return;
        float scale=h/1080f;
        var style=new GUIStyle(label){fontSize=Mathf.Max(14,Mathf.RoundToInt(38*scale)),fontStyle=FontStyle.Bold,normal={textColor=new Color(220f/255f,20f/255f,20f/255f)}};
        GUI.Label(new Rect(34*scale,24*scale,w*.5f,65*scale),"● REC",style);
    }
}
