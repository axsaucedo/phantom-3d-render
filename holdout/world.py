"""A small model of the live tree, to know what a session has to answer. The rules are those of COMMANDS.md, which are Godot's.

ask(line) runs one line as it is typed. After it, ok, calls and dos say what the answer must hold, begun and ended the whole log
with the entry of a line that a script runs where the line begins, or where it is over. unsure is set when the contract
leaves the answer open; the made-up sessions then take another line.
"""
import copy, itertools
from pathlib import Path
import numpy as np

KEYS = {"node": (), "model": ("file",), "sun": ("color", "power"), "lamp": ("color", "power", "range"), "spot": ("color", "power", "range", "inner", "outer"), "camera": ("fov", "look")}
FILES = {}  # path of a glTF file: (its nodes as scenes.py has them, {clip: (seconds, node, pose(t))})


class No(Exception):
    pass


def words(line):
    out, now, inside, some = [], "", False, False
    for ch in line + " ":
        if ch == '"':
            inside, some = not inside, True
        elif ch.isspace() and not inside:
            if now or some:
                out.append(now)
            now, some = "", False
        else:
            now += ch
    if inside:
        raise No("a quote is open")
    return out


def about(axis, degrees):
    a, (i, j) = np.radians(degrees), [(1, 2), (2, 0), (0, 1)][axis]; m = np.eye(3)
    m[i, i] = m[j, j] = np.cos(a); m[j, i] = np.sin(a); m[i, j] = -np.sin(a)
    return m


def three(text, one=False):
    try:
        v = [float(p) for p in text.split(",")]
    except ValueError:
        raise No(f"{text} is no number")
    if one and len(v) == 1:
        v = v * 3
    if len(v) != 3 or not np.isfinite(v).all():
        raise No(f"{text} is not three numbers")
    return np.array(v)


class Node:
    def __init__(n, name, kind="node", own=None):
        n.name, n.kind, n.own, n.up, n.kids = name, kind, own, None, []
        n.kinds = [] if kind == "node" else [kind]; n.pos, n.rot, n.size = np.zeros(3), np.eye(3), np.ones(3); n.keys = {}
        n.scripts = []; n.inside = n.readied = n.leaving = False; n.lock = n.maybe = n.moves = 0; n.playing = None; n.rest = None; n.file = None

    def local(n):
        m = np.eye(4); m[:3, :3] = n.rot * n.size; m[:3, 3] = n.pos
        return m

    def place(n, m):
        n.pos = m[:3, 3].copy(); n.size = np.linalg.norm(m[:3, :3], axis=0); n.rot = m[:3, :3] / n.size
        return np.allclose(n.rot.T @ n.rot, np.eye(3), atol=1e-6)

    def whole(n):
        return n.local() if n.up is None else n.up.whole() @ n.local()

    def path(n):
        return n.name if n.up is None or n.up.up is None else n.up.path() + "/" + n.name

    def all(n):
        yield n
        for c in n.kids:
            yield from c.all()

    def child(n, name):
        return next((c for c in n.kids if c.name == name), None)

    def put(n, c):
        c.up = n; n.kids.append(c)


