"""Scenes made of quads, boxes and balls: written as glTF, and the right answer for any pixel worked out from the shapes.

The answers never look at triangles. A ray is taken into the space of each shape by the inverse of its global matrix
(glTF 2.0, 3.5.3: T * R * S, parent times child) and cut with a plane, a cube or a sphere there. In that space the
front of a shape does not depend on mirrored parents, which is what glTF 3.7.4 asks for.
"""
import base64, json, struct
import numpy as np

STACKS, SLICES = 48, 96
# How far a flat triangle of a ball lies inside the true sphere, at most.
INNER = np.cos(np.hypot(np.pi / STACKS, 2 * np.pi / SLICES) / 2)


def quat(axis, degrees):
    a = np.asarray(axis, float); a /= np.linalg.norm(a); h = np.radians(degrees) / 2
    return [float(v) for v in (*(a * np.sin(h)), np.cos(h))]


def node(name, *children, t=(0, 0, 0), r=(0, 0, 0, 1), s=1, shape=None, side="out", color=(0.8, 0.8, 0.8), **more):
    """side: out is the usual single-sided surface, in is wound the other way, both is double-sided."""
    return dict(name=name, children=list(children), t=t, r=r, s=(s,) * 3 if np.isscalar(s) else s, shape=shape, side=side, color=color, **more)


def local(n):
    x, y, z, w = n["r"]
    m = np.eye(4)
    m[:3, :3] = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                          [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                          [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]) * np.array(n["s"], float)
    m[:3, 3] = n["t"]
    return m


def walk(roots, base, parent=np.eye(4)):
    """(path, node, local, global) in the order of the tree. Names have to be plain and free."""
    for n in roots:
        g = parent @ local(n); path = base + "/" + n["name"]
        yield path, n, local(n), g
        yield from walk(n["children"], path, g)


# ---- the right answer ----

def camera(kind, m, size, a):
    """Rays of a camera with global matrix m. a is the whole vertical angle in degrees, or half the height."""
    m = np.array(m, float); m[:3, :3] /= np.linalg.norm(m[:3, :3], axis=0)  # glTF 3.10: scaling is ignored
    w, h = size

    def rays(dx=0.0, dy=0.0):
        x, y = np.meshgrid((2 * (np.arange(w) + 0.5 + dx) / w - 1) * w / h, 1 - 2 * (np.arange(h) + 0.5 + dy) / h)
        flat = np.stack([x.ravel(), y.ravel()], 1)
        if kind == "ortho":
            o = np.c_[flat * a, np.zeros(len(flat))] @ m[:3, :3].T + m[:3, 3]
            return o, np.broadcast_to(-m[:3, 2], o.shape)
        d = np.c_[flat * np.tan(np.radians(a) / 2), -np.ones(len(flat))] @ m[:3, :3].T
        return np.broadcast_to(m[:3, 3], d.shape), d / np.linalg.norm(d, axis=1, keepdims=True)
    return rays


def look(eye, at):
    f = np.subtract(at, eye).astype(float); f /= np.linalg.norm(f)
    up = [0, 0, -1] if abs(f[1]) > 1 - 1e-9 else [0, 1, 0]
    r = np.cross(f, up); r /= np.linalg.norm(r)
    m = np.eye(4); m[:3, 0] = r; m[:3, 1] = np.cross(r, f); m[:3, 2] = -f; m[:3, 3] = eye
    return m


