"""The program as a stranger gets it: packed for other systems, installed, asked for help, and writing files."""
import hashlib, os, re, resource, shutil, signal, struct, subprocess, tarfile, time, tomllib, zlib
from pathlib import Path

from PIL import Image

import light, look
from tool import CLEAN, E3D, ROOT, TMP, Made, ask, run, terminal

KNOT = ROOT / "examples/knot.glb"
LINUX, MAC = "x86_64-unknown-linux-musl", "aarch64-apple-darwin"
# Nothing is fetched.
# Without the settings of the make that runs these checks: its pipe for shared jobs is closed here, and rustc complains about that.
OFFLINE = {k: v for k, v in os.environ.items() if k not in ("MAKEFLAGS", "MFLAGS", "CARGO_MAKEFLAGS")} | {"CARGO_NET_OFFLINE": "true"}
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
        want = {"e3d", "README.md", "LICENSE", "NOTICE", "THIRD-PARTY.txt", "examples"} | models
        yield "what is in it", None if names == want else f"{names ^ want}"
        owners = {m.uname for m in tar.getmembers()} - {""}
        yield "it does not name who packed it", f"{owners}" if owners else None
        program, notices = tar.extractfile(f"{top}/e3d").read(), tar.extractfile(f"{top}/THIRD-PARTY.txt").read().decode()
    direct = tomllib.loads((ROOT / "Cargo.toml").read_text())["dependencies"]
    missing = [name for name in [*direct, "The Rust Standard Library"] if name not in notices]
    yield "the notices of the crates in it", None if not missing and str(Path.home()) not in notices else f"missing: {missing}, or a folder of who built it"
    parts = [part.split("\n" + "-" * 80 + "\n") for part in notices.split("\n" + "=" * 80 + "\n")]
    wrong = [crates for crates, *text in parts if text and re.search(r"^\S+ \S+ \(MIT\)$", crates, re.M) and "Permission is hereby granted, free of charge" not in text[0]]
    yield "a crate under MIT alone has the text of MIT", f"{wrong}" if wrong else None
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
    out = subprocess.run([folder / "bin/e3d", "tree", KNOT], capture_output=True, text=True, env=CLEAN)
    yield "e3d shows an example", None if out.returncode == 0 and out.stdout.startswith('{"nodes":[{"path":"knot"') else f"exit {out.returncode}: {out.stdout[:100]}{out.stderr[:200]}"


def names():
    """Each text of the program about itself has its name."""
    folder = TMP / "command/names"
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    (folder / "needs.gltf").write_text('{"asset":{"version":"2.0"},"extensionsUsed":["KHR_draco_mesh_compression"],"extensionsRequired":["KHR_draco_mesh_compression"]}')
    picture = folder / "a.png"
    Image.new("RGB", (4, 4)).save(picture)
    for words in (["nonsense"], ["check"], ["tree", folder / "needs.gltf"], ["tree", KNOT], ["at", KNOT, "1", "1"], ["check", KNOT], ["compare", picture, picture], ["help"]):
        text, _ = terminal(*words)
        text = text.replace(str(folder), "").replace(str(ROOT), "")
        yield f"e3d {words[0]} in a terminal", None if "e3d" in text else text[:200]
        if words[0] in ("nonsense", "check") and len(words) == 1 or "needs" in str(words[-1]):
            out = subprocess.run([E3D, *words], capture_output=True, text=True, env=CLEAN)
            yield f"e3d {words[0]} in a pipe", None if out.stderr.startswith("e3d: ") else out.stderr


