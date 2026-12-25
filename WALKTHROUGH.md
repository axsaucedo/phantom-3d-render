# Walkthrough of e3d

This page is for a person who sits at this Mac in a ph pane and wants to try what exists. Steps 1 to 17 show version 1, which draws on the processor. Steps 18 and 19 show the GPU renderer. Every block here works in a new shell in any folder, and needs no block before it. All paths are those of the checkout on this Mac, `renderer-3d`.

## What it is

e3d is a 3D engine in the spirit of Godot, for scenes made of glTF models. It checks model files, draws them on the processor or on the GPU, moves them, and runs a small scene tree with scripts. It shows the result in a ph pane, as a picture or as a film. It is for somebody who works in a terminal and wants to see, change and measure a 3D scene without opening an editor. Its answers are checked against the Khronos validator, Blender, Godot, NVIDIA's FLIP and the glTF specification.

## How it is built

![A diagram: a model file goes through src/load and a scene file through src/scene; src/scene hands a pose to src/draw or src/gpu, and either hands pixels to src/show](docs/walkthrough/00-architecture.svg)

*A diagram, made by `docs/walkthrough/diagram.py`. It is the one picture here that no run of e3d gives.*

It is one Rust program. `src/load` reads a model file, names every error and decodes textures. `src/scene` holds the tree of nodes, the animations and the scripts. `src/draw` makes pixels from one pose of that tree, on the processor. `src/gpu` makes the same picture from the same pose through Metal, if you ask with `--gpu`. It never falls back to the other. `src/show` puts the pixels into a pane, a PNG or a film, and the answers into a report or JSON.

All state is in the tree, in the memory of one process. It is gone when the command ends, unless `save` writes it to a scene file. There is deliberately no window, no editor, no server and no use of the network. The program borrows no renderer, no glTF loader and no scene library: `FORBIDDEN.md` lists what it may not use.

## Set up

You need git, Rust 1.95 or newer, and npm for the first command, which fetches the validator that the checks use. Step 6 needs ffmpeg, and step 14 needs uv.

```sh
make -C renderer-3d setup
make -C renderer-3d build
```

- The first command fetches the public Khronos sample models into `tmp/assets`. This Mac has them already, so it is quick here. The first time it took 4 minutes 53 seconds, loads about 900 MB and fills 2 GB.
- The second one makes the program, `target/release/e3d`. It took 38 seconds the first time, and is quick when nothing has changed.
- On another machine, first run `git clone git@github.com:axsaucedo/renderer-3d.git renderer-3d`, or clone to a folder of your own and put its path in place of this one everywhere.

Without the models, step 1 ends with `There is no file ...CesiumMilkTruck.gltf`. Then run the first command.

## Feature tour

Paste each block into a ph pane. Files that you make go into `tmp`, which git ignores.

### 1. Watch a scene in your pane

```sh
target/release/e3d view scenes/street.scene
```

Press the right arrow twice, then space. `+` and `-` go closer and further, space goes on, `q` ends. The truck turns by itself, so your picture shows another side of it than this one.

![A pane with a white truck that carries a yellow duck, a running man beside it, and a purple line of keys at the bottom](docs/walkthrough/01-view.svg)

*`e3d view` after two turns and a pause, 100 columns by 32 rows, in a pseudo-terminal that says it is a ph pane. A rendering of the program's real output, not a photograph of a window.* *The picture is the one that the program sent. The glow of ph's shader is not in it.*

- **Right:** the truck turns, the man runs, and the camera glides to its new place and settles. After `q` your pane is as it was.
- **Broken:** the picture jumps or flickers, stays behind after `q`, or a key does nothing.

### 2. Draw a model with textures and metal

```sh
target/release/e3d draw tmp/assets/samples/Models/DamagedHelmet/glTF/DamagedHelmet.gltf -o tmp/helmet.png --eye 1.5,1,2.3 --look 0,0,0
open tmp/helmet.png
```

