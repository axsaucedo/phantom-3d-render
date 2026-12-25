# /// script
# requires-python = ">=3.11"
# dependencies = ["flip-evaluator==1.7", "numpy==2.3.5", "pillow==12.0.0"]
# ///
"""Both renderers beside each other for each sample model that e3d draws: `uv run check/gpu_table.py` writes tmp/gpu-table.json. No topic, since it takes minutes.

At 1280x800 with smooth 2. Times are milliseconds, the best of three: from the pose to the pixels, and of the whole command with one thread. FLIP is that of NVIDIA's program.
"""
import json, os, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.dont_write_bytecode = True
import numpy as np
from PIL import Image

import compare, gpu_speed, shapes
from tool import ROOT, TMP, run

SIZE = ["--size", "1280x800", "--smooth", "2"]
WORDS = "size=1280x800 smooth=2"


def command(file, to, *more):
    start = time.time()
    out = run("draw", file, "-o", to, *SIZE, *more)
    return (time.time() - start) * 1e3, out


def row(name, file):
    gpu, soft = (TMP / f"gpu_table/{n}.png" for n in ("gpu", "soft"))
    first = command(file, soft, "--threads", "1")
    if first[1].returncode:
        return {"model": name, "error": first[1].stderr.strip()}
    commands = [min([command(file, to, *more)[0] for _ in range(3)]) for to, more in ((gpu, ["--gpu"]), (soft, ["--threads", "1"]))]
    fast, one, two = gpu_speed.times(file, 3, f"{WORDS} gpu", f"{WORDS} threads=1", f"{WORDS} threads=2")
    a, b = (np.asarray(Image.open(f).convert("RGB")).astype(int) for f in (gpu, soft))
    off = np.abs(a - b).max(-1)
    return {
        "model": name, "gpu_ms": round(fast, 2), "one_thread_ms": round(one, 1), "two_threads_ms": round(two, 1), "gpu_command_ms": round(commands[0]), "one_thread_command_ms": round(commands[1]),
        "flip": round(compare.flip(gpu, soft)[0], 7), "same_pixels": round(float(np.mean(off == 0)), 6), "largest_step": int(off.max()), "load": round(os.getloadavg()[0], 1),
    }


def main():
    (TMP / "gpu_table").mkdir(parents=True, exist_ok=True)
    gpu_speed.build()
    rows = []
    for name in shapes.MODELS:
        rows.append(row(name, shapes.path_of(name)))
        print(json.dumps(rows[-1]), flush=True)
        # After each one, so that a run that is stopped leaves what it has.
        (ROOT / "tmp/gpu-table.json").write_text(json.dumps({"size": "1280x800", "smooth": 2, "best_of": 3, "models": rows}, indent=1) + "\n")


main()
