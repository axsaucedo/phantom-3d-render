# Learnings: phase 2, shapes

- 2026-12-24: A ray against the three planes through the eye and an edge needs no cutting at the near plane. Each pixel compares its own depth. Two triangles that share an edge get the same plane with the sign turned, to the last bit, so there is no gap and no double pixel.
- 2026-12-24: The geometry is worked out in 64 bits and only the answers are 32. That took no measurable time: BrainStem, 61,666 triangles, draws in 40 ms on one thread at 640x400.
- 2026-12-24: ClearCoatCarPaint is on the spike's list of 100 and requires KHR_materials_clearcoat, so e3d refuses it. 99 of 100 can agree at most, and do.
- 2026-12-24: Eleven of the 98 models that Blender judges show nothing from behind, to Blender and to e3d alike. A model has to be hit in one view, not in each, as in the spike.
- 2026-12-24: A plane mirrored in depth looks the other way although its points stay where they are. The first version of our own check had this wrong, and the engine was right.
- 2026-12-24: Blender's rays know nothing of alpha. When phase 3 cuts out the pixels of a MASK texture, models such as AlphaBlendModeTest and CompareAlphaCoverage will differ from Blender in the check of shapes. That check then needs a way to leave cut-outs out of the comparison, and not a wider limit.
- 2026-12-24: Of 100 models only one notices that changing shapes are ignored, and three that bones are. Phase 4 has to bring its own.
- 2026-12-24: The limit for transforms is absolute, 1e-5, and Godot counts in 32 bits. The random trees of the check therefore keep their numbers near 1.
- 2026-12-24: A shared edge is only shared if its points are the same to the last bit. A ball writes its seam twice, and sin(2 pi) is not 0 but -2.4e-16, so a pixel exactly on the seam fell between the two sides. Seen from the eye, points are now rounded to a grid of a million millionth of the largest distance. Over 99 models no pixel changes its hit or node, and no depth by more than the last bit of 32.
- 2026-12-24: macOS throws away what a pseudo-terminal still holds 0.6 s after the last process closes it. A reader that comes later than that, on a busy machine, sees nothing. While this side holds the terminal open too, the program waits at its end until all is read. Then reading gives an empty answer, again and again, and the loop has to ask whether the program is gone.
