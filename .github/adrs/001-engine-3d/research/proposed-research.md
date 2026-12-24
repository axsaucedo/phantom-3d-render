# Proposed research

Status: proposed. The input is the research page. Its measurements were made elsewhere and their scripts are not in this repository, so nothing in it counts here until it is run again.

## The question

Can a small Rust program load glTF scenes, keep them in a tree, animate them and draw them on the processor, with the expected answer of most checks coming from programs we did not write?

## What exists already

Blender 5.2.2 and Godot 4.3 are installed and run without a window. ffmpeg and ffprobe are installed. The Khronos sample models, the generated models, the validator's test data and the FLIP tool are public and can be fetched, pinned to a commit, into `tmp/`. Nothing fetched is committed.

## Spikes

Each is the smallest code that answers one question. Results go in `research/spikes/<name>.md`, with the script beside it.

1. **blender-reference.** Does Blender tell the truth about glTF geometry? A small Python rasteriser reads the file itself and is compared with Blender's rays on at least 20 models: hit, depth, direction and which node. Then the same for a pose at a given time, with bones and changing shapes. Then faults are planted (half a pixel, wrong angle, wrong rotation, lost parent, bone weights ignored) and the spike counts which models notice each. It records every case where Blender differs from the glTF specification.
2. **godot-reference.** Does Godot tell the truth about a tree? It covers global transforms under random parents, the order of enter, ready, process and exit callbacks, what happens when a node is added, moved or removed inside a callback, and animation values between keys. Godot runs with a `HOME` of its own.
3. **pane-pictures.** How many pictures a second does a ph pane take, at which size, by data and by file? What happens to memory after a few thousand? This decides whether feature 10 moves.
4. **loader-suite.** What does the validator's test data ask for? Count the error codes, how many files each covers, and which are about glTF 2.0 without extensions. This sets the honest size of feature 1.
5. **light-terms.** Can light be checked term by term? One lamp on flat patches with fixed roughness and metal, Blender Cycles against the formulas in the specification, one term at a time. It also covers colour before light, with texture repeat, mirror and filter. It ends with a list of the terms that have no outside reference.

## Gate

Spike 1 is the first gate. If depth does not match Blender on nearly all models that use only core glTF, version 1 is planned again around whatever does match. If spike 3 finds less than 5 pictures a second, feature 10 becomes still pictures.

## Not researched

The GPU, physics, sound, shadows, an editor and glTF extensions beyond lamps and the unlit material. They are not in version 1.
