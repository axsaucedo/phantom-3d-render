# /// script
# dependencies = ["numpy"]
# ///
"""Two proofs on changed copies of generated models, for what no fetched model shows. Run like compare.py.

Tangents: a cubic curve with its tangents set to zero. The formula's answer changes, Blender's does not.
Mirror: a skinned, single-sided plane with the mirror above its joints, on the root joint, and named as skeleton.
"""
import base64
import copy
import json
import os
import subprocess
from pathlib import Path

import numpy as np

import reader

MODELS = Path(os.environ["ENGINE_ASSETS"]) / "generated/Output/Positive"
OUT = Path("tmp/blender-proofs").resolve()
OUT.mkdir(parents=True, exist_ok=True)


def save(name, gltf, data, buffers):
    """One file with its buffers inside and without its pictures."""
    for b, raw in zip(data["buffers"], buffers):
        b["uri"] = "data:application/octet-stream;base64," + base64.b64encode(bytes(raw)).decode()
    data.pop("materials", None)
    for key in ("images", "textures", "samplers"):
        data.pop(key, None)
    for mesh in data["meshes"]:
        for prim in mesh["primitives"]:
            prim.pop("material", None)
    path = OUT / f"{name}.gltf"
    path.write_text(json.dumps(data))
    return str(path)


jobs = []


def job(model, eye, target, **more):
    camera = dict(eye=list(map(float, eye)), target=list(map(float, target)), up=[0, 1, 0], yfov=0.8)
    jobs.append(dict(model=model, camera=camera, width=256, height=144, **more))


g = reader.Gltf(MODELS / "Animation_Node/Animation_Node_04.gltf")
accessor = g.json["accessors"][g.json["animations"][0]["samplers"][0]["output"]]
view = g.json["bufferViews"][accessor["bufferView"]]
start = view.get("byteOffset", 0) + accessor.get("byteOffset", 0)
flat = bytearray(g.buffers[view["buffer"]])
values = np.frombuffer(flat, "<f4", accessor["count"] * 3, start).reshape(-1, 3, 3)
values[:, [0, 2]] = 0
for name, buffers in (("tangents-kept", g.buffers), ("tangents-zero", [flat if i == view["buffer"] else b for i, b in enumerate(g.buffers)])):
    job(save(name, g, copy.deepcopy(g.json), buffers), (1.5, 1.2, 2.5), (0, 0, 0), animation=0, time=1.622)

g = reader.Gltf(MODELS / "Animation_Skin/Animation_Skin_01.gltf")
for kind in ("none", "above", "joint", "skeleton"):
    data = copy.deepcopy(g.json)
    data.pop("animations", None)
    skin, roots = data["skins"][0], data["scenes"][0]["nodes"]
    root = skin["joints"][0]
    if kind == "above":
        data["nodes"].append({"scale": [-1, 1, 1], "children": [root]})
        roots[roots.index(root)] = len(data["nodes"]) - 1
    elif kind != "none":
        data["nodes"][root]["scale"] = [-1, 1, 1]
    if kind == "skeleton":
        skin["skeleton"] = root
    model = save(f"mirror-{kind}", g, data, g.buffers)
    corners = reader.pose(reader.Gltf(model))[0].reshape(-1, 3)
    middle, size = (corners.min(0) + corners.max(0)) / 2, np.linalg.norm(np.ptp(corners, axis=0))
    for side in (1, -1):
        job(model, middle + np.array([0.3, 0.2, side]) * size * 1.5, middle)

(OUT / "jobs.json").write_text(json.dumps(jobs))
with open(OUT / "log", "w") as log:
    subprocess.run(["/Applications/Blender.app/Contents/MacOS/Blender", "--background", "--factory-startup", "--threads", "2", "--python",
                    Path(__file__).resolve().parents[6] / "check/blender_rays.py", "--", OUT / "jobs.json", OUT / "answers.npz"], stdout=log, stderr=log, check=True)
blender = np.load(OUT / "answers.npz")
ours = [reader.draw(reader.pose(reader.Gltf(j["model"]), j.get("animation"), j.get("time", 0)), j["camera"], 256, 144) for j in jobs]
print("tangents set to zero, same picture: formula", np.array_equal(ours[0]["distance"], ours[1]["distance"]),
      "Blender", np.array_equal(blender["0.distance"], blender["1.distance"]))
for i in range(2, len(jobs)):
    print(Path(jobs[i]["model"]).stem, "behind" if i % 2 else "front", "hits: specification", ours[i]["hit"].sum(), "Blender", blender[f"{i}.hit"].sum())
