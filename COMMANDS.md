# Commands of e3d

This is the contract: the program is built to it and the checks are written from it. A change of what the program does starts here.

```text
e3d check FILE...                         what is wrong with glTF files
e3d draw SCENE -o OUT.png                 one picture
e3d raw SCENE -o DIR --show A,B           numbers for each pixel
e3d at SCENE X Y                          what is at a pixel
e3d tree SCENE                            every node and every animation
e3d run [SCENE]                           one-line commands on stdin, one JSON line back for each
e3d film SCENE -o OUT.mp4 --fps N --seconds S
e3d view SCENE                            the scene in a terminal pane, turned with the keys
e3d compare A.png B.png [-o DIFF.png]     how different two pictures are
```

SCENE is a glTF file (`.gltf`, `.glb`) or a scene file (any other name). A glTF file opened directly is the same as a scene file with the one line `add NAME model file=...`, where NAME is the file's name without its ending.

Answers are JSON when the output is not a terminal, or with `--json`. In a terminal they are drawn as [LOOK.md](LOOK.md) says. The examples here are the JSON.

Options may stand before or after the names, as `--size 64x48` or `--size=64x48`. Numbers in answers are written so that reading them gives the same 32 bit number back.

`e3d help`, `e3d --help` and `e3d -h` print this list, the options and three examples. `e3d help COMMAND` and `e3d COMMAND --help` print what that command takes, its options with their defaults, and an example. They exit with 0 and write to stdout. `e3d version`, `e3d --version` and `e3d -V` print one line, the name and the version, as in `e3d 0.1.0`.
Exit codes: 0 when it did what was asked, 1 when it did not or when `check` found an error. Differences that `compare` finds are an answer and not a failure. Ended by a signal it dies of that signal, so a shell sees 128 and its number. These do not change without a new major version.

A command that fails prints one line on stderr and exits with 1. The line says what is wrong and, where there is something to do about it, what. It quotes about 200 characters of a word at most and leaves out the middle of a longer one. On a screen and in errors, characters that would control the terminal or turn the direction of the text round are shown as `�`. A file that a command writes appears whole or not at all: if writing fails, as on a full disk, the file that was there before is still there, also for a film. A link stays a link, a file keeps its permissions, and a device such as `/dev/null` is written to directly. A picture is a PNG and a film an mp4 whatever their names say, so a name that says otherwise is refused with the ending that works: for `draw` and `compare` one of another kind of picture or film, as .jpg, .jpeg, .webp or .gif, and for `film` any ending but .mp4. A name without an ending is fine, and so is a device. An output that is the scene itself, a file that the scene was read from, or a picture that `compare` was given is refused, also by another spelling or through a link. Only `save` in `run` may write onto the scene file that was opened. A camera, animation or node that does not exist is answered with some names that do. `e3d` alone prints the list and exits with 1. Units are metres, seconds and degrees. Y is up. All directions, positions and transforms in answers are in world space unless they are called local.

## Limits

