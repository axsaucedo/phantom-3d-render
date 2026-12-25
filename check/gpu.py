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
BUILT = []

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


