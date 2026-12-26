# Forbidden dependencies

What this project may not borrow. Reading glTF, drawing and the scene tree are what it is about, so they are written here and not imported. `make lint` enforces it: the names below may not appear in `Cargo.lock`, directly or through another crate.

## By kind

- Anything that reads glTF: `gltf`, `gltf-json`, `easy-gltf`, `goth-gltf`, `assimp`, `russimp`.
- Anything that draws triangles or traces rays: `wgpu`, `glow`, `glium`, `vulkano`, `ash`, `metal`, `euc`, `tiny-skia`, `raqote`, `softbuffer`, `embree`, `embree4-rs`, `bvh`, `rlsw`.
- Engines: `bevy`, `bevy_ecs`, `fyrox`, `godot`, `gdnative`, `raylib`, `three-d`, `kiss3d`, `rend3`, `macroquad`, `miniquad`, `ggez`, `piston`, `amethyst`.
- Scene trees: `indextree`, `hecs`, `specs`, `legion`.
- Tangent and mesh helpers: `mikktspace`, `meshopt`.

## Allowed

Maths (`glam`), JSON (`serde_json`), PNG and JPEG files (`png`, `zune-jpeg`), threads (`rayon`), and the plain binding to Metal: `objc2-metal` with `objc2` and `objc2-foundation`. It draws nothing by itself; the shaders and the passes are ours. `memmap2` maps the files of `view` into memory, and `signal-hook` tells it of signals. Every other crate needs a reason, given here.

Blender, Godot, ffmpeg and FLIP are run as separate programs by the checks. ffmpeg also writes the film. None of their code is copied here.
