"""The living tree: scene files, the lines of `run` and scripts. Godot says in which order things happen and what is refused."""
import json, os, random, re, shutil, subprocess

import numpy as np
from PIL import Image

from tool import ASSETS, CLEAN, E3D, LIMITS, TMP, Made, run, start
from tree import godot

HERE = TMP / "living"
MODELS = ASSETS / "samples/Models"
CALLS = {"enter": "enter", "ready": "ready", "process": "frame", "exit": "exit"}


def quoted(word):
    return '"' + word.replace("\\", "\\\\").replace('"', '\\"') + '"' if re.search(r'[\s"]', word) or not word else word


def three(v):
    return ",".join(repr(float(x)) for x in v)


def world(tree):
    """What a tree looks like from outside."""
    return [(n["path"], n["kinds"], n["local"], n["global"]) for n in tree["nodes"]], tree["animations"]


def picture(program, to, **more):
    got = program(" ".join(["draw", quoted(str(to)), "size=96x64", *(f"{k}={v}" for k, v in more.items())]))
    if got != {"ok": True}:
        raise RuntimeError(f"draw: {got}")
    return to.read_bytes()


# ---- The real case: a scene that somebody writes, changes in an editor and opens again.

REAL = """\
# three models, a sun, a lamp and a camera
add world node
add world/truck model file={truck}
add world/truck/Yup2Zup/Cesium_Milk_Truck/passenger model file={duck} pos=0,2,0 scale=0.004
add "world/walking man" model file={man} pos=2.5,0,0 turn=0,-30,0
play "world/walking man" 0
add world/sun sun turn=-50,30,0 power=2.5 color=1,0.9,0.8
add world/lamp lamp pos=-1,3,2 power=20 range=12
add world/eye camera pos=6,4,8 look=0,1,0 fov=35
script world/truck spin speed=45
"""


def real():
    folder = HERE / "real"
    shutil.rmtree(folder, ignore_errors=True)
    (folder / "saved").mkdir(parents=True)
    files = {"truck": "CesiumMilkTruck/glTF/CesiumMilkTruck.gltf", "duck": "Duck/glTF/Duck.gltf", "man": "CesiumMan/glTF/CesiumMan.gltf"}
    scene = folder / "street.scene"
    scene.write_text(REAL.format(**{k: os.path.relpath(MODELS / v, folder) for k, v in files.items()}))
    first, second = folder / "saved/first.scene", folder / "saved/second.scene"
    with start(scene) as e3d:
        got = e3d.opened
        yield "opens", None if got == {"ok": True} else f"{got}"
        before, seen = e3d("tree"), picture(e3d, folder / "one.png", camera="world/eye")
        paths = [n["path"] for n in before["nodes"]]
        want = {"world/truck/Yup2Zup/Cesium_Milk_Truck/passenger/node0/node1", "world/walking man", "world/lamp", "world/eye"}
        lost = [w for w in want if not any(p.startswith(w) for p in paths)]
        yield "one model stands in the node of another", None if not lost else f"no {lost}"
        yield "it is saved", None if (got := e3d(f"save {quoted(str(first))}")) == {"ok": True} else f"{got}"
        yield "saving changes nothing", None if e3d("tree") == before else "the tree is another one"
    by_hand = run("draw", scene, "-o", folder / "drawn.png", "--size", "96x64", "--camera", "world/eye")
    yield "draw shows the same", None if by_hand.returncode == 0 and (folder / "drawn.png").read_bytes() == seen else f"{by_hand.stderr.strip() or 'another picture'}"

    # As an editor leaves it: a comment, blank lines, tabs, blanks at the end, line ends of Windows, and the lamp before the models.
    text = first.read_text().splitlines()
    lamp = next(l for l in text if l.startswith("add world/lamp"))
    text.remove(lamp)
    text[1:1] = ["", "   # the lamp comes first now  ", "\t" + lamp.replace(" ", " \t ") + "   ", ""]
    first.write_text("\r\n".join(text))
    with start(first) as e3d:
        got = e3d.opened
        yield "a changed file opens", None if got == {"ok": True} else f"{got}"
        after = e3d("tree")
        order = [n["path"] for n in after["nodes"] if n["path"].count("/") == 1]
        yield "the moved line moves the node", None if order[:2] == ["world/lamp", "world/truck"] else f"{order}"
        same = {n["path"]: n for n in after["nodes"]} == {n["path"]: n for n in before["nodes"]}
        yield "and nothing else", None if same else "other nodes or places"
        yield "the same picture", None if picture(e3d, folder / "two.png", camera="world/eye") == seen else "another picture"
        e3d("step 1")
        turned = next(n for n in e3d("tree")["nodes"] if n["path"] == "world/truck")["local"]
        off = np.abs(np.array(turned[:3]) - [np.sqrt(0.5), 0, -np.sqrt(0.5)]).max()
        yield "the truck turns by 45 degrees in a second", None if off < 1e-6 else f"{turned[:3]}"
        later = e3d("tree")
        e3d(f"save {quoted(str(second))}")
    with start(second) as e3d:
        got = {n["path"]: n["local"] for n in e3d("tree")["nodes"]}
        rest = {n["path"]: n["local"] for n in later["nodes"] if not n["path"].startswith("world/walking man/")}
        yield "saved after a step, the truck stands as it was", None if all(got[p] == l for p, l in rest.items()) else "another place"


# ---- Godot, live: the same trees, the same changes inside callbacks and from outside.


def node(id, *children, rng=None, **on):
    """A node as tree.gd takes it. `on` is one change for one callback, by Godot's name of it."""
    out = {"id": id, "children": list(children), "on": {when: [op] for when, op in on.items()}, "pos": [0, 0, 0], "turn": [0, 0, 0], "scale": [1, 1, 1]}
    return out | somewhere(rng) if rng else out


def somewhere(rng):
    # The numbers stay near 1, since the limit is absolute and Godot counts in 32 bits.
    return {"pos": [round(rng.uniform(-1, 1), 3) for _ in range(3)], "turn": [round(rng.uniform(-180, 180), 2) for _ in range(3)], "scale": [round(rng.uniform(0.7, 1.3), 3) for _ in range(3)]}


def walk(tree, parent=None):
    yield tree, parent
    for c in tree["children"]:
        yield from walk(c, tree["id"])


def table():
    """X makes one change in each of its callbacks. For exit, P is removed from outside."""
    model = lambda: {"op": "add", "tree": node("mN", node("kN", node("kM")))}
    changes = {
        "add to itself": model() | {"to": "X"}, "add to its parent": model() | {"to": "P"}, "add to another branch": model() | {"to": "Q"},
        **{f"remove {who}": {"op": "remove", "node": who} for who in "XCABZ"},
        **{f"move {who} to {to}{' and keep' * keep}": {"op": "move", "node": who, "to": to, "keep": keep} for who, to in ("XQ", "CQ", "BQ", "ZX", "ZP", "CX", "XP", "DQ") for keep in (False, True)},
        "set itself": {"op": "set", "node": "X", "pos": [1, 2, 3], "turn": [10, 20, 30]},
    }
    for when in CALLS:
        for name, op in changes.items():
            for later in (False, True):
                rng = random.Random(f"{when}{name}{later}")
                n = lambda id, *c, **on: node(id, *c, rng=rng, **on)
                tree = n("R", n("P", n("A"), n("X", n("C", n("D")), **{when: op | {"deferred": later}}), n("B")), n("Q", n("Z")))
                yield f"{when}: {'later ' * later}{name}", tree, [[1, {"op": "remove", "node": "P"}]] if when == "exit" else []

    # The node above the branch, R, asked by the top of the branch, by the middle and from deep below. A model M brings the branch when it enters.
    above = {"add to": model() | {"to": "R"}, "remove one of": {"op": "remove", "node": "Q"}, "move one of": {"op": "move", "node": "Q", "to": "S", "keep": False}}
    for name, op in above.items():
        for asker in "PXD":
            for how in ("enters", "is ready", "is removed", "is moved"):
                rng = random.Random(f"{name}{asker}{how}")
                n = lambda id, *c, **on: node(id, *c, rng=rng, **on)
                when = {"enters": "enter", "is ready": "ready"}.get(how, "exit")
                on = lambda id: {when: op | {"deferred": False}} if id == asker else {}
                branch = n("P", n("X", n("D", **on("D")), **on("X")), **on("P"))
                rest = [n("Q", n("Z")), n("S")]
                if when == "exit":
                    yield f"{name} the node above, {asker} asks, the branch {how}", n("R", branch, *rest), [[1, {"op": "remove", "node": "P"} if how == "is removed" else {"op": "move", "node": "P", "to": "S", "keep": False}]]
                else:
                    yield f"{name} the node above, {asker} asks, the branch {how}", n("R", *rest), [[1, {"op": "add", "tree": node("mP", branch), "to": "R"}]]


