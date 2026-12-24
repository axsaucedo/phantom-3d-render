"""Textures, materials and light: real models with their own lamps, Blender Cycles term by term, and the specification's formulas.

The made cases are horizontal squares, so where a ray hits is arithmetic. `gltf` writes a case as a file and `model` says what each layer of `raw` has to be.
"""
import io, json, struct, zlib

import numpy as np
from PIL import Image

import formulas as f
from shapes import camera, colour_of, first, path_of, same, words
from tool import LIMITS, TMP, Made, arrays, ask, blender, run

LIGHT, TEXTURE, PICTURE = LIMITS["light"], LIMITS["light"]["texture_absolute"], LIMITS["picture"]["absolute"]
OUT = TMP / "light"
SIZE, FOV, HALF = 128, 0.9, 5.0
LAYERS = ["base", "metal", "rough", "normal", "diffuse", "specular", "emit", "light"]
SUN = {"type": "directional", "intensity": 3.0, "color": [1.0, 0.8, 0.5], "direction": [-0.5, -1, 0.6]}
LAMP = {"type": "point", "intensity": 40.0, "position": [-1, 1.5, 0.5]}
SPOT = {"type": "spot", "intensity": 60.0, "position": [0.5, 3, 0.5], "direction": [-0.2, -1, -0.1], "inner": 0.25, "outer": 0.5}
MID, LOW, HIGH = [3, 4, 3], [0, 1.2, 6], [0.5, 9, 1.5]
MOVED = {"offset": [0.3, -0.2], "rotation": 0.5, "scale": [1.5, 0.7]}
NEAREST = {"filter": "nearest"}

rng = np.random.default_rng(7)
COLORS = rng.integers(0, 256, (8, 8, 3), np.uint8)
tilt = rng.uniform(-0.5, 0.5, (8, 8, 2))
BUMPS = np.round((np.dstack([tilt, np.sqrt(1 - (tilt**2).sum(-1))]) + 1) / 2 * 255).astype(np.uint8)
ALPHA = rng.integers(0, 256, (8, 8, 4), np.uint8)


# --- files ------------------------------------------------------------------------

