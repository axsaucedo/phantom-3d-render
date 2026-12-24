"""`e3d check` against the live Khronos validator, over whole models changed in one place: a property, a number in the binary data,
a reference from one object to another, an object that nothing uses, or a byte at the start of the file. Text and binary take turns.
"""
import base64, copy, json, random, shutil, struct
from collections import Counter

from live import ODD, agree, blender, change, judged
from tool import ASSETS, TMP

SEED, CASES = 20261224, 1000
MODELS = ["SimpleSkin", "RiggedSimple", "AnimatedMorphCube", "MorphPrimitivesTest", "SimpleSparseAccessor", "InterpolationTest", "TextureSettingsTest", "TextureTransformTest", "PointLightIntensityTest", "Cameras", "MultipleScenes", "MeshPrimitiveModes", "VertexColorTest"]
# These make one file that has everything: skins, morph targets, sparse data, textures, cameras, lights and animations.
TOGETHER = ["SimpleSkin", "AnimatedMorphCube", "SimpleSparseAccessor", "BoxTextured", "InterpolationTest", "PointLightIntensityTest", "Cameras", "RiggedSimple"]

TO = {"bufferView": "bufferViews", "buffer": "buffers", "mesh": "meshes", "skin": "skins", "camera": "cameras", "node": "nodes", "skeleton": "nodes", "children": "nodes", "nodes": "nodes", "joints": "nodes"}
TO |= {"material": "materials", "source": "images", "index": "textures", "attributes": "accessors", "targets": "accessors", "indices": "accessors", "inverseBindMatrices": "accessors", "input": "accessors", "output": "accessors", "light": "lights", "scene": "scenes"}
CODES = {5120: "b", 5121: "B", 5122: "h", 5123: "H", 5125: "I", 5126: "f"}
WIDTHS = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT2": 4, "MAT3": 9, "MAT4": 16}


def references(value, key="", top="", samplers=0):
    """Every index in a document: what holds it, its key there, the list it points into, and how long an animation's own list is."""
    for k, below in value.items() if isinstance(value, dict) else enumerate(value):
        name = k if isinstance(k, str) and key not in ("attributes", "targets") else key
        first = top or k
        if isinstance(below, (dict, list)):
            if name not in ("extras", "asset"):
                yield from references(below, name, first, len(below.get("samplers", ())) if first == "animations" and isinstance(below, dict) and "samplers" in below else samplers)
        elif type(below) is int:
            if name == "sampler":
                yield value, k, "samplers" if first == "textures" else samplers
            elif name in TO and not (name == "nodes" and first == "nodes"):
                yield value, k, TO[name]


def pool(tree, name):
    return tree.get("extensions", {}).get("KHR_lights_punctual", {}).get("lights", []) if name == "lights" else tree.get(name, [])


def load(file):
    """A document and its data, with all of it in one buffer. Every second image comes from the buffer too."""
    tree, blob, starts = json.loads(file.read_text()), b"", []
    read = lambda uri: base64.b64decode(uri.split(",")[1]) if uri.startswith("data:") else (file.parent / uri.replace("%20", " ")).read_bytes()
    for buffer in tree.get("buffers", []):
        starts.append(len(blob))
        blob += read(buffer["uri"]) + b"\0" * (-buffer["byteLength"] % 4)
    for view in tree.get("bufferViews", []):
        view.update(byteOffset=view.get("byteOffset", 0) + starts[view["buffer"]], buffer=0)
    for i, image in enumerate(tree.get("images", [])):
        data = read(image.pop("uri"))
        image["mimeType"] = "image/png" if data[:2] == b"\x89P" else "image/jpeg"
        if i % 2:
            image["uri"] = f"data:{image['mimeType']};base64," + base64.b64encode(data).decode()
        else:
            tree.setdefault("bufferViews", []).append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(data)})
            image["bufferView"] = len(tree["bufferViews"]) - 1
            blob += data + b"\0" * (-len(data) % 4)
    if blob:
        tree["buffers"] = [{"byteLength": len(blob)}]
    return tree, blob


