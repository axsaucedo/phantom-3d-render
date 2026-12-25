"""The models and scenes in examples/, which a stranger sees first: whole, drawn, and made by the script beside them."""
import subprocess

import numpy as np
from PIL import Image

from tool import ROOT, TMP, ask, check, run

EXAMPLES = ROOT / "examples"
FOLDER = TMP / "examples"


def seen(picture):
    """The part of a picture that is not ground. The ground has one colour in each row, and the left edge shows it."""
    pixels = np.asarray(Image.open(picture)).astype(int)
    return (np.abs(pixels - pixels[:, :1]).max(-1) > 8).mean()


def checks():
    FOLDER.mkdir(parents=True, exist_ok=True)
    models, scenes = sorted(EXAMPLES.glob("*.glb")), sorted(EXAMPLES.glob("*.scene"))
    answers, _ = check(models)
    yield "e3d check finds no error and no warning", "own", [(m.name, None if not a["errors"] and not a["warnings"] else str(a)) for m, a in zip(models, answers, strict=True)]

    cases = []
    for file in models + scenes:
        picture = FOLDER / f"{file.stem}.png"
        picture.unlink(missing_ok=True)
        out = run("draw", file, "-o", picture, "--size", "320x200")
        part = 0 if out.returncode else seen(picture)
        cases.append((file.name, None if part > 0.05 else f"exit {out.returncode}, {part:.1%} is not ground: {out.stderr[:200]}"))
    yield "each draws a picture that is not only ground", "own", cases

    # The film in the README runs in a loop.
    first, half, last = (FOLDER / f"at{i}.png" for i in (0, 4, 8))
    size = "size=320x200"
    ask(EXAMPLES / "deep.scene", [f'draw "{first}" {size}', "step 4", f'draw "{half}" {size}', "step 4", f'draw "{last}" {size}'])
    pixels = [np.asarray(Image.open(p)).astype(int) for p in (first, half, last)]
    moved, back = (np.abs(p - pixels[0]).mean() for p in pixels[1:])
    yield "deep.scene moves and is back after 8 seconds", "own", [("moves", None if moved > 1 else f"{moved:.2f} of 255"), ("is back", None if back < 0.05 else f"{back:.2f} of 255 away")]

    subprocess.run(["uv", "run", "-q", EXAMPLES / "make.py", FOLDER], check=True, capture_output=True, timeout=300)
    made = sorted(FOLDER.glob("*.glb"))
    cases = [(m.name, None if (FOLDER / m.name).exists() and (FOLDER / m.name).read_bytes() == m.read_bytes() else "make.py writes other bytes") for m in models]
    yield "make.py writes the bytes that are committed", "own", cases + [("no other file", None if len(made) == len(models) else str(made))]
