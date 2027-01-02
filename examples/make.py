# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy==2.3.5"]
# ///
"""Makes the models of this folder: uv run examples/make.py [FOLDER]. Every shape and texture here comes from a formula, and the bytes are the same each time."""
import json, struct, sys, zlib
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
TAU = 2 * np.pi
sin, cos = np.sin, np.cos


def stack(*parts):
    return np.stack(np.broadcast_arrays(*parts), -1).astype(float)


def unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


def png(pixels):
    """8 bits from 0..1. The rows are stored and not packed, since two versions of zlib may pack them differently."""
    data = np.rint(np.clip(pixels, 0, 1) * 255).astype(np.uint8)
    height, width, channels = data.shape
    part = lambda kind, body: struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
    rows = b"".join(b"\0" + row.tobytes() for row in data)
    return b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, {1: 0, 3: 2, 4: 6}[channels], 0, 0, 0)) + part(b"IDAT", zlib.compress(rows, 0)) + part(b"IEND", b"")


def pixels(width, height):
    """The middle of each pixel, from 0 to 1."""
    return np.meshgrid((np.arange(width) + 0.5) / width, (np.arange(height) + 0.5) / height)


def bumps(height, depth):
    """The normal map of a height field that repeats."""
    across = (np.roll(height, -1, 1) - np.roll(height, 1, 1)) * depth
    down = (np.roll(height, -1, 0) - np.roll(height, 1, 0)) * depth
    return unit(stack(-across, down, 1)) / 2 + 0.5


def surface(shape, columns, rows, repeat=(1, 1)):
    """A grid over shape(u, v) with u and v from 0 to 1: places, normals, uv and triangles."""
    u, v = np.meshgrid(np.linspace(0, 1, columns + 1), np.linspace(0, 1, rows + 1))
    # At the pole of a ball the grid has no direction, so the normal is taken just beside it.
    e, beside = 1e-4, np.clip(v, 1e-3, 1 - 1e-3)
    place = shape(u, v)
    normal = unit(np.cross(shape(u + e, beside) - shape(u - e, beside), shape(u, beside + e) - shape(u, beside - e)))
    a = (np.arange(rows)[:, None] * (columns + 1) + np.arange(columns)).ravel()
    b, c, d = a + 1, a + columns + 1, a + columns + 2
    faces = np.stack([a, b, d, a, d, c], 1).reshape(-1, 3)
    p = place.reshape(-1, 3)
    # Outwards is where the volume is positive.
    if np.einsum("ij,ij", p[faces[:, 0]], np.cross(p[faces[:, 1]], p[faces[:, 2]])) < 0:
        faces, normal = faces[:, ::-1], -normal
    corners = p[faces]
    faces = faces[np.linalg.norm(np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]), axis=1) > 1e-9]
    return p, normal.reshape(-1, 3), stack(u * repeat[0], v * repeat[1]).reshape(-1, 2), faces


def tube(path, radius, columns, rows, repeat=(1, 1)):
    """A round tube along path(v), radius(v) thick."""

    def shape(u, v):
        ahead = unit(path(v + 1e-4) - path(v - 1e-4))
        side = unit(np.cross(ahead, [0.12, 0.05, 1]))
        up = np.cross(side, ahead)
        return path(v) + (side * cos(TAU * u)[..., None] + up * sin(TAU * u)[..., None]) * radius(v)[..., None]

    return surface(shape, columns, rows, repeat)


def ring(radius, wide, high, columns, rows, repeat=(1, 1), corner=1.0):
    """A ring round the Y axis. A corner below 1 makes its section squarer."""
    bend = lambda x: np.sign(x) * np.abs(x) ** corner
    return surface(lambda u, v: stack((radius + wide * bend(cos(TAU * v))) * cos(TAU * u), high * bend(sin(TAU * v)), (radius + wide * bend(cos(TAU * v))) * sin(TAU * u)), columns, rows, repeat)


