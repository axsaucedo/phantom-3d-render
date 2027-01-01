"""`e3d view` in a real ph pane and in a terminal of its own, with real keys. The pictures that arrive are held against `draw`.

ph is a daemon of this check, with its own socket and HOME in ./tmp. The window it is seen in is played by this script, which answers as Ghostty would and reads what a terminal would show."""
import base64, codecs, contextlib, fcntl, io, json, math, os, re, select, shutil, signal, socket, struct, subprocess, termios, time
from pathlib import Path

import numpy as np
from PIL import Image

import light
from film import street
from look import COLOUR, NEON, PLAIN, mixed
from tool import ROOT, ASSETS, CLEAN, E3D, TMP, Made, ask, run, usage

MODELS = ASSETS / "samples/Models"
MAN, TRUCK = (MODELS / f"{name}/glTF/{name}.gltf" for name in ("CesiumMan", "CesiumMilkTruck"))
DEEP = ROOT / "examples/deep.scene"
FOLDER = TMP / "view"
PH = Path.home() / ".local/bin/ph"
TMUX = shutil.which("tmux")
KEYS = {"left": b"\x1b[D", "right": b"\x1b[C", "up": b"\x1b[A", "down": b"\x1b[B"}
PICTURE = re.compile(rb"\x1b_G([^;\x1b]*);?([^\x1b]*)\x1b\\")
PLACE, HALF = chr(0x10EEEE), chr(0x2580)
# The 256 colours of xterm. The first 16 are the terminal's own, so nobody can rely on them.
STEPS = (0, 95, 135, 175, 215, 255)
PALETTE = [None] * 16 + [(r, g, b) for r in STEPS for g in STEPS for b in STEPS] + [(8 + 10 * i,) * 3 for i in range(24)]
TOKEN = re.compile(r"\x1b\[([?>=]?)([0-9;]*)([@-~])|\x1b_.*?\x1b\\|\x1b.|(.)", re.S)


class Screen:
    """The cells of a terminal, as far as the output of e3d needs one."""

    def __init__(self):
        self.cells, self.at, self.colours, self.modes = {}, [0, 0], [None, None], {}

    def feed(self, text):
        for m in TOKEN.finditer(text):
            private, numbers, end, char = m[1], m[2], m[3], m[4]
            if char == "\n":
                self.at[0] += 1
            elif char == "\r":
                self.at[1] = 0
            elif char and ord(char) >= 32 and not 0x300 <= ord(char) < 0x370:
                self.cells[tuple(self.at)] = (char, *self.colours)
                self.at[1] += 1
            elif end:
                n = [int(x or 0) for x in numbers.split(";")]
                if end == "H":
                    self.at = [max(n[0], 1) - 1, max(n[1] if len(n) > 1 else 1, 1) - 1]
                elif end == "J" or (end == "h" and private and 1049 in n):
                    self.cells = {}
                elif end == "K":
                    self.cells = {k: v for k, v in self.cells.items() if k[0] != self.at[0] or k[1] < self.at[1]}
                elif end == "m" and not private:
                    if n[0] == 0:
                        self.colours = [None, None]
                    if n[1:2] == [5]:
                        for i in range(0, len(n) - 2, 3):
                            self.colours[n[i] == 48] = PALETTE[n[i + 2]]
                    for i in range(0, len(n) - 4, 5) if n[1:2] == [2] else ():
                        self.colours[n[i] == 48] = tuple(n[i + 2 : i + 5])
                if private and end in "hl":
                    self.modes |= {k: end == "h" for k in n}

    def row(self, y):
        cells = {x: c[0] for (r, x), c in self.cells.items() if r == y}
        return "".join(cells.get(x, " ") for x in range(max(cells, default=-1) + 1)).rstrip()


class Terminal:
    """A program in a pseudo-terminal. `says` is what this terminal answers: ghostty, plain (it answers, but shows no pictures) or nothing.

    Also ph, which says yes to a file that is not there, far, which cannot read our files, silent, which answers the questions and no picture, and
    cut, which breaks off in its answer to the first question about pictures.
    `delay` is how long it takes for a picture, `rate` how many bytes a second come through the line, and `apart` sends each byte of an answer alone.
    """

    def __init__(self, *argv, says="ghostty", env=CLEAN, size=(30, 100), delay=0, rate=None, apart=False):
        self.says, self.delay, self.rate, self.apart = says, delay, rate, apart
        self.due, self.waiting, self.most, self.load, self.allowed = [], 0, 0, None, time.time()
        self.fd, self.tty = os.openpty()
        self.resize(*size)
        self.pictures, self.got, self.held, self.code = [], b"", b"", None
        self.pid = os.fork()
        if self.pid == 0:
            os.close(self.fd)
            os.login_tty(self.tty)
            os.execve(argv[0], [str(a) for a in argv], env)

    def resize(self, rows, columns):
        fcntl.ioctl(self.tty, termios.TIOCSWINSZ, struct.pack("HHHH", rows, columns, columns * 10, rows * 20))
    def listen(self, seconds, until=lambda: False):
        """Reads for so long, or until something is so, or until the program has ended and all it said is read."""
        end = time.time() + seconds
        while time.time() < end and not until():
            while self.due and self.due[0][0] <= time.time():
                self.reply(self.due.pop(0)[1])
                self.waiting -= 1
            room = 1 << 20
            if self.rate:
                self.allowed = max(self.allowed, time.time() - 0.05)
                room = int((time.time() - self.allowed) * self.rate)
                if room < 1:
                    time.sleep(0.002)
                    continue
            # Once the program is gone there is always something to read, and it is nothing.
            if part := os.read(self.fd, room) if select.select([self.fd], [], [], 0.004)[0] else b"":
                self.allowed += len(part) / self.rate if self.rate else 0
                self.got += part
                self.answer(part)
            elif self.code is not None:
                break
            else:
                pid, status = os.waitpid(self.pid, os.WNOHANG)
                self.code = os.waitstatus_to_exitcode(status) if pid else None
        return until()

    def reply(self, data):
        for part in [bytes([b]) for b in data] if self.apart else [data]:
            os.write(self.fd, part)
            time.sleep(0.001 if self.apart else 0)

    def show(self, keys, data):
        """A picture has come in whole. Gives what a terminal says to it."""
        size = (int(keys.get(b"s", 0)), int(keys.get(b"v", 0)))
        if keys.get(b"t") == b"f" and keys.get(b"f") == b"24":
            pixels = Path(base64.b64decode(data).decode()).read_bytes()
            # A file may be longer than its picture. The command says then how many bytes count, and Ghostty refuses it without that.
            pixels = pixels[: int(keys[b"S"])] if b"S" in keys else pixels
        elif keys.get(b"f") == b"100":
            try:
                picture = Image.open(io.BytesIO(base64.b64decode(data)))
                size, pixels = picture.size, picture.convert("RGB").tobytes()
            except OSError:  # one that was left out in the middle
                return b"EINVAL: invalid data"
        else:
            return b"EINVAL"
        if len(pixels) != size[0] * size[1] * 3:
            return b"EINVAL: invalid data"
        self.pictures.append((time.time(), size, pixels, (int(keys[b"c"]), int(keys[b"r"]))))
        return b"OK"

    def answer(self, part):
        self.held += part
        end = 0
        for m in re.finditer(PICTURE.pattern + rb"|\x1b\[c|\x1b\[16t|\x1b\[>0?q|\x1b\[\?u", self.held):
            end = m.end()
            if m[1] is None:
                name = b"\x1bP>|ghostty 1.4.0\x1b\\"
                known = {b"\x1b[c": b"\x1b[?62c", b"\x1b[16t": b"\x1b[6;20;10t", b"\x1b[>q": name, b"\x1b[>0q": name, b"\x1b[?u": b"\x1b[?0u"}
                if self.says not in ("plain", "nothing") or (self.says == "plain" and m[0] == b"\x1b[c"):
                    self.reply(known[m[0]])
                continue
            keys, data = dict(k.split(b"=", 1) for k in m[1].split(b",") if b"=" in k), m[2]
            if self.load and b"a" not in keys:
                self.load[1] += data
                if keys.get(b"m") == b"1":
                    continue
                (keys, data), self.load = self.load, None
            elif keys.get(b"m") == b"1":
                self.load = [keys, data]
                continue
            if keys.get(b"a") == b"q" and self.says not in ("plain", "nothing"):
                there = keys.get(b"t") != b"f" or self.says == "ph" or (self.says != "far" and Path(base64.b64decode(data).decode()).exists())
                answer = b"\x1b_Gi=%s;%s\x1b\\" % (keys[b"i"], b"OK" if there else b"EINVAL: invalid data")
                self.reply(answer[:8] if self.says == "cut" else answer)
                self.says = "nothing" if self.says == "cut" else self.says
            elif keys.get(b"a") == b"T":
                said = self.show(keys, data)
                if self.says not in ("plain", "nothing", "silent") and keys.get(b"q", b"0") == b"0":
                    self.waiting += 1
                    self.most = max(self.most, self.waiting)
                    self.due.append((time.time() + self.delay, b"\x1b_Gi=%s;%s\x1b\\" % (keys[b"i"], said)))
        # A command may still be coming in.
        self.held = self.held[max(end, len(self.held) - 8192) :]

    def key(self, name):
        os.write(self.fd, KEYS.get(name, name.encode()))
        return time.time()

    def settle(self, quiet=0.7, most=30):
        """Reads until no picture has come for a while. Gives the last one."""
        self.listen(most, lambda: self.pictures and time.time() - self.pictures[-1][0] > quiet)
        return self.pictures[-1] if self.pictures else (0, (0, 0), b"", (0, 0))

    def screen(self):
        screen = Screen()
        screen.feed(self.got.decode(errors="replace"))
        return screen

    def ended(self, seconds=20):
        """The exit code, or None if it does not end."""
        self.listen(seconds)
        code = self.code
        if code is None:
            os.kill(self.pid, signal.SIGKILL)
            self.listen(20)  # a program cannot end before somebody has read what it said
        return code

    def child(self):
        """The number of e3d itself, which the shell of `view` has started."""
        return int(subprocess.run(["/usr/bin/pgrep", "-P", str(self.pid), "-x", E3D.name], capture_output=True, text=True).stdout)

    def close(self):
        os.close(self.fd)
        os.close(self.tty)


