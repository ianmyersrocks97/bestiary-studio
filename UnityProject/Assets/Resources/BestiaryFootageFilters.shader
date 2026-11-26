// Runtime translation of Ian's apply_filters.py: the order and default constants
// match the supplied script. Grain uses a seeded GPU Gaussian instead of PCG64.
Shader "Hidden/BestiaryFootageFilters" {
    Properties {_MainTex("Composited pixels",2D)="white"{}}
    SubShader {Cull Off ZWrite Off ZTest Always
        Pass {CGPROGRAM
        #pragma vertex vert_img
        #pragma fragment frag
        #pragma target 3.5
        #include "UnityCG.cginc"
        sampler2D _MainTex;float4 _MainTex_TexelSize;
        float4 _Fisheye,_Tint,_SceneLight,_Atmosphere,_Noise;
        float Hash(float2 p){
            uint2 q=uint2(p);uint v=q.x*1597334677u^q.y*3812015801u;
            v^=v>>16;v*=2246822519u;v^=v>>13;v*=3266489917u;v^=v>>16;
            return (v&0x00ffffffu)/16777216.;
        }
        float Gaussian(float2 p){return sqrt(-2*log(max(.00001,Hash(p))))*cos(6.2831853*Hash(p+float2(43.17,91.7)));}
        float2 Reflect(float2 uv){return 1-abs(frac(uv*.5)*2-1);}
        fixed4 frag(v2f_img i):SV_Target {
            // 1. Full rectangular barrel remap, never a circular lens mask.
            float2 n=i.uv*2-1;float r2=dot(n,n);
            float2 uv=.5+n*.5*(1+_Fisheye.x*r2+_Fisheye.y*r2*r2);
            // Mirror extension, as scipy map_coordinates(mode="reflect").
            float3 a=tex2D(_MainTex,Reflect(uv)).rgb;
            #ifndef UNITY_COLORSPACE_GAMMA
                a=LinearToGammaSpace(a);
            #endif
            a*=_SceneLight.rgb*_SceneLight.a;
            float fromTop=1-i.uv.y;
            // 2. Far/top haze.
            float fog=_Atmosphere.x*pow(1-fromTop,1.5);
            a=lerp(a,float3(200,205,195)/255.,fog);
            // 3. Supplied tint.
            a=lerp(a,_Tint.rgb,_Tint.a);
            // 4. Cursed Footage: channel-mean desaturation and lifted blacks.
            a=.65*a+.35*dot(a,1./3.);
            a=a*.92+16./255.;
            // 5. Camera flashlight and the vignette caused by its falloff.
            float2 beamPosition=float2(n.x,(fromTop-.46)*2);
            float radius=length(beamPosition);
            float beam=1+_Atmosphere.y*exp(-pow(radius/.5,2));
            float fall=1-_Atmosphere.z*pow(saturate((radius-.35)/.65),1.5);
            a*=beam*fall;
            // 6. Gaussian film grain, stronger in shadows; static and scanlines.
            float2 pixel=floor(float2(i.uv.x,fromTop)*_MainTex_TexelSize.zw);
            float2 seed=pixel+float2(_Noise.z*19.37,_Noise.z*7.71);
            float lum=dot(a,1./3.);
            float3 grain=float3(Gaussian(seed),Gaussian(seed+31.7),Gaussian(seed+79.2));
            float3 noise=float3(Gaussian(seed+137.1),Gaussian(seed+191.4),Gaussian(seed+277.8));
            a+=grain*_Noise.x*(1.15-.5*lum)+noise*_Noise.y;
            a*=fmod(pixel.y,2)<1?1:.96;
            a=saturate(a);
            #ifndef UNITY_COLORSPACE_GAMMA
                a=GammaToLinearSpace(a);
            #endif
            return float4(a,1);
            // 7. The red dot and REC-only HUD is drawn after this pass.
        }
        ENDCG}
    }
}
