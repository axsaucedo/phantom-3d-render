# /// script
# dependencies = ["numpy"]
# ///
"""Light and colour, term by term: Blender Cycles against formulas.py.

uv run check.py <empty work folder>            writes the cases, runs Blender, compares
uv run check.py <work folder> --compare-only   compares the pictures already there
"""
import base64, json, os, struct, subprocess, sys, zlib
from pathlib import Path
import numpy as np
import formulas as f

HERE, WORK = Path(__file__).parent, Path(sys.argv[1]).resolve()
BLENDER = "/Applications/Blender.app/Contents/MacOS/Blender"
SIZE = 128
FOV = 0.9

# Fixed before the first comparison. 'exact' terms: at least 99.5% of the lit pixels within 1% of the formula.
# 'band': the whole material, where Cycles is known to use another formula: median within 25%.
# 'texel': colour from pictures: at least 99% of pixels within 1/255 (pixels on a texel edge may fall either way).
LIMITS = {"exact": (0.01, 99.5), "band": 0.25, "texel": (1 / 255, 99.0)}

SUN = {"type": "directional", "intensity": 3.0, "color": [1.0, 0.8, 0.5]}
MID, LOW = [3, 4, 3], [0, 1.2, 6]
rng = np.random.default_rng(7)


def light_cases():
    out = []
    color = [0.9, 0.5, 0.1]
    every = ["diffuse", "specular", "metal", "dielectric specular", "whole, single", "whole, multiple"]
    for eye_name, eye, sun in (("mid", MID, [-0.5, -1, 0.6]), ("low", LOW, [0.1, -0.25, 1])):
        for r in (0.1, 0.3, 0.6, 1.0):
            out.append({"name": f"sun_{eye_name}_r{r}", "eye": eye, "light": {**SUN, "direction": sun},
                        "material": {"color": color, "roughness": r, "metallic": 0}, "terms": every})
    for k in (0.5, 1):
        out.append({"name": f"sun_mid_metal{k}", "eye": MID, "light": {**SUN, "direction": [-0.5, -1, 0.6]},
                    "material": {"color": color, "roughness": 0.4, "metallic": k},
                    "terms": every})
    point = {"type": "point", "intensity": 40.0, "position": [-1, 1.5, 0.5]}
    spot = {"type": "spot", "intensity": 60.0, "position": [0.5, 3, 0.5], "direction": [-0.2, -1, -0.1], "inner": 0.25, "outer": 0.5}
    # The specification calls its spot curve common practice, and Cycles has another one between the same two angles.
    # So the cone is judged with Cycles' curve everywhere, and with the specification's curve where both are flat.
    for light in (point, spot):
        out.append({"name": light["type"], "eye": MID, "light": light,
                    "material": {"color": color, "roughness": 0.4, "metallic": 0}, "terms": ["diffuse", "specular", "metal", "dielectric specular"]})
    return out


def texture_cases():
    turn = {"offset": [0.3, -0.2], "rotation": 0.5, "scale": [1.5, 0.7]}
    out = []
    for name, ws, wt, filt, moved in (
        ("nearest_repeat", "repeat", "repeat", "nearest", None), ("nearest_mirror", "mirror", "mirror", "nearest", None),
        ("nearest_clamp", "clamp", "clamp", "nearest", None), ("nearest_mirror_repeat", "mirror", "repeat", "nearest", None),
        ("linear_repeat", "repeat", "repeat", "linear", None), ("linear_mirror", "mirror", "mirror", "linear", None),
        ("linear_clamp", "clamp", "clamp", "linear", None),
        ("nearest_moved", "repeat", "repeat", "nearest", turn), ("linear_moved", "repeat", "repeat", "linear", turn)):
        out.append({"name": "tex_" + name, "eye": [0.5, 9, 1.5], "terms": ["keep"] + ["decoded first"] * (filt == "linear"), "sampler": {"wrapS": ws, "wrapT": wt, "filter": filt},
                    "transform": moved, "factor": [1.0, 0.7, 0.4]})
    return out


