"""`e3d check` against the live Khronos validator, over files from Blender, files of our own, and good files with one property changed.

Both programs start once and take the whole list. Error codes and places have to be the same, repeats counted.
"""
import base64, copy, json, math, os, random, shutil, struct, subprocess
from collections import Counter

from tool import ASSETS, ROOT, TMP, check

BLENDER = "/Applications/Blender.app/Contents/MacOS/Blender"
SEED, CASES = 20261224, 600
# Some are odd for one property and usual for another.
ODD = [None, True, False, -1, 0, 1, 2, 3, 4, 5, 0.5, 1.5, 7, 100, 5121, 5123, 5125, 5126, 34962, 34963, 2**31, 1e10, "", "x", "SCALAR", "VEC3", "MAT4", "weights", "a b.bin", [], {}, [0], [-1], [1, 1], [0, 0, 0], [1, 2, 3, 4], ["x"], [None], [{}], [[]], {"a": 0}]


def common(nodes, joints):
    """The nodes that are above all these joints, or are the joint itself."""
    parent = {c: i for i, n in enumerate(nodes) if isinstance(n, dict) and isinstance(n.get("children"), list) for c in n["children"] if type(c) is int}
    above = []
    for joint in joints:
        above.append({joint})
        while (joint := parent.get(joint)) is not None and joint not in above[-1]:
            above[-1].add(joint)
    return set.intersection(*above)


def spec_says(file, code, at):
    """Where the validator lets a file pass that the specification does not, and e3d follows the specification. Looked at here once more.

    Joint Hierarchy (3.7.3.2): the joints of a skin have a common root. The validator forgets the joints before, once it finds none.
    Transformations (3.5): a matrix has to be decomposable to TRS. The validator only compares the largest column sums, so a move hides a skew,
    and it finds a fault in a plain scale of 34962 with a turn of 90 degrees. For a matrix the answer is whether it really has the fault.
    """
    data = file.read_bytes()
    tree = json.loads(data[20 : 20 + struct.unpack("<I", data[12:16])[0]] if file.suffix == ".glb" else data)
    if code == "NODE_MATRIX_NON_TRS":
        matrix = tree["nodes"][int(at.split("/")[2])]["matrix"]
        x, y, z = matrix[:3], matrix[4:7], matrix[8:11]
        flat = 0 in map(math.hypot, *zip(x, y, z)) or matrix[3::4] != [0, 0, 0, 1]
        return flat or any(abs(sum(p * q for p, q in zip(a, b))) > 1e-4 * math.hypot(*a) * math.hypot(*b) for a, b in ((x, y), (y, z), (x, z)))
    if code in ("SKIN_NO_COMMON_ROOT", "SKIN_SKELETON_INVALID"):
        skin = tree["skins"][int(at.split("/")[2])]
        shared = common(tree["nodes"], skin["joints"])
        return not shared or (code == "SKIN_SKELETON_INVALID" and skin["skeleton"] not in shared)
    return False


def agree(folder, files):
    """For each file, what the validator finds and how e3d differs from it: None if it does not, STOPPED if the validator itself broke."""
    (folder / "list").write_text("\n".join(map(str, files)))
    out = subprocess.run(["node", ROOT / "check/judge.cjs", ROOT / "tmp/gltf-validator/package", folder / "list"], capture_output=True, text=True, timeout=600)
    judged = [json.loads(line) for line in out.stdout.splitlines()]
    assert len(judged) == len(files), f"the validator answers for {len(judged)} of {len(files)} files: {out.stderr[:200]} (make setup fetches it)"
    ours, _ = check(files)
    assert len(ours) == len(files), f"e3d answers for {len(ours)} of {len(files)} files"
    for file, theirs, answer in zip(files, judged, ours):
        theirs, mine = Counter(map(tuple, theirs)), Counter((e["code"], e["at"]) for e in answer["errors"])
        mine = Counter({one: n for one, n in mine.items() if one in theirs or not spec_says(file, *one)})
        theirs = Counter({one: n for one, n in theirs.items() if one in mine or one[0] != "NODE_MATRIX_NON_TRS" or spec_says(file, *one)})
        parts = [f"{word} {', '.join(f'{c} at {a}' for c, a in list(some.elements())[:3])}" for word, some in (("misses", theirs - mine), ("invents", mine - theirs)) if some]
        yield theirs, "STOPPED" if any(code == "STOPPED" for code, _ in theirs) else "; ".join(parts) or None


