"""The scene tree: Godot's transforms, live, and the names and order of COMMANDS.md."""
import importlib.util, json, math, random, subprocess

import numpy as np

from tool import LIMITS, ROOT, TMP, Made, paths, run

GODOT = "/Applications/Godot.app/Contents/MacOS/Godot"
SCRIPT = ROOT / ".github/adrs/001-engine-3d/research/spikes/godot-reference/tree.gd"
ONE = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]


def godot(cases):
    """One start for all trees, with a home of its own."""
    folder = TMP / "godot"
    (folder / "home").mkdir(parents=True, exist_ok=True)
    (folder / "in.json").write_text(json.dumps({"cases": cases}))
    out = subprocess.run([GODOT, "--headless", "--no-header", "--script", SCRIPT, "--", folder / "in.json"], capture_output=True, text=True, timeout=600, env={"PATH": "/usr/bin:/bin", "HOME": str(folder / "home")})
    found = [line for line in out.stdout.splitlines() if line.startswith('{"cases"')]
    if not found:
        raise RuntimeError(f"Godot gives no answer: {out.stderr[-300:]}")
    return {c["name"]: c for c in json.loads(found[0])["cases"]}


def rows(n):
    """The 12 numbers of a transform, row by row, as Godot's script takes a matrix."""
    x, y, z, w = n["quat"]
    turn = [[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)], [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)], [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]
    return [v for row, at in zip(turn, n["pos"]) for v in (*(r * s for r, s in zip(row, n["scale"])), at)]


def grow(rng, how):
    """A random tree. The numbers stay near 1, since the limit is absolute and Godot counts in 32 bits."""
    nodes = []
    for i in range(rng.randint(2, 14)):
        turn = [rng.gauss(0, 1) for _ in range(4)]
        length = math.hypot(*turn)
        side = lambda: rng.uniform(0.5, 1.4) * (rng.choice([1, -1]) if how in ("negative", "matrix") else 1)
        size = side()
        n = {"id": f"n{i}", "pos": [rng.uniform(-1, 1) for _ in range(3)], "quat": [v / length for v in turn], "scale": [size] * 3 if how == "uniform" else [side(), side(), side()], "children": []}
        if how == "matrix":
            n = {"id": n["id"], "matrix": rows(n), "children": []}
        if nodes:
            rng.choice(nodes)["children"].append(n)
        nodes.append(n)
    return nodes[0]


def against_godot():
    rng = random.Random(20261224)
    kinds = ["uniform", "stretched", "negative", "matrix"]
    trees = {f"{how}{i}": grow(rng, how) for how in kinds for i in range(25)}
    theirs = godot([{"name": name, "frames": 1, "tree": tree} for name, tree in trees.items()])
    for how in kinds:
        nodes, roots, cases = [], [], []

        def put(n, tree):
            at = len(nodes)
            nodes.append({"name": f"{tree}-{n['id']}"})
            if "matrix" in n:
                m = n["matrix"]
                nodes[at]["matrix"] = [m[row * 4 + column] if row < 3 else float(column == 3) for column in range(4) for row in range(4)]
            else:
                nodes[at] |= {"translation": n["pos"], "rotation": n["quat"], "scale": n["scale"]}
            if n["children"]:
                nodes[at]["children"] = [put(c, tree) for c in n["children"]]
            return at

        mine = [name for name in trees if name.startswith(how)]
        roots = [put(trees[name], name) for name in mine]
        out = run("tree", Made(nodes, scenes=[{"nodes": roots}], scene=0).save(how))
        if out.returncode:
            yield f"transforms: {how}", "program", [("e3d tree", out.stderr.strip())]
            continue
        ours = {}
        for n in json.loads(out.stdout)["nodes"][1:]:
            name, _, node = n["path"].split("/")[-1].partition("-")
            ours.setdefault(name, []).append((node, n))
        for name in mine:
            why = None
            if [node for node, _ in ours[name]] != theirs[name]["order"]:
                why = f"the order is {[node for node, _ in ours[name]]}, in Godot {theirs[name]['order']}"
            for node, n in ours[name]:
                for what in ("local", "global"):
                    got = np.reshape(n[what], (4, 4)).T
                    off = np.abs(got[:3] - np.reshape(theirs[name]["nodes"][node][what], (3, 4))).max()
                    if off > LIMITS["transforms"]["absolute"] or got[3].tolist() != [0, 0, 0, 1]:
                        why = why or f"{node} {what} is off by {off:.2g}"
            cases.append((name, why))
        yield f"transforms and order: {how}", "program", cases


