"""What each pixel sees: Blender's rays on real models, geometry on small files, and e3d against itself."""
import json, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import unquote

import numpy as np
from PIL import Image

import formulas
from tool import ASSETS, E3D, LIMITS, ROOT, TMP, Made, arrays, ask, blender, paths, run

# The second opinion of the spike, written from the specification with numpy alone.
sys.path.append(str(ROOT / ".github/adrs/001-engine-3d/research/spikes/blender-reference"))
import reader

RAYS = LIMITS["rays"]
SIZE = (256, 144)
YFOV = 0.8
VIEWS = {"front": (0.6, 0.45, 1.0), "behind": (-0.7, -0.35, -1.0)}
OUT = TMP / "shapes"
MODELS = json.loads((ROOT / "check/models.json").read_text())
# Models that Blender cannot judge, and why.
BY_READER = {"AnimationPointerUVs": "Blender's importer stops with KeyError: 'animations'"}
REFUSED = {"ClearCoatCarPaint": "KHR_materials_clearcoat"}


def path_of(name):
    found = sorted((ASSETS / "samples/Models" / name / "glTF").glob("*.gltf"))
    return found[0] if found else ASSETS / "generated/Output/Positive" / name.rsplit("_", 1)[0] / f"{name}.gltf"


def colour_of(file, material, uv):
    """The base colour that a material has at places of the first uv, with its alpha, and with the pictures read by Pillow."""
    pbr = material.get("pbrMetallicRoughness", {})
    out = np.ones((*uv.shape[:-1], 4)) * pbr.get("baseColorFactor", [1, 1, 1, 1])
    if "baseColorTexture" not in pbr:
        return out
    info, gltf = pbr["baseColorTexture"], json.loads(Path(file).read_text())
    texture = gltf["textures"][info["index"]]
    given = gltf["samplers"][texture["sampler"]] if "sampler" in texture else {}
    wraps = {33648: "mirror", 33071: "clamp"}
    sampler = {k: wraps.get(given.get(k), "repeat") for k in ("wrapS", "wrapT")} | {"filter": "nearest" if given.get("magFilter") == 9728 else "linear"}
    move = info.get("extensions", {}).get("KHR_texture_transform", {})
    if move.get("texCoord", info.get("texCoord", 0)):
        raise RuntimeError("Blender's rays give the first uv only")
    texels = np.asarray(Image.open(Path(file).parent / unquote(gltf["images"][texture["source"]]["uri"])).convert("RGBA")) / 255
    return out * formulas.sample(texels, formulas.move_uv(uv, move), sampler)


def camera(corners, view):
    low, high = corners.min((0, 1)), corners.max((0, 1))
    middle, radius = (low + high) / 2, np.linalg.norm(high - low) / 2
    away = np.array(VIEWS[view]) / np.linalg.norm(VIEWS[view])
    return dict(eye=(middle + away * radius / np.sin(YFOV / 2) * 1.05).tolist(), target=middle.tolist(), up=[0, 1, 0], yfov=YFOV)


def words(camera):
    """A camera as e3d takes it."""
    numbers = lambda v: ",".join(repr(float(x)) for x in v)
    return f"eye={numbers(camera['eye'])} look={numbers(camera['target'])} fov={float(np.degrees(camera['yfov']))!r}"


def size(width, height):
    return f"size={width}x{height}"


def ask_views(file, lines):
    """raw for each line, in one start of e3d."""
    folders = [OUT / f"{file.stem}{file.suffix}-{i}" for i in range(len(lines))]
    answers = ask(file, [f'raw "{d}" show=depth,face,node {line}' for d, line in zip(folders, lines)])
    if bad := [a for a in answers if a != {"ok": True}]:
        raise RuntimeError(bad[0])
    return [arrays(d) for d in folders]


