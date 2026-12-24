"""Intent 7: animations, bones and changing shapes, at any moment. Every pose is worked out by hand and then given to scenes.truth.

The keys are picked so that the answer needs no blending formula: turns about one axis (the angle grows evenly), cubic curves
through keys of a cubic polynomial (the curve is that polynomial), bones and shapes that amount to one matrix.
"""
import json
import numpy as np
from lab import File, raw, test
import lab
from scenes import camera, local, look, mesh, node, quat, truth, walk, write

SPIN = (0.3, 1, 0.2)
TIMES = [0.25, 0.5, 1.125, 2.0]
MOMENTS = [-1, 0, 0.1, 0.25, 0.4, 0.5, 0.9, 1.125, 1.9, 2, 2.4, 3, 50]


def between(t, times, values):
    return np.array([np.interp(t, times, c) for c in np.array(values, float).T]) if np.ndim(values[0]) else float(np.interp(t, times, values))


def held(t, times, values):
    return values[max(int(np.searchsorted(times, t, side="right")) - 1, 0)]


def poly(rows):
    """A cubic for each number: the value and its slope."""
    c = np.array(rows, float); return (lambda t: c @ [1, t, t * t, t ** 3]), (lambda t: c @ [0, 1, 2 * t, 3 * t * t])


def within(t, times=TIMES):
    return min(max(t, times[0]), times[-1])


def cubic(f, times, value, slope, kind):
    """Three values for each key: the slope coming in, the value, the slope going out."""
    return f.accessor(np.concatenate([[slope(t), value(t), slope(t)] for t in times]).reshape(3 * len(times), -1) if kind != "SCALAR" else np.concatenate([[slope(t), value(t), slope(t)] for t in times]).ravel(), kind)


def clip(f, name, *channels):
    """channels: (node by name, what, times, output accessor, how)."""
    names = {n.get("name"): i for i, n in enumerate(f.j["nodes"])}; a = {"samplers": [], "channels": []}
    if name is not None:
        a["name"] = name
    for who, what, times, out, how in channels:
        t = f.accessor(np.array(times, float), "SCALAR"); f.j["accessors"][t].update(min=[float(np.float32(min(times)))], max=[float(np.float32(max(times)))])
        a["samplers"].append({"input": t, "output": out, **({"interpolation": how} if how else {})}); a["channels"].append({"sampler": len(a["samplers"]) - 1, "target": {"node": names[who], "path": what}})
    f.add("animations", a)


def looks(s, name, shapes, rays, options, size, show="node,depth,position,normal"):
    """The whole picture against the shapes in their pose."""
    p = raw(7, s, show, options, size, name); k = lab.run
    def check():
        want = truth(shapes, rays)
        if not (want["who"] >= 0).any():
            raise AssertionError("the check looks at nothing")
        return k.compare(want, shapes, k.load(p.folder, show.split(","), *size))
    test(7, "spec", f"{s.base}: {name}", check)


