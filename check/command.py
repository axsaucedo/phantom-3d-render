"""The program as a stranger gets it: packed for other systems, installed, asked for help, and writing files."""
import hashlib, os, shutil, subprocess, tarfile
from pathlib import Path

import light
from tool import CLEAN, ROOT, TMP, Made, ask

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
        want = {"e3d", "README.md", "LICENSE", "examples"} | models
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
    for name in ("e3d",):
        out = subprocess.run([folder / "bin" / name, "tree", ROOT / "examples/knot.glb"], capture_output=True, text=True, env=CLEAN)
        yield name, None if out.returncode == 0 and out.stdout.startswith('{"nodes":[{"path":"knot"') else f"exit {out.returncode}: {out.stdout[:100]}{out.stderr[:200]}"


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


def checks():
    (TMP / "command").mkdir(parents=True, exist_ok=True)
    yield "make install puts a program that works in a folder", "program", install()
    yield "the package of cargo holds only what is needed", "program", package()
    yield "a broken texture does not spoil the rest of a session", "program", broken_texture()
    yield "packed for macOS", "spec", pack(MAC)
    yield "packed for Linux, which is not run here", "spec", pack(LINUX)
