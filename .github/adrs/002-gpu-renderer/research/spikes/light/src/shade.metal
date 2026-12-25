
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
    out.all = out.diffuse + out.specular + out.emit + out.base.xyz * open * s.look.more.x;
    return out;
}