def skewed():
    """Keys on a node that a move with keep left skewed, or mirrored, or neither."""
    turned = {"turn": [10, 20, 30]}
    for shape, scale in {"skewed": [1.3, 0.7, 1], "mirrored": [-1, 1, 1], "skewed and mirrored": [-1.3, 0.7, 1], "even": [1.2, 1.2, 1.2]}.items():
        for name, sets in {"turn": [turned], "scale": [{"scale": [0.8, 1.1, 0.9]}], "pos": [{"pos": [1, 2, 3]}], "turn, then scale": [turned, {"scale": [1, 1, 1]}], "scale, then turn": [{"scale": [1, 1, 1]}, turned], "nothing": []}.items():
            tree = node("R", node("A", node("X") | {"pos": [0.3, 0.2, 0.1], "turn": [20, 35, 50], "scale": [1, 1.2, 0.9]}) | {"scale": scale, "turn": [5, 15, 25]}, node("B"))
            yield f"{shape}: {name}", tree, [[1, {"op": "move", "node": "X", "to": "B", "keep": True}], *([2 + i, {"op": "set", "node": "X"} | keys] for i, keys in enumerate(sets))]


def grown():
    """Random trees of probes, some of which change the tree, and changes from outside."""
    rng = random.Random(20261225)
    for i in range(300):
        fresh = iter(range(1000))
        new = lambda letter: node(f"{letter}{next(fresh)}", rng=rng)
        tree = new("n")
        nodes = [tree]
        for _ in range(rng.randint(3, 11)):
            nodes.append(new("n"))
            rng.choice(nodes[-4:-1])["children"].append(nodes[-1])
        near = {n["id"]: [p, *(c["id"] for c in n["children"])] for n, p in walk(tree)}

        below = {n["id"]: {b["id"] for b, _ in walk(n)} for n, _ in walk(tree)}

        def change(me=None, when=None):
            ids = [n["id"] for n in nodes]
            # Mostly close to the one that asks, where the locks are.
            who = lambda: rng.choice([w for w in [me, *near[me]] if w]) if me and rng.random() < 0.6 else rng.choice(ids)
            what = rng.choice(["add", "add", "remove", "move", "move", "move", "set"])
            if what == "add":
                model = node(f"m{next(fresh)}", new("k"))
                model["children"][0]["children"] = [new("k") for _ in range(rng.randint(0, 2))]
                op = {"op": "add", "to": who(), "tree": model}
            elif what == "remove":
                op = {"op": "remove", "node": who()}
            elif what == "move":
                op = {"op": "move", "node": who(), "to": who(), "keep": rng.random() < 0.5}
                # A place below itself is refused by both, but Godot loses the node.
                while op["to"] in below[op["node"]]:
                    op |= {"node": who(), "to": who()}
            else:
                key = rng.choice(["pos", "turn", "scale"])
                op = {"op": "set", "node": who(), key: somewhere(rng)[key]}
            op["deferred"] = bool(me) and rng.random() < 0.25
            if when == "enter" and not op["deferred"]:
                op |= {"keep": False} if "keep" in op else {}  # Godot forgets the place of a node that has not entered.
            return op

        for n in rng.sample(nodes, min(len(nodes), rng.randint(1, 4))):
            when = rng.choice(list(CALLS))
            n["on"] = {when: [change(n["id"], when)]}
        yield f"random {i}", tree, [[frame, change()] for frame in (1, 2, 3) if rng.random() < 0.8]


class Followed:
    """The tree of a case along Godot's log, to know the path of a node at the moment of each change."""

    def __init__(self, tree, ops, log):
        self.up, self.inside, self.asked, self.paths, self.drop = {}, set(), {}, {}, None
        self.grow(tree)
        waiting = []
        for _, op in ops:
            self.asked[op["tag"]] = (None, None, op)
        for e in log:
            asker = self.asked[e["tag"]] if isinstance(e, dict) else (None, None, None)
            # A branch leaves its place when its top has had its exit, with what the top does in there.
            for w in [w for w in waiting if w["node"] not in self.inside and not (asker[0] == w["node"] and asker[1] == "exit" and not asker[2]["deferred"])]:
                waiting.remove(w)
                self.up[w["node"]] = w.get("to")
            if isinstance(e, list):
                if e[0] == "enter":
                    self.inside.add(e[1])
                elif e[0] == "exit":
                    self.inside.discard(e[1])
                continue
            me, when, op = asker
            if op["op"] == "add":
                self.grow(op["tree"], op["to"], attached=False)
            who = op["tree"]["id"] if op["op"] == "add" else op["node"]
            self.paths[e["tag"]] = [self.path(op["to"]) and f"{self.path(op['to'])}/{who}" if op["op"] == "add" else self.path(who), self.path(op["to"]) if "to" in op else None]
            if None in self.paths[e["tag"]][: 1 + (op["op"] == "move")]:
                self.drop = "it names a node that is out of the tree, which has no path"
            if e["ok"] and "to" in op and (op["op"] == "add" or self.up[who] != op["to"]):
                if when == "exit" and not op["deferred"] and any(top in self.line(op["to"]) and top in self.line(me) for top in [w["node"] for w in waiting]):
                    self.drop = "Godot adds to a node that is leaving"
            if e.get("lost"):
                self.drop = "Godot loses the node"
            if op.get("keep") and who not in self.inside:
                self.drop = "Godot forgets the place of a node that has not entered"
            if op["op"] in ("move", "remove") and e["ok"] and when == "exit" and not op["deferred"] and any(who in self.line(w["node"]) for w in waiting):
                self.drop = "Godot lets a node exit twice"
            if self.drop:
                return
            if e["ok"] and op["op"] == "add":
                self.up[who] = op["to"]
            elif e["ok"] and (op["op"] == "remove" or op["op"] == "move" and self.up[who] != op["to"]):
                waiting.append(op)

    def grow(self, tree, parent="T", attached=True):
        for n, p in walk(tree, parent):
            self.up[n["id"]] = p if attached or p != parent else None
            for when, ops in n["on"].items():
                self.asked[ops[0]["tag"]] = (n["id"], when, ops[0])

    def line(self, id):
        out = [id]
        while (id := self.up.get(id)) is not None:
            out.append(id)
        return out

    def path(self, id):
        line = self.line(id)
        return "/".join(reversed(line)) if line[-1] == "T" else None


def tagged(tree, ops):
    """Gives every change a name of its own. Godot's log says it back."""
    for n, _ in walk(tree):
        for asked in n["on"].values():
            asked[0]["tag"] = f"{n['id']}!"
            if "tree" in asked[0]:
                tagged(asked[0]["tree"], [])
    for i, (_, op) in enumerate(ops):
        op["tag"] = f"o{i}"
        if "tree" in op:
            tagged(op["tree"], [])


def said(op, paths, folder, case):
    """A change as a line of e3d. One that Godot never came to names nothing."""
    if paths is None:
        return "remove never"
    path, to = [p and p.replace("T", case, 1) for p in paths]
    if op["op"] == "add":
        file = folder / f"{case} {op['tree']['id']}.scene"
        file.write_text(op["written"])
        line = f"add {path} model file={quoted(str(file))}"
    elif op["op"] == "remove":
        line = f"remove {path}"
    elif op["op"] == "move":
        line = f"move {path} {to}{' keep' * op.get('keep', False)}"
    else:
        line = " ".join([f"set {path}", *(f"{k}={three(op[k])}" for k in ("pos", "turn", "scale") if k in op)])
    return f"later {line}" if op.get("deferred") else line


