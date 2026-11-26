using UnityEngine;
using UnityEngine.Rendering;
using System.Collections.Generic;

public struct SelfieSideArt { public Texture texture; public Vector2 size; public Rect uv; public float depth,lateral; public int side; }

// Painted ground and ceiling occupy horizontal surfaces. The same phone camera
// supplies their perspective and the caller projection, with no extra travel.
public sealed class SelfieWorldSurface {
    // Caller art is five world units tall, with the face anchored at the origin.
    public static float FloorHeight(SelfieCalibration c) => c.FloorHeight;
    Camera camera; RenderTexture target;
    GameObject root, background, distantSky, ceiling, floor, leftRail, rightRail;
    Material backgroundMaterial, skyMaterial, ceilingMaterial, floorMaterial, railMaterial;
    Mesh backgroundCurve,leftRailMesh,rightRailMesh;
    float curveDepth=float.NaN;
    Texture sideInput;
    Texture2D sideCutout;
    sealed class SidePanel { public GameObject plane; public Mesh mesh; public Material material; }
    readonly List<SidePanel> authoredSides=new List<SidePanel>();
    int renderedFrame=-1;
    static void Release(Object item) { if(Application.isPlaying)Object.Destroy(item);else Object.DestroyImmediate(item); }
    GameObject Plane(string name,Material material) {
        var plane=GameObject.CreatePrimitive(PrimitiveType.Quad);
        plane.name=name;plane.hideFlags=HideFlags.HideAndDontSave;plane.layer=31;
        plane.transform.SetParent(root.transform,false);Release(plane.GetComponent<Collider>());
        var renderer=plane.GetComponent<MeshRenderer>();renderer.sharedMaterial=material;
        renderer.shadowCastingMode=ShadowCastingMode.Off;renderer.receiveShadows=false;return plane;
    }
    bool Initialize() {
        if(root!=null)return true;
        var shader=Resources.Load<Shader>("BestiaryWorldSurface");if(shader==null)return false;
        root=new GameObject("Bestiary painted world"){hideFlags=HideFlags.HideAndDontSave};root.layer=31;
        var cameraObject=new GameObject("Bestiary phone perspective"){hideFlags=HideFlags.HideAndDontSave};
        cameraObject.transform.SetParent(root.transform,false);camera=cameraObject.AddComponent<Camera>();camera.enabled=false;
        camera.clearFlags=CameraClearFlags.SolidColor;camera.backgroundColor=new Color(.16f,.13f,.20f);
        camera.cullingMask=1<<31;camera.nearClipPlane=.025f;camera.farClipPlane=120;camera.allowHDR=false;camera.allowMSAA=false;
        backgroundMaterial=new Material(shader){hideFlags=HideFlags.HideAndDontSave};
        skyMaterial=new Material(shader){hideFlags=HideFlags.HideAndDontSave};ceilingMaterial=new Material(shader){hideFlags=HideFlags.HideAndDontSave};floorMaterial=new Material(shader){hideFlags=HideFlags.HideAndDontSave};
        distantSky=Plane("Distant supplied sky",skyMaterial);background=Plane("Supplied background",backgroundMaterial);
        backgroundCurve=new Mesh(){name="Curved supplied backdrop",hideFlags=HideFlags.HideAndDontSave};
        background.GetComponent<MeshFilter>().sharedMesh=backgroundCurve;
        railMaterial=new Material(shader){hideFlags=HideFlags.HideAndDontSave};
        leftRail=Plane("Receding left scenery",railMaterial);rightRail=Plane("Receding right scenery",railMaterial);
        leftRailMesh=new Mesh(){name="Left scenery rail",hideFlags=HideFlags.HideAndDontSave};
        rightRailMesh=new Mesh(){name="Right scenery rail",hideFlags=HideFlags.HideAndDontSave};
        leftRail.GetComponent<MeshFilter>().sharedMesh=leftRailMesh;rightRail.GetComponent<MeshFilter>().sharedMesh=rightRailMesh;
        floor=Plane("Supplied ground",floorMaterial);ceiling=Plane("Supplied sky or ceiling overhead",ceilingMaterial);return true;
    }
    // The backdrop curves toward the phone at its edges. Floor and roof remain
    // separate, flat surfaces, so this never bends their horizon or tiles them.
    public static Vector3 CurvedBackdropVertex(float u,float v,float depth) => new Vector3(u-.5f,v-.5f,-depth*Mathf.Pow((u-.5f)*2,2));
    void CurveBackdrop(float depth) {
        if(Mathf.Approximately(curveDepth,depth))return;
        curveDepth=depth;const int segments=24;
        var vertices=new Vector3[(segments+1)*2];var uv=new Vector2[vertices.Length];var triangles=new int[segments*6];
        for(int x=0;x<=segments;x++)for(int y=0;y<2;y++) {
            int i=x*2+y;float u=(float)x/segments;vertices[i]=CurvedBackdropVertex(u,y,depth);uv[i]=new Vector2(u,y);
        }
        for(int x=0;x<segments;x++){int i=x*2,t=x*6;triangles[t]=i;triangles[t+1]=i+1;triangles[t+2]=i+2;triangles[t+3]=i+1;triangles[t+4]=i+3;triangles[t+5]=i+2;}
        backgroundCurve.Clear();backgroundCurve.vertices=vertices;backgroundCurve.uv=uv;backgroundCurve.triangles=triangles;backgroundCurve.RecalculateBounds();
    }
    // Near edges flank the caller; far edges recede almost parallel to the
    // walkway. Both bottom corners stay on the actual ground plane.
    public static Vector3[] RailCorners(float inner,float sourceWidth,float height,float floorY,float nearDepth,int side) {
        const float yaw=65*Mathf.Deg2Rad;
        float nearX=inner+sourceWidth*Mathf.Cos(yaw),farZ=nearDepth+sourceWidth*Mathf.Sin(yaw);
        return new[]{new Vector3(side*nearX,floorY+height,nearDepth),new Vector3(side*inner,floorY+height,farZ),new Vector3(side*inner,floorY,farZ),new Vector3(side*nearX,floorY,nearDepth)};
    }
    public static Vector2[] RailSourceUV(Rect source,bool left) {
        float nearU=left?source.xMin:source.xMax,farU=left?source.xMax:source.xMin;
        return new[]{new Vector2(nearU,source.yMax),new Vector2(farU,source.yMax),new Vector2(farU,source.yMin),new Vector2(nearU,source.yMin)};
    }
    static void Rail(Mesh mesh,Vector3[] corners,Rect source,bool left) {
        mesh.Clear();mesh.vertices=corners;mesh.uv=RailSourceUV(source,left);
        mesh.triangles=new[]{0,1,2,0,2,3};mesh.RecalculateBounds();
    }
    void AuthoredSides(SelfieSideArt[] art,float inner,float floorY) {
        int count=art?.Length??0;
        for(int i=0;i<Mathf.Max(count,authoredSides.Count);i++) {
            if(i>=authoredSides.Count) {
                var material=new Material(backgroundMaterial.shader){hideFlags=HideFlags.HideAndDontSave};
                var panel=new SidePanel{material=material,plane=Plane("Authored side scenery "+i,material),mesh=new Mesh(){hideFlags=HideFlags.HideAndDontSave}};
                panel.plane.GetComponent<MeshFilter>().sharedMesh=panel.mesh;authoredSides.Add(panel);
            }
            var side=authoredSides[i];side.plane.SetActive(i<count&&art[i].texture!=null);
            if(i>=count||art[i].texture==null)continue;
            var item=art[i];side.material.mainTexture=item.texture;side.material.SetFloat("_BlurPixels",0);
            side.material.SetVector("_UvInset",new Vector4(.5f/item.texture.width,.5f/item.texture.height,0,0));
            Rail(side.mesh,RailCorners(inner*item.lateral,item.size.x,item.size.y,floorY,item.depth,item.side),item.uv,item.side<0);
        }
    }
    static void Place(GameObject plane,Vector3 center,float width,float height,bool horizontal=false) {
        plane.transform.localPosition=center;plane.transform.localRotation=horizontal?Quaternion.Euler(90,0,0):Quaternion.identity;
        plane.transform.localScale=new Vector3(width,height,1);
    }
    public static Vector2 CeilingTileCount(float surfaceWidth,float surfaceDepth,float textureAspect,float tileWidth) {
        float width=Mathf.Max(.01f,tileWidth),aspect=Mathf.Max(.01f,textureAspect);
        return new Vector2(Mathf.Max(1,surfaceWidth/width),Mathf.Max(1,surfaceDepth/(width/aspect)));
    }
    // One source image per surface avoids perspective-compressed repeated bands.
    public static Vector2 SurfaceTileScale() => Vector2.one;
    public static float CeilingDepth(float width,float textureAspect) => Mathf.Max(.01f,width/Mathf.Max(.01f,textureAspect));
    // Classify the identities present in the imported manifests. Their source
    // data has no explicit interior flag, so keep named legacy interiors too.
    public static bool HasInteriorCeiling(string canonicalId) {
        if(string.IsNullOrWhiteSpace(canonicalId))return false;
        string id=canonicalId.Trim();
        return id.StartsWith("Interior_",System.StringComparison.OrdinalIgnoreCase)
            || id.StartsWith("I-",System.StringComparison.OrdinalIgnoreCase)
            || id.StartsWith("Bridge Engineers Workroom -",System.StringComparison.OrdinalIgnoreCase)
            || id.StartsWith("Georgian Spa Hotel Room -",System.StringComparison.OrdinalIgnoreCase)
            || string.Equals(id,"London Parliamentary Office",System.StringComparison.OrdinalIgnoreCase);
    }
    public static bool HasInteriorCeiling(string canonicalId,string environment) {
        if(string.Equals(environment,"interior",System.StringComparison.OrdinalIgnoreCase))return true;
        if(string.Equals(environment,"exterior",System.StringComparison.OrdinalIgnoreCase))return false;
        return HasInteriorCeiling(canonicalId);
    }
    public Texture Render(SelfieCalibration c,SelfiePose pose,float route,Texture bg,Texture sky,Texture ground,int width,int height,int padding=0,bool interior=false,Texture sides=null,Vector4? sourceRailUv=null,SelfieSideArt[] sideObjects=null) {
        if(bg==null||sky==null||ground==null||!Initialize())return null;
        width=Mathf.Max(16,width);height=Mathf.Max(16,height);
        int targetWidth=width+padding*2,targetHeight=height+padding*2;
        if(target==null||target.width!=targetWidth||target.height!=targetHeight) {
            if(target!=null){target.Release();Release(target);}
            target=new RenderTexture(targetWidth,targetHeight,24,RenderTextureFormat.ARGB32){name="Bestiary phone scenery",hideFlags=HideFlags.HideAndDontSave,filterMode=FilterMode.Bilinear};
            target.Create();camera.targetTexture=target;renderedFrame=-1;
        }
        backgroundMaterial.mainTexture=bg;skyMaterial.mainTexture=sky;ceilingMaterial.mainTexture=sky;floorMaterial.mainTexture=ground;
        backgroundMaterial.SetVector("_UvInset",new Vector4(Mathf.Min(.2f,3f/bg.width),Mathf.Min(.2f,3f/bg.height),0,0));
        skyMaterial.SetVector("_UvInset",new Vector4(.5f/sky.width,.5f/sky.height,0,0));
        ceilingMaterial.SetVector("_UvInset",new Vector4(.5f/sky.width,.5f/sky.height,0,0));
        floorMaterial.SetVector("_UvInset",new Vector4(.5f/ground.width,.5f/ground.height,0,0));
        backgroundMaterial.SetFloat("_FadeTop",.18f);
        float blur=Mathf.SmoothStep(0,1,Mathf.Clamp01((pose.framing-1)/.9f))*c.depth_blur;
        backgroundMaterial.SetFloat("_BlurPixels",blur);skyMaterial.SetFloat("_BlurPixels",0);ceilingMaterial.SetFloat("_BlurPixels",0);floorMaterial.SetFloat("_BlurPixels",0);
        float worldScale=c.normal_distance/5;
        float span=(c.normal_distance+7*worldScale)*2*Mathf.Tan(c.fov*Mathf.Deg2Rad*.5f);
        float floorY=FloorHeight(c);
        float bgHeight=span*.64f*c.overscan_y/1.6f*c.background_scale,bgWidth=bgHeight*bg.width/bg.height;
        CurveBackdrop(1.4f*worldScale);
        Place(background,new Vector3(0,floorY+bgHeight*.5f,7*worldScale),bgWidth,bgHeight);
        if(sideInput!=sides){if(sideCutout!=null)Release(sideCutout);sideInput=sides;sideCutout=BestiarySideMatte.Create(sides);}
        leftRail.SetActive(sideCutout!=null);rightRail.SetActive(sideCutout!=null);
        float viewHalf=c.normal_distance*Mathf.Tan(c.fov*Mathf.Deg2Rad*.5f)*9f/16f;
        float inner=Mathf.Max(.35f,viewHalf*.45f);
        if(sideCutout!=null) {
            var uv=sourceRailUv??new Vector4(.30f,1,.30f,1);
            float railHeight=6,aspect=(float)sides.width/sides.height;
            railMaterial.mainTexture=sideCutout;railMaterial.SetFloat("_BlurPixels",0);railMaterial.SetVector("_UvInset",new Vector4(.5f/sides.width,.5f/sides.height,0,0));
            Rail(leftRailMesh,RailCorners(inner,railHeight*aspect*uv.x/uv.y,railHeight,floorY,.25f,-1),new Rect(0,0,uv.x,uv.y),true);
            Rail(rightRailMesh,RailCorners(inner,railHeight*aspect*uv.z/uv.w,railHeight,floorY,.25f,1),new Rect(1-uv.z,0,uv.z,uv.w),false);
        }
        AuthoredSides(sideObjects,inner,floorY);
        float skyHeight=span*6;Place(distantSky,new Vector3(0,0,30)*worldScale,skyHeight*sky.width/sky.height,skyHeight);
        float worldWidth=Mathf.Max(45*worldScale,bgWidth*2+c.route_half_length*2)*c.overscan_x/1.65f;
        float floorFront=pose.position.z+.05f,floorEnd=80*worldScale;
        var tiles=SurfaceTileScale();
        floorMaterial.SetVector("_TileScale",new Vector4(tiles.x,tiles.y,0,0));
        // Extend ground up to the phone so downward views have no missing strip.
        // The controller keeps even a low listening phone above this surface.
        Place(floor,new Vector3(0,floorY,(floorEnd+floorFront)*.5f),worldWidth,floorEnd-floorFront,true);
        // Outdoors, the sky is a distant painted backdrop, never a tiled roof.
        // Indoors, one overhead panel keeps the artwork's world-space aspect.
        ceiling.SetActive(interior);
        if(interior) {
            float ceilingDepth=CeilingDepth(worldWidth,(float)sky.width/sky.height);
            ceilingMaterial.SetVector("_TileScale",new Vector4(tiles.x,tiles.y,0,0));
            Place(ceiling,new Vector3(0,3.5f*worldScale,pose.position.z+ceilingDepth*.5f),worldWidth,ceilingDepth,true);
        }
        camera.transform.position=pose.position+Vector3.right*route;
        camera.transform.rotation=Quaternion.LookRotation(pose.target-pose.position,Vector3.up)*Quaternion.Euler(0,0,-pose.roll);
        float renderFov=2*Mathf.Atan(Mathf.Tan(c.fov*Mathf.Deg2Rad*.5f)*targetHeight/height)*Mathf.Rad2Deg;
        camera.fieldOfView=renderFov;camera.aspect=(float)targetWidth/targetHeight;
        camera.farClipPlane=Mathf.Max(120,160*worldScale);
        var projection=Matrix4x4.Perspective(renderFov,camera.aspect,.025f,camera.farClipPlane);
        projection[1,2]=-.14f*height/targetHeight; // Preserve the portrait's 43% face origin through roll overscan.
        camera.projectionMatrix=projection;
        if(Event.current==null||Event.current.type==EventType.Repaint&&renderedFrame!=Time.frameCount){camera.Render();renderedFrame=Time.frameCount;}
        return target;
    }
    public void Dispose() {
        if(target!=null){target.Release();Release(target);}if(root!=null)Release(root);
        if(backgroundMaterial!=null)Release(backgroundMaterial);if(skyMaterial!=null)Release(skyMaterial);if(floorMaterial!=null)Release(floorMaterial);
        if(ceilingMaterial!=null)Release(ceilingMaterial);if(railMaterial!=null)Release(railMaterial);
        if(backgroundCurve!=null)Release(backgroundCurve);if(leftRailMesh!=null)Release(leftRailMesh);if(rightRailMesh!=null)Release(rightRailMesh);
        if(sideCutout!=null)Release(sideCutout);sideInput=sideCutout=null;
        foreach(var side in authoredSides){Release(side.mesh);Release(side.material);}authoredSides.Clear();
    }
}