def cut_out(file, theirs):
    """Where Blender's ray hits what is cut out. Its rays know nothing of alpha, so it says nothing about what is seen there."""
    out = np.zeros(theirs["hit"].shape, bool)
    for i, material in enumerate(json.loads(file.read_text()).get("materials", []) if file.suffix == ".gltf" else []):
        here = theirs.get("material", np.full(out.shape, -1)) == i
        if material.get("alphaMode") == "MASK" and here.any():
            out[here] = colour_of(file, material, theirs["uv"][here])[..., 3] < material.get("alphaCutoff", 0.5)
    return out


def judge(ours, theirs, camera, number, cut=None, width=SIZE[0], height=SIZE[1]):
    """Pixels hit, and None if as many as the limits ask are good: same hit, node and distance, and the flat direction turned to the eye."""
    if "error" in theirs:
        return 0, f"the reference fails: {theirs['error']}"
    depth, face, node = ours["depth"].ravel().astype(float), ours["face"].reshape(-1, 3), ours["node"].ravel()
    eye, target, up = (np.array(camera[k], float) for k in ("eye", "target", "up"))
    forward = (target - eye) / np.linalg.norm(target - eye)
    right = np.cross(forward, up) / np.linalg.norm(np.cross(forward, up))
    y, x = np.mgrid[0:height, 0:width]
    tall = np.tan(camera["yfov"] / 2)
    rays = forward + ((x.ravel()[:, None] + 0.5) / width * 2 - 1) * tall * width / height * right + (1 - (y.ravel()[:, None] + 0.5) / height * 2) * tall * np.cross(right, forward)
    hit, hits = np.isfinite(depth), theirs["hit"]
    both = hit & hits
    normal = theirs["normal"] * -np.sign(np.einsum("ij,ij->i", theirs["normal"], rays))[:, None]
    with np.errstate(all="ignore"):
        far = both & ~(np.abs(depth / theirs["distance"] - 1) <= RAYS["distance_relative"])
    turned = both & ~(np.einsum("ij,ij->i", face, normal) >= np.cos(np.radians(RAYS["face_degrees"])))
    numbers = np.array(number)[node]
    other = (hit != hits) | (both & (numbers != theirs["node"]))
    bad = other | far | turned
    good = 1 - (bad if cut is None else bad[~cut]).mean()
    if good >= RAYS["share"]:
        return both.sum(), None
    return both.sum(), f"{good:.4%} of the pixels agree: {(hit != hits).sum()} differ in hit, {(both & (numbers != theirs['node'])).sum()} in node, {far.sum()} in distance, {turned.sum()} in direction"


def numbers_of(file):
    """Number in the file for each row of nodes.json, and at the end what a miss looks up with -1."""
    return [-1 if i is None else i for i, _ in paths(file)] + [-1]


def model(name, cameras, theirs):
    try:
        file, why, hits = path_of(name) if isinstance(name, str) else name, [], 0
        seen = ask_views(file, [f"{size(*SIZE)} {words(c) if c.get('given', True) else ''}" for c in cameras])
        for k, (ours, c) in enumerate(zip(seen, cameras)):
            if ours["nodes"] != [p for _, p in paths(file)]:
                why.append("the paths in nodes.json are not those of COMMANDS.md")
                continue
            cut = cut_out(file, theirs[k]) if "hit" in theirs[k] else None
            count, bad = judge(ours, theirs[k], c, numbers_of(file), cut)
            hits += count
            why += [f"view {k}: {bad}"] if bad else []
        # A single-sided model may show nothing from behind, but not from everywhere.
        if not hits:
            why.append("nothing is hit in any view")
        return "; ".join(why) or None
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as e:
        return str(e)


