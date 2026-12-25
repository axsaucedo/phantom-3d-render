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

### 7. See what is in a model

```sh
target/release/e3d tree $S/Fox/glTF/Fox.gltf
```

![A tree of 27 nodes of the fox with their places, and three animations at the end](docs/walkthrough/12-tree.svg)

*`e3d tree`, 90 columns. A rendering of the program's real output, not a photograph of a window.*

- **Right:** 27 nodes, each set in below its parent, with its place in the world. The three names at the end are what `--play` takes.
- **Broken:** missing nodes, or columns that do not line up.

### 8. Ask what is at a pixel

```sh
target/release/e3d at scenes/street.scene 300 105
```

![A report that names the duck on the truck, its distance, place and material](docs/walkthrough/13-at.svg)

*`e3d at`, 90 columns. A rendering of the program's real output, not a photograph of a window.*

- **Right:** it names the duck, which rides on a node of the truck, 8.483 m from the camera. Only the nearest thing counts.
- **Broken:** it names the truck behind the duck, or says that nothing is there.

### 9. Change a scene in a text file

A scene is a text file with one line for each thing. This makes a copy with a strong green lamp and a second duck.

```sh
sed 's/power=18/power=60/; s/color=0.75,0.45,1/color=0.2,1,0.5/' scenes/street.scene > scenes/mine.scene
echo 'add street/duck model file=../tmp/assets/samples/Models/Duck/glTF/Duck.gltf pos=-1.6,0,2.6 turn=0,30,0 scale=0.5' >> scenes/mine.scene
target/release/e3d draw scenes/mine.scene -o tmp/mine.png
```

![The truck in greenish light, with a second, smaller duck on the ground in front of it](docs/walkthrough/14-scene.png)

*The file that the last command writes, 640x400 pixels.*

- **Right:** the front of the truck is green, and a small duck sits on the left. Open `scenes/mine.scene` in an editor, change a number and draw again. `rm scenes/mine.scene` removes it.
- **Broken:** the old light, or no second duck.

### 10. Change a scene while it runs

`e3d run` takes one line at a time and answers each one.

```sh
printf '%s\n' 'step 0.5' 'set street/lamp power=60 color=1,0.3,0.5' 'remove street/truck/Yup2Zup/Cesium_Milk_Truck/duck' 'draw tmp/later.png' 'set street/nobody pos=0,0,0' > tmp/lines
target/release/e3d run scenes/street.scene < tmp/lines
```

![Six lines of JSON: five say ok, the last one says no node street/nobody](docs/walkthrough/15-run.svg)

*`e3d run`, 90 columns. Its answers are always JSON. A rendering of the program's real output, not a photograph of a window.*

![The truck without its duck, in pink light](docs/walkthrough/16-later.png)

*`tmp/later.png`, which the fourth line writes, 640x400 pixels.*

- **Right:** the first answer is for opening the scene, then comes one for each line. In the picture the duck is gone, the light is pink, and the man has moved on by half a second. The last line is a mistake on purpose: it changes nothing.
- **Broken:** the session ends at the mistake, or the duck is still there.

### 11. Let a node act by itself

Scripts act when their node appears, at every frame and when it leaves. `spin` turns the truck in step 1. `probe` writes down when it is called, and here it also removes its child in the first frame.

```sh
printf '%s\n' 'add world node' 'add world/child node' 'script world/child probe' 'script world probe on=frame do="remove world/child"' 'step 0.04' 'step 0.04' > tmp/script-lines
target/release/e3d run < tmp/script-lines
```

![Six lines of JSON with a log of calls: enter, ready, frame, a removal and exit](docs/walkthrough/17-scripts.svg)

*`e3d run` with two scripts, 100 columns. A rendering of the program's real output, not a photograph of a window.*

- **Right:** `enter` comes before `ready`. In the first step the child is removed, says `exit` and gets no frame. In the second step only `world` is called. This is the order of Godot.
- **Broken:** a `frame` of `world/child` after it is removed.
