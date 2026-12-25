"""The program as a stranger gets it: packed for other systems, installed, asked for help, and writing files."""
import hashlib, os, resource, shutil, signal, subprocess, tarfile, time
from pathlib import Path

from PIL import Image

import light
from tool import CLEAN, E3D, ROOT, TMP, Made, ask, terminal

KNOT = ROOT / "examples/knot.glb"
LINUX, MAC = "x86_64-unknown-linux-musl", "aarch64-apple-darwin"
# Nothing is fetched.
OFFLINE = os.environ | {"CARGO_NET_OFFLINE": "true"}
# The first bytes by the ELF specification (64 bit, machine 62) and by Mach-O's loader.h (64 bit, CPU_TYPE_ARM64).
HEADS = {LINUX: lambda b: b[:5] == b"\x7fELF\x02" and b[18:20] == b"\x3e\x00", MAC: lambda b: b[:8] == bytes.fromhex("cffaedfe0c000001")}


def pack(target):
    out = make("dist", f"TARGET={target}")
    if out.returncode or out.stderr:
        return (yield "make dist", f"exit {out.returncode}: {out.stderr[-300:]}")
    file = ROOT / out.stdout.strip()
    sha, name = Path(f"{file}.sha256").read_text().split()
    yield "its sha256", None if (sha, name) == (hashlib.sha256(file.read_bytes()).hexdigest(), file.name) else f"{sha} {name}"
    with tarfile.open(file) as tar:
        top = file.name.removesuffix(".tar.gz")
        names = {n.removeprefix(top + "/") for n in tar.getnames() if n != top}
        models = {f"examples/{p.name}" for kind in ("*.glb", "*.scene") for p in (ROOT / "examples").glob(kind)}
        want = {"e3d", "gltfpane", "README.md", "LICENSE", "examples"} | models
        yield "what is in it", None if names == want else f"{names ^ want}"
        owners = {m.uname for m in tar.getmembers()} - {""}
        yield "it does not name who packed it", f"{owners}" if owners else None
        program = tar.extractfile(f"{top}/e3d").read()
    yield "a program for that system", None if HEADS[target](program) else f"it starts with {program[:20]}"
    yield "it does not name the folder of who built it", None if str(Path.home()).encode() not in program else "it does"


def make(*args):
    return subprocess.run(["make", "-s", "-C", ROOT, *args], capture_output=True, text=True, env=OFFLINE, timeout=1800)


def install():
    """Into a folder of its own, and there the program draws an example."""
    folder = TMP / "command/installed"
    shutil.rmtree(folder, ignore_errors=True)
    out = make("install", f"ROOT={folder}")
    yield "make install", None if out.returncode == 0 else f"exit {out.returncode}: {out.stderr[-300:]}"
    for name in ("e3d", "gltfpane"):
        out = subprocess.run([folder / "bin" / name, "tree", KNOT], capture_output=True, text=True, env=CLEAN)
        yield f"{name} shows an example", None if out.returncode == 0 and out.stdout.startswith('{"nodes":[{"path":"knot"') else f"exit {out.returncode}: {out.stdout[:100]}{out.stderr[:200]}"


def names():
    """Each text of the program about itself has the name it was started with, and never the other."""
    folder = TMP / "command/names"
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    (folder / "needs.gltf").write_text('{"asset":{"version":"2.0"},"extensionsUsed":["KHR_draco_mesh_compression"],"extensionsRequired":["KHR_draco_mesh_compression"]}')
    picture = folder / "a.png"
    Image.new("RGB", (4, 4)).save(picture)
    for name, other in (("e3d", "gltfpane"), ("gltfpane", "e3d")):
        program = folder / name
        program.symlink_to(E3D)
        for words in (["nonsense"], ["check"], ["tree", folder / "needs.gltf"], ["tree", KNOT], ["at", KNOT, "1", "1"], ["check", KNOT], ["compare", picture, picture], ["help"]):
            text, _ = terminal(*words, program=program)
            text = text.replace(str(folder), "").replace(str(ROOT), "")
            yield f"{name} {words[0]} in a terminal", None if name in text and other not in text else text[:200]
            if words[0] in ("nonsense", "check") and len(words) == 1 or "needs" in str(words[-1]):
                out = subprocess.run([program, *words], capture_output=True, text=True, env=CLEAN)
                yield f"{name} {words[0]} in a pipe", None if out.stderr.startswith(f"{name}: ") and other not in out.stderr else out.stderr


