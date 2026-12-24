"""Intents 2, 8 and 9 while the scene is live: long sessions in run, typed as a person would, with mistakes in between that must change
nothing. What each line has to answer comes from the small model in world.py, and each picture from scenes.truth on the model's transforms."""
import copy, random
from pathlib import Path
import numpy as np
from PIL import Image
import lab
from scenes import camera, look, node, quat, truth, write
from world import FILES, World, wander

EYE = ((5, 4, 9), (0, 0.5, 0), 45)


def said(ok, begun, ended, time):
    """The log is in the order in which things happened. A line that a script runs begins before what it causes and is over after it, and
    COMMANDS.md does not say which of the two its entry stands for. So the whole log is the one or the other, and nothing else."""
    calls = [e for e in ended if len(e) == 2]; mine = {e[1] for e in ended if len(e) == 3}

    def check(a):
        if not ok:
            return None if list(a) == ["error"] and isinstance(a["error"], str) and a["error"] else f"should be refused, says {str(a)[:200]}"
        if a.get("ok") is not True or "error" in a:
            return f"should be fine, says {str(a)[:200]}"
        log = a.get("log", []); got = [(x["call"], x["path"]) for x in log if "call" in x]
        if "log" in a and not log or got != calls:
            return f"callbacks {got}, not {calls}"
        whole = [(x["call"], x["path"]) if "call" in x else (x["path"], x["do"], x.get("ok") is True) for x in log if "call" in x or x.get("do") in mine]
        if whole != begun and whole != ended:
            return f"log {whole}, not {begun}" + f" or {ended}" * (begun != ended)
        if any("do" in x and ("ok" in x) == ("error" in x) for x in log):
            return f"a line needs ok or error: {log}"
        if ("time" in a) != (time is not None) or time is not None and not abs(a["time"] - time) <= 1e-5 * max(1, time):
            return f"time {a.get('time')}, not {time}"
    return check


def tree_is(rows):
    def check(a):
        got = a["nodes"]
        if [(n["path"], n["kinds"]) for n in got] != [(p, k) for p, k, _, _ in rows]:
            return f"nodes {[(n['path'], n['kinds']) for n in got][:14]}, not {[(p, k) for p, k, _, _ in rows][:14]}"
        for n, (p, _, l, g) in zip(got, rows):
            for key, m in (("local", l), ("global", g)):
                gap = np.abs(np.reshape(n[key], (4, 4)).T - m).max() / np.abs(m).max()
                if not gap <= 2e-5:
                    return f"{key} of {p} is {gap:.2g} away"
    return check