# A bent bar with two bones, a shape key, a painted texture, a camera and a lamp, and both kinds of animation.
EXPORT = """
import bpy, sys
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.mesh.primitive_cylinder_add(vertices=12, depth=2)
bar = bpy.context.object
bpy.ops.object.mode_set(mode='EDIT'); bpy.ops.mesh.subdivide(number_cuts=2); bpy.ops.object.mode_set(mode='OBJECT')
image = bpy.data.images.new('paint', 8, 8); image.generated_type = 'COLOR_GRID'
paint = bpy.data.materials.new('paint'); paint.use_nodes = True
texture = paint.node_tree.nodes.new('ShaderNodeTexImage'); texture.image = image
paint.node_tree.links.new(texture.outputs['Color'], paint.node_tree.nodes['Principled BSDF'].inputs['Base Color'])
bar.data.materials.append(paint)
bar.shape_key_add(name='Basis'); wide = bar.shape_key_add(name='wide')
for p in wide.data: p.co.x *= 1.5
for frame, value in ((1, 0), (20, 1)): wide.value = value; wide.keyframe_insert('value', frame=frame)
bpy.ops.object.armature_add(location=(0, 0, -1)); bones = bpy.context.object
bpy.ops.object.mode_set(mode='EDIT'); bpy.ops.armature.extrude_move(TRANSFORM_OT_translate={'value': (0, 0, 1)}); bpy.ops.object.mode_set(mode='OBJECT')
bar.select_set(True); bones.select_set(True); bpy.context.view_layer.objects.active = bones
bpy.ops.object.parent_set(type='ARMATURE_AUTO')
bone = bones.pose.bones[1]; bone.rotation_mode = 'QUATERNION'
for frame, turn in ((1, (1, 0, 0, 0)), (20, (0.9238795, 0.3826834, 0, 0))): bone.rotation_quaternion = turn; bone.keyframe_insert('rotation_quaternion', frame=frame)
bpy.ops.object.camera_add(location=(0, -6, 0)); bpy.ops.object.light_add(type='SPOT', location=(2, -2, 2))
for name, form in (('bar.gltf', 'GLTF_SEPARATE'), ('bar.glb', 'GLB')):
    bpy.ops.export_scene.gltf(filepath=sys.argv[-1] + '/' + name, export_format=form, export_cameras=True, export_lights=True, export_tangents=True)
"""


def set_to(*path_and_value):
    *path, last, value = path_and_value

    def edit(tree):
        for key in path:
            tree = tree[key]
        tree[last] = value

    return edit


# What somebody does to a file by hand and gets wrong.
EDITS = {
    "a mesh number that is not there": set_to("nodes", 0, "mesh", 9),
    "a texture name misspelled": set_to("images", 0, "uri", "pain.png"),
    "a name with a space": set_to("buffers", 0, "uri", "bar%20copy.bin"),
    "one vertex more than there are": lambda t: t["accessors"][0].update(count=t["accessors"][0]["count"] + 1),
    "a wrong upper bound": lambda t: t["accessors"][0]["max"].__setitem__(0, 9),
    "a turn that is not unit length": set_to("nodes", 0, "rotation", [0, 0, 1, 1]),
    "a node under two parents": lambda t: t["scenes"][0]["nodes"].append(t["nodes"].index(next(n for n in t["nodes"] if "children" in n))) or t["nodes"].append({"children": [0]}),
    "a joint taken out": lambda t: t["skins"][0]["joints"].pop(),
    "the tangents taken out": lambda t: t["meshes"][0]["primitives"][0]["attributes"].pop("TANGENT", None),
    "the texture coordinates taken out": lambda t: t["meshes"][0]["primitives"][0]["attributes"].pop("TEXCOORD_0"),
    "a morph target taken out": lambda t: t["meshes"][0]["primitives"][0].pop("targets"),
    "times and values swapped": lambda t: t["animations"][0]["samplers"][0].update(input=t["animations"][0]["samplers"][0]["output"], output=t["animations"][0]["samplers"][0]["input"]),
    "the extension list taken out": lambda t: t.pop("extensionsUsed"),
    "the asset taken out": lambda t: t.pop("asset"),
    "indices as floats": lambda t: t["accessors"][t["meshes"][0]["primitives"][0]["indices"]].update(componentType=5126),
}


