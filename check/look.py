"""LOOK.md, in a real terminal and out of one."""
import json, re

import numpy as np
from PIL import Image

from tool import ASSETS, TMP, Made, run, terminal

NEON = {(184, 44, 255), (55, 13, 77)}
STATES = {"done": (41, 201, 121), "working": (79, 163, 255), "blocked": (251, 183, 41), "error": (255, 92, 92), "idle": (138, 138, 138)}
PLAIN = {(230, 230, 230), (150, 150, 150)} | set(STATES.values())
GROUND = (16, 8, 26)
TURN = [(168, 112, 255), (0, 176, 255), (255, 94, 135)]
COLOUR = re.compile(r"\x1b\[(?:0|[34]8;2;(\d+);(\d+);(\d+))m")

FILES = [
    ASSETS / "samples/Models/Duck/glTF/Duck.gltf",
    ASSETS / "samples/Models/SheenTestGrid/glTF/SheenTestGrid.gltf",
    ASSETS / "validator/test/base/data/glb/two_empty_json_chunks.glb",
    ASSETS / "validator/test/base/data/buffer/not_found.gltf",
]
TRUCK = ASSETS / "samples/Models/CesiumMilkTruck/glTF/CesiumMilkTruck.gltf"
SCREENS = {
    "check": ["check", *FILES], "help": ["--help"], "tree": ["tree", TRUCK], "at": ["at", TRUCK, "320", "200"], "at nothing": ["at", TRUCK, "0", "0"],
    "draw": ["draw", TRUCK, "-o", TMP / "look.png", "--size", "32x20"], "raw": ["raw", TRUCK, "-o", TMP / "look", "--show", "depth", "--size", "32x20"],
    "film": ["film", TRUCK, "-o", TMP / "look.mp4", "--size", "32x20", "--seconds", "0.5", "--play", "Wheels", "--threads", "2"],
    "compare": ["compare", TMP / "look.png", TMP / "look.png"],
    "an error": ["check"], "a refusal": ["tree", FILES[1]],
}


def mixed(colour):
    """Is it on the way from one of the three colours to the next?"""
    for a, b in ((0, 1), (1, 2), (2, 0)):
        a, b = TURN[a], TURN[b]
        k = max(range(3), key=lambda i: abs(b[i] - a[i]))
        t = (colour[k] - a[k]) / (b[k] - a[k])
        if 0 <= t <= 1 and all(abs(x + (y - x) * t - c) <= 1.5 for x, y, c in zip(a, b, colour)):
            return True
    return False


def drawn(text, in_ph):
    """What is wrong with a screen, or None."""
    colours = {tuple(map(int, m.groups())) for m in COLOUR.finditer(text) if m[1]}
    rest = COLOUR.sub("", text)
    lines = rest.removesuffix("\n").split("\n")
    ours = colours - PLAIN - NEON - {GROUND}
    if "\x1b" in rest:
        return f"an escape that is no colour: {rest[rest.index(chr(27)):][:12]!r}"
    if odd := [c for c in ours if not mixed(c)]:
        return f"a colour that is not in LOOK.md: {odd[0]}"
    if in_ph and (ours or GROUND in colours):
        return f"purple, blue, pink or the plain ground inside ph: {sorted(ours)[:3]}"
    if not in_ph and colours & NEON:
        return "neon outside ph"
    if not lines[0].strip() or not lines[-1].strip():
        return "a blank row at the top or the bottom"
    if narrow := [l for l in lines if l.strip() and not l.startswith("  ")]:
        return f"less than two blanks at the left: {narrow[0][:40]!r}"
    return None


