"""Poses of animations: Blender at the keys, the specification's formulas between them, and e3d against itself."""
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from shapes import SIZE, ask_views, blender, camera, differs, first, judge, numbers_of, path_of, reader, same, see, size, words
from tool import TMP, Made, arrays, ask, run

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
    answers = blender(OUT, jobs, "blender_rays.py")
    theirs = [{k: answers[f"{i}.{k}"] for k in ("hit", "distance", "normal", "node", "error") if f"{i}.{k}" in answers} for i in range(len(jobs))]
    yield "a man and a fox that walk, two views", "program", in_files(walking, theirs)
    yield f"{len(keys)} poses at keys of {len(MODELS)} models", "program", in_files(keys, theirs[len(walking) :])


def against_formulas():
    jobs = over_models(between)
    yield f"{len(jobs)} poses between keys of {len(MODELS)} models", "spec", in_files(jobs, formulas(jobs))



# A strip of eight triangles, wide enough to bend.
ACROSS = np.linspace(-1, 1, 5)
STRIP = [[x, y, 0] for x in ACROSS for y in (-0.6, 0.6)]
FACES = [t for i in range(0, 8, 2) for t in ([i, i + 2, i + 3], [i, i + 3, i + 1])]


def turned(axis, degrees):
    """A rotation as glTF stores it."""
    half = np.radians(degrees) / 2
    return [*(np.array(axis) / np.linalg.norm(axis) * np.sin(half)).tolist(), float(np.cos(half))]


def animate(made, *channels, **rest):
    """Adds an animation. A channel is (node, path, interpolation, times, values, component), the component only for whole numbers."""
    samplers, out = [], []
    for node, path, how, times, values, *component in channels:
        at = made.add(times, "SCALAR")
        made.json["accessors"][at] |= {"min": [float(np.float32(times[0]))], "max": [float(np.float32(times[-1]))]}
        kind = {"rotation": "VEC4", "weights": "SCALAR"}.get(path, "VEC3")
        to = made.add(np.ravel(values) if path == "weights" else values, kind, *component)
        if component:
            made.json["accessors"][to]["normalized"] = True
        out.append({"sampler": len(samplers), "target": {"path": path} | ({} if node is None else {"node": node})})
        samplers.append({"input": at, "output": to, "interpolation": how})
    made.json.setdefault("animations", []).append({"channels": out, "samplers": samplers} | rest)


def strip(node={}, shapes=(), nodes=(), **attributes):
    """The strip as node 0, seen from both sides. `shapes` are what each changing shape adds to the points."""
    made = Made([{"name": "strip", "mesh": 0, **node}, *nodes], scenes=[{"nodes": [0]}], scene=0)
    made.mesh(STRIP, FACES, 1, **{k: made.add(*v) for k, v in attributes.items()})
    if shapes:
        made.json["meshes"][0]["primitives"][0]["targets"] = [{"POSITION": made.add(s, "VEC3")} for s in shapes]
    return made


WAVE = [[0, 0, np.sin(2 * x)] for x, y, _ in STRIP]
SHEAR = [[0.5 * y, 0.4 * x, 0] for x, y, _ in STRIP]


def bones(rng, sets=1):
    """The strip on two joints below a root, all of them and its own node moved, with matrices that take a point to each joint."""
    share = np.clip((np.array(STRIP)[:, 0] + 1) / 2, 0, 1)
    if sets == 1:
        held = {"JOINTS_0": ([[1, 2, 0, 0]] * 10, "VEC4", "u1"), "WEIGHTS_0": (np.stack([1 - share, share, 0 * share, 0 * share], 1), "VEC4")}
    else:
        held = {"JOINTS_0": ([[1, 0, 0, 0]] * 10, "VEC4", "u1"), "WEIGHTS_0": (np.stack([1 - share, 0 * share, 0 * share, 0 * share], 1), "VEC4"),
                "JOINTS_1": ([[2, 0, 0, 0]] * 10, "VEC4", "u1"), "WEIGHTS_1": (np.stack([share, 0 * share, 0 * share, 0 * share], 1), "VEC4")}
    joints = [{"children": [2, 3], "translation": [0.2, 0, 0]}, {"translation": [-0.7, 0, 0]}, {"translation": [0.5, 0, 0]}]
    made = strip({"skin": 0, "translation": [5, 1, 0]}, [WAVE], joints, **held)
    away = [np.eye(4) for _ in range(3)]
    for m, x in zip(away, (0, 0.6, -0.6)):
        m[:3, 3] = [x, 0.1, 0]
    inverse = made.add([m.T.ravel() for m in away], "MAT4")
    made.json |= {"skins": [{"joints": [1, 2, 3], "inverseBindMatrices": inverse}], "scenes": [{"nodes": [0, 1]}]}
    times = [0, 1, 2]
    spin = lambda: [turned(rng.normal(size=3), a) for a in rng.uniform(-60, 60, 3)]
    animate(made, (2, "rotation", "LINEAR", times, spin()), (3, "rotation", "LINEAR", times, spin()), (3, "scale", "LINEAR", times, rng.uniform(0.6, 1.5, (3, 3))),
            (0, "translation", "LINEAR", times, rng.uniform(-3, 3, (3, 3))), (0, "rotation", "LINEAR", times, spin()), (0, "weights", "LINEAR", times, [0, 0.5, -0.4]))
    return made


