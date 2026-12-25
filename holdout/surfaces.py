"""Intents 5 and 6: textures, and light. The answers come from known texels, symmetry and arithmetic that fits on a line."""
import base64, itertools, json, struct
import numpy as np
from PIL import Image
import lab
from lab import File, aim, curve, draw, linear, off, raw, test
from scenes import local, mesh, node, quat, save

PI = np.pi

REPEAT, MIRROR, CLAMP = 10497, 33648, 33071
NEAR, LINEAR = 9728, 9729


# ---- 5. textures as the file says ----

def look_up(texels, u, v, across=REPEAT, down=REPEAT, smooth=False):
    """The picture is laid out several times beside itself, as the wrapping says, and then simply read.
    Gives the colour, and whether the place is clearly inside one texel."""
    h, w = texels.shape[:2]; n = 8; how = {REPEAT: "wrap", MIRROR: "symmetric", CLAMP: "edge"}
    wide = np.pad(np.pad(texels, ((n * h, n * h), (0, 0), (0, 0)), how[down]), ((0, 0), (n * w, n * w), (0, 0)), how[across])
    x, y = u * w + n * w, v * h + n * h
    if not smooth:
        sure = (np.abs(x - np.round(x)) > 0.02) & (np.abs(y - np.round(y)) > 0.02)
        return wide[np.floor(y).astype(int), np.floor(x).astype(int)], sure
    x, y = x - 0.5, y - 0.5; i, j = np.floor(x).astype(int), np.floor(y).astype(int); a, b = (x - i)[..., None], (y - j)[..., None]
    return (wide[j, i] * (1 - a) + wide[j, i + 1] * a) * (1 - b) + (wide[j + 1, i] * (1 - a) + wide[j + 1, i + 1] * a) * b, np.ones(x.shape, bool)


class Wall:
    """Cards beside each other that fill the picture, so that each pixel lies at a known place of a known card."""
    def __init__(self, cols, rows, cell=(40, 30)):
        self.f, self.cols, self.rows, self.cell, self.n = File(), cols, rows, cell, 0
        self.size = (cols * cell[0], rows * cell[1]); self.wide = self.size[0] / self.size[1]; self.f.eye()

    def card(self, material, uv=((1, 0, 0), (0, 1, 0)), sets=1, code=5126, scale=1, **attributes):
        """uv takes (right, down, 1), each from 0 to 1 over the card, to a place in the texture. Gives the part of the picture, and u and v there."""
        c, r = self.n % self.cols, self.n // self.cols; self.n += 1; m = np.array(uv, float)
        corner = np.array([[0, 1], [1, 1], [1, 0], [0, 0]]); x = (2 * (c + corner[:, 0]) / self.cols - 1) * self.wide; y = 1 - 2 * (r + corner[:, 1]) / self.rows
        places = np.c_[corner, np.ones(4)] @ m.T
        if code != 5126:
            places = np.round(places * {5121: 255, 5123: 65535}[code])
        attr = {f"TEXCOORD_{sets - 1}": (places, "VEC2", *(() if code == 5126 else (code,)))}
        if sets == 2:  # the first set is a decoy
            attr["TEXCOORD_0"] = (np.full((4, 2), 0.01), "VEC2")
        attr.update({k: v for k, v in attributes.items()})
        self.f.put(f"card{self.n}", mesh=self.f.form(material, np.c_[x, y, np.zeros(4)], [0, 1, 2, 0, 2, 3], NORMAL=(np.tile([0, 0, 1], (4, 1)), "VEC3"), **attr))
        w, h = self.cell; right, down = np.meshgrid((np.arange(w) + 0.5) / w, (np.arange(h) + 0.5) / h)
        u, v = (m @ np.stack([right.ravel(), down.ravel(), np.ones(w * h)])).reshape(2, h, w)
        return np.s_[r * h:(r + 1) * h, c * w:(c + 1) * w], u, v