def normal_cases():
    out = []
    for name, flip, scale in (("", False, 1), ("_flipped_u", True, 1), ("_scale0.5", False, 0.5)):
        out.append({"name": "normalmap" + name, "scale": scale, "eye": [0.5, 9, 1.5], "light": {**SUN, "direction": [-0.5, -1, 0.6]},
                    "material": {"color": [1, 1, 1], "roughness": 0.5}, "terms": ["diffuse", "specular"], "flip": flip,
                    "sampler": {"wrapS": "repeat", "wrapT": "repeat", "filter": "nearest"}})
    return out


# --- files ------------------------------------------------------------------------

def png(rgb8):
    h, w, _ = rgb8.shape
    raw = b"".join(b"\0" + rgb8[y].tobytes() for y in range(h))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


def rotation_to(z, up=(0, 1, 0)):
    """The rotation whose +Z axis is z."""
    z = f.unit(np.array(z, float))
    x = np.cross(up, z)
    x = f.unit(x if np.linalg.norm(x) > 1e-6 else np.array([1.0, 0, 0]))
    return np.stack([x, np.cross(z, x), z], 1)


def matrix(R, t):
    m = np.eye(4)
    m[:3, :3], m[:3, 3] = R, t
    return m.T.flatten().tolist()


UV0, UV1 = np.array([-1.3, -0.8]), np.array([1.9, 2.4])
HALF = 5.0


def uv_at(case, p):
    st = (p[..., [0, 2]] + HALF) / (2 * HALF)
    if case.get("flip"):
        st = st * [-1, 1] + [1, 0]
    return UV0 + st * (UV1 - UV0)


def write_gltf(case, texels):
    corners = np.array([[-HALF, 0, -HALF], [-HALF, 0, HALF], [HALF, 0, HALF], [HALF, 0, -HALF]], np.float32)
    normals = np.tile(np.array([0, 1, 0], np.float32), (4, 1))
    uv = uv_at(case, corners.astype(float)).astype(np.float32)
    index = np.array([0, 1, 2, 0, 2, 3], np.uint16)
    blob = b"".join(a.tobytes() for a in (corners, normals, uv, index))
    uri = lambda kind, b: f"data:{kind};base64," + base64.b64encode(b).decode()
    material, used = {"pbrMetallicRoughness": {}}, []
    if case.get("sampler"):
        info = {"index": 0}
        if case.get("transform"):
            info["extensions"] = {"KHR_texture_transform": case["transform"]}
            used.append("KHR_texture_transform")
        if "keep" in case["terms"]:
            material["pbrMetallicRoughness"] = {"baseColorTexture": info, "baseColorFactor": case["factor"] + [1]}
            material["extensions"] = {"KHR_materials_unlit": {}}
            used.append("KHR_materials_unlit")
        else:
            material["normalTexture"] = {**info, "scale": case["scale"]}
    nodes = [{"mesh": 0}, {"camera": 0, "matrix": matrix(rotation_to(case["eye"]), case["eye"])}]
    g = {"asset": {"version": "2.0"}, "scene": 0,
         "buffers": [{"byteLength": len(blob), "uri": uri("application/octet-stream", blob)}],
         "bufferViews": [{"buffer": 0, "byteOffset": o, "byteLength": n} for o, n in ((0, 48), (48, 48), (96, 32), (128, 12))],
         "accessors": [{"bufferView": 0, "componentType": 5126, "count": 4, "type": "VEC3", "min": corners.min(0).tolist(), "max": corners.max(0).tolist()},
                       {"bufferView": 1, "componentType": 5126, "count": 4, "type": "VEC3"},
                       {"bufferView": 2, "componentType": 5126, "count": 4, "type": "VEC2"},
                       {"bufferView": 3, "componentType": 5123, "count": 6, "type": "SCALAR"}],
         "materials": [material],
         "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "NORMAL": 1, "TEXCOORD_0": 2}, "indices": 3, "material": 0}]}],
         "cameras": [{"type": "perspective", "perspective": {"yfov": FOV, "aspectRatio": 1, "znear": 0.01, "zfar": 100}}]}
    if case.get("sampler"):
        s = case["sampler"]
        modes = {"repeat": 10497, "mirror": 33648, "clamp": 33071}
        filt = 9728 if s["filter"] == "nearest" else 9729
        g["images"] = [{"uri": uri("image/png", png(texels))}]
        g["samplers"] = [{"wrapS": modes[s["wrapS"]], "wrapT": modes[s["wrapT"]], "magFilter": filt, "minFilter": filt}]
        g["textures"] = [{"source": 0, "sampler": 0}]
    if case.get("light"):
        light = case["light"]
        lamp = {"type": light["type"], "intensity": light["intensity"], "color": light.get("color", [1, 1, 1])}
        if light["type"] == "spot":
            lamp["spot"] = {"innerConeAngle": light["inner"], "outerConeAngle": light["outer"]}
        g["extensions"] = {"KHR_lights_punctual": {"lights": [lamp]}}
        used.append("KHR_lights_punctual")
        R = rotation_to(-np.array(light.get("direction", [0, -1, 0]), float))
        nodes.append({"matrix": matrix(R, light.get("position", [0, 5, 0])), "extensions": {"KHR_lights_punctual": {"light": 0}}})
    g["nodes"], g["scenes"] = nodes, [{"nodes": list(range(len(nodes)))}]
    if used:
        g["extensionsUsed"] = used
    (WORK / (case["name"] + ".gltf")).write_text(json.dumps(g))


