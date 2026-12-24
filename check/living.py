"""The living tree: scene files, the lines of `run` and scripts. Godot says in which order things happen and what is refused."""
import json, os, random, re, shutil

import numpy as np
from PIL import Image

from tool import ASSETS, LIMITS, TMP, Made, ask, run, start
from tree import godot

HERE = TMP / "living"
MODELS = ASSETS / "samples/Models"
CALLS = {"enter": "enter", "ready": "ready", "process": "frame", "exit": "exit"}


def quoted(word):
    return '"' + word.replace("\\", "\\\\").replace('"', '\\"') + '"' if re.search(r'[\s"]', word) or not word else word


def three(v):
    return ",".join(repr(float(x)) for x in v)


def lines(program, *asked):
    """Answers of a running `e3d run`, one for each line."""
    return [program(line) for line in asked]


def world(tree):
    """What a tree looks like from outside."""
    return [(n["path"], n["kinds"], n["local"], n["global"]) for n in tree["nodes"]], tree["animations"]


def picture(program, to, **more):
    got = program(" ".join(["draw", quoted(str(to)), "size=96x64", *(f"{k}={v}" for k, v in more.items())]))
    if got != {"ok": True}:
        raise RuntimeError(f"draw: {got}")
    return to.read_bytes()


# ---- The real case: a scene that somebody writes, changes in an editor and opens again.

REAL = """\
# three models, a sun, a lamp and a camera
add world node
add world/truck model file={truck}
add world/truck/Node/passenger model file={duck} pos=0,2,0 scale=0.004
add "world/walking man" model file={man} pos=2.5,0,0 turn=0,-30,0
play "world/walking man" 0
add world/sun sun turn=-50,30,0 power=2.5 color=1,0.9,0.8
add world/lamp lamp pos=-1,3,2 power=20 range=12
add world/eye camera pos=6,4,8 look=0,1,0 fov=35
script world/truck spin speed=45
"""


def real():
    folder = HERE / "real"
    shutil.rmtree(folder, ignore_errors=True)
    (folder / "saved").mkdir(parents=True)
    files = {"truck": "CesiumMilkTruck/glTF/CesiumMilkTruck.gltf", "duck": "Duck/glTF/Duck.gltf", "man": "CesiumMan/glTF/CesiumMan.gltf"}
    scene = folder / "street.scene"
    scene.write_text(REAL.format(**{k: os.path.relpath(MODELS / v, folder) for k, v in files.items()}))
    first, second = folder / "saved/first.scene", folder / "saved/second.scene"
    with start(scene) as e3d:
        got = e3d.opened
        yield "opens", None if got == {"ok": True} else f"{got}"
        before, seen = e3d("tree"), picture(e3d, folder / "one.png")
        paths = [n["path"] for n in before["nodes"]]
        want = {"world/truck/Node/passenger/LOD3spShape", "world/walking man", "world/lamp", "world/eye"}
        lost = [w for w in want if not any(p.startswith(w) for p in paths)]
        yield "one model stands in the node of another", None if not lost else f"no {lost}"
        yield "it is saved", None if (got := e3d(f"save {quoted(str(first))}")) == {"ok": True} else f"{got}"
        yield "saving changes nothing", None if e3d("tree") == before else "the tree is another one"
    by_hand = run("draw", scene, "-o", folder / "drawn.png", "--size", "96x64")
    yield "draw shows the same", None if by_hand.returncode == 0 and (folder / "drawn.png").read_bytes() == seen else f"{by_hand.stderr.strip() or 'another picture'}"

    # As an editor leaves it: a comment, blank lines, tabs, blanks at the end, line ends of Windows, and the lamp before the models.
    text = first.read_text().splitlines()
    lamp = next(l for l in text if l.startswith("add world/lamp"))
    text.remove(lamp)
    text[1:1] = ["", "   # the lamp comes first now  ", "\t" + lamp.replace(" ", " \t ") + "   ", ""]
    first.write_text("\r\n".join(text))
    with start(first) as e3d:
        got = e3d.opened
        yield "a changed file opens", None if got == {"ok": True} else f"{got}"
        after = e3d("tree")
        order = [n["path"] for n in after["nodes"] if n["path"].count("/") == 1]
        yield "the moved line moves the node", None if order[:2] == ["world/lamp", "world/truck"] else f"{order}"
        same = {n["path"]: n for n in after["nodes"]} == {n["path"]: n for n in before["nodes"]}
        yield "and nothing else", None if same else "other nodes or places"
        yield "the same picture", None if picture(e3d, folder / "two.png") == seen else "another picture"
        e3d("step 1")
        turned = next(n for n in e3d("tree")["nodes"] if n["path"] == "world/truck")["local"]
        off = np.abs(np.array(turned[:3]) - [np.sqrt(0.5), 0, -np.sqrt(0.5)]).max()
        yield "the truck turns by 45 degrees in a second", None if off < 1e-6 else f"{turned[:3]}"
        later = e3d("tree")
        e3d(f"save {quoted(str(second))}")
    with start(second) as e3d:
        got = {n["path"]: n["local"] for n in e3d("tree")["nodes"]}
        rest = {n["path"]: n["local"] for n in later["nodes"] if not n["path"].startswith("world/walking man/")}
        yield "saved after a step, the truck stands as it was", None if all(got[p] == l for p, l in rest.items()) else "another place"


def checks():
    yield "a scene of three models, changed by hand", "own", real()