def scene_of(tree, paths, folder, case, top=""):
    """The lines of a scene file for a tree of probes."""
    out = []
    for n in tree:
        path = top + n["id"]
        out.append(f"add {path} node pos={three(n['pos'])} turn={three(n['turn'])} scale={three(n['scale'])}")
        do = ""
        for when, (op,) in n["on"].items():
            if "tree" in op:
                op["written"] = scene_of(op["tree"]["children"], paths, folder, case)
            do = f" on={CALLS[when]} do={quoted(said(op, paths.get(op['tag']), folder, case))}"
        out.append(f"script {path} probe{do}")
        out += scene_of(n["children"], paths, folder, case, path + "/").splitlines()
    return "\n".join(out) + "\n"


def logged(log):
    """Our log in the words of Godot's, without the lines that only hand on a later one."""
    names = {v: k for k, v in CALLS.items()}
    out = []
    for e in log:
        if "call" in e:
            out.append([names[e["call"]], e["path"].split("/")[-1]])
        elif not e["do"].startswith("later "):
            words = e["do"].split()
            out.append([words[0], words[1].split("/")[-1], "ok" in e])
    return out


def like_godot(cases):
    """Plays every case in Godot, one start for all, and then in one `e3d run`. Gives (name, what differs)."""
    folder = HERE / "godot"
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    cases = list(cases)
    for _, tree, ops in cases:
        tagged(tree, ops)
    frames = 5
    theirs = godot([{"name": name, "frames": frames, "tree": node("T", tree), "ops": ops} for name, tree, ops in cases])
    played, dropped = {}, {}
    for i, (name, tree, ops) in enumerate(cases):
        got = Followed(tree, ops, theirs[name]["log"])
        if got.drop:
            dropped.setdefault(got.drop, []).append(name)
            continue
        case = f"c{i}"
        for _, op in ops:
            if "tree" in op:
                op["written"] = scene_of(op["tree"]["children"], got.paths, folder, case)
        (folder / f"{case}.scene").write_text(scene_of([tree], got.paths, folder, case))
        played[case] = (name, ops, got.paths, [])
    with start() as e3d:
        for frame in range(frames):
            for case, (name, ops, paths, log) in played.items():
                log.append(["frame", frame])
                if frame == 0:
                    answer = e3d(f"add {case} model file={quoted(str(folder / case) + '.scene')}")
                    if "error" in answer:
                        raise RuntimeError(f"{name}: {answer}")
                    log += logged(answer.get("log", []))
                for at, op in ops:
                    if at == frame:
                        answer = e3d(said(op, paths.get(op["tag"]), folder, case))
                        log.append([op["op"], op["tree"]["id"] if "tree" in op else op["node"], "ok" in answer])
                        log += logged(answer.get("log", []))
            answer = e3d("step 0.1")
            if "ok" not in answer:
                raise RuntimeError(f"step: {answer}")
            for e in answer.get("log", []):
                played[e["path"].split("/")[0]][3].extend(logged([e]))
        tree = e3d("tree")
    ours = {}
    for n in tree["nodes"]:
        ours.setdefault(n["path"].split("/")[0], []).append(n)
    for case, (name, ops, _, log) in played.items():
        them = theirs[name]
        want = []
        for e in them["log"]:
            if isinstance(e, dict):
                want.append([e["op"], e["node"], e["ok"]])
            elif e[0] == "frame" or e[1] != "T" and e[1][0] != "m":
                want.append(e)
        why = None
        if log != want:
            k = next((k for k, (a, b) in enumerate(zip(log, want)) if a != b), min(len(log), len(want)))
            why = f"after {want[max(0, k - 3):k]} comes {log[k:k + 2]}, in Godot {want[k:k + 2]}"
        order = [n["path"].split("/")[-1] for n in ours[case][1:]]
        if order != them["order"][1:]:
            why = why or f"the tree is {order}, in Godot {them['order'][1:]}"
        for n in ours[case][1:]:
            id = n["path"].split("/")[-1]
            for what in ("local", "global"):
                if not why:
                    off = np.abs(np.reshape(n[what], (4, 4)).T[:3] - np.reshape(them["nodes"][id][what], (3, 4))).max()
                    why = f"{id} {what} is off by {off:.2g}" if off > LIMITS["transforms"]["absolute"] else None
        yield name, why
    left = sum(map(len, dropped.values()))
    yield f"{left} of {len(cases)} left out", None if left < len(cases) / 3 else f"too many: { {k: len(v) for k, v in dropped.items()} }"


# ---- Our own rules.

BOX = MODELS / "BoxTextured/glTF/BoxTextured.gltf"
MOVING = MODELS / "BoxAnimated/glTF/BoxAnimated.gltf"


def fresh(name):
    folder = HERE / name
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    return folder


def told(why):
    """A case that passes when `why` is empty."""
    return None if not why else str(why)


def saved():
    """After random edits, what is saved gives the same tree and the same picture."""
    folder = fresh("saved")
    (folder / "parts").mkdir()
    (folder / "elsewhere/deep").mkdir(parents=True)
    (folder / "parts/shelf.scene").write_text(f"add shelf node pos=0,0.5,0\nadd shelf/box model file={quoted(os.path.relpath(BOX, folder / 'parts'))} scale=0.5\nadd shelf/moving model file={quoted(str(MOVING))}\nplay shelf/moving 0\nscript shelf spin speed=30\n")
    for seed in range(24):
        rng = random.Random(seed)
        three_of = lambda low, high: three([rng.uniform(low, high) for _ in range(3)])
        own, moving = ["top"], []

        def keys(kind, some=0.5):
            every = {"pos": lambda: three_of(-2, 2), "turn": lambda: three_of(-400, 400), "scale": lambda: rng.choice([repr(rng.uniform(0.2, 2)), three_of(-1.5, 1.5)])}
            if kind in ("sun", "lamp", "spot"):
                every |= {"color": lambda: three_of(0, 1), "power": lambda: repr(rng.uniform(1, 30))}
            if kind in ("lamp", "spot"):
                every["range"] = lambda: repr(rng.uniform(5, 50))
            if kind == "spot":
                every |= {"inner": lambda: repr(rng.uniform(0, 30)), "outer": lambda: repr(rng.uniform(31, 90))}
            if kind == "camera":
                every["fov"] = lambda: repr(rng.uniform(20, 100))
                if rng.random() < 0.5:
                    every.pop("turn")
                    every["look"] = lambda: three_of(-5, 5)
            return "".join(f" {k}={v()}" for k, v in every.items() if rng.random() < some)

        with start() as e3d:
            wrong = []

            def do(line, refused=False):
                answer = e3d(line)
                if "ok" not in answer and not refused:
                    wrong.append(f"{line}: {answer}")
                return answer

            do("add top node")
            do("add view camera pos=3,3,8 look=0,0,0")
            kinds = {"top": "node", "view": "camera"}
            for i in range(rng.randint(12, 30)):
                what = rng.random()
                if what < 0.5:
                    kind = rng.choice(["node", "model", "model", "sun", "lamp", "spot", "camera"])
                    path = f"{rng.choice(own)}/{rng.choice(['a', 'two words', 'x=y', 'say \"hi\"', '#', 'back\\\\slash', 'ä'])}{i}"
                    file = rng.choice([BOX, MOVING, folder / "parts/shelf.scene"])
                    do(f"add {quoted(path)} {kind}{f' file={quoted(str(file))}' if kind == 'model' else ''}{keys(kind)}")
                    own.append(path)
                    kinds[path] = kind
                    if kind == "model" and file == MOVING:
                        do(f"play {quoted(path)} 0{rng.choice(['', ' once'])}")
                        moving.append(path)
                    if rng.random() < 0.3:
                        do(f"script {quoted(path)} {rng.choice(['spin', 'spin speed=-20', 'probe', 'probe on=frame do="later tree"'])}")
                elif what < 0.75:
                    path = rng.choice(own)
                    do(f"set {quoted(path)}{keys(kinds[path], 0.7) or ' pos=0,0,0'}")
                elif what < 0.85:
                    path, to = rng.choice(own), rng.choice(own)
                    if path != "top" and not (to + "/").startswith(path + "/") and "ok" in do(f"move {quoted(path)} {quoted(to)}{rng.choice(['', ' keep'])}", refused=True):
                        again = lambda p: (to + "/" + path.split("/")[-1] + p[len(path):]) if (p + "/").startswith(path + "/") else p
                        own, moving, kinds = list(map(again, own)), list(map(again, moving)), {again(p): k for p, k in kinds.items()}
                elif what < 0.9 and len(own) > 3:
                    path = rng.choice(own[1:])
                    do(f"remove {quoted(path)}")
                    own = [p for p in own if not (p + "/").startswith(path + "/")]
                    moving = [p for p in moving if p in own]
                else:
                    do(f"step {rng.uniform(0, 1)}")
            # The parts of a shelf are turned by its own script, which no line of ours can say. Shelves that have moved go.
            to, skewed = folder / rng.choice([".", "elsewhere", "elsewhere/deep"]) / f"{seed}.scene", 0
            while "error" in (answer := e3d(f"save {quoted(str(to))}")):
                named = sorted((p for p in own if p != "top" and p in answer["error"]), key=len)
                if not named:
                    wrong.append(f"save: {answer}")
                    break
                skewed += 1
                do(f"remove {quoted(named[-1])}")
                own = [p for p in own if not (p + "/").startswith(named[-1] + "/")]
                moving = [p for p in moving if p in own]
            for path in moving:
                do(f"play {quoted(path)} 0")
            before = e3d("tree")
            seen = picture(e3d, folder / "before.png", camera="view")
        if not wrong:
            with start(to) as e3d:
                if "error" in e3d.opened:
                    wrong.append(e3d.opened)
                else:
                    after = e3d("tree")
                    if world(after) != world(before):
                        a, b = world(before)[0], world(after)[0]
                        wrong.append(next((f"{x} became {y}" for x, y in zip(a, b) if x != y), f"{len(a)} nodes became {len(b)}"))
                    elif picture(e3d, folder / "after.png", camera="view") != seen:
                        wrong.append("another picture")
        yield f"seed {seed}, {len(own)} nodes, {skewed} refused", told(wrong and wrong[0])


