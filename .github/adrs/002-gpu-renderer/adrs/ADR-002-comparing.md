# ADR-002: How the two renderers are compared

Status: proposed, 2026-12-25.

The software renderer is the reference, live, for the same scene, camera and moment. A small program, `check/gpu/`, uses e3d as a library to ask it anything, also between pixels. What it judges comes from outside: the arrays of `e3d raw --gpu` and the PNG of `e3d draw --gpu`, made by the real program.

## Rules

The limits come from rounding, each counted twice, and not from the largest difference seen (spikes 2 and 3). They stand in `check/limits.json`, and builders do not change them.

1. **Every sample is asked about.** None is left out for its neighbours.
2. **Same surface:** where both see the same node at the same depth, each term is within the limit that the rounding of that triangle, its texels and its lamps allows. The code of spike 3 works it out by asking the software renderer how much its answer moves.
3. **Too wide to judge:** where that limit for `light` is above 0.05, the sample counts as not judged. At least 98% of the samples hit have to be judged for a sample model. Without this a wide limit hides anything.
4. **Another surface or a neighbour triangle:** excused only if the software renderer gives the GPU's answer within 1/256 of a pixel, or at a depth within 4.8e-7 of itself plus what the slope adds over that step. At most 1% of the samples hit are excused by a step. Those excused by depth alone, as with faces in one plane, are counted and reported.
5. **Of two equal triangles the first wins.** No step excuses the second.
6. **Layers:** the light of a sample with see-through surfaces is compared as a whole. Where the lists of surfaces differ, rule 4 has to explain it. See-through surfaces in one plane may come in another order, since their depths differ by the last bits: they are counted apart and reported. The number of layers counted and the number drawn have to be equal, which needs no reference.
7. **The finished picture:** each pixel in 8 bits within the limits of its samples through the curve, and half a step. Pixels with an excused sample are counted apart.

## Other references

The two renderers share loading, poses, bones and cameras, and a fault there looks the same in both. So the terms of light are also asked of the GPU by the formulas of the specification, and the ten models beside Blender are drawn with `--gpu` too. The version 1 checks go on guarding the shared part.

## What proves the comparison

Every fault of version 1 that has a place in the GPU path is planted there, and small ones: light 1% too strong, roughness 1% off, a texel shifted by a hundredth, a corner moved by a tenth of a pixel, the second of two equal triangles, points not rounded, and a layer lost. An unknown name of a fault is an error. Two made scenes are needed, since no sample model shows them: identical twins, and uv far from 0 with a second uv and a moved texture.

## Speed

From the pose to the pixels in memory, best of several, with the load noted, against one and two threads of the software renderer. The best case of all ten cores is a tenth of one thread. The time of the whole command stands beside it. The limits: at 1920x1080 with `smooth 2` at least ten times faster than one thread for Sponza, DamagedHelmet and the street. Where the GPU is slower than a tenth of one thread, or slower outright, the report says so. The first start compiles the shaders, 0.15 to 0.35 s, and small pictures lose by it.
