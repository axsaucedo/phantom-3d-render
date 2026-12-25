# Walkthrough of version 1

This page is for a person who sits at this Mac in a ph pane and wants to try what exists. It covers the software renderer. Every command here was run on a fresh clone on 2026-12-25.

## What it is

e3d is a 3D engine in the spirit of Godot, for scenes made of glTF models. It checks model files, draws them on the processor, moves them, and runs a small scene tree with scripts. It shows the result in a ph pane, as a picture or as a film. It is for somebody who works in a terminal and wants to see, change and measure a 3D scene without opening an editor. Its answers are checked against the Khronos validator, Blender, Godot, NVIDIA's FLIP and the glTF specification.

## How it is built

![A diagram: a model file goes through src/load and a scene file through src/scene; src/scene hands a pose to src/draw, which hands pixels to src/show](docs/walkthrough/00-architecture.svg)

*A diagram, made by `docs/walkthrough/diagram.py`. It is the one picture here that no run of e3d gives.*

It is one Rust program. `src/load` reads a model file, names every error and decodes textures. `src/scene` holds the tree of nodes, the animations and the scripts. `src/draw` takes one pose of that tree and makes pixels from it, with textures and light. `src/show` puts the pixels into a pane, a PNG or a film, and the answers into a report or JSON.

All state is in the tree, in the memory of one process. It is gone when the command ends, unless `save` writes it to a scene file. There is deliberately no window, no editor, no server and no use of the network. The program borrows no renderer, no glTF loader and no scene library: `FORBIDDEN.md` lists what it may not use.

## Set up

You need git, Rust 1.95 or newer, and npm for the first command, which fetches the validator that the checks use. Step 6 needs ffmpeg, and step 14 needs uv.

```sh
git clone git@github.com:axsaucedo/engine-3d.git
cd engine-3d
make setup    # 5 minutes, needs the network
make build    # 1 minute
S=tmp/assets/samples/Models
```

- `make setup` fetches the public Khronos sample models into `tmp/assets`. It took 4 minutes 53 seconds, loads about 900 MB and fills 2 GB. It is needed once. The checkout on this Mac already has the models, so you can skip it there.
- `make build` took 38 seconds, with the crates already on this Mac. The first time on another machine it also loads them.
- `S` is a short name for the folder of the models. Every step below uses it, so set it again in a new pane.

Without the models, step 1 ends with `There is no file ...CesiumMilkTruck.gltf`. Then run `make setup`.

## Feature tour

Type everything from the root of the clone, in a ph pane. Files that you make go into `tmp/`, which git ignores.