class Model:
    """A .glb file that is filled piece by piece."""

    def __init__(self):
        self.bytes, self.json = b"", {"asset": {"version": "2.0", "generator": "examples/make.py", "copyright": "Apache-2.0, as the repository"}, "scene": 0, "scenes": [{"nodes": []}]}

    def put(self, kind, thing):
        self.json.setdefault(kind, []).append(thing)
        return len(self.json[kind]) - 1

    def view(self, data, **more):
        self.bytes += b"\0" * (-len(self.bytes) % 4)
        self.bytes += data
        return self.put("bufferViews", {"buffer": 0, "byteOffset": len(self.bytes) - len(data), "byteLength": len(data)} | more)

    def numbers(self, values, form="<f4", target=None, limits=False, **more):
        # Rounded, so that the last bits of another processor do not show. The zero takes away the minus of -0.
        values = np.asarray(values)
        values = np.round(values, 4 if form == "<f4" else 0).astype(form) + np.array(0, form)
        kind = "MAT4" if values.ndim == 3 else {1: "SCALAR", 2: "VEC2", 3: "VEC3", 4: "VEC4"}[1 if values.ndim == 1 else values.shape[1]]
        found = {"bufferView": self.view(values.tobytes(), **({"target": target} if target else {})), "componentType": {"<f4": 5126, "<u2": 5123, "u1": 5121}[form], "count": len(values), "type": kind}
        if limits:
            flat = values.reshape(len(values), -1)
            found |= {"min": [float(x) for x in flat.min(0)], "max": [float(x) for x in flat.max(0)]}
        return self.put("accessors", found | more)

    def texture(self, image, **more):
        if "samplers" not in self.json:
            self.put("samplers", {"magFilter": 9729, "minFilter": 9987})
        source = self.put("images", {"mimeType": "image/png", "bufferView": self.view(png(image))})
        return {"index": self.put("textures", {"sampler": 0, "source": source})} | more

    def material(self, name, color=(1, 1, 1, 1), metal=0.0, rough=1.0, emit=None, picture=None, surface=None, **more):
        pbr = {"baseColorFactor": list(color), "metallicFactor": metal, "roughnessFactor": rough}
        pbr |= {"baseColorTexture": picture} if picture else {}
        pbr |= {"metallicRoughnessTexture": surface} if surface else {}
        return self.put("materials", {"name": name, "pbrMetallicRoughness": pbr} | ({"emissiveFactor": list(emit)} if emit else {}) | more)

    def shape(self, shape, joints=None, weights=None, uv=True):
        """The numbers of a shape, which several meshes may share."""
        places, normals, across, faces = shape
        has = {"POSITION": self.numbers(places, target=34962, limits=True), "NORMAL": self.numbers(normals, target=34962)}
        if uv:
            has["TEXCOORD_0"] = self.numbers(across, target=34962)
        if joints is not None:
            has |= {"JOINTS_0": self.numbers(joints, "u1", 34962), "WEIGHTS_0": self.numbers(weights, "u1", 34962, normalized=True)}
        return {"attributes": has, "indices": self.numbers(faces.ravel(), "<u2", 34963)}

    def mesh(self, name, shape, material):
        return self.put("meshes", {"name": name, "primitives": [shape | {"material": material}]})

    def node(self, name, parent=None, **more):
        number = self.put("nodes", {"name": name} | more)
        (self.json["scenes"][0]["nodes"] if parent is None else self.json["nodes"][parent].setdefault("children", [])).append(number)
        return number

    def lamps(self, lamps):
        """Lamps of its own, so that a model alone is well lit: (name, colour, power, place)."""
        self.json |= {"extensionsUsed": ["KHR_lights_punctual"], "extensions": {"KHR_lights_punctual": {"lights": []}}}
        lights = self.json["extensions"]["KHR_lights_punctual"]["lights"]
        for name, color, power, place in lamps:
            lights.append({"type": "point", "name": name, "color": list(color), "intensity": power})
            self.node(name, translation=list(place), extensions={"KHR_lights_punctual": {"light": len(lights) - 1}})

    def move(self, name, seconds, tracks, stand=False):
        """An animation: tracks are (node, what, its values at even times). The last value is the first again. With stand, a picture without the animation shows its first moment."""
        clocks, samplers, channels = {}, [], []
        for node, what, values in tracks:
            if len(values) not in clocks:
                clocks[len(values)] = self.numbers(np.linspace(0, seconds, len(values)), limits=True)
            samplers.append({"input": clocks[len(values)], "output": self.numbers(values)})
            channels.append({"sampler": len(samplers) - 1, "target": {"node": node, "path": what}})
            if stand:
                self.json["nodes"][node][what] = four(np.atleast_1d(values[0]))
        self.put("animations", {"name": name, "samplers": samplers, "channels": channels})

    def write(self, file):
        self.bytes += b"\0" * (-len(self.bytes) % 4)
        self.json["buffers"] = [{"byteLength": len(self.bytes)}]
        text = json.dumps(self.json, separators=(",", ":")).encode()
        text += b" " * (-len(text) % 4)
        whole = struct.pack("<II", len(text), 0x4E4F534A) + text + struct.pack("<II", len(self.bytes), 0x004E4942) + self.bytes
        file.write_bytes(struct.pack("<III", 0x46546C67, 2, 12 + len(whole)) + whole)
        print(f"{file.name}: {(12 + len(whole)) / 1024:.0f} KB")


def turned(axis, degrees):
    """Quaternions round one axis."""
    half = np.radians(np.asarray(degrees, float)) / 2
    return stack(*(np.asarray(axis, float)[:, None] * sin(half)), cos(half))


def knot():
    """One simple model: a knot of copper with scales, that turns in the light of its own lamps."""
    model = Model()
    u, v = pixels(40, 40)
    # Each scale is the nearer of two rows that lie over each other like tiles on a roof.
    scale = np.zeros_like(u)
    for row in range(-1, 3):
        across, along = (u + row / 2) % 1 - 0.5, v * 2 - row
        inside = 1 - (across / 0.52) ** 2 - ((along - 0.1) / 1.0) ** 2
        scale = np.where((inside > 0) & (along > -0.1), np.maximum(scale, 0.35 + 0.65 * np.clip(1 - along, 0, 1)) * np.clip(inside * 6, 0, 1) ** 0.5, scale)
    groove = np.clip(scale, 0, 1)
    copper = model.material(
        "Copper", (1, 1, 1, 1), 1.0, 1.0,
        picture=model.texture(stack(0.62 + 0.36 * groove, 0.30 + 0.30 * groove, 0.34 + 0.14 * groove)),
        surface=model.texture(stack(groove, 0.62 - 0.3 * groove, np.ones_like(u))),
        normalTexture=model.texture(bumps(groove, 1.6)),
    )
    path = lambda v: stack((2 + cos(3 * TAU * v)) * cos(2 * TAU * v), (2 + cos(3 * TAU * v)) * sin(2 * TAU * v), 1.15 * sin(3 * TAU * v)) / 3
    body = model.node("knot", mesh=model.mesh("knot", model.shape(tube(path, lambda v: 0.185 + 0 * v, 10, 108, (6, 72))), copper))
    model.lamps([("key", (1, 0.85, 0.7), 16, (1.8, 2.2, 2.6)), ("violet", (0.55, 0.25, 1), 26, (-2.6, 0.6, 1.4)), ("pink", (1, 0.2, 0.5), 16, (1.6, -2.2, 1.2)), ("blue", (0.1, 0.5, 1), 22, (0.4, 1.6, -2.2))])
    model.move("turn", 8, [(body, "rotation", turned((0, 1, 0), np.linspace(0, 360, 9)))])
    return model


