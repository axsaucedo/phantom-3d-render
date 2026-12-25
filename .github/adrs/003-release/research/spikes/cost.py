# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy", "pillow"]
# ///
"""What `view` costs: uv run cost.py SECONDS LABEL -- [options of view]

E3D_PROGRAM names the program. The terminal is that of check/view.py, which reads every picture as Ghostty would. First the scene moves, then space stops it. Bytes are those that the kernel counts for the process; iostat is the whole machine.
"""
import ctypes, os, re, shutil, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT / "check"))
from film import street
from tool import CLEAN, E3D, TMP
from view import Terminal

libc = ctypes.CDLL("/usr/lib/libSystem.dylib")


def usage(pid):
    """Bytes written to the disk, logical bytes written, seconds of processor, resident MB."""
    box = (ctypes.c_uint64 * 64)()
    if libc.proc_pid_rusage(pid, 4, box):
        return None
    n = box[2:]  # after the uuid
    tick = (ctypes.c_uint32 * 2)()
    libc.mach_timebase_info(tick)
    return n[17], n[27], (n[0] + n[1]) * tick[0] / tick[1] / 1e9, n[6] / 1e6


class Eyes(Terminal):
    """Keeps when each picture came, its size, and whether it was whole, but not the pixels."""

    def answer(self, part):
        super().answer(part)
        self.pictures = [(t, size, b"", c) for t, size, _, c in self.pictures]
        self.got = self.got[-1 << 20 :]


def disk(seconds, listen=time.sleep):
    """MB/s of the whole machine meanwhile."""
    out = subprocess.Popen(["/usr/sbin/iostat", "-d", "-K", "-w", str(seconds), "-c", "2", "disk0"], stdout=subprocess.PIPE, text=True)
    listen(seconds + 0.3)
    return float(out.communicate(timeout=20)[0].split()[-1])


def part(name, t, seconds):
    before, count, start = usage(t.pid), len(t.pictures), time.time()
    busy = disk(seconds, t.listen)
    after, took = usage(t.pid), time.time() - start
    ps = subprocess.run(["/bin/ps", "-o", "%cpu=,rss=", "-p", str(t.pid)], capture_output=True, text=True).stdout.split()
    each = [(b - a) / took for a, b in zip(before, after)]
    print(f"{name:8} {(len(t.pictures) - count) / took:5.1f} pictures/s, written {each[0] / 1e6:7.2f} MB/s, logical {each[1] / 1e6:7.2f} MB/s, core {each[2] * 100:5.1f}%, {after[3]:4.0f} MB, ps {ps}, disk0 {busy:6.1f} MB/s, load {os.getloadavg()[0]:.0f}", flush=True)


def proof():
    """The counters count: 64 MB written by this process."""
    file, before = TMP / "proof", usage(os.getpid())
    with file.open("wb") as f:
        f.write(os.urandom(64 << 20))
        os.fsync(f.fileno())
    after = usage(os.getpid())
    file.unlink()
    print(f"proof    64 MB written count as {(after[0] - before[0]) / 2**20:.0f} on the disk and {(after[1] - before[1]) / 2**20:.0f} logical")


if __name__ == "__main__":
    seconds, label, more = int(sys.argv[1]), sys.argv[2], sys.argv[4:]
    files = TMP / f"cost-{label}"
    shutil.rmtree(files, ignore_errors=True)
    files.mkdir(parents=True)
    proof()
    print(f"before   disk0 {disk(seconds)} MB/s")
    size = (55, 194) if "1920x1080" in more else (30, 100)
    env = CLEAN | {"TMPDIR": str(files), "RAYON_NUM_THREADS": "1"} | {k: os.environ[k] for k in ("E3D_TRY",) if k in os.environ}
    t = Eyes(E3D, "view", street("cost"), "--threads", "1", *more, env=env, size=size)
    t.listen(4)
    print(f"size     {t.pictures[-1][1] if t.pictures else t.got[-300:]}")
    part("moving", t, seconds)
    t.key(" ")
    t.listen(1)
    part("stopped", t, seconds)
    t.key("q")
    print(f"ended {t.ended()}, left {[f.name for f in files.rglob('*')]}")
    print(f"after    disk0 {disk(seconds)} MB/s")