def checks():
    cases = []
    for screen, args in SCREENS.items():
        ways = {
            "in a pipe": run(*args),
            "in a pipe in ph": run(*args, env={"PH_PANE": "1"}),
            "with --json": terminal(*args, "--json"),
            "with --json in ph": terminal(*args, "--json", env={"PH_PANE": "1"}),
            "with NO_COLOR": terminal(*args, env={"NO_COLOR": "1"}),
            "with TERM=dumb": terminal(*args, env={"TERM": "dumb", "PH_PANE": "1"}),
        }
        for way, out in ways.items():
            text = out[0] if isinstance(out, tuple) else out.stdout + out.stderr
            why = "an escape character" if "\x1b" in text else None if text else "nothing at all"
            if not why and screen == "check":
                try:
                    if [json.loads(line)["file"] for line in text.splitlines()] != [str(f) for f in FILES]:
                        why = "not one line for each file"
                except (ValueError, KeyError):
                    why = f"not JSON: {text[:60]!r}"
            cases.append((f"{screen} {way}", why))
    yield "plain output has no colour", "own", cases

    cases = []
    for screen, args in SCREENS.items():
        for in_ph in (False, True):
            text, _ = terminal(*args, env={"PH_PANE": "1"} if in_ph else {})
            colours = {tuple(map(int, m.groups())) for m in COLOUR.finditer(text) if m[1]}
            why = drawn(text, in_ph)
            if not screen.startswith("a") or screen.startswith("at"):  # an error line has its red mark and no title
                # One row has a name that glows and no title.
                if in_ph and not (NEON if screen not in ("draw", "raw", "film") else {(184, 44, 255)}) <= colours:
                    why = why or "no neon inside ph"
                if not in_ph and not any(mixed(c) for c in colours):
                    why = why or "no purple outside ph"
            elif f"\x1b[38;2;255;92;92m✕" not in text:
                why = why or "no red mark"
            cases.append((f"{screen} {'in ph' if in_ph else 'in a terminal'}", why))
    yield "in a terminal, the colours and spaces of LOOK.md", "own", cases

    cases = []
    plain = [json.loads(line) for line in run(*SCREENS["check"]).stdout.splitlines()]
    assert len(plain) == len(FILES)
    text, code = terminal(*SCREENS["check"], size=(40, 60))
    rows = COLOUR.sub("", text)
    flat = " ".join(rows.split())
    for answer in plain:
        mark = "✕" if answer["errors"] else "▲" if answer["warnings"] else "●"
        facts = [f"{mark} {answer['file']}", *(f"{i['code']} {i['at']}".strip() for i in answer["errors"] + answer["warnings"]), *(i["message"] for i in answer["errors"] + answer["warnings"])]
        missing = [f for f in facts if " ".join(f.split()) not in flat]
        cases.append((answer["file"].rsplit("/", 1)[1], f"not on the screen: {missing[0]}" if missing else None))
    cases.append(("exit code", None if code == 1 else f"{code}, not 1"))
    yield "the report has the facts of the JSON", "own", cases

    cases = []
    for screen in ("tree", "at"):
        got = json.loads(run(*SCREENS[screen]).stdout)
        seen = " ".join(COLOUR.sub("", terminal(*SCREENS[screen], size=(40, 100))[0]).split())
        names = [n["path"].split("/")[-1] for n in got["nodes"]] if screen == "tree" else [got["node"], f"{got['distance']:.3f}"]
        missing = [n for n in names if n not in seen]
        cases.append((screen, f"not on the screen: {missing[0]}" if missing else None))
    yield "tree and at show the nodes of the JSON", "own", cases

    cases = []
    empty = Made([{"name": "nothing"}]).save("empty")
    for width, height, more in ((7, 5, []), (64, 40, ["--smooth", "1"]), (3, 1, ["--smooth", "3"])):
        picture = TMP / "ground.png"
        run("draw", empty, "-o", picture, "--size", f"{width}x{height}", *more)
        seen = np.asarray(Image.open(picture).convert("RGB")).astype(int)
        linear = lambda c: np.where(np.array(c) / 255 <= 0.04045, np.array(c) / 255 / 12.92, ((np.array(c) / 255 + 0.055) / 1.055) ** 2.4)
        part = ((np.arange(height) + 0.5) / height)[:, None]
        want = linear([14, 10, 28]) * (1 - part) + linear([38, 24, 72]) * part
        want = np.where(want <= 0.0031308, want * 12.92, 1.055 * want ** (1 / 2.4) - 0.055) * 255
        good = seen.shape == (height, width, 3) and np.abs(seen - want[:, None]).max() <= 0.51
        cases.append((f"{width}x{height}", None if good else f"{seen.shape}, the first row is {seen[0, 0]}, not {want[0].round()}"))
    yield "the ground of a picture", "own", cases
