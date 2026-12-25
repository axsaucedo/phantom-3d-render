
static float3 unit(float3 v, float3 other) {
    float l = length(v);
    return l > 0 ? v / l : other;
}

static float3 normal(thread const Scene &s, device const Tri &t, device const Part &part, uint3 c, float3 share) {
    device const Point &p = s.points[t.ids.x], &q = s.points[t.ids.y], &r = s.points[t.ids.z];
    float3 mixed = share.x * p.normal.xyz + share.y * q.normal.xyz + share.z * r.normal.xyz;
    bool smooth = any(mixed != 0);
    float3 up = unit(mixed, t.face.xyz);
    if (!(part.tex[2].kind.x & THERE)) return up;
    float3 right = smooth ? share.x * p.tangent.xyz + share.y * q.tangent.xyz + share.z * r.tangent.xyz : 0;
    float hand = p.tangent.w;
    if (any(right != 0)) {
        right = normalize(right);
    } else {
        right = unit(t.right.xyz - up * dot(up, t.right.xyz), 0);
        if (all(right == 0)) return up;
        hand = dot(cross(up, right), t.top.xyz) < 0 ? -1 : 1;
    }
    if (FAULT(tangent)) hand = 1;
    float scale = part.values.z;
    float3 there = (texel(s, part, 2, c, share, false).xyz * 2 - 1) * float3(scale, FAULT(green) ? -scale : scale, 1);
    return unit(right * there.x + cross(up, right) * hand * there.y + up * there.z, up);
}

static void lit(device const Lamp &lamp, thread Shade &out, float3 eye) {
    float3 to = -lamp.forward.xyz, power = lamp.power.xyz;
    if (lamp.cone.x > 0) {
        float3 way = lamp.place.xyz - out.place;
        float far = length(way);
        if (!(far > 0)) return;
        to = way / far;
        float part = far * lamp.place.w; // One over the range, so a lamp without one has a plain 0 here.
        if (WAY(infinite)) part = far / lamp.cone.w;
        part = clamp(1 - (part * part) * (part * part), 0.0, 1.0) / (FAULT(falloff) ? far : far * far);
        if (lamp.cone.x > 1) {
            float ramp = clamp((dot(-to, lamp.forward.xyz) - lamp.cone.y) * lamp.cone.z, 0.0, 1.0);
            part *= ramp * ramp;
        }
        power *= part;
    }
    float slant = dot(out.normal, to);
    if (!(slant > 0)) return;
    float3 between = unit(eye + to, 0);
    float low = 1 - abs(dot(eye, between));
    float grazing = FAULT(fresnel) ? 0 : (low * low) * (low * low) * low;
    float mirrored = 0.04 + 0.96 * grazing;
    out.diffuse += out.base.xyz * (1 - out.metal) * (FAULT(diffuse) ? 1 : 1 - mirrored) / (FAULT(pi) ? 1 : M_PI_F) * power * slant;
    float rough = max(out.rough, 0.045);
    float square = FAULT(alpha) ? rough * rough : (rough * rough) * (rough * rough);
    float nl = slant, nv = abs(dot(out.normal, eye)), nh = dot(out.normal, between);
    if (nh <= 0 || dot(between, to) <= 0) return;
    // 1 - nh * nh loses its digits where a smooth surface mirrors a lamp. The cross product has the same value and keeps them.
    float3 aside = cross(out.normal, between);
    float wide = WAY(naive_half) ? nh * nh * (square - 1) + 1 : nh * nh * square + dot(aside, aside);
    float spread = square / (M_PI_F * wide * wide);
    float sl = sqrt(square + (1 - square) * nl * nl), sv = sqrt(square + (1 - square) * nv * nv);
    float seen = FAULT(shadowing) ? 1 / ((nl + sl) * (nv + sv)) : 0.5 / (nl * sv + nv * sl);
    float3 color = mirrored * (1 - out.metal) + (out.base.xyz + (1 - out.base.xyz) * grazing) * out.metal;
    out.specular += color * spread * seen * power * slant;
}

static Shade shade(thread const Scene &s, device const Tri &t, uint2 pixel) {
    device const Part &part = s.parts[t.ids.w];
    Shade out = {};
    float depth;
    float3 share = locate(t, pixel, depth);
    float2 at = (float2(pixel) + 0.5) / s.look.lens.zw;
    bool flat = s.look.right.w > 0;
    // Seen from the eye, so that a scene far from 0 keeps its digits.
    out.place = s.look.forward.xyz * depth + (s.look.right.xyz * ((at.x * 2 - 1) * s.look.lens.x) + s.look.up.xyz * ((1 - at.y * 2) * s.look.lens.y)) * (flat ? 1 : depth);
    uint3 c = t.ids.xyz - part.first.z;
    out.base = base(s, part, c, share);
    float4 both = texel(s, part, 1, c, share, false);
    out.metal = part.values.x * both.z;
    out.rough = part.values.y * both.y;
    if (FAULT(rough1)) out.rough *= 1.01;
    bool unlit = part.cut.y > 0;
    if (!unlit && !FAULT(emission)) out.emit = part.emit.xyz * texel(s, part, 4, c, share, true).xyz;
    out.normal = normal(s, t, part, c, share) * t.face.w;
    out.all = out.base.xyz;
    if (unlit) return out;
    float3 eye = flat ? -s.look.forward.xyz : unit(-out.place, 0);
    for (uint i = 0; i < s.look.count.z; i++) lit(s.lamps[i], out, eye);
    float open = 1 + part.values.w * (texel(s, part, 3, c, share, false).x - 1);
    float more = (FAULT(occlusion) ? open : 1) * (FAULT(bright) ? 1.1 : 1) * (FAULT(bright1) ? 1.01 : 1);
    out.diffuse *= more;
    out.specular *= more;
    // The last is 0. It gives the text of the shader a number that can be new.
    out.all = out.diffuse + out.specular + out.emit + out.base.xyz * open * s.look.more.x + s.look.more.w * MARK.0;
    return out;
}

