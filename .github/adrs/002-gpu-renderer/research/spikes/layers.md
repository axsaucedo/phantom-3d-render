# Spike 4: see-through surfaces in the right order

2026-12-25, Apple M1 Max, macOS 27.3.1, load 7 to 9. **Peeling works and is fast enough.** Over 124 scenes the whole list of see-through surfaces at each sample is the one of the software renderer, or a step within the limits of spike 2 explains it wherever that was judged. The sample models have at most 4 layers, and peeling them takes about as long as their solid triangles. **One answer is no: in one plane that is not doubled, the order is not the same to the last sample.** The last bits decide it, in the software renderer too.

```sh
D=.github/adrs/002-gpu-renderer/research/spikes/layers
cargo build -j 2 --release --manifest-path $D/Cargo.toml --target-dir tmp/target
ENGINE_ASSETS=... uv run --with numpy --with pillow $D/cases.py tmp/made | grep -v SheenWood > tmp/some.txt
python3 $D/check.py tmp/target/release/layers tmp/some.txt judge=60      # add fault=twins to see it fail
echo 'SCENE.gltf size=3840x2160 speed=5' | RAYON_NUM_THREADS=1 tmp/target/release/layers
```

## How it peels

1. Draw the solid triangles, as in spike 2.
2. Count: each see-through triangle in front of the solid one adds 1 to its sample. One last triangle over the whole tile takes the largest sum. The processor reads this one number for each tile, and so **the number of layers is known before the first is drawn**. Nothing is read after a layer to find the end.
3. Peel from the back: each layer keeps the farthest triangle that is in front of the layer below, by depth and then by number. Two pictures take turns. This is the order in which e3d mixes, so one colour for each sample is enough and no list has to be kept.

The first layer is a piece of work of its own. Its time says how many of the next fit into 4 ms.

## Is the list the same?

e3d is asked live for `solid` and `clear` of each band. Where a list differs, up to 60 samples a scene are judged: each surface in it has to be there within 1/256 px, each missing one has to be at its edge or as deep as the solid one, no two may be in an order that their depths rule out, and of two equal in every number the first has to be in front.

| Scenes | Number | Most layers | Samples with a layer | Another list | Of these only the order | Largest step, px | Left |
|---|---|---|---|---|---|---|---|
| Models with BLEND, as e3d shows them | 21 | 3 | 484,150 | 711 | 0 | 0.0019 | 0 |
| The 13 sample models among them from seven other sides | 91 | 4 | 630,822 | 5,444 | 0 | 0.0022 | 0 |
| 200 layers over the whole picture | 1 | 200 | 64,000 | 130 | 60 | 0.0004 | 0 |
| Identical twins, three of each | 1 | 39 | 163,046 | 8 | 0 | 0.0011 | 0 |
| Twins of a solid one, before and after it | 1 | 1 | 120,701 | 6 | 0 | 0.0015 | 0 |
| Crossing, 5000 small ones, past the eye, flat camera | 4 | 26 | 853,281 | 353 | 1 | 0.0031 | 0 |
| Behind and in front of a solid one | 1 | 1 | 80,448 | 111 | 0 | 0.0002 | 0 |
| See-through, cut-out and solid together | 1 | 9 | 135,500 | 22 | 0 | 0.0017 | 0 |
| 40 in one plane that faces the eye | 1 | 15 | 117,647 | 47,275 | 47,252 | 0.0006 | 0 |
| 40 in one plane that leans | 1 | 15 | 116,214 | 77,275 | 77,256 | none | 0 |
| In the plane of a solid one | 1 | 13 | 108,012 | 75,829 | 38,201 | none | 0 |

"Another list" also counts samples where only the solid triangle is another one.

- **The most layers** are 4, in GlassVaseFlowers from above. ClearCoatTest and CompareAlphaCoverage have 3. MosquitoInAmber can be drawn but has no BLEND at all: its glass is transmission, which version 1 does not have. SheenWoodLeatherSofa needs `EXT_texture_webp`, which e3d refuses.
- **In one plane** 40% of the samples have another order when it faces the eye, and 66% when it leans. Facing the eye, all depths should be equal and the number should decide. A look at 1 in 500 of these samples shows that on the GPU it does. In e3d the depths differ by one or two units in the last place of 64 bits, and that picks the order. In the leaning plane the points of the file are rounded to 32 bits, so the triangles really lie about 1e-8 of the depth apart: e3d sees that and the GPU cannot. The limits allow both, but the finished colour can differ over whole areas. No sample model shows it. Twins with the same corners are right in both.
- The three real models with 3 or 4 layers were also compared at 3840x2160, in two tiles: 989,728 samples with a layer, 394 others, none left. All 124 scenes pass in tiles of 200 too.

