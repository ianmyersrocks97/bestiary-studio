Shader "Hidden/Bestiary/SourceFaceRig" {
    Properties { _MainTex ("Source", 2D) = "white" {} }
    SubShader {
        Cull Off ZWrite Off ZTest Always
        Pass {
            CGPROGRAM
            #pragma vertex vert_img
            #pragma fragment frag
            #include "UnityCG.cginc"
            sampler2D _MainTex;
            sampler2D _LeftEyeSprite, _RightEyeSprite, _MouthSprite;
            float4 _Mouth, _LeftEye, _RightEye;
            float4 _EyePose, _EyeSprites;
            float4 _FaceAnchor, _MouthSpriteRegion;
            float _Proximity, _Deformation, _HasMouthSprite;
            float _Level, _Blink, _Gain;

            float horizontalWeight(float x, float4 region) {
                float center = region.x + region.z * .5;
                float distance = abs(x - center) / max(region.z * .85, .0001);
                return 1 - smoothstep(.35, 1, distance);
            }
            float remapVertical(float y, float4 region, float scale) {
                float center = region.y + region.w * .5;
                float supportLo = max(0, region.y - region.w * 2);
                float supportHi = min(1, region.y + region.w * 3);
                float lo = max(supportLo + .0001, center - region.w * scale * .5);
                float hi = min(supportHi - .0001, center + region.w * scale * .5);
                if (y <= supportLo || y >= supportHi) return y;
                if (y < lo) return lerp(supportLo, region.y, (y - supportLo) / max(.0001, lo - supportLo));
                if (y <= hi) return lerp(region.y, region.y + region.w, (y - lo) / max(.0001, hi - lo));
                return lerp(region.y + region.w, supportHi, (y - hi) / max(.0001, supportHi - hi));
            }
            float2 openJaw(float2 p) {
                if (_Mouth.z <= 0 || _Mouth.w <= 0 || _Level <= 0) return p;
                float scale = min(3.5, 1 + _Level * _Gain * horizontalWeight(p.x, _Mouth));
                p.y = remapVertical(p.y, _Mouth, scale);
                return p;
            }
            float2 nearFace(float2 p) {
                if (_Proximity <= 0 || _Deformation <= 0) return p;
                float2 distance = (p - _FaceAnchor.xy) / max(_FaceAnchor.zw, float2(.001, .001));
                float support = 1 - smoothstep(.35, 1, length(distance));
                float scale = 1 + .085 * saturate(_Proximity) * saturate(_Deformation) * support;
                return _FaceAnchor.xy + (p - _FaceAnchor.xy) / scale;
            }
            float2 closeEye(float2 p, float4 eye, float openness, float tilt) {
                if (eye.z <= 0 || eye.w <= 0) return p;
                float weight = horizontalWeight(p.x, eye);
                float scale = max(.08, lerp(1, openness, weight) * (1 - _Blink * .92 * weight));
                p.y = remapVertical(p.y, eye, scale);
                float insideY = 1 - smoothstep(eye.w * .65, eye.w * 1.8, abs(p.y - eye.y - eye.w * .5));
                p.y += tilt * (p.x - eye.x - eye.z * .5) / max(.0001, eye.z) * eye.w * weight * insideY;
                return p;
            }
            fixed4 eyeOverlay(fixed4 baseColor, float2 p, float4 eye, sampler2D sprite, float enabled) {
                if (enabled < .5 || eye.z <= 0 || eye.w <= 0) return baseColor;
                float2 uv = (p - eye.xy) / eye.zw;
                if (uv.x < 0 || uv.x > 1 || uv.y < 0 || uv.y > 1) return baseColor;
                fixed4 pixel = tex2D(sprite, float2(uv.x, 1 - uv.y));
                baseColor.rgb = lerp(baseColor.rgb, pixel.rgb, pixel.a);
                baseColor.a = max(baseColor.a, pixel.a);
                return baseColor;
            }
            fixed4 frag(v2f_img input) : SV_Target {
                float2 facePoint = nearFace(float2(input.uv.x, 1 - input.uv.y));
                float2 p = facePoint;
                p = closeEye(closeEye(openJaw(p), _LeftEye, _EyePose.x, _EyePose.z), _RightEye, _EyePose.y, _EyePose.w);
                fixed4 color = tex2D(_MainTex, float2(p.x, 1 - p.y));
                color = eyeOverlay(color, p, _LeftEye, _LeftEyeSprite, _EyeSprites.x);
                color = eyeOverlay(color, p, _RightEye, _RightEyeSprite, _EyeSprites.y);
                return eyeOverlay(color, facePoint, _MouthSpriteRegion, _MouthSprite, _HasMouthSprite);
            }
            ENDCG
        }
    }
}
