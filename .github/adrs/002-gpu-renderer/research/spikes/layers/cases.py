"""Questions for `layers`, one a line: every sample model with BLEND, from e3d's view and from seven others, and small scenes that are hard, written into FOLDER.

ENGINE_ASSETS=... uv run --with numpy --with pillow cases.py FOLDER
"""
import json
import os
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[6]
sys.path.insert(0, str(ROOT / "check"))
from tool import Made

OUT, ASSETS = Path(sys.argv[1]).resolve(), Path(os.environ["ENGINE_ASSETS"])
rng = np.random.default_rng(20261225)


def ask(file, **keys):
    print(f'"{file}" ' + " ".join(f"{k}={v}" for k, v in keys.items()))


# Real models first. The number of layers depends on where one stands.
files = [*sorted(ASSETS.glob("samples/Models/*/glTF/*.gltf")), *sorted(ASSETS.glob("generated/Output/Positive/*/*.gltf"))]
for file in files:
    if any(m.get("alphaMode") == "BLEND" for m in json.loads(file.read_text()).get("materials", [])):
        ask(file, size="640x400", kind="model")
        for side, up in [(0.8, 0), (1.6, 0.2), (2.4, 0), (3.2, -0.2), (4.5, 0), (0, 1.2), (0, -1.2)] if "samples" in str(file) else []:
            ask(file, size="640x400", turned=f"{side},{up},1", kind="turned")

SOLID, CLEAR, CUT = range(3)
MATERIALS = [{"doubleSided": True}, {"doubleSided": True, "alphaMode": "BLEND"}, {"doubleSided": True, "alphaMode": "MASK", "alphaCutoff": 0.5}]


def made(name, *parts, kind=None, nodes={}, **keys):
    """Parts are triangles, n by 3 by 3, with a material. Their order is that of the numbers."""
    out = Made([{"mesh": i, **nodes} for i in range(len(parts))], materials=MATERIALS, **({"cameras": [LENS]} if nodes else {}))
    for corners, material in parts:
        corners = np.reshape(corners, (-1, 3))
        colours = np.concatenate([np.ones((len(corners), 3)), rng.uniform(0, 1, (len(corners), 1))], 1)
        out.mesh(corners, np.arange(len(corners)), material, COLOR_0=out.add(colours, "VEC4"))
    ask(out.save(name, OUT), **{"size": "640x400", **({} if nodes else {"eye": "0,0,5", "look": "0,0,0"}), "kind": kind or name, **keys})


LENS = {"type": "orthographic", "orthographic": {"xmag": 3, "ymag": 2, "znear": 0, "zfar": 9}}
square = lambda s, z: np.array([[[-s, -s, z], [s, -s, z], [s, s, z]], [[-s, -s, z], [s, s, z], [-s, s, z]]], float)
random = lambda n, size=1.0: rng.uniform(-1.5, 1.5, (n, 1, 3)) + rng.normal(size=(n, 3, 3)) * size
flat = lambda n: np.concatenate([rng.uniform(-2, 2, (n, 3, 2)), np.zeros((n, 3, 1))], 2)
lean = lambda t: np.concatenate([t[..., :2], t[..., :1] * 0.3 + t[..., 1:2] * 0.7], 2)

# 200 layers over the whole picture, in no order, each a little slanted.
tilt = lambda t: t + [0, 0, 1] * (t[..., :1] * rng.normal() + t[..., 1:2] * rng.normal()) * 0.01
panes = [tilt(square(9, z)) for z in rng.permutation(np.linspace(-2, 2, 200))]
made("deep", (np.concatenate(panes), CLEAR), size="320x200")
made("facing", (flat(40), CLEAR), kind="one-plane")
made("leaning", (lean(flat(40)), CLEAR), kind="one-plane")
some = random(40)
made("twins", (np.concatenate([some, some, some[::-1]]), CLEAR))
made("crossing", (random(200), CLEAR))
made("many", (random(5000, 0.1), CLEAR))
# Behind a solid one, in front of it, and in its plane with a smaller and a larger number.
made("behind", (square(1, 0), SOLID), (square(2, -1), CLEAR), (square(0.5, 1), CLEAR))
made("level", (lean(flat(20)), CLEAR), (lean(square(1, 0)), SOLID), (lean(flat(20)), CLEAR))
same = random(20)
made("solid-twins", (same, CLEAR), (same, SOLID), (same, CLEAR))
made("mixed", (random(60, 0.7), CLEAR), (random(60, 0.7), CUT), (random(20, 0.5), SOLID), (random(60, 0.7), CLEAR))
made("past", (rng.normal(size=(100, 3, 3)) * [3, 3, 6], CLEAR), eye="0,0,0", look="0,0,-1")
made("orthographic", (random(150) - [0, 0, 4], CLEAR), (random(20, 0.4) - [0, 0, 4], SOLID), nodes={"camera": 0})