class Typed:
    """A session and the model beside it."""
    def __init__(t, name, intent, scene=None, folder=None, says=None):
        t.k = lab.run; t.intent, t.w = intent, World(); t.s = t.k.Session(scene or t.k.TMP / "nothing" / name, folder=folder, live=True); t.s.base = name; t.lines = 0
        t.s.dir = t.k.TMP / "out" / "".join(c if c.isalnum() else "-" for c in name); t.s.dir.mkdir(exist_ok=True)
        if scene:
            assert t.w.open(scene), t.w.why
            t.hand(says); t.s.first = said(True, t.w.begun, t.w.ended, None)
            t.s.ask("# opened", None)

    def hand(t, says):
        """The answer worked out by hand, where one is given, holds the model to it."""
        if says is not None:
            got = ", ".join(f"{c} {p}" for c, p in t.w.calls)
            assert got == says, (t.s.base, got)

    def type(t, *lines, says=None, ok=None, intent=None):
        for line in lines:
            fine = t.w.ask(line, Path(t.s.folder or t.k.TMP)); t.lines += 1
            assert not t.w.unsure, line
            assert ok is None or fine == ok, (line, fine, getattr(t.w, "why", ""))
            t.s.ask(line, intent or t.intent, "own", f"line {t.lines}, {line[:70]}", said(fine, t.w.begun, t.w.ended, t.w.time if fine and line.startswith("step") else None))
        t.hand(says)

    def tree(t, intent=None):
        t.s.ask("tree", intent or t.intent, "spec", f"tree after line {t.lines}", tree_is(t.w.rows()))

    def see(t, eye=EYE, size=(80, 60), intent=None, cam=None):
        """The picture as numbers, and one pixel of it by at, against the shapes where the model says they are."""
        intent = intent or t.intent; shapes = t.w.shapes(); out = t.s.dir / f"raw{next(t.s.n)}"
        if cam:
            options, rays = f"camera={cam}", camera("perspective", t.w.find(cam).whole(), size, t.w.find(cam).keys.get("fov", 45))
        else:
            options, rays = "eye={} look={} fov={}".format(*(",".join(f"{v:g}" for v in np.ravel(e)) for e in eye)), camera("perspective", look(*eye[:2]), size, eye[2])
        options = f"size={size[0]}x{size[1]} {options}"; want = truth(shapes, rays); hit = np.flatnonzero(want["sure"] & (want["who"] >= 0))
        assert len(hit), t.s.base
        t.s.ask(f"raw {out} show=node,depth,position {options}", intent, "spec", f"picture after line {t.lines}",
                lambda a: str(a) if a != {"ok": True} else t.k.compare(want, shapes, t.k.load(out, ("node", "depth", "position"), *size)))
        i = int(hit[len(hit) * 2 // 3]); path, far = shapes[want["who"][i]][0], want["depth"][i]
        t.s.ask(f"at {i % size[0]} {i // size[0]} {options}", intent, "spec", f"at after line {t.lines}", lambda a: None if a["node"] == path and abs(a["distance"] - far) <= want["slack"][i] else f"{a}, not {path} at {far}")

    def saved(t, file, look=True):
        """Saves, and later opens the file from the shell: the same tree, and the same picture as the session itself draws."""
        k = t.k; rows = t.w.rows(); mine = t.s.dir / f"saved{next(t.s.n)}.png"; ask = "eye=5,4,9 look=0,0.5,0 size=60x40"
        t.type(f'save "{file}"'); lab.test(t.intent, "own", f"{t.s.base}: tree of {file.name}", lambda: tree_is(rows)(k.json.loads(k.cli("tree", file).stdout)))
        later = copy.deepcopy(t.w); later.ask("step 0.25"); after = later.rows()  # its scripts are in the file too
        lab.test(t.intent, "own", f"{t.s.base}: {file.name} goes on as the scene would", lambda: tree_is(after)(k.json.loads(k.cli("run", file, input="step 0.25\ntree\n").stdout.splitlines()[-1])))
        if look:
            t.s.ask(f"draw {mine} {ask}", t.intent, "own", f"draw beside {file.name}", lab.fine)
            lab.test(t.intent, "own", f"{t.s.base}: picture of {file.name}", lambda: same_picture(k, mine, file, *("--" + o for o in ask.split())))


def same_picture(k, mine, scene, *options):
    other = mine.with_name(mine.stem + "-again.png"); p = k.cli("draw", scene, "-o", other, *options)
    if p.returncode:
        return p.stderr[:200]
    a, b = (np.asarray(Image.open(f).convert("RGB"), int) for f in (mine, other))
    return None if a.shape == b.shape and (np.abs(a - b) > 1).any(2).mean() <= 0.002 and np.ptp(a) > 20 else "another picture"


def parts():
    """The files that the sessions use. The model knows their nodes from here and not from e3d."""
    d = lab.run.TMP / "live"
    if (d / "parts").exists() and FILES:
        return d
    lab.run.shutil.rmtree(d, ignore_errors=True); (d / "parts").mkdir(parents=True); (d / "town" / "house").mkdir(parents=True); (d / "saved" / "deep er").mkdir(parents=True)

    def make(name, roots, clips={}):
        FILES[write(d / "parts" / name, roots, "glb" if name.endswith("glb") else "gltf").resolve()] = (roots, clips)
    make("box.glb", [node("box", shape="box", s=0.5, t=(0, 0.5, 0), color=(0.9, 0.3, 0.2))])
    make("left door.gltf", [node("door", node("knob", shape="ball", s=0.1, t=(0.8, 0, 0.2), color=(1, 0.9, 0)), node("panel", shape="box", s=(0.4, 0.8, 0.05), t=(0.4, 0, 0), color=(0.2, 0.5, 0.9)))])
    make("robot.glb", [node("base", node("arm", node("upper", shape="box", s=(0.15, 0.7, 0.15), t=(0, 0.7, 0), color=(0.8, 0.8, 0.2)), node("hand", node("palm", shape="ball", s=0.3), node("finger", shape="box", s=(0.08, 0.3, 0.08), t=(0.2, 0.4, 0)), t=(0, 1.6, 0), r=quat((1, 0, 0), 30)),
                                       t=(0, 0.6, 0), r=quat((0, 0, 1), 40)), node("foot", shape="box", s=(0.7, 0.3, 0.7), t=(0, 0.3, 0), color=(0.3, 0.8, 0.4)))])
    f = lab.File(); red = f.paint((0.9, 0.2, 0.1)); i = f.put("sled", mesh=f.shape("box", red), scale=[0.4] * 3)
    for name, end, path, rows in (("slide", 2.0, "translation", [[0, 0, 0], [4, 0, 0]]), ("half turn", 1.0, "rotation", [[0, 0, 0, 1], quat((0, 1, 0), 120)])):
        sampler = {"input": f.accessor([[0], [end]], "SCALAR", bounds=True), "output": f.accessor(rows, "VEC3" if len(rows[0]) == 3 else "VEC4")}
        f.add("animations", {"name": name, "samplers": [sampler], "channels": [{"sampler": 0, "target": {"node": i, "path": path}}]})
    f.save(d / "parts" / "sled.glb", "glb"); still = np.eye(4)

    def slid(t):
        m = np.eye(4); m[0, 3] = 2 * t / 0.4  # the model multiplies behind the scale of 0.4
        return m

    def turned(t):
        m = np.eye(4); a = np.radians(120 * t); m[0, 0] = m[2, 2] = np.cos(a); m[0, 2] = np.sin(a); m[2, 0] = -np.sin(a)
        return m
    FILES[(d / "parts" / "sled.glb").resolve()] = ([node("sled", shape="box", s=0.4)], {"slide": (2.0, "sled", slid), "half turn": (1.0, "sled", turned)})
    (d / "town" / "house" / "house.scene").write_text('''# One house. Its files are beside its own folder and not beside the town.
add walls model file=../../parts/box.glb scale=1.5

add door node pos=0.2,0.8,0.8
add door/leaf model file="../../parts/left door.gltf" turn=0,-30,0
script door probe
''')
    (d / "town" / "town.scene").write_text('''# A town of two houses and a robot
add town node
add town/first model file=house/house.scene pos=-1.8,0,0

add town/second model file=house/house.scene pos=1.8,0,-0.5 turn=0,35,0 scale=0.8
add town/square node turn=10,20,30 scale=1,1.2,0.9
# the robot stands on the square
add town/square/robot model file=../parts/robot.glb pos=0,0,2 scale=0.6
script town/second/door spin speed=60
add eye camera pos=4,3,8 look=0,0.5,0 fov=50
''')
    return d


def intent2():
    d = parts()
    # A robot is opened as it is and moved part by part.
    t = Typed("robot by hand", 2, d / "parts" / "robot.glb"); arm = "robot/base/arm"
    t.see()
    t.type(f"set {arm} turn=0,0,-20"); t.see(); t.type(f"set {arm}/hand pos=0,1.9,0.3 scale=1.4"); t.tree(); t.see()
    t.type("set robot/base/leg pos=1,1,1", f"set {arm} turn=1,2", f"set {arm} pos=5,5,5 turn=left", f"set {arm} trun=0,0,0", ok=False); t.tree()
    t.type("set robot turn=0,60,0 pos=0.5,0,-1", "set robot/base scale=1,1.3,0.8"); t.tree(); t.see()
    t.type(f"set {arm} scale=-1,1,1"); t.tree(); t.see()
    # Things turn inside things that turn, and one is handed from the one to the other.
    t = Typed("round and round", 2, folder=d); t.type("add mill node", "add mill/arm node pos=0,0.6,0 turn=0,0,15", "add mill/arm/near node pos=1.5,0,0", "add mill/arm/far node pos=-1.8,0.3,0 scale=0.7", "add mill/arm/near/box model file=parts/box.glb",
           "add mill/arm/far/door model file=\"parts/left door.gltf\" turn=30,0,20", "script mill spin speed=40", "script mill/arm/near spin", "script mill/arm/far/door spin speed=-120"); t.tree()
    for i in range(6):
        t.type(f"step {(0.1, 0.25, 0.04)[i % 3]}"); t.see(); t.tree()
        if i == 1:
            t.type("move mill/arm/near/box mill/arm/far keep"); t.tree(); t.see()  # nothing moves on the screen
        if i == 2:
            t.type("move mill/arm/far/box mill/arm/near", "step fast", "step"); t.see()
        if i == 3:
            t.type("set mill/arm pos=0,1.2,0 turn=0,0,-25", "remove mill/arm/middle"); t.see()


def intent8():
    k = lab.run; d = parts(); town = d / "town" / "town.scene"
    rows = lambda *lines: (lambda w: ([w.ask(line, d) or (_ for _ in ()).throw(ValueError(line)) for line in lines], w.rows())[1])(World())
    # A scene of scenes, opened from another folder and changed while it runs.
    t = Typed("town", 8, town, folder=d); t.tree(); t.see(); t.see(cam="eye")
    t.s.ask("", None); t.s.ask("# nothing to answer here", None)
    t.type("add town/second model file=parts/box.glb", "add village/house node", "add town/third model", "add town/third model file=parts/nothing.glb", "add town/third house", "add town/third", "remove town/third", "move town/first town/first/door", "move town/first nowhere", "add town/third model file=parts/box.glb pos=left", 'add "town/third node', ok=False); t.tree(); t.see()
    t.type("add town/third model file=town/house/house.scene pos=0,0,-3 scale=1.2", "step 0.5"); t.tree(); t.see()
    t.type("move town/first/door/leaf town/square/robot/base/arm/hand", "remove town/second/walls"); t.tree(); t.see()
    t.type("move town/square/robot town/third"); t.tree(); t.see(); t.type("remove town/third", "step 0.25"); t.tree(); t.see(cam="eye")
    t.type("add town/third node pos=0,2,0", "add other node", 'add "other/two words" model file="parts/left door.gltf"', 'set "other/two words" pos=1,1,1'); t.tree(); t.see()
    t.type("move town/first town/third", "remove other", "remove other/box"); t.tree(); t.see(); t.type("set eye look=0,1,0 pos=-3,2,7", "set eye fov=70"); t.tree(); t.see(cam="eye"); t.type("set town/third turn=0,40,0 scale=1.5", "add town/third/watch camera pos=3,1,6 look=0.5,0,0 fov=60"); t.tree(); t.see(cam="town/third/watch")
    # Built from nothing, saved somewhere else, opened again.
    t = Typed("from nothing", 8, folder=d); t.tree(); t.type("add world node", "add world/box model file=parts/box.glb pos=-1,0,0.5 turn=10,200,-35", 'add world/door model file="parts/left door.gltf" pos=1.5,0.5,0 scale=1,1.5,0.7', "add world/house model file=town/house/house.scene pos=0,0,-2",
           "add world/sun sun turn=-50,30,0 power=3 color=1,0.9,0.8", "add world/bulb lamp pos=0,3,2 power=20 range=9", "add world/torch spot pos=0,4,0 turn=-90,0,0 power=40 inner=10 outer=30", "add cam camera pos=2,2,8 look=0,0.7,0 fov=33.5", "add world/door/hat node pos=0,2,0", "add world/door/hat/box model file=parts/box.glb scale=0.4",
           "script world/box spin speed=30", "script world/house probe"); t.tree(); t.saved(d / "saved" / "one.scene"); t.type("step 0.3"); t.tree(); t.saved(d / "saved" / "deep er" / "two.scene")
    t.type("move world/box world/house", "set world/house scale=1.25", "move world/door/hat world keep", "remove world/bulb"); t.tree(); t.see(cam="cam"); t.saved(d / "saved" / "three.scene")
    t.type("save saved/nowhere/four.scene", "save", ok=False); t.tree()
    t = Typed("saved in short", 8, folder=d); t.type("add a model file=parts/robot.glb", "add b model file=town/town.scene pos=0,0,-4"); t.saved(d / "short.scene")
    # An animation in a live scene: around and around, once, and back.
    t = Typed("sled", 8, folder=d); t.type("add track node pos=-2,0,0 turn=0,20,0", "add track/sled model file=parts/sled.glb"); t.tree(); t.type("play track/sled slide", "step 0.5"); t.tree(); t.see(); t.type("step 0.75"); t.tree(); t.type("step 1.25"); t.tree(); t.see()  # 2.5 s of 2
    t.type("play track/sled gallop", "play track slide", "play track/sled slide twice", "stop", ok=False); t.type("step 0.25"); t.tree(); t.type("stop track/sled"); t.tree(); t.type("step 0.25"); t.tree()
    t.type("play track/sled slide once", "step 1.5"); t.tree(); t.type("step 1.5"); t.tree(); t.type("step 5"); t.tree(); t.see(); t.type("stop track/sled", 'play track/sled "half turn"', "step 0.4"); t.tree(); t.see(); t.type("set track pos=0,0,1", "step 0.4"); t.tree(); t.type("step 0.45"); t.tree()
    # Lights and a camera said in lines give what the same glTF gives.
    f = lab.File(); clay = f.paint((0.7, 0.6, 0.5), rough=0.6); f.put("floor", mesh=f.shape("quad", clay, "both"), rotation=quat((1, 0, 0), -90), scale=[4, 4, 1]); f.put("ball", mesh=f.shape("ball", clay), translation=[0, 1, 0]); f.save(d / "stage.glb", "glb")
    turn = lambda x, y, z: [float(v) for v in _turn(x, y, z)]
    f.lamp("directional", "sun", intensity=2.5, color=[1, 0.8, 0.6], rotation=turn(-40, 30, 10)); f.lamp("point", "lamp", intensity=30, range=8, translation=[2, 3, 1]); f.lamp("spot", "spot", intensity=60, color=[0.2, 0.5, 1], translation=[-2, 4, 1], rotation=turn(-80, -20, 0), spot={"innerConeAngle": float(np.radians(12)), "outerConeAngle": float(np.radians(35))})
    f.lamp("directional", "plain", rotation=turn(-90, 0, 0)); f.lamp("point", "bare", translation=[0, 3, 2]); f.lamp("spot", "cone", translation=[1, 2, 2], rotation=turn(-60, 0, 0)); want = f.finish("live-stage"); eye = "eye=3,4,6 look=0,0.5,0"
    a = lab.raw(8, want, "light", eye, (60, 40)); s = k.Session(k.TMP / "nothing" / "lights", folder=d, live=True); s.base = "lines of light"
    for line in ("add stage model file=stage.glb", "add sun sun power=2.5 color=1,0.8,0.6 turn=-40,30,10", "add lamp lamp pos=2,3,1 power=30 range=8", "add spot spot pos=-2,4,1 turn=-80,-20,0 power=60 color=0.2,0.5,1 inner=12 outer=35", "add plain sun turn=-90,0,0", "add bare lamp pos=0,3,2", "add cone spot pos=1,2,2 turn=-60,0,0"):
        s.ask(line, 8, "own", line, lab.fine)
    b = lab.raw(8, s, "light", eye, (60, 40)); lab.test(8, "own", "lines of light: as the glTF with the same lights", lambda: None if a["light"].max() > 0.3 and np.ptp(a["light"]) > 0.2 and np.abs(a["light"] - b["light"]).max() <= 2e-4 * a["light"].max() else f"{np.abs(a['light'] - b['light']).max()} apart of {a['light'].max()}")
    s.ask("set sun power=0", 8, "own", "set sun power=0", lab.fine); s.ask("set lamp color=1,0,0 power=10", 8, "own", "set lamp", lab.fine)
    f.j["extensions"]["KHR_lights_punctual"]["lights"][0]["intensity"] = 0; f.j["extensions"]["KHR_lights_punctual"]["lights"][1].update(color=[1, 0, 0], intensity=10); c = lab.raw(8, f.finish("live-stage-two"), "light", eye, (60, 40)); e = lab.raw(8, s, "light", eye, (60, 40))
    lab.test(8, "own", "lines of light: changed while it runs", lambda: None if np.abs(c["light"] - e["light"]).max() <= 2e-4 * c["light"].max() and np.abs(e["light"] - b["light"]).max() > 0.05 else "another light")
    if 8 not in k.WANTED:
        return

    # From the shell, in the short form, beside the file.
    def opened():
        p = k.cli("tree", "town.scene", folder=town.parent); w = World(); w.open(town)
        return p.stderr[:200] if p.returncode else tree_is(w.rows())(k.json.loads(p.stdout))
    k.record(8, "own", "e3d tree town.scene", k.attempt(opened))

    def drawn():
        p = k.cli("draw", "town.scene", "-o", k.TMP / "out" / "town.png", folder=town.parent); q = k.cli("run", "town.scene", input=f"draw {k.TMP / 'out' / 'town-run.png'}\n", folder=town.parent)
        a, b = (np.asarray(Image.open(k.TMP / "out" / n).convert("RGB")) for n in ("town.png", "town-run.png"))
        return None if a.shape == (400, 640, 3) and np.array_equal(a, b) and np.ptp(a) > 50 else f"{a.shape}, {p.stderr[:100]} {q.stderr[:100]}"
    k.record(8, "own", "e3d draw town.scene, and draw in run", k.attempt(drawn))
    f = d / "alone"; f.write_text(f"add robot model file=parts/robot.glb\n")  # the contract: the same as the glTF file by itself
    w = World(); w.open(f)
    for name in (f, d / "parts" / "robot.glb"):
        k.record(8, "own", f"{name.name} by itself, one a scene file without an ending", k.attempt(lambda: tree_is(w.rows())(k.json.loads(k.cli("tree", name).stdout))))
    bad = {"unknown word": "add a node\nbuild a house\n", "a command that is not for files": "add a node\nremove a\n", "no parent": "add a/b node\n", "name twice": "add a node\nadd a node\n", "no file": "add a model file=nothing.glb\n", "open quote": 'add a model file="parts/box.glb\n',
           "inside itself": "add a node\nadd a/me model file=bad.scene\n", "around a corner": "add a model file=corner.scene\n", "a broken model": "add a model file=broken.glb\n"}
    (d / "corner.scene").write_text("add b model file=bad.scene\n"); (d / "broken.glb").write_bytes((d / "parts" / "box.glb").read_bytes()[:200])
    for name, text in bad.items():
        def refused():
            (d / "bad.scene").write_text(text); p = k.cli("tree", d / "bad.scene")
            return None if p.returncode == 1 and not p.stdout and len(p.stderr.strip().splitlines()) == 1 else f"exit {p.returncode}, {p.stdout[:80]!r} {p.stderr[:200]!r}"
        k.record(8, "own", f"a scene file with {name}", k.attempt(refused))
        k.record(8, "own", f"run refuses a scene file with {name}", k.attempt(lambda: None if list(k.json.loads(k.cli("run", d / "bad.scene", input="").stdout.splitlines()[0])) == ["error"] else "no error"))


def about_y(degrees):
    a = np.radians(degrees)
    return np.array([[np.cos(a), 0, np.sin(a)], [0, 1, 0], [-np.sin(a), 0, np.cos(a)]])


def _turn(x, y, z):
    """Ry Rx Rz as a quaternion."""
    def mul(a, b):
        return [a[3] * b[0] + a[0] * b[3] + a[1] * b[2] - a[2] * b[1], a[3] * b[1] - a[0] * b[2] + a[1] * b[3] + a[2] * b[0], a[3] * b[2] + a[0] * b[1] - a[1] * b[0] + a[2] * b[3], a[3] * b[3] - a[0] * b[0] - a[1] * b[1] - a[2] * b[2]]
    return mul(mul(quat((0, 1, 0), y), quat((1, 0, 0), x)), quat((0, 0, 1), z))


def intent9():
    d = parts(); f = d / "family.scene"
    f.write_text("""# r has two children, and the first has one of its own. d is a second root.
add r node
add r/a node
add r/b node
add r/a/c node
add d node
script d probe
script r/a/c probe
script r/b probe
script r probe
script r/a probe
""")
    t = Typed("family", 9, f, says="enter r, enter r/a, enter r/a/c, enter r/b, enter d, ready r/a/c, ready r/a, ready r/b, ready r, ready d")
    t.type("step 0.1", says="frame r, frame r/a, frame r/a/c, frame r/b, frame d"); t.type("set r pos=1,0,0", says="")
    t.type("move r/a d", says="exit r/a/c, exit r/a, enter d/a, enter d/a/c"); t.type("step 0.1", says="frame r, frame r/b, frame d, frame d/a, frame d/a/c")
    t.type("add r/e node", says=""); t.type("script r/e probe", says="enter r/e, ready r/e"); t.type("move r/b r/e", says="exit r/b, enter r/e/b"); t.type("move r/b d", "remove r/b", "move r r/e/b", ok=False, says="")
    t.type("remove r", says="exit r/e/b, exit r/e, exit r"); t.type("step 0.3", says="frame d, frame d/a, frame d/a/c"); t.type("add r node", says=""); t.type("step 0", says="frame d, frame d/a, frame d/a/c"); t.tree()
    (d / "young.scene").write_text("add y node\nadd y/k node\nscript y probe\nscript y/k probe\n"); young = d / "young.scene"
    t.type("add r/n model file=live/young.scene", says="enter r/n/y, enter r/n/y/k, ready r/n/y/k, ready r/n/y"); t.type("step 0.1", says="frame d, frame d/a, frame d/a/c, frame r/n/y, frame r/n/y/k"); t.type("remove r", says="exit r/n/y/k, exit r/n/y"); t.tree()
    # The same family, made to change itself. The third column is worked out by hand.
    p = "add r node\nadd r/a node\nadd r/x node\nadd r/x/c node\nadd r/b node\nadd q node\nadd q/z node\n"; opened = "enter r, enter r/a, enter r/x, enter r/x/c, enter r/b, enter q, enter q/z, ready r/a, ready r/x/c, ready r/x, ready r/b, ready r, ready q/z, ready q"; frame = "frame r, frame r/a, frame r/x, frame r/x/c, frame r/b, frame q, frame q/z"
    cases = [("frame", "remove r/b", "step 1", "frame r, frame r/a, frame r/x, exit r/b, frame r/x/c, frame q, frame q/z", True), ("frame", "remove r/a", "step 1", "frame r, frame r/a, frame r/x, exit r/a, frame r/x/c, frame r/b, frame q, frame q/z", True),
             ("frame", "remove r/x", "step 1", "frame r, frame r/a, frame r/x, exit r/x/c, exit r/x, frame r/b, frame q, frame q/z", True), ("frame", "move r/b q", "step 1", "frame r, frame r/a, frame r/x, exit r/b, enter q/b, frame r/x/c, frame q, frame q/z", True),
             ("frame", "later remove r/b", "step 1", "frame r, frame r/a, frame r/x, frame r/x/c, frame r/b, frame q, frame q/z, exit r/b", True), ("frame", "add r/x node", "step 1", frame, False), ("frame", "move r/x/c r", "step 1", "frame r, frame r/a, frame r/x, exit r/x/c, enter r/c, frame r/b, frame q, frame q/z", True),
             ("frame", f"add r/m model file={young}", "step 1", "frame r, frame r/a, frame r/x, enter r/m/y, enter r/m/y/k, ready r/m/y/k, ready r/m/y, frame r/x/c, frame r/b, frame q, frame q/z", True),
             ("ready", f"add r/x/m model file={young}", None, opened.replace("ready r/x, ", "ready r/x, enter r/x/m/y, enter r/x/m/y/k, ready r/x/m/y/k, ready r/x/m/y, "), True), ("enter", f"add r/x/m model file={young}", None, opened.replace("enter r/x, ", "enter r/x, enter r/x/m/y, enter r/x/m/y/k, ").replace("ready r/x, ", "ready r/x/m/y/k, ready r/x/m/y, ready r/x, "), True),
             ("exit", "remove r/b", "remove r", "exit r/b, exit r/x/c, exit r/x, exit r/a, exit r", False), ("exit", "add r/x/new node", "remove r", "exit r/b, exit r/x/c, exit r/x, exit r/a, exit r", False), ("exit", "move q/z r/x", "remove r", "exit r/b, exit r/x/c, exit r/x, exit r/a, exit r", False),
             ("exit", "add q/new node", "remove r", "exit r/b, exit r/x/c, exit r/x, exit r/a, exit r", True), ("exit", "remove q/z", "remove r", "exit r/b, exit r/x/c, exit r/x, exit q/z, exit r/a, exit r", True),
             ("enter", "remove r/b", None, opened, False), ("enter", "move r/a q", None, opened, False), ("enter", "add r/new node", None, opened, False), ("enter", "remove r/x/c", None, opened.replace("enter r/x/c, ", "").replace("ready r/x/c, ", ""), True), ("enter", "remove q/z", None, opened.replace(", enter q/z", "").replace("ready q/z, ", ""), True),
             ("ready", "remove r/b", None, opened, False), ("ready", "move r/x/c q", None, opened.replace("ready r/x, ", "ready r/x, exit r/x/c, enter q/c, "), True), ("ready", "later remove r/a", None, opened + ", exit r/a", True), ("ready", "add r/x/new node", None, opened, True)]
    for i, (on, do, line, says, fine) in enumerate(cases):
        g = d / f"self{i}.scene"; g.write_text(p + "".join(f"script {n} probe" + (f' on={on} do="{do}"' if n == "r/x" else "") + "\n" for n in ("r", "r/a", "r/x", "r/x/c", "r/b", "q", "q/z")))
        t = Typed(f"in {on}: {do.replace(str(d), '')}", 9, g, says=opened if line else says)
        if line:
            t.type(line, says=says)
        assert t.w.dos[-1][2] == fine, (on, do, t.w.dos)
        t.s.ask("# here", None); t.tree(); t.type("step 0.5"); t.type("remove q"); t.tree()
    t = Typed("later at once", 9, folder=d); t.type("later add a node", "later add a/b node pos=1,2,3", "later remove c", "later"); t.tree()    # A line that only goes wrong for a script leaves the scene as it was, and spin takes its turn beside probe.
    t.type("script a spin speed=30", 'script a/b probe on=frame do="move a a/b"', "step 1", "step 1"); t.tree(); t.type("script a dance", "script a probe on=lunch do=tree", "script nobody spin", "script a spin speed=fast", ok=False); t.type("step 0.5"); t.tree()
    # Forty lines at a time from a fixed seed. Each is typed only where the contract says what has to come.
    for seed in range(14):
        rng = random.Random(900 + seed); t = Typed(f"made up {seed}", 9, folder=d); t.type("add a node", "add a/b node pos=1,0,0", "add a/c node", "add a/b/d node turn=0,90,0", "add e node", *(["script a probe", "script a/b/d probe"]))
        for i, line in enumerate(wander(rng, t.w, 40, change=seed % 7 < 6)):
            t.type(line)
            if i % 8 == 7:
                t.tree()
        t.tree()
        if seed % 7 == 6:
            t.saved(d / "saved" / f"made{seed}.scene", look=False)
