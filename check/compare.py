"""`e3d compare` against NVIDIA's own FLIP, live, on pictures of ours and on planted differences."""
import json

import flip_evaluator
import numpy as np
from PIL import Image

from look import TURN
from tool import ASSETS, LIMITS, TMP, run

MODELS = ASSETS / "samples/Models"
FOLDER = TMP / "compare"
# DIFF.png by the table of LOOK.md: a fourth of the way from each colour to the next.
STEPS = [(16, 8, 26), (55, 13, 77), TURN[0], TURN[2], (255, 255, 255)]


def flip(a, b):
    """The mean, the largest value and the map of the FLIP program at 67 pixels a degree."""
    read = lambda file: np.asarray(Image.open(file).convert("RGB")).astype(np.float32) / 255
    each, mean, _ = flip_evaluator.evaluate(read(a), read(b), "LDR", applyMagma=False, parameters={"ppd": 67.0})
    each = np.asarray(each).reshape(*each.shape[:2], -1)[..., 0]
    return float(mean), float(each.max()), each


def save(name, pixels, **how):
    file = FOLDER / f"{name}.png"
    Image.fromarray(np.asarray(pixels, how.pop("kind", np.uint8)), **how).save(file)
    return file


def pairs():
    """Two pictures by the name of what differs. Real ones first."""
    truck, lamp = MODELS / "CesiumMilkTruck/glTF/CesiumMilkTruck.gltf", MODELS / "LightsPunctualLamp/glTF/LightsPunctualLamp.gltf"
    drawn = {
        "truck": [truck], "truck by its corners": [truck, "--smooth", "1"], "truck brighter": [truck, "--exposure", "1.1"], "truck moved": [truck, "--eye", "3,2,6", "--look", "0,1,0"],
        "truck moved a little": [truck, "--eye", "3.02,2,6", "--look", "0,1,0"], "truck on white": [truck, "--background", "1,1,1"], "lamp": [lamp], "lamp in the light": [lamp, "--ambient", "0.2"],
    }
    files = {}
    for name, args in drawn.items():
        files[name] = FOLDER / f"{name}.png"
        out = run("draw", *args, "-o", files[name], "--size", "320x200", "--threads", "2")
        assert out.returncode == 0, out.stderr
    for a, b in (("truck", "truck by its corners"), ("truck", "truck brighter"), ("truck", "truck on white"), ("truck moved", "truck moved a little"), ("truck", "truck moved"), ("lamp", "lamp in the light"), ("truck", "lamp")):
        yield f"{a}, {b}", files[a], files[b]
    yield "the same picture", files["truck"], files["truck"]

    rng = np.random.default_rng(6)
    whole = np.asarray(Image.open(files["truck"]).convert("RGB")).astype(int)
    dot, shifted, bar = whole.copy(), np.roll(whole, 1, 1), whole.copy()
    dot[100, 160] = (255, 0, 255)
    bar[:, 310:] = 255 - bar[:, 310:]
    for name, other in {"one pixel": dot, "one pixel to the side": shifted, "a strip at the edge": bar, "noise": (whole + rng.integers(-20, 21, whole.shape)).clip(0, 255), "one step darker": (whole - 1).clip(0)}.items():
        yield name, files["truck"], save(name, other)
    for name, a, b in (("black and white", 0, 255), ("green and blue", (0, 255, 0), (0, 0, 255)), ("two greys", 100, 101)):
        yield name, *(save(f"{name} {i}", np.full((30, 50, 3), c)) for i, c in enumerate((a, b)))
    for wide, high in ((1, 1), (3, 2), (1, 40), (37, 5)):  # smaller than the filters
        yield f"noise of {wide}x{high}", *(save(f"{wide}x{high} {i}", rng.integers(0, 256, (high, wide, 3))) for i in range(2))