def intent5():
    rng = np.random.default_rng(5); T = rng.integers(0, 256, (3, 5, 3), np.uint8); flat = linear(T / 255)
    names = {REPEAT: "repeat", MIRROR: "mirror", CLAMP: "clamp"}
    far = ((3.7, 0, -1.3), (0, 3.1, -0.9))

    # Every way to go on past the edge, both ways to read between texels.
    for smooth in (False, True):
        w = Wall(3, 3); spots = []
        for a, d in itertools.product(names, repeat=2):
            t = w.f.picture(T, dict(magFilter=LINEAR if smooth else NEAR, minFilter=LINEAR if smooth else NEAR, wrapS=a, wrapT=d))
            spots.append((a, d, *w.card(w.f.paint(base={"index": t}, unlit=True), far)))
        s = w.f.finish(f"wrap{int(smooth)}", "glb" if smooth else "data"); p = raw(5, s, "base,light", size=w.size)
        for a, d, part, u, v in spots:
            want, sure = look_up(flat, u, v, a, d, smooth)
            test(5, "spec", f"{'smooth' if smooth else 'sharp'}, {names[a]} across, {names[d]} down", lambda p=p, part=part, want=want, sure=sure: off(p["base"][part], want, 2e-3, where=sure) or off(p["light"][part], want, 2e-3, where=sure, what="light"))

    # Ways to store the same picture, and the same places.
    w = Wall(4, 3, (30, 20)); spots = []; sharp = dict(magFilter=NEAR, minFilter=NEAR); f = w.f
    def beside(name):
        def keep(b):
            (lab.run.TMP / name).write_bytes(b); return name.replace(" ", "%20")
        return keep
    inside = lambda b: "data:image/png;base64," + base64.b64encode(b).decode()
    grey = rng.integers(0, 256, (3, 4), np.uint8); clear = np.dstack([T, rng.integers(0, 256, (3, 5), np.uint8)]); few = Image.fromarray(T).quantize(15); deep = (rng.integers(0, 65536, (3, 4))).astype(np.uint16)
    big = np.kron(rng.integers(0, 256, (2, 2, 3), np.uint8), np.ones((16, 16, 1), np.uint8))
    for name, texture, want in (("colour", f.picture(T, sharp), flat), ("grey", f.picture(grey, sharp), linear(np.repeat(grey[..., None], 3, 2) / 255)), ("see-through, but not asked for", f.picture(clear, sharp), flat),
                                ("palette", f.picture(few, sharp), linear(np.asarray(few.convert("RGB")) / 255)), ("16 bits", f.picture(Image.fromarray(deep), sharp), linear(np.repeat(deep[..., None], 3, 2) / 65535)),
                                ("a file beside it", f.picture(T, sharp, uri=beside("a picture.png")), flat), ("inside the text", f.picture(T, sharp, uri=inside), flat), ("one texel", f.picture(T[:1, :1], sharp), flat[:1, :1]),
                                ("JPEG", f.picture(big, sharp, "JPEG", quality=100, subsampling=0), linear(big / 255))):
        spots.append((name, *w.card(f.paint(base={"index": texture}, unlit=True)), want, 0.03 if name == "JPEG" else 1.5e-3))
    plain = f.picture(T, sharp)
    for name, code in (("places in bytes", 5121), ("places in shorts", 5123)):
        spots.append((name, *w.card(f.paint(base={"index": plain}, unlit=True), code=code), flat, 1.5e-3))
    spots.append(("second set of places", *w.card(f.paint(base={"index": plain, "texCoord": 1}, unlit=True), ((0, 1, 0), (1, 0, 0)), sets=2), flat, 1.5e-3))
    s = f.finish("stored", "gltf"); p = raw(5, s, "base", size=w.size)
    for name, part, u, v, texels, slack in spots:
        want, sure = look_up(texels, u, v); test(5, "spec", f"stored as {name}", lambda p=p, part=part, want=want, sure=sure, slack=slack: off(p["base"][part], want, slack, where=sure))

    # Straight to the PNG: a texel comes out as the bytes it went in, the right way up and with red first.
    w = Wall(1, 1, (50, 30)); part, u, v = w.card(w.f.paint(base={"index": w.f.picture(T, sharp)}, unlit=True)); s = w.f.finish("bytes"); wide = np.kron(T, np.ones((10, 10, 1)))
    for smooth in (1, 2):
        d = draw(5, s, f"smooth={smooth}", w.size); test(5, "spec", f"bytes in, bytes out, smooth {smooth}", lambda d=d: off(d(), wide, 1))

    # Moved, turned and scaled. The worked example of the extension, and the same places given ready-made.
    w = Wall(4, 2, (30, 30)); f = w.f; big = rng.integers(0, 256, (4, 4, 3), np.uint8); t = f.picture(big, sharp); B = linear(big / 255); spots = []
    def moved(**k):
        return f.paint(base={"index": t, "extensions": {"KHR_texture_transform": k}}, unlit=True)
    for name, k, m in (("offset", dict(offset=[0.3, -0.2]), ((1, 0, 0.3), (0, 1, -0.2))), ("scale", dict(scale=[2, -0.5]), ((2, 0, 0), (0, -0.5, 0))), ("upside down, the example", dict(offset=[0, 1], scale=[1, -1]), ((1, 0, 0), (0, -1, 1))),
                       # A quarter turn: (right, down) goes to (down, -right), so this is the lower left quarter of the picture, turned.
                       ("lower left quarter turned, the example", dict(offset=[0, 1], rotation=1.57079632679, scale=[0.5, 0.5]), ((0, 0.5, 0), (-0.5, 0, 1))),
                       ("all three", dict(offset=[0.1, 0.7], rotation=0.6435011, scale=[1.5, 3]), ((1.5 * 0.8, 3 * 0.6, 0.1), (-1.5 * 0.6, 3 * 0.8, 0.7)))):  # 3-4-5 triangle
        part, right, down = w.card(moved(**k)); m = np.array(m); spots.append((name, part, m[0, 0] * right + m[0, 1] * down + m[0, 2], m[1, 0] * right + m[1, 1] * down + m[1, 2]))
    part, right, down = w.card(moved(texCoord=1, offset=[0.25, 0]), sets=2); spots.append(("set of places named by the extension", part, right + 0.25, down))
    s = f.finish("moved"); p = raw(5, s, "base", size=w.size)
    for name, part, u, v in spots:
        want, sure = look_up(B, u, v); test(5, "spec", f"moved: {name}", lambda p=p, part=part, want=want, sure=sure: off(p["base"][part], want, 1.5e-3, where=sure))

    # What is multiplied, and which channel means what.
    w = Wall(4, 2, (30, 24)); f = w.f; mix = f.picture(T, sharp); half = f.picture(np.full((1, 1, 3), 188, np.uint8), sharp); g = float(linear(188 / 255))
    corners = np.array([[1, 0, 0, 1], [0, 1, 0, 1], [0, 0, 1, 1], [1, 1, 1, 1]], float); spots = []
    for name, code, k in (("floats", 5126, 1), ("bytes", 5121, 255), ("shorts", 5123, 65535)):
        spots.append((f"vertex colours in {name}", w.card(f.paint((0.5, 1, 0.25), base={"index": half}), COLOR_0=(corners[:, :3 if code == 5126 else 4] * k, "VEC3" if code == 5126 else "VEC4", *(() if code == 5126 else (code,)))), "corners"))
    spots.append(("factor and picture", w.card(f.paint((0.5, 0.2, 1), base={"index": mix})), "factor"))
    spots.append(("metal is blue and rough is green, not decoded", w.card(f.paint(metal=0.5, rough=0.8, mr={"index": mix})), "mr"))
    spots.append(("given-off light", w.card(f.paint((0, 0, 0), emissiveFactor=[1, 0.5, 0.25], emissiveTexture={"index": mix})), "emit"))
    spots.append(("occlusion is red, not decoded, and counts for ambient alone", w.card(f.paint((1, 0.5, 0.2), occlusionTexture={"index": mix, "strength": 0.5})), "occlusion"))
    s = f.finish("factors"); p = raw(5, s, "base,metal,rough,emit,light,diffuse,specular", "ambient=0.5", size=w.size)
    for name, (part, u, v), kind in spots:
        texel, sure = look_up(flat, u, v); plain_, _ = look_up(T / 255, u, v)
        def check(p=p, part=part, u=u, v=v, kind=kind, texel=texel, plain_=plain_, sure=sure):
            if kind == "corners":  # the card is cut from the lower left to the upper right corner
                right, up = u, 1 - v; below = right >= up  # corners in turn: lower left, lower right, upper right, upper left
                one = (1 - right)[..., None] * corners[0] + (right - up)[..., None] * corners[1] + up[..., None] * corners[2]
                two = (1 - up)[..., None] * corners[0] + right[..., None] * corners[2] + (up - right)[..., None] * corners[3]
                return off(p["base"][part], np.where(below[..., None], one, two)[..., :3] * [0.5 * g, g, 0.25 * g], 3e-3)
            if kind == "factor":
                return off(p["base"][part], texel * [0.5, 0.2, 1], 1.5e-3, where=sure)
            if kind == "mr":
                return off(p["metal"][part], plain_[..., 2] * 0.5, 1.5e-3, where=sure, what="metal") or off(p["rough"][part], plain_[..., 1] * 0.8, 1.5e-3, where=sure, what="rough")
            if kind == "emit":
                return off(p["emit"][part], texel * [1, 0.5, 0.25], 1.5e-3, where=sure)
            ambient = p["light"][part] - p["diffuse"][part] - p["specular"][part]
            return off(ambient, 0.5 * np.array([1, 0.5, 0.2]) * (0.5 + 0.5 * plain_[..., :1]), 2e-3, where=sure)
        test(5, "spec", name, check)

    # Cut out by the alpha of the picture, of the factor and of the corners together. Equal to the limit is still there.
    holes = np.dstack([np.full((2, 4, 3), 255), [[0, 64, 128, 255], [255, 200, 100, 10]]]).astype(np.uint8)
    w = Wall(4, 1, (40, 30)); f = w.f; t = f.picture(holes, sharp); spots = []
    for name, factor, cut, corner, there in (("the limit of the file", 1, 0.5, 1, [[0, 0, 1, 1], [1, 1, 0, 0]]), ("factor", 0.5, 0.3, 1, [[0, 0, 0, 1], [1, 1, 0, 0]]), ("factor and corners", 0.8, 0.25, 0.5, [[0, 0, 0, 1], [1, 1, 0, 0]]), ("a value equal to the limit, which stays", 0.5, 0.5, 1, [[0, 0, 0, 1], [1, 0, 0, 0]])):
        spots.append((name, w.card(f.paint((1, 1, 1, factor), base={"index": t}, alphaMode="MASK", alphaCutoff=cut), COLOR_0=(np.tile([1, 1, 1, corner], (4, 1)), "VEC4")), np.array(there, bool)[..., None]))
    s = f.finish("holes"); p = raw(5, s, "node", size=w.size)
    for name, (part, u, v), there in spots:
        want, sure = look_up(there, u, v); test(5, "spec", f"cut out by {name}", lambda p=p, part=part, want=want, sure=sure: off(p["node"][part] >= 0, want[..., 0], 0, where=sure))

    # A floor seen at a slant: the texel follows from the place on the floor, which the depth checks already know.
    f = File(); t = f.picture(T, dict(magFilter=NEAR, minFilter=NEAR)); f.put("floor", mesh=f.form(f.paint(base={"index": t}, unlit=True), [[-9, 0, 3], [9, 0, 3], [9, 0, -30], [-9, 0, -30]], [0, 1, 2, 0, 2, 3], TEXCOORD_0=([[0, 11], [6, 11], [6, 0], [0, 0]], "VEC2")))
    s = f.finish("floor"); p = raw(5, s, "base,position,node", "eye=1,2,4 look=0,0,-4 fov=60", (90, 60))
    def slanted(p=p):
        at = p["position"]; want, sure = look_up(flat, np.mod((at[..., 0] + 9) / 3, 1), np.mod((at[..., 2] + 30) / 3, 1)); hit = p["node"] >= 0
        u, v = (at[..., 0] + 9) / 3 * 5, (at[..., 2] + 30) / 3 * 3
        return off(p["base"], want, 1.5e-3, where=hit & (np.abs(u - np.round(u)) > 0.03) & (np.abs(v - np.round(v)) > 0.03))
    test(5, "spec", "a slanted floor", slanted)

    # Directions from a picture. The card is turned, so the answer is turned with it; green points up in the picture.
    f = File(); lean = np.full((1, 1, 3), [204, 179, 230], np.uint8); level = f.picture(np.full((1, 1, 3), [128, 128, 255], np.uint8), sharp); t = f.picture(lean, sharp); n = lean[0, 0] / 255 * 2 - 1; q = quat((1, 2, 0.5), 35)
    turn = local(node("", r=q))[:3, :3]; places = (np.array([[0, 1], [1, 1], [1, 0], [0, 0]], float), "VEC2"); v, nn, tri = mesh("quad", "out"); swapped = (np.array([[1, 1], [0, 1], [0, 0], [1, 0]], float), "VEC2"); spots = []
    for i, (name, tex, uv, want, more) in enumerate((("leaning", t, places, n, {}), ("half as strong", t, places, n * [0.5, 0.5, 1], dict(scale=0.5)), ("the picture mirrored", t, swapped, n * [-1, 1, 1], {}), ("level", level, places, [0, 0, 1], {}))):
        for tangents in (False, True):
            sign = -1.0 if uv is swapped else 1.0; attr = {"TANGENT": (np.tile([sign, 0, 0, sign], (4, 1)), "VEC4")} if tangents else {}
            x = 4 * len(spots); f.put(f"c{x}", translation=[x, 0, 0], rotation=q, mesh=f.form(f.paint(normalTexture={"index": tex, **more}), v, tri, NORMAL=(nn, "VEC3"), TEXCOORD_0=uv, **attr))
            spots.append((f"{name}, {'directions along the picture given' if tangents else 'none given'}", x, turn @ (np.array(want) / np.linalg.norm(want))))
    s = f.finish("bumps")
    for name, x, want in spots:
        p = raw(5, s, "normal,face", f"eye={x},0,6 look={x},0,0", (9, 9)); test(5, "spec", f"bumps: {name}", lambda p=p, want=want: off(p.mid("normal"), want, 6e-3) or off(p.mid("face"), turn[:, 2], 1e-4, what="face"))

    # Real models, in the short form a person types.
    models = lab.run.ASSETS / "samples" / "Models"; out = lab.run.TMP / "out"
    def logo():
        p = lab.run.cli("draw", "BoxTextured.glb", "-o", out / "boxtextured.png", folder=models / "BoxTextured" / "glTF-Binary"); im = np.asarray(Image.open(out / "boxtextured.png").convert("RGB"), int)
        return None if p.returncode == 0 and not p.stdout.count("\x1b") and len(np.unique(im[140:260, 240:400].reshape(-1, 3), axis=0)) > 50 else f"exit {p.returncode} {p.stderr[:200]}, or a flat picture"
    lab.run.record(5, "own", "a real model in the short form: draw", lab.run.attempt(logo))


