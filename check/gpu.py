"""What `--gpu` draws, sample by sample against the software renderer. The program in check/gpu/ judges by the rules of ADR-002 of the GPU renderer.

The reference is e3d's own software renderer, run live, so those checks count as "own". Its answers stand against other programs in the other topics.
The formulas of the specification are asked of the GPU too, and those checks are "spec".

`uv run --with numpy --with pillow check/gpu.py` prints the numbers for "scenes" in limits.json, from the software renderer alone.
"""
import json, math, shutil, subprocess, sys, threading
from concurrent.futures import ThreadPoolExecutor

import numpy as np

import light, shapes, tool
from tool import E3D, LIMITS, ROOT, TMP, Made, ask, run

ARRAYS = ["depth", "position", "face", "node", "normal", "base", "metal", "rough", "diffuse", "specular", "emit", "light"]
# The one place that says what `--gpu` can show already: names of arrays, "clear" for see-through surfaces, and "draw" for finished pictures, which need "light".
# While it is empty, `make test` leaves this topic out, and `make test TOPIC=gpu` asks for everything and fails.
# Phase 1 writes ["depth", "position", "face", "node"], and the last phase that adds something ARRAYS + ["clear", "draw"].
BUILT = ["depth", "position", "face", "node"]

OUT = TMP / "gpu"
JUDGE = ROOT / "target/judge/release/judge"
GPU = LIMITS["gpu"]
SMALL, LARGE = "320x200", "1280x800"


# --- the scenes -------------------------------------------------------------------

def triangles(corners):
    corners = np.reshape(corners, (-1, 3))
    return corners, np.arange(len(corners))


def square(size, z, lean=(0, 0)):
    corners = np.array([[-size, -size], [size, -size], [size, size], [-size, -size], [size, size], [-size, size]], float)
    return np.column_stack([corners, corners @ lean + z])


def colour(r, g, b, a=1.0, rough=0.5, metal=0.0, **more):
    return {"doubleSided": True, "pbrMetallicRoughness": {"baseColorFactor": [r, g, b, a], "roughnessFactor": rough, "metallicFactor": metal}} | more


CLEAR = {"alphaMode": "BLEND"}
LAMPS = {
    "extensionsUsed": ["KHR_lights_punctual", "KHR_texture_transform"],
    "extensions": {"KHR_lights_punctual": {"lights": [
        {"type": "point", "intensity": 30, "color": [1, 0.7, 0.4]}, {"type": "spot", "intensity": 60, "range": 9, "spot": {"innerConeAngle": 0.2, "outerConeAngle": 0.6}}]}},
}
AT_LAMPS = [{"translation": [1.5, 1, 3], "extensions": {"KHR_lights_punctual": {"light": 0}}}, {"translation": [-0.5, 0.3, 4], "extensions": {"KHR_lights_punctual": {"light": 1}}}]


def save(name, parts, nodes=(), **rest):
    """One mesh and one node for each material and its corners."""
    made = Made([*({"mesh": i} for i in range(len(parts))), *nodes], materials=[m for m, _ in parts], **rest)
    for i, (_, corners) in enumerate(parts):
        made.mesh(*triangles(corners), i)
    return made.save(name, OUT / "made")


