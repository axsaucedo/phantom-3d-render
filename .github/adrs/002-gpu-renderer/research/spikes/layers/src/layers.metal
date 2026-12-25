// Goes behind edges.metal, whose `pixel` draws the solid triangles.

// Does this lie in front of what is there? Of two at the same depth the first is in front. Nothing at all is at minus infinity, and a sample without more layers at infinity.
static bool front(float depth, uint number, uint2 there) {
    float before = as_type<float>(there.y);
#if TWINS
    return depth > before || (depth == before && number > there.x);
#else
    return depth > before || (depth == before && number < there.x);
#endif
}

static float seen(Point p, device const Face *faces, constant Tile &tile, texture2d<uint> below) {
    device const Face &f = faces[p.face];
    float depth = dot(f.depth.xyz, float3(p.at.xy + tile.from - float2(f.depth.w, f.u.w), 1));
    if (depth < tile.least || depth > tile.most || !front(depth, p.face + 1, below.read(uint2(p.at.xy)).xy)) discard_fragment();
    return depth;
}

// The farthest of all that lie in front of the layer below. The depth test keeps the farthest, and of two the last.
fragment Seen layer(Point p [[stage_in]], device const Face *faces [[buffer(0)]], constant Tile &tile [[buffer(1)]], texture2d<uint> below [[texture(0)]]) {
    float depth = seen(p, faces, tile, below);
    return { uint2(p.face + 1, as_type<uint>(depth)), depth };
}

// Adds 1 for each triangle in front of the solid one.
fragment float one(Point p [[stage_in]], device const Face *faces [[buffer(0)]], constant Tile &tile [[buffer(1)]], texture2d<uint> below [[texture(0)]]) {
    seen(p, faces, tile, below);
    return 1;
}

vertex float4 everywhere(uint i [[vertex_id]]) {
    return float4(i == 1 ? 3 : -1, i == 2 ? 3 : -1, 0.5, 1);
}

// The largest of these sums, taken from the tile while it is still in the GPU.
fragment void most(float n [[color(0)]], device atomic_uint &most [[buffer(0)]]) {
    atomic_fetch_max_explicit(&most, uint(n), memory_order_relaxed);
}