#define BUFFERS constant Look &look [[buffer(0)]], device const Tri *tris [[buffer(1)]], device const Point *points [[buffer(2)]], device const Part *parts [[buffer(3)]], \
    device const float2 *uv [[buffer(4)]], device const float4 *colors [[buffer(5)]], device const Lamp *lamps [[buffer(6)]], device const uint *texels [[buffer(7)]], device const float *curve [[buffer(8)]]
#ifdef SAMPLER
#define INPUTS BUFFERS, array<texture2d<float>, 127> pictures [[texture(1)]], array<sampler, 9> samplers [[sampler(0)]]
#define SCENE { look, tris, points, parts, uv, colors, lamps, texels, curve, pictures, samplers }
#else
#define INPUTS BUFFERS
#define SCENE { look, tris, points, parts, uv, colors, lamps, texels, curve }
#endif

vertex Corner corner(uint i [[vertex_id]], device const float4 *corners [[buffer(9)]]) { return { corners[i], i / 3 }; }

struct Layer { uint number [[color(0)]]; float depth [[depth(any)]]; };

// The farthest see-through triangle that is in front of the layer below. Of two at the same depth the first is in front.
fragment Layer layer(Corner in [[stage_in]], texture2d<uint, access::read> below [[texture(0)]], INPUTS) {
    uint2 pixel = uint2(in.at.xy);
    uint number = in.number + 1, other = below.read(pixel).x;
    float depth, before;
    locate(tris[in.number], pixel, depth);
    depth = 1 / (1 + depth);
    if (!(parts[tris[in.number].ids.w].cut.z > 0)) discard_fragment();
    // This sample has no more of them.
    if (other == ~0u) discard_fragment();
    else if (other) {
        locate(tris[other - 1], pixel, before);
        before = 1 / (1 + before);
        if (depth < before || (depth == before && (FAULT(twins) ? number <= other : number >= other))) discard_fragment();
    }
    return { number, depth };
}

fragment uint seen(Corner in [[stage_in]], INPUTS) {
    device const Tri &t = tris[in.number];
    device const Part &part = parts[t.ids.w];
    if (part.cut.z > 0) discard_fragment();
    if (part.cut.x >= 0 && !FAULT(cutoff)) {
        Scene s = SCENE;
        float depth;
        float3 share = locate(t, uint2(in.at.xy), depth);
        if (base(s, part, t.ids.xyz - part.first.z, share).w < part.cut.x) discard_fragment();
    }
    return in.number + 1;
}

kernel void terms(uint2 at [[thread_position_in_grid]], texture2d<uint, access::read> hits [[texture(0)]], device float *out [[buffer(10)]], constant uint &row [[buffer(11)]], INPUTS) {
    at.y += row;
    uint hit = hits.read(at).x;
    hit = hit == ~0u ? 0 : hit;
    device float *o = out + (at.y * look.count.x + at.x) * 26;
    o[0] = as_type<float>(hit);
    if (!hit) return;
    Scene s = SCENE;
    Shade h = shade(s, tris[hit - 1], at);
    if (FAULT(gamma)) h.all = select(1.055 * pow(h.all, 1 / 2.4) - 0.055, h.all * 12.92, h.all <= 0.0031308);
    float all[24] = { length(h.place), h.place.x, h.place.y, h.place.z, h.normal.x, h.normal.y, h.normal.z, h.base.x, h.base.y, h.base.z, h.metal, h.rough, h.diffuse.x, h.diffuse.y, h.diffuse.z,
        h.specular.x, h.specular.y, h.specular.z, h.emit.x, h.emit.y, h.emit.z, h.all.x, h.all.y, h.all.z };
    if (s.look.right.w > 0) all[0] = dot(h.place, s.look.forward.xyz);
    for (int i = 0; i < 24; i++) o[i + 1] = all[i];
    o[25] = h.base.w;
}

kernel void picture(uint2 at [[thread_position_in_grid]], texture2d<uint, access::read> hits [[texture(0)]], device uchar *out [[buffer(10)]], constant uint &row [[buffer(11)]], INPUTS) {
    at.y += row;
    uint smooth = look.count.y;
    Scene s = SCENE;
    float3 sum = 0;
    float3 ground = mix(look.ground[0].xyz, look.ground[1].xyz, (float(at.y) + 0.5) * float(smooth) / look.lens.w);
    for (uint i = 0; i < smooth * smooth; i++) {
        uint2 p = at * smooth + uint2(i % smooth, i / smooth);
        uint hit = hits.read(p).x;
        sum += hit ? shade(s, tris[hit - 1], p).all : ground;
    }
    float3 c = clamp(sum * look.more.y / float(smooth * smooth), 0.0, 1.0);
    if (FAULT(gamma)) c = select(1.055 * pow(c, 1 / 2.4) - 0.055, c * 12.92, c <= 0.0031308);
    c = FAULT(png_gamma) ? pow(c, 1 / 2.2) : select(1.055 * pow(c, 1 / 2.4) - 0.055, c * 12.92, c <= 0.0031308);
    uint o = (at.y * look.count.x + at.x) * 3;
    for (int i = 0; i < 3; i++) out[o + i] = uchar(rint(c[i] * 255));
}
