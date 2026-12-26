# /// script
# requires-python = ">=3.11"
# dependencies = ["flip-evaluator==1.7", "numpy==2.3.5", "pillow==12.0.0"]
# ///
"""Runs the checks: `uv run check/run.py [TOPIC...]`. A topic is a file in this folder, see tool.py. The blender_ files run inside Blender.

Exits with 1 if anything fails. `--json FILE` also writes which cases passed, for faults.py.
"""
import importlib, json, os, sys, time, traceback
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True
SOURCES = {"program": "a program run live", "recorded": "recorded data", "spec": "a published specification", "own": "only our own rule"}
SHOWN = int(os.environ.get("SHOWN", 5))

# The colours of LOOK.md, and none of them in a pipe.
drawn = sys.stdout.isatty() and not os.environ.get("NO_COLOR") and os.environ.get("TERM") != "dumb"
in_ph = "PH_PANE" in os.environ
PURPLE, BLUE, PINK = (168, 112, 255), (0, 176, 255), (255, 94, 135)
NEON, BRIGHT, DIM, GREEN, RED = (184, 44, 255), (230, 230, 230), (150, 150, 150), (41, 201, 121), (255, 92, 92)


def paint(colour, text):
    return "\x1b[38;2;%d;%d;%dm%s\x1b[0m" % (*colour, text) if drawn else text


def turn(cell):
    """The colour of a line at a cell: purple, blue, pink and back in 56 cells."""
    if in_ph:
        return NEON
    at = cell % 56 / 56 * 3
    a, b = ((PURPLE, BLUE), (BLUE, PINK), (PINK, PURPLE))[int(at)]
    return tuple(round(x + (y - x) * (at % 1)) for x, y in zip(a, b))


def title(text):
    if drawn:
        ground = (55, 13, 77) if in_ph else (16, 8, 26)
        print("  \x1b[48;2;%d;%d;%dm" % ground + paint(turn(0), f" {text} "), "".join(paint(turn(i), "━") for i in range(60)), end="\n\n")


def main():
    args, record = sys.argv[1:], None
    if "--json" in args:
        i = args.index("--json")
        record = args[i + 1]
        del args[i : i + 2]
    every = sorted(p.stem for p in HERE.glob("*.py") if p.stem not in ("run", "tool", "faults", "formulas", "reader", "pictures", "gpu_table", "notices") and not p.stem.startswith("blender_"))
    # Until gpu.py says that --gpu can show something, it only runs by its name.
    usual = [t for t in every if t != "gpu" or importlib.import_module("gpu").BUILT]
    if unknown := set(args) - set(every):
        sys.exit(f"no topic {', '.join(sorted(unknown))}; there are {', '.join(every)}")

    title("make test")
    total, passed_cases, broken = defaultdict(lambda: [0, 0]), [], 0
    for topic in args or usual:
        start = time.time()
        found = importlib.import_module(topic).checks()
        while True:
            # A check that breaks is a check that fails. It must not hide the ones after it.
            try:
                name, source, cases = next(found)
                cases = list(cases)
            except StopIteration:
                break
            except Exception as e:
                traceback.print_exc()
                name, source, cases = "stopped", "own", [("the check itself", f"{type(e).__name__}: {e}")]
            assert source in SOURCES, source
            bad = [(case, why) for case, why in cases if why is not None]
            good = bool(cases) and not bad
            broken += not good
            total[source][0] += good
            total[source][1] += 1
            passed_cases += [f"{topic}/{name}/{case}" for case, why in cases if why is None]
            print(
                " ", paint(GREEN if good else RED, "●" if good else "✕"), paint(BRIGHT, f"{topic:<10} {name:<52}"),
                paint(DIM, f"{source:<9}"), paint(BRIGHT, f"{len(cases) - len(bad):>4} of {len(cases)}"), paint(DIM, f"{time.time() - start:6.1f} s"), flush=True,
            )
            for case, why in bad[:SHOWN]:
                print("     ", paint(BRIGHT, str(case)), paint(DIM, why[:300]))
            if len(bad) > SHOWN:
                print("     ", paint(DIM, f"and {len(bad) - SHOWN} more"))
            start = time.time()
    print()
    for source, what in SOURCES.items():
        good, count = total[source]
        print("   ", paint(DIM, f"{source:<9}"), paint(BRIGHT, f"{good:>3} of {count:<3}"), paint(DIM, f"checks pass against {what}"))
    if record:
        Path(record).write_text(json.dumps(passed_cases))
    sys.exit(1 if broken else 0)


main()
