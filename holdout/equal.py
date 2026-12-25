"""Numbers that are exactly equal, asked for G1: an alpha and its cutoff, two depths, a colour at all corners, a lamp and its range, a sample and an edge.

An eye without perspective looks along -Z, and its samples lie at whole eighths of a metre, which 32 bits hold exactly. So a sample lies on an edge
and not near it. The answers are formulas or rules of glTF 2.0, and both renderers are asked, since the software renderer may be wrong too.
A hundred thousandth is allowed, since the contract asks for 5 millionths in the median. Where the contract lets either side of a border win, either is right, but never a hole.
"""
import json
import numpy as np
from PIL import Image
import lab
from lab import File, off
from scenes import mesh, quat

N = 33; X, Y = np.meshgrid((np.arange(N) - 16) / 8, (16 - np.arange(N)) / 8)
QUAD = [[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0]]; UP = lambda n: ([[0, 0, 1]] * n, "VEC3")
IN = (np.abs(X) < 1) & (np.abs(Y) < 1); ON = (np.abs(X) <= 1) & (np.abs(Y) <= 1)


class Got:
    def __init__(s, folder):
        for p in folder.glob("*.npy"):
            setattr(s, p.stem, np.load(p).astype(float))
        s.name = np.array([*(p.split("/")[-1] for p in json.loads((folder / "nodes.json").read_text())), None], object)[s.node.astype(int)]


def card(f, name, paint, v=QUAD, tri=((0, 1, 2), (0, 2, 3)), z=0.0, **more):
    attributes = {k: more.pop(k) for k in list(more) if k.isupper() or k.endswith("_0")}
    return f.put(name, translation=[0, 0, z], mesh=f.form(paint, v, tri, NORMAL=UP(len(v)), **attributes), **more)


def ask(k, name, f, check, options="", lean="", size=(N, N), intent="G1", source="spec"):
    """The same check for both renderers. lean is another view, where only what is seen counts and not where."""
    f.eye(N / 16); f.finish(f"equal-{name}".replace(" ", "-")); path = k.TMP / f"equal-{name}.glb".replace(" ", "-"); out = k.TMP / "out"
    for who, how in (("software", ""), ("GPU", " gpu")):
        def one():
            to = out / f"{path.stem}-{who}"; p = k.cli("run", path, input=f'raw {to} show=node,depth,position,face,normal,base,diffuse,specular,emit,light size={size[0]}x{size[1]} {lean or "camera=" + path.stem + "/eye"} {options}{how}\n'); a = p.stdout.splitlines()[-1]
            return check(Got(to)) if a == '{"ok":true}' else f"{a[:200]} {p.stderr[:200]}"
        k.record(intent, source, f"equal numbers, {name}, {who}", k.attempt(one))


def shown(g, want, where):
    """Whether these samples show this node."""
    bad = where & (g.name != want); return f"{bad.sum()} of {where.sum()} samples show {set(g.name[bad])} and not {want}, first at {tuple(int(v) for v in np.argwhere(bad)[0])}" if bad.any() else None


