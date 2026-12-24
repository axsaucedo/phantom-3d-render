# ADR-002: Other programs say what is right

Status: accepted.

`make test` builds the program and runs the checks in `check/`. Each check drives `e3d` from outside, says where its answer comes from, and is counted under one of four: a program run live, recorded data, a published specification, or our own rule.

| What | Source | Limit |
|---|---|---|
| What is wrong with a file | Reports recorded with the Khronos validator, 287 files. The validator itself for the files we add | Same codes at the same places |
| Hit, distance, direction, node | Blender's rays, live, on 100 models | 99.9% of rays: same hit and node, distance within 1e-5 of itself, flat direction within 1 degree |
| Poses at keys: bones, changing shapes | Blender, live | The same |
| Poses between keys | The specification's formulas in Python, since Blender blends rotations in a straight line and drops the tangents of cubic curves | The same |
| A mirrored root joint, which Blender draws inside out | The specification, on files of our own | The same |
| Transforms and order of callbacks | Godot, live, on random trees | 1e-5, and the same order |
| Each term of light, each way a texture repeats, filters or moves | Cycles, live | 99.5% of pixels within 1%, or 1/255 for textures |
| Spot curve, lamp range, normal scale, mixing rule, given-off light, occlusion, vertex colours, several lights, cut-out and see-through surfaces | The specification's formulas, written in Python by someone who does not build the light | The same |
| The picture itself: the PNG against `raw light` | The sRGB formula of IEC 61966-2-1 | 1/255 |
| Comparing two pictures | The FLIP program | 1e-3 |
| Film | ffprobe for size, count and length. Frames read back against `draw` at the same time | Exact, and a mean difference of 3 in 255, since the film is compressed |
| Pane | The real ph with a scripted terminal. The picture that arrives against `draw` from the same camera, before and after a key | The same bytes |
| Scene file | Our own rule, save and load again | Same tree and same picture |
| Speed | Our own limit, fixed now: 100,000 generated triangles with a texture and a lamp at 640x400 | 250 ms of processor time a picture, one thread, `--smooth 1` |
| The look: exact colours, and none in plain output | `LOOK.md`, copied from phactory | Exact |
| Threads | Our own rule | 1 and 2 threads give the same bytes |

**One reference process for many cases.** Blender and Godot start once for a run and take a list.

**Limits live in `check/limits.json`.** Builders do not change it. A change needs a line in `DECISIONS.md`.

**Planted faults.** `make faults` builds the program with one fault at a time, chosen by a variable read only in a test build, and shows that a check fails. The list of faults is written with the checks and before the feature. A fault that nothing notices is a missing check.

**Holdouts.** `holdout/` is written from the intents and `COMMANDS.md` by a worker that builds nothing, for each phase before it is built. `make holdout` runs it at the end of each phase, and the builder hears only which intent fails.

**What nobody checks.** Whether a picture is beautiful, and whether turning the scene feels right. Ten pictures go on a page at the end for the owner to look at.