- A scene file has to be an ordinary file, as a model has to. A device or a pipe is an error.
- A tree holds at most 1,000,000 nodes, with all that a scene brings in through other files. More is an error of one line. It comes as soon as the number is known: for scene files that name each other before any model is read.
- A picture of a texture has at most 16384 pixels on a side. A larger one counts as a broken texture: `check` says nothing about it, and it is an error only where the texture is needed.
- The textures of one picture take at most 4 GB of memory together. A texel takes 4 bytes, or 8 if the PNG has 16 bits, and with `--gpu` twice that, since the GPU has a copy. What the largest needs while it is decoded counts too: 1 byte for each channel, or 2. All textures of the scene count that what is asked for may need, also those that no pixel sees. More is an error of one line, told before any of them is decoded. The largest of the sample models, ABeautifulGame, takes 0.6 GB and with the GPU 1.1 GB, and Sponza half of that.
- The shapes of one picture take at most 8 GB of memory together. Each node counts with its whole mesh, also if others have the same. A point takes about 100 bytes and a triangle 280, and with `--gpu` 180 and 340, so that is some 20 million triangles. More is an error of one line, told before there is any memory for them. `check` says nothing about it, and `tree` does not need them.
- The shapes and animations of one glTF file take at most 4 GB of memory when it is opened. Each primitive and each channel counts with all the numbers that it names, also if others name the same ones. More is an error of one line, and `check` says nothing about it.
- The images of one glTF file take at most 4 GB as well, counted as they are before they are decoded, and each counts also if others have the same bytes. More is an error of one line, and `check` says nothing about it.
- The files that one glTF file names have at most 4 GB together, and each counts as often as it is named. More is an `IO_ERROR`, which `check` tells too.
- A `uri` in a glTF file is read only if it is relative, also when its slashes are written as `%2F`. It may lead to a folder above with `..`, as the specification allows, and `check` quotes numbers of what it reads. So look at what a model from somebody else names before you pass its report on.
- Opening and checking a file take time in proportion to its size, however many children a node has and however many of them share a name. A chain of 100,000 nodes is drawn in seconds.
- `tree` and the `nodes.json` of `raw` write every path out in full, so what they say grows with the square of the depth. A chain of 10,000 nodes makes about 100 MB of answer and takes 1.7 GB of memory.

## Options

For `draw`, `raw`, `at`, `film` and `view`:

| Option | Default | Meaning |
|---|---|---|
| `--size WxH` | 640x400 | Pixels. The size decides the shape of the picture, not the camera's own `aspectRatio` |
| `--camera PATH` | the first camera in the tree, else a view that fits the whole scene | A camera node, perspective or orthographic. `yfov` or `ymag` sets the height of the picture and the size its width; `xmag` does not count. Nothing is drawn nearer than its `znear` or beyond its `zfar` |
| `--eye X,Y,Z --look X,Y,Z --fov D` | fov 45 | A camera of your own in place of `--camera`. fov is the whole vertical angle. If it looks straight up or down, the top of the picture is towards -Z. It draws from 1 mm to any distance. The two have to be different points, and near enough to each other that 64 bits hold a direction |
| `--play NAME --time S` | nothing plays | The pose of an animation at S seconds on the clock of its keys. Before the first key and after the last the pose holds. NAME is a name, the first that fits, or else a number from 0. `--play` alone means time 0 in `draw`, `raw` and `at`, and `--time` alone is an error. Cameras and lamps that the animation moves are moved too |
| `--ambient N` | 0 if the scene has a light, else 0.3 | Light from all sides: adds N x base colour x occlusion |
| `--exposure N` | 1 | Multiplies the light before it is clipped |
| `--background R,G,B` | the ground in `LOOK.md`, dark purple that gets lighter downwards | One linear colour where nothing is |
| `--threads N` | all cores | The result is the same for every N |

`draw`, `film` and `view` also have `--smooth N` (default 2): each pixel is the average, in linear light, of N x N points in a regular grid. With `--smooth 1` the one point is the pixel's centre, which is what `raw` and `at` always use. Pixel 0,0 is at the top left.

A camera node gives its place and its direction. Scale above it moves it and changes nothing else.

The view that fits the scene has a fov of 45. It looks at the middle of the box round all that is drawn, in the pose shown, from the direction 0.5,0.4,1, at the distance where the ball round that box just touches the nearer edges of the picture. If nothing is drawn, the box is the point 0,0,0 with a ball of 1 metre. `draw`, `raw` and `film` then do what was asked and add one line on stderr, that the scene has nothing to draw.

A scene with no light in it gets a sun of 3 lux that shines the way the camera looks.

## --gpu

`draw`, `raw`, `at`, `film` and `view` take `--gpu`, which has no value. In the lines of `run` it is the word `gpu`, as in `draw out.png size=64x48 gpu`, and it counts for that line only. `--gpu=anything`, `gpu=anything` and the option on any other command are errors. It may stand anywhere an option may. A scene file does not know it.