def together(parts):
    """Several documents in one."""
    whole, blob = {"asset": {"version": "2.0"}, "scene": 0}, b""
    for tree, data in parts:
        tree = copy.deepcopy(tree)
        for holder, key, name in list(references(tree)):
            if isinstance(name, str) and name != "buffers":
                holder[key] += len(pool(whole, name))
        for view in tree.get("bufferViews", []):
            view["byteOffset"] = view.get("byteOffset", 0) + len(blob)
        blob += data
        for name, things in tree.items():
            if isinstance(things, list) and name != "buffers":
                whole.setdefault(name, []).extend(t for t in things if name not in ("extensionsUsed", "extensionsRequired") or t not in whole[name])
        if lights := pool(tree, "lights"):
            whole.setdefault("extensions", {"KHR_lights_punctual": {"lights": []}})["KHR_lights_punctual"]["lights"] += lights
    return whole | {"buffers": [{"byteLength": len(blob)}]}, blob


def pack(tree, blob, binary):
    if not binary:
        if blob and isinstance(tree.get("buffers"), list) and tree["buffers"] and isinstance(tree["buffers"][0], dict):
            tree = tree | {"buffers": [tree["buffers"][0] | {"uri": "data:application/octet-stream;base64," + base64.b64encode(blob).decode()}, *tree["buffers"][1:]]}
        return json.dumps(tree).encode()
    text = json.dumps(tree).encode()
    text += b" " * (-len(text) % 4)
    chunks = struct.pack("<I4s", len(text), b"JSON") + text + (struct.pack("<I4s", len(blob), b"BIN\0") + blob if blob else b"")
    return struct.pack("<4sII", b"glTF", 2, 12 + len(chunks)) + chunks


def a_number(rng, tree, blob):
    """Changes one number of an accessor, of its sparse indices, or one byte near the start of an image."""
    images = [i for i in tree.get("images", []) if "bufferView" in i]
    if images and rng.randrange(6) == 0:
        at = tree["bufferViews"][rng.choice(images)["bufferView"]]["byteOffset"] + rng.randrange(48)
        blob[at] = rng.choice([0, 255, blob[at] ^ 1, rng.randrange(256)])
        return f"image byte {at}"
    accessors = [(i, a) for i, a in enumerate(tree["accessors"]) if "bufferView" in a or "sparse" in a]
    # Vertices do not crowd out the rest: first the kind of use is chosen.
    uses = {}
    for holder, key, name in references(tree):
        if name == "accessors" and any(i == holder[key] for i, _ in accessors):
            uses.setdefault(key, []).append(holder[key])
    n = rng.choice(uses[rng.choice(list(uses))])
    accessor = tree["accessors"][n]
    form, width, count, part = CODES[accessor["componentType"]], WIDTHS[accessor["type"]], accessor["count"], accessor
    if "sparse" in accessor and ("bufferView" not in accessor or rng.randrange(2)):
        count, part = accessor["sparse"]["count"], accessor["sparse"]["values"]
        if rng.randrange(2):
            part, form, width = accessor["sparse"]["indices"], CODES[accessor["sparse"]["indices"]["componentType"]], 1
    view = tree["bufferViews"][part["bufferView"]]
    size = struct.calcsize(form)
    element, c = rng.choice([0, 1 % count, count - 1, rng.randrange(count)]), rng.randrange(width)
    at = view.get("byteOffset", 0) + part.get("byteOffset", 0) + element * view.get("byteStride", size * width) + c * size
    (old,) = struct.unpack_from("<" + form, blob, at)
    top = 256**size // (1 if form.isupper() else 2) - 1
    new = rng.choice([float("nan"), float("inf"), -float("inf"), 0, 1, -1, -old, old + 0.001, old + 1, 0.5, 1e9, -0.0]) if form == "f" else rng.choice([0, 1, top, top - 1, min(old + 1, top), max(old - 1, 0), rng.randrange(top + 1)])
    struct.pack_into("<" + form, blob, at, new)
    return f"accessor {n} number {element}.{c} {old} -> {new}"


