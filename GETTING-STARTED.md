# Getting started with e3d

**A fresh reader who built nothing here last got through this guide on 2026-12-26,** every command, in a clean state. It saw the pictures that `view` sends in a ph of its own, through a script that played the window. It could not see a real Ghostty window, whether the motion feels smooth, the windows that `open` brings up, ssh, a model from outside, or the checks that section 6 speaks of.

1. [What it is](#1-what-it-is)
2. [How it fits together](#2-how-it-fits-together)
3. [Get started](#3-get-started)
4. [Features, one by one](#4-features-one-by-one)
5. [Decisions made without you](#5-decisions-made-without-you)
6. [Known limits, and what nobody verified](#6-known-limits-and-what-nobody-verified)
7. [Where to read more](#7-where-to-read-more)

## 1. What it is

`e3d` is a program for the terminal that draws 3D scenes as real pixels, right in the pane where you type. It reads glTF, the common file format for 3D models (`.gltf` and `.glb`), plays the animations in it, and lets you put models and lamps together in a small text file. It can also write a PNG, a film, or the plain numbers behind a picture, and its answers are checked against Blender, Godot and the official glTF validator.

![A window with a jellyfish of light between brass rings on the left, and the text file of that scene on the right](docs/guide/window.png)

*A real Ghostty window with tmux in it. On the left `e3d view` runs, on the right is the text file it draws. The same [as a moving recording](docs/deep.gif).*

## 2. How it fits together

A file goes in on the left, pixels or numbers come out on the right.

```text
  model.glb ───► load ─────────► scene ─────────► draw ─────────► show ───► your terminal
  a 3D model     finds every     a tree of        the processor   │         a PNG
                 error, reads    parts, moved     makes pixels    │         an mp4 film
                 the shapes      by animations                    │         a report, or JSON
                     ▲           and scripts ───► gpu ────────────┘
                     │              ▲             the same picture,
  my.scene ──────────┼──────────────┤             if you say --gpu
  a text file that   │              │
  names models ──────┘              └──── lines typed into "e3d run"
  and lamps
```

Each word in the middle is a folder in `src/`. There are two renderers on purpose: `draw` is the slow and exact one, and `gpu` is held against it, sample by sample. Nothing stays after a command ends, there is no server, and the program never uses the network.

What happens when you type `e3d view`:

```text
  you                e3d                                   your terminal
   │                  │                                         │
   │ e3d view ...     │  who are you, can you show pictures?    │
   ├─────────────────►├────────────────────────────────────────►│
   │                  │  yes, from memory / yes, as data / no   │
   │                  │◄────────────────────────────────────────┤
   │                  │                                         │
   │                  │  picture 1, 2, 3 ...   30 a second      │
   │                  ├────────────────────────────────────────►│
   │                  │  got it                                 │
   │                  │◄────────────────────────────────────────┤  slow answers, fewer pictures
   │ arrow key        │                                         │
   ├─────────────────►│  the camera glides there in 0.2 s       │
   │ q                ├────────────────────────────────────────►│
   ├─────────────────►│  the pane is as it was before           │
   │                  ├────────────────────────────────────────►│
```

"From memory" means that e3d puts each picture under a file name in the temporary folder, but in memory that both programs share, so nothing is written to the disk itself. That works on one Mac. "As data" means that the picture goes through the connection, which also works over ssh. For each picture the terminal answers that it has it, so a slow one gets fewer pictures and never old ones.

## 3. Get started

**What must be there:** this Mac and Rust, which it has. Use a pane of Ghostty or ph, about 100 columns wide or more. Every command here has its full path, so it works from any folder.

**Build it.** About 40 seconds the first time, and no word when all went well.

```sh
make -C renderer-3d build
```

**Look at it.** The picture comes at once.

```sh
target/release/e3d view examples/deep.scene --gpu
```

You see the jellyfish of the picture above. It swims, and the rings turn round it. The line at the bottom names the keys:

| Key | What it does |
|---|---|
| arrows | turn the scene |
| `+` `-` | closer, further |
| space | stop time, and go on |
| `q` | end; your pane is as it was |

**Write a picture.** Less than a second.

```sh
target/release/e3d draw examples/knot.glb -o tmp/knot.png
open tmp/knot.png
```

```text
  ● tmp/knot.png 640x400
```

![A metal knot with scales, copper on one side and pink on the other](docs/guide/knot.png)

That is all it takes. Files that this guide makes go into `tmp`, which git ignores.

## 4. Features, one by one

### Watch a model of your own

One command for any `.glb` or `.gltf` file. Put the path of your file in place of the last word.

```sh
target/release/e3d view examples/knot.glb
```

You see the knot, seen so that all of it fits. A model with lamps in it uses those; one without gets a sun. It stands still, since a model plays an animation only if you name it. This one has one called `turn`:

```sh
target/release/e3d view examples/knot.glb --play turn
```

*Checked: run by a fresh agent on 2026-12-26. Nobody has tried a model of yours.*

### Build a scene from a text file

A scene has one line for each thing. `node` is an empty holder that other things hang on, and the names with `/` say what hangs on what. `pos` is a place in metres (right, up, towards you), `power` the brightness in candela, where a candle has 1, and `speed` is in degrees a second. This writes a scene and draws it.

```sh
cat > tmp/mine.scene <<'END'
add room node
add room/knot model file=examples/knot.glb
add room/lamp lamp pos=2,2,3 power=80 color=1,0.3,0.7
add room/left lamp pos=-3,1,2 power=40 color=0.3,0.6,1
script room/knot spin speed=40
END
target/release/e3d draw tmp/mine.scene -o tmp/mine.png
open tmp/mine.png
```

```text
  ● tmp/mine.png 640x400
```

You see the knot in red and pink light, the left one of the two pictures under the next heading. Open `tmp/mine.scene` in an editor, change a `color` (red, green, blue from 0 to 1) or a `power`, and draw again. This shows it spinning in the pane:

```sh
target/release/e3d view tmp/mine.scene
```

*Checked: run by a fresh agent on 2026-12-26.*

### Change a scene while it runs

`e3d run` keeps a scene open, takes one line at a time and answers each one. This is the part made for programs and agents: they can build, change, look and measure without starting again. It uses the scene of the heading above, so if you changed numbers there, your colours differ from the picture here.

```sh
cat > tmp/changes.txt <<'END'
step 0.5
set room/lamp color=0.2,1,0.4
draw tmp/changed.png
at 260 100
set room/nobody pos=0,0,0
END
target/release/e3d run tmp/mine.scene < tmp/changes.txt
open tmp/changed.png
```

```text
{"ok":true}
{"ok":true,"time":0.5}
{"ok":true}
{"ok":true}
{"x":260,"y":100,"node":"room/knot/knot","distance":4.2764964,"position":[-0.38043392,0.9310836,0.31764618],"face":[0.66090137,0.28017598,0.69621176],"normal":[0.529727,0.37790778,0.7593254],"material":"Copper"}
{"error":"no node room/nobody"}
```

The first answer is for opening the scene, then comes one for each line: half a second passes, the lamp turns green, a picture is written, a pixel is asked for. The last line is a mistake on purpose. It changes nothing, and the session goes on.

![The knot twice: red and pink on the left, and on the right turned a little and lit in yellow and green](docs/guide/light.png)

*Left `mine.png`, right `changed.png`. The knot has lamps of its own too, so the green light mixes with red.*

*Checked: run by a fresh agent on 2026-12-26.*

### Let parts act by themselves

A script is a small behaviour that sits on one part of the scene. `spin` turns its part, as above. `probe` writes down when it is called, which shows the order of things. With `on=frame do="..."` it also carries out that line, once, in its first frame.

```text
  a part appears            each frame                    a part leaves
  ┌───────┐   ┌───────┐     ┌──────────────┐ ┌───────┐    ┌──────┐
  │ enter ├──►│ ready ├────►│ animations   ├►│ frame ├───►│ exit │
  └───────┘   └───────┘     │ move first   │ └───┬───┘    └──────┘
                            └──────▲───────┘     │
                                   └─────────────┘
```

```sh
cat > tmp/calls.txt <<'END'
add world node
add world/child node
script world/child probe
script world probe on=frame do="remove world/child"
step 0.04
step 0.04
END
target/release/e3d run < tmp/calls.txt
```

```text
{"ok":true}
{"ok":true}
{"ok":true,"log":[{"call":"enter","path":"world/child"},{"call":"ready","path":"world/child"}]}
{"ok":true,"log":[{"call":"enter","path":"world"},{"call":"ready","path":"world"}]}
{"ok":true,"time":0.04,"log":[{"call":"frame","path":"world"},{"path":"world","do":"remove world/child","ok":true},{"call":"exit","path":"world/child"}]}
{"ok":true,"time":0.08,"log":[{"call":"frame","path":"world"}]}
```

In the first frame `world` removes its child. The child says `exit` and gets no frame any more. This is the order that Godot, the game engine, uses. These two are all the scripts there are; a new one is a few lines of Rust and a new build.

*Checked: run by a fresh agent on 2026-12-26. The order is compared with Godot by `make test`.*

### Make a film

Needs ffmpeg, which this Mac has. About 4 seconds for 4 seconds of film.

```sh
target/release/e3d film examples/deep.scene -o tmp/deep.mp4 --seconds 4 --size 1280x800 --gpu
open tmp/deep.mp4
```

A bar counts the pictures, and then:

```text
  ● tmp/deep.mp4 1280x800 120 pictures 4.00 s
```

![One picture of the film: the jellyfish between the rings, over the round floor](docs/guide/film.png)

*Checked: run by a fresh agent on 2026-12-26.*

### Use the graphics chip

`--gpu` works with `draw`, `film`, `view`, `raw` and `at`, and gives the same picture. This draws one large picture of a stone hall twice, first with one core of the processor and then with the GPU, and compares them. It needs the sample models, which are on this Mac; elsewhere `make setup` fetches 900 MB.

```sh
time target/release/e3d draw tmp/assets/samples/Models/Sponza/glTF/Sponza.gltf --eye -8,2,0 --look 5,3,0 --fov 60 --size 3840x2160 -o tmp/one.png --threads 1
time target/release/e3d draw tmp/assets/samples/Models/Sponza/glTF/Sponza.gltf --eye -8,2,0 --look 5,3,0 --fov 60 --size 3840x2160 -o tmp/gpu.png --gpu
target/release/e3d compare tmp/one.png tmp/gpu.png
```

The first takes about 13 seconds, the second under 2. zsh prints the times in one line, and the seconds are the number before `total`. The comparison ends the output:

```text
   e3d compare  ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━ 3840x2160

  ▲ different
  first   tmp/one.png
  second  tmp/gpu.png

  mean    0.0001 ────────────────────────────────────────────────────────────────────────────────
  largest 0.1163 ━━━━━━━━━───────────────────────────────────────────────────────────────────────
```

The scale goes from 0, the same picture, to 1, black against white. "Different" only means that not every pixel is the same; at 0.0001 no eye sees it.

When it pays off: `view` in a large pane, films, and very large pictures. For one small picture, all cores without `--gpu` are as fast.

*Checked: run by a fresh agent on 2026-12-26.*

### Hold it against Blender

How do we know that a picture is right? The same model, camera and sun go through Blender Cycles, a renderer that films are made with, and `compare` says how far apart the two are. The picture by Blender is in the repository.

```sh
target/release/e3d draw tmp/assets/samples/Models/Sponza/glTF/Sponza.gltf -o tmp/hall.png --eye -8,2,0 --look 5,3,0 --fov 60 --size 480x360 --ambient 0 --smooth 8
target/release/e3d compare tmp/hall.png docs/walkthrough/04-hall-blender.png
```

```text
  ● tmp/hall.png 480x360
   e3d compare  ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━ 480x360

  ▲ different
  first   tmp/hall.png
  second  docs/walkthrough/04-hall-blender.png

  mean    0.0445 ━━━━────────────────────────────────────────────────────────────────────────────
  largest 0.7128 ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━───────────────────────
```

![A stone hall with coloured curtains, twice, and nearly the same](docs/guide/blender.png)

*Left e3d, right Blender. It is dark because both have one sun and nothing else. Look at the floor for a difference: faint lines on the left, plain black on the right.*

This hall is the worst of the ten models we compared. The other nine are below 0.01.

*Checked: run by a fresh agent on 2026-12-26. The picture by Blender was made by the builder.*

### Draw metal and textures

```sh
target/release/e3d draw tmp/assets/samples/Models/DamagedHelmet/glTF/DamagedHelmet.gltf -o tmp/helmet.png --eye 1.5,1,2.3 --look 0,0,0
open tmp/helmet.png
```

![A worn pilot's helmet with a dark visor, scratched metal and glowing signs](docs/guide/helmet.png)

The scratches look deep, the signs glow and the metal shines. `--eye` is where you stand and `--look` is the point you look at, in metres.

*Checked: run by a fresh agent on 2026-12-26.*

### Ask what is at a pixel, and what is in a file

`at` names the thing at a pixel, counted from the top left. `tree` lists all parts.

```sh
target/release/e3d at examples/deep.scene 320 200
target/release/e3d tree examples/knot.glb
```

```text
   e3d at  ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━ pixel 320,200

  deep/jelly/thread skin2

  distance     10.439 m
  position      0.009    -0.809     0.976
  face          0.119    -0.110     0.987
  normal        0.520    -0.096     0.848
  material    Thread
   e3d tree  ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━ 6 nodes

  knot      model                0.000     0.000     0.000
    knot    mesh                 0.000     0.000     0.000
    key     lamp                 1.800     2.200     2.600
    violet  lamp                -2.600     0.600     1.400
    pink    lamp                 1.600    -2.200     1.200
    blue    lamp                 0.400     1.600    -2.200

  ○ turn 8.00 s
```

`position` is the place in the scene, `face` the way the surface faces, and `normal` the same with the fine relief of its texture. The last line of `tree` is an animation, by the name that `--play` takes.

`Thread` and `thread skin2` are names that whoever made the model gave its parts.

In a pipe the answers are plain JSON without colours, so another program can read them. Only `view` needs a terminal. The command `raw` writes such numbers for every pixel at once:

```sh
target/release/e3d at examples/deep.scene 320 200 | cat
target/release/e3d raw examples/knot.glb -o tmp/numbers --show depth,normal
ls tmp/numbers
```

```text
{"x":320,"y":200,"node":"deep/jelly/thread skin2","distance":10.439406,"position":[0.009499075,-0.8092873,0.9759095],"face":[0.11895305,-0.11045143,0.9867374],"normal":[0.52039164,-0.096145704,0.8484978],"material":"Thread"}
  ● tmp/numbers 640x400
depth.npy	nodes.json	normal.npy
```

The `.npy` files are for numpy, the number library of Python. `nodes.json` lists the names of the parts.

*Checked: run by a fresh agent on 2026-12-26.*

### Find out what is wrong with a file

This cuts a model in half and asks about it. Then come two mistakes that it does not let you make.

```sh
head -c 60000 examples/jellyfish.glb > tmp/half.glb
target/release/e3d check tmp/half.glb
target/release/e3d draw examples/knot.glb -o examples/knot.glb
target/release/e3d veiw
```

```text
   e3d check  ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━ 1 file

  ✕ tmp/half.glb 1 error
    ✕ GLB_UNEXPECTED_END_OF_CHUNK_DATA byte 60000
      The file ends inside a chunk.

  ✕ 1 broken
  ✕ cannot write examples/knot.glb: it was read for this and would be lost; give it another name
  ✕ there is no command veiw; e3d help lists them
```

The names of the errors are those of the official glTF validator. This lists all commands. Add the name of one, such as `draw`, to have it explained:

```sh
target/release/e3d help
```

*Checked: run by a fresh agent on 2026-12-26.*

### Use it in tmux, over ssh, or in a plain terminal

The same command works everywhere, with what the terminal can do:

```text
  Ghostty, ph                          pictures, read from memory
  tmux with allow-passthrough on       pictures, handed on by tmux
  ssh                                  pictures, sent through the connection
  tmux without it, plain terminals     coarse coloured cells
  a pipe, TERM=dumb                    one line that says why not
```

In your own tmux, `set -g allow-passthrough on` in its settings turns the pictures on. This tries it in a tmux of its own, which does not touch yours and ends with `q`:

```sh
echo 'set -g allow-passthrough on' > tmp/tmux.conf
TMUX= /opt/homebrew/bin/tmux -S tmp/tmux.socket -f tmp/tmux.conf new-session 'target/release/e3d view examples/deep.scene --gpu'
```

You see the jellyfish as before, with one line of tmux below it. After `q` tmux says `[exited]`. `allow-passthrough` is tmux's own word for letting a program talk to the terminal around it. To see what a terminal without pictures gets, ask for the cells:

```sh
target/release/e3d view examples/deep.scene --pictures cells
```

![The same jellyfish in coarse coloured blocks](docs/guide/cells.png)

*Checked: run by a fresh agent on 2026-12-26. The builder saw the pictures in real Ghostty windows, also in tmux. Ssh was only tried to this same Mac, with a test program in place of `view`.*

### See what a stranger would get


```sh
make -C renderer-3d public
```

```text
```

Your paths, the records of the runs and the walkthrough stay out. If one slipped in, the command would stop and name it.

*Checked: run by a fresh agent on 2026-12-26. The builder also built, installed and tried the program from that folder.*

## 5. Decisions made without you

### These wait for you

1. **Shall it be called `gltfpane`?** I recommend yes. The name says what goes in and where it comes out, and it was free on crates.io, Homebrew and GitHub on 2026-12-25. Today the program answers to both `e3d` and `gltfpane`, and the repository is `renderer-3d`.
2. **Is MIT, in your name, the right licence?** I recommend yes. All parts we use allow it.
4. **May the one outdated check be corrected?** I recommend yes. It expects the line `add a node` to be refused, which was right before `add` was built. Until then `make test` ends with one red line.

### These are made

| Question | Chosen | The alternative | How to undo it |
|---|---|---|---|
| Borrow a renderer or a glTF reader? | No, all written here | `wgpu`, `gltf` and the like, faster to build | `FORBIDDEN.md` lists what is not allowed |
| Which picture is the right one? | The processor's. The GPU has to match it | Two that may differ | It is the base of the design; nothing simple |
| What if there is no GPU? | `--gpu` is an error in one line | Fall back quietly | `src/gpu/none.rs` and `COMMANDS.md` |
| Shadows and reflections? | Not made | A later version | Add them in `src/draw/light.rs` and the GPU's light |
| Which terminals? | All that take pictures the way the terminal kitty does, as Ghostty and ph do, else cells | Only ph | Nothing to undo |
| How do pictures get to the terminal? | Through memory. Before, up to 185 MB a second went to the disk | Files on the disk | `src/show/map.rs` |
| A model without lamps? | One sun from the camera and some light from all sides | Black | `--ambient 0`, or put a lamp in |
| A `view` that nobody looks at? | Time stops after 10 minutes without a key | It draws for ever | `--rest 0` |
| What may a model file read? | Only files beside it, never the web or a full path | Whatever it names | `src/load/open.rs` |
| How large may a scene be? | 1,000,000 parts, 4 GB of textures, 24 hours of film | No limit; a tiny file could take all memory | The numbers are in `COMMANDS.md` and `src/` |
| May it write over the model it reads? | Never | Replace it without a word | "a command never writes over what it has read" in the history |
| Error codes for programs? | 0 and 1 | One for each kind of error | `src/command.rs` |

All others are in `DECISIONS.md`, with the reasons.

## 6. Known limits, and what nobody verified

**It does not do:**

- Shadows, reflections, or light that bounces. Shiny metal looks darker than in other programs.
- Smaller copies of textures for far away (mipmaps), so a fine pattern can shimmer in a film.
- Points and lines, sound, physics, a window or an editor.
- Models that need an extension, which is an addition to glTF that not every program knows. Draco, a way to pack shapes smaller, is a common one. It says so by name.

**It gets wrong:**

- A thing further away than about 10 million km spoils what is near.
- See-through surfaces in exactly one plane do not always come in the promised order.
- While a very slow picture is drawn, only `q` and ctrl-c act at once.
- Once, in tmux, a few stray characters stood in the bottom line. It did not come back in 12 tries, and we do not know why.

**Nobody has tried:**

- Linux. The program is built for it and was never started there.
- Another Mac than this one.
- iTerm2, Terminal.app, VS Code, Zed, kitty, WezTerm.
- A model of yours.
- Whether it feels smooth. We count 30 pictures a second, but only you can judge how it looks.

**The checks:** in the last full run, on 2026-12-26, 171 of 176 groups of checks passed. Four more were about speed on a busy Mac and passed alone. The last is the outdated one above. 3,297 of 3,299 hidden checks pass, written by somebody who did not build the program; in the other two the validator is wrong.

## 7. Where to read more

- [COMMANDS.md](COMMANDS.md): exactly what every command does, and every limit.
- [README.md](README.md): the page that a stranger sees.
- [WALKTHROUGH.md](WALKTHROUGH.md): 23 steps with more examples, among them a running fox and a truck with a duck.
- [docs/design.md](docs/design.md): how it is built, on one page.
- [DECISIONS.md](DECISIONS.md): every choice made in your place.
- [.github/adrs/](.github/adrs/): the design record, with research and trials.
- [src/main.rs](src/main.rs): where the code begins. [check/](check/) has the checks.
- `tmp/announcement.md`: two drafts to announce it, not committed.