The scene is then drawn by the GPU of this Mac through Metal, without a window. Everything else means the same: every option, every answer and its form, every error and its words. The answer does not say which renderer was used.

**How close.** Samples are the points that are averaged: the middle of each pixel in `raw` and `at`, and N x N in each pixel with `--smooth N`.

- Which surface a sample sees may differ only where moving the sample by 1/256 of the distance between two samples, or its depth by the last bits of 32, changes the software renderer's answer too. So edges, borders of cut-outs and surfaces in one plane may show the neighbour, and every term is then that of the neighbour, whose plane may go on past its real edge for that 1/256. Both reasons may meet: where an edge is that near, two surfaces that are equally deep at the edge may change places. That is at most 1 in 100 of the samples that hit something, and 1 in 20 in a picture of fewer than 320x200 samples, where an edge can run along a whole column. Faces that lie in one plane do not count there, since either is right.
- Of two triangles that are equal in every number the first one, in the order of the tree, is in front, as without the flag. See-through surfaces in one plane may come in another order.
- Where both see the same surface, each term agrees to the rounding of 32 bits. Apart from the repeats below, the median of a scene is at most 5 millionths, for depth and place as a part of the distance and for the other terms as a plain number, or as a part of the value where that is above 1. It grows where a surface is seen nearly edge on. Apart from surfaces that lie in one plane, a finished picture has at least 99 of 100 pixels within one step of 8 bits, and with fewer than 100 pixels all of them. Where nothing is hit it is the same within one step, and within 1e-5 in `raw`.
- A texture that repeats R times over one triangle, with T texels a side, may be read up to 4 x R x T / 2^24 texels away. With a thousand repeats of 1024 texels that is a quarter of a texel. A long triangle that is seen as a thin line, about a pixel wide or less, may be read up to a fifth of a texel away whatever its texture.

The same command gives the same bytes each time on the same Mac, also in a session of `run` and whatever was drawn before. `--threads` counts for the work that stays on the processor and does not change the result.

**No GPU.** If there is no GPU that Metal can use, the command fails like any other: one line on stderr that has the words `no GPU`, and exit 1. In `run` the line answers with that error and the session goes on. e3d never draws with the software renderer when it was asked for the GPU. Work that the GPU does not finish is an error too. If more than one thing is wrong, the words and options come first, a pixel outside the picture and a missing terminal for `view` among them, then the scene, the camera and the animation, then the GPU, and last what is written. The word `gpu` is never the name of a file: `draw gpu` lacks one. Given twice it means the same as once.

A command that fails before its first picture is done writes nothing: `draw` and `film` leave a file that was there as it was, and `raw` makes no folder. A film that fails later leaves nothing of itself, and the film that was there before stays, as without the flag.

**How fast.** From the pose to the pixels at 1920x1080 it is at least ten times faster than one thread for the models Sponza and DamagedHelmet and for `scenes/street.scene`. `view` shows at least 28 pictures a second at that size, and none later than 100 ms, on a machine that is not overloaded. The first start compiles the shaders and takes up to half a second more.

A broken texture is an error only if a sample needs it for what is asked, and it does not spoil the next picture of a session. For a cut-out surface it is needed at every sample that the surface covers and nothing hides, whatever its other alphas are. Where a surface in front hides it, there may be an error or not. Surfaces more than 1e30 m away may be missing. Places are kept in 32 bits, counted from the eye: a lamp that is nearer to a surface than a ten-thousandth of the distance to the eye loses digits, and so do uv above 1e30. `--size` and `--smooth` have the same limits as without the flag, also where that is more than one texture of the GPU can hold.

## Light

The surface is that of appendix B of the glTF specification. `diffuse` is (1 - metal) x (1 - F) x base / pi and `specular` the rest, each times the light that arrives and the cosine. For this the roughness counts as at least 0.045. Ambient light takes the base colour of metal too, and it is the only light that occlusion dims, by 1 + strength x (red - 1). An unlit surface sends out its base colour and nothing else, whatever the lamps, the ambient light or its emission. What a see-through surface sends out, highlights and emission included, is multiplied by its alpha and laid over what is behind it. There are no shadows.

