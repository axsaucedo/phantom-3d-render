"""How many pictures a second leave ph? python3 measure.py [SECONDS [LONG_COUNT [SECTION...]]]

Starts a ph daemon of its own (own socket, own HOME, all in ./tmp/ph) and the real `ph attach` in a pseudo-terminal, and plays the terminal: it says it is Ghostty, reads all that ph prints and counts the pictures in it. It reads and throws away; it does not decode or draw. The owner's daemon is not involved.
"""
import base64, fcntl, json, os, pathlib, pty, re, shutil, statistics, struct, subprocess, sys, termios, threading, time

HERE = pathlib.Path(__file__).parent.resolve()
ROOT = pathlib.Path(subprocess.check_output(["git", "-C", HERE, "rev-parse", "--show-toplevel"], text=True).strip())
TMP = ROOT / "tmp/ph"
PH = pathlib.Path.home() / ".local/bin/ph"
SECONDS = int(sys.argv[1]) if len(sys.argv) > 1 else 4
LONG = int(sys.argv[2]) if len(sys.argv) > 2 else 3000
SECTIONS = sys.argv[3:] or ["bare", "front", "pace", "gaps", "back", "memory", "window"]
COMMAND = re.compile(rb"\x1b_G([^;\x1b]*);?([^\x1b]*)\x1b\\")
HALF = chr(0x2580).encode()
SHADER = "0fe79506"

shutil.rmtree(TMP, ignore_errors=True)
(TMP / "home/stores").mkdir(parents=True)
ENV = {"PATH": "/usr/bin:/bin", "HOME": str(TMP / "home"), "LANG": "en_US.UTF-8", "SHELL": "/bin/sh", "PH_DEFAULT_CMD": "/bin/sh", "PH_SOCK": str(TMP / "s"), "PH_DIR": str(TMP / "home"), "PH_STORES": str(TMP / "home/stores"), "TERM": "xterm-ghostty"}


def ph(*a):
    return subprocess.run([PH, *map(str, a)], env=ENV, capture_output=True, text=True, timeout=30).stdout.strip()


class Terminal:
    """The far end of `ph attach`, or of another program."""

    def __init__(self, *argv, **more):
        self.reset()
        self.pid, self.fd = pty.fork()
        if self.pid == 0:
            time.sleep(0.3)  # until the window has its size
            os.execve(argv[0], argv, ENV | more)
        fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", 60, 200, 2000, 1200))
        threading.Thread(target=self.read, daemon=True).start()

    def reset(self):
        self.pictures, self.deleted, self.bytes, self.reads, self.blocks, self.open = [], 0, 0, 0, [], None

    def read(self):
        buf, probed = b"", False
        while True:
            try:
                b = os.read(self.fd, 1 << 20)
            except OSError:
                return
            if not b:
                return
            self.bytes += len(b)
            self.reads += 1
            buf += b
            if not probed and b"\x1b[c" in buf:
                probed = True
                os.write(self.fd, b"\x1bP>|ghostty 1.4.0\x1b\\\x1b[?0u\x1b[6;20;10t\x1b[?62c")
            end = 0
            for m in COMMAND.finditer(buf):
                end = m.end()
                self.command(dict(k.split(b"=", 1) for k in m[1].split(b",") if b"=" in k), m[2])
            # Whole frames of half blocks: a block of synchronised output with many of them.
            while (e := buf.find(b"\x1b[?2026l", end)) >= 0:
                s = buf.rfind(b"\x1b[?2026h", end, e)
                if s >= 0:
                    self.blocks.append((time.time(), buf.count(HALF, s, e)))
                end = e + 8
            buf = buf[end:]

    def command(self, k, data):
        if k.get(b"a") == b"d":
            self.deleted += 1
            return
        if k.get(b"a") == b"T":
            if k.get(b"t") == b"f":
                self.open = pathlib.Path(base64.b64decode(data).decode()).read_bytes()[:12]
            else:
                self.open = base64.b64decode(data[:16])
        if self.open and k.get(b"m", b"0") == b"0":
            if self.open[:4] == b"PIC!":
                self.pictures.append((struct.unpack(">Q", self.open[4:])[0], time.time()))
            self.open = None

    def close(self):
        os.kill(self.pid, 15)
        os.waitpid(self.pid, 0)


def rss(pid):
    return int(subprocess.run(["/bin/ps", "-o", "rss=", "-p", str(pid)], capture_output=True, text=True).stdout or 0) / 1024