def cut(n, o, d, inner):
    """Up to two (distance, outward direction, is it seen, front?) for each ray, in the space of the shape."""
    side = n["side"]
    with np.errstate(all="ignore"):
        if n["shape"] == "quad":
            t = -o[:, 2] / d[:, 2]; p = o + t[:, None] * d
            front = (d[:, 2] < 0) == (side != "in")
            yield np.where((np.abs(p[:, :2]) <= 1).all(1), t, np.inf), np.broadcast_to([0.0, 0, 1], o.shape), front | (side == "both"), front
            return
        if n["shape"] == "box":
            a, b = (-1 - o) / d, (1 - o) / d
            lo, hi = np.fmin(a, b), np.fmax(a, b)
            t0, t1 = lo.max(1), hi.min(1); miss = t0 > t1
            n0 = -np.sign(d) * (np.arange(3) == lo.argmax(1)[:, None]); n1 = np.sign(d) * (np.arange(3) == hi.argmin(1)[:, None])
        else:
            q = INNER if inner else 1.0
            A, B, C = (d * d).sum(1), (o * d).sum(1), (o * o).sum(1) - q * q
            D = B * B - A * C; miss = D < 0; s = np.sqrt(np.where(miss, 0, D))
            t0, t1 = (-B - s) / A, (-B + s) / A
            n0, n1 = o + t0[:, None] * d, o + t1[:, None] * d
        yield np.where(miss, np.inf, t0), n0, np.full(len(o), side != "in"), np.full(len(o), side != "in")
        yield np.where(miss, np.inf, t1), n1, np.full(len(o), side != "out"), np.full(len(o), side == "in")


def trace(shapes, o, d, inner=False):
    best = np.full(len(o), np.inf); who = np.full(len(o), -1); spot = np.zeros(len(o), int)
    face = np.zeros(o.shape); normal = np.zeros(o.shape)
    for i, (_, n, _, g) in enumerate(shapes):
        if n.get("gone"):
            continue
        inv = np.linalg.inv(g); lo, ld = o @ inv[:3, :3].T + inv[:3, 3], d @ inv[:3, :3].T
        for t, out, seen, front in cut(n, lo, ld, inner):
            new = seen & (t > 1e-9) & (t < best)
            f = out[new] @ inv[:3, :3]; f /= np.linalg.norm(f, axis=1, keepdims=True)
            f *= -np.sign((f * d[new]).sum(1))[:, None]
            best[new], who[new], face[new] = t[new], i, f
            spot[new] = i * 100 + (0 if n["shape"] == "ball" else (np.round(out[new]) @ [1, 3, 9]).astype(int) + 14)
            if n.get("normal") is None:
                normal[new] = f
            else:  # one stored direction for the whole shape: it turns with the face and not towards the eye
                s = np.array(n["normal"], float) @ inv[:3, :3]
                normal[new] = np.where(front[new], 1, -1)[:, None] * s / np.linalg.norm(s)
    return best, who, spot, face, normal


def truth(shapes, rays, edge=0.02, every=False):
    """What each pixel sees, and how sure that is: a pixel counts only if a step of edge pixels to each side sees the same thing."""
    if every:
        shapes = [(p, dict(n, side="both"), l, g) for p, n, l, g in shapes]
    o, d = rays(); t, who, spot, face, normal = trace(shapes, o, d)
    near = [trace(shapes, o, d, True)] + [trace(shapes, *rays(x, y)) for x, y in ((edge, 0), (-edge, 0), (0, edge), (0, -edge))]
    sure = np.logical_and.reduce([n[2] == spot for n in near]) & np.logical_and.reduce([n[1] == who for n in near])
    hit = who >= 0; t0 = np.where(hit, t, 0); pos = np.where(hit[:, None], o + t0[:, None] * d, 0)
    with np.errstate(invalid="ignore"):
        slack = np.max([np.where(hit & sure, np.abs(n[0] - t), 0) for n in near], axis=0)
    slack = slack + 2e-5 * t0 + 1e-6 * np.maximum(np.abs(o).max(1), np.abs(pos).max(1))
    ball = np.array([n["shape"] == "ball" for _, n, _, _ in shapes] + [False])[who]
    bend = np.array([np.linalg.cond(g[:3, :3]) ** 2 for _, _, _, g in shapes] + [0])[who]
    wobble = np.max([np.linalg.norm(n[4] - normal, axis=1) for n in near], axis=0)
    return dict(depth=t, who=who, position=pos, face=face, normal=normal, sure=sure, slack=slack,
                face_slack=np.where(ball, 0.06 * bend + wobble, 1e-3), normal_slack=np.where(ball, 0.003 * bend + wobble, 1e-3))


