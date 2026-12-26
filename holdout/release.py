"""Intents R1 to R4: what view costs, what it leaves behind, the ways it shows a picture, and what a stranger meets.

All from outside. The terminal is a pty of ours that says what it can do, or a tmux of ours inside that pty. What hangs on the clock says so.
"""
import contextlib, ctypes, io, json, os, re, select, shutil, signal, subprocess, sys, time, base64, zlib, tomllib
import numpy as np
from PIL import Image
import lab, live, screen

# Stands between the shell of the pane and e3d, to know its number and how it really ended. What a terminal sends to all does not end it.
WATCH = """import signal, subprocess, sys
kept = signal.SIGINT, signal.SIGHUP
for s in kept: signal.signal(s, signal.SIG_IGN)
p = subprocess.Popen(sys.argv[2:], preexec_fn=lambda: [signal.signal(s, signal.SIG_DFL) for s in kept])
open(sys.argv[1] + "/pid", "w").write(str(p.pid) + "\\n"); c = p.wait()
open(sys.argv[1] + "/ended", "w").write(str(c) + "\\n"); sys.exit(128 - c if c < 0 else c)"""
# A shell with job control, as a person has it: it takes the terminal back when the program stops, and fg gives it again.
JOBS = 'set -m; /bin/sh -c \'echo $$ >"$0/pid"; exec "$@"\' "$0" "$@"; /bin/stty -g >"$0/stopped"; until [ -e "$0/go" ]; do /bin/sleep 0.1; done; fg >"$0/fg"'