def png(texels):
    """1 to 4 channels, 8 or 16 bits."""
    h, w, channels = texels.shape
    rows = texels.astype(texels.dtype.newbyteorder(">"))
    raw = b"".join(b"\0" + rows[y].tobytes() for y in range(h))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    head = struct.pack(">IIBBBBB", w, h, texels.dtype.itemsize * 8, (0, 4, 2, 6)[channels - 1], 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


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


SLOTS = {"base": "baseColorTexture", "mr": "metallicRoughnessTexture", "normal": "normalTexture", "occlusion": "occlusionTexture", "emissive": "emissiveTexture"}


def gltf(case):
    """A case has floors, lights and an eye. All a floor may have stands in `paint`."""
    made = Made([{"camera": 0, "matrix": matrix(rotation_to(case["eye"]), case["eye"])}], materials=[])
    j, used = made.json, set()
    j["cameras"] = [{"type": "perspective", "perspective": {"yfov": FOV, "aspectRatio": 1, "znear": 0.01, "zfar": 100}}]
    for floor in case["floors"]:
        pbr = {"baseColorFactor": [*floor.get("color", [1, 1, 1]), floor.get("alpha", 1)], "metallicFactor": floor.get("metallic", 1), "roughnessFactor": floor.get("roughness", 1)}
        material = {"pbrMetallicRoughness": pbr, "emissiveFactor": floor.get("emissive", [0, 0, 0]), "alphaMode": floor.get("mode", "OPAQUE"), "doubleSided": floor.get("double", False)}
        if "cutoff" in floor:
            material["alphaCutoff"] = floor["cutoff"]
        if floor.get("unlit"):
            material["extensions"] = {"KHR_materials_unlit": {}}
            used.add("KHR_materials_unlit")
        for slot, t in floor.get("textures", {}).items():
            s = t.get("sampler", {})
            wraps = {"repeat": 10497, "mirror": 33648, "clamp": 33071}
            sampler = {k: wraps[s[k]] for k in ("wrapS", "wrapT") if k in s} | ({"magFilter": 9728, "minFilter": 9728} if s.get("filter") == "nearest" else {})
            j.setdefault("images", []).append({"mimeType": "image/png", "bufferView": made.view(t.get("file") or png(t["texels"]))})
            if t.get("file", b"").startswith(b"\xff\xd8"):
                j["images"][-1]["mimeType"] = "image/jpeg"
            j.setdefault("samplers", []).append(sampler)
            j.setdefault("textures", []).append({"source": len(j["images"]) - 1, "sampler": len(j["samplers"]) - 1})
            info = {"index": len(j["textures"]) - 1, "texCoord": t.get("set", 0)} | {k: t[k] for k in ("scale", "strength") if k in t}
            if t.get("transform"):
                info["extensions"] = {"KHR_texture_transform": t["transform"]}
                used.add("KHR_texture_transform")
                if "texCoord" in t["transform"]:
                    info["texCoord"] = 1 - t["set"]
            (pbr if slot in ("base", "mr") else material)[SLOTS[slot]] = info
        j["materials"].append(material)
        at = {"TEXCOORD_0": made.add(coordinates(floor, 0), "VEC2"), "TEXCOORD_1": made.add(coordinates(floor, 1), "VEC2")}
        if floor.get("normals") != "none":
            at["NORMAL"] = made.add(floor.get("normals", UP), "VEC3")
        if "tangents" in floor:
            at["TANGENT"] = made.add(floor["tangents"], "VEC4")
        if "colors" in floor:
            c = np.array(floor["colors"])
            at["COLOR_0"] = made.add(c, f"VEC{c.shape[1]}", "u1" if c.dtype == np.uint8 else "<f4")
            if c.dtype == np.uint8:
                j["accessors"][-1]["normalized"] = True
        j["nodes"].append({"translation": [0, floor.get("y", 0), 0], "scale": floor.get("scale", [1, 1, 1])})
        j["nodes"][-1]["mesh"] = made.mesh(CORNERS, [[0, 1, 2], [0, 2, 3]], len(j["materials"]) - 1, **at)
    for light in case.get("lights", []):
        used.add("KHR_lights_punctual")
        lamp = {k: light[k] for k in ("type", "intensity", "color", "range") if k in light}
        if light["type"] == "spot":
            lamp["spot"] = {name: light[k] for k, name in (("inner", "innerConeAngle"), ("outer", "outerConeAngle")) if k in light}
        lamps = j.setdefault("extensions", {}).setdefault("KHR_lights_punctual", {"lights": []})["lights"]
        lamps.append(lamp)
        R = rotation_to(-np.array(light.get("direction", [0, -1, 0]), float))
        j["nodes"].append({"matrix": matrix(R, light.get("position", [0, 5, 0])), "extensions": {"KHR_lights_punctual": {"light": len(lamps) - 1}}})
        if "under" in light:
            j["nodes"].append({"scale": light["under"], "translation": [0.3, 0.2, -0.4], "children": [len(j["nodes"]) - 1]})
    below = {c for n in j["nodes"] for c in n.get("children", [])}
    j |= {"scenes": [{"nodes": [i for i in range(len(j["nodes"])) if i not in below]}], "scene": 0}
    if used:
        j["extensionsUsed"] = sorted(used)
    return made.save(case["name"], OUT)


# --- what has to come out ---------------------------------------------------------

UP = [[0, 1, 0]] * 4
CORNERS = [[-HALF, 0, -HALF], [-HALF, 0, HALF], [HALF, 0, HALF], [HALF, 0, -HALF]]
# How far along x and z each corner is.
ALONG = np.array([[0, 0], [0, 1], [1, 1], [1, 0]], float)
UV0, UV1 = np.array([-1.3, -0.8]), np.array([1.9, 2.4])


def coordinates(floor, number):
    """The uv of the four corners. The second set lies across the first one and has another size."""
    st = ALONG * [-1, 1] + [1, 0] if floor.get("flip") else ALONG
    return UV0 + st * (UV1 - UV0) if number == 0 else st[:, ::-1] * [0.7, 1.3] + [0.1, -0.2]


def mixed(corners, st):
    """Values of the four corners at a place in the square, which is two triangles: 0 1 2 and 0 2 3."""
    a, b, c, d = np.asarray(corners, float)
    s, t = st[..., :1], st[..., 1:]
    return np.where(t >= s, (1 - t) * a + (t - s) * b + s * c, (1 - s) * a + t * c + (s - t) * d)


def rays(case, size):
    t = np.tan(FOV / 2) * ((np.arange(size) + 0.5) / size * 2 - 1)
    x, y = np.meshgrid(t, -t)
    return np.stack([x, y, -np.ones_like(x)], -1) @ rotation_to(case["eye"]).T


def painted(floor, p):
    """The material at each point, and the direction of the surface as seen from above."""
    scale = np.array(floor.get("scale", [1, 1, 1]), float)
    st = (p / scale)[..., [0, 2]] / (2 * HALF) + 0.5
    textures = floor.get("textures", {})

    def texel(slot, decode):
        t = textures.get(slot)
        if not t:
            return np.ones((*p.shape[:-1], 4))
        out = f.sample(t["texels"] / np.iinfo(t["texels"].dtype).max, f.move_uv(mixed(coordinates(floor, t.get("set", 0)), st), t.get("transform")), t.get("sampler", {}), decode)
        channels = out.shape[-1]
        if channels < 3:
            out = np.concatenate([out[..., :1]] * 3 + [out[..., 1:]], -1)
        return out if channels in (2, 4) else np.concatenate([out, np.ones((*p.shape[:-1], 1))], -1)

    vertex = np.array(floor.get("colors", [[1.0] * 4] * 4))
    vertex = vertex / 255 if vertex.dtype == np.uint8 else vertex
    vertex = mixed(np.hstack([vertex, np.ones((4, 4 - vertex.shape[1]))]), st)
    base = texel("base", True) * vertex * [*floor.get("color", [1, 1, 1]), floor.get("alpha", 1)]
    mr = texel("mr", False)
    given = floor.get("normals", UP)
    N = f.unit(mixed(UP if given == "none" else given, st))
    if "normal" in textures:
        # How uv changes along x and z gives the direction in which u grows, and the one in which v falls.
        c = coordinates(floor, textures["normal"].get("set", 0))
        back = np.linalg.inv(np.stack([c[3] - c[0], c[1] - c[0]], 1))
        T, B = (np.array([d[0], 0, d[1]]) for d in (back[:, 0], -back[:, 1]))
        w = np.sign(f.dot(np.cross(N, T), B))[..., None]
        T = f.unit(T - N * f.dot(N, T)[..., None])
        if "tangents" in floor and given != "none":
            stored = mixed(floor["tangents"], st)
            T, w = f.unit(stored[..., :3]), stored[..., 3:]
        N = f.normal_from_map(texel("normal", False)[..., :3], N, T, w, textures["normal"].get("scale", 1))
    strength = textures.get("occlusion", {}).get("strength", 1)
    return dict(
        base=base[..., :3], alpha=base[..., 3], metal=floor.get("metallic", 1) * mr[..., 2], rough=floor.get("roughness", 1) * mr[..., 1],
        normal=N * scale, emit=texel("emissive", True)[..., :3] * floor.get("emissive", [0, 0, 0]), occlusion=1 + strength * (texel("occlusion", False)[..., 0] - 1),
    )


def lamp_in_world(light):
    if "under" not in light:
        return light
    s = np.array(light["under"], float)
    return light | {"direction": s * light.get("direction", [0, -1, 0]), "position": s * light.get("position", [0, 5, 0]) + [0.3, 0.2, -0.4]}


def ground(case, size):
    if "background" in case:
        return np.broadcast_to(np.array(case["background"], float), (size, size, 3))
    part = ((np.arange(size) + 0.5) / size)[:, None, None]
    top, bottom = (f.srgb_decode(np.array(c) / 255) for c in ([14, 10, 28], [38, 24, 72]))
    return np.broadcast_to(top * (1 - part) + bottom * part, (size, size, 3))


def model(case, size):
    eye, d = np.array(case["eye"], float), rays(case, size)
    lights = [lamp_in_world(l) for l in case.get("lights", [])]
    ambient = case.get("ambient", 0 if lights else 0.3)
    lights = lights or [{"type": "directional", "intensity": 3, "direction": -eye}]
    out = {k: np.zeros((size, size) if k in ("metal", "rough") else (size, size, 3)) for k in LAYERS} | {"light": ground(case, size)}
    # Level squares hide each other in the same order for every ray: the farthest first.
    for floor in sorted(case["floors"], key=lambda q: -abs(eye[1] - q.get("y", 0))):
        above = eye[1] > floor.get("y", 0)
        if not above and not floor.get("double"):
            continue
        with np.errstate(divide="ignore", invalid="ignore"):
            k = (floor.get("y", 0) - eye[1]) / d[..., 1]
        there = (k > 0) & np.isfinite(k)
        p = eye + d * np.where(there, k, 0)[..., None]
        there &= (np.abs(p[..., 0]) < HALF) & (np.abs(p[..., 2]) < HALF)
        p = np.where(there[..., None], p, 0) * [1, 0, 1]
        m = painted(floor, p)
        if floor.get("mode") == "MASK":
            # In 32 bits, as numbers are stored in a file: mixing equal corners is off by a hair in 64.
            there &= m["alpha"].astype("f4") >= np.float32(floor.get("cutoff", 0.5))
        N = m["normal"] = m["normal"] * (1 if above else -1)
        p = p + [0, floor.get("y", 0), 0]
        if floor.get("unlit"):
            m["diffuse"] = m["specular"] = m["emit"] = np.zeros(p.shape)
            m["light"] = m["base"]
        else:
            m["diffuse"], m["specular"] = f.shade(m["base"], m["metal"], m["rough"], N, f.unit(eye - p), p, lights)
            m["light"] = m["diffuse"] + m["specular"] + m["emit"] + ambient * m["base"] * m["occlusion"][..., None]
        if floor.get("mode") == "BLEND":
            m["light"] = m["alpha"][..., None] * m["light"] + (1 - m["alpha"][..., None]) * out["light"]
        for name in LAYERS:
            out[name] = np.where(there if out[name].ndim == 2 else there[..., None], m[name], out[name])
    return out


# --- comparing --------------------------------------------------------------------

def differs(name, got, want, where=None):
    """None if as many pixels as the limits ask are near enough. Every number has to be one."""
    where = np.ones(want.shape[:2], bool) if where is None else where
    if got.shape != want.shape:
        return f"{name} has the shape {got.shape} and not {want.shape}"
    if n := (~np.isfinite(got)).sum():
        return f"{name} has {n} values that are no numbers"
    if not where.any():
        return f"{name}: there is no pixel to compare"
    off = np.abs(got - want).reshape(*where.shape, -1).max(-1)
    if name in ("diffuse", "specular", "emit", "light"):
        size = np.maximum(want, want[where].max() * 1e-3).reshape(*where.shape, -1)
        off = (np.abs(got - want).reshape(size.shape) / np.maximum(size, 1e-9)).max(-1)
        # Of a dark picture the lit part counts, so that a small light cannot be missed.
        where = where & ((want > want[where].max() * 1e-3).any(-1) | (got > want[where].max() * 1e-3).any(-1))
        limit = LIGHT["relative"]
    else:
        limit = LIGHT["relative"] if name == "normal" else TEXTURE
    if not where.any():
        return None
    good = (off[where] <= limit).mean()
    return f"{name}: {good:.3%} of {where.sum()} pixels are right, the median is off by {np.median(off[where]):.3g}, the worst by {off[where].max():.3g}" if good < LIGHT["share"] else None


def numbers(values):
    return ",".join(repr(float(v)) for v in values)


def options(case):
    return " ".join([f"ambient={case['ambient']}"] if "ambient" in case else []) + (f" background={numbers(case['background'])}" if "background" in case else "")


def shown(file, *lines, show=",".join(LAYERS)):
    """raw for each line, in one start."""
    folders = [OUT / f"{file.stem}-{i}" for i in range(len(lines))]
    for answer in ask(file, [f'raw "{d}" show={show} threads=2 {line}' for d, line in zip(folders, lines)]):
        if answer != {"ok": True}:
            raise RuntimeError(f"{file.name}: {answer}")
    return [arrays(d) for d in folders]


def judged(cases):
    for case in cases:
        try:
            size = case.get("size", SIZE)
            got, want = shown(gltf(case), f"size={size}x{size} {options(case)}")[0], model(case, size)
            yield case["name"], first(*(differs(name, got[name].astype(float), want[name]) for name in LAYERS))
        except RuntimeError as e:
            yield case["name"], str(e)


# --- the cases --------------------------------------------------------------------

def cycles_cases():
    color = [0.9, 0.5, 0.1]
    out = []

    def add(name, eye, light, terms, **floor):
        out.append({"name": f"cycles-{name}", "eye": eye, "lights": [light] if light else [], "floors": [floor], "terms": terms})

    three = ["diffuse", "specular", "dielectric specular"]
    for name, eye, direction in (("mid", MID, [-0.5, -1, 0.6]), ("low", LOW, [0.1, -0.25, 1])):
        for r in (0.1, 0.3, 0.6, 1.0):
            add(f"sun-{name}-rough{r}", eye, SUN | {"direction": direction}, three, color=color, roughness=r, metallic=0)
    for k in (0.5, 1):
        add(f"sun-metal{k}", MID, SUN, three + ["metal"], color=color, roughness=0.4, metallic=k)
    add("lamp", MID, LAMP, three, color=color, roughness=0.4, metallic=0)
    add("spot", MID, SPOT, three, color=color, roughness=0.4, metallic=0)
    for flip in (False, True):
        add("normal-map" + "-flipped-u" * flip, HIGH, SUN, three, color=[1, 1, 1], roughness=0.5, metallic=0, flip=flip, textures={"normal": {"texels": BUMPS, "sampler": NEAREST}})
    for name, ws, wt, transform in (("repeat", "repeat", "repeat", None), ("mirror", "mirror", "mirror", None), ("clamp", "clamp", "clamp", None), ("mirror-repeat", "mirror", "repeat", None), ("moved", "repeat", "repeat", MOVED)):
        for kind in ("nearest", "linear"):
            if (name, kind) == ("mirror-repeat", "linear"):
                # Blender builds two different ways out of nodes before it filters, so it does not filter across the edge of the picture. by_formula has this case.
                continue
            sampler = {"wrapS": ws, "wrapT": wt, "filter": kind}
            add(f"{kind}-{name}", HIGH, None, ["keep" if kind == "nearest" else "decoded first"], color=[1.0, 0.7, 0.4], unlit=True, textures={"base": {"texels": COLORS, "sampler": sampler, "transform": transform}})
    return out


def against_cycles(cases):
    textures, lit = [], []
    for case in cases:
        # A narrow rim is left out, since Cycles decides about an edge in its own way.
        floor, eye, d = case["floors"][0], np.array(case["eye"], float), rays(case, SIZE)
        k = -eye[1] / d[..., 1]
        p = eye + d * k[..., None]
        inside = (k > 0) & (np.abs(p[..., [0, 2]]) < HALF * 0.995).all(-1)
        cycles = {t: np.load(OUT / f"{case['name']}.{t.replace(' ', '_')}.npy").astype(float) for t in case["terms"]}
        try:
            got = shown(OUT / f"{case['name']}.gltf", f"size={SIZE}x{SIZE}")[0]
        except RuntimeError as e:
            (lit if case["lights"] else textures).append((case["name"], str(e)))
            continue
        if not case["lights"]:
            textures.append((case["name"], differs("base", got["base"].astype(float), next(iter(cycles.values())), inside)))
            continue
        # How much is mirrored is what Cycles gives at 0.04 over what it gives in white. The rest goes into the surface, and only without metal.
        metal, white = floor["metallic"], cycles["specular"]
        sure = inside & ((white > 0).all(-1) | (cycles["diffuse"] == 0).all(-1))
        mirrored = np.divide(cycles["dielectric specular"], white, out=np.zeros(white.shape), where=white > 0)
        want = {"diffuse": (1 - metal) * (1 - mirrored) * cycles["diffuse"], "specular": (1 - metal) * cycles["dielectric specular"] + metal * cycles.get("metal", 0)}
        if case["lights"][0]["type"] == "spot":
            # Cycles has 3x^2 - 2x^3 between the same two angles, and the extension x^2.
            ramp = f.spot_ramp(case["lights"][0], f.light_at(case["lights"][0], np.where(inside[..., None], p, 1))[0])
            want = {name: part / (3 - 2 * ramp)[..., None] for name, part in want.items()}
        whys = [differs(name, got[name].astype(float), part, sure) for name, part in want.items()]
        lit.append((case["name"], first(None if sure.sum() > inside.sum() * 0.99 else "too few pixels are sure", *whys)))
    yield "one term at a time against Cycles", "program", lit
    yield "base colour from textures against Cycles", "program", textures


def by_formula():
    def case(name, *floors, lights=(SUN,), eye=MID, **more):
        return {"name": name, "eye": eye, "lights": list(lights), "floors": list(floors)} | more

    grey = {"color": [0.8, 0.6, 0.3], "roughness": 0.4, "metallic": 0}
    yield "spot curve, range and lamps in moved nodes", "spec", judged([
        case("spot", grey, lights=[SPOT]),
        case("spot-default-angles", grey, lights=[{"type": "spot", "intensity": 30, "position": [0, 2, 0], "direction": [0.3, -1, 0]}]),
        case("spot-sharp", grey, lights=[SPOT | {"inner": 0.4999}]),
        case("lamp-range", grey, lights=[LAMP | {"range": 3.0}]),
        case("spot-range", grey, lights=[SPOT | {"range": 3.3}]),
        case("lamp-default-power", grey, lights=[{"type": "point", "position": [0.4, 0.5, 0.1]}]),
        case("spot-mirrored", grey, lights=[SPOT | {"under": [-1, 1, 1], "direction": [-0.6, -1, -0.1]}]),
        case("spot-scaled", grey, lights=[SPOT | {"under": [1.3, 1.3, 1.3], "range": 5.0}]),
        case("sun-mirrored", grey, lights=[SUN | {"under": [2, 2, -2]}]),
        case("several", grey, lights=[SUN, LAMP, SPOT, LAMP | {"position": [2, 1, -2], "color": [0.1, 0.4, 1]}]),
        case("lamp-below", grey, lights=[LAMP | {"position": [0, -1, 0]}, LAMP | {"intensity": 1}]),
    ])

    mr = rng.integers(0, 256, (8, 8, 3), np.uint8)
    base = {"texels": COLORS}
    yield "metal and roughness", "spec", judged([
        case("mixed-half", grey | {"metallic": 0.5}), case("mixed-lamp", grey | {"metallic": 0.3, "roughness": 0.7}, lights=[LAMP]),
        case("mixed-texture", grey | {"metallic": 0.9, "roughness": 0.8, "textures": {"mr": {"texels": mr}, "base": base}}),
        case("mixed-defaults", {}), case("rough-zero", grey | {"roughness": 0}, lights=[LAMP]),
    ])

    leaning = [f.unit(np.array(v, float)).tolist() for v in ([0.3, 1, 0], [0, 1, 0.4], [-0.5, 1, 0.2], [0, 1, -0.3])]
    bumps = {"normal": {"texels": BUMPS}}
    turned = [[0.6, 0, 0.8, -1]] * 4
    white = {"roughness": 0.5, "metallic": 0}
    yield "directions: smooth, from a map, from below", "spec", judged([
        case("smooth", white | {"normals": leaning}),
        case("no-normals", white | {"normals": "none", "textures": bumps}),
        case("map-scale0.5", white | {"textures": {"normal": {"texels": BUMPS, "scale": 0.5}}}), case("map-scale2", white | {"textures": {"normal": {"texels": BUMPS, "scale": 2}}}),
        case("map-smooth", white | {"normals": leaning, "textures": bumps}),
        case("map-tangents", white | {"tangents": turned, "textures": bumps}), case("map-tangents-ignored", white | {"normals": "none", "tangents": turned, "textures": bumps}),
        case("map-tangents-mirrored", white | {"tangents": turned, "textures": bumps, "scale": [-1, 1, 1]}), case("map-mirrored", white | {"textures": bumps, "scale": [-1, 1, 1]}),
        case("map-flipped-u", white | {"flip": True, "textures": bumps}),
        case("map-moved", white | {"textures": {"normal": {"texels": BUMPS, "transform": MOVED}}}), case("map-second-uv", white | {"textures": {"normal": {"texels": BUMPS, "set": 1}}}),
        case("map-from-below", white | {"double": True, "textures": bumps}, eye=[2, -4, 3], lights=[SUN | {"direction": [-0.5, 1, 0.6]}]),
        case("tangents-from-below", white | {"double": True, "tangents": turned, "normals": leaning, "textures": bumps}, eye=[2, -4, 3], lights=[SUN | {"direction": [-0.5, 1, 0.6]}, SUN]),
        # Seen from right above, a lamp right below is exactly opposite, and the way half between the two has no length.
        case("lamp-behind", white | {"normals": [[0, -1, 0]] * 4}, eye=[0, 4, 0], size=65, lights=[LAMP | {"position": [0, -2, 0]}]),
    ])

    glow = {"emissive": [0.2, 1, 0.6], "textures": {"emissive": {"texels": COLORS}}}
    dim = {"occlusion": {"texels": mr, "strength": 0.6}}
    yield "given-off light, ambient light and occlusion, no lamp", "spec", judged([
        case("emission", grey | {"emissive": [0.5, 0.2, 0]}), case("emission-texture", grey | glow, lights=[LAMP]),
        case("occlusion-no-ambient", grey | {"textures": dim}), case("occlusion-ambient", grey | {"textures": dim}, ambient=0.7),
        case("occlusion-strength1", grey | {"metallic": 1, "textures": {"occlusion": {"texels": mr}}}, ambient=2),
        case("no-lamp", grey, lights=[]), case("no-lamp-no-ambient", grey | {"textures": dim}, lights=[], ambient=0),
        case("no-lamp-all", grey | glow | {"textures": glow["textures"] | dim | {"base": base}}, lights=[]),
    ])

    wide = rng.integers(0, 65536, (8, 8, 3), np.uint16)
    corners = [[1, 0.2, 0.1], [0.1, 0.9, 0.3], [0.2, 0.1, 1], [0.8, 0.8, 0]]
    yield "colour: at the corners, the second uv, kinds of PNG, unlit", "spec", judged([
        case("corners-3", grey | {"colors": corners}), case("corners-4", grey | {"colors": [[*c, 0.5] for c in corners], "textures": {"base": base}}),
        case("corners-bytes", grey | {"colors": rng.integers(0, 256, (4, 4), np.uint8)}),
        case("second-uv", grey | {"textures": {"base": base | {"set": 1}, "emissive": base}, "emissive": [1, 1, 1]}),
        case("second-uv-by-transform", grey | {"textures": {"base": base | {"set": 1, "transform": MOVED | {"texCoord": 1}}}}),
        case("picture-16-bit", grey | {"textures": {"base": {"texels": wide}}}), case("picture-grey", grey | {"textures": {"base": {"texels": COLORS[..., :1]}}}),
        case("picture-one-texel", grey | {"textures": {"base": {"texels": COLORS[:1, :1]}}}), case("picture-two-ways", grey | {"textures": {"base": {"texels": COLORS, "sampler": {"wrapS": "mirror", "wrapT": "repeat"}}}}), case("picture-clamp-mirror", grey | {"textures": {"base": {"texels": COLORS, "sampler": {"wrapS": "clamp", "wrapT": "mirror"}}}}),
        case("picture-odd", grey | {"textures": {"base": {"texels": COLORS[:3, :5], "sampler": {"wrapS": "mirror"}}}}),
        case("unlit", grey | glow | {"unlit": True}, ambient=1),
    ])

    yield "kinds of picture files, as Pillow reads them", "program", judged(kinds_of_files())
    yield "a picture that ends too soon, where it is needed and where not", "own", broken_file()

    cut = {"mode": "MASK", "textures": {"base": {"texels": ALPHA}}}
    clear = {"mode": "BLEND", "textures": {"base": {"texels": ALPHA}}}
    under = {"y": -1, "color": [0.2, 0.3, 0.9], "roughness": 0.7, "metallic": 0}
    half = np.full((2, 2, 4), 128, np.uint8)
    yield "cut-out and see-through", "spec", judged([
        case("cut", grey | cut, under), case("cut-high", grey | cut | {"cutoff": 0.8}, under), case("cut-nearest", grey | {"mode": "MASK", "textures": {"base": {"texels": ALPHA, "sampler": NEAREST}}}, under),
        case("cut-by-corners", grey | {"mode": "MASK", "colors": [[1, 1, 1, 0], [1, 1, 1, 1], [1, 1, 1, 0.4], [1, 1, 1, 0.9]]}, under),
        case("cut-at-the-limit", {"mode": "MASK", "cutoff": 0.25, "alpha": 0.25}, under), case("cut-all", grey | {"mode": "MASK", "cutoff": 1.5}, under),
        case("opaque-ignores-alpha", grey | {"alpha": 0.1, "textures": {"base": {"texels": ALPHA}}}, under),
        case("clear", grey | clear, background=[0.1, 0.5, 0.2]), case("clear-on-ground", grey | clear),
        case("clear-glows", grey | clear | {"emissive": [1, 0.4, 0]}, under, ambient=0.2),
        case("clear-three", under | clear | {"y": -0.5}, grey | {"mode": "BLEND", "alpha": 0.3, "y": 0.6}, under, {"mode": "BLEND", "color": [1, 0, 0], "alpha": 0.6, "unlit": True}),
        case("clear-behind", {"y": -1.5, "mode": "BLEND", "alpha": 0.5}, under, grey | cut), case("clear-zero", grey | {"mode": "BLEND", "alpha": 0, "emissive": [1, 1, 1]}, under),
        case("clear-half", grey | {"mode": "BLEND", "textures": {"base": {"texels": half}}}, under),
    ])

    pictures = []
    for made in (case("picture-made", grey | clear, under | {"emissive": [0.9, 0, 0.3]}, lights=[LAMP, SUN]), case("picture-cut", grey | cut, lights=[])):
        file = gltf(made)
        pictures += [(f"{made['name']}, {name}", why) for name, why in picture(file, options(made), 64, 48)]
    yield "the picture is raw light through the sRGB curve", "spec", pictures


def kinds_of_files():
    """Pictures as other programs write them, stored by Pillow and read back by it."""
    y, x = np.mgrid[0:48, 0:64] / 64
    smooth = Image.fromarray(np.uint8(np.stack([x, 0.5 + 0.4 * np.sin(5 * y), 1 - x * y, 0.2 + 0.8 * y], -1) * 255))
    noise = Image.fromarray(np.kron(ALPHA, np.ones((4, 4, 1), np.uint8)))
    colors, holes = noise.convert("RGB"), {"transparency": bytes(range(0, 256, 4))}
    ways = {
        "palette": (colors.quantize(64), "PNG", {}), "palette-with-holes": (colors.quantize(64), "PNG", holes), "palette-of-3": (colors.quantize(3), "PNG", {"bits": 2}),
        "one-bit": (colors.convert("1"), "PNG", {}), "grey": (colors.convert("L"), "PNG", {}), "grey-alpha": (noise.convert("LA"), "PNG", {}), "one-clear-colour": (Image.new("RGB", (4, 4), (9, 200, 30)), "PNG", {"transparency": (9, 200, 30)}),
        "jpeg": (smooth.convert("RGB"), "JPEG", {"quality": 90}), "jpeg-full-colour": (colors, "JPEG", {"quality": 95, "subsampling": 0}), "jpeg-progressive": (smooth.convert("RGB"), "JPEG", {"progressive": True}), "jpeg-grey": (smooth.convert("L"), "JPEG", {}),
    }
    for name, (image, kind, how) in ways.items():
        data = io.BytesIO()
        image.save(data, kind, **how)
        texels = np.asarray(Image.open(io.BytesIO(data.getvalue())).convert("RGBA"))
        texture = {"file": data.getvalue(), "texels": texels, "sampler": NEAREST}
        yield {"name": f"file-{name}", "eye": MID, "lights": [], "floors": [{"mode": "BLEND", "unlit": True, "textures": {"base": texture}}]}


def broken_file():
    """The header of the picture is whole, so check finds no fault, and its data ends in the middle."""
    case = {"name": "file-broken", "eye": MID, "lights": [], "floors": [{"unlit": True, "textures": {"base": {"texels": COLORS, "file": png(COLORS)[:120]}}}]}
    file = gltf(case)
    for command, want in ((["raw", file, "-o", OUT / "file-broken", "--show", "base"], 1), (["draw", file, "-o", OUT / "file-broken.png"], 1), (["raw", file, "-o", OUT / "file-broken", "--show", "depth"], 0), (["tree", file], 0)):
        out = run(*command)
        good = out.returncode == want and (want == 0 or not out.stdout and len(out.stderr.splitlines()) == 1 and "image 0" in out.stderr)
        yield " ".join([command[0], *map(str, command[5:])]), None if good else f"exits with {out.returncode}: {out.stderr!r}"


def picture(file, more, width, height):
    """draw against the raw light, also with four points for each pixel and brighter or darker."""
    for smooth in (1, 2):
        for exposure in (1, 0.3, 2.5):
            out = OUT / f"{file.stem}.png"
            folder = OUT / f"{file.stem}-raw"
            asked = [f'raw "{folder}" show=light size={width * smooth}x{height * smooth} threads=2 {more}', f'draw "{out}" size={width}x{height} smooth={smooth} exposure={exposure} threads=2 {more}']
            why = next((str(a) for a in ask(file, asked) if a != {"ok": True}), None)
            if not why:
                light = arrays(folder)["light"].astype(float).reshape(height, smooth, width, smooth, 3).mean((1, 3))
                off = np.abs(np.asarray(Image.open(out).convert("RGB")) / 255 - f.srgb_encode(np.clip(light * exposure, 0, 1))).max()
                why = None if off <= PICTURE else f"a pixel is off by {off * 255:.1f} of 255"
            yield f"{smooth}x{smooth} points, exposure {exposure}", why


# Real models with lamps of their own. The first has five, and a see-through part. The second has a camera, a lamp and an unlit bulb.
REAL = ["LightsPunctualLamp", "TrafficCone"]
VIEWS = ("front", "behind")


def real_jobs():
    import reader  # shapes.py knows where it is

    corners = {n: reader.pose(reader.Gltf(path_of(n)))[0] for n in REAL}
    return [dict(model=str(path_of(n)), camera=camera(corners[n], v), width=256, height=144) for n in REAL for v in VIEWS]


def against_real(jobs, answers):
    sums, colours, pictures, threads, brightest = [], [], [], [], {}
    for i, job in enumerate(jobs):
        file, view = path_of(REAL[i // 2]), f"size=256x144 {words(job['camera'])}"
        name = f"{file.stem} {VIEWS[i % 2]}"
        try:
            plain, bright, again = shown(file, view, f"{view} ambient=0.2", f"{view} threads=1", show=",".join(LAYERS + ["depth"]))
        except RuntimeError as e:
            sums.append((name, str(e)))
            colours.append((name, str(e)))
            continue
        threads.append((name, same(plain, again, *LAYERS)))
        materials, seen = json.loads(file.read_text())["materials"], answers[f"{i}.material"].reshape(144, 256)
        with np.errstate(invalid="ignore"):
            hit = np.isfinite(plain["depth"]) & (np.abs(plain["depth"] / answers[f"{i}.distance"].reshape(144, 256) - 1) < 1e-5)
        for number in np.unique(seen[hit]):
            m, here = materials[number], hit & (seen == number)
            if number < 0 or here.sum() < 50:
                continue
            what = f"{name}, material {number}"
            unlit = "KHR_materials_unlit" in m.get("extensions", {})
            want = colour_of(file, m, answers[f"{i}.uv"].reshape(144, 256, 2))[..., :3]
            colours.append((what, differs("base", plain["base"].astype(float), want, here)))
            if m.get("alphaMode") == "BLEND":
                continue
            total = plain["base"] if unlit else plain["diffuse"] + plain["specular"] + plain["emit"]
            more = 0 if unlit else 0.2 * plain["base"]
            brightest[file.stem, number] = max(brightest.get((file.stem, number), 0), total[here].max())
            sums.append((what, first(differs("light", plain["light"].astype(float), total.astype(float), here), differs("light", bright["light"].astype(float), (total + more).astype(float), here))))
        pictures += [(f"{name}, {what}", why) for what, why in picture(file, words(job["camera"]), 128, 72)]
    # One side of a surface may be in the dark, but not both.
    sums += [(f"{model}, material {number} is lit", None if most > 0 else "nothing shines on it in any view") for (model, number), most in brightest.items()]
    yield "real models: the terms add up to the light", "spec", sums
    yield "real models: base is the texture at the uv of Blender's rays", "program", colours
    yield "real models: the picture is raw light through the sRGB curve", "spec", pictures
    yield "real models: 1 and 2 threads give the same bytes", "own", threads


def checks():
    OUT.mkdir(parents=True, exist_ok=True)
    cases, jobs = cycles_cases(), real_jobs()
    for case in cases:
        gltf(case)
    keep = lambda c: {"name": c["name"], "size": SIZE, "terms": c["terms"], "light": (c["lights"] or [None])[0], "material": {k: c["floors"][0].get(k, 1) for k in ("color", "roughness", "metallic")}}
    (OUT / "cases.json").write_text(json.dumps([keep(c) for c in cases]))
    answers = blender(OUT, jobs, "blender_light.py", "blender_rays.py")
    yield from against_real(jobs, answers)
    yield from against_cycles(cases)
    yield from by_formula()
