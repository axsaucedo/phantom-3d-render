# Renderer

Scope: `src/load/`, `src/scene/`, `src/scripts.rs`, `src/draw/`, `src/gpu/`, `examples/`, `FORBIDDEN.md`

This area turns a glTF file or a scene file into pixels and numbers. It is written here to the last formula and borrows no renderer, loader or engine, so that every answer can be traced and checked.

## Reading glTF, the tree and both renderers are written here

Crates do vectors, JSON, PNG, JPEG, threads, memory maps, signals and the plain calls to Metal. `FORBIDDEN.md` lists the kinds of crate that may not appear in `Cargo.lock`, and `make lint` enforces it. Every other new crate needs a reason there.

Why: the program is small enough to understand whole, and a borrowed renderer could not be held against a reference sample by sample.

## glTF 2.0 is the only format, and the program makes no shapes

`src/load` reads `.gltf` and `.glb` with the extensions `KHR_lights_punctual`, `KHR_materials_unlit` and `KHR_texture_transform`. A file that requires another extension is refused by name. A model file cannot make the program read web addresses or absolute paths (`src/load/open.rs`). The models in `examples/` are written by `examples/make.py` from formulas, and it writes the same bytes each time.

Why: one format can be checked to the bottom, against its specification, its validator and its test files.

## check finds every fault, and the reader handles none

`e3d check` walks the JSON of a file and lists every error with a code and a place (`src/load/check.rs` and the files beside it). The codes are those of the Khronos validator. The other commands only read a file without errors, so the reader itself handles no faults. Limits keep a broken or huge file from taking all memory. They are in COMMANDS.md under "Limits".

Why: two places that judge a file would disagree.

## The scene is a tree, in the order of Godot

Nodes live in one list and point to each other by number (`src/scene/tree.rs`). A path such as `room/lamp` names a node. A model can hang on a node inside another model, and a scene file can be the `file=` of a model in another one. In each frame the animations move first and the scripts run after them. The order of `enter`, `ready`, `frame` and `exit` is Godot's, and a change that would break the tree in the middle of a callback is refused.

Why: a tree is easy to think in, and Godot can be asked what is right.

## Every change is one line of text

A scene file has one line for each thing, and `e3d run` takes the same lines and more on its standard input and answers each in one line of JSON (`src/scene/commands.rs`, `src/scene/file.rs`). A line that is refused changes nothing. In `run` time passes only with `step`. `save` refuses what a scene file cannot say, such as a changed part inside a model file. Onto the scene that was opened it keeps the comments, at the top, and refuses if the file was changed meanwhile. There is no library to import and no server.

Why: lines work from every language and in a shell, and the same lines give the same answers each time.

## A script is a Rust type in the program

A script implements `Script` in `src/scripts.rs` and gets its name in `make` there. It holds only its own node, `Me`: it may change its own place and ask for any line of `e3d run` but `step`. A line that it asks for writes only inside the folder of its scene file, to no path with a part that begins with a dot, and only to `.scene`, `.png` and the files of `raw`. A scene may come from a stranger, its scripts run when it is only opened, and it may lie in a home folder or a repository, where another name could be a start file, a hook or a program. There is no script language.

Why: it is the smallest thing that works, and a script cannot break the tree.

## The renderer for the processor is the reference

`src/draw` finds for each sample the nearest triangle and the place in it, and works out the colour afterwards from those. See-through surfaces are collected for each sample and mixed from back to front. It works in tiles on as many cores as it may use, in 64 bits, and gives the same bytes for any number of cores. `draw` uses it unless `--gpu` is given.

Why: it is simple and exact, so it can judge the fast one.

## The renderer for the GPU takes over from the finished triangles, through Metal

Poses, bones and cameras stay on the processor in 64 bits, since 32 aren't enough for them. The hardware fills the triangles, but the depth, the filtering of textures and the light are our own arithmetic in the shaders (`src/gpu/draw.metal`, `src/gpu/light.metal`), because the hardware's is too coarse to give the same picture. See-through surfaces are peeled layer by layer. The shaders are text in the program and are compiled when it starts, so building needs only Rust. It draws without a window. If there is no GPU, `--gpu` is an error: it never falls back in silence.

Metal is reached through `objc2-metal`, a plain binding, so the GPU renderer is for macOS only. Unsafe code is denied in `Cargo.toml` and allowed in `src/gpu/metal.rs` and `src/show/map.rs` alone, which `make lint` checks.

Why: a layer over all systems hides the details that have to be controlled to match the reference.

## Light follows the specification, without shadows and mipmaps

Light follows appendix B of the glTF specification, and lamps follow `KHR_lights_punctual`. A scene without lamps gets one sun from the camera and some light from all sides. There are no shadows, no reflections of the surroundings and no light that bounces. The specification gives no formula for choosing among smaller copies of a texture, so there are no mipmaps. Averaging more points for each pixel, `--smooth`, does that work.

Why: each term of the light can be compared with a formula or with Blender Cycles. An effect without such a judge would only be compared with pictures of yesterday.
