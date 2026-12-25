// What a surface is like, and the light it sends to the eye.
struct Shade { float3 normal, base, emit, diffuse, specular, light; float metal, rough, open, alpha; };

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
    float4 color = corners(s, part, c, share) * texel(s, part.tex[BASE_MAP], c, share, true);
    out.base = part.base.xyz * color.xyz;
    out.alpha = part.alpha.x * (color.w / most(part.tex[BASE_MAP]));
    float2 both = texel(s, part.tex[ROUGH_MAP], c, share, false).yz / most(part.tex[ROUGH_MAP]);
    out.rough = part.more.x * both.x * (FAULT(rough1) ? 1.01 : 1);
    out.metal = part.more.y * both.y;
    out.open = 1 + part.more.z * (texel(s, part.tex[OPEN_MAP], c, share, false).x / most(part.tex[OPEN_MAP]) - 1);
    out.emit = FAULT(emission) ? 0 : part.emit.xyz * texel(s, part.tex[EMIT_MAP], c, share, true).xyz;
}

// The light of one lamp, as `Lights::on`. The numbers are written so that 32 bits hold them where they are large or small.
static void lit(device const Lamp &lamp, thread Shade &out, float3 place, float3 eye) {
    float3 to = -lamp.forward.xyz, power = lamp.power.xyz;
    if (lamp.cone.x > 0) {
        float3 way = lamp.place.xyz - place, size = abs(way);
        float scale = max3(size.x, size.y, size.z);
        if (!(scale > 0)) return;
        way /= scale;
        float far = length(way);
        to = way / far;
        far *= scale;
        float part = far * lamp.place.w; // One over the range, so a lamp without one has a plain 0 here.
        part = clamp(1 - (part * part) * (part * part), 0.0, 1.0) / far;
        if (!FAULT(falloff)) part /= far;
        if (lamp.cone.x > 1) {
            // Half the square between two directions is 1 less the cosine, which has no digits left in a narrow cone.
            float3 off = to + lamp.forward.xyz;
            float ramp = clamp((lamp.cone.y - dot(off, off) / 2) * lamp.cone.z, 0.0, 1.0);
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
    out.diffuse += out.base * (1 - out.metal) * (FAULT(diffuse) ? 1 : 1 - mirrored) / (FAULT(pi) ? 1 : M_PI_F) * power * slant;
    float rough = max(out.rough, 0.045);
    float square = FAULT(alpha) ? rough * rough : (rough * rough) * (rough * rough);
    float nl = slant, nv = abs(dot(out.normal, eye)), nh = dot(out.normal, between);
    if (nh <= 0 || dot(between, to) <= 0) return;
    // 1 - nh * nh loses its digits where a smooth surface mirrors a lamp. The cross product has the same value and keeps them.
    float3 aside = cross(out.normal, between);
    float wide = nh * nh * square + dot(aside, aside);
    float spread = square / (M_PI_F * wide * wide);
    float sl = sqrt(square + (1 - square) * nl * nl), sv = sqrt(square + (1 - square) * nv * nv);
    float seen = FAULT(shadowing) ? 1 / ((nl + sl) * (nv + sv)) : 0.5 / (nl * sv + nv * sl);
    float3 color = mirrored * (1 - out.metal) + (out.base + (1 - out.base) * grazing) * out.metal;
    out.specular += color * spread * seen * power * slant;
}

static float3 curved(float3 c) {
    return select(1.055 * pow(c, 1 / 2.4) - 0.055, c * 12.92, c <= 0.0031308);
}

// Everything about the surface at a sample that is needed for `show`. If the first lamps were done before, only what the others add.
static Shade shade(thread const Scene &s, uint2 at, uint2 hit, uint show) {
    device const Tri &t = s.tris[hit.x - 1];
    device const Part &part = s.parts[t.ids.w];
    float3 share = shares(t, float3(float2(at) + 0.5 + s.tile.from - float2(t.depth.w, t.a.w), 1));
    bool unlit = part.first.w & UNLIT;
    Shade out = {};
    if (show != NORMAL) paint(s, t, share, out);
    out.light = out.base;
    if (show == NORMAL || (show >= DIFFUSE && show != EMIT && !unlit)) out.normal = normal(s, t, share) * t.face.w;
    if (unlit && s.tile.first > 0) out.light = 0;
    if (show < DIFFUSE || show == EMIT || unlit) return out;
    bool flat = s.tile.right.w;
    float depth = as_type<float>(hit.y);
    depth = flat ? depth * s.tile.forward.w : s.tile.forward.w / depth;
    // Seen from the eye, so that a scene far from 0 keeps its digits.
    float2 on = s.tile.lens.xy + float2(at) * s.tile.lens.zw;
    float3 side = s.tile.right.xyz * on.x + s.tile.up.xyz * on.y, eye = -normalize(s.tile.forward.xyz + (flat ? 0 : side));
    float3 place = s.tile.forward.xyz * depth + (flat ? side : side * depth);
    for (uint i = s.tile.first; i < (FAULT(lamps) && s.tile.first > 0 ? 0 : s.tile.lamps); i++) lit(s.lamps[i], out, place, eye);
    float more = (FAULT(occlusion) ? out.open : 1) * (FAULT(bright) ? 1.1 : 1) * (FAULT(bright1) ? 1.01 : 1);
    out.diffuse *= more;
    out.specular *= more;
    out.light = out.diffuse + out.specular;
    if (s.tile.first == 0) out.light += out.emit + out.base * out.open * s.tile.up.w;
    if (FAULT(gamma)) out.light = curved(out.light);
    return out;
}

// The light of a row of pixels where nothing is.
static float3 ground(constant Tile &tile, uint row) {
    return tile.ground.xyz + tile.step.xyz * float(row);
}

// Of the layers that were counted none may be left.
static void equal(thread const Scene &s, uint left) {
    if (left) atomic_store_explicit(&s.marks[s.tile.pictures + 1], 1, memory_order_relaxed);
}

// Starts with the light of the solid surface or of the ground, and lays the next layer over it.
kernel void over(uint2 at [[thread_position_in_grid]], INPUTS, device const uint2 *hits [[buffer(9)]], device atomic_uint *marks [[buffer(11)]], device packed_float3 *light [[buffer(12)]], device uint *count [[buffer(13)]]) {
#pragma METAL fp math_mode(safe)
    at += tile.origin;
    uint i = at.y * tile.wide + at.x;
    bool there = hits[i].x && hits[i].x != FINISHED;
    Scene s = SCENE(marks);
    if (tile.first > 0) {
        if (!there) return;
        Shade h = shade(s, at, hits[i], LIGHT);
        light[i] = float3(light[i]) + h.light * (tile.layer == SOLID ? 1 : h.alpha);
    } else if (tile.layer == SOLID) {
        count[i] = 0;
        light[i] = there ? shade(s, at, hits[i], LIGHT).light : FAULT(ground) ? 0 : ground(tile, at.y / tile.smooth);
    } else if (there) {
        count[i]--;
        Shade h = shade(s, at, hits[i], LIGHT);
        float alpha = FAULT(alpha_twice) ? h.alpha * h.alpha : h.alpha;
        // Exact for an alpha of 0 and of 1.
        light[i] = float3(light[i]) * (1 - alpha) + h.light * alpha;
    }
}

// One term of each sample that sees something, and which broken textures it needs.
kernel void terms(uint2 at [[thread_position_in_grid]], INPUTS, device const uint2 *hits [[buffer(9)]], device packed_float3 *out [[buffer(10)]], device atomic_uint *marks [[buffer(11)]], device packed_float3 *light [[buffer(12)]], device uint *count [[buffer(13)]]) {
    at += tile.origin;
    uint i = at.y * tile.wide + at.x;
    if (!hits[i].x) return;
    Scene s = SCENE(marks);
    device const Part &part = parts[tris[hits[i].x - 1].ids.w];
    if (part.least >= 0) mark(s, part.tex[BASE_MAP]);
    if (tile.show == NOTHING) return;
    if (tile.show == LIGHT && tile.layer) {
        equal(s, count[i]);
        out[i] = light[i];
        return;
    }
    Shade h = shade(s, at, hits[i], tile.show);
    float3 all[] = { 0, h.normal, h.base, h.metal, h.rough, h.diffuse, h.specular, h.emit, h.light };
    out[i] = tile.first > 0 ? float3(out[i]) + all[tile.show] : all[tile.show];
}

// The finished pixels, each a mean of its samples, as red, green and blue in one word.
kernel void picture(uint2 at [[thread_position_in_grid]], INPUTS, device const uint2 *hits [[buffer(9)]], device uint *out [[buffer(10)]], device atomic_uint *marks [[buffer(11)]], device packed_float3 *light [[buffer(12)]], device uint *count [[buffer(13)]]) {
    at += tile.origin;
    uint side = tile.smooth, empty = 0;
    Scene s = SCENE(marks);
    float3 sum = 0;
    for (uint i = 0; i < side * side; i++) {
        uint2 p = at * side + uint2(i % side, i / side);
        uint j = p.y * tile.wide + p.x;
        uint2 hit = hits[j];
        if (tile.layer) {
            equal(s, count[j]);
            sum += float3(light[j]);
        } else if (hit.x) sum += shade(s, p, hit, LIGHT).light; else empty++;
    }
    sum += ground(tile, at.y) * float(empty);
    float3 c = clamp(sum * tile.ground.w, 0.0, 1.0);
    c = FAULT(png_gamma) ? pow(c, 1 / 2.2) : curved(c);
    uint3 v = uint3(rint(c * 255));
    out[at.y * (tile.wide / side) + at.x] = v.x | v.y << 8 | v.z << 16;
}
