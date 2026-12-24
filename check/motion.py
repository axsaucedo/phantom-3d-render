"""Poses of animations: Blender at the keys, the specification's formulas between them, and e3d against itself."""
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from shapes import SIZE, ask_views, blender, camera, judge, numbers_of, path_of, reader, size, words
from tool import TMP

OUT = TMP / "motion"
# The spike found that these agree with Blender at their keys. Between them Blender blends turns in a straight line and drops tangents.
MODELS = ["Animation_Node_00", "Animation_Node_01", "Animation_Node_02", "Animation_Node_03", "Animation_Node_04", "Animation_Node_05",
          "Animation_NodeMisc_01", "Animation_NodeMisc_03", "Animation_SamplerType_01", "Animation_Skin_01", "Animation_Skin_04", "Animation_Skin_09",
          "InterpolationTest", "AnimatedMorphCube", "SimpleMorph", "MorphStressTest", "AnimatedCube", "BoxAnimated", "CesiumMilkTruck", "VirtualCity",
          "SimpleSkin", "RiggedSimple", "RiggedFigure", "RecursiveSkeletons", "CesiumMan", "Fox", "BrainStem"]


def play(moment):
    """The options of e3d for one moment: an animation, a time and a camera."""
    return f"{size(*SIZE)} {words(moment['camera'])} play={moment.get('name', moment['animation'])} time={moment['time']!r}"


def moments(name, wanted, views=("front",)):
    """Jobs for Blender, which e3d and the reader take too. `wanted` is a list of (animation, time)."""
    file = path_of(name) if isinstance(name, str) else name
    gltf = reader.Gltf(file)
    for animation, time in wanted:
        corners = reader.pose(gltf, animation, time)[0]
        for view in views:
            yield dict(model=str(file), camera=camera(corners, view), width=SIZE[0], height=SIZE[1], animation=animation, time=float(time), view=view)


def judged(file, asked, theirs):
    """One case for each moment. e3d starts once for all moments of a file."""
    names = [f"{file.stem} {m.get('name', m['animation'])} at {m['time']:.4g} s, {m['view']}" for m in asked]
    try:
        seen = ask_views(file, [play(m) for m in asked])
    except (RuntimeError, OSError) as e:
        return [(n, str(e)) for n in names]
    out = []
    for name, m, ours, answer in zip(names, asked, seen, theirs):
        hits, why = judge(ours, answer, m["camera"], numbers_of(file))
        out.append((name, why or (None if hits else "nothing is hit")))
    return out


def in_files(jobs, theirs):
    """Judges jobs of several files, two files at a time."""
    groups = {}
    for job, answer in zip(jobs, theirs):
        groups.setdefault(job["model"], ([], []))
        groups[job["model"]][0].append(job)
        groups[job["model"]][1].append(answer)
    with ThreadPoolExecutor(2) as pool:
        return [case for cases in pool.map(lambda g: judged(Path(g[0]), *g[1]), groups.items()) for case in cases]


def walkers():
    """People and animals that walk, at times where every bone has a key, from two sides."""
    jobs = []
    for name, count in (("CesiumMan", 8), ("Fox", 4)):
        gltf = reader.Gltf(path_of(name))
        for a, animation in enumerate(gltf.get("animations")):
            keys = [set(gltf.accessor(animation["samplers"][c["sampler"]]["input"])[:, 0]) for c in animation["channels"]]
            keys = sorted(set.intersection(*keys))
            chosen = [keys[round(i)] for i in np.linspace(0, len(keys) - 1, count)]
            jobs += [m | ({"name": animation["name"]} if "name" in animation else {}) for m in moments(name, [(a, t) for t in chosen], ("front", "behind"))]
    return jobs


def at_keys(gltf, animation):
    """The first, the middle and the last time of the channel with the most keys, as in the spike."""
    keys = max((gltf.accessor(animation["samplers"][c["sampler"]]["input"])[:, 0] for c in animation["channels"]), key=len)
    return dict.fromkeys(keys[[0, len(keys) // 2, -1]])


def between(gltf, animation):
    last = max(gltf.accessor(animation["samplers"][c["sampler"]]["input"])[:, 0].max() for c in animation["channels"])
    return [last * f for f in (0.137, 0.459, 0.811)]


def over_models(times):
    jobs = []
    for name in MODELS:
        gltf = reader.Gltf(path_of(name))
        jobs += moments(name, [(a, t) for a, animation in enumerate(gltf.get("animations")) for t in times(gltf, animation)])
    return jobs


def formulas(jobs):
    """What the reader of the spike sees, by the formulas of the specification. In order, since a file is read once for its neighbours."""
    out, last, gltf = [], None, None
    for job in jobs:
        if job["model"] != last:
            last, gltf = job["model"], reader.Gltf(job["model"])
        out.append(reader.draw(reader.pose(gltf, job["animation"], job["time"]), job["camera"], *SIZE))
    return out


def against_blender():
    walking, keys = walkers(), over_models(at_keys)
    jobs = walking + keys
    answers = blender(jobs, OUT)
    theirs = [{k: answers[f"{i}.{k}"] for k in ("hit", "distance", "normal", "node", "error") if f"{i}.{k}" in answers} for i in range(len(jobs))]
    yield "a man and a fox that walk, two views", "program", in_files(walking, theirs)
    yield f"{len(keys)} poses at keys of {len(MODELS)} models", "program", in_files(keys, theirs[len(walking) :])


def against_formulas():
    jobs = over_models(between)
    yield f"{len(jobs)} poses between keys of {len(MODELS)} models", "spec", in_files(jobs, formulas(jobs))


def checks():
    yield from against_blender()
    yield from against_formulas()
