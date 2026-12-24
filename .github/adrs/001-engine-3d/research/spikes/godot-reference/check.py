# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy==2.3.5"]
# ///
"""Is Godot right about a tree? uv run check.py [GODOT]

Global transforms: random trees against a plain numpy product in 64 bits.
Order: random trees against the four rules in `rules`, which are only our reading of Godot, tried on trees it was not read from.
Changes inside callbacks: every kind of change in every callback, printed as Godot did it.
"""
import json, pathlib, random, re, subprocess, sys
import numpy as np

HERE = pathlib.Path(__file__).parent
ROOT = pathlib.Path(subprocess.check_output(["git", "-C", HERE, "rev-parse", "--show-toplevel"], text=True).strip())
TMP = ROOT / "tmp/godot"
GODOT = sys.argv[1] if len(sys.argv) > 1 else "/Applications/Godot.app/Contents/MacOS/Godot"


def godot(cases):
    (TMP / "home").mkdir(parents=True, exist_ok=True)
    (TMP / "in.json").write_text(json.dumps({"cases": cases}))
    p = subprocess.run([GODOT, "--headless", "--no-header", "--script", HERE / "tree.gd", "--", TMP / "in.json"], capture_output=True, text=True, timeout=300, env={"PATH": "/usr/bin:/bin", "HOME": str(TMP / "home")})
    (TMP / "stdout.txt").write_text(p.stdout)
    (TMP / "stderr.txt").write_text(p.stderr)
    line = [l for l in p.stdout.splitlines() if l.startswith('{"cases"')]
    out, said = json.loads(line[0])["cases"] if line else [], {}
    assert out or len(cases) == 1, p.stdout[-2000:] + p.stderr[-4000:]
    if not line:
        said[cases[0]["name"] + " end"] = [f"exit code {p.returncode}"]
    # Each complaint belongs to the operation whose marker came last.
    now = None
    for l in re.sub(r"\x1b\[[0-9;]*m", "", p.stderr).splitlines():
        if l.startswith("#"):
            now = l[1:] or None
        elif l.startswith(("ERROR:", "SCRIPT ERROR:", "USER ERROR:")):
            said.setdefault(now, []).append(l.split(":", 1)[1].strip())
    return {c["name"]: c for c in out}, said


