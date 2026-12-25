# /// script
# dependencies = ["numpy"]
# ///
"""Compares one triangle from the GPU with `e3d raw`, which runs live and is the source of truth.

uv run check.py E3D TRIANGLE TMP [SIZE:COUNT ...]
"""

import json
import os
import subprocess
import sys

import numpy as np

# What this spike asks for. Spikes 2 and 3 set the real limits.
EDGE = 0.01  # A pixel may differ only if its middle is this near to an edge, in pixels.
DEPTH = 1e-5  # Of the distance.
FAULTS = ["corner", "middle", "flip", "winding"]
# Not a fault but measured beside them, hardware: the place in the triangle comes from the GPU's own interpolation, and not from our own arithmetic.
WAYS = ["none", *FAULTS, "hardware"]
# Tilted and off the middle, then numbers with a fixed seed.
FIRST = ([[0.1, 0.2, 0.3], [1.3, 0.5, -0.9], [0.6, 1.1, 0.2]], [0.2, 0.4, 4.0], [0.0, 0.1, 0.0], 45.0, False)


class Program:
    def __init__(self, *args):
        self.pipe = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env={**os.environ, "RAYON_NUM_THREADS": "1"})

    def ask(self, line):
        self.pipe.stdin.write(line + "\n")
        self.pipe.stdin.flush()
        answer = json.loads(self.pipe.stdout.readline())
        assert "error" not in answer, answer
        return answer


def random_case(rng):
    look, away = rng.uniform(-1, 1, 3), rng.normal(size=3)
    eye = look + away / np.linalg.norm(away) * rng.uniform(1, 6)
    # From a few pixels to larger than the picture, and at times past the eye.
    corners = look + rng.uniform(-1, 1, (3, 3)) * 10 ** rng.uniform(-1.3, 0.5)
    return corners.tolist(), eye.tolist(), look.tolist(), rng.uniform(20, 90), bool(rng.integers(2))


def gltf(path, corners, double):
    data = np.array(corners, "<f4")
    with open(path.replace(".gltf", ".bin"), "wb") as f:
        f.write(data.tobytes())
    json.dump({
        "asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "material": 0}]}], "materials": [{"doubleSided": double}],
        "buffers": [{"uri": os.path.basename(path).replace(".gltf", ".bin"), "byteLength": 36}], "bufferViews": [{"buffer": 0, "byteLength": 36}],
        "accessors": [{"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3", "min": data.min(0).tolist(), "max": data.max(0).tolist()}],
    }, open(path, "w"))
    return data.astype(float)


def from_edge(corners, eye, look, fov, w, h):
    """How far the middle of each pixel is from the nearest edge line, in pixels. Worked out here in 64 bits, by neither program."""
    forward = (look - eye) / np.linalg.norm(look - eye)
    right = np.cross(forward, [0, 1, 0])
    right /= np.linalg.norm(right)
    seen = (corners - eye) @ np.array([right, np.cross(right, forward), forward]).T
    tall = np.tan(np.radians(fov) / 2)
    pixel = 2 * tall / h
    x = ((np.arange(w) + 0.5) / w * 2 - 1) * tall * w / h
    y = (1 - (np.arange(h) + 0.5) / h * 2) * tall
    out = np.full((h, w), np.inf)
    for i in range(3):
        a, b, c = np.cross(seen[i], seen[(i + 1) % 3])
        out = np.minimum(out, np.abs(a * x[None] + b * y[:, None] + c) / np.hypot(a, b) / pixel)
    return out


def main():
    e3d_path, gpu_path, tmp, *sizes = sys.argv[1:]
    tmp = os.path.abspath(tmp)
    os.makedirs(tmp, exist_ok=True)
    e3d, gpu = Program(e3d_path, "run"), Program(gpu_path)
    print(json.loads(gpu.pipe.stdout.readline()))
    good = True
    for size in sizes or ["64x40:200", "640x400:200"]:
        shape, count = size.split(":")
        w, h = map(int, shape.split("x"))
        rng = np.random.default_rng(1)
        cases = [FIRST] + [random_case(rng) for _ in range(int(count))]
        total = {f: {"noticed": 0, "hit": 0, "other": 0, "edge": 0.0, "depth": 0.0, "place": 0.0} for f in WAYS}
        seen = singles = 0
        for corners, eye, look, fov, double in cases:
            corners = gltf(f"{tmp}/one.gltf", corners, double)
            many = lambda v: ",".join(map(repr, map(float, v)))
            e3d.ask(f"add t model file={tmp}/one.gltf")
            e3d.ask(f"raw {tmp}/raw show=depth,position size={shape} eye={many(eye)} look={many(look)} fov={fov}")
            e3d.ask("remove t")
            depth, position = np.load(f"{tmp}/raw/depth.npy"), np.load(f"{tmp}/raw/position.npy")
            hit = np.isfinite(depth)
            seen += hit.any()
            singles += hit.any() and not double
            edge = from_edge(corners, np.array(eye), np.array(look), fov, w, h)
            for fault in WAYS:
                gpu.ask(f"{tmp}/gpu.bin {w} {h} {fault} {'DOUBLE' if double else 'SINGLE'} " + many([*corners.flat, *eye, *look, fov]).replace(",", " "))
                got = np.fromfile(f"{tmp}/gpu.bin", "<f4").reshape(h, w, 4)
                other, both = (got[..., 3] > 0) != hit, (got[..., 3] > 0) & hit
                far = edge[other].max(initial=0)
                b, c = got[both][:, 1:2].astype(float), got[both][:, 2:3].astype(float)
                place = corners[0] + b * (corners[1] - corners[0]) + c * (corners[2] - corners[0])
                deep = (np.abs(got[both][:, 0].astype(float) - depth[both]) / depth[both]).max(initial=0)
                off = (np.linalg.norm(place - position[both], axis=1) / depth[both]).max(initial=0)
                t = total[fault]
                if fault == "none" and max(deep, off) > DEPTH:
                    # Rows and columns are a pixel apart, so this is how fast the distance changes from one to the next.
                    d = np.where(hit, depth, np.nan).astype(float)
                    steep = max(np.nanmax(np.abs(np.diff(d, axis=a)) / d.take(range(1, d.shape[a]), a), initial=0) for a in (0, 1))
                    print(f"  over the limit: {hit.sum()} pixels, distance changes by up to {steep:.3f} of itself in a pixel, wrong by {deep:.1e} and {off:.1e}")
                t["noticed"] += bool(far > EDGE or deep > DEPTH or off > DEPTH)
                t["hit"] += int(hit.sum())
                t["other"] += int(other.sum())
                t["edge"], t["depth"], t["place"] = max(t["edge"], far), max(t["depth"], deep), max(t["place"], off)
        print(f"{shape}: {len(cases)} triangles, {seen} seen by e3d, {singles} of them single-sided")
        for fault, t in total.items():
            print(f"  {fault:8} fails {t['noticed']:3}  pixels {t['hit']}  other hit {t['other']}, at most {t['edge']:.5f} px from an edge  distance {t['depth']:.1e}  place {t['place']:.1e}")
        good &= total["none"]["noticed"] == 0 and seen > 0 and all(total[f]["noticed"] for f in FAULTS)
    e3d.pipe.stdin.close(), gpu.pipe.stdin.close()
    print("same, and every fault is noticed" if good else "NOT the same, or a fault is not noticed")
    sys.exit(not good)


main()
