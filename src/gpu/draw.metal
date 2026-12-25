// Which triangle each sample sees, and what a surface is like there. src/draw does the same in 64 bits. A FAULT with its name becomes true or false before this is compiled.
#include <metal_stdlib>
using namespace metal;

// As in draw.rs and pack.rs. Places in a tile are counted from the block that was packed, and those in a triangle from a sample near it.
struct Tile {
    float2 from; float least, most; float2 scale, shift; uint2 origin; uint wide, smooth;
    float4 right, up, forward, lens; // Behind the first three: whether the view is flat, the ambient light, and what turns a depth into metres.
    float4 ground, step;             // The light of the first row where nothing is, with the exposure, and what the next row has more.
    uint show, first, lamps, layer, pictures, none[3]; // Which lamps count: from the first up to `lamps`. Behind the marks of the pictures stand the most layers of a sample, and whether they were not as many as counted.
};
// What is filled or lit: the nearest of all, the nearest solid one, or see-through ones from the back. The first of those are counted too.
enum { ALL, SOLID, FIRST, MORE };
enum { UNLIT = 1, BLEND = 2 };
constant uint FINISHED = ~0u; // In place of a number where no layer is left.
// The planes give the depth and the share of each corner. Behind them stand the two numbers of that sample.
struct Tri { float4 depth, a, b, c, face, right, top; uint4 ids; };
struct Tex { uint4 where, kind; float4 turn; float2 offset, none; };
struct Part { float2 alpha; float least, bumps; uint4 first; float4 base, emit, more; Tex tex[5]; };
struct Bend { float4 normal, tangent; };
struct Lamp { float4 place, forward, power, cone; };
enum { THERE = 1, SIXTEEN = 2, NEAREST = 4, UV = 8, BROKEN = 16 };
enum { BASE_MAP, ROUGH_MAP, NORMAL_MAP, OPEN_MAP, EMIT_MAP };
enum { NOTHING, NORMAL, BASE, METAL, ROUGH, DIFFUSE, SPECULAR, EMIT, LIGHT };

struct Scene {
    constant Tile &tile;
    device const Tri *tris;
    device const Part *parts;
    device const float2 *uv;
    device const float4 *colors;
    device const uint *texels;
    device const Bend *bends;
    device const float *curve; // From stored colours to linear light, for 8 bits and then for 16.
    device const Lamp *lamps;
    device atomic_uint *marks;
};
#define INPUTS constant Tile &tile [[buffer(0)]], device const Tri *tris [[buffer(1)]], device const Part *parts [[buffer(2)]], device const float2 *uv [[buffer(3)]], device const float4 *colors [[buffer(4)]], \
    device const uint *texels [[buffer(5)]], device const Bend *bends [[buffer(6)]], device const float *curve [[buffer(7)]], device const Lamp *lamps [[buffer(8)]]
#define SCENE(marks) { tile, tris, parts, uv, colors, texels, bends, curve, lamps, marks }

struct Corner { float4 at [[position]]; uint number [[flat]]; };

vertex Corner corner(uint i [[vertex_id]], constant Tile &tile [[buffer(0)]], device const float2 *corners [[buffer(9)]], device const uint *numbers [[buffer(10)]]) {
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
    if (FAULT(shares)) return share.x * a + share.y * b + share.z * c;
    return a + (share.y * (b - a) + share.z * (c - a));
}

static int wrapped(int i, int n, uint way) {
    if (way == 2) return clamp(i, 0, n - 1);
    int all = way == 1 && !FAULT(mirrored) ? 2 * n : n;
    i %= all;
    i += i < 0 ? all : 0;
    return i < n ? i : 2 * n - 1 - i;
}

static float most(device const Tex &t) { return t.kind.x & SIXTEEN ? 65535 : 255; }

// As the file has it, in whole numbers up to `most`. Colours are decoded here, so before anything is mixed.
static float4 get(thread const Scene &s, device const Tex &t, int x, int y, bool color) {
    uint at = uint(wrapped(y, t.where.z, t.kind.z)) * t.where.y + uint(wrapped(x, t.where.y, t.kind.y));
    uint4 v;
    if (t.kind.x & SIXTEEN) {
        uint2 w = uint2(s.texels[t.where.x + at * 2], s.texels[t.where.x + at * 2 + 1]);
        v = uint4(w.x & 0xffff, w.x >> 16, w.y & 0xffff, w.y >> 16);
    } else {
        uint w = s.texels[t.where.x + at];
        v = uint4(w & 255, (w >> 8) & 255, (w >> 16) & 255, w >> 24);
    }
    if (!color) return float4(v);
    if (FAULT(swapped)) v = v.bgra;
    device const float *curve = s.curve + (t.kind.x & SIXTEEN ? 256 : 0);
    return float4(curve[v.x], curve[v.y], curve[v.z], v.w);
}

