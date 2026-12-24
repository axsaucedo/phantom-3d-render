"""Poses of animations: Blender at the keys, the specification's formulas between them, and e3d against itself."""
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from shapes import SIZE, ask_views, blender, camera, judge, numbers_of, path_of, reader, size, words
from tool import TMP

OUT = TMP / "motion"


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


def against_blender():
    walking = walkers()
    answers = blender(walking, OUT)
    theirs = [{k: answers[f"{i}.{k}"] for k in ("hit", "distance", "normal", "node", "error") if f"{i}.{k}" in answers} for i in range(len(walking))]
    yield "a man and a fox that walk, two views", "program", in_files(walking, theirs)


def checks():
    yield from against_blender()