def a_reference(rng, tree):
    """Lets one object point to another one."""
    kinds = {}
    for one in references(tree):
        kinds.setdefault((one[1] if isinstance(one[1], str) else "", one[2]), []).append(one)
    holder, key, name = rng.choice(kinds[rng.choice(list(kinds))])
    length = name if isinstance(name, int) else len(pool(tree, name))
    old, holder[key] = holder[key], rng.randrange(length + 1)
    return f"{key} in {name} {old} -> {holder[key]}"


def an_unused(rng, tree):
    """Adds an object that nothing uses, with one property changed, or takes away what uses one."""
    if rng.randrange(3) == 0:
        holder, key, name = rng.choice(list(references(tree)))
        del holder[key]
        return f"without {key} in {name}"
    name = rng.choice([n for n, things in tree.items() if isinstance(things, list) and things and isinstance(things[0], dict)])
    thing = {name: [copy.deepcopy(rng.choice(tree[name]))]}
    what = change(rng, thing) if rng.randrange(4) else "as it is"
    tree[name] += thing.get(name) if isinstance(thing.get(name), list) else [{}]
    return f"unused {name} {what}"


def a_byte(rng, data):
    """Damages the start of a file."""
    data, at = bytearray(data), rng.choice([rng.randrange(24), rng.randrange(4)])
    how = rng.randrange(5)
    if how == 0:
        del data[at]
    elif how == 1:
        data.insert(at, rng.choice([0, 32, 10, 255, rng.randrange(256)]))
    elif how == 2:
        data[:0] = rng.choice([b"\xef\xbb\xbf", b"\xff\xfe", b" ", b"\n\t", b"\0", b"glTF"])
    else:
        data[at] = rng.choice([0, 32, 255, data[at] ^ 1, data[at] ^ 32, (data[at] + 1) % 256, rng.randrange(256)])
    return f"start {['without', 'more', 'before', 'other', 'other'][how]} {at} {bytes(data[:24])}", bytes(data)


def bases():
    folder = ASSETS / "samples/Models"
    loaded = {name: load(next((folder / name / "glTF").glob("*.gltf"))) for name in {*MODELS, *TOGETHER}}
    good = [(name, loaded[name]) for name in MODELS]
    everything = together([loaded[name] for name in TOGETHER])
    return [*good, ("Blender", load(blender(TMP / "blender")["whole, as gltf"])), *[("everything", everything)] * 6]


def changed(seed, count, good):
    rng = random.Random(seed)
    for i in range(count):
        name, (tree, blob) = good[i % len(good)]
        tree, blob, binary = copy.deepcopy(tree), bytearray(blob), rng.randrange(2) == 1
        how = rng.choice(["property", "number", "number", "reference", "reference", "unused", "byte"])
        if how == "number" and not any("bufferView" in a or "sparse" in a for a in tree.get("accessors", [])):
            how = "property"
        what = {"property": lambda: change(rng, tree), "number": lambda: a_number(rng, tree, blob), "reference": lambda: a_reference(rng, tree), "unused": lambda: an_unused(rng, tree), "byte": lambda: ""}[how]()
        data = pack(tree, bytes(blob), binary)
        if how == "byte":
            what, data = a_byte(rng, data)
        yield f"{i} {name} {'glb' if binary else 'gltf'} {what}", ".glb" if binary else ".gltf", data


def compare(seed, count, good):
    folder = TMP / f"wide-{seed}"
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    names, files = [], []
    for i, (name, form, data) in enumerate(changed(seed, count, good)):
        names.append(name)
        files.append(folder / f"{i:04}{form}")
        files[-1].write_bytes(data)
    return zip(names, agree(folder, files))


def checks():
    good = bases()
    folder = TMP / "wide-good"
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    files = []
    for name, (tree, blob) in dict(good).items():
        for form in ("gltf", "glb"):
            files.append(folder / f"{name}.{form}")
            files[-1].write_bytes(pack(tree, blob, form == "glb"))
    yield "whole models, as text and as binary: no error", "program", [(f.name, why or (f"the validator finds {list(theirs)[:2]}" if theirs else None)) for f, (theirs, why) in zip(files, agree(folder, files))]
    yield f"the same models changed in one place, seed {SEED}", "program", judged(compare(SEED, CASES, good))
