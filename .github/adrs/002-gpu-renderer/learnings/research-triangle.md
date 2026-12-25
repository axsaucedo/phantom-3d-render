# Learnings: one triangle on the GPU

- 2026-12-25: The GPU's own interpolation puts a point up to 1.1e-3 of its distance away. Work out the place in the triangle in the shader, from planes made in 64 bits.
- 2026-12-25: In 32 bits, count pixels from near the triangle and not from the corner of the picture. Thin triangles lose digits otherwise.
- 2026-12-25: One limit for depth does not fit triangles that are seen nearly edge on. It has to grow with how much the depth changes from one pixel to the next.
- 2026-12-25: macOS keeps compiled shaders between runs. The second start takes 2 ms and hides the real 45 ms, so a timing needs a shader that is new each time.
- 2026-12-25: `sandbox-exec` with `(deny iokit-open*)` is a true test of a Mac without a GPU: Metal gives no device, and nothing in our code has to pretend.
- 2026-12-25: Two runs of one check in the same temp folder overwrote each other's scene. e3d said so with a plain error.
