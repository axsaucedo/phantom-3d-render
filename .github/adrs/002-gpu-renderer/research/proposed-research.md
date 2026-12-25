# Proposed research: the GPU renderer

Status: proposed, 2026-12-25. A separate worker reviews it in the owner's place.

## The question

How does `e3d --gpu` draw the same picture as the software renderer on this Mac (Apple M1 Max, macOS 27, Metal), how close can the two be, and where is it faster?

## What we know already

- The software renderer works in 64 bits, takes one sample in the middle of each small pixel, averages 2 by 2 of them by default, sorts see-through surfaces at every pixel, and gives the first of two surfaces at the same depth. Metal shaders have 32 bits and no 64.
- It works out bones, changing shapes and transforms for every point on the processor, and then fills. Which of the two takes the time is not measured.
- It gives four things the GPU must also give: a picture, what is at a pixel, the raw arrays (depth, node, normal and each term of the light), and frames for films and the pane.
- `objc2-metal` is a plain binding to Metal. `FORBIDDEN.md` names `metal` and `wgpu` but not this one, and RUN-2.md allows a thin binding. Its older rival `metal` is deprecated and points to it.
- Metal compiles shaders from text while the program runs, so no build tool is needed. A program without a window has to link CoreGraphics to get a device. Both are documented.
- The crate forbids unsafe code. Reading memory that the GPU wrote needs some.
- Not documented by Apple, as far as a search shows: how finely corners are rounded before filling, and how finely the sampler mixes texels. Both decide the tolerance, so both are measured.

## The simplest design that might work

One pass writes for every small pixel which triangle it sees. A second pass works out the surface, the textures and the light from the same numbers as the software renderer, with our own code for wrapping and mixing texels. Everything is moved to the eye on the processor in 64 bits before it becomes 32. Then `raw` and `at` read the same buffers as the picture, and there is one path to check. The spikes try to break this.

## Spikes

Each tests one thing with the smallest code that can, in `research/spikes/`, with numbers and with what would make it fail.

1. **One triangle without a window.** Draw it on the GPU, read it back, compare with `e3d raw` for the same triangle and camera. Does it work from a plain process, without a window, a Dock icon or the owner's focus? Does the comparison notice a planted fault: a corner moved by a tenth of a pixel, the middle of a pixel in the wrong place, a flipped picture? How much unsafe code does it take? How long do start, shader compile and a frame take? What happens without a device?
2. **How different are edges and depth?** Ten thousand random triangles, long thin ones, shared edges, coplanar surfaces, something near the eye and something far away. How many pixels see another triangle, how far from an edge are they, and does a hole ever show? Compare filling by the hardware with our own filling in a compute shader. This sets the tolerance at edges.
3. **How different is light in the middle of faces?** The surface, texture and light code in a shader, against the arrays of `e3d raw` on a dozen of the sample models: every term, own mixing of texels against the sampler, safe against fast arithmetic. This sets the tolerance inside faces.
4. **See-through surfaces in the right order.** Sorted lists for each pixel, peeling layer by layer, and a fixed number of layers. The first two can be exact. Which is simplest, and what does it cost at the sample with the most layers?
5. **Where does the time go?** The software renderer on a quiet machine, by stage and by size, from 320x200 to 3840x2160 and from 1,000 to a million triangles, with one core and with all. That shows where a GPU can win, and what stays on the processor and limits it.

Spikes 1 and 5 come first. 2 and 3 follow if 1 passes. 4 follows 3.

## How the two are compared

Proposed, to be set by spikes 2 and 3 **before** the build and not changed by builders:

- **Inside faces:** pixels where both see the same triangle, and all neighbours do too. A limit on every pixel, for each term and for the final colour.
- **At edges:** the share of pixels that see another triangle, and how far the middle of such a pixel is from the edge. A pixel far from any edge may never differ.
- **Whole picture:** FLIP, as in version 1.
- Each limit has to be shown to notice planted faults that a person would call wrong.

## What would stop this stage

No device without a window, a needed system install, or a needed dependency from the list. Then the finding is written down and the stage ends, as RUN-2.md says.

## Decisions I expect

At most two ADRs: how the GPU is reached and how the passes are laid out, and how the two renderers are compared.
