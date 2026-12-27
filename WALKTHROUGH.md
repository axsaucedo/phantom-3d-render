# Walkthrough of e3d

This page leads through everything that `e3d` does, in 22 small steps, each with the command to type and a picture of what it gives. Steps 1 to 20 draw on the processor unless they say `--gpu`, and steps 21 and 22 show the GPU renderer, which needs a Mac. Run every block from the root of your clone. No block needs the one before it.

## What it is

e3d is a 3D engine in the spirit of Godot, for scenes made of glTF models. It checks model files, draws them on the processor or on the GPU, moves them, and runs a small scene tree with scripts. It shows the result in the pane of your terminal, as a picture or as a film. It is for somebody who works in a terminal and wants to see, change and measure a 3D scene without opening an editor. Its answers are checked against the Khronos validator, Blender, Godot, NVIDIA's FLIP and the glTF specification.

## How it is built

![A diagram: a model file goes through src/load and a scene file through src/scene; src/scene hands a pose to src/draw or src/gpu, and either hands pixels to src/show](docs/walkthrough/00-architecture.svg)

*A diagram, made by `docs/walkthrough/diagram.py`. It is the one picture here that no run of e3d gives. The others are made by `docs/walkthrough/render.py`, which types the commands of this page into a pseudo-terminal.*

It is one Rust program. `src/load` reads a model file, names every error and decodes textures. `src/scene` holds the tree of nodes, the animations and the scripts. `src/draw` makes pixels from one pose of that tree, on the processor. `src/gpu` makes the same picture from the same pose through Metal, if you ask with `--gpu`. It never falls back to the other. `src/show` puts the pixels into a pane, a PNG or a film, and the answers into a report or JSON.

All state is in the tree, in the memory of one process. It is gone when the command ends, unless `save` writes it to a scene file. There is deliberately no window, no editor, no server and no use of the network. The program borrows no renderer, no glTF loader and no scene library: `FORBIDDEN.md` lists what it may not use.

## Set up

You need git, Rust 1.90 or newer, and npm for the last command, which also fetches the validator that the checks use. Step 2 needs tmux, step 9 needs ffmpeg, and step 17 needs uv.

```sh
git clone https://github.com/axsaucedo/phantom-render
cd phantom-render
make build
make setup
```

- `make build` makes the program, `target/release/e3d`. It took 38 seconds the first time on an Apple M1 Max, and is quick when nothing has changed.
- `make setup` fetches the public Khronos sample models into `tmp/assets`. It took 4 minutes 53 seconds, loads about 900 MB and fills 2 GB. [CREDITS.md](CREDITS.md) names the models that this page shows.
- To type only `e3d`, run `make install`. It puts the program where cargo puts programs. This page does not need it.

Steps 1 to 3 work without the models. Without them, step 4 ends with one line that names the line of the scene file and says `There is no file ...CesiumMilkTruck.gltf`.

## Feature tour

Paste each block into a terminal that shows pictures, such as Ghostty. The README lists what other terminals give. Files that you make go into `tmp`, which git ignores.

### 1. Watch the scene of the film

This is the scene of the film in the README. It comes with the repository. Leave out `--gpu` where there is no Mac.

```sh
target/release/e3d view examples/deep.scene --gpu
```

The arrow keys turn it, `+` and `-` go closer and further, space stops time, `q` ends it at once, also in the middle of a slow picture. After ten minutes without a key it stops time by itself, and any key makes it go on.

![A pane with a violet jellyfish that swims between two brass rings, over a round floor of hexagons](docs/walkthrough/25-deep.svg)

*`e3d view` after two turns and a pause, 100 columns by 32 rows, in a pseudo-terminal that answers as Ghostty. A rendering of the program's real output, not a photograph of a window.*

- **Right:** the jellyfish swims, the rings turn against each other, and it goes on without a jerk when it repeats after 8 seconds.
- **Broken:** it jerks on a quiet machine, or something stays in the pane after `q`.

