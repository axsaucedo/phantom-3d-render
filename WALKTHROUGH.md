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

### 1. Watch a scene in your pane

```sh
target/release/e3d view scenes/street.scene
```

Press the right arrow twice, then space. `+` and `-` go closer and further, space goes on, `q` ends.

![A pane with a white truck that carries a yellow duck, a running man beside it, and a purple line of keys at the bottom](docs/walkthrough/01-view.svg)

*`e3d view` after two turns and a pause, 100 columns by 32 rows, in a pseudo-terminal that says it is a ph pane. A rendering of the program's real output, not a photograph of a window.* *The picture is the one that the program sent. The glow of ph's shader is not in it.*

- **Right:** the truck turns, the man runs, and the camera glides to its new place and settles. After `q` your pane is as it was.
- **Broken:** the picture jumps or flickers, stays behind after `q`, or a key does nothing.

### 2. Draw a model with textures and metal

```sh
target/release/e3d draw $S/DamagedHelmet/glTF/DamagedHelmet.gltf -o tmp/helmet.png --eye 1.5,1,2.3 --look 0,0,0
open tmp/helmet.png
```

![A worn pilot's helmet with a blue visor, scratched metal and glowing signs](docs/walkthrough/02-helmet.png)

*The file that the command writes, 640x400 pixels.*

- **Right:** scratches and dents look deep, the signs on the visor glow, and the metal has highlights.
- **Broken:** a flat grey helmet, holes in the surface, or textures in the wrong place.

### 3. Hold a hall beside Blender

```sh
target/release/e3d draw $S/Sponza/glTF/Sponza.gltf -o tmp/hall.png --eye -8,2,0 --look 5,3,0 --fov 60 --size 480x360 --ambient 0 --smooth 8
target/release/e3d compare tmp/hall.png docs/walkthrough/04-hall-blender.png -o tmp/difference.png
```

| e3d | Blender Cycles | the difference |
|---|---|---|
| ![A stone hall with arches and coloured curtains, drawn by e3d](docs/walkthrough/03-hall.png) | ![The same hall, drawn by Blender Cycles](docs/walkthrough/04-hall-blender.png) | ![A dark picture with thin bright lines along two arches](docs/walkthrough/05-difference.png) |

*Left and right are the files that the two commands write, 480x360 pixels. The middle one is from Blender Cycles, made earlier in this run with the same camera and the same sun. The hall is dark because both have one sun and no other light. Leave out `--ambient 0` for a brighter one.*

![A report that says different, with a mean of 0.0445 and a largest value of 0.7128](docs/walkthrough/05-compare.svg)

*`e3d compare`, 90 columns. A rendering of the program's real output, not a photograph of a window.*

- **Right:** the mean is 0.0445. 0 is the same picture, 1 is black against white. The hall is the furthest from Blender of the ten models tried; the other nine are below 0.01.
- **Broken:** a mean above 0.05, or large bright areas in the difference.

### 4. Light, and surfaces that let light through

```sh
target/release/e3d draw $S/LightsPunctualLamp/glTF/LightsPunctualLamp.gltf -o tmp/lamp.png
target/release/e3d draw $S/AlphaBlendModeTest/glTF/AlphaBlendModeTest.gltf -o tmp/see-through.png --eye 0.6,1.6,6.5 --look 0.3,1.1,0
```

| a lamp in the model | see-through and cut-out |
|---|---|
| ![A brass lamp in the shape of a flower, its foot lit by its own bulb](docs/walkthrough/06-lamp.png) | ![Five striped panels on a marble wall: solid, fading, and cut off at three heights](docs/walkthrough/07-see-through.png) |

*The files that the two commands write, 640x400 pixels each.*

- **Right:** the light on the foot comes from the bulb above it. The second panel fades out towards the top, and the last three end at the green arrows.
- **Broken:** a black lamp, or a panel that does not end at its arrow.

### 5. Any moment of an animation

```sh
target/release/e3d draw $S/Fox/glTF/Fox.gltf -o tmp/fox.png --play Run --time 0.4 --eye 75,60,130 --look 0,38,0
target/release/e3d draw $S/MorphStressTest/glTF/MorphStressTest.gltf -o tmp/shapes.png --play TheWave --time 0.6 --eye 0.8,2,3.6 --look 0,0.5,0
```

| bones | shapes that change |
|---|---|
| ![An orange fox in the middle of a leap](docs/walkthrough/08-fox.png) | ![Eight coloured blocks on a board, the left ones stretched high](docs/walkthrough/09-shapes.png) |

*The files that the two commands write, 640x400 pixels each.*

- **Right:** the fox is in one smooth piece in the middle of a stride. The blocks stand in a wave. Another `--time` gives another pose.
- **Broken:** torn or twisted limbs, or the same pose for every time.

### 6. Make a film

```sh
target/release/e3d film scenes/street.scene -o tmp/street.mp4 --seconds 4
open tmp/street.mp4
```

![The truck with the duck turns slowly while the man runs](docs/walkthrough/10-film.gif)

*The film that the command writes, turned into a GIF of 400x250 pixels and 12 pictures a second with ffmpeg. The film itself has 640x400 and 30. It took 6 seconds on one core.*

- **Right:** the truck turns by 80 degrees in 4 seconds, and the man runs without a jerk.
- **Broken:** a still picture, or a jump when the man's animation starts again.