# ---- the file ----

def mesh(shape, side):
    if shape == "quad":
        v = [[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0]]; n = [[0, 0, 1]] * 4; f = [[0, 1, 2], [0, 2, 3]]
    elif shape == "box":
        v, n, f = [], [], []
        for axis in range(3):
            for sign in (1, -1):
                w = np.eye(3)[axis] * sign; a = np.eye(3)[(axis + 1) % 3]; b = np.cross(w, a); k = len(v)
                v += [w - a - b, w + a - b, w + a + b, w - a + b]; n += [w] * 4; f += [[k, k + 1, k + 2], [k, k + 2, k + 3]]
    else:
        a, b = np.meshgrid(np.linspace(0, np.pi, STACKS + 1), np.linspace(0, 2 * np.pi, SLICES + 1), indexing="ij")
        v = n = np.stack([np.sin(a) * np.cos(b), np.cos(a), np.sin(a) * np.sin(b)], -1).reshape(-1, 3)
        i = (np.arange(STACKS)[:, None] * (SLICES + 1) + np.arange(SLICES)).ravel(); j = i + SLICES + 1
        f = np.r_[np.c_[i, i + 1, j][SLICES:], np.c_[i + 1, j + 1, j][:-SLICES]]
    v, n, f = np.array(v, float), np.array(n, float), np.array(f)
    return (v, -n, f[:, ::-1]) if side == "in" else (v, n, f)


class Gltf:
    """The JSON and the bytes of a file while it is being put together."""
    def __init__(self):
        self.j = {"asset": {"version": "2.0"}, "bufferViews": [], "accessors": []}; self.b = bytearray()

    def view(self, data, **more):
        self.b += bytes(-len(self.b) % 4)
        self.j["bufferViews"].append({"buffer": 0, "byteOffset": len(self.b), "byteLength": len(data), **more}); self.b += data
        return len(self.j["bufferViews"]) - 1

    def accessor(self, a, kind, code=5126, view=None, offset=0, bounds=False, **more):
        a = np.asarray(a, {5126: "<f4", 5121: "<u1", 5123: "<u2", 5125: "<u4"}[code])
        if view is None:
            view = self.view(a.tobytes(), **more)
        acc = {"bufferView": view, "byteOffset": offset, "componentType": code, "count": len(a), "type": kind}
        if bounds:
            acc.update(min=a.min(0).tolist(), max=a.max(0).tolist())
        self.j["accessors"].append(acc)
        return len(self.j["accessors"]) - 1

    def add(self, kind, item):
        self.j.setdefault(kind, []).append(item)
        return len(self.j[kind]) - 1

    def save(self, path, how="gltf"):
        save(path, self.j, self.b, how)


def glb(j, b):
    text = json.dumps(j).encode(); text += b" " * (-len(text) % 4); b = bytes(b) + bytes(-len(b) % 4)
    return (struct.pack("<4sII", b"glTF", 2, 12 + 8 + len(text) + 8 + len(b)) + struct.pack("<I4s", len(text), b"JSON") + text
            + struct.pack("<I4s", len(b), b"BIN\0") + b)


def save(path, j, b, how="gltf"):
    j = json.loads(json.dumps(j))
    if "buffers" not in j:
        j["buffers"] = [{"byteLength": len(b)}]
        if how == "data":
            j["buffers"][0]["uri"] = "data:application/octet-stream;base64," + base64.b64encode(b).decode()
        elif how == "gltf":  # a space in the name, written as an address wants it
            j["buffers"][0]["uri"] = path.stem + "%20data.bin"; (path.parent / (path.stem + " data.bin")).write_bytes(b)
    path.write_bytes(glb(j, b) if how == "glb" else json.dumps(j).encode())


