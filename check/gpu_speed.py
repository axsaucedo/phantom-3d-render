"""How fast --gpu is, by the limits of COMMANDS.md: from the pose to the pixels beside one thread of the software renderer, in a terminal, and in a film."""
import os, subprocess, time

import numpy as np

import film, shapes, view
from tool import CLEAN, ROOT, TMP, run

TIME = ROOT / "target/release/examples/time"
OUT = TMP / "gpu_speed"
FULL = "size=1920x1080 smooth=2"


def build():
    subprocess.run(["cargo", "build", "-q", "--release", "-j", "2", "--example", "time", "--manifest-path", ROOT / "Cargo.toml"], check=True)


def times(file, count, *groups):
    """Milliseconds from the pose to the pixels for each group of options, the best of so many."""
    out = subprocess.run([TIME, file, str(count), *groups], capture_output=True, text=True, env=CLEAN, timeout=600)
    assert out.returncode == 0, out.stderr
    return [float(line) for line in out.stdout.split()]


def pictures():
    scenes = {"Sponza": (shapes.path_of("Sponza"), "eye=-8,2,0 look=5,3,0 fov=60"), "DamagedHelmet": (shapes.path_of("DamagedHelmet"), ""), "the street": (film.street("gpu_speed/street"), "")}
    for name, (file, words) in scenes.items():
        (gpu,), (soft,) = times(file, 5, f"{FULL} {words} gpu"), times(file, 1, f"{FULL} {words} threads=1")
        yield f"{name}: {gpu:.0f} ms and {soft:.0f}", None if gpu * 10 <= soft else "less than ten times faster"


def moving():
    return {"CesiumMan": (shapes.path_of("CesiumMan"), "--play", "0"), "the street": (film.street("gpu_speed/street"),)}


def panes():
    """The pictures that arrive in a terminal of its own over 10 seconds, once it is under way."""
    for name, args in moving().items():
        pane = view.view(*args, "--gpu", "--size", "1920x1080", size=(56, 200))
        pane.listen(20, lambda: len(pane.pictures) > 15)
        first = len(pane.pictures)
        pane.listen(10)
        at, size = [p[0] for p in pane.pictures[first:]], pane.pictures[-1][1] if pane.pictures else None
        pane.key("q")
        pane.ended()
        pane.close()
        if len(at) < 2:
            yield name, "no pictures come"
            continue
        rate, gap = (len(at) - 1) / (at[-1] - at[0]), np.diff(at).max() * 1e3
        yield f"{name}, {size[0]}x{size[1]}: {rate:.1f} a second, the longest wait {gap:.0f} ms", None if rate >= 28 and gap <= 100 and size[0] == 1920 else "at least 28, and 100 ms"


def films():
    for name, args in moving().items():
        start = time.time()
        out = run("film", *args, "-o", OUT / "film.mp4", "--gpu", "--size", "1920x1080", "--fps", "30", "--seconds", "6")
        rate = 180 / (time.time() - start)
        yield f"{name}: {rate:.0f} a second", out.stderr if out.returncode else None if rate >= 20 else "at least 20"


def checks():
    OUT.mkdir(parents=True, exist_ok=True)
    build()
    # The numbers are part of the name, so that they show when all is well too.
    for what, cases in (("beside one thread", pictures()), ("view", panes()), ("film with ffmpeg", films())):
        for name, why in cases:
            yield f"{what}, {name}, load {os.getloadavg()[0]:.0f}", "own", [(name, why)]