public partial class Studio {
    readonly SelfieWorldSurface selfieWorldSurface=new SelfieWorldSurface();
    bool DrawSelfieWorld(float width,float height,ArtRuntimeLayerDto bg,ArtRuntimeLayerDto sky,ArtRuntimeLayerDto ground) {
        if(bg==null||sky==null||ground==null)return false;
        int padding=Mathf.CeilToInt(height*.04f+width*.025f);
        var foreground=System.Array.Find(artRuntime.scene.layers,l=>l.section=="B_Foreground_Sides");
        bool composite=artRuntime.scene.foreground==null||artRuntime.scene.foreground.Length==0;
        var preset=System.Array.Find(cameraCatalog?.foreground??System.Array.Empty<SelfieForegroundPreset>(),p=>p.artifact_id==foreground?.artifact_id);
        var railUv=new Vector4(Mathf.Clamp(preset?.left_uv_width??.30f,.1f,.45f),Mathf.Clamp(preset?.left_uv_height??1,.1f,1),Mathf.Clamp(preset?.right_uv_width??.30f,.1f,.45f),Mathf.Clamp(preset?.right_uv_height??1,.1f,1));
        var authored=new List<SelfieSideArt>();
        foreach(var item in artRuntime.scene.foreground??System.Array.Empty<ArtForegroundDto>()) {
            if(item.occlusion!="peripheral")continue;
            var texture=EnsureArtTexture(item.artifact_id);if(texture==null)continue;
            var uv=new Rect(0,0,1,1);
            if(item.intentional_crop&&item.crop!=null&&item.crop.Length>=4){var crop=item.crop;uv=new Rect(crop[0],1-crop[1]-crop[3],crop[2],crop[3]);}
            authored.Add(new SelfieSideArt{texture=texture,size=ForegroundWorldSize(item.world_width,item.world_height,item.scale,(float)texture.width/texture.height),uv=uv,depth=item.depth,side=item.x<0?-1:1,lateral=Mathf.Clamp(Mathf.Abs(item.x)/5.4f,.5f,1.5f)});
        }
        var image=selfieWorldSurface.Render(liveCameraCalibration,selfiePose,selfieWorld.RoutePosition,
            EnsureArtTexture(bg.artifact_id),EnsureArtTexture(sky.artifact_id),EnsureArtTexture(ground.artifact_id),Mathf.CeilToInt(width),Mathf.CeilToInt(height),padding,SelfieWorldSurface.HasInteriorCeiling(artRuntime?.scene?.canonical_id,artRuntime?.scene?.environment),composite&&foreground!=null?EnsureArtTexture(foreground.artifact_id):null,railUv,authored.ToArray());
        if(image==null)return false;StageTexture(new Rect(-padding,-padding,width+padding*2,height+padding*2),image);return true;
    }
}