def against_programs():
    names = [n for n in MODELS if n not in REFUSED]
    corners = {n: reader.pose(reader.Gltf(path_of(n))) for n in names}
    cameras = {n: [camera(t[0], v) for v in VIEWS] for n, t in corners.items()}

    # The camera that blender_scene.py hangs under a turned and scaled parent, worked out by hand.
    def place(x, y, z):
        c, s = np.cos(0.4), np.sin(0.4)
        return [2 * (c * x - s * y), 2 * z, -2 * (s * x + c * y)]

    own = [dict(eye=place(1.5, -2.5, 1.25), target=place(0.1, 0.05, 0), up=[0, 1, 0], yfov=0.7, given=False)]
    box = np.array([[[-2.5, -1.2, -2.5], [2.5, 2, 2.5]]])
    exported = [OUT / "made.glb", OUT / "made.gltf"]
    groups = [(f, own + [camera(box, v) for v in VIEWS]) for f in exported] + [(n, cameras[n]) for n in names if n not in BY_READER]
    jobs = [dict(model=str(path_of(n) if isinstance(n, str) else n), camera=c, width=SIZE[0], height=SIZE[1]) for n, group in groups for c in group]
    answers = blender(OUT, jobs, "blender_scene.py", "blender_rays.py")
    keys, at, work = {}, 0, []
    for key in answers.files:
        i, _, what = key.partition(".")
        keys.setdefault(int(i), []).append(what)
    for name, group in groups:
        work.append((name, group, [{k: answers[f"{at + i}.{k}"] for k in keys[at + i] if k in ("hit", "distance", "normal", "node", "material", "uv", "error")} for i in range(len(group))]))
        at += len(group)
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda w: model(*w), work))
    yield "a scene that Blender builds and exports, three views", "program", [(f.name, why) for f, why in zip(exported, results)]
    yield "pixels of real models against Blender's rays, two views", "program", [(n, why) for (n, _), why in zip(groups[2:], results[2:])]

    cases = []
    for name in BY_READER:
        cases.append((name, model(name, cameras[name], [reader.draw(corners[name], c, *SIZE) for c in cameras[name]])))
    yield "models that Blender cannot open, against the numpy reader", "spec", cases
    cases = []
    for name, needs in REFUSED.items():
        out = run("raw", path_of(name), "-o", OUT / "refused", "--show", "depth")
        cases.append((name, None if out.returncode == 1 and needs in out.stderr else f"not refused for {needs}: {out.stderr!r}"))
    yield "models of the 100 that need more than version 1", "recorded", cases


SQUARE = [[-1, -0.6, 0], [1, -0.6, 0], [1, 0.6, 0], [-1, 0.6, 0]]
TWO = [[0, 1, 2], [0, 2, 3]]


def plane(material=0, points=SQUARE, triangles=TWO, node={}, **rest):
    made = Made([{"name": "plane", "mesh": 0, **node}], **rest)
    made.mesh(points, triangles, material)
    return made


def see(file, *lines, show="depth,position,face,node"):
    folders = [OUT / f"spec-{file.stem}-{i}" for i in range(len(lines))]
    for line, answer in zip(lines, ask(file, [f'raw "{d}" show={show} {line}' for d, line in zip(folders, lines)])):
        if answer != {"ok": True}:
            raise RuntimeError(f"{file.stem} {line}: {answer}")
    return [arrays(d) for d in folders]


def screen(width, height, tall):
    """x to the right and y up of each pixel centre, at 1 metre or for an orthographic camera."""
    y, x = np.mgrid[0:height, 0:width]
    return ((x + 0.5) / width * 2 - 1) * tall * width / height, (1 - (y + 0.5) / height * 2) * tall


def differs(got, want, name="depth"):
    got, want = got[name].astype(float), np.asarray(want, float)
    if got.shape != want.shape:
        return f"{name} has the shape {got.shape} and not {want.shape}"
    if (n := (np.isfinite(got) != np.isfinite(want)).sum()) or not np.isfinite(want).any():
        return f"{name}: {n} pixels hit or missed wrongly, {np.isfinite(want).sum()} should be hit"
    sure = np.isfinite(want)
    worst = np.abs(got[sure] - want[sure]).max()
    return f"{name} is off by {worst:.2g}" if worst > 1e-5 * max(1, np.abs(want[sure]).max()) else None


