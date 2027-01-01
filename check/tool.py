"""What the checks share: where the program and the models are, and how to start it.

A topic is a file in this folder with `checks()`, which yields (name, source, cases).
A case is (its name, None if it passes, else what is wrong in one line).
"""
import base64, fcntl, json, os, select, signal, struct, subprocess, termios, time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
E3D = Path(os.environ.get("E3D_PROGRAM", ROOT / "target/release/e3d"))
ASSETS = Path(os.environ.get("ENGINE_ASSETS", ROOT / "tmp/assets"))
LIMITS = json.loads((ROOT / "check/limits.json").read_text())
# make test-all gives each topic a folder of its own, since some that run at once write files of the same name.
TMP = Path(os.environ.get("CHECK_TMP") or ROOT / "tmp/check")
BLENDER = "/Applications/Blender.app/Contents/MacOS/Blender"

# What decides the look is set by each check, never taken from the terminal that runs it.
CLEAN = {k: v for k, v in os.environ.items() if k not in ("PH_PANE", "NO_COLOR", "TERM")} | {"TERM": "xterm-256color"}


def run(*args, env={}, timeout=300):
    """Runs e3d with pipes. The timeout is long because the machine is shared."""
    return subprocess.run([E3D, *args], capture_output=True, text=True, env=CLEAN | env, timeout=timeout)


def check(files, timeout=300):
    """One start of `e3d check` for many files: the answers in order, and the finished process."""
    out = run("check", *files, timeout=timeout)
    return [json.loads(line) for line in out.stdout.splitlines()], out


def terminal(*args, env={}, size=(40, 100), timeout=60, program=E3D):
    """Runs e3d in a terminal of its own, stdout and stderr both. Gives what arrived and the exit code."""
    # macOS throws away what nobody has read 0.6 s after the last one closes the terminal. This side keeps it open until all is read.
    fd, screen = os.openpty()
    fcntl.ioctl(screen, termios.TIOCSWINSZ, struct.pack("HHHH", *size, 0, 0))
    pid = os.fork()
    if pid == 0:
        os.close(fd)
        os.login_tty(screen)
        os.execve(program, [str(program), *map(str, args)], CLEAN | env)
    got, end, status = b"", time.time() + timeout, None
    while True:
        part = os.read(fd, 65536) if select.select([fd], [], [], 0.02)[0] else b""
        got += part
        if not part:
            if status is not None:
                break
            # Asked only when nothing is left to read, so one more look follows the end.
            gone, code = os.waitpid(pid, os.WNOHANG)
            status = code if gone else None
        if status is None and time.time() > end:
            os.kill(pid, signal.SIGKILL)
            end = float("inf")
    os.close(fd)
    os.close(screen)
    code = os.waitstatus_to_exitcode(status)
    return got.decode().replace("\r\n", "\n"), code


def usage(pid):
    """What the kernel counts for a process: bytes written to the disk, seconds of processor, bytes of memory."""
    import ctypes

    system, box, tick = ctypes.CDLL("/usr/lib/libSystem.dylib"), (ctypes.c_uint64 * 64)(), (ctypes.c_uint32 * 2)()
    assert system.proc_pid_rusage(pid, 4, box) == 0, f"no process {pid}"
    system.mach_timebase_info(tick)
    return box[19], (box[2] + box[3]) * tick[0] / tick[1] / 1e9, box[8]


class start:
    """`e3d run` that stays open: call it with a line to get the answer. `opened` is the answer to opening the scene."""

    def __init__(self, scene=None):
        self.program = subprocess.Popen([E3D, "run", *([scene] if scene else [])], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=CLEAN, cwd=ROOT)
        self.opened = self.read() if scene else None

    def read(self):
        if not select.select([self.program.stdout], [], [], 300)[0]:
            raise RuntimeError("e3d run gives no answer in 300 s")
        line = self.program.stdout.readline()
        if not line:
            raise RuntimeError(f"e3d run ended with {self.program.wait()}")
        return json.loads(line)

    def __call__(self, line):
        self.program.stdin.write(line + "\n")
        self.program.stdin.flush()
        return self.read()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.program.stdin.close()
        self.program.wait(60)


def ask(scene, lines, timeout=300):
    """One start of `e3d run` for many lines. Gives their answers, without the one to opening the scene unless that failed."""
    out = subprocess.run([E3D, "run", scene], input="\n".join(lines) + "\n", capture_output=True, text=True, env=CLEAN, timeout=timeout, cwd=ROOT)
    answers = [json.loads(line) for line in out.stdout.splitlines()]
    if out.returncode or not answers or answers[0] != {"ok": True}:
        raise RuntimeError(f"e3d run {Path(scene).name} exits with {out.returncode}: {answers[:1]} {out.stderr[:200]}")
    if len(answers) != len(lines) + 1:
        raise RuntimeError(f"{len(answers) - 1} answers to {len(lines)} lines")
    return answers[1:]