def refused():
    """A line that fails changes nothing. Each is tried on a scene in which nothing else moves."""
    folder = fresh("refused")
    (folder / "itself.scene").write_text("add a node\nadd a/again model file=itself.scene\n")
    (folder / "one.scene").write_text("add a node\nadd a/b model file=two.scene\n")
    (folder / "two.scene").write_text("add a node\nadd a/b model file=one.scene\n")
    (folder / "late.scene").write_text("add a node\nadd a/b lamp\nscript a probe\nadd a/b lamp\n")
    (folder / "step.scene").write_text("add a node\nset a pos=1,1,1\n")
    (folder / "noise.scene").write_bytes(bytes(range(256)) * 4)
    (folder / "broken.gltf").write_text("{")
    scene = folder / "scene.scene"
    scene.write_text(f"""add r node
add r/p node pos=1,2,3
add r/p/c node
add r/q node
add r/q/c lamp power=3
add r/box model file={quoted(str(BOX))}
add r/moving model file={quoted(str(MOVING))}
play r/moving 0
add r/flat node scale=1,0,1
add r/eye camera
add r/spot spot
script r/p probe
script r spin
""")
    f = lambda name: f"file={quoted(str(folder / name))}"
    mistakes = [
        "nonsense", "add", "add r/x", "add r/x thing", "add r/p node", "add no/x node", "add r/ node", 'add "" node', "add /r node", "add r//x node", "add r/x node pos=1,2", "add r/x node pos=1,2,x",
        "add r/x node pos=1,2,3,4", "add r/x node pos=nan,0,0", "add r/x node pos=inf,0,0", "add r/x node pos=1e999,0,0", "add r/x node scale=1,2", "add r/x node scale=", "add r/x node colour=1,1,1", "add r/x node pos",
        "add r/x node power=3", "add r/x node file=x.gltf", "add r/x lamp inner=3", "add r/x lamp fov=3", "add r/x sun range=3", "add r/x sun color=1,1", "add r/x lamp range=0", "add r/x lamp range=-1", "add r/x lamp power=-1",
        "add r/x spot inner=50", "add r/x spot outer=91", "add r/x spot inner=-1", "add r/x camera fov=0", "add r/x camera fov=180", "add r/x camera turn=1,2,3 look=1,2,3", "add r/x camera look=0,0,0", "add r/x lamp look=1,1,1",
        "add r/x model", "add r/x model file=none.gltf", "add r/x model file=none.scene", f"add r/x model {f('broken.gltf')}", f"add r/x model {f('noise.scene')}", f"add r/x model {f('late.scene')}", f"add r/x model {f('step.scene')}",
        f"add r/x model {f('itself.scene')}", f"add r/x model {f('one.scene')}", f"add r/x model file={quoted(str(folder))}", f"add r/x model {f('late.scene')} pos=1", f"add no/x model file={quoted(str(BOX))}", 'add r/x node "pos=1,2,3',
        "script", "script r/p", "script r/p none", "script no probe", "script r/p spin speed=x", "script r/p spin fast=1", "script r/p probe on=never do=tree", "script r/p probe on=frame", "script r/p probe do=tree", "script r/p probe tree",
        "play", "play r/moving", "play r/moving none", "play r/moving 1", "play r/p 0", "play no 0", "play r/moving 0 twice", "play r/moving 0 once again", "play r/box 0", "stop", "stop no", "stop r/p", "stop r/moving now",
        "set", "set r/p", "set no pos=1,1,1", "set r/p pos=1,1,1 turn=x", "set r/p pos=1,1,1 power=2", "set r/p pos", "set r/spot outer=20 inner=30", "set r/eye look=1,1,1 turn=1,1,1", "set r/p file=x.gltf", "set r/p pos=1,1,1 pos=2,2,2",
        "move", "move r/p", "move no r", "move r/p no", "move r/p r/p", "move r/p r/p/c", "move r/p/c r/q", "move r r/q", "move r/p r/q kept", "move r/p r/q keep now", "move r/p r/flat keep",
        "remove", "remove no", "remove r/p now", "remove r/p/no", "later", "later nonsense", "later remove no", "step", "step x", "step -1", "step nan", "step inf", "step 1 2",
        "tree r", "save", f"save {quoted(str(folder / 'no/such/folder.scene'))}", f"save {quoted(str(folder / 'x.gltf'))}", f"save {quoted(str(folder / 'a.scene'))} b", "at 1", "at x y", "at -1 0", "draw", "raw", f"raw {folder}/raw show=no",
        f"draw {folder}/x.png size=0x0", f"draw {folder}/x.png camera=no", f"draw {folder}/x.png camera=r/p", f"draw {folder}/x.png play=none",
    ]
    with start(scene) as e3d:
        yield "the scene opens", told(e3d.opened.get("error"))
        before = e3d("tree")
        for line in mistakes:
            answer, after = e3d(line), e3d("tree")
            why = f"it answers {answer}" if list(answer) != ["error"] or not isinstance(answer["error"], str) or not answer["error"] else "the tree is another one" if after != before else None
            yield line.replace(str(folder), "")[:70], why
        answer = e3d("step 0.5")
        yield "afterwards the scene goes on as if nothing was", told(answer != {"ok": True, "time": 0.5, "log": [{"call": "frame", "path": "r/p"}]} and answer)
    for name in ("itself", "one", "late", "step", "noise", "none"):
        with start(folder / f"{name}.scene") as e3d:
            empty = e3d("tree")
            yield f"{name}.scene does not open, and lines go on", told(not (list(e3d.opened) == ["error"] and empty == {"nodes": [], "animations": []} and e3d("add a node") == {"ok": True}) and f"{e3d.opened} {empty}")
        out = run("tree", folder / f"{name}.scene")
        yield f"e3d tree {name}.scene", told(not (out.returncode == 1 and not out.stdout and len(out.stderr.splitlines()) == 1) and f"{out.returncode} {out.stderr!r}")