def intent7():
    k = lab.run; size = (80, 60); from_front = ((0.5, 1, 7), (0, 0, 0), 50)
    view = lambda eye, at, fov: (f"eye={','.join(map(str, eye))} look={','.join(map(str, at))} fov={fov}", camera("perspective", look(eye, at), size, fov))
    text, rays = view(*from_front)

    # Parts inside parts, each with its own keys, uneven in time, and all three ways between them.
    angles = [0, 100, 250, 190]; path, speed = poly([[0.2, 1, -0.6, 0.1], [-0.5, 0.4, 0.9, -0.5], [0, 0.3, 0, 0]])
    # Keys have to be unit, so this is the one cubic through four unit turns. Between the keys it is not unit, and has to be made so.
    q, dq = poly(np.linalg.solve(np.vander(TIMES, 4, increasing=True), [quat(*a) for a in (((1, 0, 0), 10), ((1, 1, 0), 60), ((0, 1, 0.5), 110), ((0, 1, 1), 40))]).T)
    sizes = [[1, 1, 1], [0.4, 1.5, 1], [1.2, 0.6, 0.6]]; steps = [[2, 1, 0], [2, -1, 0], [2.4, 0, -1], [1.6, 0.3, 0.5]]
    def pose(t=None, t2=None, t3=None):
        """The scene at rest, or t seconds into one of the three animations."""
        arm = node("arm", node("hand", node("finger", t=(0, 0.8, 0), s=(0.15, 0.5, 0.15), shape="box"), t=(0.9, 0.2, 0), s=0.35, shape="box"), t=(-1.6, 0, 0), r=quat((1, 0, 0), 30), shape="box", s=(0.7, 0.3, 0.5))
        blade = node("blade", t=(2, 0, 1), s=(0.6, 0.6, 0.6), shape="box", r=quat((0, 1, 0), 20)); cube = node("cube", t=(0, -1.5, 0), s=(0.8, 0.4, 0.3), shape="box"); eye = node("eye", t=(0, 0, 9), camera={"type": "perspective", "perspective": {"yfov": 0.8, "znear": 0.01}})
        if t is not None:
            arm["r"] = quat(SPIN, between(t, TIMES, angles)); arm["children"][0]["t"] = path(within(t)).tolist(); cube["r"] = (q(within(t)) / np.linalg.norm(q(within(t)))).tolist()
            blade["t"] = held(t, TIMES, steps); blade["s"] = between(t, [0, 0.5, 3], sizes).tolist()
        if t2 is not None:
            eye["t"] = between(t2, [0, 1], [[0, 0, 9], [3, 0, 9]]).tolist(); eye["r"] = quat((0, 1, 0), between(t2, [0, 1], [0, 30]))
        if t3 is not None:
            cube["t"] = [0, -1, 0.5]
        return [arm, blade, cube, eye]
    def keys(f):
        turns = np.array([quat(SPIN, a) for a in angles]); turns[1] *= -1  # the same turn with the other sign: the short way round has to be taken
        clip(f, "swing", ("arm", "rotation", TIMES, f.accessor(turns, "VEC4"), "LINEAR"), ("hand", "translation", TIMES, cubic(f, TIMES, path, speed, "VEC3"), "CUBICSPLINE"), ("cube", "rotation", TIMES, cubic(f, TIMES, q, dq, "VEC4"), "CUBICSPLINE"),
             ("blade", "translation", TIMES, f.accessor(np.array(steps, float), "VEC3"), "STEP"), ("blade", "scale", [0, 0.5, 3], f.accessor(np.array(sizes, float), "VEC3"), None))
        whole = np.round(np.array([quat((0, 1, 0), 0), quat((0, 1, 0), 30)]) * 32767); turn = f.accessor(whole.astype("<i2").view("<u2"), "VEC4", 5123); f.j["accessors"][turn].update(componentType=5122, normalized=True)
        clip(f, "look aside", ("eye", "translation", [0, 1], f.accessor([[0, 0, 9], [3, 0, 9]], "VEC3"), "LINEAR"), ("eye", "rotation", [0, 1], turn, "LINEAR"))
        clip(f, "one key", ("cube", "translation", [0.75], f.accessor([[0, -1, 0.5]], "VEC3"), "LINEAR"))
    roots = pose(); s = k.Session(write(k.TMP / "parts.glb", roots, "glb", also=keys), roots); shapes = lambda r: [n for n in walk(r, "parts") if n[1]["shape"]]
    s.ask("tree", 7, "own", "the list of animations", lambda a: None if [(x["path"], x["name"], x["number"]) for x in a["animations"]] == [("parts", "swing", 0), ("parts", "look aside", 1), ("parts", "one key", 2)] and np.allclose([x["seconds"] for x in a["animations"]], [3, 1, 0.75]) else str(a["animations"]))
    looks(s, "at rest when nothing plays", shapes(pose()), rays, text, size)
    for t in MOMENTS:
        looks(s, f"swing at {t}", shapes(pose(t)), rays, f"{text} play=swing time={t}", size)
    looks(s, "by number", shapes(pose(0.9)), rays, f"{text} play=0 time=0.9", size)
    for t in (0, 0.5, 1, 4):
        r = pose(t2=t); m = next(g for _, n, _, g in walk(r, "") if n["name"] == "eye"); looks(s, f"the camera of the file moves, at {t}", shapes(r), camera("perspective", m, size, np.degrees(0.8)), f'play="look aside" time={t}', size)
    for t in (0, 0.75, 2):
        looks(s, f"a single key, at {t}", shapes(pose(t3=t)), rays, f'{text} play="one key" time={t}', size)
    s.ask("at 0 0 play=nobody time=1", 7, "own", "a name that is not there is an error", lambda a: None if list(a) == ["error"] else str(a)); s.ask("at 0 0 play=7 time=1", 7, "own", "a number that is not there is an error", lambda a: None if list(a) == ["error"] else str(a))
    looks(s, "asking for a pose does not leave it there", shapes(pose()), rays, text, size); s.ask("tree", 7, "own", "tree is at rest", k.same_tree(s.nodes))

    # Shapes that change: one moves the card to the side, one makes it larger. Weights from the mesh, the node and the animation.
    f = File(); v, n, tri = mesh("quad", "out"); slide = np.tile([1.0, 0, 0], (4, 1)); paint = f.paint(doubleSided=True); lean = np.tile([0.5, 0, 0], (4, 1))
    form = lambda weights: f.form(paint, v * 0.5, tri, targets=[{"POSITION": slide}, {"POSITION": v * 0.5, "NORMAL": lean}], weights=weights, NORMAL=(n, "VEC3"))
    f.put("plain", translation=[0, 2, 0], mesh=form([0.5, 0.2])); f.put("own", translation=[0, 0, 0], mesh=form([0.5, 0.2]), weights=[-1, 0]); f.put("moving", translation=[0, -2, 0], mesh=form(None))
    grow, rate = poly([[0.3, 1, -1, 0.3], [0, 0.5, 0.2, -0.1]]); line = [[0, 0], [1, 0.5], [-0.5, 1], [0.2, 0.1]]; jump = [[1, 0], [0, 1], [-1, 0.5], [0.5, 0.5]]
    clip(f, "even", ("moving", "weights", TIMES, f.accessor(np.ravel(line), "SCALAR"), "LINEAR")); clip(f, "jump", ("moving", "weights", TIMES, f.accessor(np.ravel(jump), "SCALAR"), "STEP")); clip(f, "curve", ("moving", "weights", TIMES, cubic(f, TIMES, grow, rate, "SCALAR"), "CUBICSPLINE"), ("own", "weights", [0, 2], f.accessor([0, 0, 1, 0], "SCALAR"), "LINEAR"))
    s = f.finish("shapes")
    def shaped(name, y, w):
        g = np.diag([0.5 * (1 + w[1]), 0.5 * (1 + w[1]), 1, 1.0]); g[:3, 3] = [w[0], y, 0]; return (f"shapes/{name}", node(name, shape="quad", side="both", normal=(0.5 * w[1] * (1 + w[1]) * 0.5, 0, 1)), None, g)  # the direction goes through the inverse of g, so it is given scaled
    def shapes_at(moving, own=(-1, 0)):
        return [shaped("plain", 2, (0.5, 0.2)), shaped("own", 0, own), shaped("moving", -2, moving)]
    straight, ray2 = view((0.5, 0.3, 8), (0, 0, 0), 50)
    looks(s, "at rest", shapes_at((0, 0)), ray2, straight, size)
    for t in (0, 0.3, 0.5, 1, 1.125, 1.7, 2, 9):
        looks(s, f"even at {t}", shapes_at(between(t, TIMES, line)), ray2, f"{straight} play=even time={t}", size); looks(s, f"jump at {t}", shapes_at(held(t, TIMES, jump)), ray2, f"{straight} play=jump time={t}", size); looks(s, f"curve at {t}", shapes_at(grow(within(t)), (between(t, [0, 2], [0, 1]), 0)), ray2, f"{straight} play=curve time={t}", size)

    # Bones. The post hangs on two of them, its foot on the first and its head on the second, so moving the second leans it over.
    f = File(); v, n, tri = mesh("box", "out"); paint = f.paint(); head = v[:, 1] > 0
    pins = lambda w: dict(JOINTS_0=(np.tile([0, 1, 0, 0], (len(w), 1)), "VEC4", 5121), WEIGHTS_0=(np.c_[1 - w, w, 0 * w, 0 * w], "VEC4"))
    away = f.put("away", translation=[7, 8, 9], rotation=quat((0, 0, 1), 50)); rig = f.put("rig", translation=[-1, 0, 0]); foot = f.put("foot", rig, translation=[0, -1, 0]); top = f.put("top", foot, translation=[0, 2, 0], rotation=quat((0, 1, 0), 90))
    rest = [np.eye(4), np.eye(4)]; rest[0][:3, 3] = [0, -1, 0]; rest[1] = rest[0] @ local(node("", t=(0, 2, 0), r=quat((0, 1, 0), 90))); binds = f.accessor(np.stack([np.linalg.inv(m).T.ravel() for m in rest]), "MAT4")
    skin = f.add("skins", {"joints": [foot, top], "inverseBindMatrices": binds}); f.put("post", away, scale=[3, 3, 3], skin=skin, mesh=f.form(paint, v, tri, NORMAL=(n, "VEC3"), **pins(head.astype(float))))
    pair = f.put("pair"); left = f.put("left", pair, translation=[2, 0, 0]); right = f.put("right", pair, translation=[2, 0, 0]); loose = f.add("skins", {"joints": [left, right]}); bv, bn, bt = mesh("ball", "out"); f.put("bubble", away, skin=loose, mesh=f.form(paint, bv, bt, NORMAL=(bn, "VEC3"), **pins(np.full(len(bv), 0.5)))); f.put("solid", skin=loose, mesh=f.form(paint, bv * 0.5 + [0, 2, 0], bt, NORMAL=(bn, "VEC3"), **pins(np.zeros(len(bv)))))
    heads = [[0, 2, 0], [1, 2.5, 0], [-1, 1.5, 0.5], [0, 2, 1]]; bows = [0, 40, -30, 60]
    clip(f, "bend", ("top", "translation", TIMES, f.accessor(np.array(heads, float), "VEC3"), "LINEAR"), ("foot", "rotation", TIMES, f.accessor(np.array([quat((0, 0, 1), a) for a in bows]), "VEC4"), "LINEAR"), ("left", "rotation", TIMES, f.accessor(np.array([quat((0, 0, 1), a) for a in bows]), "VEC4"), "LINEAR"), ("left", "translation", TIMES, f.accessor(np.array([[2, 0, 0], [2, 1, 0], [2, 0, 0], [1, 0, 0]], float), "VEC3"), "STEP"), ("right", "scale", [0, 2], f.accessor([[1, 1, 1], [2.0, 1, 1]], "VEC3"), "LINEAR"))
    s = f.finish("bones"); wide, ray3 = view((1, 0.6, 9), (0.5, 0, 0), 50)
    def boned(t):
        shift = np.zeros(3) if t is None else between(t, TIMES, heads) - [0, 2, 0]; bow = 0 if t is None else between(t, TIMES, bows)
        lean = np.eye(4); lean[:3, 1] += shift / 2; lean[:3, 3] = shift / 2 + [0, 1, 0]  # the foot stays, the head moves by shift, seen from the foot
        g = local(node("", t=(-1, 0, 0))) @ local(node("", t=(0, -1, 0), r=quat((0, 0, 1), bow))) @ lean
        a = local(node("", t=(2, 0, 0) if t is None else held(t, TIMES, [[2, 0, 0], [2, 1, 0], [2, 0, 0], [1, 0, 0]]), r=quat((0, 0, 1), bow))); b = local(node("", t=(2, 0, 0), s=(1 if t is None else between(t, [0, 2], [1, 2]), 1, 1)))
        small = local(node("", t=(0, 2, 0), s=0.5)); return [("bones/away/post", node("post", shape="box"), None, g), ("bones/away/bubble", node("bubble", shape="ball"), None, (a + b) / 2), ("bones/solid", node("solid", shape="ball"), None, a @ small)]
    for t in (None, 0, 0.4, 0.5, 0.8, 1.125, 1.5, 2, 7):
        looks(s, "at rest" if t is None else f"bend at {t}", boned(t), ray3, wide + ("" if t is None else f" play=bend time={t}"), size, "node,depth,position,face")
    looks(s, "directions of a ball on one bone", boned(0.8)[2:], camera("perspective", look((2, 3, 3), boned(0.8)[2][3][:3, 3]), size, 15), "eye=2,3,3 look=" + ",".join(f"{x:.9g}" for x in boned(0.8)[2][3][:3, 3]) + " fov=15 play=bend time=0.8", size)

    # Real models, by hand: the short form, by name and by number, the end and long after it.
    models = k.ASSETS / "samples" / "Models"; out = k.TMP / "out"
    def shell(model, *more):
        return k.cli("raw", f"{model}.glb", "-o", out / "real7", "--show", "depth", "--size", "60x40", *more, folder=models / model / "glTF-Binary")
    def deep(model, *more):
        p = shell(model, *more)
        if p.returncode:
            raise ValueError(p.stderr[:200])
        return np.load(out / "real7" / "depth.npy")
    def real(model, name, end, middle):
        by_name, by_number, first, rest_ = deep(model, "--play", name, "--time", middle), deep(model, "--play", "0", "--time", middle), deep(model, "--play", "0", "--time", 0), deep(model, "--play", "0", "--time", -3)
        last, later = deep(model, "--play", "0", "--time", end), deep(model, "--play=0", f"--time={end + 40}")
        return None if np.array_equal(by_name, by_number) and np.array_equal(first, rest_) and np.array_equal(last, later) and not np.array_equal(by_name, first) else "name, number, start or end do not fit"
    def listed(model):
        p = k.cli("tree", f"{model}.glb", folder=models / model / "glTF-Binary"); a = json.loads(p.stdout)["animations"]; return a[0]["name"], a[0]["seconds"]
    if 7 in k.WANTED:
        k.record(7, "own", "Fox in the short form", k.attempt(lambda: real("Fox", *listed("Fox"), 0.4)))
        def drawn():
            p = k.cli("draw", "BoxAnimated.glb", "-o", out / "boxanimated.png", "--play", "0", "--time", "1", folder=models / "BoxAnimated" / "glTF-Binary"); return None if p.returncode == 0 and (out / "boxanimated.png").exists() else p.stderr[:200]
        k.record(7, "own", "BoxAnimated drawn in the short form", k.attempt(drawn))
