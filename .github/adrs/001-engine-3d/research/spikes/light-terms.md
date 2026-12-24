# Light terms: Blender Cycles against the glTF formulas

Date: 2026-12-24. Blender 5.2.2, Cycles on the CPU. The scripts were `formulas.py`, the reading of the specification, `render.py`, which runs inside Blender, and `check.py`, which writes the cases, runs both and compares. Since phase 3 they live on as `check/formulas.py`, `check/blender_light.py` and `check/light.py`, and judge e3d. The numbers here were measured with 4 threads, with the scripts as of commit 07ae103.

```
make test TOPIC=light
```

## Answer

Yes, light can be checked term by term. With one simple Cycles node per term and one ray through the middle of each pixel, Cycles gives the specification's numbers within 0.5%. 101 of 103 rows are inside limits that were committed before the first picture. The two outside are a real difference in Blender, explained below. A second full run gave the same output.

A picture 10% too bright fails all 81 passing rows that are judged tightly, and passes all 20 rows judged as a band. A wrong gamma fails all 101. So the single terms are the check, and the whole material is not.

The first run had 8 rows outside, for the spot and for linear filtering. The limits were not changed. Those rows were split by cause, as the table shows.

## Units, derived

glTF gives a sun in lux and a lamp in candela. Cycles gives a sun in power per square metre on a facing surface, and a lamp in total power.

- Sun: strength = lux. Both say what arrives on a surface that faces the light.
- Lamp: power = candela x 4 pi. A lamp sends the same in every direction, and a full sphere has 4 pi of solid angle.
- Spot: the same as a lamp. In Cycles a spot is a lamp with a mask, so a narrower cone does not make it brighter.
- The factor 683 between lumen and watt is left out on both sides, because pictures are compared as plain numbers. Blender's importer has it in its `SPEC` mode. With `export_import_convert_lighting_mode="COMPAT"` it gives exactly the values above.
- Spot cone: size = 2 x outer angle, blend = (cos inner - cos outer) / (1 - cos outer). Blender's importer sets 1 - inner / outer, which puts the inner edge in the wrong place (0.5 where 0.746 is right for our spot). Set it by hand.

The sun's angle and the lamp's radius are set to 0, and clamping, light threshold, glossy blur and bounces are off.

## Result

Limits: "exact" is 99.5% of lit pixels within 1%. "Texel" is 99% of pixels within 1/255. "Band" is a median within 25%.

| Term | Outside reference | Limit | Measured |
|---|---|---|---|
| Sun, diffuse | yes, Diffuse node | exact | 0.01% worst |
| Sun, specular (D and G) at roughness 0.1 to 1 | yes, Glossy node, GGX | exact | 0.46% worst, at roughness 0.1 seen low |
| Metal with Schlick's Fresnel | yes, Principled, metallic 1, GGX | exact | 0.46% worst |
| Dielectric specular | yes, the same metal with colour 0.04 | exact | 0.46% worst |
| Whole material, put together from the terms | partly: pictures from Cycles, mixing rule from the specification | exact | 0.46% worst |
| Whole material, Principled GGX | band only | band | 11.5% median in the worst row |
| Whole material, Principled multiple scattering | band only | band | 15.4% median in the worst row |
| Lamp, 1/d² | yes | exact | 0.03% worst |
| Spot: inside the inner cone and outside the outer one | yes | exact | 0.01% worst |
| Spot: where the two edges lie | yes, through Cycles' own curve | exact | 0.04% worst |
| Spot: the curve between the edges | no | none | up to 0.30 of full brightness apart |
| Normal map, also with u flipped | yes | exact | 0.02% worst |
| Normal map with scale 0.5 | no, Blender blends | exact | fails: 6% worst in diffuse, 28% in specular |
| Texture nearest: repeat, mirror, clamp, moved | yes | texel | all pixels within |
| Texture linear, as imported | no, Cycles filters before it decodes | texel | fails: median 0.008 to 0.06 apart |
| Texture linear, decoded beforehand: repeat, mirror, clamp, moved | yes | texel | all pixels within |

## Where Cycles differs from glTF

Causes 2, 3 and 4 are confirmed by rows that follow Cycles' rule and match. Cause 1 is not taken apart.

1. **The Principled dielectric.** It is another model, so a difference is expected. It is worst seen low on rough surfaces. As metal, Principled with the GGX setting is the glTF formula. With multiple scattering, metal at roughness 0.4 is 4.7% away in the median.
2. **The spot curve.** Cycles uses 3x² - 2x³ and the extension suggests x². The extension calls its curve common practice, so this is a choice and not a fault.
3. **Linear filtering of 8 bit colour.** The specification says to decode first (as a SHOULD). Cycles filters the encoded values. A float picture decoded beforehand gives the right answer.
4. **Normal scale.** glTF scales x and y. Blender blends the normal towards the flat one.

## A trap in KHR_texture_transform

The GLSL snippet in the extension, read as GLSL stores matrices, turns the picture the other way from the extension's own text and worked example. Blender agrees with the text and the example: u' = u cos r + v sin r, v' = -u sin r + v cos r, after the scale and before the offset. The wrong turn is one of the planted faults, and 3 rows catch it.

## Planted faults

All 17 are caught by at least one row: 10% too bright, wrong gamma, no 1/pi, roughness not squared, shadowing not correlated, no Fresnel, diffuse not reduced by Fresnel, falloff 1/d, spot angle halved, green pointing down, texture not decoded, filtered before decoded, no half texel, mirror treated as repeat, picture upside down, turned the wrong way, turned before scaled.

## No outside reference

- The spot curve between the two cones: the specification's suggestion only.
- The `range` of a lamp: Blender's importer ignores it and it was not tried. The extension's formula only.
- Normal scale other than 1: the specification's formula only.
- The rule that mixes diffuse, specular and metal: the specification's arithmetic, on Cycles' numbers.
- Smaller pictures of a texture (mipmaps): not tried. Cycles was only asked with the texture enlarged.

Not tried here, so nothing is claimed: light that a surface gives off, occlusion, vertex colours, transparency, bent (interpolated) normals, tangents stored in the file, several lights at once, and the final step from linear to screen colour.

## Advice for features 5 and 6

Give the engine an output of raw linear floats, and a way to ask for one term. Compare with these cases, not with whole pictures from the default material. Use x² for the spot and decode before filtering, as the specification says.
