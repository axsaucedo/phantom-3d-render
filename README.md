# renderer-3d

`e3d` renders glTF scenes in your terminal, as real pixels, and writes pictures, films and numbers.

![A tmux in a Ghostty window. On the left a jellyfish of light swims in a machine of brass rings, and the camera turns and moves closer. On the right is the text file of the scene.](docs/deep.gif)

This is a recording of a real Ghostty window with tmux in it, made by [docs/film.py](docs/film.py). On the left runs `e3d view examples/deep.scene --gpu`, with a scene that a script in this repository makes. On the right is the scene file, and what `e3d at` says about one pixel.

## Install

It needs Rust 1.90 or newer, and on a Mac Xcode's command line tools, which bring the linker.

```sh
cargo install --locked --git https://github.com/axsaucedo/renderer-3d e3d
```

The repository is `renderer-3d`, the program is `e3d`, and `gltfpane` is a second name of the same program that is installed with it. If your shell doesn't find `e3d` afterwards, cargo's last line says which folder has to be on your `PATH`.

Building took 48 seconds on an Apple M1 Max with two jobs at a time, without downloading the crates. On a busy machine it can take a few minutes.

## First result

`e3d view` shows any `.glb` or `.gltf` file that you have. The examples used here come with the repository, so get that first:

```sh
git clone https://github.com/axsaucedo/renderer-3d
cd renderer-3d
```

```sh
e3d view examples/deep.scene
e3d draw examples/knot.glb -o knot.png
e3d at examples/deep.scene 320 200
```

The first one is the scene of the film: the arrow keys turn it, `+` and `-` move closer and away, space stops time and `q` ends it. The last one says what is at a pixel: which node, how far away, which way it faces and what it is made of. The second one gives this, in 640x400 pixels:

![A metal knot with scales, in copper, pink and violet light on a dark purple ground](docs/knot.png)

On a Mac, `e3d view examples/deep.scene --gpu` is smoother and can be larger. That is how the film above was made.

## What it does, and what it doesn't

- It loads glTF 2.0 with textures, metallic-roughness materials, normal maps, see-through surfaces, animations, bones and morph targets, and the extensions `KHR_lights_punctual`, `KHR_materials_unlit` and `KHR_texture_transform`.
- `e3d check` says what is wrong with a file, with the error codes of the Khronos validator.
- `draw`, `film` and `view` make pictures. `raw` and `at` give the numbers behind them, such as depth and normals. `compare` says how different two pictures look.
- A scene can be a text file, and `e3d run` changes it line by line and answers in JSON.

There are no shadows, no reflections of the surroundings, no mipmaps, and no points or lines. A file that requires another extension, such as Draco compression, is refused by name. It reads glTF only. `film` needs ffmpeg. The scene file is for putting models together, and this isn't a game engine.

[COMMANDS.md](COMMANDS.md) has every command, option and answer.

## Where it shows pictures

