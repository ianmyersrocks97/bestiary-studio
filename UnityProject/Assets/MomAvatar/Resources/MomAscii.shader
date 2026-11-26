// Hidden/MomAvatar/Ascii — passes 3..5 of the MOM ASCII pipeline (see docs/mom-avatar/PLAN.md section 6)
//   Pass 0  Analysis : cell-resolution RT. Two texels per cell (slot 0/1 = dominant / second (headId,region) key).
//                      texel = (key = head*16+region or -1, glyphIndex, inkTone, motifCode)
//   Pass 1  Expand   : full-resolution body = continuous opaque purple underfill + glyph ink + protected contours + internal head contours.
//                      Premultiplied by geometric coverage. The final clip is the full-res coverage, never the cell.
//   Pass 2  Outline  : union-of-coverage antialiased dilation: dark band + pale band. Output = premultiplied AvatarRGBA.
// All pixel coordinates derive from uv*size so the shader is independent of D3D render-target flipping.
Shader "Hidden/MomAvatar/Ascii"
{
    SubShader
    {
        Cull Off ZWrite Off ZTest Always Blend Off

        CGINCLUDE
        #include "UnityCG.cginc"

        Texture2D _SubjA;      // (L, coverage, eyeDepth, 1)
        Texture2D _SubjB;      // (region, head, u, v)
        Texture2D _CellTex;    // analysis output
        Texture2D _BodyTex;    // expand output
        Texture2D _GlyphDesc;  // N x 2
        Texture2D _GlyphAtlas; // R8

        float4 _BufSize;       // w, h, cellW, cellH
        float4 _OutSize;       // size of the render target being written
        float4 _Tone;          // toneLo, toneHi, inkGamma, structWeight
        float4 _GlyphInfo;     // glyphCount, zeroIdx, oneIdx, blockIdx
        float4 _AtlasInfo;     // tileW, tileH, pad, columns
        float4 _HeadMotif;     // [head] motif type 0 general 1 pixel 2 binary (index 0 = bust)
        float4 _HeadOut;       // [head] outward sign along uv.x (0 = none)
        float4 _MotifP;        // outwardOnset, pixelGrid, binaryGrid, binaryOnset
        float4 _Contour;       // contourPx, headContourPx, depthEdge, 0
        float4 _OutlineP;      // darkPx, lightPx, 0, 0
        float4 _Deep, _Main, _Light, _Rim, _Ink0;

        struct v2f { float4 pos : SV_POSITION; float2 uv : TEXCOORD0; };
        v2f vert(appdata_img v) { v2f o; o.pos = UnityObjectToClipPos(v.vertex); o.uv = v.texcoord; return o; }

        uint Hash(uint x)
        {
            x ^= x >> 16; x *= 0x7feb352dU; x ^= x >> 15; x *= 0x846ca68bU; x ^= x >> 16; return x;
        }
        float Hash01(int2 p, uint seed) { return Hash(Hash((uint)(p.x + 4096)) ^ Hash((uint)(p.y + 4096) * 2654435761U + seed)) / 4294967295.0; }

        float InkOf(float L)
        {
            float t = saturate((L - _Tone.x) / max(_Tone.y - _Tone.x, 1e-4));
            return pow(t, _Tone.z);
        }
        ENDCG

        // ---------------- Pass 0: analysis ----------------
        Pass
        {
            CGPROGRAM
            #pragma vertex vert
            #pragma target 4.5
            #pragma fragment fragAnalysis
            #define MAXS 192

            float4 fragAnalysis(v2f i) : SV_Target
            {
                int2 texel = int2(floor(i.uv * _OutSize.xy));
                int slot = texel.x & 1;
                int2 cell = int2(texel.x >> 1, texel.y);
                int cw = (int)_BufSize.z, ch = (int)_BufSize.w;
                int2 org = cell * int2(cw, ch);
                int n = min(cw * ch, MAXS);

                // gather covered keys
                float keys[MAXS];
                [loop] for (int s = 0; s < n; s++)
                {
                    int2 p = org + int2(s % cw, s / cw);
                    float4 a = _SubjA.Load(int3(p, 0));
                    float4 b = _SubjB.Load(int3(p, 0));
                    keys[s] = a.y > 0.5 ? (round(b.y) * 16.0 + round(b.x)) : -1.0;
                }
                // two dominant keys (count, then lower key wins -> deterministic)
                float k0 = -1, k1 = -1; int c0 = 0, c1 = 0;
                [loop] for (int i0 = 0; i0 < n; i0++)
                {
                    float k = keys[i0]; if (k < 0) continue;
                    int c = 0;
                    [loop] for (int j0 = 0; j0 < n; j0++) c += (keys[j0] == k) ? 1 : 0;
                    if (c > c0 || (c == c0 && k < k0)) { c0 = c; k0 = k; }
                }
                [loop] for (int i1 = 0; i1 < n; i1++)
                {
                    float k = keys[i1]; if (k < 0 || k == k0) continue;
                    int c = 0;
                    [loop] for (int j1 = 0; j1 < n; j1++) c += (keys[j1] == k) ? 1 : 0;
                    if (c > c1 || (c == c1 && k < k1)) { c1 = c; k1 = k; }
                }
                float key = slot == 0 ? k0 : k1;
                if (key < 0) return float4(-1, 0, 0, 0);

                // accumulate for that key: ink tone, 2x3 structure grid, mean uv
                float inkSum = 0, cnt = 0, gs[6], gc[6]; float2 uvSum = 0;
                [unroll] for (int q = 0; q < 6; q++) { gs[q] = 0; gc[q] = 0; }
                [loop] for (int s2 = 0; s2 < n; s2++)
                {
                    if (keys[s2] != key) continue;
                    int2 lp = int2(s2 % cw, s2 / cw);
                    int2 p = org + lp;
                    float4 a = _SubjA.Load(int3(p, 0));
                    float4 b = _SubjB.Load(int3(p, 0));
                    float ink = InkOf(a.x);                     // coverage-weighted: sample coverage is 1 here, weights sum = count
                    inkSum += ink; cnt += 1; uvSum += b.zw;
                    int col = lp.x * 2 / cw, row = 2 - (lp.y * 3 / ch);   // row 0 = top of glyph
                    int g = row * 2 + col;
                    gs[g] += ink; gc[g] += 1;
                }
                float tone = inkSum / max(cnt, 1e-4);           // cellTone = sum(cov*lum)/max(sum(cov),eps)
                float2 uvM = uvSum / max(cnt, 1e-4);
                float tgt[6]; float tm = 0;
                [unroll] for (int q2 = 0; q2 < 6; q2++) { tgt[q2] = gc[q2] > 0 ? gs[q2] / gc[q2] : tone; tm += tgt[q2] / 6.0; }

                // tone band: binary search in coverage row of the descriptor
                int N = (int)_GlyphInfo.x;
                int lo = 0, hi = N - 1;
                [loop] for (int it = 0; it < 8; it++)
                {
                    int mid = (lo + hi) >> 1;
                    float cv = _GlyphDesc.Load(int3(mid, 1, 0)).z;
                    if (cv < tone) lo = mid + 1; else hi = mid;
                }
                int best = lo; float bestScore = 1e9;
                [loop] for (int cI = -4; cI < 4; cI++)           // at most 8 candidates
                {
                    int g = clamp(lo + cI, 0, N - 1);
                    float4 d0 = _GlyphDesc.Load(int3(g, 0, 0));
                    float4 d1 = _GlyphDesc.Load(int3(g, 1, 0));
                    float gm = (d0.x + d0.y + d0.z + d0.w + d1.x + d1.y) / 6.0;
                    float pe = abs((tgt[0] - tm) - (d0.x - gm)) + abs((tgt[1] - tm) - (d0.y - gm)) + abs((tgt[2] - tm) - (d0.z - gm))
                             + abs((tgt[3] - tm) - (d0.w - gm)) + abs((tgt[4] - tm) - (d1.x - gm)) + abs((tgt[5] - tm) - (d1.y - gm));
                    float score = abs(d1.z - tone) + _Tone.w * pe / 6.0 + d1.w;
                    if (score < bestScore) { bestScore = score; best = g; }
                }

                // material motifs (seeded from uv0, never time)
                int head = (int)floor(key / 16.0 + 0.001), region = (int)round(key - head * 16.0);
                float motif = _HeadMotif[head], sgn = _HeadOut[head];
                float outw = sgn == 0 ? 0 : saturate((sgn * (uvM.x - 0.5) * 2.0 - _MotifP.x) / max(1.0 - _MotifP.x, 1e-3));
                int code = 0;
                bool surf = (region == 1 || region == 2 || region == 11 || region == 10);
                if (motif > 0.5 && motif < 1.5 && surf && outw > 0)                 // stepped pixel clusters
                {
                    int2 cu = int2(floor(uvM * _MotifP.y));
                    float hv = Hash01(cu, 11U);
                    if (hv < outw * 0.95) { best = (int)_GlyphInfo.w; code = 1; tone = Hash01(cu, 53U); }
                }
                else if (motif > 1.5 && (region == 2 || region == 11) && outw > _MotifP.w)  // restrained binary accents
                {
                    int2 cu = int2(floor(uvM * _MotifP.z));
                    if (Hash01(cu, 23U) < (outw - _MotifP.w) * 2.2)
                    { best = Hash01(cu, 37U) < 0.5 ? (int)_GlyphInfo.y : (int)_GlyphInfo.z; code = 2; }
                }
                return float4(key, best, tone, code);
            }
            ENDCG
        }

        // ---------------- Pass 1: expand ----------------
        Pass
        {
            CGPROGRAM
            #pragma vertex vert
            #pragma target 4.5
            #pragma fragment fragExpand

            int Prio(int r)
            {
                if (r == 4 || r == 7) return 0;
                if (r == 2 || r == 6 || r == 5 || r == 12) return 3;
                if (r == 3) return 4;
                if (r == 11) return 2;
                return 1;
            }

            void Palette(int region, float t, out float3 under, out float3 ink)
            {
                float3 lipU = float3(0.333, 0.125, 0.541), lipI = float3(0.886, 0.659, 1.0);
                under = lerp(_Deep.rgb, _Main.rgb, t * 0.78);
                ink = lerp(_Main.rgb, _Light.rgb, saturate(t * 1.15));
                if (region == 2) { under = lerp(_Deep.rgb, _Main.rgb * 0.8, t * 0.7); ink = lerp(_Main.rgb * 0.9, _Light.rgb, saturate(t * 1.1)); }
                else if (region == 3) { under = lerp(_Light.rgb, _Rim.rgb, 0.45 + 0.4 * t); ink = _Rim.rgb; }
                else if (region == 4) { under = _Ink0.rgb; ink = lerp(_Deep.rgb, _Light.rgb, t); }
                else if (region == 5) { under = _Ink0.rgb; ink = _Deep.rgb; }
                else if (region == 6) { under = lerp(lipU * 0.7, lipU, t); ink = lerp(lipU * 1.5, lipI, t); }
                else if (region == 7) { under = _Ink0.rgb; ink = _Deep.rgb * 0.8; }
                else if (region == 8) { under = _Rim.rgb * 0.92; ink = _Rim.rgb; }
                else if (region == 9) { under = lipU * 0.8; ink = lipI * 0.7; }
                else if (region == 12) { under = _Rim.rgb; ink = _Ink0.rgb; }
                else if (region == 10) { under = lerp(_Deep.rgb, _Main.rgb, t * 0.6); ink = lerp(_Main.rgb * 0.9, _Light.rgb * 0.9, t); }
            }

            float4 fragExpand(v2f i) : SV_Target
            {
                int2 p = int2(floor(i.uv * _OutSize.xy));
                float4 a = _SubjA.Load(int3(p, 0));
                if (a.y < 0.5) return float4(0, 0, 0, 0);
                float4 b = _SubjB.Load(int3(p, 0));
                int region = (int)round(b.x), head = (int)round(b.y);
                float key = head * 16.0 + region;
                int cw = (int)_BufSize.z, ch = (int)_BufSize.w;
                int2 cell = p / int2(cw, ch), lp = p - cell * int2(cw, ch);

                float t = pow(saturate((a.x - _Tone.x) / max(_Tone.y - _Tone.x, 1e-4)), 0.8);
                float3 under, ink; Palette(region, t, under, ink);

                // glyph for the pixel's own (head, region) key
                float4 c0 = _CellTex.Load(int3(cell.x * 2, cell.y, 0));
                float4 c1 = _CellTex.Load(int3(cell.x * 2 + 1, cell.y, 0));
                float4 cd = key == c0.x ? c0 : (key == c1.x ? c1 : float4(-1, 0, 0, 0));
                float3 col = under;
                bool noGlyph = (region == 5 || region == 7 || region == 12 || (region == 4 && t < 0.5));
                if (cd.x >= 0 && !noGlyph)
                {
                    int g = (int)round(cd.y);
                    int gx = lp.x * 8 / cw, gy = lp.y * 12 / ch;
                    int tx = g % (int)_AtlasInfo.w, ty = g / (int)_AtlasInfo.w;
                    float bit = _GlyphAtlas.Load(int3(tx * (int)_AtlasInfo.x + (int)_AtlasInfo.z + gx, ty * (int)_AtlasInfo.y + (int)_AtlasInfo.z + gy, 0)).r;
                    float3 ic = ink;
                    if (cd.w > 1.5) ic = lerp(ink, _Light.rgb, 0.6);              // binary accents: clearer
                    if (cd.w > 0.5 && cd.w < 1.5) { col = lerp(under, ic, 0.35 + 0.65 * cd.z); }  // pixel-cluster block: per-cluster brightness from uv hash
                    else if (bit > 0.5) col = ic;
                }

                // protected contours (pass 4) + internal head separation
                int cr = (int)ceil(max(_Contour.x, _Contour.y));
                bool prot = false, sep = false;
                if (region == 2 || region == 3 || region == 6)
                {
                    [loop] for (int dy = -cr; dy <= cr; dy++) [loop] for (int dx = -cr; dx <= cr; dx++)
                    {
                        if (dx * dx + dy * dy > _Contour.x * _Contour.x) continue;
                        int2 q = clamp(p + int2(dx, dy), int2(0, 0), (int2)_OutSize.xy - 1);
                        float4 qa = _SubjA.Load(int3(q, 0));
                        if (qa.y < 0.5) continue;
                        float4 qb = _SubjB.Load(int3(q, 0));
                        if ((int)round(qb.y) == head && (int)round(qb.x) != region && Prio((int)round(qb.x)) < Prio(region)) prot = true;
                    }
                }
                [loop] for (int ey = -cr; ey <= cr; ey++) [loop] for (int ex = -cr; ex <= cr; ex++)
                {
                    if (ex * ex + ey * ey > _Contour.y * _Contour.y) continue;
                    int2 q = clamp(p + int2(ex, ey), int2(0, 0), (int2)_OutSize.xy - 1);
                    float4 qa = _SubjA.Load(int3(q, 0));
                    if (qa.y < 0.5) continue;
                    float4 qb = _SubjB.Load(int3(q, 0));
                    bool diffHead = (int)round(qb.y) != head;
                    float dz = qa.z - a.z;                      // positive: neighbour farther than me
                    if (diffHead && dz > _Contour.z) sep = true;
                    else if (dz > _Contour.z * 8.0) sep = true; // large same-head depth jump (nose/jaw over neck etc.)
                }
                if (prot || sep) col = _Ink0.rgb;
                return float4(col, 1.0);
            }
            ENDCG
        }

        // ---------------- Pass 2: outline + premultiplied RGBA ----------------
        Pass
        {
            CGPROGRAM
            #pragma vertex vert
            #pragma target 4.5
            #pragma fragment fragOutline

            float4 fragOutline(v2f i) : SV_Target
            {
                int2 p = int2(floor(i.uv * _OutSize.xy));
                float4 body = _BodyTex.Load(int3(p, 0));
                float cov = _SubjA.Load(int3(p, 0)).y > 0.5 ? 1.0 : 0.0;
                float dist = 1e3;
                if (cov > 0.5) dist = 0;
                else
                {
                    int R = (int)ceil(_OutlineP.x + _OutlineP.y + 1.0);
                    [loop] for (int dy = -R; dy <= R; dy++) [loop] for (int dx = -R; dx <= R; dx++)
                    {
                        float d2 = dx * dx + dy * dy;
                        if (d2 >= dist * dist) continue;
                        int2 q = p + int2(dx, dy);
                        if (q.x < 0 || q.y < 0 || q.x >= (int)_OutSize.x || q.y >= (int)_OutSize.y) continue;
                        if (_SubjA.Load(int3(q, 0)).y > 0.5) dist = sqrt(d2);
                    }
                }
                float rd = _OutlineP.x, rt = _OutlineP.x + _OutlineP.y;
                float ad = saturate(rd + 0.5 - dist), ap = saturate(rt + 0.5 - dist);
                float3 dark = _Ink0.rgb, pale = _Rim.rgb;
                float3 under = dark * ad + (1 - ad) * pale * ap;
                float aUnder = ad + (1 - ad) * ap;
                float3 rgb = body.rgb * cov + (1 - cov) * under;
                float a = cov + (1 - cov) * aUnder;
                return float4(rgb, a);
            }
            ENDCG
        }
    }
}