def helped():
    """What the help says, in a pipe, in a terminal, and by each way to ask for it."""
    version = tomllib.loads((ROOT / "Cargo.toml").read_text())["package"]["version"]
    for word in ("version", "--version", "-V"):
        out = run(word)
        yield word, None if (out.returncode, out.stdout, out.stderr) == (0, f"e3d {version}\n", "") else f"exit {out.returncode}: {out.stdout}{out.stderr}"
    whole, bare = run("help"), run()
    same = [run(word).stdout == whole.stdout for word in ("--help", "-h")]
    yield "help, --help and -h", None if whole.returncode == 0 and not whole.stderr and all(same) else f"exit {whole.returncode}, the same: {same}"
    yield "alone it prints the list and fails", None if (bare.returncode, bare.stdout) == (1, whole.stdout) else f"exit {bare.returncode}"
    page = (ROOT / "COMMANDS.md").read_text()
    commands = re.findall(r"^e3d (\w+)(?: (.*?))?(?:  |$)", page.split("```")[1], re.M)
    yield "the commands of COMMANDS.md", None if len(commands) == 9 and all(name in whole.stdout and takes in whole.stdout for name, takes in commands) else f"{commands}"
    options = set(re.findall(r"(--[a-z]+) ?[A-Z`]", page)) - {"--help", "--version"}
    yield "the options of COMMANDS.md", None if len(options) > 15 and all(o in whole.stdout for o in options) else f"{[o for o in options if o not in whole.stdout]}"
    for name, takes in commands:
        out = run("help", name)
        others = [run(name, "--help"), run(name, "-h"), run("--help", name), run(name, "x", "--size", "3x3", "--help")]
        good = out.returncode == 0 and not out.stderr and f"e3d {name} {takes}".strip() in out.stdout and "For example" in out.stdout and all((o.returncode, o.stdout) == (0, out.stdout) for o in others)
        yield f"{name}", None if good else f"exit {out.returncode}: {out.stdout[:200]}{out.stderr}"
        for in_ph in (False, True):
            for size in ((40, 100), (40, 60)):
                text, code = terminal("help", name, env={"PH_PANE": "1"} if in_ph else {}, size=size)
                # An example has to be copied in one piece.
                long = max(len(l) for l in look.COLOUR.sub("", text).split("For example")[0].split("\n"))
                why = look.drawn(text, in_ph) or (None if long <= size[1] else f"a row of {long} cells")
                yield f"{name} in {'ph' if in_ph else 'a terminal'} with {size[1]} columns", why if code == 0 else f"exit {code}"
    out = run("help", "dance")
    yield "help of nothing", None if out.returncode == 1 and not out.stdout and "there is no command dance" in out.stderr else f"exit {out.returncode}: {out.stdout}{out.stderr}"


def examples():
    """Each example of the help, typed into a shell in a folder that has nothing but examples/, as a fresh clone."""
    folder = TMP / "command/clone"
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    (folder / "examples").symlink_to(ROOT / "examples")
    (folder / "e3d").symlink_to(E3D)
    env = CLEAN | {"PATH": f"{folder}:{CLEAN['PATH']}", "RAYON_NUM_THREADS": "2"}
    wrote = {"draw": "deep.png", "raw": "knot-numbers/depth.npy", "run": "knot.png", "film": "deep.mp4", "compare": "difference.png"}
    for name in ("check", "draw", "raw", "at", "tree", "run", "film", "view", "compare"):
        lines = run("help", name).stdout.split("For example\n")[1]
        out = subprocess.run(["/bin/sh", "-e", "-c", lines], capture_output=True, text=True, env=env, cwd=folder, timeout=600)
        if name == "view":  # topic view shows scenes; here there is only a pipe
            good = "needs a terminal" in out.stderr
        else:
            good = out.returncode == 0 and out.stdout and not out.stderr and '"error"' not in out.stdout and (name not in wrote or (folder / wrote[name]).stat().st_size > 100)
        yield name, None if good else f"exit {out.returncode}: {out.stdout[:200]}{out.stderr[:200]}"


def defaults():
    """An option given with the default that the help names changes nothing."""
    text, folder = run("help", "film").stdout, TMP / "command"
    named = {name: value for name, value in re.findall(r"--(\w+) .*\(default ([\dx]+)\)", text) if name not in ("fov", "time")}
    yield "there are five", None if set(named) == {"size", "exposure", "smooth", "fps", "seconds"} else f"{named}"
    for name, value in named.items():
        command, ending = ("film", "mp4") if name in ("fps", "seconds") else ("draw", "png")
        files = [folder / f"default{i}.{ending}" for i in (0, 1)]
        size = ["--size", "64x40"] if ending == "mp4" else []
        for file, more in zip(files, ([], [f"--{name}", value])):
            assert run(command, KNOT, "-o", file, *size, *more).returncode == 0
        yield f"--{name} {value}", None if files[0].read_bytes() == files[1].read_bytes() else "another file"