### 2. Watch it inside tmux

This starts a tmux of its own, with its own socket and settings. It does not touch a tmux that you have running, and it ends when you press `q`.

```sh
printf '%s\n' 'set -g allow-passthrough on' 'set -g default-terminal tmux-256color' 'set -as terminal-features ",*:RGB"' 'set -g status-style bg=#10081a,fg=#a870ff' 'set -g status-right ""' > tmp/tmux.conf
TMUX= tmux -S tmp/tmux.socket -f tmp/tmux.conf new-session 'target/release/e3d view examples/deep.scene --gpu'
```

![The same jellyfish, with the line of keys and a purple status line of tmux below it](docs/walkthrough/26-tmux.svg)

*The same keys in the real tmux 3.4, 100 columns by 32 rows, in a pseudo-terminal that answers as Ghostty. A rendering of the program's real output, not a photograph of a window.*

- **Right:** the same picture as in step 1, with a line of tmux below it. After `q` both are gone.
- **Broken:** coarse blocks and the word `cells` in the line, or `_Ga=` in the line of tmux.

In your own tmux it needs `set -g allow-passthrough on`. Without that you get coarse blocks. Through ssh the same command sends its pictures through the connection, with fewer a second on a slow line.

### 3. Ask it for help

```sh
target/release/e3d help at
target/release/e3d version
target/release/e3d veiw
```

![The options of e3d at with their defaults, a version, and an error that names e3d help](docs/walkthrough/27-help.svg)

*The three commands, 100 columns. A rendering of the program's real output, not a photograph of a window.*

- **Right:** every option has its default, and an example ends the page. The word with the slip is refused in one line that says where to look. `e3d help` alone lists all commands.
- **Broken:** an option without a default, or an error without a way on.

### 4. Watch a scene in your pane

```sh
target/release/e3d view scenes/street.scene
```

Press the right arrow twice, then space. `+` and `-` go closer and further, space goes on, `q` ends. The truck turns by itself, so your picture shows another side of it than this one.

![A pane with a white truck that carries a yellow duck, a running man beside it, and a purple line of keys at the bottom](docs/walkthrough/01-view.svg)

*`e3d view` after two turns and a pause, 100 columns by 32 rows, in a pseudo-terminal that answers as Ghostty. A rendering of the program's real output, not a photograph of a window.*

- **Right:** the truck turns, the man runs, and the camera glides to its new place and settles. After `q` your pane is as it was.
- **Broken:** the picture jumps or flickers, stays behind after `q`, or a key does nothing.

### 5. Draw a model with textures and metal

```sh
target/release/e3d draw tmp/assets/samples/Models/DamagedHelmet/glTF/DamagedHelmet.gltf -o tmp/helmet.png --eye 1.5,1,2.3 --look 0,0,0
open tmp/helmet.png
```

