// Hidden/MomAvatar/Composite
//   Pass 0 Preview : Cout = Cavatar(premultiplied) + Cbg * (1 - Aavatar), procedural background fixtures. Alpha out = 1.
//   Pass 1 Bridge  : AvatarRGBA -> output receiver. _Straight = 0 keeps premultiplied, 1 converts once to straight alpha (guarded).
//                    Blend Off so the alpha channel is written exactly.
Shader "Hidden/MomAvatar/Composite"
{
    SubShader
    {
        Cull Off ZWrite Off ZTest Always Blend Off

        CGINCLUDE
        #include "UnityCG.cginc"
        sampler2D _Avatar;
        float4 _Avatar_TexelSize;
        float _BgMode;      // 0 black 1 white 2 grey 3 MOM purple 4 purple gradient 5 checkerboard 6 moving footage
        float _BgTime;
        float _Straight;
        float4 _BgRes;      // width, height

        float Hash21(float2 p) { p = frac(p * float2(123.34, 456.21)); p += dot(p, p + 45.32); return frac(p.x * p.y); }

        float3 Background(float2 uv)
        {
            float2 px = uv * _BgRes.xy;
            if (_BgMode < 0.5) return float3(0, 0, 0);
            if (_BgMode < 1.5) return float3(1, 1, 1);
            if (_BgMode < 2.5) return float3(0.5, 0.5, 0.5);
            if (_BgMode < 3.5) return float3(0x71, 0x38, 0xAB) / 255.0;
            if (_BgMode < 4.5)
            {
                float t = saturate(uv.y * 0.8 + uv.x * 0.2);
                return lerp(float3(0x27, 0x14, 0x3B) / 255.0, float3(0xC4, 0x93, 0xF2) / 255.0, t);
            }
            if (_BgMode < 5.5)
            {
                // detailed checkerboard: 24px squares, 4px sub-checks, hairline grid, hue-shifted rows
                float2 c = floor(px / 24.0);
                float big = fmod(c.x + c.y, 2.0);
                float2 s = floor(fmod(px, 24.0) / 4.0);
                float sub = fmod(s.x + s.y, 2.0);
                float3 a = lerp(float3(0.05, 0.05, 0.08), float3(0.95, 0.95, 0.9), big);
                float3 b = lerp(float3(0.9, 0.3, 0.2), float3(0.2, 0.7, 0.9), big);
                float3 col = lerp(a, b, sub * 0.55);
                float2 g = fmod(px, 24.0);
                if (g.x < 1.0 || g.y < 1.0) col = float3(1, 0.1, 0.6);
                return col;
            }
            // moving footage stand-in: animated bands + drifting blobs + film grain keyed to time
            float t = _BgTime;
            float2 p = uv * float2(3.0, 5.3);
            float v = sin(p.x * 3.0 + t * 1.3) + sin(p.y * 4.0 - t * 0.9) + sin((p.x + p.y) * 2.5 + t * 1.7);
            float3 col = 0.5 + 0.5 * cos(v + float3(0.0, 2.1, 4.2) + t * 0.5);
            float2 bc = float2(0.5 + 0.35 * sin(t * 0.8), 0.5 + 0.3 * cos(t * 0.6));
            col = lerp(col, float3(1.0, 0.9, 0.5), smoothstep(0.18, 0.0, length((uv - bc) * float2(0.56, 1.0))));
            col += (Hash21(floor(px / 2.0) + floor(t * 24.0)) - 0.5) * 0.12;
            return saturate(col);
        }

        struct v2f { float4 pos : SV_POSITION; float2 uv : TEXCOORD0; };
        v2f vert(appdata_img v) { v2f o; o.pos = UnityObjectToClipPos(v.vertex); o.uv = v.texcoord; return o; }
        ENDCG

        Pass
        {
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment fragPreview
            float4 fragPreview(v2f i) : SV_Target
            {
                float4 av = tex2D(_Avatar, i.uv);
                return float4(av.rgb + Background(i.uv) * (1.0 - av.a), 1.0);
            }
            ENDCG
        }
        Pass
        {
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment fragBridge
            float4 fragBridge(v2f i) : SV_Target
            {
                float4 av = tex2D(_Avatar, i.uv);
                if (_Straight > 0.5) av.rgb = av.a > 1e-4 ? saturate(av.rgb / av.a) : float3(0, 0, 0);
                return av;
            }
            ENDCG
        }
    }
}