def run(term, how, w, h, rate=0, count=10**9, seconds=SECONDS, front=True, watch=None):
    out = TMP / "out.json"
    out.unlink(missing_ok=True)
    argv = [sys.executable, HERE / "pane.py", how, w, h, rate, count, seconds, out]
    if term:
        term.reset()
        pane = ph("new", "--", *argv)
        # Asked for from outside of any pane, a new tab comes to the front by itself.
        ph("focus", pane if front else "p1")
    else:  # no ph in between: what the pseudo-terminal and this reader can do at best
        pane, term = None, Terminal(*map(str, argv))
    until = time.time() + seconds + 60
    while not out.exists():
        assert time.time() < until, f"the pane is not done: {ph('ls')} {ph('read', pane)}"
        time.sleep(0.25)
        if watch and not watch():
            ph("close", pane)
            return None
    time.sleep(0.6)
    r = json.loads(out.read_text())
    took = r["done"][-1] - r["start"]
    waits = []
    if how == "half":
        arrived = [t for t, n in term.blocks if n > r["cells"][0] * r["cells"][1] / 2]
    else:
        # A file can have a newer picture by the time it is read, and then the same one comes twice.
        first = {}
        for n, t in term.pictures:
            if n < len(r["done"]):  # else a file from the run before
                first.setdefault(n, t)
        arrived = list(first.values())
        waits = [1000 * (t - r["done"][n]) for n, t in first.items()]
    inside = [t for t in arrived if t <= r["done"][-1]]
    res = {"again": len(term.pictures) - len(arrived), "read": term.bytes / max(term.reads, 1), "written": len(r["done"]) / took, "left": len(inside) / took, "wait": statistics.median(waits) if waits else None, "arrived": len(arrived), "deleted": term.deleted, "mb": term.bytes / took / 1e6, "cells": r["cells"], "count": len(r["done"])}
    if pane:
        ph("close", pane)
    else:
        time.sleep(0.6)
        os.waitpid(term.pid, 0)
    time.sleep(0.3)
    return res


def line(name, runs):
    best = max(runs, key=lambda r: r["left"])
    wait = "" if best["wait"] is None else f", {best['wait']:.0f} ms from written to there"
    every = " ".join(f"{r['left']:.1f}" for r in runs)
    print(f"{name:26} written {best['written']:7.1f}/s, left ph {best['left']:6.1f}/s (runs: {every}), {best['mb']:.1f} MB/s{wait}, came twice {max(best['again'], 0)}, {best['deleted']} taken away for {best['arrived']} that came, {best['read']:.0f} bytes a read, pane {best['cells']}, load {os.getloadavg()[0]:.0f}", flush=True)


def speeds(t):
    for how in ["data", "file"]:
        for w, h in [(320, 200), (640, 400), (1280, 800)]:
            line(f"{how} {w}x{h}", [run(t, how, w, h) for _ in range(3)])
    line("half blocks, whole pane", [run(t, "half", 0, 0) for _ in range(3)])


def memory(t, daemon, how):
    a = (rss(daemon.pid), rss(t.pid))
    most = [0, 0]

    def watch():
        now = (rss(daemon.pid), rss(t.pid))
        most[:] = [max(x) for x in zip(most, now)]
        return now[0] - a[0] < 500 and now[1] - a[1] < 500

    r = run(t, how, 640, 400, count=LONG, seconds=240, watch=watch)
    time.sleep(1)
    z = (rss(daemon.pid), rss(t.pid))
    print(f"{how}: daemon {a[0]:.0f} before, {most[0]:.0f} at most, {z[0]:.0f} after; client {a[1]:.0f}, {most[1]:.0f}, {z[1]:.0f}")
    print("  stopped: it grew by over 500 MB" if r is None else f"  {r['count']} written, {r['written']:.0f}/s, {r['arrived']} pictures left ph, {r['deleted']} were deleted again in the terminal, load {os.getloadavg()[0]:.0f}", flush=True)


def main():
    print("load", os.getloadavg())
    daemon = subprocess.Popen([PH, "daemon", TMP / "s", TMP / "layout.json", TMP / "log.jsonl"], env=ENV, cwd=TMP, stdout=subprocess.DEVNULL, stderr=open(TMP / "daemon.stderr", "w"))
    terms = []
    try:
        while not (TMP / "s").exists():
            time.sleep(0.1)
        ph("new")
        t = Terminal(str(PH), "attach")
        terms.append(t)
        time.sleep(2.5)
        if "bare" in SECTIONS:
            print("\n## The same programs without ph")
            speeds(None)
        if "front" in SECTIONS:
            print("\n## As fast as they go, in front")
            speeds(t)
        if "pace" in SECTIONS:
            print("\n## At a pace")
            for how, w, h in [("data", 640, 400), ("file", 640, 400), ("file", 1280, 800)]:
                for rate in [10, 30]:
                    line(f"{how} {w}x{h} at {rate}/s", [run(t, how, w, h, rate) for _ in range(2)])
        if "gaps" in SECTIONS:
            print("\n## Is the old picture taken away before the new one is there?")
            for how in ["data", "data+hold", "file"]:
                line(f"{how} 640x400", [run(t, how, 640, 400, seconds=6)])
        if "back" in SECTIONS:
            print("\n## In a tab that is not in front")
            r = run(t, "data", 640, 400, front=False)
            print(f"written {r['written']:.1f}/s, pictures that left ph: {r['arrived']}")
        if "memory" in SECTIONS:
            print("\n## Memory, MB")
            for how in ["data", "file"]:
                memory(t, daemon, how)
        if "window" in SECTIONS:
            print("\n## In front, in a window with ph's shader")
            t.close()
            terms.remove(t)
            # The number that ph gives its shader: `ph setup --check` shows it in the name of the file.
            t = Terminal(str(PH), "attach", PH_SHADER=SHADER)
            terms.append(t)
            time.sleep(2.5)
            line("he is in it", [run(t, "file", 640, 400, 60) for _ in range(2)])
            os.write(t.fd, b"\x1b[O")
            line("he is in another window", [run(t, "file", 640, 400, 60) for _ in range(2)])
    finally:
        for t in terms:
            t.close()
        daemon.terminate()
        daemon.wait(10)
    print("load", os.getloadavg())


if __name__ == "__main__":
    main()
