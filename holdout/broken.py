"""One rich and right model, and many copies of it with one thing broken. What is wrong with a copy is for the validator to say."""
import copy, json, random, struct, zlib
import numpy as np
from scenes import Gltf, glb, mesh, save

GONE = object()


def png():
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 2, 2, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress((b"\0" + bytes([200, 40, 40] * 2)) * 2)) + chunk(b"IEND", b"")


def rich():
    f = Gltf(); v, n, t = mesh("box", "out"); k = len(v)
    pos, nor = f.accessor(v, "VEC3", bounds=True, target=34962), f.accessor(n, "VEC3", target=34962)
    uv = f.accessor((v[:, :2] + 1) / 2, "VEC2", target=34962); idx = f.accessor(t.ravel(), "SCALAR", 5123, target=34963)
    move = f.accessor(v * 0.1, "VEC3", bounds=True, target=34962)
    a = f.j["accessors"][move]; two = np.array([1, 5, 9])
    a["sparse"] = {"count": 3, "indices": {"bufferView": f.view(two.astype("<u2").tobytes()), "componentType": 5123}, "values": {"bufferView": f.view((v[two] * 0.1).astype("<f4").tobytes())}}
    joints = f.accessor(np.tile([0, 1, 0, 0], (k, 1)), "VEC4", 5121, target=34962); weights = f.accessor(np.tile([0.5, 0.5, 0, 0], (k, 1)), "VEC4", target=34962)
    binds = f.accessor(np.tile(np.eye(4).ravel(), (2, 1)), "MAT4")
    times = f.accessor(np.array([0, 0.5, 1.5]), "SCALAR"); f.j["accessors"][times].update(min=[0], max=[1.5])
    turns = f.accessor([[0, 0, 0, 1], [0, 1, 0, 0], [0, 0, 1, 0]], "VEC4"); steps = f.accessor([[0, 0, 0], [1, 0, 0], [1, 2, 0]], "VEC3")
    swell = f.accessor([0, 1, 0.5], "SCALAR"); image = f.view(png())
    f.j.update({
        "extensionsUsed": ["KHR_lights_punctual", "KHR_materials_unlit", "KHR_texture_transform"], "scene": 0, "scenes": [{"nodes": [0]}],
        "extensions": {"KHR_lights_punctual": {"lights": [{"type": "spot", "intensity": 3, "color": [1, 0.5, 0.2], "range": 9, "spot": {"innerConeAngle": 0.2, "outerConeAngle": 0.6}}, {"type": "directional"}]}},
        "nodes": [{"name": "top", "children": [1, 2, 3, 4, 5]}, {"name": "box", "mesh": 0, "weights": [0.25], "translation": [1, 2, 3], "rotation": [0, 0.6, 0, 0.8], "scale": [1, 2, 1]},
                  {"name": "bent", "mesh": 1, "skin": 0}, {"name": "eye", "camera": 0, "matrix": np.eye(4).ravel().tolist()},
                  {"name": "torch", "extensions": {"KHR_lights_punctual": {"light": 0}}}, {"name": "hip", "children": [6]}, {"name": "knee", "translation": [0, 1, 0]}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": pos, "NORMAL": nor, "TEXCOORD_0": uv}, "indices": idx, "material": 0, "targets": [{"POSITION": move}]}], "weights": [0]},
                   {"primitives": [{"attributes": {"POSITION": pos, "NORMAL": nor, "TEXCOORD_0": uv, "JOINTS_0": joints, "WEIGHTS_0": weights}, "indices": idx, "material": 1}]}],
        "materials": [{"name": "Paint", "pbrMetallicRoughness": {"baseColorFactor": [1, 0.5, 0.5, 1], "metallicFactor": 0.5, "roughnessFactor": 0.5,
                       "baseColorTexture": {"index": 0, "texCoord": 0, "extensions": {"KHR_texture_transform": {"offset": [0.5, 0], "rotation": 0.3, "scale": [2, 2]}}}},
                       "alphaMode": "MASK", "alphaCutoff": 0.4, "emissiveFactor": [0, 0.1, 0], "occlusionTexture": {"index": 0, "strength": 0.5}}, {"extensions": {"KHR_materials_unlit": {}}}],
        "textures": [{"source": 0, "sampler": 0}], "samplers": [{"magFilter": 9728, "minFilter": 9987, "wrapS": 33071, "wrapT": 33648}], "images": [{"bufferView": image, "mimeType": "image/png"}],
        "cameras": [{"type": "perspective", "perspective": {"yfov": 0.8, "znear": 0.1, "zfar": 50, "aspectRatio": 1.5}}, {"type": "orthographic", "orthographic": {"xmag": 2, "ymag": 2, "znear": 0.1, "zfar": 50}}],
        "skins": [{"joints": [5, 6], "skeleton": 5, "inverseBindMatrices": binds}],
        "animations": [{"name": "walk", "samplers": [{"input": times, "output": turns}, {"input": times, "output": steps, "interpolation": "STEP"}, {"input": times, "output": swell}],
                        "channels": [{"sampler": 0, "target": {"node": 5, "path": "rotation"}}, {"sampler": 1, "target": {"node": 6, "path": "translation"}}, {"sampler": 2, "target": {"node": 1, "path": "weights"}}]}]})
    return f


