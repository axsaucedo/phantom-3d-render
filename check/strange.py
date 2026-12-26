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