def by_formulas():
    """What the fetched models lack. Each file is asked before, on, between and after its keys."""
    rng = np.random.default_rng(4)
    keys = np.float32([0.5, 1.1, 2.5])
    usual = [0.0, *map(float, keys), 0.7, 1.9, 2.4, 9.0]
    # The second turn is more than half a circle away from the first, by its four numbers.
    turns = np.array([turned([1, 2, 0], 20), turned([0, 1, 1], 250), turned([1, 0, 0], -50)])
    places, sizes = rng.uniform(-2, 2, (3, 3)), rng.uniform(0.5, 2, (3, 3))
    files = []

    def file(name, made, times=usual, animation=0):
        files.append((made.save(name), [(animation, t) for t in times]))

    for how in ("LINEAR", "STEP"):
        made = strip()
        animate(made, (0, "translation", how, keys, places), (0, "rotation", how, keys, turns), (0, "scale", how, keys, sizes))
        file(f"all-{how.lower()}", made)
        made = strip(shapes=[WAVE, SHEAR])
        animate(made, (0, "weights", how, keys, rng.uniform(-1, 1.5, (3, 2))))
        file(f"shapes-{how.lower()}", made)
    curve = lambda middle, reach: np.stack([rng.uniform(-reach, reach, np.shape(middle)), middle, rng.uniform(-reach, reach, np.shape(middle))], 1).reshape(9, -1)
    made = strip()
    animate(made, (0, "translation", "CUBICSPLINE", keys, curve(places, 3)), (0, "rotation", "CUBICSPLINE", keys, curve(turns, 1)), (0, "scale", "CUBICSPLINE", keys, curve(sizes, 1)))
    file("all-cubic", made)
    made = strip(shapes=[WAVE, SHEAR])
    animate(made, (0, "weights", "CUBICSPLINE", keys, curve(rng.uniform(-1, 1, (3, 2)), 3)))
    file("shapes-cubic", made)

    for how in ("LINEAR", "STEP"):
        made = strip(shapes=[WAVE])
        animate(made, (0, "translation", how, [0.5], places[:1]), (0, "rotation", how, [0.5], turns[:1]), (0, "weights", how, [0.5], [0.7]))
        file(f"one-key-{how.lower()}", made, [0.0, 0.5, 3.0])

    # Keys a thousandth of a second apart, a long time after the start.
    close = np.float32(100 + np.arange(40) / 1000)
    made = strip()
    animate(made, (0, "rotation", "LINEAR", close, [turned([1, 1, 0], 40 * k % 170) for k in range(40)]), (0, "translation", "STEP", close, rng.uniform(-1, 1, (40, 3))))
    file("close-keys", made, [99.0, float(close[7]), float(close[7] + np.float64(close[8])) / 2, 100.0201, 100.0333, float(close[-1]), 101.0])

    # A channel without a node moves nothing, and one of its keys is the last of all.
    made = strip()
    animate(made, (None, "translation", "LINEAR", [0, 4], [[9, 9, 9], [8, 8, 8]]), (0, "rotation", "LINEAR", keys, turns), (None, "rotation", "STEP", keys, turns))
    file("no-node", made)

    # Two channels with keys at other times, and the second animation of a file.
    made = strip()
    animate(made, (0, "translation", "LINEAR", [0, 1], [[9, 9, 9], [8, 8, 8]]))
    animate(made, (0, "translation", "LINEAR", [1, 2], places[:2]), (0, "scale", "STEP", [0.3, 0.9, 1.4], sizes))
    file("second", made, [0.0, 0.5, 0.9, 1.2, 1.5, 3.0], 1)

    # A half in each number would be too long in bytes: 64 of 127, and the file would be refused.
    unit = np.array([[0, 0, 0, 1], [1, 0, 0, 0], [0.1, 0.7, 0.5, 0.5], [0, 0.6, 0, 0.8]])
    for component in ("i1", "u1", "<i2", "<u2"):
        most = np.iinfo(component).max
        signs = [[1], [1], [-1 if component in ("i1", "<i2") else 1], [1]]
        made = strip(shapes=[WAVE, SHEAR])
        four = [0, 1, 2, 3]
        animate(made, (0, "rotation", "LINEAR", four, np.round(unit * signs * most), component), (0, "weights", "LINEAR", four, np.round(rng.uniform(-1 if component in ("i1", "<i2") else 0, 1, (4, 2)) * most), component))
        file(f"whole-{component.strip('<')}", made, [0.0, 0.4, 1.0, 1.7, 2.2, 3.0])

    for sets in (1, 2):
        file(f"bones-{sets}", bones(rng, sets), [0.0, 0.3, 1.0, 1.6, 2.0, 5.0])

    jobs = [job for made, wanted in files for job in moments(made, wanted)]
    yield f"what no fetched model has: {len(files)} files", "spec", in_files(jobs, formulas(jobs))

    # Which side is the front follows the root of the joints, also while it moves. Bones turn the points round, so what counts is what the reader says.
    made = bones(rng)
    made.json["meshes"][0]["primitives"][0]["material"] = 0
    animate(made, (1, "scale", "STEP", [0, 1], [[1, 1, 1], [1, 1, -1]]))
    file = made.save("bones-mirror")
    jobs = list(moments(file, [(1, 0.0), (1, 1.0)], ("front", "behind")))
    wanted = formulas(jobs)
    assert sum(w["hit"].any() for w in wanted) == 2, "the check needs one side seen and one not, before and after"
    seen = ask_views(file, [play(m) for m in jobs])
    yield "a mirror that comes while the bones move", "spec", [
        (f"at {m['time']:.0f} s, {m['view']}", judge(ours, w, m["camera"], numbers_of(file))[1]) for m, ours, w in zip(jobs, seen, wanted)]