def write(path, roots, how="gltf", index=5123, interleave=False, sparse=False, mode=4, normals=True, unlit=False, also=None, **more):
    """roots as glTF. The keywords pick between ways to say the same thing. also(file) may add to it before it is saved."""
    f = Gltf(); made = {}

    def shape(n):
        key = (n["shape"], n["side"], str(n.get("normal")), tuple(n["color"]), str(n.get("mat")), str(n.get("alpha")))
        if key in made:
            return made[key]
        v, nn, tri = mesh(n["shape"], n["side"])
        if n.get("normal") is not None:
            nn = np.tile(np.array(n["normal"], float), (len(v), 1))
        with_n = normals or n["shape"] == "ball" or n.get("normal") is not None
        idx, m = tri.ravel(), 4
        if n["shape"] == "quad" and mode != 4:
            idx, m = np.array([0, 1, 3, 2] if mode == 5 else [0, 1, 2, 3]), mode
            if n["side"] == "in":
                idx = np.array([1, 0, 2, 3] if mode == 5 else [0, 3, 2, 1])
        if index is None:
            v, nn, idx = v[idx], nn[idx], None
        attr = {}
        if interleave and with_n:
            view = f.view(np.c_[v, nn].astype("<f4").tobytes(), byteStride=24, target=34962)
            attr = {"POSITION": f.accessor(v, "VEC3", view=view, bounds=True), "NORMAL": f.accessor(nn, "VEC3", view=view, offset=12)}
        else:
            attr["POSITION"] = f.accessor(v, "VEC3", bounds=True, target=34962)
            if sparse:  # the stored corners are wrong, and the sparse part puts every second one right
                k = np.arange(0, len(v), 2); wrong = v.copy(); wrong[k] *= 0.5; acc = f.j["accessors"][-1]
                off = f.j["bufferViews"][acc["bufferView"]]["byteOffset"]; raw = wrong.astype("<f4").tobytes(); f.b[off:off + len(raw)] = raw
                acc["sparse"] = {"count": len(k), "indices": {"bufferView": f.view(k.astype("<u2").tobytes()), "componentType": 5123},
                                 "values": {"bufferView": f.view(v[k].astype("<f4").tobytes())}}
            if with_n:
                attr["NORMAL"] = f.accessor(nn, "VEC3", target=34962)
        mat = {"pbrMetallicRoughness": {"baseColorFactor": [*n["color"], n.get("alpha", (None, 1))[1]]}, "doubleSided": n["side"] == "both"}
        if n.get("mat"):
            mat["name"] = n["mat"]
        if n.get("alpha"):
            mat["alphaMode"] = n["alpha"][0]
        if unlit:
            mat["extensions"] = {"KHR_materials_unlit": {}}
        prim = {"attributes": attr, "material": f.add("materials", mat), "mode": m}
        if idx is not None:
            code = 5123 if index == 5121 and len(v) > 255 else index
            prim["indices"] = f.accessor(idx, "SCALAR", code, target=34963)
        made[key] = f.add("meshes", {"primitives": [prim]})
        return made[key]

    def put(n):
        out = {"name": n["name"]} if n["name"] is not None else {}
        i = f.add("nodes", out)
        if n.get("matrix"):
            out["matrix"] = local(n).T.ravel().tolist()
        else:
            out.update(translation=[float(v) for v in n["t"]], rotation=list(n["r"]), scale=[float(v) for v in n["s"]])
        if n["shape"]:
            out["mesh"] = shape(n)
        if n.get("camera"):
            out["camera"] = f.add("cameras", n["camera"])
        if n.get("light"):
            lights = f.j.setdefault("extensions", {}).setdefault("KHR_lights_punctual", {"lights": []})["lights"]
            lights.append({"type": n["light"]}); out["extensions"] = {"KHR_lights_punctual": {"light": len(lights) - 1}}
        kids = [put(c) for c in n["children"]]
        if kids:
            out["children"] = kids
        return i

    f.j["scenes"] = [{"nodes": [put(n) for n in roots]}]; f.j["scene"] = 0
    used = (["KHR_materials_unlit"] if unlit else []) + (["KHR_lights_punctual"] if "extensions" in f.j else [])
    if used:
        f.j["extensionsUsed"] = used
    f.j.update(more)
    if also:
        also(f)
    f.save(path, how)
    return path