def outside():
    """A scene file that is a model names parts of the scene around it and then fails. The program goes on, and the scene is as it was."""
    folder = fresh("outside")
    for name, line in {"add": "add r/left node", "add below": "add r/p/left node", "script": "script r spin speed=90", "play": "play r/moving 0", "add a model": f"add r/left model file={quoted(str(BOX))}"}.items():
        (folder / "inner.scene").write_text(f"add x node\n{line}\nadd x node\n")
        (folder / "outer.scene").write_text("add r node\nadd r/m model file=inner.scene\n")
        with start() as e3d:
            try:
                ready = [e3d(line) for line in ("add r node", "add r/p node", f"add r/moving model file={quoted(str(MOVING))}")]
                before = e3d("tree")
                answer = e3d(f"add m model file={quoted(str(folder / 'inner.scene'))}")
                after = [e3d(line) for line in ("tree", "step 0.5", "tree")]
                # A new node takes the number that the failed ones had.
                last = [e3d("add r/new node"), e3d("remove r"), e3d("tree")]
                good = ready == [{"ok": True}] * 3 and list(answer) == ["error"] and after == [before, {"ok": True, "time": 0.5}, before] and last == [{"ok": True}, {"ok": True}, {"nodes": [], "animations": []}]
                yield name, None if good else f"{answer} {[world(t) for t in (before, after[0], after[2])] if after[0] != after[2] else after[1]} {last}"
            except (RuntimeError, BrokenPipeError) as gone:
                yield name, f"{gone}"
        out = run("tree", folder / "outer.scene")
        yield f"{name}, e3d tree", None if out.returncode == 1 and not out.stdout and len(out.stderr.splitlines()) == 1 and out.stderr.startswith("e3d: ") else f"exit {out.returncode}: {out.stdout[:200]}{out.stderr[:200]}"
    (folder / "asks.scene").write_text('add x node\nscript x probe on=enter do="add r/asked node"\n')
    with start() as e3d:
        got = [e3d("add r node"), e3d(f"add m model file={quoted(str(folder / 'asks.scene'))}"), e3d("tree")]
        yield "what a script asks for may still name the whole scene", None if "r/asked" in [n["path"] for n in got[2]["nodes"]] else f"{got}"


def row():
    """Any number of `later` in a row is one. They come from a file too, which may be from a stranger."""
    folder, many = fresh("row"), 1_000_000
    for name, word in {"later": "later ", "in quotes": '"later" '}.items():
        with start() as e3d:
            try:
                got = [e3d(word * many + "add a node"), e3d(word * many), e3d("tree")]
                good = got[0] == {"ok": True} and got[1] == {"error": "later takes a line"} and [n["path"] for n in got[2]["nodes"]] == ["a"]
                yield f"{name}, typed", None if good else f"{str(got)[:300]}"
            except (RuntimeError, BrokenPipeError) as gone:
                yield f"{name}, typed", f"{gone}"
        line = quoted("do=" + word * many + "add a/b node")
        (folder / "x.scene").write_text(f"add a node\nscript a probe on=enter {line}\n")
        out = run("tree", folder / "x.scene")
        yield f"{name}, in a script", None if out.returncode == 0 and [n["path"] for n in json.loads(out.stdout)["nodes"]] == ["a", "a/b"] else f"exit {out.returncode}: {out.stderr[:200]}"
        (folder / "out").mkdir(exist_ok=True)
        with start(folder / "x.scene") as e3d:
            try:
                got = [e3d(f"save {quoted(str(folder / 'out/x.scene'))}"), e3d("tree")]
                good = got[0] == {"ok": True} and [n["path"] for n in got[1]["nodes"]] == ["a", "a/b"]
                yield f"{name}, in a script that is saved into another folder", None if good else f"{str(got)[:300]}"
            except (RuntimeError, BrokenPipeError) as gone:
                yield f"{name}, in a script that is saved into another folder", f"{gone}"


def together(name, lines, asked):
    """Plays lines on a scene file and compares the answers that are given with the wanted ones."""
    folder = HERE / "together"
    folder.mkdir(parents=True, exist_ok=True)
    scene = folder / f"{name}.scene"
    scene.write_text(lines)
    with start(scene) as e3d:
        for i, (line, want) in enumerate(asked):
            got = e3d.opened if line is None else e3d(line)
            if callable(want):
                if not want(got):
                    return name, f"{line}: {json.dumps(got)[:250]}"
            elif got != want:
                return name, f"{line or 'opening'}: {json.dumps(got)[:250]}"
    return name, None


