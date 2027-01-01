# Checks

Scope: `check/`, `holdout/`, `check/limits.json`, the feature `faults` in `Cargo.toml`, `.github/workflows/`

The checks say whether the program is right, and not only whether it has changed. They start the program as a user would and compare what comes out with something else.

## A check drives the real program from outside

A topic is a file in `check/` with `checks()`, which yields a name, a source and cases (`check/tool.py`). `check/run.py` runs them, and `make test TOPIC=...` runs some. A check starts `target/release/e3d` and looks at what it writes. There are no tests of one function alone unless something must be pinned, and then the reason is in a comment. A check whose program is missing fails, it isn't left out.

Why: what a user gets is what has to be right.

## Every check names where its answer comes from

| Source | What it judges |
|---|---|
| A program run live: Blender, Godot, the Khronos validator, FLIP, ffprobe | hits, poses at keys, terms of light, the order of callbacks, errors in files, differences between pictures, films |
| Recorded data: the reports that come with the Khronos validator | errors in 287 files |
| A specification: glTF, its extensions, sRGB | poses between keys, textures, light that Cycles can't show alone |
| Our own rule | what only we can say: the contract, the look, speed |

The first three are preferred, and `make test` prints the count of each kind.

Why: a check on our own rule says that the program does what we wrote down, not that we wrote down the right thing.

## A reference is proved before it is trusted

The other programs aren't always right. Blender blends turns between two keys in a straight line, and Godot loses its place when a node frees itself. There the specification judges, or the case is left out.

Why: a wrong judge makes a right program fail.

## The GPU is held against the processor, and against the formulas too

`check/gpu/` is a program of its own that asks the renderer for the processor about every sample of a picture from the GPU. It uses nothing of `src/gpu`. The two renderers share the loading, the poses and the cameras, so a fault there looks the same in both. For that reason the GPU is also asked the formulas of the specification directly.

Why: a judge that shares the code of what it judges shares its faults.

## Limits are in one file and are not moved to make a check pass

The limits stand in `check/limits.json`. Those for the GPU come from how numbers are rounded, not from the largest difference that was seen. Nobody weakens, skips or deletes a check to make it pass: a check that somebody thinks is wrong stays red, and the commit or the pull request says why.

Why: a limit that follows the program checks nothing.

## Holdouts are written without the code

`holdout/` holds a second set of checks, run by `make holdout`. They are written from what the program should do, by somebody who does not build the feature, and whoever builds a feature does not read or edit that folder.

`make test-all` runs both sets, topics and intents side by side, each with a folder of its own, and then alone what measures seconds or pace. `make faults` is not in it, since it judges the checks.

Why: they find what the builder did not think of, and what a repair breaks.

## Planted faults check the checks

`make faults` builds the program with the feature `faults`, which plants one fault at a time, chosen by `E3D_FAULT`, and `check/faults.py` shows that some check notices each. A fault that no check notices means that a check is missing.

Why: a check that never fails proves nothing.

## The checks take one core for each program, and speed needs a quiet machine

`make test` sets `RAYON_NUM_THREADS` to 1, since some checks run two programs at once. Checks about speed and pace measure processor time where they can. They still fail on a busy machine, and are run again alone before they count as red.

Why: the machine is usually shared.

## The full run needs one Mac, and GitHub runs a part

The full run needs macOS with Blender, Godot, ffmpeg, Node, ph and the test files of `make setup`. CONTRIBUTING.md has the list. `.github/workflows/check.yml` runs `make lint` and the topics `command` and `examples` on macOS, and builds and starts the program on Linux. `.github/workflows/release.yml` packs the program for four systems into a draft release, for the tag that it is started with. Both start only by hand.

Why: the test files have many licences and stay out of the repository, and Blender and Godot are not on a hosted runner.
