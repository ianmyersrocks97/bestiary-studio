using System;
using System.Reflection;
using System.IO;
using UnityEngine;

public static class StudioStageCompositeChecks {
    static Texture2D Read(RenderTexture target) {
        var old=RenderTexture.active;var result=new Texture2D(target.width,target.height,TextureFormat.RGBA32,false);
        try {RenderTexture.active=target;result.ReadPixels(new Rect(0,0,target.width,target.height),0,0);result.Apply();return result;}
        finally {RenderTexture.active=old;}
    }
    static void Near(Color actual,Color expected,float tolerance,string message) {
        if(Mathf.Max(Mathf.Abs(actual.r-expected.r),Mathf.Abs(actual.g-expected.g),Mathf.Abs(actual.b-expected.b))>tolerance)
            throw new Exception(message+" actual="+actual+" expected="+expected);
    }
    static Color Reference(Color input,int x,int y,int width,int height,FootageFilterSettings settings) {
        float fromTop=1-(y+.5f)/height;
        Color a=Color.Lerp(input,new Color(200f/255,205f/255,195f/255),settings.fog_max*Mathf.Pow(1-fromTop,1.5f));
        a=Color.Lerp(a,new Color(settings.tint[0],settings.tint[1],settings.tint[2]),settings.tint_strength);
        float mean=(a.r+a.g+a.b)/3;
        a=(a*.65f+new Color(mean,mean,mean)*.35f)*.92f+new Color(16f/255,16f/255,16f/255);
        float r=new Vector2((x+.5f)/width*2-1,(fromTop-.46f)*2).magnitude;
        a*=(1+settings.beam*Mathf.Exp(-Mathf.Pow(r/.5f,2)))*(1-settings.vignette*Mathf.Pow(Mathf.Clamp01((r-.35f)/.65f),1.5f));
        a*=((height-1-y)%2==0)?1:.96f;
        return new Color(Mathf.Clamp01(a.r),Mathf.Clamp01(a.g),Mathf.Clamp01(a.b),1);
    }
    public static void Verify() {
        var composite=new BestiaryStageComposite();var tile=new Texture2D(2,2,TextureFormat.RGBA32,false);
        var old=RenderTexture.active;
        try {
            if(!composite.Ensure(64,114))throw new Exception("Stage composite shaders are unavailable or unsupported.");
            tile.filterMode=FilterMode.Point;tile.SetPixels(new[]{Color.blue,Color.yellow,Color.red,Color.green});tile.Apply();
            RenderTexture.active=composite.Raw;GL.Clear(true,true,Color.black);
            composite.Draw(tile,new[]{new Vector2(0,0),new Vector2(64,0),new Vector2(64,114),new Vector2(0,114)},new Rect(0,0,1,1),Color.white,Matrix4x4.identity);
            var pixels=Read(composite.Raw);
            try {
                Near(pixels.GetPixel(8,100),Color.red,.02f,"Compositor flipped the source top-left.");
                Near(pixels.GetPixel(56,100),Color.green,.02f,"Compositor flipped the source top-right.");
                Near(pixels.GetPixel(8,8),Color.blue,.02f,"Compositor flipped the source bottom-left.");
            } finally {UnityEngine.Object.DestroyImmediate(pixels);}
            Color supplied=new Color(.25f,.45f,.65f,1);
            tile.SetPixels(new[]{supplied,supplied,supplied,supplied});tile.Apply();Graphics.Blit(tile,composite.Raw);
            var settings=new FootageFilterSettings{grain=0,static_noise=0};
            composite.Grade(settings,null,true);pixels=Read(composite.Filtered);
            try {
                foreach(var sample in new[]{new Vector2Int(2,2),new Vector2Int(31,52),new Vector2Int(55,102)}) {
                    var actual=pixels.GetPixel(sample.x,sample.y);
                    Near(actual,Reference(supplied,sample.x,sample.y,64,114,settings),.025f,"Filter stack differs from supplied script order/constants.");
                    if(actual.a<.99f||actual.maxColorComponent<.05f)throw new Exception("Filter must cover the rectangular frame without a black circular mask.");
                }
            } finally {UnityEngine.Object.DestroyImmediate(pixels);}
            // A trigonometric float hash produced patterned colored bands on
            // the real D3D11 frame. Check noise variance and adjacent correlation.
            settings.fog_max=settings.tint_strength=settings.beam=settings.vignette=0;
            composite.Grade(settings,null,true);pixels=Read(composite.Filtered);var baseline=pixels.GetPixels();UnityEngine.Object.DestroyImmediate(pixels);
            settings.grain=9;settings.static_noise=5;composite.Grade(settings,null,true);pixels=Read(composite.Filtered);
            try {
                var noisy=pixels.GetPixels();float sum=0,sumSq=0,across=0,down=0;int count=0;
                for(int y=0;y<113;y++)for(int x=0;x<63;x++) {
                    int i=y*64+x;float d=noisy[i].r-baseline[i].r;
                    sum+=d;sumSq+=d*d;across+=d*(noisy[i+1].r-baseline[i+1].r);down+=d*(noisy[i+64].r-baseline[i+64].r);count++;
                }
                float mean=sum/count,variance=sumSq/count-mean*mean;
                if(Mathf.Abs(mean)>.01f||variance<.0004f||variance>.004f||Mathf.Abs(across/count-mean*mean)/variance>.2f||Mathf.Abs(down/count-mean*mean)/variance>.2f)
                    throw new Exception("Film grain must be restrained and uncorrelated rather than repeating bands: mean="+mean+" variance="+variance);
            } finally {UnityEngine.Object.DestroyImmediate(pixels);}
            settings.enabled=false;
            if(composite.Grade(settings,null,true)!=composite.Raw)throw new Exception("Filter bypass must return the original composed stage.");
            var hand=new Vector2(300,400);var grip=new Vector2(.22f,.78f);
            foreach(float scale in new[]{.5f,1,4})foreach(float roll in new[]{-17f,0,23}) {
                var rect=Studio.GripRect(hand,grip,100*scale,80*scale);
                var pivot=new Vector2(rect.x+grip.x*rect.width,rect.y+grip.y*rect.height);
                var rotate=Matrix4x4.Translate(hand)*Matrix4x4.Rotate(Quaternion.Euler(0,0,roll))*Matrix4x4.Translate(-hand);
                if(Vector2.Distance(rotate.MultiplyPoint3x4(pivot),hand)>.001f)throw new Exception("Prop grip drifts away from the hand during scale/rotation.");
            }
            if(SelfieWorldSurface.CurvedBackdropVertex(.5f,0,1.4f).z!=0||SelfieWorldSurface.CurvedBackdropVertex(0,0,1.4f).z>=-1)
                throw new Exception("Backdrop edges must wrap toward the phone with an unchanged central plane.");
            foreach(int side in new[]{-1,1}) {
                var rail=SelfieWorldSurface.RailCorners(2,4,6,-3,.25f,side);
                if(rail[2].y!=-3||rail[3].y!=-3||rail[1].z<rail[0].z+3.5f||Mathf.Abs(rail[1].x)>=Mathf.Abs(rail[0].x))throw new Exception("Scenery rail must converge into the scene with both bottom corners on the floor.");
                var uv=SelfieWorldSurface.RailSourceUV(new Rect(0,0,1,1),side<0);
                if(uv[0].x!=(side<0?0:1)||uv[1].x!=(side<0?1:0))throw new Exception("Left and right side art must keep their original orientation without mirroring.");
            }
            var world=new SelfieWorldSurface();
            try {
                world.Render(new SelfieCalibration(),new SelfiePose{position=new Vector3(0,0,-5),framing=1.9f},0,tile,tile,tile,64,114,0,true,tile);
                foreach(string field in new[]{"skyMaterial","ceilingMaterial","floorMaterial"}) {
                    var mat=(Material)typeof(SelfieWorldSurface).GetField(field,BindingFlags.Instance|BindingFlags.NonPublic).GetValue(world);
                    if(mat.GetFloat("_BlurPixels")!=0)throw new Exception(field+" must stay sharp at the strongest phone depth blur.");
                }
            } finally {world.Dispose();}
            var board=new Texture2D(2,2,TextureFormat.RGBA32,false);
            Texture2D cutout=null;
            try {
                var path=Path.GetFullPath(Path.Combine(Application.dataPath,"..","..","assets","bestiary","locations","scene_0e2942219daa","B_Foreground_Sides.png"));
                if(!ImageConversion.LoadImage(board,File.ReadAllBytes(path)))throw new Exception("Side-art regression source could not load.");
                cutout=BestiarySideMatte.Create(board,true);
                if(cutout==null||cutout.GetPixel(180,board.height-1-35).a>.01f||cutout.GetPixel(12,board.height-1-12).a>.01f)
                    throw new Exception("Generic side layer must remove its sky and printed B heading.");
                if(cutout.GetPixel(235,board.height-1-40).a<.99f||cutout.GetPixel(80,board.height-1-50).a<.99f)
                    throw new Exception("Connected sky removal must preserve the source column and stone lion.");
            } finally {if(cutout!=null)UnityEngine.Object.DestroyImmediate(cutout);UnityEngine.Object.DestroyImmediate(board);}
            Debug.Log("BESTIARY_STAGE_COMPOSITE_CHECKS_OK: source orientation, supplied grading, grip pivot, curved backdrop, grounded rails and sharp roof/floor");
        } finally {RenderTexture.active=old;composite.Dispose();UnityEngine.Object.DestroyImmediate(tile);}
    }
}
