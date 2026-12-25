# What the spikes found

2026-12-25. All five are done, each run again by the orchestrator, except that of spike 5 only one time was checked. No second round is needed.

| Question | Answer | Spike |
|---|---|---|
| Is a window needed? | No, and the owner's focus stays | 1 |
| Can the hardware fill? | Yes. Every other answer that was judged is explained by a step below 1/256 of a pixel | 2 |
| Are 32 bits enough for light? | Yes, within limits worked out from the rounding, if two formulas are written differently | 3 |
| See-through order? | Peeling, from the back | 4 |
| Is it faster? | 14 to 57 times at 1920x1080, from the pose to the pixels in memory, against one thread. Only 3.5 times for a million triangles at 640x400 | 3, 5 |
| What limits it then? | Decoding textures and writing the PNG, and ffmpeg in a film | 5 |

What broke on the way: the GPU's own interpolation (wrong by 1e-3), its sampler (1.66 million points over the limit), a viewport that starts outside a tile (wrong in silence), corners far away (0.7 pixels off), and a flat limit for depth.

One thing about version 1: where see-through surfaces lie in one plane that faces the eye, their depths differ by the last bit of 64, so the first one is not always in front as `COMMANDS.md` promises. No sample model shows it. The software renderer is the reference of this stage and is not changed.