def view(*args, says="ghostty", env={}, size=(30, 100), keep=False, **line):
    """e3d view in a terminal of its own, with a folder for its files that nobody else uses, empty unless it is kept."""
    files = FOLDER / "files"
    if not keep:
        shutil.rmtree(files, ignore_errors=True)
    files.mkdir(parents=True, exist_ok=True)
    # The shell stays when e3d has ended, as it does for everybody, and looks at the terminal: 99 says that it is not as it was.
    script = 'was=$(stty -g); "$@"; code=$?; [ "$was" = "$(stty -g)" ] || exit 99; exit $code'
    return Terminal("/bin/sh", "-c", script, "sh", E3D, "view", *args, "--threads", "2", says=says, env=CLEAN | {"TMPDIR": str(files)} | env, size=size, **line)


def middle(file):
    """The middle of the box round all that a still file draws, from the numbers in it."""
    tree, low, high = json.loads(file.read_text()), np.full(3, np.inf), np.full(3, -np.inf)
    data = [base64.b64decode(b["uri"].split(",", 1)[1]) if b["uri"].startswith("data:") else (file.parent / b["uri"]).read_bytes() for b in tree["buffers"]]

    def walk(number, above):
        nonlocal low, high
        node = tree["nodes"][number]
        here = np.array(node["matrix"], float).reshape(4, 4).T if "matrix" in node else np.eye(4)
        if "rotation" in node:
            x, y, z, w = np.array(node["rotation"], float) / np.linalg.norm(node["rotation"])
            here[:3, :3] = [[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)], [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)], [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]
        here[:3, :3] *= node.get("scale", (1, 1, 1))
        here[:3, 3] += node.get("translation", (0, 0, 0))
        here = above @ here
        for part in tree["meshes"][node["mesh"]]["primitives"] if "mesh" in node else ():
            points = tree["accessors"][part["attributes"]["POSITION"]]
            where = tree["bufferViews"][points["bufferView"]]
            start, step = where.get("byteOffset", 0) + points.get("byteOffset", 0), where.get("byteStride", 12)
            found = np.array([struct.unpack_from("<3f", data[where["buffer"]], start + i * step) for i in range(points["count"])], float)
            seen = found @ here[:3, :3].T + here[:3, 3]
            low, high = np.minimum(low, seen.min(0)), np.maximum(high, seen.max(0))
        for child in node.get("children", ()):
            walk(child, here)

    for root in tree["scenes"][tree.get("scene", 0)]["nodes"]:
        walk(root, np.eye(4))
    return (low + high) / 2


def turned(eye, look, about, keys):
    """Where the eye is and what it looks at after some keys, by the words of COMMANDS.md."""
    eye, look = np.array(eye, float) - about, np.array(look, float) - about
    for key in keys:
        if key in "+-":
            near = eye * (0.8 if key == "+" else 1.25)
            eye, look = near, look + near - eye
            continue
        forward = (look - eye) / np.linalg.norm(look - eye)
        side = np.cross(forward, (0, 1, 0))
        axis, angle = (np.array([0, 1.0, 0]), 10 if key == "right" else -10) if key in ("left", "right") else (side / np.linalg.norm(side), 10 if key == "down" else -10)
        c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        eye, look = (v * c + np.cross(axis, v) * s + axis * axis.dot(v) * (1 - c) for v in (eye, look))
    return eye + about, look + about


def own_camera(eye, look, fov=45):
    return f"eye={','.join(map(repr, map(float, eye)))} look={','.join(map(repr, map(float, look)))} fov={fov}"


def drawn(scene, size, *wants):
    """The pixels that draw gives for each of the wants, which are options."""
    files = [FOLDER / f"want{i}.png" for i in range(len(wants))]
    answers = ask(scene, [f'draw "{f}" size={size[0]}x{size[1]} threads=2 {w}' for f, w in zip(files, wants)])
    assert all(a == {"ok": True} for a in answers), answers
    return [Image.open(f).convert("RGB").tobytes() for f in files]


def same(picture, want):
    """None if both have the same bytes."""
    if picture == want:
        return None
    if len(picture) != len(want):
        return f"{len(picture)} bytes and not {len(want)}"
    a, b = (np.frombuffer(p, np.uint8).astype(int) for p in (picture, want))
    return f"{(a != b).sum()} of {len(b)} bytes differ, by up to {abs(a - b).max()}"


def answers(home):
    try:
        with socket.socket(socket.AF_UNIX) as line:
            line.connect(str(home / "s"))
        return True
    except OSError:  # nobody is there, or the folder's name is too long for a socket
        return False


