# Phase 1: reach the GPU

- 2026-12-25: Only one scene each notices points that are not rounded and the second of two equal triangles. Both are made scenes, no sample model shows either fault.
- 2026-12-25: No picture that the judge draws has more than one tile or one piece, so a lost tile passes all of its 121 scenes. `gpu_live` has pictures of several tiles.
- 2026-12-25: No normal picture has more than one block or one piece of work for a tile. A test build with blocks of 300, tiles of 128, 700 triangles and 1e5 samples a piece draws the same 121 scenes, and the judge finds one sample wrong.
- 2026-12-25: That sample is on the outline of a cut-out surface, and its alpha is 2.7e-5 above the limit. Another block moves the grid of 1/256 pixel, so the triangle now covers it. The judge looks for a place in the triangle within a step, and there the alpha is below the limit, so it finds no excuse. The judge tries a step for the outline and not for the alpha at the sample itself. With the real sizes no scene shows it.
- 2026-12-25: A piece takes at most 10.2 ms with the wait included, seen in Sponza, DamagedHelmet and ABeautifulGame at 4096x4096.
- 2026-12-25: `OnceLock` keeps the error of a broken picture for the rest of a session. The GPU path stores only pictures that are whole, so it does not add to that fault of version 1.