def package():
    """What cargo would send to a registry holds the product and nothing of its making, and builds by itself."""
    cargo = lambda *args: subprocess.run(["cargo", "package", "-q", "--offline", "--allow-dirty", "-j", "2", "--manifest-path", ROOT / "Cargo.toml", *args], capture_output=True, text=True, timeout=1800)
    names = {n for n in cargo("--list").stdout.splitlines() if not n.startswith("src/")}
    models = {f"examples/{p.name}" for kind in ("*.glb", "*.scene") for p in (ROOT / "examples").glob(kind)}
    # Cargo adds the first four itself.
    want = {"Cargo.toml", "Cargo.toml.orig", "Cargo.lock", ".cargo_vcs_info.json", "README.md", "COMMANDS.md", "LICENSE"} | models
    yield "what is in it", None if names == want else f"{names ^ want}"
    out = cargo()
    yield "it builds", None if out.returncode == 0 else f"exit {out.returncode}: {out.stderr[-300:]}"


def broken_texture():
    """The data of two pictures ends in the middle. In one session each line answers as a program that starts for it alone."""
    use = lambda i: {"pbrMetallicRoughness": {"baseColorTexture": {"index": i}}}
    made = Made([{"mesh": 0}, {"mesh": 1, "translation": [4.5, 0, 0]}, {"mesh": 2, "translation": [9, 0, 0]}], materials=[use(0), use(1), {}], textures=[{"source": 0}, {"source": 1}])
    made.json["images"] = [{"bufferView": made.view(light.png(light.COLORS)[:n]), "mimeType": "image/png"} for n in (120, 121)]
    for material in range(3):
        made.mesh([[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0]], [[0, 1, 2], [0, 2, 3]], material, TEXCOORD_0=made.add([[0, 0], [1, 0], [1, 1], [0, 1]], "VEC2"))
    file, folder = made.save("command-broken"), TMP / "command"
    see = lambda x, z=4: f"size=60x40 eye={x},0,{z} look={x},0,0"
    picture = folder / "session.png"
    # The line, and the number of the picture that spoils it.
    lines = [(f'draw "{picture}" {see(9)}', None), (f'draw "{folder / "none.png"}" {see(0)}', 0), (f'draw "{picture}" {see(9)}', None), (f"at 30 20 {see(9)}", None), (f'raw "{folder / "raw"}" show=base {see(4.5)}', 1),
             (f'raw "{folder / "raw"}" show=base {see(9)}', None), (f'draw "{folder / "none.png"}" {see(1, 9)}', 0), (f'raw "{folder / "raw"}" show=depth {see(0)}', None), (f'draw "{picture}" {see(9)}', None)]
    (folder / "none.png").unlink(missing_ok=True)
    session = ask(file, [line for line, _ in lines])
    for i, ((line, wants), got) in enumerate(zip(lines, session)):
        alone = ask(file, [line])[0]
        good = got == alone and (got.get("error", "").startswith(f"image {wants} ") if wants is not None else "error" not in got)
        yield f"{i + 1}. {line.split()[0]}", None if good else f"{got}, and alone {alone}"
    after = picture.read_bytes()
    ask(file, [lines[0][0]])
    yield "the same picture as alone", None if picture.read_bytes() == after else "another one"
    yield "no picture where it failed", None if not (folder / "none.png").exists() else "there is one"


def limited(size, keep):
    """No file may be longer than so many bytes. With `keep` a longer one is an error, as on a full disk, and without the kernel ends the program."""
    def limit():
        signal.signal(signal.SIGXFSZ, signal.SIG_IGN if keep else signal.SIG_DFL)
        resource.setrlimit(resource.RLIMIT_FSIZE, (size, size))
    return limit


# What writes a file: its words with OUT for the file, and what goes to its stdin.
WRITERS = {
    "draw": (["draw", KNOT, "-o", "OUT", "--size", "64x40"], ""),
    "film": (["film", KNOT, "-o", "OUT", "--size", "64x40", "--seconds", "0.2"], ""),
    "raw": (["raw", KNOT, "-o", "DIR", "--show", "depth", "--size", "64x40"], ""),
    "save": (["run", KNOT], 'save "OUT"\n'),
    "compare": (["compare", "A", "B", "-o", "OUT"], ""),
}


def writer(name, folder):
    """The words and the stdin of a command that writes folder/OUT, and that file, which is there already."""
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    out = folder / ("depth.npy" if name == "raw" else "out")
    out.write_text("before")
    names = {"OUT": out, "DIR": folder, "A": folder / "a.png", "B": folder / "b.png"}
    if name == "compare":
        for file, colour in (("A", 9), ("B", 200)):
            Image.new("RGB", (64, 40), (colour, 0, 0)).save(names[file])
    words, stdin = WRITERS[name]
    return [E3D, *(names.get(w, w) for w in words)], stdin.replace("OUT", str(out)), out


def listing(folder):
    return {p.name for p in folder.iterdir()}


def settled(folder, want):
    """What is in the folder once it is what it should be, or after 10 s."""
    end = time.time() + 10
    while listing(folder) != want and time.time() < end:
        time.sleep(0.02)
    return listing(folder)


