"""Intents 10, 11, 13 and 14: a pane typed into, films read back, pictures compared, and processor time from outside.

What hangs on the clock waits long and asks little, since the machine is shared: it waits until something is so, and not a fixed time.
"""
import base64, codecs, contextlib, fcntl, io, json, os, pty, re, select, signal, struct, subprocess, termios, time, zlib
import numpy as np
from PIL import Image
import lab, live
from scenes import node, quat, write

LONG = 40  # seconds to wait for something that a quiet machine does at once


def scenes():
    d = live.parts()
    if (d / "totem.glb").exists():
        return d
    # The box round it goes from -1.5,0,-1 to 1.5,2,0.8, so its middle is 0,1,-0.1.
    write(d / "totem.glb", [node("red", shape="box", s=0.5, t=(-1, 0.5, 0), color=(0.9, 0.1, 0.05)), node("blue", shape="box", s=0.3, t=(1.2, 0.3, 0.5), color=(0.05, 0.3, 0.9)), node("post", shape="box", s=(0.2, 1, 0.2), t=(0, 1, -0.8), color=(0.9, 0.9, 0.1))], "glb")
    f = lab.File(); card = f.paint((1, 0.6, 0.2), unlit=True); i = f.put("card", mesh=f.shape("quad", card, "both"), translation=[-2, 0.5, 0], scale=[0.4, 0.4, 1]); f.eye(2)
    f.add("animations", {"name": "slide", "samplers": [{"input": f.accessor([[0], [2]], "SCALAR", bounds=True), "output": f.accessor([[-2, 0.5, 0], [2, 0.5, 0]], "VEC3")}], "channels": [{"sampler": 0, "target": {"node": i, "path": "translation"}}]})
    f.j["extensionsUsed"] = ["KHR_materials_unlit"]; f.save(d / "slide.glb", "glb")
    write(d / "card.glb", [node("card", shape="quad", side="both", s=0.3, t=(1.2, 0, 0), r=quat((1, 0, 0), -90), color=(1, 0.6, 0.2))], "glb", unlit=True)
    (d / "spin.scene").write_text("add eye camera pos=0,6,0 look=0,0,0 fov=40\nadd wheel node\nadd wheel/card model file=card.glb\nscript wheel spin speed=90\n")
    (d / "played.scene").write_text("# slides for 2 s and starts again\nadd s model file=slide.glb\nplay s slide\n"); (d / "once.scene").write_text("add s model file=slide.glb\nplay s slide once\n")
    return d


# ---- 11. film ----