# ---- 6. light ----


def bench(name, lights, paints, **more):
    """Cards at x = 0, 5, 10 ... facing +Z, under the same lights. lights(file) adds them."""
    f = File(); lights(f)
    for i, p in enumerate(paints):
        f.put(f"card{i}", translation=[5 * i, 0, 0], mesh=f.shape("quad", f.paint(**p), **more))
    return f.finish(name)


def seen(s, i, d, show="diffuse,specular,light,emit", options=""):
    """The middle of card i from direction d. The size is odd, so the middle pixel is exactly there."""
    d = np.asarray(d, float) / np.linalg.norm(d) * 3
    return raw(6, s, show, f"eye={5 * i + d[0]},{d[1]},{d[2]} look={5 * i},0,0 fov=20 {options}", (9, 9))


def sun(d, power=PI, **more):
    """A sun that stands in direction d."""
    return lambda f: f.lamp("directional", rotation=aim(-np.asarray(d, float)), intensity=power, **more)


def ball(name, lights, paint, eye=True, half=1.2):
    f = File(); lights(f)
    if eye:
        f.eye(half)
    f.put("ball", mesh=f.shape("ball", f.paint(**paint)))
    return f.finish(name)


def intent6():
    front = (0, 0, 1); T6 = lambda name, check, source="spec": test(6, source, name, check)
    all_terms = "diffuse,specular,emit,light,normal,position,node,base"

    # Straight on with a sun of pi lux everything but D and F falls away: diffuse is 0.96 x colour, specular is F0 / (4 x roughness^4).
    paints = [dict(), dict(color=(0.8, 0.4, 0.1), rough=0.5), dict(color=(0.9, 0.6, 0.2), metal=1), dict(color=(0.9, 0.6, 0.2), metal=1, rough=0.5), dict(color=(0.5, 0.2, 1), metal=0.5, rough=0.8), dict(color=(0, 0, 0), rough=0.7)]
    s = bench("headon", sun(front), paints)
    for i, m in enumerate(paints):
        c, k, r = np.array(m.get("color", (1, 1, 1))), m.get("metal", 0), m.get("rough", 1); p = seen(s, i, front)
        T6(f"straight on {m}", lambda p=p, c=c, k=k, r=r: off(p.mid("diffuse"), (1 - k) * 0.96 * c, 1e-4, 2e-3, what="diffuse") or off(p.mid("specular"), ((1 - k) * 0.04 + k * c) / (4 * r ** 4), 1e-4, 2e-3, what="specular"))
    # A sun 60 degrees to the side, seen straight on: half the light, and Fresnel at 30 degrees. For roughness 1 D is 1/pi and the shadowing 1 / (2 (0.5 + 1)).
    s = bench("sixty", sun((np.sqrt(0.75), 0, 0.5)), [dict(color=(0.7, 0.5, 0.3)), dict(color=(0.7, 0.5, 0.3), metal=1)]); slant = (1 - np.sqrt(0.75)) ** 5; F = 0.04 + 0.96 * slant; tan = np.array([0.7, 0.5, 0.3]); p60, q60 = seen(s, 0, front), seen(s, 1, front)
    T6("sun 60 degrees to the side", lambda: off(p60.mid("diffuse"), tan * (1 - F) / 2, 1e-4, 2e-3) or off(p60.mid("specular"), F / 6, 1e-4, 2e-3))
    T6("sun 60 degrees to the side, metal", lambda: off(q60.mid("diffuse"), 0, 1e-6) or off(q60.mid("specular"), (tan + (1 - tan) * slant) / 6, 1e-4, 2e-3))
    # Eye and sun low on opposite sides: the half way direction is the normal, and Fresnel is large. With c the cosine of both,
    # D is 1 / (pi x roughness^4) and the shadowing 1 / (4 c root), where the root is 1 for roughness 1.
    low = [dict(color=(0.7, 0.5, 0.3)), dict(color=(0.7, 0.5, 0.3), rough=0.6), dict(color=(0.7, 0.5, 0.3), metal=1), dict(color=(0.7, 0.5, 0.3), rough=0.6, metal=1)]; s = bench("low", sun((-np.sqrt(0.96), 0, 0.2)), low)
    for i, m in enumerate(low):
        p = seen(s, i, (np.sqrt(0.96), 0, 0.2)); a2 = m.get("rough", 1) ** 4; f0 = tan if m.get("metal") else np.full(3, 0.04); fresnel = f0 + (1 - f0) * 0.8 ** 5; shine = fresnel / (4 * a2 * np.sqrt(a2 + (1 - a2) * 0.04)); rest = 0 if m.get("metal") else tan * 0.2 * (1 - fresnel)
        T6(f"eye and sun low on opposite sides {m}", lambda p=p, shine=shine, rest=rest: off(p.mid("specular"), shine, 1e-4, 3e-3, what="specular") or off(p.mid("diffuse"), rest, 1e-4, 3e-3, what="diffuse"))

    # Light goes both ways: swapping the eye and the sun gives the same surface answer.
    ways = [(0.5, 0.1, 0.9), (-0.7, 0.4, 0.5), (0.1, -0.9, 0.35)]; mats = [dict(color=(0.8, 0.5, 0.2), rough=r, metal=k) for r, k in ((0.35, 0), (0.6, 1), (1, 0.4), (0.35, 1))]
    benches = [bench(f"swap{i}", sun(d, 1), mats) for i, d in enumerate(ways)]; shots = {(a, b, m): seen(benches[a], m, ways[b]) for a in range(3) for b in range(3) if a != b for m in range(4)}
    cos = [d[2] / np.linalg.norm(d) for d in ways]
    for a, b, m in itertools.product(range(3), range(3), range(4)):
        if a < b:
            def swapped(a=a, b=b, m=m):
                x, y = ((shots[k].mid("diffuse") + shots[k].mid("specular")) / cos[k[0]] for k in ((a, b, m), (b, a, m)))
                return "dark" if y.min() <= 0 else off(x, y, 1e-6, 2e-3)
            T6(f"eye and sun swapped, {a} {b} {mats[m]}", swapped)

    # No more light out than in: 400 suns of an even sky over white cards. The rough ones give nearly all of it back.
    gold = np.arange(400); up = np.sqrt(1 - (gold + 0.5) / 400); side = np.sqrt(1 - up ** 2); turn = gold * PI * (3 - np.sqrt(5)); sky = np.c_[side * np.cos(turn), side * np.sin(turn), up]
    s = bench("sky", lambda f: [f.lamp("directional", f"s{i}", rotation=aim(-d), intensity=PI / 400 / d[2]) for i, d in enumerate(sky)], [dict(), dict(rough=0.6), dict(metal=1), dict(metal=1, rough=0.6)])
    for i, low in enumerate((0.9, 0.9, 0.3, 0.75)):
        for d in ((0, 0, 1), (0.8, 0, 0.6)):
            p = seen(s, i, d); T6(f"an even sky on white {i} from {d}", lambda p=p, low=low: None if low < (p.mid("diffuse") + p.mid("specular")).max() <= 1.01 else f"{p.mid('diffuse')} + {p.mid('specular')} of 1")

    p307 = seen(s, 2, front); T6("an even sky on rough white metal, straight on, gives 1 - ln 2", lambda: off(p307.mid("specular"), 1 - np.log(2), 2e-3))  # the integral of m / (1 + m) from 0 to 1

    # Lamps, each measured at the point right below it.
    def one(name, *lights, paint=dict(color=(0.8, 0.6, 0.4), rough=0.7), options=""):
        return seen(bench(name, lambda f: [f.lamp(k, f"l{i}", **a) for i, (k, a) in enumerate(lights)], [paint]), 0, (0.5, 0, 1), options=options)
    at = lambda z, x=0.0: dict(translation=(x, 0, z)); full = one("lamp", ("point", dict(intensity=8, **at(2))))
    both = lambda p: np.r_[p.mid("diffuse"), p.mid("specular")]; same = lambda a, b, k=1.0: lambda: "dark" if both(b).min() <= 0 else off(both(a), both(b) * k, 1e-6, 1e-3)
    down = lambda deg: aim((np.sin(np.radians(deg)), 0, -np.cos(np.radians(deg))))
    T6("two half lamps are one", same(one("halves", ("point", dict(intensity=4, **at(2))), ("point", dict(intensity=4, **at(2)))), full))
    T6("twice as far is a quarter", same(one("twice", ("point", dict(intensity=8, **at(4)))), full, 0.25)); T6("ten times as strong", same(one("strong", ("point", dict(intensity=80, **at(2)))), full, 10))
    T6("a sun as strong as the lamp is there", same(one("likesun", ("directional", dict(intensity=2, rotation=down(0), translation=(7, -9, -3)))), full))
    T6("1 candela when the file says nothing", same(one("quiet", ("point", at(2))), full, 1 / 8)); T6("turning a lamp changes nothing", same(one("turned", ("point", dict(intensity=8, rotation=quat((1, 2, 3), 100), **at(2)))), full))
    T6("range twice the distance takes a sixteenth", same(one("range", ("point", dict(intensity=8, range=4, **at(2)))), full, 15 / 16)); T6("nothing past the range", lambda p=one("short", ("point", dict(intensity=8, range=1.99, **at(2)))): off(both(p), 0, 0))
    T6("behind the card is dark", lambda p=one("behind", ("point", dict(intensity=8, **at(-2))), ("directional", dict(rotation=quat((0, 1, 0), 180)))): off(both(p), 0, 0))
    cone = lambda a, b: dict(innerConeAngle=float(np.radians(a)), outerConeAngle=float(np.radians(b)))
    T6("a spot is a lamp inside its cone", same(one("spotin", ("spot", dict(intensity=8, spot=cone(20, 40), rotation=down(19), **at(2)))), full)); T6("a spot is dark outside", lambda p=one("spotout", ("spot", dict(intensity=8, spot=cone(20, 40), rotation=down(40.5), **at(2)))): off(both(p), 0, 0))
    middle = np.degrees(np.arccos((np.cos(np.radians(20)) + np.cos(np.radians(40))) / 2)); T6("half way between the cosines is a quarter", same(one("spothalf", ("spot", dict(intensity=8, spot=cone(20, 40), rotation=down(middle), **at(2)))), full, 0.25))
    # Nothing said: from 0 to 45 degrees. At 30 the cosine is 0.866, and 45 has 0.7071.
    k = ((np.sqrt(0.75) - np.sqrt(0.5)) / (1 - np.sqrt(0.5))) ** 2; T6("the cone when the file says nothing", same(one("spotplain", ("spot", dict(intensity=8, rotation=down(30), **at(2)))), full, k))
    T6("a spot with range", same(one("spotrange", ("spot", dict(intensity=8, range=4, spot=cone(20, 40), rotation=down(5), **at(2)))), full, 15 / 16))
    red, blue = one("red", ("point", dict(intensity=8, color=[1, 0, 0.5], **at(2)))), one("blue", ("point", dict(intensity=8, color=[0, 0.25, 0.5], **at(2)))); T6("the colour of a lamp", lambda: off(both(red), both(full) * np.tile([1, 0, 0.5], 2), 1e-6, 1e-3) or off(both(blue), both(full) * np.tile([0, 0.25, 0.5], 2), 1e-6, 1e-3))
    f = File(); big = f.put("big", scale=[2, 2, 2], rotation=quat((0, 0, 1), 90)); f.lamp("point", "l", big, intensity=8, translation=(0, 0, 1), scale=(3, 1, 1)); f.put("card", mesh=f.shape("quad", f.paint((0.8, 0.6, 0.4), rough=0.7))); T6("scale above a lamp moves it and does not brighten it", same(seen(f.finish("scaled"), 0, (0.5, 0, 1)), full))
    f = File(); f.lamp("point", intensity=8, translation=(0, 0, 2)); f.put("card", mesh=f.shape("quad", f.paint((0.8, 0.6, 0.4), rough=0.7))); f.put("between", translation=[0, 0, 1], scale=[0.2] * 3, mesh=f.shape("box", f.paint())); T6("nothing throws a shadow", same(seen(f.finish("noshadow"), 0, (0.9, 0, 0.8)), seen(bench("noshadow0", lambda f: f.lamp("point", intensity=8, translation=(0, 0, 2)), [dict(color=(0.8, 0.6, 0.4), rough=0.7)]), 0, (0.9, 0, 0.8))), "own")

    # Balls: the light lies where geometry says.
    d = np.array([0.6, 0.3, 0.74]); d /= np.linalg.norm(d); round_ = (81, 81)
    white = raw(6, ball("white", sun(d), dict()), all_terms, size=round_); shiny = raw(6, ball("shiny", sun(d), dict(color=(0.9, 0.5, 0.2), metal=1, rough=0.25)), all_terms, size=round_)
    def brightest(p, key, want, degrees):
        i = np.unravel_index(p[key].sum(2).argmax(), round_[::-1]); n = p["position"][i]; got = np.degrees(np.arccos(np.clip(n @ want / np.linalg.norm(n), -1, 1)))
        return None if got < degrees else f"brightest {got:.1f} degrees away"
    T6("a rough white ball is brightest towards the sun", lambda: brightest(white, "diffuse", d, 4)); T6("a shiny ball is brightest half way to the eye", lambda: brightest(shiny, "specular", (d + front) / np.linalg.norm(d + front), 3)); T6("metal has no diffuse light", lambda: off(shiny["diffuse"], 0, 0) or (None if shiny["specular"].max() > 0.5 else "dark"))
    def night():
        n = white["position"] @ d; hit = white["node"] >= 0; lit = white["diffuse"].min(2)
        return off(lit[hit & (n < -0.01)], 0, 0, what="night side") or (None if (lit[hit & (n > 0.05)] > 0).all() else "dark spots by day")
    T6("a ball is dark on the far side", night); T6("light that a white thing mirrors has the colour of the lamp", lambda: off(white["specular"][..., 0], white["specular"][..., 2], 1e-6))

    # One scene, said in other ways.
    def scene(name, root=None, camera_root=True, swap=(0, 1, 2), power=1.0, scale=1.0, parts=(0, 1, 2)):
        f = File(); c = lambda v: [float(np.array(v)[i]) for i in swap]; top = f.put("top", **(root or {}))
        cam = f.add("cameras", {"type": "perspective", "perspective": {"yfov": 0.7, "znear": 0.01}}); f.put("eye", top if camera_root else None, camera=cam, translation=[0, 0, 5])
        f.put("ball", top, translation=[-0.8, 0.1, 0], mesh=f.shape("ball", f.paint(c((0.9, 0.5, 0.2)), rough=0.4))); f.put("box", top, translation=[1, -0.3, 0], rotation=quat((1, 1, 0), 40), scale=[0.6] * 3, mesh=f.shape("box", f.paint(c((0.2, 0.7, 0.9)), metal=0.6, rough=0.5, emissiveFactor=c((0.1, 0, 0.3)))))
        lights = [("directional", dict(rotation=aim((-1, -0.5, -0.7)), intensity=2 * power, color=c((1, 0.8, 0.3)))), ("point", dict(translation=(1.5, 1, 2), intensity=5 * power, color=c((0.2, 1, 0.5)))), ("spot", dict(translation=(-2, 2, 3), rotation=aim((1.3, -1.9, -3)), intensity=20 * power, color=c((1, 0, 1)), spot=dict(innerConeAngle=0.1, outerConeAngle=0.5)))]
        for i in parts:
            f.lamp(lights[i][0], f"light{i}", top, **lights[i][1])
        return f.finish(name)
    size = (90, 60); base = scene("asis"); a = raw(6, base, all_terms, size=size); terms = ("diffuse", "specular", "emit", "light")
    def alike(p, change=lambda x: x, k=1.0, keys=terms):
        there = (p["node"] >= 0) & (change(a["node"]) >= 0)
        if ((p["node"] >= 0) != (change(a["node"]) >= 0)).mean() > 0.005:
            return "another shape"
        for key in keys:
            gap = np.abs(p[key] - change(a[key]) * k)[there]; big = np.maximum(p[key][there], 0.05)
            if a[key].max() < 0.05 or (gap / big > 5e-3).any(1).mean() > 0.005:
                return f"{key}: {(gap / big > 5e-3).any(1).sum()} of {there.sum()} pixels differ, or dark"
    p1 = raw(6, scene("carried", dict(translation=[40, -7, 13], rotation=quat((1, -2, 0.7), 200))), all_terms, size=size); T6("scene, eye and lamps moved together change nothing", lambda: alike(p1))
    p2 = raw(6, scene("mirrored", dict(scale=[-1, 1, 1]), camera_root=False), all_terms, size=size); T6("a mirrored scene is the mirrored picture", lambda: alike(p2, lambda x: x[:, ::-1]))
    p3 = raw(6, scene("swapped", swap=(2, 0, 1)), all_terms, size=size); T6("colours swapped everywhere are swapped in the picture", lambda: alike(p3, lambda x: x[..., [2, 0, 1]] if x.ndim == 3 else x))
    p4 = raw(6, scene("strongest", power=3), all_terms, size=size); T6("three times the light", lambda: alike(p4, k=3, keys=("diffuse", "specular"))); T6("given-off light does not care", lambda: alike(p4, keys=("emit",)))
    alone = [raw(6, scene(f"alone{i}", parts=(i,)), all_terms, size=size) for i in range(3)]
    for key in ("diffuse", "specular"):
        T6(f"three lights add up, {key}", lambda key=key: off(sum(x[key] for x in alone), a[key], 1e-5, 1e-3))
    T6("light is the sum of its terms", lambda: off((a["diffuse"] + a["specular"] + a["emit"])[a["node"] >= 0], a["light"][a["node"] >= 0], 1e-5, 1e-4), "own")
    lit = raw(6, base, all_terms, "ambient=0.25", size=size); T6("ambient adds its part of the base colour", lambda: off(lit["light"][lit["node"] >= 0], (a["light"] + 0.25 * a["base"])[lit["node"] >= 0], 1e-5, 1e-4) or off(lit["diffuse"], a["diffuse"], 1e-6), "own")

    # No light in the file: a sun of 3 lux from the eye, and 0.3 from all sides.
    dark = raw(6, ball("nolight", lambda f: None, dict(color=(0.5, 0.7, 0.9))), all_terms); given = raw(6, ball("given", sun(front, 3), dict(color=(0.5, 0.7, 0.9))), all_terms, "ambient=0.3")
    T6("without a light a sun shines from the eye", lambda: off(dark["light"], given["light"], 1e-5, 1e-3) or off(dark.mid("light"), dark.mid("diffuse") + dark.mid("specular") + 0.3 * dark.mid("base"), 1e-5), "own")
    s = ball("nolight2", lambda f: None, dict(color=(0.5, 0.7, 0.9)), eye=False); side = raw(6, s, all_terms, "eye=2,1,2 look=0,0,0"); T6("and follows the eye", lambda: off(side.mid("diffuse"), dark.mid("diffuse"), 1e-4, 2e-3), "own")
    # Unlit: the base colour, whatever shines.
    f = File(); sun(front, 50)(f); f.lamp("point", "l", translation=(0, 0, 2), intensity=90); f.eye(1.2); f.put("ball", mesh=f.shape("ball", f.paint((0.3, 0.5, 0.7), unlit=True))); s = f.finish("unlit"); u = raw(6, s, all_terms, "ambient=1"); T6("unlit ignores lamps and ambient", lambda: off(u["light"][u["node"] >= 0], [0.3, 0.5, 0.7], 1e-6))

    # Seen from behind, a double-sided card is lit by what is behind it.
    f = File(); sun(front)(f); f.put("card", rotation=quat((0, 1, 0), 180), mesh=f.shape("quad", f.paint((0.8, 0.6, 0.4), doubleSided=True))); s = f.finish("turnedcard"); p5 = seen(s, 0, front); T6("the back of a double-sided card is lit like a front", lambda: off(p5.mid("diffuse"), 0.96 * np.array([0.8, 0.6, 0.4]), 1e-4, 2e-3)); p6 = seen(s, 0, (0, 0, -1)); T6("and its other side is dark", lambda: off(both(p6), 0, 0))
    # A picture of directions, and corners that lean the same way, take the light alike.
    lean = np.array([204, 179, 230]) / 255 * 2 - 1; lean = lean / np.linalg.norm(lean); light = sun((0.3, 0.5, 0.8)); v, _, _ = mesh("quad", "out")
    f = File(); light(f); t = f.picture(np.full((1, 1, 3), [204, 179, 230], np.uint8)); f.put("card", mesh=f.shape("quad", f.paint((0.8, 0.6, 0.4), rough=0.5, normalTexture={"index": t}), TEXCOORD_0=(np.array([[0, 1], [1, 1], [1, 0], [0, 0]]), "VEC2"))); bumpy = seen(f.finish("bumpy"), 0, (0.2, 0, 1))
    leaning = seen(bench("leaning", light, [dict(color=(0.8, 0.6, 0.4), rough=0.5)], NORMAL=(np.tile(lean, (4, 1)), "VEC3")), 0, (0.2, 0, 1)); T6("bumps take the light like corners that lean", same(bumpy, leaning))

    # See-through and cut-out cards in front of each other, in every order of the file.
    layers = [("back", 0, (0.1, 0.2, 0.9, 1), "OPAQUE"), ("middle", 1, (0.9, 0.1, 0.1, 0.5), "BLEND"), ("front", 2, (0.1, 0.8, 0.2, 0.25), "BLEND"), ("gone", 3, (1, 1, 1, 0.4), "MASK")]; ground = np.array([0.2, 0.4, 0.6])
    one_, two = np.array([0.9, 0.1, 0.1]), np.array([0.1, 0.8, 0.2]); blue_ = np.array([0.1, 0.2, 0.9]); want = 0.25 * two + 0.75 * (0.5 * one_ + 0.5 * blue_)
    for k, order in enumerate(itertools.permutations(range(4))):
        if k % 3 == 0 or order[0] == 2:
            f = File()
            for i in order:
                name, z, color, mode = layers[i]; f.put(name, translation=[0, 0, z], mesh=f.shape("quad", f.paint(color, unlit=True, alphaMode=mode, alphaCutoff=0.5) if mode == "MASK" else f.paint(color, unlit=True, alphaMode=mode)))
            p = raw(6, f.finish(f"layers{k}"), "light,node,depth,base", "eye=0,0,6 look=0,0,0"); T6(f"see-through layers, file order {order}", lambda p=p: off(p.mid("light"), want, 1e-5) or off(p.mid("depth"), 4, 1e-4, what="depth") or off(p.mid("base"), two, 1e-6, what="base") or (None if p.names()[16, 16] == "front" else str(p.names()[16, 16])))
    f = File(); f.eye()
    for side_, color in ((40, one_), (-40, two)):  # two that cross: each is in front on one side
        f.put(f"leaf{side_}", rotation=quat((0, 1, 0), side_), mesh=f.shape("quad", f.paint((*color, 0.5), unlit=True, alphaMode="BLEND", doubleSided=True)))
    p7 = raw(6, f.finish("crossing"), "light", "background=0.2,0.4,0.6", (41, 21)); over = lambda x, y: 0.5 * x + 0.25 * y + 0.25 * ground
    T6("see-through cards that cross", lambda: off(p7["light"][10, 12], over(one_, two), 1e-5) or off(p7["light"][10, 28], over(two, one_), 1e-5) or off(p7["light"][10, 0], ground, 1e-6, what="background"))
    f = File(); f.eye(); sun(front)(f); f.put("wall", mesh=f.shape("quad", f.paint((0.2, 0.4, 0.6)))); f.put("glass", translation=[0, 0, 1], mesh=f.shape("quad", f.paint((0.8, 0.5, 0.1, 0.3), rough=0.5, alphaMode="BLEND", emissiveFactor=[0.1, 0.2, 0.3]))); p8 = raw(6, f.finish("glass"), all_terms)
    T6("a lit glass in front of a lit wall", lambda: off(p8.mid("light"), 0.3 * (0.96 * np.array([0.8, 0.5, 0.1]) + 0.16 + [0.1, 0.2, 0.3]) + 0.7 * (0.96 * np.array([0.2, 0.4, 0.6]) + 0.01), 1e-4, 2e-3) or off(p8.mid("diffuse"), 0.96 * np.array([0.8, 0.5, 0.1]), 1e-4, 2e-3, what="diffuse"))

    # From light to bytes: known greys and their published codes, then the whole picture against raw.
    f = File(); steps = [0, 0.001, 0.0031308, 0.01, 0.05, 0.2140411, 0.5, 0.7304608, 1]; f.eye(1)
    for i, g in enumerate(steps):
        f.put(f"g{i}", translation=[(i - 4) * 2, 0, 0], mesh=f.shape("quad", f.paint((g, g / 2, 0), unlit=True)))
    s = f.finish("steps"); size9 = (90, 10); d1, d2 = draw(6, s, "smooth=1", size9), draw(6, s, "smooth=1 exposure=2", size9); g = np.repeat(steps, 10)
    step = 1.0 if lab.run.GPU else 0.0  # the contract lets a picture of the GPU be one step of 8 bits off
    T6("light to bytes", lambda: off(d1(), np.round(255 * curve(np.stack([g, g / 2, 0 * g], 1)))[None], 0.51 + step)); T6("exposure, then clipped", lambda: off(d2(), np.round(255 * curve(np.stack([2 * g, g, 0 * g], 1)))[None], 0.51 + step)); T6("0.2140411 is 127 or 128, 0.5 is 188", lambda: off(d1()[5, [55, 65], 0], [127.5, 188], 0.51 + step))
    d3 = draw(6, base, "smooth=1 exposure=0.7", (90, 60)); T6("the picture is raw light through the curve", lambda: off(d3(), 255 * curve(0.7 * a["light"]), 0.55 + step, where=a["node"] >= 0), "own")
    fine_ = raw(6, base, "light,node", "background=0.1,0.1,0.1", (180, 120)); d4 = draw(6, base, "background=0.1,0.1,0.1", (90, 60))
    def averaged():
        four = fine_["light"].reshape(60, 2, 90, 2, 3); calm = four.max((1, 3, 4)) <= 1
        return off(d4(), 255 * curve(four.mean((1, 3))), 0.6 + step, where=calm)
    T6("each pixel is the average of four, in light and not in bytes", averaged, "own")

    # A real model in the short form, and then looked at from the other side after half a turn of both.
    folder = lab.run.ASSETS / "samples" / "Models" / "Avocado" / "glTF-Binary"; out = lab.run.TMP / "out" / "avocado6"; p = lab.run.cli("raw", "Avocado.glb", "-o", out, "--show", "diffuse,specular,emit,light,base,node", "--size", "120x80", folder=folder); fruit = lab.Shot(out, (120, 80))
    def real():
        if p.returncode:
            return p.stderr[:200]
        hit = fruit["node"] >= 0; return off((fruit["diffuse"] + fruit["specular"] + fruit["emit"] + 0.3 * fruit["base"])[hit], fruit["light"][hit], 1e-5, 1e-3) or (None if fruit["diffuse"][hit].max() > 0.1 else "dark")
    T6("a real model in the short form", real, "own")
    data = (folder / "Avocado.glb").read_bytes(); n = struct.unpack_from("<I", data, 12)[0]; j = json.loads(data[20:20 + n]); body = data[28 + n:]
    def fruit_with(name, q):
        k = json.loads(json.dumps(j)); k["extensionsUsed"] = ["KHR_lights_punctual"]; k["extensions"] = {"KHR_lights_punctual": {"lights": [{"type": "directional", "intensity": 3}, {"type": "point", "intensity": 0.02}]}}; n_ = len(k["nodes"])
        k["nodes"] += [{"name": "sun", "rotation": aim((-1, -0.4, -0.5)), "extensions": {"KHR_lights_punctual": {"light": 0}}}, {"name": "lamp", "translation": [0.05, 0.08, 0.06], "extensions": {"KHR_lights_punctual": {"light": 1}}}, {"name": "eye", "camera": 0, "translation": [0, 0.03, 0.15]}, {"name": "top", "rotation": q, "children": [*k["scenes"][0]["nodes"], n_, n_ + 1, n_ + 2]}]
        k["cameras"] = [{"type": "perspective", "perspective": {"yfov": 0.6, "znear": 0.001}}]; k["scenes"][0]["nodes"] = [n_ + 3]; del k["buffers"][0]; save(lab.run.TMP / f"{name}.glb", {x: y for x, y in k.items() if x != "buffers"}, body, "glb"); return raw(6, lab.run.Session(lab.run.TMP / f"{name}.glb"), "light,node,base,normal", size=(60, 60))
    still = fruit_with("fruit0", quat((0, 1, 0), 0)); turned = [(t, fruit_with(f"fruit{t}", quat((0, 1, 0), t))) for t in (180, 360)]
    for t, p9 in turned:
        T6(f"a real model, its lamps and the eye turned by {t}", lambda p9=p9: None if still["light"].max() > 0.1 and (np.abs(p9["light"] - still["light"]).max(2)[(p9["node"] >= 0) & (still["node"] >= 0)] > 0.01).mean() < 0.01 and ((p9["node"] >= 0) != (still["node"] >= 0)).mean() < 0.005 else "another picture")