def told(file):
    out = run("tree", file)
    if out.returncode or len(out.stdout.splitlines()) != 1:
        raise RuntimeError(f"tree {file.name}: {out.stderr.strip() or 'not one line'}")
    return json.loads(out.stdout)


def names():
    nodes = [{"name": "a/b", "children": [1, 2, 3, 4]}, {"name": "x"}, {}, {"name": ""}, {"name": "x", "children": [5]}, {"name": "x"}, {"name": "a_b"}, {"name": "a_b_2"}, {"name": "node9"}, {}, {"name": "Größe 1"}]
    file = Made(nodes, scenes=[{"nodes": [0, 6, 7, 8, 9, 10]}], scene=0).save("some names")
    want = ["", "/a_b", "/a_b/x", "/a_b/node2", "/a_b/node3", "/a_b/x_2", "/a_b/x_2/x", "/a_b_2", "/a_b_2_2", "/node9", "/node9_2", "/Größe 1"]
    want = ["some names" + w for w in want]
    got = [n["path"] for n in told(file)["nodes"]]
    assert [p for _, p in paths(file)] == want, "the rule in tool.py is wrong"
    yield "/, empty, missing and repeated names", None if got == want else f"{got}"

    nodes = [{"name": "one"}, {"name": "two", "children": [2]}, {"name": "three"}]
    for what, rest, want in (
        ("the scene that the file names", {"scenes": [{"nodes": [0]}, {"nodes": [1]}], "scene": 1}, ["two", "two/three"]),
        ("the first scene if it names none", {"scenes": [{"nodes": [0]}, {"nodes": [1]}]}, ["one"]),
        ("all without a parent if there is no scene", {}, ["one", "two", "two/three"]),
        ("a scene without nodes", {"scenes": [{}]}, []),
    ):
        got = [n["path"] for n in told(Made(nodes, **rest).save("which"))["nodes"]]
        yield what, None if got == ["which", *(f"which/{w}" for w in want)] else f"{got}"


def facts():
    lights = {"KHR_lights_punctual": {"lights": [{"type": "directional"}, {"type": "point"}, {"type": "spot", "spot": {}}]}}
    on = lambda i: {"extensions": {"KHR_lights_punctual": {"light": i}}}
    made = Made([{"mesh": 0, "camera": 0}, on(0), on(1), on(2), {}], cameras=[{"type": "perspective", "perspective": {"yfov": 1, "znear": 1}}], extensionsUsed=["KHR_lights_punctual"], extensions=lights)
    made.mesh([[0, 0, 0], [1, 0, 0], [0, 1, 0]], [[0, 1, 2]])
    times, long, places = made.add([0, 1.25], "SCALAR"), made.add([0, 2.5], "SCALAR"), made.add([[0, 0, 0], [1, 0, 0]], "VEC3")
    for a in (times, long):
        values = [0, 1.25 if a == times else 2.5]
        made.json["accessors"][a] |= {"min": values[:1], "max": values[1:]}
    move = lambda t: {"channels": [{"sampler": 0, "target": {"node": 0, "path": "translation"}}], "samplers": [{"input": t, "output": places}]}
    made.json["animations"] = [{"name": "walk"} | move(times), move(long)]
    got = told(made.save("facts"))
    kinds = [n["kinds"] for n in got["nodes"]]
    yield "kinds", None if kinds == [["model"], ["mesh", "camera"], ["sun"], ["lamp"], ["spot"], []] else f"{kinds}"
    want = [{"path": "facts", "name": "walk", "number": 0, "seconds": 1.25}, {"path": "facts", "name": None, "number": 1, "seconds": 2.5}]
    yield "animations", None if got["animations"] == want else f"{got['animations']}"
    yield "the model stands at the origin", None if got["nodes"][0]["global"] == ONE else f"{got['nodes'][0]}"
    long = Made([{"name": "n", "children": [i + 1]} if i < 4999 else {"name": "n"} for i in range(5000)], scenes=[{"nodes": [0]}]).save("deep")
    yield "5000 nodes below each other", None if len(told(long)["nodes"]) == 5001 else "some are lost"


def checks():
    yield from against_godot()
    yield "names and scenes of a file", "own", names()
    yield "kinds, animations and depth", "own", facts()
