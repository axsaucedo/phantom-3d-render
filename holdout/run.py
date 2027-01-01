# /// script
# dependencies = ["numpy", "pillow", "pyte", "flip-evaluator"]
# ///
"""Holdout checks: written from the intents and COMMANDS.md by someone who does not build. Builders do not read this folder.

uv run holdout/run.py [--intent N] [--gpu] [--detail] [E3D_PATH]      default target/release/e3d

N is 1 to 14 for version 1, G1 to G6 for the GPU renderer and R1 to R4 for the release. --gpu asks the questions of intents 2 to 12 again with every
picture drawn by the GPU: their answers are formulas and not the software renderer.

Prints passed of total for each intent. --detail names the failing cases, for the orchestrator only.
Where the answers come from: "program" is the live Khronos validator, ffprobe or NVIDIA's FLIP, "spec" is geometry worked out in scenes.py from the
rules of glTF 2.0 (or the sRGB curve), "own" is only COMMANDS.md, such as two answers that have to agree.
"""
import argparse, collections, concurrent.futures, itertools, json, os, pty, random, select, shutil, subprocess, sys
from pathlib import Path
import numpy as np
from PIL import Image
import broken, gpu, lab, live, motion, release, screen, surfaces
from scenes import camera, local, look, node, quat, truth, walk, write

ROOT = Path(__file__).resolve().parent.parent
# make test-all gives each start a folder of its own, since a start empties `out` in it and some run at once.
TMP = Path(os.environ.get("HOLDOUT_TMP") or ROOT / "tmp" / "holdout").resolve()
ASSETS = Path(os.environ.get("ENGINE_ASSETS", ROOT / "tmp" / "assets"))
results, escaped = [], []
GPU, DRAWS = False, ("draw", "raw", "at", "film", "view")


def record(intent, source, name, problem):
    results.append((intent, source, name, problem))


def attempt(check, *args):
    """A check returns what is wrong, or nothing. An answer of an unexpected shape is a failure and not a crash of the run."""
    try:
        return check(*args)
    except Exception as e:
        return f"{type(e).__name__}: {e}"


def flagged(args):
    return (*args, "--gpu") if GPU and args and args[0] in DRAWS else args


def cli(*args, folder=None, **more):
    args = flagged(args)
    if GPU and args[0] == "run" and "input" in more:
        more["input"] = "".join(line + " gpu" * (line.split(" ")[0] in DRAWS) + "\n" for line in more["input"].splitlines())
    p = subprocess.run([str(E3D), *map(str, args)], capture_output=True, text=True, timeout=600, cwd=folder or TMP, **more)
    if "\x1b" in p.stdout + p.stderr:
        escaped.append(args[0])
    return p


def terminal(*args, **more):
    """What e3d sends to a terminal of its own."""
    here, there = pty.openpty(); known = {k: v for k, v in os.environ.items() if k not in ("PH_PANE", "NO_COLOR")}
    p = subprocess.Popen([str(E3D), *map(str, flagged(args))], stdin=there, stdout=there, stderr=there, cwd=TMP, env={**known, "TERM": "xterm-256color", **more}); os.close(there); out = b""
    try:
        while select.select([here], [], [], 60)[0] and (part := os.read(here, 65536)):
            out += part
    except OSError:  # how Linux says that the other side is closed
        pass
    os.close(here); p.kill(); p.wait()
    return out.decode()