def rules():
    call = lambda what, path: {"call": what, "path": path}
    did = lambda path, line, **more: {"path": path, "do": line} | (more or {"ok": True})
    paths = lambda *want: lambda got: [n["path"] for n in got["nodes"]] == list(want)
    ok = {"ok": True}
    failed = lambda path, line: lambda e: e.get("path") == path and e.get("do") == line and "error" in e and "ok" not in e

    def log(*want, time=None):
        def fits(got):
            there = got.get("log", [])
            head = {"ok": True} | ({} if time is None else {"time": time})
            return {k: v for k, v in got.items() if k != "log"} == head and len(there) == len(want) and all(w(g) if callable(w) else w == g for w, g in zip(want, there))
        return fits

    yield together("quotes", 'add "two words" node\nadd "two words/say \\"hi\\"" node\nadd "two words/back\\\\slash" node\nadd two" "words/half node\n  # a comment\n\nadd "two words/#" node', [
        (None, ok), ("tree", paths("two words", 'two words/say "hi"', "two words/back\\slash", "two words/half", "two words/#")),
        ('set "two words/say \\"hi\\"" "pos=1,1,1"', ok), ('remove "two words"', ok), ("tree", paths())])
    yield together("one change after the other", "add w node\nadd w/x node\nadd w/y node\nscript w/x probe on=frame do=\"remove w/y\"\nscript w/y probe", [
        (None, log(call("enter", "w/x"), call("enter", "w/y"), call("ready", "w/x"), call("ready", "w/y"))),
        ("step 0.04", log(call("frame", "w/x"), did("w/x", "remove w/y"), call("exit", "w/y"), time=0.04)), ("step 0", log(call("frame", "w/x"), time=0.04))])
    yield together("a do that fails is told and the line is fine", 'add w node\nscript w probe on=frame do="remove no"', [
        (None, log(call("enter", "w"), call("ready", "w"))), ("step 1", log(call("frame", "w"), failed("w", "remove no"), time=1)), ("step 1", log(call("frame", "w"), time=2))])
    yield together("two scripts run in their order", 'add w node\nscript w probe on=frame do="set w pos=1,0,0"\nscript w probe on=frame do="set w pos=2,0,0"', [
        ("step 0", log(call("frame", "w"), did("w", "set w pos=1,0,0"), call("frame", "w"), did("w", "set w pos=2,0,0"), time=0)),
        ("tree", lambda got: got["nodes"][0]["local"][12] == 2)])
    yield together("a script on a node that is there enters at once", "add w node\nadd w/x node", [
        ("script w/x probe", log(call("enter", "w/x"), call("ready", "w/x"))), ("remove w/x", log(call("exit", "w/x"))), ("step 1", {"ok": True, "time": 1})])
    yield together("ready comes once", "add w node\nadd w/x node\nadd w/x/y node\nadd w/z node\nscript w/x probe\nscript w/x/y probe", [
        ("move w/x w/z", log(call("exit", "w/x/y"), call("exit", "w/x"), call("enter", "w/z/x"), call("enter", "w/z/x/y"))), ("move w/z/x w/z", ok), ("tree", paths("w", "w/z", "w/z/x", "w/z/x/y"))])
    yield together("nobody joins one that leaves", 'add w node\nadd w/x node\nadd w/x/y node\nadd w/z node\nscript w/x probe on=exit do="add w/x/new node"\nscript w/x/y probe on=exit do="move w/z w/x/y"', [
        ("remove w/x", log(call("exit", "w/x/y"), failed("w/x/y", "move w/z w/x/y"), call("exit", "w/x"), failed("w/x", "add w/x/new node"))), ("tree", paths("w", "w/z"))])
    yield together("the node above a branch that leaves is locked", 'add w node\nadd w/x node\nadd w/x/y node\nadd w/z node\nscript w/x/y probe on=exit do="remove w/z"\nscript w/x probe on=exit do="add w/new node"', [
        ("remove w/x", log(call("exit", "w/x/y"), failed("w/x/y", "remove w/z"), call("exit", "w/x"), failed("w/x", "add w/new node"))), ("tree", paths("w", "w/z")), ("add w/new node", ok), ("remove w/z", ok)])
    yield together("a new parent elsewhere stays too", 'add w node\nadd w/x node\nadd v node\nadd v/z node\nscript w/x probe on=exit do="remove v/z"', [
        ("move w/x v/z", log(call("exit", "w/x"), failed("w/x", "remove v/z"), call("enter", "v/z/x"))), ("tree", paths("w", "v", "v/z", "v/z/x"))])
    yield together("a move does not lose its node", 'add w node\nadd w/x node\nadd w/z node\nscript w/x probe on=exit do="remove w/z"', [
        ("move w/x w/z", log(call("exit", "w/x"), failed("w/x", "remove w/z"), call("enter", "w/z/x"))), ("tree", paths("w", "w/z", "w/z/x"))])
    yield together("nor its place to another of that name", 'add w node\nadd w/x node\nadd w/z node\nscript w/x probe on=exit do="add w/z/x node"', [
        ("move w/x w/z", log(call("exit", "w/x"), failed("w/x", "add w/z/x node"), call("enter", "w/z/x"))), ("tree", paths("w", "w/z", "w/z/x"))])
    yield together("later waits for the outermost pass", 'add w node\nadd w/a node\nadd w/b node\nscript w/a probe on=frame do="later remove w/b"\nscript w/b probe', [
        ("step 0", log(call("frame", "w/a"), did("w/a", "later remove w/b"), call("frame", "w/b"), did("w/a", "remove w/b"), call("exit", "w/b"), time=0)), ("later remove w/a", log(call("exit", "w/a")))])
    yield together("a step inside a callback is refused", 'add w node\nscript w probe on=frame do="step 1"\nscript w probe on=frame do="later step 1"', [
        ("step 1", lambda got: got["time"] == 1 and len([e for e in got["log"] if "error" in e]) == 2)])
    yield together("the top removes itself while it enters", "", [
        ("add w node", ok), ('script w probe on=enter do="remove w"', log(call("enter", "w"), did("w", "remove w"), call("exit", "w"))), ("tree", paths())])
    yield together("a scene file inside another", "add w node", [
        (f"add w/m model file={quoted(str(HERE / 'together/quotes.scene'))}", ok), ("tree", lambda got: got["nodes"][1]["kinds"] == ["model"] and got["nodes"][2]["path"] == "w/m/two words"),
        ('set "w/m/two words" pos=1,0,0', ok), (f"save {quoted(str(HERE / 'together/no.scene'))}", lambda got: "w/m/two words" in got.get("error", "")), ("remove w/m", ok), (f"save {quoted(str(HERE / 'together/no.scene'))}", ok)])
    box = quoted(str(BOX))
    for what, change, name in (("set", "set w/m/node0 pos=1,0,0", "w/m/node0"), ("moved", "move w/m/node0/node1 w", "w/node1"), ("removed", "remove w/m/node0", "w/m/node0")):
        yield together(f"a part that was {what} cannot be saved", f"add w node\nadd w/m model file={box}", [
            (change, ok), (f"save {quoted(str(HERE / 'together/no.scene'))}", lambda got: name in got.get("error", "")), ("tree", lambda got: True)])
    for size in ("1", "0.00001", "1000000"):
        yield together(f"a skew is not lost at a size of {size}", f"add w node\nadd w/flat node scale=1,0.5,1\nadd w/flat/x node turn=0,0,30 scale={size}\nadd w/flat/y node turn=0,90,0 scale={size}\nadd other node pos=1000,0,0", [
            ("move w/flat/y other keep", ok), (f"save {quoted(str(HERE / 'together/no.scene'))}", ok), ("move w/flat/x other keep", ok), (f"save {quoted(str(HERE / 'together/no.scene'))}", lambda got: "other/x" in got.get("error", "")),
            ("set other/x turn=0,0,0", ok), (f"save {quoted(str(HERE / 'together/no.scene'))}", ok)])
    (HERE / "together/asks.scene").write_text('add a node\nadd a/b node\nscript a probe on=ready do="script a/b probe on=frame do=\\"set a/b pos=1,1,1\\""\n')
    yield together("a script in a model starts its paths there", "add w node", [
        (f"add w/m model file={quoted(str(HERE / 'together/asks.scene'))}", lambda got: "error" not in json.dumps(got)), (f"save {quoted(str(HERE / 'together/no.scene'))}", lambda got: "w/m/a/b" in got.get("error", "")),
        ("step 0", log(call("frame", "w/m/a"), call("frame", "w/m/a/b"), did("w/m/a/b", "set a/b pos=1,1,1"), time=0))])
    man = quoted(str(MODELS / "CesiumMan/glTF/CesiumMan.gltf"))
    yield together("a bone can go", f"add m model file={man}\nplay m 0", [
        ("remove m/Z_UP/Armature/Skeleton_torso_joint_1", ok), ("step 0.1", {"ok": True, "time": 0.1}), (f"draw {quoted(str(HERE / 'together/man.png'))} size=32x32", ok), ("stop m", ok), ("remove m", ok), ("tree", paths())])
    yield together("a lamp inside a model can be saved", f"add w node\nadd w/m model file={box}", [
        ("add w/m/node0/lamp lamp power=5", ok), ("script w/m/node0 spin speed=0", ok), (f"save {quoted(str(HERE / 'together/lamp.scene'))}", ok)])
    with start(HERE / "together/lamp.scene") as e3d:
        yield "and is there again", None if "w/m/node0/lamp" in [n["path"] for n in e3d("tree")["nodes"]] else "it is not"


def folders():
    """Files are found from the scene file whose line it is, also after it is saved in another folder."""
    folder = fresh("folders")
    (folder / "a/b").mkdir(parents=True)
    (folder / "c d").mkdir()
    shutil.copy(MODELS / "Box/glTF-Binary/Box.glb", folder / "a/b/box.glb")
    (folder / "a/b/inner.scene").write_text('add in node\nadd in/box model file=box.glb\nscript in probe on=frame do="add in/late model file=box.glb"\n')
    (folder / "a/outer.scene").write_text('add out node\nadd out/m model file=b/inner.scene\nscript out probe on=ready do="later add out/late model file=b/box.glb"\nscript out probe on=frame do="draw picture.png size=8x8"\n')

    def played(scene):
        with start(scene) as e3d:
            first, second, tree = e3d.opened, e3d("step 1"), e3d("tree")
            errors = [e for a in (first, second) for e in a.get("log", [a]) if "error" in e]
            paths = [n["path"] for n in tree["nodes"]]
            wrong = errors + [p for p in ("out/m/in/box/node0", "out/late/node0", "out/m/in/late/node0") if not any(x.startswith(p.rsplit("/", 1)[0] + "/") for x in paths)]
            return wrong, e3d(f"save {quoted(str(folder / 'c d/never.scene'))}")

    wrong, _ = played(folder / "a/outer.scene")
    yield "lines and scripts find their files", told(wrong)
    yield "a picture of a script goes beside its scene", None if (folder / "a/picture.png").exists() else "it is not there"
    (folder / "a/picture.png").unlink(missing_ok=True)
    with start(folder / "a/outer.scene") as e3d:
        e3d("remove out/late")
        yield "it is saved elsewhere", told((got := e3d(f"save {quoted(str(folder / 'c d/moved.scene'))}")) != {"ok": True} and got)
    wrong, _ = played(folder / "c d/moved.scene")
    # The saved line draws to ../a/picture.png, outside the folder of the new scene. It cannot be let through because e3d wrote it itself:
    # the file looks the same as one that a stranger wrote with that line, and nothing in it could prove the difference.
    outside = [e for e in wrong if isinstance(e, dict) and "inside the folder of its scene" in e.get("error", "") and "picture.png" in e.get("do", "")]
    yield "and all that it reads is found from there", told([e for e in wrong if e not in outside])
    yield "the picture of its script is refused, since its old place is outside now", told((len(outside) != 1 or (folder / "a/picture.png").exists()) and wrong)
    text = (folder / "c d/moved.scene").read_text()
    shutil.move(folder, HERE / "folders moved")
    try:
        with start(HERE / "folders moved/c d/moved.scene") as e3d:
            yield "also when all of it moves to another place", told("error" in e3d.opened and f"{e3d.opened} {text}")
    finally:
        shutil.rmtree(HERE / "folders moved")
    (folder / "a/b").mkdir(parents=True)
    (folder / "me.scene").write_text('add me node\nscript me probe on=frame do="add me/again model file=me.scene"\n')
    with start(folder / "me.scene") as e3d:
        got = e3d("step 1")
        yield "a script cannot put its scene into itself", told("error" not in got.get("log", [{}])[-1] and got)
        yield "a model is not written over", told("error" not in (got := [e3d(f"add x model file={quoted(str(folder / 'me.scene'))}"), e3d(f"save {quoted(str(folder / 'me.scene'))}")][1]) and got)