def errors():
    """Each says what is wrong, in the words it always had, and what to do."""
    folder = TMP / "command/errors"
    if folder.exists():
        (folder / "closed.png").chmod(0o600)
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    for name, text in {"parts.scene": "add a node\nadd a/b node\nadd eye camera\nadd c node\nadd d node\nadd e node\n", "words.obj": "v 1 2 3\n", "lost.scene": "add m model file=none.glb\n", "far.scene": "add a node\nadd b/c node\n", "empty.gltf": "", "closed.png": "",
                       "draco.gltf": '{"asset":{"version":"2.0"},"extensionsUsed":["KHR_draco_mesh_compression"],"extensionsRequired":["KHR_draco_mesh_compression"]}'}.items():
        (folder / name).write_text(text)
    (folder / "closed.png").chmod(0o400)
    for name, side in (("small.png", 4), ("large.png", 5)):
        Image.new("RGB", (side, 4)).save(folder / name)
    # Its head claims more than any memory holds, in rows that are short enough for the decoder.
    chunk = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    (folder / "huge.png").write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 60_000_000, 2**31 - 1, 8, 0, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(b"")) + chunk(b"IEND", b""))
    shutil.copy(KNOT, folder / "picture.scene")
    out, parts = ["-o", "x.png"], "parts.scene"
    for words, wrong, todo in [
        (["dance"], "there is no command dance", "e3d help lists them"),
        (["draw", KNOT], "draw takes SCENE -o OUT.png", "e3d help draw says more"),
        (["at", KNOT, "1"], "at takes SCENE X Y", "e3d help at says more"),
        (["at", KNOT, "1", "4000"], "pixel 1,4000 is outside the picture, which has 640x400", "count from 0"),
        (["compare", "small.png"], "compare takes A.png B.png [-o DIFF.png]", "e3d help compare says more"),
        (["draw", KNOT, *out, "--dance", "1"], "draw has no option dance", "e3d help draw lists them"),
        (["draw", KNOT, *out, "--dance"], "draw has no option dance", "e3d help draw lists them"),
        (["tree", KNOT, "--size", "3x3"], "tree has no option --size", "e3d help tree lists them"),
        (["run", "--dance"], "run has no option --dance", "e3d help run lists them"),
        (["check", "--dance"], "check has no option --dance", "e3d help check lists them"),
        (["draw", KNOT, "-o"], "-o needs a value", "-o OUT.png"),
        (["draw", KNOT, *out, "--size"], "--size needs a value", "--size WxH"),
        (["raw", KNOT, "-o", "d"], "raw needs show", "--show depth,node"),
        (["draw", "none.glb", *out], "There is no file none.glb", "check the name"),
        (["draw", "none", *out], "cannot read none", "check the name"),
        (["draw", ".", *out], "cannot read .", "give a .gltf, .glb or scene file"),
        (["draw", "empty.gltf", *out], "empty.gltf is broken: INVALID_JSON", "e3d check FILE lists"),
        (["draw", "draco.gltf", *out], "requires KHR_draco_mesh_compression, which e3d does not support", "without that"),
        (["draw", "words.obj", *out], "words.obj line 1: a scene file has only add, script and play, not 'v'", "end in .gltf or .glb"),
        (["draw", "picture.scene", *out], "cannot read picture.scene", "ends in .gltf or .glb"),
        (["draw", "lost.scene", *out], "lost.scene line 1: ", "seen from its own folder"),
        (["draw", "far.scene", *out], "far.scene line 2: no node b", "there are a"),
        (["draw", parts, *out, "--camera", "me"], "no node me", "the cameras are eye"),
        (["film", parts, "-o", "x.mp4", "--camera", "a/b"], "a/b is no camera", "the cameras are eye"),
        (["at", KNOT, "1", "1", "--camera", "me"], "no node me", "there are knot, "),
        (["draw", KNOT, *out, "--play", "dance"], "no animation 'dance'", "there are 0 'turn'"),
        (["draw", KNOT, "-o", "none/x.png"], "cannot write none/x.png", "make its folder first"),
        (["draw", KNOT, "-o", "."], "cannot write .", "give the name of a file"),
        (["draw", KNOT, "-o", "closed.png"], "cannot write closed.png", "choose a place that you may write to"),
        (["raw", KNOT, "-o", "small.png", "--show", "depth"], "cannot make small.png", "the name of a folder"),
        (["view", KNOT], "view needs a terminal", "e3d draw writes a picture instead"),
        (["compare", "small.png", "large.png"], "the pictures have different sizes: 4x4 and 5x4", "the same --size"),
        (["compare", "small.png", parts], "is no PNG that can be read", "compare takes PNG files"),
        (["compare", "small.png", "huge.png"], "huge.png is no PNG that can be read", "compare takes PNG files"),
    ]:
        got = subprocess.run([E3D, *words], capture_output=True, text=True, env=CLEAN, cwd=folder, timeout=60)
        first, _, second = got.stderr.partition(wrong)
        good = got.returncode == 1 and not got.stdout and got.stderr.startswith("e3d: ") and got.stderr.count("\n") == 1 and todo in second
        yield " ".join(Path(w).name or "." for w in words), None if good else f"exit {got.returncode}: {got.stdout}{got.stderr}"
    got = subprocess.run(["e3d", "film", KNOT, "-o", "x.mp4", "--size", "4x4"], executable=E3D, capture_output=True, text=True, env=CLEAN | {"PATH": str(folder)}, cwd=folder)
    yield "film without ffmpeg", None if got.returncode == 1 and "a film needs ffmpeg" in got.stderr and "install" in got.stderr and not (folder / "x.mp4").exists() else got.stderr
    lines = [("draw x.png camera=me", "no node me"), ("remove me", "no node me"), ("draw x.png dance=1", "draw has no option dance"), ("draw none/x.png size=4x4", "cannot write none/x.png: No such file or directory (os error 2)")]
    for (line, wants), answer in zip(lines, ask(KNOT, [l for l, _ in lines])):
        yield f"in run: {line}", None if answer == {"error": wants} else f"{answer}"


