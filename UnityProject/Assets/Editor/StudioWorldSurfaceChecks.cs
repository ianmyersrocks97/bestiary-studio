using System;
using UnityEngine;

public static class StudioWorldSurfaceChecks {
    static Texture2D Solid(Color color) {
        var texture=new Texture2D(2,2,TextureFormat.RGBA32,false);
        texture.SetPixels(new[]{color,color,color,color});texture.Apply();return texture;
    }
    static Color Sample(SelfieWorldSurface world,SelfieCalibration calibration,float angle,Texture bg,Texture sky,Texture ground,int padding=0,float sampleY=.57f) {
        var pose=new SelfiePose {position=new Vector3(0,Mathf.Tan(angle*Mathf.Deg2Rad)*5,-5),distance=5,framing=1};
        var target=world.Render(calibration,pose,0,bg,sky,ground,64,114,padding) as RenderTexture;
        if(target==null)throw new Exception("Painted world shader or render target unavailable.");
        var previous=RenderTexture.active;var pixels=new Texture2D(target.width,target.height,TextureFormat.RGBA32,false);
        try {
            RenderTexture.active=target;pixels.ReadPixels(new Rect(0,0,target.width,target.height),0,0);pixels.Apply();
            return pixels.GetPixel(32+padding,Mathf.RoundToInt(114*sampleY)+padding);
        } finally {RenderTexture.active=previous;UnityEngine.Object.DestroyImmediate(pixels);}
    }
    // Blur contrast via Graphics.Blit(material) on a small RT; no camera geometry, no future parent fields.
    static float Contrast(Texture2D pattern,float blurPixels) {
        var material=new Material(Resources.Load<Shader>("BestiaryWorldSurface")){hideFlags=HideFlags.HideAndDontSave};
        material.mainTexture=pattern;material.SetFloat("_BlurPixels",blurPixels);
        var previous=RenderTexture.active;
        var rt=RenderTexture.GetTemporary(pattern.width,pattern.height,0,RenderTextureFormat.ARGB32);
        try {
            RenderTexture.active=rt;
            Graphics.Blit(pattern,rt,material);
            var pixels=new Texture2D(pattern.width,pattern.height,TextureFormat.RGBA32,false);
            try {
                pixels.ReadPixels(new Rect(0,0,pattern.width,pattern.height),0,0);pixels.Apply();
                float sum=0,sumSq=0;int count=0;
                for(int y=0;y<pattern.height;y++)for(int x=0;x<pattern.width;x++){var c=pixels.GetPixel(x,y);float v=(c.r+c.g+c.b)/3f;sum+=v;sumSq+=v*v;count++;}
                float mean=sum/count;return Mathf.Max(0f,sumSq/count-mean*mean);
            } finally {UnityEngine.Object.DestroyImmediate(pixels);}
        } finally {RenderTexture.active=previous;RenderTexture.ReleaseTemporary(rt);UnityEngine.Object.DestroyImmediate(material);}
    }
    public static void Verify() {
        var world=new SelfieWorldSurface();var c=new SelfieCalibration();
        const float ceilingWidth=45f,roofAspect=265f/22f;
        float roofDepth=SelfieWorldSurface.CeilingDepth(ceilingWidth,roofAspect);
        if(Mathf.Abs(ceilingWidth/roofDepth-roofAspect)>.01f)
            throw new Exception("Interior ceiling must retain source aspect ratio.");
        var tiles=SelfieWorldSurface.SurfaceTileScale();
        if(tiles.x!=1 || tiles.y!=1)throw new Exception("Sky and ground must not repeat toward the horizon.");
        if(!SelfieWorldSurface.HasInteriorCeiling("Interior_001") || !SelfieWorldSurface.HasInteriorCeiling("I-001") || !SelfieWorldSurface.HasInteriorCeiling("Georgian Spa Hotel Room - Bath") || !SelfieWorldSurface.HasInteriorCeiling("Bridge Engineers Workroom - Ironbridge Gorge") || !SelfieWorldSurface.HasInteriorCeiling("London Parliamentary Office") || SelfieWorldSurface.HasInteriorCeiling("L-001") || SelfieWorldSurface.HasInteriorCeiling(null))
            throw new Exception("Only indexed interiors should receive an overhead ceiling.");
        if(!SelfieWorldSurface.HasInteriorCeiling("arbitrary-id","interior") || SelfieWorldSurface.HasInteriorCeiling("Interior_001","exterior")) throw new Exception("Explicit manifest environment must override identity inference.");
        var bg=Solid(Color.green);var sky=Solid(Color.blue);var ground=Solid(Color.red);
        try {
            Color high=Sample(world,c,28,bg,sky,ground);
            Color low=Sample(world,c,-28,bg,sky,ground);
            Color level=Sample(world,c,0,bg,sky,ground);
            Debug.Log("Bestiary world surface samples: high="+high+" low="+low+" level="+level);
            if(high.r<high.g+.5f||high.r<high.b+.5f)throw new Exception("High listening phone must reveal supplied ground behind face.");
            if(low.b<low.r+.5f||low.b<low.g+.5f)throw new Exception("Low listening phone must reveal supplied sky/ceiling behind face.");
            if(level.g<level.r+.5f||level.g<level.b+.5f)throw new Exception("Level phone must reveal the supplied background.");
            var nearGround=Sample(world,c,28,bg,sky,ground,0,.02f);
            if(nearGround.r<.9f)throw new Exception("High phone must show ground through the bottom edge, without a gap.");
            var paddedLevel=Sample(world,c,0,bg,sky,ground,12);
            if(paddedLevel.g<.9f)throw new Exception("Roll overscan must preserve the caller's scenery projection.");
            foreach(float armDistance in new[]{1f,5f,20f}) {
                var phone=new SelfieCameraController();var limits=new SelfieCalibration{normal_distance=armDistance};phone.Reset("above-floor");
                for(int i=0;i<600;i++) {
                    var pose=phone.Tick(limits,"listening",false,1f/30,0,0);
                    if(pose.position.y<limits.FloorHeight+.249f)throw new Exception("Listening phone must remain above the floor.");
                }
            }

            // Blur contrast check: blur0 preserves edge contrast, blur8 reduces it.
            var pattern=new Texture2D(16,16,TextureFormat.RGBA32,false);
            try {
                var pixels=new Color[16*16];
                for(int y=0;y<16;y++)for(int x=0;x<16;x++)pixels[y*16+x]=(x/8==y/8)?Color.white:Color.black;
                pattern.SetPixels(pixels);pattern.Apply();
                float clear=Contrast(pattern,0);float blurred=Contrast(pattern,8);
                Debug.Log("Bestiary world surface blur contrast: clear="+clear+" blurred="+blurred);
                if(clear<.2f)throw new Exception("Blur0 must preserve stripe contrast.");
                if(blurred>=clear*.6f)throw new Exception("Blur8 must visibly reduce edge contrast below blur0.");
            } finally {UnityEngine.Object.DestroyImmediate(pattern);}
            Debug.Log("BESTIARY_WORLD_SURFACE_CHECKS_OK");
        } finally {
            world.Dispose();UnityEngine.Object.DestroyImmediate(bg);UnityEngine.Object.DestroyImmediate(sky);UnityEngine.Object.DestroyImmediate(ground);
        }
    }
}
