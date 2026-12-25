"""The program as a stranger gets it: packed for other systems, installed, asked for help, and writing files."""
import hashlib, os, shutil, subprocess, tarfile
from pathlib import Path

from tool import CLEAN, ROOT, TMP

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


def checks():
    TMP.mkdir(parents=True, exist_ok=True)
    yield "make install puts a program that works in a folder", "program", install()
    yield "the package of cargo holds only what is needed", "program", package()
    yield "packed for macOS", "spec", pack(MAC)
    yield "packed for Linux, which is not run here", "spec", pack(LINUX)