class World:
    def __init__(w):
        w.top = Node(""); w.top.inside = w.top.readied = True
        w.time = 0.0; w.unsure = False; w.now = []; w.queue = []; w.calls, w.dos, w.begun, w.ended, w.ok = [], [], [], [], True

    def find(w, path):
        n = w.top
        for name in path.split("/"):
            n = n.child(name)
            if n is None:
                raise No(f"no node {path}")
        return n

    def paths(w):
        return [n.path() for n in w.top.all()][1:]

    def rows(w):
        return [(n.path(), n.kinds, n.local(), n.whole()) for n in w.top.all()][1:]

    def shapes(w):
        return [(n.path(), n.own, n.local(), n.whole()) for n in w.top.all() if n.own and n.own["shape"]]

    # ---- what is typed ----

    def ask(w, line, folder=Path(".")):
        w.calls, w.dos, w.begun, w.ended, w.queue = [], [], [], [], []
        try:
            w.do(line, folder); w.ok = True
        except No as why:
            w.ok = False; w.why = str(why)
        while w.queue:
            late = w.queue.pop(0)
            try:
                w.do(late, folder)
            except No:
                pass
        return w.ok

    def open(w, file):
        w.top.inside = w.top.readied = False
        try:
            up = w.top
            if Path(file).suffix in (".gltf", ".glb"):  # as the one line that adds it as a model
                up = Node(Path(file).stem, "model"); w.top.put(up)
            w.read(up, Path(file), ()); w.ok = True; w.enter(w.top); w.ready(w.top)
        except No as why:
            w.top.kids = []; w.top.inside = w.top.readied = True; w.ok = False; w.why = str(why)
        while w.queue:
            try:
                w.do(w.queue.pop(0), Path(file).parent)
            except No:
                pass
        return w.ok

    def do(w, line, folder):
        parts = words(line)
        if not parts:
            raise No("nothing to do")
        what, *rest = parts
        if what == "later":
            late = line.strip()[len("later"):].strip()
            if not late:
                raise No("later what")
            if w.now:
                w.queue.append(late)
            else:
                w.do(late, folder)
            return
        does = {"add": w.add, "script": w.script, "play": w.play, "stop": w.stop, "set": w.set, "move": w.move, "remove": w.remove, "step": w.step, "save": w.save}.get(what)
        if does is None:
            raise No(f"what is {what}")
        try:
            does(folder, *rest)
        except TypeError:
            raise No(f"{what} takes other words")

    def options(w, given, allowed):
        out = {}
        for g in given:
            k, sep, v = g.partition("=")
            if not sep or k not in allowed or k in out:
                raise No(f"what is {g}")
            out[k] = v
        return out

    def keys(w, n, kind, given):
        o = w.options(given, ("pos", "turn", "scale") + KEYS.get(kind, ())); new = {}
        if "turn" in o and "look" in o:
            raise No("turn or look")
        for k, v in o.items():
            if k in ("pos", "turn", "color", "look"):
                new[k] = three(v)
            elif k == "scale":
                new[k] = three(v, True)
            elif k != "file":
                new[k] = three(v + ",0,0")[0]
            else:
                new[k] = v

        def put():
            n.keys.update(new)
            if "pos" in new:
                n.pos = new["pos"]
            if "turn" in new:
                x, y, z = new["turn"]; n.rot = about(1, y) @ about(0, x) @ about(2, z)
            if "scale" in new:
                n.size = new["scale"]
            if "look" in new:
                f = new["look"] - n.pos; f = f / np.linalg.norm(f); r = np.cross(f, [0, 0, -1] if abs(f[1]) > 1 - 1e-9 else [0, 1, 0]); r /= np.linalg.norm(r)
                n.rot = np.stack([r, np.cross(r, f), -f], 1)
        return new, put

    def add(w, folder, path, kind, *given):
        above, _, name = path.rpartition("/"); up = w.find(above) if above else w.top
        if kind not in KEYS or not name:
            raise No(f"what is {kind}")
        if up.child(name):
            raise No(f"{path} is there")
        n = Node(name, kind); new, put = w.keys(n, kind, given); put()
        if kind == "model":
            if "file" not in new:
                raise No("which file")
            n.file = (folder / new["file"]).resolve(); w.read(n, n.file, ())
        w.free(up, True); w.join(up, n)

    def read(w, n, file, above):
        """The nodes of a file, below n."""
        file = file.resolve()
        if file in above:
            raise No(f"{file} is inside itself")
        if not file.is_file():
            raise No(f"no file {file}")
        if file.suffix in (".gltf", ".glb"):
            n.file = file
            return w.model(n, file)
        inner = World(); inner.top.inside = inner.top.readied = False; inner.model = w.model
        for line in file.read_text().splitlines():
            if line.strip() and not line.startswith("#"):
                if words(line)[0] not in ("add", "script", "play"):
                    raise No(f"{line} in a scene file")
                inner.read = lambda m, f, _: World.read(inner, m, f, (*above, file))
                inner.do(line, file.parent)
        for c in inner.top.kids:
            n.put(c)

    def model(w, n, file):
        def put(up, own):
            from scenes import local
            c = Node(own["name"], "node", own); c.place(local(own)); up.put(c); c.kinds = ["mesh"] if own["shape"] else []
            for k in own["children"]:
                put(c, k)
        for own in FILES[file][0]:
            put(n, own)

    def script(w, folder, path, name, *given):
        n = w.find(path); o = w.options(given, {"spin": ("speed",), "probe": ("on", "do")}.get(name, ()))
        if name == "spin":
            o["speed"] = three(o.get("speed", "90") + ",0,0")[0]
        elif name != "probe" or o.get("on", "exit") not in ("enter", "ready", "frame", "exit") or ("on" in o) != ("do" in o):
            raise No(f"what is {name}")
        s = dict(name=name, first=True, used=False, **o); n.scripts.append(s)
        if n.inside:
            up = n.up; up.maybe += 1; w.call(n, "enter", [s])
            if n.inside:
                w.call(n, "ready", [s])
            up.maybe -= 1

    def play(w, folder, path, name, *once):
        n = w.find(path)
        if once not in ((), ("once",)) or n.file not in FILES or name not in FILES[n.file][1]:
            raise No(f"no animation {name}")
        w.still(n); seconds, below, pose = FILES[n.file][1][name]; n.playing = [name, bool(once), 0.0]; m = w.find(path + "/" + below); n.rest = (m, m.local())

    def still(w, n):
        if n.rest:
            n.rest[0].place(n.rest[1])
        n.playing = n.rest = None

    def stop(w, folder, path):
        n = w.find(path)
        if n.kind != "model":
            raise No(f"{path} is no model")
        w.still(n)

    def set(w, folder, path, *given):
        n = w.find(path)
        if not given:
            raise No("set what")
        w.keys(n, n.kind, given)[1]()

    def step(w, folder, seconds):
        dt = three(seconds + ",0,0")[0]
        if dt < 0:
            raise No("back in time")
        w.time += dt
        for n in list(w.top.all()):
            if n.playing:
                name, once, t = n.playing; seconds, _, pose = FILES[n.file][1][name]; t += dt; n.playing[2] = t
                n.rest[0].place(n.rest[1] @ pose(min(t, seconds) if once else t % seconds))
        for n, s, moves in [(n, s, n.moves) for n in w.top.all() for s in n.scripts]:
            if n.inside and n.moves == moves:
                if s["name"] == "spin":
                    n.rot = n.rot @ about(1, s["speed"] * dt)
                w.call(n, "frame", [s])

    def save(w, folder, file):
        if not (folder / file).parent.is_dir():
            raise No(f"no folder for {file}")

    # ---- changes ----

    def free(w, n, joins=False):
        """May the children of n change now?"""
        if n.lock:
            raise No(f"{n.path()} is busy")
        w.unsure |= n.maybe > 0
        if joins and n.leaving:
            w.unsure |= not w.now or w.now[-1] is not n
            raise No(f"{n.path()} is leaving")

    def join(w, up, n):
        up.put(n)
        if up.inside:
            up.maybe += 1; w.enter(n)
            if up.readied:
                w.ready(n)
            up.maybe -= 1

    def leave(w, n):
        up = n.up; branch = list(n.all())
        if n.inside:
            for c in branch:
                c.leaving = True
            up.lock += 1; w.exit(n); up.lock -= 1
            for c in branch:
                c.leaving = False
        up.kids.remove(n); n.up = None

    def remove(w, folder, path):
        n = w.find(path); w.free(n.up); w.leave(n)

    def move(w, folder, path, to, *keep):
        n, up = w.find(path), w.find(to)
        if keep not in ((), ("keep",)):
            raise No(f"what is {keep}")
        if up in n.all():
            raise No(f"{to} is inside {path}")
        if up is n.up:
            w.unsure = True
            return
        if up.child(n.name):
            raise No(f"{to}/{n.name} is there")
        w.free(n.up); w.free(up, True); stays = np.linalg.inv(up.whole()) @ n.whole()
        w.leave(n)
        if up not in w.top.all() or up in n.all() or up.child(n.name):
            w.unsure = True
            return
        if keep:
            w.unsure |= not n.place(stays)
        w.join(up, n)

    # ---- callbacks ----

    def call(w, n, what, scripts=None):
        for s in list(n.scripts if scripts is None else scripts):
            if s["name"] != "probe" or what == "ready" and not s["first"]:
                continue
            if what == "ready":
                s["first"] = False
            path = n.path(); w.calls.append((what, path)); w.begun.append((what, path)); w.ended.append((what, path))
            if s.get("on") == what and not s["used"]:
                s["used"] = True; w.now.append(n); place = len(w.begun); w.begun.append(None)
                try:
                    w.do(s["do"], Path(".")); ok = True
                except No:
                    ok = False
                w.now.pop(); w.dos.append((path, s["do"], ok)); w.begun[place] = w.dos[-1]; w.ended.append(w.dos[-1])

    def enter(w, n):
        n.inside = True; w.call(n, "enter"); n.lock += 1
        for c in n.kids:
            if not c.inside:
                w.enter(c)
        n.lock -= 1

    def ready(w, n):
        n.readied = True; n.lock += 1
        for c in n.kids:
            w.ready(c)
        n.lock -= 1; w.call(n, "ready")

    def exit(w, n):
        n.lock += 1
        for c in reversed(n.kids):
            if c.inside:
                w.exit(c)
        n.lock -= 1; w.call(n, "exit"); n.inside = n.readied = False; n.moves += 1


