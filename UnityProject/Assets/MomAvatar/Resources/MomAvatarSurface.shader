// Minimal geometry-lane shader: lambert + soft rim, palette by regionId (vertex colour r). The shading lane replaces this file.
Shader "MomAvatar/Surface"
{
    SubShader
    {
        Tags { "RenderType"="Opaque" "Queue"="Geometry" }
        Pass
        {
            Cull Back
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #include "UnityCG.cginc"

            struct appdata { float4 vertex : POSITION; float3 normal : NORMAL; float4 color : COLOR; };
            struct v2f { float4 pos : SV_POSITION; float3 n : TEXCOORD0; float3 v : TEXCOORD1; nointerpolation float reg : TEXCOORD2; };

            v2f vert(appdata i)
            {
                v2f o;
                o.pos = UnityObjectToClipPos(i.vertex);
                o.n = UnityObjectToWorldNormal(i.normal);
                o.v = _WorldSpaceCameraPos - mul(unity_ObjectToWorld, i.vertex).xyz;
                o.reg = floor(i.color.r * 255.0 + 0.5);
                return o;
            }

            float3 Pal(float r)
            {
                if (r < 1.5) return float3(0.443, 0.220, 0.671);   // skin
                if (r < 2.5) return float3(0.180, 0.098, 0.290);   // hair
                if (r < 3.5) return float3(0.850, 0.720, 0.973);   // glasses frame, pale lilac
                if (r < 4.5) return float3(0.063, 0.043, 0.110);   // lens
                if (r < 5.5) return float3(0.063, 0.043, 0.110);   // brows
                if (r < 6.5) return float3(0.690, 0.440, 0.880);   // lips
                if (r < 7.5) return float3(0.063, 0.043, 0.110);   // mouth interior
                if (r < 8.5) return float3(0.953, 0.902, 1.000);   // teeth
                if (r < 9.5) return float3(0.700, 0.420, 0.820);   // tongue
                if (r < 10.5) return float3(0.230, 0.118, 0.360);  // torso
                if (r < 11.5) return float3(0.768, 0.576, 0.949);  // accents
                return float3(0.768, 0.576, 0.949);                // eyes
            }

            fixed4 frag(v2f i) : SV_Target
            {
                float3 n = normalize(i.n);
                float3 L = normalize(float3(-0.4, 0.6, -0.7));
                float ndl = saturate(dot(n, L));
                float3 c = Pal(i.reg) * (0.42 + 0.78 * ndl);
                float rim = pow(1.0 - saturate(dot(n, normalize(i.v))), 3.0);
                c += float3(0.953, 0.902, 1.0) * rim * 0.30;
                return fixed4(c, 1.0);
            }
            ENDCG
        }
    }
}
