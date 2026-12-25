"""How long a picture takes: a sheet of 100,000 triangles, in processor time, measured from outside."""
import os, resource, subprocess

import numpy as np

from light import png
from tool import CLEAN, E3D, LIMITS, TMP, Made

SPEED = LIMITS["speed"]
DRAWS, ROUNDS = 20, 3


def scene():
    """A bumpy sheet of 100,000 triangles that fills the picture, with smooth normals, a texture and a lamp."""
    across, down = 250, SPEED["triangles"] // 500
    x, y = np.meshgrid(np.linspace(-1.7, 1.7, across + 1), np.linspace(-1.1, 1.1, down + 1))
    z = 0.1 * np.sin(5 * x) * np.cos(6 * y)
    normals = np.stack([-0.5 * np.cos(5 * x) * np.cos(6 * y), 0.6 * np.sin(5 * x) * np.sin(6 * y), np.ones_like(x)], -1).reshape(-1, 3)
    corner = (np.arange(down)[:, None] * (across + 1) + np.arange(across)).ravel()
    faces = np.stack([corner, corner + 1, corner + across + 2, corner, corner + across + 2, corner + across + 1], 1)
    made = Made([{"mesh": 0}, {"translation": [1, 1, 2], "extensions": {"KHR_lights_punctual": {"light": 0}}}])
    texels = np.random.default_rng(5).integers(0, 256, (512, 512, 3), np.uint8)
    made.json |= {
        "extensionsUsed": ["KHR_lights_punctual"], "extensions": {"KHR_lights_punctual": {"lights": [{"type": "point", "intensity": 20}]}},
        "images": [{"mimeType": "image/png", "bufferView": made.view(png(texels))}], "textures": [{"source": 0}],
        "materials": [{"pbrMetallicRoughness": {"baseColorTexture": {"index": 0}, "metallicFactor": 0.2, "roughnessFactor": 0.5}}],
    }
    normals = made.add(normals / np.linalg.norm(normals, axis=1, keepdims=True), "VEC3")
    made.mesh(np.stack([x, y, z], -1).reshape(-1, 3), faces, NORMAL=normals, TEXCOORD_0=made.add(np.stack([x, -y], -1).reshape(-1, 2) * 2, "VEC2"))
    assert faces.size == SPEED["triangles"] * 3
    return made.save("speed")


def seconds(file, draws):
    """Processor time of one start with so many pictures."""
    width, height = SPEED["size"]
    line = f'draw "{TMP / "speed.png"}" size={width}x{height} threads={SPEED["threads"]} smooth={SPEED["smooth"]} eye=0,0,2.5 look=0,0,0\n'
    before = resource.getrusage(resource.RUSAGE_CHILDREN)
    out = subprocess.run([E3D, "run", file], input=line * draws, capture_output=True, text=True, env=CLEAN, timeout=600)
    after = resource.getrusage(resource.RUSAGE_CHILDREN)
    assert out.stdout.splitlines() == ['{"ok":true}'] * (draws + 1), out.stdout[:200]
    return after.ru_utime + after.ru_stime - before.ru_utime - before.ru_stime


def checks():
    file = scene()
    # The first picture also decodes the texture, and opening the file is not drawing.
    each = min(seconds(file, DRAWS + 1) - seconds(file, 1) for _ in range(ROUNDS)) / DRAWS * 1000
    yield f"a picture takes {each:.0f} ms, best of {ROUNDS} at load {os.getloadavg()[0]:.0f}", "own", [(f"{SPEED['triangles']} triangles", None if each <= SPEED["processor_ms"] else f"the limit is {SPEED['processor_ms']} ms")]
