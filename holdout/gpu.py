"""Stage 2, intents G1 to G6: pictures by the GPU, asked for with --gpu. A second opinion made from COMMANDS.md alone.

Where the software renderer is the reference, the two are compared sample by sample. Where they do not agree, the ray of that sample is
moved by 1/256 of a pixel to 16 sides, one ray at a time, and the software renderer has to give the GPU's answer for one of them.
The questions that do not trust the software renderer at all are those of version 1, asked again by run.py --gpu.
"""
import concurrent.futures, json, os, pty, random, re, select, shutil, subprocess, time
import numpy as np
from PIL import Image
import equal, lab, live, screen, surfaces
from scenes import camera, local, look, node, quat, write

SHOWN = ("node", "depth", "position", "face", "normal", "base", "metal", "rough", "diffuse", "specular", "emit", "light")
STEPS = [(r * np.cos(a), r * np.sin(a)) for r in (1 / 256, 1 / 512) for a in np.arange(8) * np.pi / 4]
DISC = [(x / 1536, y / 1536) for x in range(-6, 7) for y in range(-6, 7) if x * x + y * y <= 36]
WITHOUT = ("sandbox-exec", "-p", "(version 1)(allow default)(deny iokit-open*)")


def text(v):
    return ",".join(repr(float(x)) for x in v)


def session(lines, *scene, **more):
    """The answers of one run, and an error for any that is not fine."""
    p = lab.run.cli("run", *scene, input="\n".join(lines) + "\n", **more); a = [json.loads(l) for l in p.stdout.splitlines()]
    if len(a) != len(lines) + len(scene) or p.stderr:
        raise ValueError(f"{len(a)} answers for {len(lines) + len(scene)}, {p.stderr[:200]}")
    if bad := [(l, x) for l, x in zip([*map(str, scene), *lines], a) if "error" in x]:
        raise ValueError(f"{bad[0]}"[:400])
    return a


class Seen:
    """The arrays of one raw."""
    def __init__(s, folder):
        for name in SHOWN:
            a = np.load(folder / f"{name}.npy"); setattr(s, name, a.astype(float).reshape(a.shape[0] * a.shape[1], -1))
        s.shape = np.load(folder / "node.npy").shape; s.node = s.node[:, 0].astype(int); s.depth = s.depth[:, 0]; s.hit = s.node >= 0; s.name = np.array([*json.loads((folder / "nodes.json").read_text()), None], object)[s.node]


def slack(s, d, o, foot=0):
    """How far each term may be off for one that sees the same surface. The contract says that rounding grows where a surface is nearly edge on.
    foot is how much of the world a step of 1/256 of a pixel is, for a sample that shows a neighbour."""
    cos = np.clip(np.abs((s.face * d).sum(1)), 1e-3, 1)[:, None]; far = (np.where(s.hit, s.depth, 0) + np.abs(o).max(1))[:, None]
    return dict(depth=(1e-5 * far + foot) / cos, position=(1e-5 * far + foot) / cos, face=1e-3, normal=1e-3 / cos, base=2e-3, metal=2e-3, rough=2e-3, **{t: 2e-4 + 5e-3 * np.abs(getattr(s, t)).max(1, keepdims=True) / cos for t in ("diffuse", "specular", "emit", "light")})


def term(s, name):
    a = getattr(s, name)
    return a[:, None] if a.ndim == 1 else a


def outside(a, b):
    """How far the light of each sample of b is from all that a has in the nine samples round it."""
    near = np.stack([np.roll(a.light.reshape(*a.shape, 3), (y, x), (0, 1)) for y in (-1, 0, 1) for x in (-1, 0, 1)]); l = b.light.reshape(*a.shape, 3)
    return np.maximum(near.min(0) - l, l - near.max(0)).max(2).ravel()


def behind(k, scene, before, name, other, o, d, options):
    """What software sees along a ray without the node it saw: the other face of two in one plane, if there is one."""
    out = k.TMP / "out" / f"behind-{abs(hash((str(scene), name, tuple(o), tuple(d))))}"; session([*before, f'remove "{name}"', f"raw {out} show={','.join(SHOWN)} size=1x1 eye={text(o)} look={text(o + d)} {options}"], scene); p = Seen(out)
    return p.name[0] == other and p


def touching(k, scene, before, a, near, b, i, foot, options):
    """Whether the GPU shows a face that ends where the one of the software renderer does, as two sides of a box do. There both are equally
    far, and which one is in front is for the last bits to say. The face is looked at from straight above, since the other one may hide it."""
    seen = [p.depth[0] for p in near if p.hit[0]]; far = b.depth[i]
    if not seen or not b.hit[i] or not min(seen) - 2e-6 * far <= far <= max(seen) + 2e-6 * far:
        return False
    out = k.TMP / "out" / f"touching-{abs(hash((str(scene), i, float(far))))}"; n, p = b.face[i], b.position[i]; side = np.cross(n, [1, 0, 0] if abs(n[0]) < 0.7 else [0, 1, 0]); side /= np.linalg.norm(side); up = np.cross(n, side); lines = list(before)
    for j, (x, y) in enumerate(STEPS):
        at = p + (side * x + up * y) * 256 * foot; lines.append(f"raw {out}/{j} show={','.join(SHOWN)} size=1x1 eye={text(at + n * far * 1e-3)} look={text(at)} {options}")
    session(lines, scene); there = [Seen(out / f"{j}") for j in range(len(STEPS))]
    return any(q.name[0] == b.name[i] and np.abs(q.face[0] - n).max() < 1e-2 and abs(q.depth[0] - far * 1e-3) < 1e-5 * far for q in there)