## Time

Best of 5, or of 3 for the made ones (1 for 200 layers), in ms. The GPU draws and waits for each piece, without light, colours or reading the pictures. The software renderer fills and sorts on one thread, once, also without light.

| Scene | Samples | Layers | GPU, whole | Solid | Count | Layers | Longest piece | Software |
|---|---|---|---|---|---|---|---|---|
| GlassVaseFlowers from above | 3840x2160 | 4 | 5.0 | 0.8 | 0.9 | 0.4 | 0.3 | 103 |
| | 7680x4320 | 4 | 16.7 | 4.3 | 3.0 | 0.8 | 2.1 | 379 |
| CompareAlphaCoverage | 3840x2160 | 3 | 4.7 | 0.7 | 0.9 | 0.4 | 0.3 | 96 |
| | 7680x4320 | 3 | 15.0 | 2.2 | 2.8 | 2.3 | 1.6 | 347 |
| ClearCoatTest | 3840x2160 | 3 | 5.2 | 0.6 | 1.0 | 0.4 | 0.3 | 24 |
| | 7680x4320 | 3 | 14.8 | 3.5 | 2.9 | 0.4 | 1.8 | 78 |
| Cut-out between see-through | 7680x4320 | 10 | 38 | 2.9 | 4.3 | 15 | 2.6 | 2,134 |
| 200 crossing | 3840x2160 | 26 | 35 | 0.5 | 2.8 | 24 | 3.6 | 2,986 |
| | 7680x4320 | 26 | 113 | 1.3 | 5.0 | 82 | 4.9 | 12,770 |
| 200 over everything, tiles of 512 | 3840x2160 | 200 | 7,806 | 8 | 31 | 6,943 | 6.5 | 115,356 |
| | 7680x4320 | 200 | 27,640 | 23 | 111 | 24,664 | 6.8 | not run |

3840x2160 samples are 1920x1080 with smooth 2, and 7680x4320 are 3840x2160 with smooth 2. At the model with the most layers, count and layers together take 0.9 to 1.6 times as long as the solid triangles, far from the ten times that would call for a list at each sample. So **that list was not built.** The time of peeling grows with the square of the layers. If scenes with hundreds of layers ever matter, the count gives each sample the exact room for its list, so such a list could never be full.

**Memory** for a tile of 2048 by 2048: 32 MB for the solid picture, 64 MB for the two that take turns, 16 MB for the count, together 112 MB, whatever the number of layers and the size of the picture. The count is only kept for the check. Without that it never leaves the GPU, and 96 MB are left. The comparison keeps eight pictures instead of two.

## Planted faults

Scenes over a limit, of 124, with 20 samples judged in each. The count says how many layers each sample must have, without e3d.

| Fault | Noticed | Could show it | Noticed by the count alone |
|---|---|---|---|
| The farthest layer dropped | 111 | 111 with a layer | 111 |
| The last layer cut off | 111 | 111 | 111 |
| Two layers swapped | 42 | 45 with two layers | 0 |
| Twins in the wrong order | 2 | 2 | 0 |
| Shown although behind a solid surface | 75 | not counted | 0 |

Of the three swaps that are missed, two are the scenes in one plane, where any order is allowed. The third is AnimationPointerUVs, which has 15 samples with two layers from that side; with all samples judged it is noticed.

## Proposed

- Peel from the back, with the count first. Keep the comparison of count and layers as a check that needs no reference.
- The limits of spike 2 hold for each surface of the list, with the rules above.
- Samples where only the order in one plane differs are counted apart and reported, like the ties in depth of spike 2.
- Smaller tiles when the count is high: a layer of a scene like the one with 200 cannot be cut in time, only in area.

## Not tried

Mixing the colours, so the finished picture is not compared. Drawing the count without keeping it. Queueing pieces without waiting for each: in the models about half of the whole time or more is not work of the GPU. More than 5000 see-through triangles.