def whole():
    for name in WRITERS:
        for keep in (True, False):
            words, stdin, out = writer(name, TMP / "command/whole")
            before = listing(out.parent)
            got = subprocess.run(words, input=stdin, capture_output=True, text=True, env=CLEAN, timeout=300, preexec_fn=limited(8, keep), restore_signals=False)
            # ffmpeg writes the film, so e3d lives on and says why it has none.
            told = got.returncode == -signal.SIGXFSZ if not keep and name != "film" else "cannot write" in (got.stdout if name == "save" else got.stderr)
            left = settled(out.parent, before)
            why = None if told else f"exit {got.returncode}: {got.stdout}{got.stderr[:200]}"
            why = why or (None if out.exists() and out.read_text(errors="replace") == "before" else "the file that was there is gone")
            yield f"{name}, {'no room' if keep else 'ended by the kernel'}", why or (None if left == before else f"left behind: {left - before}")


def film_ended():
    """A real film, ended in its middle. The one that was there stays, and nothing lies beside it."""
    folder = TMP / "command/ended"
    for name in ("TERM", "INT", "HUP", "KILL"):
        words, _, out = writer("film", folder)
        program = subprocess.Popen([*words[:-1], "60"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=CLEAN)
        end = time.time() + 60
        # ffmpeg has started once there is something in the file.
        while not any(p.stat().st_size for p in folder.glob(".e3d-*")) and time.time() < end and program.poll() is None:
            time.sleep(0.02)
        during = listing(folder) - {"out"}, out.read_bytes()[:10]
        program.send_signal(getattr(signal, "SIG" + name))
        code = program.wait(60)
        left = settled(folder, {"out"})
        good = len(during[0]) == 1 and during[1] == b"before" == out.read_bytes() and code == -getattr(signal, "SIG" + name) and left == {"out"}
        yield name, None if good else f"exit {code}, during it {during}, left {left}"


def places():
    """What cannot be replaced by another file is written as it is."""
    folder = TMP / "command/places"
    words, _, out = writer("draw", folder)
    to = lambda place, **more: subprocess.run([place if w == out else w for w in words], capture_output=True, env=CLEAN, timeout=60, **more)
    png = b"\x89PNG"
    out.chmod(0o640)
    yield "a file keeps its mode", None if to(out).returncode == 0 and out.stat().st_mode & 0o777 == 0o640 and out.read_bytes()[:4] == png else oct(out.stat().st_mode)
    out.write_text("before")
    out.chmod(0o440)
    got = to(out)
    yield "a file that is read-only stays", None if got.returncode == 1 and out.read_text() == "before" else f"exit {got.returncode}"
    out.chmod(0o640)
    for name, target in {"a link to a file": "out", "a link to a file that is not there yet": "new"}.items():
        link = folder / f"link to {target}"
        link.symlink_to(target)
        got = to(link)
        yield name, None if got.returncode == 0 and link.is_symlink() and (folder / target).read_bytes()[:4] == png else f"exit {got.returncode}: {got.stderr}"
    got = to("/dev/stdout")
    yield "/dev/stdout, a pipe", None if got.returncode == 0 and got.stdout[:4] == png and got.stdout.endswith(b'{"ok":true}\n') else f"exit {got.returncode}: {got.stdout[:20]}"
    with open(folder / "shell", "wb") as file:
        got = subprocess.run([*words[:4], "/dev/stdout", *words[5:]], stdout=file, stderr=subprocess.PIPE, env=CLEAN)
    yield "/dev/stdout, a file", None if got.returncode == 0 and b"PNG" in (folder / "shell").read_bytes()[:8] else f"exit {got.returncode}: {got.stderr}"
    got = to("/dev/null")
    yield "/dev/null", None if got.returncode == 0 and Path("/dev/null").is_char_device() else f"exit {got.returncode}: {got.stderr}"
    os.mkfifo(folder / "pipe")
    reader = subprocess.Popen(["/bin/cat", folder / "pipe"], stdout=subprocess.PIPE)
    got = to(folder / "pipe")
    yield "a named pipe", None if got.returncode == 0 and reader.communicate(timeout=60)[0][:4] == png else f"exit {got.returncode}: {got.stderr}"
    want = {"out", "new", "link to out", "link to new", "shell", "pipe"}
    yield "nothing beside them", None if settled(folder, want) == want else f"{listing(folder)}"


def checks():
    (TMP / "command").mkdir(parents=True, exist_ok=True)
    yield "make install puts a program that works in a folder", "program", install()
    yield "e3d and gltfpane, each by its own name", "own", names()
    yield "the package of cargo holds only what is needed", "program", package()
    yield "a broken texture does not spoil the rest of a session", "program", broken_texture()
    yield "a file is whole or as it was, and nothing is beside it", "own", whole()
    yield "a film that is ended leaves the one before", "own", film_ended()
    yield "links, pipes and devices as places to write", "own", places()
    yield "packed for macOS", "spec", pack(MAC)
    yield "packed for Linux, which is not run here", "spec", pack(LINUX)
