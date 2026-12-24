# Proposed research

Status: approved 2026-12-24 by the orchestrator in the owner's place, after a separate review whose eight findings are all worked in. The input is the research page. Its measurements were made elsewhere and their scripts are not in this repository, so nothing in it counts here until it is run again.

## The question

Can a small Rust program load glTF scenes, keep them in a tree, animate them and draw them on the processor, with the expected answer of most checks coming from programs we did not write?

## What exists already

Blender 5.2.2 and Godot 4.3 are installed and run without a window. ffmpeg and ffprobe are installed. The Khronos sample models, the generated models, the validator's test data and the FLIP tool are public and can be fetched, pinned to a commit, into `tmp/`. Nothing fetched is committed.

## Spikes

Each is the smallest code that answers one question. Results go in `research/spikes/<name>.md`, with the script beside it.

1. **blender-reference.** Does Blender tell the truth about glTF geometry? A small Python rasteriser reads the file itself and is compared with Blender's rays: hit, depth, direction and which node. The list of models and the limits are committed before the first comparison, with at least two models for each of nested scale, negative scale, bones, changing shapes, sparse data, strips and fans, and double-sided surfaces. Rays go on past the back of single-sided surfaces, so that hidden faces are checked too. Poses are compared at keys and at uneven times between them, for step, linear and cubic curves, with the specification's formula as the judge when the two differ. Faults are then planted (half a pixel, wrong angle, wrong rotation, lost parent, bone weights ignored, hidden faces drawn) and the spike counts which models notice each. At the end the still comparison runs over 100 models. Every case where Blender differs from the specification is written down.
2. **godot-reference.** Does Godot tell the truth about a tree? It covers global transforms under random parents, the order of enter, ready, process and exit callbacks, and what happens when a node is added, moved or removed inside a callback. Animation is left out unless Blender fails at it. Godot runs with a `HOME` of its own.
3. **pane-pictures.** How many pictures a second does a ph pane take, at which size, by data and by file? The pictures must change each time, and what counts is what leaves ph towards the terminal, not what the program writes. What happens to memory after a few thousand? If the owner's Ghostty cannot be used without disturbing him, the answer is "not measured", the half-block fallback is built, and the real check waits for him. This decides whether feature 10 moves.
4. **loader-suite.** What does the validator's test data ask for? One table: code, severity, number of files, core or extension. If the validator itself runs here without a system install, a sample of files confirms the stored reports; if not, they count as recorded data. This sets the honest size of feature 1.
5. **light-terms.** Can light be checked term by term? A sun, a lamp and a spot, each with its falloff, on flat patches with fixed roughness and metal and one patch with a normal map: Blender Cycles against the formulas in the specification, one term at a time. Pictures are linear floats with no view transform, the unit conversion is derived and not fitted, and the limit for each term is fixed first. A 10% brightness fault and a wrong gamma must both fail. It also covers colour before light, with textures repeated, mirrored, filtered and moved. It ends with a list of the terms that have no outside reference.

## Gate

Spike 1 is the first gate. It passes when hit, depth, direction and node are within the committed limits on 95 of 100 models, every mismatch has a written reason, and each planted fault is noticed by at least one model. If it does not, version 1 is planned again around whatever does match. If spike 3 finds less than 5 pictures a second, feature 10 becomes still pictures.

## Not researched

The GPU, physics, sound, shadows, an editor and glTF extensions beyond lamps, the unlit material and moved textures (`KHR_texture_transform`, which intent 5 needs). They are not in version 1.

The published pictures are not used as pass or fail. FLIP is proved when the check for feature 13 is written. The limit for feature 14 is set from the first working rasteriser.
