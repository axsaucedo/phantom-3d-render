// The surface, texture and light code of src/draw in 32 bits. FAULT(x) and WAY(x) become true or false before this is compiled.
#include <metal_stdlib>
using namespace metal;

struct Look {
    float4 right, up, forward; // right.w is 1 if the view is flat.
    float4 lens; // Half the width and the height of the picture at 1 metre, its size in points.
    float4 more; // Ambient, exposure.
    float4 ground[2]; // Top and bottom.
    uint4 count; // Width of the picture, points along a side of a pixel, lamps.
};
// a, b and c: the plane across from each corner, and the depth of the corner. right.w and top.w: the point that places are counted from.
struct Tri { float4 a, b, c, face, right, top; uint4 ids; };
struct Point { float4 normal, tangent; };
struct Tex {
    uint4 where; // First word, width, height, first uv.
    uint4 kind;  // Flags, wrap of u, wrap of v, number for the sampler.
    float4 turn, offset;
};
struct Part { float4 base, emit, values, cut; uint4 first; Tex tex[5]; };
struct Lamp { float4 place, forward, power, cone; }; // The kind, the range and the two cosines.
enum { THERE = 1, SIXTEEN = 2, NEAREST = 4, UV = 8 };

struct Corner { float4 at [[position]]; uint number [[flat]]; };
struct Shade { float4 base; float3 normal, diffuse, specular, emit, all, place; float metal, rough; };

struct Scene {
    constant Look &look;
    device const Tri *tris;
    device const Point *points;
    device const Part *parts;
    device const float2 *uv;
    device const float4 *colors;
    device const Lamp *lamps;
    device const uint *texels;
    device const float *curve; // The sRGB curve for 8 bits, and then for 16.
#ifdef SAMPLER
    array<texture2d<float>, 127> pictures;
    array<sampler, 9> samplers;
#endif
};

static float3 locate(device const Tri &t, uint2 pixel, thread float &depth) {
    float3 at = float3(float2(pixel) + 0.5 - float2(t.right.w, t.top.w), 1);
    float3 share = float3(dot(t.a.xyz, at), dot(t.b.xyz, at), dot(t.c.xyz, at));
    share /= share.x + share.y + share.z;
    depth = t.a.w + share.y * (t.b.w - t.a.w) + share.z * (t.c.w - t.a.w);
    return share;
}

static int wrapped(int i, int n, uint way) {
    if (way == 2) return clamp(i, 0, n - 1);
    if (way == 1 && !FAULT(mirrored)) {
        i %= 2 * n;
        i += i < 0 ? 2 * n : 0;
        return i < n ? i : 2 * n - 1 - i;
    }
    i %= n;
    return i < 0 ? i + n : i;
}

static float4 get(thread const Scene &s, device const Tex &t, int x, int y, bool color) {
    uint at = uint(wrapped(y, t.where.z, t.kind.z)) * t.where.y + uint(wrapped(x, t.where.y, t.kind.y));
    float4 out;
    if (t.kind.x & SIXTEEN) {
        uint2 w = uint2(s.texels[t.where.x + at * 2], s.texels[t.where.x + at * 2 + 1]);
        uint4 v = uint4(w.x & 0xffff, w.x >> 16, w.y & 0xffff, w.y >> 16);
        out = color ? float4(s.curve[256 + v.x], s.curve[256 + v.y], s.curve[256 + v.z], v.w / 65535.0) : float4(v) / 65535.0;
    } else {
        uint w = s.texels[t.where.x + at];
        uint4 v = uint4(w & 255, (w >> 8) & 255, (w >> 16) & 255, w >> 24);
        out = color ? float4(s.curve[v.x], s.curve[v.y], s.curve[v.z], v.w / 255.0) : float4(v) / 255.0;
    }
    return color && FAULT(swapped) ? out.bgra : out;
}

static float linear(float c) { return c <= 0.04045 ? c / 12.92 : pow((c + 0.055) / 1.055, 2.4); }

static float4 texel(thread const Scene &s, device const Part &part, uint which, uint3 corners, float3 share, bool color) {
#ifdef SAFE_UV
#pragma METAL fp math_mode(safe)
#endif
    device const Tex &t = part.tex[which];
    if (!(t.kind.x & THERE)) return 1;
    float2 at = 0;
    if (t.kind.x & UV) {
        float2 a = s.uv[t.where.w + corners.x], b = s.uv[t.where.w + corners.y], c = s.uv[t.where.w + corners.z];
        if (WAY(naive_uv)) {
            a = share.x * a + share.y * b + share.z * c;
            at = float2(dot(t.turn.xy, a), dot(t.turn.zw, a));
        } else {
            // Far from 0 there are no digits left for the place in the picture. Whole turns go away first, two at a time for a mirror.
            float4 far = t.turn * a.xyxy, lost = fma(t.turn, a.xyxy, -far);
            far -= select(2 * floor(far / 2), 0, t.kind.yyzz == 2);
            float2 d = share.y * (b - a) + share.z * (c - a);
            at = (far.xz + far.yw) + (lost.xz + lost.yw) + float2(dot(t.turn.xy, d), dot(t.turn.zw, d));
        }
    }
    at += t.offset.xy;
    if (!WAY(naive_uv)) at -= select(2 * floor(at / 2), 0, t.kind.yz == 2);
    if (FAULT(upside_down)) at.y = 1 - at.y;
#ifdef SAMPLER
    if (!(t.kind.x & NEAREST)) return s.pictures[t.kind.w].sample(s.samplers[t.kind.y * 3 + t.kind.z], at, level(0));
#endif
    bool early = color && !FAULT(late) && !FAULT(decode);
    at *= float2(t.where.yz);
    if (FAULT(texel)) at.x += 0.01;
    if (t.kind.x & NEAREST) return get(s, t, int(floor(at.x)), int(floor(at.y)), early);
    if (!FAULT(half_texel)) at -= 0.5;
    float2 whole = floor(at), part_of = at - whole;
    int x = int(whole.x), y = int(whole.y);
    float4 top = mix(get(s, t, x, y, early), get(s, t, x + 1, y, early), part_of.x);
    float4 out = mix(top, mix(get(s, t, x, y + 1, early), get(s, t, x + 1, y + 1, early), part_of.x), part_of.y);
    return color && FAULT(late) ? float4(linear(out.x), linear(out.y), linear(out.z), out.w) : out;
}

static float4 base(thread const Scene &s, device const Part &part, uint3 c, float3 share) {
    float4 color = part.first.y ? share.x * s.colors[part.first.x + c.x] + share.y * s.colors[part.first.x + c.y] + share.z * s.colors[part.first.x + c.z] : 1;
    return part.base * color * texel(s, part, 0, c, share, true);
}