def first(*whys):
    return next((w for w in whys if w), None)


def same(a, b, *names):
    return first(*(None if np.array_equal(a[n], b[n]) else f"{n} differs in {(a[n] != b[n]).sum()} numbers" for n in names))


def by_geometry():
    from_front, from_back = "size=41x23 eye=0,0,3 look=0,0,0", "size=41x23 eye=0,0,-3 look=0,0,0"

    def sides(file, front, back):
        why = None
        for seen, want, z in zip(see(file, from_front, from_back), (front, back), (1, -1)):
            there = np.isfinite(seen["depth"])
            if there[11, 20] != want:
                why = why or f"{'seen' if there[11, 20] else 'not seen'} from {'the front' if z == 1 else 'behind'}"
            elif want and np.abs(seen["face"][11, 20] - [0, 0, z]).max() > 1e-6:
                why = why or f"face is {seen['face'][11, 20]}, not turned to the eye"
        return why

    yield "a plane from both sides", "spec", [
        ("single-sided", sides(plane(0).save("single"), True, False)),
        ("double-sided", sides(plane(1).save("double"), True, True)),
        ("single-sided, mirrored", sides(plane(0, node={"scale": [-1, 1, 1]}).save("single-mirrored"), True, False)),
        ("single-sided, mirrored in depth", sides(plane(0, node={"scale": [1, 1, -1]}).save("single-depth"), False, True)),
        ("single-sided, mirrored twice", sides(plane(0, node={"scale": [-1, -1, 1]}).save("single-twice"), True, False)),
    ]

    # Section 3.7.4: a mirror above the joints or on their root turns the front round. The points turn round too, so the front stays in front.
    cases = []
    for kind in ("none", "above", "joint", "skeleton"):
        mirror = {"scale": [-1, 1, 1]}
        made = Made([{"mesh": 0, "skin": 0}, {"children": [2], **(mirror if kind == "above" else {})}, {"children": [3], **(mirror if kind in ("joint", "skeleton") else {})}, {}])
        joints = made.add([[0, 1, 0, 0]] * 4, "VEC4", "u1")
        weights = made.add([[0.5, 0.5, 0, 0]] * 4, "VEC4")
        made.mesh(SQUARE, TWO, JOINTS_0=joints, WEIGHTS_0=weights)
        made.json |= {"skins": [{"joints": [2, 3]} | ({"skeleton": 2} if kind == "skeleton" else {})], "scenes": [{"nodes": [0, 1]}], "scene": 0}
        cases.append((f"mirror: {kind}", sides(made.save(f"joint-{kind}"), True, False)))
    yield "a mirrored root joint", "spec", cases

    # The plane z = -3 - x / 2.
    tilted = [[x, y, -3 - x / 2] for x, y, _ in SQUARE]
    flat = np.array([0.5, 0, 1]) / np.hypot(0.5, 1)
    cases = []
    for name, far in (("whole", 10), ("cut at zfar", 3.2)):
        lens = {"type": "orthographic", "orthographic": {"xmag": 5, "ymag": 1, "znear": 0, "zfar": far}}
        file = plane(points=tilted, node={"camera": 0}, cameras=[lens]).save(f"flat-{far}")
        x, y = screen(41, 23, 1)
        depth = np.where((abs(x) < 1) & (abs(y) < 0.6) & (3 + x / 2 <= far), 3 + x / 2, np.inf)
        seen = see(file, "size=41x23")[0]
        there = np.isfinite(depth)[..., None]
        cases.append((name, first(differs(seen, depth), differs(seen, np.where(there, np.stack([x, y, -depth], 2), 0), "position") if far == 10 else None, differs(seen, there * flat, "face"))))
    yield "an orthographic camera", "spec", cases

    lens = {"type": "perspective", "perspective": {"yfov": 0.9, "aspectRatio": 3, "znear": 0.1}}
    file = plane(points=tilted, node={"camera": 0}, cameras=[lens]).save("lens")
    cases = []
    for width, height in ((37, 21), (1, 1), (7, 64), (641, 3)):
        x, y = screen(width, height, np.tan(0.45))
        t = 3 / (1 - x / 2)
        depth = np.where((abs(t * x) < 1) & (abs(t * y) < 0.6), t * np.sqrt(1 + x * x + y * y), np.inf)
        node, given = see(file, size(width, height), f"{size(width, height)} eye=0,0,0 look=0,0,-1 fov={float(np.degrees(0.9))!r}")
        cases.append((f"{width}x{height}", first(differs(node, depth), same(node, given, "depth", "face", "node"))))
    yield "a camera's own angle, and the same with fov, in odd sizes", "spec", cases

    cases = []
    for name, z in (("near", 0.9), ("nearer", 0.2)):
        lens = {"type": "perspective", "perspective": {"yfov": 1.4, "znear": z, "zfar": 20}}
        file = plane(points=[[-50, -0.5, 50], [50, -0.5, 50], [50, -0.5, -50], [-50, -0.5, -50]], node={"camera": 0}, cameras=[lens]).save(f"floor-{name}")
        x, y = screen(64, 48, np.tan(0.7))
        with np.errstate(divide="ignore"):
            t = np.where(y < 0, 0.5 / -y, np.inf)
        cases.append((f"a floor that passes under the eye, znear {z}", differs(see(file, "size=64x48")[0], np.where((t >= z) & (t <= 20), t * np.sqrt(1 + x * x + y * y), np.inf))))
    corners = [[x, y, z] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]
    faces = [[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6], [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]]
    x, y = screen(64, 48, np.tan(1.1))
    t = np.minimum(1, 1 / np.maximum(abs(x), abs(y)))
    lens = {"type": "perspective", "perspective": {"yfov": 2.2, "znear": 0.8}}
    for material, name in ((1, "double-sided"), (0, "single-sided")):
        file = plane(material, corners, faces, {"camera": 0}, cameras=[lens]).save(f"inside-{name}")
        seen = see(file, "size=64x48")[0]
        want = np.where(t >= 0.8, t * np.sqrt(1 + x * x + y * y), np.inf)
        cases.append((f"inside a {name} box", differs(seen, want) if material else None if np.isinf(seen["depth"]).all() else "seen from inside"))
    yield "near and far planes", "spec", cases

    # Scale above a camera moves it and does nothing else.
    turn = [0, np.sin(0.3), 0, np.cos(0.3)]
    away = np.array([-np.sin(0.6), 0, -np.cos(0.6)])
    eye = np.array([1, 2, 3]) + [3 * 0.4, 0.5 * -4, 2 * 0.5]
    made = plane(1, node={"scale": [30, 30, 30], "translation": [0, 0, -20]}, cameras=[{"type": "perspective", "perspective": {"yfov": 0.7, "znear": 0.1}}, {"type": "perspective", "perspective": {"yfov": 0.1, "znear": 0.1}}])
    made.json["nodes"] += [{"name": "arm", "scale": [3, 0.5, 2], "translation": [1, 2, 3], "children": [2]}, {"name": "eye", "camera": 0, "rotation": turn, "translation": [0.4, -4, 0.5]}, {"name": "second", "camera": 1}]
    file = made.save("scaled")
    given = dict(eye=eye, target=eye + away, yfov=0.7)
    default, named, own = see(file, "size=40x30", "size=40x30 camera=scaled/arm/eye", f"size=40x30 {words(given)}")
    cases = [("the first camera is the one that is used", same(default, named, "depth")), ("scale above a camera only moves it", differs(default, own["depth"]))]

    # The view that fits: a formula of COMMANDS.md.
    low, high = np.array([-1, -0.6, -3.5]), np.array([1, 0.6, -2.5])
    file = plane(1, tilted).save("fit")
    for width, height in ((60, 30), (30, 60)):
        half = np.arctan(np.tan(np.radians(22.5)) * min(1, width / height))
        middle = (low + high) / 2
        eye = middle + np.array([0.5, 0.4, 1]) / np.linalg.norm([0.5, 0.4, 1]) * np.linalg.norm(high - low) / 2 / np.sin(half)
        fit, own = see(file, size(width, height), f"{size(width, height)} {words(dict(eye=eye, target=middle, yfov=np.radians(45)))}")
        cases.append((f"a view that fits, {width}x{height}", differs(fit, own["depth"])))

    # Straight down has -Z at the top, so x > 0, z < 0 is top right. Straight up has it too, and x turns round.
    file = plane(1, [[0.1, 0, -0.1], [0.9, 0, -0.1], [0.9, 0, -0.9], [0.1, 0, -0.9]]).save("down")
    for name, y, right in (("down", 4, True), ("up", -4, False)):
        there = np.isfinite(see(file, f"size=40x40 eye=0,{y},0 look=0,0,0")[0]["depth"])
        quarter = there[:20, 20:] if right else there[:20, :20]
        cases.append((f"straight {name}", None if there.any() and quarter.sum() == there.sum() else f"{quarter.sum()} of {there.sum()} pixels are in the quarter where they belong"))
    yield "where the camera is", "own", cases

    # Corners of triangles that lie exactly on pixel centres, moved a little inside: each pixel of the square is hit and none is a gap.
    n, rng = 24, np.random.default_rng(1)
    grid = np.array([[x, y, 0] for y in range(n + 1) for x in range(n + 1)], float)
    inside = (grid[:, 0] % n > 0) & (grid[:, 1] % n > 0)
    grid[inside, :2] += rng.integers(-1, 2, (inside.sum(), 2)) * 0.25
    grid[:, 2] = -3
    quads = [[y * (n + 1) + x, y * (n + 1) + x + 1, y * (n + 1) + x + n + 2, y * (n + 1) + x + n + 1] for y in range(n) for x in range(n)]
    faces = [t for a, b, c, d in quads for t in ([a, b, c], [a, c, d])]
    grid[:, :2] -= n / 2
    lens = {"type": "orthographic", "orthographic": {"xmag": 1, "ymag": n / 2 + 0.125, "znear": 0, "zfar": 9}}
    pixels = 4 * n + 1
    seen = see(plane(0, grid, faces, {"camera": 0}, cameras=[lens]).save("edges"), size(pixels, pixels))[0]
    holes = np.isinf(seen["depth"][1:-1, 1:-1]).sum()
    yield "no gap where triangles share an edge", "spec", [(f"{len(faces)} triangles with corners on pixel centres", f"{holes} pixels see through" if holes else None)]


