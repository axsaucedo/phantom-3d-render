# Where does the time go in the software renderer?

Into light. A GPU would take over filling, light, averaging and the curve, which with `Frame::new` is 73 to 85% of a `draw` at 1920x1080 with `--smooth 2`. **But a whole `draw` cannot get much faster than 1.3 to 10 times, even if the GPU cost nothing,** since decoding textures and writing the PNG stay on the processor. Films and the view gain far more: from the second picture on, under 0.5 ms of work is left for the real models, and 5 ms for Sponza.

Measured 2026-12-25 on the M1 Max, release build, load 7 to 12 on 10 cores. Best of five for each stage. Real models from the Khronos samples; the made scene is the bumpy sheet of `check/speed.py` with a noisy texture and a lamp. CesiumMan is at 0.5 s of its walk, Sponza is the hall of `STATUS.md`.

| One thread | made 10,000 | made 1,000,000 | Sponza | DamagedHelmet | CesiumMan | street |
|---|---|---|---|---|---|---|
| **1920x1080, smooth 2, ms** | 1172 | 1405 | 3495 | 667 | 228 | 369 |
| open and check | 0% | 6% | 1% | 0% | 2% | 2% |
| decode textures | 0% | 0% | 13% | 16% | 3% | 6% |
| pose, `Shapes::of`, view | 0% | 1% | 0% | 0% | 0% | 0% |
| `Frame::new` | 0% | 4% | 0% | 0% | 0% | 0% |
| fill | 5% | 9% | 12% | 4% | 5% | 7% |
| surface, light, averaging | 73% | 62% | 64% | 58% | 42% | 51% |
| curve to 8 bits | 6% | 5% | 2% | 11% | 32% | 20% |
| write PNG | 14% | 11% | 7% | 8% | 9% | 10% |
| **Left with a free GPU, ms** | 162 | 255 | 755 | 160 | 32 | 65 |
| **Most times faster**, smooth 1 / 2 | | | | | | |
| 640x400 | 3.4 / 8.2 | 2.2 / 3.0 | 1.3 / 1.8 | 1.3 / 1.7 | 2.0 / 2.6 | 1.7 / 2.3 |
| 1920x1080 | 3.1 / 7.2 | 2.7 / 5.5 | 2.2 / 4.6 | 2.3 / 4.2 | 4.6 / 7.1 | 3.3 / 5.7 |
| 3840x2160 | 3.1 / 7.4 | 3.0 / 6.8 | 2.9 / 6.7 | 3.6 / 7.3 | 6.6 / 10.3 | 4.8 / 8.9 |
| the same on two threads | 2.1 / 4.2 | 2.0 / 4.0 | 2.2 / 4.3 | 2.6 / 4.9 | 3.8 / 5.9 | 3.1 / 5.2 |
| **A further picture: now, ms** | 994 | 1143 | 2748 | 491 | 181 | 288 |
| **and left with a free GPU, ms** | 0.2 | 11 | 4.9 | 0.3 | 0.2 | 0.3 |

"Left" counts decoding every texture, since the GPU wants all of them, and rounding the points to the grid in 64 bits. It does not count uploading, reading back or turning normals and uv into GPU buffers. The two-thread row is at 3840x2160 and lets two threads share the decoding. A further picture is the same scene at 1920x1080, smooth 2, without opening, decoding and PNG.

- **The bar of a tenth of one thread cannot be met by a whole `draw`,** except just barely by CesiumMan at the largest size. All cores do not help the PNG either. So the comparison is fair only from the pose to the pixels in memory, as spike 3 has it, with the whole command beside it.
- **The PNG is the largest rest at 4K:** 71 ms for CesiumMan, 1240 ms for Sponza. The noise of the made scene makes its PNG dear. A faster setting of the encoder is not tried.
- **The curve costs 36 ns a pixel** whatever the scene, three `powf` in 64 bits. That is a third of the walking man at 1080p, and half with `--smooth 1`. So part of any speed-up there is our own slow code: a table might do it on the processor too. That is not tried.

## Shapes::of

It is cheap: 10 ms for a million triangles (half a million points), 4 ms for Sponza, 0.1 ms for CesiumMan. About nine tenths is the loop over the points, some 17 to 20 ns each. In a trial, making room beforehand took it from 10.0 to 7.9 ms, and one determinant for each part in place of one for each point to 6.4 ms. `Frame::new` is the dearer one, 54 to 63 ms for the million, and all of it but 2 ms for the grid goes to the GPU.

It can be kept. It needs the tree, the global transforms and the weights of changing shapes, and not the camera. When none of them changes, the shapes and their GPU buffers stay, and only the 2 ms of the grid follow the camera. That pays only for large still scenes.

## Film and pane

Two threads, `--smooth 1`, pictures a second for CesiumMan / street / DamagedHelmet (the helmet stands still):

- **Film now:** 43 / 57 / 35 at 640x400, 12 / 10 / 7 at 1920x1080, 3.4 / 2.4 / 1.6 at 3840x2160. Waiting for ffmpeg is 8 to 24% of that at the two larger sizes.
- **Film with a free GPU:** as fast as ffmpeg alone on two threads: 297 / 219 / 466, then 78 / 51 / 144, then 26 / 17 / 24. So at 4K a film stays slower than it plays. ffmpeg with more threads is not measured.
- **View now,** in a terminal that the script plays: about 27, 13 to 15 and 3 a second for CesiumMan and street at the three sizes.
- **View with a free GPU:** pose, points, the file and the 0.6 to 19 kB of text take 0.6, 3 and 10 ms at most, room for 100 a second at 4K. The limit is then the 30 a second that `FRAME` in `src/show/view.rs` sets. What a real terminal takes to show the file is not measured.

## Run it again

The timers and the script are only on the branch `time-spike` (`88df928`).

```sh
export ENGINE_ASSETS=/path/to/tmp/assets
cargo build --release -j 2
M=.github/adrs/002-gpu-renderer/research/spikes/time/measure.py
uv run $M draw 1920x1080 2 5   # size, smooth, rounds
uv run $M film 1920x1080
uv run $M view 1920x1080
uv run $M table   # every case, every stage
```

Not separated: averaging counts as light, since it adds each point as it comes. Not measured: more than two threads.