def wander(rng, w, count, change=True):
    """count lines that a person might type, some of them wrong. Every line is tried on a copy first, and taken if its answer is certain."""
    names = "abcdefgh"

    def pick(inner=False):
        paths = w.paths(); some = lambda: rng.choice(paths); v = lambda a, b: ",".join(f"{rng.uniform(a, b):.2f}" for _ in range(3))
        if not paths:
            return "add a node"
        what = rng.choices(["add", "move", "remove", "set", "probe", "plain", "spin", "step", "later", "wrong"], [8, 5, 2, 0 if inner else 3, 0 if inner or not change else 8, 0 if inner else 3, 0 if inner else 1, 0 if inner else 5, 2, 1 if inner else 3])[0]
        if what == "add":
            return f"add {some()}/{rng.choice(names)} node pos={v(-3, 3)}" + rng.choice(["", f" turn={v(-180, 180)}", f" scale={rng.uniform(0.5, 2):.2f}"])
        if what == "move":
            return f"move {some()} {some()}{rng.choice(['', ' keep'])}"
        if what == "remove":
            return f"remove {rng.choice(paths[1:] or paths)}"
        if what == "set":
            return f"set {some()} " + rng.choice([f"pos={v(-3, 3)}", f"turn={v(-180, 180)}", f"scale={rng.uniform(0.5, 2):.2f}", f"pos={v(-3, 3)} turn={v(-180, 180)}"])
        if what == "probe":
            return f'script {some()} probe on={rng.choice(["enter", "ready", "frame", "frame", "exit", "exit"])} do="{pick(True)}"'
        if what == "plain":
            return f"script {some()} probe"
        if what == "spin":
            return f"script {some()} spin speed={rng.choice([30, 90, -45])}"
        if what == "step":
            return f"step {rng.choice(['0.1', '0.25', '0.5'])}"
        if what == "later":
            return "later " + pick(True)
        return rng.choice([f"remove {some()}/nobody", f"move {some()} nowhere", f"add nowhere/{rng.choice(names)} node", f"add {some()} node", f"add {some()}/x thing", f"set {some()} pos=1,2", f"set {some()} size=3", f"move {paths[0]} {some()}", "remove", "hello", f"script {some()} dance"])
    for _ in range(count):
        for _ in itertools.count():
            line = pick(); trial = copy.deepcopy(w); trial.ask(line)
            if not trial.unsure and len(trial.paths()) > 1:
                break
        yield line
