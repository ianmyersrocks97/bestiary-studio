using System.Collections.Generic;
using UnityEngine;

// Remove only connected sky/paper around outlined foreground drawings. Source
// files and their provenance stay unchanged; this is a cached render-time matte.
public static class BestiarySideMatte {
    static bool Background(Color32 p) {
        if(p.a<16)return true;
        bool sky=p.b>70&&p.b>p.r+12&&p.b>=p.g+2;
        int hi=Mathf.Max(p.r,p.g,p.b),lo=Mathf.Min(p.r,p.g,p.b);
        bool paper=p.r>150&&p.g>145&&p.b>120&&hi-lo<95;
        return sky||paper;
    }
    public static Texture2D Create(Texture source,bool keepReadable=false) {
        // These six legacy layers are full portrait scene photos, without
        // separate side cutouts. Their original scene remains in A, not a rail.
        if(source==null||(float)source.width/source.height<2.2f)return null;
        int w=source.width,h=source.height;var prior=RenderTexture.active;
        var rt=RenderTexture.GetTemporary(w,h,0,RenderTextureFormat.ARGB32);
        var result=new Texture2D(w,h,TextureFormat.RGBA32,false){name="Foreground-only side artwork",filterMode=FilterMode.Bilinear,wrapMode=TextureWrapMode.Clamp};
        try {Graphics.Blit(source,rt);RenderTexture.active=rt;result.ReadPixels(new Rect(0,0,w,h),0,0);result.Apply();}
        finally {RenderTexture.active=prior;RenderTexture.ReleaseTemporary(rt);}
        var pixels=result.GetPixels32();var queued=new bool[pixels.Length];var queue=new Queue<int>();
        int badge=Mathf.Min(h,Mathf.RoundToInt(w*.12f)),yellow=0,white=0;
        for(int y=0;y<badge;y++)for(int x=0;x<badge;x++) {
            var p=pixels[(h-1-y)*w+x];if(p.a>240&&p.r>190&&p.g>140&&p.b<100)yellow++;
        }
        for(int y=0;y<Mathf.Min(h,w*.055f);y++)for(int x=Mathf.RoundToInt(w*.15f);x<w*.60f;x++) {
            var p=pixels[(h-1-y)*w+x];if(p.a>240&&p.r>220&&p.g>220&&p.b>210)white++;
        }
        bool heading=yellow>badge*badge*.08f&&white>w*w*.004f;
        if(heading)for(int y=0;y<Mathf.Min(h,badge);y++)for(int x=0;x<Mathf.Min(w,Mathf.RoundToInt(w*.65f));x++) {
            if(x<badge||y<w*.075f){int i=(h-1-y)*w+x;var p=pixels[i];p.a=0;pixels[i]=p;}
        }
        System.Action<int> seed=i=>{if(!queued[i]&&Background(pixels[i])){queued[i]=true;queue.Enqueue(i);}};
        for(int i=0;i<pixels.Length;i++)if(pixels[i].a<16)seed(i);
        // The central top/bottom sky gap is the safe seed when a board is opaque.
        // Never seed the outer corners: a cropped side column may touch them.
        for(int x=Mathf.RoundToInt(w*.35f);x<w*.65f;x++){seed(x);seed((h-1)*w+x);}
        while(queue.Count>0) {
            int i=queue.Dequeue(),x=i%w,y=i/w;var p=pixels[i];p.a=0;pixels[i]=p;
            if(x>0)seed(i-1);if(x<w-1)seed(i+1);if(y>0)seed(i-w);if(y<h-1)seed(i+w);
        }
        result.SetPixels32(pixels);result.Apply(false,!keepReadable);return result;
    }
}