def blender(folder):
    """What Blender exports, whole, cut short, and edited by hand."""
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    out = subprocess.run([BLENDER, "--background", "--factory-startup", "--python-expr", EXPORT, "--", folder], capture_output=True, text=True, timeout=600)
    whole, glb = folder / "bar.gltf", folder / "bar.glb"
    assert whole.exists() and glb.exists(), f"Blender wrote nothing: {out.stderr[-300:]}"
    text, binary = whole.read_text(), glb.read_bytes()
    (folder / "bar copy.bin").write_bytes((folder / "bar.bin").read_bytes())
    files = {"whole, as gltf": whole, "whole, as glb": glb}
    end = 20 + struct.unpack("<I", binary[12:16])[0]
    for at in (0, 7, 12, 16, 20, end // 2, end, end + 4, end + 8, len(binary) // 2, len(binary) - 1):
        files[f"glb cut after {at} bytes"] = folder / f"cut{at}.glb"
        files[f"glb cut after {at} bytes"].write_bytes(binary[:at])
    files["gltf cut in half"] = folder / "half.gltf"
    files["gltf cut in half"].write_text(text[: len(text) // 2])
    data = (folder / "bar.bin").read_bytes()
    (folder / "short.bin").write_bytes(data[: len(data) // 2])
    picture = json.loads(text)["images"][0]["uri"]
    (folder / "short.png").write_bytes((folder / picture).read_bytes()[:60])
    for name, edit in (EDITS | {"its bin cut in half": set_to("buffers", 0, "uri", "short.bin"), "its picture cut short": set_to("images", 0, "uri", "short.png")}).items():
        tree = json.loads(text)
        edit(tree)
        files[name] = folder / f"{name.replace(' ', '-')}.gltf"
        files[name].write_text(json.dumps(tree))
    return files


def buffer(data):
    return {"byteLength": len(data), "uri": "data:application/octet-stream;base64," + base64.b64encode(data).decode()}


def sparse(at, count=4, kind=5123):
    """Numbers of which some are put in, at `at`."""
    data = struct.pack(f"<{len(at)}H", *at).ljust(8, b"\0") + struct.pack(f"<{len(at)}f", *range(len(at)))
    return {
        "buffers": [buffer(data)],
        "bufferViews": [{"buffer": 0, "byteLength": 8}, {"buffer": 0, "byteOffset": 8, "byteLength": 4 * len(at)}],
        "accessors": [{"componentType": 5126, "type": "SCALAR", "count": count, "sparse": {"count": len(at), "indices": {"bufferView": 0, "componentType": kind}, "values": {"bufferView": 1}}}],
    }


# One accessor is both the times of an animation and an attribute.
TWICE = {
    "accessors": [{"componentType": 5126, "type": "SCALAR", "count": 2, "min": [0], "max": [1]}, {"componentType": 5126, "type": "VEC3", "count": 2, "min": [0, 0, 0], "max": [1, 1, 1]}],
    "meshes": [{"primitives": [{"attributes": {"POSITION": 1, "_TIME": 0}}]}],
    "nodes": [{"mesh": 0}],
    "animations": [{"samplers": [{"input": 0, "output": 1}], "channels": [{"sampler": 0, "target": {"node": 0, "path": "scale"}}]}],
}
WEBP = b"RIFF\x1c\0\0\0WEBPVP8L\x0f\0\0\0/\xff\xc0\x1f\0\x07\x10\xfd\x8f\xfe\x07\"\xa2\xff\x01\0"

# Codes that the validator documents and its own test data for core glTF never reaches.
OWN = {
    "ACCESSOR_SPARSE_INDEX_OOB": sparse([1, 4]),
    "ACCESSOR_SPARSE_INDICES_NON_INCREASING": sparse([2, 1, 1]),
    "ARRAY_LENGTH_NOT_IN_LIST": {"nodes": [{"translation": [1, 2]}]},
    "INVALID_INDEX": {"scenes": [{"nodes": [-1]}], "nodes": [{}]},
    "INVALID_GL_VALUE": {"accessors": [{"componentType": 5123, "type": "SCALAR", "count": 1, "min": [-1]}]},
    "ACCESSOR_USAGE_OVERRIDE": TWICE,
    "NON_REQUIRED_EXTENSION": {"extensionsUsed": ["KHR_lights_punctual", "KHR_mesh_quantization"]},
    "TEXTURE_INVALID_IMAGE_MIME_TYPE": {"textures": [{"source": 0}, {"source": 1}], "images": [{"uri": "data:image/webp;base64," + base64.b64encode(WEBP).decode()}, {"bufferView": 0, "mimeType": "image/gif"}], "bufferViews": [{"buffer": 0, "byteLength": 4}], "buffers": [{"byteLength": 4}]},
    "IMAGE_NON_ENABLED_MIME_TYPE": {"images": [{"uri": "data:image/webp;base64," + base64.b64encode(WEBP).decode()}]},
}


OVERRULED = {
    "three joints under no common node": {"nodes": [{}, {}, {}], "skins": [{"joints": [0, 1, 2]}]},
    "a large scale that also turns, and is good": {"nodes": [{"matrix": [1, 0, 0, 0, 0, 0, 34962, 0, 0, -1, 0, 0, 0, 0, 0, 1]}]},
    "a skewed matrix that also moves": {"nodes": [{"matrix": [1, 0, 0, 0, -1, 1, 0, 0, 0, 0, 1, 0, 1, 2, 3, 1]}]},
}


def looped():
    """Nodes that go round, above the joints of a skin, at them and below them, and small random ones. A node has the last parent that names it."""
    def graph(children, joints, skeleton=None):
        nodes = [{"children": children[i]} if i in children else {} for i in range(7)]
        skin = {"joints": joints} | ({} if skeleton is None else {"skeleton": skeleton})
        mesh = {"primitives": [{"attributes": {"POSITION": 0, "JOINTS_0": 1, "WEIGHTS_0": 2}}]}
        kinds = [("VEC3", 5126, {"min": [0, 0, 0], "max": [0, 0, 0]}), ("VEC4", 5123, {}), ("VEC4", 5126, {})]
        accessors = [{"type": kind, "componentType": number, "count": 3} | more for kind, number, more in kinds]
        # Without a common node the validator goes on with the joints that come after, and says of a mesh what is true for those alone.
        worn = {"mesh": 0, "skin": 0} if common(nodes, joints) else {}
        return {"nodes": nodes + [worn], "skins": [skin], "meshes": [mesh], "accessors": accessors, "scene": 0, "scenes": [{"nodes": [0, 7]}]}

    yield "a joint that is its own child", graph({0: [5], 5: [6], 6: [6]}, [5, 6], 5)
    yield "the same joints the other way round", graph({0: [5], 5: [6], 6: [6]}, [6, 5], 5)
    yield "two joints that go round together", graph({0: [5], 5: [6], 6: [5]}, [5, 6], 5)
    yield "one joint in a ring and one outside it", graph({0: [1], 1: [2], 2: [3], 3: [2]}, [1, 3], 1)
    yield "a ring above both joints", graph({0: [1], 1: [2, 3], 2: [1]}, [2, 3], 1)
    yield "a ring further up", graph({0: [1], 1: [0, 2], 2: [3, 4]}, [3, 4], 2)
    yield "a ring further up, and its top as the skeleton", graph({0: [1], 1: [0, 2], 2: [3, 4]}, [3, 4], 0)
    yield "a ring below both joints", graph({0: [1, 2], 1: [3], 3: [4], 4: [3]}, [1, 2], 0)
    yield "a joint above a ring that another joint is in", graph({0: [1], 1: [2, 3], 3: [4], 4: [3]}, [2, 1, 4], 1)
    yield "each joint in a ring of its own", graph({1: [1], 2: [2]}, [1, 2], 1)
    yield "two joints whose ways meet a ring at two places", graph({1: [2, 4], 2: [3, 5], 3: [1]}, [4, 5], 3)
    rng = random.Random(SEED)
    for i in range(300):
        children = {n: sorted({rng.randrange(7) for _ in range(rng.choice((1, 1, 2)))}) for n in rng.sample(range(7), rng.randint(2, 6))}
        yield f"random {i} {children}", graph(children, rng.sample(range(7), rng.randint(1, 3)), rng.randrange(7))


def places(value, path=()):
    for key, below in value.items() if isinstance(value, dict) else enumerate(value) if isinstance(value, list) else ():
        yield (*path, key)
        yield from places(below, (*path, key))


def change(rng, tree):
    """Changes one property. Long lists do not crowd out the rest: first the kind of place is chosen, then one of its kind."""
    kinds = {}
    for path in places(tree):
        kinds.setdefault(tuple(k if isinstance(k, str) else 0 for k in path), []).append(path)
    path = rng.choice(rng.choice(list(kinds.values())))
    holder = tree
    for key in path[:-1]:
        holder = holder[key]
    old, how = holder[path[-1]], rng.randrange(6)
    if how == 0:
        del holder[path[-1]]
        new = "gone"
    elif how == 1 and type(old) in (int, float):
        new = holder[path[-1]] = old + rng.choice([-1, 1, 2, 4, 0.5])
    elif how == 2 and isinstance(old, list) and old:
        new = holder[path[-1]] = rng.choice([old[:-1], old + old[-1:], old + old])
    else:
        new = holder[path[-1]] = rng.choice(ODD)
    return f"/{'/'.join(map(str, path))} {json.dumps(new)[:40]}"


def bases():
    """Good core files of the validator's data. Their buffers and images stay where they are."""
    root = ASSETS / "validator/test/base/data"
    for report in sorted(root.glob("*/*.gltf.report.json")):
        if any(m["severity"] == 0 for m in json.loads(report.read_text())["issues"]["messages"]):
            continue
        file = report.with_name(report.name.removesuffix(".report.json"))
        tree = json.loads(file.read_text())
        for thing in [*tree.get("buffers", []), *tree.get("images", [])]:
            if "uri" in thing and (file.parent / thing["uri"][:200]).is_file():
                thing["uri"] = os.path.relpath(file.parent / thing["uri"], TMP / "live")
        yield f"{file.parent.name}/{file.stem}", tree


def changed(seed, count):
    # The longer half of the files has more to say.
    rng, good = random.Random(seed), sorted(bases(), key=lambda g: (-len(json.dumps(g[1])), g[0]))[:45]
    for i in range(count):
        name, tree = good[i % len(good)]
        tree = copy.deepcopy(tree)
        yield f"{i} {name} {change(rng, tree)}", tree


def write(folder, trees):
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    files = []
    for i, tree in enumerate(trees):
        files.append(folder / f"{i:04}.gltf")
        files[-1].write_text(json.dumps(tree))
    return files


def judged(answers):
    """Without the files on which the validator itself breaks, since nobody judges those. There may be few of them."""
    cases = [(name, why) for name, (_, why) in answers]
    left = [case for case in cases if case[1] != "STOPPED"]
    assert len(left) > 0.95 * len(cases), f"the validator broke on {len(cases) - len(left)} files"
    return left


def checks():
    files = blender(TMP / "blender")
    yield "Blender's own export, whole, cut short, edited by hand", "program", [(name, why) for name, (_, why) in zip(files, agree(TMP / "blender", list(files.values())))]

    files = write(TMP / "own", [{"asset": {"version": "2.0"}} | tree for tree in OWN.values()])
    cases = []
    for code, (theirs, why) in zip(OWN, agree(TMP / "own", files)):
        cases.append((code, why if code in {c for c, _ in theirs} else "the validator does not find it in our file"))
    yield "codes its test data never reaches", "program", cases

    # The validator only warns of such a type, and then says nothing about the numbers.
    kinds = [5120, 5122, 5126]
    files = write(TMP / "kinds", [{"asset": {"version": "2.0"}} | sparse([2, 1, 9, 9], kind=kind) for kind in kinds])
    yield "sparse indices of a type that is none for them", "program", [(str(kind), why) for kind, (_, why) in zip(kinds, agree(TMP / "kinds", files))]

    # Here the validator finds nothing, and the specification is the judge.
    names, files = list(OVERRULED), write(TMP / "spec", [{"asset": {"version": "2.0"}} | tree for tree in OVERRULED.values()])
    cases = []
    for name, file, answer in zip(names, files, check(files)[0]):
        got = [(e["code"], e["at"]) for e in answer["errors"]]
        right = not got if "good" in name else len(got) == 1 and spec_says(file, *got[0])
        cases.append((name, None if right else f"e3d finds {got}"))
    yield "where the specification overrules the validator", "spec", cases

    names, trees = zip(*looped())
    files = write(TMP / "loops", [{"asset": {"version": "2.0"}} | tree for tree in trees])
    yield "nodes that go round, and the joints of a skin", "program", judged(zip(names, agree(TMP / "loops", files)))

    names, trees = zip(*changed(SEED, CASES))
    files = write(TMP / "live", trees)
    yield f"good files with one property changed, seed {SEED}", "program", judged(zip(names, agree(TMP / "live", files)))