Lamps follow `KHR_lights_punctual` with its recommended range and spot curves. A lamp shines along its -Z as the whole transform above it turns or mirrors that. Scale changes neither its power nor its range.

Textures are decoded to linear before they are filtered. `magFilter` is always the one that counts, linear if there is none, since no smaller pictures of a texture are made. A normal map's directions do not turn with `KHR_texture_transform`. Where a mesh has no tangents they come from the uv of each triangle, straightened against the smooth direction. On the back of a double-sided surface the stored direction is turned round before the light uses it.

With `--smooth` the points are averaged first, then exposure, clipping and the curve follow. The colour in a picture, the ground included, is `light x exposure`, clipped to 0..1, through the sRGB curve of IEC 61966-2-1, rounded to 8 bits. There is no other tone curve.

## check

One line for each file, in the order given. Exits with 1 if any file has an error.

```json
{"file":"a.gltf","errors":[{"code":"ACCESSOR_TOO_LONG","at":"/accessors/2/byteOffset","message":"..."}],"warnings":[]}
```

`code` is the name the Khronos glTF Validator uses. `at` is its JSON pointer, or `byte N` for a fault of the GLB container, where the validator gives an offset. The pointer is written as the validator writes it, also at the top of the file, where it is empty or `/`. An error that the validator lists twice is listed twice. `file` is the name as it was given.

A file that requires an extension other than `KHR_lights_punctual`, `KHR_materials_unlit` and `KHR_texture_transform` passes `check` with a warning that names it, and every other command refuses it, naming it. An extension that is only used and not required gives the same warning, `UNSUPPORTED_EXTENSION`. Points and lines are not drawn, and give `NOT_DRAWN`. A file whose scene has more nodes than a tree may hold gives `TOO_MANY_NODES`: nothing is wrong with it, but every other command refuses it. These three warnings are of e3d itself, and the validator has none of them.

## raw

Writes `DIR/A.npy` for each name in `--show`, and `DIR/nodes.json`, a list of paths. The arrays are little-endian float32, height x width, or height x width x 3.

| Name | What | Where nothing is |
|---|---|---|
| `depth` | Straight distance from the eye. For an orthographic camera, distance from the camera's plane | infinity |
| `position` | Point on the surface, x3 | 0 |
| `face` | Direction of the flat triangle, unit length, x3, turned towards the eye | 0 |
| `normal` | Direction after smoothing and normal map, unit length, x3, turned with the face | 0 |
| `node` | int32, the row in `nodes.json` | -1 |
| `base` | Linear base colour after texture and vertex colour, x3 | 0 |
| `metal`, `rough` | After texture | 0 |
| `diffuse`, `specular` | Linear light that leaves the surface towards the eye, by the two terms of appendix B, summed over the lights, x3 | 0 |
| `emit` | Light the surface gives off, x3 | 0 |
| `light` | diffuse + specular + emit + ambient, or base for an unlit material, with see-through surfaces mixed in, x3 | the background |

All but `light` describe the nearest surface that is not cut out: a point below `alphaCutoff` of a `MASK` material is not there at all, a `BLEND` surface is there however thin it is. A surface that faces away is not there unless its material is double-sided. A node whose global transform has a negative determinant has its front on the other side, as glTF says.

## at

```json
{"x":320,"y":200,"node":"world/duck/body","distance":4.21,"position":[0,1,2],"face":[0,0,1],"normal":[0,0,1],"material":"Paint"}
{"x":0,"y":0,"node":null}
```

`material` is null if the material has no name. A pixel outside the picture is an error.

## tree

```json
{"nodes":[{"path":"world/duck","kinds":["mesh"],"local":[1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1],"global":[1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1]}],
 "animations":[{"path":"world/duck","name":"walk","number":0,"seconds":1.5}]}
```