def jellyfish():
    """A see-through bell that beats and arms that follow it, all moved by bones."""
    model = Model()
    clock = np.linspace(0, TAU, 9)
    root = model.node("jellyfish")
    crown, rim = model.node("crown", root), model.node("rim", root)
    beat = 0.5 - 0.5 * cos(clock - 0.35 * sin(clock))
    tracks = [
        (root, "translation", stack(0 * clock, 0.16 * sin(clock - 1.9), 0 * clock)),
        (rim, "scale", stack(1.08 - 0.26 * beat, 0.92 + 0.22 * beat, 1.08 - 0.26 * beat)),
    ]

    def bones(joints, places):
        back = np.tile(np.eye(4), (len(joints), 1, 1))
        back[:, 3, :3] = -np.array(places)
        return model.numbers(back)

    def weigh(shape, bone, share):
        """Each point goes with a bone and by its share, from 0 to 1, with the next one."""
        share = np.rint(share * 255)
        nothing = 0 * share
        return model.shape(shape, stack(np.where(share < 255, bone, 0), np.where(share > 0, bone + 1, 0), nothing, nothing), stack(255 - share, share, nothing, nothing))

    # The bell: one rib repeats 12 times round it.
    u, v = pixels(16, 48)
    rib, edge = np.exp(-(((u - 0.5) / 0.11) ** 2)), np.exp(-(((v - 0.97) / 0.05) ** 2))
    glow = np.clip(0.10 + 0.55 * rib * v**1.5 + edge, 0, 1)
    skin = model.material(
        "Bell", (1, 1, 1, 1), 0.0, 0.22, (1, 1, 1), doubleSided=True, alphaMode="BLEND",
        picture=model.texture(stack(0.55 + 0.3 * v, 0.35 + 0.1 * v, 0.98 + 0 * v, 0.20 + 0.30 * rib * v + 0.30 * edge)),
        emissiveTexture=model.texture(stack(0.55 * glow + 0.25 * edge, 0.22 * glow + 0.06 * edge, 0.9 * glow)),
    )

    def bell(u, v):
        down = v * 1.82
        wide = sin(down) * (1 + 0.03 * v**4 * cos(12 * TAU * u))
        return stack(wide * cos(TAU * u), 0.98 * cos(down) + 0.24 + 0.05 * v**6 * cos(12 * TAU * u), wide * sin(TAU * u))

    shape = surface(bell, 72, 9, (12, 1))
    low = np.clip(1 - (shape[0][:, 1] - 0.05) / 1.1, 0, 1)
    held = model.put("skins", {"joints": [crown, rim], "inverseBindMatrices": bones([crown, rim], [(0, 0, 0)] * 2)})
    model.node("bell", mesh=model.mesh("bell", weigh(shape, 0 * low, low * low * (3 - 2 * low)), skin), skin=held)

    def arms(name, shape, material, count, long, number, radius, swing, late, size):
        """The same arm several times round the bell. A wave runs down the bones of each."""
        along = np.clip(-shape[0][:, 1] / long * count - 0.5, 0, count - 1)
        mesh = model.mesh(name, weigh(shape, np.floor(along), along % 1), material)
        rest = bones(range(count), [(0, -long / count * i, 0) for i in range(count)])
        for i in range(number):
            angle = 360 * (i + 0.5) / number
            place = [round(float(x), 4) + 0.0 for x in (radius * cos(np.radians(angle)), 0, radius * sin(np.radians(angle)))]
            above = model.node(f"{name}{i}", rim, translation=place, rotation=[round(float(x), 4) + 0.0 for x in turned((0, 1, 0), [-angle])[0]], scale=[1, round(float(size(i)), 4), 1])
            chain = []
            for k in range(count):
                above = model.node(f"{k}", above, **({"translation": [0, -long / count, 0]} if k else {}))
                chain.append(above)
                tracks.append((above, "rotation", turned((0, 0, 1), (9 if k == 0 else 0) + swing * (0.6 + 0.18 * k) * sin(clock - 0.7 * k - late(i)))))
            model.node(f"{name} skin{i}", mesh=mesh, skin=model.put("skins", {"joints": chain, "inverseBindMatrices": rest}))

    # Thin arms round the rim, and four wide ones like ribbons in the middle.
    fade = pixels(1, 48)[1]
    thread = model.material("Thread", (0.5, 0.3, 0.9, 1), 0.0, 0.35, (1, 1, 1), emissiveTexture=model.texture(stack(0.95 - 0.85 * fade, 0.12 + 0.35 * fade, 0.62 + 0.38 * fade)))
    veil = model.material(
        "Veil", (1, 1, 1, 1), 0.0, 0.4, (0.9, 0.9, 0.9), doubleSided=True, alphaMode="BLEND",
        picture=model.texture(stack(0.9 + 0 * fade, 0.5 - 0.2 * fade, 0.95 + 0 * fade, 0.75 - 0.65 * fade)),
        emissiveTexture=model.texture(stack(0.95 - 0.5 * fade, 0.22 + 0 * fade, 0.55 + 0.35 * fade)),
    )
    line = tube(lambda v: stack(0 * v, -2.4 * v, 0 * v), lambda v: 0.027 - 0.020 * v, 5, 18)
    arms("thread", line, thread, 7, 2.4, 10, 0.86, 8, lambda i: 1.3 + 0.5 * sin(i * 1.7), lambda i: 1 + 0.14 * cos(i * 2.4))

    def ribbon(u, v):
        wide = (u - 0.5) * (0.42 - 0.26 * v)
        wave = 0.10 * sin(v * 19) * (2 * np.abs(u - 0.5)) ** 1.5 * np.sign(u - 0.5) + 0.05 * sin(v * 9)
        return stack(wave, 0.35 - 2.1 * v, wide)

    arms("veil", surface(ribbon, 4, 24), veil, 4, 1.75, 4, 0.2, 8, lambda i: 0.6 + 0.7 * i, lambda i: 1)

    # The heart: four loops that shine through the bell.
    heart = model.material("Heart", (0.2, 0.02, 0.1, 1), 0.0, 0.5, (1, 0.20, 0.42))
    loop = model.mesh("heart", model.shape(ring(0.19, 0.055, 0.055, 20, 7), uv=False), heart)
    for i in range(4):
        a = TAU * (i + 0.5) / 4
        lean = turned((-sin(a), 0, cos(a)), [38])[0]
        model.node(f"heart{i}", crown, mesh=loop, translation=[round(float(x), 4) for x in (0.27 * cos(a), 0.62, 0.27 * sin(a))], rotation=[round(float(x), 4) for x in lean])
    model.move("swim", 4, tracks)
    return model


def hexagons(size):
    """Two rows of six-sided tiles that repeat: how far from the edge of its tile a point is, and which of the two tiles it is in."""
    u, v = pixels(size, size)
    x, y = u, v * 3**0.5
    far, which = np.full(u.shape, -9.0), np.zeros(u.shape)
    for tile, (cx, cy) in enumerate([(0.5, 3**0.5 / 2), (0, 0), (1, 0), (0, 3**0.5), (1, 3**0.5)]):
        dx, dy = np.abs(x - cx), np.abs(y - cy)
        inside = 0.5 - np.maximum(dx, dx / 2 + dy * 3**0.5 / 2)
        far, which = np.maximum(far, inside), np.where(inside > far, min(tile, 1), which)
    return far, which


