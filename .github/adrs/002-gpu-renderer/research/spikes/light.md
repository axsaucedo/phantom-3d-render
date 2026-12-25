# Spike 3: how different is light on the GPU?

2026-12-25, Apple M1 Max, macOS 27.3. **Little enough.** Our own arithmetic in a shader of 32 bits stays within a limit that comes from the rounding, for every term, at each of 2.9 million points of 13 scenes. The point nearest to a limit uses 0.31 of it. In the finished picture no pixel is over its limit where both see the same triangles.

The crate `light/` depends on e3d for loading, points, view and lights. The hardware writes the number of the triangle for each point, and a compute shader does the rest. See-through surfaces are left out on both sides. Terms are compared at 1280x800, the finished picture at 640x400 with `smooth 2`.

```sh
D=$PWD/.github/adrs/002-gpu-renderer/research/spikes/light
export ENGINE_ASSETS=/path/to/tmp/assets LIGHT_TMP=$PWD/tmp/made RAYON_NUM_THREADS=1
cargo build -j 2 --release --manifest-path $D/Cargo.toml --target-dir $PWD/tmp/target
tmp/target/release/light terms safe sampler safe,naive_half   # the first is told term by term
tmp/target/release/light terms safe bright1 rough1 texel -- Fox made   # faults, in some scenes
tmp/target/release/light time safe relaxed,safe_uv fast sampler   # street needs the samples in tmp/assets
```

## 1. The difference of each term

Depth and place are parts of the distance. The others are plain numbers, divided by their value where it is above 1. Median and 99.9th part are those of the worst of the 12 samples.

| Term | Median | 99.9th part | Largest | Where the largest is |
|---|---|---|---|---|
| depth, position | 5e-8 | 6e-7 | 6e-5 | Sponza, a surface seen nearly edge on |
| normal | 1.7e-6 | 3.5e-4 | 3.9e-3 | the same, through its normal map |
| base, metal, rough | 4.5e-7 | 1.0e-4 | 6.9e-3 | the same, where texels change most |
| diffuse | 2.7e-7 | 6.5e-5 | 7.5e-4 | the same |
| specular | 7.8e-8 | 9.3e-5 | 9.0e-4 | highlights of LightsPunctualLamp |
| emit | 0 | 4.6e-5 | 8.7e-5 | DamagedHelmet |
| light | 3.6e-7 | 9.5e-5 | 2.1e-3 | Sponza, as above |

Points that see the same triangle in both, of those that hit something: DamagedHelmet 99.972%, Sponza 99.971, TextureSettingsTest 99.998, TextureTransformTest 99.998, NormalTangentMirrorTest 99.984, NormalTangentTest 99.971, MetalRoughSpheres 99.788, LightsPunctualLamp 99.952, AlphaBlendModeTest 99.997, Fox 99.977, UnlitTest 99.997, CesiumMan 99.962, the made scene 100.000. Checked too: street 99.973, a sheet of a million triangles 99.826. **Some points see the triangle beside it,** of the same node at the same depth: 1 to 264 in each of the 13 scenes, and 1782 on the sheet. Of the 640 in the 13 scenes 303 are over a limit, since their normal or uv is another. They belong to the rule for edges, or e3d has to be asked about the triangle that the GPU saw.

**Finished picture:** of 256,000 pixels at most 162 differ by one step of 8 bits, and none by more, in the 12 samples. 4 to 298 pixels are not counted, since one of their four points sees another triangle. The made scene has 12,933 pixels that differ by two steps or more, all within the limit, from the texture that repeats a thousand times.

**What loses most is the place in the picture, not the light.** The share of a corner is good to about 1e-7. Across a thousand repeats of 1024 texels that is a tenth of a texel, and nothing in plain 32 bits mends it: the made scene is off by up to 0.18 in base and 0.3 in light. Two formulas have to be written differently from version 1:

- **uv far from 0:** take whole turns off first, two at a time for mirrors, with `fma` to keep what the product loses, and mix differences of the corners. Written plainly, 106,122 points are over the limit, and light is wrong by up to 0.8.
- **The half vector on smooth surfaces:** `1 - (n.h)^2` loses its digits. The cross product of the two gives the same value and keeps them. Written plainly, specular is off by up to 3e-2 and 24 points in 4 scenes are over.

Also needed: places seen from the eye and not from the origin, and the direction of u worked out in 64 bits for each triangle.

## 2. Our own mixing against the sampler

The sampler is not good enough. Its median for base is 5e-5 to 9e-5, against at most 5e-7 of our own, and its 99.9th part 5e-4 to 1.4e-3, against 1e-4 at most. 1.66 million points in 12 scenes are over the limit. It also does not decode 16 bit colours. It is not reliably faster either: the light pass takes a little under half of our time on Sponza, and 2.3 to 3.1 times as long on CesiumMan at the two larger sizes. **Use our own.**

## 3. Safe against fast arithmetic

- `fast` and `relaxed` undo the trick for uv far from 0: 104,000 points of the made scene are over the limit. Nothing else is.
- **`relaxed` with `#pragma METAL fp math_mode(safe)` in the function that reads a texture passes everything,** and Sponza needs 0.6 to 0.7 of the time of the light pass in `safe`. This is what I would build.
- `fast` takes about 15% less time than that on Sponza. Apple documents that it assumes no infinity. A lamp without a range drew right with it even so, both with an infinite range and with one over the range, which is a plain 0. Use the second: it needs no infinity.