// A texel between others. One that is broken counts as white, as in src/draw/texture.rs. With `color` red, green and blue are linear light, and all else goes up to `most`.
static float4 texel(thread const Scene &s, device const Tex &t, uint3 c, float3 share, bool color) {
#pragma METAL fp math_mode(safe)
    if (!(t.kind.x & THERE) || t.kind.x & BROKEN) return color ? float4(1, 1, 1, most(t)) : float4(most(t));
    float2 at = 0;
    if (t.kind.x & UV) {
        float2 a = s.uv[t.where.w + c.x], b = s.uv[t.where.w + c.y], d = s.uv[t.where.w + c.z];
        // Far from 0 there are no digits left for the place in the picture. Whole turns go away first, two at a time for a mirror.
        float4 far = t.turn * a.xyxy, lost = fma(t.turn, a.xyxy, -far);
        far -= select(2 * floor(far / 2), 0, t.kind.yyzz == 2);
        float2 on = share.y * (b - a) + share.z * (d - a);
        at = (far.xz + far.yw) + (lost.xz + lost.yw) + float2(dot(t.turn.xy, on), dot(t.turn.zw, on));
    }
    at += t.offset;
    at -= select(2 * floor(at / 2), 0, t.kind.yz == 2);
    if (FAULT(upside_down)) at.y = 1 - at.y;
    at *= float2(t.where.yz);
    if (FAULT(texel)) at.x += 0.01;
    bool early = color && !FAULT(late) && !FAULT(decode);
    float4 out;
    if (t.kind.x & NEAREST) {
        out = get(s, t, int(floor(at.x)), int(floor(at.y)), early);
    } else {
        if (!FAULT(half_texel)) at -= 0.5;
        float2 whole = floor(at), part = at - whole;
        int x = int(whole.x), y = int(whole.y);
        float4 low = get(s, t, x, y + 1, early);
        out = get(s, t, x, y, early);
        out += (get(s, t, x + 1, y, early) - out) * part.x;
        low += (get(s, t, x + 1, y + 1, early) - low) * part.x;
        out += (low - out) * part.y;
    }
    if (color && !early) out.xyz /= most(t);
    if (color && FAULT(late)) out.xyz = select(pow((out.xyz + 0.055) / 1.055, 2.4), out.xyz / 12.92, out.xyz <= 0.04045);
    return out;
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

static float4 corners(thread const Scene &s, device const Part &part, uint3 c, float3 share) {
    device const float4 *all = s.colors + part.first.x;
    return part.first.y ? mixed(all[c.x], all[c.y], all[c.z], share) : 1;
}

// The same in every shader to the last bit, since what is as deep as something else is told by it.
static float deep(device const Tri &t, float3 at) {
#pragma METAL fp math_mode(safe)
    return fma(t.depth.x, at.x, fma(t.depth.y, at.y, t.depth.z));
}

fragment Hit fill(Corner in [[stage_in]], INPUTS) {
    device const Tri &t = tris[in.number];
    float3 at = float3(in.at.xy + tile.from - float2(t.depth.w, t.a.w), 1);
    float depth = deep(t, at);
    if (!(depth >= tile.least && depth <= tile.most)) discard_fragment();
    device const Part &part = parts[t.ids.w];
    if (tile.layer == SOLID && part.first.w & BLEND) discard_fragment();
    // One with a broken texture stays, so that the kernel finds it if nothing hides it.
    if (part.least >= 0 && !(part.tex[BASE_MAP].kind.x & BROKEN) && !FAULT(cutoff)) {
        Scene s = SCENE(nullptr);
        uint3 c = t.ids.xyz - part.first.z;
        float3 share = shares(t, at);
        if (cut(part, corners(s, part, c, share).w, texel(s, part.tex[BASE_MAP], c, share, false).w, most(part.tex[BASE_MAP]))) discard_fragment();
    }
    return { uint2(in.number + 1, as_type<uint>(depth)), depth };
}

// The farthest see-through triangle in front of the layer below, or of the solid one. Of two at the same depth the first is in front.
fragment Hit layer(Corner in [[stage_in]], INPUTS, device const uint2 *hits [[buffer(11)]], device atomic_uint *count [[buffer(12)]], device atomic_uint *marks [[buffer(13)]]) {
    device const Tri &t = tris[in.number];
    float depth = deep(t, float3(in.at.xy + tile.from - float2(t.depth.w, t.a.w), 1));
    uint i = uint(in.at.y) * tile.wide + uint(in.at.x), number = in.number + 1;
    uint2 below = hits[i];
    float there = as_type<float>(below.y);
    bool front = below.x == 0 || (tile.right.w ? depth < there : depth > there) || (depth == there && (FAULT(twins) ? number > below.x : number < below.x));
    if (FAULT(behind) && tile.layer == FIRST) front = true;
    if (!(depth >= tile.least && depth <= tile.most && front && below.x != FINISHED)) {
        discard_fragment();
    } else if (tile.layer == FIRST) {
        uint layers = atomic_fetch_add_explicit(&count[i], 1, memory_order_relaxed) + 1;
        device atomic_uint &most = marks[tile.pictures];
        if (layers > atomic_load_explicit(&most, memory_order_relaxed)) atomic_fetch_max_explicit(&most, layers, memory_order_relaxed);
    }
    return { uint2(number, as_type<uint>(depth)), depth };
}
