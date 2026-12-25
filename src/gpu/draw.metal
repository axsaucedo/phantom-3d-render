// Which triangle each sample sees, and what a surface is like there. src/draw does the same in 64 bits. A FAULT with its name becomes true or false before this is compiled.
#include <metal_stdlib>
using namespace metal;

// As in pack.rs. Places in a tile are counted from the block that was packed, and those in a triangle from a sample near it.
struct Tile { float2 from; float least, most; float2 scale, shift; uint2 origin; uint wide, normals; };
// The planes give the depth and the share of each corner. Behind them stand the two numbers of that sample.
struct Tri { float4 depth, a, b, c, face, right, top; uint4 ids; };
struct Tex { uint4 where, kind; float4 turn; float2 offset, none; };
struct Part { float2 alpha; float least, bumps; uint4 first; Tex base, normal; };
struct Bend { float4 normal, tangent; };
enum { THERE = 1, SIXTEEN = 2, NEAREST = 4, UV = 8, BROKEN = 16 };

#define SCENE constant Tile &tile [[buffer(0)]], device const Tri *tris [[buffer(1)]], device const Part *parts [[buffer(2)]], device const float2 *uv [[buffer(3)]], \
    device const float4 *colors [[buffer(4)]], device const uint *texels [[buffer(5)]], device const Bend *bends [[buffer(6)]]

struct Corner { float4 at [[position]]; uint number [[flat]]; };

vertex Corner corner(uint i [[vertex_id]], constant Tile &tile [[buffer(0)]], device const float2 *corners [[buffer(7)]], device const uint *numbers [[buffer(8)]]) {
    // A viewport that starts outside the tile would draw triangles where they are not, so the corners move.
    return { float4(corners[i] * tile.scale + tile.shift, 0.5, 1), numbers[i / 3] };
}

static float3 shares(device const Tri &t, float3 at) {
    float3 share = float3(dot(t.a.xyz, at), dot(t.b.xyz, at), dot(t.c.xyz, at));
    return share / (share.x + share.y + share.z);
}

// Mixes by differences, so that three corners that are equal give just their value. Shares only add up to 1 within a rounding.
template <typename T> static T mixed(T a, T b, T c, float3 share) {
#pragma METAL fp math_mode(safe)
    return a + (share.y * (b - a) + share.z * (c - a));
}

static int wrapped(int i, int n, uint way) {
    if (way == 2) return clamp(i, 0, n - 1);
    int all = way == 1 ? 2 * n : n;
    i %= all;
    i += i < 0 ? all : 0;
    return i < n ? i : 2 * n - 1 - i;
}

// As the file has it: whole numbers up to 255 or 65535.
static float4 get(device const uint *texels, device const Tex &t, int x, int y) {
    uint at = uint(wrapped(y, t.where.z, t.kind.z)) * t.where.y + uint(wrapped(x, t.where.y, t.kind.y));
    if (t.kind.x & SIXTEEN) {
        uint2 w = uint2(texels[t.where.x + at * 2], texels[t.where.x + at * 2 + 1]);
        return float4(w.x & 0xffff, w.x >> 16, w.y & 0xffff, w.y >> 16);
    }
    uint w = texels[t.where.x + at];
    return float4(w & 255, (w >> 8) & 255, (w >> 16) & 255, w >> 24);
}

static float most(device const Tex &t) { return t.kind.x & SIXTEEN ? 65535 : 255; }

// The value of a texture, up to `most`. One that is broken counts as white, as in src/draw/texture.rs.
static float4 texel(device const uint *texels, device const float2 *uv, device const Tex &t, uint3 c, float3 share) {
#pragma METAL fp math_mode(safe)
    if (!(t.kind.x & THERE) || t.kind.x & BROKEN) return most(t);
    float2 at = 0;
    if (t.kind.x & UV) {
        float2 a = uv[t.where.w + c.x], b = uv[t.where.w + c.y], d = uv[t.where.w + c.z];
        // Far from 0 there are no digits left for the place in the picture. Whole turns go away first, two at a time for a mirror.
        float4 far = t.turn * a.xyxy, lost = fma(t.turn, a.xyxy, -far);
        far -= select(2 * floor(far / 2), 0, t.kind.yyzz == 2);
        float2 on = share.y * (b - a) + share.z * (d - a);
        at = (far.xz + far.yw) + (lost.xz + lost.yw) + float2(dot(t.turn.xy, on), dot(t.turn.zw, on));
    }
    at += t.offset;
    at -= select(2 * floor(at / 2), 0, t.kind.yz == 2);
    at *= float2(t.where.yz);
    if (t.kind.x & NEAREST) return get(texels, t, int(floor(at.x)), int(floor(at.y)));
    at -= 0.5;
    float2 whole = floor(at), part = at - whole;
    int x = int(whole.x), y = int(whole.y);
    float4 top = get(texels, t, x, y), low = get(texels, t, x, y + 1);
    top += (get(texels, t, x + 1, y) - top) * part.x;
    low += (get(texels, t, x + 1, y + 1) - low) * part.x;
    return top + (low - top) * part.y;
}

