# renderer-3d

A 3D renderer for glTF scenes, in a terminal pane. It was called `engine-3d` until 2026-12-25: it renders and loads, and is not a game engine. The program is still `e3d`, and the run ids and the design folders keep the old name.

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
target/release/e3d draw scenes/street.scene -o tmp/street.png
target/release/e3d view scenes/street.scene    # in a ph pane: arrow keys turn, q ends
make look     # every screen of the program
make pictures # ten models beside Blender Cycles
make test     # the checks
```

`e3d check` says what is wrong with a glTF file, by the names of the Khronos validator. `draw`, `raw`, `at`, `tree` and `run` take a glTF file or a scene file. `view` shows one in a terminal pane, `film` writes it as an mp4, and `compare` says how far two pictures differ. [COMMANDS.md](COMMANDS.md) has every command.

## Write a scene

A scene file is text with one line for each thing. `scenes/street.scene` is a longer one.

```text
# a duck on a tray, in warm light
add tray node pos=0,1,0
add tray/duck model file=../tmp/assets/samples/Models/Duck/glTF/Duck.gltf
add sun sun turn=-45,30,0 power=3 color=1,0.9,0.8
script tray spin speed=30
```

A path names a node, and its parent has to be there already. Files are found from the folder of the scene file. A scene file can be the `file=` of a model in another one. The first camera in the tree is the one that counts, and some models bring their own, so put yours first.

`e3d run` takes the same lines and more, and answers each in JSON:

```sh
printf '%s\n' 'step 0.5' 'set street/lamp power=40' 'draw tmp/later.png' 'save tmp/later.scene' | target/release/e3d run scenes/street.scene
```

## Write a script

A script is a Rust type in `src/scripts.rs` and a line in `make` there, which gives it its name and reads its keys. This one lets a node hop:

```rust
struct Hop {
    time: f64,
}

impl Script for Hop {
    fn frame(&mut self, me: &mut Me, seconds: f64) {
        self.time += seconds;
        me.ask(&format!("set {} pos=0,{},0", quote(&me.path), (self.time * 3.0).sin().abs()));
    }
}
```

`quote` is in `src/scene/file.rs` and keeps a path with blanks in one word. `enter`, `ready`, `frame` and `exit` come in Godot's order. A script may change `me.place`, its own place, and ask for any line of `e3d run` but `step`. What it asks for runs right after the callback. A line that is refused changes nothing, so no script can break the tree.