def equal(k):
    ASK = lambda *a, **more: ask(k, *a, **more); lean = "eye=1.7,1.1,3.1 look=0.1,-0.05,0 fov=40"; grey = lambda a: np.full((4, 4, 4), [200, 100, 50, a], np.uint8); near = {"magFilter": 9728, "minFilter": 9728}

    # glTF 3.9.4: an alpha equal to the cutoff stays, a smaller one goes.
    for name, color, cut, more in (("factor 0.3", 0.3, 0.3, {}), ("factor 0.5", 0.5, 0.5, {}), ("one", 1, 1, {}), ("nothing", 0, 0, {}), ("a texture of 128", 1, 128 / 255, dict(texture=128)), ("a texture of 77", 1, 77 / 255, dict(texture=77)), ("corners of 0.3", 1, 0.3, dict(corners=0.3)), ("corners of 0.5 and factor 0.6", 0.6, 0.3, dict(corners=0.5))):
        for view in ("", lean):
            f = File(); base = {"index": f.picture(grey(more["texture"]), near)} if "texture" in more else None; extra = {"TEXCOORD_0": ([[0, 1], [1, 1], [1, 0], [0, 0]], "VEC2")} if base else {"COLOR_0": ([[1, 1, 1, more["corners"]]] * 4, "VEC4")} if "corners" in more else {}
            card(f, "cut", f.paint((1, 1, 1, color), base=base, alphaMode="MASK", alphaCutoff=cut), **extra)

            def stays(g, view=view):
                whole = np.isfinite(g.depth); return shown(g, "cut", IN) if not view else None if whole.sum() > 150 and all(np.ptp(np.flatnonzero(r)) + 1 == r.sum() for r in whole if r.any()) else f"holes, {whole.sum()} samples hit"
            ASK(f"cutoff is {name}{', leaning' * bool(view)}", f, stays, lean=view, size=(41, 41) if view else (N, N))

    # What is the same at all corners is the same in between.
    f = File(); card(f, "even", f.paint((1, 1, 1), base={"index": f.picture(np.arange(64, dtype=np.uint8).reshape(4, 4, 4) * 3 + 60, near)}), COLOR_0=([[0.3, 0.7, 0.1]] * 4, "VEC3"), TEXCOORD_0=([[0.375, 0.625]] * 4, "VEC2")); texel = lab.linear((np.arange(64).reshape(4, 4, 4) * 3 + 60)[2, 1, :3] / 255)
    ASK("the same colour, direction and texel at all corners", f, lambda g: shown(g, "even", g.node >= 0) or off(g.base[g.node >= 0], texel * [0.3, 0.7, 0.1], 1e-5) or off(g.normal[g.node >= 0], [0, 0, 1], 1e-5) or (None if (g.node >= 0).sum() > 150 else "little is there"), lean=lean, size=(41, 41))

    # The corner of four texels, and the ends of a texture: nearest may take any of those that touch there, linear their middle.
    table = np.random.default_rng(5).integers(0, 255, (8, 8, 3), np.uint8); lin = lab.linear(table / 255)
    for name, sampler, u, want in (("nearest at a corner of texels", near, (0.5, 0.25), lin[1:3, 3:5].reshape(-1, 3)), ("linear at a corner of texels", {}, (0.5, 0.25), [lin[1:3, 3:5].mean((0, 1))]), ("linear in the middle of a texel", {}, (0.1875, 0.8125), [lin[6, 1]]), ("clamped at the end", {"wrapS": 33071, "wrapT": 33071}, (1, 1), [lin[7, 7]]), ("repeated at the end", {}, (1, 0), [lin[[7, 7, 0, 0], [7, 0, 7, 0]].mean(0)]), ("mirrored at the end", {"wrapS": 33648, "wrapT": 33648}, (1, 2), [lin[0, 7]])):
        f = File(); card(f, "one", f.paint(base={"index": f.picture(table, sampler)}), TEXCOORD_0=([u] * 4, "VEC2"))
        ASK(name, f, lambda g, want=want: min((off(g.base[IN], w, 1e-5) or "" for w in want), key=len) or None)
    f = File(); card(f, "map", f.paint(base={"index": f.picture(table, near)}), TEXCOORD_0=([[0, 1], [1, 1], [1, 0], [0, 0]], "VEC2"))

    def borders(g):  # each second sample lies on a border between two texels
        got = g.base[IN]; col, row = (X[IN] + 1) * 4, (1 - Y[IN]) * 4; best = np.full(len(got), 9.0)
        for a in (np.floor(col), np.ceil(col) - 1):
            for b in (np.floor(row), np.ceil(row) - 1):
                best = np.minimum(best, np.abs(lin[b.astype(int), a.astype(int)] - got).max(1))
        return None if best.max() < 1e-5 else f"{(best > 1e-5).sum()} of {len(got)} samples show no texel that touches them"
    ASK("samples on the borders of texels", f, borders)

    # KHR_lights_punctual: at its range a lamp gives nothing, and at the edge of the outer cone neither.
    lit = lambda g: g.diffuse.max(2) + g.specular.max(2); paint = lambda f, **m: f.paint((0.8, 0.6, 0.4), **{"rough": 0.7, **m}); big = np.multiply(QUAD, 3).tolist(); R = np.hypot(X, Y)
    f = File(); card(f, "floor", paint(f), v=big); f.lamp("point", translation=(0, 0, 2), intensity=50, range=2)
    ASK("a lamp exactly at its range", f, lambda g: shown(g, "floor", R < 9) or off(lit(g), 0, 0))
    f = File(); card(f, "floor", paint(f), v=big); f.lamp("spot", translation=(0, 0, 1), intensity=50, spot={"innerConeAngle": 0.0, "outerConeAngle": float(np.pi / 4)})
    ASK("samples exactly on the edge of a cone", f, lambda g: off(lit(g)[R > 1], 0, 0) or off(lit(g)[R == 1], 0, 1e-5) or (None if (lit(g)[R < 0.95] > 0).all() and (R == 1).sum() >= 4 and np.isfinite(lit(g)).all() else "dark inside"))
    f = File(); card(f, "floor", paint(f), v=big); f.lamp("point", translation=(4, 0, 0), intensity=50); f.lamp("directional", "low", rotation=quat((0, 1, 0), 90), intensity=9)
    ASK("a lamp and a sun exactly in the plane of the surface", f, lambda g: shown(g, "floor", R < 9) or off(lit(g), 0, 1e-5))
    f = File(); card(f, "floor", paint(f), v=big); f.lamp("point", translation=(0, 0, 0), intensity=5)
    ASK("a lamp exactly on a sample", f, lambda g: None if np.isfinite(g.light).all() and lit(g)[R > 0].max() < 1e-5 else f"{(~np.isfinite(g.light)).sum()} numbers are none, light up to {np.nanmax(lit(g))}")
    for rough, metal in ((1, 0), (0.5, 1)):
        f = File(); card(f, "floor", paint(f, rough=rough, metal=metal), v=big); f.lamp("directional", intensity=float(np.pi)); c = np.array([0.8, 0.6, 0.4])
        ASK(f"eye, sun and surface in one line, roughness {rough}", f, lambda g, rough=rough, metal=metal: off(g.diffuse, 0.96 * (1 - metal) * c, 1e-5, 1e-5) or off(g.specular, (c if metal else 0.04) / (4 * rough ** 4), 1e-5, 1e-5))
    f = File(); card(f, "floor", paint(f, rough=0, metal=1), v=big); f.lamp("directional", intensity=1e-3)
    ASK("a mirror with roughness 0 in line with the sun", f, lambda g: None if np.isfinite(g.light).all() and np.ptp(g.light[..., 0]) <= 1e-4 * g.light[..., 0].max() > 0 else f"light from {g.light.min()} to {g.light.max()}")

    # Edges that go through samples: either side may have them, but something is there.
    white = lambda f: f.paint((1, 1, 1), doubleSided=True); edge = lambda g, inside=IN, on=ON: f"{(np.isinf(g.depth) & inside).sum()} holes inside" if (np.isinf(g.depth) & inside).any() else f"{(np.isfinite(g.depth) & ~on).sum()} samples outside are hit" if (np.isfinite(g.depth) & ~on).any() else None
    for name, tri in (("one diagonal", ((0, 1, 2), (0, 2, 3))), ("the other diagonal", ((0, 1, 3), (1, 2, 3))), ("wound both ways", ((0, 1, 2), (0, 3, 2)))):
        f = File(); card(f, "card", white(f), tri=tri); ASK(f"samples on the edges of a card and on {name}", f, edge)
    ring = [[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0], [-1, 1, 0], [-1, 0, 0], [-1, -1, 0], [0, -1, 0], [1, -1, 0]]; f = File(); card(f, "fan", white(f), v=ring, tri=[(0, i, i % 8 + 1) for i in range(1, 9)]); ASK("a sample on the corner of eight triangles", f, edge)
    f = File(); card(f, "left", white(f), v=[[-1, -1, 0], [0, -1, 0], [0, 1, 0], [-1, 1, 0]]); card(f, "right", white(f), v=[[0, -1, 0], [1, -1, 0], [1, 1, 0], [0, 1, 0]]); ASK("samples on the edge between two cards", f, lambda g: edge(g) or shown(g, "left", IN & (X < 0)) or shown(g, "right", IN & (X > 0)))
    f = File(); grid = [[x / 8, y / 8, 0] for y in range(-8, 9) for x in range(-8, 9)]; card(f, "net", white(f), v=grid, tri=[t for r in range(16) for c in range(16) for i in [r * 17 + c] for t in ((i, i + 1, i + 18), (i, i + 18, i + 17))]); ASK("every sample on a corner of a net", f, edge)
    f = File(); card(f, "thin", white(f), v=[[-1, 0, 0], [1, 0, 0], [1, 0, 0], [-1, 0, 0]]); card(f, "wall", white(f), z=-1); ASK("triangles without a width", f, lambda g: shown(g, "wall", IN & (Y != 0)))
    f = File(); card(f, "blade", white(f), rotation=quat((0, 1, 0), 90)); card(f, "wall", white(f), z=-2); ASK("a card seen exactly from its side", f, lambda g: shown(g, "wall", IN & (X != 0)))

    # Two depths that are equal. Of equal triangles the first that is there is in front.
    paints = lambda f, n, **m: [f.paint(c, unlit=True, **m) for c in ((1, 0, 0), (0, 1, 0), (0, 0, 1))[:n]]
    for view in ("", lean):
        f = File(); [card(f, f"c{i}", p) for i, p in enumerate(paints(f, 3))]; ASK(f"three equal cards{', leaning' * bool(view)}", f, lambda g: shown(g, "c0", np.isfinite(g.depth)) or (None if np.isfinite(g.depth).sum() > 150 else "nothing"), lean=view, source="own")
        f = File(); gone = f.paint((1, 0, 0, 0.2), alphaMode="MASK", alphaCutoff=0.5); card(f, "gone", gone); away = f.paint((1, 1, 0)); card(f, "away", away, tri=((2, 1, 0), (3, 2, 0))); card(f, "there", f.paint((0, 1, 0))); card(f, "late", f.paint((0, 0, 1)))
        ASK(f"equal cards of which the first are cut out and turned away{', leaning' * bool(view)}", f, lambda g: shown(g, "there", np.isfinite(g.depth)) or (None if np.isfinite(g.depth).sum() > 150 else "nothing"), lean=view)
    f = File(); red, green = paints(f, 2); i = f.form(red, QUAD, ((0, 1, 2), (0, 2, 3)), NORMAL=UP(4)); j = f.form(green, QUAD, ((0, 1, 2), (0, 2, 3)), NORMAL=UP(4)); f.j["meshes"][i]["primitives"] += f.j["meshes"][j]["primitives"]; f.put("both", mesh=i)
    ASK("two equal parts of one mesh", f, lambda g: off(g.base[IN], [1, 0, 0], 1e-5), source="own")
    f = File(); red, green = paints(f, 2); card(f, "big", red); card(f, "part", green, v=np.multiply(QUAD, 0.5).tolist())
    ASK("a card in the plane of another", f, lambda g: edge(g) or shown(g, "big", IN & (np.maximum(np.abs(X), np.abs(Y)) > 0.5)) or off(g.depth[IN], 5, 0, 1e-5))

    # An alpha of exactly 1 hides all, and one of exactly 0 nothing.
    f = File(); red, green = paints(f, 2); card(f, "wall", red); card(f, "glass", f.paint((0, 1, 0, 1), unlit=True, alphaMode="BLEND"), z=1); ASK("see-through with an alpha of 1", f, lambda g: off(g.light[IN], [0, 1, 0], 1e-5))
    f = File(); red, green = paints(f, 2); card(f, "wall", red); card(f, "glass", f.paint((0, 1, 0, 0), unlit=True, alphaMode="BLEND"), z=1); ASK("see-through with an alpha of 0", f, lambda g: off(g.light[IN], [1, 0, 0], 1e-5))