def directions():
    """The smooth direction of a point on two joints: through the inverse of the transpose of the mixed matrix, with what the shape adds."""
    keys = [0, 1]
    first_joint = {"rotation": turned([1, 0, 0], 50), "scale": [2, 0.5, 1]}
    second = {"translation": [0.3, 0.2, 0], "rotation": turned([0, 1, 0.3], 70), "scale": [1, 1.4, 3]}
    adds, cases = np.array([0.3, -0.5, 0.2]), []
    for joints in (False, True):
        for amount in (0, 0.8):
            held = {"JOINTS_0": ([[0, 1, 0, 0]] * 10, "VEC4", "u1"), "WEIGHTS_0": ([[0.3, 0.7, 0, 0]] * 10, "VEC4")} if joints else {}
            made = strip({"skin": 0} if joints else {}, [WAVE], [{}, {}], NORMAL=([[0, 0, 1]] * 10, "VEC3"), **held)
            made.json["meshes"][0]["primitives"][0]["targets"] = [{"NORMAL": made.add([adds] * 10, "VEC3")}]
            moved = [(1, first_joint), (2, second)] if joints else [(0, first_joint)]
            channels = [(node, path, "LINEAR", keys, [value, value]) for node, joint in moved for path, value in joint.items()]
            animate(made, *channels, (0, "weights", "LINEAR", keys, [amount, amount]))
            if joints:
                made.json |= {"skins": [{"joints": [1, 2]}], "nodes": [{"mesh": 0, "skin": 0}, {}, {}, {"children": [1, 2]}], "scenes": [{"nodes": [0, 3]}]}
            matrix = reader.local_matrix(first_joint)
            if joints:
                matrix = 0.3 * matrix + 0.7 * reader.local_matrix(second)
            file = made.save(f"directions-{joints}-{amount}")
            want = np.linalg.inv(matrix[:3, :3]).T @ (np.array([0, 0, 1]) + amount * adds)
            want /= np.linalg.norm(want)
            for m in moments(file, [(0, 0.5)], ("front", "behind")):
                there = formulas([m])[0]
                front = there["normal"][there["hit"]][0]
                away = front @ (np.array(m["camera"]["target"]) - m["camera"]["eye"]) > 0
                wanted = -want if away else want
                seen = see(file, play(m), show="depth,normal")[0]
                hit = np.isfinite(seen["depth"])
                off = np.abs(seen["normal"][hit] - wanted).max() if hit.any() else np.inf
                cases.append((f"{'two joints' if joints else 'a node'}, shape in by {amount}, {m['view']}", f"off by {off:.2g}" if off > 1e-5 else None))
    yield "the smooth direction of a moved surface", "spec", cases