def textured():
    """Squares with pictures: uv from 0 to 1000, uv that start at 1000.3, the second uv with a moved picture of 16 bits, a large one with cut-outs, and bumps."""
    rng = np.random.default_rng(3)
    small, wide = rng.integers(0, 256, (8, 8, 4), np.uint8), rng.integers(0, 65536, (50, 50, 3), np.uint16)
    small[..., 3] = np.where(np.add.outer(range(8), range(8)) % 3, 255, 0)
    moved = {"KHR_texture_transform": {"scale": [2.3, 0.9], "rotation": 0.4, "offset": [0.1, -0.2]}}
    uvs = [((0, 1000), (0, 1)), ((1000.3, 1001.1), (0, 1)), ((0, 1), (-1.3, 1.7)), ((0, 1), (0, 1)), ((0.1, 0.8), (0, 1)), ((0, 1), (0, 1))]
    look = [
        {"baseColorTexture": {"index": 0}}, {"baseColorTexture": {"index": 0}, "metallicFactor": 0.2, "roughnessFactor": 0.4}, {"baseColorTexture": {"index": 1, "texCoord": 1, "extensions": moved}, "roughnessFactor": 0.6},
        {"baseColorTexture": {"index": 2}, "roughnessFactor": 0.7, "metallicFactor": 0}, {"metallicRoughnessTexture": {"index": 1}, "baseColorFactor": [0.9, 0.5, 0.2, 1]}, {"metallicFactor": 1, "roughnessFactor": 0},
    ]
    materials = [{"pbrMetallicRoughness": l, "doubleSided": True} for l in look]
    materials[2]["occlusionTexture"] = {"index": 0, "texCoord": 1, "strength": 0.7}
    materials[3] |= {"alphaMode": "MASK"}
    materials[4]["normalTexture"] = {"index": 3}
    materials[5] |= {"emissiveFactor": [0.3, 0.1, 0], "emissiveTexture": {"index": 0}}
    made = Made([*({"mesh": i} for i in range(6)), *AT_LAMPS], materials=materials, samplers=[{}, {"wrapS": 33648, "wrapT": 33071}, {"magFilter": 9728}], **LAMPS)
    made.json["images"] = [{"bufferView": made.view(light.png(p)), "mimeType": "image/png"} for p in (small[..., :3], wide, small, light.BUMPS)]
    made.json["textures"] = [{"source": 0, "sampler": 0}, {"source": 1, "sampler": 1}, {"source": 2, "sampler": 0}, {"source": 3, "sampler": 1}]
    grid = np.linspace(0, 1, 5)
    for i, sets in enumerate(uvs):
        n = grid if i == 5 else grid[::4]
        i0, j0 = (a.ravel() for a in np.meshgrid(n, n))
        x, y = i % 3 - 1.5, 0.05 - i // 3
        cells = [k + j * len(n) for j in range(len(n) - 1) for k in range(len(n) - 1)]
        faces = [[c, c + 1, c + len(n) + 1, c, c + len(n) + 1, c + len(n)] for c in cells]
        place = np.column_stack([x + i0 * 0.95, y + j0 * 0.9, 0.2 * i0 + (0.2 * np.sin(4 * j0) if i == 5 else 0)])
        # Smooth over the last one, which mirrors the lamps.
        normal = np.column_stack([-0.2 + 0 * i0, (-0.8 * np.cos(4 * j0) if i == 5 else 0 * j0), 1 + 0 * i0])
        normal /= np.linalg.norm(normal, axis=1)[:, None]
        uv = {f"TEXCOORD_{k}": made.add(np.column_stack([low + (high - low) * i0, low + (high - low) * j0]), "VEC2") for k, (low, high) in enumerate(sets)}
        made.mesh(place, faces, i, NORMAL=made.add(normal, "VEC3"), **uv)
    return made.save("textured", OUT / "made")


