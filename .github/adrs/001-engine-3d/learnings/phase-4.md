# Learnings: phase 4, motion

- 2026-12-24: Bones, shapes and the turned front were built with the still shapes in phase 2, so motion needed only the keys, the curves and a posed copy of the tree. All 231 poses of real models agreed on the first run.
- 2026-12-24: Each picture poses a copy of the whole tree. Meshes, skins and keys are shared, so the copy is small. A pose of BrainStem, 61,666 triangles, costs 4.7 ms with `at` at 128x80 on one thread, best of 5 at a load of about 40. A film or `view` can do the same for each frame.
- 2026-12-24: Few models notice how a curve is blended. Of 438 cases, 14 see a turn that goes the longer way, 10 a cubic curve without its tangents and 9 tangents that are not scaled. A check that keeps only the well-known models misses all three.
- 2026-12-24: The turn 0.5,0.5,0.5,0.5 cannot be stored in signed bytes: 64 of 127 makes it 0.8% too long, and the validator and e3d refuse the file. The first version of our own check had this wrong.
- 2026-12-24: glam's own slerp changes to a straight line when two turns are close. The engine has its own, a few lines, which does so only below a millionth of a radian.
- 2026-12-24: The validator's package is looked for in the tmp folder of the worktree, not with the models of ENGINE_ASSETS. A new worktree needs a link to it, or `live` and `wide` stop.
