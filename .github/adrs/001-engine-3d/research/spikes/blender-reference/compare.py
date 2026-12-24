# /// script
# dependencies = ["numpy"]
# ///
"""Compares Blender's rays with reader.py. Run from the root of the repository, with ENGINE_ASSETS set:

    uv run compare.py list      write models.json
    uv run compare.py still     100 models at rest, from two sides
    uv run compare.py scene     the tool's culling and tree against scene.ray_cast, on the first 24 models
    uv run compare.py poses     animations at keys and between them
    uv run compare.py faults    which models notice each planted fault
    uv run compare.py wide      all other fetched models at rest

Blender's answers stay in tmp/blender-reference. Delete them to ask again.
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

import reader

# The limits. Fixed and committed before the first comparison.
WIDTH, HEIGHT = 256, 144
DISTANCE = 1e-5  # of the distance itself: a hundred times the rounding of single precision
ANGLE = 1.0  # degrees between the two flat normals
RAYS_OFF = 36  # of 36,864, one in a thousand: rays that graze an edge may fall on either side of it
# The node has to be the same. A model agrees when all its views do, and at least one ray hits it.
# Texture coordinates and material are reported beside this and do not decide.
UV = 1e-4

VIEWS = {"front": (0.6, 0.45, 1.0), "behind": (-0.7, -0.35, -1.0)}
YFOV = 0.8
CHECK = Path(__file__).resolve().parents[6] / "check"  # blender_rays.py and models.json live on there
ASSETS = Path(os.environ["ENGINE_ASSETS"])
OUT = Path("tmp/blender-reference")
BLENDER = "/Applications/Blender.app/Contents/MacOS/Blender"

# At least two models for each thing that can go wrong.
FEATURES = {
    "nested scale": ["BoxAnimated", "CesiumMilkTruck", "Node_Attribute_06", "Node_Attribute_08"],
    "negative scale": ["NegativeScaleTest", "VirtualCity", "Node_NegativeScale_01", "Node_NegativeScale_12", "Instancing_07"],
    "bones": ["CesiumMan", "Fox", "RiggedSimple", "RecursiveSkeletons", "Animation_Skin_04", "Animation_Skin_08"],
    "changing shapes": ["MorphPrimitivesTest", "MorphStressTest"],
    "sparse data": ["SimpleSparseAccessor", "Accessor_Sparse_02", "Accessor_Sparse_03"],
    "strips and fans": ["MeshPrimitiveModes", "Mesh_PrimitiveMode_04", "Mesh_PrimitiveMode_05", "Mesh_PrimitiveMode_11", "Mesh_PrimitiveMode_12"],
    "double sided": ["TwoSidedPlane", "Material_DoubleSided_00", "TextureSettingsTest"],
}
# The rest fill up to 100 in the order of the alphabet, so that nobody picks them.
BIGGEST = 160_000  # triangles, to keep the spike short
# These change the geometry and are outside version 1.
OUTSIDE = {"EXT_mesh_gpu_instancing", "KHR_node_visibility", "KHR_draco_mesh_compression", "EXT_meshopt_compression", "KHR_meshopt_compression"}

POSES = ["Animation_Node_00", "Animation_Node_01", "Animation_Node_02", "Animation_Node_03", "Animation_Node_04",
         "Animation_Node_05", "Animation_NodeMisc_01", "Animation_NodeMisc_03", "Animation_SamplerType_01", "Animation_Skin_01", "Animation_Skin_04",
         "Animation_Skin_09", "InterpolationTest", "AnimatedMorphCube", "SimpleMorph", "MorphStressTest", "AnimatedCube",
         "BoxAnimated", "CesiumMilkTruck", "VirtualCity", "SimpleSkin", "RiggedSimple", "RiggedFigure", "RecursiveSkeletons",
         "CesiumMan", "Fox", "BrainStem"]
BETWEEN = (0.137, 0.459, 0.811)  # of the length of the animation


def path_of(name):
    found = sorted((ASSETS / "samples/Models" / name / "glTF").glob("*.gltf"))
    if found:
        return found[0]
    return ASSETS / "generated/Output/Positive" / name.rsplit("_", 1)[0] / f"{name}.gltf"


def write_list():
    names = list(dict.fromkeys(n for group in FEATURES.values() for n in group))
    for folder in sorted((ASSETS / "samples/Models").iterdir()):
        if len(names) == 100:
            break
        if not (folder / "glTF").is_dir() or folder.name in names:
            continue
        g = reader.Gltf(path_of(folder.name))
        if OUTSIDE & set(g.get("extensionsUsed")):
            continue
        if 0 < len(reader.pose(g)[0]) <= BIGGEST:
            names.append(folder.name)
    (CHECK / "models.json").write_text(json.dumps(names, indent=0, ensure_ascii=False) + "\n")
    print(len(names), "models")


def camera(corners, view):
    low, high = corners.min((0, 1)), corners.max((0, 1))
    middle, radius = (low + high) / 2, np.linalg.norm(high - low) / 2
    away = np.array(VIEWS[view]) / np.linalg.norm(VIEWS[view])
    eye = middle + away * radius / np.sin(YFOV / 2) * 1.05
    return dict(eye=eye.tolist(), target=middle.tolist(), up=[0, 1, 0], yfov=YFOV)


def ask(name, jobs):
    OUT.mkdir(parents=True, exist_ok=True)
    questions, answers = OUT / f"{name}.json", OUT / f"{name}.npz"
    text = json.dumps(jobs)
    if not answers.exists() or questions.read_text() != text:
        questions.write_text(text)
        began = time.time()
        with open(OUT / f"{name}.log", "w") as log:
            subprocess.run([BLENDER, "--background", "--factory-startup", "--threads", "2", "--python", CHECK / "blender_rays.py", "--", questions, answers],
                           stdout=log, stderr=subprocess.STDOUT, check=True)
        print(f"Blender answered {len(jobs)} jobs in {time.time() - began:.0f} s")
    return np.load(answers)


def judge(ours, answers, i):
    """How many rays are off, and by which of the four."""
    if f"{i}.error" in answers:
        return dict(ok=False, off=WIDTH * HEIGHT, hits=0, error=next(x for x in reversed(str(answers[f"{i}.error"]).splitlines()) if "Error" in x))
    a = {k: answers[f"{i}.{k}"] for k in ("hit", "distance", "normal", "node", "material", "uv")}
    both = ours["hit"] & a["hit"]
    gap = np.zeros(len(both))
    gap[both] = np.abs(ours["distance"][both] / a["distance"][both] - 1)
    hit = ours["hit"] != a["hit"]
    far = both & (gap > DISTANCE)
    turned = both & ~(np.einsum("ij,ij->i", ours["normal"], a["normal"]) >= np.cos(np.radians(ANGLE)))
    node = both & (ours["node"] != a["node"])
    off = hit | far | turned | node
    return dict(ok=bool(off.sum() <= RAYS_OFF), off=int(off.sum()), hits=int(both.sum()), hit=int(hit.sum()), far=int(far.sum()),
                turned=int(turned.sum()), node=int(node.sum()), tie=int((off & ours["tie"]).sum()),
                worst=float(gap[both & ~off].max(initial=0)), median=float(np.median(gap[both])) if both.any() else 0.0,
                material=int((both & ~off & (ours["material"] != a["material"])).sum()),
                uv=int((both & ~off & (np.abs(ours["uv"] - a["uv"]).max(1) > UV)).sum()))


def show(label, r):
    if "error" in r:
        return print(f"  {label}: Blender fails: {r['error']}")
    print(f"  {label}: {r['off']} off (hit {r['hit']}, distance {r['far']}, normal {r['turned']}, node {r['node']}; {r['tie']} on ties), "
          f"{r['hits']} hits, worst good distance {r['worst']:.1e}, uv off {r['uv']}, material off {r['material']}")


def stills(names, extra=None):
    jobs, scenes = [], []
    for name in names:
        g = reader.Gltf(path_of(name))
        triangles = reader.pose(g)
        for view in VIEWS:
            jobs.append(dict(model=str(path_of(name)), camera=camera(triangles[0], view), width=WIDTH, height=HEIGHT, **(extra or {})))
            scenes.append((name, view, g, triangles))
    return jobs, scenes


def still(names, label, extra=None):
    jobs, scenes = stills(names, extra)
    answers = ask(label, jobs)
    good, hits, results = {n: True for n in names}, dict.fromkeys(names, 0), []
    for i, (name, view, _, triangles) in enumerate(scenes):
        r = judge(reader.draw(triangles, jobs[i]["camera"], WIDTH, HEIGHT, both_sides=bool(extra)), answers, i)
        results.append(dict(name=name, view=view, **r))
        good[name] &= r["ok"]
        hits[name] += r["hits"]
        if not r["ok"] or (not extra and (r.get("uv") or r.get("material"))):
            show(f"{'ok ' if r['ok'] else 'BAD'} {name} {view}", r)
    agreed = [n for n in names if good[n] and hits[n]]
    (OUT / f"{label}-results.json").write_text(json.dumps(results, indent=1))
    print(f"{label}: {len(agreed)} of {len(names)} models agree; {sum(r['hits'] for r in results)} rays hit, "
          f"{sum(r['off'] for r in results)} off; median distance gap {np.median([r.get('median', 0) for r in results]):.1e}")
    return agreed


def pose_scenes():
    jobs, scenes = [], []
    for name in POSES:
        g = reader.Gltf(path_of(name))
        for a, animation in enumerate(g.get("animations")):
            s = [animation["samplers"][c["sampler"]] for c in animation["channels"]]
            keys = max((g.accessor(x["input"])[:, 0] for x in s), key=len)
            last = max(g.accessor(x["input"])[:, 0].max() for x in s)
            kinds = "/".join(sorted({x.get("interpolation", "LINEAR") + " " + c["target"]["path"] for x, c in zip(s, animation["channels"])}))
            times = [("key", float(k)) for k in dict.fromkeys(keys[[0, len(keys) // 2, -1]])] + [("between", float(last * f)) for f in BETWEEN]
            for when, t in times:
                triangles = reader.pose(g, a, t)
                jobs.append(dict(model=str(path_of(name)), camera=camera(triangles[0], "front"), width=WIDTH, height=HEIGHT, animation=a, time=t))
                scenes.append((name, a, kinds, when, t, g, triangles))
    return jobs, scenes


def poses():
    jobs, scenes = pose_scenes()
    answers = ask("poses", jobs)
    results = []
    for i, (name, a, kinds, when, t, g, triangles) in enumerate(scenes):
        r = judge(reader.draw(triangles, jobs[i]["camera"], WIDTH, HEIGHT), answers, i)
        reader.TURN = "blender"
        r["ok_blender_turn"] = judge(reader.draw(reader.pose(g, a, t), jobs[i]["camera"], WIDTH, HEIGHT), answers, i)["ok"]
        reader.TURN = "specification"
        results.append(dict(name=name, animation=a, kinds=kinds, when=when, time=t, **r))
        if not r["ok"]:
            show(f"BAD {name} {a} [{kinds}] {when} {t:.3f} (agrees with straight-line turns: {r['ok_blender_turn']})", r)
    (OUT / "poses-results.json").write_text(json.dumps(results, indent=1))
    for when in ("key", "between"):
        some = [r for r in results if r["when"] == when]
        print(f"{when}: {sum(r['ok'] and r['hits'] > 0 for r in some)} of {len(some)} poses agree, "
              f"{sum(r['ok_blender_turn'] and r['hits'] > 0 for r in some)} with straight-line turns")


def faults(names):
    """At rest over the list, and at the keys of the animations, where bones and shapes really move."""
    rest, scenes = stills(names)
    moving, moments = pose_scenes()
    sets = {"rest": (ask("still", rest), rest, [(s[0], s[2], None, 0.0) for s in scenes], range(len(rest))),
            "keys": (ask("poses", moving), moving, [(s[0], s[5], s[1], s[4]) for s in moments], [i for i, s in enumerate(moments) if s[3] == "key"])}
    noticed = {}
    for label, (answers, jobs, things, which) in sets.items():
        for fault in [None, *reader.FAULTS]:
            reader.FAULT = fault
            failed = set()
            for i in which:
                name, g, animation, t = things[i]
                if name not in failed and not judge(reader.draw(reader.pose(g, animation, t), jobs[i]["camera"], WIDTH, HEIGHT), answers, i)["ok"]:
                    failed.add(name)
            if fault is None:
                already = failed
                continue
            caught = sorted(failed - already)
            noticed[f"{label} {fault}"] = caught
            print(f"{label} {fault}: {len(caught)} of {len({things[i][0] for i in which} - already)}: {', '.join(caught[:12])}", flush=True)
    (OUT / "faults-results.json").write_text(json.dumps(noticed, indent=1, ensure_ascii=False))


def others(names):
    """Every fetched model that is not on the list, however large, if the reader covers its extensions."""
    out = []
    for path in sorted((ASSETS / "samples/Models").glob("*/glTF/*.gltf")) + sorted((ASSETS / "generated/Output/Positive").glob("*/*.gltf")):
        g = reader.Gltf(path)
        if path_of(path.stem) == path and path.stem not in names and not OUTSIDE & set(g.get("extensionsUsed")) and len(reader.pose(g)[0]):
            out.append(path.stem)
    return out


what = sys.argv[1]
if what == "list":
    write_list()
else:
    names = json.loads((CHECK / "models.json").read_text())
    if what == "still":
        still(names, "still")
    elif what == "scene":
        still(names[:24], "scene", {"scene_rays": True})
    elif what == "poses":
        poses()
    elif what == "faults":
        faults(names)
    elif what == "wide":
        still(others(names), "wide")