def moved():
    """A scene that somebody works on in its own folder, by short names, and saves elsewhere. It has to open from there with all its models."""
    folder = fresh("moved")
    for name in ("work/my models", "away/deep"):
        (folder / name).mkdir(parents=True)
    for name in ("box.glb", "my models/box.glb"):
        shutil.copy(MODELS / "Box/glTF-Binary/Box.glb", folder / "work" / name)
    # A folder at another depth than the link to it, as /tmp is on a Mac.
    (folder / "link").symlink_to("away/deep")

    def ask(*words, lines=()):
        """The answers of `e3d run` that is started in the folder of the work."""
        out = subprocess.run([E3D, "run", *words], input="".join(f"{line}\n" for line in lines), capture_output=True, text=True, env=CLEAN, timeout=60, cwd=folder / "work")
        return [json.loads(line) for line in out.stdout.splitlines()]

    def opens(scene, *wants):
        """None if this scene opens without an error, also in its log, and has these nodes."""
        out = run("tree", scene)
        paths = [n["path"] for n in json.loads(out.stdout)["nodes"]] if out.returncode == 0 else []
        lost = [w for w in wants if not any(p.startswith(w + "/") for p in paths)]
        return told(lost and f"exit {out.returncode}, nothing below {lost}: {out.stderr[:200]}")

    got = ask("box.glb", lines=["add box/lamp lamp", "save ../away/model.scene"])
    yield "a model opened by its short name, saved elsewhere", told(got != [{"ok": True}] * 3 and got) or opens(folder / "away/model.scene", "box")
    got = ask(lines=["add m model file=box.glb", "save ../link/linked.scene"])
    yield "saved into a folder that is a link", told(got != [{"ok": True}] * 2 and got) or opens(folder / "link/linked.scene", "m")
    # The model goes before the save, so that only the script can bring it back.
    line = "add a/late model " + quoted("file=my models/box.glb")
    got = ask(lines=["add a node", "script a probe on=enter do=" + quoted(line), "remove a/late", "save ../away/script.scene"])
    yield "a script that names a file with a blank", told((len(got) != 4 or "error" in json.dumps(got)) and got) or opens(folder / "away/script.scene", "a/late")

    # Some editors of Windows put this mark at the start of a file.
    scene = folder / "work/marked.scene"
    scene.write_text("\ufeff# mine\nadd m model file=box.glb\n", "utf-8")
    yield "a file that begins with a byte order mark", opens(scene, "m")
    got = ask("marked.scene", lines=["add b node", "save marked.scene"])
    now = scene.read_text("utf-8")
    yield "and keeps its first comment when it is saved", told((got != [{"ok": True}] * 3 or now.splitlines()[0] != "# mine") and f"{got} {now[:200]!r}") or opens(scene, "m")


def held():
    """What a script of a scene that is only opened may write. Each scene is a few lines, opened with `e3d tree` and with `e3d run`."""
    folder = fresh("held")
    scene, x = folder / "scene", folder / "scene/x.scene"
    for name in ("out", "scene/.git/hooks", "scene/arrays", "scene/inner"):
        (folder / name).mkdir(parents=True)
    (scene / "Makefile").write_text("all:\n")
    for name, leads in {"link": "../out", "loose": "../out/loose.txt", "hooks": ".git/hooks", "named.scene": "Makefile", "arrays/depth.npy": "../../out/depth.npy"}.items():
        (scene / name).symlink_to(leads)

    def there():
        """All that is there but the scene itself, with what is in it."""
        return {str(p.relative_to(folder)): os.readlink(p) if p.is_symlink() else p.read_bytes() if p.is_file() else None for p in folder.rglob("*") if p != x}

    outside, dot = "inside the folder of its scene", "begins with a dot"
    one = lambda line, on="enter": f"add a node\nscript a probe on={on} do={quoted(line)}\n"
    cases = {
        "save with ..": (one("save ../outside.scene"), outside),
        "save with a full path": (one(f"save {folder / 'out/full.scene'}"), outside),
        "save through a folder that is a link": (one("save link/linked.scene"), outside),
        "save through a file that is a link": (one("save loose"), outside),
        "save with .. after a folder": (one("save inner/../../outside.scene"), outside),
        "save with .. that stays inside": (one("save inner/../inside.scene"), outside),
        "later save": (one("later save ../outside.scene"), outside),
        "draw": (one("draw ../outside.png size=8x8"), outside),
        "draw with a full path": (one(f"draw {folder / 'out/full.png'} size=8x8"), outside),
        "raw": (one("raw ../outside show=depth size=8x8"), outside),
        "raw onto a link in its folder": (one("raw arrays show=depth size=8x8"), outside),
        "save to a start file of the shell": (one("save .zshrc"), dot),
        "save to a hidden scene": (one("save .hidden.scene"), dot),
        "save into a hidden folder": (one("save .git/hooks/pre-commit"), dot),
        "save into a hidden folder through a link": (one("save hooks/a.scene"), dot),
        "draw into a hidden folder": (one("draw .git/a.png size=8x8"), dot),
        "raw into a hidden folder": (one("raw .git/arrays show=depth size=8x8"), dot),
        "save to a Makefile": (one("save Makefile"), "ends in .scene"),
        "save to a program": (one("save index.js"), "ends in .scene"),
        "save to a Makefile through a link": (one("save named.scene"), "ends in .scene"),
        "draw to a Makefile": (one("draw Makefile size=8x8"), "ends in .png"),
        "draw to a program": (one("draw index.js size=8x8"), "ends in .png"),
        # None of these ways turns the line of a script into one that a person typed.
        "later later": (one("later later save .zshrc"), dot),
        "a script that a script makes": (one("script a probe on=ready do=" + quoted("save .zshrc")), dot),
        "a scene inside a scene": ("add a node\nadd a/m model file=inner/deep.scene\n", dot),
    }
    (scene / "inner/deep.scene").write_text(one("later save .zshrc"))
    before = there()
    for name, (text, says) in cases.items():
        x.write_text(text)
        out = run("tree", x)
        now = there()
        yield name, told(out.returncode != 0 and out.stderr.strip() or now != before and f"it wrote: {sorted(k for k in now if now[k] != before.get(k))}")
        with start(x) as e3d:
            why = " ".join(e.get("error", "") for e in e3d.opened.get("log", []))
            yield f"{name}, and the log says why", told(says not in why and e3d.opened)
    for name, on, line in (("a step that a person types", "frame", "step 1"), ("a remove that a person types", "exit", "remove a")):
        x.write_text(one("save .zshrc", on))
        with start(x) as e3d:
            got = e3d(line)
            yield f"{name} runs the line as the script's", told((dot not in json.dumps(got) or there() != before) and got)
    with start() as e3d:
        got = [e3d("add a node"), e3d("script a probe on=enter do=" + quoted(f"save {folder / 'out/asked.scene'}"))]
        yield "so does a script that a person types", told((outside not in json.dumps(got) or there() != before) and got)
        got = [e3d(f"save {quoted(str(folder / 'out' / name))}") for name in ("typed.scene", ".typed", "typed.js")]
        yield "a line that a person types writes where it says", told(sorted(p.name for p in (folder / "out").iterdir()) != [".typed", "typed.js", "typed.scene"] and got)
    (scene / "sub").mkdir()
    (scene / "inner/deep.scene").write_text(one("save own.scene"))
    x.write_text("".join(f"add {n} node\nscript {n} probe on=enter do={quoted(line)}\n" for n, line in zip("abc", ("save ./sub/kept.scene", "draw sub/kept.png size=8x8", "raw sub/arrays show=depth size=8x8"))) + "add m model file=inner/deep.scene\n")
    out = run("tree", x)
    got = sorted(str(p.relative_to(scene)) for name in ("sub", "inner") for p in (scene / name).rglob("*") if p.is_file())
    yield "inside its folder it writes", told(got != ["inner/deep.scene", "inner/own.scene", "sub/arrays/depth.npy", "sub/arrays/nodes.json", "sub/kept.png", "sub/kept.scene"] and f"{out.stderr.strip()} {got}")