It is one line. Parents come before their children, children in their order. Matrices are column by column, as in glTF. `kinds` has any of `mesh`, `camera`, `sun`, `lamp`, `spot`, `model`. An animation's `path` is the `model` node it came with, `seconds` its latest key, and `name` null if it has none. `tree` shows the transforms at rest, or in `run` as they are now.

A mesh with bones is where its bones are: the transform of its own node does not count, but `node` still names that node. All sets of joints and weights count, not only the first.

Names from a file: `/` becomes `_`, an empty or missing name becomes `node3` with the node's number, and a later sibling with a name that is taken gets the first of `_2`, `_3` and so on that is free.

The first node is the `model`, and the nodes of the file are below it. Those of the scene that the file names are there, else those of its first scene, else, if it has none, all that have no parent.

## run, and scene files

Both use the same lines. A scene file may hold `add`, `script` and `play`, blank lines, and comments from `#` at the start of a line; any other line in it is an error. Values with spaces stand in double quotes, and so may a whole word, as in `set "world/two words" pos=1,1,1`. Inside quotes `\"` is a quote and `\\` a backslash. Paths of files are seen from the scene file whose line it is, also in the `do` of a script, or from the current folder in `run`.

```text
add PATH node|model|sun|lamp|spot|camera [KEY=VALUE...]
script PATH NAME [KEY=VALUE...]
play PATH NAME [once]          loops, or holds the last pose with once
stop PATH                      back to the pose without animation
set PATH KEY=VALUE...
move PATH NEW_PARENT [keep]    becomes the last child; keep: its global transform stays, in place of its local one
remove PATH                    with everything below it
later LINE                     runs LINE when the current pass of callbacks is over; outside a callback, at once; several later in a row are one
step SECONDS                   one frame: animations move, then every script's frame runs
draw OUT.png [KEY=VALUE...]    the options above without the dashes: size=640x400 camera=world/cam
raw DIR show=depth,node [KEY=VALUE...]
at X Y [KEY=VALUE...]
tree
save FILE                      a scene file that gives the same tree when opened
```

Keys for every kind: `pos=X,Y,Z`, `turn=X,Y,Z` (degrees; the matrix is Ry Rx Rz, as in Godot), `scale=N` or `scale=X,Y,Z`. A `model` has `file=`, a glTF file or another scene file. A `sun` has `color=R,G,B` and `power=` in lux and shines along its -Z. A `lamp` has `color`, `power` in candela and `range`. A `spot` also has `inner` and `outer`, half angles in degrees. A `camera` has `fov`, and `look=X,Y,Z` in place of `turn`, a point in its parent's space. Defaults: position 0, turn 0, scale 1, colour 1,1,1, power 1, no range, inner 0, outer 45, fov 45.

The first word of a path is a root, and there may be several roots. The parent has to exist, and the name has to be free.

Answers:

```json
{"ok":true}
{"ok":true,"time":0.04,"log":[{"call":"frame","path":"world/x"},{"path":"world/x","do":"remove world/y","ok":true}]}
{"error":"no node world/y"}
```

`time` is all the time since the scene was opened, and `step 0` is fine. A step after which the time would be no finite number is an error and changes nothing. `log` holds what happened in the order it happened, and a `do` stands before what it causes. A `do` that fails stands there with `error` in place of `ok`, and the line that caused it is still ok.

A scene file used as a `model` has its roots below that node, and its lines name only what is below it. What its scripts ask for may name the whole scene. One that contains itself, directly or through another, is an error. `move` is refused to a parent that has a child of that name and to a place below the node itself, and to the parent it has already it changes nothing. Keys that a kind does not have are errors, and so are `turn` and `look` together.

`play` shows the pose at 0 at once, and a second `play` on a model takes the place of the first. A loop is its first pose again exactly at its end.