# --- what the formulas expect -----------------------------------------------------

def hits(case):
    """Where the ray through the middle of each pixel meets the plane y = 0."""
    n = case.get("size", SIZE)
    t = np.tan(FOV / 2) * ((np.arange(n) + 0.5) / n * 2 - 1)
    x, y = np.meshgrid(t, -t)
    R = rotation_to(case["eye"])
    d = np.stack([x, y, -np.ones_like(x)], -1) @ R.T
    eye = np.array(case["eye"], float)
    with np.errstate(divide="ignore", invalid="ignore"):
        k = -eye[1] / d[..., 1]
        p = eye + d * k[..., None]
    # A narrow rim is left out, so an edge pixel cannot decide.
    inside = (k > 0) & (np.abs(p[..., 0]) < HALF * 0.995) & (np.abs(p[..., 2]) < HALF * 0.995)
    return np.where(inside[..., None], p, 1.0), inside


def expected(case, term, texels, fault=None, how=None):
    p, inside = hits(case)
    p = p * [1, 0, 1]
    light = case.get("light")
    if how == "Cycles' curve":
        light = {**light, "curve": "smoothstep"}
    if how == "flat part":
        ramp = f.spot_ramp(light, f.light_at(light, p)[0])
        inside = inside & ((ramp == 0) | (ramp == 1))
    if term in ("keep", "decoded first"):
        uv = f.move_uv(uv_at(case, p), case.get("transform"), fault)
        out = f.sample(texels / 255, uv, {**case["sampler"], "late": how == "filtered before decoded"}, True, fault) * case["factor"]
        return f.finish(out, fault), inside
    N = np.broadcast_to(np.array([0.0, 1, 0]), p.shape)
    if case.get("sampler"):
        # From the corner positions and coordinates: u grows along T, v grows downwards in the picture.
        T = np.broadcast_to(np.array([-1.0 if case["flip"] else 1.0, 0, 0]), p.shape)
        w = -1.0 if case["flip"] else 1.0
        rgb = f.sample(texels / 255, uv_at(case, p), case["sampler"], False, fault)
        N = f.normal_from_map(rgb, N, T, w, case["scale"], fault, how == "Blender's strength")
    return f.shade("whole" if term.startswith("whole") else term, p, N, case["eye"], light, case["material"], fault), inside


def difference(got, want, inside):
    """Relative error per lit pixel, on the worst channel. Pixels below a thousandth of the peak are left out."""
    floor = want[inside].max() * 1e-3
    lit = inside & ((want.max(-1) > floor) | (got.max(-1) > floor))
    return (np.abs(got - want) / np.maximum(want, floor)).max(-1)[lit]


def verdict(kind, got, want, inside):
    if kind == "texel":
        e = np.abs(got - want).max(-1)[inside]
        limit, share = LIMITS[kind]
        return (e <= limit).mean() * 100 >= share, f"{np.median(e):.5f} median, {(e <= limit).mean() * 100:.2f}% of pixels within"
    e = difference(got, want, inside)
    if kind == "band":
        return np.median(e) <= LIMITS[kind], f"{np.median(e) * 100:.1f}% median, {np.percentile(e, 95) * 100:.1f}% at the 95th percentile"
    limit, share = LIMITS[kind]
    return (e <= limit).mean() * 100 >= share, f"{np.median(e) * 100:.3f}% median, {e.max() * 100:.2f}% worst, {(e <= limit).mean() * 100:.2f}% of pixels within"


