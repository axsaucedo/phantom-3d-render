# Proposed research: the GPU renderer

Status: approved, 2026-12-25, after a separate review in the owner's place. Its twelve findings are worked in.

## The question

How does `e3d --gpu` draw the same picture as the software renderer on this Mac (Apple M1 Max, macOS 27, Metal), how close can the two be, and where is it faster?

## What we know already

- The software renderer works in 64 bits, takes one sample in the middle of each small pixel, averages 2 by 2 of them by default, sorts see-through surfaces at every pixel, and gives the first of two surfaces at the same depth. Metal shaders have 32 bits and no 64.
- It works out bones, changing shapes and transforms for every point on the processor, and then fills. Which of the two takes the time is not measured.
- It gives four things the GPU must also give: a picture, what is at a pixel, the raw arrays (depth, node, normal and each term of the light), and frames for films and the pane.
- `objc2-metal` is a plain binding to Metal. `FORBIDDEN.md` names `metal` and `wgpu` but not this one, and RUN-2.md allows a thin binding. Its older rival `metal` is deprecated and points to it.
- Metal compiles shaders from text while the program runs, so no build tool is needed. A program without a window has to link CoreGraphics to get a device. Both are documented.
- The crate forbids unsafe code, and no single module can relax that. Reading memory that the GPU wrote needs some. The first ADR decides; the simplest way is `deny` with one file that is allowed to.
- Not documented by Apple, as far as a search shows: how finely corners are rounded before filling, and how finely the sampler mixes texels. Both decide the tolerance, so both are measured.
- A texture has at most 16384 pixels a side on this chip. `--size` allows 16384 and `--smooth` 16, so the largest pictures have to be drawn in tiles.
- The same GPU draws the owner's screen. One long job can freeze it, so the work goes in short pieces, and their longest is measured. A piece that ends in an error fails the command and never gives a black picture.
- Bones, changing shapes and the camera are worked out by code that both renderers share. A fault there looks the same in both, so the other references of version 1 stay in the checks.

## The simplest design that might work

One pass writes for every sample which triangle it sees. It needs the alpha of the texture where a surface is cut out. A second pass works out the surface, the textures and the light from the same numbers as the software renderer, with our own code for wrapping and mixing texels. See-through surfaces take more than one triangle for a sample, which is spike 4. `raw` and `at` run the same passes with one sample in the middle of a pixel, while the picture has two by two around it.

Points are moved to the eye and rounded to the grid of `src/draw/fill.rs` on the processor in 64 bits, before they become 32, so that shared corners stay equal. Depth is a reversed 32 bit float, since the far plane is infinite by default. Arithmetic is the safe kind, since the range of a lamp may be infinite. The spikes try to break this.

A picture file that is broken counts as in version 1: the command fails only if a pixel needs it. A GPU wants all of them decoded beforehand, so the shader notes whether a broken one was asked for.

## Spikes

Each tests one thing with the smallest code that can, in `research/spikes/`, with numbers and with what would make it fail.

1. **One triangle without a window.** Draw it on the GPU, read it back, compare with `e3d raw` for the same triangle and camera. Does it work from a plain process, without a window, a Dock icon or the owner's focus? Does the comparison notice a planted fault: a corner moved by a tenth of a pixel, the middle of a pixel in the wrong place, a flipped picture? How much unsafe code does it take? How long do start, shader compile and a frame take? What happens without a device?
2. **How different are edges and depth?** Real models of the version 1 checks first, and the ball with the seam from `DECISIONS.md`. Then random, long thin, crossing and coplanar triangles, near the eye and far away. How many pixels see another triangle, how small a step makes the software renderer give the same answer, and does a hole ever show? Large pictures in tiles, with the longest piece of work. Our own filling in a compute shader is tried only if the hardware misses the limit.
3. **How different is light?** The surface, texture and light code in a shader, against the arrays of `e3d raw` on a dozen of the sample models, for every term, and a texture that repeats many times. Our own mixing of texels against the sampler. The faults of version 1 in the surface, the textures and the light are planted in the shader, and some small ones, such as light that is 1% off. Then the same scenes are timed from the pose to the pixels in memory.
4. **See-through surfaces in the right order.** Peel layer by layer, with the number of the triangle as the second key, as the software renderer has it. Sorted lists for each pixel only if peeling is too slow at the sample with the most layers.
5. **Where does the time go?** The software renderer by stage, at three sizes and two numbers of triangles, on one and two threads, with the load noted. Also the share of ffmpeg in a film and of the pane in a view. That shows where a GPU can win, and what stays on the processor and limits it. All cores are not measured, since other runs share the machine. Their best case is a tenth of the time of one thread. Speed is compared from the pose to the pixels in memory, and the time of the whole command stands beside it: spike 5 shows that decoding textures and writing the PNG stay on the processor, so a whole `draw` can become at most 1.3 to 10 times faster. The report says plainly where the GPU does not beat the best case of all cores.

Spikes 1 and 5 come first. 2 and 3 follow if 1 passes. 4 follows 3.

## How the two are compared

The limits are set after spikes 2 and 3 and **before** the build, and builders do not change them. They come from the rounding of 32 bits and a stated margin, not from the largest difference seen.

- **Same surface:** every pixel where both see the same node at the same depth within the limit is compared, term by term and for the final colour, with no pixel left out for its neighbours. The share compared is reported, with a least share for each model.
- **Another surface:** a pixel is excused only if the software renderer gives the GPU's answer a small step away in the picture or in depth. That covers edges, borders of cut-out textures, surfaces that cross and those in one plane. The number of excused pixels has a limit.
- **The finished picture,** averaged and through the curve, pixel by pixel, and FLIP for the whole.
- **Other references stay:** the light terms by the formulas of the specification, and Blender for the ten models, are asked of the GPU directly.
- Each limit has to notice the planted faults of version 1 and the small ones, not only what a person would see.

## What would stop this stage

No device without a window, a needed system install, or a needed dependency from the list. Then the finding is written down and the stage ends, as RUN-2.md says.

## Decisions I expect

At most two ADRs: how the GPU is reached and how the passes are laid out, and how the two renderers are compared.