def unlike(near, steps, a, b, i, terms, d, o, foot):
    """What the GPU shows at sample i that the software renderer shows at none of the steps round it."""
    kept = [n for n, p in enumerate(near) if p.name[0] == b.name[i] and (not b.hit[i] or np.abs(p.face[0] - b.face[i]).max() < 1e-2)]; like = [near[n] for n in kept]
    if not like:
        return "no step of 1/256 explains"
    for t in terms if b.hit[i] else ():
        v = np.array([term(p, t)[0] for p in like]); g = term(b, t)[i]; room = np.max([slack(p, d[i:i + 1], o[i:i + 1], foot[i])[t] for p in like]) * 3 + 0.5 * np.ptp(v, 0)
        if len(like) > 3:  # the neighbour's plane goes on to the sample itself, which lies beside it: by one step at most
            reach = np.ptp(v, 0); here = np.linalg.lstsq(np.c_[np.ones(len(kept)), np.array([steps[n] for n in kept])], v, rcond=None)[0][0]; v = np.r_[v, [np.clip(here, v.min(0) - reach, v.max(0) + reach)]]
        if ((g < v.min(0) - room) | (g > v.max(0) + room)).any():
            return f"{t} is {g} and not between {v.min(0)} and {v.max(0)},"


def judge(k, name, scene, before, soft, fast, rays, most=0.01, terms=SHOWN[1:], options="", repeats=0):
    """What is wrong with fast, beside soft. before are the lines that bring the scene to the moment of the picture.
    repeats is how often a texture repeats over a triangle times its texels, which COMMANDS.md lets be read 4 x that / 2^24 texels away."""
    a, b = Seen(soft), Seen(fast); o, d = rays(); lost = a.name != b.name; both = a.hit & b.hit; allowed = slack(a, d, o); oo, dd = rays(1, 0); foot = np.linalg.norm(oo - o + np.where(a.hit, a.depth, np.where(b.hit, b.depth, 0))[:, None] * (dd - d), axis=1)[:, None] / 256; wide = slack(a, d, o, foot); odd = lost.copy(); far = lost.copy()
    for t in terms:
        with np.errstate(invalid="ignore"):
            gap = np.abs(term(a, t) - term(b, t))
        gap[~np.isfinite(gap)] = np.where(term(a, t) == term(b, t), 0, np.inf)[~np.isfinite(gap)]; bad = (gap > allowed[t]).any(1) & both
        if not both.any():
            continue
        if t in ("depth", "position"):
            far |= (gap > wide[t]).any(1) & both
        # A part of the distance for depth and place, a plain number for the rest, and a part of the value above 1. A texel differs from the next by at most 1.
        size = a.depth[both] if t in ("depth", "position") else np.maximum(1, np.abs(term(a, t))[both].max(1)); limit = 5e-6 + (4 * repeats / 2 ** 24 if t in ("base", "diffuse", "specular", "light") else 0); there = (np.abs(term(a, t))[both].max(1) > 1e-6) & (size > 0)
        if there.sum() > 50 and (middle := np.median(gap[both].max(1)[there] / size[there])) > limit:
            return f"{t} is {middle:.1g} off for most samples"
        odd |= bad
    if (~a.hit & ~b.hit).any() and np.abs(a.light - b.light)[~a.hit & ~b.hit].max() > 1e-5:
        return "another background"
    if far.sum() > max(2, most * a.hit.sum()):
        return f"{far.sum()} of {a.hit.sum()} samples see another surface"
    # Every odd one would take long: a dozen, always the same ones.
    # Half of them are those that fit their surroundings least.
    odds = np.flatnonzero(odd); worst = list(odds[np.argsort(-outside(a, b)[odds], kind="stable")][:6]); rest = [i for i in odds if i not in worst]; some = worst + random.Random(1).sample(rest, min(6, len(rest))); lines, folder = list(before), k.TMP / "out" / f"probe-{name}"; moved = [rays(*s) for s in STEPS]
    for i in some:
        for n, (oo, dd) in enumerate(moved):
            lines.append(f"raw {folder}/{i}-{n} show={','.join(SHOWN)} size=1x1 eye={text(oo[i])} look={text(oo[i] + dd[i])} {options}")
    if some:
        session(lines, scene)
    for i in some:
        near = [Seen(folder / f"{i}-{n}") for n in range(len(STEPS))]; like = [p for p in near if p.name[0] == b.name[i] and (not b.hit[i] or np.abs(p.face[0] - b.face[i]).max() < 1e-2)]
        if not b.hit[i] and like:
            continue
        if not like and both[i] and abs(a.depth[i] - b.depth[i]) <= 2e-6 * (a.depth[i] + np.abs(o[i]).max()):  # two faces may lie in one plane
            if not lost[i] and np.abs(a.face[i] - b.face[i]).max() > 1e-3:
                continue
            if lost[i] and (p := behind(k, scene, before, a.name[i], b.name[i], o[i], d[i], options)) and abs(p.depth[0] - b.depth[i]) <= 1e-5 * (b.depth[i] + np.abs(o[i]).max()):
                continue
        for steps in (STEPS, DISC):  # and where 16 steps do not explain it, a closer look to all sides
            if steps is DISC:
                session([*before, *(f"raw {folder}/{i}-fine{n} show={','.join(SHOWN)} size=1x1 eye={text(oo[i])} look={text(oo[i] + dd[i])} {options}" for n, (oo, dd) in enumerate(rays(*s) for s in DISC))], scene); near = [Seen(folder / f"{i}-fine{n}") for n in range(len(DISC))]
            if not (wrong := unlike(near, steps, a, b, i, terms, d, o, foot)):
                break
        if wrong and not (wrong == "no step of 1/256 explains" and touching(k, scene, before, a, near, b, i, foot[i, 0], options)):
            return f"{wrong} sample {i}, where software sees {a.name[i]} at {a.depth[i]:.7g} and the GPU {b.name[i]} at {b.depth[i]:.7g}"


def pixels(a, b, most=0.01):
    a, b = (np.asarray(Image.open(f).convert("RGB"), int) for f in (a, b)); off = (np.abs(a - b) > 1).any(2) if a.shape == b.shape else None
    return f"{a.shape} and {b.shape}" if off is None else None if off.mean() <= most else f"{off.sum()} of {off.size} pixels are more than one step off"


