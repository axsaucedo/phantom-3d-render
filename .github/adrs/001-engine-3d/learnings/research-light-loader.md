# Learnings: light and loader spikes

- 2026-12-24: Cycles matches the glTF light formulas within 0.5% when each term has its own simple node. The whole Principled material is up to 15% away in the median, so a 10% fault hides in it.
- 2026-12-24: Blender's glTF importer sets the inner edge of a spot wrongly. Import with the `COMPAT` light mode, which matches the derived units, and set the spot blend by hand.
- 2026-12-24: Cycles filters 8 bit colour before decoding it, against the specification. Decode the picture beforehand when linear filtering is compared.
- 2026-12-24: The GLSL snippet of KHR_texture_transform turns the other way from its own text and example. Blender agrees with the text.
- 2026-12-24: The validator's data has no file for a sparse index out of range or out of order. Feature 1 needs its own files for these.
- 2026-12-24: The live validator runs from an unpacked npm package without an install, and finds no error in the 314 sample files it was given (two over 30 MB were left out).