`save` writes scripts and `play` lines too, and files so that they are found from the new folder. An opened scene starts from the beginning: animations at 0, and scripts as if new. A scene file cannot say everything: if a part inside a model file was set, moved or removed, or a `move` with `keep` left a node skewed, `save` is refused and names the node.

Saved onto the scene file that was opened, the comments of that file are kept and go to the top. If somebody else has changed the file since it was opened or last saved, `save` is refused and the file stays as it is: another name still works. A file of another name is replaced without asking, and gets no comments.

A line that fails changes nothing and answers with `error` alone, one line of JSON whatever was wrong. Blank lines and comments get no answer. `log` is there when scripts said something. `time` comes with `step`. `at` and `tree` answer as above. With a SCENE, the first line that `run` prints is the answer to opening it.

## Scripts

A script is a Rust type in `src/scripts.rs` with `enter`, `ready`, `frame` and `exit`. Two come with the program:

- `spin speed=90` turns its node about its Y axis, in degrees a second.
- `probe [on=enter|ready|frame|exit do="LINE"]` logs each callback, and runs LINE in the one named, the first time it comes.

A node may have several scripts, which run in the order they were put on it.

A scene file can run lines: the `do` of a `probe` runs when the scene is opened, by every command that takes a scene, `tree` too. So a line that a script runs may write only inside the folder of its scene file. `save`, `draw` and `raw` are refused there for a full path, for a path with `..` in it, and for one that leaves the folder through a link. Nor may it write what another program would run or read as its settings: a path is refused if any part of it begins with a dot, as `.zshrc` or `.git/hooks`, and `save` takes only a name that ends in `.scene`, and `draw` only one that ends in `.png`. `raw` has its own names, `A.npy` and `nodes.json`. All this holds for the name as it is given and for where its links lead. It holds too after `later`, in a scene file inside another, seen from the folder of that one, and for a script that is put on a node in `run`. The log says which rule it was. Inside that folder a script replaces a file without asking, as the commands do. A scene that is saved into another folder keeps the `do` of its scripts, with the files named from the new folder: a script that wrote beside the old scene is refused from the new one. In `run` without a scene the folder is the current one. A line that a person types writes where it says.

Order, as in Godot: enter runs a parent before its children; ready runs children before their parent, once in a node's life; frame runs in the order of the tree; exit runs the last child first, and children before their parent. A scene file enters as a whole when all its lines are read. A script put on a node that is in the tree gets enter and ready at once. The list for a frame is made when the frame starts: a node added during it waits for the next, and one removed or moved before its turn is skipped.

While the children in a branch enter, become ready or exit, their parent is locked: adding a child to it, removing one or moving one away or in is refused with an error. As in Godot, the node above the top of the branch is free while that branch enters and becomes ready, and locked while it leaves. Adding to a node that is leaving is refused too. In frame nothing is locked. A child that a node adds to itself in enter enters before the children it had. `later` waits for the outermost pass to end.

## film

An mp4 of `fps x seconds` frames, rounded and at least one, written with ffmpeg. The defaults are 30 and 5, and a film has at most 24 hours. Frame i shows the time i / fps, after i steps of 1 / fps, so scripts and `play` lines run. An animation given with `--play` loops. Both sides of the picture have to be even, since players ask for that.

## view

`view` shows the scene in the best way that the terminal can, and asks it which that is. `--pictures HOW` chooses instead of asking:

| HOW | What it is | Where it works |
|---|---|---|
| `auto` | the default: the first of the next three that the terminal says it can do | |
| `file` | the kitty protocol, and the terminal reads each picture from a file | the terminal runs on the same machine |
| `stream` | the kitty protocol, and the pictures go through the terminal's own stream, packed as PNG | over ssh too, with fewer pictures a second |
| `cells` | two colours in each cell, with half-block characters | any terminal with 24 bit colours |