# place in the file, new value
CHANGES = """
asset GONE | asset.version GONE | asset.version "3.0" | asset.version 2 | asset.minVersion "2.1" | asset.version "two"
scene 4 | scene -1 | scenes.0.nodes.0 1 | scenes.0.nodes [] | scenes.0.nodes [0,0] | scenes.0.nodes [99] | scenes []
nodes.0.children [1,2,3,4,5,5] | nodes.6.children [5] | nodes.6.children [0] | nodes.6.children [6] | nodes.0.children [1,2,3,4] | nodes.1.mesh 7 | nodes.1.mesh "box" | nodes.2.skin 3 | nodes.2.skin GONE | nodes.1.skin 0 | nodes.3.camera 2
nodes.1.rotation [0,0,0,0] | nodes.1.rotation [0,1,0,1] | nodes.1.rotation [0,0,1] | nodes.1.rotation [0,0,0,2] | nodes.1.scale [1,1] | nodes.1.translation [1,2,"3"] | nodes.1.weights [1,2] | nodes.3.matrix [1,0,0,0] | nodes.3.matrix [1,1,0,0,0,1,0,0,0,0,1,0,0,0,0,1] | nodes.3.matrix [1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,2] | nodes.3.matrix [0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,1] | nodes.3.translation [1,0,0]
nodes.4.extensions.KHR_lights_punctual.light 5 | nodes.4.extensions.KHR_lights_punctual GONE | nodes.4.extensions.KHR_lights_punctual.light GONE
accessors.0.count 0 | accessors.0.count 25 | accessors.0.count 23 | accessors.0.count 100000 | accessors.0.count 2.5 | accessors.0.byteOffset 2 | accessors.0.byteOffset 4 | accessors.0.byteOffset 1000 | accessors.0.componentType 5125 | accessors.0.componentType 5123 | accessors.0.componentType 5127 | accessors.0.type "VEC2" | accessors.0.type "VEC5" | accessors.0.type GONE | accessors.0.bufferView 77 | accessors.0.bufferView GONE
accessors.0.min GONE | accessors.0.max GONE | accessors.0.max [1,1] | accessors.0.max [1,1,0.5] | accessors.0.min [-2,-1,-1] | accessors.0.normalized true | accessors.1.normalized 1 | accessors.3.componentType 5126 | accessors.3.componentType 5122 | accessors.3.count 35 | accessors.3.type "VEC3" | accessors.3.normalized true
accessors.4.sparse.count 0 | accessors.4.sparse.count 40 | accessors.4.sparse.count 4 | accessors.4.sparse.indices GONE | accessors.4.sparse.values GONE | accessors.4.sparse.indices.componentType 5126 | accessors.4.sparse.indices.componentType 5121 | accessors.4.sparse.indices.byteOffset 1 | accessors.4.sparse.indices.bufferView 60 | accessors.4.sparse.values.byteOffset 4 | accessors.4.sparse.values.bufferView 60
bufferViews.0.byteLength 0 | bufferViews.0.byteLength 280 | bufferViews.0.byteLength 9999999 | bufferViews.0.byteOffset -4 | bufferViews.0.byteOffset 9999999 | bufferViews.0.buffer 1 | bufferViews.0.byteStride 13 | bufferViews.0.byteStride 8 | bufferViews.0.byteStride 300 | bufferViews.0.byteStride 16 | bufferViews.0.target 34963 | bufferViews.0.target 1 | bufferViews.3.target 34962 | bufferViews.3.byteStride 4
meshes.0.primitives [] | meshes.0.primitives GONE | meshes.0.primitives.0.attributes GONE | meshes.0.primitives.0.attributes {} | meshes.0.primitives.0.attributes.POSITION GONE | meshes.0.primitives.0.attributes.POSITION 3 | meshes.0.primitives.0.attributes.NORMAL 2 | meshes.0.primitives.0.attributes.NORMAL 0 | meshes.0.primitives.0.attributes.TANGENT 1 | meshes.0.primitives.0.attributes.COLOR_0 2 | meshes.0.primitives.0.attributes.TEXCOORD_2 2 | meshes.0.primitives.0.attributes.HEIGHT 2 | meshes.0.primitives.0.attributes._HEIGHT 2 | meshes.0.primitives.0.attributes.TEXCOORD_0 50 | meshes.0.primitives.0.mode 7 | meshes.0.primitives.0.mode 1 | meshes.0.primitives.0.mode 0 | meshes.0.primitives.0.indices 0 | meshes.0.primitives.0.indices 55 | meshes.0.primitives.0.material 9 | meshes.0.primitives.0.targets.0.TEXCOORD_9 0 | meshes.0.primitives.0.targets.0.POSITION 5 | meshes.0.weights [0,0] | meshes.1.primitives.0.attributes.WEIGHTS_0 GONE | meshes.1.primitives.0.attributes.JOINTS_0 GONE | meshes.1.primitives.0.attributes.JOINTS_0 6
materials.0.alphaMode "SOLID" | materials.0.alphaMode "OPAQUE" | materials.0.alphaCutoff -1 | materials.0.emissiveFactor [2,0,0] | materials.0.emissiveFactor [0,0] | materials.0.doubleSided "yes" | materials.0.occlusionTexture.strength 2 | materials.0.occlusionTexture.index GONE | materials.0.pbrMetallicRoughness.baseColorFactor [1,1,1] | materials.0.pbrMetallicRoughness.baseColorFactor [1,1,1,1.5] | materials.0.pbrMetallicRoughness.metallicFactor -0.1 | materials.0.pbrMetallicRoughness.roughnessFactor "rough" | materials.0.pbrMetallicRoughness.baseColorTexture.index 3 | materials.0.pbrMetallicRoughness.baseColorTexture.texCoord 1 | materials.0.pbrMetallicRoughness.baseColorTexture.extensions.KHR_texture_transform.scale [1] | materials.0.normalTexture {"index":0}
textures.0.source 4 | textures.0.sampler 4 | samplers.0.magFilter 9987 | samplers.0.wrapS 1 | images.0.mimeType GONE | images.0.mimeType "image/jpeg" | images.0.mimeType "image/gif" | images.0.bufferView 0 | images.0.bufferView 99 | images.0.uri "a.png" | images.0 {} | images.0 {"uri":"missing.png"} | images.0 {"uri":"data:image/png;base64,AAAA"}
cameras.0.type GONE | cameras.0.type "fisheye" | cameras.0.type "orthographic" | cameras.0.perspective GONE | cameras.0.perspective.yfov 0 | cameras.0.perspective.yfov GONE | cameras.0.perspective.znear 0 | cameras.0.perspective.znear 60 | cameras.0.perspective.zfar 0.1 | cameras.0.perspective.aspectRatio 0 | cameras.0.orthographic {"xmag":1,"ymag":1,"znear":0,"zfar":1} | cameras.1.orthographic.xmag 0 | cameras.1.orthographic.ymag -1 | cameras.1.orthographic.zfar 0.05 | cameras.1.orthographic.zfar GONE
skins.0.joints [] | skins.0.joints [5,5] | skins.0.joints [5,44] | skins.0.joints [5] | skins.0.joints GONE | skins.0.skeleton 6 | skins.0.skeleton 1 | skins.0.inverseBindMatrices 0 | skins.0.inverseBindMatrices 88 | skins.0.joints [5,6,0]
animations.0.channels [] | animations.0.samplers [] | animations.0.channels.0.sampler 9 | animations.0.channels.0.target.path "spin" | animations.0.channels.0.target.path GONE | animations.0.channels.0.target.path "scale" | animations.0.channels.0.target.path "weights" | animations.0.channels.0.target.node 40 | animations.0.channels.0.target.node 3 | animations.0.channels.0.target GONE | animations.0.channels.1.target {"node":5,"path":"rotation"} | animations.0.samplers.0.interpolation "SMOOTH" | animations.0.samplers.0.interpolation "CUBICSPLINE" | animations.0.samplers.0.input 9 | animations.0.samplers.0.input GONE | animations.0.samplers.0.output 10 | animations.0.samplers.1.output 1 | animations.0.samplers.0.input 0
extensions.KHR_lights_punctual.lights [] | extensions.KHR_lights_punctual.lights.0.type "lamp" | extensions.KHR_lights_punctual.lights.0.type "point" | extensions.KHR_lights_punctual.lights.0.type GONE | extensions.KHR_lights_punctual.lights.0.color [1,1] | extensions.KHR_lights_punctual.lights.0.color [1,2,1] | extensions.KHR_lights_punctual.lights.0.intensity -1 | extensions.KHR_lights_punctual.lights.0.range 0 | extensions.KHR_lights_punctual.lights.0.spot GONE | extensions.KHR_lights_punctual.lights.0.spot.outerConeAngle 0.1 | extensions.KHR_lights_punctual.lights.0.spot.outerConeAngle 2 | extensions.KHR_lights_punctual.lights.0.spot.innerConeAngle -1
extensionsUsed ["KHR_materials_unlit","KHR_texture_transform"] | extensionsUsed [] | extensionsUsed GONE | extensionsUsed ["KHR_lights_punctual","KHR_materials_unlit","KHR_texture_transform","KHR_materials_unlit"] | extensionsRequired ["KHR_draco_mesh_compression"] | extensionsRequired [] | extensionsRequired ["KHR_materials_unlit"]
nodes {} | nodes [] | meshes 5 | accessors GONE | bufferViews GONE | materials null | nodes.0.name 5 | nodes.0.extras 5 | nodes.1.color "red"
"""