def stage():
    """What stands round the jellyfish: a floor of tiles with a tube of light round it, and two rings with marks that carry a ball each."""
    model = Model()
    far, which = hexagons(60)
    tile = np.clip(far / 0.07, 0, 1)
    height = tile * tile * (3 - 2 * tile)
    tiles = model.material(
        "Tiles", (0.30, 0.26, 0.42, 1), 1.0, 1.0,
        picture=model.texture((0.35 + 0.5 * height + 0.15 * which)[..., None]),
        surface=model.texture(stack(height, 0.75 - 0.40 * height - 0.10 * which, 0.55 * height)),
        normalTexture=model.texture(bumps(height, 1.1)),
    )
    disc = lambda u, v: stack(3.4 * v * cos(TAU * u), 0 * v, 3.4 * v * sin(TAU * u))
    places, normals, uv, faces = surface(disc, 64, 2)
    # Seen from above, whichever way the grid went. The tiles lie on the plane and do not follow the circle.
    if normals[:, 1].mean() < 0:
        faces, normals = faces[:, ::-1], -normals
    floor = model.node("floor", translation=[0, -3.3, 0], mesh=model.mesh("floor", model.shape((places, normals, stack(places[:, 0] / 0.8, places[:, 2] / (0.8 * 3**0.5)), faces)), tiles))
    steel = model.material("Steel", (0.45, 0.42, 0.55, 1), 1.0, 0.3)
    light = model.material("Light", (0.1, 0.02, 0.2, 1), 0.0, 0.5, (0.42, 0.16, 1))
    model.node("edge", floor, mesh=model.mesh("edge", model.shape(ring(3.5, 0.1, 0.09, 64, 6, corner=0.6), uv=False), steel))
    model.node("tube", floor, mesh=model.mesh("tube", model.shape(ring(3.5, 0.035, 0.035, 64, 4), uv=False), light), translation=[0, 0.1, 0])

    # The marks of a gauge, cut into the brass: every fourth is longer.
    u, v = pixels(48, 32)
    marks = np.zeros_like(u)
    for i in range(4):
        long = 0.42 if i == 0 else 0.22
        marks = np.maximum(marks, np.clip((0.035 - np.abs(u - (i + 0.5) / 4)) / 0.015, 0, 1) * (np.abs(v - 0.5) < long / 2 + 0.05))
    brass = model.material(
        "Brass", (1, 1, 1, 1), 1.0, 1.0,
        picture=model.texture(stack(0.98 - 0.7 * marks, 0.74 - 0.6 * marks, 0.42 - 0.3 * marks)),
        surface=model.texture(stack(1 - marks, 0.30 + 0.5 * marks, 1 - 0.5 * marks)),
        normalTexture=model.texture(bumps(-marks, 0.7)),
    )
    band = model.mesh("ring", model.shape(ring(1, 0.02, 0.06, 64, 10, (8, 2), 0.45)), brass)
    ball = model.shape(surface(lambda u, v: stack(sin(np.pi * v) * cos(TAU * u), cos(np.pi * v), sin(np.pi * v) * sin(TAU * u)), 24, 14), uv=False)
    pearl = model.material("Pearl", (0.95, 0.90, 1, 1), 1.0, 0.24)
    clay = model.material("Clay", (0.9, 0.22, 0.42, 1), 0.0, 0.85)
    # A quarter turn apart, so that they are never both seen from the side.
    for name, start, size, lean, body, what in [("outer", 30, 2.5, 74, 0.23, pearl), ("inner", 120, 2.0, 56, 0.19, clay)]:
        pivot = model.node(name, rotation=[round(float(x), 4) for x in turned((0, 1, 0), [start])[0]])
        wheel = model.node("ring", pivot, rotation=[round(float(x), 4) for x in turned((1, 0, 0), [lean])[0]], scale=[size] * 3, mesh=band)
        model.node("ball", wheel, translation=[1, 0, 0], scale=[round(body / size, 4)] * 3, mesh=model.mesh(f"{name} ball", ball, what))
    return model


def four(values):
    """Numbers for a node, short enough for the text of the file."""
    return [round(float(x), 4) + 0.0 for x in values]


def spins(turns):
    """The angles of whole turns, a quarter at a time, since a rotation takes the shorter way."""
    return np.linspace(0, 360 * turns, 4 * abs(turns) + 1)


def flat(triangles):
    """Triangles with an edge between each two, as paper has when it is folded."""
    corners = np.asarray(triangles, float).reshape(-1, 3, 3)
    normals = unit(np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]))
    places = corners.reshape(-1, 3)
    return places, np.repeat(normals, 3, 0), places[:, :2], np.arange(len(places)).reshape(-1, 3)


def quads(a, b, c, d):
    """Two triangles for each four corners, seen from where they go round against the clock."""
    return np.concatenate([np.stack([a, b, c], 1), np.stack([a, c, d], 1)])


def ball(wide=1.0, high=1.0, deep=1.0, columns=24, rows=14, corner=1.0):
    """A ball round the middle. A corner below 1 makes it a box with soft edges."""
    bend = lambda x: np.sign(x) * np.abs(x) ** corner
    return surface(lambda u, v: stack(wide * bend(sin(np.pi * v)) * bend(cos(TAU * u)), high * bend(cos(np.pi * v)), deep * bend(sin(np.pi * v)) * bend(sin(TAU * u))), columns, rows)


