# How it is built

`e3d` is one Rust crate: a library with a small program on top. Reading glTF, the scene tree, both renderers and the terminal are written here. Crates do vectors, JSON, PNG, JPEG, threads, and the plain calls to Metal and to the system.

```text
src/load/    opens a file, says what is wrong with it, and reads it into nodes
src/scene/   the tree, animations, scene files and the lines of e3d run
src/draw/    the renderer for the processor
src/gpu/     the renderer for the GPU, with its shaders
src/show/    pictures, films, the terminal, comparing, and the look
src/scripts.rs   what a node can do by itself
check/       the checks, in Python, and check/gpu/, the judge of the GPU's pictures
examples/    models and a scene, made by examples/make.py
```

## From a file to a tree

`check` walks the JSON of a file and lists every error with a code and a place. The other commands only read a file without errors, so the reader itself handles no faults. Nodes live in one list and point to each other by number. In each frame the animations move first and the scripts run after them. The order of their callbacks is Godot's, and a change that would break the tree in the middle of a callback is refused.

## Two renderers

**The one for the processor is the reference.** It finds for each sample the nearest triangle and the place in it, and works out the colour afterwards from those. See-through surfaces are collected for each sample and mixed from back to front. It works in tiles on as many cores as it may use, in 64 bits, and gives the same bytes for any number of cores.

**The one for the GPU takes over from the finished triangles.** Poses, bones and cameras stay on the processor in 64 bits, since 32 aren't enough for them. The hardware fills the triangles, but the depth, the filtering of textures and the light are our own arithmetic, because the hardware's is too coarse to give the same picture. See-through surfaces are peeled layer by layer. The shaders are text in the program and are compiled when it starts, so building needs only Rust. If there is no GPU, `--gpu` is an error: it never falls back in silence.

Light follows appendix B of the glTF specification, and lamps follow `KHR_lights_punctual`. The specification gives no formula for choosing among smaller copies of a texture, so there are no mipmaps. Averaging more points for each pixel does that work.

## How view talks to a terminal

`view` first asks the terminal for its name and for the size of a cell, then whether it takes a picture from a file, from a file that doesn't exist, and as data. Some terminals say yes to everything, and the missing file finds them out. After that it uses the first way that works:

1. **A file.** The picture is put into memory that the terminal reads under the name of a file. It costs the least, and works only on the same machine.
2. **The stream.** The picture goes as PNG through the terminal's own stream, also over ssh. The terminal is asked to hold the screen meanwhile, or the old picture would go before the new one is there.
3. **Cells.** Each cell shows two colours with a half-block character.

The picture is laid over ordinary characters, the Unicode placeholders of the kitty protocol. A multiplexer moves them like any other text, and the picture moves along. Inside tmux every picture command is wrapped so that tmux hands it on.

Every picture asks for an answer, and while a few are unanswered no more are sent. A slow terminal gets fewer pictures and never old ones.

## How it is checked

A check starts the program as a user would and compares what comes out with something else. Each one names its source:

| Source | What it judges |
|---|---|
| A program run live: Blender, Godot, the Khronos validator, FLIP, ffprobe | hits, poses at keys, terms of light, the order of callbacks, errors in files, differences between pictures, films |
| Recorded data: the reports that come with the Khronos validator | errors in 287 files |
| A specification: glTF, its extensions, sRGB | poses between keys, textures, light that Cycles can't show alone |
| Our own rule | what only we can say: the contract, the look, speed |

The other programs aren't always right. Blender blends turns between two keys in a straight line, and Godot loses its place when a node frees itself. There the specification judges, or the case is left out.

The two renderers share the loading, the poses and the cameras, so a fault there looks the same in both. For that reason the GPU is also asked the formulas of the specification directly. The limits stand in `check/limits.json`. Those for the GPU come from how numbers are rounded, not from the largest difference that was seen.

`make faults` turns this round: it builds the program with a fault planted in it, and a fault that no check notices means that a check is missing.
