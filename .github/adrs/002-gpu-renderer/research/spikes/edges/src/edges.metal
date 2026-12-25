#include <metal_stdlib>
using namespace metal;

struct Face { float4 depth, u, v, alpha, one; };
struct Cut { float least; uint start; int width, height; uint wrap_x, wrap_y, nearest, pictured; };
struct Tile { float2 from; float least, most; float2 scale, shift; };
struct Point { float4 at [[position]]; uint face [[flat]]; };

vertex Point corner(uint i [[vertex_id]], device const float4 *corners [[buffer(0)]], device const uint *numbers [[buffer(1)]], constant Tile &tile [[buffer(2)]]) {
    float4 at = corners[i];
    // From the clip space of the picture to that of the tile. A viewport that starts far outside the tile draws triangles where they are not.
    at.xy = at.xy * tile.scale + tile.shift * at.w;
#if OWN
    // The shader writes the depth, so nothing is cut by the planes of the GPU.
    at.z = at.w / 2;
#endif
    return { at, numbers[i / 3] };
}

static int wrapped(int i, int n, uint how) {
    if (how == 2) return clamp(i, 0, n - 1);
    int m = how == 1 ? 2 * n : n;
    i = ((i % m) + m) % m;
    return i < n ? i : 2 * n - 1 - i;
}

static float texel(int x, int y, constant Cut &c, device const float *alphas) {
    return alphas[c.start + wrapped(y, c.height, c.wrap_y) * c.width + wrapped(x, c.width, c.wrap_x)];
}

static float picture(float2 uv, constant Cut &c, device const float *alphas) {
    if (!c.pictured) return 1;
    float2 at = uv * float2(c.width, c.height);
    if (c.nearest) return texel(int(floor(at.x)), int(floor(at.y)), c, alphas);
    at -= 0.5;
    int2 i = int2(floor(at));
    float2 part = at - floor(at);
    return mix(mix(texel(i.x, i.y, c, alphas), texel(i.x + 1, i.y, c, alphas), part.x),
               mix(texel(i.x, i.y + 1, c, alphas), texel(i.x + 1, i.y + 1, c, alphas), part.x), part.y);
}

// The number of the triangle from 1 on, and the bits of the depth.
struct Seen {
    uint2 face [[color(0)]];
#if OWN
    float depth [[depth(any)]];
#endif
};

fragment Seen pixel(Point p [[stage_in]], device const Face *faces [[buffer(0)]], constant Tile &tile [[buffer(1)]],
                    constant Cut *cuts [[buffer(2)]], device const float *alphas [[buffer(3)]]) {
    device const Face &f = faces[p.face];
    float3 at = float3(p.at.xy + tile.from - float2(f.depth.w, f.u.w), 1);
#if OWN
    float depth = dot(f.depth.xyz, at);
#else
    float depth = p.at.z;
#endif
    if (depth < tile.least || depth > tile.most) discard_fragment();
    uint cut = uint(f.v.w);
    if (cut) {
        float one = dot(f.one.xyz, at);
        float alpha = dot(f.alpha.xyz, at) / one * picture(float2(dot(f.u.xyz, at), dot(f.v.xyz, at)) / one, cuts[cut], alphas);
        if (alpha < cuts[cut].least) discard_fragment();
    }
#if OWN
    return { uint2(p.face + 1, as_type<uint>(depth)), depth };
#else
    return { uint2(p.face + 1, as_type<uint>(depth)) };
#endif
}
