"""The option --gpu where it belongs and where not, a session, tiles, broken pictures, and a Mac whose GPU is out of reach.

macOS can keep the GPU from one process, which is how the refusal is checked. What pictures hold is judged in gpu.py. This file grows with each phase.
"""
import hashlib, json, shutil, subprocess

import numpy as np
from PIL import Image

import gpu, light, shapes, tool
from tool import CLEAN, E3D, LIMITS, TMP, Made, arrays, ask, run

OUT = TMP / "gpu_live"
SHOW = "depth,position,face,node"
NO_GPU = ["/usr/bin/sandbox-exec", "-p", "(version 1)(allow default)(deny iokit-open*)"]


def refused(out, *words):
    """One line on stderr with these words, nothing on stdout, and exit 1."""
    good = out.returncode == 1 and not out.stdout and len(out.stderr.splitlines()) == 1 and all(w in out.stderr for w in words)
    return None if good else f"exits with {out.returncode}: {out.stderr!r} {out.stdout!r}"


def same(a, b):
    return None if a == b else f"{str(a)[:120]} and not {str(b)[:120]}"


def held(folder):
    return {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(folder.iterdir())}


def flag():
    model, to = shapes.path_of("Fox"), OUT / "flag"
    usual = ["raw", model, "-o", to, "--show", SHOW, "--size", "300x200"]
    for name, args in {"--gpu=1": [*usual, "--gpu=1"], "--gpu=": [*usual, "--gpu="], "tree": ["tree", model, "--gpu"], "check": ["check", model, "--gpu"], "compare": ["compare", "a.png", "b.png", "--gpu"], "run": ["run", model, "--gpu"]}.items():
        yield name, refused(run(*args), "gpu")
    first = None
    for name, args in {"last": [*usual, "--gpu"], "first": ["raw", "--gpu", *usual[1:]], "twice": ["raw", "--gpu", *usual[1:], "--gpu"], "again": [*usual, "--gpu"]}.items():
        shutil.rmtree(to, ignore_errors=True)
        out = run(*args)
        first = first or (held(to) if to.exists() else None)
        yield f"{name}: the same files", f"exits with {out.returncode}: {out.stderr!r}" if out.returncode or not to.exists() else same(held(to), first)
    lines = [f'raw "{to}/one" show={SHOW} size=300x200 gpu', f'raw "{to}/two" show={SHOW} size=300x200', f'raw "{to}/three" gpu show={SHOW} size=300x200 gpu', "raw gpu show=depth", "draw gpu", f'raw "{to}/x" show=depth gpu=1', "tree gpu", "step 0 gpu", "add x model file=a.gltf gpu", "at 150 100 size=300x200 gpu"]
    got = ask(model, lines)
    run("raw", model, "-o", to / "soft", "--show", SHOW, "--size", "300x200")
    yield "the word in run gives what the option gives", same(held(to / "one"), first)
    yield "it counts for one line only", same(held(to / "two"), held(to / "soft"))
    yield "it may stand between other words", same(held(to / "three"), first)
    for line, answer in zip(lines[3:9], got[3:9]):
        yield line.replace(str(to), "DIR"), None if set(answer) == {"error"} else f"answers {answer}"
    yield "no folder of that name", None if not (to / "x").exists() else "it is there"
    yield "at", None if set(got[9]) >= {"node", "distance"} else f"answers {got[9]}"


