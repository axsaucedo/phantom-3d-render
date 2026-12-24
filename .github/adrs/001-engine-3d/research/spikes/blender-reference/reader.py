"""Reads a glTF file with numpy alone and says what each pixel sees. Written from the glTF 2.0 specification.

It is the second opinion on Blender, so it shares no code and no helper with blender_rays.py.
FAULT plants one deliberate mistake, to find out which models would notice it.
"""
import base64, json, struct
from pathlib import Path
from urllib.parse import unquote

import numpy as np

FAULT = None
# "blender" swaps in what Blender does between two rotation keys, to prove a reason. The specification says slerp.
TURN = "specification"
FAULTS = ["half_pixel", "angle", "rotation", "parent", "weights", "hidden", "mirror", "morph", "sparse", "strip"]
TYPES = {5120: "i1", 5121: "u1", 5122: "<i2", 5123: "<u2", 5125: "<u4", 5126: "<f4"}
SHAPES = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT2": 4, "MAT3": 9, "MAT4": 16}


class Gltf:
    def __init__(self, path):
        self.path = Path(path)
        raw, chunk = self.path.read_bytes(), None
        if raw[:4] == b"glTF":
            size = struct.unpack("<I", raw[12:16])[0]
            text, rest = raw[20 : 20 + size], raw[20 + size :]
            if rest:
                chunk = rest[8 : 8 + struct.unpack("<I", rest[:4])[0]]
        else:
            text = raw
        self.json = json.loads(text)
        self.buffers = []
        for b in self.json.get("buffers", []):
            uri = b.get("uri")
            if uri is None:
                self.buffers.append(chunk)
            elif uri.startswith("data:"):
                self.buffers.append(base64.b64decode(uri.split(",", 1)[1]))
            else:
                self.buffers.append((self.path.parent / unquote(uri)).read_bytes())

    def get(self, key):
        return self.json.get(key, [])

    def view(self, view, offset, kind, width, count):
        v = self.json["bufferViews"][view]
        kind = np.dtype(kind)
        stride = v.get("byteStride") or kind.itemsize * width
        start = v.get("byteOffset", 0) + offset
        return np.ndarray((count, width), kind, self.buffers[v["buffer"]], start, (stride, kind.itemsize)).copy()

    def accessor(self, i):
        a = self.json["accessors"][i]
        kind, width, count = TYPES[a["componentType"]], SHAPES[a["type"]], a["count"]
        if "bufferView" in a:
            out = self.view(a["bufferView"], a.get("byteOffset", 0), kind, width, count)
        else:
            out = np.zeros((count, width), kind)
        s = a.get("sparse")
        if s and FAULT != "sparse":
            i, v = s["indices"], s["values"]
            at = self.view(i["bufferView"], i.get("byteOffset", 0), TYPES[i["componentType"]], 1, s["count"])
            out[at[:, 0]] = self.view(v["bufferView"], v.get("byteOffset", 0), kind, width, s["count"])
        if a.get("normalized"):
            out = np.maximum(out / float(np.iinfo(out.dtype).max), -1.0)
        return out.astype(float)


def sample(times, values, how, t, path):
    """Appendix C of the specification. Rotations stored in bytes are not quite of length one, so they are always made so."""
    v = curve(times, values, how, t, path)
    return v / np.linalg.norm(v) if path == "rotation" else v


def curve(times, values, how, t, path):
    times = times[:, 0]
    cubic = how == "CUBICSPLINE"
    t = min(max(t, times[0]), times[-1])
    k = min(int(np.searchsorted(times, t, side="right")) - 1, len(times) - 1)
    values = values.reshape(len(times), 3 if cubic else 1, -1)
    here = values[k, 1 if cubic else 0]
    if k == len(times) - 1 or how == "STEP":
        return here
    dt = times[k + 1] - times[k]
    s = (t - times[k]) / dt
    if cubic:
        return ((2 * s**3 - 3 * s**2 + 1) * here + dt * (s**3 - 2 * s**2 + s) * values[k, 2]
                + (-2 * s**3 + 3 * s**2) * values[k + 1, 1] + dt * (s**3 - s**2) * values[k + 1, 0])
    after = values[k + 1, 0]
    if path != "rotation":
        return (1 - s) * here + s * after
    if TURN == "specification":
        here, after = here / np.linalg.norm(here), after / np.linalg.norm(after)
    d = here @ after
    if d < 0:
        after, d = -after, -d
    angle = np.arccos(min(d, 1.0))
    if angle < 1e-6 or TURN == "blender":
        return (1 - s) * here + s * after
    return (np.sin((1 - s) * angle) * here + np.sin(s * angle) * after) / np.sin(angle)


