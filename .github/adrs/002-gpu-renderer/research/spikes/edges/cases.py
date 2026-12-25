"""Questions for `edges`, one a line: sample models, and small scenes that are hard at the edges, which are written into FOLDER.

ENGINE_ASSETS=... uv run --with numpy --with pillow cases.py FOLDER
"""
import os
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[6]
sys.path.insert(0, str(ROOT / "check"))
from tool import Made
import shapes

OUT = Path(sys.argv[1]).resolve()
rng = np.random.default_rng(20261225)


def save(name, points, faces, node={}, double=True, **rest):
    made = Made([{"mesh": 0, **node}], **rest)
    made.mesh(points, faces, int(double))
    return made.save(name, OUT)


def ask(file, **keys):
    print(f'"{file}" ' + " ".join(f"{k}={v}" for k, v in keys.items()))


def words(v):
    return ",".join(repr(float(x)) for x in v)


def soup(corners):
    corners = np.reshape(corners, (-1, 3))
    return corners, np.arange(len(corners)).reshape(-1, 3)


# Real models first: the poses and views that are hard, and then all that the checks of version 1 use, as e3d shows them.
REAL = {
    "DamagedHelmet": {}, "BrainStem": dict(play=0, time=1.3), "Sponza": dict(eye="0,2,0", look="-8,3,1", fov=60), "CompareAlphaCoverage": {}, "Cameras": {},
    "CesiumMan": dict(play=0, time=0.7), "MorphStressTest": dict(play=0, time=1), "Fox": dict(play=1, time=0.4),
}
for name, keys in REAL.items():
    ask(shapes.path_of(name), size="640x400", **keys, kind="real")
for name in [*shapes.MODELS, "Sponza"]:
    if name not in shapes.REFUSED:
        ask(shapes.path_of(name), size="640x400", kind="model")

# Closed shapes with a doubled seam, along the axes and at random angles.
ball = lambda n: [(np.sin(a), -np.cos(a)) for a in np.linspace(0, np.pi, n + 1)]
tube = [(np.sin(np.pi) * 0.7, -1), (0.7, -1), (0.7, 0.1), (0.7, 1), (np.sin(np.pi) * 0.7, 1)]
turned = {"translation": [7, -3, 11], "rotation": [0.18257418583505536, 0.3651483716701107, 0.5477225575051661, 0.7302967433402214]}
for name, (points, faces) in {"ball32": shapes.turned(ball(16), 32), "ball8": shapes.turned(ball(4), 8), "tube24": shapes.turned(tube, 24)}.items():
    for how, node in (("", {}), ("-turned", turned)):
        file = save(name + how, points, faces, node, double=False)
        middle = np.array(node.get("translation", [0, 0, 0]), float)
        for d in [*np.eye(3), *-np.eye(3), *rng.normal(size=(6, 3))]:
            ask(file, size="501x499", eye=words(middle + d / np.linalg.norm(d) * 4), look=words(middle), kind="closed")

view = dict(eye="0,0,5", look="0,0,0", size="640x400")
# Ten thousand triangles of all sizes and slants, one behind the other and through each other.
middles, sizes = rng.uniform(-2, 2, (10000, 1, 3)), 10 ** rng.uniform(-2.5, 0, (10000, 1, 1))
ask(save("random", *soup(middles + rng.normal(size=(10000, 3, 3)) * sizes)), **view, kind="random")
# Long and thin: a hundredth to a hundred thousandth as wide as they are long.
start, way = rng.uniform(-2, 2, (3000, 3)), rng.normal(size=(3000, 3))
thin = start + rng.normal(size=(3000, 3)) * 10 ** rng.uniform(-5, -2, (3000, 1))
ask(save("thin", *soup(np.stack([start, thin, start + way], 1))), **view, kind="thin")
# In one plane that is tilted: the first of two should win where they are at the same depth, but in 64 bits they are not quite.
flat = rng.uniform(-2, 2, (300, 3, 2))
ask(save("coplanar", *soup(np.concatenate([flat, flat[..., :1] * 0.3 + flat[..., 1:] * 0.7], 2))), **view, kind="coplanar")
# The same triangles twice, once more with other corners first, and in a plane that faces the eye.
facing = np.concatenate([flat, np.zeros((300, 3, 1))], 2)
ask(save("same", *soup(np.concatenate([facing, facing, np.roll(facing, 1, 1)]))), **view, kind="same")
# The same triangles twice to the last bit: the first has to win for the GPU too.
ask(save("twice", *soup(np.concatenate([thick := rng.uniform(-2, 2, (300, 3, 3)), thick]))), **view, kind="twice")
# Close to the eye and up to 100 km away, in one picture.
far = 10 ** rng.uniform(-2.5, 5, (5000, 1))
place = np.concatenate([rng.uniform(-0.6, 0.6, (5000, 2)), -np.ones((5000, 1))], 1) * far
ask(save("range", *soup(place[:, None] + rng.normal(size=(5000, 3, 3)) * far[:, None] * 0.05)), eye="0,0,0", look="0,0,-1", size="640x400", kind="range")
# Triangles that reach past the eye, and a floor of a kilometre with the eye just above it.
ask(save("past", *soup(rng.normal(size=(200, 3, 3)) * [3, 3, 6])), eye="0,0,0", look="0,0,-1", size="640x400", kind="past")
square = lambda s, y: ([[-s, y, s], [s, y, s], [s, y, -s], [-s, y, -s]], [[0, 1, 2], [0, 2, 3]])
for s in (50, 1e3, 1e5):
    ask(save(f"floor{s:g}", *square(s, 0)), eye="0,0.01,0", look="0.3,0,-1", size="640x400", kind="floor")
lens = lambda **k: {"cameras": [{"type": "perspective", "perspective": {"yfov": 1.4, **k}}]}
ask(save("near", *square(50, -0.5), {"camera": 0}, **lens(znear=0.9, zfar=20)), size="640x400", kind="cut")
lens = {"cameras": [{"type": "orthographic", "orthographic": {"xmag": 3, "ymag": 2, "znear": 0, "zfar": 9}}]}
grid = soup(middles[:2000] + rng.normal(size=(2000, 3, 3)) * sizes[:2000] - [0, 0, 5])
ask(save("flat", *grid, {"camera": 0}, **lens), size="640x400", kind="orthographic")
