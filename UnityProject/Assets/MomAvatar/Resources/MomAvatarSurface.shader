// MomAvatar/Surface — shading-lane version (replaces the geometry lane's throwaway minimal shader).
// Works with any mesh that follows docs/mom-avatar/CONTRACT.md and needs NO material properties.
//   colors32.r = regionId, colors32.g = headId, uv0 = stable local 2D coords, real normals, layer 30.
// Two modes, selected by the global keyword MOM_BUFFERS (enabled only by MomAsciiPass while it renders the subject camera):
//   normal   : single target, palette-lit colour (usable by any ordinary camera / the geometry lane's own captures)
//   MOM_BUFFERS: MRT
//       target0 = (linear shading scalar L, coverage 1, eye depth metres, 1)           -- unpremultiplied, subject only
//       target1 = (regionId, headId, uv0.x, uv0.y)                                    -- IDs, never resolved/averaged
Shader "MomAvatar/Surface"
{
    SubShader
    {
        Tags { "RenderType" = "Opaque" "Queue" = "Geometry" }
        Cull Back ZWrite On ZTest LEqual

        Pass
        {
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma target 4.5
            #pragma multi_compile _ MOM_BUFFERS
            #include "UnityCG.cginc"

            struct appdata { float4 vertex : POSITION; float3 normal : NORMAL; float2 uv : TEXCOORD0; float4 color : COLOR; };
            struct v2f
            {
                float4 pos : SV_POSITION;
                float3 wn : TEXCOORD0;
                float3 wp : TEXCOORD1;
                float2 uv : TEXCOORD2;
                nointerpolation float2 ids : TEXCOORD3;
                float eyeZ : TEXCOORD4;
            };

            v2f vert(appdata v)
            {
                v2f o;
                o.pos = UnityObjectToClipPos(v.vertex);
                o.wn = UnityObjectToWorldNormal(v.normal);
                o.wp = mul(unity_ObjectToWorld, v.vertex).xyz;
                o.uv = v.uv;
                o.ids = float2(round(v.color.r * 255.0), round(v.color.g * 255.0));
                o.eyeZ = -UnityObjectToViewPos(v.vertex).z;
                return o;
            }

            float AlbedoOf(int region)
            {
                // linear-light albedo per regionId (0 none,1 skin,2 hair,3 frame,4 lens,5 brows,6 lips,7 mouthInt,8 teeth,9 tongue,10 torso,11 accents,12 eyes)
                float a[13] = { 0.5, 0.80, 0.30, 0.95, 0.04, 0.07, 0.50, 0.02, 0.90, 0.40, 0.55, 0.80, 0.90 };
                return a[clamp(region, 0, 12)];
            }

            float Shade(int region, float3 n, float3 wp, float2 uv)
            {
                // fixed three-point rig in world space (MOM faces -Z, camera on -Z). Deterministic, scene lights ignored.
                float3 key  = normalize(float3(-0.45, 0.60, -0.65));
                float3 fill = normalize(float3(0.70, -0.10, -0.60));
                float3 v = normalize(_WorldSpaceCameraPos - wp);
                float albedo = AlbedoOf(region);
                if (region == 2)
                {
                    // hair strands from stable local uv, plus a sheen band
                    float s = sin(uv.x * 150.0 + sin(uv.y * 13.0) * 3.0) * 0.5 + 0.5;
                    albedo *= 0.62 + 0.38 * s;
                }
                float kd = saturate(dot(n, key) * 0.72 + 0.28);
                float fd = saturate(dot(n, fill) * 0.5 + 0.5);
                float amb = 0.16 + 0.10 * n.y;
                float L = albedo * (amb + 0.95 * kd * kd + 0.22 * fd);
                float3 h = normalize(key + v);
                float ndh = saturate(dot(n, h));
                if (region == 4) L += 0.95 * pow(ndh, 60.0);                         // lens glint
                if (region == 3) L += 0.20 * pow(ndh, 24.0);                         // frame
                if (region == 6) L += 0.35 * pow(ndh, 28.0);                         // lip gloss
                if (region == 2) L += 0.30 * exp(-pow((uv.y - 0.72) * 6.0, 2.0)) * kd; // hair sheen
                // soft rim to keep silhouettes readable inside the shading
                float rim = pow(1.0 - saturate(dot(n, v)), 3.0);
                L += 0.10 * rim * albedo;
                return L;
            }

            struct FragOut { float4 a : SV_Target0;
            #if defined(MOM_BUFFERS)
                float4 b : SV_Target1;
            #endif
            };

            FragOut frag(v2f i)
            {
                FragOut o;
                int region = (int)i.ids.x, head = (int)i.ids.y;
                float3 n = normalize(i.wn);
                float L = Shade(region, n, i.wp, i.uv);
            #if defined(MOM_BUFFERS)
                o.a = float4(L, 1.0, i.eyeZ, 1.0);
                o.b = float4(i.ids.x, i.ids.y, i.uv.x, i.uv.y);
            #else
                float t = saturate(L);
                float3 deep = float3(0.153, 0.078, 0.231), mainc = float3(0.443, 0.220, 0.671), light = float3(0.769, 0.576, 0.949);
                float3 c = t < 0.5 ? lerp(deep, mainc, t * 2.0) : lerp(mainc, light, t * 2.0 - 1.0);
                o.a = float4(c, 1.0);
            #endif
                return o;
            }
            ENDCG
        }
    }
    Fallback Off
}