def matrix(n):
    if "matrix" in n:
        return np.vstack([np.reshape(n["matrix"], (3, 4)), [0, 0, 0, 1]])
    x, y, z, w = n["quat"]
    rot = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)], [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)], [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    m = np.eye(4)
    m[:3, :3] = rot * n["scale"]
    m[:3, 3] = n["pos"]
    return m


def make(rng, prefix, size, how):
    nodes = []
    for i in range(size):
        q = np.array([rng.gauss(0, 1) for _ in range(4)])
        s = [rng.uniform(0.3, 2)] * 3 if how == "uniform" else [rng.uniform(0.3, 2) * (rng.choice([1, -1]) if how in ("negative", "matrix") else 1) for _ in range(3)]
        n = {"id": f"{prefix}{i}", "pos": [rng.uniform(-5, 5) for _ in range(3)], "quat": list(q / np.linalg.norm(q)), "scale": s, "children": []}
        if how == "matrix":
            n = {"id": n["id"], "matrix": matrix(n)[:3].ravel().tolist(), "children": []}
        if nodes:
            rng.choice(nodes)["children"].append(n)
        nodes.append(n)
    return nodes[0]


def walk(n, parent=None):
    yield n, parent
    for c in n["children"]:
        yield from walk(c, n)


def globals_of(tree):
    out = {}
    for n, p in walk(tree):
        out[n["id"]] = (out[p["id"]] if p else np.eye(4)) @ matrix(n)
    return out


def error(got, want):
    """Largest difference of any number, as a part of the largest number in the matrix."""
    return np.abs(np.reshape(got, (3, 4)) - want[:3]).max() / np.abs(want[:3]).max()


def rules(tree):
    pre = [n["id"] for n, _ in walk(tree)]
    post = lambda n, turn: [i for c in turn(n["children"]) for i in post(c, turn)] + [n["id"]]
    return {"enter": pre, "ready": post(tree, list), "process": pre, "exit": post(tree, lambda c: c[::-1])}


def show(log):
    words = []
    for e in log:
        if isinstance(e, list):
            words.append(f"| f{e[1]}" if e[0] == "frame" else f"{e[0]} {e[1]}")
        else:
            words.append(f"[{'later ' if e['deferred'] else ''}{e['op']} {e['node']}: {'ok' if e['ok'] else 'REFUSED' if e['ok'] is False else 'BROKE OFF'}]")
    return ", ".join(words).replace(", |", " |")


def transforms():
    rng = random.Random(1)
    print("## Global transforms against numpy, 64 bits")
    for how in ["uniform", "stretched", "negative", "matrix"]:
        trees = {f"{how}{i}": make(rng, "n", rng.randint(2, 40), how) for i in range(50)}
        cases, moved = [], {}
        for name, t in trees.items():
            # Also after a change to a node in the middle, and after a move that keeps the place in the world.
            all_ = [n for n, _ in walk(t)]
            k = rng.choice(all_)
            pos = [rng.uniform(-5, 5) for _ in range(3)]
            cases.append({"name": name, "frames": 2, "tree": json.loads(json.dumps(t)), "ops": [[1, {"op": "set", "node": k["id"], "pos": pos}]]})
            if how == "matrix":
                k["matrix"][3], k["matrix"][7], k["matrix"][11] = pos
            else:
                k["pos"] = pos
            inside = {n["id"] for n, _ in walk(k)}
            others = [n["id"] for n in all_ if n["id"] not in inside]
            if others:
                moved[name + "-moved"] = (t, k["id"], rng.choice(others))
                cases.append({"name": name + "-moved", "frames": 2, "tree": t, "ops": [[1, {"op": "move", "node": k["id"], "to": moved[name + "-moved"][2], "keep": True}]]})
        got, said = godot(cases)
        assert not said, said
        errs = [error(got[name]["nodes"][i]["global"], m) for name, t in trees.items() for i, m in globals_of(t).items()]
        # keep=true: every global stays, and so the new local is inverse(new parent) times the old global.
        kept, local = [], []
        for name, (t, k, to) in moved.items():
            want = globals_of(t)
            kept += [error(got[name]["nodes"][i]["global"], m) for i, m in want.items()]
            local.append(error(got[name]["nodes"][k]["local"], np.linalg.inv(want[to]) @ want[k]))
        print(f"{how:10} {len(errs):5} nodes: median {np.median(errs):.1e} worst {max(errs):.1e} | {len(moved)} moves with keep: globals worst {max(kept):.1e}, new local worst {max(local):.1e}")
        if max(errs + kept) > 1e-4:
            print(f"           over 1e-4: {sum(e > 1e-4 for e in errs)} of {len(errs)}, after a move {sum(e > 1e-4 for e in kept)} of {len(kept)}")


def orders():
    rng = random.Random(2)
    trees = {f"o{i}": make(rng, "n", rng.randint(1, 40), "uniform") for i in range(200)}
    got, said = godot([{"name": k, "frames": 3, "tree": t, "ops": [[2, {"op": "remove", "node": "n0"}]]} for k, t in trees.items()])
    assert not said, said
    print("\n## Order over 200 random trees against the rules")
    for what in ["enter", "ready", "process", "exit"]:
        ok = 0
        for name, t in trees.items():
            seen = [e[1] for e in got[name]["log"] if isinstance(e, list) and e[0] == what]
            want = rules(t)[what] * (2 if what == "process" else 1)
            ok += seen == want
        print(f"{what:8} {ok} of {len(trees)}")


def inside_callbacks():
    n = lambda id, *c, **on: {"id": id, "children": list(c), "on": on}
    # X is the node whose callback makes the change. A comes before it, B after it.
    def tree(when, ops):
        return n("R", n("P", n("A"), n("X", n("C", n("D")), **{when: ops}), n("B")), n("Q", n("Z")))
    new = lambda: n("N", n("M"))
    changes = {
        "nothing": [],
        "add new child to self": [{"op": "add", "to": "X", "tree": new()}],
        "add new sibling to parent": [{"op": "add", "to": "P", "tree": new()}],
        "add new node to other branch Q": [{"op": "add", "to": "Q", "tree": new()}],
        "remove self": [{"op": "remove", "node": "X"}],
        "remove own child C": [{"op": "remove", "node": "C"}],
        "remove earlier sibling A": [{"op": "remove", "node": "A"}],
        "remove later sibling B": [{"op": "remove", "node": "B"}],
        "remove node Z in other branch": [{"op": "remove", "node": "Z"}],
        "move self to Q": [{"op": "move", "node": "X", "to": "Q"}],
        "move own child C to Q": [{"op": "move", "node": "C", "to": "Q"}],
        "move later sibling B to Q": [{"op": "move", "node": "B", "to": "Q"}],
        "move Z in other branch to self": [{"op": "move", "node": "Z", "to": "X"}],
        "free self": [{"op": "free", "node": "X"}],
        "free own child C": [{"op": "free", "node": "C"}],
        "free later sibling B": [{"op": "free", "node": "B"}],
        "queue_free self": [{"op": "queue_free", "node": "X"}],
    }
    cases = []
    for when in ["enter", "ready", "process", "exit"]:
        for name, ops in changes.items():
            for later in [False, True]:
                if later and (not ops or name.startswith("queue")):
                    continue
                ops_ = [{**o, "deferred": later} for o in ops]
                # exit is brought about by removing P, the parent, from outside.
                cases.append({"name": f"{when}: {'later ' if later else ''}{name}", "frames": 3, "tree": tree(when, ops_), "ops": [[1, {"op": "remove", "node": "P"}]] if when == "exit" else []})
    leaf = lambda *c: n("R", n("P", n("A")), n("Q", n("Z")), *c)
    outside = {
        "remove and add again": [[1, {"op": "remove", "node": "P"}], [1, {"op": "add", "to": "R", "node": "P"}]],
        "move": [[1, {"op": "move", "node": "A", "to": "Q"}]],
        "move to its own parent": [[1, {"op": "move", "node": "A", "to": "P"}]],
        "move under itself": [[1, {"op": "move", "node": "P", "to": "A"}]],
        "move to itself": [[1, {"op": "move", "node": "P", "to": "P"}]],
        "add one that has a parent": [[1, {"op": "add", "to": "Q", "node": "A"}]],
        "add under itself": [[1, {"op": "remove", "node": "P"}], [1, {"op": "add", "to": "A", "node": "P"}]],
        "move one that is out of the tree": [[1, {"op": "remove", "node": "A"}], [1, {"op": "move", "node": "A", "to": "Q"}]],
        "free": [[1, {"op": "free", "node": "P"}]],
        "queue_free": [[1, {"op": "queue_free", "node": "P"}]],
    }
    cases += [{"name": f"outside: {k}", "frames": 3, "tree": leaf(), "ops": v} for k, v in outside.items()]
    # These leave Godot with a pointer to nothing, so each has a process of its own.
    alone = [c for c in cases if c["name"] in {f"{when}: free {who}" for when in ["enter", "ready", "exit"] for who in ["self", "later sibling B"]}]
    got, said = godot([c for c in cases if c not in alone])
    for c in alone:
        one, words = godot([c])
        got |= one
        said |= words
    print("\n## Changes inside callbacks, and from outside")
    for c in cases:
        if c["name"] not in got:
            print(f"\n{c['name']}\n  GODOT BREAKS, no answer. It says: {[s for k, v in said.items() if k and k.startswith(c['name'] + ' ') for s in v]}")
            continue
        g = got[c["name"]]
        print(f"\n{c['name']}\n  {show(g['log'])}\n  left in the tree: {' '.join(g['order'])}")
        for i, e in enumerate(g["log"]):
            for s in said.get(f"{c['name']} {i}", []) if isinstance(e, dict) else []:
                print(f"  Godot says of {e['op']} {e['node']}: {s}")
    if said.get(None):
        print("\nSaid outside any operation:", said[None])


if __name__ == "__main__":
    transforms()
    orders()
    inside_callbacks()
