Shader "Hidden/BestiaryWorldSurface" {
    Properties {
        _MainTex ("Supplied painted artwork", 2D) = "white" {}
        _BlurPixels ("Blur radius in pixels", Float) = 0
        _UvInset ("Painted edge inset", Vector) = (0,0,0,0)
        _TileScale ("Ground repetitions", Vector) = (1,1,0,0)
        _FadeTop ("Background sky blend", Float) = 0
    }
    SubShader {
        Tags { "RenderType"="Transparent" "Queue"="Transparent" }
        Cull Off ZWrite On Blend SrcAlpha OneMinusSrcAlpha
        Pass {
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #include "UnityCG.cginc"
            sampler2D _MainTex;
            float4 _MainTex_TexelSize;
            float _BlurPixels;
            float4 _UvInset, _TileScale;
            float _FadeTop;
            fixed4 Paint(float2 uv) { return tex2D(_MainTex,clamp(uv,_UvInset.xy,1-_UvInset.xy)); }
            struct appdata { float4 vertex:POSITION; float2 uv:TEXCOORD0; };
            struct v2f { float4 vertex:SV_POSITION; float2 uv:TEXCOORD0; };
            v2f vert(appdata input) { v2f output; output.vertex=UnityObjectToClipPos(input.vertex); output.uv=input.uv; return output; }
            fixed4 frag(v2f input):SV_Target {
                float2 uv=input.uv;
                if(_TileScale.x>1||_TileScale.y>1)uv=frac(uv*_TileScale.xy);
                uv=lerp(_UvInset.xy,1-_UvInset.xy,uv);
                fixed4 color;
                if(_BlurPixels<=0) {
                    color=Paint(uv);
                } else {
                float2 texel=_MainTex_TexelSize.xy;
                float2 offset=texel*_BlurPixels;
                color=Paint(uv+float2(-offset.x,-offset.y))*.0625;
                color+=Paint(uv+float2(0,-offset.y))*.125;
                color+=Paint(uv+float2(offset.x,-offset.y))*.0625;
                color+=Paint(uv+float2(-offset.x,0))*.125;
                color+=Paint(uv)*.25;
                color+=Paint(uv+float2(offset.x,0))*.125;
                color+=Paint(uv+float2(-offset.x,offset.y))*.0625;
                color+=Paint(uv+float2(0,offset.y))*.125;
                color+=Paint(uv+float2(offset.x,offset.y))*.0625;
                }
                if(_FadeTop>0)color.a*=1-smoothstep(1-_FadeTop,1,input.uv.y);
                clip(color.a-.005); return color;
            }
            ENDCG
        }
    }
}