![A worn pilot's helmet with a dark green visor, scratched metal and glowing signs](docs/walkthrough/02-helmet.png)

*The file that the command writes, 640x400 pixels.*

- **Right:** scratches and dents look deep, the signs on the visor glow, and the metal has highlights.
- **Broken:** a flat grey helmet, holes in the surface, or textures in the wrong place.

### 3. Hold a hall beside Blender

```sh
target/release/e3d draw tmp/assets/samples/Models/Sponza/glTF/Sponza.gltf -o tmp/hall.png --eye -8,2,0 --look 5,3,0 --fov 60 --size 480x360 --ambient 0 --smooth 8
target/release/e3d compare tmp/hall.png docs/walkthrough/04-hall-blender.png -o tmp/difference.png
```

| e3d | Blender Cycles | the difference |
|---|---|---|
| ![A stone hall with arches and coloured curtains, drawn by e3d](docs/walkthrough/03-hall.png) | ![The same hall, drawn by Blender Cycles](docs/walkthrough/04-hall-blender.png) | ![A dark picture with thin bright lines along two arches](docs/walkthrough/05-difference.png) |

*Left and right are the files that the two commands write, 480x360 pixels. The middle one is from Blender Cycles, made earlier in this run with the same camera and the same sun. The hall is dark because both have one sun and no other light. Leave out `--ambient 0` for a brighter one.*

![A report that says different, with a mean of 0.0445 and a largest value of 0.7128](docs/walkthrough/05-compare.svg)

*`e3d compare`, 110 columns. A rendering of the program's real output, not a photograph of a window.*

- **Right:** the mean is 0.0445. 0 is the same picture, 1 is black against white. The hall is the furthest from Blender of the ten models tried; the other nine are below 0.01.
- **Broken:** a mean above 0.05, or large bright areas in the difference.

### 4. Light, and surfaces that let light through

```sh
target/release/e3d draw tmp/assets/samples/Models/LightsPunctualLamp/glTF/LightsPunctualLamp.gltf -o tmp/lamp.png
target/release/e3d draw tmp/assets/samples/Models/AlphaBlendModeTest/glTF/AlphaBlendModeTest.gltf -o tmp/see-through.png --eye 0.6,1.6,6.5 --look 0.3,1.1,0
```

| a lamp in the model | see-through and cut-out |
|---|---|
| ![A brass lamp in the shape of a flower, its foot lit by its own bulb](docs/walkthrough/06-lamp.png) | ![Five striped panels on a marble wall: solid, fading, and cut off at three heights](docs/walkthrough/07-see-through.png) |

*The files that the two commands write, 640x400 pixels each.*

- **Right:** the light on the foot comes from the bulb above it. The shade is plain white, because the bulb inside it is brighter than a picture can show. The second panel fades out towards the top, and the last three end at the green arrows.
- **Broken:** a black lamp, or a panel that does not end at its arrow.

### 5. Any moment of an animation

```sh
target/release/e3d draw tmp/assets/samples/Models/Fox/glTF/Fox.gltf -o tmp/fox.png --play Run --time 0.4 --eye 75,60,130 --look 0,38,0
target/release/e3d draw tmp/assets/samples/Models/MorphStressTest/glTF/MorphStressTest.gltf -o tmp/shapes.png --play TheWave --time 0.6 --eye 0.8,2,3.6 --look 0,0.5,0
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
target/release/e3d tree tmp/assets/samples/Models/Fox/glTF/Fox.gltf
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
sed 's/power=18/power=60/; s/color=0.75,0.45,1/color=0.2,1,0.5/; s|\.\./tmp|tmp|' scenes/street.scene > tmp/mine.scene
echo 'add street/duck model file=tmp/assets/samples/Models/Duck/glTF/Duck.gltf pos=-1.6,0,2.6 turn=0,30,0 scale=0.5' >> tmp/mine.scene
target/release/e3d draw tmp/mine.scene -o tmp/mine.png
```

![The truck in greenish light, with a second, smaller duck on the ground in front of it](docs/walkthrough/14-scene.png)

*The file that the last command writes, 640x400 pixels.*

- **Right:** the front of the truck is green, and a small duck sits on the left. Open `tmp/mine.scene` in an editor, change a number and draw again. `rm tmp/mine.scene` removes it.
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

### 12. Find out what is wrong with a file

```sh
head -c 60000 tmp/assets/samples/Models/Duck/glTF-Binary/Duck.glb > tmp/half.glb
target/release/e3d check tmp/assets/samples/Models/Duck/glTF/Duck.gltf tmp/assets/samples/Models/SheenChair/glTF/SheenChair.gltf tmp/half.glb
```

![A report on three files: one good, one with two warnings, one broken](docs/walkthrough/18-check.svg)

*`e3d check`, 120 columns. A rendering of the program's real output, not a photograph of a window.*

- **Right:** a green, a yellow and a red mark. The warnings name what e3d leaves out, and the error names the byte where the file ends. The names are those of the Khronos validator.
- **Broken:** `tmp/half.glb` counts as good.

### 13. Give it something that cannot work

```sh
head -c 60000 tmp/assets/samples/Models/Duck/glTF-Binary/Duck.glb > tmp/half.glb
target/release/e3d draw tmp/half.glb -o tmp/half.png
target/release/e3d draw tmp/assets/samples/Models/Duck/glTF/Duck.gltf -o tmp/duck.png --camera nobody
```

![Two lines with red marks: the file ends inside a chunk, and no node nobody](docs/walkthrough/19-broken.svg)

*The last two commands, 130 columns. A rendering of the program's real output, not a photograph of a window.*

- **Right:** one plain line for each, and no `tmp/half.png` or `tmp/duck.png` is written.
- **Broken:** a crash with many lines, or an empty picture.

### 14. Get the numbers behind a picture

```sh
target/release/e3d raw tmp/assets/samples/Models/Duck/glTF/Duck.gltf -o tmp/numbers --show depth,normal,node
uv run -q --no-project --with numpy python -c "import numpy; d = numpy.load('tmp/numbers/depth.npy'); print(d.shape, d[200, 320])"
target/release/e3d at tmp/assets/samples/Models/Duck/glTF/Duck.gltf 320 200
```

![The size of the array and 6.604341, then a report with a distance of 6.604 m](docs/walkthrough/20-raw.svg)

*The second and the third command, 90 columns. A rendering of the program's real output, not a photograph of a window.*

- **Right:** both name the same distance, 6.604. The first time, uv loads numpy from the network. `tmp/numbers` has one file for each word after `--show`, and the names of the nodes.
- **Broken:** two different distances.

### 15. Use it from another program

```sh
target/release/e3d at scenes/street.scene 300 105 | cat
NO_COLOR=1 target/release/e3d check tmp/assets/samples/Models/Duck/glTF/Duck.gltf
```

![Two plain lines of JSON without colours](docs/walkthrough/21-plain.svg)

*Both commands, 120 columns. A rendering of the program's real output, not a photograph of a window.*

- **Right:** plain JSON, one line for each answer, without one colour code. `--json` does the same in a terminal.
- **Broken:** colours, marks or `[38;2;` in a pipe.

### 16. Watch it where there are no pictures

In a terminal that cannot show pictures, such as the Terminal app of macOS, the same command draws with half blocks. Paste it there:

```sh
target/release/e3d view scenes/street.scene
```

![The truck, the duck and the man in coarse blocks, with the same line of keys](docs/walkthrough/22-halves.svg)

*`e3d view`, 80 columns by 26 rows, in a pseudo-terminal that answers as one without pictures. A rendering of the program's real output, not a photograph of a window.* *It has not been tried in the Terminal app itself.*

- **Right:** a coarse picture that moves and turns with the same keys. Outside ph the line is purple to blue instead of the neon colour. Make the window small: the picture follows, down to one row.
- **Broken:** strange letters in place of the picture, or an error when the window gets small.

### 17. See how fast it is

```sh
time target/release/e3d draw tmp/assets/samples/Models/FlightHelmet/glTF/FlightHelmet.gltf -o tmp/flight.png --threads 1
```

![The name of the picture, and a time of 0.70 seconds](docs/walkthrough/23-time.svg)

*`time e3d draw` in sh, 90 columns. A rendering of the program's real output, not a photograph of a window.* *zsh prints the times in one line.*

- **Right:** about 0.6 to 0.7 seconds for 94,722 triangles on one core, most of it for reading and decoding the textures. The fixed measure of this run, 100,000 triangles at 640x400, takes about 75 ms of processor time a picture. Its limit is 250 ms.
- **Broken:** several seconds on a quiet machine.

### 18. Draw the same picture on the GPU

```sh
time target/release/e3d draw tmp/assets/samples/Models/Sponza/glTF/Sponza.gltf --eye -8,2,0 --look 5,3,0 --fov 60 --size 1920x1080 -o tmp/one.png --threads 1
time target/release/e3d draw tmp/assets/samples/Models/Sponza/glTF/Sponza.gltf --eye -8,2,0 --look 5,3,0 --fov 60 --size 1920x1080 -o tmp/gpu.png --gpu
target/release/e3d compare tmp/one.png tmp/gpu.png
```

![Two times, 4.00 and 1.12 seconds, then a report with a mean of 0.0001 and a largest value of 0.1006](docs/walkthrough/24-gpu.svg)

*The three commands in sh, 90 columns. A rendering of the program's real output, not a photograph of a window.* *The first picture is drawn by one core, the second by the GPU.*

- **Right:** the mean is 0.0001, so no eye tells the two pictures apart. The report still says "different", since a few pixels at edges are. Here the GPU needs 1.1 seconds and one core 4.0. In other runs the GPU took 0.55 to 0.94 seconds.
- **Broken:** a mean above 0.001, or a GPU that is slower than one core here.

The gain is in the drawing. Reading the file, decoding the textures, starting the GPU and writing the PNG take their time as well. So a small picture is faster without `--gpu`, when all cores draw it. These are milliseconds for the whole command, measured on this Mac at a load of about 8:

| model and size | one core | all cores | GPU |
|---|---|---|---|
| CesiumMan, 640x400 | 49 | 27 | 67 |
| CesiumMan, 3840x2160 | 852 | 203 | 167 |
| Sponza, 640x400 | 324 | 150 | 280 |
| Sponza, 1920x1080 | 1088 | 268 | 355 |
| Sponza, 3840x2160 | 2995 | 715 | 587 |

The view counts too: for the hall above, all cores took 0.78 seconds and the GPU 0.55 to 0.94.

Use `--gpu` for `view` in a large pane, for films and for very large pictures. Without a GPU that Metal can use, the command writes nothing and never falls back. This takes the GPU away from one command, so that you can see it:

```sh
sandbox-exec -p '(version 1)(allow default)(deny iokit-open*)' target/release/e3d draw scenes/street.scene -o tmp/none.png --gpu
```

It says `there is no GPU that Metal can use`, and there is no `tmp/none.png`.

### 19. Watch a large pane on the GPU

Make the pane as large as your screen, then paste:

```sh
target/release/e3d view scenes/street.scene --gpu --size 1920x1080
```

It looks like the picture of step 1, with finer edges, and has the same keys. Without `--size`, `view` draws at most 640x400 pixels and the terminal enlarges them.

- **Right:** it moves evenly at 30 pictures a second. A pseudo-terminal of 1920x1100 pixels counted 30.2, and 23.3 without `--gpu`.
- **Broken:** it jerks on a quiet machine, or it looks other than without `--gpu`.

## Try it on your own things

Start with `check`. This block checks the duck of the samples. Put the full path of a model of your own in place of the last word:

```sh
target/release/e3d check tmp/assets/samples/Models/Duck/glTF-Binary/Duck.glb
```

It reads that file and the textures and data files that it names beside it. It writes nothing, so there is nothing to undo. If it is good, look at it with `view`. That writes a few pictures into the temporary folder of the system while it runs and removes them when you press `q`. If you close the pane instead, they stay there, up to 48 MB.

`draw`, `film`, `raw`, `compare -o` and the line `save` write only where you say. They replace a file of that name without asking, so give them a name in `tmp`. Delete the file to undo it. No command changes a model.

It has been tried on the sample models of Khronos, on test files, and on scenes made by our checks. It has never been tried on a model of yours, or on a fresh export from your own tools. If a file needs an extension that e3d does not know, such as Draco compression, `check` names it in a warning, and `view`, `draw` and the others refuse the file.

## What is not there

- The GPU renderer was tried on one Mac only, this one with an M1 Max. It works through Metal, so only on a Mac.
- Many see-through surfaces that fill the picture one behind the other are slow on the GPU. In a trial before it was built, 26 took 0.1 seconds at 3840x2160 and 200 took 28 seconds. The sample models have at most 4.
- No shadows, no reflections of surroundings and no light that bounces. Shiny metal looks darker than in other programs.
- No smaller copies of textures (mipmaps), so a fine pattern far away can shimmer in a film.
- No points and lines, no sound, no physics, no window and no editor. A new script is written in Rust and needs a new build.
- **A known fault:** in a session of `run`, once a picture has failed on a texture that cannot be decoded, every later picture of that session fails, also when the broken model is out of sight. Removing that model with `remove` helps, and so does a new session. With the word `gpu` it does not happen.
- **Four smaller faults,** with and without `--gpu`: one thing further away than about 10 million km spoils what is near. `view` leaves its files behind when its pane is closed. If `view` is stopped from outside, `fg` ends it. On a full disk `draw` leaves an old picture empty, and `film` removes the old film.
- **A small one:** where see-through surfaces lie in one plane that faces the camera, the first one is not always in front, as `COMMANDS.md` says it is. Only scenes made for the test show it.
- **One check is red, and we know it.** It is "commands as they are typed", with the case "good and bad lines". That expects `add` to fail, because it is older than `add`. It waits for your word in `DECISIONS.md`.
- **Only you can judge** whether the neon is right under ph's shader, whether the motion feels smooth in your Ghostty, and whether the whole looks finished. `make -C renderer-3d look` shows every screen in turn.

## If something looks wrong

The checks are in `check`. One command runs them all:

```sh
make -C renderer-3d test
```

It needs uv, and Blender and Godot for some checks. It ends with an error because of the one red check above; any other red line is news. `make -C renderer-3d test TOPIC=view` runs one topic, and `make -C renderer-3d` lists the other commands. For this page the checks were not run again, since the machine is shared.

Read `COMMANDS.md` first: it says exactly what every command has to do. Then read `DECISIONS.md`, which has every choice that was made in your place and how to undo it. `src/main.rs` is where the code begins.
