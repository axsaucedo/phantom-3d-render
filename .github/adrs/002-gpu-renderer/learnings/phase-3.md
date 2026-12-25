# Phase 3: see-through surfaces

- 2026-12-25: The first pass over the see-through triangles can count and find the farthest layer at once. The count is there before the second layer starts, so a pass only for counting, as in spike 4, is not needed.
- 2026-12-25: Smaller tiles for many layers make it slower, not faster. Each quarter waits for its own pieces: 60 crossing surfaces wait 1343 ms with quarters down to 256 samples and 210 ms without. Pieces are cut by triangles and samples anyway, so none takes longer. ADR-001 point 3 asks for smaller tiles, and this part of it is not built.
- 2026-12-25: A build with very small limits found a fault that no scene showed at the real ones. Tiles at the edge were filled beyond the picture, where the count of layers was never set back to 0. Worth doing for each change to blocks, tiles or pieces.
- 2026-12-25: A count that every sample must use up tells of a lost layer by itself, but not of two that are swapped, nor of a wrong alpha. Those need the comparison.
- 2026-12-25: Mixing as below x (1 - alpha) + light x alpha is exact for an alpha of 0 and of 1. The form by differences, which phase 2 needs for corners, is not.
- 2026-12-25: Whether a surface is as deep as another one is told by the last bit of its depth, and here two shaders work it out. Both call one function in exact arithmetic.
- 2026-12-25: For Sponza the processor spent a third of the picture on packing, mostly on turning each point once for every triangle that has it.