def cameras():
    lens = {"type": "perspective", "perspective": {"yfov": 0.7, "znear": 0.1}}
    made = Made([{"mesh": 0, "scale": [9, 9, 9], "translation": [0, 0, -12]}, {"name": "eye", "camera": 0}], cameras=[lens])
    made.mesh(STRIP, FACES, 1)
    animate(made, (1, "translation", "LINEAR", [0, 2], [[0, 0, 0], [3, 1, 2]]), (1, "rotation", "LINEAR", [0, 2], [turned([0, 1, 0], 0), turned([0, 1, 0], 40)]))
    file, cases = made.save("moved-camera"), []
    for t in (0, 0.5, 2):
        eye, angle = np.array([3, 1, 2]) * t / 2, np.radians(20 * t)
        own = words(dict(eye=eye, target=eye - [np.sin(angle), 0, np.cos(angle)], yfov=0.7))
        moved, named, given = see(file, f"size=40x30 play=0 time={t}", f"size=40x30 play=0 time={t} camera=moved-camera/eye", f"size=40x30 play=0 time={t} {own}")
        cases.append((f"a camera that an animation moves, at {t} s", first(differs(moved, given["depth"]), same(moved, named, "depth"))))
    made = strip()
    animate(made, (0, "translation", "LINEAR", [0, 1], [[0, 0, 0], [40, 0, 0]]), (0, "scale", "LINEAR", [0, 1], [[1, 1, 1], [5, 5, 5]]))
    file = made.save("fit-moved")
    middle, ball = np.array([40, 0, 0]), 5 * np.hypot(1, 0.6)
    eye = middle + np.array([0.5, 0.4, 1]) / np.linalg.norm([0.5, 0.4, 1]) * ball / np.sin(np.radians(22.5))
    fit, own = see(file, "size=40x30 play=0 time=1", f"size=40x30 play=0 time=1 {words(dict(eye=eye, target=middle, yfov=np.radians(45)))}")
    yield "cameras in the pose shown", "own", cases + [("the view that fits, fits the pose", differs(fit, own["depth"]))]


def itself():
    cases = []
    for name, animation, a, b in (("CesiumMan", 0, 0.77, 1.4), ("Fox", 1, 0.31, 0.02), ("MorphStressTest", 0, 1.3, 0.4), ("AnimatedCube", 0, 1.1, 0.3)):
        file = path_of(name)
        poses = [f"play={animation} time={a}", f"play={animation} time={b}", f"play={animation} time={a}", "", f"play={animation} time={a}"]
        folders = [OUT / f"own-{name}-{i}" for i in range(6)]
        shown, given = "show=depth,normal,node", "size=128x72 eye=3,2,4 look=0,0.5,0"
        answers = ask(file, ["tree"] + [f'raw "{d}" {shown} {given} {p}' for d, p in zip(folders, poses)] + ["tree"])
        out = run("raw", file, "-o", folders[5], "--show", "depth,normal,node", "--size", "128x72", "--eye", "3,2,4", "--look", "0,0.5,0", "--play", str(animation), "--time", str(a))
        if out.returncode or any("error" in x for x in answers):
            cases.append((name, f"{answers[1]} {out.stderr}"))
            continue
        one, other, two, rest, three, alone = map(arrays, folders)
        why = lambda x: same(one, x, "depth", "normal", "node")
        cases += [
            (f"{name}: the same pose twice", why(two)), (f"{name}: after the pose at rest", why(three)), (f"{name}: in a start of its own", why(alone)),
            (f"{name}: another time is another picture", None if why(other) and why(rest) else "nothing moves"),
            (f"{name}: tree stays at rest", None if answers[0] == answers[-1] else "tree has changed"),
        ]
    # tree writes the end of an animation in 32 bits. Typed back, it has to be the last key and not just before it.
    file = path_of("Fox")
    end = ask(file, ["tree"])[0]["animations"][0]["seconds"]
    folders = [OUT / f"own-end-{i}" for i in range(2)]
    ask(file, [f'raw "{d}" show=depth,normal size=128x72 play=0 time={t}' for d, t in zip(folders, (end, end + 1))])
    cases.append(("the end that tree names is the last pose", same(*map(arrays, folders), "depth", "normal")))
    yield "a pose depends on its time alone", "own", cases

    cases = []
    for name in ("Fox", "InterpolationTest", "CesiumMan", "MorphStressTest", "BrainStem"):
        file = path_of(name)
        gltf = json.loads(file.read_text())
        want = []
        for i, animation in enumerate(gltf["animations"]):
            last = max(gltf["accessors"][animation["samplers"][c["sampler"]]["input"]]["max"][0] for c in animation["channels"])
            want.append({"path": file.stem, "name": animation.get("name"), "number": i, "seconds": float(np.float32(last))})
        got = [a | {"seconds": float(np.float32(a["seconds"]))} for a in ask(file, ["tree"])[0]["animations"]]
        cases.append((name, None if got == want else f"{got} and not {want}"))
    yield "tree lists the animations", "own", cases