def beside(k, name, scene, views, before=(), size=(160, 100), options="", terms=SHOWN[1:], repeats=0):
    """raw and draw by both, from each view: (options, rays) or (eye, look, fov). All in one session, since a session has to give the same."""
    out = k.TMP / "out" / name; lines, asked = list(before), []
    for i, v in enumerate(views):
        cam, rays = v if len(v) == 2 else (f"eye={text(v[0])} look={text(v[1])} fov={v[2]}", camera("perspective", look(v[0], v[1]), size, v[2])); asked.append(rays)
        for how in ("", " gpu"):
            lines += [f'raw "{out}/{i}{how}" show={",".join(SHOWN)} size={size[0]}x{size[1]} {cam} {options}{how}', f'draw "{out}/{i}{how}.png" size={size[0]}x{size[1]} {cam} {options}{how}']
    out.mkdir(parents=True, exist_ok=True); session(lines, scene)
    for i, rays in enumerate(asked):
        hits = Seen(out / f"{i}").hit.sum(); yield f"{name} from {i}", (lambda i=i, rays=rays, hits=hits: "nothing to look at" if hits < 20 else judge(k, f"{name}-{i}", scene, before, out / f"{i}", out / f"{i} gpu", rays, most=0.05 if size[0] * size[1] < 64000 else 0.01, terms=terms, repeats=repeats, options=" ".join(w for w in options.split() if w.startswith("ambient")))); yield f"{name} from {i}, the picture", lambda i=i: pixels(out / f"{i}.png", out / f"{i} gpu.png")


def compared(k, intent, jobs):
    """Each job is (name, a call that gives named checks). Two at a time."""
    def work(job):
        name, checks = job
        try:
            return [(n, k.attempt(c)) for n, c in checks()]
        except Exception as e:
            return [(name, f"{type(e).__name__}: {e}"[:500])]
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        for found in pool.map(work, jobs):
            for name, problem in found:
                k.record(intent, "program", name, problem)


# ---- the scenes ----

MODELS = ("AlphaBlendModeTest AnimatedMorphCube Avocado BoxAnimated BoxVertexColors BrainStem CesiumMan CompareAlphaCoverage DamagedHelmet Duck Fox InterpolationTest MeshPrimitiveModes MetalRoughSpheresNoTextures MorphPrimitivesTest MorphStressTest "
          "MultiUVTest NegativeScaleTest NormalTangentMirrorTest OrientationTest RecursiveSkeletons RiggedSimple SimpleSparseAccessor StainedGlassLamp TextureEncodingTest TextureLinearInterpolationTest TextureSettingsTest TextureTransformTest TwoSidedPlane UnlitTest VertexColorTest VirtualCity").split()


def made():
    """The files of our own, for all six intents."""
    k = lab.run; d = k.TMP / "gpu"; screen.stone(); live.parts()
    if (d / "done").exists():
        return d
    shutil.rmtree(d, ignore_errors=True); d.mkdir(); two = [node("one", shape="quad", side="both", color=(0.9, 0.2, 0.1)), node("two", shape="quad", side="both", color=(0.1, 0.3, 0.9))]
    # The same card twice in one place, turned and squeezed: the first one wins, whichever it is.
    for name, cards in (("equal", two), ("equal-back", two[::-1])):
        write(d / f"{name}.glb", [node("holder", *cards, t=(0.3, 0.2, -0.7), r=quat((1, 2, 0.5), 50), s=(1.3, 0.7, 1)), node("wall", shape="quad", side="both", t=(0, 0, -4), s=5)], "glb")
    things = [node("box", shape="box", s=0.6, t=(-1, 0.2, 0), r=quat((1, 1, 0), 40), color=(0.9, 0.4, 0.1)), node("ball", shape="ball", s=0.7, t=(0.8, 0, -0.5)), node("floor", shape="quad", side="both", t=(0, -0.8, 0), r=quat((1, 0, 0), -90), s=4, color=(0.3, 0.5, 0.7)), node("mirror", node("card", shape="quad", s=0.5, color=(0.2, 0.9, 0.3)), t=(0, 1.3, 0.3), r=quat((0, 1, 0), 25), s=(-1, 1.4, 1))]
    write(d / "far.glb", [node("away", *things, t=(20000, 300, -12000))], "glb"); write(d / "tiny.glb", [node("small", *things, s=0.001)], "glb")
    write(d / "flat.glb", [node("root", *things, s=(1.1, 0.9, 1)), node("eye", t=(2, 1.5, 6), r=lab.aim((-2, -1.5, -6)), camera={"type": "orthographic", "orthographic": {"xmag": 9, "ymag": 2, "znear": 0.01, "zfar": 100}})], "glb")
    f = lab.File(); rng = np.random.default_rng(4); v = np.array([[-1, 0, 1], [1, 0, 1], [1, 0, -1], [-1, 0, -1]], float) * 6
    for i, (uv, x) in enumerate((([[0, 0], [50, 0], [50, 50], [0, 50]], 0), ([[-3, 7], [40, 1], [55, 60], [2, 33]], 13))):
        f.put(f"field{i}", translation=[x, 0, 0], mesh=f.form(f.paint(base={"index": f.picture(rng.integers(0, 255, (32, 32, 3), np.uint8))}, doubleSided=True), v, [[0, 1, 2], [0, 2, 3]], NORMAL=([[0, 1, 0]] * 4, "VEC3"), TEXCOORD_0=(uv, "VEC2")))
    f.save(d / "fields.glb", "glb")
    f = lab.File(); t = f.picture(rng.integers(0, 255, (64, 64, 3), np.uint8)); view = f.j["bufferViews"][f.j["images"][0]["bufferView"]]; at = view["byteOffset"] + 200; f.b[at:at + 400] = bytes(400)  # its head is fine and its pixels are not
    f.put("torn", translation=[-3, 0, 0], mesh=f.form(f.paint(base={"index": t}), [[-1, -1, 0], [1, -1, 0], [0, 1, 0]], [[0, 1, 2]], NORMAL=([[0, 0, 1]] * 3, "VEC3"), TEXCOORD_0=([[0, 0], [1, 0], [0, 1]], "VEC2"))); f.put("whole", translation=[3, 0, 0], mesh=f.shape("ball", f.paint((0.3, 0.8, 0.4)))); f.save(d / "torn.glb", "glb")
    (d / "nothing.scene").write_text("add a node\n"); live_ = k.TMP / "live"
    (d / "turning.scene").write_text(f'add w node\nadd w/s model file="{live_ / "stone.glb"}"\nadd post model file="{live_ / "totem.glb"}" pos=0,-1,-3\nscript w spin speed=90\nscript post probe on=frame do="set post pos=0.5,-1,-3"\n')
    (d / "bad.scene").write_text("add a node gpu\n"); (d / "done").write_text("")
    return d