A HOW that was chosen is used without asking whether it works. In tmux the first two need `set -g allow-passthrough on` there and a terminal around it that shows pictures; without that `auto` takes `cells`. Inside tmux every picture command is wrapped for it. In `screen`, which knows no 24 bit colours, cells take the nearest of 256; the `screen` of macOS is built for 16 and makes them coarser still. A terminal that answers nothing gets `cells` after a second at most. `file` is only taken if the terminal reads a file that is there and refuses one that is missing, since some say yes to all; ph is known to do so and gets files, except through ssh, where it gets the stream. With `stream` the screen is held while a picture arrives, so no gap shows.

Pictures never queue up. `view` asks for an answer to each, and while a few are unanswered it leaves out the next ones, so a slow terminal or line gets fewer pictures and never a torn or old one. `q` and ctrl-c end it within about a second, also in the middle of a picture that takes minutes. Every other key acts with the next picture. An answer of the terminal that has no end is given up after half a second, so that it swallows no keys. A terminal that never answers gets pictures at the usual pace. In tmux the answer of the terminal outside comes after tmux's own, so `view` waits up to half a second for it. A picture that gets no answer, as in a tmux window that is not in front, is sent once more. In tmux a picture has a number under 256, so of two views in one terminal one pair in 222 has the same, and then both show one picture. The line under the picture says `cells` when it had to fall back to them.

**What it leaves behind: nothing.** However it ends, by a key, by a closed terminal, by TERM, INT, HUP or USR1, the terminal is as it was and the temporary files are gone, also when it ends in the middle of a slow picture. Also a fault in e3d itself, a panic, gives the terminal back and removes the files, then says one line with the place in the source and exits with 1. After KILL no program can tidy up; the next `view` removes the files of every `view` that is gone, and never those of one that runs. It removes only files that `view` makes, and their folder if nothing else is in it. If the terminal does not read any more, a signal still ends it within a few seconds. Ended by TERM, INT, HUP or USR1 it dies of that signal; `q` and a typed ctrl-c exit with 0. A typed ctrl-z or TSTP gives the terminal back to the shell as it was, and after `fg` it goes on where it was, with a new picture. The time in between does not count. After STOP, which no program notices, it goes on too.

**What it costs.** Pictures are not written to the disk: the file is memory that the terminal reads. Each of 8 files is written once, when it is made or has to grow, so that a full disk is an error and not a crash. If the folder for temporary files has no room or is not there, the error names it. When nothing moves, no picture is made or sent and it uses under 1% of a core. After `--rest SECONDS` without a key (default 600, 0 for never) time stops as if space had been pressed, and any key makes it go on. An arrow then also turns the camera, and space only wakes it. A SECONDS that is no number from 0 up is an error, told before a missing terminal. `--threads` limits the processor.

The picture fills the pane and follows its size; `--size` is the most pixels it may have and does not count for half blocks. Scripts and `play` lines run. With `NO_COLOR` the line under the picture is plain. Where there is no terminal, or a dumb one, `view` ends at once with an error. Below the picture is one line of text. The camera moves to its new place in 200 ms, as `LOOK.md` says, and the picture it ends on is the same as `draw` gives for that camera. Arrow keys turn the camera, with what it looks at, about the middle of the scene by 10 degrees: left and right about the upright axis, up and down about the camera's own right side. `+` makes its distance from the middle 0.8 times as long, and `-` undoes that. Keys pressed during a motion add up. Space stops and starts time. `q` ends it with 0, and ctrl-c ends it too; both leave the terminal as it was. With `--play` the animation loops.

## compare

```json
{"flip":0.0312,"max":0.4,"same":false,"size":[640,400]}
```

`flip` is the mean of NVIDIA's LDR-FLIP at 67 pixels a degree, and `max` its largest value. `DIFF.png` has the colours of `LOOK.md`, from dark purple for no difference to white for a FLIP value of 1. Pictures of different sizes are an error. Pictures that differ are not: it exits with 0. `same` is about the pixels and not the bytes of the files. See-through pictures are laid over black, grey ones count as colour, and 16 bits as 8.