def turned(rows, count):
    """A closed shape from the radius and height of its rows of points, turned about Y. The last column of points stands where the first does, but for sin(2 pi)."""
    points = [[r * np.cos(a), y, r * np.sin(a)] for r, y in rows for a in np.linspace(0, 2 * np.pi, count + 1)]
    corner = [k * (count + 1) + i for k in range(len(rows) - 1) for i in range(count)]
    return points, [t for i in corner for t in ([i, i + 1, i + count + 2], [i, i + count + 2, i + count + 1])]


def closed():
    """A closed shape without dents shows no hole: in each row and column of the picture all pixels between the first and the last one hit are hit."""
    ball = lambda n: [(np.sin(a), -np.cos(a)) for a in np.linspace(0, np.pi, n + 1)]
    tube = [(np.sin(np.pi) * 0.7, -1), (0.7, -1), (0.7, 0.1), (0.7, 1), (np.sin(np.pi) * 0.7, 1)]
    sizes = [(65, 65), (64, 64), (101, 67), (100, 66), (64, 33)]
    axes = [s * np.eye(3)[i] for i in range(3) for s in (1, -1)]
    rng = np.random.default_rng(20261224)
    for name, (points, faces) in {"ball of 32": turned(ball(16), 32), "ball of 8": turned(ball(4), 8), "ball of 7": turned(ball(5), 7), "tube of 24": turned(tube, 24)}.items():
        # As it is, and moved and turned, so that the doubled points are no longer near a zero.
        for how, node in (("", {}), (", moved and turned", {"translation": [7, -3, 11], "rotation": [0.18257418583505536, 0.3651483716701107, 0.5477225575051661, 0.7302967433402214]})):
            file = plane(0, points, faces, node).save(f"closed {name}{how}")
            x, y, z, w = node.get("rotation", [0, 0, 0, 1])
            turn = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)], [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)], [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
            middle = np.array(node.get("translation", [0, 0, 0]), float)
            ways = {"along the axes": [(turn @ a, s) for a in axes for s in sizes], "at random angles": [(d / np.linalg.norm(d), sizes[i % 5]) for i, d in enumerate(rng.normal(size=(100, 3)))]}
            for way, looks in ways.items():
                lines = [f"{size(*s)} {words(dict(eye=middle + d * 4, target=middle, yfov=YFOV))}" for d, s in looks]
                holes, views = 0, 0
                for seen in see(file, *lines, show="node"):
                    hit = seen["node"] >= 0
                    between = [np.logical_or.accumulate(hit, k) & np.flip(np.logical_or.accumulate(np.flip(hit, k), k), k) for k in (0, 1)]
                    here = ((between[0] | between[1]) & ~hit).sum()
                    holes, views = holes + here, views + (here > 0 or not hit.any())
                yield f"{name}{how}, {way}", f"{holes} pixels see through, in {views} of {len(lines)} views" if views else None


def against_itself():
    models = [path_of(n) for n in ("CesiumMilkTruck", "BrainStem", "NegativeScaleTest", "Duck")]
    spots = [(x, y) for x in (3, 90, 128, 131, 170) for y in (0, 71, 72, 90, 143)]
    agree, threads = [], []
    for file in models:
        shown = ["depth", "position", "face", "node", "normal", "base", "light"]
        full = f"{size(*SIZE)} eye=3,2,4 look=0,0.5,0" if file.stem != "Duck" else size(*SIZE)
        folder = OUT / f"own-{file.stem}"
        lines = [f'raw "{folder}-{n}" show={",".join(shown)} {full} threads={n}' for n in LIMITS["threads"]]
        lines += [f'draw "{folder}-{n}.png" {full} threads={n}' for n in LIMITS["threads"]] + [f"at {x} {y} {full}" for x, y in spots]
        answers = ask(file, lines)
        one, two = (arrays(f"{folder}-{n}") for n in LIMITS["threads"])
        pictures = [Path(f"{folder}-{n}.png").read_bytes() for n in LIMITS["threads"]]
        threads.append((file.stem, first(same(one, two, *shown), None if pictures[0] == pictures[1] else "the pictures differ")))
        hits = 0
        for (x, y), answer in zip(spots, answers[4:]):
            node, want = one["node"][y, x], {"x": x, "y": y, "node": None}
            if node >= 0:
                hits += 1
                want |= {"node": one["nodes"][node], "distance": one["depth"][y, x], "position": one["position"][y, x], "face": one["face"][y, x], "normal": one["normal"][y, x]}
            told = {k: np.float32(v) if k in ("distance", "position", "face", "normal") else v for k, v in answer.items() if k != "material"}
            bad = answer.keys() - {"material"} != want.keys() or ("material" in answer) != (node >= 0) or any(np.any(told[k] != v) for k, v in want.items())
            agree.append((f"{file.stem} {x},{y}", f"{answer} where raw has {want}" if bad else None))
        if not hits:
            agree.append((f"{file.stem}", "no spot hits anything"))
    yield "at says what raw has at that pixel", "own", agree
    yield "1 and 2 threads give the same bytes", "own", threads


def typed():
    """The same question typed in several ways, and lines that cannot be answered."""
    made = plane(1, node={"name": "a b", "camera": 0}, cameras=[{"type": "perspective", "perspective": {"yfov": 1, "znear": 0.1}}])
    made.json["nodes"][0]["translation"] = [0, 0, 1]
    file = made.save("typed here")
    own = ["--size", "30x20", "--eye", "-1,0,4", "--look", "0,0,1"]
    ways = {
        "after the names": ["at", file, "15", "10", *own],
        "before the names": ["at", *own, file, "15", "10"],
        "with =": ["at", "--size=30x20", file, "--eye=-1,0,4", "15", "--look=0,0,1", "10"],
        "with --json": ["at", "--json", file, "15", "10", *own],
    }
    answers = {way: run(*args) for way, args in ways.items()}
    want = answers["after the names"].stdout
    for way, out in answers.items():
        yield f"options {way}", None if out.returncode == 0 and out.stdout == want and json.loads(want)["node"] == "typed here/a b" else f"{out.stdout}{out.stderr}"
    asked = ask(file, ["at 15 10 size=30x20 eye=-1,0,4 look=0,0,1"])
    yield "in run", None if asked == [json.loads(want)] else f"{asked}"

    for what, args in {
        "a pixel outside": ["at", file, "30", "0", *own], "a pixel before the first": ["at", file, "-1", "0", *own], "no pixel": ["at", file], "an unknown camera": ["at", file, "0", "0", "--camera", "x"],
        "a node that is no camera": ["at", file, "0", "0", "--camera", "typed here"], "an unknown option": ["at", file, "0", "0", "--sise", "3x3"], "a size of 0": ["draw", file, "-o", OUT / "x.png", "--size", "0x3"],
        "draw without -o": ["draw", file], "raw without --show": ["raw", file, "-o", OUT / "x"], "an unknown name to show": ["raw", file, "-o", OUT / "x", "--show", "deep"], "no such file": ["tree", OUT / "none.glb"],
        "a folder that is not there": ["draw", file, "-o", OUT / "none/x.png"], "eye without look": ["at", file, "0", "0", "--eye", "0,0,1"],
    }.items():
        out = run(*args)
        yield what, None if out.returncode == 1 and not out.stdout and len(out.stderr.splitlines()) == 1 else f"exits with {out.returncode}: {out.stdout!r} {out.stderr!r}"

    # Every line gets one answer, a blank line and a comment none, and what fails does not end the run.
    lines = ["", "# at 0 0", "   ", "tree", "at 0", "at x y", "fly", 'draw "open', "at 0 0 size", "add a node", "at 5 5 size=30x20 camera=\"typed here/a b\"", '"', "\xff\x00"]
    out = subprocess.run([str(E3D), "run", file], input="\n".join(lines), capture_output=True, text=True, timeout=300)
    told = [json.loads(line) for line in out.stdout.splitlines()]
    kinds = ["error" if set(t) == {"error"} else "ok" for t in told]
    yield "good and bad lines", None if out.returncode == 0 and kinds == ["ok", "ok"] + ["error"] * 5 + ["ok"] * 2 + ["error"] * 2 else f"{kinds} {out.stderr!r}"
    out = subprocess.run([str(E3D), "run", OUT / "none.glb"], input="tree\n", capture_output=True, text=True, timeout=300)
    told = [json.loads(line) for line in out.stdout.splitlines()]
    yield "run with a scene that is not there", None if len(told) == 2 and set(told[0]) == {"error"} and told[1] == {"nodes": [], "animations": []} else f"{told}"


def checks():
    yield from by_geometry()
    yield "no hole in closed balls and tubes", "spec", closed()
    yield "commands as they are typed", "own", typed()
    yield from against_itself()
    yield from against_programs()