def words():
    """With the flag every error has the words that it has without, wherever the flag stands, and nothing gets its name."""
    here = OUT / "words"
    shutil.rmtree(here, ignore_errors=True)
    here.mkdir()
    model = shapes.path_of("Fox")
    start = lambda *args: subprocess.run([E3D, *map(str, args)], capture_output=True, text=True, env=CLEAN, timeout=120, cwd=here)
    for args in (["raw", model, "-o"], ["raw", model], ["raw", model, "-o", "x"], ["raw", model, "-o", "x", "--show"], ["raw", model, "-o", "x", "--show", "depht"], ["raw", "-o", "x", "--show", "depth"], ["draw", model, "-o"], ["draw", model, "-o", "x.png", "--smooth", "99"],
                 ["draw", model, "-o", "x.png", "--size"], ["draw", "none.gltf", "-o", "x.png"], ["at", model, 5], ["at", model, 5, 5, "--camera"], ["at", model, 5, 5, "--camera", "nobody"], ["at", model, "a", 5], ["film", model, "-o"], ["film", model, "-o", "x.mp4", "--fps", "0"], ["view", model, "--nothing", 1]):
        want = start(*args)
        got = [start(*args[:i], "--gpu", *args[i:]) for i in range(1, len(args) + 1)]
        bad = next((g.stderr or "it goes well" for g in got if (g.returncode, g.stdout, g.stderr) != (want.returncode, want.stdout, want.stderr)), None)
        yield " ".join([args[0], *(str(a) for a in args[1:] if a != model)]), None if want.returncode == 1 and bad is None else f"{bad!r} and not {want.stderr!r}"
    lines = ["draw", "raw", "raw x", "raw x show=", "raw x show=depth size=9", "raw x y", "draw x.png smooth=99", "at", "at 5", "at 5 5 5", "at 5 a", "at 5 5 camera=nobody"]
    many = [(line, " ".join([*line.split()[:i], "gpu", *line.split()[i:]])) for line in lines for i in range(1, len(line.split()) + 1)]
    got = ask(model, [f"later {part}" for pair in many for part in pair])
    for (line, mine), want, answer in zip(many, got[::2], got[1::2]):
        yield mine, None if "error" in want and answer == want else f"answers {answer} and not {want}"
    lines = ["save gpu", "save gpu gpu", "draw gpu=1", "raw gpu=1 show=depth", "raw gpu= show=depth", "save gpu=1"]
    program = subprocess.run([E3D, "run", model], input="\n".join(lines) + "\n", capture_output=True, text=True, env=CLEAN, timeout=120, cwd=here)
    for line, answer in zip(lines, program.stdout.splitlines()[1:]):
        yield line, None if "error" in json.loads(answer) else f"answers {answer}"
    out = start("raw", model, "-o", "--gpu=1", "--show", "depth")
    yield "-o --gpu=1", refused(out, "gpu")
    yield "nothing is written", same(sorted(p.name for p in here.iterdir()), [])


