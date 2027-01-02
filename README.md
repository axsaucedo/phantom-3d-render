<h1 align="center"><img src="docs/banner.png" alt="phantom-3d-render: glTF in a terminal pane" width="820"></h1>

A renderer for glTF scenes that shows them in your terminal, as real pixels, and writes pictures, films and the numbers behind each pixel. It is one program, `e3d`, with its own glTF reader, scene tree and two renderers, one for the processor and one for the GPU of a Mac.

![A short film of e3d view in a terminal: a jellyfish of light swims between two brass rings that turn, the camera turns and moves closer with the keys, time stops and goes on, and at the end e3d at says which node is at a pixel.](docs/film.svg)

The film is one real session of `e3d view` in a pseudo-terminal, made by [docs/walkthrough/render.py](docs/walkthrough/render.py). The scene is [examples/deep.scene](examples/deep.scene), which comes with the repository.

## Install

You need [Rust](https://rustup.rs) 1.90 or later, and on a Mac Xcode's command line tools, which bring the linker. It was tested with Rust 1.95.

```sh
cargo install phantom-3d-render --locked
```

The repository is `phantom-3d-render` and the program is `e3d`. If your shell doesn't find `e3d` afterwards, cargo's last line says which folder has to be on your `PATH`. In a clone, `make install` does the same.

It was built and tested on macOS on Apple silicon only. [Platforms](#platforms) says what that means for others.

## The first minute

`e3d view` shows any `.glb` or `.gltf` file that you have. The examples used here come with the repository, so get that first:

```sh
git clone https://github.com/axsaucedo/phantom-3d-render
cd phantom-3d-render
```

```sh
e3d view examples/deep.scene
e3d draw examples/knot.glb -o knot.png
e3d at examples/deep.scene 320 200
```

| Command | What happens |
|---|---|
| `e3d view examples/deep.scene` | the scene of the film. The arrow keys turn it, `+` and `-` move closer and away, space stops time and `q` ends it |
| `e3d draw examples/knot.glb -o knot.png` | writes the picture below, in 640x400 pixels |
| `e3d at examples/deep.scene 320 200` | says what is at a pixel: which node, how far away, which way it faces and what it is made of |
| `e3d help` | lists every command and option |

![A metal knot with scales, in copper, pink and violet light on a dark purple ground](docs/knot.png)

On a Mac, `e3d view examples/deep.scene --gpu` is smoother and can be larger. [WALKTHROUGH.md](WALKTHROUGH.md) shows every feature in 22 steps, with pictures of the real program, and [COMMANDS.md](COMMANDS.md) has every command, option and answer.

## Models to try

![Six models: a robot that waves, a pink flower, three gears, a planet with a ring and a moon, an island in the air with a house, and a metal knot](docs/models.png)

Each is one small file in [examples/](examples), and each line shows it in motion. `--play` names the animation: without it a model stands still.

```sh
e3d view examples/robot.glb --play wave
e3d view examples/flower.glb --play bloom
e3d view examples/gears.glb --play turn
e3d view examples/planet.glb --play turn
e3d view examples/island.glb --play float
e3d view examples/knot.glb --play turn
```

- `robot.glb`: the hand hangs on the arm and the arm on the body, so the hand follows
- `flower.glb`: each petal has two forms, open and closed, and the animation mixes them
- `gears.glb`: three wheels of 24, 16 and 12 teeth that turn each other
- `planet.glb`: a picture wrapped round a ball, and a ring that lets light through
- `island.glb`: flat triangles, with a house, trees and clouds
- `knot.glb`: scales that come from its textures and not from the shape

[examples/make.py](examples/make.py) makes them from formulas. Change one and make it again with `uv run examples/make.py`.

## What works

- Loading glTF 2.0 with textures, metallic-roughness materials, normal maps, see-through surfaces, animations, bones and morph targets, and the extensions `KHR_lights_punctual`, `KHR_materials_unlit` and `KHR_texture_transform`
- `e3d check`, which says what is wrong with a file, with the error codes of the Khronos validator
- `draw`, `film` and `view`, which make pictures, on the processor or with `--gpu` through Metal
- `raw` and `at`, which give the numbers behind a picture, such as depth and normals, and `compare`, which says how different two pictures look
- Scenes as text files with one line for each thing, where a model can hang on a node of another model
- `e3d run`, which changes a scene line by line and answers each line in JSON
- Scripts on nodes, called in the order of Godot

## What is missing on purpose

- Shadows, reflections of the surroundings and light that bounces. Shiny metal looks darker than in other programs. You will miss these first
- Mipmaps, so a fine pattern far away can shimmer in a film
- Points and lines, sound, physics, a window and an editor. This isn't a game engine
- Other formats than glTF, and extensions beyond the three above. A file that requires another one, such as Draco compression, is refused by name
- A script language. A new script is a Rust type and a new build

**Take care:** `draw`, `film`, `raw`, `compare -o` and the line `save` replace a file of the name you give without asking. They never write over a file that they have read, except `save` onto the scene that you opened: it moves the comments to the top, and refuses if the file was changed meanwhile. A scene file can run such lines when it is opened, through a script on a node, and those write only inside the folder of the scene file: [COMMANDS.md](COMMANDS.md#scripts) has the rule. `film` needs ffmpeg. Few people have used it yet: please [open an issue](https://github.com/axsaucedo/phantom-3d-render/issues) when a model of yours looks wrong.

## Where it shows pictures

`view` asks the terminal what it can do. It sends pictures with the [kitty graphics protocol](https://sw.kovidgoyal.net/kitty/graphics-protocol/), as files or through the stream, and falls back to coloured cells: each character of the terminal then shows two dots of colour, one above the other, so the picture is coarse but there.

| Where | What you get | Tried? |
|---|---|---|
| Ghostty 1.4.0 | pictures | yes |
| ph, a terminal multiplexer | pictures | yes |
| tmux 3.4 with `allow-passthrough on` | pictures | yes, in Ghostty: that is the second film, below |
| tmux without passthrough | coloured cells | yes, in the real tmux, with the terminal around it played by a check |
| ssh, from Ghostty | pictures through the stream, fewer a second on a slow line | the stream by a check that plays the terminal, and ssh itself with a test program, to the same machine |
| `screen` 4.00.03 of macOS | cells in 16 colours, coarse | yes, in the real one |
| kitty, WezTerm, iTerm2, VS Code, Zed | pictures if they know the protocol with Unicode placeholders, else cells | no |
| Terminal.app | cells, if it knows 24 bit colours | no |

If yours is wrong, `--pictures file`, `stream` or `cells` chooses by hand. An issue that says what you saw helps.

![A tmux in a Ghostty window. On the left a jellyfish of light swims in a machine of brass rings, and the camera turns and moves closer. On the right is the text file of the scene.](docs/deep.gif)

This second film is a recording of a real Ghostty window with tmux in it, made by [docs/film.py](docs/film.py). On the left runs `e3d view examples/deep.scene --gpu`. On the right is the scene file, and what `e3d at` says about one pixel.

## Platforms

macOS on Apple silicon is where it is built and tested. The program for Linux on x86-64 is cross-compiled there and was never started. Macs with Intel and Linux on ARM are set up in the release workflow and were never built. Windows isn't supported. `--gpu` is Metal, so macOS only.

## How fast

Milliseconds for the whole `draw` command, from reading the file to writing the PNG, on an Apple M1 Max with 10 cores, with 2 x 2 points for each pixel:

| Model | Size | `--gpu` | 1 thread | 8 threads |
|---|---|---|---|---|
| DamagedHelmet | 640x400 | 150 | 203 | 137 |
| DamagedHelmet | 1920x1080 | 215 | 664 | 236 |
| DamagedHelmet | 3840x2160 | 385 | 2209 | 595 |
| Sponza | 640x400 | 280 | 324 | 150 |
| Sponza | 1920x1080 | 355 | 1088 | 268 |
| Sponza | 3840x2160 | 587 | 2995 | 715 |

For a single picture up to 1920x1080 the GPU isn't faster than all cores, since starting it, decoding textures and writing the PNG take most of the time. It pays off in `view` and `film`, where it starts once. `view --gpu` shows the 30 pictures a second that it asks for at 1920x1080, and `film --gpu` writes 52 to 65 a second at that size, ffmpeg included.

At 640x400 a picture of `view` takes 2.7 to 5.8 ms of processor time with `--gpu`, and 38 to 125 ms without, depending on the scene and on what else the machine does. `view` writes no pictures to the disk: the terminal reads them from memory. At rest it uses no measurable processor time.

## Write a scene

A scene file has one line for each thing. [examples/deep.scene](examples/deep.scene) is the one in the film.

```text
# a knot that turns, in warm light
add middle node pos=0,1,0
add middle/knot model file=examples/knot.glb
add sun sun turn=-45,30,0 power=3 color=1,0.9,0.8
script middle spin speed=30
```

What can be added is a `node`, `model`, `sun`, `lamp`, `spot` or `camera`: [COMMANDS.md](COMMANDS.md#run-and-scene-files) has all lines and their keys. A path names a node, and its parent has to be there already. Files are found from the folder of the scene file, so this one belongs at the top of the repository. Saved there as `my.scene` it is shown by `e3d view my.scene` and drawn by `e3d draw my.scene -o my.png`. A scene file can be the `file=` of a model in another one.

## Use it from a program

`e3d run` takes the same lines and more, one at a time on its standard input, and answers each in one line of JSON. So any language can build, change and ask about a scene, with nothing to import. Save this one as `talk.py` at the top of the repository and run `python3 talk.py`. It needs `e3d` installed:

```python
import json, subprocess

talk = subprocess.Popen(["e3d", "run", "examples/deep.scene"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

def ask(line=None):
    if line:
        talk.stdin.write(line + "\n")
        talk.stdin.flush()
    return json.loads(talk.stdout.readline())

print("open ", ask())
print("add  ", ask("add deep/extra lamp pos=-3,1,2 power=40 color=0.3,0.6,1"))
print("slip ", ask("set deep/extr power=90"))
print("save ", ask("save mine.scene"))
print("step ", ask("step 1"))
print("draw ", ask("draw later.png"))
print("at   ", ask("at 320 200")["node"])
```

```text
open  {'ok': True}
add   {'ok': True}
slip  {'error': 'no node deep/extr'}
save  {'ok': True}
step  {'ok': True, 'time': 1}
draw  {'ok': True}
at    deep/jelly/veil skin0
```

A line that is wrong changes nothing, and the session goes on. Time passes only with `step`, so the same lines give the same answers each time.

## Write a script

A script is a Rust type in `src/scripts.rs` and a line in the function `make` of that file, which gives it its name and reads its keys. This one lets a node hop:

```rust
use crate::scene::file::quote;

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

And this is its line in `make`, beside `"spin"`:

```rust
"hop" => Ok(Box::new(Hop { time: 0.0 })),
```

After `make build`, `script middle hop` in a scene file puts it on a node. `quote` keeps a path with blanks in one word. `enter`, `ready`, `frame` and `exit` come in Godot's order. A script may change `me.place`, its own place, and ask for any line of `e3d run` but `step`. A line that is refused changes nothing.

## How it is checked

The checks run the program from outside and ask other programs or the specification what is right:

- **Khronos glTF Validator:** which errors a file has, and where.
- **Blender 5.2:** what each ray hits on 98 models, and with Cycles each term of the light.
- **Godot 4.3:** transforms, and the order in which nodes enter, get ready and leave.
- **The glTF specification:** its formulas, written in Python apart from the renderer, for what the others can't show or get wrong.
- **NVIDIA's FLIP and ffmpeg:** comparing pictures, and films.

The renderer for the GPU is held against the one for the processor, sample by sample. Checks that rest only on our own rules are counted apart, and `make test` prints how many there are of each kind.

- `make test` has 185 groups of checks. In the full run on 27 December 2026 there were 182, and all of them passed. The ones about speed and pace need a normal priority: at a low one they fail whatever the program does.
- `make holdout` has 3,296 cases, written apart from the code. On the same night all but one passed. That one wants no picture of a film to be later than 100 ms, on a machine that did other work too. Run again alone it passed three times out of three.
- The full run needs a Mac with Blender, Godot, ffmpeg, Node and about 2 GB of test files that `make setup` fetches. [CONTRIBUTING.md](CONTRIBUTING.md) has the list, and says which checks need nothing but the clone.
- Ten models drawn beside Blender Cycles, with one sun, no shadows and no light that bounces, differ by a mean FLIP below 0.01 in nine cases. The tenth, a hall with fine textures far away, differs by 0.044. `make pictures` makes the page with all of them.
- `make faults` plants one fault at a time in the program and shows that some check notices each. In its last full run all 151 were noticed.

```sh
git clone https://github.com/axsaucedo/phantom-3d-render
cd phantom-3d-render
make build
make lint
make test TOPIC="command examples speed"    # needs uv, ffmpeg and the Rust target x86_64-unknown-linux-musl, and no download of models
make setup && make test                     # everything, see CONTRIBUTING.md
make test-all                               # these and the holdouts, with one count: before a merge, with make lint
```

## Others that do this

This isn't the first 3D in a terminal. None of the programs below was run for this comparison. It comes from their pages and code as of 25 December 2026, so tell us if something is wrong.

- [dcat](https://github.com/Murat65536/dcat) opens many formats besides glTF, also shows pictures by sixel, aims at 60 pictures a second and plays skeletal animations. Its shading isn't metallic-roughness.
- [Console-Renderer](https://github.com/Rycbartbad/Console-Renderer) has what is missing here: light from the surroundings, shadows and ambient occlusion, and sixel. We found no glTF animation in its loader.
- [rasterminal](https://github.com/PavolUlicny/rasterminal) draws on the processor too, and also knows sixel. It shades with Blinn-Phong and has no animation.
- [glass](https://github.com/newjordan/glass) and [Ratty](https://github.com/orhun/ratty) are terminals themselves that show 3D models inline, so they don't depend on what another terminal can do. This one runs in the terminal you have.
- [trophy](https://github.com/taigrr/trophy) and [tty-3d](https://github.com/nirholas/tty-3d) draw with characters, so they work in more terminals, with less detail.

What we didn't find elsewhere is metallic-roughness materials together with skeletal animation in an ordinary terminal, and a comparison with Blender Cycles, Godot and the specification.

## License

[Apache-2.0](LICENSE). The code and the models in `examples/` are part of this project, and [NOTICE](NOTICE) says what comes from where. The pictures of other models show Khronos sample models, which are not in this repository: [CREDITS.md](CREDITS.md) names each with its author and licence. The archives that `make dist` packs also have a `THIRD-PARTY.txt` with the notices of all crates in the program.

[CONTRIBUTING.md](CONTRIBUTING.md) says how to build and check it, and [adrs/README.md](adrs/README.md) how it works.
