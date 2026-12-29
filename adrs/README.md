# Architecture

These files say how phantom-3d-render is built today. They are the single source of truth: read them first, and a change that alters a decision edits its file in the same change. Git history is the log. Where a file and the code disagree, the code wins and the file is fixed in the same change. The research and the trials behind the decisions are in the design record, `.github/adrs/`, which is not kept current.

| File | Covers |
|---|---|
| [renderer.md](renderer.md) | Reading glTF, the scene tree, scripts, and the two renderers |
| [terminal.md](terminal.md) | The commands and their answers, the look, and how `view` puts pictures into a terminal |
| [checks.md](checks.md) | How the program is checked, and the rules for a check |

## What it is

One Rust crate, `e3d`: a library with a small program on top. It reads glTF 2.0, holds a tree of nodes, draws it on the processor or through Metal, and gives back a moving picture in a terminal, a PNG, an mp4, or numbers as JSON. Nothing runs between two commands: there is no server, no window and no use of the network. All state is in the memory of one process and is gone when the command ends, unless `save` writes a scene file.

```mermaid
flowchart TD
    author["A person, a script or an agent"]
    models["Models<br/>glTF files, made elsewhere"]
    text["A scene<br/>lines of text"]
    tree["The tree<br/>src/scene"]
    cpu["The renderer for the processor<br/>src/draw, the reference"]
    gpu["The renderer for the GPU<br/>src/gpu, Metal"]
    out["What comes back, src/show<br/>pane, PNG, film, JSON"]
    author -->|writes| text
    models -->|src/load| tree
    text --> tree
    tree --> cpu
    tree --> gpu
    cpu --> out
    gpu --> out
    out --> author
```

## How to run it

Everything goes through `make`, which lists the targets.

| Command | Does |
|---|---|
| `make build` | builds `target/release/e3d` |
| `make run ARGS="view examples/deep.scene"` | runs the program |
| `make lint` | formatting, clippy, no forbidden crate, unsafe code only where it is allowed |
| `make setup` | fetches the test models, pinned, into `tmp/assets` |
| `make test`, `make test TOPIC=look` | the checks in `check/`, or one topic |
| `make holdout` | the checks in `holdout/` |
| `make faults` | plants faults and shows that the checks notice them |
| `make pictures` | ten models beside Blender Cycles |
| `make install`, `make dist` | installs the program, or packs it for a system |
| `make clean` | removes what the build and the checks made |

## Where things are

```text
src/load/        opens a file, says what is wrong with it, and reads it into nodes
src/scene/       the tree, animations, scene files and the lines of e3d run
src/draw/        the renderer for the processor
src/gpu/         the renderer for the GPU, with its shaders
src/show/        pictures, films, the terminal, comparing, and the look
src/scripts.rs   what a node can do by itself
src/command.rs   the commands, and src/help.rs what each takes
check/           the checks, in Python, and check/gpu/, the judge of the GPU's pictures
holdout/         a second set of checks, which nobody reads while building what they check
examples/        models and a scene, made by examples/make.py
scenes/          a scene of Khronos sample models, which make setup fetches
docs/            the films, the pictures of the walkthrough and the scripts that make them
COMMANDS.md      the contract: every command, option and answer
LOOK.md          how everything on a screen looks
FORBIDDEN.md     the crates that may not be used
```