def playing():
    """play, stop and once against `draw --play --time`, which the specification has checked."""
    folder = fresh("playing")
    for model, name in (("BoxAnimated", "0"), ("CesiumMan", "0"), ("AnimatedMorphCube", "Square"), ("InterpolationTest", "Step Scale")):
        file = next((MODELS / model).glob("glTF/*.gltf"))
        animation = next(a for a in json.loads(run("tree", file).stdout)["animations"] if name in (str(a["number"]), a["name"]))
        long = animation["seconds"]

        def at(time):
            out = run("draw", file, "-o", folder / "at.png", "--size", "96x64", "--eye", "4,3,6", "--look", "0,0.5,0", *(["--play", name, "--time", repr(time)] if time is not None else []))
            if out.returncode:
                raise RuntimeError(out.stderr)
            return (folder / "at.png").read_bytes()

        with start() as e3d:
            shown = lambda: picture(e3d, folder / "now.png", eye="4,3,6", look="0,0.5,0")
            e3d(f"add m model file={quoted(str(file))}")
            rest = e3d("tree")
            quarter = long / 4
            e3d(f"play m {quoted(name)}")
            cases = [("at once the pose at 0", shown() == at(0.0))]
            for k in range(1, 4):
                e3d(f"step {quarter!r}")
                cases.append((f"{k} quarters", shown() == at(quarter * k)))
            e3d(f"step {quarter!r}")
            cases.append(("at its end the first pose again", shown() == at(0.0)))
            e3d(f"step {long * 3 + quarter!r}")
            cases.append(("after three more rounds and a quarter", shown() == at(quarter)))
            e3d(f"play m {quoted(name)} once")
            cases.append(("a second play starts again", shown() == at(0.0)))
            e3d(f"step {long * 1.5!r}")
            cases.append(("once holds the last pose", shown() == at(long)))
            e3d("stop m")
            cases.append(("stop gives the pose without animation", shown() == at(None) and e3d("tree") == rest))
            e3d("step 1")
            cases.append(("and it stays", e3d("tree") == rest))
            for what, good in cases:
                yield f"{model}: {what}", None if good else "another picture"


def meanings():
    """The keys against the same thing in a glTF file, whose light and cameras are checked against Cycles and Blender."""
    folder = fresh("meanings")
    turn = lambda x, y, z: (lambda a, b, c: [float(v) for v in (np.sin(a) * np.cos(b) * np.cos(c) + np.cos(a) * np.sin(b) * np.sin(c), np.cos(a) * np.sin(b) * np.cos(c) - np.sin(a) * np.cos(b) * np.sin(c), np.cos(a) * np.cos(b) * np.sin(c) - np.sin(a) * np.sin(b) * np.cos(c), np.cos(a) * np.cos(b) * np.cos(c) + np.sin(a) * np.sin(b) * np.sin(c))])(*np.radians([x, y, z]) / 2)
    for name, line, light in (
        ("sun", "sun turn=-60,20,10 power=2 color=1,0.5,0.25", {"type": "directional", "intensity": 2, "color": [1, 0.5, 0.25]}),
        ("lamp", "lamp pos=0.5,1,1 power=9 range=4", {"type": "point", "intensity": 9, "range": 4}),
        ("spot", "spot pos=0,0.5,3 power=30 inner=5 outer=12.5", {"type": "spot", "intensity": 30, "spot": {"innerConeAngle": np.radians(5), "outerConeAngle": np.radians(12.5)}}),
        ("plain spot", "spot pos=0,0,2", {"type": "spot", "spot": {}}),
    ):
        at = {"sun": {"rotation": turn(-60, 20, 10)}, "lamp": {"translation": [0.5, 1, 1]}, "spot": {"translation": [0, 0.5, 3]}, "plain spot": {"translation": [0, 0, 2]}}[name]
        made = Made([{"mesh": 0}, at | {"extensions": {"KHR_lights_punctual": {"light": 0}}}, {"camera": 0, "translation": [0, 0, 4]}], extensionsUsed=["KHR_lights_punctual"], extensions={"KHR_lights_punctual": {"lights": [light]}}, cameras=[{"type": "perspective", "perspective": {"yfov": float(np.radians(40)), "znear": 0.01}}])
        made.mesh([[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0]], [[0, 1, 2], [0, 2, 3]])
        run("draw", made.save(name, folder), "-o", folder / "file.png", "--size", "96x64")
        plain = Made([{"mesh": 0}])
        plain.mesh([[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0]], [[0, 1, 2], [0, 2, 3]])
        (folder / f"{name}.scene").write_text(f"add m model file={quoted(plain.save('plain', folder).name)}\nadd light {line}\nadd eye camera pos=0,0,4 fov=40\n")
        out = run("draw", folder / f"{name}.scene", "-o", folder / "ours.png", "--size", "96x64")
        a, b = (np.asarray(Image.open(folder / f"{k}.png").convert("RGB")).astype(int) for k in ("file", "ours"))
        yield name, out.stderr.strip() or told(np.abs(a - b).max() > 1 and f"{np.abs(a - b).max()} of 255 apart")
    with start() as e3d:
        e3d("add up node pos=1,2,3 turn=0,90,0")
        for line, forward, up in (("pos=0,0,5 look=0,0,0", [0, 0, -1], [0, 1, 0]), ("pos=1,1,1 look=4,1,-3", [0.6, 0, -0.8], [0, 1, 0]), ("look=0,-3,0", [0, -1, 0], [0, 0, -1]), ("look=0,3,0", [0, 1, 0], [0, 0, 1])):
            e3d(f"add up/eye camera {line}")
            m = np.reshape(e3d("tree")["nodes"][1]["local"], (4, 4)).T
            off = max(np.abs(-m[:3, 2] - forward).max(), np.abs(m[:3, 1] - up).max() if line != "look=0,3,0" else np.abs(np.abs(m[:3, 1]) - np.abs(up)).max())
            yield f"camera {line}", told(off > 1e-6 and f"{m.tolist()}")
            e3d("remove up/eye")


def checks():
    yield "a scene of three models, changed by hand", "own", real()
    yield "changes inside each callback", "program", like_godot(table())
    yield "random trees and changes", "program", like_godot(grown())
    yield "keys on a skewed or mirrored node", "program", like_godot(skewed())
    yield "saved, opened, the same tree and picture", "own", saved()
    yield "a line that fails changes nothing", "own", refused()
    yield "a scene that fails inside another leaves nothing", "own", outside()
    yield "a long row of later", "own", row()
    yield "the rules of COMMANDS.md, line by line", "own", rules()
    yield "files beside their scene", "own", folders()
    yield "a scene that is saved elsewhere", "own", moved()
    yield "what a script may write", "own", held()
    yield "play, stop and once against --play --time", "own", playing()
    yield "keys against the same in a glTF file", "own", meanings()
