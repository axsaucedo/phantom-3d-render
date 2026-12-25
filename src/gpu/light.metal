// What a surface is like, and the light it sends to the eye.
struct Shade { float3 normal, base, emit, diffuse, specular, light; float metal, rough, open; };

static void mark(thread const Scene &s, device const Tex &t) {
    if (t.kind.x & BROKEN) atomic_store_explicit(&s.marks[t.kind.w], 1, memory_order_relaxed);
}

static float3 unit(float3 v, float3 other) {
    float l = length(v);
    return l > 0 ? v / l : other;
}

// As `Place::normal`, on the front.
static float3 normal(thread const Scene &s, device const Tri &t, float3 share) {
    device const Bend &p = s.bends[t.ids.x], &q = s.bends[t.ids.y], &r = s.bends[t.ids.z];
    device const Part &part = s.parts[t.ids.w];
    device const Tex &map = part.tex[NORMAL_MAP];
    float3 smooth = mixed(p.normal.xyz, q.normal.xyz, r.normal.xyz, share);
    float3 up = unit(smooth, t.face.xyz);
    if (!(map.kind.x & THERE)) return up;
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
    if (FAULT(tangent)) hand = 1;
    mark(s, map);
    float3 there = (texel(s, map, t.ids.xyz - part.first.z, share, false).xyz / most(map) * 2 - 1) * float3(part.bumps, FAULT(green) ? -part.bumps : part.bumps, 1);
    return unit(right * there.x + cross(up, right) * hand * there.y + up * there.z, up);
}

// As `Place::paint`. In safe arithmetic a factor of 1 changes nothing and one of 0 leaves nothing.
static void paint(thread const Scene &s, device const Tri &t, float3 share, thread Shade &out) {
#pragma METAL fp math_mode(safe)
    device const Part &part = s.parts[t.ids.w];
    uint3 c = t.ids.xyz - part.first.z;
    for (uint i = 0; i < 5; i++) {
        if (i != NORMAL_MAP) mark(s, part.tex[i]);
    }
    out.base = part.base.xyz * corners(s, part, c, share).xyz * texel(s, part.tex[BASE_MAP], c, share, true).xyz;
    float2 both = texel(s, part.tex[ROUGH_MAP], c, share, false).yz / most(part.tex[ROUGH_MAP]);
    out.rough = part.more.x * both.x * (FAULT(rough1) ? 1.01 : 1);
    out.metal = part.more.y * both.y;
    out.open = 1 + part.more.z * (texel(s, part.tex[OPEN_MAP], c, share, false).x / most(part.tex[OPEN_MAP]) - 1);
    out.emit = FAULT(emission) ? 0 : part.emit.xyz * texel(s, part.tex[EMIT_MAP], c, share, true).xyz;
}
