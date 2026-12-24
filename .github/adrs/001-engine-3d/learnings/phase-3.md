# Learnings: phase 3, light and textures

- 2026-12-24: The specification mixes masking and shadowing in the height-correlated form. The formulas of the check were first written with the two apart, from memory. Cycles agreed with the engine and not with the check, and the text settled it. Two judges found what one would have hidden.
- 2026-12-24: The specification takes the mirrored share of the non-metal part from 0.04 alone, also where metal is between 0 and 1. A form that mixes 0.04 and the base colour first gives another diffuse term there. The holdout writer may have read it that way.
- 2026-12-24: Blender's importer builds a texture that wraps in two different ways out of nodes, before Cycles filters. It then does not filter across the edge of the picture: 12% of the pixels of an 8x8 texture. The spike only had that case with nearest filtering. The formulas judge it now.
- 2026-12-24: Mixing four equal corners gives 0.24999999999999997 for 0.25 in 64 bits, and a corner of 0.7 stored in 32 bits is below 0.7. An alpha is compared with its cutoff in 32 bits, so equal is equal.
- 2026-12-24: The bitangent of a mirrored node turns round as well. The cross product of the turned normal and tangent points the wrong way there, so the sign of the tangent is multiplied by that of the transform.
- 2026-12-24: Rust's `signum` of 0.0 is 1. A triangle whose three uv lie on a line would get a made-up tangent.
- 2026-12-24: Pictures are decoded when a pixel first asks. `tree`, and `raw` of shapes alone, never decode one unless its material cuts holes. A broken picture is therefore only an error for the commands that see it.
- 2026-12-24: 145 of 157 sample models draw, in under 3 seconds each at a load over 50, and the 12 others are refused by name.
- 2026-12-24: Colours and uv that changing shapes would move are not moved. No sample model has them.