![A worn pilot's helmet with a dark green visor, scratched metal and glowing signs](docs/walkthrough/02-helmet.png)

*The file that the command writes, 640x400 pixels.*

- **Right:** scratches and dents look deep, the signs on the visor glow, and the metal has highlights.
- **Broken:** a flat grey helmet, holes in the surface, or textures in the wrong place.

### 6. Hold a helmet beside Blender

```sh
target/release/e3d draw tmp/assets/samples/Models/DamagedHelmet/glTF/DamagedHelmet.gltf -o tmp/sun.png --eye 2.0415,1.4497,3.1792 --look 0.1092,0.0006,-0.0412 --fov 45.8366 --size 480x360 --ambient 0 --smooth 8 --background 0.00518,0.00243,0.01033
target/release/e3d compare tmp/sun.png docs/walkthrough/04-helmet-blender.png -o tmp/difference.png
```

| e3d | Blender Cycles | the difference |
|---|---|---|
| ![The helmet in the light of one sun, drawn by e3d](docs/walkthrough/03-helmet.png) | ![The same helmet, drawn by Blender Cycles](docs/walkthrough/04-helmet-blender.png) | ![A dark picture with faint violet lines where the helmet is](docs/walkthrough/05-difference.png) |

*Left and right are the files that the two commands write, 480x360 pixels. The middle one is from Blender 5.2 with Cycles, made by `check/pictures.py` on 27 December 2026 with the same camera and the same sun. The helmet is dark because both have one sun from the camera and no other light. Leave out `--ambient 0` for a brighter one.*

![A report that says different, with a mean of 0.0071 and a largest value of 0.4945](docs/walkthrough/05-compare.svg)

*`e3d compare`, 110 columns. A rendering of the program's real output, not a photograph of a window.*

- **Right:** the mean is 0.0071. 0 is the same picture, 1 is black against white. `make pictures` draws ten models beside Blender in this way. In a run on 25 December 2026 nine of them were below 0.01, and the tenth, a hall with fine textures far away, was at 0.044.
- **Broken:** a mean above 0.01, or large bright areas in the difference.

### 7. Light, and surfaces that let light through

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

### 8. Any moment of an animation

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

### 9. Make a film

```sh
target/release/e3d film scenes/street.scene -o tmp/street.mp4 --seconds 4
open tmp/street.mp4
```

![The truck with the duck turns slowly while the man runs](docs/walkthrough/10-film.gif)

*The film that the command writes, turned into a GIF of 400x250 pixels and 12 pictures a second with ffmpeg. The film itself has 640x400 and 30. It took 6 seconds on one core.*

- **Right:** the truck turns by 80 degrees in 4 seconds, and the man runs without a jerk.
- **Broken:** a still picture, or a jump when the man's animation starts again.

### 10. See what is in a model

```sh
target/release/e3d tree tmp/assets/samples/Models/Fox/glTF/Fox.gltf
```

![A tree of 27 nodes of the fox with their places, and three animations at the end](docs/walkthrough/12-tree.svg)

*`e3d tree`, 90 columns. A rendering of the program's real output, not a photograph of a window.*

- **Right:** 27 nodes, each set in below its parent, with its place in the world. The three names at the end are what `--play` takes.
- **Broken:** missing nodes, or columns that do not line up.

### 11. Ask what is at a pixel

```sh
target/release/e3d at scenes/street.scene 300 105
```

![A report that names the duck on the truck, its distance, place and material](docs/walkthrough/13-at.svg)

*`e3d at`, 90 columns. A rendering of the program's real output, not a photograph of a window.*

- **Right:** it names the duck, which rides on a node of the truck, 8.483 m from the camera. Only the nearest thing counts.
- **Broken:** it names the truck behind the duck, or says that nothing is there.

### 12. Change a scene in a text file

A scene is a text file with one line for each thing. This makes a copy with a strong green lamp and a second duck.

```sh
sed 's/power=18/power=60/; s/color=0.75,0.45,1/color=0.2,1,0.5/; s|\.\./tmp/||' scenes/street.scene > tmp/mine.scene
echo 'add street/duck model file=assets/samples/Models/Duck/glTF/Duck.gltf pos=-1.6,0,2.6 turn=0,30,0 scale=0.5' >> tmp/mine.scene
target/release/e3d draw tmp/mine.scene -o tmp/mine.png
```

![The truck in greenish light, with a second, smaller duck on the ground in front of it](docs/walkthrough/14-scene.png)

*The file that the last command writes, 640x400 pixels.*

- **Right:** the front of the truck is green, and a small duck sits on the left. Open `tmp/mine.scene` in an editor, change a number and draw again. `rm tmp/mine.scene` removes it.
- **Broken:** the old light, or no second duck.

### 13. Change a scene while it runs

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

### 14. Let a node act by itself

Scripts act when their node appears, at every frame and when it leaves. `spin` turns the truck in step 4. `probe` writes down when it is called, and here it also removes its child in the first frame.

```sh
printf '%s\n' 'add world node' 'add world/child node' 'script world/child probe' 'script world probe on=frame do="remove world/child"' 'step 0.04' 'step 0.04' > tmp/script-lines
target/release/e3d run < tmp/script-lines
```

![Six lines of JSON with a log of calls: enter, ready, frame, a removal and exit](docs/walkthrough/17-scripts.svg)

*`e3d run` with two scripts, 100 columns. A rendering of the program's real output, not a photograph of a window.*

- **Right:** `enter` comes before `ready`. In the first step the child is removed, says `exit` and gets no frame. In the second step only `world` is called. This is the order of Godot.
- **Broken:** a `frame` of `world/child` after it is removed.

### 15. Find out what is wrong with a file

```sh
head -c 60000 tmp/assets/samples/Models/Duck/glTF-Binary/Duck.glb > tmp/half.glb
target/release/e3d check tmp/assets/samples/Models/Duck/glTF/Duck.gltf tmp/assets/samples/Models/SheenChair/glTF/SheenChair.gltf tmp/half.glb
```

![A report on three files: one good, one with two warnings, one broken](docs/walkthrough/18-check.svg)

*`e3d check`, 120 columns. A rendering of the program's real output, not a photograph of a window.*

- **Right:** a green, a yellow and a red mark. The warnings name what e3d leaves out, and the error names the byte where the file ends. The names are those of the Khronos validator.
- **Broken:** `tmp/half.glb` counts as good.

### 16. Give it something that cannot work

```sh
head -c 60000 tmp/assets/samples/Models/Duck/glTF-Binary/Duck.glb > tmp/half.glb
target/release/e3d draw tmp/half.glb -o tmp/half.png
target/release/e3d draw tmp/assets/samples/Models/Duck/glTF/Duck.gltf -o tmp/duck.png --camera nobody
```

![Two lines with red marks: the file ends inside a chunk, and no node nobody](docs/walkthrough/19-broken.svg)

*The last two commands, 130 columns. A rendering of the program's real output, not a photograph of a window.*

- **Right:** one line for each that says what to do next, and no `tmp/half.png` or `tmp/duck.png` is written.
- **Broken:** a crash with many lines, or an empty picture.

### 17. Get the numbers behind a picture

```sh
target/release/e3d raw tmp/assets/samples/Models/Duck/glTF/Duck.gltf -o tmp/numbers --show depth,normal,node
uv run -q --no-project --with numpy python -c "import numpy; d = numpy.load('tmp/numbers/depth.npy'); print(d.shape, d[200, 320])"
target/release/e3d at tmp/assets/samples/Models/Duck/glTF/Duck.gltf 320 200
```

![The size of the array and 6.604341, then a report with a distance of 6.604 m](docs/walkthrough/20-raw.svg)

*The second and the third command, 90 columns. A rendering of the program's real output, not a photograph of a window.*

- **Right:** both name the same distance, 6.604. The first time, uv loads numpy from the network. `tmp/numbers` has one file for each word after `--show`, and the names of the nodes.
- **Broken:** two different distances.

### 18. Use it from another program

```sh
target/release/e3d at scenes/street.scene 300 105 | cat
NO_COLOR=1 target/release/e3d check tmp/assets/samples/Models/Duck/glTF/Duck.gltf
```

![Two plain lines of JSON without colours](docs/walkthrough/21-plain.svg)

*Both commands, 120 columns. A rendering of the program's real output, not a photograph of a window.*

- **Right:** plain JSON, one line for each answer, without one colour code. `--json` does the same in a terminal.
- **Broken:** colours, marks or `[38;2;` in a pipe.

### 19. Watch it where there are no pictures

In a terminal that cannot show pictures, such as the Terminal app of macOS, the same command draws with half blocks. Paste it there. To see it in a terminal that can, add ` --pictures cells`:

```sh
target/release/e3d view scenes/street.scene
```

![The truck, the duck and the man in coarse blocks, with the same line of keys](docs/walkthrough/22-halves.svg)

*`e3d view`, 80 columns by 26 rows, in a pseudo-terminal that answers as one without pictures. A rendering of the program's real output, not a photograph of a window.* *It has not been tried in the Terminal app itself.*

- **Right:** a coarse picture that moves and turns with the same keys. The line says `cells`, since the program had to fall back to them. Make the window small: the picture follows, down to one row.
- **Broken:** strange letters in place of the picture, or an error when the window gets small.

### 20. See how fast it is

```sh
time target/release/e3d draw tmp/assets/samples/Models/FlightHelmet/glTF/FlightHelmet.gltf -o tmp/flight.png --threads 1
```

![The name of the picture, and a time of 0.60 seconds](docs/walkthrough/23-time.svg)

*`time e3d draw` in sh, 90 columns. A rendering of the program's real output, not a photograph of a window.* *zsh prints the times in one line.*

- **Right:** about 0.6 to 0.7 seconds for 94,722 triangles on one core, most of it for reading and decoding the textures. The fixed measure of the checks, 100,000 triangles at 640x400, takes about 75 ms of processor time a picture. Its limit is 250 ms.
- **Broken:** several seconds on a quiet machine.

### 21. Draw the same picture on the GPU

```sh
time target/release/e3d draw tmp/assets/samples/Models/DamagedHelmet/glTF/DamagedHelmet.gltf --eye 1.5,1,2.3 --look 0,0,0 --size 1920x1080 -o tmp/one.png --threads 1
time target/release/e3d draw tmp/assets/samples/Models/DamagedHelmet/glTF/DamagedHelmet.gltf --eye 1.5,1,2.3 --look 0,0,0 --size 1920x1080 -o tmp/gpu.png --gpu
target/release/e3d compare tmp/one.png tmp/gpu.png
```

![Two times, 1.11 and 0.33 seconds, then a report with a mean of 0.0000 and a largest value of 0.1212](docs/walkthrough/24-gpu.svg)

*The three commands in sh, 90 columns. A rendering of the program's real output, not a photograph of a window.* *The first picture is drawn by one core, the second by the GPU.*

- **Right:** the mean is 0.0000, so no eye tells the two pictures apart. The report still says "different", since a few pixels at edges are. Here the GPU needs 0.33 seconds and one core 1.11.
- **Broken:** a mean above 0.001, or a GPU that is slower than one core here.

The gain is in the drawing. Reading the file, decoding the textures, starting the GPU and writing the PNG take their time as well. So a small picture is faster without `--gpu`, when all cores draw it. These are milliseconds for the whole command, measured on an Apple M1 Max at a load of about 8. Sponza is the hall of the Khronos samples:

| model and size | one core | all cores | GPU |
|---|---|---|---|
| CesiumMan, 640x400 | 49 | 27 | 67 |
| CesiumMan, 3840x2160 | 852 | 203 | 167 |
| Sponza, 640x400 | 324 | 150 | 280 |
| Sponza, 1920x1080 | 1088 | 268 | 355 |
| Sponza, 3840x2160 | 2995 | 715 | 587 |

Use `--gpu` for `view` in a large pane, for films and for very large pictures. Without a GPU that Metal can use, the command writes nothing and never falls back. This takes the GPU away from one command, so that you can see it:

```sh
sandbox-exec -p '(version 1)(allow default)(deny iokit-open*)' target/release/e3d draw scenes/street.scene -o tmp/none.png --gpu
```

It says `there is no GPU that Metal can use; without --gpu the processor draws the same`, and there is no `tmp/none.png`.

### 22. Watch a large pane on the GPU

Make the pane as large as your screen, then paste:

```sh
target/release/e3d view scenes/street.scene --gpu --size 1920x1080
```

It looks like the picture of step 4, with finer edges, and has the same keys. Without `--size`, `view` draws at most 640x400 pixels and the terminal enlarges them.

- **Right:** it moves evenly at 30 pictures a second. A pseudo-terminal of 1920x1100 pixels counted 30.2, and 23.3 without `--gpu`.
- **Broken:** it jerks on a quiet machine, or it looks other than without `--gpu`.

## Try it on your own things

Start with `check`. This block checks the duck of the samples. Put the path of a model of your own in place of the last word:

```sh
target/release/e3d check tmp/assets/samples/Models/Duck/glTF-Binary/Duck.glb
```

It reads that file and the textures and data files that it names beside it. It writes nothing, so there is nothing to undo. If it is good, look at it with `view`. It hands its pictures to the terminal in memory, through a folder of its own in the temporary folder of the system, and does not write them to the disk. The folder goes when it ends, also when you close the pane. Only `kill -9` leaves it, and the next `view` removes it.

`draw`, `film`, `raw`, `compare -o` and the line `save` write only where you say. They replace a file of that name without asking, so give them a name in `tmp`. Delete the file to undo it. They never overwrite what they have read: `-o` with the name of your model, its textures or its scene is refused in one line, and the file stays as it was. Only `save` in `run` may write onto the scene that you opened. Pictures are PNG and films are mp4, so a name such as `duck.jpg` is refused too.

It has been tried on the sample models of Khronos, on the examples of this repository, on test files, and on scenes made by our checks. It has not been tried on a fresh export from other tools, so a model of yours is news: an issue that says what happened helps. If a file needs an extension that e3d does not know, such as Draco compression, `check` names it in a warning, and `view`, `draw` and the others refuse the file.

## What is not there

- The GPU renderer was tried on one Mac only, with an M1 Max. It works through Metal, so only on a Mac.
- Many see-through surfaces that fill the picture one behind the other are slow on the GPU. In a trial before it was built, 26 took 0.1 seconds at 3840x2160 and 200 took 28 seconds. The sample models have at most 4.
- No shadows, no reflections of surroundings and no light that bounces. Shiny metal looks darker than in other programs.
- No smaller copies of textures (mipmaps), so a fine pattern far away can shimmer in a film.
- No points and lines, no sound, no physics, no window and no editor. A new script is written in Rust and needs a new build.
- **A known fault,** with and without `--gpu`: one thing further away than about 10 million km spoils what is near.
- **A small one in `view`:** while a slow picture is drawn, only `q` and ctrl-c act at once. The other keys and ctrl-z wait until it is done.
- **Another small one:** where see-through surfaces lie in one plane that faces the camera, the first one is not always in front, as `COMMANDS.md` says it is. Only scenes made for the test show it.
- There are limits, so that a broken or huge file cannot take all memory: 1,000,000 nodes, 16384 pixels on a side of a texture, 4 GB of textures in one picture and 24 hours of film. Beyond them you get one line that says so.
- **One check is red, and we know it.** It is "commands as they are typed", with the case "good and bad lines". That expects `add` to fail, because it is older than `add`. The line is valid now, and the check stays red until somebody decides, since nobody here changes a check to make it pass.
- **Only an eye can judge** whether the motion feels smooth in your terminal and whether the whole looks finished. `make look` shows every screen in turn.

## If something looks wrong

The checks are in `check`. One command runs them all:

```sh
make test
```

It needs uv, and Blender, Godot and more for some checks: [CONTRIBUTING.md](CONTRIBUTING.md) has the list. It ends with an error because of the one red check above. Any other red line is news. `make test TOPIC=view` runs one topic, and `make` lists the other commands.

Read [COMMANDS.md](COMMANDS.md) first: it says exactly what every command has to do. [docs/design.md](docs/design.md) says how the parts fit together, and `src/command.rs` is where the code begins.