def planet():
    """A planet with bands of cloud, a ring that lets light through, and a moon."""
    model = Model()
    tilt = model.node("tilt", rotation=four(turned((0, 0, 1), [-22])[0]))
    u, v = pixels(128, 64)
    # Each wave goes round a whole number of times, so the picture has no seam.
    drift = v + 0.012 * sin(TAU * (3 * u + 2 * v)) + 0.008 * sin(TAU * (7 * u - 5 * v)) + 0.005 * sin(TAU * (13 * u + 9 * v))
    band = 0.5 + 0.28 * sin(TAU * 4.2 * drift) + 0.16 * sin(TAU * 9.7 * drift + 1) + 0.08 * sin(TAU * 21 * drift)
    storm = np.exp(-(((u - 0.3) / 0.055) ** 2) - ((v - 0.63) / 0.045) ** 2)
    steps, colors = [0, 0.35, 0.6, 0.85, 1], np.array([(0.42, 0.16, 0.20), (0.80, 0.40, 0.26), (0.94, 0.68, 0.44), (0.99, 0.88, 0.70), (1, 0.96, 0.88)])
    clouds = stack(*(np.interp(band, steps, colors[:, i]) for i in range(3)))
    clouds = clouds * (1 - storm[..., None]) + np.array([0.82, 0.22, 0.16]) * storm[..., None]
    globe = model.node("planet", tilt, mesh=model.mesh("planet", model.shape(ball(columns=48, rows=24)), model.material("Clouds", rough=0.75, picture=model.texture(clouds))))

    across = pixels(1, 96)[1]
    gaps = np.clip(np.abs(across - 0.62) / 0.03, 0, 1) * np.clip(np.minimum(across, 1 - across) / 0.05, 0, 1)
    grain = 0.66 + 0.2 * sin(across * 47) + 0.14 * sin(across * 113)
    ice = model.material("Ice", doubleSided=True, alphaMode="BLEND", picture=model.texture(stack(0.98 * grain**0.3, 0.84 * grain**0.3, 0.72 * grain**0.2, 0.9 * grain * gaps)))
    disc = lambda u, v: stack((1.35 + 0.95 * v) * cos(TAU * u), 0 * v, (1.35 + 0.95 * v) * sin(TAU * u))
    model.node("ring", tilt, mesh=model.mesh("ring", model.shape(surface(disc, 72, 1)), ice))

    orbit = model.node("orbit", rotation=four(turned((1, 0, 0), [14])[0]))
    path = model.node("path", orbit)
    model.node("moon", path, translation=[2.75, 0, 0], mesh=model.mesh("moon", model.shape(ball(0.17, 0.17, 0.17, 20, 12), uv=False), model.material("Moon", (0.62, 0.66, 0.78, 1), rough=0.9)))
    model.lamps([("sun", (1, 0.93, 0.82), 190, (-4.5, 3, 5.5)), ("night", (0.3, 0.35, 1), 60, (5, -1.5, -3.5)), ("front", (0.75, 0.55, 0.9), 14, (1.5, 0.5, 6))])
    model.move("turn", 12, [(globe, "rotation", turned((0, 1, 0), spins(1))), (path, "rotation", turned((0, 1, 0), spins(1)))])
    return model


def gears():
    """Three wheels that turn each other. Their teeth never touch, since each starts where the one before it has a gap."""
    model = Model()
    tooth = 0.11  # the pitch of a wheel is so much for each of its teeth

    def wheel(teeth, thick):
        """The teeth, the rim, five spokes and the hub."""
        pitch = tooth * teeth / 2
        angle = (np.arange(teeth)[:, None] + np.array([-0.29, -0.12, 0.12, 0.29])).ravel() * TAU / teeth
        radius = np.tile([pitch - 1.24 * tooth, pitch + 0.84 * tooth, pitch + 0.84 * tooth, pitch - 1.24 * tooth], teeth)
        out = []

        def band(outer, inner, angle, thick):
            at = lambda r, z: stack(r * cos(angle), r * sin(angle), z)
            a, b, c, d = at(outer, thick), at(inner, thick), at(outer, -thick), at(inner, -thick)
            on = lambda p: np.roll(p, -1, 0)
            out.extend([quads(b, a, on(a), on(b)), quads(c, d, on(d), on(c)), quads(a, c, on(c), on(a)), quads(d, b, on(b), on(d))])

        rim = pitch - 2.2 * tooth
        band(radius, rim, angle, thick)
        circle = np.arange(24) * TAU / 24
        band(0.26 * pitch, 0.1 * pitch, circle, thick * 1.5)
        for a in np.arange(5) * TAU / 5:
            ahead, side, up = np.array([cos(a), sin(a), 0]), np.array([-sin(a), cos(a), 0]) * 0.075 * pitch, np.array([0, 0, thick * 0.6])
            near, far = ahead * 0.22 * pitch, ahead * (rim + 0.06)
            box = [near - side, far - side, far + side, near + side]
            top, low = [p + up for p in box], [p - up for p in box]
            out.append(quads(*(np.array([p]) for p in top)))
            for i in (0, 2):
                out.append(quads(*(np.array([p]) for p in (low[i], low[i + 1], top[i + 1], top[i]))))
            out.append(quads(*(np.array([p]) for p in low[::-1])))
        return flat(np.concatenate(out))

    metal = lambda name, color, rough: model.material(name, (*color, 1), 0.85, rough)
    plate = model.material("Plate", (0.07, 0.06, 0.12, 1), 0.3, 0.55)
    # Teeth, whole turns in one loop, and in which direction from the first wheel it stands.
    wheels = [("brass", 24, 2, None, metal("Brass", (1, 0.72, 0.32), 0.34)), ("steel", 12, -4, 38, metal("Steel", (0.74, 0.78, 0.9), 0.3)), ("copper", 16, -3, 158, metal("Copper", (0.98, 0.45, 0.30), 0.34))]
    first, tracks, middles = wheels[0][1], [], []
    for name, teeth, turns, where, what in wheels:
        place, start = np.zeros(3), 0.0
        if where is not None:
            way, far = np.radians(where), tooth * (first + teeth) / 2
            place = np.array([far * cos(way), far * sin(way), 0])
            start = np.degrees(way + np.pi - TAU / teeth * (0.5 - way / (TAU / first)))
        middles.append(place)
        body = model.node(name, translation=four(place), mesh=model.mesh(name, model.shape(wheel(teeth, 0.13), uv=False), what))
        tracks.append((body, "rotation", turned((0, 0, 1), start + spins(turns))))
    knob = model.mesh("axle", model.shape(ball(0.1, 0.1, 0.24, 16, 10), uv=False), metal("Axle", (0.9, 0.9, 1), 0.25))
    for i, place in enumerate(middles):
        model.node(f"axle{i}", translation=four(place), mesh=knob)
    model.node("plate", translation=four(np.mean(middles, 0) * [0.55, 0.75, 0] + [0, 0, -0.42]), mesh=model.mesh("plate", model.shape(ball(2.75, 2.15, 0.1, 48, 16, 0.35), uv=False), plate))
    model.lamps([("key", (1, 0.9, 0.78), 34, (1.4, 3.4, 4.6)), ("violet", (0.55, 0.3, 1), 22, (-4.6, -1.6, 3.4)), ("blue", (0.2, 0.6, 1), 26, (4, -2.6, 2.8)), ("front", (1, 0.95, 0.9), 14, (-0.4, -1.2, 5))])
    model.move("turn", 16, tracks, stand=True)
    return model