def blender(folder, jobs, *scripts):
    """One start of Blender for some scripts of this folder. blender_rays.py answers the jobs.

    A run with a planted fault asks the same again, so it may keep the answers.
    """
    folder.mkdir(parents=True, exist_ok=True)
    questions, answers = folder / "jobs.json", folder / "answers.npz"
    text = json.dumps(jobs)
    if not (os.environ.get("E3D_FAULT") and answers.exists() and questions.read_text() == text):
        answers.unlink(missing_ok=True)
        questions.write_text(text)
        with open(folder / "blender.log", "w") as log:
            python = [word for script in scripts for word in ("--python", ROOT / "check" / script)]
            subprocess.run([BLENDER, "--background", "--factory-startup", "--threads", "2", "--python-exit-code", "1", *python, "--", questions, answers], stdout=log, stderr=log, check=True, timeout=1800)
    return np.load(answers)


def arrays(folder):
    """What `raw` wrote: each array by name, and the paths as `nodes`."""
    found = {f.stem: np.load(f) for f in Path(folder).glob("*.npy")}
    return found | {"nodes": json.loads((Path(folder) / "nodes.json").read_text())}


def paths(file):
    """Path of each node of a glTF file that is in its scene, by the rules of COMMANDS.md: a list of (number in the file, path), in the order of `tree`."""
    raw = Path(file).read_bytes()
    gltf = json.loads(raw[20 : 20 + struct.unpack("<I", raw[12:16])[0]] if raw[:4] == b"glTF" else raw)
    nodes = gltf.get("nodes", [])
    if gltf.get("scenes"):
        roots = gltf["scenes"][gltf.get("scene", 0)].get("nodes", [])
    else:
        below = {c for n in nodes for c in n.get("children", [])}
        roots = [i for i in range(len(nodes)) if i not in below]
    out = [(None, Path(file).stem)]

    def walk(numbers, parent):
        taken = set()
        for i in numbers:
            name = nodes[i].get("name", "").replace("/", "_") or f"node{i}"
            free = name if name not in taken else next(f"{name}_{k}" for k in range(2, len(numbers) + 2) if f"{name}_{k}" not in taken)
            taken.add(free)
            out.append((i, f"{parent}/{free}"))
            walk(nodes[i].get("children", []), f"{parent}/{free}")

    walk(roots, out[0][1])
    return out


class Made:
    """A small glTF file written by a check. `mesh` gives the number of a mesh, `add` that of an accessor."""

    def __init__(self, nodes, **rest):
        self.data = bytearray()
        self.json = {"asset": {"version": "2.0"}, "nodes": nodes, "materials": [{"name": "One"}, {"name": "Two", "doubleSided": True}]} | rest

    def add(self, values, kind, component="<f4"):
        values = np.asarray(values, component)
        accessors = self.json.setdefault("accessors", [])
        accessors.append({"bufferView": self.view(values.tobytes()), "componentType": {"<f4": 5126, "<u4": 5125, "<u2": 5123, "<i2": 5122, "u1": 5121, "i1": 5120}[component], "count": len(values), "type": kind})
        if kind == "VEC3":
            accessors[-1] |= {"min": values.min(0).tolist(), "max": values.max(0).tolist()}
        return len(accessors) - 1

    def view(self, data):
        """The number of a new buffer view that holds these bytes."""
        self.data += bytes(-len(self.data) % 4)
        views = self.json.setdefault("bufferViews", [])
        views.append({"buffer": 0, "byteOffset": len(self.data), "byteLength": len(data)})
        self.data += data
        return len(views) - 1

    def mesh(self, points, triangles, material=0, **attributes):
        at = {"POSITION": self.add(points, "VEC3")} | attributes
        self.json.setdefault("meshes", []).append({"primitives": [{"attributes": at, "indices": self.add(np.ravel(triangles), "SCALAR", "<u4"), "material": material}]})
        return len(self.json["meshes"]) - 1

    def save(self, name, folder=TMP / "made"):
        if self.data:
            self.json["buffers"] = [{"byteLength": len(self.data), "uri": "data:application/octet-stream;base64," + base64.b64encode(self.data).decode()}]
        file = folder / f"{name}.gltf"
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(json.dumps(self.json))
        return file
