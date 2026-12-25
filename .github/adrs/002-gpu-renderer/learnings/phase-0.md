# Phase 0: the judge

- 2026-12-25: `raw` at N times the size does not have exactly the light of `--smooth N`. `draw` takes the ground of the whole pixel for each of its samples, `raw` that of the row of the sample. A pixel that is partly ground differs by up to 0.025 of a step of 8 bits, and that broke rule 7 for the software renderer itself, in 2 to 22 pixels of a picture. The judge takes the difference off.
- 2026-12-25: The limit of the depth supposes that it is mixed from the depths of the three corners. On one triangle that starts at the eye and ends 100 km away only 3% of the samples could then be judged. In strips, each ten times as long as the one before, all can.
- 2026-12-25: Between 3 mm and 100 km e3d's own grid is 1e-7 m, 4e-5 of the nearest depth. A renderer that does not round points is nearer to the truth there, and up to 12 limits off. It is the only scene that shows this fault.
- 2026-12-25: The share of samples that could have another surface in front in one plane, from the software renderer alone, is only an upper bound: BoxAnimated has 43% and the renderer of the spike needs none of them.
- 2026-12-25: A sample without a next see-through layer has to be marked. Without the mark the peeling started again at the farthest one and never ended: 9 minutes of GPU and two processor cores before it was stopped. A loop over layers needs a largest count.
- 2026-12-25: `cutoff`, `node` and the order of layers show as another node, which has no size. Numbers of limits only help with the other terms.