# ---- G1. the same picture ----

def G1():
    k = lab.run; d = made(); live_ = k.TMP / "live"; out = k.TMP / "out"; near = lambda c, s=1.0: [(np.add(c, np.multiply(e, s)), np.add(c, np.multiply(l, s)), fov) for e, l, fov in (((2, 1.5, 5), (0, 0.2, 0), 45), ((-3, 0.4, -2.5), (0.2, 0, 0.1), 60))]
    lit = "ambient=0.2"; jobs = [("stone", live_ / "stone.glb", [((2.2, 1, 2), (0, 0, 0), 45), ((0.5, 0.2, 1.3), (0, 0.3, 0), 70)], "", ()), ("far", d / "far.glb", near((20000, 300, -12000)), lit, ()), ("tiny", d / "tiny.glb", near((0, 0, 0), 0.001), lit, ()), ("town", live_ / "town" / "town.scene", [((4, 3, 8), (0, 0.5, 0), 50)], "exposure=0.7", ("step 0.7",)),
                         ("fields", d / "fields.glb", [((0, 5, 7), (0, 0, 0), 60), ((13, 9, 3), (13, 0, 0), 50), ((0, 0.4, 5), (3, 0, 0), 60)], "background=0.2,0.4,0.6", ())]
    sun = ("add sky sun power=2.5 turn=-50,30,0",)  # without one the light follows the eye, and the rays to the side would have another
    jobs = [(n, lambda n=n, s=s, v=v, o=o, b=b: beside(k, f"g1-{n}", s, v, (*sun, *b), options=o, repeats=60 * 32 if n == "fields" else 0)) for n, s, v, o, b in jobs]
    eye = local(node("eye", t=(2, 1.5, 6), r=lab.aim((-2, -1.5, -6)))); jobs.append(("flat", lambda: beside(k, "g1-flat", d / "flat.glb", [("camera=flat/eye", camera("ortho", eye, (160, 100), 2))], sun, options=lit)))
    compared(k, "G1", jobs)

    def first(name, want):
        session([f"raw {out}/{name} show=node,depth size=120x90 eye=1,1,4 look=0.3,0.2,-0.7 gpu"], d / f"{name}.glb"); n = np.load(out / name / "node.npy"); got = {json.loads((out / name / "nodes.json").read_text())[i] for i in np.unique(n) if i >= 0}
        return None if {p.split("/")[-1] for p in got} == {want, "wall"} else str(got)
    for name, want in (("equal", "one"), ("equal-back", "two")):
        k.record("G1", "own", f"{name}: of two equal cards the first is in front", k.attempt(first, name, want))

    equal.equal(k)

    # As a person types it: beside the file, by its short name.
    fruit = k.ASSETS / "samples" / "Models" / "Avocado" / "glTF-Binary"

    def typed(name, *args):
        made_ = []
        for how in ([], ["--gpu"]):
            p = k.cli("draw", "Avocado.glb", "-o", out / f"{name}{len(how)}.png", *args, *how, folder=fruit); made_.append((p.returncode, p.stdout, p.stderr))
        return f"{made_}" if made_[0] != made_[1] or made_[0][0] else pixels(out / f"{name}0.png", out / f"{name}1.png")
    for name, args in (("short", ()), ("smooth1", ("--smooth", 1, "--size", "300x200")), ("smooth3", ("--smooth", 3, "--size", "200x150")), ("smooth16", ("--smooth", 16, "--size", "120x90")), ("bright", ("--exposure", 2.5, "--ambient", 0.4, "--size=200x150"))):
        k.record("G1", "program", f"e3d draw Avocado.glb --gpu, {name}", k.attempt(typed, name, *args))
    # Sizes that one texture of a GPU does not hold, and tiny ones.
    for size, smooth in (("16384x16", 1), ("16x16384", 1), ("16384x16", 3), ("1100x20", 16), ("20x1100", 16), ("1x1", 1), ("1x1", 16), ("2x1", 3), ("1x700", 2), ("257x129", 5)):
        def sized():
            o = f"size={size} smooth={smooth} eye=2,2,5 look=0,0.8,0 fov=50"; name = f"size-{size}-{smooth}"; session([f"draw {out}/{name}.png {o}", f"draw {out}/{name}g.png {o} gpu"], live_ / "totem.glb")
            a, b = (np.asarray(Image.open(out / f"{name}{x}.png")) for x in ("", "g")); return pixels(out / f"{name}.png", out / f"{name}g.png", 0.01 if a.size > 300 else 0) or (None if f"{a.shape[1]}x{a.shape[0]}" == size and (a.size < 300 or np.ptp(a) > 30) else "an empty picture")
        k.record("G1", "program", f"{size}, smooth {smooth}", k.attempt(sized))

    def long_raw():
        o = "show=depth,node eye=2,2,5 look=0,0.8,0 fov=50"; session([f"raw {out}/long{i}{h} size={s} {o}{h and ' gpu'}" for i, s in enumerate(("16384x16", "16x16384", "1x1")) for h in ("", "g")], live_ / "totem.glb")
        for i in range(3):
            a, b = (np.load(out / f"long{i}{h}" / "depth.npy") for h in ("", "g")); there = np.isfinite(a)
            if a.shape != b.shape or (np.isfinite(b) != there).sum() > 0.01 * there.sum() or there.any() and (~(np.abs(a[there] - b[there]) <= 1e-4 * a[there])).mean() > 0.02:
                return f"another one for size {i}"
    k.record("G1", "program", "raw at the largest and smallest sizes", k.attempt(long_raw))

    def nothing(scene):
        lines = [f"draw {out}/none.png size=70x50 gpu", f"raw {out}/none show=node,depth,light size=70x50 gpu", "at 3 4 size=70x50 gpu", f"draw {out}/none-blue.png size=20x10 background=0,0,1 gpu"]; a = session(lines, *scene); im = np.asarray(Image.open(out / "none.png").convert("RGB"), float); row = ((np.arange(50) + 0.5) / 50)[:, None]
        want = 255 * lab.curve(lab.linear(np.array([14, 10, 28]) / 255) * (1 - row) + lab.linear(np.array([38, 24, 72]) / 255) * row)
        return lab.off(im, np.broadcast_to(want[:, None], im.shape), 1.51) or (None if a[-2] == {"x": 3, "y": 4, "node": None} else str(a[-2])) or lab.off(np.load(out / "none" / "node.npy"), -1, 0) or (None if np.isposinf(np.load(out / "none" / "depth.npy")).all() else "a depth") or lab.off(np.asarray(Image.open(out / "none-blue.png").convert("RGB")), [0, 0, 255], 1)
    k.record("G1", "spec", "a scene with nothing to see", k.attempt(nothing, [d / "nothing.scene"])); k.record("G1", "spec", "a run without a scene", k.attempt(nothing, []))
    # The same bytes: again, after everything else, in a new process, on other threads, and wherever the option stands.
    same = "size=200x120 eye=2.2,1,2 look=0,0,0"

    def bytes_(folder):
        return b"".join(p.read_bytes() for p in sorted(folder.iterdir()))

    def again():
        scene = live_ / "stone.glb"; lines = [f"draw {out}/again0.png {same} gpu", f"raw {out}/again0 show={','.join(SHOWN)} {same} gpu"]; session(lines, scene); p = k.cli("draw", "--gpu", scene, "-o", out / "again1.png", "--size=200x120", "--eye=2.2,1,2", "--look=0,0,0", "--threads", 2)
        if p.returncode:
            return p.stderr
        k.cli("draw", scene, "--gpu", "-o", out / "again2.png", "--size=200x120", "--eye=2.2,1,2", "--look=0,0,0"); k.cli("raw", scene, "-o", out / "again1", "--gpu", "--show", ",".join(SHOWN), "--size=200x120", "--eye=2.2,1,2", "--look=0,0,0", "--threads=1")
        session([f"draw {out}/x.png size=900x700 smooth=3 gpu", f"raw {out}/xx show=node size=3x3 gpu", f"draw {out}/again3.png gpu {same}", f"draw {out}/x.png size=30x30", "at 5 5 gpu", f"raw {out}/again2 gpu show={','.join(SHOWN)} {same}", f"draw {out}/again4.png {same} gpu", f"draw {out}/again5.png {same} threads=1 gpu"], scene)
        pictures, raws = {(out / f"again{i}.png").read_bytes() for i in range(6)}, {bytes_(out / f"again{i}") for i in range(3)}
        return None if len(pictures) == 1 and len(raws) == 1 else f"{len(pictures)} different pictures of 6, {len(raws)} different raws of 3"
    k.record("G1", "own", "the same bytes each time", k.attempt(again))

    def fresh():
        """A session that draws after every change, and for some changes a new one that draws only then."""
        ops = [f"add mill node", f"add mill/arm node pos=0,0.6,0 turn=0,0,15", f"add mill/arm/a model file={live_}/totem.glb scale=0.6", f"add b model file={live_}/sled.glb pos=0,1.2,0.6" if (live_ / "sled.glb").exists() else f"add b model file={live_}/parts/sled.glb pos=0,1.2,0.6", "script mill spin speed=40", "play b slide", "step 0.4", "add sun sun power=3 turn=-50,30,0", "move b mill/arm", "set mill/arm turn=0,20,40", "step 0.3", "remove mill/arm/a/red", "stop mill/arm/b", "set sun power=1 color=1,0.5,0.2", "remove sun", "step 0.25"]
        shot = lambda name: f"draw {out}/{name}.png size=160x100 eye=3,2,6 look=0,0.8,0 gpu"; session([l for i, o in enumerate(ops) for l in (o, shot(f"live{i}"))])
        for i in (2, 5, 6, 8, 9, 10, 11, 12, 13, 14, 15):
            session([*ops[:i + 1], shot(f"fresh{i}")])
            if (out / f"live{i}.png").read_bytes() != (out / f"fresh{i}.png").read_bytes():
                return f"after {ops[i]!r} the picture is not that of a new session"
        return None if len({(out / f"live{i}.png").read_bytes() for i in (2, 3, 6, 7, 8, 9, 10, 11, 13, 14)}) >= 9 else "the changes do not show"
    k.record("G1", "own", "after set, move, remove, step and play as from a fresh start", k.attempt(fresh))

    good, bad = "size=40x30 eye=3,0,4 look=3,0,0 fov=30", "size=40x30 eye=-3,0,4 look=-3,0,0 fov=30"; torn = [f"draw {out}/torn.png {bad}", f"raw {out}/torn show=base {bad}", f"raw {out}/torn-depth show=depth {bad}", f"at 20 15 {bad}", f"draw {out}/torn-good.png {good}"]

    def alone():
        """A broken texture counts only where a sample needs it."""
        answers = []
        for how in ("", " gpu"):
            (out / "torn.png").write_bytes(b"old"); shutil.rmtree(out / "torn", ignore_errors=True)
            answers.append(([re.sub(r'"position":\[[^]]*]', lambda m: str(np.round(json.loads("{" + m[0] + "}")["position"], 5) + 0.0), k.cli("run", d / "torn.glb", input=l + how + "\n").stdout) for l in torn], (out / "torn.png").read_bytes(), (out / "torn").exists()))
        return None if answers[0] == answers[1] and ["error" in a for a in answers[0][0]] == [True, True, False, False, False] and answers[0][1] == b"old" and not answers[0][2] else f"{answers}"[:900]
    k.record("G1", "own", "a broken texture counts only where a sample needs it", k.attempt(alone))

    def after():
        a = [json.loads(l) for l in k.cli("run", d / "torn.glb", input="".join(f"{l} gpu\n" for l in torn)).stdout.splitlines()][1:]
        return None if ["error" in x for x in a] == [True, True, False, False, False] else f"{a}"[:500]
    k.record("G1", "own", "a line that needs a broken texture does not spoil the next ones", k.attempt(after))


