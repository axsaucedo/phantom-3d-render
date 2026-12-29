"""Files that no exporter writes and somebody may still open: far too many nodes, huge pictures, devices, and outputs that are the scene itself.

Each file is made here and small on the disk. A program that takes more than 1 GB or 20 seconds is ended, and that is a failure.
"""
import base64, json, os, shutil, struct, subprocess, time, zlib
from pathlib import Path

from PIL import Image

import light
from tool import CLEAN, E3D, ROOT, TMP, Made, terminal, usage

FOLDER, KNOT = TMP / "strange", ROOT / "examples/knot.glb"
MOST = 1_000_000


def held(*args, stdin="", folder=FOLDER):
    """Runs e3d and ends it if it takes too much. Gives the exit code, stdout, stderr and the seconds of the processor, since others use this machine too."""
    start, used = time.time(), 0
    with open(FOLDER / "stdout", "w+") as out, open(FOLDER / "stderr", "w+") as err, open(FOLDER / "stdin", "w+") as told:
        told.write(stdin), told.flush(), told.seek(0)
        program = subprocess.Popen([E3D, *map(str, args)], stdin=told, stdout=out, stderr=err, env=CLEAN | {"RAYON_NUM_THREADS": "1"}, cwd=folder)
        while program.poll() is None:
            try:
                _, used, memory = usage(program.pid)
            except AssertionError:  # it has just ended
                memory = 0
            if memory > 1e9 or used > 20 or time.time() - start > 40:
                program.kill()
                program.wait()
                return None, "", f"ended by the check with {memory / 1e6:.0f} MB after {used:.1f} s", used
            time.sleep(0.01)
        out.seek(0), err.seek(0)
        return program.returncode, out.read(), err.read(), used


def refused(got, *wants):
    """None if it failed with one line that has all these words, else what it did."""
    code, out, err, _ = got
    good = code == 1 and not out and err.count("\n") == 1 and len(err) < 2000 and all(w in err for w in wants)
    return None if good else f"exit {code}: {out[:200]}{err[:300]}"


def glb(name, nodes, **rest):
    file = FOLDER / f"{name}.glb"
    text = json.dumps({"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": nodes} | rest).encode()
    text += b" " * (-len(text) % 4)
    file.write_bytes(b"glTF" + struct.pack("<II", 2, 20 + len(text)) + struct.pack("<I", len(text)) + b"JSON" + text)
    return file


