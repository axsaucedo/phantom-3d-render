# Spike 2: how different are edges and depth?

2026-12-25, Apple M1 Max, macOS 27.3.1, load about 10. **The hardware can fill.** Over 192 scenes with 12 million samples that are hit, every other answer of the GPU that was judged is one that the software renderer gives too, at most 1/362 of a pixel away or at a depth that differs by less than 3e-8 of itself. Nothing is left, no closed shape shows a hole, and our own filling in a compute shader is not needed.

```sh
D=.github/adrs/002-gpu-renderer/research/spikes/edges
cargo build -j 2 --release --manifest-path $D/Cargo.toml --target-dir tmp/target
ENGINE_ASSETS=... uv run --with numpy --with pillow $D/cases.py tmp/made > tmp/all.txt
python3 $D/check.py tmp/target/release/edges tmp/all.txt judge=1000      # add fault=corner to see it fail
```

## What is compared

The crate uses e3d by path: points, triangles, view and `Frame`. Private and so copied: the choice of the view, the rounding to the grid, the choice of sides, decoding of alpha, `Texture::moved`, and the filling, since `Frame` only knows the middles of pixels. The copy says what e3d says at every sample that was judged. In scenes with more than 1000 other answers, 500 to 1000 of them are judged, taken evenly.

| Scenes | Number | Hit | Other triangle | Other node | Largest step, px | Depth, part of its limit |
|---|---|---|---|---|---|---|
| Real poses and views (Sponza inside, BrainStem moving, cut-out, flat camera...) | 8 | 417,908 | 183 | 8 | 0.0020 | 0.11 |
| The models of version 1's checks | 100 | 4,528,012 | 16,798 | 164 | 0.0021 | 0.17 |
| Balls and tubes with the doubled seam | 72 | 5,116,305 | 5,805 | 70 | 0.0020 | 0.10 |
| 10,000 random triangles | 1 | 255,958 | 7 | 0 | 0.0014 | 0.05 |
| Long and thin | 1 | 19,601 | 376 | 358 | 0.0028 | 0.08 |
| In one plane, and doubled with other corners first | 2 | 258,600 | 210,285 | 5 | none, depth 3e-8 | 0.05 |
| 3 mm to 100 km, past the eye, floors, near plane, flat camera, twins | 8 | 1,395,296 | 76 | 7 | 0.0028 | 0.10 |

- **Surfaces in one plane** are decided by the last bits in both renderers. BoxAnimated is a real case: 15,019 of its 16,798 are there, a fifth of the model, at depths 1e-11 apart. All but 3 are of the same node.
- **Corners far outside the picture have to be cut in 64 bits first.** On a floor of 1 km seen from 1 cm above it, the edge is off by up to 0.7 px without this, and right with it. Few triangles need it.
- **Our own depth in the shader** stays under 0.17 of the limit. The depth of the hardware reaches 0.66 of it, and 7.9 times it for thin triangles. At 3840x2160 the two take the same time.
- One needle in DiffuseTransmissionPlant looked unexplained. It is 0.0004 px away and thinner than the steps that were tried, so the search now also goes straight into the GPU's triangle.

## Proposed limits

- **A step of 1/256 px in the picture.** The hardware rounds corners to a grid. No source of Apple says how fine, but the numbers fit 1/256: a corner then moves by at most half a step each way, 0.71/256 = 0.00276 px, and exactly that is the largest step seen. 1/256 leaves a margin of 1.4.
- **A depth of 4 units in the last place of 32 bits, 4.8e-7,** for the few operations of the plane, plus what the slope of the surface adds over 1/256 px. A flat number does not work: a floor near its horizon is off by 9e-5 and is right.
- **Of two triangles that are equal in every number the first has to win.** No step excuses the second.
- **At most 1% of the samples hit may be excused by a step** in a model; the most here is 0.34%. An edge moves by about 1/512 px, so 1% stands for five edges across every sample. Those excused by depth alone are counted apart and have no limit, but have to be reported.

## Planted faults

Scenes over a limit, of 192, with 20 samples judged in each.

| Fault | Over | Note |
|---|---|---|
| A corner moved by 0.1 px, one in a hundred | 158 | depth 17 to 24 times its limit |
| Front and back confused | 169 | the rest are double-sided |
| Farther for nearer | 77 | the balls and flat models show one layer only |
| The second of two equal depths wins | 1 | only the scene of twins can show it, and it needs the third rule |
| Points not rounded to the grid | 1 | only the scene of 100 km. 32 bits already close the doubled seams: no hole in 72 views |

## Large pictures, errors, reading

- **16384x16384 works in tiles**, 134 million bytes each at 4096. Sponza: 64 tiles of 2048 take 0.16 s, the longest piece 7 to 11 ms; 16 tiles of 4096 take 0.10 s, the longest 12 ms. Every 16th band of 16 rows is compared, 16.8 million samples: 259 others, of which 130 are judged and all explained.
- **A trap:** a viewport of 16384x16384 that starts outside the tile draws large triangles where they are not. 1.3% of the samples were wrong, and Metal reports nothing. The shader moves the corners to the tile instead. Checks need a size of 16384.
- **An error is noticed.** Work that waits for an event that never comes ends after about 5 s: `the GPU did not finish: Caused GPU Timeout Error (00000002:kIOGPUCommandBufferCallbackErrorTimeout)`, and the next scene draws as usual. Other kinds of error are not tried. Memory of the triangles that is thrown away before the GPU reads it is **not** an error: the picture is empty and the work counts as completed.
- **Shared memory can be drawn into and read in place.** Sponza at 3840x2160, 8 bytes a pixel, best of 20 in two runs: drawing 1.9 to 2.5 ms, then reading each number once 1.4 ms, against 22 to 25 ms with a copy by Metal. A copy made by the GPU is as fast to read and costs up to 1 ms more.

## Not tried

Light, colour and see-through order (spikes 3 and 4): a see-through surface counts as solid here. Broken pictures. More than 155,000 triangles, but for 64 copies of Sponza at once, which took 40 ms in one piece: work has to be cut by triangles too, not only by tiles.