def start_ph(home, env):
    """A ph daemon of our own. It has to answer before the first ph command, which would start a second one otherwise."""
    daemon = subprocess.Popen([PH, "daemon", home / "s", home / "layout.json", home / "log.jsonl"], env=env, cwd=home, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(200):
        there = answers(home)
        if daemon.poll() is not None:
            break
        if there:
            return daemon
        time.sleep(0.1)
    ended = daemon.poll()
    daemon.kill()
    daemon.wait()
    raise RuntimeError(f"the ph daemon of this check {'does not answer' if ended is None else f'ended at once with {ended}'}, so no ph command may run")


def end_ph(daemon, home):
    """Ends the daemon that we started, by its id, and no other: somebody works in the other ones."""
    line = subprocess.run(["/bin/ps", "-ww", "-o", "command=", "-p", str(daemon.pid)], capture_output=True, text=True).stdout
    if daemon.poll() is not None or f"daemon {home / 's'} " not in line:
        raise RuntimeError(f"process {daemon.pid} is no longer the ph daemon of this check: {line.strip()[:200]!r}")
    daemon.terminate()
    daemon.wait(20)
    if answers(home):
        raise RuntimeError(f"a second ph daemon runs on {home / 's'}, and this check did not start it")


def in_ph():
    """The real event: somebody starts e3d view in a ph pane, looks, types, stops time and quits."""
    home = FOLDER / "ph"
    shutil.rmtree(home, ignore_errors=True)
    for folder in ("home/stores", "files"):
        (home / folder).mkdir(parents=True)
    env = {"PATH": "/usr/bin:/bin", "HOME": str(home / "home"), "LANG": "en_US.UTF-8", "SHELL": "/bin/sh", "PH_DEFAULT_CMD": "/bin/sh", "PH_NO_PHANTOM": "1", "PH_SOCK": str(home / "s"), "PH_DIR": str(home / "home"), "PH_STORES": str(home / "home/stores"), "TERM": "xterm-ghostty", "TMPDIR": str(home / "files")}
    env |= {k: os.environ[k] for k in ("E3D_FAULT",) if k in os.environ}
    ph = lambda *a: subprocess.run([PH, *map(str, a)], env=env, capture_output=True, text=True, timeout=60).stdout.strip()
    daemon = start_ph(home, env)
    window = None
    try:
        pane = ph("new")
        window = Terminal(PH, "attach", env=env, size=(50, 160))
        window.listen(2.5)
        eye, look = (4, 2.5, 6), (0, 1, 0)
        start = lambda scene, *more: ph("send", pane, " ".join(map(str, [E3D, "view", scene, "--threads", "2", *more])) + '; echo "ended"_$?', "--enter")

        start(TRUCK, "--eye", "4,2.5,6", "--look", "0,1,0")
        _, size, first, _ = window.settle(1.5)
        about = middle(TRUCK)
        want = drawn(TRUCK, size, own_camera(eye, look), *(own_camera(*turned(eye, look, about, keys)) for keys in (["right"], ["right", "up"], ["right", "up", "+"]))) if first else [b""] * 4
        yield "the first picture is that of draw", same(first, want[0]) if first else "no picture came"
        for name, wanted in zip(("right", "up", "+"), want[1:]):
            before = len(window.pictures)
            window.key(name)
            came = window.listen(10, lambda: len(window.pictures) > before)
            yield f"after the key {name} the picture is that of draw", same(window.settle(1)[2], wanted) if came else "no picture came"
        before = len(window.pictures)
        window.listen(2)
        yield "at rest no picture is sent", None if len(window.pictures) == before else f"{len(window.pictures) - before} in 2 s"
        window.key("q")
        window.listen(1)
        ph("wait", pane, "--text", "ended_0", "--timeout", "20")
        text = ph("read", pane)
        yield "q ends it with 0, and the pane is as it was", None if re.search(r"^ended_0", text, re.M) and "e3d view" in text and PLACE not in text else f"{text[-200:]!r}"
        left = list((home / "files").rglob("*"))
        yield "no file is left", None if not left else f"{left[:3]}"

        ph("send", pane, "clear", "--enter")
        before = len(window.pictures)
        start(MAN, "--play", "0")
        window.listen(20, lambda: len(window.pictures) > before + 5)
        begin, now = len(window.pictures), time.time()
        window.listen(3)
        rate = (len(window.pictures) - begin) / (time.time() - now)
        yield "a walking man moves at 30 pictures a second", None if 26 <= rate <= 32 else f"{rate:.1f} a second at load {os.getloadavg()[0]:.0f}"
        window.key(" ")
        _, size, picture, _ = window.settle(1)
        text = ph("read", pane)
        at = re.search(r"(\d+\.\d\d) / \d+\.\d\d s", text)
        yield "space stops time, at the moment that the line says", same(picture, drawn(MAN, size, f"play=0 time={at[1]}")[0]) if at else f"no time in {text[-200:]!r}"
        before = len(window.pictures)
        window.key(" ")
        window.listen(1.5)
        yield "space again and time goes on", None if len(window.pictures) > before + 10 else f"{len(window.pictures) - before} pictures in 1.5 s"
        window.key("\x03")
        window.listen(1)
        ph("wait", pane, "--text", "ended_0", "--timeout", "20")
        text, left = ph("read", pane), list((home / "files").rglob("*"))
        yield "ctrl-c ends it too", None if re.search(r"^ended_0", text, re.M) and not left else f"{text[-200:]!r} {left[:3]}"
    finally:
        try:
            if window:
                os.kill(window.pid, signal.SIGTERM)
                window.ended()
                window.close()
        finally:
            # Reading the last of the window can fail on a picture that is gone. The daemon has to end all the same.
            end_ph(daemon, home)


def halves(screen, rows, columns):
    """The picture that half blocks make: the upper half of a cell has the first colour, the lower one the second."""
    out = np.zeros((rows * 2, columns, 3), np.uint8)
    for (y, x), (char, upper, lower) in screen.cells.items():
        if y < rows and x < columns:
            if char != HALF or None in (upper, lower):
                return b""
            out[y * 2, x], out[y * 2 + 1, x] = upper, lower
    return out.tobytes()


def outside():
    """The same in other terminals."""
    t = view(TRUCK)
    _, size, picture, cells = t.settle()
    yield "a terminal that shows pictures gets one", same(picture, drawn(TRUCK, size, "")[0]) if picture else "no picture came"
    yield "it fills all but the last row, and is no larger than 640x400", None if cells == (100, 29) and max(size[0] / 640, size[1] / 400) == 1 and abs(size[0] / size[1] - 1000 / 580) < 0.01 else f"{size} over {cells}"
    marks = [c for c in t.screen().cells.values() if c[0] == PLACE]
    yield "its cells stand on the screen", None if len(marks) == 2900 else f"{len(marks)} of 2900"
    before = len(t.pictures)
    t.resize(20, 60)
    t.listen(5, lambda: len(t.pictures) > before)
    _, size, picture, cells = t.settle()
    yield "a smaller terminal gets a smaller picture", same(picture, drawn(TRUCK, size, "")[0]) if cells == (60, 19) and abs(size[0] / size[1] - 600 / 380) < 0.01 else f"{size} over {cells}"
    t.key("q")
    code, screen, left = t.ended(), t.screen(), list((FOLDER / "files").iterdir())
    good = code == 0 and screen.modes.get(1049) is False and screen.modes.get(25) is True and not left
    yield "q leaves the terminal as it was, and no file", None if good else f"exit {code}, modes {screen.modes}, {left}"
    t.close()

    for says, name in (("plain", "a terminal that shows no pictures"), ("nothing", "a terminal that says nothing")):
        t = view(TRUCK, says=says, size=(24, 70))
        t.listen(20, lambda: b"\x1b[?2026l" in t.got)
        t.listen(0.5)
        want = drawn(TRUCK, (70, 46), "")[0]
        yield f"{name} gets half blocks", same(halves(t.screen(), 23, 70), want) if not t.pictures else "it got pictures"
        before = len(t.got)
        t.key("left")
        t.listen(1.5)
        moved = halves(t.screen(), 23, 70)
        t.key("right")
        t.listen(1.5)
        yield f"{name} gets another picture for left, and the first again for right", same(halves(t.screen(), 23, 70), want) if len(t.got) > before and moved != want else "nothing moved"
        t.key("\x03" if says == "plain" else "q")
        code = t.ended()
        yield f"{name} is left as it was", None if code == 0 else f"exit {code}"
        t.close()


CAMERA = (4, 2.5, 6), (0, 1, 0)
SEEN = ["--eye", "4,2.5,6", "--look", "0,1,0"]
# As linear light. It is 8,2,0 on the screen, whose command is "48;2;8;2;0".
DARK = "0.002428,0.000607,0"


@contextlib.contextmanager
def low_window(name):
    """A ph of our own in a window of 50 rows. Gives the window, its pane and the ph command."""
    home = FOLDER / name
    shutil.rmtree(home, ignore_errors=True)
    for folder in ("home/stores", "files"):
        (home / folder).mkdir(parents=True)
    env = {"PATH": "/usr/bin:/bin", "HOME": str(home / "home"), "LANG": "en_US.UTF-8", "SHELL": "/bin/sh", "PH_DEFAULT_CMD": "/bin/sh", "PH_NO_PHANTOM": "1", "PH_SOCK": str(home / "s"), "PH_DIR": str(home / "home"), "PH_STORES": str(home / "home/stores"), "TERM": "xterm-ghostty", "TMPDIR": str(home / "files")}
    env |= {k: os.environ[k] for k in ("E3D_FAULT",) if k in os.environ}
    ph = lambda *a: subprocess.run([PH, *map(str, a)], env=env, capture_output=True, text=True, timeout=60).stdout.strip()
    daemon = start_ph(home, env)
    window = None
    try:
        pane = ph("new")
        window = Terminal(PH, "attach", env=env, size=(50, 160))
        window.listen(2.5)
        yield window, pane, ph
    finally:
        try:
            if window:
                os.kill(window.pid, signal.SIGTERM)
                window.ended()
                window.close()
        finally:
            # Reading the last of the window can fail on a picture that is gone. The daemon has to end all the same.
            end_ph(daemon, home)


def low_in_ph():
    """Somebody squeezes the window of ph until the pane has one row, starts view there, types, and pulls it up again."""
    # A window of 5 rows leaves the pane one. Below that ph does not tell the pane its size any more.
    with low_window("low") as (window, pane, ph):
        window.resize(5, 160)
        window.listen(2)
        ph("send", pane, f"stty size > {FOLDER}/low/size; {E3D} view {TRUCK} --threads 2 {' '.join(SEEN)}" + '; echo "ended"_$?', "--enter")
        window.listen(3)
        told = (FOLDER / "low/size").read_text().split()
        yield "the pane has one row", None if told[0] == "1" else f"{told}"
        yield "no picture comes without room for it", None if not window.pictures else f"{window.pictures[-1][3]}"
        window.key("right")
        window.listen(1)
        before = len(window.pictures)
        window.resize(50, 160)
        came = window.listen(10, lambda: len(window.pictures) > before)
        _, size, picture, _ = window.settle(1)
        want = drawn(TRUCK, size, own_camera(*turned(*CAMERA, middle(TRUCK), ["right"])))[0] if came else b""
        yield "started low, turned and pulled up: the picture is that of draw", same(picture, want) if came and size[1] > 100 else f"{size}, {ph('read', pane)[-200:]!r}"
        before = len(window.pictures)
        window.resize(5, 160)
        window.listen(2)
        window.key("left")
        window.listen(1)
        window.resize(50, 160)
        window.listen(3)
        _, size, picture, _ = window.settle(1)
        yield "squeezed while it runs, turned back and pulled up", same(picture, drawn(TRUCK, size, own_camera(*CAMERA))[0]) if len(window.pictures) > before and size[1] > 100 else f"{size}"
        window.key("q")
        window.listen(1)
        ph("wait", pane, "--text", "ended_0", "--timeout", "20")
        text = ph("read", pane)
        yield "q ends it with 0", None if re.search(r"^ended_0", text, re.M) else f"{text[-200:]!r}"


def low():
    """Terminals with hardly any room, down to one cell. What fits is shown, and nothing else is written."""

    def shown(t, rows, columns):
        """What is wrong with the screen since it was wiped the last time, or None."""
        t.listen(20, lambda: b"\x1b[?2026l" in t.got)
        t.listen(1.2)
        if t.code is not None:
            return f"it ended with {t.code}: {t.got[-100:]!r}"
        screen = Screen()
        screen.feed(t.got[t.got.rindex(b"\x1b[2J") :].decode())
        if out := [at for at in screen.cells if at[0] >= rows or at[1] >= columns]:
            return f"it writes at {out[0]}"
        line = screen.row(rows - 1)
        if not line.strip() or line.strip()[0] not in "●◐◓◑◒○":
            return f"no mark in the last row: {line!r}"
        if rows == 1:
            return "a picture with no room for it" if HALF in line or PLACE in line else None
        if t.says == "ghostty":
            _, size, picture, cells = t.pictures[-1] if t.pictures else (0, (1, 1), b"", None)
            places = sum(c[0] == PLACE for c in screen.cells.values())
            if cells != (columns, rows - 1) or places != columns * (rows - 1):
                return f"a picture over {cells}, on {places} cells"
        else:
            size, picture = (columns, rows * 2 - 2), halves(screen, rows - 1, columns)
        return same(picture, drawn(TRUCK, size, own_camera(*t.camera))[0])

    for says, way in (("ghostty", "pictures"), ("plain", "half blocks")):
        for rows, columns in ((1, 1), (1, 80), (2, 1), (2, 40), (3, 3), (12, 2)):
            t = view(TRUCK, *SEEN, says=says, size=(rows, columns))
            t.camera = CAMERA
            yield f"{way}, opened with {rows} rows and {columns} columns", shown(t, rows, columns)
            if t.code is None:
                t.key("right")
                t.listen(0.6)
                t.camera = turned(*CAMERA, middle(TRUCK), ["right"])
                t.resize(20, 60)
                yield f"{way}, turned at {rows} by {columns} and grown", shown(t, 20, 60)
                t.key("q")
            code, modes = t.ended(), t.screen().modes
            yield f"{way}, q after {rows} by {columns}", None if code == 0 and modes.get(1049) is False and modes.get(25) is True else f"exit {code}, modes {modes}"
            t.close()

        t = view(TRUCK, *SEEN, says=says, size=(20, 60))
        t.camera = CAMERA
        t.listen(20, lambda: b"\x1b[?2026l" in t.got)
        for rows, columns in ((1, 60), (1, 1), (2, 60), (20, 1), (20, 60)):
            t.resize(rows, columns)
            yield f"{way}, squeezed to {rows} rows and {columns} columns while it runs", shown(t, rows, columns)
        t.resize(1, 60)
        yield f"{way}, squeezed again", shown(t, 1, 60)
        t.key("q")
        code, modes = t.ended(), t.screen().modes
        yield f"{way}, q in one row", None if code == 0 and modes.get(1049) is False and modes.get(25) is True else f"exit {code}, modes {modes}"
        t.close()

    t = view(MAN, "--play", "0", size=(1, 60))
    t.listen(20, lambda: b"\x1b[?2026l" in t.got)
    t.listen(1)
    begin = len(t.got)
    t.listen(1)
    yield "in one row time goes on", None if t.code is None and len(t.got) > begin else "nothing moves"
    if t.code is None:
        t.resize(20, 60)
        t.listen(2)
    yield "and so does the picture when there is room", None if len(t.pictures) > 10 else f"{len(t.pictures)} pictures"
    if t.code is None:
        t.key("q")
    yield "and q ends it", None if t.ended() == 0 else "it does not"
    t.close()


def motion():
    """What arrives during the 200 ms of a key: a bright post on the near side tells how far the camera has turned."""
    made = Made([{"mesh": 0}, {"mesh": 1}])
    white = {"name": "One", "extensions": {"KHR_materials_unlit": {}}, "doubleSided": True}
    made.json |= {"extensionsUsed": ["KHR_materials_unlit"], "materials": [white, white | {"pbrMetallicRoughness": {"baseColorFactor": [0, 0, 0, 1]}}]}
    for z, material in ((2, 0), (-2, 1)):  # the black one keeps the middle at 0
        made.mesh([[-0.1, -1, z], [0.1, -1, z], [0.1, 1, z], [-0.1, 1, z]], [0, 1, 2, 0, 2, 3], material)
    scene = made.save("post")
    t = view(scene, "--eye", "0,0,9", "--look", "0,0,0", "--fov", "12", "--background", "0,0,0")
    _, size, _, _ = t.settle()
    if not t.pictures:
        yield "a picture", "none came"
        t.ended(1)
        t.close()
        return

    def place(pixels):
        bright = np.frombuffer(pixels, np.uint8).reshape(size[1], size[0], 3)[size[1] // 2, :, 0].astype(float)
        return (bright * np.arange(size[0])).sum() / bright.sum()

    angles = np.arange(-1, 21.5, 0.5)
    spin = lambda a: own_camera((9 * math.sin(math.radians(a)), 0, 9 * math.cos(math.radians(a))), (0, 0, 0), 12)  # a narrow view, where a degree is 9 pixels: near the end a tenth of a degree is 10 ms
    table = np.array([place(p) for p in drawn(scene, size, *(f"{spin(a)} background=0,0,0" for a in angles))])
    assert (np.diff(table) < 0).all()
    turn = lambda pixels: float(np.interp(-place(pixels), -table, angles))

    def press():
        """What came for one key: when after it, and how far the camera had turned."""
        begin, pressed = len(t.pictures), t.key("right")
        t.listen(1.2)
        return [(when - pressed, turn(pixels)) for when, _, pixels, _ in t.pictures[begin:]]

    # On a busy machine a picture can come late, so the best of three keys counts for the times.
    for _ in range(3):
        came = press()
        # Each picture says at which moment of the 200 ms it was worked out. These moments have to be as far apart as the pictures.
        moments = [(when, 0.2 * (1 - max(1 - share / 10, 0) ** 0.25)) for when, share in came if 0.5 < share < 9.95]
        late = [when - moment for when, moment in moments]
        if len(late) >= 3 and max(late) - min(late) < 0.03:
            break
        t.key("left")
        t.listen(1.2)
    else:
        press()
    yield "a key makes several pictures", None if len(came) >= 4 else f"{len(came)}"
    yield "they go one way, and end 10 degrees on", None if came and all(a[1] <= b[1] + 0.05 for a, b in zip(came, came[1:])) and abs(came[-1][1] - 10) < 0.05 else f"{came}"
    yield "fast, then settling: 1 - (1 - u)^4 over 200 ms", None if len(late) >= 3 and max(late) - min(late) < 0.03 else f"{[(round(a, 3), round(b, 3)) for a, b in moments]}"
    yield "it is over in time", None if came and 0.15 < came[-1][0] < 0.45 else f"{came[-1:]}"

    t.key("left")
    t.listen(1.2)
    begin = len(t.pictures)
    t.key("right")
    t.listen(0.08)
    t.key("right")
    t.listen(1.2)
    came = [turn(pixels) for _, _, pixels, _ in t.pictures[begin:]]
    yield "a second key goes on from where the picture is, and both count", None if came and all(a <= b + 0.05 for a, b in zip(came, came[1:])) and abs(came[-1] - 20) < 0.05 and max(b - a for a, b in zip([0] + came, came)) < 14 else f"{came}"

    child = subprocess.run(["/usr/bin/pgrep", "-P", str(t.pid)], capture_output=True, text=True).stdout.strip()

    def processor():
        """Of the program and all it has started and that has ended."""
        out = subprocess.run(["/bin/ps", "-S", "-o", "time=", "-p", child], capture_output=True, text=True).stdout.strip()
        return sum(float(x) * 60**i for i, x in enumerate(reversed(out.split(":"))))

    sent, before = len(t.got), processor()
    t.listen(4)
    used = processor() - before
    yield "at rest it sends nothing", None if len(t.got) == sent else f"{t.got[sent:][:80]!r}"
    yield "at rest it costs under 2% of a processor", None if used <= 0.08 else f"{used:.2f} s in 4 s"
    t.key("q")
    t.ended()
    t.close()


def living():
    """A scene file runs on by itself: a man walks, and a script turns the truck."""
    scene = street("view")
    t = view(scene)
    t.listen(20, lambda: len(t.pictures) > 5)
    before = len(t.pictures)
    t.listen(1.5)
    yield "time goes on without --play", None if len(t.pictures) > before + 10 else f"{len(t.pictures) - before} pictures in 1.5 s"
    t.key(" ")
    _, size, picture, _ = t.settle()
    last, sent = t.screen().row(29), len(t.got)
    at = re.search(r"(\d+\.\d\d) s", last)
    if at:
        file = FOLDER / "street.png"
        ask(scene, [f"step {at[1]}", f'draw "{file}" size={size[0]}x{size[1]} threads=2'])
        yield "space stops it, at the moment that the line says", same(picture, Image.open(file).convert("RGB").tobytes())
    else:
        yield "space stops it, at the moment that the line says", f"no time in {last!r}"
    t.listen(1)
    yield "and then nothing is sent", None if len(t.got) == sent and t.pictures else f"{t.got[sent:][:80]!r}"
    before = t.pictures[-1:]
    t.key("right")
    t.listen(1.2)
    yield "a key still turns the camera", None if before and t.pictures[-1][2] != before[0][2] and t.screen().row(29) == last else "nothing, or time went on"
    t.key("q")
    yield "q ends it", None if t.ended() == 0 else "it does not"
    t.close()


def line():
    """The line under the picture."""
    for in_ph in (False, True):
        t = view(MAN, "--play", "0", env={"PH_PANE": "p1"} if in_ph else {})
        t.listen(20, lambda: len(t.pictures) > 20)
        t.key(" ")
        t.listen(1)
        t.key(" ")
        t.listen(0.6)
        where = "in ph" if in_ph else "in a terminal"
        # What has come so far may end in the middle of a letter.
        text = codecs.getincrementaldecoder("utf-8")().decode(t.got)
        # The cells that stand for the picture have its number as their colour.
        text = re.sub(r"\x1b\[38;2;[0-9;]*m" + PLACE + r"[^\x1b]*", "", re.sub(r"\x1b_.*?\x1b\\", "", text, flags=re.S))
        colours = {tuple(map(int, m)) for m in re.findall(r"[34]8;2;(\d+);(\d+);(\d+)", text)}
        ours = colours - PLAIN - NEON - {(16, 8, 26)}
        odd = [c for c in ours if not mixed(c)]
        wrong = f"{odd[0]} is not in LOOK.md" if odd else None
        if in_ph and (ours or not NEON <= colours):
            wrong = wrong or f"{sorted(colours)[:4]}"
        if not in_ph and (colours & NEON or not ours):
            wrong = wrong or "neon, or no purple"
        yield f"its colours {where}", wrong
        states = {(79, 163, 255): "working", (138, 138, 138): "idle"}
        yield f"it marks both states {where}", None if set(states) <= colours else f"only {[v for k, v in states.items() if k in colours]}"
        last = t.screen().row(29)
        yield f"it has the name, the time and the keys {where}", None if all(w in last for w in ("CesiumMan", " / 2.00 s", "space", "q", "━")) and last.startswith("  ") and len(last) < 100 else f"{last!r}"
        t.key("q")
        t.ended()
        t.close()

    t = view(MAN, "--play", "0", env={"NO_COLOR": "1"})
    t.listen(20, lambda: len(t.pictures) > 3)
    last = {k: c for k, c in t.screen().cells.items() if k[0] == 29}
    yield "with NO_COLOR it is plain", None if last and all(c[1:] == (None, None) for c in last.values()) else f"{list(last.items())[:3]}"
    t.key("q")
    t.ended()
    t.close()

    for columns in (100, 60, 30, 8):
        t = view(MAN, "--play", "0", size=(12, columns))
        t.listen(20, lambda: len(t.pictures) > 3)
        out = [y for y, x in t.screen().cells if x >= columns or y >= 12]
        yield f"it fits {columns} columns", None if not out and t.pictures else "it is too long"
        t.key("q")
        t.ended()
        t.close()


def memory():
    """The files of the pictures are memory: they are written once, and after that the disk hears nothing of them."""
    t = view(street("view"))
    t.listen(30, lambda: len(t.pictures) > 16)
    before, count = usage(t.child())[0], len(t.pictures)
    t.listen(4)
    written, count = usage(t.child())[0] - before, len(t.pictures) - count
    yield "pictures go on and nothing is written to the disk", None if count > 10 and written < 100_000 else f"{written} bytes for {count} pictures"
    lengths = lambda: {f: f.stat().st_size for f in (FOLDER / "files").rglob("*.rgb")}
    before = lengths()
    t.resize(12, 40)
    t.settle(0.1, 1)
    t.listen(1)
    after = lengths()
    yield "a smaller picture makes no file shorter, since a terminal may have it mapped", None if before and all(after.get(f, 0) >= n for f, n in before.items()) else f"{before} then {after}"
    t.resize(40, 140)
    t.listen(1.5)
    t.key(" ")
    _, size, picture, _ = t.settle()
    at = re.search(r"(\d+\.\d\d) s", t.screen().row(39))
    ask(street("view"), [f"step {at[1]}", f'draw "{FOLDER / "large.png"}" size={size[0]}x{size[1]} threads=2'])
    yield "a larger one is whole", same(picture, Image.open(FOLDER / "large.png").convert("RGB").tobytes())
    t.key("q")
    yield "q ends it", None if t.ended() == 0 else "it does not"
    t.close()


def folders():
    return sorted(f for f in (FOLDER / "files").iterdir() if f.is_dir() and not f.is_symlink())


def clean_end(t, code, left=()):
    """What is wrong with how it ended, or None. The shell in the terminal gives 99 if the terminal is not as it was."""
    modes = t.screen().modes
    good = t.code == code and modes.get(1049) is False and modes.get(25) is True and folders() == list(left)
    return None if good else f"exit {t.code} and not {code}, modes {modes}, {folders()}"


def ending():
    """Every way to end it. A shell says 128 and the number of a signal that ended a program."""
    for name in ("TERM", "INT", "HUP"):
        number = getattr(signal, f"SIG{name}")
        for when in ("moves", "rests"):
            t = view(MAN, "--play", "0")
            t.listen(20, lambda: len(t.pictures) > 5)
            if when == "rests":
                t.key(" ")
                t.settle()
            os.kill(t.child(), number)
            t.listen(8)
            yield f"{name} while it {when}", clean_end(t, 128 + number)
            t.close()

    # In the middle of a picture that takes long: no picture comes between the key or the signal and the end.
    for name in ("q", "\x03", "TERM", "INT", "HUP", "USR1"):
        # On a quiet machine the usual size is done in 3 s, which is about when the key comes.
        t = view(DEEP, "--smooth", "16", "--size", "1280x800", size=(100, 320))
        t.listen(20, lambda: b"\x1b[?1049h" in t.got)
        t.listen(2.5)
        count, pressed = len(t.pictures), time.time()
        if name in ("q", "\x03"):
            t.key(name)
        else:
            os.kill(t.child(), getattr(signal, f"SIG{name}"))
        t.listen(20)
        took = time.time() - pressed
        wrong = clean_end(t, 128 + getattr(signal, f"SIG{name}") if hasattr(signal, f"SIG{name}") else 0)
        yield f"{name!r} in the middle of a slow picture", wrong or (None if took < 2 and len(t.pictures) == count else f"{took:.1f} s and {len(t.pictures) - count} pictures")
        t.close()

    # Straight in the terminal, without a shell between, as in a pane that ph or tmux starts with a command.
    t = view(MAN, "--play", "0")
    t.listen(20, lambda: len(t.pictures) > 5)
    child = t.child()
    made = [oct(f.stat().st_mode & 0o777) for f in folders()]
    yield "only its owner may enter the folder of the pictures", None if made == ["0o700"] else f"{made}"
    os.close(t.fd), os.close(t.tty)
    end = time.time() + 8
    while time.time() < end and (folders() or subprocess.run(["/bin/ps", "-p", str(child)], capture_output=True).returncode == 0):
        time.sleep(0.05)
    yield "a terminal that is closed", None if not folders() and time.time() < end else f"{folders()} or still there"
    os.waitpid(t.pid, 0)

    # What a killed one leaves is removed by the next, and nothing else.
    t = view(MAN, "--play", "0")
    t.listen(20, lambda: len(t.pictures) > 5)
    os.kill(t.child(), signal.SIGKILL)
    t.ended()
    t.close()
    dead, files = folders(), FOLDER / "files"
    others = [files / "e3d-view-1234", files / "e3d-view-notes", files / f"{dead[0].name}1"]
    for folder in others:
        folder.mkdir()
    # One that looks like ours in every way, but somebody has put a file into it.
    (others[2] / "notes.txt").write_text("mine")
    (others[2] / "0.rgb").write_text("left")
    link, away = files / f"{dead[0].name}0", FOLDER / "away"
    away.mkdir(exist_ok=True)
    (away / "0.rgb").write_text("mine")
    link.symlink_to(away)
    first = view(MAN, "--play", "0", keep=True)
    first.listen(20, lambda: len(first.pictures) > 5)
    one = [f for f in folders() if f not in others]
    yield "the next one removes what a killed one left", None if len(dead) == 1 and len(one) == 1 and one != dead else f"{dead} then {one}"
    yield "and nothing that only has a similar name, or is a link, or that somebody else has put there", None if all(o.exists() for o in others) and [f.name for f in others[2].iterdir()] == ["notes.txt"] and link.is_symlink() and (away / "0.rgb").exists() else f"{list(files.iterdir())}"
    os.kill(first.child(), signal.SIGSTOP)
    second = view(MAN, "--play", "0", keep=True)
    second.listen(20, lambda: len(second.pictures) > 5)
    yield "and not the one of a view that is only stopped", None if one[0].exists() and len(folders()) == 5 else f"{folders()}"
    os.kill(first.child(), signal.SIGCONT)
    before = len(first.pictures)
    came = first.listen(5, lambda: len(first.pictures) > before + 5)
    yield "two at once: each goes on with pictures of its own", None if came else "no pictures after the stop"
    for t in (second, first):
        t.key("q")
        t.ended()
    yield "and both leave nothing", clean_end(first, 0, sorted(others))
    first.close(), second.close()


def panics():
    """A fault in the program itself, in the thread of the scene, in one that draws and in one that listens. Only the build of `make faults` has them, so faults.py asks for this."""
    for fault, where in (("panic_scene", "of the scene"), ("panic_drawing", "that draws"), ("panic_key", "that listens")):
        for how in ("file", "stream", "cells"):
            t = view(MAN, "--play", "0", "--pictures", how, env={"E3D_FAULT": fault})
            made = t.listen(10, lambda: bool(folders())) if how == "file" else True
            if fault == "panic_key":
                t.listen(1.5)
                t.key("right")
            t.listen(20)
            after = COLOUR.sub("", t.got.decode(errors="replace").split("\x1b[?1049l")[-1]).replace("\r", "")
            wrong = clean_end(t, 1) or (None if t.screen().modes.get(2026) is False else "the screen is still held")
            wrong = wrong or (None if after.count("\n") == 1 and "\x1b" not in after and "a fault in e3d itself" in after and "src/" in after else repr(after[:300]))
            yield f"in the thread {where}, with {how}", wrong or (None if made else "there were no files to remove")
            if t.code is None:
                t.ended(0)
            t.close()


def stopping():
    """ctrl-z and fg in a real shell: zsh with job control."""
    files = FOLDER / "files"
    shutil.rmtree(files, ignore_errors=True)
    files.mkdir(parents=True)
    t = Terminal("/bin/zsh", "-f", "-i", env=CLEAN | {"TMPDIR": str(files), "PS1": "ready> "})
    say = lambda text: t.key(text + "\r")
    text = lambda: t.got.decode(errors="replace")
    t.listen(10, lambda: b"ready>" in t.got)
    say("stty -g > " + str(FOLDER / "was"))
    t.listen(1)
    say(f"{E3D} view {MAN} --play 0 --threads 2")
    t.listen(20, lambda: len(t.pictures) > 10)
    shown = lambda: re.findall(r"(\d+\.\d\d) / \d", text())
    pid = int(subprocess.run(["/usr/bin/pgrep", "-P", str(t.pid), "-x", E3D.name], capture_output=True, text=True).stdout)
    state = lambda: subprocess.run(["/bin/ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
    for name, stop in (("ctrl-z", lambda: t.key("\x1a")), ("TSTP", lambda: os.kill(pid, signal.SIGTSTP)), ("STOP", lambda: os.kill(pid, signal.SIGSTOP))):
        mark = len(t.got)
        stop()
        there = t.listen(8, lambda: b"ready>" in t.got[mark:])
        at = float(shown()[-1])
        yield f"{name} gives the shell back", None if there and state().startswith("T") else f"{state()} {t.got[mark:][-200:]!r}"
        if not there:
            break
        modes = t.screen().modes
        if name != "STOP":  # which no program notices
            say("stty -g > " + str(FOLDER / "now"))
            t.listen(1)
            same_modes = (FOLDER / "was").read_text() == (FOLDER / "now").read_text()
            yield f"{name} leaves the terminal as it was", None if same_modes and modes.get(1049) is False and modes.get(25) is True else f"{modes}"
        t.listen(2.5)
        mark, before = len(t.got), len(t.pictures)
        say("fg")
        came = t.listen(8, lambda: len(t.pictures) > before)
        t.listen(0.1)
        now = float(re.findall(r"(\d+\.\d\d) / \d", t.got[mark:].decode(errors="replace"))[0]) if came else -1
        yield f"fg after {name}: a new picture on a new screen, and the time in between does not count", None if came and b"\x1b[?1049h" in t.got[mark:] and (now - at) % 2 < 0.8 else f"{at} then {now}, {len(t.pictures) - before} pictures"
        t.listen(1)
    mark = len(t.got)
    t.key("q")
    t.listen(8, lambda: b"ready>" in t.got[mark:])
    yield "q ends it as ever", None if not folders() and b"ready>" in t.got[mark:] else f"{folders()}"
    say("exit")
    t.ended()
    t.close()

    # A pane that was started with the command has no shell to go back to, and nobody could type fg.
    t = Terminal(E3D, "view", MAN, "--play", "0", "--threads", "2", env=CLEAN | {"TMPDIR": str(files)})
    t.listen(20, lambda: len(t.pictures) > 5)
    t.key("\x1a")
    t.listen(1.5)
    before = len(t.pictures)
    t.listen(1)
    yield "ctrl-z without a shell: it goes on", None if len(t.pictures) > before + 5 else f"{len(t.pictures) - before} pictures"
    t.key("q")
    yield "and q ends it", None if t.ended() == 0 and not folders() else f"exit {t.code}"
    t.close()


def quit(t, key="q"):
    """What is wrong with how a key ended it, or None."""
    t.key(key)
    t.listen(20)
    return clean_end(t, 0)


def ways():
    """How a terminal gets its pictures, by what it can do. Each kind of terminal answers as the real one did in research/terminals.md."""
    ssh = {"SSH_CONNECTION": "10.0.0.1 50000 10.0.0.2 22"}
    kinds = {
        "Ghostty reads the files": (dict(), "f"), "ph says yes to all and gets files": (dict(says="ph"), "f"),
        "ph through ssh cannot read them": (dict(says="ph", env=ssh), "d"), "Ghostty through ssh cannot either": (dict(says="far", env=ssh), "d"),
        "file, chosen and not asked for": (dict(says="plain", how="file"), "f"), "stream, chosen": (dict(how="stream"), "d"),
    }
    for name, (how, medium) in kinds.items():
        args = ["--pictures", how.pop("how")] if "how" in how else []
        t = view(TRUCK, *args, **how)
        _, size, picture, cells = t.settle()
        used = {dict(k.split(b"=", 1) for k in m[1].split(b","))[b"t"].decode() for m in PICTURE.finditer(t.got) if b"a=T" in m[1]}
        wrong = f"by {used}, over {cells}" if used != {medium} or cells != (100, 29) else same(picture, drawn(TRUCK, size, "")[0])
        yield name, wrong
        if medium == "d":
            held = [t.got.rfind(b"\x1b[?2026" + end, 0, m.start()) for m in PICTURE.finditer(t.got) if b"m=" in m[1] for end in (b"h", b"l")]
            good = all(h > l for h, l in zip(held[::2], held[1::2])) and max(len(m[2]) for m in PICTURE.finditer(t.got)) <= 4096
            yield f"{name}: the screen is held, and no piece is too long", None if held and good and not folders() else f"{held}, {folders()}"
        yield f"{name}: and q", quit(t)
        t.close()
    for name, how, says in (("half blocks, chosen", ["--pictures", "cells"], "ghostty"), ("half blocks, since there is nothing better", [], "plain")):
        t = view(TRUCK, *how, says=says, size=(24, 100))
        t.listen(20, lambda: HALF.encode() in t.got)
        t.listen(0.5)
        last = t.screen().row(23)
        yield name, same(halves(t.screen(), 23, 100), drawn(TRUCK, (100, 46), "")[0])
        yield f"{name}: the line says cells only if nobody chose them", None if ("cells" in last) == (not how) else last
        yield f"{name}: and q", quit(t)
        t.close()
    # screen gives no name, and lets the terminal outside say yes to pictures that it cannot show.
    # The numbers that stand in a colour command itself are also colours: 38 and 48 say which one it is, 2 and 8 come with them.
    numbers = [[(a, b, c) for a in (2, 8, 38, 48) for b in (2, 8, 38, 48)] for c in (2, 8, 38, 48)]
    square = Made([{"mesh": 0}], textures=[{"source": 0, "sampler": 0}], samplers=[{"magFilter": 9728}], extensionsUsed=["KHR_materials_unlit"])
    square.json["materials"] = [{"extensions": {"KHR_materials_unlit": {}}, "pbrMetallicRoughness": {"baseColorTexture": {"index": 0}}}]
    square.json["images"] = [{"bufferView": square.view(light.png(np.array(numbers, np.uint8))), "mimeType": "image/png"}]
    square.mesh([[-2, -1, 0], [2, -1, 0], [2, 1, 0], [-2, 1, 0]], [[0, 1, 2], [0, 2, 3]], TEXCOORD_0=square.add([[0, 1], [1, 1], [1, 0], [0, 0]], "VEC2"))
    for name, scene, how in (
        ("in screen", TRUCK, {}),
        ("in screen on a ground of 8,2,0", TRUCK, {"background": DARK}),
        ("in screen with 2, 8, 38 and 48 everywhere", square.save("numbers"), {"eye": "0,0,3", "look": "0,0,0"}),
    ):
        t = view(scene, *(word for k, v in how.items() for word in (f"--{k}", v)), says="plain", env={"TERM": "screen", "STY": "1.x"}, size=(24, 70))
        t.listen(20, lambda: HALF.encode() in t.got)
        t.listen(0.5)
        want = np.frombuffer(drawn(scene, (70, 46), " ".join(f"{k}={v}" for k, v in how.items()))[0], np.uint8).reshape(-1, 3).astype(int)
        table = np.array(PALETTE[16:])
        best = ((want[:, None] - table) ** 2).sum(-1).min(1)
        got = np.frombuffer(halves(t.screen(), 23, 70), np.uint8).reshape(-1, 3).astype(int)
        yield f"{name} each colour is the nearest of the 256", None if got.shape == want.shape and (((got - want) ** 2).sum(-1) == best).all() and b"8;2;" not in t.got else f"another one: {t.got[-200:]!r}"
        yield f"{name}: and q", quit(t)
        t.close()
    missing = {tuple(c) for row in numbers for c in row} - set(map(tuple, want.tolist()))
    yield "all these colours are in that picture", None if not missing else f"{missing}"
    for name, args in {"no such way": ["--pictures", "sixel"], "no way": ["--pictures"], "a rest before now": ["--rest", "-1"], "a rest of words": ["--rest", "soon"]}.items():
        out = run("view", TRUCK, *args)
        yield name, None if out.returncode == 1 and args[0][2:] in out.stderr and "terminal" not in out.stderr and out.stderr.count("\n") == 1 else f"exit {out.returncode}: {out.stderr}"


def flow():
    """Pictures never queue up, and what the terminal says is never a key."""
    t = view(MAN, "--play", "0", delay=0.4)
    t.listen(30, lambda: len(t.pictures) > 3)
    begin = len(t.pictures)
    t.listen(4)
    yield "a slow terminal is never more than 3 behind", None if t.most <= 3 and len(t.pictures) - begin >= 4 else f"{t.most} behind, {len(t.pictures) - begin} pictures in 4 s"
    before = len(t.got)
    t.key(" ")
    yield "and a key acts within a second", None if t.listen(1, lambda: "○".encode() in t.got[before:]) else "no sign of it"
    yield "slow: and q", quit(t)
    t.close()

    t = view(MAN, "--play", "0", says="silent")
    t.listen(30, lambda: len(t.pictures) > 10)
    begin = len(t.pictures)
    t.listen(3)
    count = len(t.pictures) - begin
    yield "silent: and q", quit(t)
    t.close()
    # What the usual pace is right now, a terminal that answers says.
    t = view(MAN, "--play", "0")
    t.listen(30, lambda: len(t.pictures) > 10)
    begin = len(t.pictures)
    t.listen(3)
    usual = len(t.pictures) - begin
    yield "a terminal that never answers gets pictures at the usual pace", None if count > 0.7 * usual and usual > 13 else f"{count} and not {usual} in 3 s"
    yield "usual: and q", quit(t)
    t.close()

    # 2.4 Mbit a second. The terminal outside answers when it has the whole picture.
    t = view(MAN, "--play", "0", says="far", rate=300_000)
    t.listen(30, lambda: len(t.pictures) > 3)
    begin = len(t.pictures)
    t.listen(4)
    count, before = len(t.pictures) - begin, len(t.got)
    yield "a slow line gets as many pictures as it takes", None if count >= 4 else f"{count} in 4 s"
    t.key(" ")
    yield "and a key acts within a second there", None if t.listen(1, lambda: "○".encode() in t.got[before:]) else "no sign of it"
    t.key(" ")
    t.listen(1)
    pressed = time.time()
    wrong = quit(t)
    yield "and so does q, in the middle of a picture", wrong or (None if time.time() - pressed < 1.5 else f"{time.time() - pressed:.1f} s")
    t.close()

    # Each byte of an answer alone, as a line may cut them. "i=" would come nearer and "q" would end it.
    t = view(TRUCK, *SEEN, apart=True)
    _, size, picture, _ = t.settle(1.5)
    yield "answers in pieces are no keys", same(picture, drawn(TRUCK, size, own_camera(*CAMERA))[0]) if len(t.pictures) < 4 else f"{len(t.pictures)} pictures"
    for key in ("right", "right", "left", "left"):
        t.key(key)
        t.listen(0.5)
    yield "also between keys", same(t.settle()[2], picture)
    yield "in pieces: and q", quit(t)
    t.close()

    # Nobody reads. The terminal is as good as gone, but it is not closed.
    t = view(MAN, "--play", "0", "--pictures", "cells")
    t.listen(20, lambda: HALF.encode() in t.got)
    child = t.child()
    time.sleep(1)
    os.kill(child, signal.SIGTERM)
    end = time.time() + 15
    while folders() and time.time() < end or subprocess.run(["/bin/ps", "-o", "stat=", "-p", str(child)], capture_output=True, text=True).stdout.strip()[:1] not in ("", "Z", "?") and time.time() < end:
        time.sleep(0.1)
    yield "TERM ends it within seconds although nobody reads", None if time.time() < end - 9 else f"{time.time() - end + 15:.1f} s"
    t.ended()
    t.close()


def cut_answers():
    """An answer that has no end, as a line that breaks off leaves it. The keys after it are keys."""
    ends = lambda t, most: None if t.code == 0 and time.time() - pressed < most else f"exit {t.code} after {time.time() - pressed:.1f} s"
    t = view(TRUCK, says="cut")
    t.listen(20, lambda: b"\x1b[?2026l" in t.got)
    pressed = t.key("q")
    t.listen(8)
    yield "the first answer of all, then q", ends(t, 4)
    t.ended(0), t.close()
    for half, name in ((b"\x1b_Gi=7;OK", "an answer about a picture"), (b"\x1bP>|gho", "a name"), (b"\x1b[6;2", "a size"), (b"\x1b", "an escape")):
        for keys, what in ((["q"], "q once"), (["\x03"], "ctrl-c once"), (["x"] + ["q"] * 10, "x and ten times q")):
            t = view(TRUCK)
            t.settle()
            os.write(t.fd, half)
            t.listen(0.1)
            for key in keys:
                if t.code is None:
                    pressed = t.key(key)
                    t.listen(0.03)
            t.listen(6)
            yield f"{name}, then {what}", ends(t, 3)
            t.ended(0), t.close()
    t = view(TRUCK, *SEEN)
    _, size, _, _ = t.settle()
    os.write(t.fd, b"\x1b_Gi=7;OK")
    t.listen(0.1)
    t.key("right")
    want = drawn(TRUCK, size, own_camera(*turned(*CAMERA, middle(TRUCK), ["right"])))[0]
    yield "an answer about a picture, then an arrow, which turns it", same(t.settle(1.5)[2], want)
    yield "and q", quit(t)
    t.close()


def resting():
    """After a while without a key time stops, and a key makes it go on."""
    t = view(MAN, "--play", "0", "--rest", "3")
    t.listen(20, lambda: len(t.pictures) > 5)
    t.listen(1.5)
    begin = t.key("x")
    before = len(t.pictures)
    stopped = t.listen(20, lambda: "○".encode() in t.got)
    took = time.time() - begin
    yield "3 seconds after the last key time stops, as with space", None if stopped and took > 2.9 and len(t.pictures) > before else f"{stopped} after {took:.1f} s"
    _, size, picture, _ = t.settle()
    last, sent, before = t.screen().row(29), len(t.got), usage(t.child())[1]
    at = re.search(r"(\d+\.\d\d) / ", last)
    yield "the picture is that of the moment in the line", same(picture, drawn(MAN, size, f"play=0 time={at[1]}")[0]) if at else last
    t.listen(4)
    used = usage(t.child())[1] - before
    yield "then nothing is sent", None if len(t.got) == sent else f"{t.got[sent:][:80]!r}"
    yield "and it costs under 1% of a core", None if used < 0.04 else f"{used:.3f} s in 4 s"
    for name, key in (("space only wakes it", " "), ("a key without a meaning wakes it", "x"), ("an arrow wakes it and turns", "right")):
        before = len(t.pictures)
        mark = len(t.got)
        t.key(key)
        t.listen(1)
        yield name, None if len(t.pictures) > before + 5 and "◐".encode() in t.got[mark:] else f"{len(t.pictures) - before} pictures"
        t.listen(20, lambda: "○".encode() in t.got[mark:])
        t.settle()
    _, size, picture, _ = t.settle()
    at = re.search(r"(\d+\.\d\d) / ", t.screen().row(29))
    # Where the camera of the whole scene stands depends on the pose, so only that it is another picture is looked at.
    yield "it has turned", None if picture != drawn(MAN, size, f"play=0 time={at[1]}")[0] else "it has not"
    yield "resting: and q", quit(t)
    t.close()
    t = view(MAN, "--play", "0", "--rest", "0")
    t.listen(20, lambda: len(t.pictures) > 5)
    t.listen(2)
    yield "0 is never", None if "○".encode() not in t.got else "it stops"
    yield "never: and q", quit(t)
    t.close()


def no_place():
    """The folder for temporary files is full, or not there. A disk image of 3 MB is the full one: a real disk without a window."""
    said = lambda t: COLOUR.sub("", t.got.decode(errors="replace").rsplit("\x1b[?1049l", 1)[-1]).replace("\r", "")
    t = view(TRUCK, env={"TMPDIR": str(FOLDER / "nowhere")})
    t.listen(20)
    good = t.code == 1 and str(FOLDER / "nowhere") in said(t) and "TMPDIR" in said(t) and t.screen().modes.get(1049) is False
    yield "no folder: the error names it and says what to do", None if good else f"exit {t.code}: {said(t)!r}"
    t.close()
    image, place = FOLDER / "full.dmg", FOLDER / "full"
    image.unlink(missing_ok=True)
    place.mkdir(exist_ok=True)
    disk = lambda *a: subprocess.run(["/usr/bin/hdiutil", *map(str, a)], capture_output=True, text=True, timeout=120, check=True)
    disk("create", "-quiet", "-size", "3m", "-fs", "HFS+", "-volname", "e3dfull", image)
    disk("attach", "-quiet", "-nobrowse", "-mountpoint", place, image)
    try:
        t = view(MAN, "--play", "0", env={"TMPDIR": str(place)})
        t.listen(30)
        good = t.code == 1 and str(place) in said(t) and "o space left" in said(t) and "TMPDIR" in said(t) and t.screen().modes.get(1049) is False
        yield "a full disk: the error names it, and nothing crashes", None if good else f"exit {t.code}: {said(t)!r}"
        t.close()
        yield "and nothing is left there", None if not list(place.glob("e3d-*")) else f"{list(place.iterdir())}"
    finally:
        disk("detach", "-quiet", place)
        image.unlink()


def odd_sizes():
    """Very wide, higher than there are marks for the rows, and a size that changes while pictures are on their way."""
    for rows, columns, high in ((12, 500, 11), (320, 20, 141)):
        t = view(TRUCK, *SEEN, size=(rows, columns))
        _, size, picture, cells = t.settle()
        places = sum(c[0] == PLACE for c in t.screen().cells.values())
        wrong = None if cells == (columns, high) and places == columns * high and t.screen().row(rows - 1).strip() else f"over {cells}, on {places} cells"
        yield f"{rows} rows and {columns} columns", wrong or same(picture, drawn(TRUCK, size, own_camera(*CAMERA))[0])
        yield f"{rows} by {columns}: and q", quit(t)
        t.close()
    t = view(TRUCK, *SEEN, delay=0.3)
    t.listen(20, lambda: t.pictures)
    for rows, columns in ((10, 90), (50, 30), (2, 200), (25, 80)):
        t.key("right")
        t.resize(rows, columns)
        t.listen(0.1)
    _, size, picture, cells = t.settle(1.5)
    want = drawn(TRUCK, size, own_camera(*turned(*CAMERA, middle(TRUCK), ["right"] * 4)))[0]
    yield "four sizes and four keys while pictures are on their way", same(picture, want) if cells == (80, 24) else f"over {cells}"
    yield "four sizes: and q", quit(t)
    t.close()


@contextlib.contextmanager
def tmux(passthrough):
    """A tmux of our own in our terminal. Gives the terminal, and the command that speaks to that tmux."""
    if not TMUX:
        raise RuntimeError("tmux is not on the PATH")
    files, socket, conf = FOLDER / "files", FOLDER / "t", FOLDER / "tmux.conf"
    shutil.rmtree(files, ignore_errors=True)
    files.mkdir(parents=True)
    socket.unlink(missing_ok=True)
    conf.write_text(f"set -g allow-passthrough {passthrough}\nset -g default-shell /bin/sh\nset -g escape-time 10\n")
    env = {k: v for k, v in CLEAN.items() if not k.startswith(("TMUX", "SSH_"))} | {"TMPDIR": str(files), "LANG": "en_US.UTF-8", "PS1": "ready> "}
    say = lambda *a: subprocess.run([TMUX, "-S", str(socket), *map(str, a)], env=env, capture_output=True, text=True, timeout=60).stdout.strip()
    t = Terminal(TMUX, "-S", socket, "-f", conf, "new-session", "/bin/sh", env=env)
    try:
        t.listen(20, lambda: b"ready>" in t.got)
        yield t, say
    finally:
        say("kill-server")
        t.ended()
        t.close()


def in_tmux():
    """The real tmux, with the terminal around it played by this script."""
    with tmux("on") as (t, say):
        say("send-keys", " ".join(map(str, [E3D, "view", TRUCK, *SEEN, "--threads", "2"])) + '; echo "ended"_$?', "Enter")
        _, size, picture, cells = t.settle()
        yield "with passthrough the picture is that of draw", same(picture, drawn(TRUCK, size, own_camera(*CAMERA))[0]) if cells == (100, 28) else f"over {cells}: {say('capture-pane', '-p')[-300:]!r}"
        numbers = {int(dict(k.split(b"=", 1) for k in m[1].split(b","))[b"i"]) for m in PICTURE.finditer(t.got) if b"a=T" in m[1]}
        colours = {c[1] for c in t.screen().cells.values() if c[0] == PLACE}
        yield "its cells have the number as a colour of the palette", None if len(numbers) == 1 and max(numbers) < 256 and colours == {PALETTE[max(numbers)]} else f"{numbers}, {colours}"
        title = say("display-message", "-p", "#{pane_title}")
        yield "tmux takes nothing for a title", None if "Ga=" not in title and "a=q" not in title else title
        sent = len(t.pictures)
        t.listen(5)
        yield "at rest no picture is sent", None if len(t.pictures) == sent else f"{len(t.pictures) - sent} in 5 s"
        t.key("right")
        want = drawn(TRUCK, size, own_camera(*turned(*CAMERA, middle(TRUCK), ["right"])))[0]
        t.listen(5, lambda: t.pictures[-1][2] == want)
        yield "a key turns it", same(t.pictures[-1][2], want)
        # Another window in front: tmux drops the pictures of this one.
        say("new-window", "/bin/sh")
        t.listen(1)
        say("send-keys", "-t", ":0", "Right")
        t.listen(2)
        say("select-window", "-t", ":0")
        want = drawn(TRUCK, size, own_camera(*turned(*CAMERA, middle(TRUCK), ["right", "right"])))[0]
        t.listen(10, lambda: t.pictures[-1][2] == want)
        yield "a picture that tmux dropped comes when its window is back", same(t.pictures[-1][2], want)
        t.key("q")
        t.listen(20, lambda: "ended_" in say("capture-pane", "-p"))
        text = say("capture-pane", "-p")
        yield "q ends it, and the shell gets no answer to read", None if "ended_0" in text and "62c" not in text and "_G" not in text and not folders() else f"{text!r} {folders()}"
        gone = [m[1] for m in PICTURE.finditer(t.got) if b"a=d" in m[1]]
        yield "and the terminal around tmux forgets the picture", None if gone and int(re.search(rb"i=(\d+)", gone[-1])[1]) in numbers else f"{gone}"
    with tmux("off") as (t, say):
        say("send-keys", " ".join(map(str, [E3D, "view", TRUCK, *SEEN, "--threads", "2"])) + '; echo "ended"_$?', "Enter")
        t.listen(20, lambda: HALF.encode() in t.got)
        t.listen(1)
        text = say("capture-pane", "-p")
        yield "without passthrough there are half blocks, and the line says so", None if text.count(HALF) == 2800 and " cells " in text and not t.pictures else f"{text.count(HALF)}: {text[-200:]!r}"
        t.key("q")
        t.listen(20, lambda: "ended_" in say("capture-pane", "-p"))
        text = say("capture-pane", "-p")
        yield "q ends it there", None if "ended_0" in text and not folders() else f"{text!r}"


def in_screen():
    """The real screen of macOS. It is built for 16 colours and makes them of the 256 that it gets, so only what stands where is looked at. `ways` looks at the 256."""
    files, place = FOLDER / "files", FOLDER / "s"
    for folder in (files, place):
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
    place.chmod(0o700)
    conf = FOLDER / "screenrc"
    conf.write_text("startup_message off\ndefutf8 on\n")
    env = CLEAN | {"SCREENDIR": str(place), "TMPDIR": str(files), "LANG": "en_US.UTF-8"}
    for name, more in (("", []), ("on a ground of 8,2,0 ", ["--background", DARK])):
        t = Terminal("/usr/bin/screen", "-U", "-c", conf, "-S", "e3d", E3D, "view", TRUCK, *SEEN, *more, "--threads", "2", env=env, size=(24, 70))
        t.listen(30, lambda: t.got.decode(errors="replace").count(HALF) >= 23 * 70)
        t.listen(1)
        screen = t.screen()
        rows = [screen.row(y) for y in range(24)]
        # screen draws the last cell of a row only with the next one.
        filled = sum(set(row[:69]) == {HALF} for row in rows[:23])
        yield f"{name}half blocks fill it, with the line below, and no picture command comes through", None if filled == 23 and "cells" in rows[23] and "quit" in rows[23] and b"_G" not in t.got else f"{filled} rows, {rows[23]!r}"
        t.key("q")
        t.listen(20)
        yield f"{name}q ends it, and screen with it", None if t.code is not None and not folders() else f"{t.code}, {folders()}"
        if t.code is None:
            subprocess.run(["/usr/bin/screen", "-S", "e3d", "-X", "quit"], env=env, capture_output=True, timeout=20)
            t.ended()
        t.close()


def refused():
    out = run("view", TRUCK)
    good = out.returncode == 1 and not out.stdout and out.stderr.count("\n") == 1 and "terminal" in out.stderr
    yield "in a pipe", None if good else f"exit {out.returncode}: {out.stdout[:100]!r}{out.stderr}"
    for name, args, env in (("in a dumb terminal", [TRUCK], {"TERM": "dumb"}), ("a scene that is not there", [FOLDER / "none.gltf"], {}), ("an animation it lacks", [TRUCK, "--play", "dance"], {})):
        t = view(*args, env=env)
        code = t.ended()
        text = COLOUR.sub("", t.got.decode()).replace("\r", "")
        good = code == 1 and text.count("\n") == 1 and "\x1b" not in text and "not built" not in text
        yield name, None if good else f"exit {code}: {text[:100]!r}"
        t.close()


def checks():
    FOLDER.mkdir(parents=True, exist_ok=True)
    # Only these two need ph, and without it there is nothing that they could look at. Not everybody has it.
    if PH.exists():
        yield "in the real ph, with real keys", "program", in_ph()
    else:
        print("    view       two groups are left out, since there is no ph at ~/.local/bin/ph", flush=True)
    yield "in other terminals", "own", outside()
    if PH.exists():
        yield "a ph window that somebody squeezes", "program", low_in_ph()
    yield "hardly any room", "own", low()
    yield "the motion of LOOK.md", "own", motion()
    yield "a scene file with a script", "own", living()
    yield "the line under the picture", "own", line()
    yield "pictures are memory and not files on the disk", "program", memory()
    yield "how the pictures come", "own", ways()
    yield "pictures do not queue up", "own", flow()
    yield "an answer without an end swallows no key", "own", cut_answers()
    yield "in the real tmux", "program", in_tmux()
    yield "in the real screen", "program", in_screen()
    yield "rest", "own", resting()
    yield "no place for the pictures", "program", no_place()
    yield "odd sizes", "own", odd_sizes()
    yield "every way to end it", "program", ending()
    yield "ctrl-z and fg in zsh", "program", stopping()
    yield "where it cannot run", "own", refused()