class Term(screen.Pane):
    """takes: f if it can read files, d if it takes data in the stream. mute: it answers nothing at all. slow: bytes a second that it reads.
    lag: seconds that it needs before a file and again in the middle of it. cells: look at the half blocks, whatever else it can."""
    def __init__(s, *args, takes="fd", mute=False, slow=0, lag=0, cells=None, tmp=None, under=None, **more):
        s.takes, s.mute, s.slow, s.lag, s.inside = takes, mute, slow, lag, False; s.cells = not takes if cells is None else cells; s.on = {}; s.kinds = []; s.files = set(); s.marks = []; s.lost = []; s.sent = 0; s.master = None
        s.box = lab.run.TMP / "out" / f"box{time.monotonic_ns()}"; s.box.mkdir(); s.tmp = tmp or s.box / "tmp"; s.tmp.mkdir(exist_ok=True)
        under = (sys.executable, "-c", WATCH, str(s.box)) if under is None else under(s.box) if callable(under) else under
        super().__init__(*args, shows=bool(takes), under=under, TMPDIR=f"{s.tmp}/", RAYON_NUM_THREADS="1", **more); s.raw = bytearray()

    def type(s, keys):
        if not (s.inside and s.mute):
            super().type(keys)

    def read(s, wait=0.05):
        before = len(s.raw); s.inside = True
        try:
            return super().read(wait)
        finally:
            s.inside = False
            if s.slow:
                time.sleep((len(s.raw) - before) / s.slow)

    def load(s, o, load):
        """The bytes that a command means, from its own text or from a file, as the protocol says."""
        data = base64.b64decode(load); how = o.get("t", "d")
        if how == "d" and "d" in s.takes:
            return data
        if how not in "ft" or "f" not in s.takes:
            raise ValueError("EINVAL:not here")
        name = data.decode(); s.files.add(name); time.sleep(s.lag)
        with open(name, "rb") as f:
            size = os.fstat(f.fileno()).st_size; f.seek(int(o.get("O", 0))); data = f.read(size // 2); time.sleep(s.lag); data += f.read()
        if how == "t":
            os.unlink(name)
        return data[:int(o["S"])] if "S" in o else data

    def kitty(s, body):
        if not s.takes:
            return
        keys, _, load = body.partition(";"); o = dict(p.split("=", 1) for p in keys.split(",") if "=" in p); a = o.get("a", "t")
        if a == "d":
            if o.get("d", "a") in "aA":
                s.on.clear()
            elif o["d"] in "iI":
                s.on.pop(o.get("i"), None)
            return
        if a == "p":
            s.on[o.get("i")] = True
        if a not in "tTq":
            return
        if len(load) > 4096:
            s.lost.append(f"{len(load)} characters in one command, and the protocol allows 4096")
        if s.parts is None:
            s.parts = [o, []]
        s.parts[1].append(load)
        if o.get("m") == "1":
            return
        (o, parts), s.parts = s.parts, None; a = o.get("a", "t")
        try:
            data = s.load(o, "".join(parts)); s.sent += len(data) * (a != "q"); data = zlib.decompress(data) if o.get("o") == "z" else data; deep = int(o.get("f", 32)) // 8
            im = np.asarray(Image.open(io.BytesIO(data)).convert("RGB")) if o.get("f") == "100" else np.frombuffer(data, np.uint8, int(o["v"]) * int(o["s"]) * deep).reshape(int(o["v"]), int(o["s"]), deep)[..., :3]
            say = "OK"
        except Exception as e:
            say = str(e) if str(e).startswith("E") else f"EBADF:{type(e).__name__}"
        if a != "q":
            if say == "OK":
                s.pictures.append(im); s.marks.append(zlib.crc32(im.tobytes())); s.kinds.append((o.get("t", "d"), o.get("f", "32")))
                if a == "T":
                    s.on[o.get("i")] = True
            else:
                s.lost.append(say)
        if ("i" in o or "I" in o) and o.get("q", "0") not in ("2", "1" if say == "OK" else "2"):
            s.type(f"\x1b_G{','.join(f'{n}={o[n]}' for n in 'iIp' if n in o)};{say}\x1b\\")

    def picture(s):
        shows, s.shows = s.shows, not s.cells
        try:
            return super().picture()
        finally:
            s.shows = shows

    def until(s, so, wait=screen.LONG):
        """As in Pane, but it also looks after each picture, since a slow terminal always has something waiting."""
        end = time.monotonic() + wait; n = None
        while time.monotonic() < end:
            here = s.read(); now = None if s.cells else len(s.pictures)
            if now != n or not here or not select.select([s.master], [], [], 0)[0]:
                n = now
                if got := so():
                    return got
            if not here:
                return None

    def line(s):
        """The text below the picture, or all the text there is with no half blocks."""
        return "\n".join("".join(c for c in l if c not in "▀▄█") for l in s.screen.display)

    def watch(s, seconds):
        end = time.monotonic() + seconds
        while (left := end - time.monotonic()) > 0 and s.read(min(left, 0.05)):
            pass

    def note(s, name, wait=screen.LONG, reads=True):
        """What stands in a note of the pane, when it is there."""
        end = time.monotonic() + wait
        while time.monotonic() < end:
            if (s.box / name).exists() and (text := (s.box / name).read_text().strip()):
                return text
            s.read() if reads else time.sleep(0.05)
        raise ValueError(f"no {name} within {wait} s")

    def pid(s):
        return int(s.note("pid"))

    def litter(s):
        """Files that are still there: in the temporary folder, or wherever the terminal was sent to."""
        here = [str(f.relative_to(s.tmp)) for f in s.tmp.rglob("*")] + [f for f in s.files if os.path.exists(f)]
        return f"left behind: {sorted(here)[:4]}" if here else None

    def gone(s, key="", code=None):
        """Types a key, or nothing after a signal, and says what is not as it was."""
        if wrong := s.end(key):
            if wrong.startswith("stty "):  # only what is not the same
                a, b = (dict(w.split("=") for w in w.split(":") if "=" in w) for w in wrong[5:].split(" became ")); wrong = "stty is not as before: " + ", ".join(f"{n} {v} became {b.get(n)}" for n, v in a.items() if b.get(n) != v)
            return wrong
        if (got := int(s.note("ended", 5))) not in (code if isinstance(code, tuple) else (code,)):
            return f"ended with {got}, not {code} (below 0: by that signal)"
        return "a picture stays on the screen" if s.on else s.litter()

    def close(s):
        with contextlib.suppress(OSError, ValueError):
            os.kill(int((s.box / "pid").read_text()), signal.SIGKILL)
        with contextlib.suppress(OSError):
            os.killpg(s.p.pid, signal.SIGKILL)
        if s.master is not None:
            os.close(s.master)
        s.p.wait()


@contextlib.contextmanager
def term(*args, **more):
    p = Term(*args, **more)
    try:
        yield p
    finally:
        p.close()


def step(intent, name, check, *args, source="own"):
    lab.run.record(intent, source, name, lab.run.attempt(check, *args))


def alive(pid):
    p = subprocess.run(["/bin/ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
    return p[:1] if p and p[0] != "Z" else ""


def dies(pid, wait=15):
    end = time.monotonic() + wait
    while alive(pid):
        if time.monotonic() > end:
            return f"still running after {wait} s"
        time.sleep(0.1)


def used(pid):
    """Seconds of processor and bytes written to the disk, as the kernel counts them for one process (rusage_info_v4)."""
    lib = ctypes.CDLL("/usr/lib/libSystem.dylib"); a = (ctypes.c_uint64 * 64)(); base = (ctypes.c_uint32 * 2)(); lib.mach_timebase_info(base)
    if lib.proc_pid_rusage(pid, 4, a):
        raise ValueError(f"no process {pid}")
    return (a[2] + a[3]) * base[0] / base[1] / 1e9, a[2 + 17]


def scenes():
    d = screen.scenes()
    if not (d / "bar.glb").exists():  # higher than the picture, so a picture made of two moments has a step in it
        f = lab.File(); i = f.put("bar", mesh=f.shape("quad", f.paint((1, 0.6, 0.2), unlit=True), "both"), translation=[-2, 0, 0], scale=[0.4, 4, 1]); f.eye(2)
        f.add("animations", {"name": "slide", "samplers": [{"input": f.accessor([[0], [2]], "SCALAR", bounds=True), "output": f.accessor([[-2, 0, 0], [2, 0, 0]], "VEC3")}], "channels": [{"sampler": 0, "target": {"node": i, "path": "translation"}}]})
        f.j["extensionsUsed"] = ["KHR_materials_unlit"]; f.save(d / "bar.glb", "glb")
    return d


def bar(im):
    """The first and the last column of the bar in each row."""
    m = im[..., 0] > 150
    if not m.any(1).all():
        raise ValueError("a row without the bar")
    return m.argmax(1), m.shape[1] - 1 - m[:, ::-1].argmax(1)


def whole(pictures):
    """Each picture is one moment of the slide, and the picture that draw makes of that moment."""
    k = lab.run; h, w = pictures[0].shape[:2]; lines, files, edges = [], [], []
    for n, im in enumerate(pictures):
        if im.shape != (h, w, 3):
            return f"sizes change: {im.shape}"
        a, b = bar(im)
        if np.ptp(a) > 1 or np.ptp(b) > 1:
            return f"picture {n} of {len(pictures)} is made of two moments: the bar begins at columns {a.min()} to {a.max()}"
        t = (((a[0] + b[0] + 1) / w - 1) * 2 * w / h + 2) / 2; files.append(k.TMP / "out" / f"moment{n}.png"); edges.append((a[0], b[0])); lines.append(f"draw {files[-1]} size={w}x{h} play=slide time={min(max(t, 0), 2)}")
    p = k.cli("run", k.TMP / "live" / "bar.glb", input="\n".join(lines) + "\n")
    if '"error"' in p.stdout or p.stderr:
        return p.stdout[:200] + p.stderr[:200]
    for n, (im, f, (a, b)) in enumerate(zip(pictures, files, edges)):
        odd = (np.abs(im.astype(int) - np.asarray(Image.open(f).convert("RGB"), int)) > 2).any(2); odd[:, [c for e in (a, b) for c in range(e - 2, e + 3) if 0 <= c < w]] = False
        if odd.any():
            return f"picture {n}: {odd.sum()} pixels are not those of draw, away from the edges of the bar"


def moving(p, count=2, wait=screen.LONG):
    """Waits for that many new pictures that are not the same."""
    n = len(p.pictures)
    if not p.until(lambda: len(set(p.marks[n:])) >= count, wait):
        raise ValueError(f"{len(p.pictures) - n} new pictures within {wait} s or before it ended, and not {count} different ones")


def resting(p, quiet=1.5, wait=screen.LONG):
    """Waits until nothing has come for a while."""
    end = time.monotonic() + wait
    while time.monotonic() < end:
        n = len(p.raw); p.watch(quiet)
        if len(p.raw) == n:
            return
    raise ValueError("it does not come to rest")


# ---- R1. what it costs ----

def R1():
    d = scenes(); slide = (d / "bar.glb", "--play", "slide")
    with term(*slide, "--pictures", "file", "--size", "1280x800", cols=160, rows=50) as p:
        def disk():
            moving(p); n, pid = len(p.pictures), p.pid(); a = used(pid)[1]; p.watch(12); wrote = used(pid)[1] - a; one = p.pictures[-1].size; came = len(p.pictures) - n
            return f"{came} pictures in 12 s" if came < 20 else None if wrote < 5 * one else f"{wrote / 1e6:.0f} MB written to the disk in 12 s, with {came} pictures of {one / 1e6:.1f} MB"
        step("R1", "pictures by file in motion are not written to the disk (rusage of the kernel, 12 s)", disk, source="program")
        step("R1", "each of them is whole and is the picture of draw", lambda: str(p.lost[:2]) if p.lost else whole(p.pictures[2::max(1, len(p.pictures) // 14)][:16]))
        step("R1", "they come by file", lambda: None if {t for t, _ in p.kinds} in ({"f"}, {"t"}) else f"by {set(p.kinds)}")
    with term(*slide, "--pictures", "file", lag=0.06) as p:
        def late():
            moving(p, 8, 60); return str(p.lost[:2]) if p.lost else whole(p.pictures[-12:])
        step("R1", "a terminal that needs 120 ms to read a file still gets whole pictures", late)
        step("R1", "and q ends it", lambda: p.gone("q", 0))
    for name, args, more in (("files", ("--pictures", "file"), {}), ("a stream", ("--pictures", "stream"), {}), ("cells", ("--pictures", "cells"), dict(cells=True))):
        with term(d / "totem.glb", *args, **more) as p:
            def rest():
                p.still(); resting(p); pid = p.pid(); n = len(p.raw); a = used(pid)[0]; p.watch(10); spent = used(pid)[0] - a
                return f"{len(p.raw) - n} bytes sent at rest" if len(p.raw) != n else None if spent < 0.1 else f"{spent / 10:.1%} of a core at rest"
            step("R1", f"{name}: at rest nothing is sent and under 1% of a core used (10 s)", rest, source="program")
            step("R1", f"{name}: a key after the rest", lambda: None if (a := p.picture().copy()) is not None and ((b := p.press("\x1b[D")).shape != a.shape or (a != b).any()) else "changes nothing")
    with term(*slide, "--rest", "3") as p:
        def rests():
            moving(p); began = time.monotonic(); resting(p); took = time.monotonic() - began
            return None if took < 20 else f"only after {took:.0f} s"

        def again(key):
            resting(p); p.type(key); moving(p, 3, 10)
        step("R1", "--rest 3: time stops when no key comes (clock)", rests)
        step("R1", "--rest 3: at rest under 1% of a core", lambda: (a := used(p.pid())[0], p.watch(5), None if (b := used(p.pid())[0] - a) < 0.05 else f"{b / 5:.1%} of a core")[2])
        for name, key in (("space", " "), ("a key without a meaning", "x"), ("an arrow", "\x1b[D")):
            step("R1", f"--rest 3: {name} makes time go on", again, key)

        def held():
            end = time.monotonic() + 6
            while time.monotonic() < end:
                p.type("x"); p.watch(0.5)
            moving(p, 3, 2)
        step("R1", "--rest 3: with keys it does not rest (clock)", held); step("R1", "--rest 3: q ends it at rest", lambda: resting(p) or p.gone("q", 0))
    with term(*slide, "--rest=0") as p:
        step("R1", "--rest 0: never", lambda: (moving(p), p.watch(5), moving(p))[0])
    for bad in ("-1", "soon", ""):
        step("R1", f"refuses --rest {bad!r} and says so", says, ("view", d / "bar.glb", "--rest", bad), "rest")


# ---- R2. nothing left behind ----

def R2():
    k = lab.run; d = scenes(); slide = (d / "bar.glb", "--play", "slide"); totem = d / "totem.glb"
    ways = (("files", ("--pictures", "file"), {}), ("a stream", ("--pictures", "stream"), {}), ("cells", ("--pictures", "cells"), dict(cells=True)), ("no option", (), {}))
    for name, args, more in ways:
        for how, key, sign, code in (("q", "q", None, 0), ("ctrl-c", "\x03", None, (0, 130, -2)), ("TERM", "", signal.SIGTERM, -15), ("INT", "", signal.SIGINT, -2), ("HUP", "", signal.SIGHUP, -1)):
            if name in ("a stream", "cells") and how in ("INT", "HUP"):
                continue
            with term(*slide, *args, **more) as p:
                def ends():
                    if not p.until(lambda: p.picture() is not None):
                        return "no picture"
                    p.watch(0.5)
                    if sign:
                        os.kill(p.pid(), sign)
                    return p.gone(key, code)
                step("R2", f"{name}: {how} in motion leaves nothing", ends)

    def early():
        wrong = []
        for n in range(8):  # from before it has set anything up to its first pictures
            with term(*slide, "--pictures", "file") as p:
                pid = p.pid(); p.watch(n * 0.05); os.kill(pid, signal.SIGTERM); wrong.append(p.gone("", -15))
        return next((f"{n * 50} ms after its start: {w}" for n, w in enumerate(wrong) if w), None)
    step("R2", "TERM at eight moments of its start", early)
    for name, args in (("files", ("--pictures", "file")), ("a stream", ("--pictures", "stream"))):
        with term(*slide, *args) as p:
            def closed():
                moving(p); pid = p.pid(); os.close(p.master); p.master = None
                return dies(pid) or p.litter()
            step("R2", f"{name}: the terminal is closed", closed)
        with term(*slide, *args) as p:
            def stuck():
                moving(p); pid = p.pid(); time.sleep(2); os.kill(pid, signal.SIGTERM)
                return dies(pid) or p.litter()
            step("R2", f"{name}: TERM while the terminal has stopped reading", stuck)

    def killed():
        with term(*slide, "--pictures", "file") as a:
            moving(a); os.kill(a.pid(), signal.SIGKILL); a.note("ended"); left = {str(f) for f in a.tmp.rglob("*")} | a.files
            with term(*slide, "--pictures", "file", tmp=a.tmp) as b:
                moving(b); still = [f for f in left if os.path.exists(f)]
                return f"the next view leaves {still[:3]}" if still else b.gone("q", 0)
    step("R2", "after KILL the next view tidies up", killed)

    def two():
        with term(*slide, "--pictures", "file") as a:
            moving(a)
            with term(*slide, "--pictures", "file", tmp=a.tmp) as b, term(*slide, "--pictures", "file", tmp=a.tmp) as c:
                moving(b); moving(c); os.kill(c.pid(), signal.SIGKILL); c.note("ended"); mine = set(b.files)
                with term(*slide, "--pictures", "file", tmp=a.tmp) as e:
                    moving(e); moving(a); moving(b); e.type("q"); e.note("ended"); b.type("q"); b.note("ended")
                if late := [f for f in mine if os.path.exists(f)]:
                    return f"of one that ended by q there is still {late[:3]}"
            a.lost.clear(); n = len(a.pictures); moving(a, 5)
            return str(a.lost[:2]) if a.lost else whole(a.pictures[n:][:6]) or a.gone("q", 0)
    step("R2", "four at once, one of them killed: none takes the files of another", two)

    for name, sign in (("TSTP", signal.SIGTSTP), ("STOP", signal.SIGSTOP)):
        with term(totem, "--pictures", "file", under=lambda box: ("/bin/zsh", "-f", "-i", "-c", JOBS, str(box)), HISTFILE="") as p:
            guess = screen.Guess(totem, [(0, 0), (10, 0), (-10, 0), (20, 0), (-20, 0)]); side = []

            def seen(key=""):
                turn, _ = guess(p.press(key) if key else p.still())
                if guess.odd > 1e-3:
                    raise ValueError(f"{guess.odd:.1%} of the picture is not what draw gives")
                return turn[0]

            def stops():
                p.still(); side.append(seen("\x1b[D")); before = (p.notes / "before").read_text().strip(); os.kill(p.pid(), sign); after = p.note("stopped"); p.watch(0.5); flag = lambda t: re.sub(r"lflag=(\w+)", lambda m: f"lflag={int(m[1], 16) & ~0x20000000:x}", t); text = p.raw.decode("utf-8", "replace")
                if sign == signal.SIGSTOP:  # nobody can do anything about that one
                    return None if side[0] else "the key did not turn it"
                on = [n for n in ("1049", "1000", "1002", "1003", "1006", "2004") if text.rfind(f"\x1b[?{n}h") > text.rfind(f"\x1b[?{n}l")]
                return f"stty is {after} for the shell, not {before}" if flag(after) != flag(before) else f"modes {on} stay on for the shell" if on else "the cursor stays hidden for the shell" if text.rfind("\x1b[?25l") > text.rfind("\x1b[?25h") else None

            def goes():
                if alive(p.pid()) != "T":
                    return "it did not stop"
                n = len(p.pictures); (p.box / "go").touch(); p.until(lambda: len(p.pictures) > n, 5)
                if len(p.pictures) == n and sign == signal.SIGTSTP:
                    return "no picture after fg"
                turned = seen("\x1b[C")
                return None if side and turned == 0 else f"turned to {turned} after going back from {side}"
            step("R2", f"{name}: it stops" + (", and the shell has its terminal" if name == "TSTP" else ""), stops); step("R2", f"{name}: fg goes on where it was", goes); step("R2", f"{name}: q after that", lambda: p.end("q") or p.litter())


# ---- R3. the ways to show a picture ----

def tmux(box, passthrough):
    """A tmux server of our own, with its own socket and its own settings."""
    where = f"out/{box.name}/s"  # seen from the folder of the pane, since a socket's name has to be short
    conf = box / "tmux.conf"; conf.write_text(f'set -g default-terminal "tmux-256color"\nset -ga terminal-features ",*:RGB"\nset -g allow-passthrough {passthrough}\nset -g escape-time 20\n')
    return [shutil.which("tmux"), "-S", where, "-f", str(conf), "new-session"], where


def R3():
    k = lab.run; d = scenes(); totem = d / "totem.glb"; turns = [(0, 0), (10, 0), (-10, 0), (0, 10), (0, -10)]; guess = screen.Guess(totem, turns)

    def right(p, how, fallback=None, start=None):
        """The picture is the scene, it came the way it should, and a key turns it."""
        for key in ("", "\x1b[D"):
            turn, gap = guess(p.press(key) if key else p.still())
            if (abs(turn[0]) == 10) != bool(key) or (gap > 6 if how == "cells" else guess.odd > 1e-3):
                return f"after {key!r} it looks like {turn}, {gap:.1f} of 255 away, {guess.odd:.1%} of the dots off"
        kinds = set(p.kinds); text = p.line()
        if "Ga=" in text:
            return "a command for pictures stands on the screen as text, or in the title that tmux shows"
        if how == "cells" and kinds or how == "file" and not kinds <= {("f", "24"), ("f", "32"), ("t", "24"), ("t", "32"), ("f", "100"), ("t", "100")} or how == "stream" and kinds != {("d", "100")}:
            return f"pictures came as {kinds}"
        if fallback is not None and ("cells" in text) != fallback:
            return f"the line below the picture {'does not say' if fallback else 'says'} cells: {text.split()[-12:]}"
        return str(p.lost[:2]) if p.lost else None
    cases = [("reads files", dict(), (), "file", False), ("takes data only, as over ssh", dict(takes="d"), (), "stream", False), ("knows no pictures", dict(takes=""), (), "cells", True), ("says nothing at all", dict(takes="", mute=True), (), "cells", True),
             ("file chosen", dict(), ("--pictures", "file"), "file", None), ("stream chosen", dict(), ("--pictures", "stream"), "stream", None), ("cells chosen", dict(cells=True), ("--pictures=cells",), "cells", None), ("auto chosen", dict(), ("--pictures", "auto"), "file", False),
             ("file chosen, and the terminal says nothing", dict(mute=True), ("--pictures", "file"), "file", None), ("stream chosen, and the terminal says nothing", dict(mute=True), ("--pictures", "stream"), "stream", None)]
    for name, more, args, how, fallback in cases:
        with term(totem, *args, **more) as p:
            step("R3", f"{name}: the picture of draw, by {how}", right, p, how, fallback); step("R3", f"{name}: q", lambda: p.gone("q", 0))
    with term(d / "bar.glb", "--play", "slide", "--pictures", "file", mute=True) as p:
        step("R3", "file chosen, and the terminal says nothing: it still moves", lambda: moving(p, 6))
    with term(totem, NO_COLOR="1") as p:
        def plain():
            wrong = right(p, "file"); text = [c for row in p.screen.buffer.values() for c in row.values() if c.data.isascii() and c.data.strip()]
            return wrong or ("no text" if not text else f"text in {odd}" if (odd := {(c.fg, c.bg) for c in text} - {("default", "default")}) else None)
        step("R3", "NO_COLOR: a picture, and no colour in the text", plain)
    for passthrough, takes, args, how, fallback in (("on", "fd", (), "file", False), ("on", "d", (), "stream", False), ("on", "", (), "cells", True), ("off", "fd", (), "cells", True), ("on", "fd", ("--pictures", "stream"), "stream", None), ("on", "fd", ("--pictures", "file"), "file", None)):
        name = f"tmux, passthrough {passthrough}, around it a terminal that takes {({'fd': 'files and data', 'd': 'data', '': 'no pictures'})[takes]}{' ' * bool(args)}{' '.join(args)}"; where = []

        def inside(box):
            command, socket = tmux(box, passthrough); where.append(socket)
            return command
        try:
            with term(totem, *args, takes=takes, cells=how == "cells", under=inside, TERM="xterm-256color") as p:  # tmux has to know the name
                step("R3", f"{name}: the picture of draw, by {how}", right, p, how, fallback)

                def ends():
                    p.type("q"); p.until(lambda: (p.notes / "after").exists(), 15)
                    return "it does not end" if not (p.notes / "after").exists() else "a picture stays on the screen of the terminal around" if p.on else p.litter()
                step("R3", f"{name}: q", ends)
        finally:
            subprocess.run([shutil.which("tmux"), "-S", where[0], "kill-server"], capture_output=True, cwd=k.TMP)

    # A textured ball that turns, so that no picture packs well and there is always a next one.
    screen.stone(); turning = d / "turning.scene"; turning.write_text("add eye camera pos=0,0,6 look=0,0,0 fov=45\nadd wheel node\nadd wheel/ball model file=stone.glb\nadd ground lamp pos=3,3,4 power=60\nscript wheel spin speed=40\n")
    with term(turning, "--pictures", "stream", "--threads", "2", "--size", "1280x800", cols=160, rows=50, slow=1e6) as p:
        size = lambda im: (np.abs(im.astype(int) - im[:, :1]) > 24).any(2).sum()

        def answers():
            moving(p, 3, 60); took = []
            for key in "+-+-":
                old = size(p.pictures[-1]); began = time.monotonic(); p.type(key); p.until(lambda: size(p.pictures[-1]) * (1 if key == "+" else -1) > old * (1.1 if key == "+" else -0.9), 10); took.append(time.monotonic() - began); p.watch(1)
            return None if min(took) <= 1 and sorted(took)[1] <= 1.5 else f"the picture answers after {[round(t, 1) for t in took]} s, with {p.sent / len(p.pictures) / 1e3:.0f} KB a picture"
        step("R3", "a line of 1 MB/s: a key shows within a second (clock)", answers)

        def ends():
            began = time.monotonic(); p.type("q"); p.note("ended"); took = time.monotonic() - began
            return p.gone("", 0) or (None if took <= 1.5 else f"after {took:.1f} s")
        step("R3", "a line of 1 MB/s: q ends it within a second (clock)", ends)
    step("R3", "refuses another word for --pictures and names the four", says, ("view", totem, "--pictures", "paper"), "auto", "file", "stream", "cells")

    def dumb():
        text = k.terminal("view", totem, TERM="dumb")
        return None if "\x1b" not in text and len(text.strip().splitlines()) == 1 and "terminal" in text.lower() else repr(text[:200])
    step("R3", "a dumb terminal gets one line and no escape character", dumb)


# ---- R4. what a stranger meets ----

CAMERA = ("--size", "640x400", "--camera", "--eye", "--look", "--fov", "45", "--play", "--time", "--ambient", "0.3", "--exposure", "--background", "--threads", "--gpu")
TAKES = {"check": (), "draw": (*CAMERA, "-o", "--smooth"), "raw": (*CAMERA, "-o", "--show", "depth", "position", "face", "normal", "node", "base", "metal", "rough", "diffuse", "specular", "emit", "light"), "at": CAMERA, "tree": (), "run": ("add", "set", "move", "remove", "play", "stop", "script", "later", "step", "draw", "raw", "at", "tree", "save"),
         "film": (*CAMERA, "-o", "--smooth", "--fps", "30", "--seconds", "5"), "view": (*CAMERA, "--smooth", "--pictures", "auto", "file", "stream", "cells", "--rest", "600"), "compare": ("-o",)}


EXAMPLE = r"\b[a-z][\w-]*\.(gltf|glb|scene|png)\b"  # a file with a name, and not the OUT.png of a usage line


def says(args, *words, folder=None):
    """One line on stderr that has these words, exit 1, nothing on stdout."""
    p = lab.run.cli(*args, folder=folder); missing = [w for w in words if w.lower() not in p.stderr.lower()]
    return screen.refused(p) or (f"{p.stderr.strip()[:200]!r} does not say {missing}" if missing else None)


def R4():
    k = lab.run; d = scenes(); out = k.TMP / "out"; box = out / "release-names"; box.mkdir(); totem = d / "totem.glb"; version = tomllib.loads((k.ROOT / "Cargo.toml").read_text())["package"]["version"]

    def call(*args, program=k.E3D, **more):
        return subprocess.run([str(program), *map(str, args)], capture_output=True, text=True, timeout=300, cwd=k.TMP, **more)

    def good(p):
        if p.returncode or p.stderr or not p.stdout.strip() or "\x1b" in p.stdout:
            raise ValueError(f"exit {p.returncode}, {p.stderr[:150]!r}, {p.stdout[:80]!r}")
        return p.stdout
    has = lambda text, words: [w for w in words if not re.search(rf"(?<![\w-]){re.escape(w)}(?![\w-])", text)]
    shutil.copy2(k.E3D, box / "gltfpane"); (box / "link").mkdir(); (box / "link" / "gltfpane").symlink_to(k.E3D)

    def general():
        text = good(call("help")); lost = has(text, [*TAKES, *(w for w in CAMERA if w[0] == "-"), "--smooth", "--pictures", "--rest", "--json", "version"]); own = [l for l in text.splitlines() if re.search(rf"e3d \w+ .*{EXAMPLE}", l)]
        return f"does not name {lost}" if lost else f"{len(own)} examples" if len(own) < 3 else None
    step("R4", "help names every command and option, and has three examples", general)
    for form in ("--help", "-h"):
        step("R4", f"{form} is help", lambda: None if good(call(form)) == good(call("help")) else "another text")
    for name, words in TAKES.items():
        def one():
            text = good(call("help", name)); lost = has(text, words)
            return f"does not name {lost}" if lost else "another text with --help" if good(call(name, "--help")) != text else None if re.search(rf"e3d {name} .*{EXAMPLE}", text) or name == "run" and "e3d run" in text else "no example with a file"
        step("R4", f"help {name} is enough alone, and {name} --help is the same", one)
    step("R4", "help does not offer what a command does not take", lambda: str(more) if (more := [(c, w) for c, w in (("raw", "--smooth"), ("at", "--smooth"), ("tree", "--size"), ("check", "--gpu"), ("draw", "--fps"), ("film", "--rest"), ("draw", "--pictures")) if not has(good(call("help", c)), [w])]) else None)
    step("R4", "help of something that is no command", says, ("help", "drow"), "drow")

    def examples():
        """Every example of the help that draws, asks or lists, with a scene of ours in place of its own."""
        tried = 0
        for name in ("draw", "raw", "at", "tree", "check"):
            for l in good(call("help", name)).splitlines():
                if (m := re.match(rf"\s*(?:\$ )?e3d ({name} .*?)(?:\s{{2,}}.*|\s+#.*)?$", l)) and (words := m[1].split()) and any(re.fullmatch(r"[\w./-]+\.(gltf|glb|scene)", w) for w in words):
                    words = [str(d / "slide.glb") if re.fullmatch(r"[\w./-]+\.(gltf|glb|scene)", w) else str(box / os.path.basename(w)) if a == "-o" else w for a, w in zip(["", *words], words)]
                    if "--camera" in words or "--play" in words:
                        continue  # names that only its own scene has
                    p = call(*words); tried += 1
                    if p.returncode:
                        return f"{l.strip()!r}: {p.stderr[:150]}"
        return None if tried >= 5 else f"found {tried} examples to try"
    step("R4", "the examples of the help work as they stand", examples)
    for form in ("version", "--version", "-V"):
        step("R4", form, lambda: None if (g := good(call(form))) == f"e3d {version}\n" else repr(g))
    for how, program in (("a copy", box / "gltfpane"), ("a link", box / "link" / "gltfpane")):
        def named():
            texts = [good(call(*a, program=program)) for a in (("version",), ("help",), *(("help", c) for c in TAKES))]; old = [t for t in texts if re.search(r"\be3d\b", t)]; wrong = call("drow", program=program).stderr
            return repr(texts[0]) if texts[0] != f"gltfpane {version}\n" else f"{len(old)} texts still say e3d" if old else "help does not say gltfpane" if "gltfpane draw" not in texts[1] else f"an error says e3d: {wrong!r}" if re.search(r"\be3d\b", wrong) else None
        step("R4", f"{how} called gltfpane calls itself so", named)
    step("R4", "gltfpane draws the same picture", lambda: None if [good(call("compare", box / "a.png", box / "b.png")) for _ in [call("draw", totem, "-o", box / "a.png"), call("draw", totem, "-o", box / "b.png", program=box / "gltfpane")]][0].count('"same":true') else "another picture")

    # Exit codes and errors.
    (d / "broken.gltf").write_text('{"asset":{"version":"2.0"},"scene":3}'); call("draw", totem, "-o", box / "far.png", "--exposure", "0.3")
    for name, args, code in (("check of a good file", ("check", totem), 0), ("check of a broken file", ("check", d / "broken.gltf"), 1), ("check of a good and a broken file", ("check", totem, d / "broken.gltf"), 1), ("compare of two pictures that differ", ("compare", box / "a.png", box / "far.png"), 0), ("nothing at all", (), 1)):
        step("R4", f"exit code of {name}", lambda: None if (p := call(*args)).returncode == code else f"{p.returncode}, not {code}: {p.stderr[:100]}")
    for name, args, words in (("no such command", ("drow", totem), ("drow", "help")), ("no such option", ("draw", totem, "-o", box / "n.png", "--sise", "3x3"), ("sise",)), ("an option of another command", ("tree", totem, "--rest", "3"), ("--rest",)), ("no name for the picture", ("draw", totem), ("-o",)), ("a size that is none", ("draw", totem, "-o", box / "n.png", "--size", "big"), ("size", "big", "x")),
                              ("a scene that is not there", ("draw", d / "nothing.glb", "-o", box / "n.png"), ("nothing.glb",)), ("a folder as a scene", ("draw", d, "-o", box / "n.png"), (d.name,)), ("a folder that is not there", ("draw", totem, "-o", box / "nowhere" / "n.png"), ("nowhere",)), ("a camera that is not there", ("draw", totem, "-o", box / "n.png", "--camera", "nobody"), ("nobody",)),
                              ("--time alone", ("draw", totem, "-o", box / "n.png", "--time", "1"), ("play",)), ("view in a pipe", ("view", totem), ("terminal",))):
        step("R4", f"the error for {name}", says, args, *words)

    def pipe():
        """Whoever reads goes away early, as head does."""
        r, w = os.pipe(); os.close(r); p = subprocess.run([str(k.E3D), "help"], stdout=w, stderr=subprocess.PIPE, text=True, timeout=60); os.close(w)
        return None if p.returncode in (0, 1, -13) and "panicked" not in p.stderr else f"exit {p.returncode}, {p.stderr[:150]!r}"
    step("R4", "a reader that has gone is no crash", pipe)
    for sign in (signal.SIGTERM, signal.SIGINT, signal.SIGKILL):
        def cut():
            f = box / f"cut{int(sign)}.png"; f.write_bytes(b"the old one"); p = subprocess.Popen([str(k.E3D), "draw", str(totem), "-o", str(f), "--size", "3000x2000", "--smooth", "4", "--threads", "1"], stderr=subprocess.PIPE); time.sleep(0.7)
            if p.poll() is not None:
                return "it was done too soon to be cut"
            p.send_signal(sign); p.communicate(timeout=30)
            return f"ended with {p.returncode}" if p.returncode != -sign else None if f.read_bytes() == b"the old one" else "the old file is gone"
        step("R4", f"draw ended by {sign.name} dies of it and leaves the old file", cut)
    disk(k, d, call)


def disk(k, d, call):
    """A small disk of our own that is full. Each command finds a file of its name there, and it has to stay."""
    image, at = k.TMP / "out" / "small.dmg", k.TMP / "out" / "disk"; at.mkdir(); hdi = lambda *a: subprocess.run(["/usr/bin/hdiutil", *map(str, a)], capture_output=True, text=True, timeout=120)
    made = hdi("create", "-size", "4m", "-fs", "HFS+", "-volname", "e3dholdout", image); on = hdi("attach", "-nobrowse", "-noautoopen", "-mountpoint", at, image)
    if made.returncode or on.returncode:
        return step("R4", "a full disk", lambda: f"no disk to try it on: {made.stderr[:100]} {on.stderr[:100]}")
    try:
        old = {n: f"the old {n}".encode() for n in ("a.png", "a.mp4", "a.scene", "raw/depth.npy", "raw/nodes.json", "diff.png")}; (at / "raw").mkdir()

        def full():
            """The old files as they were and no room beside them, whatever the command before did."""
            (at / "fill").unlink(missing_ok=True)
            for n, b in old.items():
                (at / n).write_bytes(b)
            with open(at / "fill", "wb", 0) as f:
                for size in (65536, 4096, 512):
                    with contextlib.suppress(OSError):
                        while f.write(b"x" * size):
                            pass
        full(); screen.stone()  # its film is too large for the one block that the old file gives back
        before = {str(f.relative_to(at)) for f in at.rglob("*") if not str(f.relative_to(at)).startswith(".")}; totem = d / "totem.glb"

        def kept(names):
            now = {str(f.relative_to(at)) for f in at.rglob("*") if not str(f.relative_to(at)).startswith(".")}
            return f"new files: {now - before}, gone: {before - now}" if now != before else next((f"the old {n} is {len((at / n).read_bytes())} other bytes" for n in names if (at / n).read_bytes() != old[n]), None)
        for name, args, names in (("draw", ("draw", totem, "-o", at / "a.png"), ("a.png",)), ("film", ("film", d / "stone.glb", "-o", at / "a.mp4", "--fps", "5", "--seconds", "1"), ("a.mp4",)), ("raw", ("raw", totem, "-o", at / "raw", "--show", "depth"), ("raw/depth.npy", "raw/nodes.json")), ("compare", ("compare", k.TMP / "out" / "release-names" / "a.png", k.TMP / "out" / "release-names" / "far.png", "-o", at / "diff.png"), ("diff.png",))):
            step("R4", f"{name} on a full disk fails and leaves the old file", lambda: full() or screen.refused(p := call(*args)) or (None if "space" in p.stderr.lower() or "full" in p.stderr.lower() else f"does not say that the disk is full: {p.stderr[:150]!r}") or kept(names))

        def session():
            full(); p = call("run", totem, input=f"draw {at}/a.png\nsave {at}/a.scene\nstep 0.5\n"); a = [json.loads(l) for l in p.stdout.splitlines()]
            return kept(("a.png", "a.scene")) or (None if [list(x) for x in a] == [["ok"], ["error"], ["error"], ["ok", "time"]] and p.returncode == 0 else f"exit {p.returncode}, {a}")
        step("R4", "draw and save in run on a full disk answer with an error, leave the old files and go on", session)

        def room():
            (at / "fill").unlink(); before.discard("fill"); p = call("draw", totem, "-o", at / "a.png")
            return f"exit {p.returncode}, {p.stderr[:150]}" if p.returncode else None if Image.open(at / "a.png").size == (640, 400) else "no picture"
        step("R4", "with room again draw takes the place of the old file", room)
    finally:
        for _ in range(5):
            if not hdi("detach", at, "-force").returncode:
                break
            time.sleep(1)


INTENTS = dict(R1=R1, R2=R2, R3=R3, R4=R4)