# number of the accessor, which number in it, new value: faults that are in the bytes
BYTES = [(0, 4, 9.0), (0, 7, float("nan")), (0, 3, float("inf")), (1, 5, 3.0), (2, 1, float("nan")), (3, 6, 24), (3, 6, 65535), (3, 35, 1000), (5, 4, 7), (6, 0, 0.9), (6, 1, -0.5), (7, 15, 0.0), (7, 3, 1.0),
         (8, 1, 0.0), (8, 0, -1.0), (8, 2, 0.25), (9, 3, 2.0), (9, 0, float("nan")), (10, 2, float("inf"))]


def parts(j, place):
    *way, last = [int(p) if p.isdigit() else p for p in place]
    for p in way:
        j = j[p]
    return j, last


def change(j, place, value):
    j = copy.deepcopy(j); at, last = parts(j, place)
    if value is GONE:
        del at[last]
    else:
        at[last] = value
    return j


def places(j, way=()):
    for k, v in j.items() if isinstance(j, dict) else enumerate(j) if isinstance(j, list) else ():
        yield (*way, str(k)); yield from places(v, (*way, str(k)))


def files(folder, seed=1224):
    """Writes everything and returns the paths. By turns a text file with bytes inside, one with a .bin, and a binary one."""
    folder.mkdir(parents=True, exist_ok=True); f = rich(); f.save(folder / "right-text.gltf"); f.save(folder / "right-binary.glb", "glb"); f.save(folder / "right-inside.gltf", "data")
    out = [folder / "right-text.gltf", folder / "right-binary.glb", folder / "right-inside.gltf"]

    def put(name, j, b):
        how = ("glb", "data", "gltf")[len(out) % 3]; p = folder / f"{name}.{'glb' if how == 'glb' else 'gltf'}"; save(p, j, b, how); out.append(p)

    for i, c in enumerate(c.strip() for line in CHANGES.strip().splitlines() for c in line.split(" | ")):
        place, value = c.split(" ", 1); put(f"change{i:03}", change(f.j, place.split("."), GONE if value == "GONE" else json.loads(value)), f.b)
    for i, (acc, k, value) in enumerate(BYTES):
        a = f.j["accessors"][acc]; code, size = {5126: ("<f", 4), 5123: ("<H", 2), 5121: ("<B", 1)}[a["componentType"]]; b = bytearray(f.b)
        struct.pack_into(code, b, f.j["bufferViews"][a["bufferView"]]["byteOffset"] + k * size, value); put(f"bytes{i:02}", f.j, b)
    s = f.j["accessors"][4]["sparse"]
    for i, new in enumerate(([1, 9, 5], [1, 5, 5], [1, 5, 24], [1, 5, 65535])):  # no file of the public set has these
        b = bytearray(f.b); struct.pack_into("<3H", b, f.j["bufferViews"][s["indices"]["bufferView"]]["byteOffset"], *new); put(f"sparse{i}", f.j, b)
    rng = random.Random(seed); every = sorted(places(f.j)); done = 0
    while done < 150:
        place = rng.choice(every); at, last = parts(f.j, place); old = at[last]
        value = rng.choice([GONE, -1, 0, 1.5, 1000, "", "x", [], {}, None, True, [old], [old, old]])
        if value is old or (value is GONE and isinstance(at, list)):
            continue
        put(f"random{done:03}", change(f.j, place, value), f.b); done += 1

    g = glb({**f.j, "buffers": [{"byteLength": len(f.b)}]}, f.b); n = struct.unpack_from("<I", g, 12)[0]; text = json.dumps(f.j).encode()
    size = lambda b: b[:8] + struct.pack("<I", len(b)) + b[12:]
    whole = {"empty": b"", "tiny": g[:10], "header": g[:12], "header-size": size(g[:12]), "magic": b"glTX" + g[4:], "version": g[:4] + struct.pack("<I", 3) + g[8:], "version1": g[:4] + struct.pack("<I", 1) + g[8:],
             "long": g[:8] + struct.pack("<I", len(g) + 4) + g[12:], "short": g[:8] + struct.pack("<I", len(g) - 4) + g[12:], "half": g[:len(g) // 2], "half-size": size(g[:len(g) // 2]), "tail": g + b"\0\0\0\0", "tail-size": size(g + b"\0\0\0\0"),
             "first": g[:16] + b"BIN\0" + g[20:], "unknown": size(g + struct.pack("<I4s", 4, b"ABCD") + bytes(4)), "text-only": size(g[:20 + n]), "two-texts": size(g[:20 + n] + g[12:]), "two-bins": size(g + g[20 + n:]),
             "chunk-long": g[:20 + n] + struct.pack("<I", len(g)) + g[24 + n:], "chunk-odd": g[:12] + struct.pack("<I", n - 1) + g[16:], "bin-odd": size(g + struct.pack("<I4s", 3, b"ABCD") + bytes(3)), "no-text": size(g[:12] + struct.pack("<I4s", 0, b"JSON")), "chunk-head": size(g + b"\1\0\0\0")}
    for name, b in whole.items():
        p = folder / f"whole-{name}.glb"; p.write_bytes(b); out.append(p)
    for name, b in {"empty": b"", "cut": text[:300], "list": b"[]", "word": b"glTF", "nothing": b"{}", "comma": b'{"asset":{"version":"2.0"},}', "mark": b"\xef\xbb\xbf" + b'{"asset":{"version":"2.0"}}', "least": b'{"asset":{"version":"2.0"}}', "twice": b'{"asset":{"version":"2.0"},"asset":{"version":"2.0"}}'}.items():
        p = folder / f"whole-{name}.gltf"; p.write_bytes(b); out.append(p)
    for name, size_, uri in (("no-bin", None, "nowhere.bin"), ("short-bin", -8, "short-bin.bin"), ("long-bin", 8, "long-bin.bin"), ("bad-data", None, "data:application/octet-stream;base64,A?==")):
        if size_:
            (folder / uri).write_bytes(bytes(f.b[:size_]) if size_ < 0 else bytes(f.b) + bytes(size_))
        save(folder / f"{name}.gltf", {**f.j, "buffers": [{"byteLength": len(f.b), "uri": uri}]}, b""); out.append(folder / f"{name}.gltf")
    return out