def named():
    """How an animation is chosen, and what cannot be."""
    made = strip()
    for name, x in (("2", 1), ("walk", 2), ("go fast", 3), ("walk", 4), (None, 5)):
        animate(made, (0, "translation", "LINEAR", [0, 1], [[0, 0, 0], [0, 0, x]]), **({"name": name} if name else {}))
    file = made.save("names")
    # The strip is seen from z = 10, so its distance tells which one plays.
    given = ["--size", "3x3", "--eye", "0,0,10", "--look", "0,0,0"]
    for what, args, want in (
        ("a name", ["--play", "go fast", "--time", "1"], 7), ("the first of two with one name", ["--play=walk", "--time=1"], 8), ("a number", ["--play", "4", "--time", "1"], 5),
        ("a name that is a number", ["--play", "2", "--time", "1"], 9), ("play alone is time 0", ["--play", "walk"], 10), ("a time below 0", ["--play", "walk", "--time", "-3"], 10), ("nothing plays", [], 10),
    ):
        out = run("at", file, "1", "1", *given, *args)
        got = json.loads(out.stdout).get("distance") if out.returncode == 0 else out.stderr
        yield what, None if got == want else f"{got!r} and not {want}"
    out = [run(c, file, *rest, *given, "--play", "go fast", "--time", "0.5") for c, rest in (("draw", ["-o", OUT / "names.png"]), ("raw", ["-o", OUT / "names", "--show", "depth"]))]
    yield "draw and raw take it too", None if all(o.returncode == 0 for o in out) else f"{[o.stderr for o in out]}"
    bare = strip().save("no-animation")
    for what, args, words_in in (
        ("a wrong name", [file, "0", "0", "--play", "run"], ["run", "walk", "go fast", "4"]), ("a number too high", [file, "0", "0", "--play", "5"], ["5", "walk"]),
        ("a file without animations", [bare, "0", "0", "--play", "0"], ["no-animation"]), ("time alone", [file, "0", "0", "--time", "1"], ["play"]),
        ("a time that is no number", [file, "0", "0", "--play", "walk", "--time", "soon"], ["time"]), ("a time without end", [file, "0", "0", "--play", "walk", "--time", "inf"], ["time"]),
    ):
        out = run("at", *args)
        good = out.returncode == 1 and not out.stdout and len(out.stderr.splitlines()) == 1 and all(w in out.stderr for w in words_in) and "not built" not in out.stderr
        yield what, None if good else f"exits with {out.returncode}: {out.stdout!r} {out.stderr!r}"
    answers = ask(file, ["at 1 1 play=run", "at 1 1 time=1", 'at 1 1 size=3x3 eye=0,0,10 look=0,0,0 play="go fast" time=1'])
    yield "in run", None if ["error" in a for a in answers] == [True, True, False] and answers[2]["distance"] == 7 else f"{answers}"


def checks():
    yield from against_blender()
    yield from against_formulas()
    yield from by_formulas()
    yield from directions()
    yield from cameras()
    yield from itself()
    yield "which animation plays", "own", named()