def local_matrix(node):
    if "matrix" in node:
        return np.array(node["matrix"], float).reshape(4, 4).T
    x, y, z, w = node.get("rotation", (0, 0, 0, 1))
    if FAULT == "rotation":
        x, y, z = -x, -y, -z
    m = np.eye(4)
    m[:3, :3] = np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ]) * np.array(node.get("scale", (1, 1, 1)), float)
    m[:3, 3] = node.get("translation", (0, 0, 0))
    return m


def split(mode, index):
    """Section 3.7.2.1: how each topology makes triangles."""
    if mode == 4:
        return index[: len(index) // 3 * 3].reshape(-1, 3)
    i = np.arange(max(len(index) - 2, 0))
    if mode == 5:
        odd = i % 2 if FAULT != "strip" else 0
        return np.stack([index[i], index[i + 1 + odd], index[i + 2 - odd]], 1)
    if mode == 6:
        return np.stack([index[i + 1], index[i + 2], index[0 * i]], 1)
    return np.empty((0, 3), int)


def pose(gltf, animation=None, time=0.0):
    """Every triangle of the default scene in the world: corners, uv, node, material, double sided."""
    nodes = [dict(n) for n in gltf.get("nodes")]
    if animation is not None:
        anim = gltf.json["animations"][animation]
        for c in anim["channels"]:
            path, at = c["target"]["path"], c["target"].get("node")
            if at is None or path not in ("translation", "rotation", "scale", "weights"):
                continue
            s = anim["samplers"][c["sampler"]]
            nodes[at][path] = sample(gltf.accessor(s["input"]), gltf.accessor(s["output"]), s.get("interpolation", "LINEAR"), time, path)
    world, seen, above = {}, [], {}

    def walk(i, parent):
        for child in nodes[i].get("children", []):
            above[child] = i
        world[i] = (np.eye(4) if FAULT == "parent" else parent) @ local_matrix(nodes[i])
        seen.append(i)
        for child in nodes[i].get("children", []):
            walk(child, world[i])

    for root in gltf.get("scenes")[gltf.json.get("scene", 0)].get("nodes", []):
        walk(root, np.eye(4))

    def line(i):
        return [i] + (line(above[i]) if i in above else [])

    parts = [(np.empty((0, 3, 3)), np.empty((0, 3, 2)), np.empty(0, int), np.empty(0, int), np.empty(0, bool))]
    for i in seen:
        node = nodes[i]
        if "mesh" not in node:
            continue
        mesh = gltf.json["meshes"][node["mesh"]]
        weights = node.get("weights", mesh.get("weights"))
        for prim in mesh["primitives"]:
            at = prim["attributes"]
            if "POSITION" not in at:
                continue
            p = gltf.accessor(at["POSITION"])
            if weights is not None and FAULT != "morph":
                for w, target in zip(weights, prim.get("targets", [])):
                    if "POSITION" in target:
                        p = p + w * gltf.accessor(target["POSITION"])
            index = gltf.accessor(prim["indices"])[:, 0].astype(int) if "indices" in prim else np.arange(len(p))
            tri = split(prim.get("mode", 4), index)
            m = world[i]
            if "skin" in node and "JOINTS_0" in at and FAULT != "weights":
                skin = gltf.json["skins"][node["skin"]]
                mats = np.stack([world[j] for j in skin["joints"]])
                if "inverseBindMatrices" in skin:
                    mats = mats @ gltf.accessor(skin["inverseBindMatrices"])[: len(mats)].reshape(-1, 4, 4).transpose(0, 2, 1)
                blend, n = np.zeros((len(p), 4, 4)), 0
                while f"JOINTS_{n}" in at:
                    j, w = gltf.accessor(at[f"JOINTS_{n}"]).astype(int), gltf.accessor(at[f"WEIGHTS_{n}"])
                    blend += np.einsum("vk,vkab->vab", w, mats[j])
                    n += 1
                p = np.einsum("vab,vb->va", blend[:, :3, :3], p) + blend[:, :3, 3]
                # With bones, the node that counts for the winding is the skeleton, or else the lowest one above all joints.
                shared = [n for n in line(skin["joints"][0]) if all(n in line(j) for j in skin["joints"])]
                root = skin.get("skeleton", shared[0] if shared else None)
                m = np.eye(4) if root is None else world[root]
            else:
                p = p @ m[:3, :3].T + m[:3, 3]
            # A negative determinant turns the winding round.
            if np.linalg.det(m[:3, :3]) < 0 and FAULT != "mirror":
                tri = tri[:, [0, 2, 1]]
            uv = gltf.accessor(at["TEXCOORD_0"]) if "TEXCOORD_0" in at else np.zeros((len(p), 2))
            material = prim.get("material", -1)
            double = material >= 0 and gltf.json["materials"][material].get("doubleSided", False)
            n = len(tri)
            parts.append((p[tri], uv[tri], np.full(n, i), np.full(n, material), np.full(n, double)))
    return tuple(np.concatenate(x) for x in zip(*parts))


def draw(triangles, camera, width, height, both_sides=False):
    """Nearest triangle for each pixel centre, by edge functions in camera space. No clipping is needed that way."""
    corners, uv, node, material, double = triangles
    eye, target, up = (np.array(camera[k], float) for k in ("eye", "target", "up"))
    forward = target - eye
    forward /= np.linalg.norm(forward)
    right = np.cross(forward, up)
    right /= np.linalg.norm(right)
    above = np.cross(right, forward)
    ty = np.tan(camera["yfov"] * (1.01 if FAULT == "angle" else 1) / 2)
    tx = ty * width / height
    half = 1.0 if FAULT == "half_pixel" else 0.5

    v = (corners - eye) @ np.stack([right, above, forward], 1)
    a, b, c = v[:, 0], v[:, 1], v[:, 2]
    edges = np.stack([np.cross(b, c), np.cross(c, a), np.cross(a, b)], 1)
    det = np.einsum("ij,ij->i", a, edges[:, 0])
    z = v[:, :, 2]
    keep = (det != 0) & (z > 0).any(1)
    if not both_sides and FAULT != "hidden":
        # Right, above and forward make a left-handed set, so a front (counter-clockwise) has a positive determinant.
        keep &= (det > 0) | double

    # The box of pixels each triangle can touch. One that reaches behind the eye may touch any.
    front = (z > 1e-9).all(1)
    size = np.array([width, height])
    with np.errstate(all="ignore"):
        at = np.stack([(v[:, :, 0] / z / tx + 1) / 2 * width, (1 - v[:, :, 1] / z / ty) / 2 * height], 2) - half
    lo = np.where(front[:, None], at.min(1), 0) - 1e-3
    hi = np.where(front[:, None], at.max(1), size) + 1e-3
    lo = np.ceil(np.clip(lo, 0, size)).astype(int)
    hi = np.floor(np.clip(hi, -1, size - 1)).astype(int)
    span = np.maximum(hi - lo + 1, 0)
    pairs = span[:, 0] * span[:, 1] * keep
    which = np.nonzero(pairs)[0]

    found = [(np.empty(0, int), np.empty(0), np.empty(0, int), np.empty((0, 3)))]
    ends = np.cumsum(pairs[which])
    start = 0
    while start < len(which):
        done = ends[start - 1] if start else 0
        stop = max(int(np.searchsorted(ends, done + 1_000_000)), start + 1)
        part = which[start:stop]
        start = stop
        tri = np.repeat(part, pairs[part])
        k = np.arange(len(tri)) - np.repeat(np.cumsum(pairs[part]) - pairs[part], pairs[part])
        ix, iy = lo[tri, 0] + k % span[tri, 0], lo[tri, 1] + k // span[tri, 0]
        ray = np.stack([(2 * (ix + half) / width - 1) * tx, (1 - 2 * (iy + half) / height) * ty, np.ones(len(ix))], 1)
        w = np.einsum("pij,pj->pi", edges[tri], ray)
        total = w.sum(1)
        with np.errstate(all="ignore"):
            t = det[tri] / total
        ok = ((w >= 0).all(1) | (w <= 0).all(1)) & (total != 0) & (t > 0)
        found.append((iy[ok] * width + ix[ok], t[ok] * np.linalg.norm(ray[ok], axis=1), tri[ok], w[ok] / total[ok, None]))
    pix, dist, tri, bary = (np.concatenate(x) for x in zip(*found))

    n = width * height
    # With repeated places numpy keeps the last value written, so far to near leaves the nearest.
    order = np.argsort(-dist, kind="stable")
    best = np.full(n, -1)
    best[pix[order]] = order
    hit = best >= 0
    won = best[hit]
    cross = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    with np.errstate(all="ignore"):
        flat = cross / np.linalg.norm(cross, axis=1, keepdims=True)
    out = dict(hit=hit, distance=np.full(n, np.inf), normal=np.zeros((n, 3)), node=np.full(n, -1),
               material=np.full(n, -1), uv=np.zeros((n, 2)), tie=np.zeros(n, bool))
    out["distance"][hit] = dist[won]
    out["normal"][hit] = flat[tri[won]]
    out["node"][hit] = node[tri[won]]
    out["material"][hit] = material[tri[won]]
    out["uv"][hit] = np.einsum("pi,pij->pj", bary[won], uv[tri[won]])
    # Two surfaces in the same place: either answer is right. It is only used to give a reason, never to pass.
    first = tri[best[pix]]
    same = dist <= out["distance"][pix] * (1 + 1e-5)
    other = (node[tri] != node[first]) | (np.einsum("ij,ij->i", flat[tri], flat[first]) < np.cos(np.radians(1)))
    out["tie"][pix[same & other]] = True
    return out
