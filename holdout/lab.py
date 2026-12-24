"""What the checks of textures, light and motion share: a file put together by hand, and pictures that are looked at when all are made."""
import io
import numpy as np
from PIL import Image
from scenes import Gltf, mesh, quat

after = []
run = None


def use(module):
    global run
    run = module


def linear(c):
    c = np.asarray(c, float)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def curve(c):
    c = np.clip(np.asarray(c, float), 0, 1)
    return np.where(c <= 0.0031308, 12.92 * c, 1.055 * np.maximum(c, 1e-9) ** (1 / 2.4) - 0.055)


def aim(d):
    """The turn that takes -Z to d."""
    d = np.asarray(d, float) / np.linalg.norm(d); axis = np.cross([0, 0, -1], d)
    return quat(axis if np.linalg.norm(axis) > 1e-9 else (0, 1, 0), np.degrees(np.arccos(np.clip(-d[2], -1, 1))))


class File(Gltf):
    """Nodes are added one by one. The number of a node is what add gives back."""
    def __init__(self):
        super().__init__(); self.j.update(nodes=[], scenes=[{"nodes": []}], scene=0)

    def put(self, name, parent=None, **node):
        i = self.add("nodes", {"name": name, **node})
        (self.j["scenes"][0]["nodes"] if parent is None else self.j["nodes"][parent].setdefault("children", [])).append(i)
        return i

    def eye(self, half=1, **node):
        cam = self.add("cameras", {"type": "orthographic", "orthographic": {"xmag": half, "ymag": half, "znear": 0.01, "zfar": 100}})
        return self.put("eye", camera=cam, **{"translation": [0, 0, 5], **node})

    def lamp(self, kind, name="light", parent=None, spot=None, translation=None, rotation=None, scale=None, **light):
        lights = self.j.setdefault("extensions", {}).setdefault("KHR_lights_punctual", {"lights": []})["lights"]
        lights.append({"type": kind, **light, **({"spot": spot or {}} if kind == "spot" else {})})
        place = {k: list(v) for k, v in dict(translation=translation, rotation=rotation, scale=scale).items() if v is not None}
        return self.put(name, parent, extensions={"KHR_lights_punctual": {"light": len(lights) - 1}}, **place)

    def picture(self, a, sampler=None, form="PNG", uri=None, **save):
        """a is an array of bytes or a PIL picture. Gives the number of the texture."""
        im = a if isinstance(a, Image.Image) else Image.fromarray(np.asarray(a)); b = io.BytesIO(); im.save(b, form, **save)
        image = {"bufferView": self.view(b.getvalue()), "mimeType": f"image/{form.lower()}"} if uri is None else {"uri": uri(b.getvalue())}
        texture = {"source": self.add("images", image)}
        if sampler is not None:
            texture["sampler"] = self.add("samplers", sampler)
        return self.add("textures", texture)

    def paint(self, color=(1, 1, 1, 1), metal=0, rough=1, base=None, unlit=False, **more):
        pbr = {"baseColorFactor": list(color) + [1] * (4 - len(color)), "metallicFactor": metal, "roughnessFactor": rough}
        if base is not None:
            pbr["baseColorTexture"] = base
        if "mr" in more:
            pbr["metallicRoughnessTexture"] = more.pop("mr")
        return self.add("materials", {"pbrMetallicRoughness": pbr, **({"extensions": {"KHR_materials_unlit": {}}} if unlit else {}), **more})

    def form(self, material, v, tri, targets=None, weights=None, **attributes):
        """attributes: NAME=(array, kind) or NAME=(array, kind, code), codes other than float being parts of one."""
        attr = {"POSITION": self.accessor(v, "VEC3", bounds=True)}
        for name, (a, kind, *code) in attributes.items():
            if code == [5121] and kind == "VEC2":  # each corner starts at a multiple of four bytes
                attr[name] = self.accessor(a, kind, 5121, view=self.view(np.c_[a, 0 * np.asarray(a)].astype("<u1").tobytes(), byteStride=4, target=34962))
            else:
                attr[name] = self.accessor(a, kind, *code)
            if code and not name.startswith("JOINTS"):
                self.j["accessors"][-1]["normalized"] = True
        prim = {"attributes": attr, "indices": self.accessor(np.ravel(tri), "SCALAR", 5123), "material": material}
        if targets:
            prim["targets"] = [{k: self.accessor(a, "VEC3", bounds=k == "POSITION") for k, a in t.items()} for t in targets]
        return self.add("meshes", {"primitives": [prim], **({"weights": weights} if weights else {})})

    def shape(self, kind, material, side="out", **more):
        v, n, t = mesh(kind, side)
        return self.form(material, v, t, **{"NORMAL": (n, "VEC3"), **more})

    def finish(self, name, how="glb"):
        used = {k for m in self.j.get("materials", []) for k in m.get("extensions", {})} | set(self.j.get("extensions", {}))
        used |= {"KHR_texture_transform"} if "KHR_texture_transform" in str(self.j) else set()
        if used:
            self.j["extensionsUsed"] = sorted(used)
        path = run.TMP / f"{name}.{'glb' if how == 'glb' else 'gltf'}"; self.save(path, how)
        return run.Session(path)


class Shot:
    """The arrays of one raw, read when they are asked for."""
    def __init__(self, folder, size):
        self.folder, self.size = folder, size

    def __getitem__(self, key):
        a = np.load(self.folder / f"{key}.npy"); w, h = self.size
        if a.shape != ((h, w) if key in ("node", "depth", "metal", "rough") else (h, w, 3)) or a.dtype != ("<i4" if key == "node" else "<f4"):
            raise ValueError(f"{key} is {a.dtype} {a.shape}")
        return a.astype(float)

    def mid(self, key):
        return self[key][self.size[1] // 2, self.size[0] // 2]

    def names(self):
        nodes = [p.split("/")[-1] for p in run.json.loads((self.folder / "nodes.json").read_text())] + [None]
        return np.array(nodes, object)[self["node"].astype(int)]


def fine(answer):
    return None if answer == {"ok": True} else str(answer)[:200]


def raw(intent, s, show, options="", size=(33, 33), name=""):
    out = s.dir / f"raw{next(s.n)}"
    s.ask(f"raw {out} show={show} size={size[0]}x{size[1]} {options}", intent, "own", f"raw answers {name or options}", fine)
    return Shot(out, size)


def draw(intent, s, options="", size=(33, 33)):
    out = s.dir / f"draw{next(s.n)}.png"
    s.ask(f"draw {out} size={size[0]}x{size[1]} {options}", intent, "own", f"draw answers {options}", fine)
    return lambda: np.asarray(Image.open(out).convert("RGB"), float)


def test(intent, source, name, check):
    after.append((intent, source, name, check))


def off(got, want, slack=1e-3, part=0.0, where=None, what=""):
    """What is wrong, if a number is further away than slack, or than that part of the larger one."""
    got, want = np.asarray(got, float), np.asarray(want, float); got, want = np.broadcast_arrays(got, want)
    bad = ~(np.abs(got - want) <= slack + part * np.abs(want))
    if where is not None:
        if not where.any():
            return "nothing to look at"
        bad = bad & (where if bad.ndim == where.ndim else where[..., None])
    if bad.any():
        i = tuple(int(v) for v in np.argwhere(bad)[0])
        return f"{what} {bad.sum()} of {bad.size} numbers wrong, first at {i}: {got[i]:.6g}, not {want[i]:.6g}"