def equal():
    """Cut-out squares whose alpha is the limit in every corner, so nothing may be cut out: (alpha of the corners, limit, factor)."""
    cases = [(0.5, 0.5, 1), (1, 1, 1), (0.1, 0.1, 1), (0.3, 0.3, 1), (0.7, 0.7, 1), (0.9, 0.9, 1), (0.5, 0.35, 0.7), (1, 0.7, 0.7), (128, 128 / 255, 1), (77, 77 / 255, 1), (255, 1, 1), (255, 0.4, 0.4)]
    made = Made([{"mesh": i} for i in range(len(cases))], materials=[colour(0.9, 0.6, 0.2, a=factor) | {"alphaMode": "MASK", "alphaCutoff": least} for _, least, factor in cases])
    for i, (alpha, *_) in enumerate(cases):
        bytes_ = alpha > 1
        colors = made.add([[255 if bytes_ else 1] * 3 + [alpha]] * 6, "VEC4", "u1" if bytes_ else "<f4")
        if bytes_:
            made.json["accessors"][colors]["normalized"] = True
        # Each one leans another way.
        made.mesh(*triangles(square(0.45, 0, (0.1 * i - 0.5, 0.3 - 0.07 * i)) + [i % 4 - 1.5, 1 - i // 4, 0]), i, COLOR_0=colors)
    return made.save("equal", OUT / "made")


def made_scenes():
    """Small scenes that are hard, and that no sample model shows: (name, file, options, see-through)."""
    rng = np.random.default_rng(20261225)
    some = lambda n, size: rng.uniform(-1.6, 1.6, (n, 1, 3)) + rng.normal(size=(n, 3, 3)) * size
    red, blue, green = (0.9, 0.2, 0.1), (0.1, 0.2, 0.9), (0.2, 0.8, 0.3)
    front = "eye=0,0,5 look=0,0,0"
    same = some(30, 0.5)
    # The first of the same triangles is red, in front of or behind others.
    yield "twins", save("twins", [(colour(*red), same), (colour(*blue), same), (colour(*green), some(30, 0.5))]), front, False
    yield "textured", textured(), "eye=0,-0.2,2.6 look=0,0,0 ambient=0.2", False
    yield "alpha as high as its limit", equal(), "eye=0.3,0.2,4 look=0,0,0", False
    far = 10 ** rng.uniform(-2.5, 5, (3000, 1))
    place = np.concatenate([rng.uniform(-0.6, 0.6, (3000, 2)), -np.ones((3000, 1))], 1) * far
    spread = place[:, None] + rng.normal(size=(3000, 3, 3)) * far[:, None] * 0.05
    yield "3 mm to 100 km", save("range", [(colour(*red), spread[::3]), (colour(*green, metal=0.8), spread[1::3]), (colour(*blue, rough=0.2), spread[2::3])]), "eye=0,0,0 look=0,0,-1", False
    # In strips, each ten times as long as the one before. A triangle that starts here and ends there leaves 32 bits few digits for what is here.
    ends = [-2, 10, 100, 1e3, 1e4, 1e5]
    floor = [square(1, 0)[:, [0, 2, 1]] * [b, 1, -(b - a) / 2] - [0, 0, (a + b) / 2] for a, b in zip(ends, ends[1:])]
    yield "a floor to the horizon", save("floor", [(colour(0.6, 0.5, 0.4), np.concatenate(floor)), (colour(*blue), some(20, 0.3) + [0, 1, -6])], AT_LAMPS, **LAMPS), "eye=0,0.5,0 look=0.3,0.45,-1", False
    lens = {"cameras": [{"type": "orthographic", "orthographic": {"xmag": 3, "ymag": 2, "znear": 0, "zfar": 9}}]}
    grid = some(300, 0.4) - [0, 0, 4]
    yield "an orthographic camera", save("flat", [(colour(*red), grid[::2]), (colour(*green, metal=0.6), grid[1::2])], [{"camera": 0}], **lens), "", False
    level = lambda n: (lambda t: np.concatenate([t, t @ [[0.3], [0.7]]], 2))(rng.uniform(-1.8, 1.8, (n, 3, 2)))
    yield "solid ones in one plane", save("level", [(colour(*c), level(3)) for c in (red, green, blue)]), front, False
    panes = lambda n, size: [(colour(*rng.uniform(0, 1, 3), a=rng.uniform(0.2, 0.8), **CLEAR), some(1, size)) for _ in range(n)]
    yield "crossing panes", save("crossing", panes(25, 0.8) + [(colour(*green), some(8, 0.4))], AT_LAMPS, **LAMPS), front, True
    yield "panes in one plane", save("panes", [(colour(*rng.uniform(0, 1, 3), a=rng.uniform(0.3, 0.7), **CLEAR), level(1)) for _ in range(6)] + [(colour(*green), some(8, 0.4))]), front, True
    yield "twins of panes", save("pane-twins", [(colour(*c, a=0.5, **m), same[:12]) for c, m in ((red, CLEAR), (blue, CLEAR), (green, {}), (blue, CLEAR))]), front, True


def outline():
    """Beside the edge of a cut-out surface: the software renderer sees nothing at a sample, and the arrays have the surface there."""
    # A sample is 1 metre wide. Alpha at the sample, by how much it grows from there to the next sample on the right, how far away the edge is, how far off the depth is, and what the judge has to say.
    cases = {
        "alpha reaches the limit only at the sample": (0.50003, 0.06, 1 / 512, 0, "step"),
        "alpha reaches the limit only inside": (0.49997, -0.06, 1 / 512, 0, "step"),
        "alpha is below the limit at both": (0.49997, 0.06, 1 / 512, 0, "wrong"),
        "the edge is two steps away": (0.50003, 0.06, 1 / 128, 0, "wrong"),
        "another depth": (0.50003, 0.06, 1 / 512, 0.001, "wrong"),
    }
    cut, tall = colour(1, 1, 1) | {"alphaMode": "MASK"}, 2 * len(cases)
    lens = {"cameras": [{"type": "orthographic", "orthographic": {"xmag": 8, "ymag": tall, "znear": 0.5, "zfar": 9}}]}
    made = Made([*({"mesh": i} for i in range(len(cases))), {"camera": 0, "translation": [0, 0, 1]}], materials=[cut], **lens)
    for i, (alpha, grows, away, *_) in enumerate(cases.values()):
        corners = square(1, 0) * [1.5, 1.5, 1] + [-1 - away, tall - 1.5 - 4 * i, 0]
        made.mesh(*triangles(corners), COLOR_0=made.add([[1, 1, 1, alpha + grows * (x - 0.5)] for x, *_ in corners], "VEC4"))
    file, folder = made.save("outline", OUT / "made"), OUT / "outline"
    # Node 0 is the file itself.
    for i, (name, (*_, off, says)) in enumerate(cases.items()):
        yield name, planted(file, f"size=16x{2 * tall}", folder, [8, 4 * i + 1], says, node=i + 1, depth=1 + off, position=[0.5, tall - 1.5 - 4 * i, 0], face=[0, 0, 1])
    # The same in a real picture. The numbers are what the GPU drew when it had to pack the scene in blocks of 300 samples.
    drawn = {"node": 4, "depth": 3.0246923, "position": [-1.5000045, -0.5724844, -1.0284565e-06], "face": [-0.20601049, 0, 0.9785498]}
    yield "the scene textured", planted(textured(), "size=640x400 eye=0,-0.2,2.6 look=0,0,0", folder, [37, 307], "step", **drawn)


def close():
    """Two surfaces behind each other, and the arrays have the farther one. In front is a third that is nearer than the near plane, so nobody sees it."""
    for name, off, says in (("a difference that 32 bits do not hold", 1e-6, "plane"), ("a difference that they hold", 1e-5, "wrong")):
        # Moved to the side, since no edge may be near the sample. That would be an excuse too.
        parts = [(colour(1, 1, 1), square(size, z) + [size / 5, 0, 0]) for size, z in ((0.01, 4.9995), (1, 0), (1, -off))]
        yield name, planted(save("close", parts), "size=9x9 eye=0,0,5 look=0,0,0", OUT / "close", [4, 4], says, own=2, node=3, depth=5 + off, position=[0, 0, -off], face=[0, 0, 1])


def planted(file, options, folder, at, says, own=-1, **drawn):
    """The software renderer's own arrays with other numbers at one sample. The judge has to call just that one `says`."""
    shutil.rmtree(folder, ignore_errors=True)
    if "error" in (answer := ask(file, [f'raw "{folder}" show={",".join(drawn)} {options}'])[0]):
        return answer["error"]
    for name, value in drawn.items():
        array = np.load(folder / f"{name}.npy")
        if name == "node" and array[at[1], at[0]] != own:
            return "the software renderer sees something else there"
        array[at[1], at[0]] = value
        np.save(folder / f"{name}.npy", array)
    got = judge(f'"{file}" raw="{folder}" {options}')
    return None if got.get(says) == 1 and got["right"] == got["samples"] - 1 else str(got)


# Real models in larger pictures, hard views and poses in motion.
REAL = {
    "DamagedHelmet": "", "Sponza": "eye=-8,2,0 look=5,3,0 fov=60", "BrainStem": "play=0 time=1.3", "CesiumMan": "play=0 time=0.7", "Fox": "play=1 time=0.4", "MorphStressTest": "play=0 time=1",
    "TextureSettingsTest": "", "TextureTransformTest": "", "NormalTangentMirrorTest": "", "MetalRoughSpheres": "", "LightsPunctualLamp": "", "AlphaBlendModeTest": "", "GlassVaseFlowers": "",
}


def scenes():
    """(name, file, options, size, see-through)"""
    out = [(name, file, options, "640x400", clear) for name, file, options, clear in made_scenes()]
    for name in REAL | dict.fromkeys(n for n in shapes.MODELS if n not in shapes.REFUSED):
        file = shapes.path_of(name)
        clear = any(m.get("alphaMode") == "BLEND" for m in json.loads(file.read_text()).get("materials", []))
        out += [(f"{name} in motion" if "play" in REAL[name] else name, file, REAL[name], LARGE, clear)] if name in REAL else []
        out += [(f"{name} small", file, "", SMALL, clear)] if name in shapes.MODELS else []
    return out


# --- the judge ----------------------------------------------------------------------

class judge:
    """The program of check/gpu/, one for each thread, which stays open."""
    own, all = threading.local(), []

    def __new__(cls, line):
        if not hasattr(cls.own, "program"):
            cls.own.program = subprocess.Popen([JUDGE], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
            cls.all.append(cls.own.program)
        cls.own.program.stdin.write(line + "\n")
        cls.own.program.stdin.flush()
        return json.loads(cls.own.program.stdout.readline() or '{"error": "the judge ended"}')

    @classmethod
    def end(cls):
        for program in cls.all:
            program.stdin.close()
            program.wait(60)
        cls.all, cls.own = [], threading.local()


def build():
    subprocess.run(["cargo", "build", "-q", "--release", "-j", "2", "--manifest-path", ROOT / "check/gpu/Cargo.toml", "--target-dir", ROOT / "target/judge"], check=True)


def wrong(name, got):
    """What is wrong with an answer of the judge, or None."""
    if "error" in got:
        return got["error"]
    hit, least = max(got["hit"], 1), GPU["scenes"][name]
    say = "; ".join(f"{w['term']} at {w['at'][0]},{w['at'][1]} is {w['by']:.3g} limits off" for w in got["worst"])
    if got["wrong"] or not got["whole"]:
        return f"{got['wrong']} samples{'' if got['whole'] else ' and more'} are wrong: {say}"
    if got["judged"] / hit < least["judged"]:
        return f"only {got['judged'] / hit:.4f} of the samples can be judged, and {least['judged']} have to be"
    if got["step"] / hit > GPU["excused"]:
        return f"{got['step']} of {hit} samples need a step"
    if got["plane"] / hit > max(GPU["excused"], least.get("plane", 0)):
        return f"{got['plane']} of {hit} samples have another order in one plane"
    if picture := got.get("picture"):
        if picture["wrong"]:
            return f"{picture['wrong']} pixels are not those of their samples, the worst at {picture['worst']['at']} by {picture['worst']['by']:.3g} limits"
        # Another order in one plane may change whole areas of the picture.
        if "plane" in least:
            return None
        if picture["near"] / picture["pixels"] < GPU["near"]:
            return f"only {picture['near'] / picture['pixels']:.4f} of the pixels are within a step of 8 bits"
        if got["flip"] > GPU["flip"]:
            return f"the finished picture has a FLIP of {got['flip']:.4f}"
    return None


def ask_scene(scene, show, draw, flag, how=ask):
    """The real program writes the arrays and the picture, and the judge looks at them."""
    name, file, options, size, _ = scene
    folder = OUT / name.replace(" ", "-")
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    lines, smooth = [f'raw "{folder}/raw" show={",".join(show)} size={size} threads=1 {options}{flag}'], f'picture="{folder}/draw.png" smooth=2'
    if draw := draw and size != SMALL:
        half = "x".join(str(int(n) // 2) for n in size.split("x"))
        lines.append(f'draw "{folder}/draw.png" size={half} smooth=2 threads=1 {options}{flag}')
    if bad := [a["error"] for a in how(file, lines) if "error" in a]:
        return {"error": bad[0]}
    got = judge(f'"{file}" size={size} raw="{folder}/raw" {smooth if draw else ""} {options}')
    if draw and "picture" in got:
        run("draw", file, "-o", folder / "soft.png", "--size", half, *(f"--{o}" for o in options.split()))
        got["flip"] = json.loads(run("compare", folder / "soft.png", folder / "draw.png").stdout)["flip"]
    shutil.rmtree(folder)
    return got


def judged(some, show, draw, flag, how=ask):
    def one(scene):
        try:
            return scene[0], wrong(scene[0], ask_scene(scene, show, draw, flag, how))
        except Exception as e:
            return scene[0], f"{type(e).__name__}: {e}"

    with ThreadPoolExecutor(2) as pool:
        yield from pool.map(one, some)


def checks():
    build()
    assert set(BUILT) <= {*ARRAYS, "clear", "draw"}, "an unknown word in BUILT"
    built = BUILT or [*ARRAYS, "clear", "draw"]
    show, clear, draw = [a for a in ARRAYS if a in built], "clear" in built, "draw" in built
    every = scenes()
    every_shown = [s for s in every if clear or not s[4]]
    # The judge first: what the software renderer itself writes has to be right.
    yield "the judge passes the software renderer's own arrays", "own", judged([s for s in every if s[3] == "640x400"], ARRAYS, True, "")
    bad = {"an unknown word": "smoth=2", "an unknown array": f'raw="{ROOT / "check"}"'}
    file = every[0][1]
    yield "the judge refuses what it does not know", "own", [(k, None if "error" in judge(f'"{file}" size=8x8 {v}') else "it answers") for k, v in bad.items()]
    yield "the judge at the edge of a cut-out surface", "own", outline()
    yield "the judge at two surfaces that are as deep as each other", "own", close()
    yield "made scenes as the software renderer has them", "own", judged([s for s in every_shown if s[3] == "640x400"], show, draw, " gpu")
    yield "models as the software renderer has them", "own", judged([s for s in every_shown if s[3] == SMALL], show, draw, " gpu")
    yield "large models as the software renderer has them", "own", judged([s for s in every_shown if s[3] == LARGE], show, draw, " gpu")
    judge.end()
    if set(light.LAYERS) <= set(built):
        # The same cases as in light.py, with the word gpu in each line.
        light.ask = lambda file, lines: ask(file, [f"{line} gpu" for line in lines])
        try:
            for name, source, cases in light.by_formula():
                # The broken file is started without a session, so it would only ask the software renderer again.
                if source != "own":
                    yield f"GPU: {name}", source, list(cases)
        finally:
            light.ask = ask


if __name__ == "__main__":
    build()
    found = {}
    for name, file, options, size, _ in scenes():
        got = judge(f'"{file}" size={size} {options}')
        if "error" in got:
            sys.exit(f"{name}: {got['error']}")
        share = lambda n: n / max(got["hit"], 1)
        # A step may show a neighbour that is judged no better, so as many samples as may need a step are taken off.
        found[name] = {"judged": max(math.floor((share(got["judged"]) - GPU["excused"]) * 1000) / 1000, 0)} | ({"plane": math.ceil(share(got["tied"]) * 1000) / 1000} if share(got["tied"]) > GPU["excused"] else {})
        print(name, got, file=sys.stderr)
    print(",\n".join(f"   {json.dumps(k)}: {json.dumps(v)}" for k, v in found.items()))