FAULTS = ["10% too bright", "wrong gamma", "no 1/pi", "alpha = roughness", "shadowing not correlated", "no Fresnel",
          "diffuse not reduced by Fresnel", "falloff 1/d", "spot angle halved", "green points down", "texture not decoded",
          "filtered before decoded", "no half texel", "mirror treated as repeat", "picture upside down", "turned the wrong way", "turned before scaled"]


def main():
    cases = light_cases() + texture_cases() + normal_cases()
    for c in cases:
        c["size"] = SIZE
    WORK.mkdir(parents=True, exist_ok=True)
    colors = rng.integers(0, 256, (8, 8, 3), np.uint8)
    tilt = rng.uniform(-0.5, 0.5, (8, 8, 2))
    bumps = np.dstack([tilt, np.sqrt(1 - (tilt ** 2).sum(-1))])
    bumps = np.round((bumps + 1) / 2 * 255).astype(np.uint8)
    texels = {c["name"]: bumps if c.get("light") else colors for c in cases}
    if "--compare-only" not in sys.argv:
        for c in cases:
            write_gltf(c, texels[c["name"]])
        (WORK / "cases.json").write_text(json.dumps(cases))
        subprocess.run([BLENDER, "--background", "--factory-startup", "--python-exit-code", "1", "--python", str(HERE / "render.py"), "--", str(WORK)],
                       check=True, stdout=open(WORK / "blender.log", "w"), stderr=subprocess.STDOUT)
    pic = lambda c, term: np.load(WORK / f"{c['name']}.{term.replace(' ', '_').replace(',', '')}.npy").astype(float)
    rows = []  # name, kind, picture from Cycles, the function that gives the formula's answer
    for c in cases:
        for term in c["terms"]:
            kind = "texel" if term in ("keep", "decoded first") else "band" if term.startswith("whole") else "exact"
            hows = [None]
            if c["name"] == "spot":
                hows = ["Cycles' curve", "flat part"]
            if term == "keep" and c["sampler"]["filter"] == "linear":
                hows = ["filtered before decoded"]
            if c.get("scale", 1) != 1:
                hows = [None, "Blender's strength"]
            for how in hows:
                rows.append((c["name"] + ": " + term + (f" ({how})" if how else ""), kind, pic(c, term), c, term, how))
        if "whole, single" in c["terms"]:
            # The specification's mixing rule, applied to pictures of the single terms:
            # the Fresnel weight at each pixel is Cycles' own (dielectric specular / white specular).
            spec, diel = pic(c, "specular"), pic(c, "dielectric specular")
            F = np.divide(diel, spec, out=np.zeros_like(spec), where=spec > 0)
            k = c["material"]["metallic"]
            whole = (1 - k) * (pic(c, "diffuse") * (1 - F) + diel) + k * pic(c, "metal")
            rows.append((c["name"] + ": whole, put together from the terms", "exact", whole, c, "whole", None))
    bad = 0
    for name, kind, got, c, term, how in rows:
        want, inside = expected(c, term, texels[c["name"]], None, how)
        ok, text = verdict(kind, got, want, inside)
        bad += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {kind:5} {name:62} {text}")
    print("\nplanted faults: rows that pass without the fault and fail with it")
    for fault in FAULTS:
        caught = {"exact": 0, "band": 0, "texel": 0}
        touched = 0
        for name, kind, got, c, term, how in rows:
            want, inside = expected(c, term, texels[c["name"]], None, how)
            wrong, _ = expected(c, term, texels[c["name"]], fault, how)
            touched += not np.allclose(wrong[inside], want[inside], rtol=1e-6)
            if verdict(kind, got, want, inside)[0] and not verdict(kind, got, wrong, inside)[0]:
                caught[kind] += 1
        print(f"{'caught' if sum(caught.values()) else 'MISSED'} {fault:32} changes {touched:2} rows, caught by exact {caught['exact']}, band {caught['band']}, texel {caught['texel']}")
    print(f"\n{len(rows)} rows, {bad} outside their limit")


main()