def limits():
    """Cut-outs whose alpha is the limit, to the last bit, or one bit below it. Factor, corners and texture are multiplied in 64 bits and rounded once."""
    rng = np.random.default_rng(20261225)
    texels = rng.integers(60, 256, 38) / 255
    alphas = [(1, 0.5, 1), (1, 0.1, 1), (1, 0.3, 1), (1, 0.7, 1), (1, 0.9, 1), (1, 1, 1), (0.7, 0.5, 1), (0.7, 0.9, 1), (0.3, 0.1, 1), (1, 1, 128 / 255), (0.7, 1, 77 / 255), (0.9, 0.3, 200 / 255)]
    alphas += [(round(float(f), 2), float(v), float(t)) for f, v, t in zip(rng.uniform(0.3, 1, 38), rng.uniform(0.3, 1, 38), texels)]
    nodes, materials, images, corners = [], [], [], [[-0.5, -0.5, 0], [0.5, -0.5, 0], [0.5, 0.5, 0], [-0.5, 0.5, 0]]
    for i, (factor, corner, texel) in enumerate([a for a in alphas for _ in (0, 1)]):
        exact = np.float32(factor * float(np.float32(corner)) * texel)
        least = float(exact if i % 2 == 0 else np.nextafter(exact, np.float32(2)))
        nodes.append({"mesh": i, "translation": [i % 10 - 4.5, 4.5 - i // 10, 0]})
        materials.append({"alphaMode": "MASK", "alphaCutoff": least, "pbrMetallicRoughness": {"baseColorFactor": [1, 1, 1, factor], "baseColorTexture": {"index": i}}})
        images.append(light.png(np.full((3, 3, 4), [200, 100, 50, round(texel * 255)], np.uint8)))
    made = Made(nodes, materials=materials, textures=[{"source": i} for i in range(len(nodes))])
    made.json["images"] = [{"bufferView": made.view(p), "mimeType": "image/png"} for p in images]
    for i, (_, corner, _) in enumerate([a for a in alphas for _ in (0, 1)]):
        made.mesh(corners, [[0, 1, 2], [0, 2, 3]], i, COLOR_0=made.add([[1, 1, 1, corner]] * 4, "VEC4"), TEXCOORD_0=made.add([[0.1, 0.2], [3.7, 0.3], [2.9, 4.1], [0.3, 3.3]], "VEC2"))
    file = made.save("limits", OUT)
    view = "show=node size=640x640 eye=0.13,0.21,13 look=0,0,0"
    ask(file, [f'raw "{OUT}/limits-gpu" {view} gpu', f'raw "{OUT}/limits-soft" {view}'])
    mine, soft = arrays(OUT / "limits-gpu")["node"], arrays(OUT / "limits-soft")["node"]
    # The eye looks at the middle, and hardly from the side.
    for i in range(len(nodes)):
        x, y = (int(round(320 + p / 13 * 320 / np.tan(np.pi / 8))) for p in (nodes[i]["translation"][0], -nodes[i]["translation"][1]))
        at = (slice(y - 15, y + 15), slice(x - 15, x + 15))
        seen, want = np.count_nonzero(mine[at] >= 0), np.count_nonzero(soft[at] >= 0)
        factor, corner, texel = alphas[i // 2]
        name = f"{factor} x {corner:.3g} x {round(texel * 255)}/255, {'the limit itself' if i % 2 == 0 else 'a bit below'}"
        yield name, None if seen == want == (900 if i % 2 == 0 else 0) else f"{seen} of 900 samples, and {want} without the flag"


def points():
    """`at` has to say what `raw` says there, and what the software renderer says. Pixels in the middle of a surface, so that no edge has a say."""
    for name in ("DamagedHelmet", "Fox", "AlphaBlendModeTest", "Sponza", "CesiumMan"):
        file, folder = shapes.path_of(name), OUT / "at"
        ask(file, [f'raw "{folder}" show=depth,position,face,node,normal size=640x400 gpu'])
        raw = arrays(folder)
        node, face = raw["node"], raw["face"]
        flat = np.zeros(node.shape, bool)
        inner = (slice(1, -1), slice(1, -1))
        flat[inner] = (node[inner] >= 0) & np.all([(np.roll(node, s, a) == node)[inner] & (np.abs(np.roll(face, s, a) - face).max(-1) < 1e-6)[inner] for s in (1, -1) for a in (0, 1)], axis=0)
        some = np.argwhere(flat)
        some = [*some[:: max(len(some) // 12, 1)], *np.argwhere(node < 0)[:1]]
        got = ask(file, [line for y, x in some for line in (f"at {x} {y} gpu", f"at {x} {y}")])
        wrong = []
        for (y, x), mine, soft in zip(some, got[::2], got[1::2]):
            if node[y, x] < 0:
                wrong += [] if mine == soft == {"x": x, "y": y, "node": None} else [f"{mine} where nothing is"]
                continue
            here = {"distance": raw["depth"], "position": raw["position"], "face": raw["face"], "normal": raw["normal"]}
            wrong += [f"{k} at {x},{y} is not that of raw" for k, a in here.items() if not np.array_equal(np.float32(mine[k]), a[y, x])]
            wrong += [f"{k} at {x},{y}: {mine[k]} and not {soft[k]}" for k in ("node", "material") if mine[k] != soft[k]]
            wrong += [f"{k} at {x},{y}: {mine[k]} and not {soft[k]}" for k in here if np.abs(np.subtract(mine[k], soft[k])).max() > 1e-3 * max(1, soft["distance"])]
        yield name, None if len(some) > 5 and not wrong else "; ".join(wrong[:3]) or "too few pixels"


def tiles():
    """More than one tile, by the judge of gpu.py. The software renderer needs seconds for these, so they are few."""
    for name, size in {"Fox": "4100x2100", "DamagedHelmet": "2049x700", "Sponza": "16384x60", "CompareAlphaCoverage": "3000x2100"}.items():
        got = gpu.ask_scene((f"tiles {name}", shapes.path_of(name), "", size, False), SHOW.split(","), False, " gpu")
        good = "error" not in got and got["hit"] > 1000 and not got["wrong"] and got["whole"] and got["step"] <= LIMITS["gpu"]["excused"] * got["hit"]
        yield f"{name} {size}", None if good else str(got)
    gpu.judge.end()


def broken():
    """The data of a picture ends in its middle. It is an error only where a sample needs it, and a session goes on after it."""
    half = light.png(light.COLORS)[:120]
    square, uv = [[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0]], [[0, 0], [1, 0], [1, 1], [0, 1]]
    use = {"index": 0}
    looks = {"base": {"pbrMetallicRoughness": {"baseColorTexture": use}}, "cut": {"pbrMetallicRoughness": {"baseColorTexture": use}, "alphaMode": "MASK"}, "cut away": {"pbrMetallicRoughness": {"baseColorTexture": use}, "alphaMode": "MASK"}, "normal": {"normalTexture": use}, "clear": {"pbrMetallicRoughness": {"baseColorTexture": use}, "alphaMode": "BLEND"}}
    for name, look in looks.items():
        # A plain square hides the right half.
        made = Made([{"mesh": 0}, {"mesh": 1, "translation": [1, 0, 0.5]}], materials=[look, {}], textures=[{"source": 0}])
        made.json["images"] = [{"bufferView": made.view(half), "mimeType": "image/png"}]
        for material in (0, 1):
            # The corners of the second one cut it out everywhere, and only the texture could say so.
            more = {"COLOR_0": made.add([[1, 1, 1, 0.2]] * 4, "VEC4")} if name == "cut away" else {}
            made.mesh(square, [[0, 1, 2], [0, 2, 3]], material, TEXCOORD_0=made.add(uv, "VEC2"), **more)
        file, to = made.save(f"broken-{name}", OUT), OUT / f"broken-{name}"
        shutil.rmtree(to, ignore_errors=True)
        view = "size=60x40 eye=0,0,4 look=0,0,0"
        lines = [f'raw "{to}/a" show=depth {view} gpu', f'raw "{to}/b" show=normal {view} gpu', f"at 20 20 {view} gpu", f"at 35 20 {view} gpu", f'raw "{to}/c" show=node {view} gpu', f'raw "{to}/d" show=normal {view} eye=9,0,4 look=9,0,0 gpu', f'raw "{to}/e" show=node {view} eye=9,0,4 look=9,0,0']
        got = ask(file, lines)
        needs = {"base": "", "cut": "abce", "cut away": "abce", "normal": "bc", "clear": ""}[name]
        # Letters: raw depth, raw normal, at on it, at on what hides it, raw node.
        for key, line, answer in zip("abcxe", ["depth", "normal", "at on it", "at beside it", "node after all that"], got):
            wants = key in needs
            yield f"{name}: {line}", None if ("image 0" in answer.get("error", "")) == wants and ("error" in answer) == wants else f"answers {answer}"
        yield f"{name}: out of sight", None if got[5:] == [{"ok": True}] * 2 else f"answers {got[5:]}"
        yield f"{name}: no folder where it failed", same({p.name for p in to.iterdir()}, {k for k in "abcde" if {"c": "e"}.get(k, k) not in needs and k != "e"} | {"d", "e"})


def exact():
    """What is the same at the three corners is the same number in the middle, and a factor of 1 or 0 is one. Seen from the side, so that no two shares are alike."""
    white = {"index": 0}
    plain = {"baseColorFactor": [1, 1, 1, 1], "metallicFactor": 1, "roughnessFactor": 1}
    maps = {"baseColorTexture": white, "metallicRoughnessTexture": white}
    # The factors, the colour at the corners, and what raw has to show.
    looks = {
        "all ones": ({"pbrMetallicRoughness": plain, "emissiveFactor": [1, 1, 1]}, 1, {"base": 1, "metal": 1, "rough": 1, "emit": 1, "diffuse": 0}),
        "white textures": ({"pbrMetallicRoughness": plain | maps, "emissiveFactor": [1, 1, 1], "emissiveTexture": white, "occlusionTexture": white}, 1, {"base": 1, "metal": 1, "rough": 1, "emit": 1, "diffuse": 0}),
        "colours at the corners": ({"pbrMetallicRoughness": plain | maps}, 0.3, {"base": np.float32(0.3), "metal": 1, "emit": 0}),
        "nothing": ({"pbrMetallicRoughness": maps | {"baseColorFactor": [0, 0, 0, 1], "metallicFactor": 0, "roughnessFactor": 0}, "occlusionTexture": white}, 0.7, {"base": 0, "metal": 0, "rough": 0, "emit": 0, "diffuse": 0}),
        "without occlusion, all ambient light": ({"pbrMetallicRoughness": plain | maps | {"metallicFactor": 0}, "occlusionTexture": white | {"strength": 0.7}}, 1, {"base": 1, "metal": 0}),
    }
    for name, (look, colour, wants) in looks.items():
        made = Made([{"mesh": 0}], materials=[look], textures=[{"source": 0}])
        made.json["images"] = [{"bufferView": made.view(light.png(np.full((3, 5, 4), 255, np.uint8))), "mimeType": "image/png"}]
        points = [[-9, -7, -3], [11, -8, 2], [10, 9, 1], [-8, 11, -2.5]]
        made.mesh(points, [[0, 1, 2], [0, 2, 3]], 0, COLOR_0=made.add([[colour] * 4] * 4, "VEC4"), TEXCOORD_0=made.add([[0.1, 0.2], [3.7, 0.3], [2.9, 4.1], [0.3, 3.3]], "VEC2"), NORMAL=made.add([[0.6, 0, 0.8]] * 4, "VEC3"))
        file, folder = made.save(f"exact-{name.replace(' ', '-').replace(',', '')}", OUT), OUT / "exact"
        ask(file, [f'raw "{folder}" show={",".join([*wants, "normal"])} size=320x200 eye=0.3,0.2,6 look=0.1,0,0 gpu'])
        got = arrays(folder)
        for key, want in wants.items():
            yield f"{name}: {key}", None if np.all(got[key] == want) else f"{np.min(got[key])!r} to {np.max(got[key])!r}, and not {want!r}"
        yield f"{name}: one direction", None if len(np.unique(got["normal"].reshape(-1, 3), axis=0)) == 1 else "there are several"


def needed():
    """Each texture of a material broken in turn: the GPU tells of it where the software renderer does, in one session, and that one is started anew for each question."""
    half, names = light.png(light.COLORS)[:120], ["depth", "normal", "base", "emit", "diffuse", "light"]
    slots = {"baseColorTexture": 0, "metallicRoughnessTexture": 0, "normalTexture": 1, "occlusionTexture": 1, "emissiveTexture": 1}
    for unlit, clear in ((False, False), (True, False), (False, True)):
        for slot, outside in slots.items():
            look = {slot: {"index": 0}} if outside else {"pbrMetallicRoughness": {slot: {"index": 0}}}
            made = Made([{"mesh": 0}], materials=[look | {"emissiveFactor": [1, 1, 1]} | ({"extensions": {"KHR_materials_unlit": {}}} if unlit else {}) | ({"alphaMode": "BLEND"} if clear else {})], textures=[{"source": 0}], extensionsUsed=["KHR_materials_unlit"])
            made.json["images"] = [{"bufferView": made.view(half), "mimeType": "image/png"}]
            made.mesh([[-1, -1, 0], [1, -1, 0], [1, 1, 0]], [[0, 1, 2]], 0, TEXCOORD_0=made.add([[0, 0], [1, 0], [1, 1]], "VEC2"))
            file, to = made.save(f"needed-{slot}-{unlit}-{clear}", OUT), OUT / "needed"
            lines = [f'raw "{to}" show={name} size=32x20' for name in names] + [f'draw "{to}.png" size=32x20']
            mine, soft = ask(file, [f"{line} gpu" for line in lines]), [ask(file, [line])[0] for line in lines]
            yield f"{slot}{', unlit' if unlit else ''}{', see-through' if clear else ''}", next((f"{n}: {a} and not {b}" for n, a, b in zip([*names, "draw"], mine, soft) if a != b), None)


def layers():
    """See-through surfaces where equal numbers decide. All are unlit, so the light is the mixed colour and nothing else. By our own rule for the exact ones, and beside the software renderer for all."""
    rng = np.random.default_rng(7)
    square = [[-3, -2, 0], [3, -2, 0.5], [3, 2, 1], [-3, 2, 0.5]]
    red, green, blue = (0.75, 0.25, 0.125), (0.25, 0.5, 0.125), (0.125, 0.25, 1)
    some = [[rng.uniform(-3, 3, 3) * [1, 1, 0.6] for _ in range(3)] for _ in range(60)]
    deep = [[[1 + 0.4 * x, 0.8 + 0.4 * y, 0.002 * i] for x, y, _ in square[:3]] for i in range(30)]
    # The colour, alpha or None for a solid one, and the corners of each, in the order of the file. Then the colour that has to be everywhere in the middle.
    scenes = {
        "alpha 1 leaves nothing of what is behind": ([(red, None, 0), (blue, 1, 1)], blue), "alpha 1 on the ground": ([(blue, 1, 1)], blue),
        "alpha 0 changes nothing": ([(red, None, 0), (blue, 0, 1)], red), "alpha 1 behind alpha 0": ([(blue, 0, 1), (green, 1, 0.5), (red, None, 0)], green),
        "as deep as a solid one that comes later": ([(blue, 1, 0), (red, None, 0)], blue), "as deep as a solid one that comes first": ([(red, None, 0), (blue, 1, 0)], red),
        "of three equal ones the first": ([(red, 1, 0), (green, 1, 0), (blue, 1, 0)], red), "three equal ones, half": ([(red, 0.5, 0), (green, 0.5, 0), (blue, 0.5, 0), (blue, None, -1)], (0.75 / 2 + 0.25 / 4 + 0.125 / 4, 0.25 / 2 + 0.5 / 4 + 0.25 / 4, 0.125 / 2 + 0.125 / 4 + 1 / 4)),
        "behind a solid one": ([(blue, 0.5, -1), (red, None, 0), (green, 0.5, -2)], red), "only the ground behind": ([(blue, 0.3, 0), (green, 0.6, 1)], None),
        "many that cross": ([(rng.uniform(0, 1, 3).tolist(), float(rng.uniform(0, 1)), points) for points in some], None), "many in one corner": ([(rng.uniform(0, 1, 3).tolist(), 0.2, points) for points in deep] + [(red, None, -1), (green, 0.5, 1)], None),
    }
    views = {"": "size=320x200 eye=0.3,0.2,7 look=0,0,0", "flat, ": "size=320x200"}
    lens = {"cameras": [{"type": "orthographic", "orthographic": {"xmag": 3.2, "ymag": 2, "znear": 0.5, "zfar": 20}}]}
    for name, (parts, wants) in scenes.items():
        looks = [{"pbrMetallicRoughness": {"baseColorFactor": [*colour, 1 if alpha is None else alpha]}, "extensions": {"KHR_materials_unlit": {}}, "doubleSided": True, "alphaMode": "OPAQUE" if alpha is None else "BLEND"} for colour, alpha, _ in parts]
        made = Made([*({"mesh": i} for i in range(len(parts))), {"camera": 0, "translation": [0, 0, 7]}], materials=looks, extensionsUsed=["KHR_materials_unlit"], **lens)
        for i, (*_, place) in enumerate(parts):
            made.mesh(place if isinstance(place, list) else np.add(square, [0, 0, place]).tolist(), [[0, 1, 2]] if isinstance(place, list) else [[0, 1, 2], [0, 2, 3]], i)
        file = made.save(f"layers-{name.replace(' ', '-').replace(',', '')}", OUT)
        for how, view in (views | ({"in tiles, ": "size=2100x1500 eye=0.3,0.2,7 look=0,0,0"} if name.startswith("many") else {})).items():
            a, b = OUT / "layers-gpu", OUT / "layers-soft"
            got = ask(file, [f'{line} {view}{more}' for to, more in ((a, " gpu"), (b, "")) for line in (f'raw "{to}" show=light', f'draw "{to}.png"')])
            if any("error" in g for g in got):
                yield how + name, str(got)
                continue
            mine, soft = arrays(a)["light"], arrays(b)["light"]
            far = np.count_nonzero(np.abs(mine - soft).max(-1) > 1e-5) / mine[..., 0].size
            pixels = np.count_nonzero(np.abs(np.subtract(*(np.asarray(Image.open(f"{f}.png").convert("RGB")).astype(int) for f in (a, b)))).max(-1) > 1) / mine[..., 0].size
            middle = mine[90:110, 150:170]
            yield how + name, f"{far:.2%} of the samples and {pixels:.2%} of the pixels differ" if max(far, pixels) > 0.01 else None if wants is None or np.all(middle == np.float32(wants)) else f"{middle[10, 10]} and not {wants}"


def sessions():
    """Each picture of a session is the same bytes as that of a new process, which hears the same lines and draws only once. Pictures with and without the flag come in turns, so nothing of the one may stay in the other."""
    duck, truck, helmet, man = (f'file="{shapes.path_of(n)}"' for n in ("Duck", "CesiumMilkTruck", "DamagedHelmet", "CesiumMan"))
    # Duck, truck and man have one texture each, and take each other's place between two pictures, so the number of textures does not tell them apart.
    lines = ["add eye camera pos=3,2,5 look=0,0.5,0", "add sun sun turn=-40,30,0 power=2", f"add one model {duck} scale=0.7", "set one pos=0.5,0,0", f"remove one; add two model {truck}", "play two 0", "step 0.3", "step 0.4", "add node node pos=0,1,0 turn=0,50,0",
             "move two node", f"add three model {helmet} pos=-1.5,0,0", "script three spin speed=90", "step 0.5", f"remove node; add four model {man}", "play four 0", "step 0.6", "remove three", "set sun power=5", "stop four"]
    size, here = "size=320x200", OUT / "sessions"
    shutil.rmtree(here, ignore_errors=True)
    here.mkdir()
    empty = here / "empty.scene"
    empty.write_text("")
    questions = lambda i: [f'draw "{here}/{i}.png" {size} gpu', f'draw "{here}/{i}-soft.png" {size}', f'raw "{here}/{i}" show=depth,normal,base,light {size} gpu']
    many = ask(empty, [part for i, line in enumerate(lines) for part in (*line.split("; "), *questions(i))])
    bad = [a for a in many if "error" in a]
    yield "every line is taken", None if not bad else str(bad[0])
    for i, line in enumerate(lines):
        so_far = "; ".join(lines[: i + 1]).split("; ")
        ask(empty, [*so_far, f'draw "{here}/new.png" {size} gpu'])
        ask(empty, [*so_far, f'raw "{here}/new" show=depth,normal,base,light {size} gpu'])
        alike = (here / "new.png").read_bytes() == (here / f"{i}.png").read_bytes()
        yield line.replace(str(shapes.ASSETS), ""), "draw differs" if not alike else None if held(here / "new") == held(here / str(i)) else "raw differs"
    yield "the pictures are not all one", None if len({(here / f"{i}.png").read_bytes() for i in range(len(lines))}) > 12 else "nearly all are the same"


def memory():
    """A session whose textures come and go stays as large as they are. What is asked is the kernel's own number for what the process holds."""
    helmet, scene = shapes.path_of("DamagedHelmet"), tool.start()

    def held():
        line = next(l for l in subprocess.run(["/usr/bin/footprint", str(scene.program.pid)], capture_output=True, text=True, timeout=60).stdout.splitlines() if "Footprint:" in l)
        number, unit = line.split("Footprint:")[1].split()[:2]
        return float(number) * {"KB": 1e-3, "MB": 1, "GB": 1e3}[unit]

    scene("add eye camera pos=0,0,4 look=0,0,0")
    sizes = []
    for i in range(24):
        got = [scene(line) for line in (f'add helmet model file="{helmet}"', f'draw "{OUT}/memory.png" size=64x48 gpu', "remove helmet")]
        assert not any("error" in a for a in got), got
        sizes += [held()] if i in (5, 23) else []
    scene.program.stdin.close()
    scene.program.wait(60)
    yield "a model that comes and goes 24 times", None if sizes[1] < sizes[0] + 150 else f"{sizes[0]:.0f} MB after 6 times and {sizes[1]:.0f} MB after 24"


def lamps():
    """More lamps than one thread of the GPU takes, on a solid surface and through a see-through one. The software renderer has them all in one sum."""
    rng = np.random.default_rng(6)
    count = 12000
    each = [{"type": "point", "intensity": 0.002, "color": rng.uniform(0, 1, 3).tolist()} for _ in range(count)]
    # The last ones are strong and on one side, so a sum that stops too early shows.
    each[-1000:] = [e | {"intensity": 0.02} for e in each[-1000:]]
    nodes = [{"translation": [float(rng.uniform(-2, 2) if i < count - 1000 else rng.uniform(1, 2)), float(rng.uniform(-1.5, 1.5)), 2.0], "extensions": {"KHR_lights_punctual": {"light": i}}} for i in range(count)]
    looks = [{"emissiveFactor": [0.1, 0, 0], "pbrMetallicRoughness": {"metallicFactor": 0.3}}, {"pbrMetallicRoughness": {"baseColorFactor": [0.2, 0.9, 0.3, 0.4]}, "alphaMode": "BLEND"}, {"extensions": {"KHR_materials_unlit": {}}, "pbrMetallicRoughness": {"baseColorFactor": [0.2, 0.3, 0.4, 1]}}]
    made = Made([{"mesh": 0}, {"mesh": 1}, {"mesh": 2}, *nodes], materials=looks, extensionsUsed=["KHR_lights_punctual", "KHR_materials_unlit"], extensions={"KHR_lights_punctual": {"lights": each}})
    for i, (low, high, z) in enumerate(((-2, 1.2, 0), (-1, 2, 0.5), (1.3, 1.6, 0.2))):
        made.mesh([[low, -1.5, z], [high, -1.5, z], [high, 1.5, z], [low, 1.5, z]], [[0, 1, 2], [0, 2, 3]], i)
    file, a, b = made.save("many-lamps", OUT), OUT / "lamps-gpu", OUT / "lamps-soft"
    view = "size=90x60 eye=0,0,5 look=0,0,0 ambient=0.1"
    ask(file, [f'raw "{to}" show=normal,diffuse,specular,emit,light {view}{more}' for to, more in ((a, " gpu"), (b, ""))])
    mine, soft = arrays(a), arrays(b)
    for key in ("normal", "diffuse", "specular", "emit", "light"):
        want = soft[key]
        far = np.count_nonzero(np.abs(mine[key] - want).max(-1) > 1e-4 * max(1, np.abs(want).max())) / want[..., 0].size
        yield f"raw {key}", None if far <= 0.01 and np.ptp(want) > 0 else f"{far:.1%} of the samples differ, by up to {np.abs(mine[key] - want).max()}"
    for smooth in (1, 2, 5):
        got = ask(file, [f'draw "{to}.png" {view} smooth={smooth}{more}' for to, more in ((a, " gpu"), (b, ""))])
        far = np.abs(np.subtract(*(np.asarray(Image.open(f"{f}.png").convert("RGB")).astype(int) for f in (a, b)))).max(-1)
        yield f"draw, smooth {smooth}", str(got) if any("error" in x for x in got) else None if np.mean(far > 1) <= 0.01 else f"{np.mean(far > 1):.1%} of the pixels differ, by up to {far.max()}"


def finished():
    """Pictures beside those of the software renderer: every kind of smoothing, tiles, one background, exposure, and more lamps than one piece of work takes."""
    rng = np.random.default_rng(5)
    lamps = [{"type": "point", "intensity": 0.05, "color": rng.uniform(0, 1, 3).tolist()} for _ in range(300)]
    nodes = [{"translation": [*rng.uniform(-3, 3, 2).tolist(), 2.0], "extensions": {"KHR_lights_punctual": {"light": i}}} for i in range(300)]
    made = Made([{"mesh": 0}, *nodes], extensionsUsed=["KHR_lights_punctual"], extensions={"KHR_lights_punctual": {"lights": lamps}})
    made.mesh([[-4, -4, 0], [4, -4, 0], [4, 4, 0], [-4, 4, 0]], [[0, 1, 2], [0, 2, 3]], 0)
    helmet, glass, many = shapes.path_of("DamagedHelmet"), shapes.path_of("CompareAlphaCoverage"), made.save("lamps", OUT)
    some = {"smooth 1": (helmet, "size=320x200 smooth=1"), "smooth 3": (helmet, "size=320x200 smooth=3"), "smooth 16": (helmet, "size=100x70 smooth=16"), "tiles of whole pixels": (helmet, "size=1400x700 smooth=3"),
            "one pixel": (helmet, "size=1x1 smooth=5"), "wide": (helmet, "size=9000x4 smooth=2"), "a background": (helmet, "size=300x200 background=0.2,0.5,1.5 exposure=0.4"), "exposure 0": (helmet, "size=30x20 exposure=0"),
            "as wide as can be": (helmet, "size=16384x16"), "as tall as can be": (helmet, "size=16x16384"), "see-through, wide": (glass, "size=9000x8 smooth=2"), "see-through, smooth 3 in tiles": (glass, "size=900x700 smooth=3"), "see-through, smooth 16": (glass, "size=140x90 smooth=16"),
            "300 lamps": (many, "size=1100x700 eye=0,0,6 look=0,0,0"), "nothing in sight": (helmet, "size=301x207 eye=0,0,9 look=0,0,99")}
    for name, (file, words) in some.items():
        a, b = OUT / "finished-gpu.png", OUT / "finished-soft.png"
        ask(file, [f'draw "{a}" {words} gpu', f'draw "{b}" {words}'])
        a, b = (np.asarray(Image.open(f).convert("RGB")).astype(int) for f in (a, b))
        far = np.abs(a - b).max(-1)
        least = far.size if far.size < 100 or name in ("nothing in sight", "exposure 0") else 0.99 * far.size
        yield name, None if a.shape == b.shape and np.count_nonzero(far <= 1) >= least else f"{np.count_nonzero(far > 1)} of {far.size} pixels are more than a step off, the worst {far.max()}"


def without():
    """The GPU is out of reach of this process."""
    model, to = shapes.path_of("Fox"), OUT / "none"
    shutil.rmtree(to, ignore_errors=True)
    start = lambda *args, **more: subprocess.run([*NO_GPU, E3D, *map(str, args)], capture_output=True, text=True, env=CLEAN, timeout=120, **more)
    raw = ["raw", model, "-o", to, "--show", "depth"]
    yield "raw", refused(start(*raw, "--gpu"), "no GPU")
    yield "it makes no folder", None if not to.exists() else "it is there"
    yield "at", refused(start("at", model, 5, 5, "--gpu"), "no GPU")
    yield "without the option all is as before", None if start(*raw).returncode == 0 else "it fails"
    # What else is wrong comes first.
    for name, args, word in (("a pixel outside", ["at", model, 9999, 5], "outside"), ("a pixel outside and no scene", ["at", "none.gltf", 9999, 5], "outside"), ("nothing to show and no scene", ["raw", "none.gltf", "-o", to], "show"), ("no scene", ["at", "none.gltf", 5, 5], "none.gltf"), ("no camera", [*raw, "--camera", "nobody"], "nobody"), ("no animation", [*raw, "--play", "nothing"], "nothing")):
        yield name, refused(start(*args, "--gpu"), word)
    out = start("run", model, input=f'at 5 5 gpu\nraw "{to}/x" show=depth gpu\nat 5 5\ntree\n')
    got = [json.loads(line) for line in out.stdout.splitlines()]
    good = len(got) == 5 and all("no GPU" in a.get("error", "") for a in got[1:3]) and "x" in got[3] and "nodes" in got[4] and out.returncode == 0
    yield "a session goes on", None if good else f"answers {str(got)[:200]} {out.stderr!r}"


def checks():
    shutil.rmtree(OUT, ignore_errors=True)
    OUT.mkdir(parents=True)
    gpu.build()
    yield "the option where it belongs, and nowhere else", "own", flag()
    yield "the same words with the flag and without", "own", words()
    yield "cut-outs whose alpha is the limit", "own", limits()
    yield "at says what raw says, and the software renderer", "own", points()
    yield "pictures of more than one tile", "own", tiles()
    yield "a broken picture, where it is needed and where not", "own", broken()
    yield "what is the same everywhere stays one number", "own", exact()
    yield "a broken texture counts for what needs it", "own", needed()
    yield "see-through surfaces where equal numbers decide", "own", layers()
    yield "more lamps than one thread of the GPU takes", "own", lamps()
    yield "a session draws what a new process draws", "own", sessions()
    yield "the memory of a long session", "own", memory()
    yield "finished pictures", "own", finished()
    yield "a Mac whose GPU is out of reach", "own", without()