# ---- G2. everything version 1 draws ----

def G2():
    k = lab.run; made(); out = k.TMP / "out"; models = k.ASSETS / "samples" / "Models"

    def model(name):
        folder = models / name; file = next(p for how, end in (("glTF-Binary", "glb"), ("glTF", "gltf"), ("glTF-Embedded", "gltf")) if (p := folder / how / f"{name}.{end}").exists())
        # The box round what the plain view shows gives places for the eyes and the lamps.
        a = session(["tree", f"raw {out}/box-{name} show=position,node size=80x60"], file)[1]["animations"]; p = np.load(out / f"box-{name}" / "position.npy")[np.load(out / f"box-{name}" / "node.npy") >= 0]; lo, hi = p.min(0), p.max(0); c, r = (lo + hi) / 2, np.linalg.norm(hi - lo) / 2
        scene = k.TMP / "gpu" / f"{name}.scene"; scene.write_text(f'add m model file="{file}"\nadd sun sun power=1.5 turn=-35,25,0 color=1,0.9,0.8\nadd lamp lamp power={6 * r * r} pos={text(c + r * np.array([-1.2, 1.1, 1.6]))} color=0.6,0.8,1\n')
        way = lambda v, far: (c + r * far * np.array(v) / np.linalg.norm(v), c, 45); before = [f"play m {a[0]['number']}", f"step {0.4 * a[0]['seconds']}"] if a else []
        return beside(k, f"g2-{name}", scene, [way((0.5, 0.4, 1), 2.7), way((-1, 0.3, 0.8), 2.1)], before)
    compared(k, "G2", [(n, lambda n=n: model(n)) for n in MODELS])