def frames(file, w, h):
    p = subprocess.run(["ffmpeg", "-v", "error", "-i", str(file), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, timeout=300)
    return np.frombuffer(p.stdout, np.uint8).reshape(-1, h, w, 3).astype(float)


def spot(im):
    """The middle of the orange card, in pixels."""
    y, x = np.nonzero((im[..., 0] > 160) & (im[..., 2] < 170))
    return (x.mean() + 0.5, y.mean() + 0.5) if len(x) else (np.nan, np.nan)


def refused(p):
    return None if p.returncode == 1 and not p.stdout and len(p.stderr.strip().splitlines()) == 1 else f"exit {p.returncode}, {p.stdout[:80]!r} {p.stderr[:200]!r}"


def intent11():
    k = lab.run; d = scenes(); out = k.TMP / "out"

    def film(name, args, scene, count, fps, size, where=None, also=None):
        file = out / f"{name.replace(' ', '-')}.mp4"; p = k.cli("film", scene, "-o", file, *args, folder=d)

        def facts():
            if p.returncode or p.stderr:
                return f"exit {p.returncode}, {p.stderr[:200]}"
            s = json.loads(subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-show_streams", "-of", "json", str(file)], capture_output=True, text=True, timeout=300).stdout)["streams"]
            got = len(s), s[0]["codec_type"], int(s[0]["nb_read_frames"]), s[0]["width"], s[0]["height"], s[0]["avg_frame_rate"]
            return None if got == (1, "video", count, *size, f"{fps}/1") and abs(float(s[0]["duration"]) - count / fps) < 0.5 / fps else f"{got}, {s[0]['duration']} s, not {count} frames of {size} at {fps}"
        k.record(11, "program", f"{name}: size, count and length by ffprobe", k.attempt(facts))

        def places():
            a = frames(file, *size)
            for i in range(count):
                if (want := where(i)) and np.hypot(*np.subtract(spot(a[i]), want)) > 1:
                    return f"in frame {i} the card is at {spot(a[i])}, not {want}"
        if where:
            k.record(11, "spec", f"{name}: where the card is in each frame", k.attempt(places))
        if also:
            k.record(11, "own", f"{name}: beside draw", k.attempt(lambda: also(frames(file, *size))))

    def drawn(options, size, i):
        def check(a):
            f = out / "beside.png"; p = k.cli("draw", *options, "-o", f, "--size", f"{size[0]}x{size[1]}", folder=d); gap = np.abs(np.asarray(Image.open(f).convert("RGB"), float) - a[i]).mean()
            return None if gap <= 3 else f"{gap:.1f} of 255 away {p.stderr[:80]}"
        return check
    w, h = 96, 64; x = lambda t: ((-2 + 2 * t) / 3 + 1) / 2 * w  # the camera of the file shows 2 up and down, so 3 to each side
    slide = lambda fps: lambda i: None if i % (2 * fps) == 0 and i else (x(i / fps % 2), h / 2 * (1 - 0.5 / 2))
    film("short", ("--fps", 10, "--seconds", 1), "totem.glb", 10, 10, (640, 400), also=lambda a: drawn(("totem.glb",), (640, 400), 0)(a) or drawn(("totem.glb",), (640, 400), 9)(a))
    film("around again", ("--fps", 8, "--seconds", 3, "--size", "96x64", "--play", "slide"), "slide.glb", 24, 8, (w, h), slide(8), also=drawn(("slide.glb", "--play", "slide", "--time", "0.5"), (w, h), 20))
    film("half a second", ("--size=96x64", "--play=0", "--fps=30", "--seconds=0.5"), "slide.glb", 15, 30, (w, h), slide(30))
    film("nothing plays", ("--fps", 5, "--seconds", 2, "--size", "96x64"), "slide.glb", 10, 5, (w, h), lambda i: (x(0), h * 3 / 8))
    film("scene that plays", ("--fps", 8, "--seconds", 3, "--size", "96x64"), "played.scene", 24, 8, (w, h), slide(8))
    film("scene that plays once", ("--fps", 8, "--seconds", 3, "--size", "96x64"), "once.scene", 24, 8, (w, h), lambda i: (x(min(i / 8, 2)), h * 3 / 8))
    r = 1.2 / (6 * np.tan(np.radians(20))) * h / 2; turned = lambda fps: lambda i: (w / 2 + r * np.cos(np.radians(90 * i / fps)), h / 2 - r * np.sin(np.radians(90 * i / fps)))
    film("scene that spins", ("--fps", 12, "--seconds", 2, "--size", "96x64"), "spin.scene", 24, 12, (w, h), turned(12))
    film("one frame", ("--fps", 1, "--seconds", 1, "--size", "96x64"), "spin.scene", 1, 1, (w, h), turned(1))
    for name, args in (("no frames a second", ("slide.glb", "-o", out / "no.mp4", "--fps", 0, "--seconds", 1)), ("words for numbers", ("slide.glb", "-o", out / "no.mp4", "--fps", "ten", "--seconds", 1)), ("no scene", ("nothing.glb", "-o", out / "no.mp4", "--fps", 5, "--seconds", 1)),
                       ("a folder that is not there", ("slide.glb", "-o", out / "nowhere" / "no.mp4", "--fps", 5, "--seconds", 1)), ("no name for the film", ("slide.glb", "--fps", 5, "--seconds", 1)), ("an animation it does not have", ("slide.glb", "-o", out / "no.mp4", "--fps", 5, "--seconds", 1, "--play", "gallop"))):
        k.record(11, "own", f"refuses {name}", k.attempt(lambda: refused(k.cli("film", *args, folder=d))))


# ---- 13. compare ----

def intent13():
    import flip_evaluator
    k = lab.run; scenes(); d = k.TMP / "compare"; d.mkdir(exist_ok=True); rng = np.random.default_rng(13)

    def put(name, a, **more):
        im = a if isinstance(a, Image.Image) else Image.fromarray(np.clip(np.round(a), 0, 255).astype(np.uint8)); im.save(d / name, **more)
        return name
    photo = np.asarray(Image.open(k.ASSETS / "samples" / "Models" / "Avocado" / "glTF" / "Avocado_baseColor.png").convert("RGB").resize((160, 120), Image.BOX), float)
    y, x = np.mgrid[:90, :140]; wave = np.stack([127 + 120 * np.sin(x / 5), 127 + 120 * np.sin(y / 9 + x / 30), 60 + x], -1); dots = wave.copy(); dots[::7, ::7] = 255
    pairs = [("photo and noise", photo, photo + rng.normal(0, 12, photo.shape)), ("photo and more noise", photo, photo + rng.normal(0, 45, photo.shape)), ("photo a pixel to the side", photo, np.roll(photo, 1, 1)), ("photo and another colour", photo, photo[..., ::-1]),
             ("waves and dots", wave, dots), ("waves and light", wave, wave * 0.6 + 100), ("black and white", 0 * wave, 0 * wave + 255), ("one pixel", photo, np.where((np.indices((120, 160)) == [[[60]], [[80]]]).all(0)[..., None], 255 - photo, photo)), ("small", wave[:3, :5], dots[2:5, 1:6]), ("a single pixel", wave[:1, :1], wave[4:5, 9:10]), ("a tall one", photo[:, :9], photo[:, 9:18])]
    said = {}

    def ask(a, b, *more):
        p = k.cli("compare", a, b, *more, folder=d)
        if p.returncode or p.stderr:
            raise ValueError(f"exit {p.returncode}, {p.stderr[:200]}")
        a = json.loads(p.stdout)
        if list(a) != ["flip", "max", "same", "size"]:
            raise ValueError(f"answers {a}")
        return a

    def ramp(m):
        stops = np.array([(16, 8, 26), (55, 13, 77), (168, 112, 255), (255, 94, 135), (255, 255, 255)], float)
        return np.stack([np.interp(m, np.linspace(0, 1, 5), stops[:, c]) for c in range(3)], -1)
    for i, (name, a, b) in enumerate(pairs):
        a, b = put(f"{i}-a.png", a), put(f"{i}-b.png", b); pa, pb = (np.asarray(Image.open(d / n), np.float32) / 255 for n in (a, b))
        fmap, mean, _ = flip_evaluator.evaluate(pa, pb, "LDR", inputsRGB=True, applyMagma=False, computeMeanError=True, parameters={"ppd": 67.0}); fmap = np.asarray(fmap, float).reshape(pa.shape[:2])

        def program():
            g = said[name] = ask(a, b, "-o", f"{i}-diff.png")
            return None if abs(g["flip"] - mean) <= 1e-3 and abs(g["max"] - fmap.max()) <= 2e-3 and g["same"] is False and g["size"] == [pa.shape[1], pa.shape[0]] else f"{g}, not {mean:.5f} and {fmap.max():.5f}"
        k.record(13, "program", f"{name}: as FLIP says", k.attempt(program))

        def picture():
            im = np.asarray(Image.open(d / f"{i}-diff.png").convert("RGB"), float)
            return lab.off(im, ramp(fmap), 3) if im.shape == pa.shape else f"{im.shape}"
        k.record(13, "program", f"{name}: the picture of the difference", k.attempt(picture))
        k.record(13, "own", f"{name}: the other way round", k.attempt(lambda: None if abs((g := ask(b, a))["flip"] - said[name]["flip"]) <= 1e-5 and abs(g["max"] - said[name]["max"]) <= 1e-4 else f"{g}, not {said[name]}"))
    k.record(13, "own", "more noise is more difference", k.attempt(lambda: None if 0 < said["one pixel"]["flip"] < said["photo and noise"]["flip"] < said["photo and more noise"]["flip"] < said["black and white"]["flip"] else str(said)))

    def itself():
        put("again.png", Image.open(d / "0-a.png"), compress_level=0, optimize=False); nothing = {"flip": 0, "max": 0, "same": True, "size": [160, 120]}
        a, b = ask("0-a.png", "0-a.png", "-o", "none.png"), ask("0-a.png", "again.png"); im = np.asarray(Image.open(d / "none.png").convert("RGB"))
        return None if a == b == nothing and (im == [16, 8, 26]).all() else f"{a}, {b}, {im[0, 0]}"
    k.record(13, "own", "a picture and itself, packed another way", k.attempt(itself))

    def least():
        a = np.asarray(Image.open(d / "0-a.png")).copy(); a[5, 5, 1] ^= 1; put("least.png", a); g = ask("0-a.png", "least.png")
        return None if g["same"] is False and 0 <= g["flip"] < 1e-4 else str(g)
    k.record(13, "own", "one step of one colour of one pixel is not the same", k.attempt(least))

    def drawings():
        for n, more in (("one.png", ()), ("two.png", ()), ("off.png", ("--exposure", "0.7"))):
            k.cli("draw", k.TMP / "live" / "totem.glb", "-o", d / n, *more)
        a, b = ask("one.png", "two.png"), ask("one.png", "off.png")
        return None if a["same"] and a["flip"] == 0 and a["size"] == [640, 400] and not b["same"] and b["flip"] > 0.01 else f"{a} {b}"
    k.record(13, "own", "two pictures of e3d", k.attempt(drawings)); put("text.txt.png", photo); (d / "text.png").write_text("no picture")
    for name, args in (("two sizes", ("0-a.png", "4-a.png")), ("one name", ("0-a.png",)), ("no file", ("0-a.png", "nothing.png")), ("text", ("0-a.png", "text.png")), ("three names", ("0-a.png", "0-b.png", "1-b.png")), ("a folder that is not there", ("0-a.png", "0-b.png", "-o", "nowhere/x.png"))):
        k.record(13, "own", f"refuses {name}", k.attempt(lambda: refused(k.cli("compare", *args, folder=d))))
    pair = (d / "0-a.png", d / "0-b.png"); plain = k.attempt(lambda: ask(*pair))
    for name, args, more in (("--json", ("--json",), {}), ("NO_COLOR", (), {"NO_COLOR": "1"}), ("TERM=dumb", (), {"TERM": "dumb"})):
        k.record(13, "own", f"plain in a terminal with {name}", k.attempt(lambda: None if json.loads(k.terminal("compare", *pair, *args, **more)) == plain else "another answer than in a pipe"))

    def report(command, *names, **more):
        text = k.terminal(command, *names, **more); used = {tuple(map(int, c)) for c in re.findall(r"[34]8;2;(\d+);(\d+);(\d+)", text)}; stops = np.array([(168, 112, 255), (0, 176, 255), (255, 94, 135), (168, 112, 255)], float)
        fixed = {(16, 8, 26), (230, 230, 230), (150, 150, 150), (41, 201, 121), (79, 163, 255), (251, 183, 41), (255, 92, 92), (138, 138, 138)}; neon = {(184, 44, 255), (55, 13, 77)}
        line = np.array([a + (b - a) * u for a, b in zip(stops, stops[1:]) for u in np.linspace(0, 1, 400)]); odd = [c for c in used - fixed - neon if np.abs(line - c).max(1).min() > 1.5]
        return "no colour at all" if not used else f"colours that LOOK.md does not have: {odd}" if odd else None if bool(used & neon) == ("PH_PANE" in more) else f"neon is {'' if used & neon else 'not '}there"
    for command, names in (("compare", pair), ("tree", (k.TMP / "live" / "totem.glb",))):
        k.record(13, "own", f"the colours of {command} in a terminal", k.attempt(report, command, *names)); k.record(13, "own", f"the colours of {command} in ph", k.attempt(lambda: report(command, *names, PH_PANE="1")))


# ---- 14. speed ----

def stone():
    """A wavy ball of 100352 triangles with a texture and a lamp."""
    d = scenes(); rows, cols = 224, 224; v, u = np.mgrid[:rows + 1, :cols + 1]; a, b = v / rows * np.pi, u / cols * 2 * np.pi; r = 1 + 0.12 * np.sin(6 * a) * np.sin(9 * b)
    p = np.stack([r * np.sin(a) * np.cos(b), r * np.cos(a), r * np.sin(a) * np.sin(b)], -1).reshape(-1, 3); i = (np.arange(rows)[:, None] * (cols + 1) + np.arange(cols)).ravel(); j = i + cols + 1; tri = np.r_[np.c_[i, i + 1, j], np.c_[i + 1, j + 1, j]]  # 100352 triangles
    y, x = np.mgrid[:512, :512]; f = lab.File(); skin = f.paint(rough=0.5, base={"index": f.picture(np.stack([(x ^ y) % 256, x // 2, 255 - y // 2], -1).astype(np.uint8))}, doubleSided=True)
    prim = {"attributes": {"POSITION": f.accessor(p, "VEC3", bounds=True), "NORMAL": f.accessor(p / np.linalg.norm(p, axis=1, keepdims=True), "VEC3"), "TEXCOORD_0": f.accessor(np.c_[(u / cols).ravel(), (v / rows).ravel()], "VEC2")}, "indices": f.accessor(tri.ravel(), "SCALAR", 5125), "material": skin}
    f.put("stone", mesh=f.add("meshes", {"primitives": [prim]})); f.lamp("point", translation=[3, 3, 4], intensity=60); f.j["extensionsUsed"] = ["KHR_lights_punctual"]; f.save(d / "stone.glb", "glb")
    return d


def intent14():
    k = lab.run; d = stone(); out = k.TMP / "out"

    def spent(count):
        """Processor time of one e3d that draws count pictures, each from a place of its own."""
        (out / "speed.txt").write_text("".join(f"draw {out / f'speed{n}.png'} eye={2.2 * np.sin(n)},{0.5 + n / 9},{2.2 * np.cos(n)} look=0,0,0 threads=1 smooth=1\n" for n in range(count)))
        with open(out / "speed.txt") as i, open(out / "speed.out", "w") as o:
            q = subprocess.Popen([str(k.E3D), "run", str(d / "stone.glb")], stdin=i, stdout=o, stderr=o, cwd=k.TMP); _, status, use = os.wait4(q.pid, 0); q.returncode = status
        lines = (out / "speed.out").read_text().splitlines()
        if status or [json.loads(l) for l in lines] != [{"ok": True}] * (count + 1):
            raise ValueError(f"exit {status}, {lines[:2]}")
        return use.ru_utime + use.ru_stime

    def fast():
        best = min((spent(9) - spent(1)) / 8 for _ in range(4)); im = np.asarray(Image.open(out / "speed0.png").convert("RGB"))
        return "no picture" if im.shape != (400, 640, 3) or np.ptp(im) < 100 else None if best <= 0.25 else f"{best * 1000:.0f} ms of processor time a picture, not 250 (depends on the machine)"
    k.record(14, "own", "100352 triangles with a texture and a lamp, one thread", k.attempt(fast))

    def alike(command, name, *more):
        got = []
        for n in (1, 2, 5, None):
            to = out / f"threads-{command}-{n}"; to = to.with_suffix(".png") if command == "draw" else to; q = k.cli(command, d / "stone.glb", "-o", to, *more, *(("--threads", n) if n else ())); got.append((q.stderr[:200], (to if command == "draw" else to / name).read_bytes()))
        return None if len(set(got)) == 1 else f"another result: {[e for e, _ in got]}"
    k.record(14, "own", "draw is the same with 1, 2, 5 and all threads", k.attempt(alike, "draw", "")); k.record(14, "own", "raw is the same with 1, 2, 5 and all threads", k.attempt(alike, "raw", "position.npy", "--show", "position,node", "--size", "200x120"))


# ---- 10. view ----

HOLD = re.compile(rb"\x1b(\[[0-9;:?<>=$ ]*)?$")
APART = re.compile(r"\x1b[_P\]].*?(?:\x1b\\|\x07)|\x1b\[[<>=][0-9;:]*[a-zA-Z]|\x1b\[[0-9;?]*[$ ][a-zA-Z]", re.S)


class Pane:
    """A terminal of our own with a shell in it that runs e3d view. shows: it can show pictures by the kitty protocol, else it is plain."""
    def __init__(s, *args, cols=80, rows=24, shows=False, under=(), tall=16, **more):
        import pyte
        k = s.k = lab.run; s.notes = k.TMP / "out" / f"pane{time.monotonic_ns()}"; s.notes.mkdir(); s.shows = shows; s.tall = tall; s.screen = pyte.Screen(cols, rows); s.stream = pyte.Stream(s.screen); s.raw = b""; s.rest = b""; s.pictures = []; s.parts = None
        s.master, slave = pty.openpty(); s.size(cols, rows); known = {n: v for n, v in os.environ.items() if n not in ("PH_PANE", "NO_COLOR", "TMUX", "KITTY_WINDOW_ID", "TERM_PROGRAM", "GHOSTTY_RESOURCES_DIR")}

        def own():
            fcntl.ioctl(0, termios.TIOCSCTTY, 0)
        script = 'trap : INT; /bin/stty -g >"$0/before"; "$@"; echo $? >"$0/code"; /bin/stty -g >"$0/after"'
        s.p = subprocess.Popen(["/bin/sh", "-c", script, str(s.notes), *under, str(k.E3D), *map(str, k.flagged(("view", *args)))], stdin=slave, stdout=slave, stderr=slave, cwd=k.TMP, start_new_session=True, preexec_fn=own, env={**known, "TERM": "xterm-kitty" if shows else "xterm-256color", "COLORTERM": "truecolor", **more}); os.close(slave)

    def size(s, cols, rows):
        fcntl.ioctl(s.master, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, *((cols * 8, rows * s.tall) if s.shows else (0, 0))))

    def resize(s, cols, rows):
        s.screen.resize(rows, cols); s.size(cols, rows)

    def type(s, keys):
        os.write(s.master, keys.encode())

    def read(s, wait=0.05):
        """Takes in what has come, answers what a terminal answers. False when the other side has gone."""
        if not select.select([s.master], [], [], wait)[0]:
            return True
        try:
            new = os.read(s.master, 1 << 20)
        except OSError:
            return False
        if not new:
            return False
        s.raw += new; data = s.rest + new; m = HOLD.search(data[-60:]); whole = max(0, len(data) - 60) + m.start() if m else len(data)
        for opens in (b"\x1b_", b"\x1bP", b"\x1b]"):  # a long command that has not come to its end is kept for later
            if (o := data.rfind(opens)) >= 0 and data.find(b"\x1b\\", o) < 0 and data.find(b"\x07", o) < 0:
                whole = min(whole, o)
        s.rest = data[whole:]; data = data[:whole]; cut = len(data)
        for back in range(1, 4):  # a letter of several bytes may be cut in the middle
            if back <= len(data) and data[-back] >= 0xC0:
                cut = len(data) - back if back < (2 if data[-back] < 0xE0 else 3 if data[-back] < 0xF0 else 4) else cut
                break
        s.rest = data[cut:] + s.rest; text = data[:cut].decode("utf-8", "replace")
        for q, body in re.findall(r"\x1b\[(0?c|6n|14t|16t|18t|\?2026\$p)|\x1b_G(.*?)\x1b\\", text, re.S):  # in the order they came
            if not q:
                s.kitty(body)
                continue
            say = {"6n": f"\x1b[{s.screen.cursor.y + 1};{s.screen.cursor.x + 1}R", "?2026$p": "\x1b[?2026;2$y", "18t": f"\x1b[8;{s.screen.lines};{s.screen.columns}t"}.get(q, "\x1b[?62;22c" if q.endswith("c") else "" if not s.shows else f"\x1b[6;{s.tall};8t" if q == "16t" else f"\x1b[4;{s.screen.lines * s.tall};{s.screen.columns * 8}t")
            s.type(say)
        s.stream.feed(APART.sub("", text))
        return True

    def kitty(s, body):
        keys, _, load = body.partition(";"); o = dict(p.split("=", 1) for p in keys.split(",") if "=" in p)
        if o.get("a") == "q":
            if s.shows:
                s.type(f"\x1b_Gi={o.get('i', 0)};OK\x1b\\")
            return
        if o.get("a", "t") in "tT" or s.parts:
            if s.parts is None:
                s.parts = [o, ""]
            s.parts[1] += load
            if o.get("m") != "1":
                (o, load), s.parts = s.parts, None; data = base64.b64decode(load)
                if o.get("t", "d") in "ft":
                    data = open(data.decode(), "rb").read()
                data = zlib.decompress(data) if o.get("o") == "z" else data
                s.pictures.append(np.asarray(Image.open(io.BytesIO(data)).convert("RGB"), float) if o.get("f") == "100" else np.frombuffer(data, np.uint8).reshape(int(o["v"]), int(o["s"]), -1)[..., :3].astype(float))

    def picture(s):
        """The dots that the half blocks make, and the row below them. None before there are any."""
        if s.shows:
            return s.pictures[-1] if s.pictures else None
        lines = [[s.screen.buffer[y][x] for x in range(s.screen.columns)] for y in range(s.screen.lines)]; rows = [y for y, l in enumerate(lines) if any(c.data in "▀▄" for c in l)]
        if not rows:
            return None
        rgb = lambda c: [int(c[i:i + 2], 16) for i in (0, 2, 4)] if re.fullmatch("[0-9a-f]{6}", c) else [-1] * 3
        s.under = rows[-1] + 1; two = np.array([[(rgb(c.fg), rgb(c.bg)) if c.data == "▀" else (rgb(c.bg), rgb(c.fg)) if c.data == "▄" else (rgb(c.fg),) * 2 if c.data == "█" else (rgb(c.bg),) * 2 for c in l] for l in lines[rows[0]:s.under]], float)  # rows, columns, 2, 3
        dots = two.transpose(0, 2, 1, 3).reshape(-1, two.shape[1], 3); there = np.flatnonzero((dots >= 0).all(2).all(0))
        return dots[:, there[0]:there[-1] + 1] if len(there) else None

    def until(s, so, wait=LONG):
        """Reads on until so() holds. Gives what it said, or None."""
        end = time.monotonic() + wait
        while time.monotonic() < end:
            alive = s.read()
            if not select.select([s.master], [], [], 0)[0] or not alive:
                if got := so():
                    return got
            if not alive:
                return None

    def still(s, quiet=0.8, wait=LONG, first=None):
        """The picture when it has not changed for a while, and how long the change took from its first to its last step."""
        state = dict(last=first, since=time.monotonic(), first=None, end=0)

        def so():
            p = s.picture(); now = time.monotonic()
            if p is not None and (state["last"] is None or p.shape != state["last"].shape or (p != state["last"]).any()):
                state.update(last=p, since=now, first=state["first"] or now, end=now)
            return state["last"] is not None and now - state["since"] > quiet
        if not s.until(so, wait):
            raise ValueError("no picture" if state["last"] is None else "the picture does not come to rest")
        s.took = state["end"] - (state["first"] or 0)
        return state["last"]

    def press(s, keys, wait=15):
        """Types keys and gives the picture that they end in. took says how long it was on its way."""
        old = s.picture(); s.type(keys); s.changed(old, wait)
        return s.still(first=old)

    def changed(s, old, wait=15):
        s.until(lambda: (p := s.picture()) is not None and (old is None or p.shape != old.shape or bool((p != old).any())), wait)

    def end(s, key):
        """Types the key that ends it. Says what is not as it was before."""
        if key:
            s.type(key)
        s.until(lambda: (s.notes / "after").exists() and (s.notes / "after").read_text().strip()); s.read(0.2); text = s.raw.decode("utf-8", "replace"); modes = {}
        for names, on in re.findall(r"\x1b\[\?([0-9;]+)([hl])", text):
            modes.update({n: on for n in names.split(";")})
        left = [n for n, on in modes.items() if on != ("h" if n in ("25", "7") else "l")]; note = lambda n: re.sub(r"lflag=(\w+)", lambda m: f"lflag={int(m[1], 16) & ~0x20000000:x}", (s.notes / n).read_text().strip()) if (s.notes / n).exists() else "still running"; c = s.screen.cursor.attrs
        return f"it does not end" if note("after") == "still running" else f"stty {note('before')} became {note('after')}" if note("before") != note("after") else f"modes left as they are: {left}" if left else f"colours stay: {c.fg} {c.bg}" if (c.fg, c.bg, c.reverse, c.bold) != ("default", "default", False, False) else \
            f"exit {note('code')}" if key == "q" and note("code") != "0" else "the keyboard stays changed" if len(re.findall(r"\x1b\[>[0-9]*u", text)) != len(re.findall(r"\x1b\[<[0-9]*u", text)) else None

    def close(s):
        with contextlib.suppress(OSError):
            os.killpg(s.p.pid, signal.SIGKILL)
        os.close(s.master); s.p.wait()


def around(eye, look, yaw, pitch, middle=(0, 1, -0.1)):
    """The camera turned about the middle: to the side about the upright line, up and down about its own right side."""
    e, l, m = (np.array(v, float) for v in (eye, look, middle)); turn = live.about_y(yaw); f = turn @ (l - e); right = np.cross(f, [0, 1, 0]); right /= np.linalg.norm(right); a = np.radians(pitch)
    tilt = lambda v: v * np.cos(a) + np.cross(right, v) * np.sin(a) + right * (right @ v) * (1 - np.cos(a))
    return m + tilt(turn @ (e - m)), m + tilt(turn @ (l - m))


class Guess:
    """draw from many places at the size of the picture seen, to say from which of them it was seen."""
    def __init__(g, scene, turns, camera=None, more=""):
        g.scene, g.turns, g.camera, g.more, g.made = scene, turns, camera, more, {}

    def __call__(g, seen):
        k = lab.run; h, w = seen.shape[:2]; key = w, h
        if key not in g.made:
            lines, files = [], []
            for yaw, pitch in g.turns:
                size = (w, h)
                if g.camera:
                    eye, look = g.camera
                else:  # the view that fits: a ball of half the diagonal touches the nearer edges
                    half = np.arctan(np.tan(np.radians(22.5)) * min(1, w / h)); look = np.array([0, 1, -0.1]); eye = look + np.array([0.5, 0.4, 1]) / np.linalg.norm([0.5, 0.4, 1]) * np.linalg.norm([1.5, 1, 0.9]) / np.sin(half)
                eye, look = around(eye, look, yaw, pitch); files.append(k.TMP / "out" / f"guess-{len(g.made)}-{id(g)}-{len(files)}.png")
                lines.append(f"draw {files[-1]} size={w}x{h} eye={','.join(map(repr, map(float, eye)))} look={','.join(map(repr, map(float, look)))} fov=45 {g.more}")
            p = k.cli("run", g.scene, input="\n".join(lines) + "\n")
            if '"error"' in p.stdout or p.stderr:
                raise ValueError(p.stdout[:200] + p.stderr[:200])
            g.made[key] = np.array([np.asarray(Image.open(f).convert("RGB"), float) for f in files])
        gaps = np.abs(g.made[key] - seen).mean((1, 2, 3)); best = int(gaps.argmin()); g.odd = (np.abs(g.made[key][best] - seen) > 2).any(2).mean()
        return g.turns[best], gaps[best]


def intent10():
    k = lab.run; d = scenes(); totem = d / "totem.glb"; signs = {}

    def step(name, check):
        k.record(10, "own", name, k.attempt(check))

    @contextlib.contextmanager
    def pane(*args, **more):
        p = Pane(*args, **more)
        try:
            yield p
        finally:
            p.close()

    def at(p, guess, want, slack=4):
        """slack 0 asks for the very picture of draw. Half blocks may be a smaller copy of a larger picture."""
        turn, gap = guess(p.still())
        return None if turn == want and (gap <= slack if slack else guess.odd <= 1e-3) else f"looks like {turn} with {gap:.1f} of 255 to go and {guess.odd:.1%} of the dots off, not {want}"

    def fits(p):
        seen = p.picture(); h, w = seen.shape[:2]; under = "".join(p.screen.buffer[p.under][x].data for x in range(p.screen.columns)) if p.under < p.screen.lines else ""
        return "no line of text below the picture" if not under.strip() else None if w <= p.screen.columns and h <= 2 * (p.screen.lines - 1) and (w >= 0.6 * p.screen.columns or h >= 1.2 * (p.screen.lines - 1)) else f"{w}x{h} dots in {p.screen.columns}x{p.screen.lines} cells"
    turns = [(yaw, 0) for yaw in range(-40, 41, 10)] + [(yaw, pitch) for yaw in (-10, 0, 10) for pitch in (-20, -10, 10, 20)]; fit = Guess(totem, turns)
    with pane(totem) as p:  # the short form, as it is typed
        step("starts with the picture that draw gives", lambda: at(p, fit, (0, 0))); step("fills the pane, with a line of text below", lambda: fits(p)); took = []

        def press(keys, want):
            p.press(keys, 2 if keys == "x" else 15); took.append(p.took if keys != "x" else 0)
            return at(p, fit, want)

        def left():
            turn, gap = fit(p.press("\x1b[D")); took.append(p.took); signs["side"] = turn[0]
            return None if turn in ((10, 0), (-10, 0)) and gap <= 4 else f"looks like {turn}, {gap:.1f} to go"
        step("left turns it by 10 degrees", left); s = lambda: signs.get("side", 10)
        step("left twice more, fast", lambda: press("\x1b[D\x1b[D", (3 * s(), 0))); step("right four times goes back over the start", lambda: press("\x1b[C" * 4, (-s(), 0)))

        def up():
            turn, gap = fit(p.press("\x1b[A")); took.append(p.took); signs["up"] = turn[1]
            return None if turn in ((-s(), 10), (-s(), -10)) and gap <= 4 else f"looks like {turn}, {gap:.1f} to go"
        step("up turns it by 10 degrees the other way", up); step("down twice", lambda: press("\x1b[B\x1b[B", (-s(), -signs.get("up", 10)))); step("left and up again is where it began", lambda: press("\x1b[D\x1b[A", (0, 0)))
        step("a key that means nothing changes nothing", lambda: press("x", (0, 0)))
        step("the picture moves there and does not jump (clock)", lambda: None if len(took) and max(took) >= 0.08 else f"all steps of a change within {max(took, default=0) * 1000:.0f} ms")
        yellow = lambda im: ((im[..., 0] - im[..., 2]) > 60).sum() + ((im[..., 2] - im[..., 0]) > 110).sum(); sizes = [yellow(p.picture()) if p.picture() is not None else 0]

        def nearer(keys):
            sizes.append(yellow(p.press(keys)))
        step("+ comes closer", lambda: nearer("++") or (None if sizes[-1] > sizes[0] * 1.05 else f"{sizes} dots of colour"))
        step("- goes further", lambda: nearer("----") or (None if sizes[-1] < sizes[0] * 0.95 else f"{sizes} dots of colour"))
        step("q ends it and leaves the terminal as it was", lambda: p.end("q"))
    own = ((0, 1.5, 7), (2.2, 1, 0))  # it looks past the scene, so turning about what it looks at would show
    with pane(totem, "--eye", "0,1.5,7", "--look", "2.2,1,0", cols=64, rows=20) as p:
        mine = Guess(totem, turns[:9], own); step("a camera of my own", lambda: at(p, mine, (0, 0)))
        step("a camera of my own turns about the middle of the scene", lambda: (p.press("\x1b[C" * 3), at(p, mine, (-3 * signs.get("side", 10), 0)))[1]); step("ctrl-c leaves the terminal as it was", lambda: p.end("\x03"))
    # Time: a film of a sliding card, and a scene with a script.
    for name, args in (("--play", (d / "slide.glb", "--play", "slide")), ("a scene that spins", (d / "spin.scene",))):
        with pane(*args, cols=48, rows=16) as p:
            def moves():
                first = p.until(lambda: p.picture() is not None); places = []

                def so():
                    im = p.picture()
                    if im is not None and np.isfinite(at_ := spot(im)[0]) and (not places or abs(at_ - places[-1]) > 1):
                        places.append(at_)
                    return len(places) >= 6
                return None if first and p.until(so) else f"the card was seen at {places}"

            def stops():
                p.type(" "); p.until(lambda: False, 1.0); a = p.still(); p.until(lambda: False, 1.5); b = p.picture()
                return None if a.shape == b.shape and (a == b).all() else "still moving"
            step(f"{name}: time runs (clock)", moves); step(f"{name}: space stops time (clock)", stops); step(f"{name}: space starts it again (clock)", lambda: (p.type(" "), moves())[1]); step(f"{name}: q ends it while it moves", lambda: p.end("q"))
    # Panes of all sizes, and one that changes.
    for cols, rows in ((20, 6), (33, 40), (200, 60), (7, 3), (1, 1)):
        with pane(totem, cols=cols, rows=rows) as p:
            if rows > 3:
                step(f"{cols}x{rows}: the right picture", lambda: at(p, Guess(totem, turns[:9]), (0, 0), 6) or fits(p))
            else:
                p.until(lambda: False, 2)
            step(f"{cols}x{rows}: q ends it", lambda: p.end("q"))
    with pane(totem) as p:
        step("before the pane changes", lambda: at(p, fit, (0, 0)))
        for cols, rows in ((50, 15), (120, 40)):
            step(f"the pane becomes {cols}x{rows}", lambda: (p.resize(cols, rows), p.until(lambda: False, 2), at(p, Guess(totem, turns[:9]), (0, 0)) or fits(p))[2])
        step("q after that", lambda: p.end("q"))
    with pane(totem, cols=80, rows=24, shows=True) as p:  # a terminal that says it can show pictures
        step("a terminal with pictures gets the picture of draw", lambda: at(p, Guess(totem, turns[:9]), (0, 0), 0)); step("and after a key", lambda: (p.press("\x1b[D"), at(p, Guess(totem, turns[:9]), (signs.get("side", 10), 0), 0))[1]); step("and ends", lambda: p.end("q"))

    def piped():
        q = subprocess.run([str(k.E3D), *k.flagged(("view", str(totem)))], stdin=subprocess.DEVNULL, capture_output=True, timeout=LONG)
        return None if b"\x1b" not in q.stdout + q.stderr else "sends escape characters into a pipe"
    step("in a pipe it ends by itself, without one escape character", piped); step("refuses a scene that is not there", lambda: refused(k.cli("view", d / "nothing.glb")))
