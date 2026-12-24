"""What the checks share: where the program and the models are, and how to start it.

A topic is a file in this folder with `checks()`, which yields (name, source, cases).
A case is (its name, None if it passes, else what is wrong in one line).
"""
import fcntl, json, os, pty, select, signal, struct, subprocess, termios, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
E3D = Path(os.environ.get("E3D_PROGRAM", ROOT / "target/release/e3d"))
ASSETS = Path(os.environ.get("ENGINE_ASSETS", ROOT / "tmp/assets"))
LIMITS = json.loads((ROOT / "check/limits.json").read_text())
TMP = ROOT / "tmp/check"

# What decides the look is set by each check, never taken from the terminal that runs it.
CLEAN = {k: v for k, v in os.environ.items() if k not in ("PH_PANE", "NO_COLOR", "TERM")} | {"TERM": "xterm-256color"}


def run(*args, env={}, timeout=300):
    """Runs e3d with pipes. The timeout is long because the machine is shared."""
    return subprocess.run([E3D, *args], capture_output=True, text=True, env=CLEAN | env, timeout=timeout, cwd=ROOT)


def check(files, timeout=300):
    """One start of `e3d check` for many files: the answers in order, and the finished process."""
    out = run("check", *files, timeout=timeout)
    return [json.loads(line) for line in out.stdout.splitlines()], out


def terminal(*args, env={}, size=(40, 100), timeout=60):
    """Runs e3d in a terminal of its own, stdout and stderr both. Gives what arrived and the exit code."""
    pid, fd = pty.fork()
    if pid == 0:
        fcntl.ioctl(1, termios.TIOCSWINSZ, struct.pack("HHHH", *size, 0, 0))
        os.chdir(ROOT)
        os.execve(E3D, [str(E3D), *map(str, args)], CLEAN | env)
    got, end = b"", time.time() + timeout
    while time.time() < end:
        if select.select([fd], [], [], 0.5)[0]:
            try:
                part = os.read(fd, 65536)
            except OSError:  # the other side has closed
                part = b""
            if not part:
                break
            got += part
    else:
        os.kill(pid, signal.SIGKILL)
    code = os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1])
    os.close(fd)
    return got.decode().replace("\r\n", "\n"), code