def many():
    """Work that grows with the square of the size takes minutes for these. The names are those of the rule in COMMANDS.md."""
    flat = lambda count, node: [{"children": list(range(1, count + 1))}] + [node] * count
    triangle = {"accessors": [{"componentType": 5126, "count": 3, "type": "VEC3", "min": [0, 0, 0], "max": [0, 0, 0]}], "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}]}
    chain = [{"children": [i + 1]} for i in range(100_000)] + [{}]
    skin = {"skins": [{"joints": list(range(20_000))}]}
    turn = {"animations": [{"channels": [{"sampler": 0, "target": {"node": i, "path": "scale"}} for i in range(100_000)], "samplers": [{"input": 0, "output": 0}]}]}
    for name, file, code in [
        ("200,000 children of one node", glb("flat", flat(200_000, {})), 0),
        ("200,000 equal names", glb("equal", flat(200_000, {"name": "a"})), 0),
        ("300,000 nodes with a mesh", glb("meshes", flat(300_000, {"mesh": 0}), **triangle), 0),
        ("a chain of 100,000 nodes", glb("chain", chain), 0),
        ("a ring of 100,000 nodes", glb("ring", chain[:-1] + [{"children": [0]}]), 1),
        ("a skin with a chain of 20,000 joints", glb("skin", chain[:20_000] + [{"children": []}], **skin), 1),
        ("100,000 channels", glb("channels", flat(100_000, {}), **turn), 1),
    ]:
        got = held("check", file)
        yield f"check {name}", None if got[0] == code and got[3] < 8 else f"exit {got[0]} after {got[3]:.1f} s: {got[2][:200]}"
        if code == 0 and "chain" not in name:
            got = held("tree", file)
            found = [n["path"].split("/")[-1] for n in json.loads(got[1])["nodes"][2:]] if got[0] == 0 else []
            wants = [f"a_{i}" if i > 1 else "a" for i in range(1, 200_001)] if "equal" in name else [f"node{i}" for i in range(1, len(found) + 1)]
            yield f"tree {name}", None if found and found == wants and got[3] < 8 else f"exit {got[0]} after {got[3]:.1f} s, {len(found)} nodes: {got[2][:200]}"


def texture(name, *pictures):
    """A square with this picture on it, as the data of a file, and one behind the other if there are more."""
    count = range(len(pictures))
    made = Made([{"mesh": i} for i in count], materials=[{"pbrMetallicRoughness": {"baseColorTexture": {"index": i}}} for i in count], textures=[{"source": i} for i in count])
    made.json["images"] = [{"bufferView": made.view(picture), "mimeType": "image/jpeg" if picture[:2] == b"\xff\xd8" else "image/png"} for picture in pictures]
    for i in count:
        made.mesh([[-1, -1, -i], [1, -1, -i], [1, 1, -i], [-1, 1, -i]], [[0, 1, 2], [0, 2, 3]], i, TEXCOORD_0=made.add([[0, 0], [1, 0], [1, 1], [0, 1]], "VEC2"))
    return made.save(name, FOLDER)


def deep():
    """A mesh and a camera below 100,000 nodes give the picture that they give at the top, and in seconds."""
    def chain(levels, camera):
        made = Made([{"children": [i + 1], "name": "n"} for i in range(levels)] + [{"children": [levels + 1, levels + 2]}, {"mesh": 0}, {"translation": [0, 0, 3]} | ({"camera": 0} if camera else {})])
        made.json |= {"scenes": [{"nodes": [0]}], "scene": 0, "cameras": [{"type": "perspective", "perspective": {"yfov": 0.8, "znear": 0.1}}]}
        made.mesh([[-1, -1, 0], [1, -1, 0], [0, 1, 0]], [[0, 1, 2]])
        return made.save(f"deep{levels}-{camera}", FOLDER)

    small = ["--size", "32x32"]
    for camera, where in ((False, "without a camera"), (True, "with a camera at its end")):
        file, top = chain(100_000, camera), chain(0, camera)
        for more, how in (([], ""), (["--gpu"], " by the GPU")):
            want = held("draw", top, "-o", "top.png", *small, *more)
            got = held("draw", file, "-o", "deep.png", *small, *more)
            same = got[0] == want[0] == 0 and (FOLDER / "deep.png").read_bytes() == (FOLDER / "top.png").read_bytes()
            yield f"draw {where}{how}", None if same and got[3] < 8 else f"exit {got[0]} after {got[3]:.1f} s: {got[2][:200]}"
        got = held("at", file, 16, 16, *small)
        found = json.loads(got[1])["node"] if got[0] == 0 else ""
        yield f"at {where}", None if found == f"{file.stem}{'/n' * 100_000}/node100000/node100001" and got[3] < 8 else f"exit {got[0]} after {got[3]:.1f} s: {found[-40:]} {got[2][:200]}"
        got = held("film", file, "-o", "deep.mp4", *small, "--seconds", "0.1")
        yield f"film {where}", None if got[0] == 0 and got[3] < 8 else f"exit {got[0]} after {got[3]:.1f} s: {got[2][:200]}"


def claims(side, depth, kind):
    """A PNG that is only its head and has nothing behind it. Kind 2 is RGB and 6 RGBA."""
    chunk = lambda name, data: struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", side, side, depth, kind, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(b"")) + chunk(b"IEND", b"")


def textures():
    """The size of a picture is in its head, so a short file can claim any."""
    packed = {}
    for kind, sizes in {"PNG": [(16384, 1), (16385, 1), (1, 16385)], "JPEG": [(16384, 8), (16385, 8), (8, 16385)]}.items():
        for size in sizes:
            Image.new("RGB", size, (90, 160, 220)).save(FOLDER / "side", kind)
            packed[f"{kind} {size[0]}x{size[1]}"] = (FOLDER / "side").read_bytes()
    for side in (30_000, 1_000_000):
        packed[f"PNG {side}x{side}"] = claims(side, 8, 6)
    for name, picture in packed.items():
        file, good = texture(name.replace(" ", "-"), picture), name in ("PNG 16384x1", "JPEG 16384x8")
        got = held("draw", file, "-o", "side.png", "--size", "32x32")
        said = f"it has {name.split()[1]} pixels, and a texture has at most 16384 on a side"
        yield f"draw {name}", (None if got[0] == 0 else f"exit {got[0]}: {got[2][:300]}") if good else refused(got, "image 0 ", said)
        if not good:
            free = [held("check", file), held("tree", file), held("raw", file, "-o", "raw", "--show", "depth", "--size", "32x32")]
            yield f"check, tree and raw --show depth do not need {name}", None if all(g[0] == 0 for g in free) else f"{[(g[0], g[2][:100]) for g in free]}"


def together():
    """Each of these is allowed alone. Nothing is behind their heads, so a program that begins to decode them gives another error."""
    small, eight, sixteen = ["--size", "32x32"], claims(16384, 8, 6), claims(16384, 16, 6)
    # 16384 x 16384 texels with 4 bytes each, or 8, and as much again for the raw bytes of one of them. RGB has 3 raw bytes.
    texels = 16384**2
    said = lambda size: f"the textures take {size / 1e9:.1f} GB of memory together, and 4 GB is the most"
    for name, pictures, gpu, size in [
        ("four of 16384x16384", [eight] * 4, False, 20 * texels),
        ("twelve of 16384x16384", [eight] * 12, False, 52 * texels),
        ("one with 16 bits", [sixteen], False, 16 * texels),
        ("two with RGB", [claims(16384, 8, 2)] * 2, False, None),
        ("two with RGB, and their copy for the GPU", [claims(16384, 8, 2)] * 2, True, 19 * texels),
    ]:
        file, more = texture(name.replace(" ", "-").replace(",", ""), *pictures), small + ["--gpu"] * gpu
        wants = [said(size)] if size else ["image ", " cannot be decoded"]
        yield f"draw {name}", refused(held("draw", file, "-o", "none.png", *more), *wants)
        yield f"raw --show base {name}", refused(held("raw", file, "-o", "none", "--show", "base", *more), *wants)
        free = [held("check", file), held("tree", file), held("at", file, 16, 16, *more), held("raw", file, "-o", "free", "--show", "depth,normal", *more)]
        yield f"check, tree, at and raw --show depth,normal do not need {name}", None if all(g[0] == 0 for g in free) else f"{[(g[0], g[2][:100]) for g in free]}"
    many, one = texture("many", *[eight] * 12), texture("one", light.png(light.COLORS))
    got = held("run", stdin=f"add a model file={many}\ndraw a.png size=32x32\nremove a\nadd b model file={one}\ndraw b.png size=32x32\n")
    answers = [json.loads(line) for line in got[1].splitlines()]
    yield "a session goes on", None if len(answers) == 5 and answers.pop(1) == {"error": said(52 * texels)} and answers == [{"ok": True}] * 4 else f"{answers} {got[2][:200]}"


def copies():
    """A small file that names the same numbers again and again. Each copy is allowed, and all of them together would take hundreds of GB."""
    side = 300
    points = [[x / side, y / side, 0] for y in range(side) for x in range(side)]
    corners = [[i, i + 1, i + side] for y in range(side - 1) for i in range(y * side, y * side + side - 1)]

    def grid(name, nodes=1, primitives=1, channels=0):
        made = Made([{"mesh": 0}] * nodes)
        made.mesh(points, corners)
        made.json["meshes"][0]["primitives"] *= primitives
        if channels:
            times = made.add(range(100_000), "SCALAR")
            made.json["accessors"][times] |= {"min": [0], "max": [99_999]}
            sampler = {"input": times, "output": made.add([[1, 1, 1]] * 100_000, "VEC3")}
            made.json["animations"] = [{"samplers": [sampler], "channels": [{"sampler": 0, "target": {"node": i, "path": "scale"}} for i in range(channels)]}]
        return made.save(name, FOLDER)

    small, many = ["--size", "32x32"], grid("copies-nodes", nodes=10_000)
    said = "the shapes of the scene take more than 8 GB of memory to draw"
    for name, words in {
        "draw": ["draw", many, "-o", "none.png"], "draw by the GPU": ["draw", many, "-o", "none.png", "--gpu"], "raw": ["raw", many, "-o", "none", "--show", "depth"],
        "at": ["at", many, 1, 1], "film": ["film", many, "-o", "none.mp4", "--seconds", "0.1"],
    }.items():
        yield f"{name} 10,000 nodes with one mesh", refused(held(*words, *small), said)
    got = held("tree", many)
    yield "tree does not need them", None if got[0] == 0 else f"exit {got[0]}: {got[2][:200]}"
    said = " GB of memory together, and 4 GB is the most"
    for name, file in {"2,500 primitives with the same points": grid("copies-primitives", primitives=2_500), "10,000 channels with the same keys": grid("copies-channels", nodes=10_000, channels=10_000)}.items():
        yield f"tree {name}", refused(held("tree", file), "its shapes and animations take ", said)
    # A picture of 1 MB that is named by its place in a buffer, and a file of 5 GB that takes no room on the disk.
    Image.new("RGB", (8, 8)).save(FOLDER / "copies.png")
    os.truncate(FOLDER / "copies.png", 1_000_000)
    with open(FOLDER / "large.bin", "wb") as large:
        large.truncate(5_000_000_000)
    for name, images, good in ("ten images with the same bytes", 10, True), ("5,000 images with the same bytes", 5_000, False):
        file = FOLDER / f"copies-images-{images}.gltf"
        file.write_text(json.dumps({"asset": {"version": "2.0"}, "buffers": [{"uri": "copies.png", "byteLength": 1_000_000}], "bufferViews": [{"buffer": 0, "byteLength": 1_000_000}], "images": [{"bufferView": 0, "mimeType": "image/png"}] * images}))
        got = held("tree", file)
        yield f"tree {name}", (None if got[0] == 0 else f"exit {got[0]}: {got[2][:200]}") if good else refused(got, "its images take 5.0", said)
    file = FOLDER / "copies-files.gltf"
    file.write_text(json.dumps({"asset": {"version": "2.0"}, "buffers": [{"uri": "large.bin", "byteLength": 4}]}))
    got = held("check", file)
    yield "check a file that names 5 GB", None if got[0] == 1 and '"IO_ERROR"' in got[1] and "more than 4 GB" in got[1] else f"exit {got[0]}: {got[1][:200]}{got[2][:200]}"
    got = held("run", stdin=f'add a model file="{many}"\ndraw none.png size=32x32\nremove a\nadd k model file="{KNOT}"\ndraw some.png size=32x32\n')
    answers = [json.loads(line) for line in got[1].splitlines()]
    yield "a session goes on", None if len(answers) == 5 and "more than 8 GB" in answers.pop(1).get("error", "") and answers == [{"ok": True}] * 4 else f"{answers} {got[2][:200]}"
    for more in ([], ["--gpu"]):
        got = held("draw", grid("copies-few", nodes=10), "-o", "few.png", *small, *more)
        yield f"ten nodes with it are drawn {' '.join(more)}", None if got[0] == 0 else f"exit {got[0]}: {got[2][:200]}"


def ordinary():
    """A device has no end, and a pipe waits for somebody."""
    pipe = FOLDER / "pipe.scene"
    pipe.unlink(missing_ok=True)
    os.mkfifo(pipe)
    for name in ("/dev/zero", "/dev/random", pipe):
        (FOLDER / "names.scene").write_text(f"add a node\nadd m model file={name}\n")
        for words in (["tree", name], ["draw", name, "-o", "none.png"], ["at", name, "1", "1"]):
            yield f"{words[0]} {Path(name).name}", refused(held(*words), "is not a file", "give a .gltf, .glb or scene file")
        yield f"a scene that names {Path(name).name}", refused(held("tree", "names.scene"), "names.scene line 2: ", "is not a file")
    got = held("run", KNOT, stdin="add z model file=/dev/zero\ntree\n")
    yield "add in run", None if got[0] == 0 and "is not a file" in got[1].split("\n")[1] and '"nodes"' in got[1] else f"{got}"


def limit():
    """1,000,000 nodes, and not one more, however they come in."""
    said = f"a tree holds at most {MOST} nodes"
    # Just under the limit the program needs the whole GB that a check may take.
    for name, count, good in (("900,000 in one file", 900_000, True), ("one too many", MOST, False)):
        file = FOLDER / "limit.gltf"
        file.write_text('{"asset":{"version":"2.0"},"nodes":[' + ",".join(["{}"] * count) + "]}")
        got = held("at", file, "1", "1", "--size", "4x4", "--eye", "0,0,9", "--look", "0,0,0")
        yield name, (None if got[0] == 0 else f"exit {got[0]}: {got[2][:300]}") if good else refused(got, said, f" {MOST + 1} ")
        got = held("check", file)
        wants = [] if good else [{"code": "TOO_MANY_NODES", "at": "/nodes", "message": f"A tree holds at most {MOST} nodes, and this makes it {MOST + 1}, so it cannot be opened."}]
        yield f"check {name}", None if got[0] == 0 and json.loads(got[1])["warnings"] == wants and json.loads(got[1])["errors"] == [] else f"exit {got[0]}: {got[1][:300]}{got[2][:200]}"
    # As many nodes, and most of them are not in the scene.
    spare = FOLDER / "spare.gltf"
    spare.write_text('{"asset":{"version":"2.0"},"scene":0,"scenes":[{"nodes":[0]}],"nodes":[' + ",".join(["{}"] * MOST) + "]}")
    got = held("check", spare)
    yield "check too many that are not in the scene", None if got[0] == 0 and json.loads(got[1])["warnings"] == [] else f"exit {got[0]}: {got[1][:300]}{got[2][:200]}"
    # Eight short files, each with the next one ten times.
    for i in range(1, 9):
        (FOLDER / f"ten{i}.scene").write_text("".join(f"add m{k} model file=ten{i + 1}.scene\n" for k in range(10)) if i < 8 else "add a node\n" * 1)
    got = held("tree", "ten1.scene")
    yield "scene files that multiply, at once", refused(got, "ten1.scene", said) or (None if got[3] < 1 else f"after {got[3]:.1f} s")
    third = FOLDER / "third.gltf"
    third.write_text('{"asset":{"version":"2.0"},"nodes":[' + ",".join(["{}"] * 340_000) + "]}")
    got = held("run", stdin=f"add a model file={third}\nremove a\n" * 3 + f"add b model file={FOLDER / 'limit.gltf'}\nadd c node\n")
    answers = [json.loads(line) for line in got[1].splitlines()]
    yield "in run, where what is removed makes room", None if len(answers) == 8 and said in answers.pop(6).get("error", "") and answers == [{"ok": True}] * 7 else f"{answers} {got[2][:200]}"


def reasons():
    """What check finds nothing wrong with, or only warns about, is not called broken, and the real reason is there."""
    def triangle(name, change):
        made = Made([{"mesh": 0}])
        made.mesh([[0, 0, 0], [1, 0, 0], [0, 1, 0]], [[0, 1, 2]])
        file = made.save(name, FOLDER)
        data = json.loads(file.read_text())
        change(data)
        file.write_text(json.dumps(data))
        return file

    away = lambda uri: lambda data: data["buffers"][0].update(uri=uri)

    def many(accessor):
        def change(data):
            data["accessors"][accessor].update(count=2_000_000_000 if accessor == 0 else 1_500_000_000)
            del data["accessors"][accessor]["bufferView"]
        return change

    def kind(data):
        data["accessors"][0]["sparse"] = {"count": 1, "indices": {"bufferView": 2, "componentType": 5126}, "values": {"bufferView": 3}}
        data["bufferViews"] += [{"buffer": 0, "byteLength": 4}, {"buffer": 0, "byteLength": 12}]

    for name, change, why in [
        ("sparse", kind, "the sparse indices of accessor 0 have the type 5126, and only 5121, 5123 and 5125 are for them"),
        ("far", away("http://127.0.0.1:9/x"), "buffer 0 is 'http://127.0.0.1:9/x', which is not beside the file and is not read"),
        ("rooted", away("file:///etc/passwd"), "buffer 0 is 'file:///etc/passwd', which is not beside the file and is not read"),
        ("rooted and coded", away(str(KNOT).replace("/", "%2F")), f"buffer 0 is '{str(KNOT).replace('/', '%2F')}', which is not beside the file and is not read"),
        ("points", many(0), "accessor 0 has 2000000000 elements and no data for them"),
        ("indices", many(1), "accessor 1 has 1500000000 elements and no data for them"),
    ]:
        file = triangle(name, change)
        got, checked = held("draw", file, "-o", "none.png"), held("check", file)
        yield name, refused(got, why) or (None if "broken" not in got[2] and "e3d check" not in got[2] and json.loads(checked[1])["errors"] == [] else f"{got[2]}, and check: {checked[1][:300]}")


def numbers():
    """JSON has no word for infinity. A step that would lead there changes nothing."""
    scene = FOLDER / "spin.scene"
    scene.write_text("add a node\nadd a/b node pos=1,0,0\nscript a spin speed=1e38\n")
    lines = ["step 1e308", "tree", "step 1e308", "tree", "step 0", "step 1"]
    got = held("run", scene, stdin="\n".join(lines) + "\n")
    told = [line for line in got[1].splitlines() if any(word in line.lower() for word in ("inf", "nan", "null"))]
    yield "no answer has inf, nan or null", None if got[0] == 0 and got[1].startswith('{"ok":true}\n') and len(got[1].splitlines()) == 7 and not told else f"exit {got[0]}: {told}{got[2][:200]}"
    if told:
        return
    first, tree, second, after, *rest = (json.loads(line) for line in got[1].splitlines()[1:])
    yield "the second step is refused", None if "no number" in second.get("error", "") else f"{second}"
    yield "and changes nothing", None if "nodes" in tree and tree == after and [first] * 2 == rest and float(first["time"]) == 1e308 else f"{first} then {rest}"


def outputs():
    """What was read is never written over, by whatever name. Each case starts with the same folder and nothing in it may change."""
    folder = FOLDER / "read"

    def fresh():
        shutil.rmtree(folder, ignore_errors=True)
        (folder / "below").mkdir(parents=True)
        shutil.copy(KNOT, folder / "knot.glb")
        file = texture("outside", light.png(light.COLORS))
        data = json.loads(file.read_text())
        for name, item, end in (("points.bin", data["buffers"][0], None), ("picture.png", data["images"][0], "image")):
            if end:
                (folder / name).write_bytes(light.png(light.COLORS))
                item.clear()
            else:
                (folder / name).write_bytes(base64.b64decode(item["uri"].split(",")[1]))
            item["uri"] = name
        (folder / "model.gltf").write_text(json.dumps(data))
        (folder / "inner.scene").write_text("add k model file=knot.glb\n")
        (folder / "all.scene").write_text("add m model file=model.gltf\nadd i model file=inner.scene\n")
        (folder / "link").symlink_to("knot.glb")
        os.link(folder / "knot.glb", folder / "twin")
        shutil.copy(KNOT, folder / "depth.npy")
        for name, colour in (("a.png", 9), ("b.png", 200)):
            Image.new("RGB", (32, 32), (colour, 0, 0)).save(folder / name)

    state = lambda: {str(f): f.read_bytes() for f in sorted(folder.rglob("*")) if f.is_file()}
    small = ["--size", "32x32"]
    cases = [(["draw", "all.scene", "-o", out, *small], "") for out in ("all.scene", "inner.scene", "model.gltf", "points.bin", "picture.png", "knot.glb", "below/../knot.glb", folder / "knot.glb", "link", "twin")]
    cases += [
        (["film", "knot.glb", "-o", "link", *small, "--seconds", "0.1"], ""),
        (["raw", "depth.npy.glb", "-o", ".", "--show", "depth", *small], ""),
        (["compare", "a.png", "b.png", "-o", "a.png"], ""),
        (["compare", "a.png", "b.png", "-o", "below/../b.png"], ""),
        (["run", "all.scene"], "draw knot.glb size=32x32\nsave inner.scene\nsave link\nremove i\nsave inner.scene\n"),
    ]
    for words, stdin in cases:
        fresh()
        os.link(folder / "depth.npy", folder / "depth.npy.glb")
        before = state()
        got = held(*words, stdin=stdin, folder=folder)
        lines = got[1].splitlines()
        # Removing answers with ok, and so does opening.
        why = refused(got, "it was read for this and would be lost", "give it another name") if not stdin else (None if ["would be lost" in l or "is the file of the model" in l for l in lines] == [False, True, True, True, False, True] else f"{lines}")
        yield f"{words[0]} onto {Path(words[-1] if stdin else words[words.index('-o') + 1]).name} {'in run' if stdin else ''}".strip(), why or (None if state() == before else f"changed: {[n for n in before if state().get(n) != before[n]]}")
    fresh()
    got = held("run", "all.scene", stdin="add z node\nsave all.scene\nsave below/../all.scene\n", folder=folder)
    again = held("tree", "all.scene", folder=folder)
    yield "save onto the scene that was opened", None if got[1].splitlines() == ['{"ok":true}'] * 4 and '"path":"z"' in again[1] and '"path":"i/k' in again[1] else f"{got} {again[1][-200:]}"


def saved():
    """Saving onto the scene that was opened keeps what the program doesn't hold itself: the comments, and what somebody else has written since."""
    file = FOLDER / "saved.scene"
    file.write_text("# where the lamp stands\nadd a node\n")
    with subprocess.Popen([E3D, "run", file.name], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=CLEAN, cwd=FOLDER) as program:
        def ask(line):
            print(line, file=program.stdin, flush=True)
            return program.stdout.readline()
        program.stdout.readline()
        ask("add b node")
        first = ask("save saved.scene")
        now = file.read_text()
        yield "the comments", None if '"ok"' in first and "# where the lamp stands\n" in now and "add b " in now else f"{first} {now}"
        ask("add c node")
        file.write_text(changed := now + "add by_hand node\n")
        second = ask("save saved.scene")
        yield "what somebody else wrote", None if "error" in second and file.read_text() == changed else f"{second} {file.read_text()}"
        third = ask("save other.scene")
        yield "another name still works", None if '"ok"' in third and "add c " in (FOLDER / "other.scene").read_text() else third
        file.unlink()
        answers = [ask("save saved.scene"), ask("save saved.scene")]
        yield "a file that is gone, saved twice", None if answers == ['{"ok":true}\n'] * 2 and file.read_text().count("# where the lamp stands\n") == 1 else f"{answers} {file.read_text()}"
        program.stdin.close()


def endings():
    """What a name says about a file is so. No name is written that a program would open as something else."""
    a, b = FOLDER / "a.png", FOLDER / "b.png"
    for name, colour in ((a, 9), (b, 200)):
        Image.new("RGB", (32, 32), (colour, 0, 0)).save(name)
    small = ["--size", "32x32"]
    film = ["film", KNOT, *small, "--seconds", "0.1", "-o"]
    wrong = lambda out, right: [out, f"give it the ending {right}"]
    for out in ("o.jpg", "o.jpeg", "o.JPG", "o.webp", "o.gif", "o.mp4", "o.tiff"):
        yield f"draw {out}", refused(held("draw", KNOT, *small, "-o", out), *wrong(out, ".png"))
    yield "compare o.jpg", refused(held("compare", a, b, "-o", "o.jpg"), *wrong("o.jpg", ".png"))
    for out in ("o.png", "o.gif", "o.webm", "o.mov", "o.mp3"):
        yield f"film {out}", refused(held(*film, out), *wrong(out, ".mp4"))
    # The words come before the scene.
    yield "before the scene is opened", refused(held("draw", "none.glb", "-o", "o.jpg"), "give it the ending .png")
    got = held("run", KNOT, stdin="draw o.jpg size=32x32\ndraw fine.png size=32x32\n")
    yield "draw in run", None if got[0] == 0 and "give it the ending .png" in got[1].splitlines()[1] and got[1].splitlines()[2] == '{"ok":true}' else f"{got}"
    yield "and none of them is there", None if not (left := [f.name for f in FOLDER.glob("o.*")]) else f"{left}"
    for out in ("fine", "fine.PNG", "fine.2026-12-26", "/dev/null"):
        got = held("draw", KNOT, *small, "-o", out)
        yield f"draw {out}", None if got[0] == 0 and (out == "/dev/null" or (FOLDER / out).read_bytes()[:4] == b"\x89PNG") else f"{got}"
    for out in ("film", "film.MP4"):
        got = held(*film, out)
        yield f"film {out}", None if got[0] == 0 and (FOLDER / out).read_bytes()[4:8] == b"ftyp" else f"{got}"


def nothing():
    """A picture of nothing is what was asked for, and somebody may wonder about it."""
    small, said = ["--size", "32x32"], "has nothing to draw"
    (FOLDER / "nothing.scene").write_text("add a node\nadd l lamp pos=0,1,0\n")
    glb("bare", [{}])
    points = Made([{"mesh": 0}])
    points.mesh([[0, 0, 0], [1, 0, 0], [0, 1, 0]], [[0, 1, 2]])
    points.json["meshes"][0]["primitives"][0]["mode"] = 0
    for name in ("nothing.scene", "bare.glb", points.save("points-only", FOLDER).name):
        for words in (["draw", name, "-o", "nothing.png"], ["raw", name, "-o", "nothing", "--show", "depth"], ["film", name, "-o", "nothing.mp4", "--seconds", "0.1"]):
            got = held(*words, *small)
            yield f"{words[0]} {name}", None if got[:2] == (0, '{"ok":true}\n') and got[2].count("\n") == 1 and name in got[2] and said in got[2] else f"{got}"
    rows = Image.open(FOLDER / "nothing.png").convert("RGB")
    yield "the picture is the ground alone", None if all(rows.crop((0, y, 32, y + 1)).getcolors() == [(32, rows.getpixel((0, y)))] for y in range(32)) else "something is in it"
    got = held("draw", KNOT, "-o", "nothing.png", *small)
    yield "a scene with something in it", None if got[:3] == (0, '{"ok":true}\n', "") else f"{got}"
    got = held("draw", "nothing.scene", "-o", "none/nothing.png", *small)
    yield "one line and no more if it fails", refused(got, "cannot write")
    text, code = terminal("draw", FOLDER / "nothing.scene", "-o", FOLDER / "nothing.png", *small)
    yield "in a terminal it has the mark of a warning", None if code == 0 and text.count("\n") == 2 and "▲" in text and said in text else repr(text)


def told():
    """One short line that names the reason, with nothing in it that turns a terminal round."""
    (FOLDER / "bin").mkdir(exist_ok=True)
    silent = FOLDER / "bin/ffmpeg"
    silent.write_text("#!/bin/sh\n/bin/cat > /dev/null\nexit 7\n")
    silent.chmod(0o755)
    (FOLDER / "nothing.gltf").write_text("")
    needs = "KHR_draco_mesh_compression"
    (FOLDER / "needs.gltf").write_text(json.dumps({"asset": {"version": "2.0"}, "extensionsUsed": [needs], "extensionsRequired": [needs]}))
    (FOLDER / "long.scene").write_text("add a node\nadd a/" + "x" * 5_000_000 + "/END node\n")
    (FOLDER / "twice.scene").write_text("add a node\nadd a node\n")
    (FOLDER / "empty.scene").write_text('add m model file=""\n')
    out = ["-o", "none.png"]
    film = ["film", KNOT, "-o", "none.mp4"]
    for name, words, wants in [
        ("no such file", ["draw", "none.glb", *out], ["There is no file none.glb;"]),
        ("a file without a word", ["draw", "nothing.gltf", *out], ["nothing.gltf is broken: INVALID_JSON: "]),
        ("a film of 24 hours and a second", [*film, "--seconds", "86401"], ["seconds takes", "24 hours"]),
        ("a film for ever", [*film, "--seconds", "1e300"], ["24 hours"]),
        ("a word of five million letters", ["tree", "long.scene"], ["long.scene line 2: ", "xxx...xxx"]),
        ("a name that is there", ["tree", "twice.scene"], ["the scene already has a node 'a'"]),
        ("a model without a name", ["tree", "empty.scene"], ["empty.scene line 1: a model needs file="]),
        ("an output without a name", ["draw", KNOT, "-o", ""], ["the name to write to is empty"]),
        ("a folder without a name", ["raw", KNOT, "-o", "", "--show", "depth"], ["the name to write to is empty"]),
        ("a scene without a name", ["tree", ""], ["is empty"]),
        ("a camera without a name", ["draw", KNOT, *out, "--camera", ""], ["camera takes a name"]),
        ("eye and look at one point", ["draw", KNOT, *out, "--eye", "1,2,3", "--look", "1,2,3"], ["eye and look are the same point"]),
        ("an eye that is too far away", ["draw", KNOT, *out, "--eye", "1e300,0,0", "--look", "0,0,0"], ["there is no direction from eye to look", "too far apart"]),
        ("an eye that is too near", ["at", KNOT, "1", "1", "--eye", "1e-200,0,0", "--look", "0,0,0"], ["there is no direction from eye to look"]),
        ("an eye and a look past the largest number", ["draw", KNOT, *out, "--eye", "1.7e308,0,0", "--look", "-1.7e308,0,0"], ["there is no direction from eye to look"]),
        ("an extension", ["draw", "needs.gltf", *out], [needs, "Blender", "without that"]),
    ]:
        got = held(*words)
        yield name, refused(got, *wants) or (f"{got[2]}" if any(p in got[2] for p in (".;", " :", ": ;")) else None)
    got = subprocess.run([E3D, *film, "--size", "4x4", "--seconds", "0.1"], capture_output=True, text=True, env=CLEAN | {"PATH": str(silent.parent)}, cwd=FOLDER, timeout=60)
    wants = "ffmpeg cannot write none.mp4 and gives no reason, only exit status: 7\n"
    yield "an ffmpeg that fails without a word", None if got.returncode == 1 and got.stderr.endswith(wants) else f"exit {got.returncode}: {got.stderr}"
    # The direction marks of Unicode, by annex 9, and beside each a letter that has to stay.
    marks = [chr(c) for c in (0x61C, 0x200E, 0x200F, *range(0x202A, 0x202F), *range(0x2066, 0x206A))]
    (FOLDER / "marks.scene").write_text("".join(f'add "m{i}{c}é" node\n' for i, c in enumerate(marks)))
    text, code = terminal("tree", FOLDER / "marks.scene")
    yield "marks that turn the direction of a line", None if code == 0 and all(f"m{i}{chr(0xFFFD)}é" in text for i in range(len(marks))) and not any(c in text for c in marks) else repr(text)


def checks():
    shutil.rmtree(FOLDER, ignore_errors=True)
    FOLDER.mkdir(parents=True)
    yield "a great many nodes in seconds, with the same names", "own", many()
    yield "a deep chain is drawn in seconds", "own", deep()
    yield "a picture of a texture has at most 16384 pixels on a side", "own", textures()
    yield "textures take at most 4 GB together", "own", together()
    yield "what a file names again and again has a limit", "own", copies()
    yield "a scene file is an ordinary file", "own", ordinary()
    yield "a tree holds a million nodes", "own", limit()
    yield "the real reason where check finds none", "own", reasons()
    yield "a time that is no number", "own", numbers()
    yield "an output that was read is refused", "own", outputs()
    yield "saving onto the opened scene loses nothing", "own", saved()
    yield "the ending of an output is that of its kind", "own", endings()
    yield "a scene with nothing to draw", "own", nothing()
    yield "errors are one short line with the real reason", "own", told()