def package():
    """What cargo would send to a registry holds the product and nothing of its making, and builds by itself."""
    cargo = lambda *args: subprocess.run(["cargo", "package", "-q", "--offline", "--allow-dirty", "-j", "2", "--manifest-path", ROOT / "Cargo.toml", *args], capture_output=True, text=True, timeout=1800)
    names = {n for n in cargo("--list").stdout.splitlines() if not n.startswith("src/")}
    models = {f"examples/{p.name}" for kind in ("*.glb", "*.scene") for p in (ROOT / "examples").glob(kind)}
    # Cargo adds the first four itself.
    want = {"Cargo.toml", "Cargo.toml.orig", "Cargo.lock", ".cargo_vcs_info.json", "README.md", "COMMANDS.md", "LICENSE", "NOTICE"} | models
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


def film_said():
    """What ffmpeg prints is no name of a file to remove. This ffmpeg prints one, and more than a pipe holds, and takes the pictures."""
    folder = TMP / "command/said"
    words, _, out = writer("film", folder)
    theirs = folder / "theirs"
    theirs.write_text("theirs")
    (folder / "bin").mkdir()
    false = folder / "bin/ffmpeg"
    want = {"out", "theirs", "bin"}
    for name, prints in {"one line": f"echo '{theirs}'", "more than a pipe holds": f"/usr/bin/yes '{theirs}' | /usr/bin/head -n 20000"}.items():
        for ends in ("the film is done", "e3d is killed"):
            false.write_text(f"#!/bin/sh\n{prints}\nexec /bin/cat > /dev/null\n")
            false.chmod(0o755)
            theirs.write_text("theirs")
            program = subprocess.Popen([*words[:-1], "0.1" if ends == "the film is done" else "600"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=CLEAN | {"PATH": f"{false.parent}:/usr/bin:/bin"})
            try:
                if ends == "e3d is killed":
                    while not listing(folder) - want and program.poll() is None:
                        time.sleep(0.02)
                    time.sleep(1)  # by now it has printed
                    program.kill()
                _, err = program.communicate(timeout=60)
            except subprocess.TimeoutExpired:
                program.kill()
                yield f"{name}, {ends}", "it hangs"
                continue
            # The watcher ends after the program, so what it removes may go a moment later.
            time.sleep(1)
            left = settled(folder, want)
            yield f"{name}, {ends}", None if left == want and (program.returncode == 0) == (ends == "the film is done") else f"exit {program.returncode}: {err[:200]}, left {left}"
    # A film into /dev/null is written as it is, so no file is named to the watcher. Its shell has the user's variables.
    got = subprocess.run(["/dev/null" if w == out else w for w in [*words[:-1], "0.1"]], capture_output=True, env=CLEAN | {"PATH": f"{false.parent}:/usr/bin:/bin", "name": str(theirs)}, timeout=60)
    time.sleep(1)
    yield "nor is a variable of the user", None if got.returncode == 0 and theirs.exists() else f"exit {got.returncode}: {got.stderr[:200]}, left {listing(folder)}"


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
    yield "e3d names itself in every text about itself", "own", names()
    yield "help and version, however one asks", "own", helped()
    yield "errors say what is wrong and what to do", "own", errors()
    yield "the examples of the help run in a fresh clone", "program", examples()
    yield "the defaults that the help names", "program", defaults()
    yield "the package of cargo holds only what is needed", "program", package()
    yield "a broken texture does not spoil the rest of a session", "program", broken_texture()
    yield "a file is whole or as it was, and nothing is beside it", "own", whole()
    yield "a film that is ended leaves the one before", "own", film_ended()
    yield "what ffmpeg prints removes no file", "own", film_said()
    yield "links, pipes and devices as places to write", "own", places()
    yield "packed for macOS", "spec", pack(MAC)
    yield "packed for Linux, which is not run here", "spec", pack(LINUX)