# ---- G3. no GPU ----

def G3():
    k = lab.run; d = made(); out = k.TMP / "out"; totem = k.TMP / "live" / "totem.glb"; real = k.E3D

    def boxed(*args, **more):
        """e3d in a sandbox that takes the GPU away."""
        return subprocess.run([*WITHOUT, str(real), *map(str, args)], capture_output=True, text=True, timeout=120, cwd=k.TMP, **more)

    def one_line(p, words="no GPU"):
        lines = p.stderr.strip().splitlines(); return None if p.returncode == 1 and not p.stdout and len(lines) == 1 and words in lines[0] and "\x1b" not in p.stderr else f"exit {p.returncode}, {p.stdout[:100]!r} {p.stderr[:300]!r}"
    for name, args in (("draw", (totem, "-o", out / "no.png")), ("film", (totem, "-o", out / "no.mp4", "--fps", 5, "--seconds", 1, "--size", "64x48")), ("raw", (totem, "-o", out / "no", "--show", "depth")), ("at", (totem, 320, 200)), ("at", (totem, 320, 200, "--json"))):
        to = args[2] if name != "at" else None; k.record("G3", "own", f"{name} says no GPU", k.attempt(lambda: one_line(boxed(name, *args, "--gpu")) or (f"{to} is there" if to and to.exists() else None)))

        def kept():
            if name == "raw":
                to.mkdir(exist_ok=True); (to / "depth.npy").write_bytes(b"old")
            else:
                to.write_bytes(b"old")
            p = one_line(boxed(name, *args, "--gpu")); left = {f.name: f.read_bytes() for f in (to.iterdir() if name == "raw" else [to])}; shutil.rmtree(to) if name == "raw" else to.unlink()
            return p or (None if left == {"depth.npy" if name == "raw" else to.name: b"old"} else f"left {list(left)}, changed")
        if to:
            k.record("G3", "own", f"{name} leaves what was there", k.attempt(kept))
        k.record("G3", "own", f"{name} without the option does not need one", k.attempt(lambda: None if (p := boxed(name, *args)).returncode == 0 and (not to or to.exists()) and p.stdout == k.cli(name, *args).stdout else p.stderr))
        if to and to.exists():
            shutil.rmtree(to) if name == "raw" else to.unlink()

    def goes_on():
        (out / "kept.png").write_bytes(b"old"); lines = ["add a node", f"add a/t model file={totem}", "tree", f"draw {out}/kept.png gpu", f"raw {out}/kept show=depth gpu", "at 320 200 gpu", "script a spin", "step 0.5", f"draw {out}/kept2.png size=60x40", "at 320 200", "tree", "remove a", f"draw {out}/kept.png gpu"]
        p = boxed("run", input="\n".join(lines) + "\n"); a = [json.loads(l) for l in p.stdout.splitlines()]; bad = [i for i, x in enumerate(a) if "error" in x]
        return None if p.returncode == 0 and not p.stderr and len(a) == len(lines) and bad == [3, 4, 5, 12] and all(list(a[i]) == ["error"] and "no GPU" in a[i]["error"] for i in bad) and (out / "kept.png").read_bytes() == b"old" and not (out / "kept").exists() and (out / "kept2.png").exists() and a[7]["time"] == 0.5 else f"{bad} {p.stdout[-400:]} {p.stderr[:100]}"
    k.record("G3", "own", "a session of run answers and goes on", k.attempt(goes_on))

    def pane():
        p = screen.Pane(totem, "--gpu", under=WITHOUT)
        try:
            p.until(lambda: (p.notes / "after").exists() and (p.notes / "after").read_text().strip(), 30); code = (p.notes / "code").read_text().strip() if (p.notes / "code").exists() else "none"; said = screen.APART.sub("", p.raw.decode("utf-8", "replace"))
            return (None if code == "1" and "no GPU" in said and not p.pictures and "▀" not in said else f"exit {code}, {said[:200]!r}") or p.end("")
        finally:
            p.close()
    k.record("G3", "own", "view says it and leaves the terminal as it was", k.attempt(pane))
    # More than one thing is wrong: the GPU comes last. Outside of the sandbox the words are those of the software renderer.
    wrong = [("draw", "nothing.glb", "-o", out / "w.png"), ("draw", totem, "-o", out / "w.png", "--size", "0x5"), ("draw", totem, "-o", out / "w.png", "--size", "16385x1"), ("draw", totem, "-o", out / "w.png", "--smooth", 17), ("draw", totem, "-o", out / "w.png", "--camera", "nobody"), ("draw", totem, "-o", out / "w.png", "--shiny"), ("draw", totem, "-o", out / "w.png", "--time", 1),
             ("draw", totem, "-o", out / "w.png", "--play", "gallop"), ("draw", totem), ("raw", totem, "-o", out / "w", "--show", "colour"), ("raw", totem, "-o", out / "w"), ("at", totem, 5), ("at", totem, 640, 5), ("at", totem, "x", 5), ("film", totem, "-o", out / "w.mp4", "--fps", 0, "--seconds", 1), ("film", "nothing.glb", "-o", out / "w.mp4", "--fps", 5, "--seconds", 1), ("draw", d / "bad.scene", "-o", out / "w.png"), ("draw", totem, "-o", out / "w.png", "--eye", "1,1,1")]
    for args in wrong:
        name = " ".join(a.name if hasattr(a, "name") else str(a) for a in args)

        def words():
            a, b, c = k.cli(*args), k.cli(*args, "--gpu"), boxed(*args, "--gpu"); a, b, c = ((p.returncode, p.stdout, p.stderr) for p in (a, b, c))
            return None if a == b == c and a[0] == 1 else f"without {a}, with {b}, with and no GPU {c}"
        k.record("G3", "program", f"the same words: {name}", k.attempt(words))
    lines = ["draw", "draw x.png size=5", "draw x.png smooth=0", "draw x.png camera=nobody", "raw x show=what", "at 5", "at 5 900", "draw nowhere/x/y.png size=9x9", "draw x.png eye=1,2,3"]

    def spoken():
        a, b = (k.cli("run", totem, input="".join(f"{l}{how}\n" for l in lines[1:]), folder=out).stdout.splitlines()[1:] for how in ("", " gpu")); return None if a == b and all("error" in json.loads(l) for l in a) else f"{[(x, y) for x, y in zip(a, b) if x != y][:2]}"
    k.record("G3", "program", "the same words in run", k.attempt(spoken))
    # Where the option does not belong, with and without a GPU.
    for args in (("check", totem, "--gpu"), ("tree", totem, "--gpu"), ("tree", "--gpu", totem), ("compare", out / "a.png", out / "b.png", "--gpu"), ("run", totem, "--gpu"), ("run", "--gpu"), ("draw", totem, "-o", out / "w.png", "--gpu=1"), ("draw", totem, "-o", out / "w.png", "--gpu=true"), ("draw", totem, "-o", out / "w.png", "--gpu="), ("draw", totem, "-o", out / "w.png", "--gpu=off"), ("at", totem, 5, 5, "--gpu=0"), ("raw", totem, "-o", out / "w", "--show", "depth", "--gpu=yes")):
        def refused():
            Image.new("RGB", (8, 8)).save(out / "a.png"); Image.new("RGB", (8, 8)).save(out / "b.png"); p = k.cli(*args, input=""); lines = p.stderr.strip().splitlines()
            return None if p.returncode == 1 and not p.stdout and len(lines) == 1 and "no GPU" not in lines[0] and not (out / "w.png").exists() and not (out / "w").exists() else f"exit {p.returncode}, {p.stdout[:80]!r} {p.stderr[:200]!r}"
        k.record("G3", "own", "refuses " + " ".join(a.name if hasattr(a, "name") else str(a) for a in args), k.attempt(refused))

    def misplaced():
        lines = ["add b node gpu", "tree gpu", "step 0.1 gpu", "set totem pos=1,0,0 gpu", f"save {out}/w.scene gpu", "move totem/red totem/blue gpu", "remove totem/red gpu", "script totem spin gpu", f"draw {out}/w.png gpu=1", f"draw {out}/w.png gpu=", "at 5 5 gpu=true", f"raw {out}/w show=depth gpu=no"]
        a = [json.loads(l) for l in k.cli("run", totem, input="\n".join(["tree", *lines, "tree"]) + "\n").stdout.splitlines()][1:]
        return None if a[0] == a[-1] and len(a) == len(lines) + 2 and all(list(x) == ["error"] for x in a[1:-1]) and not (out / "w.scene").exists() and not (out / "w.png").exists() else f"{[(l, x) for l, x in zip(lines, a[1:]) if list(x) != ['error']][:3]}, the tree is {'the same' if a[0] == a[-1] else 'another'}"
    k.record("G3", "own", "lines of run that do not know the word change nothing", k.attempt(misplaced))