class Session:
    """One e3d run with one scene. The lines are collected, sent at once, and the answers looked at in order."""
    first = staticmethod(lambda a: None if a == {"ok": True} else str(a))  # what opening has to answer

    def __init__(self, scene, roots=(), folder=None, live=False):
        """live: every line changes something, so all are sent whatever intents are wanted. A scene that is not there starts an empty run."""
        self.scene, self.base, self.folder, self.live = scene, scene.stem, folder, live; self.dir = TMP / "out" / scene.stem; self.dir.mkdir(parents=True, exist_ok=True)
        self.nodes = list(walk(roots, self.base)); self.shapes = [n for n in self.nodes if n[1]["shape"]]
        self.asked = []; self.n = itertools.count(); sessions.append(self)

    def ask(self, line, intent=None, source=None, name=None, check=None):
        self.asked.append((line, intent, source, name, check))

    def play(self):
        wanted = [a for a in self.asked if a[1] in WANTED]
        if not wanted:
            return
        lines = [a for a in self.asked if a[1] is None or a[1] in WANTED or self.live]; opens = self.scene.exists()
        try:
            p = cli("run", *[self.scene] * opens, input="\n".join(a[0] for a in lines) + "\n", folder=self.folder)
            answers = p.stdout.splitlines(); trouble = p.stderr[:200]
        except (OSError, subprocess.TimeoutExpired) as e:
            answers, trouble = [], str(e)
        waits = sum(bool(a[0].strip()) and a[0][0] != "#" for a in lines) + opens; at = iter(range(opens, waits))
        first = attempt(lambda: self.first(json.loads(answers[0]))) if opens else None
        for line, intent, source, name, check in lines:
            i = next(at) if line.strip() and line[0] != "#" else None
            if intent in WANTED:
                problem = f"opening: {first} {trouble}" if first else f"{len(answers)} lines for {waits}: {trouble}" if len(answers) != waits else attempt(check, json.loads(answers[i]))
                record(intent, source, f"{self.base}: {name}", problem)

    # ---- the questions ----

    def view(self, size, cam):
        """cam is (eye, look, fov) or (path of the camera, kind, angle or half height). Returns the option text and the rays."""
        text = f"size={size[0]}x{size[1]}"
        if isinstance(cam[0], str):
            m = next(g for p, _, _, g in self.nodes if p == cam[0])
            return f"{text} camera={cam[0]}", camera(cam[1], m, size, cam[2])
        eye, at, fov = cam
        return f"{text} eye={','.join(map(str, eye))} look={','.join(map(str, at))} fov={fov}", camera("perspective", look(eye, at), size, fov)

    def picture(self, intent, name, size, cam, show=("node", "depth"), options=None):
        options_, rays = self.view(size, cam); options = options_ if options is None else options
        out = self.dir / f"raw{next(self.n)}"; w, h = size; want = truth(self.shapes, rays)
        assert want["sure"].mean() > 0.7 or w * h < 200, (self.base, name, want["sure"].mean())

        def check(answer):
            if answer != {"ok": True}:
                return str(answer)[:200]
            return compare(want, self.shapes, load(out, show, w, h))
        self.ask(f"raw {out} show={','.join(show)} {options}", intent, "spec", f"{name} {w}x{h}", check)
        return want, out, options

    def points(self, intent, name, size, cam, count, rng, options=None):
        """at against the shapes, and against raw from the same place."""
        want, out, options = self.picture(intent, name, size, cam, ("node", "depth", "position", "face", "normal"), options)
        sure = np.flatnonzero(want["sure"]); hits = [i for i in sure if want["who"][i] >= 0]; empty = [i for i in sure if want["who"][i] < 0]
        for i in rng.sample(hits, min(count, len(hits))) + rng.sample(empty, min(2, len(empty))):
            x, y = int(i % size[0]), int(i // size[0])
            self.ask(f"at {x} {y} {options}", intent, "spec", f"{name} at {x} {y}", lambda a, i=i, x=x, y=y: self.point(a, want, i, x, y))
            self.ask(f"at {x} {y} {options}", intent, "own", f"{name} at {x} {y} as raw says", lambda a, x=x, y=y: self.same(a, out, x, y))

    def point(self, a, want, i, x, y):
        if (a["x"], a["y"]) != (x, y):
            return f"answers for {a['x']} {a['y']}"
        if want["who"][i] < 0:
            return None if a == {"x": x, "y": y, "node": None} else f"nothing is there, says {a}"
        path, n, _, _ = self.shapes[want["who"][i]]
        got = dict(who=np.array([want["who"][i] if a["node"] == path else -9]), depth=np.array([a["distance"]]), **{k: np.array([a[k]], float) for k in ("position", "face", "normal")})
        problem = compare({k: v[i:i + 1] for k, v in want.items()}, self.shapes, got)
        return problem or (None if a["material"] == n.get("mat") else f"material {a['material']}, not {n.get('mat')}")

    def same(self, a, out, x, y):
        row = np.load(out / "node.npy")[y, x]; nodes = json.loads((out / "nodes.json").read_text())
        if a["node"] != (nodes[row] if row >= 0 else None):
            return f"at says {a['node']}, raw row {row}"
        for key, name in (("distance", "depth"), ("position", "position"), ("face", "face"), ("normal", "normal")) if row >= 0 else ():
            r = np.load(out / f"{name}.npy")[y, x]
            if not np.allclose(a[key], r, rtol=1e-4, atol=1e-4):
                return f"{key}: at {a[key]}, raw {r.tolist()}"


def load(out, show, w, h):
    got = {k: np.load(out / f"{k}.npy") for k in show}
    for k, a in got.items():
        kind, shape = ("<i4" if k == "node" else "<f4"), ((h, w) if k in ("node", "depth") else (h, w, 3))
        if a.dtype != np.dtype(kind) or a.shape != shape:
            raise ValueError(f"{k} is {a.dtype} {a.shape}, not {kind} {shape}")
    got = {k: a.reshape(h * w, *a.shape[2:]) for k, a in got.items()}
    got["paths"] = json.loads((out / "nodes.json").read_text()); got["who"] = got.pop("node")
    return got


def compare(want, shapes, got):
    """Every pixel that is sure has to be right. The first wrong one is named."""
    sure, who = want["sure"], got["who"]
    if "paths" in got:  # rows of nodes.json to rows of ours
        ours = {p: i for i, (p, *_) in enumerate(shapes)}; row = np.array([ours.get(p, -9) for p in got["paths"]] + [-1])
        if who.max(initial=-1) >= len(got["paths"]) or who.min(initial=0) < -1:
            return "a row that nodes.json does not have"
        who = row[who]

    def first(bad, what):
        bad = bad & sure
        if bad.any():
            i = int(np.flatnonzero(bad)[0]); w = want["who"][i]
            return f"{what}: {bad.sum()} of {sure.sum()} pixels wrong, first {i}, where {shapes[w][0] if w >= 0 else 'nothing'} is, {want.get(what, want['who'])[i]}, got {got.get(what, who)[i]}"
    hit = want["who"] >= 0
    problem = first(who != want["who"], "node") or first(~hit & ~np.isposinf(got["depth"]), "depth") if len(sure) > 1 else first(who != want["who"], "node")
    if problem:
        return problem
    with np.errstate(invalid="ignore"):
        problem = first(hit & ~(np.abs(got["depth"] - want["depth"]) <= want["slack"]), "depth")
        for key, slack in (("position", want["slack"]), ("face", want["face_slack"]), ("normal", want["normal_slack"])):
            if not problem and key in got:
                gap = np.linalg.norm(got[key] - want[key], axis=1); problem = first(~(gap <= slack * (2 if key == "position" else 1)), key)
                if not problem and key != "position":
                    problem = first(hit & (np.abs(np.linalg.norm(got[key], axis=1) - 1) > 1e-3), key)
    return problem


# ---- 1. load any model, and be told what is wrong with a broken one ----

def intent1():
    package = ROOT / "tmp" / "validator" / "package"
    if not package.exists():
        package.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run("npm pack --silent gltf-validator@2.0.0-dev.3.10 && tar xzf gltf-validator-*.tgz", shell=True, check=True, cwd=package.parent, stdout=subprocess.DEVNULL)
    paths = broken.files(TMP / "broken") + sorted((ASSETS / "generated" / "Output").glob("*/*/*.gltf"))
    if not any(ASSETS in p.parents for p in paths):
        sys.exit("no generated files: run make setup, or set ENGINE_ASSETS")
    judge = subprocess.run(["node", Path(__file__).with_name("validate.cjs"), package], input="\n".join(map(str, paths)), capture_output=True, text=True, check=True)
    want = {}
    for line in judge.stdout.splitlines():
        r = json.loads(line)
        if not r.get("failed"):  # the validator itself falls over on a few of ours, so nobody knows the answer
            want[r["file"]] = sorted((m["code"], m["pointer"] if m.get("pointer") is not None else f"byte {m['offset']}") for m in r["issues"] if m["severity"] == 0)
    files = list(want)

    def ask(some):
        try:
            p = cli("check", *some); lines = p.stdout.splitlines(); trouble = p.stderr[:200]
        except (OSError, subprocess.TimeoutExpired) as e:
            p, lines, trouble = None, [], str(e)
        for i, f in enumerate(some):
            def check():
                if i >= len(lines):
                    return f"no line for it: {trouble}"
                a = json.loads(lines[i])
                if Path(a["file"]).name != Path(f).name:
                    return f"line {i} is about {a['file']}"
                got = sorted((e["code"], e["at"]) for e in a["errors"])
                return None if got == want[f] else f"missing {list((collections.Counter(want[f]) - collections.Counter(got)).elements())[:4]}, too many {list((collections.Counter(got) - collections.Counter(want[f])).elements())[:4]}"
            record(1, "program", Path(f).name, attempt(check))
        bad = any(want[f] for f in some)
        record(1, "own", f"exit code of check on {len(some)} files from {Path(some[0]).name}", None if p and p.returncode == bad else f"exit {p and p.returncode}, not {int(bad)}")
    good, bad = [f for f in files if not want[f]], [f for f in files if want[f]]
    with concurrent.futures.ThreadPoolExecutor(2) as pool:  # good files apart from broken ones for the exit code, and in small groups so that one crash does not hide the rest
        list(pool.map(ask, [g[i:i + 40] for g in (good, bad) for i in range(0, len(g), 40)]))

    # A broken file is refused by the commands that use it, with one line and no answer.
    for name in ("change000", "bytes01", "sparse0", "whole-half", "no-bin"):
        f = next(p for p in paths if p.stem == name)
        def refused():
            p = cli("tree", f)
            return None if p.returncode == 1 and not p.stdout and len(p.stderr.strip().splitlines()) == 1 else f"exit {p.returncode}, stdout {p.stdout[:80]!r}, stderr {p.stderr[:200]!r}"
        record(1, "own", f"tree refuses {f.name}", attempt(refused))
    # An extension nobody can read: fine for check with a warning, refused by the others, both by name.
    f = broken.rich(); f.j["extensionsUsed"].append("ACME_shape"); f.save(TMP / "acme-used.glb", "glb"); f.j["extensionsRequired"] = ["ACME_shape"]; f.save(TMP / "acme-needed.gltf", "data")
    f = broken.rich(); f.j["meshes"][0]["primitives"][0]["mode"] = 0; f.save(TMP / "points.glb", "glb"); f.j["meshes"][0]["primitives"][0]["mode"] = 3; f.save(TMP / "lines.gltf", "data")
    usual = attempt(lambda: {w["code"] for w in json.loads(cli("check", TMP / "broken" / "right-text.gltf").stdout)["warnings"]})
    for name, word in (("acme-used.glb", "ACME_shape"), ("acme-needed.gltf", "ACME_shape"), ("points.glb", ""), ("lines.gltf", "")):
        def warned():
            p = cli("check", TMP / name); a = json.loads(p.stdout); new = [w for w in a["warnings"] if w["code"] not in usual]  # the model gives other warnings anyway
            return None if p.returncode == 0 and a["errors"] == [] and new and word in json.dumps(new) else f"exit {p.returncode}, {a}"
        record(1, "own", f"check warns about {name}", attempt(warned))
        def opened():
            p = cli("tree", TMP / name)
            if name == "acme-needed.gltf":
                return None if p.returncode == 1 and word in p.stderr else f"exit {p.returncode}, {p.stderr[:200]}"
            return None if p.returncode == 0 and json.loads(p.stdout)["nodes"] else f"exit {p.returncode}, {p.stderr[:200]}"
        record(1, "own", f"tree of {name}", attempt(opened))

    # The same scene said in many ways looks the same.
    roots = [node("box", t=(-1.2, 0, 0), r=quat((1, 2, 0), 40), s=0.6, shape="box"), node("ball", t=(1, 0.2, -1), shape="ball"), node("card", t=(0, 0, -3), s=(4, 1.5, 1), r=quat((0, 0, 1), 10), shape="quad"),
             node("back", t=(0.2, 0.3, 1), s=0.3, shape="quad", side="in", r=quat((0, 1, 0), 160))]
    ways = [("text", dict(how="gltf")), ("inside", dict(how="data", index=5125)), ("binary", dict(how="glb", index=5121)), ("woven", dict(how="glb", interleave=True)), ("loose", dict(how="gltf", index=None)),
            ("sparse", dict(how="glb", sparse=True)), ("strip", dict(how="data", mode=5)), ("fan", dict(how="glb", mode=6)), ("bare", dict(how="gltf", normals=False)), ("loosestrip", dict(how="glb", mode=5, index=None, interleave=True))]
    for name, way in ways:
        s = Session(write(TMP / f"way-{name}.{'glb' if way['how'] == 'glb' else 'gltf'}", roots, **way), roots)
        s.picture(1, "looks right", (90, 60), ((0, 1, 6), (0, 0, 0), 40), ("node", "depth", "normal"))


# ---- 2. parts inside parts ----

def random_tree(rng, count):
    """Turned, unevenly scaled and mirrored parents up to a dozen deep. Every number is fixed by the seed."""
    every = []; roots = []
    for i in range(count):
        parent = every[-1] if every and rng.random() < 0.6 else rng.choice(every) if every and rng.random() < 0.8 else None
        s = [rng.uniform(0.75, 1.3) * (-1 if rng.random() < 0.2 else 1) for _ in range(3)] if rng.random() < 0.7 else rng.choice([1, 0.8, 1.2, -1])
        n = node(f"part{i}", t=[round(rng.uniform(-1.5, 1.5), 3) for _ in range(3)], r=quat([rng.gauss(0, 1) for _ in range(3)], rng.uniform(0, 360)), s=s, matrix=rng.random() < 0.3,
                 shape=rng.choice(["box", "box", "ball", "quad", None]), side=rng.choice(["out", "out", "both", "in"]), color=[round(rng.random(), 2) for _ in range(3)], mat=rng.choice([f"Paint {i}", None]))
        if n["shape"]:  # the shape hangs below, so that its size does not add up down the chain
            n["children"].append(node("skin", s=[rng.uniform(0.2, 0.5) for _ in range(3)], shape=n["shape"], side=n["side"], color=n["color"], mat=n["mat"])); n["shape"] = None
        (parent["children"] if parent else roots).append(n); every.append(n)
    return roots, every


def same_tree(nodes):
    def check(a):
        want = [(p, l, g) for p, _, l, g in nodes]; got = a["nodes"]
        if [n["path"] for n in got][1:] != [p for p, _, _ in want]:
            return f"paths {[n['path'] for n in got][:12]}, not {[p for p, _, _ in want][:12]}"
        for n, (p, l, g) in zip(got[1:], want):
            for key, m in (("local", l), ("global", g)):
                gap = np.abs(np.reshape(n[key], (4, 4)).T - m).max() / np.abs(m).max()
                if not gap <= 1e-5:
                    return f"{key} of {p} is {gap:.2g} away"
    return check


def intent2():
    live.intent2()
    rng = random.Random(2)
    for k in range(8):
        roots, every = random_tree(rng, (6, 12, 20, 30)[k % 4]); how = ("glb", "gltf", "data")[k % 3]; ending = "glb" if how == "glb" else "gltf"
        views = [([6 * v for v in d], (0, 0, 0), 60) for d in ((1, 0.5, 1), (-1, 0.2, 0.6), (0.3, -1, -0.8))]
        steps = [("before", None)]
        moved = max(every, key=lambda n: len(list(walk([n], ""))) if n is not roots[0] else 0)
        for step, turn in (("before", None), ("moved", dict(t=[1.1, -0.7, 0.4])), ("turned", dict(r=quat((1, 1, 0.3), 77))), ("mirrored", dict(s=(-1.2, 0.9, 1)))):
            moved.update(turn or {})  # one part moves, and everything in it has to follow
            s = Session(write(TMP / f"tree{k}-{step}.{ending}", roots, how), roots)
            s.ask("tree", 2, "spec", "tree", same_tree(s.nodes))
            for i, v in enumerate(views if step == "before" else views[:1]):
                s.picture(2, f"view {i}", (80, 60), v, ("node", "depth", "position"))
    # A long chain: a small fault in each step adds up.
    n = node("tip", shape="box", s=0.3)
    for i in range(24):
        n = node(f"link{i}", n, t=(0.3, 0.1 * (-1) ** i, 0), r=quat((0.2, 1, 0.1 * i), 23), s=1.05 if i % 2 else 1 / 1.05)
    s = Session(write(TMP / "chain.glb", [n], "glb"), [n]); s.ask("tree", 2, "spec", "tree", same_tree(s.nodes)); tip = s.nodes[-1][3][:3, 3].round(3)
    s.picture(2, "tip", (64, 64), ((tip + [0, 0.6, 2]).tolist(), tip.tolist(), 30), ("node", "depth", "position"))
    # One mesh in many places, names that need care, kinds, and only the scene that the file names.
    f = broken.Gltf(); v, _, t = broken.mesh("box", "out"); box = {"primitives": [{"attributes": {"POSITION": f.accessor(v, "VEC3", bounds=True)}, "indices": f.accessor(t.ravel(), "SCALAR", 5123)}]}
    f.j.update(meshes=[box], cameras=[{"type": "perspective", "perspective": {"yfov": 1, "znear": 0.1}}], extensionsUsed=["KHR_lights_punctual"], extensions={"KHR_lights_punctual": {"lights": [{"type": "directional"}, {"type": "point"}, {"type": "spot", "spot": {}}]}},
               scene=1, scenes=[{"nodes": [7]}, {"nodes": [5, 0]}], nodes=[{"name": "a/b", "children": [2, 1, 3, 4]}, {"name": "x", "mesh": 0}, {"name": "x", "mesh": 0, "camera": 0}, {"mesh": 0}, {"name": "x", "extensions": {"KHR_lights_punctual": {"light": 1}}},
               {"name": "a_b", "children": [6, 8]}, {"name": "", "extensions": {"KHR_lights_punctual": {"light": 0}}}, {"name": "elsewhere", "mesh": 0}, {"name": "two words", "extensions": {"KHR_lights_punctual": {"light": 2}}}])
    f.save(TMP / "names.gltf", "data"); s = Session(TMP / "names.gltf")
    want = [("names", {"model"}), ("names/a_b", set()), ("names/a_b/node6", {"sun"}), ("names/a_b/two words", {"spot"}), ("names/a_b_2", set()), ("names/a_b_2/x", {"mesh", "camera"}), ("names/a_b_2/x_2", {"mesh"}), ("names/a_b_2/node3", {"mesh"}), ("names/a_b_2/x_3", {"lamp"})]
    s.ask("tree", 2, "own", "paths", lambda a: None if [n["path"] for n in a["nodes"]] == [p for p, _ in want] else str([n["path"] for n in a["nodes"]]))
    s.ask("tree", 2, "own", "kinds", lambda a: None if [set(n["kinds"]) for n in a["nodes"]] == [k for _, k in want] else str([n["kinds"] for n in a["nodes"]]))
    s.ask("tree", 2, "own", "no animations", lambda a: None if a["animations"] == [] else str(a["animations"]))


# ---- 3. a picture from any camera ----

def perspective(fov, **more):
    return {"type": "perspective", "perspective": {"yfov": float(np.radians(fov)), "znear": 0.01, **more}}


def ortho(x, y):
    return {"type": "orthographic", "orthographic": {"xmag": x, "ymag": y, "znear": 0.01, "zfar": 100}}


def intent3():
    things = [node("red", t=(-1.5, 0.3, 0), r=quat((0, 1, 0), 30), s=0.7, shape="box", color=(0.9, 0.1, 0.1)), node("green", t=(1.4, 0.5, -1), s=(0.8, 1.2, 0.5), shape="ball", color=(0.1, 0.6, 0.2)),
              node("blue", t=(0, -1, 0), r=quat((1, 0, 0), -90), s=(4, 3, 1), shape="quad", side="both", color=(0.05, 0.1, 0.7)), node("dim", t=(0.2, 1.6, -2), r=quat((0, 0, 1), 20), s=(1, 0.3, 0.3), shape="box", color=(0.02, 0.5, 0.003))]
    cams = [node("crane", node("arm", node("first", t=(0, 0.5, 3), r=quat((1, 0, 0), -20), camera=perspective(50, aspectRatio=3.0))), t=(1, 1, 2), r=quat((0, 1, 0), 25)),
            node("big", node("grown", t=(0, 0.4, 2), camera=perspective(35)), s=3),
            node("tilted", t=(0.4, 6, 0.3), r=quat((1, 0.1, 0), -88), camera=perspective(60, zfar=100)),
            node("flat", t=(3, 2, 6), r=quat((-0.35, 0.45, 0), 32), camera=ortho(3.6, 2.4)),
            node("double", node("flatgrown", t=(0, 0.2, 2), camera=ortho(2.1, 2.1)), s=2),
            node("inside", t=(0, 0, 0.1), r=quat((0, 1, 0), 5), camera=ortho(3, 2))]
    p = "cams/"; roots = cams + things; s = Session(write(TMP / "cams.glb", roots, "glb", unlit=True), roots)
    first = (p + "crane/arm/first", "perspective", 50); grown, tilted = (p + "big/grown", "perspective", 35), (p + "tilted", "perspective", 60)
    flat, flatgrown, inside = (p + "flat", "ortho", 2.4), (p + "double/flatgrown", "ortho", 2.1), (p + "inside", "ortho", 2)
    for name, cam, sizes in (("first", first, [(96, 64), (64, 96), (333, 7), (7, 201), (1, 1), (1, 97), (131, 1), (640, 400)]), ("camera in a scaled parent", grown, [(96, 64), (33, 33)]), ("nearly down", tilted, [(80, 50)]),
                             ("orthographic", flat, [(96, 64), (33, 22)]), ("orthographic in a scaled parent", flatgrown, [(61, 61)]), ("orthographic with things behind", inside, [(90, 60)])):
        for size in sizes:
            s.picture(3, name, size, cam)
    s.picture(3, "the first camera in the tree when none is named", (96, 64), first, options="size=96x64"); s.picture(3, "size when none is named", (640, 400), first, options="")
    for eye, at, fov in (((0, 9, 0), (0, 0, 0), 45), ((0.5, -7, 0.5), (0.5, 0, 0.5), 70), ((6, 2, 1), (0, 0, 0), 10), ((-3, 0.5, 4), (0, 0.2, -1), 110), ((0, 0.2, -8), (0, 0, 0), 25)):
        s.picture(3, f"from {eye}", (77, 51), (eye, at, fov))
    eye, at = (4, 2, 5), (0, 0, 0); s.picture(3, "angle when none is named", (60, 40), (eye, at, 45), options="size=60x40 eye=4,2,5 look=0,0,0")

    # The picture: without light every pixel is the colour of its shape, so the whole PNG is known.
    curve = lambda c: np.where(c <= 0.0031308, 12.92 * c, 1.055 * np.maximum(c, 1e-9) ** (1 / 2.4) - 0.055)
    linear = lambda c: np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    colors = np.array([n["color"] for _, n, _, _ in s.shapes])
    def drawn(name, size, cam, smooth, exposure=1, background=None, extra=""):
        options, rays = s.view(size, cam); out = s.dir / f"draw{next(s.n)}.png"
        # The ground of LOOK.md goes from the top to the bottom in linear light. One level of slack covers both ways to read "by the row's middle".
        down = np.repeat((np.arange(size[1]) + 0.5) / size[1], size[0])[:, None]; top, bottom = (linear(np.array(c) / 255) for c in ((14, 10, 28), (38, 24, 72)))
        back = top + (bottom - top) * down if background is None else np.array(background)
        total = 0; sure = True
        for a, b in itertools.product(range(smooth), repeat=2):
            o = lambda dx=0.0, dy=0.0, a=a, b=b: rays((a + 0.5) / smooth - 0.5 + dx, (b + 0.5) / smooth - 0.5 + dy)
            t = truth(s.shapes, o); sure = sure & t["sure"]
            total = total + np.where((t["who"] >= 0)[:, None], np.clip(colors[t["who"]] * exposure, 0, 1), np.clip(back * exposure, 0, 1))
        want = np.round(curve(total / smooth ** 2) * 255)
        def check(answer):
            if answer != {"ok": True}:
                return str(answer)
            im = Image.open(out)
            if im.size != size or im.format != "PNG":
                return f"{im.format} {im.size}"
            got = np.asarray(im.convert("RGB"), float).reshape(-1, 3); bad = (np.abs(got - want).max(1) > 1) & sure
            return f"{bad.sum()} of {sure.sum()} pixels wrong, first {np.flatnonzero(bad)[0]}: {got[bad][0]}, not {want[bad][0]}" if bad.any() else None
        s.ask(f"draw {out} {options} {extra}", 3, "spec", f"picture, {name}", check)
    drawn("one point", (96, 64), first, 1, extra="smooth=1"); drawn("smooth as given", (96, 64), first, 2); drawn("three points", (45, 31), flat, 3, extra="smooth=3")
    drawn("brighter", (60, 40), grown, 1, 2, extra="smooth=1 exposure=2"); drawn("other background", (50, 50), tilted, 1, 1, (0.2, 0, 0.6), extra="smooth=1 background=0.2,0,0.6")

    # No camera in the file: the whole scene has to be in the picture, whatever its size.
    for name, scale, at in (("small", 0.001, (0, 0, 0)), ("middle", 1, (30, -20, 5)), ("large", 5000, (0, 0, 0))):
        world = [node("world", *things, t=at, s=scale)]; f = Session(write(TMP / f"fit-{name}.gltf", world, "data"), world); out = f.dir / "fit"
        def fits(answer, out=out, shapes=f.shapes):
            got = np.load(out / "node.npy"); seen = {json.loads((out / "nodes.json").read_text())[i] for i in np.unique(got) if i >= 0}
            if (np.r_[got[0], got[-1], got[:, 0], got[:, -1]] >= 0).any():
                return "something is cut off by the edge"
            return None if seen >= {f"{p}" for p, n, _, _ in shapes if n["name"] != "dim"} else f"only {seen}"
        f.ask(f"raw {out} show=node size=120x80", 3, "own", "the whole scene fits", fits)

    # The same from the shell.
    scene = TMP / "cams.glb"; e = E3D
    def shell_raw():
        out = TMP / "out" / "shell"; p = cli("raw", scene, "-o", out, "--show", "node,depth", "--size", "70x50", "--camera", grown[0])
        return compare(truth(s.shapes, s.view((70, 50), grown)[1]), s.shapes, load(out, ("node", "depth"), 70, 50)) if p.returncode == 0 else p.stderr[:200]
    def shell_draw():
        out = TMP / "out" / "shell.png"; p = cli("draw", scene, "-o", out, "--size", "71x43", "--eye", "4,2,5", "--look", "0,0,0", "--fov", "40")
        return None if p.returncode == 0 and Image.open(out).size == (71, 43) else f"exit {p.returncode}, {p.stderr[:200]}"
    def no_camera():
        p = cli("draw", scene, "-o", TMP / "out" / "never.png", "--camera", "cams/nobody")
        return None if p.returncode == 1 and len(p.stderr.strip().splitlines()) == 1 else f"exit {p.returncode}, {p.stderr[:200]}"
    if 3 in WANTED:
        record(3, "spec", "raw from the shell", attempt(shell_raw)); record(3, "own", "draw from the shell", attempt(shell_draw)); record(3, "own", "a camera that is not there is an error", attempt(no_camera))


# ---- 4. what is in front of what ----

SIDES = [d for d in itertools.product((-1, 0, 1), repeat=3) if any(d) and 0 not in d or sum(map(abs, d)) == 1]


def intent4():
    def session(name, roots, **more):
        return Session(write(TMP / f"{name}.glb", roots, "glb", **more), roots)
    s = session("cross", [node("a", shape="quad", side="both", s=2), node("b", shape="quad", side="both", s=2, r=quat((0, 1, 0), 60)), node("c", shape="quad", side="both", s=(2, 1.5, 1), r=quat((1, 0.2, 0), 80)),
                          node("ball", shape="ball", s=0.7, t=(0.2, 0.1, 0.1)), node("bar", shape="box", s=(2.2, 0.15, 0.15), r=quat((1, 1, 1), 50))])
    for d in SIDES:  # planes that cut each other, from every side
        s.picture(4, f"crossing, from {d}", (72, 54), ([4 * v + 0.13 * (v == 0) for v in d], (0, 0, 0), 50))
    s = session("sides", [node("front", shape="quad", t=(-3, 0, 0)), node("back", shape="quad", side="in", t=(-3, 0, -1)), node("mirror", node("turned", shape="quad", t=(0.6, 0, 0.5), r=quat((0, 1, 0), 20)), node("box", shape="box", s=0.5, t=(0, 0, -1)), s=(-1, 1, 1)),
                          node("hollow", shape="box", side="in", t=(3, 0, 0)), node("core", shape="ball", s=0.5, t=(3, 0, 0)), node("shell", shape="ball", side="both", s=0.8, t=(0, 2.2, 0)), node("upside", shape="ball", side="in", s=(0.8, -0.8, 0.8), t=(0, -2.2, 0)),
                          node("cut", shape="quad", t=(-3, 0, 1), s=0.5, alpha=("MASK", 0.3), gone=True), node("kept", shape="quad", t=(-3, 1, 1), s=0.4, alpha=("MASK", 0.7)), node("glass", shape="quad", side="both", t=(3, 0, 2), s=0.4, alpha=("BLEND", 0.1)), node("clear", shape="quad", side="both", t=(3, 0, -2), s=0.4, alpha=("BLEND", 0.0))])
    for d in SIDES:  # surfaces that face away, mirrored ones, cut out and see-through ones
        s.picture(4, f"hidden sides, from {d}", (72, 54), ([9 * v + 0.13 * (v == 0) for v in d], (0, 0, 0), 50))
    # Very near and very far in one picture. Each card covers a part of the next; two far pairs lie close together.
    far = [(0.02, 0), (1, 1), (100, 2), (1000, 3), (1000.05, 4), (1e4, 5), (1.0005e4, 6), (1e6, 7)]
    s = session("far", [node("eye", camera=perspective(60))] + [node(f"card{i}", shape="quad", t=(z * (0.16 * i - 0.6), z * (0.05 * i - 0.2), -z), s=0.16 * z) for z, i in far])
    s.picture(4, "near and far", (120, 80), ("far/eye", "perspective", 60)); s.picture(4, "near and far", (640, 400), ("far/eye", "perspective", 60))
    s = session("close", [node("speck", shape="ball", s=0.01, t=(0, 0, -0.06)), node("wall", shape="quad", s=20, t=(0, 0, -30))]); s.picture(4, "a speck close to the eye", (64, 48), ((0, 0, 0), (0, 0, -1), 45))
    s = session("away", [node("base", node("a", shape="box", s=0.5), node("b", shape="ball", s=0.5, t=(0.6, 0.3, 0.6)), t=(500, -300, 800))]); s.picture(4, "far from the middle of the world", (64, 48), ((503, -298, 804), (500, -300, 800), 40))
    # Inside a room on a floor that goes on behind the eye: large triangles are cut by the picture and by the eye's own plane.
    s = session("room", [node("walls", shape="box", side="in", s=(5, 2.5, 7), t=(0, 2.5, 0)), node("floor", shape="quad", s=1000, t=(0, 0.01, 0), r=quat((1, 0, 0), -90)), node("table", shape="box", s=(1, 0.4, 0.6), t=(1.5, 0.41, -2), r=quat((0, 1, 0), 30)), node("lamp", shape="ball", s=0.3, t=(-1, 3, 1)),
                         node("mirror", shape="box", side="in", s=(-0.4, 0.4, 0.4), t=(-2, 1, -3))])
    for i in range(8):
        a = i * np.pi / 4 + 0.1; s.picture(4, f"in the room, turn {i}", (72, 54), ((0.3, 1.6, 0.2), (0.3 + round(float(np.sin(a)), 3), 1.5 - 0.1 * (i % 3), 0.2 - round(float(np.cos(a)), 3)), 75))
    s.picture(4, "over the roof", (72, 54), ((9, 8, 12), (0, 1, 0), 60)); s.picture(4, "under the floor", (72, 54), ((3, -2, 6), (0, 1, 0), 60))
    # Pixel centres that lie on the seam of the two triangles of a card, and on the edge that boxes share: no holes.
    for name, mode in (("seam", 4), ("seamstrip", 5), ("seamfan", 6)):
        s = session(name, [node("eye", t=(0, 0, 5), camera=ortho(2, 2)), node("card", shape="quad", s=1.75), node("wall", shape="quad", t=(0, 0, -1), s=3)], mode=mode)
        s.picture(4, "seam", (64, 64), (f"{name}/eye", "ortho", 2)); s.picture(4, "seam", (65, 65), (f"{name}/eye", "ortho", 2)); s.picture(4, "seam in perspective", (64, 64), ((0, 0, 5), (0, 0, 0), 40))
    # Thin and slanted: a card seen almost from its edge, and needles.
    s = session("thin", [node("floor", shape="quad", s=(3, 200, 1), r=quat((1, 0, 0), -89.5)), *[node(f"needle{i}", shape="box", s=(0.03, 3, 0.03), t=(i * 0.3 - 1.2, 1, -i * 4), r=quat((0, 0, 1), i * 7)) for i in range(9)]])
    s.picture(4, "thin things", (160, 100), ((0, 1, 6), (0, 0.6, 0), 50))


# ---- 12. what is at a pixel ----

def intent12():
    rng = random.Random(12)
    for k in range(3):
        roots, _ = random_tree(rng, 16); s = Session(write(TMP / f"ask{k}.glb", roots, "glb"), roots)
        for i, d in enumerate(((1, 0.4, 1), (-0.7, -0.6, 1), (0.1, 1, -0.9))):
            s.points(12, f"view {i}", (80, 60), ([5 * v for v in d], (0, 0, 0), 60), 7, rng)
    # Stored directions that are not those of the triangle, under uneven and mirrored parents, from the front and from behind.
    lean = [0.48, 0.36, 0.8]
    roots = [node("eye", t=(0, 0, 8), camera=ortho(4.5, 3)), node("plain", shape="quad", t=(-3, 1.4, 0), normal=lean, mat="Leaning"), node("squeezed", node("card", shape="quad", r=quat((0, 1, 0), 35), normal=lean, mat="Leaning too"), t=(0, 1.4, 0), s=(1, 0.8, 2.5)),
             node("mirrored", node("card", shape="quad", side="both", r=quat((1, 0, 0), 25), normal=lean), t=(3, 1.4, 0), s=(-1, 1, 1)), node("behind", shape="quad", side="both", t=(-3, -1.4, 0), r=quat((0, 1, 0), 160), normal=lean, mat="Both \"sides\" / x"),
             node("egg", shape="ball", t=(0, -1.4, 0), s=(1.2, 0.8, 0.7), mat="Egg"), node("bowl", shape="ball", side="in", t=(3, -1.4, 0), mat="Bowl")]
    s = Session(write(TMP / "lean.gltf", roots, "gltf"), roots); s.points(12, "leaning", (90, 60), ("lean/eye", "ortho", 3), 24, rng); s.points(12, "leaning, the camera of the file", (640, 400), ((0, 0, 8), (0, 0, 0), 45), 10, rng, "eye=0,0,8 look=0,0,0")
    s.points(12, "leaning, from behind", (90, 60), ((1, 0.5, -8), (0, 0, 0), 50), 10, rng)
    # Asking in between changes nothing, and a line that fails leaves the scene as it was.
    options, rays = s.view((90, 60), ("lean/eye", "ortho", 3)); keep = {}
    s.ask(f"at 45 40 {options}", 12, "own", "first time", lambda a: keep.update(a=a) or (None if a["node"] == "lean/egg" else str(a)))
    for bad in ("at", "at 5", "at five six", "att 5 5", f"at 5 5 camera=lean/nobody", "at 5 5 size=0x0", "at 5 5 size=huge"):
        s.ask(bad, 12, "own", f"refuses: {bad}", lambda a: None if list(a) == ["error"] and isinstance(a["error"], str) else str(a))
    s.ask(f"at 45 40 {options}", 12, "own", "the same afterwards", lambda a: None if a == keep["a"] else f"{a}, not {keep['a']}")

    # From the shell: at and tree agree, and the point lies on the shape where tree says it is.
    def shell():
        a = json.loads(cli("at", TMP / "lean.gltf", 45, 40, "--camera", "lean/eye", "--size", "90x60").stdout); t = json.loads(cli("tree", TMP / "lean.gltf").stdout)
        n = next(n for n in t["nodes"] if n["path"] == a["node"]); p = np.linalg.inv(np.reshape(n["global"], (4, 4)).T) @ [*a["position"], 1]
        return None if a["node"] == "lean/egg" and "mesh" in n["kinds"] and abs(np.linalg.norm(p[:3]) - 1) < 5e-3 else f"{a}, {n}, {p}"
    if 12 in WANTED:
        record(12, "own", "at and tree agree from the shell", attempt(shell))
        ask = ("at", TMP / "lean.gltf", 45, 40, "--camera", "lean/eye", "--size", "90x60"); piped = attempt(lambda: json.loads(cli(*ask).stdout))
        for name, args, more in (("--json", (*ask, "--json"), {}), ("NO_COLOR", ask, {"NO_COLOR": "1"}), ("TERM=dumb", ask, {"TERM": "dumb"})):
            record(12, "own", f"plain in a terminal with {name}", attempt(lambda: None if json.loads(terminal(*args, **more)) == piped else "another answer than in a pipe"))


def show(rows, detail):
    """Plain in a pipe. In a terminal the colours, marks and spacing of LOOK.md."""
    drawn = sys.stdout.isatty() and "NO_COLOR" not in os.environ and os.environ.get("TERM") != "dumb"
    paint = lambda c, s: f"\x1b[38;2;{';'.join(str(round(v)) for v in c)}m{s}\x1b[0m" if drawn else s
    dim, stops = (150, 150, 150), np.array([(168, 112, 255), (0, 176, 255), (255, 94, 135), (168, 112, 255)])
    turn = lambda i: (184, 44, 255) if "PH_PANE" in os.environ else [np.interp(i % 56 / 56 * 3, range(4), stops[:, k]) for k in range(3)]
    if drawn:
        print("  " + "".join(paint(turn(i), ch) for i, ch in enumerate("holdout checks")) + "\n")
    for i, mine in rows:
        bad = [r for r in mine if r[3]]; sources = ", ".join(f"{n} {s}" for s, n in sorted(collections.Counter(r[1] for r in mine).items())); text = f"{len(mine) - len(bad)} of {len(mine)}"
        print(f"  {paint((255, 92, 92), '✕') if bad else paint((41, 201, 121), '●')} {paint(dim, f'intent {i:>2}')} {paint((230, 230, 230), f'{text:<10}')} {paint(dim, sources)}" if drawn else f"intent {i}: {text} ({sources})")
        for r in bad if detail else ():
            print(f"    {paint(dim, r[2])} {r[3]}" if drawn else f"  {r[2]}: {r[3]}")


def ordinary():
    """Real models, opened the way a person types it: beside the file, by its short name, with no options but the needed one."""
    models = ASSETS / "samples" / "Models"; fruit, crate = models / "Avocado" / "glTF-Binary", models / "Box With Spaces" / "glTF"; out = TMP / "out"; out.mkdir(exist_ok=True)

    def complain(text):
        raise ValueError(text)

    def right(p):
        return p.stdout if p.returncode == 0 and not p.stderr else complain(f"exit {p.returncode}, {p.stderr[:200]}")

    def checked():
        a = [json.loads(right(cli("check", name, folder=f))) for f, name in ((fruit, "Avocado.glb"), (crate, "Box With Spaces.gltf"))]
        return None if [(x["file"], x["errors"]) for x in a] == [("Avocado.glb", []), ("Box With Spaces.gltf", [])] else str(a)

    def parts():
        a, b = (json.loads(right(cli("tree", name, folder=f)))["nodes"] for f, name in ((fruit, "Avocado.glb"), (crate, "Box With Spaces.gltf")))
        turned = [-1, 0, 0, 0, 0, 1, 0, 0, 0, 0, -1, 0, 0, 0, 0, 1]  # half a turn about Y, as the file says
        return None if [n["path"] for n in a + b] == ["Avocado", "Avocado/Avocado", "Box With Spaces", "Box With Spaces/Cube"] and np.allclose(a[1]["global"], turned, atol=1e-6) else str(a + b)

    def drawn():
        right(cli("draw", "Avocado.glb", "-o", out / "avocado.png", folder=fruit)); im = np.asarray(Image.open(out / "avocado.png").convert("RGB"), int)
        return None if im.shape == (400, 640, 3) and np.abs(im[200, 320] - im[200, 2]).max() > 20 and np.abs(im[0, [0, -1]] - [14, 10, 28]).max() <= 1 and np.abs(im[-1, [0, -1]] - [38, 24, 72]).max() <= 1 else f"{im.shape}, middle {im[200, 320]}, corners {im[0, 0]} {im[-1, -1]}"

    def asked():
        a = json.loads(right(cli("at", "Avocado.glb", 320, 200, folder=fruit))); right(cli("raw", "Avocado.glb", "-o", out / "avocado", "--show", "depth", folder=fruit)); d = np.load(out / "avocado" / "depth.npy")[200, 320]
        return None if (a["node"], a["material"]) == ("Avocado/Avocado", "2256_Avocado_d") and abs(a["distance"] - d) <= 1e-4 * d and max(map(abs, a["position"])) < 0.1 else f"{a}, raw {d}"
    for intent, name, check in ((1, "check", checked), (2, "tree", parts), (3, "draw", drawn), (12, "at and raw", asked)):
        if intent in WANTED:
            record(intent, "own", f"a real model in the short form: {name}", attempt(check))


INTENTS = {1: intent1, 2: intent2, 3: intent3, 4: intent4, 5: surfaces.intent5, 6: surfaces.intent6, 7: motion.intent7, 8: live.intent8, 9: live.intent9, 10: screen.intent10, 11: screen.intent11, 12: intent12, 13: screen.intent13, 14: screen.intent14, **gpu.INTENTS, **release.INTENTS}
if __name__ == "__main__":
    a = argparse.ArgumentParser(); a.add_argument("e3d", nargs="?", default=ROOT / "target" / "release" / "e3d"); a.add_argument("--intent", type=lambda s: s if s in INTENTS else int(s), choices=INTENTS); a.add_argument("--gpu", action="store_true"); a.add_argument("--detail", action="store_true"); a = a.parse_args()
    order = lambda wanted: sorted(wanted, key=lambda i: (isinstance(i, str), i)); GPU = a.gpu
    E3D, WANTED, sessions = Path(a.e3d).resolve(), {a.intent} if a.intent else set(range(2, 13)) if a.gpu else set(INTENTS), []
    if a.gpu and a.intent not in (None, *range(2, 13)):
        sys.exit("--gpu goes with the intents 2 to 12")
    if not E3D.exists():
        sys.exit(f"no program at {E3D}")
    shutil.rmtree(TMP / "out", ignore_errors=True); (TMP / "out").mkdir(parents=True)  # an old picture must not answer for a new one
    lab.use(sys.modules[__name__])
    for i in order(WANTED):
        INTENTS[i]()
    ordinary()
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        list(pool.map(Session.play, sessions))
    for intent, source, name, check in lab.after:  # these look at several pictures at once
        record(intent, source, name, attempt(check))
    for i in order(WANTED):
        record(i, "own", "no escape character in a pipe", f"in {sorted(set(escaped))}" if escaped else None)
    show([(i, [r for r in results if r[0] == i]) for i in order(WANTED)], a.detail)
    sys.exit(any(r[3] for r in results))
