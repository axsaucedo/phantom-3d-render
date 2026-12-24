# ADR-001: One Rust program that draws glTF scenes on the processor

Status: proposed.

`e3d` is one crate: a library and a program on top of it. It uses `glam`, `serde_json`, `png`, `zune-jpeg` and `rayon`, and nothing that `FORBIDDEN.md` names.

```text
src/load/    open a file, say what is wrong with it, read it into nodes
src/scene/   the tree, animation, scripts, the one-line commands
src/draw/    triangles, textures, light
src/show/    picture, film, pane, comparing
check/       Python: the references and the comparisons
holdout/     checks written by someone who does not build
```

## Loading

A file is opened as plain JSON and buffers. `check` walks the JSON and lists every error with a code and a place, using the Khronos validator's names. Only a file without errors is read, so the reader does not handle faults. Version 1 reads glTF 2.0 with `KHR_lights_punctual`, `KHR_materials_unlit` and `KHR_texture_transform`. A file that requires another extension is refused by name. One that only uses it is drawn without it, with a warning.

## The tree

Nodes live in one list and point to each other by number. A node has a name, a parent, children in order, a local transform (position, turn and scale, or a matrix) and at most one of: mesh, camera, light, model. Global transforms are worked out from the root down before each picture. A path such as `world/duck/wheel` names a node. In names from a file, `/` becomes `_`, an empty name becomes the node's kind and number, and a second sibling with the same name gets `_2`.

Callbacks follow Godot's order: enter goes down, ready comes up and only once, frame goes down, exit goes backwards. A parent is locked while its children enter, become ready or leave, and a change to it then is refused. A change can be put off until the end of the pass. In the cases where Godot breaks itself, the change is refused.

A script is a Rust type with `enter`, `ready`, `frame` and `exit`, listed by name in one file.

In each frame animations move first, then scripts run.

## Drawing

Triangles are clipped at the near plane and filled at pixel centres. For each pixel the nearest triangle and the place in it are kept, and colour is worked out afterwards from those. See-through surfaces are collected for each pixel and mixed from back to front. Surfaces that face away are hidden unless the material is double-sided. A picture is drawn in tiles on all cores and is the same whatever their number. Smooth edges come from drawing larger and averaging.

Light follows appendix B of the glTF specification and `KHR_lights_punctual`, with the extension's squared curve for spots. Textures are decoded to linear before they are filtered. There are no shadows and no reflections of surroundings. A scene without lights gets one sun from the camera and a constant light from all sides, and says so.

## Commands

```text
e3d check FILE...                     what is wrong, one JSON line a file; exit 1 if any is broken
e3d draw SCENE -o OUT.png             one picture
e3d raw SCENE -o DIR --show A,B       numbers for each pixel, one .npy each
e3d at SCENE X Y                      what is at a pixel, as JSON
e3d tree SCENE                        every node, its kind and transforms, as JSON
e3d run [SCENE]                       one-line commands on stdin, one JSON line back for each
e3d film SCENE -o OUT.mp4 --fps N --seconds S
e3d view SCENE                        the scene in a pane, turned with the keys
e3d compare A.png B.png [-o DIFF.png] a number and a picture of the difference
```

SCENE is a glTF file or a scene file. The options of draw, raw and at are `--size WxH` (640x400), `--camera PATH`, or `--eye X,Y,Z --look X,Y,Z --fov DEGREES` (vertical, Y up), `--play NAME --time SECONDS`. Without a camera the scene's first one is used, and without that one the whole scene is fitted into the picture. Pixel 0,0 is at the top left.

`--show` takes `depth` (distance from the eye, infinite where nothing is), `position`, `face` (direction of the triangle), `normal` (after smoothing and normal map), `node` (row in `nodes.json` beside it, -1 for nothing), `base`, `metal`, `rough`, `diffuse`, `specular`, `emit` and `light` (all of it, linear, before clipping).

A scene file and `e3d run` use the same lines:

```text
add world node
add world/duck model file=Duck.glb pos=0,1,0 turn=0,90,0 scale=2
add world/sun sun color=1,1,1 power=3 turn=-45,0,0
add world/lamp lamp power=100 pos=0,3,0 range=10
add world/spot spot power=100 inner=20 outer=30
add world/cam camera eye=0,2,5 look=0,0,0 fov=45
script world/duck spin speed=90
play world/duck walk
set world/duck pos=1,1,0
move world/duck world/table keep
remove world/lamp
step 0.04
draw out.png size=640x400 camera=world/cam
raw DIR show=depth,node size=640x400
at 320 200
tree
save scene.txt
```

`turn` is in degrees, about Y, then X, then Z, as Godot does. Paths of files are seen from the scene file. A line that fails answers `{"error": "..."}` and changes nothing. A scene file may hold only `add`, `script` and `play`, and `save` writes those.