`view` asks the terminal what it can do. It sends pictures with the [kitty graphics protocol](https://sw.kovidgoyal.net/kitty/graphics-protocol/), as files or through the stream, and falls back to coloured cells: each character of the terminal then shows two dots of colour, one above the other, so the picture is coarse but there.

| Where | What you get | Tried? |
|---|---|---|
| Ghostty 1.4.0 | pictures | yes |
| ph, a terminal multiplexer | pictures | yes |
| tmux 3.4 with `allow-passthrough on` | pictures | yes, in Ghostty: that is the film above |
| tmux without passthrough | coloured cells | yes, in the real tmux, with the terminal around it played by a check |
| ssh, from Ghostty | pictures through the stream, fewer a second on a slow line | the stream by a check that plays the terminal, and ssh itself with a test program, to the same machine |
| `screen` 4.00.03 of macOS | cells in 16 colours, coarse | yes, in the real one |
| kitty, WezTerm, iTerm2, VS Code, Zed | pictures if they know the protocol with Unicode placeholders, else cells | no |
| Terminal.app | cells, if it knows 24 bit colours | no |

If yours is wrong, `--pictures file`, `stream` or `cells` chooses by hand. An issue that says what you saw helps.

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

## How it is checked

The checks run the program from outside and ask other programs or the specification what is right:

- **Khronos glTF Validator:** which errors a file has, and where.
- **Blender 5.2:** what each ray hits on 98 models, and with Cycles each term of the light.
- **Godot 4.3:** transforms, and the order in which nodes enter, get ready and leave.
- **The glTF specification:** its formulas, written in Python apart from the renderer, for what the others can't show or get wrong.
- **NVIDIA's FLIP and ffmpeg:** comparing pictures, and films.

The renderer for the GPU is held against the one for the processor, sample by sample. Checks that rest only on our own rules are counted apart, and `make test` prints how many there are of each kind.

Ten models drawn beside Blender Cycles, with one sun, no shadows and no light that bounces, differ by a mean FLIP below 0.01 in nine cases. The tenth, Sponza, differs by 0.044. `make pictures` makes the page with all of them.

One check is red, and the other 175 pass. Those about speed need a quiet machine: in the last full run, at low priority on a busy one, four failed, and passed when they ran again alone. The red one expects the line `add a node` to be refused, and was written before `add` existed. The line is valid now. The rule here is that nobody changes a check to make it pass, so it stays red until somebody decides.

## Others that do this

This isn't the first 3D in a terminal. None of the programs below was run for this comparison. It comes from their pages and code as of 25 December 2026, so tell us if something is wrong.

- [dcat](https://github.com/Murat65536/dcat) opens many formats besides glTF, also shows pictures by sixel, aims at 60 pictures a second and plays skeletal animations. Its shading isn't metallic-roughness.
- [Console-Renderer](https://github.com/Rycbartbad/Console-Renderer) has what is missing here: light from the surroundings, shadows and ambient occlusion, and sixel. We found no glTF animation in its loader.
- [rasterminal](https://github.com/PavolUlicny/rasterminal) draws on the processor too, and also knows sixel. It shades with Blinn-Phong and has no animation.
- [glass](https://github.com/newjordan/glass) and [Ratty](https://github.com/orhun/ratty) are terminals themselves that show 3D models inline, so they don't depend on what another terminal can do. This one runs in the terminal you have.
- [trophy](https://github.com/taigrr/trophy) and [tty-3d](https://github.com/nirholas/tty-3d) draw with characters, so they work in more terminals, with less detail.

What we didn't find elsewhere is metallic-roughness materials together with skeletal animation in an ordinary terminal, and a comparison with Blender Cycles, Godot and the specification.

## Write a scene

A scene file has one line for each thing. [examples/deep.scene](examples/deep.scene) is the one in the film.

```text
# a knot that turns, in warm light
add middle node pos=0,1,0
add middle/knot model file=examples/knot.glb
add sun sun turn=-45,30,0 power=3 color=1,0.9,0.8
script middle spin speed=30
```

A path names a node, and its parent has to be there already. Files are found from the folder of the scene file, so this one belongs at the top of the repository. A scene file can be the `file=` of a model in another one.

`e3d run` takes the same lines and more, and answers each in JSON:

```sh
printf '%s\n' 'step 0.5' 'set deep/warm power=200' 'draw later.png' | e3d run examples/deep.scene
```

## Write a script

A script is a Rust type in `src/scripts.rs` and a line in `make` there, which gives it its name and reads its keys. This one lets a node hop:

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

## Contributing and licence

[CONTRIBUTING.md](CONTRIBUTING.md) says how to build and check it, and [docs/design.md](docs/design.md) how it works.

The code and the models in `examples/` are under [Apache-2.0](LICENSE), and [NOTICE](NOTICE) says what comes from where. The archives that `make dist` packs also have a `THIRD-PARTY.txt` with the notices of all crates in the program. The Khronos sample models that some checks use are not in this repository. Each has a licence of its own, and [CREDITS.md](CREDITS.md) names those that the pictures here show.

AI agents wrote the code, the checks and these pages in an autonomous run, directed by a person.
