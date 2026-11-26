Shader "Hidden/BestiaryStageSprite" {
    Properties {_MainTex("Source pixels",2D)="white"{} _Color("Color",Color)=(1,1,1,1)}
    SubShader {Cull Off ZWrite Off ZTest Always Blend SrcAlpha OneMinusSrcAlpha
        Pass {CGPROGRAM
        #pragma vertex vert
        #pragma fragment frag
        #include "UnityCG.cginc"
        sampler2D _MainTex;float4 _Color;
        struct data {float4 vertex:POSITION;float2 uv:TEXCOORD0;};
        struct output {float4 vertex:SV_POSITION;float2 uv:TEXCOORD0;};
        output vert(data v){output o;o.vertex=UnityObjectToClipPos(v.vertex);o.uv=v.uv;return o;}
        fixed4 frag(output i):SV_Target{return tex2D(_MainTex,i.uv)*_Color;}
        ENDCG}
    }
}