def checks():
    FOLDER.mkdir(parents=True, exist_ok=True)
    # The program itself first. For even pictures the published formulas can be worked out by hand: 0.95 + 0.05 x (100^0.7 - 0.4 m) / (0.6 m), with m = 41.2760.
    mean, most, _ = flip(save("proof 0", np.zeros((40, 40, 3))), save("proof 1", np.full((40, 40, 3), 255)))
    cases = [(name, None if abs(got - 0.96738) < 1e-4 else f"{got}") for name, got in (("black and white, mean", mean), ("black and white, largest", most))]
    yield "the FLIP program gives the value of the paper", "spec", cases

    values, maps = [], []
    for name, a, b in pairs():
        out = run("compare", a, b, "-o", FOLDER / "diff.png")
        if out.returncode:
            values.append((name, f"exit {out.returncode}: {out.stderr[:200]}"))
            continue
        got, (mean, most, each) = json.loads(out.stdout), flip(a, b)
        first, second = (np.asarray(Image.open(f).convert("RGB")) for f in (a, b))
        want = {"flip": mean, "max": most, "same": bool((first == second).all()), "size": [first.shape[1], first.shape[0]]}
        near = all(abs(got[k] - want[k]) <= LIMITS["compare"]["absolute"] for k in ("flip", "max"))
        values.append((name, None if near and list(got) == list(want) and got["same"] == want["same"] and got["size"] == want["size"] else f"{got}, not {want}"))
        diff, at = np.asarray(Image.open(FOLDER / "diff.png")).astype(int), np.linspace(0, 1, 5)
        colours = np.stack([np.interp(each, at, [s[c] for s in STEPS]) for c in range(3)], -1)
        far = np.abs(diff - colours).max() if diff.shape == colours.shape else 999
        # The two maps may be 1e-3 apart, which is half a step where the colours change fastest.
        maps.append((name, None if far <= 1.1 else f"{far:.1f} steps from the table"))
    yield "mean and largest value as the FLIP program", "program", values
    yield "DIFF.png has the colours of LOOK.md at the values of the FLIP program", "program", maps

    grey = np.arange(48 * 64).reshape(48, 64) % 256
    colour = np.stack([grey, grey[::-1], grey[:, ::-1]], -1)
    alpha = np.arange(64)[None] * 4 * np.ones((48, 1), int)
    laid = np.floor(colour * alpha[..., None] / 255 + 0.5)
    forms = {
        "grey": (save("grey", grey), save("grey as colour", np.stack([grey] * 3, -1))),
        "see-through, over black": (save("clear", np.concatenate([colour, alpha[..., None]], -1)), save("laid", laid)),
        "16 bits": (save("deep", grey * 257, kind=np.uint16), save("not deep", np.stack([grey] * 3, -1))),
        "with a palette": (FOLDER / "palette.png", save("palette as colour", np.stack([grey // 64 * 80] * 3, -1))),
    }
    Image.fromarray((grey // 64 * 80).astype(np.uint8)).convert("P").save(FOLDER / "palette.png")
    cases = []
    for name, (a, b) in forms.items():
        out = run("compare", a, b)
        got = json.loads(out.stdout) if out.returncode == 0 else out.stderr
        cases.append((name, None if got == {"flip": 0, "max": 0, "same": True, "size": [64, 48]} else f"{got}"))
    yield "other kinds of PNG", "own", cases

    small, large, broken = save("small", np.zeros((4, 4, 3))), save("large", np.zeros((4, 5, 3))), FOLDER / "broken.png"
    broken.write_bytes(large.read_bytes()[:50])
    cases = []
    for name, args in {"two sizes": [small, large], "one that is not there": [small, FOLDER / "none.png"], "one cut short": [small, broken], "only one": [small], "no folder for the difference": [small, small, "-o", FOLDER / "none/diff.png"], "an option it lacks": [small, small, "--size", "4x4"]}.items():
        out = run("compare", *args)
        good = out.returncode == 1 and not out.stdout and out.stderr.startswith("e3d: ") and out.stderr.count("\n") == 1 and "not built" not in out.stderr
        cases.append((name, None if good else f"exit {out.returncode}: {out.stdout}{out.stderr}"))
    yield "what cannot be compared is an error", "own", cases
