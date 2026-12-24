"""What the checks share: where the program and the models are, and how to start it.

A topic is a file in this folder with `checks()`, which yields (name, source, cases).
A case is (its name, None if it passes, else what is wrong in one line).
"""
import base64, fcntl, json, os, pty, select, signal, struct, subprocess, termios, time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
E3D = Path(os.environ.get("E3D_PROGRAM", ROOT / "target/release/e3d"))
ASSETS = Path(os.environ.get("ENGINE_ASSETS", ROOT / "tmp/assets"))
LIMITS = json.loads((ROOT / "check/limits.json").read_text())
TMP = ROOT / "tmp/check"

# What decides the look is set by each check, never taken from the terminal that runs it.
CLEAN = {k: v for k, v in os.environ.items() if k not in ("PH_PANE", "NO_COLOR", "TERM")} | {"TERM": "xterm-256color"}


def run(*args, env={}, timeout=300):
    """Runs e3d with pipes. The timeout is long because the machine is shared."""
    return subprocess.run([E3D, *args], capture_output=True, text=True, env=CLEAN | env, timeout=timeout)


def check(files, timeout=300):
    """One start of `e3d check` for many files: the answers in order, and the finished process."""
    out = run("check", *files, timeout=timeout)
    return [json.loads(line) for line in out.stdout.splitlines()], out


def terminal(*args, env={}, size=(40, 100), timeout=60):
    """Runs e3d in a terminal of its own, stdout and stderr both. Gives what arrived and the exit code."""
    pid, fd = pty.fork()
    if pid == 0:
        fcntl.ioctl(1, termios.TIOCSWINSZ, struct.pack("HHHH", *size, 0, 0))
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


def ask(scene, lines, timeout=300):
    """One start of `e3d run` for many lines. Gives their answers, without the one to opening the scene unless that failed."""
    out = subprocess.run([E3D, "run", scene], input="\n".join(lines) + "\n", capture_output=True, text=True, env=CLEAN, timeout=timeout, cwd=ROOT)
    answers = [json.loads(line) for line in out.stdout.splitlines()]
    if out.returncode or not answers or answers[0] != {"ok": True}:
        raise RuntimeError(f"e3d run {Path(scene).name} exits with {out.returncode}: {answers[:1]} {out.stderr[:200]}")
    if len(answers) != len(lines) + 1:
        raise RuntimeError(f"{len(answers) - 1} answers to {len(lines)} lines")
    return answers[1:]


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
        self.data += bytes(-len(self.data) % 4)
        views, accessors = self.json.setdefault("bufferViews", []), self.json.setdefault("accessors", [])
        views.append({"buffer": 0, "byteOffset": len(self.data), "byteLength": values.nbytes})
        accessors.append({"bufferView": len(views) - 1, "componentType": {"<f4": 5126, "<u4": 5125, "<u2": 5123, "<i2": 5122, "u1": 5121, "i1": 5120}[component], "count": len(values), "type": kind})
        if kind == "VEC3":
            accessors[-1] |= {"min": values.min(0).tolist(), "max": values.max(0).tolist()}
        self.data += values.tobytes()
        return len(accessors) - 1

    def mesh(self, points, triangles, material=0, **attributes):
        at = {"POSITION": self.add(points, "VEC3")} | attributes
        self.json.setdefault("meshes", []).append({"primitives": [{"attributes": at, "indices": self.add(np.ravel(triangles), "SCALAR", "<u4"), "material": material}]})
        return len(self.json["meshes"]) - 1

    def save(self, name):
        if self.data:
            self.json["buffers"] = [{"byteLength": len(self.data), "uri": "data:application/octet-stream;base64," + base64.b64encode(self.data).decode()}]
        file = TMP / "made" / f"{name}.gltf"
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(json.dumps(self.json))
        return file