// Is this alpha below the limit? The software renderer multiplies in 64 bits and rounds once, so that 0.7 x 0.5 is not below 0.35. Here a pair of numbers
// holds what one of 32 bits loses.
static bool cut(device const Part &part, float corner, float texel, float whole) {
#pragma METAL fp math_mode(safe)
    float2 out = float2(texel / whole, 0);
    out.y = fma(-out.x, whole, texel) / whole;
    for (float2 by : { float2(corner, 0), part.alpha }) {
        float high = out.x * by.x;
        out = float2(high, fma(out.x, by.x, -high) + (out.x * by.y + out.y * by.x));
    }
    return out.x + out.y < part.least;
}

// The number of the triangle from 1 on, and the bits of its depth.
struct Hit { uint2 seen [[color(0)]]; float depth [[depth(any)]]; };

fragment Hit fill(Corner in [[stage_in]], SCENE) {
    device const Tri &t = tris[in.number];
    float3 at = float3(in.at.xy + tile.from - float2(t.depth.w, t.a.w), 1);
    float depth = dot(t.depth.xyz, at);
    if (!(depth >= tile.least && depth <= tile.most)) discard_fragment();
    device const Part &part = parts[t.ids.w];
    // One with a broken texture stays, so that the kernel finds it if nothing hides it.
    if (part.least >= 0 && !(part.base.kind.x & BROKEN) && !FAULT(cutoff)) {
        uint3 c = t.ids.xyz - part.first.z;
        float3 share = shares(t, at);
        float corner = part.first.y ? mixed(colors[part.first.x + c.x].w, colors[part.first.x + c.y].w, colors[part.first.x + c.z].w, share) : 1;
        if (cut(part, corner, texel(texels, uv, part.base, c, share).w, most(part.base))) discard_fragment();
    }
    return { uint2(in.number + 1, as_type<uint>(depth)), depth };
}

static void mark(device const Tex &t, device atomic_uint *marks) {
    if (t.kind.x & BROKEN) atomic_store_explicit(&marks[t.kind.w], 1, memory_order_relaxed);
}

static float3 unit(float3 v, float3 other) {
    float l = length(v);
    return l > 0 ? v / l : other;
}

// As `Place::normal`, on the front.
static float3 normal(device const Part *parts, device const float2 *uv, device const uint *texels, device const Bend *bends, device atomic_uint *marks, device const Tri &t, float3 share) {
    device const Bend &p = bends[t.ids.x], &q = bends[t.ids.y], &r = bends[t.ids.z];
    device const Part &part = parts[t.ids.w];
    float3 smooth = mixed(p.normal.xyz, q.normal.xyz, r.normal.xyz, share);
    float3 up = unit(smooth, t.face.xyz);
    if (!(part.normal.kind.x & THERE)) return up;
    // Without normals in the file, its tangents do not count either.
    float3 right = any(smooth != 0) ? mixed(p.tangent.xyz, q.tangent.xyz, r.tangent.xyz, share) : 0;
    float hand = p.tangent.w;
    if (any(right != 0)) {
        right = normalize(right);
    } else {
        right = unit(t.right.xyz - up * dot(up, t.right.xyz), 0);
        if (all(right == 0)) return up;
        hand = dot(cross(up, right), t.top.xyz) < 0 ? -1 : 1;
    }
    mark(part.normal, marks);
    float3 there = (texel(texels, uv, part.normal, t.ids.xyz - part.first.z, share).xyz / most(part.normal) * 2 - 1) * float3(part.bumps, part.bumps, 1);
    return unit(right * there.x + cross(up, right) * hand * there.y + up * there.z, up);
}

// What is asked about the surfaces that are seen. A broken texture is marked only here, where it is known that a sample needs it.
kernel void terms(uint2 at [[thread_position_in_grid]], SCENE, device const uint2 *hits [[buffer(7)]], device packed_float3 *out [[buffer(8)]], device atomic_uint *marks [[buffer(9)]]) {
    at += tile.origin;
    uint i = at.y * tile.wide + at.x, number = hits[i].x;
    if (!number) return;
    device const Tri &t = tris[number - 1];
    if (parts[t.ids.w].least >= 0) mark(parts[t.ids.w].base, marks);
    if (!tile.normals) return;
    float3 share = shares(t, float3(float2(at) + 0.5 + tile.from - float2(t.depth.w, t.a.w), 1));
    out[i] = normal(parts, uv, texels, bends, marks, t, share) * t.face.w;
}
