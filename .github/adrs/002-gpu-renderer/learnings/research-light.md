# Learnings: light on the GPU (spike 3)

- 2026-12-25: The place in a texture loses more in 32 bits than any formula of the light. Take whole turns off uv before mixing, and keep what the product loses with `fma`.
- 2026-12-25: `1 - (n.h)^2` is off by 3e-2 on smooth surfaces. The squared cross product is the same value without the loss.
- 2026-12-25: `relaxed` arithmetic with one `safe` function is as good as `safe`, and Sponza's light takes two thirds of the time.
- 2026-12-25: The sampler of the hardware is some hundred times less exact than our own mixing, and slower where one picture fills little.
- 2026-12-25: e3d as a library can say how much its own answer changes for a small step. That gives limits that no measured difference went into, and none was broken.
- 2026-12-25: A limit for each term does not notice a cut-out that is missing. The number of excused pixels has to be limited too.
- 2026-12-25: No sample model turns and scales a texture unevenly, or needs a second uv. Without a made scene two faults of version 1 pass.
- 2026-12-25: A larger shader takes 144 to 339 ms to compile the first time, more than a whole small picture on the processor.
- 2026-12-25: Metal's validation layer wants the 128 places for textures counted together with the target, so an array can have 127.