def robot():
    """A small robot that waves. Each part hangs on another one, so the hand follows the arm."""
    model = Model()
    paint, dark = model.material("Paint", (0.10, 0.55, 0.62, 1), 0.1, 0.42), model.material("Dark", (0.10, 0.10, 0.16, 1), 0.4, 0.45)
    cream, glow = model.material("Cream", (0.95, 0.86, 0.70, 1), 0.0, 0.5), model.material("Glow", (0.02, 0.1, 0.1, 1), 0.0, 0.5, (0.35, 1, 0.9))
    warm = model.material("Warm", (0.2, 0.05, 0.02, 1), 0.0, 0.5, (1, 0.42, 0.16))
    shape = lambda name, what, *size, **more: model.mesh(name, model.shape(ball(*size, **more), uv=False), what)
    clock = np.linspace(0, TAU, 17)
    body = model.node("body", mesh=shape("body", paint, 0.62, 0.66, 0.46, 32, 20, corner=0.45))
    model.node("chest", body, translation=[0, 0.06, 0.43], mesh=shape("chest", cream, 0.40, 0.34, 0.06, 28, 14, corner=0.4))
    for i, what in enumerate([warm, glow, cream]):
        model.node(f"button{i}", body, translation=four([-0.2 + 0.2 * i, 0.2, 0.49]), mesh=shape(f"button{i}", what if i < 2 else dark, 0.055, 0.055, 0.03, 14, 8))
    model.node("line", body, translation=[0, -0.06, 0.48], mesh=shape("line", dark, 0.27, 0.03, 0.03, 20, 8, corner=0.5))

    neck = model.node("neck", body, translation=[0, 0.68, 0])
    model.node("collar", neck, mesh=shape("collar", dark, 0.2, 0.14, 0.2, 20, 10))
    head = model.node("head", neck, translation=[0, 0.5, 0], mesh=shape("head", cream, 0.56, 0.42, 0.44, 32, 20, corner=0.45))
    model.node("face", head, translation=[0, 0.02, 0.40], mesh=shape("face", dark, 0.44, 0.27, 0.07, 28, 14, corner=0.4))
    eye = shape("eye", glow, 0.085, 0.1, 0.04, 18, 10)
    eyes = [model.node(f"{side} eye", head, translation=[x, 0.05, 0.47], mesh=eye) for side, x in (("left", 0.19), ("right", -0.19))]
    model.node("mast", head, translation=[0, 0.5, 0], mesh=shape("mast", dark, 0.03, 0.17, 0.03, 10, 8))
    model.node("light", head, translation=[0, 0.7, 0], mesh=shape("light", warm, 0.085, 0.085, 0.085, 16, 10))

    upper, lower, hand = shape("upper arm", dark, 0.1, 0.26, 0.1, 16, 12, corner=0.7), shape("lower arm", paint, 0.13, 0.25, 0.13, 18, 12, corner=0.6), shape("hand", cream, 0.15, 0.15, 0.13, 18, 12, corner=0.8)
    joints = {}
    for side, x in (("left", 1), ("right", -1)):
        shoulder = joints[side] = model.node(f"{side} shoulder", body, translation=four([0.68 * x, 0.36, 0]), mesh=shape(f"{side} shoulder", cream, 0.16, 0.16, 0.16, 18, 10))
        model.node(f"{side} upper arm", shoulder, translation=[0, -0.28, 0], mesh=upper)
        elbow = joints[f"{side} elbow"] = model.node(f"{side} elbow", shoulder, translation=[0, -0.52, 0])
        model.node(f"{side} lower arm", elbow, translation=[0, -0.2, 0], mesh=lower)
        model.node(f"{side} hand", elbow, translation=[0, -0.5, 0], mesh=hand)
        model.node(f"{side} leg", body, translation=four([0.28 * x, -0.78, 0]), mesh=shape(f"{side} leg", dark, 0.13, 0.22, 0.13, 16, 10, corner=0.6))
        model.node(f"{side} foot", body, translation=four([0.28 * x, -1.02, 0.08]), mesh=shape(f"{side} foot", paint, 0.22, 0.12, 0.3, 22, 12, corner=0.5))
    blink = np.ones(33)
    blink[20] = 0.1
    model.lamps([("key", (1, 0.9, 0.8), 42, (2.4, 2.8, 3.6)), ("violet", (0.6, 0.35, 1), 40, (-3.2, 1, 2)), ("blue", (0.25, 0.6, 1), 26, (2.4, -0.6, -2.8)), ("front", (1, 0.95, 0.9), 9, (-0.4, 0.3, 3.4))])
    model.move("wave", 4, [
        (body, "rotation", turned((0, 0, 1), 2.5 * sin(clock))),
        (neck, "rotation", turned((0, 0, 1), -7 * sin(clock - 0.5))),
        (joints["left"], "rotation", turned((0, 0, 1), 16 + 4 * sin(clock))),
        (joints["left elbow"], "rotation", turned((1, 0, 0), -22 + 6 * sin(clock - 0.8))),
        (joints["right"], "rotation", turned((0, 0, 1), -122 + 6 * sin(clock))),
        (joints["right elbow"], "rotation", turned((0, 0, 1), -34 + 30 * sin(2 * clock))),
        *((e, "scale", stack(1, blink, 1)) for e in eyes),
    ], stand=True)
    return model


