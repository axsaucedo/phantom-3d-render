# ADR-002: How the two renderers are compared

Status: accepted, 2026-12-25, after a separate review in the owner's place.

The software renderer is the reference, live, for the same scene, camera and moment. A small program, `check/gpu/`, uses e3d as a library to ask it anything, also between samples. What it judges comes from outside: the arrays of `e3d raw --gpu` and the PNG of `e3d draw --gpu`, made by the real program. It uses no code of `src/gpu/`, or it would share its faults. Whoever writes it does not build the renderer.

## Rules

The limits come from rounding, each counted twice, and not from the largest difference seen (spikes 2 and 3). They stand in `check/limits.json`, and builders do not change them.

1. **Every sample of the arrays is asked about.** A sample is right if one surface that the software renderer finds there, or within the step of rule 3, fits in node, depth and **every term** that is shown.
2. **A term fits** if it is within the limit that the rounding of that triangle, its texels and its lamps allows. The software renderer is asked how much its own answer moves (spike 3).
3. **The step** is 1/256 of the distance between two samples, or a depth within 4.8e-7 of itself plus what the slope adds over that distance, never past the depths that the triangle has within the step. It explains edges, borders of cut-outs and surfaces in one plane. At most 1% of the samples hit may need it. The depth counts for both surfaces, and samples that need the step and those in one plane are counted apart. Models with faces in one plane, such as BoxAnimated, have a recorded number of their own. It is every sample that could change, so it is an upper bound, and the report gives what was used.
4. **Too wide to judge.** A sample counts as judged only if the limit of its light moves the finished pixel by less than one step of 8 bits, and the limits of the other terms are below 0.01, or 0.001 of the distance for depth and place. Each scene has a least share of judged samples. It is worked out from the software renderer alone, before a GPU picture is looked at. A sample is taken as a whole pixel here. One that is too wide to judge must still be within its limits.
5. **Of two equal triangles the first wins.** No step excuses the second.
6. **See-through surfaces:** the light of the whole sample has to be one that the software renderer gives for its own list, or for a list that rule 3 allows. In one plane any order of those surfaces is allowed, and the number of such samples has a limit for each scene. The limit of mixed light is the sum of the limits of its surfaces, each times what still shines through.
7. **The finished picture.** `raw` at N times the size has exactly the samples of `--smooth N`, so each pixel is worked out from samples that were judged, and may be half a step and their limits away. The background is the exception: `draw` takes that of the whole pixel and `raw` that of each sample, so the judge takes the difference off. FLIP stands beside it for the whole, at most 0.01, which is about one step in half of all numbers. Scenes with surfaces in one plane have no limit for FLIP.
8. **A session gives what a fresh start gives.** Pictures in one `run` after `set`, `step`, `play`, `move`, `remove` and `add` are the same bytes as those of a new process with that scene.

The program itself counts its layers twice, and fails the command if the numbers differ.

## Other references

The two renderers share loading, poses, bones and cameras, and a fault there looks the same in both. So the terms of light are also asked of the GPU by the formulas of the specification, and the ten models beside Blender are drawn with `--gpu` too. The version 1 checks go on guarding the shared part.

## What proves the comparison

The judge is finished before the renderer, and is proved on the renderers of the spikes. Every fault of version 1 that has a place in the GPU path is planted in the phase that builds that part, and small ones: light 1% too strong, roughness 1% off, a texel shifted by a hundredth, a corner moved by a tenth of a sample, the second of two equal triangles, points not rounded, a layer lost, old buffers used again. An unknown name of a fault is an error. Two made scenes are needed, since no sample model shows them: identical twins, and uv far from 0 with a second uv and a moved texture.

The topic `gpu` takes at most 3 minutes at a load of 10: the 100 models at 320x200, a dozen of them larger, and the made scenes.

## Speed

From the pose to the pixels in memory, best of several, with the load noted, against one and two threads of the software renderer. The best case of all ten cores is a tenth of one thread. The time of the whole command stands beside it.

- At 1920x1080 with `smooth 2`: at least ten times faster than one thread for Sponza, DamagedHelmet and `scenes/street.scene`.
- `view --gpu` at 1920x1080, CesiumMan in motion and the street, over 10 seconds: at least 28 pictures a second, and none later than 100 ms. `view` itself asks for 30.
- `film --gpu` at 1920x1080, the same scenes: at least 20 pictures a second, ffmpeg included.

Where the GPU is slower than a tenth of one thread, or slower outright, the report says so. The first start compiles the shaders, 0.15 to 0.35 s, and small pictures lose by it.