## 4. Limits

One rounding is 2^-24 of a number. **The margin is that each is counted twice.** `light/src/limit.rs` has the steps, 196 lines:

1. The planes of the triangle say how far the share of each corner can be off: four roundings of the largest numbers in each, over their sum. This grows by itself where a surface is seen edge on.
2. Depth, uv and normal: that, times how much the corners differ, plus their own few roundings.
3. Texels: e3d's own texture is asked how much it changes when the place moves by that much, at half and at the whole way.
4. Diffuse and specular: e3d's own `Lights::on` is asked the same for normal, place, base, metal and roughness, one by one, and the changes are added. 40 roundings of the result come on top.
5. A finished pixel: the limits of its four points through the slope of the curve, and half a step.

Median limits are 1e-6 of the distance for depth, 2e-7 to 3e-4 for normal, 5e-7 to 6e-5 for base, and 7e-7 to 1e-4 for light in the samples. One flat number for each term does not work: the largest true limit for base in Sponza is 0.18. So the check of the build should be a small program that uses e3d as a library, as this one does, and not a script over the arrays of `raw`.

## 5. Planted faults

All 25 of the version 1 faults that apply are noticed, and the three small ones. `front_first` is about see-through surfaces and is left to spike 4.

- **Noticed by the term they belong to, and by light and the picture:** bright, pi, alpha, shadowing, fresnel, diffuse, falloff, cone, green, decode, late, half_texel, mirrored, upside_down, uv_turn, uv_order, swapped, occlusion, second_uv, tangent, emission, spot_way.
- `gamma`: by light and the picture. `png_gamma`: only by the picture.
- `cutoff`: by no limit. It shows in the pixels that see another triangle: 6714 in place of 14. **So the number of excused pixels needs a limit of its own.**
- **Light 1% too strong:** diffuse at 1.9 million points, specular at 2.4, light at 2.1, and 254,007 pixels of the picture. **Roughness 1% off:** rough at 2.7 million, specular at 2.1. **A texel shifted by a hundredth:** base at 1.2 million, and normal, metal, rough, emit and light.
- No sample notices `uv_order`, and no sample `second_uv`. The made scene does. `uv_turn` shows only in one sample, `fresnel` in light only in one scene.

## 6. Time

From the pose to the pixels in memory, in ms, with `smooth 2` and safe arithmetic, best of ten. Beside it e3d on one thread with its textures decoded, best of two, in the same process. Load 9 on 10 cores.

| | made 10k | made 1M | Sponza | DamagedHelmet | CesiumMan | street |
|---|---|---|---|---|---|---|
| 640x400: e3d / GPU | 140 / 4.6 | 236 / 67 | 512 / 25 | 83 / 4.7 | 26 / 2.6 | 45 / 2.8 |
| 1920x1080: e3d / GPU | 1026 / 18 | 1204 / 86 | 2742 / 49 | 513 / 13 | 201 / 8.1 | 313 / 9.6 |
| 3840x2160: e3d / GPU | 4569 / 70 | 4805 / 132 | 10179 / 144 | 1906 / 41 | 797 / 28 | 1210 / 31 |
| **Times faster at the three sizes** | 31, 57, 65 | **3.5**, 14, 36 | 20, 56, 71 | 18, 40, 46 | 10, 25, 29 | 16, 33, 40 |
| Of the GPU time at 1920x1080: buffers | 0.5 | 42 | 9.8 | 0.6 | 0.2 | 0.5 |
| fill and light on the GPU | 13 | 19 | 30 | 7 | 3 | 5 |

- The numbers of spike 5 for 1920x1080 are 994, 1143, 2748, 491, 181 and 288, so e3d is the same here within 11%.
- **The GPU does not beat the best case of all cores, a tenth of one thread, for a million triangles at 640x400,** and only just meets it for CesiumMan there. The million costs 42 ms in our own loop on one thread that makes the triangles, not on the GPU. It is not tuned.
- **The first start compiles the shader:** 144 to 339 ms for one that macOS has not seen, under 1 ms when it has. It keeps them between runs.
- Pictures for the GPU take 1.8 s for Sponza and 0.4 s for DamagedHelmet, almost all of it decoding, and once for each scene.
- The longest piece of GPU work is 16 ms, for 270 rows of 3840x2160 in Sponza, and 10 ms with `relaxed`. Reading back 25 MB takes 2 ms from a shared buffer.

## 7. Textures

**One buffer of plain numbers for all of them,** and for each use of a texture its first word, width, height, wrap, and whether it has 8 or 16 bits. No limit on their number or kind, no textures of Metal and no samplers. The sRGB curve is a table of 256 and one of 65,536 numbers, made in 64 bits. Sponza has 69 pictures. Textures of Metal have to share 128 places in one table, or need argument buffers.

## Not done

Only Apple M1 Max. Terms at one size. No orthographic camera, no picture that is broken, no tiles for pictures above 16384 points. The documents of Apple were read through search results and the headers of the SDK, since the PDF of the shading language is too large for the reader. So the error of `pow`, at most 16 units in the last place, is from copies of it that a search found. Metal's own validation of calls and shaders reports nothing for four scenes. New crates beside those of spike 1: `objc2-core-foundation` and `dispatch2`, which the times of the GPU bring.