def flower():
    """A flower that opens and closes. Each petal has two forms, and the file says how much of the second one is seen at a time."""
    model = Model()

    def petal(long, wide, start, bend, cup):
        """It leaves the middle at an angle from the upright and bends further out along its way."""

        def shape(u, v):
            side, angle = 2 * u - 1, start + bend * v
            half = wide * np.clip(sin(np.pi * (0.06 + 0.93 * v) ** 0.8), 1e-3, 1) ** 0.7
            out, up = long * (cos(start) - cos(angle)) / bend, long * (sin(angle) - sin(start)) / bend
            lift = cup * half * side**2
            return stack(side * half, up + lift * sin(angle), 0.05 + out - lift * cos(angle))

        places, normals, uv, _ = surface(shape, 8, 14)
        # The front of both forms is the side to the middle of the flower. surface() turns each as it likes.
        angle = start + bend / 2
        if normals[len(normals) // 2] @ [0, sin(angle), -cos(angle)] < 0:
            normals = -normals
        return places, normals, uv

    columns, rows = 8, 14
    a = (np.arange(rows)[:, None] * (columns + 1) + np.arange(columns)).ravel()
    faces = np.stack([a, a + columns + 1, a + columns + 2, a, a + columns + 2, a + 1], 1).reshape(-1, 3)
    clock = np.linspace(0, TAU, 25)
    tracks = []
    top = model.node("flower", translation=[0, 0.9, 0], rotation=four(turned((1, 0, 0), [24])[0]))
    for ring_, (count, long, wide, closed, open_, late, low, high) in enumerate([
        (8, 1.25, 0.40, (0.10, -0.42), (1.05, 0.75), 0.0, (0.52, 0.06, 0.34), (1.00, 0.46, 0.62)),
        (7, 1.00, 0.34, (0.08, -0.50), (0.66, 0.60), 0.25, (0.72, 0.10, 0.36), (1.00, 0.60, 0.66)),
        (5, 0.74, 0.27, (0.06, -0.55), (0.30, 0.45), 0.5, (0.90, 0.24, 0.36), (1.00, 0.76, 0.66)),
    ]):
        (p0, n0, uv), (p1, n1, _) = petal(long, wide, *closed, 0.55), petal(long, wide, *open_, 0.30)
        u, v = pixels(32, 48)
        vein = 0.90 + 0.10 * np.abs(sin(TAU * 3 * (u - 0.5) * (1.3 - 0.5 * v)))
        fade = np.clip(v * 1.15, 0, 1)
        color = stack(*((l + (h - l) * fade) * vein for l, h in zip(low, high, strict=True)))
        silk = model.material(f"Petal{ring_}", rough=0.55, doubleSided=True, picture=model.texture(color))
        form = model.shape((p0, n0, uv, faces))
        form["targets"] = [{"POSITION": model.numbers(p1 - p0, target=34962, limits=True), "NORMAL": model.numbers(n1 - n0, target=34962)}]
        mesh = model.put("meshes", {"name": f"petal{ring_}", "primitives": [form | {"material": silk}], "weights": [1]})
        seen = 0.5 + 0.5 * cos(clock - late * sin(clock / 2) ** 2)
        for i in range(count):
            node = model.node(f"petal{ring_}-{i}", top, rotation=four(turned((0, 1, 0), [360 * (i + ring_ / 2) / count])[0]), mesh=mesh)
            tracks.append((node, "weights", seen))
    gold = model.material("Gold", (0.5, 0.25, 0.02, 1), 0.0, 0.6, (0.85, 0.42, 0.05))
    dust = model.mesh("dust", model.shape(ball(0.035, 0.05, 0.035, 8, 6), uv=False), gold)
    model.node("heart", top, translation=[0, 0.08, 0], mesh=model.mesh("heart", model.shape(ball(0.13, 0.11, 0.13, 16, 10), uv=False), gold))
    for i in range(18):  # as the seeds of a sunflower stand, at heights that no processor rounds another way
        far, angle = 0.11 * (i + 0.5) ** 0.5 / 18**0.5 * 1.5, i * 2.39996
        model.node(f"dust{i}", top, translation=four([far * cos(angle), 0.24002 - far * 0.5, far * sin(angle)]), mesh=dust)
    green = model.material("Green", (0.10, 0.42, 0.20, 1), 0.0, 0.6, doubleSided=True)
    stem = lambda v: stack(0.16 * sin(v * 2.6) - 0.083, -1.5 + 2.4 * v, 0.02 * sin(v * 5))
    model.node("stem", mesh=model.mesh("stem", model.shape(tube(stem, lambda v: 0.055 + 0.02 * (1 - v), 10, 20), uv=False), green))
    places, normals, uv = petal(1.05, 0.24, 0.65, 0.85, 0.4)
    leaf = model.mesh("leaf", model.shape((places, normals, uv, faces), uv=False), green)
    for name, high, angle, size in [("left leaf", -0.72, 100, 1), ("right leaf", -0.25, -75, 0.8)]:
        model.node(name, translation=[0, high, 0], rotation=four(turned((0, 1, 0), [angle])[0]), scale=[size] * 3, mesh=leaf)
    model.lamps([("sun", (1, 0.93, 0.82), 44, (2.2, 3.8, 3.2)), ("violet", (0.6, 0.35, 1), 34, (-3.2, 1.2, 2)), ("blue", (0.25, 0.6, 1), 26, (1.6, 0.6, -3.2)), ("front", (1, 0.9, 0.9), 10, (0, 0.6, 3.8))])
    model.move("bloom", 8, tracks)
    return model


def island():
    """A piece of land in the air, in flat triangles: a house with light in its windows, trees, and clouds that go round it."""
    model = Model()
    plain = lambda name, color, **more: model.material(name, (*color, 1), 0.0, 0.9, **more)
    grass, rock, wood = plain("Grass", (0.34, 0.62, 0.24)), plain("Rock", (0.44, 0.34, 0.36)), plain("Wood", (0.42, 0.26, 0.16))
    leaves = [plain("Leaves", (0.12, 0.44, 0.28)), plain("Young leaves", (0.24, 0.54, 0.26))]
    wall, roof, light = plain("Wall", (0.72, 0.64, 0.52)), plain("Roof", (0.74, 0.24, 0.18)), plain("Window", (0.3, 0.2, 0.05), emit=(1, 0.72, 0.28))
    white, water = plain("Cloud", (0.70, 0.72, 0.80)), model.material("Water", (0.10, 0.44, 0.66, 1), 0.1, 0.12)
    # Chance that is the same each time.
    chance = lambda a, b, c: (sin(a * 12.9898 + b * 78.233 + c * 37.719) * 43.5453) % 1

    def cone(rings, sides, rough=0.0, seed=1):
        """Rings of (radius, height) on top of each other, in flat triangles."""
        angle, out = np.arange(sides) * TAU / sides, []
        rows = []
        for i, (radius, high) in enumerate(rings):
            r = radius * (1 + rough * (chance(np.arange(sides), i, seed) - 0.5) * 2)
            turn = angle + (i % 2) * np.pi / sides
            rows.append(stack(r * cos(turn), high + rough * 0.4 * radius * (chance(np.arange(sides), i + 9, seed) - 0.5), r * sin(turn)))
        for i, (low, high) in enumerate(zip(rows, rows[1:], strict=False)):
            on = lambda p, by=1: np.roll(p, -by, 0)
            if i % 2 == 0:
                out += [np.stack([low, high, on(low)], 1), np.stack([on(low), high, on(high)], 1)]
            else:
                out += [np.stack([low, high, on(high)], 1), np.stack([low, on(high), on(low)], 1)]
        every = np.concatenate(out)
        corners = np.linalg.norm(np.cross(every[:, 1] - every[:, 0], every[:, 2] - every[:, 0]), axis=1)
        return flat(every[corners > 1e-7])

    put = lambda name, shape, what, parent, **more: model.node(name, parent, mesh=model.mesh(name, model.shape(shape, uv=False), what), **more)
    land = model.node("island")
    put("rock", cone([(0, -1.75), (0.34, -1.35), (0.85, -0.85), (1.35, -0.4), (1.62, -0.08)], 13, 0.16), rock, land)
    put("grass", cone([(1.55, -0.16), (1.72, -0.04), (1.50, 0.10), (0.9, 0.17), (0.4, 0.2), (0, 0.2)], 17, 0.05, 3), grass, land)
    put("pond", cone([(0.42, 0.14), (0.40, 0.215), (0, 0.215)], 11, 0.06, 5), water, land, translation=[0.55, 0, 0.72])
    pine = [[(0.30, 0.2), (0, 0.72)], [(0.24, 0.45), (0, 0.9)], [(0.17, 0.7), (0, 1.08)]]
    trunk = model.mesh("trunk", model.shape(cone([(0.06, 0), (0.05, 0.3)], 6), uv=False), wood)
    crowns = [model.mesh(f"crown{k}{i}", model.shape(cone(part, 7, 0.06, i + 3 * k), uv=False), what) for k, what in enumerate(leaves) for i, part in enumerate(pine)]
    for i, (x, z, size) in enumerate([(-1.0, 0.35, 1.0), (-1.2, -0.25, 0.8), (-0.75, -0.85, 1.15), (0.15, -1.15, 0.9), (0.95, -0.75, 1.05), (1.2, -0.1, 0.7), (-0.55, 0.95, 0.65)]):
        tree = model.node(f"tree{i}", land, translation=[x, 0.12, z], rotation=four(turned((0, 1, 0), [i * 77])[0]), scale=[size] * 3)
        model.node("trunk", tree, mesh=trunk)
        for k in range(3):
            model.node(f"crown{k}", tree, mesh=crowns[3 * (i % 2) + k])

    def block(w, h, d):
        """A box that stands on the ground."""
        x, z = np.array([-w, w, w, -w]), np.array([d, d, -d, -d])
        low, high = stack(x, 0, z), stack(x, h, z)
        return flat(np.concatenate([quads(low, np.roll(low, -1, 0), np.roll(high, -1, 0), high), quads(*(high[i : i + 1] for i in range(4)))]))

    house = model.node("house", land, translation=[-0.1, 0.17, -0.15], rotation=four(turned((0, 1, 0), [24])[0]))
    put("walls", block(0.34, 0.36, 0.26), wall, house)
    w, d, low, high = 0.41, 0.33, 0.34, 0.66
    a, b, c, e = (np.array([p], float) for p in ((-w, low, d), (w, low, d), (w, low, -d), (-w, low, -d)))
    f, g = np.array([[-w, high, 0]]), np.array([[w, high, 0]])
    put("roof", flat(np.concatenate([quads(a, b, g, f), quads(c, e, f, g), np.stack([b, c, g], 1), np.stack([e, a, f], 1), quads(a, e, c, b)])), roof, house)
    put("chimney", block(0.05, 0.26, 0.05), rock, house, translation=[0.2, 0.48, -0.1])
    pane = model.mesh("window", model.shape(block(0.065, 0.12, 0.012), uv=False), light)
    for i, x in enumerate([-0.2, 0.2]):
        model.node(f"window{i}", house, translation=[x, 0.14, 0.26], mesh=pane)
    model.node("side window", house, translation=[0.34, 0.14, 0], rotation=four(turned((0, 1, 0), [90])[0]), mesh=pane)
    put("door", block(0.06, 0.2, 0.012), wood, house, translation=[0, 0, 0.26])

    sky = model.node("sky")
    puff = model.mesh("puff", model.shape(cone([(0, -0.5), (0.8, -0.35), (1, 0), (0.75, 0.5), (0, 0.72)], 9, 0.08, 7), uv=False), white)
    for i, (angle, far, high) in enumerate([(20, 2.15, 0.95), (150, 2.3, 0.55), (265, 2.1, 1.2)]):
        cloud = model.node(f"cloud{i}", sky, translation=four([far * cos(np.radians(angle)), high, far * sin(np.radians(angle))]), rotation=four(turned((0, 1, 0), [90 - angle])[0]))
        for k, (x, y, size) in enumerate([(-0.24, 0, 0.17), (0, 0.05, 0.24), (0.25, 0.01, 0.18)]):
            model.node(f"puff{k}", cloud, translation=[x, y, 0], scale=[size, round(size * 0.75, 4), size], mesh=puff)
    model.lamps([("sun", (1, 0.90, 0.74), 84, (3.4, 4.6, 3.6)), ("sky", (0.45, 0.6, 1), 46, (-4.4, 2.4, 2)), ("below", (0.7, 0.35, 0.9), 34, (0.5, -3.4, 3)), ("lamp", (1, 0.62, 0.25), 0.14, (0.05, 0.5, 0.5))])
    model.move("float", 24, [(land, "rotation", turned((0, 1, 0), spins(1))), (land, "translation", stack(0, 0.07 * sin(np.linspace(0, 2 * TAU, 33)), 0)), (sky, "rotation", turned((0, 1, 0), spins(-1)))])
    return model


if __name__ == "__main__":
    folder = Path(sys.argv[1]) if sys.argv[1:] else HERE
    for make in (knot, jellyfish, stage, planet, gears, robot, flower, island):
        make().write(folder / f"{make.__name__}.glb")
