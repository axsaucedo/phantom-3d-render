# Every pixel that differs

2026-12-25, at fb64c74. All 99 sample models that e3d draws, at 1280x800 with `smooth 2`. The judge looks at `raw --gpu` at 2560x1600, so at every sample behind every pixel. The largest step of each model is the same as in `tmp/gpu-table.json`. ClearCoatCarPaint is refused by both renderers.

## What the judge says

- 405,504,000 samples, 71,556,876 of them on a surface. 5640 need a step, 9 lie in one plane, **1 is called wrong**.
- The most steps for its size has BrainStem: 111, or 0.048% of the samples that hit something. The rule allows 1%.
- Of the samples that need no excuse, the nearest to a limit are the face of CesiumMan (0.97 of its limit) and the normal of RiggedSimple (0.96). For light it is GlassVaseFlowers with 0.45. No finished pixel is further from its samples than the judge allows.
- 934 of 101,376,000 pixels differ by more than 1 step of 255. 908 of them hold a sample that needs an excuse.
- Taking the software picture and changing only the light of the excused samples to that of the GPU gives the GPU's picture within 0.8 of a step, for 98 models. So nothing else is in those pixels. The 99th is VirtualCity, below.

## The largest steps

In each of these pixels three of the four samples are the same in both renderers. The fourth lies beside the outline of a triangle. One renderer sees the surface, and the other sees what is behind it. An edge may move by one step, 1/256 of the distance between two samples.

| Model | Largest step | Pixel | Sample | To the edge, in steps | Light on the surface | Light behind it | Who sees the surface |
|---|---|---|---|---|---|---|---|
| AnimationPointerUVs | 250 | 816,355 | 1632,710 | 0.08 | 4.17 | 0.035 | software |
| LightsPunctualLamp | 228 | 616,363 | 1233,726 | 0.04 | 6.83 | 0.036 | software |
| DiffuseTransmissionPlant | 159 | 534,291 | 1068,582 | 0.09 | 2.57 | 0.045 | GPU |
| AnisotropyStrengthTest | 127 | 450,276 | 900,553 | 0.14 | 1.08 | 0.030 | GPU |
| AnisotropyRotationTest | 127 | 623,259 | 1247,519 | 0.03 | 1.08 | 0.029 | software |
| Mesh_PrimitiveMode_04, 05, 11, 12 | 121 | 880,681 | 1760,1362 | 0.08 | 1.08 | 0.057 | GPU |
| AntiqueCamera | 120 | 629,266 | 1259,532 | 0.12 | 0.84 | 0.002 | software |

Light is the largest of red, green and blue. Only the first three need a light well above 1: one bright sample of four outweighs three dark ones. In the others the light is about 1. A quarter of it on a nearly black ground is already 120 steps, since the curve of the screen is steep in the dark.

## The one that is called wrong: the judge, not the GPU

CompareAmbientOcclusion, sample 1223,602. It is 0.37 steps from an edge that two triangles share, and the GPU has the other one. Every term is what the software renderer gives for that triangle when its plane goes on to the sample: metal is 8.7e-8 off, and its limit there is 2.6e-6. The judge takes the limit at the nearest place inside the triangle, and adds how much the term changes from there to the sample. At that place the texture is flat and the limit is 3.3e-9. At the sample it is not. So metal is 2.456e-4 off where 2.455e-4 is allowed. The pixel, 611,301, is the same in both pictures.

The judge is unchanged. In the narrowest repair, `Orders::want` would take the larger of the two limits, that of the place and that of the sample.

## VirtualCity: a texture is read further away than COMMANDS.md says

26 pixels differ by 2 to 7 steps with no edge near them. Both renderers see the same triangle, and depth and place agree. They are long thin triangles, the two that I measured about 65 m long and 0.13 and 0.17 m wide, with 12.5 repeats of 256 texels along them. The GPU reads the texture 0.04 to 0.16 texels beside the place of the software renderer, and moved by that much the software renderer gives its colour.

- `COMMANDS.md` allows 4 x R x T / 2^24 texels, here 0.00076. So the promise is broken by 50 to 200 times.
- The judge allows 0.6 to 7.9 texels there and is right by ADR-002. In a triangle seen as a thin line 32 bits lose digits of the shares of its corners, whatever its texture.
- The smallest scene is one triangle, seen from `eye=0,0,0 look=0,0,-1 fov=57.30`, with any noisy picture of 256x256 as its colour. Corners: -6.0983138,16.9681364,-10.0214433 and 16.6859550,16.7196282,-69.5191082 and 16.6743347,16.8765784,-69.5924200. uv: 5.5003519,0.8965606 and -6.9883938,0.8965606 and -6.9856992,1.0483575. At 2560x1600 its samples are 0.066 texels off in the median and 0.20 at most.
- Ten times as wide it is 0.012 in the median, and a hundred times as wide 0.003. So the width of the triangle is the cause.

Nothing was repaired. Either `COMMANDS.md` says that the texture bullet does not hold for triangles seen as thin lines, or the shares get more digits.

## How it was done

A copy of the judge in `tmp/` also writes down what it found for each sample. Its rules are the same, and the committed judge gives the same counts for CompareAmbientOcclusion.
