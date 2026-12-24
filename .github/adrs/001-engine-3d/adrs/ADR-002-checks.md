# ADR-002: Other programs say what is right

Status: proposed.

`make test` builds the program and runs the checks in `check/`. Each check drives `e3d` from outside, says where its answer comes from, and is counted under one of four: a program run live, recorded data, a published specification, or our own rule.

| What | Source | Limit |
|---|---|---|
| What is wrong with a file | Reports recorded with the Khronos validator, 287 files. The validator itself for the files we add | Same codes at the same places |
| Hit, distance, direction, node | Blender's rays, live, on 100 models | From the Blender spike |
| Poses: bones, changing shapes, times between keys | Blender, live. The specification's formula where Blender differs | From the Blender spike |
| Transforms and order of callbacks | Godot, live, on random trees | 1e-5, and the same order |
| Each term of light, each way a texture repeats, filters or moves | Cycles, live | 99.5% of pixels within 1%, or 1/255 for textures |
| Spot curve, lamp range, normal scale, mixing rule, smaller pictures of a texture | The specification's formulas, written in Python by someone who does not build the light | The same |
| Comparing two pictures | The FLIP program | 1e-3 |
| Film | ffprobe, and the frames read back | Exact size, count and length |
| Pane | The real ph with a scripted terminal | Each new picture arrives, keys turn the scene |
| Scene file | Our own rule, save and load again | Same tree and same picture |
| Speed | Our own limit, set from the first working version | A ceiling, best of several |

**One reference process for many cases.** Blender and Godot start once for a run and take a list.

**Limits live in `check/limits.json`.** Builders do not change it. A change needs a line in `DECISIONS.md`.

**Planted faults.** `make faults` builds the program with one fault at a time, chosen by a variable read only in a test build, and shows that a check fails. A fault that nothing notices is a missing check.

**Holdouts.** `holdout/` is written from the intents and the command list in ADR-001 by a worker that builds nothing. `make holdout` runs it at the end of each phase, and the builder hears only which intent fails.

**What nobody checks.** Whether a picture is beautiful, and whether turning the scene feels right. Ten pictures go on a page at the end for the owner to look at.
