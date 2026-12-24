# ADR-001: One Rust program that draws glTF scenes on the processor

Status: accepted.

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

A turn from a file is made unit length first, since some files hold ones that are not. Nodes live in one list and point to each other by number. A node has a name, a parent, children in order, a local transform (position, turn and scale, or a matrix) and any of: mesh, camera, light, model. Global transforms are worked out from the root down before each picture. A path such as `world/duck/wheel` names a node.

Callbacks follow Godot's order: enter goes down, ready comes up and only once, frame goes down, exit goes backwards. A parent is locked while its children enter, become ready or leave, and a change to it then is refused. A change can be put off until the end of the pass. In the cases where Godot breaks itself, the change is refused.

A script is a Rust type with `enter`, `ready`, `frame` and `exit`, listed by name in one file. One of them, `probe`, logs its callbacks and runs a given line inside one, so the order can be checked from outside.

In each frame animations move first, then scripts run.

## Drawing

Triangles are clipped at the near plane and filled at pixel centres. For each pixel the nearest triangle and the place in it are kept, and colour is worked out afterwards from those. See-through surfaces are collected for each pixel and mixed from back to front. Surfaces that face away are hidden unless the material is double-sided. A picture is drawn in tiles on as many cores as asked, and is the same whatever their number. A negative scale turns a surface inside out, so the side that counts as the front changes with it. Smooth edges come from drawing larger and averaging.

Light follows appendix B of the glTF specification and `KHR_lights_punctual`, with the extension's squared curve for spots. Textures are decoded to linear before they are filtered. There are no shadows and no reflections of surroundings. A scene without lights gets one sun from the camera and a constant light from all sides.

Small pictures of a texture (mipmaps) are not made: glTF names the modes and gives no formula for choosing one. Drawing larger and averaging does that work.

## Commands

[COMMANDS.md](../../../../COMMANDS.md) is the exact contract. Everything a check or an agent needs is reached from outside through it. `e3d run` takes many commands in one process, so a check starts the program once.
