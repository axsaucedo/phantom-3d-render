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

    def move(self, name, seconds, tracks):
        """An animation: tracks are (node, what, its values at even times). The last value is the first again."""
        clocks, samplers, channels = {}, [], []
        for node, what, values in tracks:
            if len(values) not in clocks:
                clocks[len(values)] = self.numbers(np.linspace(0, seconds, len(values)), limits=True)
            samplers.append({"input": clocks[len(values)], "output": self.numbers(values)})
            channels.append({"sampler": len(samplers) - 1, "target": {"node": node, "path": what}})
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
    model.json |= {"extensionsUsed": ["KHR_lights_punctual"], "extensions": {"KHR_lights_punctual": {"lights": []}}}
    lights = model.json["extensions"]["KHR_lights_punctual"]["lights"]
    for name, color, power, place in [("key", (1, 0.85, 0.7), 16, (1.8, 2.2, 2.6)), ("violet", (0.55, 0.25, 1), 26, (-2.6, 0.6, 1.4)), ("pink", (1, 0.2, 0.5), 16, (1.6, -2.2, 1.2)), ("blue", (0.1, 0.5, 1), 22, (0.4, 1.6, -2.2))]:
        lights.append({"type": "point", "name": name, "color": list(color), "intensity": power})
        model.node(name, translation=list(place), extensions={"KHR_lights_punctual": {"light": len(lights) - 1}})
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


if __name__ == "__main__":
    folder = Path(sys.argv[1]) if sys.argv[1:] else HERE
    knot().write(folder / "knot.glb")
    jellyfish().write(folder / "jellyfish.glb")
    stage().write(folder / "stage.glb")