# ---- G4. speed ----

def G4():
    k = lab.run; d = made(); out = k.TMP / "out"; scene = k.TMP / "live" / "stone.glb"

    def timed():
        """Each picture is timed from the line to its answer, in one session, the kinds in turn, and the best of six counts. Four times four
        samples cost the renderer and nothing else: the PNG, the curve and the scene are the same, so the difference is the drawing alone."""
        p = subprocess.Popen([str(k.E3D), "run", str(scene)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, cwd=k.TMP); best = {}
        try:
            p.stdout.readline()
            for turn in range(7):
                for how in ("threads=1", "gpu"):
                    for smooth in (1, 4):
                        began = time.monotonic(); p.stdin.write(f"draw {out}/fast.png size=640x400 smooth={smooth} eye={2.2 * np.sin(turn)},0.8,{2.2 * np.cos(turn)} look=0,0,0 {how}\n"); p.stdin.flush(); a = p.stdout.readline(); took = time.monotonic() - began
                        if json.loads(a) != {"ok": True}:
                            return a[:300]
                        if turn:  # the first round makes what is made once
                            best[how, smooth] = min(took, best.get((how, smooth), 99))
        finally:
            p.stdin.close(); p.wait(60)
        one, other = (best[h, 4] - best[h, 1] for h in ("threads=1", "gpu")); said = f"15 more samples a pixel cost {one * 1000:.0f} ms on one thread and {other * 1000:.0f} ms on the GPU, all {({f'{h} {s}': round(v * 1000) for (h, s), v in best.items()})}"
        G4.said = said
        return None if other <= one / 2 else said
    k.record("G4", "own", "a wavy ball of 100352 triangles is drawn in half the time or less (clock)", k.attempt(timed))


# ---- G5. film and view ----

def G5():
    k = lab.run; d = made(); out = k.TMP / "out"; turning = d / "turning.scene"; totem = k.TMP / "live" / "totem.glb"

    def film():
        p = k.cli("film", turning, "-o", out / "g5.mp4", "--fps", 8, "--seconds", 1.5, "--size", "160x100", "--gpu"); a = screen.frames(out / "g5.mp4", 160, 100) if p.returncode == 0 else None
        if a is None or len(a) != 12:
            return f"{p.stderr[:200]} {a is not None and len(a)} frames"
        lines = []
        for i in range(12):
            lines += [f"draw {out}/g5-{i}.png size=160x100 gpu", "step 0.125"]
        session(lines, turning); want = [np.asarray(Image.open(out / f"g5-{i}.png").convert("RGB"), float) for i in range(12)]; gaps = np.array([[np.abs(x - y).mean() for y in want] for x in a])
        return None if (gaps.argmin(1) == np.arange(12)).all() and np.diag(gaps).max() <= 3 else f"frames look like {gaps.argmin(1)}, {np.diag(gaps).max():.1f} of 255 away"
    k.record("G5", "own", "each frame of a film is draw --gpu at that moment", k.attempt(film))

    def flow():
        p = screen.Pane(turning, "--gpu", shows=True); marks = []
        try:
            p.until(lambda: len(p.pictures) >= 2); begun = time.monotonic(); n = len(p.pictures)

            def count():
                if len(p.pictures) > n + len(marks):
                    marks.extend([time.monotonic()] * (len(p.pictures) - n - len(marks)))
                return time.monotonic() - begun > 5
            p.until(count, 20); different = len({q.tobytes() for q in p.pictures[n:]}); gap = max(np.diff([begun, *marks, time.monotonic()]))
            G5.said = f"{different} pictures in 5 s, the longest pause {gap * 1000:.0f} ms"
            return (None if different >= 25 and gap <= 1.5 else G5.said) or p.end("q")
        finally:
            p.close()
    k.record("G5", "own", "view of a turning scene, at least 5 pictures a second and no long pause (clock)", k.attempt(flow))

    def keys():
        p = screen.Pane(totem, "--gpu", shows=True); g = screen.Guess(totem, [(0, 0), (10, 0), (-10, 0), (20, 0), (-20, 0), (0, 10), (0, -10)], more="gpu"); seen = []
        try:
            for key in ("", "\x1b[D", "\x1b[C", "\x1b[C"):
                im = p.press(key) if key else p.still(); turn, _ = g(im); seen.append(turn[0]); 
                if g.odd > 0.001:
                    return f"after {seen} {g.odd:.1%} of the picture is not what draw --gpu gives"
            return (None if seen in ([0, 10, 0, -10], [0, -10, 0, 10]) else f"turned to {seen}") or p.end("q")
        finally:
            p.close()
    k.record("G5", "own", "view ends on the picture of draw --gpu after each key", k.attempt(keys))


# ---- G6. at and compare ----

def G6():
    k = lab.run; made(); out = k.TMP / "out"; live_ = k.TMP / "live"
    for name, scene, cam in (("totem", live_ / "totem.glb", "eye=2,2,5 look=0,0.8,0"), ("town", live_ / "town" / "town.scene", "camera=eye"), ("fruit", k.ASSETS / "samples" / "Models" / "Avocado" / "glTF-Binary" / "Avocado.glb", "")):
        def asked():
            o = f"size=64x48 {cam}"; rng = random.Random(6); spots = [(rng.randrange(64), rng.randrange(48)) for _ in range(40)]; a = session([f"raw {out}/at-{name} show=node,depth,position,face,normal {o} gpu", *(f"at {x} {y} {o}{how}" for x, y in spots for how in (" gpu", ""))], scene)[2:]
            r = {t: np.load(out / f"at-{name}" / f"{t}.npy") for t in ("node", "depth", "position", "face", "normal")}; names = [*json.loads((out / f"at-{name}" / "nodes.json").read_text()), None]; odd = 0
            for i, (x, y) in enumerate(spots):
                g, s = a[2 * i], a[2 * i + 1]
                if (g["x"], g["y"], g["node"]) != (x, y, names[r["node"][y, x]]) or g["node"] and any(not np.allclose(g[q], r[t][y, x], rtol=1e-6, atol=1e-6) for q, t in (("distance", "depth"), ("position", "position"), ("face", "face"), ("normal", "normal"))):
                    return f"{g} is not what raw --gpu says"
                if g["node"] == s["node"]:
                    if list(g) != list(s) or g.get("material") != s.get("material") or g["node"] and abs(g["distance"] - s["distance"]) > 1e-3 * s["distance"]:
                        return f"{g} beside {s}"
                else:
                    odd += 1
            return "nothing hit" if all(q["node"] is None for q in a) else f"{odd} of 40 another node" if odd > 2 else None
        k.record("G6", "own", f"{name}: at --gpu is raw --gpu, and beside at", k.attempt(asked))

        def alike():
            o = f"size=320x200 {cam}"; session([f"draw {out}/c-{name}{i}.png {o}{how}" for i, how in enumerate(("", " gpu", " gpu"))] + [f"draw {out}/c-{name}3.png {o} exposure=0.6 gpu"], scene); ask = lambda a, b: json.loads(k.cli("compare", out / f"c-{name}{a}.png", out / f"c-{name}{b}.png", "-o", out / f"c-{name}.png").stdout)
            near, same, far = ask(0, 1), ask(1, 2), ask(1, 3)
            return None if near["flip"] <= 0.005 and same == {"flip": 0, "max": 0, "same": True, "size": [320, 200]} and far["flip"] > max(0.02, 4 * near["flip"]) and not far["same"] else f"{near} {same} {far}"
        k.record("G6", "own", f"{name}: compare on pictures of the GPU", k.attempt(alike))


INTENTS = dict(G1=G1, G2=G2, G3=G3, G4=G4, G5=G5, G6=G6)
