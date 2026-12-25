# ADR-001: How e3d draws on the GPU

Status: proposed, 2026-12-25.

## Reaching the GPU

`objc2-metal` with `objc2` and `objc2-foundation`, a plain binding to Metal. Shaders are text in our own files and are compiled when the program runs, so nothing but Rust is needed to build. A plain process gets the device without a window, a Dock icon or the owner's focus (spike 1).

- Taken instead of `metal` (deprecated, and forbidden here) and `wgpu` (forbidden, and it puts another layer and shader language between).
- `FORBIDDEN.md` lists the three as allowed. `make lint` goes on refusing the rest.
- `unsafe_code` goes from `forbid` to `deny`, and one file, `src/gpu/metal.rs`, may use it. It holds every call to Metal that needs it and nothing that knows of scenes. `make lint` fails if another file allows it.

## Drawing

Both renderers share the tree, the pose, bones, changing shapes, the view and the lamps, in 64 bits on the processor. The GPU takes over from the finished triangles.

1. **Pack.** Seen from the eye and rounded to the grid of the software renderer in 64 bits, then to 32. Corners far outside the picture are cut in 64 bits first. Planes for depth and shares are worked out in 64 bits. Kept between pictures while nothing moves.
2. **Fill.** The hardware fills. A fragment writes the number of its triangle and its depth, worked out by us, not by the hardware's interpolation, which is up to 1e-3 off. Alpha is asked here where a surface is cut out. Of two equal depths the first triangle wins.
3. **Layers.** See-through surfaces are peeled one layer at a time from the back to the front, by depth and then by the number of the triangle. That is the order the software renderer mixes in, so one colour for each sample is enough. A pass counts the layers of a tile first, the processor reads that one number, and nothing after it. There is no limit on the number, so no surface is lost. The time grows with the square of the layers: the sample models have 4 at most, and 200 over a whole picture of 1920x1080 take 8 seconds, against 115 on one thread (spike 4). A list for each sample is not needed.
4. **Light.** A compute shader works out the place, uv, normal, texels and lamps from the numbers of the triangle, with the formulas of the software renderer. Two are written so that 32 bits hold them: uv far from 0, and the half vector on smooth surfaces. Texels are mixed by us, from one buffer that holds all pictures, since the sampler of the hardware is too coarse.
5. **Finish.** Averaging, exposure and the curve on the GPU for `draw`, `film` and `view`. `raw` and `at` take one point in the middle of a pixel and read the terms back.

Arithmetic is `relaxed`, with `safe` in the function that reads a texture (spike 3). A lamp without a range is passed as one over the range, which is 0.

## Being a good guest

The same GPU draws the owner's screen. Work goes in tiles of at most 2048 samples a side and in pieces of a bounded number of triangles, so that no piece takes longer than about 20 ms. The shader moves corners to a tile, since a viewport that starts outside it draws wrongly in silence (spike 2). Every piece's end is asked for, and an error fails the command: no picture is written.

## What is left out

No textures or samplers of Metal, no window, no fallback to the software renderer, no other platform, no shadows, reflections or mipmaps.
