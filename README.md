# engine-3d

A 3D engine in the spirit of Godot: a renderer for glTF scenes with a small scene tree, shown in a terminal pane.

This repository is built by an autonomous run, one of a set exploring software factories. `RUN.md` is the brief, `STATUS.md` is where the run reports, and the design record is under `.github/adrs/001-engine-3d/`.

## Build and try

It needs Rust 1.95 or newer, and uv for the checks.

```sh
make setup    # fetch the test models into tmp/assets, once
make build    # build target/release/e3d
target/release/e3d check tmp/assets/samples/Models/Duck/glTF/Duck.gltf
target/release/e3d draw tmp/assets/samples/Models/BrainStem/glTF/BrainStem.gltf -o tmp/brainstem.png
target/release/e3d tree tmp/assets/samples/Models/CesiumMilkTruck/glTF/CesiumMilkTruck.gltf
make look     # every screen of the program
make test     # the checks
```

`e3d check` says what is wrong with a glTF file, by the names of the Khronos validator. `draw`, `raw`, `at` and `tree` work for a glTF file at rest, also as lines of `e3d run`; colours are a stand-in until light is built. The other commands of [COMMANDS.md](COMMANDS.md) say so while they are not built yet.
